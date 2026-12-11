"""Provizoriskais akts (Excel) pēc uzņēmuma veidnes dati/veidnes/provizoriskais_akts.xlsx.

1. lapa "Priekšvērtējums" — veidnes šūnas: nosaukums, kadastrs, novads, pagasts, kopējā platība;
   nogabali / platība / m³ pa cirtes veidiem (kailcirte, kopšanas, izlases, apaugums); cirsmas
   un īpašuma vērtība; pievešanas apstākļi, komentāri, ierobežojumi; MZP — ortofoto ar kartē
   iezīmētajām cirsmām.
2. lapa "Gala atskaite" — viss gala aprēķins: kopsavilkums, cirsmas, platības un apjomi pa
   cirtes veidiem, apjoms pa sugām, sortimenti (apjoms × cena), finanses, piezīmes.

Tīra loģika (openpyxl + Pillow), bez Streamlit.
"""
from __future__ import annotations

import io
import os
from dataclasses import dataclass, field
from datetime import date

from openpyxl import load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from .cirtes import NOSAUKUMS_UZ_VEIDU
from .formula import SUGU_NOSAUKUMI

KOLONNU_NOSAUKUMI = {"P": "Priede", "E": "Egle", "B": "Bērzs", "Ma": "Melnalksnis", "A": "Apse",
                     "Ba": "Baltalksnis", "Oz/Os": "Ozols, osis", "Citi": "Citas sugas"}

VEIDNE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                      "dati", "veidnes", "provizoriskais_akts.xlsx")
LAPA_AKTS, LAPA_ATSKAITE = "Priekšvērtējums", "Gala atskaite"

# Kartes statuss -> veidnes rinda (nogabali / platība / m³)
AKTA_RINDAS = {"Kailcirte": 6, "Kailcirte pēc caurmēra": 6, "Kopšanas cirte": 8, "Izlases cirte": 10,
               "Apaugums": 12}
MZP_SUNA, MZP_KOLONNAS, MZP_PEDEJA_RINDA = "F11", "FGHIJKLMNO", 36


@dataclass
class AktaDati:
    nosaukums: str = ""
    kadastrs: str = ""
    novads: str = ""
    pagasts: str = ""
    kopeja_platiba: float | None = None
    cirsmas_vertiba: float | None = None     # max iegādes summa, EUR
    ipasuma_vertiba: float | None = None     # EUR (ievada lietotājs)
    pievesana: str = ""
    attalums_m: float | None = None
    komentari: str = ""
    ierobezojumi: str = ""
    autors: str | None = None
    cenradis: str = ""                       # cenrāža variants (informācijai)
    datums: date = field(default_factory=date.today)


def faila_nosaukums(d: AktaDati) -> str:
    """NĪ_<Nosaukums>_<kadastrs>.xlsx — tikai burti, cipari, '_' un '-' (der arī tīkla mapei)."""
    def tirs(t: str) -> str:
        t = "".join(c if (c.isalnum() or c in "-_") else "_" for c in (t or "").strip())
        while "__" in t:
            t = t.replace("__", "_")
        return t.strip("_")
    dalas = [x for x in (tirs(d.nosaukums), tirs(d.kadastrs)) if x]
    return "NĪ_" + "_".join(dalas or ["priekšvērtējums"]) + ".xlsx"


# --- Stils (kā veidnē: Calibri, plānas līnijas, gaiši dzeltens fons virsrakstiem) -------------
_PLANA = Side(style="thin")
_RAMIS = Border(left=_PLANA, right=_PLANA, top=_PLANA, bottom=_PLANA)
_FONS = PatternFill("solid", fgColor="FFF2CC")
_FONS_KOPA = PatternFill("solid", fgColor="F2F2F2")
F_EUR, F_M3, F_HA, F_PROC, F_SK = "#,##0", "#,##0.00", "0.00", "0.0%", "0"


def _galva(ws, rinda: int, kol: int, teksts: str, platums: int = 1) -> None:
    c = ws.cell(rinda, kol, teksts)
    c.font = Font(name="Calibri", size=11, bold=True)
    c.fill = _FONS
    c.border = _RAMIS
    c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    if platums > 1:
        ws.merge_cells(start_row=rinda, start_column=kol, end_row=rinda, end_column=kol + platums - 1)
        for k in range(kol + 1, kol + platums):
            ws.cell(rinda, k).border = _RAMIS


def _vertiba(ws, rinda: int, kol: int, v, formats: str | None = None, bold: bool = False,
             fons: PatternFill | None = None, pa_kreisi: bool = False):
    c = ws.cell(rinda, kol, v)
    c.font = Font(name="Calibri", size=11, bold=bold)
    c.border = _RAMIS
    if formats:
        c.number_format = formats
    if fons:
        c.fill = fons
    gars = isinstance(v, str) and len(v) > 28
    c.alignment = Alignment(horizontal="left" if (pa_kreisi or isinstance(v, str)) else None,
                            vertical="center", wrap_text=gars)
    return c


def _sadala(ws, rinda: int, teksts: str, platums: int) -> int:
    c = ws.cell(rinda, 1, teksts)
    c.font = Font(name="Calibri", size=12, bold=True)
    return rinda + 1


def _tabula(ws, rinda: int, galvas: list[str], dati: list[list], formati: list[str | None],
            kopa: list | None = None) -> int:
    for k, g in enumerate(galvas, start=1):
        _galva(ws, rinda, k, g)
    rinda += 1
    for r in dati:
        for k, (v, f) in enumerate(zip(r, formati), start=1):
            _vertiba(ws, rinda, k, v, f)
        rinda += 1
    if kopa is not None:
        for k, (v, f) in enumerate(zip(kopa, formati), start=1):
            _vertiba(ws, rinda, k, v, f, bold=True, fons=_FONS_KOPA)
        rinda += 1
    return rinda + 1


# --- 1. lapa ---------------------------------------------------------------------------------

def _mzp_izmers(ws) -> tuple[int, int]:
    """MZP attēla izmērs pikseļos: kolonnas F–O platumā, līdz MZP_PEDEJA_RINDA."""
    def kol_px(burts):
        d = ws.column_dimensions.get(burts)
        w = d.width if (d is not None and d.customWidth and d.width) else 8.43
        return int(w * 7 + 5)
    platums = sum(kol_px(b) for b in MZP_KOLONNAS)
    augstums = 0
    for r in range(11, MZP_PEDEJA_RINDA + 1):
        h = ws.row_dimensions[r].height or ws.sheet_format.defaultRowHeight or 14.4
        augstums += int(round(h * 96 / 72))
    return platums, augstums


def mzp_izmers_veidnei(veidne: str = VEIDNE) -> tuple[int, int]:
    wb = load_workbook(veidne)
    return _mzp_izmers(wb[LAPA_AKTS])


def _aizpildit_aktu(ws, d: AktaDati, pa_veidiem: list[dict], mzp_png: bytes | None) -> None:
    ws["F3"] = d.nosaukums or None
    ws["H3"] = int(d.kadastrs) if (d.kadastrs or "").isdigit() else (d.kadastrs or None)
    ws["J3"] = d.novads or None
    ws["L3"] = d.pagasts or None
    if d.kopeja_platiba is not None:
        ws["N3"] = round(d.kopeja_platiba, 2)
        ws["N3"].number_format = F_HA
    grupas: dict[int, dict] = {}
    for g in pa_veidiem:
        r = AKTA_RINDAS.get(g["statuss"])
        if r is None:
            continue
        x = grupas.setdefault(r, {"nogabali": [], "platiba": 0.0, "m3": 0.0})
        x["nogabali"] += g["nogabali"]
        x["platiba"] += g["platiba"]
        x["m3"] += g["m3"]
    for r, x in grupas.items():
        ws[f"B{r}"] = ";".join(x["nogabali"])
        ws[f"B{r}"].alignment = Alignment(wrap_text=True, vertical="center")
        ws[f"C{r}"] = round(x["platiba"], 2)
        ws[f"C{r}"].number_format = F_HA
        ws[f"D{r}"] = int(round(x["m3"]))
        ws[f"D{r}"].number_format = F_SK
    if d.cirsmas_vertiba is not None:
        ws["K6"] = int(round(d.cirsmas_vertiba))
    if d.ipasuma_vertiba is not None:
        ws["N6"] = int(round(d.ipasuma_vertiba))
    if d.pievesana:
        ws["C14"] = d.pievesana
    if d.attalums_m is not None:
        ws["B15"] = f"{d.attalums_m:g}m"
    if d.komentari:
        ws["B18"] = d.komentari
    if d.ierobezojumi:
        ws["B25"] = d.ierobezojumi
    if mzp_png:
        from openpyxl.drawing.image import Image as XLImage  # noqa: PLC0415
        img = XLImage(io.BytesIO(mzp_png))
        w, h = _mzp_izmers(ws)
        merogs = min(w / img.width, h / img.height)
        img.width, img.height = int(img.width * merogs), int(img.height * merogs)
        ws.add_image(img, MZP_SUNA)
    ws.page_setup.orientation = "landscape"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 1
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_area = f"B2:O{MZP_PEDEJA_RINDA + 1}"


# --- 2. lapa ---------------------------------------------------------------------------------

def _gala_atskaite(ws, d: AktaDati, rindas: list[dict], pa_veidiem: list[dict], fin,
                   piezimes: list[str]) -> None:
    ws.sheet_view.showGridLines = False
    for k, w in enumerate([24, 22, 12, 16, 16, 10, 10, 12, 13, 13], start=1):
        ws.column_dimensions[get_column_letter(k)].width = w
    c = ws.cell(1, 1, "Gala atskaite")
    c.font = Font(name="Calibri", size=16, bold=True)
    info = " · ".join(x for x in (d.nosaukums, f"kad. apz. {d.kadastrs}" if d.kadastrs else "",
                                  f"{d.datums:%d.%m.%Y}", d.autors or "") if x)
    ws.cell(2, 1, info).font = Font(name="Calibri", size=11, color="595959")
    r = 4

    # Kopsavilkums
    platiba = sum(g["platiba"] for g in pa_veidiem)
    segums = fin.ienemumi_kopa - fin.izdevumi_kopa
    r = _sadala(ws, r, "Kopsavilkums", 2)
    kops = [
        ("Cērtamā platība, ha", platiba, F_HA),
        ("Cērtamais apjoms, m³", fin.kopejais_m3, F_M3),
        ("Ieņēmumi no sortimentiem, EUR", fin.ienemumi_kopa, F_EUR),
        ("Izdevumi, EUR", fin.izdevumi_kopa, F_EUR),
        (f"Peļņas rezerve ({fin.pelna / segums:.0%}), EUR" if segums else "Peļņas rezerve, EUR", fin.pelna, F_EUR),
        ("MAKSIMĀLĀ IEGĀDES SUMMA, EUR", fin.max_iegades_summa, F_EUR),
        ("Cena, EUR/m³", fin.cena_eur_m3, "0.00"),
        ("Cena, EUR/ha", fin.max_iegades_summa / platiba if platiba else None, F_EUR),
    ]
    for nos, v, f in kops:
        bold = nos.startswith("MAKSIMĀLĀ")
        _vertiba(ws, r, 1, nos, bold=bold, fons=_FONS if bold else None)
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=2)
        ws.cell(r, 2).border = _RAMIS
        _vertiba(ws, r, 3, v, f, bold=bold, fons=_FONS if bold else None)
        ws.merge_cells(start_row=r, start_column=3, end_row=r, end_column=4)
        ws.cell(r, 4).border = _RAMIS
        r += 1
    r += 1

    # Cirsmas
    r = _sadala(ws, r, "Cirsmas (pēc kartē iezīmētā)", 10)
    galvas = ["Nr.", "Cirtes veids", "Platība, ha", "Meža tips", "Formula", "H, m", "D, cm",
              "G, m²/ha", "Krāja, m³/ha", "Apjoms, m³"]
    dati = [[x["Nr."], x["Cirtes veids"], x["Platība ha"], x["Meža tips"], x["Formula"], x["H m"],
             x["D cm"], x["G m²/ha"], x["m³/ha"], x["Apjoms m³"]] for x in rindas]
    kopa = ["Kopā", "", round(sum(x["Platība ha"] or 0 for x in rindas), 2), "", "", None, None, None, None,
            fin.kopejais_m3]
    r = _tabula(ws, r, galvas, dati, [None, None, F_HA, None, None, F_SK, F_SK, "0.0", F_SK, F_M3], kopa)

    # Pa cirtes veidiem
    r = _sadala(ws, r, "Platības un apjomi pa cirtes veidiem", 7)
    pa_fin = fin.pa_veidiem or {}
    dati = []
    for g in pa_veidiem:
        f_ = pa_fin.get(NOSAUKUMS_UZ_VEIDU.get(g["statuss"]), {})
        dati.append([g["statuss"], ";".join(g["nogabali"]), g["platiba"], g["m3"],
                     f_.get("ienemumi"), f_.get("izdevumi"), f_.get("segums")])
    kopa = ["Kopā", "", round(platiba, 2), fin.kopejais_m3, fin.ienemumi_kopa, fin.izdevumi_kopa, segums]
    r = _tabula(ws, r, ["Cirtes veids", "Nogabali", "Platība, ha", "Apjoms, m³", "Ieņēmumi, EUR",
                        "Izdevumi, EUR", "Segums, EUR"],
                dati, [None, None, F_HA, F_M3, F_EUR, F_EUR, F_EUR], kopa)

    # Pa sugām
    r = _sadala(ws, r, "Apjoms pa sugām", 3)
    kop_m3 = sum(fin.pa_sugam_m3.values()) or 1
    dati = [[f"{SUGU_NOSAUKUMI.get(s, s)} ({s})", m3, m3 / kop_m3] for s, m3 in fin.pa_sugam_m3.items()]
    r = _tabula(ws, r, ["Suga", "Apjoms, m³", "Daļa"], dati, [None, F_M3, F_PROC],
                ["Kopā", fin.kopejais_m3, 1.0 if fin.pa_sugam_m3 else None])

    # Sortimenti
    r = _sadala(ws, r, "Sortimenti (apjoms × cena)", 7)
    dati = [[x["Cirte"], KOLONNU_NOSAUKUMI.get(x["Suga"], x["Suga"]), x["Sortiments"], x["Īpatsvars"],
             x["Apjoms m3"], x["Cena EUR/m3"], x["Summa EUR"]] for x in fin.detalas if x["Apjoms m3"]]
    r = _tabula(ws, r, ["Cirtes veids", "Suga", "Sortiments", "Iznākums", "Apjoms, m³", "Cena, EUR/m³",
                        "Summa, EUR"], dati, [None, None, None, F_PROC, F_M3, "0.00", F_EUR],
                ["Kopā", "", "", None, fin.kopejais_m3, None, fin.ienemumi_kopa])

    # Finanses
    r = _sadala(ws, r, "Finanses", 3)
    m3 = fin.kopejais_m3 or 0
    dati = [["Ieņēmumi no sortimentiem", None, fin.ienemumi_kopa]]
    dati += [[p, (e / m3 if m3 else None), -e] for p, e in fin.izdevumi.items()]
    dati += [["Peļņas rezerve", None, -fin.pelna]]
    r = _tabula(ws, r, ["Pozīcija", "EUR/m³", "EUR"], dati, [None, "0.00", F_EUR],
                ["MAKSIMĀLĀ IEGĀDES SUMMA", fin.cena_eur_m3, fin.max_iegades_summa])

    if piezimes:
        r = _sadala(ws, r, "Piezīmes un brīdinājumi", 10)
        for p in piezimes:
            c = ws.cell(r, 1, p)
            c.alignment = Alignment(wrap_text=True, vertical="top")
            ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=10)
            ws.row_dimensions[r].height = 15 * (1 + len(p) // 140)
            r += 1
    if d.cenradis:
        r += 1
        ws.cell(r, 1, f"Cenrādis: {d.cenradis}").font = Font(name="Calibri", size=9, color="7F7F7F")
    ws.page_setup.orientation = "landscape"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True


def provizoriskais_akts(d: AktaDati, rindas: list[dict], pa_veidiem: list[dict], fin,
                        mzp_png: bytes | None = None, piezimes: list[str] | None = None,
                        veidne: str = VEIDNE) -> bytes:
    """Aizpildīta veidne (.xlsx baiti).

    rindas — cirsmu tabula (Nr., Cirtes veids, Platība ha, Meža tips, Formula, H m, D cm, G m²/ha,
    m³/ha, Apjoms m³); pa_veidiem — [{statuss, nogabali, platiba, m3}]; fin — FinansuRezultats.
    """
    wb = load_workbook(veidne)
    _aizpildit_aktu(wb[LAPA_AKTS], d, pa_veidiem, mzp_png)
    ws2 = wb[LAPA_ATSKAITE] if LAPA_ATSKAITE in wb.sheetnames else wb.create_sheet(LAPA_ATSKAITE)
    _gala_atskaite(ws2, d, rindas, pa_veidiem, fin, piezimes or [])
    wb.active = 0
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


__all__ = ["AKTA_RINDAS", "AktaDati", "faila_nosaukums", "mzp_izmers_veidnei", "provizoriskais_akts"]
