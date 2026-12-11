"""Testi ĢIS kartes modulim: KML/GeoJSON imports, LKS-92 mērījumi, zīmējumu sinhronizācija, pārrēķins."""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from karte.geometrija import (
    _no_lks, apvienot_ar_zimejumiem, jauns_objekts, kopplatiba_ha, lks_uz_wgs, mervienibas,
    nolasit_failu, nolasit_kml, parklasanas, uz_geojson, uz_kml,
)


def _kvadrats_lks(x0, y0, mala):
    """Kvadrāts LKS-92 metros -> GeoJSON poligons WGS84."""
    t = _no_lks()
    punkti = [(x0, y0), (x0 + mala, y0), (x0 + mala, y0 + mala), (x0, y0 + mala), (x0, y0)]
    return {"type": "Polygon", "coordinates": [[list(t(x, y)) for x, y in punkti]]}


# Struktūra kā lietotāju KML failos no tīmekļa kartes zīmēšanas rīka (ExtendedData COLOR/AREA)
KML_PARAUGS = """<kml xmlns="http://www.opengis.net/kml/2.2"><Document>
<Placemark id="a"><ExtendedData><Data name="AREA"><value>1.00 ha</value></Data>
<Data name="COLOR"><value>#eb144c</value></Data><Data name="DESCRIPTION"><value>Priedes</value></Data>
</ExtendedData><Polygon><outerBoundaryIs><LinearRing><coordinates>{a}</coordinates></LinearRing>
</outerBoundaryIs></Polygon></Placemark>
<Placemark><name>Krautuve</name><Style><LineStyle><color>ff00ff00</color></LineStyle></Style>
<LineString><coordinates>24.50,57.10 24.51,57.10</coordinates></LineString></Placemark>
<Placemark><name>Punkts</name><Point><coordinates>24.5,57.1,0</coordinates></Point></Placemark>
</Document></kml>"""


def _koord_teksts(geom):
    return " ".join(f"{x},{y}" for x, y in geom["coordinates"][0])


def test_platiba_lks92():
    g = _kvadrats_lks(500_000, 300_000, 100)            # 100 × 100 m = 1 ha
    m = mervienibas(g)
    assert m["platiba_ha"] == pytest.approx(1.0, abs=0.001)
    assert m["garums_m"] == pytest.approx(400, abs=0.5)
    assert (m["x"], m["y"]) == (500_050, 300_050)


def test_kml_imports():
    g = _kvadrats_lks(500_000, 300_000, 100)
    obj = nolasit_kml(KML_PARAUGS.format(a=_koord_teksts(g)).encode(), "GRIVAS.kml")
    assert [o["geometry"]["type"] for o in obj] == ["Polygon", "LineString", "Point"]
    assert obj[0]["nosaukums"] == "GRIVAS 1"           # bez <name> -> faila nosaukums
    assert obj[0]["krasa"] == "#eb144c"
    assert obj[0]["piezimes"] == "Priedes"
    assert obj[0]["statuss"] == "Kailcirte"
    assert obj[1]["nosaukums"] == "Krautuve" and obj[1]["krasa"] == "#00ff00"   # aabbggrr -> #rrggbb
    assert obj[1]["statuss"] == "Cits"
    assert mervienibas(obj[0]["geometry"])["platiba_ha"] == pytest.approx(1.0, abs=0.001)


def test_kml_eksports_un_atpakal():
    o = jauns_objekts(_kvadrats_lks(500_000, 300_000, 200), "Cirsma A")
    o["nogabals"] = "3.kv. 12"
    kml = uz_kml([o])
    atpakal = nolasit_kml(kml)
    assert atpakal[0]["nosaukums"] == "Cirsma A"
    assert mervienibas(atpakal[0]["geometry"])["platiba_ha"] == pytest.approx(4.0, abs=0.002)
    gj = json.dumps(uz_geojson([o]))
    no_gj = nolasit_failu(gj.encode(), "x.geojson")
    assert no_gj[0]["nogabals"] == "3.kv. 12" and no_gj[0]["statuss"] == "Kailcirte"


def test_parklasanas_un_kopplatiba():
    a = jauns_objekts(_kvadrats_lks(500_000, 300_000, 100), "A")
    b = jauns_objekts(_kvadrats_lks(500_050, 300_000, 100), "B")   # pārklājas 50 × 100 m
    p = parklasanas([a, b])
    assert len(p) == 1 and p[0][2] == pytest.approx(5000, rel=0.01)
    assert kopplatiba_ha([a, b]) == pytest.approx(1.5, abs=0.002)


def test_zimejumu_sinhronizacija():
    a = jauns_objekts(_kvadrats_lks(500_000, 300_000, 100), "A")
    b = jauns_objekts(_kvadrats_lks(501_000, 300_000, 100), "B")
    fa = {"type": "Feature", "properties": {"id": a["id"]}, "geometry": a["geometry"]}
    jauns = {"type": "Feature", "properties": {}, "geometry": _kvadrats_lks(502_000, 300_000, 50)}
    # B izdzēsts, pievienots jauns laukums, A nemainīts
    rez, mainits = apvienot_ar_zimejumiem([a, b], [fa, jauns])
    assert mainits
    assert [o["nosaukums"] for o in rez] == ["A", "Laukums 3"]
    assert rez[0]["id"] == a["id"]
    # Tas pats stāvoklis vēlreiz — nekas nemainās
    rez2, mainits2 = apvienot_ar_zimejumiem(rez, [fa, {**jauns, "properties": {"id": rez[1]["id"]}}])
    assert not mainits2 and rez2 == rez
    # Labota robeža -> ģeometrija atjaunojas, īpašības paliek
    rez[0]["statuss"] = "Kopšanas cirte"
    labots = {**fa, "geometry": _kvadrats_lks(500_000, 300_000, 120)}
    rez3, mainits3 = apvienot_ar_zimejumiem(rez[:1], [labots])
    assert mainits3 and rez3[0]["statuss"] == "Kopšanas cirte"
    assert mervienibas(rez3[0]["geometry"])["platiba_ha"] == pytest.approx(1.44, abs=0.002)


def test_lks_uz_wgs():
    lat, lon = lks_uz_wgs(500_000, 300_000)
    assert 56.5 < lat < 57.5 and 23.5 < lon < 25


VMD = os.path.join(os.path.dirname(__file__), "..", "dati",
                   "Nogabalu_raksturojosie_raditaji_64560020029.pdf")


@pytest.mark.skipif(not os.path.exists(VMD), reason="Nav parauga PDF")
def test_kartes_cirsma_piesaistita_nogabalam():
    """Laukums, piesaistīts PDF nogabalam (bez robežām): platība = uzzīmētā, apjoms = krāja × platība."""
    from cirsma.parser import parse_inventory_pdf
    from cirsma.rules import atlasit_kailcirtes
    from karte.cirsmas import aprekinat_kartes, kartes_rindas

    inv = parse_inventory_pdf(VMD)
    cirtami = [v.nogabals for v in atlasit_kailcirtes(inv.nogabali) if v.atlauta_kailcirte]
    n = cirtami[0]
    puse = (n.platiba_ha * 10_000 / 2) ** 0.5                       # puse no nogabala platības
    o = jauns_objekts(_kvadrats_lks(500_000, 300_000, puse), "Cirsma")
    o["nogabals"] = n.apzimejums
    rindas = kartes_rindas([o], inv, None)
    assert len(rindas) == 1 and rindas[0].apz == n.apzimejums
    assert rindas[0].platiba_kartes == pytest.approx(n.platiba_ha / 2, abs=0.01)
    a = aprekinat_kartes(rindas, {}, inv)
    assert a.numuri[rindas[0].atslega] == str(n.nr)
    assert a.fin.kopejais_m3 == pytest.approx(n.kraja_m3_ha * n.platiba_ha / 2, rel=0.02)
    assert a.pa_cirtes_veidiem()[0]["nogabali"] == [str(n.nr)]


# --- Kadastra meklēšana (VZD INSPIRE WFS) ---------------------------------------

KAD_FIX = os.path.join(os.path.dirname(__file__), "dati", "kadastrs_64560020029.json")


def test_apzimejumi_no_teksta():
    from karte.kadastrs import apzimejumi
    assert apzimejumi("8064 001 0066") == ["80640010066"]
    assert apzimejumi("80640010066, 80440060026; 80640010066") == ["80640010066", "80440060026"]
    assert apzimejumi("8064001006680440060026") == ["80640010066", "80440060026"]
    assert apzimejumi("123") == []


def test_kadastrs_atbilde_un_platiba():
    from karte.kadastrs import parset_atbildi
    with open(KAD_FIX, encoding="utf-8") as f:
        zv = parset_atbildi(json.load(f))
    assert len(zv) == 1 and zv[0]["kadastrs"] == "64560020029"
    assert zv[0]["platiba_ha"] == pytest.approx(10.6)
    assert "kadastrs.lv" in zv[0]["saite"]
    # Grafiskā platība (LKS-92) var atšķirties no kadastrā reģistrētās — šeit 10.35 pret 10.6 ha
    assert zv[0]["platiba_graf_ha"] == pytest.approx(10.35, abs=0.01)


def test_kadastrs_rezerves_serviss(monkeypatch):
    import io
    import karte.kadastrs as k
    with open(KAD_FIX, "rb") as f:
        saturs = f.read()
    izsaukumi = []

    class Atbilde(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def urlopen(req, timeout):
        izsaukumi.append(req.full_url)
        if len(izsaukumi) == 1:
            raise OSError("nav savienojuma")
        return Atbilde(saturs)

    class Atvertajs:
        def __init__(self, f):
            self.open = f

    monkeypatch.setattr(k, "_atvertajs", lambda: Atvertajs(urlopen))
    monkeypatch.setattr(k, "WFS_ADRESES", ["https://a.example/wfs", "https://b.example/wfs"])
    zv = k.atrast(["64560020029", "99999999999"])
    assert [z["kadastrs"] for z in zv] == ["64560020029"]
    assert "featureID=CP64560020029,CP99999999999" in izsaukumi[1]
    monkeypatch.setattr(k, "_atvertajs", lambda: Atvertajs(lambda *a, **kw: (_ for _ in ()).throw(OSError("x"))))
    with pytest.raises(k.KadastrsKluda):
        k.atrast(["64560020029"])


# --- MVR nogabali un automātiskā sadale pa nogabaliem -------------------------------

def _mvr_parquet():
    import io as _io
    import pandas as pd
    import shapely
    from shapely.geometry import shape
    t = _no_lks()
    rindas = []
    for nog, x0, plat in [(1, 500_000, 100), (2, 500_100, 100)]:     # divi blakus 1 ha nogabali
        g = shape(_kvadrats_lks(x0, 300_000, plat))
        rindas.append({"kadastrs": "64560020029", "kvart": "3", "nog": str(nog), "anog": "0",
                       "nog_plat": 1.0, "zkat": "10", "mt": "4", "izc": "1", "formula": "8P2B",
                       "a10": 101.0, "h10": 27.0, "d10": 32.0, "v_nog": 300.0, "bon": "1",
                       "p_darbv": "0", "p_cirp": "0", "plant_audz": "0", "geom": shapely.to_wkb(g)})
    rindas.append({**rindas[0], "kadastrs": "64560020030", "nog": "9"})
    buf = _io.BytesIO()
    pd.DataFrame(rindas).to_parquet(buf, index=False)
    return buf.getvalue()


def test_mvr_nogabali_un_vertejums():
    from cirsma.rules import novertet_nogabalu
    from karte.mvr import nogabali_no_faila, robezas, uz_inventarizaciju
    df = nogabali_no_faila(_mvr_parquet(), "64560020029")
    assert len(df) == 2
    inv = uz_inventarizaciju("64560020029", df)
    n = inv.nogabali[0]
    assert (n.apzimejums, n.bonitate, n.vecums, n.kraja_m3_ha, n.zemes_veids) == \
        ("3.kv. 1", "I", 101, 300.0, "Mežaudze")
    assert novertet_nogabalu(n).atlauta_kailcirte            # 101 g. priede, I bon.
    r = robezas(df)
    assert set(r) == {"3.kv. 1", "3.kv. 2"}
    assert mervienibas(r["3.kv. 1"])["platiba_ha"] == pytest.approx(1.0, abs=0.001)
    assert nogabali_no_faila(None, "1").empty


def test_cirsma_automatiski_sadalas_pa_nogabaliem():
    from karte.cirsmas import aprekinat_kartes, kartes_rindas
    from karte.mvr import nogabali_no_faila, robezas, uz_inventarizaciju
    from karte.parrekins import uzmeritas_platibas
    df = nogabali_no_faila(_mvr_parquet(), "64560020029")
    inv, rob = uz_inventarizaciju("64560020029", df), robezas(df)
    # Cirsma: 60 m no 1. nogabala + 40 m no 2. (100 m augstumā) = 0.6 ha + 0.4 ha
    cirsma = jauns_objekts(_kvadrats_lks(500_040, 300_000, 100), "C")
    assert uzmeritas_platibas([cirsma], rob) == {"3.kv. 1": 0.6, "3.kv. 2": 0.4}
    rindas = kartes_rindas([cirsma], inv, rob)
    assert {r.apz: round(r.platiba_kartes, 2) for r in rindas} == {"3.kv. 1": 0.6, "3.kv. 2": 0.4}
    a = aprekinat_kartes(rindas, {}, inv)
    assert a.fin.kopejais_m3 == pytest.approx(300 * 1.0, rel=0.01)   # 300 m³/ha × (0.6+0.4) ha
    # Sīka pārklāšanās ar kaimiņu (< 0.01 ha) netiek atsevišķi — pieskaitīta lielākajai daļai
    gandriz = jauns_objekts(_kvadrats_lks(500_000.5, 300_000, 99.6), "G")
    assert set(uzmeritas_platibas([gandriz], rob)) == {"3.kv. 1"}
    r2 = kartes_rindas([gandriz], inv, rob)
    assert [r.apz for r in r2] == ["3.kv. 1"]
    assert r2[0].platiba_kartes == pytest.approx(mervienibas(gandriz["geometry"])["platiba_ha"], abs=0.001)
    # Manuāla piesaiste ir noteicošā
    cirsma_p = dict(cirsma, nogabals="3.kv. 2")
    assert uzmeritas_platibas([cirsma_p], rob) == {"3.kv. 2": 1.0}
    assert [(r.apz, round(r.platiba_kartes, 2)) for r in kartes_rindas([cirsma_p], inv, rob)] == [("3.kv. 2", 1.0)]
    # Laukums ārpus nogabaliem — viena rinda bez nogabala datiem
    arpus = jauns_objekts(_kvadrats_lks(510_000, 300_000, 50), "Apaugums", statuss="Apaugums")
    r3 = kartes_rindas([arpus], inv, rob)
    assert len(r3) == 1 and r3[0].apz is None and r3[0].bazes is None
    a3 = aprekinat_kartes(r3, {}, inv)
    assert a3.fin.kopejais_m3 == 0 and a3.piezimes[r3[0].atslega][0].startswith("⚠ Nav audzes datu")


MVR_FIX = os.path.join(os.path.dirname(__file__), "dati", "mvr_64560020029.parquet")


@pytest.mark.skipif(not (os.path.exists(MVR_FIX) and os.path.exists(VMD)), reason="Nav paraugu")
def test_mvr_sakrit_ar_vmd_pdf():
    """Reālie MVR dati (2026. g. okt.) zemes vienībai 64560020029 = VMD inventarizācijas PDF."""
    from cirsma.parser import parse_inventory_pdf
    from cirsma.rules import novertet_nogabalu
    from cirsma.sortiment import aprekinat
    from karte.mvr import nogabali_no_faila, robezas, uz_inventarizaciju
    with open(MVR_FIX, "rb") as f:
        df = nogabali_no_faila(f.read(), "64560020029")
    mvr = uz_inventarizaciju("64560020029", df)
    pdf = parse_inventory_pdf(VMD)
    pec_apz = {n.apzimejums: n for n in mvr.nogabali}
    assert set(pec_apz) == {n.apzimejums for n in pdf.nogabali}
    for p in pdf.nogabali:
        m = pec_apz[p.apzimejums]
        assert m.platiba_ha == pytest.approx(p.platiba_ha)
        if p.ir_mezaudze:
            assert (m.vecums, m.bonitate, m.vid_augstums, m.vid_caurmers, m.kraja_m3_ha) == \
                (p.vecums, p.bonitate, p.vid_augstums, p.vid_caurmers, p.kraja_m3_ha)
            assert m.formula.replace(" ", "") == p.formula.replace(" ", "")
            assert novertet_nogabalu(m).atlauta_kailcirte == novertet_nogabalu(p).atlauta_kailcirte
    # Tā pati cirsmas vērtība no reģistra un no PDF
    from cirsma.rules import atlasit_kailcirtes
    a = aprekinat(atlasit_kailcirtes(mvr.nogabali))
    b = aprekinat(atlasit_kailcirtes(pdf.nogabali))
    assert a.kopejais_m3 == pytest.approx(b.kopejais_m3, abs=1)
    assert a.max_iegades_summa == pytest.approx(b.max_iegades_summa, abs=20)
    # Robežu platības atbilst reģistra platībām (±3 %)
    for apz, g in robezas(df).items():
        assert mervienibas(g)["platiba_ha"] == pytest.approx(pec_apz[apz].platiba_ha, rel=0.03, abs=0.01)


@pytest.mark.skipif(not os.path.exists(MVR_FIX), reason="Nav parauga")
def test_visa_zemes_vieniba_seko_zimejumam():
    """Uzzīmējot visu zemes vienību kā kailcirti, aprēķinā ir viss uzzīmētais; neatbilstošajiem — ✎/⚠."""
    import shapely
    from cirsma.rules import atlasit_kailcirtes
    from karte.cirsmas import aprekinat_kartes, kartes_rindas
    from karte.mvr import nogabali_no_faila, robezas, uz_inventarizaciju
    with open(MVR_FIX, "rb") as f:
        df = nogabali_no_faila(f.read(), "64560020029")
    inv, rob = uz_inventarizaciju("64560020029", df), robezas(df)
    visa = shapely.union_all([shapely.from_wkb(b) for b in df["geom"]]).buffer(0.0001)
    ext = [[round(x, 6), round(y, 6)] for x, y in visa.exterior.coords]
    o = jauns_objekts({"type": "Polygon", "coordinates": [ext]}, "Visa ZV")
    rindas = kartes_rindas([o], inv, rob)
    assert {r.apz for r in rindas} == set(rob)
    assert sum(r.platiba_kartes for r in rindas) == pytest.approx(mervienibas(o["geometry"])["platiba_ha"], rel=1e-3)
    a = aprekinat_kartes(rindas, {}, inv)
    cirtami = {v.nogabals.apzimejums for v in atlasit_kailcirtes(inv.nogabali) if v.atlauta_kailcirte}
    for r in rindas:
        v = a.vertejumi.get(r.atslega)
        if v is not None and r.apz not in cirtami:
            assert v.pamatojums.startswith("✎ Manuāli: Kailcirte"), r.apz   # redzams, ka neatbilst


def test_vzd_proxy_no_vides(monkeypatch):
    import karte.kadastrs as k
    monkeypatch.delenv("VZD_PROXY", raising=False)
    assert not k.proxy_iestatits()
    monkeypatch.setenv("VZD_PROXY", "http://baltu:slepens@185.72.86.90:38129")
    assert k.proxy_iestatits()
    ph = [h for h in k._atvertajs().handlers if isinstance(h, k.urllib.request.ProxyHandler)]
    assert ph and ph[0].proxies["https"] == "http://baltu:slepens@185.72.86.90:38129"
    # Kļūdas tekstā parole neparādās
    monkeypatch.setattr(k, "WFS_ADRESES", ["https://a.example/wfs"])

    class Kluda:
        def open(self, *a, **kw):
            raise OSError("proxy http://baltu:slepens@185.72.86.90:38129 refused")

    monkeypatch.setattr(k, "_atvertajs", lambda: Kluda())
    with pytest.raises(k.KadastrsKluda) as e:
        k.atrast(["64560020029"])
    assert "slepens" not in str(e.value)


def test_mvr_privats_repo_ar_tokenu(monkeypatch):
    import io
    import json as _json
    import karte.mvr as m
    monkeypatch.setenv("MVR_GITHUB_TOKEN", "tok")
    monkeypatch.setattr(m, "_ASSETI", None)
    pieprasijumi = []

    class R(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def urlopen(req, timeout):
        pieprasijumi.append(req)
        u = req.full_url
        if u.endswith("/releases/tags/mvr-dati"):
            return R(_json.dumps({"id": 7}).encode())
        if "/releases/7/assets" in u:
            return R(_json.dumps([{"name": "mvr_6456.parquet", "id": 42}]).encode())
        if u.endswith("/releases/assets/42"):
            return R(b"PARQUET")
        raise AssertionError(u)

    monkeypatch.setattr(m.urllib.request, "urlopen", urlopen)
    assert m.lejupieladet_teritoriju("6456") == b"PARQUET"
    assert m.lejupieladet_teritoriju("9999") is None
    pedejais = pieprasijumi[-1] if pieprasijumi else None
    assert pedejais.get_header("Accept") == "application/octet-stream"
    # Tokens netiek pārsūtīts pāradresācijā (S3)
    assert "Authorization" in pedejais.unredirected_hdrs and "Authorization" not in pedejais.headers


def test_automatiskas_cirsmas_sadala_lielu_nogabalu():
    """3,2 ha slapjajā damaksnī -> kailcirte 2 ha + josla 0,5 ha + kailcirte 0,7 ha."""
    from cirsma.parser import Inventarizacija, Nogabals
    from karte.geometrija import lks_geometrija, mervienibas
    from karte.cirsmas import aprekinat_kartes, kartes_rindas
    from karte.parrekins import JOSLAS_STATUSS, automatiskas_cirsmas, blakus_kailcirsu_bridinajumi

    n = Nogabals(nr=1, platiba_ha=3.2, zemes_veids="Mežaudze", meza_tips="Dms", formula="10B75",
                 bonitate="I", vid_augstums=24, vid_caurmers=26, vecums=75, kraja_m3_ha=250)
    inv = Inventarizacija(zemes_vieniba=None, ipasums=None, nogabali=[n])
    g = _kvadrats_lks(500_000, 300_000, (3.2 * 10_000) ** 0.5)
    obj = automatiskas_cirsmas(inv, {n.apzimejums: g})
    statusi = [o["statuss"] for o in obj]
    assert statusi == ["Kailcirte", JOSLAS_STATUSS, "Kailcirte"]
    ha = [round(mervienibas(o["geometry"])["platiba_ha"], 2) for o in obj]
    assert ha == pytest.approx([2.0, 0.5, 0.7], abs=0.01)
    assert blakus_kailcirsu_bridinajumi(obj, inv, {n.apzimejums: g}) == []   # josla atdala
    rindas = kartes_rindas(obj, inv, {n.apzimejums: g})        # josla nav cirsma
    assert [round(r.platiba_kartes, 2) for r in rindas] == pytest.approx([2.0, 0.7], abs=0.01)
    a = aprekinat_kartes(rindas, {}, inv)
    assert [a.numuri[r.atslega] for r in rindas] == ["1 (1)", "1 (2)"]
    assert a.fin.kopejais_m3 == pytest.approx(250 * 2.7, rel=0.01)
    # bez joslas abas kailcirtes saskaras -> brīdinājums
    bez_joslas = [o for o in obj if o["statuss"] != JOSLAS_STATUSS]
    from shapely.geometry import mapping
    from karte.geometrija import wgs_geometrija
    a, b = (lks_geometrija(o["geometry"]) for o in bez_joslas)
    bez_joslas[1] = dict(bez_joslas[1], geometry=wgs_geometrija(b.buffer(60).difference(a.buffer(-0.5)).intersection(
        lks_geometrija(g))))
    assert blakus_kailcirsu_bridinajumi(bez_joslas, inv, {n.apzimejums: g})


def test_apvienot_statuss_un_jauna_figura_no_kartes():
    """Kartes izvēlne maina statusu; klikšķis uz nogabala pievieno figūru ar nosaukumu/statusu."""
    from karte.geometrija import apvienot_ar_zimejumiem
    o = jauns_objekts(_kvadrats_lks(500_000, 300_000, 100), "Cirsma 1")
    zim = [{"type": "Feature", "geometry": o["geometry"],
            "properties": {"id": o["id"], "statuss": "Kopšanas cirte", "darbiba": "sadalit"}},
           {"type": "Feature", "geometry": _kvadrats_lks(501_000, 300_000, 50),
            "properties": {"nosaukums": "Cirsma 3.kv. 9", "statuss": "Kailcirte"}}]
    jauni, mainits = apvienot_ar_zimejumiem([o], zim)
    assert mainits and jauni[0]["statuss"] == "Kopšanas cirte" and jauni[0]["darbiba"] == "sadalit"
    assert jauni[1]["nosaukums"] == "Cirsma 3.kv. 9" and jauni[1]["statuss"] == "Kailcirte"
    # dzēsts kartē -> pazūd
    jauni2, m2 = apvienot_ar_zimejumiem([o], [])
    assert m2 and jauni2 == []


def test_sadalit_objektu_pec_izvelnes():
    from karte.geometrija import mervienibas
    from karte.parrekins import sadalit_objektu
    o = jauns_objekts(_kvadrats_lks(500_000, 300_000, (3.2 * 10_000) ** 0.5), "Cirsma X")
    dalas = sadalit_objektu(o, None, None)          # nav meža tipa -> stingrākais limits 2 ha
    assert [d["statuss"] for d in dalas] == ["Kailcirte", "Atdalošā josla", "Kailcirte"]
    assert [round(mervienibas(d["geometry"])["platiba_ha"], 2) for d in dalas] == pytest.approx([2.0, 0.5, 0.7], abs=0.01)
    mazs = jauns_objekts(_kvadrats_lks(500_000, 300_000, 100), "Mazs")   # 1 ha
    assert sadalit_objektu(mazs, None, None) == [mazs]
