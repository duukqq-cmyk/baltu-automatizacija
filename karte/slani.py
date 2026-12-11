"""Kartes slāņi no LVM GEO brīvpieejas WMS servisiem.

Avots: https://www.lvmgeo.lv/dati/tabmenu-two/brivpieejas-wms-wfs-servisi
(GetCapabilities: Fees = NONE, AccessConstraints = NONE). Slāņi pieejami
EPSG:3857, tāpēc tos var rādīt tieši Leaflet kartē kā WMS flīzes.
Ortofoto un reljefa pamatdati — LĢIA; LiDAR modeļi — LĢIA/LVM GEO apstrāde.
"""
from __future__ import annotations

from dataclasses import dataclass

RASTRS = "https://geoserver.lvmgeo.lv/wms62531a9bfcfa4015856924e94076a178"
VEKTORS = "https://geoserver.lvmgeo.lv/wmsvector62531a9bfcfa4015856924e94076a179"
ATRIBUCIJA = "© LVM GEO, LĢIA, VMD, VZD"


@dataclass(frozen=True)
class Slanis:
    nosaukums: str
    url: str
    wms_slanis: str
    apraksts: str = ""
    formats: str = "image/png"
    caurspidigs: bool = True
    max_zoom: int = 21


# Pamatkarte — ortofoto (citas pamatkartes netiek izmantotas)
ORTOFOTO = Slanis("Ortofoto", RASTRS, "Orto_LKS",
                  "LĢIA ortofoto, katrā vietā jaunākais pieejamais (7./8. cikls)",
                  formats="image/jpeg", caurspidigs=False)
PAMATKARTES: dict[str, Slanis] = {ORTOFOTO.nosaukums: ORTOFOTO}

# Pārklājumi — VMD mežaudžu plāns un LiDAR veģetācijas augstums (izlīdzināts)
VMD_NOGABALI = Slanis("VMD mežaudžu plāns", VEKTORS, "vmdpubliccompartments",
                      "VMD publiskotie nogabali, krāsoti pēc valdošās sugas un vecuma grupas")
VEGETACIJA = Slanis("Veģetācijas augstums (izlīdzināts)", RASTRS, "SmoothCanopyHeightLKS",
                    "LiDAR veģetācijas augstuma modelis, izlīdzināts: zaļš — zemāka veģetācija, "
                    "dzeltens → oranžs → sarkans — augstākas audzes; labi redzamas audžu robežas")
PARKLAJUMI: dict[str, Slanis] = {s.nosaukums: s for s in (VMD_NOGABALI, VEGETACIJA)}
NOKLUSETIE_PARKLAJUMI = [VMD_NOGABALI.nosaukums]

# Kartē netiek rādīti — tikai cirsmas skices fonam (skice/fons.py)
TOPOKARTE = Slanis("Topogrāfiskā karte 1:10 000", RASTRS, "Topo10DTM",
                   "LĢIA topokarte ar reljefa ēnojumu", formats="image/jpeg", caurspidigs=False)
KADASTRS = Slanis("Kadastra karte", VEKTORS, "Kadastra_karte", "Zemes vienību robežas un kadastra apzīmējumi")


def wms_getmap(slanis: Slanis, bbox: tuple[float, float, float, float], platums: int, augstums: int,
               srs: str = "EPSG:3059", timeout: float = 20) -> bytes:
    """Viens WMS attēls (GetMap) — MZP attēlam Excel aktā.

    Vispirms tieši; ja neizdodas un iestatīts VZD_PROXY (Latvijas starpniekserveris, atļauj
    *.lvmgeo.lv) — caur to. Kļūdas gadījumā — izņēmums (zvanītājs izmanto rezerves fonu).
    """
    import os  # noqa: PLC0415
    import urllib.parse  # noqa: PLC0415
    import urllib.request  # noqa: PLC0415
    param = {"SERVICE": "WMS", "VERSION": "1.1.1", "REQUEST": "GetMap", "LAYERS": slanis.wms_slanis,
             "STYLES": "", "SRS": srs, "BBOX": ",".join(f"{x:.2f}" for x in bbox),
             "WIDTH": str(platums), "HEIGHT": str(augstums), "FORMAT": slanis.formats,
             "TRANSPARENT": "TRUE" if slanis.caurspidigs else "FALSE"}
    url = slanis.url + "?" + urllib.parse.urlencode(param)
    req = urllib.request.Request(url, headers={"User-Agent": "baltu-automatizacija"})
    atvertaji = [urllib.request.build_opener()]
    proxy = os.environ.get("VZD_PROXY", "").strip()
    if proxy:
        atvertaji.append(urllib.request.build_opener(urllib.request.ProxyHandler({"http": proxy, "https": proxy})))
    kluda: Exception | None = None
    for a in atvertaji:
        try:
            with a.open(req, timeout=timeout) as r:
                dati = r.read()
                tips = r.headers.get("Content-Type", "")
            if not tips.startswith("image/"):
                raise ValueError(f"WMS neatgrieza attēlu ({tips}): {dati[:200]!r}")
            return dati
        except Exception as e:  # noqa: BLE001 — mēģina nākamo ceļu
            kluda = e
    raise RuntimeError(f"Ortofoto nav pieejams ({kluda})")
