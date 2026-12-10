"""MZP (meža zemes plāns) attēls Excel aktam: ortofoto + kartē iezīmētās cirsmas.

Fons — LVM GEO ortofoto (WMS GetMap, LKS-92). Virsū: zemes vienības robeža, VMD nogabalu
robežas ar numuriem un iezīmētie laukumi to statusa krāsā (kailcirtes — sarkanā, kopšanas un
izlases cirtes — zilā, apaugums — pelēkā), leģenda, mērogs un ziemeļu virziens.
Ja ortofoto nav pieejams, zīmē uz gaiša fona (attēls joprojām derīgs aktam).
"""
from __future__ import annotations

import functools
import io
import json
import os

import shapely
from PIL import Image, ImageDraw, ImageFont

from .geometrija import STATUSI, ir_laukums, lks_geometrija
from .slani import ORTOFOTO, wms_getmap

_FONTI = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "dati", "fonti")
LEGENDA = [("Kailcirte", "Kailcirte"), ("Kailcirte pēc caurmēra", "Kailcirte pēc caurmēra"),
           ("Kopšanas cirte", "Kopšanas cirte"), ("Izlases cirte", "Izlases cirte"), ("Apaugums", "Apaugums"),
           ("Atdalošā josla", "Atdalošā josla")]
ZV_KRASA = (250, 204, 21)          # zemes vienības robeža — dzeltena (kā kartē)


def _fonts(izmers: int, trekns: bool = False):
    try:
        return ImageFont.truetype(os.path.join(_FONTI, "DejaVuSans-Bold.ttf" if trekns else "DejaVuSans.ttf"),
                                  izmers)
    except OSError:
        return ImageFont.load_default()


def _rgb(hex_: str) -> tuple[int, int, int]:
    h = hex_.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def aploksne(objekti: list[dict], zv_geometrijas: list[dict] | None, attieciba: float,
             min_m: float = 300.0) -> tuple[float, float, float, float]:
    """Skata robežas LKS-92: iezīmētās cirsmas (+ zemes vienība, ja tā nav daudzkārt lielāka) ar rezervi."""
    cirsmas = [lks_geometrija(o["geometry"]) for o in objekti if ir_laukums(o)]
    if not cirsmas:
        raise ValueError("Nav iezīmētu laukumu")
    g = shapely.union_all(cirsmas)
    minx, miny, maxx, maxy = g.bounds
    zv = [lks_geometrija(z) for z in (zv_geometrijas or [])]
    if zv:
        zb = shapely.union_all(zv).bounds
        cirsmu = max(maxx - minx, maxy - miny, 1)
        if max(zb[2] - zb[0], zb[3] - zb[1]) <= 4 * max(cirsmu, min_m):
            minx, miny, maxx, maxy = min(minx, zb[0]), min(miny, zb[1]), max(maxx, zb[2]), max(maxy, zb[3])
    w, h = maxx - minx, maxy - miny
    rezerve = max(40.0, 0.12 * max(w, h))
    w, h = max(w + 2 * rezerve, min_m), max(h + 2 * rezerve, min_m)
    if w / h < attieciba:
        w = h * attieciba
    else:
        h = w / attieciba
    cx, cy = (minx + maxx) / 2, (miny + maxy) / 2
    return cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2


def mzp_attels(objekti: list[dict], nogabalu_robezas: dict[str, dict] | None = None,
               zv_geometrijas: list[dict] | None = None, platums: int = 1294, augstums: int = 1182,
               fons: bytes | None = None, ieladet_fonu: bool = True) -> tuple[bytes, bool]:
    """(PNG baiti, vai ir ortofoto). `fons` — gatavs fona attēls (testiem / kešam)."""
    bbox = aploksne(objekti, zv_geometrijas, platums / augstums)
    minx, miny, maxx, maxy = bbox
    sx, sy = platums / (maxx - minx), augstums / (maxy - miny)
    ir_orto = False
    if fons is None and ieladet_fonu:
        try:
            fons = wms_getmap(ORTOFOTO, bbox, platums, augstums)
        except Exception:  # noqa: BLE001 — bez ortofoto zīmē uz gaiša fona
            fons = None
    if fons:
        try:
            img = Image.open(io.BytesIO(fons)).convert("RGBA").resize((platums, augstums))
            ir_orto = True
        except Exception:  # noqa: BLE001
            img = None
    if not ir_orto:
        img = Image.new("RGBA", (platums, augstums), (236, 240, 233, 255))
    virsa = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(virsa)

    def pt(x, y):
        return (x - minx) * sx, (maxy - y) * sy

    def poligoni(g):
        return [p for p in getattr(g, "geoms", [g]) if p.geom_type == "Polygon"]

    def kontura(g, krasa, biezums, aizpildit=None):
        for p in poligoni(g):
            ar = [pt(x, y) for x, y, *_ in p.exterior.coords]
            if aizpildit:
                d.polygon(ar, fill=aizpildit)
            d.line(ar + [ar[0]], fill=krasa, width=biezums, joint="curve")

    # Nogabalu robežas un numuri (uz ortofoto — baltas, uz gaiša rezerves fona — pelēkas)
    nog = {k: lks_geometrija(g) for k, g in (nogabalu_robezas or {}).items()}
    for g in nog.values():
        kontura(g, (255, 255, 255, 210) if ir_orto else (120, 120, 120, 200), 2)
    # Zemes vienība
    for z in zv_geometrijas or []:
        kontura(lks_geometrija(z), ZV_KRASA + (255,), 4)
    # Iezīmētie laukumi
    for o in objekti:
        if not ir_laukums(o):
            continue
        r = _rgb(STATUSI.get(o.get("statuss"), STATUSI["Cits"]))
        kontura(lks_geometrija(o["geometry"]), r + (255,), 5, aizpildit=r + (70,))
    img = Image.alpha_composite(img, virsa)
    d = ImageDraw.Draw(img)

    f_nog = _fonts(max(15, platums // 70), trekns=True)
    for apz, g in nog.items():
        c = g.representative_point()
        x, y = pt(c.x, c.y)
        if 0 <= x <= platums and 0 <= y <= augstums:
            d.text((x, y), apz.split(" ")[-1], font=f_nog, fill="white", anchor="mm",
                   stroke_width=3, stroke_fill="black")
    # Laukumi bez nogabala — to nosaukums
    for o in objekti:
        if ir_laukums(o) and nog and not any(lks_geometrija(o["geometry"]).intersects(g) for g in nog.values()):
            c = lks_geometrija(o["geometry"]).representative_point()
            d.text(pt(c.x, c.y), o["nosaukums"], font=f_nog, fill="white", anchor="mm",
                   stroke_width=3, stroke_fill="black")

    _legenda(d, {o.get("statuss") for o in objekti if ir_laukums(o)}, platums, augstums)
    _merogs(d, sx, platums, augstums)
    _ziemeli(d, platums)
    f_attr = _fonts(max(11, platums // 110))
    d.text((platums - 8, augstums - 6), "© LVM GEO, LĢIA, VMD" + ("" if ir_orto else " · ortofoto nav pieejams"),
           font=f_attr, fill="white", anchor="rd", stroke_width=2, stroke_fill="black")
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="PNG", optimize=True)
    return buf.getvalue(), ir_orto


def _legenda(d: ImageDraw.ImageDraw, statusi: set, platums: int, augstums: int) -> None:
    rindas = [(nos, STATUSI[s]) for s, nos in LEGENDA if s in statusi]
    if not rindas:
        return
    f = _fonts(max(14, platums // 75))
    rinda_h = int(f.size * 1.55)
    kvadr = int(f.size * 1.0)
    w = max(d.textlength(n, font=f) for n, _ in rindas) + kvadr + 30
    h = rinda_h * len(rindas) + 14
    x0, y0 = 12, augstums - h - 12
    d.rounded_rectangle([x0, y0, x0 + w, y0 + h], radius=8, fill=(255, 255, 255, 225))
    for i, (nos, krasa) in enumerate(rindas):
        y = y0 + 8 + i * rinda_h
        d.rectangle([x0 + 10, y + 2, x0 + 10 + kvadr, y + 2 + kvadr], fill=_rgb(krasa), outline=(40, 40, 40))
        d.text((x0 + 18 + kvadr, y + 2 + kvadr / 2), nos, font=f, fill=(20, 20, 20), anchor="lm")


def _merogs(d: ImageDraw.ImageDraw, sx: float, platums: int, augstums: int) -> None:
    """Mērogjosla (apaļš garums ~ 1/5 no attēla platuma)."""
    merkis_m = platums / sx / 5
    soli = [10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000, 5000]
    m = max([s for s in soli if s <= merkis_m] or [soli[0]])
    px = m * sx
    f = _fonts(max(13, platums // 85), trekns=True)
    x1, y = platums - 24, augstums - 44
    x0 = x1 - px
    d.rectangle([x0 - 8, y - 26, x1 + 8, y + 10], fill=(255, 255, 255, 220))
    d.line([(x0, y), (x1, y)], fill="black", width=4)
    for x in (x0, x1):
        d.line([(x, y - 8), (x, y + 4)], fill="black", width=3)
    d.text(((x0 + x1) / 2, y - 6), f"{m} m" if m < 1000 else f"{m / 1000:g} km", font=f, fill="black", anchor="mb")


def _ziemeli(d: ImageDraw.ImageDraw, platums: int) -> None:
    f = _fonts(max(16, platums // 60), trekns=True)
    x, y = platums - 34, 22
    d.polygon([(x, y), (x - 11, y + 28), (x, y + 21), (x + 11, y + 28)], fill="white", outline="black")
    d.text((x, y + 32), "N", font=f, fill="white", anchor="mt", stroke_width=3, stroke_fill="black")


@functools.lru_cache(maxsize=1)
def _mzp_izmers() -> tuple[int, int]:
    from cirsma.akts import mzp_izmers_veidnei  # noqa: PLC0415
    w, h = mzp_izmers_veidnei()
    return w * 2, h * 2          # 2× — asāks drukā


_KESS: dict[str, bytes] = {}


def mzp_png_kesots(ievade_json: str) -> bytes | None:
    """MZP attēls Excel aktam no JSON {"o": objekti, "r": nogabalu robežas, "z": ZV ģeometrijas}.

    Attēli ar ortofoto tiek kešoti (tas pats zīmējums netiek lejupielādēts atkārtoti);
    bez ortofoto — netiek (nākamreiz mēģinās vēlreiz)."""
    if ievade_json in _KESS:
        return _KESS[ievade_json]
    d = json.loads(ievade_json)
    if not any(ir_laukums(o) for o in d.get("o") or []):
        return None
    w, h = _mzp_izmers()
    png, ir_orto = mzp_attels(d["o"], d.get("r"), d.get("z"), platums=w, augstums=h)
    if ir_orto:
        if len(_KESS) > 20:
            _KESS.clear()
        _KESS[ievade_json] = png
    return png
