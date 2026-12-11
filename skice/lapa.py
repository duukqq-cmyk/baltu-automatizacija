"""Cirsmas skices lapa (A4, mm, y uz leju): izkārtojums un zīmēšanas operāciju saraksts.

Operācijas renderē skice/pdf.py (PDF) un skice/svg.py (priekšskatījums), tāpēc abi izskatās vienādi.
Teksta platumus mēra ar tiem pašiem DejaVu fontiem, ko iegulda PDF.
"""
from __future__ import annotations

import math
import os
import re
from dataclasses import dataclass, field
from datetime import date
from functools import lru_cache

from fpdf import FPDF

from .geometrija import Apstradata, Iestatijumi, Virsotne, apstradat
from .ievade import Cirsma, punkts_poligona, robezas

PT = 25.4 / 72                     # 1 pt mm
FONTI = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "dati", "fonti")
CAP = 1493 / 2048                  # DejaVu Sans lielo burtu augstums / em

RAMIS = (20.0, 10.0, 200.0, 287.0)       # x0, y0, x1, y1
TABULA_KOL = (8.0, 20.5, 20.5)
TABULA_W = sum(TABULA_KOL)
MEROGI = (2000, 5000, 10000, 25000, 50000)

FORMAS_LAUKI = ("ipasums", "kad", "datums", "adrese", "virsm", "mezn", "kv", "nog", "cv", "piez", "cert")
APLIECINAJUMS = ("Apliecinu, ka cirsmas robeža apvidū ir zināma un zemes vienības robežzīmes un robežstigas "
                 "apvidū ir ierīkotas un uzturētas atbilstoši normatīvajiem aktiem par zemes kadastrālo "
                 "uzmērīšanu.")


@lru_cache(maxsize=1)
def _mertajs() -> FPDF:
    p = FPDF(unit="mm")
    p.add_font("DejaVu", "", os.path.join(FONTI, "DejaVuSans.ttf"))
    p.add_font("DejaVu", "B", os.path.join(FONTI, "DejaVuSans-Bold.ttf"))
    return p


@lru_cache(maxsize=4096)
def teksta_platums(s: str, pt: float, bold: bool = False) -> float:
    """Teksta platums mm."""
    p = _mertajs()
    p.set_font("DejaVu", "B" if bold else "", pt)
    return p.get_string_width(s)


def aplauzt(teksts: str, pt: float, max_w: float, bold: bool = False) -> list[str]:
    rindas, cur = [], ""
    for v in str(teksts).split():
        t = f"{cur} {v}" if cur else v
        if teksta_platums(t, pt, bold) > max_w and cur:
            rindas.append(cur)
            cur = v
        else:
            cur = t
    if cur:
        rindas.append(cur)
    return rindas


def nog_teksts(nog: str) -> str:
    d = [s.rstrip(".").strip() for s in re.split(r"[,;]+|\s+", str(nog or "")) if s.strip(" .")]
    return (("nogabali " if len(d) > 1 else "nogabals ") + ", ".join(d)) if d else ""


def ar_galotni(s: str, galotne: str) -> str:
    if not s:
        return ""
    return s if re.search(galotne[:-1], s, re.I) else f"{s} {galotne}"


def datums_lv(iso: str | date | None) -> str:
    if isinstance(iso, date):
        return f"{iso:%d.%m.%Y}."
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", str(iso or ""))
    return f"{m[3]}.{m[2]}.{m[1]}." if m else ""


def koord(v: float) -> str:
    return f"{v:.2f}".replace(".", ",")


def ha(v: float) -> str:
    return f"{v:.2f}".replace(".", ",")


# ------------------------------------------------------------------ zīmēšanas operācijas

class Ops(list):
    def cels(self, gredzeni, *, stroke=None, fill=None, lw=0.25, close=True, join="miter"):
        self.append({"t": "path", "rings": gredzeni, "stroke": stroke, "fill": fill, "lw": lw, "close": close,
                     "join": join})

    def linija(self, punkti, **kw):
        self.cels([punkti], close=False, **kw)

    def taisnst(self, x, y, w, h, **kw):
        self.cels([[(x, y), (x + w, y), (x + w, y + h), (x, y + h)]], **kw)

    def aplis(self, x, y, r, *, stroke=None, fill=None, lw=0.2):
        self.append({"t": "circle", "x": x, "y": y, "r": r, "stroke": stroke, "fill": fill, "lw": lw})

    def teksts(self, s, x, y, *, pt=10.0, bold=False, align="l", color="#000000", halo=0.0) -> float:
        """y — bāzes līnija; align l/c/r attiecībā pret x. Atgriež platumu mm."""
        s = str(s)
        if not s:
            return 0.0
        w = teksta_platums(s, pt, bold)
        self.append({"t": "text", "s": s, "x": x, "y": y, "pt": pt, "bold": bold, "align": align, "w": w,
                     "color": color, "halo": halo})
        return w

    def klips(self, x0, y0, x1, y1):
        self.append({"t": "clip", "r": (x0, y0, x1, y1)})

    def bez_klipa(self):
        self.append({"t": "unclip"})

    def attels(self, attels, x, y, w, h):
        self.append({"t": "image", "img": attels, "x": x, "y": y, "w": w, "h": h})


# ------------------------------------------------------------------ izkārtojums

@dataclass
class Izkartojums:
    cirsma: Cirsma
    forma: dict
    iest: Iestatijumi
    g: Apstradata
    merogs: int
    karte: tuple[float, float, float, float]          # kartes laukums mm
    centrs: tuple[float, float]                        # kartes centrs metros
    galva: list[dict]
    virsraksts_y: float
    merogs_y: float
    tabula_y: float
    rindas_augstums: float
    rindas_bloka: int
    bloki: int
    lapa1: int
    piezimes: list[str]
    piezimes_y: float
    bridinajumi: list[str] = field(default_factory=list)

    @property
    def k(self) -> float:
        return 1000 / self.merogs

    def T(self, x: float, y: float) -> tuple[float, float]:
        (x0, y0, x1, y1), (gx, gy) = self.karte, self.centrs
        return (x0 + x1) / 2 + (x - gx) * self.k, (y0 + y1) / 2 - (y - gy) * self.k

    def Tinv(self, X: float, Y: float) -> tuple[float, float]:
        (x0, y0, x1, y1), (gx, gy) = self.karte, self.centrs
        return gx + (X - (x0 + x1) / 2) / self.k, gy - (Y - (y0 + y1) / 2) / self.k

    def kartes_bbox(self) -> tuple[float, float, float, float]:
        """Kartes laukuma robežas metros (minx, miny, maxx, maxy) izvēlētajā sistēmā."""
        x0, y0, x1, y1 = self.karte
        a, b = self.Tinv(x0, y1), self.Tinv(x1, y0)
        return a[0], a[1], b[0], b[1]


def izkartot(c: Cirsma, forma: dict, iest: Iestatijumi) -> Izkartojums:
    g = apstradat(c, iest)
    platiba = g.platiba_ha
    br = list(g.bridinajumi)
    kad = re.sub(r"\s+", "", str(forma.get("kad") or ""))
    if kad and not re.fullmatch(r"\d{11}", kad):
        br.append("Kadastra apzīmējumā parasti ir 11 cipari — pārbaudi.")
    # --- virsraksts
    galva, y = [], 19.0
    if forma.get("adrese"):
        for r in aplauzt(forma["adrese"], 10.5, 118):
            galva.append({"s": r, "y": y, "pt": 10.5})
            y += 5.3
        y += 2.2
    if forma.get("ipasums"):
        for r in aplauzt(forma["ipasums"], 12.5, 118, True):
            galva.append({"s": r, "y": y, "pt": 12.5, "bold": True})
            y += 6.2
        y += 0.8
    org = " ".join(filter(None, [ar_galotni(forma.get("virsm", ""), "virsmežniecība"),
                                 ar_galotni(forma.get("mezn", ""), "mežniecība")]))
    for r in aplauzt(org, 10.5, 118):
        galva.append({"s": r, "y": y, "pt": 10.5})
        y += 5.3
    kvn = ", ".join(filter(None, [f"kvartāls {str(forma['kv']).rstrip('.')}" if forma.get("kv") else "",
                                  nog_teksts(forma.get("nog", ""))]))
    rinda = (kvn[0].upper() + kvn[1:] + ", cirsmas" if kvn else "Cirsmas") + f" platība {ha(platiba)} ha"
    galva.append({"s": rinda, "y": y, "pt": 10.5})
    y += 5.3
    if kad:
        galva.append({"s": f"Kadastra apzīmējums {kad}", "y": y, "pt": 10.5})
        y += 5.3
    y = max(y + 4.5, 50.0)
    virsraksts_y, merogs_y = y, y + 6.2
    galvas_beigas = merogs_y + 3.5
    # --- piezīmes apakšā
    piez = []
    if forma.get("cv"):
        piez += aplauzt("Cirtes veids: " + forma["cv"], 10, 164)
    if forma.get("piez"):
        piez += aplauzt("Piezīmes: " + forma["piez"], 10, 164)
    if forma.get("cert"):
        piez += aplauzt(forma["cert"], 10, 164)
    piezimes_y = RAMIS[3] - 6 - 17 - len(piez) * 5
    kartes_apaksa = piezimes_y - (13 if iest.merogjosla else 6)
    # --- tabula
    tab_y = galvas_beigas + 4
    vieta = kartes_apaksa - tab_y - 9
    nv = len(g.virsotnes)
    rh = 4.6
    rindas = int(vieta // rh) - 1
    if nv > rindas:
        rh = 4.0
        rindas = int(vieta // rh) - 1
    bx0, by0, bx1, by1 = robezas([r for pl in g.dalas for r in pl])

    def karte_ar(bloki):
        return (28 + bloki * TABULA_W + (bloki - 1) * 4 + 7, galvas_beigas + 1, RAMIS[2] - 4, kartes_apaksa)

    def ietilpst(K, N):
        k = 1000 / N
        return (bx1 - bx0) * k + 10 <= K[2] - K[0] and (by1 - by0) * k + 10 <= K[3] - K[1]

    def izvelet_merogu(K):
        if iest.merogs != "auto":
            N = int(iest.merogs)
            return N, ietilpst(K, N), None
        bazes = 5000 if platiba <= 1 else 10000
        for N in [m for m in MEROGI if m >= bazes]:
            if ietilpst(K, N):
                return N, True, (bazes if N != bazes else None)
        return 50000, False, bazes

    bloki, K = 1, karte_ar(1)
    N, ok, baze = izvelet_merogu(K)
    if nv > rindas:
        K2 = karte_ar(2)
        N2, ok2, baze2 = izvelet_merogu(K2)
        if ok2 and N2 == N:
            bloki, K, N, ok, baze = 2, K2, N2, ok2, baze2
    lapa1 = min(nv, bloki * rindas)
    if not ok:
        br.append(f"Cirsma mērogā 1:{N} neietilpst kartes laukumā — izvēlies sīkāku mērogu.")
    elif baze:
        br.append(f"Mērogā 1:{baze} cirsma neietilpst lapā — izmantots 1:{N}.")
    if nv > lapa1:
        br.append(f"Koordinātu tabula turpinās nākamajā lapā ({nv - lapa1} virsotnes).")
    return Izkartojums(c, forma, iest, g, N, K, ((bx0 + bx1) / 2, (by0 + by1) / 2), galva, virsraksts_y, merogs_y,
                       tab_y, rh, rindas, bloki, lapa1, piez, piezimes_y, br)


# ------------------------------------------------------------------ zīmēšana

def _ziemelu_bulta(o: Ops, cx: float, cy: float) -> None:
    gals, lb, robs, kb = (cx, cy - 9), (cx + 4.4, cy + 7), (cx, cy + 3.2), (cx - 4.4, cy + 7)
    o.cels([[gals, robs, kb]], fill="#000000")
    o.cels([[gals, lb, robs]], fill="#ffffff")
    o.cels([[gals, lb, robs, kb]], stroke="#000000", lw=0.35)
    o.teksts("Z", cx, cy - 11, pt=11, bold=True, align="c")


def _tabula(o: Ops, virsotnes: list[Virsotne], x: float, y: float, rh: float, asis: str) -> float:
    n = len(virsotnes) + 1
    pt = 7.5 if rh >= 4.5 else 6.8
    cap = CAP * pt * PT
    o.taisnst(x, y, TABULA_W, n * rh, stroke="#000000", lw=0.3)
    for r in range(1, n):
        o.linija([(x, y + r * rh), (x + TABULA_W, y + r * rh)], stroke="#000000", lw=0.3 if r == 1 else 0.15)
    xx = x
    for c in range(2):
        xx += TABULA_KOL[c]
        o.linija([(xx, y), (xx, y + n * rh)], stroke="#000000", lw=0.2)
    by = lambda r: y + (r + 0.5) * rh + cap / 2  # noqa: E731
    cx = (x + TABULA_KOL[0] / 2, x + TABULA_KOL[0] + TABULA_KOL[1] / 2, x + TABULA_W - TABULA_KOL[2] / 2)
    for t, c in zip(("Nr.", "X", "Y"), cx):
        o.teksts(t, c, by(0), pt=pt, bold=True, align="c")
    for i, v in enumerate(virsotnes, 1):
        X, Y = (v.y, v.x) if asis == "ne" else (v.x, v.y)
        o.teksts(str(v.nr), cx[0], by(i), pt=pt, align="c")
        o.teksts(koord(X), x + TABULA_KOL[0] + TABULA_KOL[1] - 1.3, by(i), pt=pt, align="r")
        o.teksts(koord(Y), x + TABULA_W - 1.3, by(i), pt=pt, align="r")
    return y + n * rh


def _ks_paraksts(o: Ops, x: float, y: float, iest: Iestatijumi) -> None:
    o.teksts("Koordinātu sistēma: " + ("LKS-2020 TM" if iest.ks == "20" else "LKS-92 TM"), x, y, pt=6.8)
    o.teksts("X – ziemeļu, Y – austrumu koordināta" if iest.asis == "ne" else "X – austrumu, Y – ziemeļu koordināta",
             x, y + 3.2, pt=6.3, color="#333333")


def _seg_taisnst(a, b, r) -> bool:
    t0, t1 = 0.0, 1.0
    dx, dy = b[0] - a[0], b[1] - a[1]
    for p, q in ((-dx, a[0] - r[0]), (dx, r[2] - a[0]), (-dy, a[1] - r[1]), (dy, r[3] - a[1])):
        if p == 0:
            if q < 0:
                return False
            continue
        t = q / p
        if p < 0:
            if t > t1:
                return False
            t0 = max(t0, t)
        else:
            if t < t0:
                return False
            t1 = min(t1, t)
    return True


def izvietot_numurus(punkti, segmenti, poligoni, robeza, pt: float = 8.0, centrs=(0.0, 0.0)):
    """Virsotņu numuru novietojums: prom no centra, nepārklājot citus numurus, punktus un robežu."""
    h = CAP * pt * PT + 0.5
    novietoti, rez = [], []
    ov = lambda a, c: a[0] < c[2] and a[2] > c[0] and a[1] < c[3] and a[3] > c[1]  # noqa: E731
    zimes = [(x - 1, y - 1, x + 1, y + 1) for x, y, _ in punkti]
    for x, y, t in punkti:
        w = teksta_platums(t, pt) + 0.4
        bazes = math.atan2(y - centrs[1], x - centrs[0])
        if abs(x - centrs[0]) < 1e-6 and abs(y - centrs[1]) < 1e-6:
            bazes = -math.pi / 4
        lab, lab_s = None, math.inf
        for di, att in enumerate((1.3, 2.1, 3.2, 4.6, 6.2)):
            for s in range(24):
                nob = 0 if s == 0 else math.ceil(s / 2) * (math.pi / 12) * (1 if s % 2 else -1)
                ca, sa = math.cos(bazes + nob), math.sin(bazes + nob)
                lx, ly = x + ca * (att + w / 2 * abs(ca)), y + sa * (att + h / 2 * abs(sa))
                bx = (lx - w / 2, ly - h / 2, lx + w / 2, ly + h / 2)
                sc = abs(nob) * 0.9 + di * 1.6
                if any(ov(q, bx) for q in novietoti):
                    sc += 120
                sc += 40 * sum(ov(m, bx) for m in zimes)
                sc += 14 * sum(_seg_taisnst(a, b, bx) for a, b in segmenti)
                if any(punkts_poligona(lx, ly, pl) for pl in poligoni):
                    sc += 5
                if bx[0] < robeza[0] or bx[2] > robeza[2] or bx[1] < robeza[1] or bx[3] > robeza[3]:
                    sc += 600
                if sc < lab_s:
                    lab_s, lab = sc, (lx, ly, bx)
                if lab_s < 1.5:
                    break
            if lab_s < 6:
                break
        novietoti.append(lab[2])
        rez.append((t, lab[0], lab[1] + h / 2 - 0.25))
    return rez


def zimet(L: Izkartojums, fons=None, citas: list[Cirsma] | None = None) -> list[Ops]:
    """Visas lapas (1. lapa + tabulas turpinājums, ja vajag). fons — PIL attēls kartes laukumam vai None."""
    f, iest, g = L.forma, L.iest, L.g
    o = Ops()
    x0, y0, x1, y1 = RAMIS
    o.taisnst(x0, y0, x1 - x0, y1 - y0, stroke="#000000", lw=0.35)
    _ziemelu_bulta(o, 36, 27)
    cx = (x0 + x1) / 2
    for r in L.galva:
        o.teksts(r["s"], cx, r["y"], pt=r["pt"], bold=r.get("bold", False), align="c")
    o.teksts("CIRSMAS SKICE", cx, L.virsraksts_y, pt=13, bold=True, align="c")
    o.teksts(f"Mērogs 1:{L.merogs}", cx, L.merogs_y, pt=10.5, align="c")
    # tabula
    beigas = L.tabula_y
    for b in range(L.bloki):
        dala = g.virsotnes[b * L.rindas_bloka:min(L.lapa1, (b + 1) * L.rindas_bloka)]
        if dala:
            beigas = max(beigas, _tabula(o, dala, 28 + b * (TABULA_W + 4), L.tabula_y, L.rindas_augstums, iest.asis))
    _ks_paraksts(o, 28, beigas + 4, iest)
    # karte
    kx0, ky0, kx1, ky1 = L.karte
    if fons is not None:
        o.klips(kx0, ky0, kx1, ky1)
        o.attels(fons, kx0, ky0, kx1 - kx0, ky1 - ky0)
        o.bez_klipa()
        o.taisnst(kx0, ky0, kx1 - kx0, ky1 - ky0, stroke="#000000", lw=0.3)
    o.klips(kx0, ky0, kx1, ky1)
    if iest.kaimini and citas:
        for cc in citas:
            if cc is L.cirsma:
                continue
            for pl in apstradat(cc, iest).dalas:
                o.cels([[L.T(*p) for p in r] for r in pl], stroke="#ffffff" if fons is not None else "#8a8f8c",
                       lw=0.35 if fons is not None else 0.25)
    gredzeni_mm = [[[L.T(*p) for p in r] for r in pl] for pl in g.dalas]
    if fons is not None:
        for pl in gredzeni_mm:
            o.cels(pl, stroke="#ffffff", lw=1.25, join="round")
    for pl in gredzeni_mm:
        o.cels(pl, stroke=iest.krasa, lw=0.5)
    punkti = [(*L.T(v.x, v.y), str(v.nr)) for v in g.virsotnes]
    for x, y, _ in punkti:
        o.aplis(x, y, 0.95, stroke="#000000", fill="#ffffff" if fons is not None else None, lw=0.18)
        o.aplis(x, y, 0.28, fill="#000000")
    seg = [(r[i], r[(i + 1) % len(r)]) for pl in gredzeni_mm for r in pl for i in range(len(r))]
    numuri = izvietot_numurus(punkti, seg, gredzeni_mm, (kx0 + 0.5, ky0 + 0.5, kx1 - 0.5, ky1 - 0.5), 8.0,
                              L.T(*L.centrs))
    for t, x, y in numuri:
        o.teksts(t, x, y, pt=8, align="c", halo=0.8 if fons is not None else 0.5)
    o.bez_klipa()
    # lineārais mērogs
    if iest.merogjosla:
        garums = next((m for m in (5000, 2000, 1000, 500, 250, 200, 100, 50, 25, 20, 10) if m * 1000 / L.merogs <= 46), 10)
        mm = garums * 1000 / L.merogs
        bx, by, s = kx0 + 2, ky1 + 4, mm / 4
        for i in range(4):
            o.taisnst(bx + i * s, by, s, 1.5, fill="#ffffff" if i % 2 else "#000000", stroke="#000000", lw=0.18)
        fmt = lambda v: (str(int(v)) if float(v).is_integer() else str(v).replace(".", ","))  # noqa: E731
        o.teksts("0", bx, by + 4.6, pt=6.5, align="c")
        o.teksts(fmt(garums / 2), bx + mm / 2, by + 4.6, pt=6.5, align="c")
        o.teksts(fmt(garums) + " m", bx + mm, by + 4.6, pt=6.5, align="c")
    # piezīmes un paraksts
    ny = L.piezimes_y + 4
    for r in L.piezimes:
        o.teksts(r, 28, ny, pt=10)
        ny += 5
    sy = y1 - 13
    gads = str(f.get("datums") or "")[:4] or str(date.today().year)
    w = o.teksts(f"{gads}. gada", 28, sy, pt=10)
    o.linija([(28 + w + 1.5, sy + 0.8), (28 + w + 9, sy + 0.8)], stroke="#000000", lw=0.2)
    o.teksts(".", 28 + w + 9.3, sy, pt=10)
    o.linija([(28 + w + 11, sy + 0.8), (28 + w + 40, sy + 0.8)], stroke="#000000", lw=0.2)
    o.linija([(122, sy + 0.8), (192, sy + 0.8)], stroke="#000000", lw=0.2)
    o.teksts("(paraksts, vārds, uzvārds)", 157, sy + 4.2, pt=7, align="c", color="#333333")
    if f.get("datums"):
        o.teksts("Datums: " + datums_lv(f["datums"]), 192, y1 - 3.5, pt=8, align="r")
    lapas = [o]
    # tabulas turpinājums
    atlikums, nr = g.virsotnes[L.lapa1:], 2
    while atlikums:
        q = Ops()
        q.taisnst(x0, y0, x1 - x0, y1 - y0, stroke="#000000", lw=0.35)
        q.teksts("CIRSMAS SKICE – koordinātu tabula (turpinājums)", 110, 21, pt=11, bold=True, align="c")
        apr = ", ".join(filter(None, [f.get("ipasums"), f"kvartāls {f['kv']}" if f.get("kv") else "", nog_teksts(f.get("nog", ""))]))
        if apr:
            q.teksts(apr, 110, 27.5, pt=9.5, align="c")
        rh = 4.4
        rindas = int((y1 - 20 - 35) // rh) - 1
        beigas = 35.0
        for b in range(3):
            if not atlikums:
                break
            beigas = max(beigas, _tabula(q, atlikums[:rindas], 28 + b * (TABULA_W + 8), 35, rh, iest.asis))
            atlikums = atlikums[rindas:]
        _ks_paraksts(q, 28, beigas + 4, iest)
        q.teksts(f"{nr}. lapa", 192, y1 - 3.5, pt=8, align="r")
        lapas.append(q)
        nr += 1
    return lapas
