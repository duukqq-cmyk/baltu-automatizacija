"""Fona karte skicei no LVM GEO WMS (tie paši slāņi, kas Kartē — karte/slani.py).

Pieprasa GetMap EPSG:3059 (LKS-92) tieši kartes laukumam; ja skice ir LKS-2020, laukumu nobīda
uz LKS-92 (≈ 10 cm). Ja tiešs savienojums neizdodas un iestatīts VZD_PROXY, mēģina caur to.
"""
from __future__ import annotations

import io
import os
import urllib.parse
import urllib.request

from PIL import Image, ImageOps

from karte.slani import PAMATKARTES, PARKLAJUMI

from . import koordinatas as K

DPI = 200
# izvēlne -> slānis (no Kartes slāņiem)
PAMATI = {"Ortofoto": PAMATKARTES["Ortofoto (jaunākais)"], "Topogrāfiskā karte": PAMATKARTES["Topogrāfiskā karte 1:10 000"]}
VIRSU = {"Kadastra robežas": PARKLAJUMI["Kadastra karte"], "VMD nogabali": PARKLAJUMI["Mežaudžu plāns (VMD nogabali)"]}


def getmap_url(slanis, bbox92: tuple[float, float, float, float], w: int, h: int, caurspidigs: bool) -> str:
    q = {"SERVICE": "WMS", "VERSION": "1.1.1", "REQUEST": "GetMap", "LAYERS": slanis.wms_slanis, "STYLES": "",
         "SRS": "EPSG:3059", "BBOX": ",".join(f"{v:.2f}" for v in bbox92), "WIDTH": w, "HEIGHT": h,
         "FORMAT": "image/png" if caurspidigs else slanis.formats, "TRANSPARENT": "TRUE" if caurspidigs else "FALSE"}
    return slanis.url + ("&" if "?" in slanis.url else "?") + urllib.parse.urlencode(q)


def _lejupielade(url: str, timeout: float = 25) -> bytes:
    kluda = None
    proxy = os.environ.get("VZD_PROXY", "").strip()
    for p in [None] + ([proxy] if proxy else []):
        h = [urllib.request.ProxyHandler({"http": p, "https": p})] if p else []
        try:
            with urllib.request.build_opener(*h).open(url, timeout=timeout) as r:
                ct = r.headers.get("Content-Type", "")
                b = r.read()
            if "image" not in ct:
                raise OSError("serveris neatgrieza attēlu: " + b[:160].decode("utf-8", "replace"))
            return b
        except Exception as e:  # noqa: BLE001
            kluda = e
    detala = str(getattr(kluda, "reason", "") or kluda)[:120]
    raise OSError(f"LVM GEO serveris neatbildēja — skice veidota bez fona ({detala})")


def fona_attels(bbox: tuple[float, float, float, float], ks: str, platums_mm: float, augstums_mm: float,
                pamats: str | None, virsu: tuple[str, ...] = (), intensitate: int = 100, peleks: bool = False) -> Image.Image | None:
    """Kartes laukuma attēls vai None (ja nav izvēlēts neviens slānis)."""
    if not pamats and not virsu:
        return None
    x0, y0, x1, y1 = bbox
    if ks == "20":
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        qx, qy = K.lks20_uz_92(cx, cy)
        dx, dy = qx - cx, qy - cy
        x0, x1, y0, y1 = x0 + dx, x1 + dx, y0 + dy, y1 + dy
    w, h = round(platums_mm / 25.4 * DPI), round(augstums_mm / 25.4 * DPI)
    attels = Image.new("RGB", (w, h), "white")
    slani = ([(PAMATI[pamats], False)] if pamats else []) + [(VIRSU[v], True) for v in virsu]
    for s, caur in slani:
        im = Image.open(io.BytesIO(_lejupielade(getmap_url(s, (x0, y0, x1, y1), w, h, caur)))).convert("RGBA")
        if im.size != (w, h):
            im = im.resize((w, h))
        attels.paste(im, (0, 0), im)
    if peleks:
        attels = ImageOps.grayscale(attels).convert("RGB")
    if intensitate < 100:
        attels = Image.blend(Image.new("RGB", (w, h), "white"), attels, intensitate / 100)
    return attels
