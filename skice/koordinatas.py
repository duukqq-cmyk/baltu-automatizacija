"""Koordinātu sistēmas un pārrēķini.

Kanoniskās koordinātas visā sadaļā ir LKS-92 / TM (EPSG:3059), tāpat kā Kartē.
LKS-2020 / TM (EPSG:10306) iegūst ar LĢIA oficiālo NTv2 pārrēķina virsmu
LKS92toLKS2020NTv2.gsb (2023-07-11), kas glabājas dati/lks/ — nav vajadzīgs internets.

Ģeogrāfiskās koordinātas (KML, GeoJSON) = WGS84 ≈ ETRS89, tāpat kā QGIS / ArcGIS / Kartē
(EPSG:4326 -> 3059 bez datuma nobīdes).
"""
from __future__ import annotations

import math
import os
from functools import lru_cache

from pyproj import Transformer

GSB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "dati", "lks",
                   "LKS92toLKS2020NTv2.gsb")
_TM = "+proj=tmerc +lat_0=0 +lon_0=24 +k=0.9996 +x_0=500000 +y_0=-6000000 +ellps=GRS80"

# kods -> nosaukums
KS = {
    "geo": "WGS84 (ģeogr.)",
    "merc": "Web Mercator",
    "92": "LKS-92 TM",
    "92fn0": "LKS-92 TM (FN 0)",
    "20": "LKS-2020 TM",
}
IZVADES_KS = {"92": "LKS-92 TM", "20": "LKS-2020 TM"}

# GDAL WKT1 ar EPSG kodu — QGIS un ArcGIS atpazīst
PRJ = {
    "92": 'PROJCS["LKS-92 / Latvia TM",GEOGCS["LKS-92",DATUM["Latvian_geodetic_coordinate_system_1992",'
          'SPHEROID["GRS 1980",6378137,298.257222101,AUTHORITY["EPSG","7019"]],AUTHORITY["EPSG","6661"]],'
          'PRIMEM["Greenwich",0,AUTHORITY["EPSG","8901"]],UNIT["degree",0.0174532925199433,AUTHORITY["EPSG","9122"]],'
          'AUTHORITY["EPSG","4661"]],PROJECTION["Transverse_Mercator"],PARAMETER["latitude_of_origin",0],'
          'PARAMETER["central_meridian",24],PARAMETER["scale_factor",0.9996],PARAMETER["false_easting",500000],'
          'PARAMETER["false_northing",-6000000],UNIT["metre",1,AUTHORITY["EPSG","9001"]],AUTHORITY["EPSG","3059"]]',
    "20": 'PROJCS["LKS-2020 / Latvia TM",GEOGCS["LKS-2020",DATUM["Latvian_coordinate_system_2020",'
          'SPHEROID["GRS 1980",6378137,298.257222101,AUTHORITY["EPSG","7019"]],AUTHORITY["EPSG","1356"]],'
          'PRIMEM["Greenwich",0,AUTHORITY["EPSG","8901"]],UNIT["degree",0.0174532925199433,AUTHORITY["EPSG","9122"]],'
          'AUTHORITY["EPSG","10305"]],PROJECTION["Transverse_Mercator"],PARAMETER["latitude_of_origin",0],'
          'PARAMETER["central_meridian",24],PARAMETER["scale_factor",0.9996],PARAMETER["false_easting",500000],'
          'PARAMETER["false_northing",-6000000],UNIT["metre",1,AUTHORITY["EPSG","9001"]],AUTHORITY["EPSG","10306"]]',
}


@lru_cache(maxsize=None)
def _geo_uz_92():
    return Transformer.from_crs(4326, 3059, always_xy=True)


@lru_cache(maxsize=None)
def _92_uz_20():
    # virsmu meklē pēc faila nosaukuma PROJ datu mapēs (ceļš ar atstarpēm PROJ virknē nestrādātu)
    from pyproj import datadir
    mape = os.path.dirname(GSB)
    if mape not in (datadir.get_data_dir() or "").split(os.pathsep):
        datadir.append_data_dir(mape)
    return Transformer.from_pipeline(
        f"+proj=pipeline +step +inv {_TM} +step +proj=hgridshift +grids={os.path.basename(GSB)} +step {_TM}")


def geo_uz_92(lon: float, lat: float) -> tuple[float, float]:
    return _geo_uz_92().transform(lon, lat)


def merc_uz_92(x: float, y: float) -> tuple[float, float]:
    r = 6378137.0
    return geo_uz_92(math.degrees(x / r), math.degrees(2 * math.atan(math.exp(y / r)) - math.pi / 2))


def lks92_uz_20(x: float, y: float) -> tuple[float, float]:
    """LKS-92 TM -> LKS-2020 TM (ārpus virsmas nobīde netiek pielietota)."""
    x2, y2 = _92_uz_20().transform(x, y)
    if not (math.isfinite(x2) and math.isfinite(y2)):
        return x, y
    return x2, y2


def lks20_uz_92(x: float, y: float) -> tuple[float, float]:
    x2, y2 = _92_uz_20().transform(x, y, direction="INVERSE")
    if not (math.isfinite(x2) and math.isfinite(y2)):
        return x, y
    return x2, y2


def uz_kanonisko(ks: str):
    """Funkcija (x, y) -> LKS-92 TM no dotās sistēmas."""
    return {
        "geo": geo_uz_92,
        "merc": merc_uz_92,
        "92": lambda x, y: (x, y),
        "92fn0": lambda x, y: (x, y - 6_000_000),
        "20": lks20_uz_92,
    }[ks]


def ks_no_prj(teksts: str | None) -> str | None:
    """Koordinātu sistēmas kods no .prj (WKT) teksta vai None, ja nav atpazīstama."""
    import re

    if not teksts:
        return None
    s = " ".join(teksts.split())
    if re.match(r"^(GEOGCS|GEOGCRS|GEODCRS)\b", s, re.I):
        return "geo"
    if re.search(r'Auxiliary_Sphere|Pseudo.?Mercator|"3857"|900913', s, re.I):
        return "merc"

    def par(nos):
        m = re.search(r'PARAMETER\[\s*"' + nos + r'"\s*,\s*(-?[\d.eE+]+)', s, re.I)
        return float(m.group(1)) if m else None

    fe, fn, cm, k = par("false_easting"), par("false_northing"), par("central_meridian"), par("scale_factor")
    if fe is None or fn is None or cm is None:
        return None
    if abs(fe - 500000) > 1 or abs(cm - 24) > 1e-6 or (k is not None and abs(k - 0.9996) > 1e-7):
        return None
    if re.search(r'2020|"1030[3-6]"', s):
        return "20" if abs(fn + 6_000_000) < 1 else None
    if abs(fn + 6_000_000) < 1:
        return "92"
    if abs(fn) < 1:
        return "92fn0"
    return None


def ks_no_koordinatam(x: float, y: float) -> str | None:
    """Minējums pēc koordinātu vērtībām (ja nav .prj)."""
    if abs(x) <= 180 and abs(y) <= 90:
        return "geo"
    if 250_000 < x < 800_000 and 100_000 < y < 500_000:
        return "92"
    if 250_000 < x < 800_000 and 6_100_000 < y < 6_500_000:
        return "92fn0"
    if 2_000_000 < abs(x) < 3_300_000 and 7_400_000 < y < 8_000_000:
        return "merc"
    return None


def lks92_uz_20_saraksts(punkti: list[tuple[float, float]]) -> tuple[list[tuple[float, float]], bool]:
    """Vairāki punkti LKS-92 -> LKS-2020. Otrā vērtība: vai kāds punkts bija ārpus virsmas."""
    t = _92_uz_20()
    rez, arpus = [], False
    for x, y in punkti:
        x2, y2 = t.transform(x, y)
        if math.isfinite(x2) and math.isfinite(y2):
            rez.append((x2, y2))
        else:
            rez.append((x, y))
            arpus = True
    return rez, arpus
