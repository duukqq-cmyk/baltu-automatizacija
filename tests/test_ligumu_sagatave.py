"""Līgumu sagatavošana: skaitļi vārdiem, Pārdevējs/Pārdevēji, IIN, Word/Excel ģenerēšana."""
import io
import os
import sys
from datetime import date

import docx
import openpyxl

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from ligumu_gen import generet_paketi  # noqa: E402
from ligumu_gen import teksts as T  # noqa: E402
from ligumu_gen.definicija import definicija, no_tabulas, rekviziti, uz_tabulu  # noqa: E402
from ligumu_gen.modelis import (  # noqa: E402
    Apliecinajums, CirsmasRinda, LigumaDati, Pardevejs, bridinajumi, maksajumi, sagatavot,
)

REKV = rekviziti({"banka": "AS Banka", "konts": "LV00TEST0000000000000", "parstavji": [
    {"nosaukums": "Valde", "teksts": "tās valdes locekļa A. B. personā, kurš rīkojas uz statūtu pamata",
     "paraksta_vards": "Andris Bērziņš"}]})


def _dati(n=1, e=True, priekss=True) -> LigumaDati:
    p = [Pardevejs("Anna Ozoliņa", "320000-00000", "Meža iela 1", "200", "a@x.lv", "AS Swedbank",
                   "LV80BANK0000435195001", 1500 if n > 1 else None, 200, True, "15/26")]
    if n > 1:
        p.append(Pardevejs("Pēteris Kalns", "320000-00001", "Liepu iela 2", "", "", "SEB", "LV97UNLA0000000000000",
                           1000, 0, True))
    return LigumaDati(e_paraksts=e, datums=date(2026, 11, 26), pardeveji=p, ipasuma_nosaukums="Mežpurvi",
                      pagasts="Sēlpils", novads="Jēkabpils", kadastra_nr="56760040123", zg_nodalijums="123",
                      virsmeznieciba="Zemgales", nodala="Jēkabpils",
                      apliecinajumi=[Apliecinajums("111", date(2026, 10, 1), date(2027, 9, 30))],
                      cirsmas=[CirsmasRinda("56760040123", "12", "3", "Kailcirte", 1.8)],
                      summa=2500 if n > 1 else 1000, prieksligums=priekss,
                      prieksliguma_datums=date(2026, 11, 10))


def test_skaitli_vardiem():
    assert T.skaitlis_vardiem(0) == "nulle"
    assert T.skaitlis_vardiem(11) == "vienpadsmit"
    assert T.skaitlis_vardiem(425) == "četri simti divdesmit pieci"
    assert T.skaitlis_vardiem(1000) == "viens tūkstotis"
    assert T.skaitlis_vardiem(21000) == "divdesmit viens tūkstotis"
    assert T.skaitlis_vardiem(11000) == "vienpadsmit tūkstoši"
    assert T.skaitlis_vardiem(2_000_101) == "divi miljoni simts viens"
    assert T.eiro_vardiem(425, centi_vienmer=True) == "četri simti divdesmit pieci euro un 00 centi"
    assert T.eiro_vardiem(1250.21) == "viens tūkstotis divi simti piecdesmit euro un 21 cents"
    assert T.eiro(12345.6) == "12 345,60"
    assert T.datums_garais(date(2026, 11, 26)) == "2026.gada 26.novembris"


def test_pardevejs_vsk_dsk():
    t = "{Pārdevējs} pērk {no Pārdevēja}, {Pārdevējam} pieder, pret {Pārdevēju}, ir {atbildīgs|atbildīgi}."
    assert T.aizpildit(t, {}, False) == "Pārdevējs pērk no Pārdevēja, Pārdevējam pieder, pret Pārdevēju, ir atbildīgs."
    assert T.aizpildit(t, {}, True) == "Pārdevēji pērk no Pārdevējiem, Pārdevējiem pieder, pret Pārdevējus, ir atbildīgi."
    assert T.aizpildit("{pret Pārdevēju}", {}, True) == "pret Pārdevējiem"
    trukst = []
    assert T.aizpildit("Nr. {x} {nezinams}", {"x": ""}, False, trukst) == "Nr. ________ {nezinams}"
    assert trukst == ["x", "nezinams"]


def test_parbaudes():
    assert T.personas_kods_derigs("320000-00000")
    assert not T.personas_kods_derigs("010180-12345")
    assert T.iban_derigs("LV80BANK0000435195001")
    assert not T.iban_derigs("LV00BANK0000435195001")


def test_iin_un_rokas_nauda():
    m = maksajumi(_dati(), REKV)[0]          # kā Simonas aktā: 1000 − 75 IIN − 500 rokas
    assert (m.summa, m.iin, m.rokas_nauda, m.atlikums) == (1000, 75, 200, 725)
    m2 = maksajumi(_dati(2), REKV)
    assert [x.summa for x in m2] == [1500, 1000] and m2[1].atlikums == 925
    assert not any("nesakrīt" in b for b in bridinajumi(_dati(2), REKV))


def test_samaksas_punkti():
    d = _dati()
    k = sagatavot(definicija(None, "cirsmas_pirkums"), d, REKV).sadalas["samaksa"][1]
    assert [nr for nr, _ in k.apakspunkti] == ["2.2.1.", "2.2.2.", "2.2.3."]
    assert "2.2.1.punktā" in k.apakspunkti[1][1]
    d.prieksligums = False
    k = sagatavot(definicija(None, "cirsmas_pirkums"), d, REKV).sadalas["samaksa"][1]
    assert [nr for nr, _ in k.apakspunkti] == ["2.2.1.", "2.2.2."]
    assert "LV80BANK0000435195001" in k.apakspunkti[0][1]
    sm = sagatavot(definicija(None, "cirsmas_pirkums"), _dati(2), REKV).sadalas["samaksa"]
    k = next(p for p in sm if p.id == "kartiba")
    assert k.numurs == "2.3" and k.apakspunkti[0][0] == "2.3.1." and k.apakspunkti[1][0] == "2.3.1.1."
    sad = next(p for p in sm if p.id == "sadalijums")      # 2 pārdevēji -> sadalījums pēc daļām (3/5, 2/5)
    assert sad.numurs == "2.2" and "Pārdevējam Nr. 1 (Anna Ozoliņa) – 1 500,00 EUR" in sad.apakspunkti[0][1]


def _docx_teksts(b: bytes) -> str:
    d = docx.Document(io.BytesIO(b))
    dalas = [p.text for p in d.paragraphs]
    for t in d.tables:
        for r in t.rows:
            dalas += [c.text for c in r.cells]
    return "\n".join(dalas)


def test_word_un_excel():
    defin = definicija(None, "cirsmas_pirkums")
    for n, e in ((1, True), (2, False)):
        faili = generet_paketi(defin, _dati(n, e), REKV)
        lig = next(b for k, b in faili.items() if k.endswith(".docx"))
        t = _docx_teksts(lig)
        assert "{{" not in t and "{Pārdev" not in t
        assert "Mežpurvi" in t and "Andris Bērziņš" in t
        assert ("Pārdevēji" in t) == (n > 1)
        assert ("drošu elektronisko parakstu" in t) == e
        assert ("2026.gada 26.novembris" in t) == (not e)
        akti = [b for k, b in faili.items() if k.startswith("Iepirkuma_akts")]
        assert len(akti) == n and len([k for k in faili if k.startswith("Izzina")]) == n
        ws = openpyxl.load_workbook(io.BytesIO(akti[0])).active
        assert ws["H8"].value == "Anna Ozoliņa" and ws["W24"].value == (1000 if n == 1 else 1500)
        assert ws["AA37"].value == -200


def test_variants_izlaisana_labojums():
    defin = definicija(None, "cirsmas_pirkums")
    d = _dati()
    d.varianti = {"krautuves": "Pircējs saskaņo"}
    d.izslegti = ["termins"]
    d.labojumi = {"stridi": "Strīdus risina {Pārdevējs} un Pircējs."}
    d.papildu = {"citi": ["Papildu noteikums."]}
    citi = sagatavot(defin, d, REKV).sadalas["citi"]
    ids = [p.id for p in citi]
    assert "termins" not in ids and citi[-1].teksts == "Papildu noteikums."
    assert next(p for p in citi if p.id == "krautuves").teksts.startswith("Pircējs apņemas")
    assert next(p for p in citi if p.id == "stridi").teksts == "Strīdus risina Pārdevējs un Pircējs."
    assert [p.numurs for p in citi[:3]] == ["3.1", "3.2", "3.3"]


def test_definicijas_tabula_turp_un_atpakal():
    defin = definicija(None, "cirsmas_pirkums")
    assert no_tabulas(defin, uz_tabulu(defin))["sadalas"] == defin["sadalas"]


def test_json():
    d = _dati(2)
    assert LigumaDati.no_json(d.uz_json()) == d


def test_word_sagatave_parbaude_un_augsupladeta():
    from ligumu_gen.docx_gen import SAGATAVJU_MAPE, parbaudit_sagatavi
    defin = definicija(None, "cirsmas_pirkums")
    with open(os.path.join(SAGATAVJU_MAPE, defin["sagatave"]), "rb") as f:
        orig = f.read()
    assert parbaudit_sagatavi(orig, defin) == []
    assert parbaudit_sagatavi(b"nav word", defin)
    # sagatave bez paraksta marķiera -> kļūda
    d = docx.Document(io.BytesIO(orig))
    for p in d.paragraphs:
        if "{{#paraksti}}" in p.text:
            p._p.getparent().remove(p._p)
    d.paragraphs[0].insert_paragraph_before("MANA GALVENE")
    buf = io.BytesIO()
    d.save(buf)
    assert any("#paraksti" in k for k in parbaudit_sagatavi(buf.getvalue(), defin))
    # derīga mainīta sagatave tiek izmantota
    d = docx.Document(io.BytesIO(orig))
    d.paragraphs[0].insert_paragraph_before("MANA GALVENE")
    buf = io.BytesIO()
    d.save(buf)
    faili = generet_paketi(defin, _dati(), REKV, buf.getvalue())
    assert "MANA GALVENE" in _docx_teksts(next(b for k, b in faili.items() if k.endswith(".docx")))


def test_izvilksana_no_word(tmp_path):
    from cirsma.ligumi import ekstrakcija_regex
    faili = generet_paketi(definicija(None, "cirsmas_pirkums"), _dati(), REKV)
    cels = tmp_path / "ligums.docx"
    cels.write_bytes(next(b for k, b in faili.items() if k.endswith(".docx")))
    d = ekstrakcija_regex(str(cels), "ligums.docx")
    assert d.summa_eur == 1000


def test_juridiska_persona_un_pilnvarotais():
    defin = definicija(None, "cirsmas_pirkums")
    d = _dati()
    d.pardeveji[0].parstavis, d.pardeveji[0].parstavja_kods = "Andris Bērziņš", "320000-00002"
    d.pardeveji[0].parstavja_pamats = "2026.gada 1.decembra pilnvaras"
    sag = sagatavot(defin, d, REKV)
    assert "ko pārstāv pilnvarotā persona Andris Bērziņš" in sag.puses_pardeveji
    assert "turpmāk – **Pārdevējs**" in sag.puses_pardeveji
    d.pardeveji = [Pardevejs("SIA “Mežs”", tips="juridiska", reg_nr="40003000000", adrese="Rīga",
                             parstavis="Jānis Kalns", parstavja_amats="valdes loceklis", parstavja_pamats="statūtu",
                             ietur_iin=True, rokas_nauda=0)]
    d.prieksligums = False
    sag = sagatavot(defin, d, REKV)
    assert "reģistrācijas Nr. 40003000000" in sag.puses_pardeveji and "valdes loceklis Jānis Kalns" in sag.puses_pardeveji
    assert sag.maksajumi[0].iin == 0 and sag.maksajumi[0].atlikums == 1000
    faili = generet_paketi(defin, d, REKV)
    assert not any(k.startswith(("Iepirkuma_akts", "Izzina")) for k in faili)
    assert "SIA “Mežs” vārdā" in _docx_teksts(next(b for k, b in faili.items() if k.endswith(".docx")))


def test_apliecinajuma_pdf_pielikums():
    import base64

    from ligumu_gen.apliecinajums import ApliecinajumaDati, nolasit  # noqa: F401
    # mazs PDF ar tekstu (bez ārējiem failiem)
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (200, 280), "white").save(buf, format="PDF")
    d = _dati()
    d.pielikumi = [{"nosaukums": "apl.pdf", "b64": base64.b64encode(buf.getvalue()).decode()}]
    faili = generet_paketi(definicija(None, "cirsmas_pirkums"), d, REKV)
    assert "1_pielikums_apl.pdf" in faili
    lig = docx.Document(io.BytesIO(next(b for k, b in faili.items() if k.endswith(".docx"))))
    assert len(lig.inline_shapes) == 1
    assert nolasit(buf.getvalue()).nr == ""


def _prieks(n=1, tax=False, e=True) -> LigumaDati:
    d = _dati(n, e)
    d.veids, d.taksacija, d.prieksligums = "cirsmas_prieksligums", tax, False
    d.cirsmas = [CirsmasRinda("56760040123", "12", "3", "Galvenā cirte", 1.8)]
    return d


def test_prieksligums_punkti_un_atsauces():
    defin = definicija(None, "cirsmas_prieksligums")
    sag = sagatavot(defin, _prieks(), REKV)
    pr = {p.id: p for p in sag.sadalas["prieksmets"]}
    sm = sag.sadalas["samaksa"]
    assert "1.5. punktā" in pr["pirkuma_ligums"].teksts
    assert pr["apliecinajumi"].teksts.startswith("Pārdevējs, sadarbojoties")
    assert [p.id for p in sm][:4] == ["summa", "rokas_nauda", "atlikums", "iin"]
    assert "Rokas naudu 200,00 EUR" in sm[1].teksts and "2.2.punktā" in sm[2].teksts
    speks = next(p for p in sag.sadalas["citi"] if p.id == "speks")
    assert "2.6.punktā" in speks.teksts
    # taksācija -> cits 1.5. variants; vairāki pārdevēji -> maksājuma punkti katram, atsauces pārbīdās
    sag = sagatavot(defin, _prieks(2, tax=True), REKV)
    assert next(p for p in sag.sadalas["prieksmets"] if p.id == "apliecinajumi").teksts.startswith("Pircējs")
    sm = sag.sadalas["samaksa"]
    assert [p.id for p in sm].count("atlikums") == 2 and [p.id for p in sm].count("rokas_nauda") == 1
    otrs = [p for p in sm if p.id == "atlikums"][1]
    assert otrs.teksts.startswith("**Pēteris Kalns**") and "LV97UNLA" in otrs.teksts
    neizp = next(p for p in sm if p.id == "rokas_neizpilde").numurs
    assert f"{neizp}.punktā" in next(p for p in sag.sadalas["citi"] if p.id == "speks").teksts


def test_prieksligums_dokumenti():
    defin = definicija(None, "cirsmas_prieksligums")
    faili = generet_paketi(defin, _prieks(e=False), REKV)
    assert list(faili) == ["Cirsmas_prieksligums_Mežpurvi.docx"]          # bez akta/izziņas/iesnieguma
    t = _docx_teksts(faili["Cirsmas_prieksligums_Mežpurvi.docx"])
    assert "2026.gada 26.novembrī" in t and "Nogabala" in t and "{" not in t
    faili = generet_paketi(defin, _prieks(tax=True), {**REKV, "iesniegums_epasts": "a@b.lv"})
    t = _docx_teksts(faili["Cirsmas_prieksligums_Mežpurvi.docx"])
    assert "Nogabala" not in t                                             # taksācija -> bez nogabaliem
    ies = _docx_teksts(faili["Iesniegums_inventarizacijai_Mežpurvi.docx"])
    assert "Anna Ozoliņa" in ies and "a@b.lv" in ies and "Sēlpils pagasts, Jēkabpils novads" in ies
    assert "{{" not in ies


def test_definiciju_tabula_saglaba_maksajuma_tipu():
    defin = definicija(None, "cirsmas_prieksligums")
    atj = no_tabulas(defin, uz_tabulu(defin))
    assert atj["sadalas"] == defin["sadalas"]


def test_prieksliguma_piezime_aiz_tabulas():
    defin = definicija(None, "cirsmas_prieksligums")
    t = _docx_teksts(generet_paketi(defin, _prieks(), REKV)["Cirsmas_prieksligums_Mežpurvi.docx"])
    assert "Piezīme: Pēc iestigošanas Cirsmas platība var mainīties 10 % robežās" in t
    defin["teksti"]["pec_tabulas"] = ""
    t = _docx_teksts(generet_paketi(defin, _prieks(), REKV)["Cirsmas_prieksligums_Mežpurvi.docx"])
    assert "Piezīme" not in t and "{{" not in t


def _divi_ipasumi(veids="cirsmas_prieksligums") -> LigumaDati:
    """Kā paraugā: 2 kopīpašnieki pa 1/2, 2 īpašumi (131 500 un 30 000 EUR), rokas nauda 5 000 par katru.
    Dati izdomāti."""
    from ligumu_gen.modelis import Ipasums
    p = [Pardevejs("Anna Ozoliņa", "320000-00000", "Meža iela 1", "", "", "AS Swedbank",
                   "LV80BANK0000435195001"),
         Pardevejs("Pēteris Kalns", "320000-00001", "Liepu iela 2", "", "", "AS SEB banka",
                   "LV97UNLA0000000000000")]
    return LigumaDati(veids=veids, pardeveji=p, ipasuma_nosaukums="Ozolkalni", pagasts="Sēlpils", novads="Jēkabpils",
                      kadastra_nr="56760040001", zg_nodalijums="111",
                      cirsmas=[CirsmasRinda("56760040002", "2", "", "Galvenā vienlaidus cirte", 2.2),
                               CirsmasRinda("56760040003", "4", "2.,6.,7", "Kopšanas cirte", 1.8)],
                      ipasuma_summa=131500, rokas_kopa=10000, dalas=["1/2", "1/2"],
                      citi_ipasumi=[Ipasums("Liepiņas", "Rubenes", "Jēkabpils", "56760050001", zg_nodalijums="100000000001",
                                            cirsmas=[CirsmasRinda("56760050002", "2", "18", "Sanitārā cirte", 0.7)],
                                            summa=30000, rokas_nauda=10000)],
                      summa=161500, prieksligums=True)


def test_vairaki_ipasumi_kopipasums():
    dati = _divi_ipasumi()
    assert dati.vairaki_ipasumi and [ip.summa for ip in dati.ipasumi] == [131500, 30000]
    m = maksajumi(dati, REKV)
    assert [d.summa for d in m[0].dalas] == [65750, 15000] and m[0].summa == m[1].summa == 80750
    assert [d.iin for d in m[0].dalas] == [4931.25, 1125]
    assert [d.rokas_nauda for d in m[0].dalas] == [5000, 5000]
    assert [d.atlikums for d in m[0].dalas] == [55818.75, 8875] and m[0].atlikums == 64693.75
    assert not [b for b in bridinajumi(dati, REKV) if "daļ" in b or "summ" in b.lower()]

    sag = sagatavot(definicija(None, "cirsmas_prieksligums"), dati, REKV)
    pr = {p.id: p for p in sag.sadalas["prieksmets"]}
    assert "piederošajos nekustamajos īpašumos" in pr["pardod"].teksts
    assert "uz kopīpašuma tiesību pamata pieder Nekustamais īpašums Nr. 1 un Nekustamais īpašums Nr. 2, " \
           "katram Pārdevējam piederot 1/2 (vienai pusei) domājamajai daļai no katra Nekustamā īpašuma" \
           in pr["zemesgramata"].teksts
    assert "Sēlpils pagasta zemesgrāmatas nodalījumā Nr. 111, savukārt uz Nekustamo īpašumu Nr. 2" \
           in pr["zemesgramata"].teksts
    assert "piekrīt pirkt Cirsmas tādas, kādas tās ir" in pr["stavoklis"].teksts
    assert [b.nosleguma for b in sag.ipasumu_bloki] == ["Turpmāk kopā – Cirsma Nr.1.", "Turpmāk kopā – Cirsma Nr.2."]
    assert sag.ipasumu_bloki[0].apraksts.startswith("**1.1.1.** ”Ozolkalni”, Sēlpils pag.")
    assert "Cirsma Nr.1 un Cirsma Nr.2 turpmāk kopā – Cirsmas" in sag.kopsavilkums[0]
    sm = {p.id: p for p in sag.sadalas["samaksa"]}
    assert "**161 500,00 EUR**" in sm["summa"].teksts and "un to veido:" in sm["summa"].teksts
    assert sm["summa"].apakspunkti[0][1].startswith("par Cirsmu Nr. 1 – 131 500,00 EUR")
    assert "katram Pārdevējam pienākas **80 750,00 EUR**" in sm["sadalijums"].teksts
    assert sm["sadalijums"].apakspunkti[1][1].startswith("par Cirsmu Nr. 2 – 15 000,00 EUR")
    visi = " ".join(p.teksts for p in sag.sadalas["samaksa"])
    assert "tai skaitā 5 000,00 EUR" in visi and "55 818,75 EUR" in visi and "4 931,25 EUR" in visi
    assert "Pārdevējs Nr.2" in sag.puses_pardeveji

    faili = generet_paketi(definicija(None, "cirsmas_prieksligums"), dati, REKV)
    d = docx.Document(io.BytesIO(next(v for k, v in faili.items() if k.endswith(".docx"))))
    teksts = "\n".join(p.text for p in d.paragraphs)
    assert "Turpmāk kopā – Cirsma Nr.2." in teksts and "turpmāk – Cirsma." not in teksts
    assert "Piezīme: Pēc iestigošanas Cirsmu platība" in teksts
    tabulas = [t for t in d.tables if "Kvartāla" in t.rows[0].cells[1].text or "Kvartāla" in t.rows[0].cells[0].text]
    assert len(tabulas) == 2 and len(tabulas[1].rows) == 2
    assert "{" not in teksts


def test_vairaki_ipasumi_pirkuma_ligums_un_vecas_definicijas():
    import copy as _c
    from ligumu_gen.definicija import CIRSMAS_PIRKUMS
    vecais = _c.deepcopy(CIRSMAS_PIRKUMS)   # saglabāta definīcija bez jaunajiem variantiem/punktiem
    vecais.pop("versija")
    for s in vecais["sadalas"]:
        s["punkti"] = [p for p in s["punkti"] if p["id"] != "sadalijums"]
        for p in s["punkti"]:
            p["varianti"] = [v for v in p["varianti"] if v.get("nosacijums") not in ("vairaki_ipasumi", "kopipasums")]
            for v in p["varianti"]:
                if v.get("nosacijums") in ("viens_ipasums", "viens_ipasnieks"):
                    v.pop("nosacijums")
    defin = definicija({"cirsmas_pirkums": vecais}, "cirsmas_pirkums")
    dati = _divi_ipasumi("cirsmas_pirkums")
    dati.prieksligums = False
    sag = sagatavot(defin, dati, REKV)
    ids = [p.id for p in sag.sadalas["samaksa"]]
    assert ids[:2] == ["summa", "sadalijums"]
    assert "piederošajos nekustamajos īpašumos" in sag.sadalas["prieksmets"][0].teksts
    viens = sagatavot(defin, _dati(1), REKV)
    assert "sadalijums" not in [p.id for p in viens.sadalas["samaksa"]]
    assert "kura nosaukums ir **“Mežpurvi”**" in viens.sadalas["prieksmets"][0].teksts
    faili = generet_paketi(defin, dati, REKV)
    akti = [k for k in faili if k.startswith("Iepirkuma_akts")]
    assert len(akti) == 2
    ws = openpyxl.load_workbook(io.BytesIO(faili[[k for k in faili if k.startswith("Izzina")][0]])).active
    assert ws["F22"].value == 65750 and ws["F23"].value == 15000 and "Liepiņas" in ws["C23"].value


def _zeme(liz=True, n=1, e=False) -> LigumaDati:
    p = [Pardevejs("Anna Ozoliņa", "320000-00000", "Meža iela 1", "200", "a@x.lv", "AS Swedbank",
                   "LV80BANK0000435195001")]
    if n > 1:
        p.append(Pardevejs("Pēteris Kalns", "320000-00001", "Liepu iela 2", "", "", "SEB", "LV97UNLA0000000000000",
                           parstavis="Jānis Bērziņš", parstavja_kods="320000-00002", parstavja_pamats="pilnvaras"))
    return LigumaDati(veids="zemes_pirkums", e_paraksts=e, datums=date(2026, 12, 11), pardeveji=p,
                      ipasuma_nosaukums="Ozolkalni", pagasts="Sēlpils", novads="Jēkabpils", kadastra_nr="56760040001",
                      zg_nodalijums="111", summa=24000, zv_kadastrs="56760040002", zv_platiba=20.1, liz=liz,
                      altum_summa=850, rajona_tiesa="Zemgales", jaunais_nosaukums="Ozolkalnu mežs",
                      pasvaldibas_epasts="pasts@x.lv")


def test_platiba_vardiem():
    assert T.platiba(20.1) == "20,1" and T.platiba(3.0) == "3"
    assert T.decimals_vardiem(20.1) == "divdesmit komats viens"
    assert T.decimals_vardiem(20.1, ", komats, ") == "divdesmit, komats, viens"
    assert T.decimals_vardiem(0.05) == "nulle komats nulle pieci"


def test_zemes_pirkums_liz_un_apakspunkti():
    defin = definicija(None, "zemes_pirkums")
    sag = sagatavot(defin, _zeme(liz=True), REKV)
    sm = {p.id: p for p in sag.sadalas["samaksa"]}
    assert "20,1 (divdesmit komats viens) ha" in sag.sadalas["prieksmets"][0].teksts
    assert "altum" in sm and "**850,00 EUR**" in sm["altum_ieguldijumi"].teksts
    assert "2.2.punktā" in sm["neizpilde"].teksts and "iin" in sm and "IIN" not in sm["summa"].teksts
    pk = {p.id: p for p in sag.sadalas["pienakumi"]}
    assert pk["laulatais"].numurs == "3.1.1." and pk["laulatais"].limenis == 2
    assert "nav_liz" not in pk and pk["nin"].numurs == "3.1.3." and "2026.gada beigām" in pk["nin"].teksts
    assert pk["pircejs_apliecina"].numurs == "3.2" and pk["apsekojis"].numurs == "3.2.1."
    assert "Jēkabpils novada pašvaldībā" in pk["pasvaldiba"].teksts and "Altum lēmums" in pk["nostiprinajums"].teksts
    assert "trijos identiskos eksemplāros" in sag.sadalas["citi"][-1].teksts
    assert not [b for b in bridinajumi(_zeme(), REKV, defin) if "cirsm" in b]

    sag2 = sagatavot(defin, _zeme(liz=False, n=2, e=True), REKV)
    ids = [p.id for s in sag2.sadalas.values() for p in s]
    assert "altum" not in ids and "pasvaldiba" not in ids and "nav_liz" in ids and "sadalijums" in ids
    pk2 = {p.id: p for p in sag2.sadalas["pienakumi"]}
    assert pk2["laulatais"].teksts.startswith("Pārdevēju laulātie piekrīt")
    assert "(ja tas nepieciešams)" in pk2["izdevumi"].teksts
    assert "Zemgales rajona tiesas" in sag2.sadalas["citi"][-1].teksts

    faili = generet_paketi(defin, _zeme(liz=False, n=2, e=True), {**REKV, "iesniegums_epasts": "lemumi@x.lv"})
    assert sorted(faili) == ["Iesniegums_VZD_Ozolkalni.docx", "Iesniegums_pasvaldibai_Ozolkalni.docx",
                             "Zemes_pirkuma_ligums_Ozolkalni.docx"]
    lig = docx.Document(io.BytesIO(faili["Zemes_pirkuma_ligums_Ozolkalni.docx"]))
    t = "\n".join(p.text for p in lig.paragraphs)
    assert "3.1.1. Pārdevēju laulātie piekrīt" in t and "{" not in t
    pasv = docx.Document(io.BytesIO(faili["Iesniegums_pasvaldibai_Ozolkalni.docx"]))
    t = "\n".join(p.text for p in pasv.paragraphs)
    assert "Jēkabpils novada pašvaldībai" in t and "20,1 ha (divdesmit, komats, viens)" in t
    assert "”Ozolkalnu mežs”" in t and "lemumi@x.lv" in t and "Pēteris Kalns (pilnvarotā persona Jānis Bērziņš)" in t
    assert t.count("Personas kods 32000") == 2 and "{{" not in t
    vzd = docx.Document(io.BytesIO(faili["Iesniegums_VZD_Ozolkalni.docx"]))
    cel = [c.text for tb in vzd.tables for r in tb.rows for c in r.cells]
    assert "56760040002" in cel and "Anna Ozoliņa; Pēteris Kalns" in cel and "Jānis Bērziņš" in cel
