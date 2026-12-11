"""Failu nolasīšana: KML / KMZ / SHP (ZIP vai atsevišķi faili) / GeoJSON -> cirsmas LKS-92 TM.

KML: poligoni (ar caurumiem), MultiGeometry, līnijas un GPS trases (gx:Track) — nenoslēgtu līniju
noslēdz un brīdina; ja failā ir tikai punkti (piem., GPS virsotnes), kontūru veido no punktiem
to secībā. SHP: poligoni un noslēgtas līnijas; .prj nosaka sistēmu (LKS-92 abi varianti,
LKS-2020, WGS84, Web Mercator), bez .prj — pēc koordinātu vērtībām. DBF kodējums no .cpg vai
automātiski (UTF-8 / Windows-1257).
"""
from __future__ import annotations

import html
import io
import json
import math
import re
import struct
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass, field

from . import koordinatas as K

Gredzens = list[tuple[float, float]]
Poligons = list[Gredzens]          # [ārējais, caurums, ...]


@dataclass
class Cirsma:
    avots: str
    nosaukums: str
    atributi: dict
    dalas: list[Poligons]          # LKS-92 TM, gredzeni bez atkārtota beigu punkta
    bridinajumi: list[str] = field(default_factory=list)
    id: int = 0
    info: dict = field(default_factory=dict)   # kv, nog, kad, ipasums no atribūtiem / nosaukuma


@dataclass
class Avots:
    nosaukums: str
    ks: str | None = None
    minets: bool = False           # sistēma noteikta pēc koordinātām
    skaits: int = 0
    kluda: str | None = None


# ---------------------------------------------------------------- ģeometrijas palīgi

def gredzena_laukums(r: Gredzens) -> float:
    """Zīmēts laukums: > 0 — pretēji pulksteņrādītājam."""
    s = 0.0
    for i in range(len(r)):
        x1, y1 = r[i - 1]
        x2, y2 = r[i]
        s += x1 * y2 - x2 * y1
    return s / 2


def tirit_gredzenu(r: Gredzens, pielaide: float = 0.005) -> Gredzens:
    """Atmet secīgus dublikātus un atkārtoto beigu punktu."""
    o: Gredzens = []
    for p in r:
        if not o or math.hypot(p[0] - o[-1][0], p[1] - o[-1][1]) > pielaide:
            o.append((float(p[0]), float(p[1])))
    while len(o) > 1 and math.hypot(o[0][0] - o[-1][0], o[0][1] - o[-1][1]) <= pielaide:
        o.pop()
    return o


def punkts_gredzena(x: float, y: float, r: Gredzens) -> bool:
    iekšā = False
    j = len(r) - 1
    for i in range(len(r)):
        xi, yi = r[i]
        xj, yj = r[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            iekšā = not iekšā
        j = i
    return iekšā


def punkts_poligona(x: float, y: float, pl: Poligons) -> bool:
    return punkts_gredzena(x, y, pl[0]) and not any(punkts_gredzena(x, y, h) for h in pl[1:])


def robezas(gredzeni) -> tuple[float, float, float, float]:
    xs = [p[0] for r in gredzeni for p in r]
    ys = [p[1] for r in gredzeni for p in r]
    return min(xs), min(ys), max(xs), max(ys)


def grupet_gredzenus(gredzeni: list[Gredzens]) -> list[Poligons]:
    """SHP: pulksteņrādītāja virzienā — ārējais gredzens, pretēji — caurums."""
    arejie = [r for r in gredzeni if gredzena_laukums(r) <= 0]
    caurumi = [r for r in gredzeni if gredzena_laukums(r) > 0]
    if not arejie:
        return [[r] for r in caurumi]
    poli: list[Poligons] = [[r] for r in arejie]
    for h in caurumi:
        mitne = next((p for p in poli if punkts_gredzena(h[0][0], h[0][1], p[0])), None)
        if mitne:
            mitne.append(h)
        else:
            poli.append([h])
    return poli


# ---------------------------------------------------------------- atribūtu atpazīšana

_ATSLEGAS = {
    "kv": [r"^kv$", r"^kvart", r"^kv[_ .-]?(nr|num|no)$"],
    "nog": [r"^nog"],
    "kad": [r"^kad", r"kadastr"],
    "ipasums": [r"^(ipasums|īpašums|ipas_?nos|ipasuma_?nos|ipasum)"],
}


def _izvelēties(atr: dict, raksti: list[str]) -> str:
    for r in raksti:
        for k, v in atr.items():
            if re.search(r, str(k), re.I) and v not in (None, "", 0) and str(v).strip():
                v = str(v).strip()
                return v[:-2] if re.fullmatch(r"\d+\.0", v) else v
    return ""


def minet_no_teksta(s: str | None) -> dict:
    s = str(s or "")
    r: dict = {}
    m = re.search(r"(?<![\d.])(\d{1,4})\s*\.?\s*kv\.?\s*(?:nog\.?\s*)?(\d{1,3}(?:\s*[,;]\s*\d{1,3})*)", s, re.I)
    if m:                                                  # Kartes apzīmējums "3.kv. 12"
        r["kv"], r["nog"] = m.group(1), re.sub(r"\s*[;,]\s*", ", ", m.group(2))
    else:
        m = re.search(r"kv(?:art[āa]l[sa])?\.?\s*(?:nr\.?\s*)?(\d{1,4})", s, re.I)
        if m:
            r["kv"] = m.group(1)
        m = re.search(r"nog(?:abal[sia])?\.?\s*(?:nr\.?\s*)?(\d{1,3}(?:\s*[,;]\s*\d{1,3})*)", s, re.I)
        if m:
            r["nog"] = re.sub(r"\s*[;,]\s*", ", ", m.group(1))
        if not r:
            m = re.fullmatch(r"\s*(\d{1,4})\s*[-/]\s*(\d{1,3}(?:\s*,\s*\d{1,3})*)\s*", s)
            if m:
                r["kv"], r["nog"] = m.group(1), m.group(2)
    m = re.search(r"(?<!\d)(\d{11})(?!\d)", s)
    if m:
        r["kad"] = m.group(1)
    return r


def atributu_info(atr: dict, nosaukums: str) -> dict:
    g = {**minet_no_teksta(atr.get("description")), **minet_no_teksta(nosaukums)}
    return {
        "kv": _izvelēties(atr, _ATSLEGAS["kv"]) or g.get("kv", ""),
        "nog": _izvelēties(atr, _ATSLEGAS["nog"]) or g.get("nog", ""),
        "kad": re.sub(r"\s+", "", _izvelēties(atr, _ATSLEGAS["kad"])) or g.get("kad", ""),
        "ipasums": _izvelēties(atr, _ATSLEGAS["ipasums"]),
    }


# ---------------------------------------------------------------- KML

def _vards(el) -> str:
    return el.tag.rsplit("}", 1)[-1] if isinstance(el.tag, str) else ""


def _berni(el, nos: str) -> list:
    return [c for c in el if _vards(c) == nos]


def _visi(el, nos: str) -> list:
    return [c for c in el.iter() if _vards(c) == nos]


def _teksts(el) -> str:
    return (el.text or "").strip() if el is not None else ""


def _koord(s: str) -> list[tuple[float, float]]:
    s = re.sub(r"\s*,\s*", ",", s or "").strip()
    rez = []
    for t in s.split():
        d = t.split(",")
        try:
            if len(d) >= 2:
                rez.append((float(d[0]), float(d[1])))
        except ValueError:
            continue
    return rez


def nolasit_kml(teksts: str) -> dict:
    """-> {"ks": "geo", "vienumi": [{nosaukums, atributi, poligoni, linijas}], "punkti": [{nosaukums, punkti}]}"""
    try:
        root = ET.fromstring(teksts.encode("utf-8") if isinstance(teksts, str) else teksts)
    except ET.ParseError as e:
        raise ValueError(f"KML fails nav korekts XML ({e})") from None
    vienumi, punktu_grupas = [], {}
    vecaki = {c: p for p in root.iter() for c in p}
    for pm in _visi(root, "Placemark"):
        nos = _teksts(next(iter(_berni(pm, "name")), None))
        atr: dict = {}
        for d in _visi(pm, "Data"):
            if d.get("name"):
                atr[d.get("name")] = _teksts(next(iter(_berni(d, "value")), None))
        for d in _visi(pm, "SimpleData"):
            if d.get("name"):
                atr[d.get("name")] = (d.text or "").strip()
        apr = "".join(next(iter(_berni(pm, "description")), ET.Element("x")).itertext()).strip()
        if apr:      # ArcGIS u.c. atribūtus liek apraksta HTML tabulā
            for k, v in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>\s*<t[dh][^>]*>(.*?)</t[dh]>", apr, re.I | re.S):
                k = html.unescape(re.sub(r"<[^>]+>", "", k)).strip()
                if k and k not in atr:
                    atr[k] = html.unescape(re.sub(r"<[^>]+>", "", v)).strip()
            atr["description"] = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", apr)).split())
        poli, linijas, punkti = [], [], []

        def staigat(g):
            v = _vards(g)
            if v == "Polygon":
                ob = next(iter(_berni(g, "outerBoundaryIs")), None)
                arejs = _koord(_teksts(next(iter(_visi(ob, "coordinates")), None))) if ob is not None else []
                if len(arejs) >= 3:
                    caur = [_koord(_teksts(next(iter(_visi(ib, "coordinates")), None))) for ib in _berni(g, "innerBoundaryIs")]
                    poli.append([arejs] + [c for c in caur if len(c) >= 3])
            elif v in ("MultiGeometry", "MultiTrack"):
                for c in g:
                    staigat(c)
            elif v in ("LineString", "LinearRing"):
                linijas.append(_koord(_teksts(next(iter(_berni(g, "coordinates")), None))))
            elif v == "Track":
                pts = []
                for c in _berni(g, "coord"):
                    d = (c.text or "").split()
                    try:
                        pts.append((float(d[0]), float(d[1])))
                    except (ValueError, IndexError):
                        pass
                linijas.append(pts)
            elif v == "Point":
                c = _koord(_teksts(next(iter(_berni(g, "coordinates")), None)))
                if c:
                    punkti.append(c[0])

        for c in pm:
            staigat(c)
        if poli or linijas:
            vienumi.append({"nosaukums": nos, "atributi": atr, "poligoni": poli, "linijas": linijas})
        elif punkti:
            vec = vecaki.get(pm)
            gr = punktu_grupas.setdefault(id(vec), {"nosaukums": _teksts(next(iter(_berni(vec, "name")), None)) if vec is not None else "", "punkti": []})
            gr["punkti"].extend(punkti)
    return {"ks": "geo", "vienumi": vienumi, "punkti": [g for g in punktu_grupas.values() if len(g["punkti"]) >= 3]}


# ---------------------------------------------------------------- GeoJSON

def nolasit_geojson(teksts: str) -> dict:
    try:
        o = json.loads(teksts)
    except json.JSONDecodeError as e:
        raise ValueError(f"GeoJSON fails nav korekts JSON ({e})") from None
    if o.get("type") == "FeatureCollection":
        objekti = o.get("features") or []
    elif o.get("type") == "Feature":
        objekti = [o]
    else:
        objekti = [{"type": "Feature", "properties": {}, "geometry": o}]
    ks = None
    cn = ((o.get("crs") or {}).get("properties") or {}).get("name", "")
    if cn:
        ks = ("20" if "10306" in cn else "92" if "3059" in cn else "merc" if re.search("3857|900913", cn)
              else "geo" if re.search("4326|CRS84|4258", cn) else None)
    vienumi, punkti = [], []
    for f in objekti:
        g = (f or {}).get("geometry")
        if not g:
            continue
        atr = dict(f.get("properties") or {})
        nos = str(atr.get("name") or atr.get("Name") or atr.get("nosaukums") or "")
        poli, lin = [], []

        def staigat(g):
            c, t = g.get("coordinates"), g.get("type")
            if t == "Polygon":
                poli.append([[(p[0], p[1]) for p in r] for r in c])
            elif t == "MultiPolygon":
                poli.extend([[(p[0], p[1]) for p in r] for r in pl] for pl in c)
            elif t == "LineString":
                lin.append([(p[0], p[1]) for p in c])
            elif t == "MultiLineString":
                lin.extend([(p[0], p[1]) for p in ln] for ln in c)
            elif t == "Point":
                punkti.append((c[0], c[1]))
            elif t == "GeometryCollection":
                for gg in g.get("geometries") or []:
                    staigat(gg)

        staigat(g)
        if poli or lin:
            vienumi.append({"nosaukums": nos, "atributi": atr, "poligoni": poli, "linijas": lin})
    if not ks:
        p = (vienumi[0]["poligoni"][0][0][0] if vienumi and vienumi[0]["poligoni"]
             else vienumi[0]["linijas"][0][0] if vienumi else punkti[0] if punkti else None)
        ks = (K.ks_no_koordinatam(*p) if p else None) or "geo"
    return {"ks": ks, "vienumi": vienumi, "punkti": [{"nosaukums": "", "punkti": punkti}] if len(punkti) >= 3 else []}


# ---------------------------------------------------------------- SHP / DBF

def nolasit_shp(b: bytes) -> list[dict | None]:
    if len(b) < 100 or struct.unpack(">i", b[0:4])[0] != 9994:
        raise ValueError("bojāts .shp fails")
    rez: list[dict | None] = []
    p = 100
    while p + 12 <= len(b):
        garums = struct.unpack(">i", b[p + 4:p + 8])[0] * 2
        c = p + 8
        p = c + garums
        if c + 4 > len(b):
            break
        tips = struct.unpack("<i", b[c:c + 4])[0]
        bt = tips % 10
        if tips == 0:
            rez.append(None)
        elif bt == 1:
            rez.append({"veids": "punkti", "punkti": [struct.unpack("<2d", b[c + 4:c + 20])]})
        elif bt == 8:
            n = struct.unpack("<i", b[c + 36:c + 40])[0]
            rez.append({"veids": "punkti", "punkti": [struct.unpack("<2d", b[c + 40 + 16 * i:c + 56 + 16 * i]) for i in range(n)]})
        elif bt in (3, 5):
            nd, np_ = struct.unpack("<2i", b[c + 36:c + 44])
            dalas = list(struct.unpack(f"<{nd}i", b[c + 44:c + 44 + 4 * nd]))
            po = c + 44 + 4 * nd
            pts = [struct.unpack("<2d", b[po + 16 * i:po + 16 * i + 16]) for i in range(np_)]
            gred = [pts[s:(dalas[i + 1] if i + 1 < nd else np_)] for i, s in enumerate(dalas)]
            rez.append({"veids": "poligons" if bt == 5 else "linija", "gredzeni": gred})
        else:
            rez.append(None)
    return rez


def nolasit_dbf(b: bytes | None, cpg: str = "") -> list[dict]:
    if not b:
        return []
    nrec, hlen, rlen = struct.unpack("<IHH", b[4:12])
    lauki = []
    p = 32
    while p + 32 <= hlen and b[p] != 0x0D:
        nos = b[p:p + 11].split(b"\0")[0].decode("latin-1").strip()
        lauki.append((nos, chr(b[p + 11]), b[p + 16]))
        p += 32
    c = (cpg or "").strip().lower()
    kod = ("utf-8" if "utf" in c else "cp1257" if "1257" in c else "cp1252" if re.search(r"1252|8859-1\b|latin1", c)
           else "iso8859-13" if re.search("8859-13|baltic", c) else "cp866" if "866" in c else None)
    if not kod:
        try:
            b[hlen:hlen + nrec * rlen].decode("utf-8")
            kod = "utf-8"
        except UnicodeDecodeError:
            kod = "cp1257"
    rez = []
    for r in range(nrec):
        o = hlen + r * rlen + 1
        if o + rlen - 1 > len(b):
            break
        ier = {}
        for nos, tips, garums in lauki:
            v = b[o:o + garums].decode(kod, errors="replace").replace("\0", "").strip()
            if tips in "NF" and v:
                try:
                    v = float(v)
                    v = int(v) if v.is_integer() else v
                except ValueError:
                    pass
            ier[nos] = v
            o += garums
        rez.append(ier)
    return rez


# ---------------------------------------------------------------- kopā

def _uz_cirsmam(avots: str, dati: dict) -> list[Cirsma]:
    uz = K.uz_kanonisko(dati["ks"])
    konv = lambda r: tirit_gredzenu([uz(x, y) for x, y in r])  # noqa: E731
    rez: list[Cirsma] = []
    for v in dati["vienumi"]:
        br: list[str] = []
        dalas = [[r for r in map(konv, pl) if len(r) >= 3] for pl in v["poligoni"]]
        dalas = [pl for pl in dalas if pl and len(pl[0]) >= 3]
        for ln in v["linijas"]:
            neapstr = [uz(x, y) for x, y in ln]
            r = tirit_gredzenu(neapstr)
            if len(r) < 3:
                continue
            sprauga = math.hypot(neapstr[0][0] - neapstr[-1][0], neapstr[0][1] - neapstr[-1][1])
            if sprauga > 5:
                br.append(f"Robeža failā ir līnija, kas nav noslēgta (atstarpe {sprauga:.0f} m) — noslēgta automātiski, pārbaudi.")
            dalas.append([r])
        if not dalas:
            continue
        x0, y0, x1, y1 = robezas([r for pl in dalas for r in pl])
        if not (290_000 < x0 and x1 < 780_000 and 150_000 < y0 and y1 < 460_000):
            br.append("Koordinātas neatrodas Latvijā — pārbaudi faila koordinātu sistēmu.")
        rez.append(Cirsma(avots, v["nosaukums"] or "", v["atributi"] or {}, dalas, br))
    if not rez:
        for g in dati.get("punkti") or []:
            r = tirit_gredzenu([uz(x, y) for x, y in g["punkti"]])
            if len(r) >= 3:
                rez.append(Cirsma(avots, g["nosaukums"] or "Kontūra no punktiem", {}, [[r]],
                                  [f"Failā nav poligona — robeža izveidota no {len(r)} punktiem to secībā failā. "
                                   "Pārbaudi, vai secība ir pareiza."]))
    return rez


def nolasit_failus(faili: list[tuple[str, bytes]]) -> tuple[list[Cirsma], list[Avots]]:
    """[(nosaukums, baiti)] -> (cirsmas, avotu saraksts). ZIP un KMZ tiek atpakoti."""
    visi: dict[str, bytes] = {}
    for nos, b in faili:
        if re.search(r"\.zip$", nos, re.I):
            with zipfile.ZipFile(io.BytesIO(b)) as z:
                for n in z.namelist():
                    if not n.endswith("/") and "__MACOSX/" not in n:
                        visi[f"{nos}/{n}"] = z.read(n)
        elif re.search(r"\.kmz$", nos, re.I):
            with zipfile.ZipFile(io.BytesIO(b)) as z:
                kml = sorted((n for n in z.namelist() if n.lower().endswith(".kml")),
                             key=lambda n: not n.lower().endswith("doc.kml"))
                if not kml:
                    raise ValueError(f"{nos}: KMZ arhīvā nav KML faila")
                visi[nos] = z.read(kml[0])
        else:
            visi[nos] = b
    cirsmas: list[Cirsma] = []
    avoti: list[Avots] = []
    nosaukumi = list(visi)

    def blakus(baze: str, ext: str) -> bytes | None:
        k = next((n for n in nosaukumi if n.lower() == (baze + ext).lower()), None)
        return visi[k] if k else None

    for n in nosaukumi:
        iss = n.rsplit("/", 1)[-1]
        try:
            if re.search(r"\.(kml|kmz)$", n, re.I):
                d = nolasit_kml(visi[n].decode("utf-8-sig", errors="replace"))
            elif re.search(r"\.(geo)?json$", n, re.I):
                d = nolasit_geojson(visi[n].decode("utf-8-sig", errors="replace"))
            elif re.search(r"\.shp$", n, re.I):
                baze = n[:-4]
                ieraksti = nolasit_shp(visi[n])
                cpg, prj = blakus(baze, ".cpg"), blakus(baze, ".prj")
                atr = nolasit_dbf(blakus(baze, ".dbf"), cpg.decode("latin-1") if cpg else "")
                prj_t = prj.decode("latin-1") if prj else ""
                ks, minets = K.ks_no_prj(prj_t), False
                pirmais = next((r for r in ieraksti if r and r["veids"] != "punkti"), None) or next((r for r in ieraksti if r), None)
                if not ks and pirmais:
                    p0 = pirmais["gredzeni"][0][0] if "gredzeni" in pirmais else pirmais["punkti"][0]
                    ks, minets = K.ks_no_koordinatam(*p0), True
                if not ks:
                    raise ValueError("nezināma koordinātu sistēma .prj failā" if prj_t
                                     else "nav .prj faila, un koordinātu sistēmu nevar noteikt")
                vien, pts = [], []
                for i, r in enumerate(ieraksti):
                    if not r:
                        continue
                    a = atr[i] if i < len(atr) else {}
                    nm = str(a.get("name") or a.get("NAME") or a.get("Name") or a.get("nosaukums") or a.get("NOSAUKUMS") or "")
                    if r["veids"] == "poligons":
                        vien.append({"nosaukums": nm, "atributi": a, "poligoni": grupet_gredzenus(r["gredzeni"]), "linijas": []})
                    elif r["veids"] == "linija":
                        vien.append({"nosaukums": nm, "atributi": a, "poligoni": [], "linijas": r["gredzeni"]})
                    else:
                        pts.extend(r["punkti"])
                d = {"ks": ks, "vienumi": vien, "punkti": [{"nosaukums": iss[:-4], "punkti": pts}] if len(pts) >= 3 else []}
                c = _uz_cirsmam(iss, d)
                cirsmas += c
                avoti.append(Avots(iss, ks, minets, len(c)))
                continue
            else:
                continue
            c = _uz_cirsmam(iss, d)
            cirsmas += c
            avoti.append(Avots(iss, d["ks"], False, len(c)))
        except Exception as e:  # noqa: BLE001 — kļūdu parāda pie faila, pārējie faili tiek nolasīti
            avoti.append(Avots(iss, kluda=str(e)))
    for i, c in enumerate(cirsmas):
        c.id = i
        c.info = atributu_info(c.atributi, c.nosaukums)
    return cirsmas, avoti


def no_kartes_objektiem(objekti: list[dict]) -> list[Cirsma]:
    """Kartes sadaļas laukumi (GeoJSON WGS84) -> cirsmas. Neiekļauj ceļus, joslas un 'Neiekļaut'."""
    izlaist = {"Atdalošā josla", "Krautuve / ceļš", "Neiekļaut"}
    vien = []
    for o in objekti or []:
        g = o.get("geometry") or {}
        if o.get("statuss") in izlaist or g.get("type") not in ("Polygon", "MultiPolygon"):
            continue
        poli = ([g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"])
        atr = {"nogabals": o.get("nogabals") or "", "statuss": o.get("statuss") or ""}
        vien.append({"nosaukums": o.get("nosaukums") or "", "atributi": atr,
                     "poligoni": [[[(p[0], p[1]) for p in r] for r in pl] for pl in poli], "linijas": []})
    cirsmas = _uz_cirsmam("Karte", {"ks": "geo", "vienumi": vien, "punkti": []})
    for i, c in enumerate(cirsmas):
        c.id = i
        c.info = atributu_info({"description": c.atributi.get("nogabals", "")}, c.nosaukums)
    return cirsmas
