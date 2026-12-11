"""Testi sadaļai Gala vērtējums: akta nolasīšana, pārbaudes, riski, aprēķins, Excel formulas.

Apsekošanas akts tiek uzbūvēts testā (tā pati veidne kā īstajiem aktiem, izdomāti dati) — īstie akti ar
personu vārdiem repozitorijā netiek glabāti (repo ir publisks).
"""
import io
import os
import shutil
import subprocess
import sys
import tempfile

import openpyxl
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from gala_vertejums.akts import AktaKluda, nolasit
from gala_vertejums.apstakli import atrast, novertet
from gala_vertejums.aprekins import aprekinat
from gala_vertejums.excel import NEATBILST, ATBILST, DZELTENS, faila_nosaukums, izveidot
from gala_vertejums.formulas import Aprekinatajs, Kluda, visas_formulas
from gala_vertejums.modelis import Cenas, Parametri
from gala_vertejums.parbaudes import BRID, KLUDA, OK, parbaudit

# ------------------------------------------------------------------ apsekošanas akta veidne

SUGU_KOL = {"P": 3, "E": 5, "B": 7, "Ma": 9, "A": 11, "Ba": 13, "Oz/Os": 15, "Citi": 17}   # m3 kolonna; % = +1
SORT_RINDAS = ["A klase, % ", "Finieris A ,%", "Finieris B, %", "Finieris C, %", "ZB, %", "SB, %", "Tara, %",
               "PM, %", "Kamīnmalka,%", "Malka, %", "Gulsnis, %"]
BLOKI = {"kail": (13, "Kailcirte "), "kops": (31, "Kopšanas cirte"), "izl": (48, "Izlases cirte"),
         "apaug": (65, "Apaugums")}


def _akts_xlsx(cirtes: dict, *, galva: dict | None = None, apstakli: dict | None = None, bez_m3=(),
               komentari=("", ""), nogabali=(), kopa_akta=None, kopa_cirtes=None) -> bytes:
    """cirtes = {"kops": (ha, {suga: (m3, {etiķete: %})})} — % kā daļas (0,55).
    bez_m3: [(veids, suga, etiķete)] — šūnas, kurām aktā nav m³ (kā "Gulsnis" apsei)."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Apsekošana"
    ws["B2"] = "APSEKOŠANAS AKTS"
    g = {"Apsekoja": "Jānis Testa", "Datums": "28.09.2026.", "Nosaukums": "Testa Meži", "Pied.veids": "Cirsma",
         "Pagasts": "Rucavas", "Novads": "Dienvidkurzemes", "CA (cik dienas)": 0, "Kadastra apz.": 64840160099,
         "z.v. kopā (ha)": 14.4, "z.v. kopā (m3)": 2900, "Aprēķina veids": "Datorprogramma", "Taksācija": "Derīga",
         "Aktuālās inv. gads": 2025}
    g.update(galva or {})
    kreisie = ["Apsekoja", "Datums", "Nosaukums", "Pied.veids", "Pagasts", "Novads", "CA (cik dienas)"]
    labie = ["Kadastra apz.", "z.v. kopā (ha)", "z.v. kopā (m3)", "Aprēķina veids", "Taksācija",
             "Aktuālās inv. gads", "Kopā cērtamais apjoms, m3"]
    for i, k in enumerate(kreisie):
        ws.cell(4 + i, 2, k)
        if g.get(k) is not None:
            ws.cell(4 + i, 3, g[k])
    kopa = 0.0
    for veids, (r0, virsraksts) in BLOKI.items():
        ws.cell(r0, 2, virsraksts)
        ws.cell(r0 + 1, 2, "Cērtamie (ha):")
        for s, k in SUGU_KOL.items():
            ws.cell(r0 + 1, k, s)
            ws.cell(r0 + 2, k, "m3")
            ws.cell(r0 + 2, k + 1, "%")
        ws.cell(r0 + 1, 19, "Kopā:")
        ws.cell(r0 + 2, 2, "Vērtības")
        ha, sugas = cirtes.get(veids, (None, {}))
        vr = r0 + 3
        if ha is not None:
            ws.cell(vr, 2, ha)
        summa = 0.0
        for s, (m3, procenti) in sugas.items():
            ws.cell(vr, SUGU_KOL[s], m3)
            summa += m3
            for et, p in procenti.items():
                r = vr + 1 + [x.split(",")[0].strip() for x in SORT_RINDAS].index(et)
                ws.cell(r, SUGU_KOL[s] + 1, p)
                if (veids, s, et) not in bez_m3:
                    ws.cell(r, SUGU_KOL[s], round(m3 * p, 4))
        ws.cell(vr, 19, (kopa_cirtes or {}).get(veids, summa))
        kopa += summa
        for i, et in enumerate(SORT_RINDAS):
            ws.cell(vr + 1 + i, 2, et)
        ws.cell(vr + 1 + len(SORT_RINDAS), 2, "Kopā:")
    ws.cell(4 + labie.index("Kopā cērtamais apjoms, m3"), 8, kopa if kopa_akta is None else kopa_akta)
    for i, k in enumerate(labie[:-1]):
        ws.cell(4 + i, 6, k)
        if g.get(k) is not None:
            ws.cell(4 + i, 8, g[k])
    ws.cell(4 + labie.index("Kopā cērtamais apjoms, m3"), 6, "Kopā cērtamais apjoms, m3")
    a = {"Apstākļi": "labi", "Attālums, m": 200, "Zari": "pievešanas ceļos", "Krautuve": "īpašumā",
         "Kokvedēja piekļuve": "pie grants seguma", "Ciršanas apstākļi": "labi", "Pamežs": "skrajš",
         "Izstrādes laiks": "viss gads", "Realizācija": "tirgošanai", "Kupicas": "ir", "Robežas": "ir",
         "ierobezojumi": "Nav"}
    a.update(apstakli or {})
    ws["B82"] = "Pievešanas attālums un apstākļi, krautuves nodrošinājums"
    ws["B83"], ws["C83"], ws["E83"], ws["G83"], ws["J83"], ws["L83"] = (
        "Apstākļi", a["Apstākļi"], "Zari", a["Zari"], "Krautuve", a["Krautuve"])
    ws["B84"], ws["C84"], ws["E84"], ws["J84"], ws["L84"] = (
        "Attālums, m", a["Attālums, m"], "Šķelda, ber m3", "Kokvedēja piekļuve", a["Kokvedēja piekļuve"])
    ws["B86"] = "Komentāri\nReljefs, slapjas ieplakas, kokvedēja apgriešanās vieta"
    ws["D86"] = komentari[0]
    ws["B89"] = "Izstrādes apstākļi"
    ws["B90"], ws["D90"], ws["G90"], ws["I90"] = "Ciršanas apstākļi", a["Ciršanas apstākļi"], "Pamežs", a["Pamežs"]
    ws["B91"], ws["D91"], ws["G91"], ws["I91"] = ("Izstrādes laiks", a["Izstrādes laiks"], "Realizācija",
                                                  a["Realizācija"])
    ws["B92"], ws["D92"], ws["G92"], ws["I92"] = "Kupicas", a["Kupicas"], "Robežas", a["Robežas"]
    ws["B94"] = "Sagatavošanas darbi"
    for k, t in zip("BDFHJ", ["Robežas", "Kupicas", "Stigošana", "Dastošana", "Mērījumu veikšana"]):
        ws[f"{k}95"] = t
    for k, t in zip("BCDEFGHIJK", ["Darbu veids", "m", "Darbu veids", "gb.", "Darbu veids", "ha", "Darbu veids",
                                   "ha", "Darbu veids", "Nog. Nr."]):
        ws[f"{k}96"] = t
    for r, (kol, veids, d) in enumerate(a.get("sagatavosana", ()), start=97):
        ws[f"{kol}{r}"], ws.cell(r, openpyxl.utils.column_index_from_string(kol) + 1).value = veids, d
    ws["B101"] = "Kopā:"
    ws["B103"], ws["D103"] = "Saimnieciskās darbības ierobežojumi, kas attiecas uz visu īpašumu.", a["ierobezojumi"]
    ws["B109"] = "Perspektīvē cērtams"
    ws["B122"] = "Jaunaudzes"
    ws["B134"], ws["D134"] = "Komentāri\n", komentari[1]
    ws["B138"] = "Kaimiņu īpašumi:"
    ws["B188"], ws["L188"] = "Cirsmu apraksts/taksācija", "Saimnieciskās darbības ierobežojumi"
    for k, t in zip("BCDFGHIJKLNPR", ["Nogabala Nr.", "Platība, ha", "Formula", "Augstums, m", "Caurmērs, cm",
                                       "Šķērslaukums", "MAAT", "Cirtes veids", "Ko kopt?", "Gar ūdeņiem/purviem",
                                       "Egļu aizsargjoslas", "Biotopi", "Kultūras pieminekļi"]):
        ws[f"{k}189"] = t
    for r, n in enumerate(nogabali, start=190):
        for k, v in n.items():
            ws[f"{k}{r}"] = v
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


KOPSANA = {"kops": (9.53, {
    "P": (223.0, {"A klase": 0.02, "ZB": 0.55, "SB": 0.07, "Tara": 0.15, "PM": 0.17, "Malka": 0.04}),
    "E": (48.0, {"ZB": 0.39, "SB": 0.07, "Tara": 0.16, "PM": 0.38}),
    "B": (119.0, {"Finieris B": 0.15, "Finieris C": 0.08, "Tara": 0.19, "PM": 0.55, "Malka": 0.03}),
    "Ma": (3.0, {"Malka": 1.0}),
    "A": (20.0, {"Tara": 0.25, "PM": 0.15, "Malka": 0.6}),
})}


def _viss(saturs: bytes, cenas: Cenas | None = None, par: Parametri | None = None, **kw):
    a = nolasit(saturs, "akts.xlsx")
    c = cenas or Cenas()
    p = par or Parametri()
    P = parbaudit(a, c)
    ap = novertet(a)
    rez = aprekinat(a, c, p)
    return a, P, ap, rez, izveidot(a, c, p, P, ap, rez, **kw)


# ------------------------------------------------------------------ akta nolasīšana

def test_nolasa_galvu_un_cirtes():
    a = nolasit(_akts_xlsx(KOPSANA), "x.xlsx")
    assert (a.nosaukums, a.kadastrs, a.pagasts, a.novads) == ("Testa Meži", "64840160099", "Rucavas", "Dienvidkurzemes")
    assert a.platiba == 14.4 and a.kraja == 2900 and a.datums == "28.09.2026" and a.apsekoja == "Jānis Testa"
    assert a.paredzetas == ["kops"]
    c = a.cirtes["kops"]
    assert c.platiba == 9.53 and c.apjoms == 413 and c.apjomi["M"] == 3      # "Ma" aktā -> M
    assert c.ipatsvari["P"]["zag"] == pytest.approx(0.57)                     # A klase + ZB
    assert c.ipatsvari["B"]["zag"] == pytest.approx(0.23)                     # finieris B + C
    assert c.ipatsvari["P"]["sik"] == pytest.approx(0.07) and c.ipatsvari["P"]["tara"] == pytest.approx(0.15)


def test_kaminmalka_un_malka_vienā_grupā():
    a = nolasit(_akts_xlsx({"kail": (1.0, {"Oz/Os": (10.0, {"Kamīnmalka": 0.3, "Malka": 0.2, "ZB": 0.5})})}))
    assert a.cirtes["kail"].ipatsvari["Oz/Os"] == pytest.approx({"malka": 0.5, "zag": 0.5})


def test_ne_akts():
    wb = openpyxl.Workbook()
    wb.active["A1"] = "kaut kas cits"
    buf = io.BytesIO()
    wb.save(buf)
    with pytest.raises(AktaKluda):
        nolasit(buf.getvalue())
    with pytest.raises(AktaKluda):
        nolasit(b"nav excel")


def test_procenti_ka_skaitli():
    a = nolasit(_akts_xlsx({"kail": (1.0, {"P": (100.0, {"ZB": 60, "PM": 40})})}))
    assert a.procenti_skaitlos and a.cirtes["kail"].ipatsvari["P"] == pytest.approx({"zag": 0.6, "pm": 0.4})


# ------------------------------------------------------------------ pārbaudes

def test_parbaudes_ok():
    a, P, *_ = _viss(_akts_xlsx(KOPSANA))
    assert all(p.statuss == OK for p in P.saraksts), [(p.atsl, p.pazinojumi) for p in P.saraksts]
    assert P["formulas"].veikta and P["kopsavilkums"].veikta


def test_trukst_procenti_un_summa_nav_100():
    akts = _akts_xlsx({"kail": (1.0, {"P": (100.0, {"ZB": 0.5, "PM": 0.4}), "Citi": (5.0, {})})})
    _, P, *_ = _viss(akts)
    teksti = [z.teksts for z in P["proc"].pazinojumi]
    assert P["proc"].statuss == KLUDA and P["m3"].statuss == KLUDA
    assert any("P: sortimentu summa 90,00 %" in t for t in teksti)
    assert any(t.startswith("Citi (5,00 m³): aktā nav norādīts sortimentu sadalījums") for t in teksti)


def test_akta_m3_nav_aprekinats():
    akts = _akts_xlsx({"kail": (1.0, {"A": (37.63, {"ZB": 0.28, "Tara": 0.31, "PM": 0.3, "Gulsnis": 0.11})})},
                      bez_m3=[("kail", "A", "Gulsnis")])
    _, P, *_ = _viss(akts)
    assert P["proc"].statuss == OK
    z = P["m3"].pazinojumi[0]
    assert z.limenis == BRID and "„Gulsnis” 11,00 %" in z.teksts
    assert P["cenas"].statuss == BRID                      # apsei gulšņu cena 0 €/m³


def test_apjomu_summas_un_platiba():
    akts = _akts_xlsx({"kail": (20.0, {"P": (100.0, {"ZB": 1.0})})}, kopa_akta=150, kopa_cirtes={"kail": 90})
    _, P, *_ = _viss(akts)
    assert P["sugas"].statuss == KLUDA and P["cirtes"].statuss == KLUDA
    assert P["platiba"].statuss == KLUDA                   # 20 ha > 14,4 ha


def test_trukstosi_dati_netiek_aizstati():
    akts = _akts_xlsx(KOPSANA, galva={"Kadastra apz.": None, "z.v. kopā (ha)": None, "Apsekoja": None})
    a, P, ap, rez, F = _viss(akts)
    teksti = [z.teksts for z in P["dati"].pazinojumi]
    assert P["dati"].statuss == KLUDA
    assert any("kadastra numurs" in t for t in teksti) and any("kopplatība" in t for t in teksti)
    assert any("apsekotājs" in t for t in teksti)
    assert rez.platiba == 0 and F.nosaukums == "Testa_Meži_bez_kadastra_Gala_vērtējums.xlsx"
    ws = openpyxl.load_workbook(io.BytesIO(F.saturs))["Kopsavilkums"]
    platibas_suna = next(r for r in ws.iter_rows(min_col=1, max_col=2) if r[0].value == "Īpašuma kopplatība, ha")[1]
    assert platibas_suna.fill.fgColor.rgb.endswith(DZELTENS)       # jāievada manuāli


# ------------------------------------------------------------------ aprēķins

def test_aprekins_ar_roku():
    akts = _akts_xlsx({"kail": (1.0, {"P": (100.0, {"ZB": 0.5, "PM": 0.5})})})
    a, P, ap, rez, F = _viss(akts, par=Parametri(pelnas_norma=0.15, zemes_cena_ha=1000, papildu_izmaksas=500))
    # 50 m³ × 110 + 50 m³ × 55 = 8250; izstrāde 100 × 16 = 1600; transports 100 × 8 = 800
    assert rez.ienemumi == pytest.approx(8250) and rez.izmaksas == pytest.approx(2400)
    assert rez.vertiba == pytest.approx(5850) and rez.vertiba_m3 == pytest.approx(58.5)
    assert rez.koksnes_cena == pytest.approx(5850 * 0.85)
    assert rez.zemes_vertiba == pytest.approx(14400)
    assert rez.gala_cena == pytest.approx(5850 * 0.85 + 14400 - 500)
    assert F.vertibas["gala_cena"] == pytest.approx(rez.gala_cena)


def test_aprekins_kopsana():
    *_, rez, F = _viss(_akts_xlsx(KOPSANA))
    p = rez.cirtes["kops"].sugas["P"]
    assert p.ienemumi_kopa == pytest.approx(19847.0) and p.vertiba == pytest.approx(14495.0)
    assert rez.vertiba == pytest.approx(F.vertibas["vertiba"])


# ------------------------------------------------------------------ Excel

def test_excel_lapas_un_noformejums():
    a, P, ap, rez, F = _viss(_akts_xlsx(KOPSANA))
    assert F.nosaukums == "Testa_Meži_64840160099_Gala_vērtējums.xlsx"
    wb = openpyxl.load_workbook(io.BytesIO(F.saturs))
    assert wb.sheetnames == ["Kopsavilkums", "Cenas_sortimenti", "Kopšanas", "Avots_piezīmes"]
    ws = wb["Kopšanas"]
    # sugas bez apjoma paslēptas (Ba, Oz/Os, Citi = G, H, I), formulas tajās paliek
    assert [ws.column_dimensions[k].hidden for k in "BCDEFGHI"] == [False] * 5 + [True] * 3
    assert str(ws["G17"].value).startswith("=")
    # gulšņu nav nevienai sugai -> rinda paslēpta
    gul = [r for r in range(1, 40) if ws.cell(r, 1).value == "Gulšņi"]
    assert gul and all(ws.row_dimensions[r].hidden for r in gul)
    # ievades šūnas dzeltenas, aprēķini — formulas, apmales visās tabulas šūnās, 2 zīmes
    assert ws["B8"].fill.fgColor.rgb.endswith(DZELTENS) and ws["B8"].number_format == "0.00%"
    assert ws["B16"].value == "=B$6*B8" and ws["B16"].border.left.style == "thin"   # zāģbaļķu m³
    assert "0.00" in ws["B16"].number_format
    c = wb["Cenas_sortimenti"]
    assert c["C6"].value == 110 and c["J6"].value == 8 and c["C6"].fill.fgColor.rgb.endswith(DZELTENS)


def test_excel_formulas_sakrit_ar_aprekinu():
    akts = _akts_xlsx({**KOPSANA, "izl": (3.27, {"P": (103.0, {"A klase": 0.02, "ZB": 0.58, "SB": 0.1, "Tara": 0.15,
                                                                  "PM": 0.12, "Malka": 0.03})}),
                       "apaug": (0.64, {"B": (16.0, {})})})
    a, P, ap, rez, F = _viss(akts)
    wb = openpyxl.load_workbook(io.BytesIO(F.saturs))
    A = Aprekinatajs(wb)
    for lapa, adr in visas_formulas(wb):
        assert not isinstance(A.vertiba(lapa, adr), Kluda), (lapa, adr)
    assert F.vertibas["vertiba"] == pytest.approx(rez.vertiba)
    assert P["formulas"].statuss == OK and P["kopsavilkums"].statuss == OK
    # apaugumam nav % -> dzīvā pārbaude Excel rāda "Neatbilst", pārējās "Atbilst"
    ks = wb["Kopsavilkums"]
    statusi = {ks.cell(r, 4).value: A.vertiba("Kopsavilkums", f"G{r}") for r in range(12, 25) if ks.cell(r, 4).value}
    assert statusi["Sortimentu % = 100 % visām sugām"] == NEATBILST
    assert statusi["Formulas aprēķinātas bez kļūdām"] == ATBILST
    assert statusi["Kopsavilkums = detalizētie aprēķini"] == ATBILST


def test_excel_ieraksta_aprekinatas_vertibas():
    *_, rez, F = _viss(_akts_xlsx(KOPSANA))
    ws = openpyxl.load_workbook(io.BytesIO(F.saturs), data_only=True)["Kopsavilkums"]
    vertibas = [c.value for row in ws.iter_rows(min_col=2, max_col=2) for c in row]
    assert any(isinstance(v, float) and v == pytest.approx(rez.gala_cena) for v in vertibas)


@pytest.mark.skipif(not shutil.which("soffice"), reason="LibreOffice nav pieejams")
def test_libreoffice_parrekins_sakrit():
    """Fails bez ierakstītām vērtībām -> LibreOffice pārrēķina -> katra formula = mūsu aprēķinātājs."""
    akts = _akts_xlsx({**KOPSANA, "kail": (1.0, {"Citi": (5.0, {})})})
    *_, F = _viss(akts, ierakstit_vertibas=False)
    with tempfile.TemporaryDirectory() as d:
        ien = os.path.join(d, "gv.xlsx")
        open(ien, "wb").write(F.saturs)
        os.makedirs(os.path.join(d, "out"))
        subprocess.run(["soffice", "--headless", "--calc", "--convert-to", "xlsx", "--outdir",
                        os.path.join(d, "out"), ien], check=True, capture_output=True, timeout=180)
        lo = openpyxl.load_workbook(os.path.join(d, "out", "gv.xlsx"), data_only=True)
    wb = openpyxl.load_workbook(io.BytesIO(F.saturs))
    A = Aprekinatajs(wb)
    for lapa, adr in visas_formulas(wb):
        mans, vin = A.vertiba(lapa, adr), lo[lapa][adr].value
        if isinstance(mans, float):
            assert vin == pytest.approx(mans, abs=1e-6), (lapa, adr)
        else:
            assert (mans or "") == (vin or ""), (lapa, adr)


# ------------------------------------------------------------------ formulu aprēķinātājs

def test_formulu_aprekinatajs():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "L"
    wb.create_sheet("Kopšanas")["C5"] = 10
    ws["A1"], ws["A2"] = 2, 3
    gad = {"=A1+A2*2^2": 14, "=10-4-3": 3, "=2*3/4": 1.5, "=-A1": -2, "=Kopšanas!C5*(1-0.15)": 8.5,
           '=IF(ABS(A1-2)<0.01,"Atbilst","Neatbilst")': "Atbilst", "=SUM(A1:A2,5)": 10,
           '=COUNTIF(A1:A2,">2")': 1, "=AND(A1>1,A2<=3)": True, "=IF(ISERROR(A1/0),1,0)": 1}
    A = Aprekinatajs(wb)
    for f, v in gad.items():
        assert A.formula(f, "L") == pytest.approx(v) if isinstance(v, (int, float)) else A.formula(f, "L") == v, f
    assert isinstance(A.formula("=A1/0", "L"), Kluda) and isinstance(A.formula("=Nav!A1", "L"), Kluda)


# ------------------------------------------------------------------ riski

def test_riski_no_akta():
    akts = _akts_xlsx(KOPSANA, apstakli={"Attālums, m": 1200, "Krautuve": "jāsaskaņo", "Robežas": "jāatjauno",
                                         "Izstrādes laiks": "tikai ziemā", "Kokvedēja piekļuve": "uz LIZ/bezseguma",
                                         "ierobezojumi": "Dabas parka zona",
                                         "sagatavosana": [("F", "Pirmreizēja", 1.34)]},
                      komentari=("Cirsmas mitras, būs rises. Sarežģīta pievešana.", "Koki sāk trupēt."),
                      nogabali=[{"B": 3, "C": 0.5, "D": "Pārplūstošs klajums"},
                                {"B": 4, "C": 0.4, "D": "10P80", "J": "kailcirte", "L": 10}])
    r = {x.raditajs: x for x in novertet(nolasit(akts))}
    for nos in ("Pievešanas attālums", "Krautuves izveides iespējas", "Robežu un kupicu stāvoklis",
                "Izstrādes sezonalitāte", "Piekļuve īpašumam", "Saimnieciskās darbības ierobežojumi",
                "Nepieciešamie sagatavošanas darbi", "Bebru applūdinājumi", "Aizsargjoslas",
                "Augsnes un reljefa raksturojums", "Pievešanas apstākļi", "Citi apsekotāja komentāri un riski"):
        assert r[nos].risks and r[nos].ietekme, nos
    assert "mitras" in r["Augsnes un reljefa raksturojums"].vertiba
    assert "gar ūdeņiem/purviem: 10 m" in r["Aizsargjoslas"].vertiba
    assert not r["Ciršanas apstākļi"].risks


def test_riski_nav():
    r = novertet(nolasit(_akts_xlsx(KOPSANA, komentari=("Reljefs līdzens, bez ūdens, nav mitrs.", ""))))
    assert not any(x.risks for x in r), [x.raditajs for x in r if x.risks]


def test_atslegvardi_un_noliegums():
    assert atrast("Cirsmas mitras, ļoti mitra. Nav mitrs.", "mitrums") == ["mitras"]
    assert atrast("Pievešana pāri LIZ īpašumam", "piekluve") == ["pāri LIZ"]
    assert atrast("bez ūdens, sausa", "mitrums") == []


def test_faila_nosaukums_drosi():
    from gala_vertejums.akts import Akts
    assert faila_nosaukums(Akts(nosaukums="Ozoli / 2", kadastrs="123")) == "Ozoli_2_123_Gala_vērtējums.xlsx"
