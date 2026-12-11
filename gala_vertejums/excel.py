"""Gala vērtējuma Excel fails (prasību 8.–10., 12. punkts).

Darblapas: Kopsavilkums · Cenas_sortimenti · Kailcirtes / Kopšanas / Izlases / Apaugums (tikai paredzētās) ·
Avots_piezīmes. Visi aprēķini ir Excel formulās; dzeltenās šūnas ir maināmas, un viss pārrēķinās.
Noformējums — pēc apstiprinātā parauga krāsām (tumši zila galva, zaļš rezultāts, dzeltena ievade).

Pēc izveides visas formulas tiek aprēķinātas (formulas.py) un salīdzinātas ar aprēķinu Python pusē
(aprekins.py) — tā ir pārbaude Nr. 7–8. Aprēķinātās vērtības tiek ierakstītas failā, lai skaitļi redzami arī
priekšskatījumos; Excel atverot visu pārrēķina (fullCalcOnLoad).
"""
from __future__ import annotations

import io
import math
import re
import zipfile
from dataclasses import dataclass, field
from datetime import date
from xml.sax.saxutils import escape

from openpyxl import Workbook
from openpyxl.formatting.rule import CellIsRule, FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter as KL
from openpyxl.workbook.properties import CalcProperties
from openpyxl.worksheet.datavalidation import DataValidation

from .akts import Akts
from .aprekins import Rezultats
from .apstakli import Apstaklis
from .formulas import Aprekinatajs, Kluda, visas_formulas
from .modelis import (CIRTES, CIRTES_LAPAS, CIRTES_NOSAUKUMI, SORT_NOSAUKUMI, SORTIMENTI, SUGAS, SUGU_NOSAUKUMI,
                      Cenas, Parametri)
from .parbaudes import KLUDA, Parbaudes, sk

# ---------------------------------------------------------------- noformējums (apstiprinātā parauga krāsas)

TUMSI_ZILS, ZALS = "1F4E78", "548235"
GAISI_ZILS, GAISI_ZALS = "D9EAF7", "E2F0D9"
DZELTENS, IEVADES_TEKSTS = "FFF2CC", "0000FF"
RISKS, SARKANS, PELEKS, APMALE = "FCE4D6", "C00000", "7F7F7F", "A6A6A6"

NUM = '#,##0.00;[Red]-#,##0.00'
PROC = '0.00%'
ATBILST, NEATBILST = "Atbilst", "Neatbilst"

_S = Side(style="thin", color=APMALE)
_APMALES = Border(left=_S, right=_S, top=_S, bottom=_S)
_FONTS = "Calibri"


def _fill(krasa):
    return PatternFill("solid", fgColor=krasa)


def faila_nosaukums(akts: Akts) -> str:
    """Īpašuma_nosaukums_Kadastra_numurs_Gala_vērtējums.xlsx (nedrošās rakstzīmes -> _)."""
    def drosi(t):
        return re.sub(r"_+", "_", re.sub(r"[^\w-]+", "_", str(t).strip())).strip("_")
    dalas = [drosi(akts.nosaukums or "Ipasums"), drosi(akts.kadastrs or "bez_kadastra"), "Gala_vērtējums"]
    return "_".join(d for d in dalas if d) + ".xlsx"


@dataclass
class Fails:
    saturs: bytes
    nosaukums: str
    vertibas: dict[str, float] = field(default_factory=dict)     # galvenie rezultāti no formulām


# ---------------------------------------------------------------- šūnu palīgi

class _Lapa:
    def __init__(self, ws):
        self.ws = ws
        ws.sheet_view.showGridLines = False

    def c(self, r, k, v=None, *, b=False, sz=11, krasa=None, fons=None, fmt=None, h=None, wrap=False,
          apm=True, i=False, v_al="center"):
        cell = self.ws.cell(row=r, column=k)
        if v is not None:
            cell.value = v
        cell.font = Font(name=_FONTS, size=sz, bold=b, italic=i, color=krasa)
        if fons:
            cell.fill = _fill(fons)
        if fmt:
            cell.number_format = fmt
        cell.alignment = Alignment(horizontal=h, vertical=v_al, wrap_text=wrap)
        if apm:
            cell.border = _APMALES
        return cell

    def galva(self, r, k, v, **kw):
        kw.setdefault("h", "center")
        return self.c(r, k, v, b=True, krasa="FFFFFF", fons=kw.pop("fons", TUMSI_ZILS), wrap=True, **kw)

    def ievade(self, r, k, v, fmt=NUM, **kw):
        return self.c(r, k, v, krasa=IEVADES_TEKSTS, fons=DZELTENS, fmt=fmt, **kw)

    def josla(self, r, k1, k2, v, *, fons=GAISI_ZILS, krasa=None, b=True, h="left", sz=11):
        """Apvienota rinda (virsraksts tabulas iekšienē) ar apmalēm visās šūnās."""
        for k in range(k1, k2 + 1):
            self.c(r, k, v if k == k1 else None, b=b, fons=fons, krasa=krasa, h=h, sz=sz)
        if k2 > k1:
            self.ws.merge_cells(start_row=r, start_column=k1, end_row=r, end_column=k2)

    def virsraksts(self, teksts, apaksteksts, platums):
        ws = self.ws
        for k in range(1, platums + 1):
            self.c(1, k, teksts if k == 1 else None, b=True, sz=15, krasa="FFFFFF", fons=TUMSI_ZILS, apm=False)
        ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=platums)
        ws.row_dimensions[1].height = 26
        self.c(2, 1, apaksteksts, krasa=PELEKS, i=True, apm=False)
        ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=platums)

    def platumi(self, **p):
        for kol, w in p.items():
            self.ws.column_dimensions[kol].width = w

    def druka(self, ainava=True):
        ws = self.ws
        ws.page_setup.orientation = "landscape" if ainava else "portrait"
        ws.page_setup.paperSize = ws.PAPERSIZE_A4
        ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.page_margins.left = ws.page_margins.right = 0.4
        ws.page_margins.top = ws.page_margins.bottom = 0.5


def _augstums(teksts: str, platums: float, min_rindas=1) -> float:
    rindas = sum(max(1, math.ceil(len(dala) / max(platums * 1.15, 1))) for dala in str(teksts or "").split("\n"))
    return 15.0 * max(min_rindas, rindas) + 2


def _atbilst_cf(ws, diapazons: str) -> None:
    ws.conditional_formatting.add(diapazons, CellIsRule(operator="equal", formula=[f'"{NEATBILST}"'],
                                                       font=Font(color=SARKANS, bold=True), fill=_fill(RISKS)))
    ws.conditional_formatting.add(diapazons, CellIsRule(operator="equal", formula=[f'"{ATBILST}"'],
                                                       font=Font(color=ZALS, bold=True)))


# ---------------------------------------------------------------- Cenas_sortimenti

CENU_LAPA = "Cenas_sortimenti"
_C_SAKUMS = 6                                   # pirmās sugas rinda
_C_SORT_KOL = {k: 3 + i for i, k in enumerate(SORTIMENTI)}   # C..H
_C_IZSTR, _C_TRANSP = 9, 10                     # I, J


def _cenas_ref(suga: str, kol: int) -> str:
    return f"{CENU_LAPA}!${KL(kol)}${_C_SAKUMS + SUGAS.index(suga)}"


def _cenu_lapa(wb, akts: Akts, cenas: Cenas, avots: str) -> None:
    L = _Lapa(wb[CENU_LAPA])
    L.virsraksts("Sortimentu cenas un izmaksas, €/m³",
                 "Dzeltenās šūnas var mainīt — viss vērtējums pārrēķinās automātiski.", 10)
    L.galva(4, 1, "Koku suga")
    L.galva(4, 2, None)
    L.ws.merge_cells("A4:B5")
    L.galva(5, 1, None)
    L.galva(5, 2, None)
    for k in range(3, 9):
        L.galva(4, k, "Realizācijas cena, €/m³" if k == 3 else None)
    L.ws.merge_cells("C4:H4")
    for k in (9, 10):
        L.galva(4, k, "Izmaksas, €/m³" if k == 9 else None)
    L.ws.merge_cells("I4:J4")
    for k, kol in _C_SORT_KOL.items():
        L.galva(5, kol, SORT_NOSAUKUMI[k])
    L.galva(5, _C_IZSTR, "Izstrāde")
    L.galva(5, _C_TRANSP, "Transportēšana")
    L.ws.row_dimensions[5].height = 32
    dv = DataValidation(type="decimal", operator="greaterThanOrEqual", formula1="0", allow_blank=True,
                        showErrorMessage=True, errorTitle="Cena", error="Ievadi cenu €/m³ (0 vai vairāk).")
    L.ws.add_data_validation(dv)
    for i, s in enumerate(SUGAS):
        r = _C_SAKUMS + i
        L.c(r, 1, s, b=True, h="center")
        L.c(r, 2, SUGU_NOSAUKUMI[s])
        for k, kol in _C_SORT_KOL.items():
            L.ievade(r, kol, cenas.cenas[s][k])
        L.ievade(r, _C_IZSTR, cenas.izstrade[s])
        L.ievade(r, _C_TRANSP, cenas.transports[s])
    dv.add(f"C{_C_SAKUMS}:J{_C_SAKUMS + len(SUGAS) - 1}")
    r = _C_SAKUMS + len(SUGAS) + 1
    L.c(r, 1, "Izmaksas tiek rēķinātas no visa sugas cērtamā apjoma; transportēšana — kokvedēja izmaksas.",
        krasa=PELEKS, i=True, apm=False)
    L.c(r + 1, 1, f"Sākotnējās cenas: {avots}.", krasa=PELEKS, i=True, apm=False)
    L.platumi(A=8, B=16, C=15, D=11, E=12, F=11, G=12, H=11, I=12, J=15)
    L.ws.freeze_panes = "C6"
    L.ws.sheet_properties.tabColor = "BF8F00"
    L.druka()


# ---------------------------------------------------------------- cirtes lapas

@dataclass
class _CirtesRefs:
    lapa: str
    platiba: str
    apjoms: str
    ienemumi: str
    izmaksas: str
    vertiba: str
    parb_proc: str
    parb_m3: str

    def r(self, nos: str) -> str:
        return f"{self.lapa}!{getattr(self, nos)}"


def _cirtes_lapa(wb, akts: Akts, veids: str) -> _CirtesRefs:
    c = akts.cirtes[veids]
    lapa = CIRTES_LAPAS[veids]
    L = _Lapa(wb[lapa])
    ws = L.ws
    PED = 2 + len(SUGAS)                         # "Kopā" kolonna (J)
    sk_kol = {s: 2 + i for i, s in enumerate(SUGAS)}
    L.virsraksts(f"{CIRTES_NOSAUKUMI[veids]} — detalizēts aprēķins",
                 f"{akts.nosaukums or ''} · kadastra nr. {akts.kadastrs or '—'}", PED)
    # platība — skaitlis A3 (Kopsavilkums uz to atsaucas); B kolonna var būt paslēpta (P bez apjoma)
    L.c(3, 1, c.platiba if c.platiba is not None else 0, b=True, h="left",
        fmt='"Platība: "#,##0.00" ha"' if c.platiba is not None else '"Platība: nav norādīta aktā"')

    r = 5
    L.galva(r, 1, "Rādītājs", h="left")
    for s, k in sk_kol.items():
        L.galva(r, k, s)
    L.galva(r, PED, "Kopā")
    r_apj = r + 1
    L.c(r_apj, 1, "Cērtamais apjoms, m³", b=True)
    for s, k in sk_kol.items():
        L.c(r_apj, k, c.apjomi.get(s, 0.0), fmt=NUM, b=True)
    L.c(r_apj, PED, f"=SUM(B{r_apj}:{KL(PED - 1)}{r_apj})", fmt=NUM, b=True, fons=GAISI_ZILS)

    def rinda_kopa(rr, formula_kopa=None, **kw):
        L.c(rr, PED, formula_kopa or f"=SUM(B{rr}:{KL(PED - 1)}{rr})", fmt=kw.get("fmt", NUM),
            b=kw.get("b", False), fons=kw.get("fons", GAISI_ZILS))

    # --- sortimentu %
    r = r_apj + 1
    L.josla(r, 1, PED, "Sortimentu sadalījums, %")
    r_proc = {k: r + 1 + i for i, k in enumerate(SORTIMENTI)}
    r_proc_kopa = r + 1 + len(SORTIMENTI)
    r_m3_josla = r_proc_kopa + 1
    r_m3 = {k: r_m3_josla + 1 + i for i, k in enumerate(SORTIMENTI)}
    r_m3_kopa = r_m3_josla + 1 + len(SORTIMENTI)
    r_eur_josla = r_m3_kopa + 1
    r_eur = {k: r_eur_josla + 1 + i for i, k in enumerate(SORTIMENTI)}
    r_ien = r_eur_josla + 1 + len(SORTIMENTI)
    r_izm_josla = r_ien + 1
    r_izstr, r_transp, r_izm = r_izm_josla + 1, r_izm_josla + 2, r_izm_josla + 3
    r_vert, r_vert_m3 = r_izm + 1, r_izm + 2
    r_parb_josla = r_vert_m3 + 2
    r_parb_proc, r_parb_m3 = r_parb_josla + 1, r_parb_josla + 2

    dv = DataValidation(type="decimal", operator="between", formula1="0", formula2="1", allow_blank=True,
                        showErrorMessage=True, errorTitle="Sortimenta īpatsvars",
                        error="Ievadi procentus no 0 % līdz 100 %.")
    ws.add_data_validation(dv)
    for k in SORTIMENTI:
        rr = r_proc[k]
        L.c(rr, 1, SORT_NOSAUKUMI[k])
        for s, kol in sk_kol.items():
            L.ievade(rr, kol, round(c.ipatsvari.get(s, {}).get(k, 0.0), 6), fmt=PROC)
        rinda_kopa(rr, f"=IF($J${r_apj}=0,0,J{r_m3[k]}/$J${r_apj})", fmt=PROC)
    dv.add(f"B{r_proc[SORTIMENTI[0]]}:{KL(PED - 1)}{r_proc[SORTIMENTI[-1]]}")
    L.c(r_proc_kopa, 1, "Kopā, %", b=True)
    for s, kol in sk_kol.items():
        L.c(r_proc_kopa, kol, f"=SUM({KL(kol)}{r_proc[SORTIMENTI[0]]}:{KL(kol)}{r_proc[SORTIMENTI[-1]]})",
            fmt=PROC, b=True)
    rinda_kopa(r_proc_kopa, f"=SUM(J{r_proc[SORTIMENTI[0]]}:J{r_proc[SORTIMENTI[-1]]})", fmt=PROC, b=True)
    ws.conditional_formatting.add(
        f"B{r_proc_kopa}:{KL(PED - 1)}{r_proc_kopa}",
        FormulaRule(formula=[f"AND(B${r_apj}>0,ABS(B{r_proc_kopa}-1)>0.0001)"],
                    font=Font(color=SARKANS, bold=True), fill=_fill(RISKS)))

    # --- sortimentu m³
    L.josla(r_m3_josla, 1, PED, "Sortimentu apjoms, m³")
    for k in SORTIMENTI:
        rr = r_m3[k]
        L.c(rr, 1, SORT_NOSAUKUMI[k])
        for s, kol in sk_kol.items():
            L.c(rr, kol, f"={KL(kol)}${r_apj}*{KL(kol)}{r_proc[k]}", fmt=NUM)
        rinda_kopa(rr)
    L.c(r_m3_kopa, 1, "Kopā, m³", b=True)
    for s, kol in sk_kol.items():
        L.c(r_m3_kopa, kol, f"=SUM({KL(kol)}{r_m3[SORTIMENTI[0]]}:{KL(kol)}{r_m3[SORTIMENTI[-1]]})", fmt=NUM, b=True)
    rinda_kopa(r_m3_kopa, b=True)
    ws.conditional_formatting.add(
        f"B{r_m3_kopa}:{KL(PED - 1)}{r_m3_kopa}",
        FormulaRule(formula=[f"ABS(B{r_m3_kopa}-B${r_apj})>0.005"], font=Font(color=SARKANS, bold=True),
                    fill=_fill(RISKS)))

    # --- ieņēmumi
    L.josla(r_eur_josla, 1, PED, "Realizācijas ieņēmumi, €")
    for k in SORTIMENTI:
        rr = r_eur[k]
        L.c(rr, 1, SORT_NOSAUKUMI[k])
        for s, kol in sk_kol.items():
            L.c(rr, kol, f"={KL(kol)}{r_m3[k]}*{_cenas_ref(s, _C_SORT_KOL[k])}", fmt=NUM)
        rinda_kopa(rr)
    L.c(r_ien, 1, "Ieņēmumi kopā, €", b=True)
    for s, kol in sk_kol.items():
        L.c(r_ien, kol, f"=SUM({KL(kol)}{r_eur[SORTIMENTI[0]]}:{KL(kol)}{r_eur[SORTIMENTI[-1]]})", fmt=NUM, b=True)
    rinda_kopa(r_ien, b=True)

    # --- izmaksas
    L.josla(r_izm_josla, 1, PED, "Izmaksas, €")
    L.c(r_izstr, 1, "Izstrāde, €")
    L.c(r_transp, 1, "Transportēšana, €")
    L.c(r_izm, 1, "Izmaksas kopā, €", b=True)
    for s, kol in sk_kol.items():
        L.c(r_izstr, kol, f"={KL(kol)}${r_apj}*{_cenas_ref(s, _C_IZSTR)}", fmt=NUM)
        L.c(r_transp, kol, f"={KL(kol)}${r_apj}*{_cenas_ref(s, _C_TRANSP)}", fmt=NUM)
        L.c(r_izm, kol, f"={KL(kol)}{r_izstr}+{KL(kol)}{r_transp}", fmt=NUM, b=True)
    for rr in (r_izstr, r_transp):
        rinda_kopa(rr)
    rinda_kopa(r_izm, b=True)

    # --- rezultāts
    L.c(r_vert, 1, "Vērtība uz celma, €", b=True, fons=GAISI_ZALS)
    L.c(r_vert_m3, 1, "Vērtība uz celma, €/m³", b=True, fons=GAISI_ZALS)
    for kol in list(sk_kol.values()) + [PED]:
        L.c(r_vert, kol, f"={KL(kol)}{r_ien}-{KL(kol)}{r_izm}", fmt=NUM, b=True, fons=GAISI_ZALS)
        L.c(r_vert_m3, kol, f"=IF({KL(kol)}{r_apj}=0,0,{KL(kol)}{r_vert}/{KL(kol)}{r_apj})", fmt=NUM, b=True,
            fons=GAISI_ZALS)

    # --- pārbaudes (dzīvas — mainot % Excel, statuss mainās)
    L.josla(r_parb_josla, 1, PED, "Pārbaudes")
    L.c(r_parb_proc, 1, "Sortimentu % summa = 100 %")
    L.c(r_parb_m3, 1, "Sortimentu m³ = sugas apjoms")
    for s, kol in sk_kol.items():
        x = KL(kol)
        L.c(r_parb_proc, kol, f'=IF({x}${r_apj}=0,"",IF(ABS({x}{r_proc_kopa}-1)<0.0001,"{ATBILST}","{NEATBILST}"))',
            h="center")
        L.c(r_parb_m3, kol, f'=IF({x}${r_apj}=0,"",IF(ABS({x}{r_m3_kopa}-{x}{r_apj})<0.005,"{ATBILST}","{NEATBILST}"))',
            h="center")
    for rr in (r_parb_proc, r_parb_m3):
        L.c(rr, PED, f'=IF(COUNTIF(B{rr}:{KL(PED - 1)}{rr},"{NEATBILST}")=0,"{ATBILST}","{NEATBILST}")', h="center",
            fons=GAISI_ZILS)
    _atbilst_cf(ws, f"B{r_parb_proc}:{KL(PED)}{r_parb_m3}")

    # --- paslēpj sugas bez apjoma un sortimentus bez apjoma (formulas paliek)
    for s, kol in sk_kol.items():
        if not c.apjomi.get(s):
            ws.column_dimensions[KL(kol)].hidden = True
    ar_apjomu = [s for s in SUGAS if c.apjomi.get(s)]
    pilnigi = all(abs(c.ipatsvaru_summa(s) - 1) <= 0.0001 for s in ar_apjomu)
    if pilnigi:          # ja kādai sugai % trūkst / nesakrīt — rāda visus sortimentus, lai tos var ievadīt
        for k in SORTIMENTI:
            if not any(c.ipatsvari.get(s, {}).get(k) for s in ar_apjomu):
                for rr in (r_proc[k], r_m3[k], r_eur[k]):
                    ws.row_dimensions[rr].hidden = True

    L.platumi(A=30, **{KL(k): 12 for k in sk_kol.values()}, J=14)
    ws.freeze_panes = "B6"
    ws.sheet_properties.tabColor = TUMSI_ZILS
    L.druka(ainava=False)
    return _CirtesRefs(lapa=lapa, platiba="$A$3", apjoms=f"$J${r_apj}", ienemumi=f"$J${r_ien}",
                       izmaksas=f"$J${r_izm}", vertiba=f"$J${r_vert}", parb_proc=f"$J${r_parb_proc}",
                       parb_m3=f"$J${r_parb_m3}")


# ---------------------------------------------------------------- Kopsavilkums

@dataclass
class _KopsRefs:
    tabula_kopa: int = 0
    vertiba: str = ""
    vertiba_m3: str = ""
    pelna: str = ""
    koksnes_cena: str = ""
    koksnes_cena_m3: str = ""
    platiba: str = ""
    zemes_cena: str = ""
    zemes_vertiba: str = ""
    papildu: str = ""
    gala_cena: str = ""
    apjoms: str = ""
    parbaudes: dict[str, str] = field(default_factory=dict)


def _kopsavilkums(wb, akts: Akts, parametri: Parametri, refs: dict[str, _CirtesRefs], P: Parbaudes,
                  apst: list[Apstaklis]) -> _KopsRefs:
    L = _Lapa(wb["Kopsavilkums"])
    ws = L.ws
    K = _KopsRefs()
    vieta = ", ".join(filter(None, [f"{akts.pagasts} pagasts" if akts.pagasts else None,
                                    f"{akts.novads} novads" if akts.novads else None]))
    L.virsraksts(f"Gala vērtējums — {akts.nosaukums or 'īpašums'}",
                 " · ".join(filter(None, [f"Kadastra nr. {akts.kadastrs or '—'}", vieta,
                                          f"piedāvājuma veids: {akts.piedavajuma_veids.lower()}"
                                          if akts.piedavajuma_veids else None])), 7)
    L.c(3, 1, " · ".join(filter(None, [f"Apsekots {akts.datums}" if akts.datums else None,
                                       akts.apsekoja])), krasa=PELEKS, i=True, apm=False)

    # --- cirtes veidi
    r = 5
    for k, t in enumerate(("Cirtes veids", "Platība, ha", "Cērtamais apjoms, m³", "Realizācijas ieņēmumi, €",
                           "Izmaksas, €", "Vērtība uz celma, €", "Vērtība uz celma, €/m³"), start=1):
        L.galva(r, k, t, h="left" if k == 1 else "center")
    ws.row_dimensions[r].height = 32
    r0 = r + 1
    for i, v in enumerate(CIRTES):
        rr = r0 + i
        L.c(rr, 1, CIRTES_NOSAUKUMI[v], b=v in refs, krasa=None if v in refs else PELEKS)
        if v in refs:
            R = refs[v]
            for kol, nos in ((2, "platiba"), (3, "apjoms"), (4, "ienemumi"), (5, "izmaksas"), (6, "vertiba")):
                L.c(rr, kol, f"={R.r(nos)}", fmt=NUM)
            L.c(rr, 7, f"=IF(C{rr}=0,0,F{rr}/C{rr})", fmt=NUM)
        else:
            for kol in range(2, 8):
                L.c(rr, kol, "—", krasa=PELEKS, h="center")
    rk = r0 + len(CIRTES)
    K.tabula_kopa = rk
    L.c(rk, 1, "KOPĀ", b=True, fons=GAISI_ZILS)
    for kol in range(2, 7):
        L.c(rk, kol, f"=SUM({KL(kol)}{r0}:{KL(kol)}{rk - 1})", fmt=NUM, b=True, fons=GAISI_ZILS)
    L.c(rk, 7, f"=IF(C{rk}=0,0,F{rk}/C{rk})", fmt=NUM, b=True, fons=GAISI_ZILS)
    K.apjoms = f"C{rk}"

    # --- pirkuma cena (kreisā puse)
    r = rk + 2
    L.josla(r, 1, 2, "Pirkuma cenas aprēķins", fons=TUMSI_ZILS, krasa="FFFFFF")
    rindas = [
        ("vertiba", "Kopējā koksnes vērtība uz celma, €", f"=F{rk}", NUM, None),
        ("vertiba_m3", "Vidējā koksnes vērtība uz celma, €/m³", f"=G{rk}", NUM, None),
        ("pelna", "Peļņas norma", parametri.pelnas_norma, PROC, "ievade"),
        ("koksnes_cena", "Koksnes pirkuma cena, €", None, NUM, "izcelt"),
        ("koksnes_cena_m3", "Koksnes pirkuma cena, €/m³", None, NUM, None),
        ("platiba", "Īpašuma kopplatība, ha", akts.platiba, NUM, None if akts.platiba is not None else "ievade"),
        ("zemes_cena", "Zemes cena, €/ha", parametri.zemes_cena_ha, NUM, "ievade"),
        ("zemes_vertiba", "Kopējā zemes vērtība, €", None, NUM, None),
        ("papildu", "Papildu izmaksas, €", parametri.papildu_izmaksas, NUM, "ievade"),
        ("gala_cena", "Gala īpašuma pirkuma cena, €", None, NUM, "gala"),
    ]
    adr = {}
    for i, (atsl, _, _, _, _) in enumerate(rindas):
        adr[atsl] = f"B{r + 1 + i}"
    formulas = {
        "koksnes_cena": f"={adr['vertiba']}*(1-{adr['pelna']})",
        "koksnes_cena_m3": f"=IF({K.apjoms}=0,0,{adr['koksnes_cena']}/{K.apjoms})",
        "zemes_vertiba": f"={adr['platiba']}*{adr['zemes_cena']}",
        "gala_cena": f"={adr['koksnes_cena']}+{adr['zemes_vertiba']}-{adr['papildu']}",
    }
    dv_proc = DataValidation(type="decimal", operator="between", formula1="0", formula2="1", showErrorMessage=True,
                             error="Peļņas norma no 0 % līdz 100 %.")
    dv_poz = DataValidation(type="decimal", operator="greaterThanOrEqual", formula1="0", showErrorMessage=True,
                            error="Ievadi skaitli (0 vai vairāk).")
    ws.add_data_validation(dv_proc)
    ws.add_data_validation(dv_poz)
    for i, (atsl, nos, v, fmt, veids) in enumerate(rindas):
        rr = r + 1 + i
        v = formulas.get(atsl, v)
        setattr(K, atsl, adr[atsl])
        if veids == "gala":
            L.c(rr, 1, nos.upper(), b=True, sz=12, krasa="FFFFFF", fons=ZALS)
            L.c(rr, 2, v, b=True, sz=12, krasa="FFFFFF", fons=ZALS, fmt=fmt)
            ws.row_dimensions[rr].height = 22
        elif veids == "ievade":
            L.c(rr, 1, nos)
            L.ievade(rr, 2, v if v is not None else 0, fmt=fmt)
            (dv_proc if fmt == PROC else dv_poz).add(adr[atsl])
        elif veids == "izcelt":
            L.c(rr, 1, nos, b=True, fons=GAISI_ZALS)
            L.c(rr, 2, v, b=True, fons=GAISI_ZALS, fmt=fmt)
        else:
            L.c(rr, 1, nos)
            L.c(rr, 2, v, fmt=fmt)

    # --- datu pārbaude (labā puse, dzīvas formulas, kur dati var mainīties)
    L.josla(r, 4, 7, "Datu pārbaude", fons=TUMSI_ZILS, krasa="FFFFFF")
    vis = list(refs.values())

    def visi(nos):
        return ",".join(f'{R.r(nos)}="{ATBILST}"' for R in vis) or "TRUE"

    def static(atsl):
        return ATBILST if P[atsl].statuss != KLUDA else NEATBILST

    summa_apj = "+".join(R.r("apjoms") for R in vis) or "0"
    summa_vert = "+".join(f"({R.r('ienemumi')}-{R.r('izmaksas')})" for R in vis) or "0"
    parb = [
        ("dati", "Obligātā informācija aktā", static("dati")),
        ("sugas", "Sugu apjomi = cirtes apjoms (akts)", static("sugas")),
        ("cirtes", "Ciršu apjomi = kopējais cērtamais apjoms (akts)", static("cirtes")),
        ("proc", "Sortimentu % = 100 % visām sugām", f'=IF(AND({visi("parb_proc")}),"{ATBILST}","{NEATBILST}")'),
        ("m3", "Sortimentu m³ = sugas apjoms", f'=IF(AND({visi("parb_m3")}),"{ATBILST}","{NEATBILST}")'),
        ("platiba", "Ciršu platība ≤ īpašuma platība",
         f'=IF(B{rk}<={adr["platiba"]}+0.000001,"{ATBILST}","{NEATBILST}")'),
        ("formulas", "Formulas aprēķinātas bez kļūdām", f'=IF(ISERROR({adr["gala_cena"]}),"{NEATBILST}","{ATBILST}")'),
        ("kopsavilkums", "Kopsavilkums = detalizētie aprēķini",
         f'=IFERROR(IF(AND(ABS({K.apjoms}-({summa_apj}))<0.005,ABS(F{rk}-({summa_vert}))<0.01),'
         f'"{ATBILST}","{NEATBILST}"),"{NEATBILST}")'),
    ]
    for i, (atsl, nos, v) in enumerate(parb):
        rr = r + 1 + i
        L.c(rr, 4, nos)
        for k in (5, 6):
            L.c(rr, k, None)
        ws.merge_cells(start_row=rr, start_column=4, end_row=rr, end_column=6)
        L.c(rr, 7, v, h="center")
        K.parbaudes[atsl] = f"G{rr}"
    _atbilst_cf(ws, f"G{r + 1}:G{r + len(parb)}")
    rr = r + len(parb) + 1
    riski = sum(a.risks for a in apst)
    for i, (nos, v) in enumerate((("Akta paziņojumi (kļūdas / brīdinājumi)", f"{P.kludas} / {P.bridinajumi}"),
                                  ("Riski, kuru dēļ jāpārskata izmaksas", str(riski)))):
        L.c(rr + i, 4, nos)
        for k in (5, 6):
            L.c(rr + i, k, None)
        ws.merge_cells(start_row=rr + i, start_column=4, end_row=rr + i, end_column=6)
        bridina = (i == 0 and (P.kludas or P.bridinajumi)) or (i == 1 and riski)
        L.c(rr + i, 7, v, h="center", b=bool(bridina), krasa=SARKANS if bridina else None,
            fons=RISKS if bridina else None)
    L.c(rr + 2, 4, "Sīkāk — lapā Avots_piezīmes.", krasa=PELEKS, i=True, apm=False)

    beigas = r + len(rindas) + 2
    L.c(beigas, 1, "Dzeltenās šūnas var mainīt (arī cenas lapā Cenas_sortimenti) — viss pārrēķinās automātiski. "
                   "Standarta izmaksas nav mainītas riska dēļ; tās jāpārskata, ja to norāda Avots_piezīmes.",
        krasa=PELEKS, i=True, apm=False)
    L.c(beigas + 1, 1, f"Sagatavots {date.today():%d.%m.%Y} · avots: {akts.faila_nosaukums or 'apsekošanas akts'}",
        krasa=PELEKS, i=True, apm=False)
    L.platumi(A=40, B=17, C=17, D=19, E=15, F=17, G=17)
    ws.sheet_properties.tabColor = ZALS
    L.druka()
    return K


# ---------------------------------------------------------------- Avots_piezīmes

AVOTA_LAPA = "Avots_piezīmes"


def _avots(wb, akts: Akts, apst: list[Apstaklis], P: Parbaudes) -> None:
    L = _Lapa(wb[AVOTA_LAPA])
    ws = L.ws
    PL = {"A": 34, "B": 46, "C": 70}
    L.virsraksts("Apsekošanas akta dati, piezīmes un riski",
                 f"Avots: {akts.faila_nosaukums or 'apsekošanas akts'}", 3)

    def kv(rr, nos, v, **kw):
        L.c(rr, 1, nos, b=True)
        L.c(rr, 2, v, wrap=True, **kw)
        L.c(rr, 3, None)
        ws.merge_cells(start_row=rr, start_column=2, end_row=rr, end_column=3)
        if isinstance(v, str):
            ws.row_dimensions[rr].height = _augstums(v, PL["B"] + PL["C"])

    r = 4
    L.josla(r, 1, 3, "Vispārīgā informācija", fons=TUMSI_ZILS, krasa="FFFFFF")
    dati = [
        ("Īpašuma nosaukums", akts.nosaukums), ("Kadastra numurs", akts.kadastrs), ("Pagasts", akts.pagasts),
        ("Novads", akts.novads), ("Piedāvājuma veids", akts.piedavajuma_veids),
        ("Īpašuma kopplatība, ha", akts.platiba), ("Kopējā koksnes krāja, m³", akts.kraja),
        ("Kopā cērtamais apjoms (aktā), m³", akts.certamais_akta),
        ("Apsekošanas datums", akts.datums), ("Apsekotājs", akts.apsekoja),
        ("Meža inventarizācijas gads", akts.inv_gads), ("Taksācijas statuss", akts.taksacija),
        ("Aprēķina veids", akts.aprekina_veids), ("Realizācija", akts.apstakli.get("realizacija")),
    ]
    for nos, v in dati:
        r += 1
        if v is None:
            kv(r, nos, "Nav norādīts aktā", krasa=SARKANS, i=True)
        elif isinstance(v, float):
            kv(r, nos, v, fmt=NUM, h="left")
        else:
            kv(r, nos, str(v))

    r += 2
    L.josla(r, 1, 3, "Plānotā saimnieciskā darbība (aktā)", fons=TUMSI_ZILS, krasa="FFFFFF")
    for v in CIRTES:
        c = akts.cirtes[v]
        r += 1
        if c.ir:
            sugas = ", ".join(f"{s} {sk(m)}" for s, m in c.apjomi.items() if m)
            kv(r, CIRTES_NOSAUKUMI[v], f"{sk(c.platiba or 0)} ha · {sk(c.apjoms)} m³ ({sugas})")
        else:
            kv(r, CIRTES_NOSAUKUMI[v], "Nav paredzēta", krasa=PELEKS)

    r += 2
    L.josla(r, 1, 3, "Apstākļi un riski", fons=TUMSI_ZILS, krasa="FFFFFF")
    r += 1
    L.c(r, 1, "Iekrāsotie apstākļi var palielināt izstrādes izmaksas, samazināt realizējamo apjomu vai ierobežot "
              "saimniecisko darbību. Standarta izmaksas nav mainītas — pārskati tās pēc vajadzības.",
        krasa=PELEKS, i=True, apm=False, wrap=True)
    ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=3)
    ws.row_dimensions[r].height = 30
    r += 1
    for k, t in enumerate(("Rādītājs", "Apsekošanas aktā", "Ietekme — kas jāpārskata"), start=1):
        L.galva(r, k, t, h="left")
    for a in apst:
        r += 1
        fons = RISKS if a.risks else None
        L.c(r, 1, a.raditajs, b=a.risks, fons=fons, wrap=True)
        L.c(r, 2, a.vertiba, fons=fons, wrap=True)
        L.c(r, 3, a.ietekme or "—", fons=fons, wrap=True, krasa=None if a.risks else PELEKS)
        ws.row_dimensions[r].height = max(_augstums(a.vertiba, PL["B"]), _augstums(a.ietekme, PL["C"]))

    kom = [("Pievešana, reljefs", akts.komentari.get("pievesana")), ("Vispārīgi", akts.komentari.get("visparigi")),
           ("Kaimiņu īpašumi", akts.komentari.get("kaimini"))]
    kom = [(n, t) for n, t in kom if t]
    if kom:
        r += 2
        L.josla(r, 1, 3, "Apsekotāja komentāri", fons=TUMSI_ZILS, krasa="FFFFFF")
        for nos, t in kom:
            r += 1
            kv(r, nos, t, v_al="top")

    ier = [n for n in akts.nogabali if n.ierobezojumi]
    if ier:
        r += 2
        L.josla(r, 1, 3, "Nogabali ar ierobežojumiem", fons=TUMSI_ZILS, krasa="FFFFFF")
        r += 1
        for k, t in enumerate(("Nogabals", "Platība, cirtes veids", "Ierobežojums"), start=1):
            L.galva(r, k, t, h="left")
        for n in ier:
            r += 1
            L.c(r, 1, f"{n.nr}. nog.")
            L.c(r, 2, " · ".join(filter(None, [f"{sk(n.platiba)} ha" if n.platiba else None, n.cirte])))
            L.c(r, 3, "; ".join(n.ierobezojumi), wrap=True)

    r += 2
    L.josla(r, 1, 3, "Datu pārbaude", fons=TUMSI_ZILS, krasa="FFFFFF")
    r += 1
    for k, t in enumerate(("Līmenis", "Pārbaude · vieta", "Paziņojums"), start=1):
        L.galva(r, k, t, h="left")
    ir = False
    for p in P.saraksts:
        for z in p.pazinojumi:
            r += 1
            ir = True
            kl = z.limenis == KLUDA
            L.c(r, 1, "Kļūda" if kl else "Brīdinājums", b=True, krasa=SARKANS if kl else None,
                fons=RISKS if kl else None)
            L.c(r, 2, " · ".join(filter(None, [p.nosaukums, z.vieta])), wrap=True, fons=RISKS if kl else None)
            L.c(r, 3, z.teksts, wrap=True, fons=RISKS if kl else None)
            ws.row_dimensions[r].height = max(_augstums(z.teksts, PL["C"]),
                                              _augstums(p.nosaukums + z.vieta, PL["B"]))
    if not ir:
        r += 1
        kv(r, "—", "Neatbilstības un trūkstoša informācija nav konstatēta.", krasa=ZALS)
    L.platumi(**PL)
    ws.sheet_properties.tabColor = PELEKS
    L.druka(ainava=False)


# ---------------------------------------------------------------- galvenā funkcija

def izveidot(akts: Akts, cenas: Cenas, parametri: Parametri, P: Parbaudes, apst: list[Apstaklis],
             rez: Rezultats, *, cenu_avots: str = "standarta cenas", ierakstit_vertibas: bool = True) -> Fails:
    wb = Workbook()
    wb.active.title = "Kopsavilkums"
    wb.create_sheet(CENU_LAPA)
    for v in akts.paredzetas:
        wb.create_sheet(CIRTES_LAPAS[v])
    wb.create_sheet(AVOTA_LAPA)

    _cenu_lapa(wb, akts, cenas, cenu_avots)
    refs = {v: _cirtes_lapa(wb, akts, v) for v in akts.paredzetas}
    K = _kopsavilkums(wb, akts, parametri, refs, P, apst)

    # --- pārbaudes Nr. 7–8: aprēķina visas formulas un salīdzina ar aprēķinu Python pusē
    a = Aprekinatajs(wb)
    kludas = []
    for lapa, adr in visas_formulas(wb):
        v = a.vertiba(lapa, adr)
        if isinstance(v, Kluda):
            kludas.append(f"{lapa}!{adr}: {v}")
    pf, pk = P["formulas"], P["kopsavilkums"]
    pf.veikta = pk.veikta = True
    pf.pazinojumi.clear()
    pk.pazinojumi.clear()
    for k in kludas[:10]:
        pf.kluda(f"Formula atgriež kļūdu — {k}")
    vert = {n: a.vertiba("Kopsavilkums", getattr(K, n)) for n in
            ("apjoms", "vertiba", "vertiba_m3", "koksnes_cena", "koksnes_cena_m3", "zemes_vertiba", "gala_cena")}
    sagaid = {"apjoms": rez.apjoms, "vertiba": rez.vertiba, "vertiba_m3": rez.vertiba_m3,
              "koksnes_cena": rez.koksnes_cena, "koksnes_cena_m3": rez.koksnes_cena_m3,
              "zemes_vertiba": rez.zemes_vertiba, "gala_cena": rez.gala_cena}
    for n, v in vert.items():
        if isinstance(v, Kluda) or abs(float(v) - sagaid[n]) > 0.005:
            pf.kluda(f"Kopsavilkuma rādītājs „{n}” formulā {v}, pārbaudes aprēķinā {sk(sagaid[n])}.")
    for v, R in refs.items():
        cr = rez.cirtes[v]
        fv = a.vertiba(R.lapa, R.vertiba.replace("$", ""))
        if isinstance(fv, Kluda) or abs(float(fv) - cr.vertiba) > 0.005:
            pf.kluda(f"Lapas {R.lapa} vērtība uz celma formulā {fv}, pārbaudes aprēķinā {sk(cr.vertiba)}.")
    if a.vertiba("Kopsavilkums", K.parbaudes["kopsavilkums"]) != ATBILST:
        pk.kluda("Kopsavilkuma summas nesakrīt ar cirtes lapu summām.")

    _avots(wb, akts, apst, P)   # pēc formulu pārbaudes — lai tās rezultāts ir arī paziņojumu sarakstā

    wb.calculation = CalcProperties(fullCalcOnLoad=True)
    wb.properties.creator = "Baltu Koks · automatizācijas platforma"
    wb.properties.title = f"Gala vērtējums — {akts.nosaukums or ''} {akts.kadastrs or ''}".strip()
    buf = io.BytesIO()
    wb.save(buf)
    saturs = buf.getvalue()
    if ierakstit_vertibas:
        a2 = Aprekinatajs(wb)
        saturs = _ierakstit_vertibas(saturs, wb, a2)
    return Fails(saturs=saturs, nosaukums=faila_nosaukums(akts),
                 vertibas={n: (float(v) if not isinstance(v, Kluda) else math.nan) for n, v in vert.items()})


# ---------------------------------------------------------------- aprēķināto vērtību ierakstīšana

_FORMULA_SUNA = re.compile(r'<c r="([A-Z]+\d+)"([^>]*)><f>(.*?)</f><v\s*/?>(?:</v>)?</c>', re.S)


def _ierakstit_vertibas(saturs: bytes, wb, a: Aprekinatajs) -> bytes:
    """Formulu šūnām pievieno <v> (aprēķināto vērtību) — Excel to pārrēķina, priekšskatījumi to rāda."""
    lapas = {f"xl/worksheets/sheet{i + 1}.xml": ws.title for i, ws in enumerate(wb.worksheets)}
    ien, izv = zipfile.ZipFile(io.BytesIO(saturs)), io.BytesIO()
    with zipfile.ZipFile(izv, "w", zipfile.ZIP_DEFLATED) as z:
        for info in ien.infolist():
            dati = ien.read(info.filename)
            if info.filename in lapas:
                lapa = lapas[info.filename]

                def aizvietot(m, lapa=lapa):
                    adr, atr, f = m.group(1), m.group(2), m.group(3)
                    v = a.vertiba(lapa, adr)
                    atr = re.sub(r'\s*t="[^"]*"', "", atr)
                    if isinstance(v, Kluda):
                        return f'<c r="{adr}"{atr} t="e"><f>{f}</f><v>{escape(v.kods.split()[0])}</v></c>'
                    if isinstance(v, bool):
                        return f'<c r="{adr}"{atr} t="b"><f>{f}</f><v>{int(v)}</v></c>'
                    if isinstance(v, str):
                        return f'<c r="{adr}"{atr} t="str"><f>{f}</f><v>{escape(v)}</v></c>'
                    if v is None:
                        return m.group(0)
                    return f'<c r="{adr}"{atr}><f>{f}</f><v>{repr(float(v))}</v></c>'

                dati = _FORMULA_SUNA.sub(aizvietot, dati.decode("utf-8")).encode("utf-8")
            z.writestr(info, dati)
    return izv.getvalue()
