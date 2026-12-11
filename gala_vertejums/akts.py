"""Apsekošanas akta (Excel, lapa "Apsekošana") nolasīšana.

Akta veidne satur 4 ciršu blokus (Kailcirte, Kopšanas cirte, Izlases cirte, Apaugums). Katrā blokā:
  rinda "Cērtamie (ha):" + sugu kolonnas (P, E, B, Ma, A, Ba, Oz/Os, Citi; katrai m3 un % kolonna);
  vērtību rinda: platība (B) un sugu cērtamie m³;
  sortimentu rindas (A klase … Gulsnis): %, un akta paša aprēķinātais m³;  rinda "Kopā".
Lauki tiek meklēti pēc etiķetēm, nevis fiksētām adresēm — rindu nobīde veidnē nesabojā nolasīšanu.
Akta nosauktie diapazoni (_Kopsanas_… u.c.) netiek lietoti: daļa no tiem norāda uz nepareizām šūnām.

Nekas netiek "izlabots" vai pieņemts: trūkstošās vērtības paliek None, un tās atrod pārbaudes (parbaudes.py).
"""
from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from datetime import date, datetime

import openpyxl

from .modelis import AKTA_SUGAS, CIRTES, SORTIMENTI, SUGAS, _norm, akta_cirte, akta_sortiments

LAPA = "Apsekošana"


class AktaKluda(ValueError):
    """Fails nav nolasāms kā apsekošanas akts."""


# ---------------------------------------------------------------- datu struktūras

@dataclass
class AktaRinda:
    """Viena akta sortimenta šūna: etiķete, grupa, īpatsvars (0..1) un akta aprēķinātais m³."""
    etikete: str
    grupa: str
    ipatsvars: float
    m3_akta: float | None      # akta šūnas vērtība (None — aktā šai sugai šis sortiments netiek rēķināts)


@dataclass
class Cirte:
    veids: str
    platiba: float | None = None
    apjomi: dict[str, float] = field(default_factory=dict)              # suga -> m³
    ipatsvari: dict[str, dict[str, float]] = field(default_factory=dict)  # suga -> grupa -> 0..1
    akta_rindas: dict[str, list[AktaRinda]] = field(default_factory=dict)
    akta_kopa: float | None = None                                      # akta "Kopā:" (S kolonna)

    @property
    def apjoms(self) -> float:
        return sum(self.apjomi.values())

    @property
    def ir(self) -> bool:
        """Vai šis cirtes veids īpašumā ir paredzēts."""
        return self.apjoms > 0 or (self.platiba or 0) > 0

    def ipatsvaru_summa(self, suga: str) -> float:
        return sum(self.ipatsvari.get(suga, {}).values())


@dataclass
class Nogabals:
    nr: str
    platiba: float | None
    formula: str
    cirte: str
    ierobezojumi: list[str]


@dataclass
class Akts:
    faila_nosaukums: str = ""
    nosaukums: str | None = None
    kadastrs: str | None = None
    pagasts: str | None = None
    novads: str | None = None
    piedavajuma_veids: str | None = None
    platiba: float | None = None            # z.v. kopā, ha
    kraja: float | None = None              # z.v. kopā, m³
    certamais_akta: float | None = None     # "Kopā cērtamais apjoms, m3" (akta aprēķins)
    apsekoja: str | None = None
    datums: str | None = None
    inv_gads: str | None = None
    taksacija: str | None = None
    aprekina_veids: str | None = None
    ca_dienas: float | None = None
    cirtes: dict[str, Cirte] = field(default_factory=dict)
    apstakli: dict[str, object] = field(default_factory=dict)   # pievešana, izstrāde, robežas, …
    sagatavosana: list[tuple[str, str, float | None, str]] = field(default_factory=list)  # (darbs, veids, daudzums, mērv.)
    liz: list[tuple[str, float | None, str]] = field(default_factory=list)                # (veids, ha, meliorācija)
    nogabali: list[Nogabals] = field(default_factory=list)
    komentari: dict[str, str] = field(default_factory=dict)       # pievesana, visparigi, kaimini
    procenti_skaitlos: bool = False         # % aktā ievadīti kā 55, nevis 55 %

    @property
    def paredzetas(self) -> list[str]:
        return [v for v in CIRTES if v in self.cirtes and self.cirtes[v].ir]

    @property
    def certamais(self) -> float:
        return sum(c.apjoms for c in self.cirtes.values())

    @property
    def cirsu_platiba(self) -> float:
        return sum(c.platiba or 0 for c in self.cirtes.values())


# ---------------------------------------------------------------- palīgi

def _sk(v) -> float | None:
    """Skaitlis no šūnas (arī '12,5', ' 3 ') vai None."""
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    t = str(v).strip().replace(" ", "").replace(" ", "").replace(",", ".")
    try:
        return float(t)
    except ValueError:
        return None


def _teksts(v) -> str | None:
    if v is None:
        return None
    if isinstance(v, (datetime, date)):
        return v.strftime("%d.%m.%Y")
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    t = str(v).strip()
    return t or None


def _datums(v) -> str | None:
    if isinstance(v, (datetime, date)):
        return v.strftime("%d.%m.%Y")
    t = _teksts(v)
    if t:
        m = re.fullmatch(r"(\d{1,2})\.(\d{1,2})\.(\d{4})\.?", t)
        if m:
            return f"{int(m[1]):02d}.{int(m[2]):02d}.{m[3]}"
    return t


class _Lapa:
    """Lapas vērtības kā matrica + etiķešu meklēšana."""

    def __init__(self, ws):
        self.ws = ws
        self.max_r, self.max_c = ws.max_row, min(ws.max_column, 40)
        self.v: dict[tuple[int, int], object] = {}
        for row in ws.iter_rows(min_row=1, max_row=self.max_r, max_col=self.max_c):
            for c in row:
                if c.value not in (None, ""):
                    self.v[(c.row, c.column)] = c.value

    def __call__(self, r: int, c: int):
        return self.v.get((r, c))

    def atrast(self, etikete: str, *, kol: int | None = None, no: int = 1, lidz: int | None = None,
               sakums: bool = True) -> tuple[int, int] | None:
        """Pirmā šūna, kuras normalizētais teksts sākas ar (vai ir) etiķeti."""
        e = _norm(etikete)
        for r in range(no, (lidz or self.max_r) + 1):
            for c in ([kol] if kol else range(1, self.max_c + 1)):
                t = self(r, c)
                if isinstance(t, str):
                    n = _norm(t)
                    if (n.startswith(e) if sakums else n == e):
                        return r, c
        return None

    def pa_labi(self, r: int, c: int, max_solu: int = 4, etiketes: set[str] | None = None):
        """Pirmā netukšā vērtība pa labi no etiķetes (apstājas pie nākamās zināmās etiķetes)."""
        for dc in range(1, max_solu + 1):
            v = self(r, c + dc)
            if v is None:
                continue
            if etiketes and isinstance(v, str) and _norm(v) in etiketes:
                return None
            return v
        return None

    def lauks(self, etikete: str, **kw):
        p = self.atrast(etikete, **{k: kw[k] for k in ("kol", "no", "lidz") if k in kw})
        return self.pa_labi(*p, max_solu=kw.get("max_solu", 4), etiketes=kw.get("etiketes")) if p else None


# ---------------------------------------------------------------- nolasīšana

_GALVAS_ETIKETES = {_norm(x) for x in (
    "Apsekoja", "Datums", "Nosaukums", "Pied.veids", "Pagasts", "Novads", "CA (cik dienas)", "Kadastra apz.",
    "z.v. kopā (ha)", "z.v. kopā (m3)", "Aprēķina veids", "Taksācija", "Aktuālās inv. gads",
    "Kopā cērtamais apjoms, m3")}


def nolasit(saturs: bytes, faila_nosaukums: str = "") -> Akts:
    try:
        wb = openpyxl.load_workbook(io.BytesIO(saturs), data_only=True)
    except Exception as e:  # noqa: BLE001
        raise AktaKluda(f"Fails nav nolasāms kā Excel (.xlsx): {e}") from e
    ws = wb[LAPA] if LAPA in wb.sheetnames else next(
        (w for w in wb.worksheets if w.sheet_state == "visible"), None)
    if ws is None:
        raise AktaKluda("Failā nav redzamu lapu.")
    L = _Lapa(ws)
    if not L.atrast("Cērtamie (ha)"):
        raise AktaKluda(f"Lapā \"{ws.title}\" nav atrasti ciršu bloki (\"Cērtamie (ha):\") — "
                        "vai tas ir apsekošanas akts?")

    a = Akts(faila_nosaukums=faila_nosaukums)
    g = dict(lidz=12, etiketes=_GALVAS_ETIKETES)
    a.apsekoja = _teksts(L.lauks("Apsekoja", **g))
    a.datums = _datums(L.lauks("Datums", **g))
    a.nosaukums = _teksts(L.lauks("Nosaukums", **g))
    a.piedavajuma_veids = _teksts(L.lauks("Pied.veids", **g))
    a.pagasts = _teksts(L.lauks("Pagasts", **g))
    a.novads = _teksts(L.lauks("Novads", **g))
    a.ca_dienas = _sk(L.lauks("CA (cik dienas)", **g))
    kad = L.lauks("Kadastra apz.", **g)
    a.kadastrs = (str(int(kad)) if isinstance(kad, (int, float)) else _teksts(kad))
    if a.kadastrs:
        a.kadastrs = re.sub(r"\s+", "", a.kadastrs)
    a.platiba = _sk(L.lauks("z.v. kopā (ha)", **g))
    a.kraja = _sk(L.lauks("z.v. kopā (m3)", **g))
    a.aprekina_veids = _teksts(L.lauks("Aprēķina veids", **g))
    a.taksacija = _teksts(L.lauks("Taksācija", **g))
    a.inv_gads = _teksts(L.lauks("Aktuālās inv. gads", **g))
    a.certamais_akta = _sk(L.lauks("Kopā cērtamais apjoms", **g))

    _cirtes(L, a)
    _apstakli(L, a)
    _sagatavosana(L, a)
    _liz(L, a)
    _nogabali(L, a)
    return a


def _cirtes(L: _Lapa, a: Akts) -> None:
    bloki = []
    for r in range(1, L.max_r + 1):
        veids = akta_cirte(L(r, 2)) if isinstance(L(r, 2), str) else None
        if veids and veids not in [b[0] for b in bloki]:
            galva = L.atrast("Cērtamie (ha)", kol=2, no=r + 1, lidz=r + 3)
            if galva:
                bloki.append((veids, galva[0]))
    lasiti = []
    for veids, gr in bloki:
        # sugu kolonnas un "Kopā:" kolonna
        sugas: dict[str, int] = {}
        kopa_kol = None
        for c in range(3, L.max_c + 1):
            t = L(gr, c)
            if isinstance(t, str):
                n = _norm(t)
                if n in AKTA_SUGAS and AKTA_SUGAS[n] not in sugas:
                    sugas[AKTA_SUGAS[n]] = c
                elif n.startswith("kopā"):
                    kopa_kol = c
        # vērtību rinda: pēc rindas "Vērtības" (vai galva + 2)
        vr = gr + 2 if _norm(L(gr + 1, 2)).startswith("vērtīb") else gr + 1
        c_ = Cirte(veids=veids, platiba=_sk(L(vr, 2)))
        c_.akta_kopa = _sk(L(vr, kopa_kol)) if kopa_kol else None
        for s, kol in sugas.items():
            v = _sk(L(vr, kol))
            if v:
                c_.apjomi[s] = v
        # sortimentu rindas līdz "Kopā"
        for r in range(vr + 1, vr + 20):
            et = L(r, 2)
            if isinstance(et, str) and _norm(et).startswith("kopā"):
                break
            grupa = akta_sortiments(et)
            if not grupa:
                continue
            for s, kol in sugas.items():
                p = _sk(L(r, kol + 1))
                if p:
                    c_.akta_rindas.setdefault(s, []).append(
                        AktaRinda(etikete=re.sub(r"\s+", " ", re.sub(r"[,%:]", " ", et)).strip(),
                                  grupa=grupa, ipatsvars=p, m3_akta=_sk(L(r, kol))))
        lasiti.append(c_)

    # % ievadīti kā skaitļi (55), nevis daļas (0,55)? — nosaka pēc visām summām kopā, nevis pa vienai
    summas = [sum(x.ipatsvars for x in rindas) for c_ in lasiti for rindas in c_.akta_rindas.values()]
    a.procenti_skaitlos = bool(summas) and max(summas) > 1.5
    for c_ in lasiti:
        for s, rindas in c_.akta_rindas.items():
            if a.procenti_skaitlos:
                for x in rindas:
                    x.ipatsvars /= 100
            grupas = {k: 0.0 for k in SORTIMENTI}
            for x in rindas:
                grupas[x.grupa] += x.ipatsvars
            c_.ipatsvari[s] = {k: v for k, v in grupas.items() if v}
        a.cirtes[c_.veids] = c_
    for v in CIRTES:
        a.cirtes.setdefault(v, Cirte(veids=v))
    # sugas, kurām nav ne apjoma, ne %, netiek glabātas
    for c_ in a.cirtes.values():
        for s in SUGAS:
            if not c_.apjomi.get(s) and not c_.ipatsvari.get(s):
                c_.apjomi.pop(s, None)
                c_.ipatsvari.pop(s, None)


def _apstakli(L: _Lapa, a: Akts) -> None:
    p = L.atrast("Pievešanas attālums")
    no = p[0] if p else 1
    ap = a.apstakli
    ap["pievesanas_apstakli"] = _teksts(L.lauks("Apstākļi", kol=2, no=no))
    ap["pievesanas_attalums"] = _sk(L.lauks("Attālums, m", kol=2, no=no))
    ap["zari"] = _teksts(L.lauks("Zari", no=no, lidz=no + 4))
    ap["skelda"] = _sk(L.lauks("Šķelda", no=no, lidz=no + 4))
    ap["krautuve"] = _teksts(L.lauks("Krautuve", no=no, lidz=no + 4))
    ap["kokvedeja_piekluve"] = _teksts(L.lauks("Kokvedēja piekļuve", no=no, lidz=no + 4))
    k = L.atrast("Komentāri", kol=2, no=no)
    if k and k[0] < no + 8:
        a.komentari["pievesana"] = _teksts(L.pa_labi(*k, max_solu=6)) or ""
    i = L.atrast("Izstrādes apstākļi", kol=2)
    no = i[0] if i else no
    ap["cirsanas_apstakli"] = _teksts(L.lauks("Ciršanas apstākļi", kol=2, no=no))
    ap["izstrades_laiks"] = _teksts(L.lauks("Izstrādes laiks", kol=2, no=no))
    ap["kupicas"] = _teksts(L.lauks("Kupicas", kol=2, no=no, lidz=no + 5))
    ap["pamezs"] = _teksts(L.lauks("Pamežs", no=no, lidz=no + 5))
    ap["realizacija"] = _teksts(L.lauks("Realizācija", no=no, lidz=no + 5))
    ap["robezas"] = _teksts(_robezas(L, no))
    ap["ierobezojumi"] = _teksts(L.lauks("Saimnieciskās darbības ierobežojumi", kol=2, max_solu=6))
    for r in range((no or 1) + 10, L.max_r + 1):        # vispārīgie komentāri (pēc jaunaudzēm)
        t = L(r, 2)
        if isinstance(t, str) and _norm(t) == "komentāri":
            a.komentari["visparigi"] = _teksts(L.pa_labi(r, 2, max_solu=6)) or ""
            break
    kaim = L.atrast("Kaimiņu īpašumi", kol=2)
    if kaim:
        a.komentari["kaimini"] = _teksts(L.pa_labi(*kaim, max_solu=6)) or ""


def _robezas(L: _Lapa, no: int):
    """'Robežas' ir divreiz (izstrādes apstākļos un sagatavošanas darbos) — ņem pirmo pēc "Izstrādes apstākļi"."""
    p = L.atrast("Robežas", no=no, lidz=no + 5)
    if p and p[1] != 2:
        return L.pa_labi(*p, max_solu=3)
    return None


def _sagatavosana(L: _Lapa, a: Akts) -> None:
    s = L.atrast("Sagatavošanas darbi", kol=2)
    if not s:
        return
    gr = s[0] + 1                       # Robežas | Kupicas | Stigošana | Dastošana | Mērījumu veikšana
    darbi = [(c, _teksts(L(gr, c))) for c in range(2, L.max_c) if isinstance(L(gr, c), str)
             and _norm(L(gr, c)) in ("robežas", "kupicas", "stigošana", "dastošana", "mērījumu veikšana")]
    vienibas = {c: _teksts(L(gr + 1, c + 1)) or "" for c, _ in darbi}
    for r in range(gr + 2, gr + 10):
        if isinstance(L(r, 2), str) and _norm(L(r, 2)).startswith("kopā"):
            break
        for c, nos in darbi:
            veids, daudz = _teksts(L(r, c)), _sk(L(r, c + 1))
            if veids or daudz:
                a.sagatavosana.append((nos, veids or "", daudz, vienibas.get(c, "")))


def _liz(L: _Lapa, a: Akts) -> None:
    p = L.atrast("Lauksaimniecībā izmantojamā zeme", kol=2)
    if not p:
        return
    for r in range(p[0] + 2, p[0] + 8):
        veids = L(r, 2)
        if isinstance(veids, str) and not _norm(veids).startswith("kopā"):
            ha, mel = _sk(L(r, 4)), _teksts(L(r, 5))
            if ha or mel:
                a.liz.append((veids.strip(), ha, mel or ""))


_IEROB_KOL = {"gar ūdeņiem/purviem": "gar ūdeņiem/purviem", "egļu aizsargjoslas": "egļu aizsargjosla",
              "biotopi": "biotops", "kultūras pieminekļi": "kultūras piemineklis"}


def _nogabali(L: _Lapa, a: Akts) -> None:
    p = L.atrast("Cirsmu apraksts/taksācija", kol=2)
    if not p:
        return
    gr = p[0] + 1
    kol = {_norm(L(gr, c)): c for c in range(2, L.max_c + 1) if isinstance(L(gr, c), str)}
    k_cirte = kol.get("cirtes veids")
    ierob = [(nos, kol[k]) for k, nos in _IEROB_KOL.items() if k in kol]
    for r in range(gr + 1, L.max_r + 1):
        nr = L(r, 2)
        if nr is None:
            if all(L(r, c) is None for c in range(2, 6)):
                break
            continue
        ier = []
        for nos, c in ierob:
            v = _teksts(L(r, c))
            if v:
                ier.append(f"{nos}: {v}{' m' if nos.startswith('gar') and v.isdigit() else ''}")
        a.nogabali.append(Nogabals(nr=_teksts(nr) or "", platiba=_sk(L(r, 3)), formula=_teksts(L(r, 4)) or "",
                                   cirte=(_teksts(L(r, k_cirte)) if k_cirte else "") or "", ierobezojumi=ier))
