"""Iepirkuma akts un izziņa (Excel) katram pārdevējam — no Simonas Excel sagatavēm.

Šūnu adreses atbilst dati/ligumu_sagataves/iepirkuma_akts.xlsx un izzina.xlsx. Ja sagatavi maina,
jāpārbauda arī šeit esošās adreses.
"""
from __future__ import annotations

import io
import os

import openpyxl

from ligumu_gen import teksts as T
from ligumu_gen.docx_gen import SAGATAVJU_MAPE
from ligumu_gen.modelis import LigumaDati, Maksajums, Pardevejs

AKTS = "iepirkuma_akts.xlsx"
IZZINA = "izzina.xlsx"


def _vieta(dati: LigumaDati) -> str:
    return (f"\"{dati.ipasuma_nosaukums or T.TUKSS}\", {dati.pagasts or T.TUKSS} pagasts, "
            f"{dati.novads or T.TUKSS} novads")


def _zemes_vienibas(dati: LigumaDati) -> str:
    return ", ".join(dict.fromkeys(c.kadastrs for c in dati.cirsmas if c.kadastrs)) or dati.kadastra_nr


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
    ws["B24"] = (f"Ciršanas tiesības īpašumā \"{dati.ipasuma_nosaukums or T.TUKSS}\", {dati.pagasts or T.TUKSS} "
                 f"pagasts, {dati.novads or T.TUKSS} novads/ kadastra apzīmējums {_zemes_vienibas(dati) or T.TUKSS} /"
                 + _apliecinajumi(dati))
    ws["W24"] = m.summa
    ws["B35"] = f"Izdevumi  {izd:g}%"
    ws["H35"] = f"=ROUND(AA34*{izd / 100:g},2)"
    if m.iin:
        ws["B36"] = f"Aprēķināts IIN {iin:g}%"
        ws["AA36"] = f"=-ROUND(I36*{iin / 100:g},2)"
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
    ws["C22"] = (f"Ciršanas tiesības īpašumā \"{dati.ipasuma_nosaukums or T.TUKSS}\", {dati.pagasts or T.TUKSS} "
                 f"pagasts, {dati.novads or T.TUKSS} novads, zemes vienības kadastra apzīmējums "
                 f"{_zemes_vienibas(dati) or T.TUKSS}")
    ws["F22"] = m.summa
    ws["F22"].number_format = "0.00"
    if not dati.e_paraksts:
        ws["B31"] = None
    return _saglabat(wb)
