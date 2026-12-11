"""Cirsmas kontūras apstrāde skicei: sistēma, vienkāršošana, numerācija, platība, pārbaudes."""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from . import koordinatas as K
from .ievade import Cirsma, Gredzens, Poligons, gredzena_laukums


@dataclass
class Iestatijumi:
    ks: str = "92"                 # "92" | "20" — koordinātas skicē
    asis: str = "en"               # "en": X = austrumi; "ne": X = ziemeļi
    merogs: str = "5000"           # "1000" | "2000" | "5000" | "10000" | "25000"; iesniegšanai — 1:5000
    vienkarsot: float = 0.0        # Duglasa–Pekera pielaide metros (0 = nē)
    numeracija: str = "cw"         # "cw": pulksteņrādītāja virzienā no ZR stūra; "fails": kā failā
    krasa: str = "#000000"         # robežas līnijas krāsa
    kaimini: bool = False          # pārējās faila cirsmas pelēkā krāsā
    merogjosla: bool = True

    def atslega(self) -> tuple:
        return (self.ks, float(self.vienkarsot), self.numeracija)


@dataclass
class Virsotne:
    nr: int
    x: float
    y: float


@dataclass
class Apstradata:
    dalas: list[Poligons]
    virsotnes: list[Virsotne]
    platiba_m2: float
    platiba0_m2: float
    virsotnes0: int
    bridinajumi: list[str] = field(default_factory=list)

    @property
    def platiba_ha(self) -> float:
        return round(self.platiba_m2 / 10000, 2)


def poligonu_platiba(dalas: list[Poligons]) -> float:
    return sum(abs(gredzena_laukums(pl[0])) - sum(abs(gredzena_laukums(h)) for h in pl[1:]) for pl in dalas)


def vienkarsot_gredzenu(r: Gredzens, pielaide: float) -> Gredzens:
    """Duglasa–Pekera vienkāršošana noslēgtam gredzenam (enkuri: 0. un tālākā virsotne)."""
    n = len(r)
    if n <= 4 or pielaide <= 0:
        return r
    paturet = [False] * n

    def dp(i0: int, i1: int) -> None:
        stack = [(i0, i1)]
        while stack:
            a, b = stack.pop()
            ax, ay = r[a]
            bx, by = r[b % n]
            dx, dy = bx - ax, by - ay
            garums = math.hypot(dx, dy)
            md, mi = -1.0, -1
            for i in range(a + 1, b):
                px, py = r[i]
                d = (abs(dy * px - dx * py + bx * ay - by * ax) / garums) if garums else math.hypot(px - ax, py - ay)
                if d > md:
                    md, mi = d, i
            if md > pielaide:
                paturet[mi] = True
                stack += [(a, mi), (mi, b)]

    talaka = max(range(1, n), key=lambda i: math.hypot(r[i][0] - r[0][0], r[i][1] - r[0][1]))
    paturet[0] = paturet[talaka] = True
    dp(0, talaka)
    dp(talaka, n)
    o = [p for p, k in zip(r, paturet) if k]
    return o if len(o) >= 3 else r


def pulkstena_virziena(r: Gredzens) -> Gredzens:
    return r[::-1] if gredzena_laukums(r) > 0 else r


def sakt_no_zr(r: Gredzens) -> Gredzens:
    """Sāk ar virsotni, kas tuvākā ziemeļrietumu stūrim."""
    i = max(range(len(r)), key=lambda k: (r[k][1] - r[k][0], -k))
    return r[i:] + r[:i]


def _krustojas(a, b, c, d) -> bool:
    def o(p, q, r):
        v = (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
        return (v > 0) - (v < 0)
    return o(a, b, c) * o(a, b, d) < 0 and o(c, d, a) * o(c, d, b) < 0


def krusto_sevi(pl: Poligons) -> bool:
    seg = [(r[i], r[(i + 1) % len(r)], gi, i, len(r)) for gi, r in enumerate(pl) for i in range(len(r))]
    if len(seg) > 2500:
        return False
    for i in range(len(seg)):
        for j in range(i + 1, len(seg)):
            s, t = seg[i], seg[j]
            if s[2] == t[2] and (abs(s[3] - t[3]) <= 1 or abs(s[3] - t[3]) == s[4] - 1):
                continue
            if _krustojas(s[0], s[1], t[0], t[1]):
                return True
    return False


def apstradat(c: Cirsma, iest: Iestatijumi) -> Apstradata:
    """Kontūra izvēlētajā sistēmā, vienkāršota un sanumurēta (kešots pēc iestatījumiem)."""
    kesh = c.__dict__.setdefault("_kesh", {})
    atsl = iest.atslega()
    if atsl in kesh:
        return kesh[atsl]
    arpus = False
    dalas: list[Poligons] = []
    for pl in c.dalas:
        jauns = []
        for r in pl:
            if iest.ks == "20":
                r, a = K.lks92_uz_20_saraksts(r)
                arpus |= a
            jauns.append(list(r))
        dalas.append(jauns)
    platiba0 = poligonu_platiba(dalas)
    n0 = sum(len(r) for pl in dalas for r in pl)
    if iest.vienkarsot > 0:
        dalas = [[vienkarsot_gredzenu(r, iest.vienkarsot) for r in pl] for pl in dalas]
    if iest.numeracija == "cw":
        dalas = [[sakt_no_zr(pulkstena_virziena(r)) for r in pl] for pl in dalas]
    virsotnes, nr = [], 0
    for pl in dalas:
        for r in pl:
            for x, y in r:
                nr += 1
                virsotnes.append(Virsotne(nr, x, y))
    platiba = poligonu_platiba(dalas)
    br = list(c.bridinajumi)
    if arpus:
        br.append("Daļa punktu ir ārpus LKS-2020 pārrēķina virsmas — tiem nobīde nav pielietota.")
    if iest.vienkarsot > 0 and platiba0 > 0 and abs(platiba - platiba0) / platiba0 > 0.005:
        br.append(f"Vienkāršošana mainīja platību par {(platiba - platiba0) / platiba0 * 100:+.1f} % — "
                  "izvēlies mazāku pielaidi.".replace(".", ",", 1))
    if any(krusto_sevi(pl) for pl in dalas):
        br.append("Robeža krusto pati sevi — pārbaudi kontūru (platība var būt aprēķināta nepareizi).")
    if iest.vienkarsot == 0 and len(virsotnes) > 60:
        br.append(f"Kontūrā ir {len(virsotnes)} virsotnes. Lai tabula būtu pārskatāma, ieslēdz "
                  "*Vienkāršot kontūru* (piem., 2 m).")
    rez = Apstradata(dalas, virsotnes, platiba, platiba0, n0, br)
    kesh[atsl] = rez
    return rez
