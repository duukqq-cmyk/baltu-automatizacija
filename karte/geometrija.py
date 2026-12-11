"""Kartes objekti: imports (KML/GeoJSON/SHP), mērījumi LKS-92 un eksports.

Objekts ir vienkārša vārdnīca, lai to var glabāt `st.session_state` un nodot
kartei kā GeoJSON:
    {"id", "nosaukums", "statuss", "krasa", "nogabals", "piezimes", "geometry"}
`geometry` ir GeoJSON ģeometrija WGS84 (lon, lat). Platības un garumus rēķina
LKS-92 / TM (EPSG:3059) — tajā pašā sistēmā, kurā strādā VMD un VZD.
"""
from __future__ import annotations

import json
import re
import uuid
import xml.etree.ElementTree as ET
from functools import lru_cache

from pyproj import Transformer
from shapely.geometry import shape
import numpy as np
import shapely
from shapely.ops import unary_union
from shapely.validation import make_valid

STATUSI: dict[str, str] = {          # statuss -> krāsa kartē (un MZP attēlā Excel aktā)
    "Kailcirte": "#ff4b4b",              # kailcirtes — sarkanā (tāda pati kā aplikācijas pogas)
    "Kailcirte pēc caurmēra": "#be123c",
    "Kopšanas cirte": "#2563eb",         # kopšanas un izlases cirtes — zilā
    "Izlases cirte": "#38bdf8",
    "Apaugums": "#9ca3af",               # apaugums — pelēkā
    "Atdalošā josla": "#f59e0b",
    "Neiekļaut": "#a855f7",
    "Cits": "#14b8a6",                   # līnijas, punkti
}
LAUKUMA_STATUSI = [s for s in STATUSI if s != "Cits"]   # izvēlnē laukumiem
VECIE_STATUSI = {"Krautuve / ceļš": "Neiekļaut"}       # saglabātie darbi ar noņemtiem statusiem
NOKLUSETAIS_STATUSS = "Kailcirte"


def normalizet_statusu(statuss: str | None, laukums: bool = True) -> str:
    if statuss in STATUSI:
        return statuss
    if statuss in VECIE_STATUSI:
        return VECIE_STATUSI[statuss]
    return NOKLUSETAIS_STATUSS if laukums else "Cits"

KML_NS = {"k": "http://www.opengis.net/kml/2.2"}


@lru_cache(maxsize=None)
def _uz_lks():
    return Transformer.from_crs(4326, 3059, always_xy=True).transform


@lru_cache(maxsize=None)
def _no_lks():
    return Transformer.from_crs(3059, 4326, always_xy=True).transform


def jauns_id() -> str:
    return uuid.uuid4().hex[:10]


def lks_geometrija(geometry: dict):
    """GeoJSON ģeometrija (WGS84) -> shapely ģeometrija LKS-92 metros."""
    g = shape(geometry)
    if not g.is_valid:
        g = make_valid(g)
    t = _uz_lks()
    return shapely.transform(g, lambda c: np.column_stack(t(c[:, 0], c[:, 1])))


def mervienibas(geometry: dict) -> dict:
    """Platība (ha), perimetrs / garums (m) un centra koordinātas LKS-92."""
    g = lks_geometrija(geometry)
    c = g.centroid
    if g.geom_type in ("Polygon", "MultiPolygon", "GeometryCollection") and g.area > 0:
        return {"platiba_ha": round(g.area / 10_000, 4), "garums_m": round(g.length, 1),
                "x": round(c.x), "y": round(c.y)}
    return {"platiba_ha": 0.0, "garums_m": round(g.length, 1), "x": round(c.x), "y": round(c.y)}


def wgs_geometrija(g) -> dict:
    """shapely ģeometrija LKS-92 -> GeoJSON ģeometrija (WGS84, 6 zīmes)."""
    t = _no_lks()
    w = shapely.transform(g, lambda c: np.round(np.column_stack(t(c[:, 0], c[:, 1])), 6))
    return shapely.geometry.mapping(w)


def sadalit_poligonu(g, platibas_ha: list[float]):
    """Sadala LKS-92 poligonu secīgās joslās pa garāko asi ar dotajām platībām.

    Atgriež gabalu sarakstu (len = len(platibas_ha) + 1 — pēdējais ir atlikums,
    var būt tukšs). Griež ar taisnēm, kas perpendikulāras garākajai asij, platību
    meklējot ar bisekciju (precizitāte ~1 m²).
    """
    import shapely.affinity as aff  # noqa: PLC0415
    rect = g.minimum_rotated_rectangle
    xy = list(rect.exterior.coords)[:4]
    malas = [(xy[i], xy[(i + 1) % 4]) for i in range(4)]
    (ax, ay), (bx, by) = max(malas, key=lambda m: (m[1][0] - m[0][0]) ** 2 + (m[1][1] - m[0][1]) ** 2)
    lenkis = np.degrees(np.arctan2(by - ay, bx - ax))
    c = g.centroid
    r = aff.rotate(g, -lenkis, origin=c)          # garākā ass -> X ass
    minx, miny, maxx, maxy = r.bounds
    gabali, sakums = [], minx
    for ha in platibas_ha:
        merkis = ha * 10_000
        lo, hi = sakums, maxx
        for _ in range(60):
            vid = (lo + hi) / 2
            if r.intersection(shapely.box(sakums, miny - 1, vid, maxy + 1)).area < merkis:
                lo = vid
            else:
                hi = vid
        gabals = r.intersection(shapely.box(sakums, miny - 1, hi, maxy + 1))
        gabali.append(gabals)
        sakums = hi
    gabali.append(r.intersection(shapely.box(sakums, miny - 1, maxx + 1, maxy + 1)))
    return [aff.rotate(x, lenkis, origin=c) for x in gabali]


def ir_laukums(obj: dict) -> bool:
    return obj["geometry"]["type"] in ("Polygon", "MultiPolygon")


def jauns_objekts(geometry: dict, nosaukums: str, statuss: str | None = None,
                  krasa: str | None = None, piezimes: str = "") -> dict:
    statuss = normalizet_statusu(statuss, geometry["type"] in ("Polygon", "MultiPolygon")) if statuss else (
        NOKLUSETAIS_STATUSS if geometry["type"] in ("Polygon", "MultiPolygon") else "Cits")
    return {
        "id": jauns_id(), "nosaukums": nosaukums, "statuss": statuss,
        "krasa": krasa, "nogabals": None, "piezimes": piezimes, "geometry": geometry,
    }


def objekta_krasa(obj: dict) -> str:
    return STATUSI.get(obj.get("statuss"), STATUSI["Cits"])


# --- Imports ------------------------------------------------------------------

def _koord(teksts: str) -> list[list[float]]:
    punkti = []
    for p in teksts.split():
        dalas = p.split(",")
        if len(dalas) >= 2:
            punkti.append([round(float(dalas[0]), 6), round(float(dalas[1]), 6)])
    return punkti


def _kml_geometrijas(pm) -> list[dict]:
    rez = []
    for poly in pm.iter("{%s}Polygon" % KML_NS["k"]):
        arejs = poly.find("k:outerBoundaryIs//k:coordinates", KML_NS)
        if arejs is None or not arejs.text:
            continue
        gredzeni = [_koord(arejs.text)]
        for iekss in poly.findall("k:innerBoundaryIs//k:coordinates", KML_NS):
            if iekss.text:
                gredzeni.append(_koord(iekss.text))
        for g in gredzeni:
            if g and g[0] != g[-1]:
                g.append(g[0])
        rez.append({"type": "Polygon", "coordinates": gredzeni})
    for ls in pm.iter("{%s}LineString" % KML_NS["k"]):
        c = ls.find("k:coordinates", KML_NS)
        if c is not None and c.text:
            rez.append({"type": "LineString", "coordinates": _koord(c.text)})
    for pt in pm.iter("{%s}Point" % KML_NS["k"]):
        c = pt.find("k:coordinates", KML_NS)
        if c is not None and c.text:
            rez.append({"type": "Point", "coordinates": _koord(c.text)[0]})
    return rez


def _kml_krasa(pm) -> str | None:
    """Krāsa no ExtendedData COLOR (piem., kartes zīmēšanas rīki) vai KML stila (aabbggrr)."""
    for d in pm.iter("{%s}Data" % KML_NS["k"]):
        if (d.get("name") or "").upper() == "COLOR":
            v = d.find("k:value", KML_NS)
            if v is not None and v.text and re.fullmatch(r"#?[0-9a-fA-F]{6}", v.text.strip()):
                return "#" + v.text.strip().lstrip("#").lower()
    c = pm.find(".//k:PolyStyle/k:color", KML_NS) or pm.find(".//k:LineStyle/k:color", KML_NS)
    if c is not None and c.text and len(c.text.strip()) == 8:
        aabbggrr = c.text.strip()
        return "#" + (aabbggrr[6:8] + aabbggrr[4:6] + aabbggrr[2:4]).lower()
    return None


def _kml_apraksts(pm) -> str:
    teksti = []
    d = pm.find("k:description", KML_NS)
    if d is not None and d.text and d.text.strip():
        teksti.append(d.text.strip())
    for dat in pm.iter("{%s}Data" % KML_NS["k"]):
        if (dat.get("name") or "").upper() == "DESCRIPTION":
            v = dat.find("k:value", KML_NS)
            if v is not None and v.text and v.text.strip():
                teksti.append(v.text.strip())
    return " · ".join(dict.fromkeys(teksti))


def nolasit_kml(saturs: bytes | str, faila_nosaukums: str = "KML") -> list[dict]:
    """KML -> objektu saraksts. Nosaukums no <name>, citādi '<fails> N'."""
    if isinstance(saturs, bytes):
        saturs = saturs.decode("utf-8-sig", errors="replace")
    root = ET.fromstring(saturs)
    if not root.tag.startswith("{"):          # KML bez nosaukumvietas
        saturs = saturs.replace("<kml", '<kml xmlns="http://www.opengis.net/kml/2.2"', 1)
        root = ET.fromstring(saturs)
    pamatnosaukums = re.sub(r"\.(kml|xml)$", "", faila_nosaukums, flags=re.I)
    objekti = []
    for pm in root.iter("{%s}Placemark" % KML_NS["k"]):
        n = pm.find("k:name", KML_NS)
        nosaukums = n.text.strip() if n is not None and n.text and n.text.strip() else None
        krasa = _kml_krasa(pm)
        apraksts = _kml_apraksts(pm)
        for geom in _kml_geometrijas(pm):
            objekti.append(jauns_objekts(
                geom, nosaukums or f"{pamatnosaukums} {len(objekti) + 1}",
                statuss=None, krasa=krasa, piezimes=apraksts))
    return objekti


def nolasit_geojson(saturs: bytes | str, faila_nosaukums: str = "GeoJSON") -> list[dict]:
    dati = json.loads(saturs)
    if dati.get("type") == "Feature":
        dati = {"type": "FeatureCollection", "features": [dati]}
    elif dati.get("type") != "FeatureCollection":
        dati = {"type": "FeatureCollection", "features": [{"type": "Feature", "geometry": dati,
                                                           "properties": {}}]}
    pamatnosaukums = re.sub(r"\.(geo)?json$", "", faila_nosaukums, flags=re.I)
    objekti = []
    for f in dati["features"]:
        g = f.get("geometry")
        if not g:
            continue
        p = f.get("properties") or {}
        geoms = ([{"type": "Polygon", "coordinates": c} for c in g["coordinates"]]
                 if g["type"] == "MultiPolygon" else [g])
        for geom in geoms:
            if geom["type"] not in ("Polygon", "LineString", "Point"):
                continue
            geom = {"type": geom["type"], "coordinates": _apalot(geom["coordinates"])}
            o = jauns_objekts(geom, p.get("nosaukums") or p.get("name")
                              or f"{pamatnosaukums} {len(objekti) + 1}",
                              statuss=p.get("statuss") if p.get("statuss") in STATUSI else None,
                              krasa=p.get("krasa"), piezimes=p.get("piezimes") or "")
            o["nogabals"] = p.get("nogabals")
            objekti.append(o)
    return objekti


def nolasit_failu(saturs: bytes, faila_nosaukums: str) -> list[dict]:
    if faila_nosaukums.lower().endswith((".geojson", ".json")):
        return nolasit_geojson(saturs, faila_nosaukums)
    if faila_nosaukums.lower().endswith(".zip"):
        return nolasit_shp_zip(saturs, faila_nosaukums)
    return nolasit_kml(saturs, faila_nosaukums)


# --- Shapefile ---------------------------------------------------------------

SHP_DALAS = (".shp", ".shx", ".dbf", ".prj", ".cpg")
_NOSAUKUMA_LAUKI = ("nosaukums", "name", "nos", "title", "label", "id")
_STATUSA_LAUKI = ("statuss", "status", "cirte", "cirtes_veids", "veids")


def _shp_crs_transform(prj: str | None, piemers: tuple[float, float] | None):
    """Transformācija uz WGS84. Bez .prj — pēc koordinātu lieluma (LKS-92 metros vai WGS84 grādos)."""
    from pyproj import CRS  # noqa: PLC0415
    if prj and prj.strip():
        crs = CRS.from_wkt(prj)
        if crs.to_epsg() == 4326:
            return None
        return Transformer.from_crs(crs, 4326, always_xy=True).transform
    if piemers and abs(piemers[0]) <= 180 and abs(piemers[1]) <= 90:
        return None
    return _no_lks()       # LKS-92 / TM — Latvijā izplatītākais


def _shp_lauks(ieraksts: dict, lauki: tuple[str, ...]) -> str | None:
    zemie = {k.lower(): v for k, v in ieraksts.items()}
    for l in lauki:
        v = zemie.get(l)
        if v not in (None, "") and str(v).strip():
            return str(v).strip()
    return None


def nolasit_shp(dalas: dict[str, bytes], faila_nosaukums: str = "SHP") -> list[dict]:
    """Shapefile (.shp + .dbf, ieteicams arī .shx un .prj) -> objektu saraksts.

    Koordinātas pārrēķina uz WGS84 pēc .prj (bez tā — LKS-92, ja koordinātas ir metros).
    Nosaukums — no atribūta name/nosaukums (ja ir), statuss — no statuss/cirte (ja vērtība
    atbilst kartes statusam), citādi Kailcirte laukumiem.
    """
    import io  # noqa: PLC0415

    import shapefile  # noqa: PLC0415 — pyshp

    dalas = {k.lower(): v for k, v in dalas.items()}
    if ".shp" not in dalas:
        raise ValueError("Shapefile: nav .shp faila (vajag vismaz .shp un .dbf, ieteicams arī .prj)")
    cpg = (dalas.get(".cpg") or b"").decode("ascii", "ignore").strip() or "utf-8"
    r = shapefile.Reader(shp=io.BytesIO(dalas[".shp"]),
                         shx=io.BytesIO(dalas[".shx"]) if ".shx" in dalas else None,
                         dbf=io.BytesIO(dalas[".dbf"]) if ".dbf" in dalas else None,
                         encoding=cpg if cpg.lower() not in ("utf8", "65001") else "utf-8",
                         encodingErrors="replace")
    formas = r.shapes()
    ieraksti = [rec.as_dict() for rec in r.records()] if ".dbf" in dalas else [{}] * len(formas)
    piemers = next((tuple(f.points[0]) for f in formas if f.points), None)
    prj = dalas.get(".prj", b"").decode("utf-8", "ignore") or None
    t = _shp_crs_transform(prj, piemers)
    pamatnosaukums = re.sub(r"\.(shp|zip)$", "", faila_nosaukums, flags=re.I)
    objekti = []
    for forma, ier in zip(formas, ieraksti):
        gj = forma.__geo_interface__
        if not gj or not gj.get("coordinates"):
            continue
        g = shape(gj)
        if t is not None:
            g = shapely.transform(g, lambda c: np.column_stack(t(c[:, 0], c[:, 1])))
        g = shapely.force_2d(g)
        if not g.is_valid:
            g = make_valid(g)
        geom = shapely.geometry.mapping(g)
        if geom["type"] == "MultiPolygon":
            daudzi = [{"type": "Polygon", "coordinates": c} for c in geom["coordinates"]]
        elif geom["type"] == "MultiLineString":
            daudzi = [{"type": "LineString", "coordinates": c} for c in geom["coordinates"]]
        elif geom["type"] == "MultiPoint":
            daudzi = [{"type": "Point", "coordinates": c} for c in geom["coordinates"]]
        elif geom["type"] == "GeometryCollection":
            daudzi = [x for x in geom["geometries"] if x["type"] in ("Polygon", "LineString", "Point")]
        else:
            daudzi = [geom]
        nos = _shp_lauks(ier, _NOSAUKUMA_LAUKI)
        st_ = _shp_lauks(ier, _STATUSA_LAUKI)
        st_ = next((s for s in STATUSI if st_ and s.lower() == st_.lower()), None)
        for gm in daudzi:
            if gm["type"] not in ("Polygon", "LineString", "Point"):
                continue
            gm = {"type": gm["type"], "coordinates": _apalot(gm["coordinates"])}
            objekti.append(jauns_objekts(gm, nos or f"{pamatnosaukums} {len(objekti) + 1}", statuss=st_))
    if not objekti:
        raise ValueError("Shapefile nesatur nevienu laukumu, līniju vai punktu")
    return objekti


def nolasit_shp_zip(saturs: bytes, faila_nosaukums: str = "SHP.zip") -> list[dict]:
    """ZIP ar vienu vai vairākiem shapefile (katram — .shp, .dbf, .shx, .prj)."""
    import io  # noqa: PLC0415
    import os  # noqa: PLC0415
    import zipfile  # noqa: PLC0415
    grupas: dict[str, dict[str, bytes]] = {}
    with zipfile.ZipFile(io.BytesIO(saturs)) as z:
        for nos in z.namelist():
            stem, ext = os.path.splitext(nos)
            if ext.lower() in SHP_DALAS and not os.path.basename(nos).startswith("."):
                grupas.setdefault(stem, {})[ext.lower()] = z.read(nos)
    grupas = {k: v for k, v in grupas.items() if ".shp" in v}
    if not grupas:
        raise ValueError("ZIP failā nav shapefile (.shp)")
    objekti = []
    for stem, dalas in grupas.items():
        objekti += nolasit_shp(dalas, os.path.basename(stem))
    return objekti


def grupet_shp_failus(faili: list[tuple[str, bytes]]) -> tuple[dict[str, dict[str, bytes]], list[tuple[str, bytes]]]:
    """Atsevišķi augšupielādētas .shp/.dbf/.shx/.prj daļas -> {stem: {ext: baiti}}; pārējie faili atsevišķi."""
    import os  # noqa: PLC0415
    grupas: dict[str, dict[str, bytes]] = {}
    citi = []
    for nos, b in faili:
        stem, ext = os.path.splitext(nos)
        if ext.lower() in SHP_DALAS:
            grupas.setdefault(stem, {})[ext.lower()] = b
        else:
            citi.append((nos, b))
    return grupas, citi


# --- Sinhronizācija ar kartē zīmēto -----------------------------------------

def _apalot(c):
    if isinstance(c, (list, tuple)):
        return [_apalot(x) for x in c]
    return round(float(c), 6)


def apvienot_ar_zimejumiem(objekti: list[dict], zimejumi: list[dict]) -> tuple[list[dict], bool]:
    """Kartes zīmēšanas rīka pilnais stāvoklis (`all_drawings`) -> atjaunots objektu saraksts.

    Kartē esošajiem objektiem ir `properties.id`; jauni zīmējumi to nesatur.
    Objekti, kuru vairs nav zīmējumos, ir izdzēsti ar kartes dzēšanas rīku.
    Atgriež (jaunais saraksts, vai kaut kas mainījās).
    """
    pec_id = {o["id"]: o for o in objekti}
    jauni, redzeti, mainits = [], set(), False
    nakamais = len(objekti) + 1
    for z in zimejumi or []:
        g = z.get("geometry")
        if not g or g.get("type") not in ("Polygon", "LineString", "Point", "MultiPolygon"):
            continue
        g = {"type": g["type"], "coordinates": _apalot(g["coordinates"])}
        props = z.get("properties") or {}
        oid = props.get("id")
        statuss = props.get("statuss") if props.get("statuss") in STATUSI else None
        if oid in pec_id and oid not in redzeti:
            o = dict(pec_id[oid])
            if _apalot(o["geometry"]["coordinates"]) != g["coordinates"]:
                o["geometry"] = g
                mainits = True
            if statuss and statuss != o.get("statuss"):       # mainīts kartes izvēlnē
                o["statuss"] = statuss
                mainits = True
            if props.get("darbiba"):                         # piem., "sadalit" — izpilda skats
                o["darbiba"] = props["darbiba"]
                mainits = True
            jauni.append(o)
            redzeti.add(oid)
        else:
            veids = {"Polygon": "Laukums", "MultiPolygon": "Laukums",
                     "LineString": "Līnija", "Point": "Punkts"}[g["type"]]
            nos = props.get("nosaukums") or f"{veids} {nakamais}"   # piem., no nogabala klikšķa
            o = jauns_objekts(g, nos, statuss=statuss)
            if oid and oid not in pec_id:      # id piešķirts kartē (figūra jau ir uz kartes)
                o["id"] = str(oid)
            jauni.append(o)
            nakamais += 1
            mainits = True
    if len(redzeti) != len(objekti):
        mainits = True
    return jauni, mainits


# --- Analīze -----------------------------------------------------------------

def parklasanas(objekti: list[dict], min_m2: float = 1.0) -> list[tuple[str, str, float]]:
    """Laukumu pāri, kas pārklājas (id1, id2, m²)."""
    laukumi = [(o["id"], lks_geometrija(o["geometry"])) for o in objekti if ir_laukums(o)]
    rez = []
    for i in range(len(laukumi)):
        for j in range(i + 1, len(laukumi)):
            a = laukumi[i][1].intersection(laukumi[j][1]).area
            if a >= min_m2:
                rez.append((laukumi[i][0], laukumi[j][0], round(a, 1)))
    return rez


def kopplatiba_ha(objekti: list[dict]) -> float:
    """Apvienotā platība (pārklāšanās netiek skaitītas divreiz)."""
    g = [lks_geometrija(o["geometry"]) for o in objekti if ir_laukums(o)]
    return round(unary_union(g).area / 10_000, 4) if g else 0.0


def robezas(objekti: list[dict]) -> list[list[float]] | None:
    """[[lat_min, lon_min], [lat_max, lon_max]] kartes pietuvināšanai."""
    if not objekti:
        return None
    b = unary_union([shape(o["geometry"]) for o in objekti]).bounds
    return [[b[1], b[0]], [b[3], b[2]]]


def lks_uz_wgs(x: float, y: float) -> tuple[float, float]:
    lon, lat = _no_lks()(x, y)
    return lat, lon


# --- Eksports ----------------------------------------------------------------

def uz_geojson(objekti: list[dict], ar_merijumiem: bool = True) -> dict:
    features = []
    for o in objekti:
        p = {k: o.get(k) for k in ("id", "nosaukums", "statuss", "nogabals", "piezimes")}
        p["krasa"] = objekta_krasa(o)
        if ar_merijumiem:
            p.update(mervienibas(o["geometry"]))
        features.append({"type": "Feature", "geometry": o["geometry"], "properties": p})
    return {"type": "FeatureCollection", "features": features}


def _xml(s) -> str:
    return (str(s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def _kml_koord(c) -> str:
    return " ".join(f"{p[0]},{p[1]}" for p in c)


def uz_kml(objekti: list[dict], dokuments: str = "Cirsmas") -> str:
    stili, vietas = {}, []
    for o in objekti:
        krasa = objekta_krasa(o).lstrip("#")
        stils = "s" + krasa
        abgr = krasa[4:6] + krasa[2:4] + krasa[0:2]
        stili[stils] = (f'<Style id="{stils}"><LineStyle><color>ff{abgr}</color><width>2</width>'
                        f'</LineStyle><PolyStyle><color>59{abgr}</color></PolyStyle></Style>')
        g = o["geometry"]
        if g["type"] == "Polygon":
            ieksas = "".join(f"<innerBoundaryIs><LinearRing><coordinates>{_kml_koord(r)}"
                             f"</coordinates></LinearRing></innerBoundaryIs>" for r in g["coordinates"][1:])
            geom = (f"<Polygon><outerBoundaryIs><LinearRing><coordinates>"
                    f"{_kml_koord(g['coordinates'][0])}</coordinates></LinearRing></outerBoundaryIs>"
                    f"{ieksas}</Polygon>")
        elif g["type"] == "LineString":
            geom = f"<LineString><coordinates>{_kml_koord(g['coordinates'])}</coordinates></LineString>"
        elif g["type"] == "Point":
            geom = f"<Point><coordinates>{g['coordinates'][0]},{g['coordinates'][1]}</coordinates></Point>"
        else:
            continue
        m = mervienibas(g)
        dati = {"STATUSS": o.get("statuss"), "NOGABALS": o.get("nogabals"),
                "PLATIBA_HA": m["platiba_ha"] or None, "GARUMS_M": m["garums_m"],
                "COLOR": "#" + krasa}
        ext = "".join(f'<Data name="{k}"><value>{_xml(v)}</value></Data>'
                      for k, v in dati.items() if v not in (None, ""))
        vietas.append(f"<Placemark><name>{_xml(o['nosaukums'])}</name>"
                      f"<description>{_xml(o.get('piezimes'))}</description>"
                      f"<styleUrl>#{stils}</styleUrl><ExtendedData>{ext}</ExtendedData>{geom}</Placemark>")
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<kml xmlns="http://www.opengis.net/kml/2.2">'
            f"<Document><name>{_xml(dokuments)}</name>{''.join(stili.values())}{''.join(vietas)}"
            "</Document></kml>")


__all__ = [
    "LAUKUMA_STATUSI", "STATUSI", "apvienot_ar_zimejumiem", "grupet_shp_failus", "ir_laukums", "jauns_objekts",
    "kopplatiba_ha", "lks_geometrija", "lks_uz_wgs", "mervienibas", "nolasit_failu", "nolasit_geojson",
    "nolasit_kml", "nolasit_shp", "nolasit_shp_zip", "normalizet_statusu", "objekta_krasa", "parklasanas",
    "robezas", "sadalit_poligonu", "uz_geojson", "uz_kml", "wgs_geometrija",
]
