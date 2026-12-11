"""Iepirkuma akts un izziņa (Excel) katram pārdevējam — no Simonas Excel sagatavēm.

Šūnu adreses atbilst dati/ligumu_sagataves/iepirkuma_akts.xlsx un izzina.xlsx. Ja sagatavi maina,
jāpārbauda arī šeit esošās adreses.
"""
from __future__ import annotations

import copy
import io
import os

import openpyxl

from ligumu_gen import teksts as T
from ligumu_gen.docx_gen import SAGATAVJU_MAPE
from ligumu_gen.modelis import LigumaDati, Maksajums, Pardevejs

AKTS = "iepirkuma_akts.xlsx"
IZZINA = "izzina.xlsx"


def _vieta1(ip) -> str:
    return f"\"{ip.nosaukums or T.TUKSS}\", {ip.pagasts or T.TUKSS} pagasts, {ip.novads or T.TUKSS} novads"


def _vieta(dati: LigumaDati) -> str:
    return "; ".join(_vieta1(ip) for ip in dati.ipasumi)


def _zemes_vienibas(ip) -> str:
    return ", ".join(dict.fromkeys(c.kadastrs for c in ip.cirsmas if c.kadastrs)) or ip.kadastra_nr


def _cirsanas_tiesibas(dati: LigumaDati, zv_teksts: str) -> str:
    ips = dati.ipasumi
    dalas = [f"{_vieta1(ip)}{zv_teksts}{_zemes_vienibas(ip) or T.TUKSS}" for ip in ips]
    return ("Ciršanas tiesības īpašumā " if len(ips) == 1 else "Ciršanas tiesības īpašumos ") + "; ".join(dalas)


def _apliecinajumi(dati: LigumaDati) -> str:
    apl = [a for a in dati.apliecinajumi if a.nr]
    nr = " un Nr. ".join(a.nr for a in apl) or T.TUKSS
    datumi = ", ".join(dict.fromkeys(T.datums_iss(a.datums) + "." for a in apl if a.datums)) or "__.__.____."
    return f"apliecinājumi koku ciršanai Nr.{nr},\nizdoti {datumi}, {dati.virsmeznieciba or T.TUKSS} virsmežniecībā"


def _saglabat(wb) -> bytes:
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def akts(dati: LigumaDati, rekv: dict, p: Pardevejs, m: Maksajums, paraksta_vards: str,
         sagatave: str | None = None) -> bytes:
    wb = openpyxl.load_workbook(sagatave or os.path.join(SAGATAVJU_MAPE, AKTS))
    ws = wb.active
    datums = "Datums skatāms laika zīmogā" if dati.e_paraksts else T.datums_iss(dati.datums)
    izd = float(rekv.get("izdevumi_proc", 25))
    iin = float(rekv.get("iin_proc", 10))
    ws["U4"] = p.akta_nr or "__/26"
    ws["L6"] = datums
    ws["H8"], ws["W8"] = p.vards, p.personas_kods
    ws["H9"] = p.adrese
    ws["H10"], ws["W10"] = p.banka, p.konts
    ws["H11"] = _vieta(dati)
    ws["H14"], ws["W14"] = rekv.get("nosaukums", "").replace("“", "\"").replace("”", "\""), rekv.get("reg_nr", "")
    ws["H15"] = rekv.get("adrese", "")
    ws["H16"], ws["W16"] = rekv.get("banka", ""), rekv.get("konts", "")
    ws["H17"] = _vieta(dati)
    ws["B24"] = _cirsanas_tiesibas(dati, "/ kadastra apzīmējums ") + " /" + _apliecinajumi(dati)
    ws["W24"] = m.summa
    ws["B35"] = f"Izdevumi  {izd:g}%"
    ws["H35"] = f"=ROUND(AA34*{izd / 100:g},2)"
    if m.iin:
        ws["B36"] = f"Aprēķināts IIN {iin:g}%"
        ws["AA36"] = f"=-ROUND(I36*{iin / 100:g},2)"
        kopa = round(m.summa * (1 - izd / 100) * iin / 100, 2)
        if abs(kopa - m.iin) > 0.004:   # vairākas daļas noapaļotas atsevišķi — summa kā līgumā
            ws["AA36"] = -m.iin
    else:
        ws["B36"] = "IIN netiek ieturēts"
        ws["AA36"] = 0
    ws["AA37"] = -m.rokas_nauda if m.rokas_nauda else 0
    ws["F39"] = T.eiro_vardiem(m.atlikums, centi_vienmer=True)
    ws["V43"] = paraksta_vards
    if not dati.e_paraksts:
        ws["C46"] = None
    return _saglabat(wb)


def izzina(dati: LigumaDati, p: Pardevejs, m: Maksajums, sagatave: str | None = None) -> bytes:
    wb = openpyxl.load_workbook(sagatave or os.path.join(SAGATAVJU_MAPE, IZZINA))
    ws = wb.active
    ws["C7"], ws["E7"] = p.vards, p.personas_kods
    ws["B10"], ws["E10"] = p.adrese, p.talrunis
    ips = dati.ipasumi
    summas = [d.summa for d in m.dalas] if len(ips) > 1 and len(m.dalas) == len(ips) else [m.summa]
    for j, ip in enumerate(ips[:7] if len(summas) > 1 else ips[:1]):
        r = 22 + j
        ws[f"C{r}"] = (f"Ciršanas tiesības īpašumā {_vieta1(ip)}, zemes vienības kadastra apzīmējums "
                       f"{_zemes_vienibas(ip) or T.TUKSS}")
        ws[f"E{r}"] = 1
        ws[f"F{r}"] = summas[j]
        ws[f"F{r}"].number_format = "0.00"
        if j:
            ws[f"C{r}"].alignment = copy.copy(ws["C22"].alignment)
            ws.row_dimensions[r].height = ws.row_dimensions[22].height
    if not dati.e_paraksts:
        ws["B31"] = None
    return _saglabat(wb)
