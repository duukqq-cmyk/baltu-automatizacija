"""Kartes cirsmu rindu labojumi, jaunie cirtes veidi, Excel akts, MZP attēls, SHP imports, sinhronizācija."""
import io
import os
import sys
import zipfile

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from cirsma.cirtes import APAUGUMS, KAILCIRTE, KAILCIRTE_CAURM, KOPSANA, veidaugstums  # noqa: E402
from cirsma.labojumi import Labojums, formulas_kluda, novertet_ar_labojumiem  # noqa: E402
from cirsma.parser import Inventarizacija, Nogabals  # noqa: E402
from cirsma.rules import novertet_nogabalu  # noqa: E402
from cirsma.sortiment import vertejuma_apjoms  # noqa: E402
from karte.cirsmas import aprekinat_kartes, kartes_rindas  # noqa: E402
from karte.geometrija import _no_lks, jauns_objekts, mervienibas  # noqa: E402


def _kv(x0, y0, mala, augstums=None):
    """Taisnstūris LKS-92 metros -> GeoJSON WGS84 (augstums — ja nav kvadrāts)."""
    t = _no_lks()
    h = augstums or mala
    p = [(x0, y0), (x0, y0 + h), (x0 + mala, y0 + h), (x0 + mala, y0), (x0, y0)]
    return {"type": "Polygon", "coordinates": [[list(t(x, y)) for x, y in p]]}


def _nog(nr=1, **kw):
    d = dict(nr=nr, platiba_ha=2.0, zemes_veids="Mežaudze", meza_tips="Dm", formula="7P3E", bonitate="I",
             vid_augstums=26, vid_caurmers=30, vecums=105, kraja_m3_ha=320.0, skerslaukums=30.0, kvartals="3")
    d.update(kw)
    return Nogabals(**d)


@pytest.fixture
def ainava():
    """Divi blakus 1 ha nogabali (priede 105 g., bērzs 40 g. ar G 28) + robežas."""
    n1 = _nog(1, platiba_ha=1.0)
    n2 = _nog(2, platiba_ha=1.0, formula="10B", vecums=40, vid_caurmers=18, vid_augstums=20,
              kraja_m3_ha=200.0, skerslaukums=28.0, meza_tips="Sl")
    inv = Inventarizacija(zemes_vieniba="64560020029", ipasums=None, nogabali=[n1, n2])
    rob = {"3.kv. 1": _kv(500_000, 300_000, 100), "3.kv. 2": _kv(500_100, 300_000, 100)}
    return inv, rob


# --- Jaunie cirtes veidi ---------------------------------------------------------------------

def test_kailcirte_pec_caurmera_automatiski():
    n = _nog(formula="10P", vecums=70, vid_caurmers=36, bonitate="I")   # vecums < 101, D ≥ 35
    v = novertet_nogabalu(n)
    assert v.cirtes_veids == KAILCIRTE_CAURM and v.atlauta_kailcirte and v.pec_caurmera
    assert novertet_nogabalu(_nog(formula="10P", vecums=110)).cirtes_veids == KAILCIRTE
    # Lietotājs izvēlas "Kailcirte" pēc caurmēra nogabalam — tikai nosaukums, bez "✎ Manuāli"
    v2 = novertet_ar_labojumiem([n], {"0": Labojums(cirtes_veids=KAILCIRTE)})[0]
    assert v2.cirtes_veids == KAILCIRTE and not v2.pamatojums.startswith("✎")


def test_apaugums_visa_kraja_bez_platibas_limita():
    n = _nog(platiba_ha=6.0, meza_tips="Gs", formula="6B4Ba", vecums=25, kraja_m3_ha=120.0)
    v = novertet_ar_labojumiem([n], {"0": Labojums(cirtes_veids=APAUGUMS)})[0]
    assert v.cirtes_veids == APAUGUMS and v.cirsmas_platiba == 6.0
    assert vertejuma_apjoms(v)[0] == pytest.approx(720.0)
    assert v.pamatojums.startswith("Apaugums")
    assert not any("Kailcirte" in b for b in v.bridinajumi)


# --- Labojumi: formula, H, G, D, meža tips ----------------------------------------------------

def test_augstuma_un_skerslaukuma_labojums_parrekina_kraju():
    n = _nog(formula="10P", vid_augstums=26, skerslaukums=30.0, kraja_m3_ha=320.0)
    v = novertet_ar_labojumiem([n], {"0": Labojums(vid_augstums=28)})[0]
    assert v.nogabals.kraja_m3_ha == pytest.approx(30.0 * veidaugstums("P", 28)[0], abs=0.1)   # 30 × 12.55
    v = novertet_ar_labojumiem([n], {"0": Labojums(skerslaukums=25)})[0]
    assert v.nogabals.kraja_m3_ha == pytest.approx(25.0 * veidaugstums("P", 26)[0], abs=0.1)
    # Manuāli ievadīta krāja ir noteicošā
    v = novertet_ar_labojumiem([n], {"0": Labojums(vid_augstums=28, kraja_m3_ha=400)})[0]
    assert v.nogabals.kraja_m3_ha == 400


def test_formulas_labojums_maina_sugu_sadalijumu_ne_kopapjomu():
    n = _nog(formula="10E", platiba_ha=1.0, kraja_m3_ha=300.0)
    v0 = novertet_ar_labojumiem([n], {})[0]
    v = novertet_ar_labojumiem([n], {"0": Labojums(formula="5B5E")})[0]
    apj0, apj = vertejuma_apjoms(v0), vertejuma_apjoms(v)
    assert apj[0] == pytest.approx(apj0[0])
    assert apj[1] == pytest.approx({"B": 150.0, "E": 150.0})
    assert formulas_kluda("5B4E") and formulas_kluda("") and formulas_kluda("5B5E") is None
    # Nederīga formula netiek piemērota
    v = novertet_ar_labojumiem([n], {"0": Labojums(formula="5B4E")})[0]
    assert v.nogabals.formula == "10E"


def test_caurmera_un_meza_tipa_labojums():
    n = _nog(formula="10P", vecums=70, vid_caurmers=30, platiba_ha=4.0, meza_tips="Dm")
    assert novertet_ar_labojumiem([n], {})[0].cirtes_veids != KAILCIRTE_CAURM
    v = novertet_ar_labojumiem([n], {"0": Labojums(vid_caurmers=36)})[0]
    assert v.cirtes_veids == KAILCIRTE_CAURM
    assert v.kailcirtes_ha == [4.0]                                    # sausieņos līdz 5 ha
    v = novertet_ar_labojumiem([n], {"0": Labojums(vid_caurmers=36, meza_tips="Slapjais damaksnis")})[0]
    assert v.kailcirtes_ha == [2.0, 1.5]                               # slapjaiņos max 2 ha


# --- Kartes rindas un labojumi -----------------------------------------------------------------

def test_kartes_rindas_labojumi(ainava):
    inv, rob = ainava
    o = jauns_objekts(_kv(500_000, 300_000, 200, 100), "Visa")          # abi nogabali
    o2 = jauns_objekts(_kv(500_150, 300_030, 40), "Mala", statuss="Kopšanas cirte")
    rindas = kartes_rindas([o], inv, rob)
    assert [r.apz for r in rindas] == ["3.kv. 1", "3.kv. 2"]
    a = aprekinat_kartes(rindas, {}, inv)
    assert [a.numuri[r.atslega] for r in rindas] == ["1", "2"]
    assert a.fin.kopejais_m3 == pytest.approx(320 + 200, rel=0.01)
    # Bērza nogabals nav kailcirtei — manuāls lēmums redzams, apjoms pēc uzzīmētā
    assert a.vertejumi[rindas[1].atslega].pamatojums.startswith("✎ Manuāli: Kailcirte")
    lab = {rindas[1].atslega: {"nr": "2a", "formula": "5B5E", "vid_augstums": 22, "platiba_ha": 0.5}}
    a2 = aprekinat_kartes(rindas, lab, inv)
    n2 = a2.nogabali[1]
    assert a2.numuri[rindas[1].atslega] == "2a" and n2.platiba_ha == 0.5 and n2.formula == "5B5E"
    assert n2.kraja_m3_ha == pytest.approx(28.0 * veidaugstums("B", 22)[0], abs=0.1)
    assert a2.apjomi[rindas[1].atslega] == pytest.approx(n2.kraja_m3_ha * 0.5, rel=0.01)
    # Platība seko uzzīmētajam: daļa ārpus nogabaliem pieskaitīta lielākajai daļai
    plats = jauns_objekts(_kv(500_000, 300_000, 200, 130), "Plats")
    rp = kartes_rindas([plats], inv, rob)
    assert sum(r.platiba_kartes for r in rp) == pytest.approx(2.6, abs=0.01)
    ar = max(rp, key=lambda r: r.arpus_ha)
    assert ar.arpus_ha == pytest.approx(0.6, abs=0.01)
    assert any("ārpus nogabala" in p for p in aprekinat_kartes(rp, {}, inv).piezimes[ar.atslega])
    # Kopšanas laukums: izcērtamais G × veidaugstums × platība
    r2 = kartes_rindas([o2], inv, rob)
    a3 = aprekinat_kartes(r2, {}, inv)
    v = a3.vertejumi[r2[0].atslega]
    assert v.cirtes_veids == KOPSANA and v.sk_cirte is not None
    assert a3.apjomi[r2[0].atslega] == pytest.approx(v.sk_cirte.apjoms_m3)
    gr = a.pa_cirtes_veidiem()
    assert gr == [{"statuss": "Kailcirte", "nogabali": ["1", "2"], "platiba": pytest.approx(2.0, abs=0.01),
                   "m3": pytest.approx(520, rel=0.01)}]


def test_kailcirte_kartē_netiek_dalita_tikai_bridina(ainava):
    inv, _ = ainava
    n = _nog(platiba_ha=3.0, meza_tips="Dms")
    inv3 = Inventarizacija(zemes_vieniba=None, ipasums=None, nogabali=[n])
    o = jauns_objekts(_kv(500_000, 300_000, 3.0 ** 0.5 * 100), "Liela")
    o["nogabals"] = n.apzimejums
    rindas = kartes_rindas([o], inv3, None)
    a = aprekinat_kartes(rindas, {}, inv3)
    v = a.vertejumi[rindas[0].atslega]
    assert v.kailcirtes_ha == pytest.approx([3.0], abs=0.01)           # seko uzzīmētajam
    assert any("sadali kartē" in b for b in v.bridinajumi)


# --- Excel akts un MZP -------------------------------------------------------------------------

def test_excel_akts_pec_veidnes(ainava):
    from openpyxl import load_workbook
    from cirsma.akts import AktaDati, faila_nosaukums, provizoriskais_akts
    from karte.mzp import mzp_attels
    inv, rob = ainava
    o1 = jauns_objekts(_kv(500_000, 300_000, 100), "A")
    o2 = jauns_objekts(_kv(500_100, 300_000, 100), "B", statuss="Kopšanas cirte")
    o3 = jauns_objekts(_kv(500_300, 300_000, 50), "Lauks", statuss="Apaugums")
    rindas = kartes_rindas([o1, o2, o3], inv, rob)
    lab = {rindas[2].atslega: {"formula": "10B", "kraja_m3_ha": 100}}
    a = aprekinat_kartes(rindas, lab, inv)
    png, orto = mzp_attels([o1, o2, o3], rob, None, platums=600, augstums=500, ieladet_fonu=False)
    assert png[:4] == b"\x89PNG" and not orto
    d = AktaDati(nosaukums="Lejas Ozoli", kadastrs="12340020002", novads="Cēsu", pagasts="Vaives",
                 kopeja_platiba=57.9, cirsmas_vertiba=a.fin.max_iegades_summa, attalums_m=450,
                 komentari="Labs īpašums", ierobezojumi="10.nog biotops")
    assert faila_nosaukums(d) == "NĪ_Lejas_Ozoli_12340020002.xlsx"
    tabula = [{"Nr.": a.numuri[r.atslega], "Cirtes veids": r.statuss, "Platība ha": n.platiba_ha,
               "Meža tips": n.meza_tips, "Formula": n.formula, "H m": n.vid_augstums, "D cm": n.vid_caurmers,
               "G m²/ha": n.skerslaukums, "m³/ha": n.kraja_m3_ha, "Apjoms m³": a.apjomi.get(r.atslega, 0)}
              for r, n in zip(rindas, a.nogabali)]
    x = provizoriskais_akts(d, tabula, a.pa_cirtes_veidiem(), a.fin, mzp_png=png, piezimes=["⚠ tests"])
    wb = load_workbook(io.BytesIO(x))
    assert wb.sheetnames == ["Priekšvērtējums", "Gala atskaite"]
    ws = wb["Priekšvērtējums"]
    assert (ws["F3"].value, ws["H3"].value, ws["J3"].value, ws["L3"].value, ws["N3"].value) == \
        ("Lejas Ozoli", 12340020002, "Cēsu", "Vaives", 57.9)
    assert (ws["B6"].value, ws["C6"].value, ws["D6"].value) == ("1", 1.0, 320)
    assert (ws["B8"].value, ws["C8"].value) == ("2", 1.0) and ws["D8"].value == round(a.apjomi[rindas[1].atslega])
    assert (ws["B12"].value, ws["C12"].value, ws["D12"].value) == ("Lauks", 0.25, 25)
    assert ws["B10"].value is None                                  # izlases cirtes nav
    assert ws["F6"].value == "=SUM(D6,D8,D10,D12)"                  # veidnes formula saglabājas
    assert ws["K6"].value == round(a.fin.max_iegades_summa)
    assert ws["B15"].value == "450m" and ws["B18"].value == "Labs īpašums" and ws["B25"].value == "10.nog biotops"
    assert len(ws._images) == 1 and ws._images[0].anchor._from.col == 5   # MZP — kolonnā F
    g = wb["Gala atskaite"]
    teksti = [c.value for row in g.iter_rows() for c in row if isinstance(c.value, str)]
    for virsraksts in ("Kopsavilkums", "Cirsmas (pēc kartē iezīmētā)", "Platības un apjomi pa cirtes veidiem",
                       "Apjoms pa sugām", "Sortimenti (apjoms × cena)", "Finanses", "MAKSIMĀLĀ IEGĀDES SUMMA, EUR"):
        assert virsraksts in teksti, virsraksts
    assert "⚠ tests" in teksti


# --- SHP imports ----------------------------------------------------------------------------------

def _shp_zip(prj: bool = True) -> bytes:
    import shapefile
    from pyproj import CRS
    shp, shx, dbf = io.BytesIO(), io.BytesIO(), io.BytesIO()
    w = shapefile.Writer(shp=shp, shx=shx, dbf=dbf, shapeType=shapefile.POLYGON, encoding="utf-8")
    w.field("NAME", "C")
    w.field("STATUSS", "C")
    w.poly([[(500000, 300000), (500000, 300100), (500100, 300100), (500100, 300000), (500000, 300000)]])
    w.record("Cirsma Ā", "kopšanas cirte")
    w.poly([[(500200, 300000), (500200, 300200), (500300, 300000), (500200, 300000)]])
    w.record("", "")
    w.close()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for ext, b in ((".shp", shp), (".shx", shx), (".dbf", dbf)):
            z.writestr("mape/cirsmas" + ext, b.getvalue())
        if prj:
            z.writestr("mape/cirsmas.prj", CRS.from_epsg(3059).to_wkt("WKT1_ESRI"))
    return buf.getvalue()


@pytest.mark.parametrize("prj", [True, False])
def test_shp_imports(prj):
    from karte.geometrija import nolasit_failu
    obj = nolasit_failu(_shp_zip(prj), "cirsmas.zip")
    assert [(o["nosaukums"], o["statuss"]) for o in obj] == [("Cirsma Ā", "Kopšanas cirte"),
                                                             ("cirsmas 2", "Kailcirte")]
    assert mervienibas(obj[0]["geometry"])["platiba_ha"] == pytest.approx(1.0, abs=0.002)
    assert mervienibas(obj[1]["geometry"])["platiba_ha"] == pytest.approx(1.0, abs=0.002)
    lon, lat = obj[0]["geometry"]["coordinates"][0][0]
    assert 20 < lon < 29 and 55 < lat < 59


def test_shp_atseviski_faili():
    from karte.geometrija import grupet_shp_failus, nolasit_shp
    with zipfile.ZipFile(io.BytesIO(_shp_zip())) as z:
        faili = [(os.path.basename(n), z.read(n)) for n in z.namelist()] + [("x.kml", b"<kml/>")]
    grupas, citi = grupet_shp_failus(faili)
    assert list(grupas) == ["cirsmas"] and [n for n, _ in citi] == ["x.kml"]
    assert len(nolasit_shp(grupas["cirsmas"], "cirsmas")) == 2
    with pytest.raises(ValueError):
        nolasit_shp({".dbf": b""}, "x")


# --- Sinhronizācija uz tīkla mapi -----------------------------------------------------------------

def test_eksports_uz_mapi(tmp_path, monkeypatch):
    monkeypatch.setenv("BALTU_DB", str(tmp_path / "t.db"))
    monkeypatch.delenv("DATABASE_URL", raising=False)
    from glabatuve import Glabatuve
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
    import eksports_uz_mapi as s
    g = Glabatuve(sqlite_cels=str(tmp_path / "t.db"))
    g.izveidot()
    mape = tmp_path / "mape"
    mape.mkdir()
    g.pievienot_eksportu("NĪ_A_1.xlsx", b"v1", "Arvils", "pv1")
    eid = g.pievienot_eksportu("NĪ_A_1.xlsx", b"v2", "Arvils", "pv1")    # aizstāj nesinhronizēto v1
    assert len(g.gaidosie_eksporti()) == 1
    assert s.viens_cikls(g, str(mape)) == 1
    assert (mape / "NĪ_A_1.xlsx").read_bytes() == b"v2"
    assert g.gaidosie_eksporti() == [] and g.eksporta_statuss(eid)["saglabats"]
    g.pievienot_eksportu("NĪ_A_1.xlsx", b"v3", None, "pv1")             # nākamā versija pārraksta
    s.viens_cikls(g, str(mape))
    assert (mape / "NĪ_A_1.xlsx").read_bytes() == b"v3"
    with pytest.raises(FileNotFoundError):
        s.viens_cikls(g, str(tmp_path / "nav"))
