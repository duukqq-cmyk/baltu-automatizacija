"""Testi sadaļai Cirsmas skice: failu nolasīšana, koordinātu sistēmas, numerācija, vienkāršošana, PDF, SHP."""
import io
import os
import struct
import sys
import zipfile

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from skice import koordinatas as K
from skice.eksports import koordinatas_csv, shp_faili, shp_zip
from skice.geometrija import Iestatijumi, apstradat, vienkarsot_gredzenu
from skice.ievade import gredzena_laukums, minet_no_teksta, no_kartes_objektiem, nolasit_failus
from skice.lapa import APLIECINAJUMS, izkartot, zimet
from skice.pdf import uz_pdf
from skice.svg import uz_svg

# Sešstūris ~0,996 ha pie Jelgavas (LKS-92 TM) un tā LKS-2020 koordinātas (PROJ + LĢIA NTv2 virsma)
A92 = [(482960, 279055), (483035, 279060), (483062, 279005), (483040, 278950), (482970, 278955), (482945, 279005)]
A20_PIRMAIS = (482959.9438, 279055.0794)


def _wgs(r):
    t = K._geo_uz_92()
    return [t.transform(x, y, direction="INVERSE") for x, y in r]


def _kml(placemarks: str) -> bytes:
    return (f'<?xml version="1.0"?><kml xmlns="http://www.opengis.net/kml/2.2" '
            f'xmlns:gx="http://www.google.com/kml/ext/2.2"><Document>{placemarks}</Document></kml>').encode()


def _coords(r, aizvert=True):
    r = list(r) + ([r[0]] if aizvert else [])
    return " ".join(f"{x:.9f},{y:.9f},0" for x, y in r)


def _poly_pm(nos, r, caurums=None):
    ib = (f"<innerBoundaryIs><LinearRing><coordinates>{_coords(caurums)}</coordinates></LinearRing></innerBoundaryIs>"
          if caurums else "")
    return (f"<Placemark><name>{nos}</name><Polygon><outerBoundaryIs><LinearRing><coordinates>{_coords(r)}"
            f"</coordinates></LinearRing></outerBoundaryIs>{ib}</Polygon></Placemark>")


def _forma(**kw):
    f = dict(ipasums="DEMES", kad="64740010123", datums="2026-12-11", adrese="", virsm="", mezn="", kv="12", nog="5",
             cv="kailcirte pēc caurmēra", piez="", cert=APLIECINAJUMS)
    f.update(kw)
    return f


# ------------------------------------------------------------------ koordinātas

def test_lks2020_pret_proj():
    x, y = K.lks92_uz_20(*A92[0])
    assert (x, y) == pytest.approx(A20_PIRMAIS, abs=0.001)
    assert K.lks20_uz_92(x, y) == pytest.approx(A92[0], abs=1e-6)


def test_arpus_virsmas_bez_nobides():
    assert K.lks92_uz_20(100_000, 100_000) == (100_000, 100_000)
    _, arpus = K.lks92_uz_20_saraksts([(100_000, 100_000)])
    assert arpus


@pytest.mark.parametrize("prj,kods", [
    ('PROJCS["LKS_1992_Latvia_TM",GEOGCS["GCS_LKS_1992"],PROJECTION["Transverse_Mercator"],PARAMETER["False_Easting",500000.0],'
     'PARAMETER["False_Northing",-6000000.0],PARAMETER["Central_Meridian",24.0],PARAMETER["Scale_Factor",0.9996]]', "92"),
    ('PROJCS["LKS92_Latvia_TM",GEOGCS["GCS_LKS_1992"],PROJECTION["Transverse_Mercator"],PARAMETER["False_Easting",500000.0],'
     'PARAMETER["False_Northing",0.0],PARAMETER["Central_Meridian",24.0],PARAMETER["Scale_Factor",0.9996]]', "92fn0"),
    (K.PRJ["20"], "20"),
    (K.PRJ["92"], "92"),
    ('GEOGCS["GCS_WGS_1984",DATUM["D_WGS_1984"]]', "geo"),
    ('PROJCS["UTM 34N",PARAMETER["False_Easting",500000],PARAMETER["False_Northing",0],PARAMETER["Central_Meridian",21]]', None),
])
def test_ks_no_prj(prj, kods):
    assert K.ks_no_prj(prj) == kods


# ------------------------------------------------------------------ ievade

def test_kml_poligoni_atributi_un_caurums():
    caur = [(483010, 279010), (483020, 279010), (483020, 279000), (483010, 279000)]
    kml = _kml(_poly_pm("12/5", _wgs(A92)) + _poly_pm("kv. 12 nog. 6, 7", _wgs(A92), _wgs(caur))
               + '<Placemark><name>x</name><ExtendedData><Data name="kadastrs"><value>64740010123</value></Data>'
               f'</ExtendedData><Polygon><outerBoundaryIs><LinearRing><coordinates>{_coords(_wgs(A92))}'
               '</coordinates></LinearRing></outerBoundaryIs></Polygon></Placemark>')
    c, avoti = nolasit_failus([("a.kml", kml)])
    assert [a.ks for a in avoti] == ["geo"] and len(c) == 3
    assert (c[0].info["kv"], c[0].info["nog"]) == ("12", "5")
    assert (c[1].info["kv"], c[1].info["nog"]) == ("12", "6, 7") and len(c[1].dalas[0]) == 2
    assert c[2].info["kad"] == "64740010123"
    assert c[0].dalas[0][0][0] == pytest.approx(A92[0], abs=0.01)


def test_kmz_un_gps_trase_nenoslegta():
    trase = "".join(f"<gx:coord>{x:.9f} {y:.9f} 10</gx:coord>" for x, y in _wgs(A92 + [(482950, 279040)]))
    kml = _kml(f"<Placemark><name>Trase</name><gx:Track>{trase}</gx:Track></Placemark>")
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("doc.kml", kml)
    c, _ = nolasit_failus([("t.kmz", b.getvalue())])
    assert len(c) == 1 and len(c[0].dalas[0][0]) == 7
    assert any("nav noslēgta" in x for x in c[0].bridinajumi)


def test_tikai_punkti():
    pm = "".join(f"<Placemark><Point><coordinates>{x},{y}</coordinates></Point></Placemark>" for x, y in _wgs(A92))
    c, _ = nolasit_failus([("p.kml", _kml(f"<Folder><name>Bērzi</name>{pm}</Folder>"))])
    assert len(c) == 1 and c[0].nosaukums == "Bērzi" and len(c[0].dalas[0][0]) == 6
    assert any("no 6 punktiem" in x for x in c[0].bridinajumi)


def test_shp_roundtrip_un_fn0():
    g = apstradat(nolasit_failus([("a.kml", _kml(_poly_pm("12/5", _wgs(A92))))])[0][0], Iestatijumi())
    faili = shp_faili([(g, {"NR": 1, "IPASUMS": "Ābeļkalni", "KVARTALS": "12", "NOGABALS": "5", "PLATIBA_HA": 1.0})], "92")
    c, avoti = nolasit_failus([("c.shp", faili["shp"]), ("c.dbf", faili["dbf"]), ("c.prj", faili["prj"]), ("c.cpg", faili["cpg"])])
    assert avoti[0].ks == "92" and c[0].info == {"kv": "12", "nog": "5", "kad": "", "ipasums": "Ābeļkalni"}
    assert apstradat(c[0], Iestatijumi()).platiba_m2 == pytest.approx(g.platiba_m2, abs=0.01)
    # FN=0 variants: tās pašas koordinātas + 6 000 000
    shp = bytearray(faili["shp"])
    for o in range(100 + 8 + 4 + 32 + 8 + 4, len(shp), 16):
        x, y = struct.unpack("<2d", shp[o:o + 16])
        shp[o:o + 16] = struct.pack("<2d", x, y + 6_000_000)
    prj0 = faili["prj"].decode().replace('"false_northing",-6000000', '"false_northing",0').replace('AUTHORITY["EPSG","3059"]', "")
    c0, av0 = nolasit_failus([("d.shp", bytes(shp)), ("d.prj", prj0.encode())])
    assert av0[0].ks == "92fn0" and c0[0].dalas[0][0][0] == pytest.approx(c[0].dalas[0][0][0], abs=1e-6)


def test_shp_bez_prj_nosaka_pec_koordinatam():
    g = apstradat(nolasit_failus([("a.kml", _kml(_poly_pm("x", _wgs(A92))))])[0][0], Iestatijumi())
    f = shp_faili([(g, {"NR": 1})], "92")
    c, av = nolasit_failus([("e.shp", f["shp"])])
    assert av[0].ks == "92" and av[0].minets and len(c) == 1


def test_no_kartes_objektiem():
    o = {"nosaukums": "Laukums 1", "statuss": "Kailcirte", "nogabals": "3.kv. 12",
         "geometry": {"type": "Polygon", "coordinates": [[list(p) for p in _wgs(A92) + [_wgs(A92)[0]]]]}}
    josla = dict(o, statuss="Atdalošā josla")
    c = no_kartes_objektiem([o, josla])
    assert len(c) == 1 and (c[0].info["kv"], c[0].info["nog"]) == ("3", "12")


@pytest.mark.parametrize("teksts,kv,nog", [("12/5", "12", "5"), ("kv. 12 nog. 6, 7", "12", "6, 7"),
                                           ("3.kv. 12", "3", "12"), ("Kvartāls 210, nogabals 4", "210", "4")])
def test_minet_no_teksta(teksts, kv, nog):
    r = minet_no_teksta(teksts)
    assert (r.get("kv"), r.get("nog")) == (kv, nog)


# ------------------------------------------------------------------ ģeometrija

def test_numeracija_pulkstenraditaja_virziena_no_zr():
    pret = list(reversed(A92))                               # pretēji pulksteņrādītājam, sākums citur
    c = nolasit_failus([("a.kml", _kml(_poly_pm("x", _wgs(pret))))])[0][0]
    g = apstradat(c, Iestatijumi())
    assert (g.virsotnes[0].x, g.virsotnes[0].y) == pytest.approx(A92[0], abs=0.01)   # ZR stūris
    assert gredzena_laukums(g.dalas[0][0]) < 0                                       # pulksteņrādītāja virzienā
    assert len(g.virsotnes) == 6                                                     # bez atkārtota beigu punkta
    assert g.platiba_ha == 1.0


def test_vienkarsosana():
    r = []
    for i in range(len(A92)):                                # starppunkti uz malām ar 0,3 m troksni
        (x1, y1), (x2, y2) = A92[i], A92[(i + 1) % len(A92)]
        r += [(x1 + (x2 - x1) * t / 10 + (0.3 if t % 2 else -0.3), y1 + (y2 - y1) * t / 10) for t in range(10)]
    assert len(vienkarsot_gredzenu(r, 1.0)) == 6
    assert len(vienkarsot_gredzenu(r, 0)) == 60


def test_lks2020_izvade():
    c = nolasit_failus([("a.kml", _kml(_poly_pm("x", _wgs(A92))))])[0][0]
    g = apstradat(c, Iestatijumi(ks="20"))
    assert (g.virsotnes[0].x, g.virsotnes[0].y) == pytest.approx(A20_PIRMAIS, abs=0.01)


# ------------------------------------------------------------------ lapa, PDF, eksports

def test_pdf_un_svg():
    c, _ = nolasit_failus([("a.kml", _kml(_poly_pm("12/5", _wgs(A92))))])
    L = izkartot(c[0], _forma(), Iestatijumi())
    assert L.merogs == 5000 and not L.bridinajumi
    lapas = zimet(L, None, c)
    pdf = uz_pdf(lapas, "Cirsmas skice")
    assert pdf.startswith(b"%PDF") and pdf.count(b"/Type /Page\n") + pdf.count(b"/Type /Page>") >= 1
    svg = uz_svg(lapas[0])
    assert "CIRSMAS SKICE" in svg and "482960,00" in svg and "LKS-92 TM" in svg


def test_daudz_virsotnu_turpinajuma_lapa():
    import math
    r = [(500000 + 150 * math.cos(-2 * math.pi * k / 120), 300000 + 150 * math.sin(-2 * math.pi * k / 120)) for k in range(120)]
    c = nolasit_failus([("a.kml", _kml(_poly_pm("x", _wgs(r))))])[0][0]
    L = izkartot(c, _forma(), Iestatijumi())
    lapas = zimet(L)
    assert len(lapas) >= 2 and any("turpinās" in b for b in L.bridinajumi)
    assert any("Vienkāršot" in b for b in L.bridinajumi)


def test_merogs_vienmer_5000_ja_nav_izvelets_cits():
    videjs = [(480000, 280000), (480200, 280000), (480200, 279850), (480000, 279850)]   # 3 ha
    c = nolasit_failus([("a.kml", _kml(_poly_pm("x", _wgs(videjs))))])[0][0]
    L = izkartot(c, _forma(), Iestatijumi())
    assert L.merogs == 5000 and not any("neietilpst" in b for b in L.bridinajumi)
    assert izkartot(c, _forma(), Iestatijumi(merogs="10000")).merogs == 10000


def test_lielai_cirsmai_bridina_bet_merogu_nemaina():
    liels = [(480000, 280000), (482400, 280000), (482400, 278000), (480000, 278000)]   # 2,4 × 2 km
    c = nolasit_failus([("a.kml", _kml(_poly_pm("x", _wgs(liels))))])[0][0]
    L = izkartot(c, _forma(), Iestatijumi())
    assert L.merogs == 5000 and any("neietilpst" in b for b in L.bridinajumi)
    assert not any("neietilpst" in b for b in izkartot(c, _forma(), Iestatijumi(merogs="25000")).bridinajumi)


def test_kadastra_brīdinajums():
    c = nolasit_failus([("a.kml", _kml(_poly_pm("x", _wgs(A92))))])[0][0]
    assert any("11 cipari" in b for b in izkartot(c, _forma(kad="123"), Iestatijumi()).bridinajumi)


def test_shp_zip_un_csv():
    c = nolasit_failus([("a.kml", _kml(_poly_pm("x", _wgs(A92))))])[0][0]
    g = apstradat(c, Iestatijumi(ks="20", asis="ne"))
    z = zipfile.ZipFile(io.BytesIO(shp_zip([(g, {"NR": 1})], "20", "cirsmas_LKS2020")))
    assert sorted(z.namelist()) == sorted(f"cirsmas_LKS2020.{e}" for e in ("shp", "shx", "dbf", "prj", "cpg"))
    assert b"10306" in z.read("cirsmas_LKS2020.prj")
    csv = koordinatas_csv(g, Iestatijumi(ks="20", asis="ne")).decode("utf-8-sig").splitlines()
    assert csv[0] == "Nr.;X;Y" and csv[1].startswith("1;279055,08;482959,94")
