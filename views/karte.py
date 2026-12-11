"""Modulis: ĢIS karte — cirsmu iezīmēšana, labošana, gala aprēķins un provizoriskais akts (Excel).

Plūsma: atrod zemes vienību pēc kadastra -> iezīmē cirsmas (klikšķis uz nogabala iezīmēšanas
režīmā, zīmēšanas rīks, imports KML/GeoJSON/SHP) -> zem kartes tikai iezīmētās cirsmas ar
rediģējamiem datiem -> gala atskaite -> Saglabāt (datubāze + Excel akts uz tīkla mapi).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile

import folium
import shapely
from shapely.geometry import mapping
import pandas as pd
import streamlit as st
from branca.element import MacroElement, Template
from folium import plugins
from streamlit_folium import st_folium

from cirsma.akts import AktaDati, faila_nosaukums, provizoriskais_akts
from cirsma.cirtes import KOPSANA
from cirsma.formula import SUGU_NOSAUKUMI
from cirsma.labojumi import formulas_kluda
from cirsma.novertejums import fmt
from cirsma.parser import parse_inventory_pdf
from cirsma.pdf_atskaite import priekvertejuma_pdf
from cirsma.rules import novertet_nogabalu
from karte.cirsmas import (
    CIRTES_STATUSI, LABOJAMIE, MEZA_TIPI, VEIDS_STATUSS, aprekinat_kartes, ir_cirtes_laukums, kartes_rindas,
    meza_tipa_nosaukums, rindu_numuri,
)
from karte.geometrija import (
    LAUKUMA_STATUSI, STATUSI, apvienot_ar_zimejumiem, grupet_shp_failus, ir_laukums, jauns_objekts,
    lks_uz_wgs, mervienibas, nolasit_failu, nolasit_shp, normalizet_statusu, parklasanas,
    robezas, uz_geojson, uz_kml,
)
from karte.kadastrs import KadastrsKluda, apzimejumi, atrast
from karte.mzp import mzp_png_kesots
from karte.mvr import MvrKluda, lejupieladet_teritoriju, nogabali_no_faila
from karte.mvr import robezas as mvr_robezas, uz_inventarizaciju
from karte.parrekins import (
    CIRSMAS_STATUSS, automatiskas_cirsmas, blakus_kailcirsu_bridinajumi, sadalit_objektu, uzmeritas_visas,
)
from karte.slani import ATRIBUCIJA, ORTOFOTO, VEGETACIJA, VMD_NOGABALI
from views.ikonas import svg as _svg
from views.kopigi import aktivais_cenradis, glabatuve, lietotajs

# VZD proxy no Streamlit Secrets (drošībai arī tad, ja Secrets netiek padoti kā vides mainīgie)
try:
    for _atsl in ("VZD_PROXY", "MVR_GITHUB_TOKEN"):
        if st.secrets.get(_atsl) and not os.environ.get(_atsl):
            os.environ[_atsl] = str(st.secrets[_atsl])
except Exception:  # noqa: BLE001 — lokāli Secrets var nebūt
    pass

LATVIJA = {"center": [56.95, 24.6], "zoom": 8}
AKCENTS = "#ff4b4b"      # aplikācijas pogu krāsa — līnijām un virsotnēm kartē

ss = st.session_state
ss.setdefault("karte_objekti", [])
ss.setdefault("karte_skats", None)
ss.setdefault("karte_pietuvinat", False)
ss.setdefault("karte_versija", 0)
ss.setdefault("karte_pedejie_zim", None)
ss.setdefault("karte_importeti", set())
ss.setdefault("karte_zv", [])            # atrastās zemes vienības (VZD)
ss.setdefault("karte_zv_zina", None)
ss.setdefault("karte_fokuss", None)
ss.setdefault("karte_vmd", True)          # VMD mežaudžu plāns (WMS)
ss.setdefault("karte_veg", False)         # veģetācijas augstums (izlīdzināts)
ss.setdefault("karte_auto_zv", [])        # zemes vienības, kurām jāiezīmē cērtamie nogabali
ss.setdefault("karte_auto", True)
ss.setdefault("karte_rindu_lab", {})      # iezīmēto cirsmu labojumi: "<objekts>|<nogabals>" -> {lauks: vērtība}
ss.setdefault("karte_akts", {})           # akta lauki (nosaukums, novads, pagasts, ...)
ss.setdefault("karte_tabula_v", 0)
cenradis = aktivais_cenradis()
nt = cenradis.noteikumi
aprekina_param = cenradis.aprekina_parametri()
if ss.pop("karte_ieslegt_nogabalus", False):
    ss.karte_vmd = True
# Saglabātie darbi ar noņemtiem statusiem (piem., "Krautuve / ceļš") -> pašreizējie statusi
for _o in ss.karte_objekti:
    if _o.get("statuss") not in STATUSI:
        _o["statuss"] = normalizet_statusu(_o.get("statuss"), ir_laukums(_o))


# Karte tiek pārzīmēta (HTML mainās) tikai pilnā lapas pārlādē. Pārvietojot karti, fragments
# saglabā skatu `karte_skats`, bet HTML izmanto `karte_skats_html`, lai karte nepārlādētos.
ss.karte_skats_html = ss.karte_skats
ss.karte_pietuvinat_html = ss.karte_pietuvinat
ss.karte_fokuss_html = ss.karte_fokuss


def _mainits(pietuvinat: bool = False) -> None:
    ss.karte_versija += 1
    if pietuvinat:
        ss.karte_pietuvinat = ss.karte_pietuvinat_html = True


@st.cache_data(ttl=12 * 3600, show_spinner="Ielādē nogabalu datus (Meža valsts reģistrs)…")
def _mvr_teritorija(prefikss: str) -> bytes | None:
    return lejupieladet_teritoriju(prefikss)


def _mvr_nogabali(kadastrs: str):
    try:
        return nogabali_no_faila(_mvr_teritorija(kadastrs[:4]), kadastrs), None
    except MvrKluda as e:
        return None, str(e)


def _zv_no_mvr(kadastrs: str) -> dict | None:
    """Rezerves variants, ja VZD serviss nav sasniedzams: zemes vienības meža daļa no MVR."""
    df, _ = _mvr_nogabali(kadastrs)
    if df is None or df.empty:
        return None
    g = shapely.union_all([shapely.from_wkb(b) for b in df["geom"]])
    geom = mapping(g)
    return {"kadastrs": kadastrs, "platiba_ha": None, "platiba_graf_ha": mervienibas(geom)["platiba_ha"],
            "geometry": geom, "saite": f"https://www.kadastrs.lv/parcels/search?cad_num={kadastrs}",
            "tikai_mezs": True}


def _meklet_kadastru(kodi: list[str] | None = None, auto: bool = True) -> None:
    """Atrod zemes vienības VZD servisā, parāda kartē un ieslēdz nogabalu slāni."""
    kodi = kodi if kodi is not None else apzimejumi(ss.get("karte_kad_ievade", ""))
    if not kodi:
        ss.karte_zv_zina = ("error", "Ievadi 11 ciparu kadastra apzīmējumu, piem., 80640010066.")
        return
    vzd_kluda = None
    try:
        atrasti = atrast(kodi, timeout=8)
    except KadastrsKluda as e:
        atrasti, vzd_kluda = [], e
    # Ko VZD neatrada (vai serviss nav pieejams) — meklē Meža valsts reģistrā
    for k in [k for k in kodi if k not in {z["kadastrs"] for z in atrasti}]:
        z = _zv_no_mvr(k)
        if z:
            atrasti.append(z)
    if vzd_kluda and not atrasti:
        ss.karte_zv_zina = ("error", f"Zemes vienība nav atrasta: VZD kadastra serviss nav pieejams, "
                                     f"un Meža valsts reģistrā šim apzīmējumam nav nogabalu.")
        return
    esosie = {z["kadastrs"] for z in ss.karte_zv}
    ss.karte_zv = ss.karte_zv + [z for z in atrasti if z["kadastrs"] not in esosie]
    neatrasti = [k for k in kodi if k not in {z["kadastrs"] for z in atrasti}]
    ss.karte_zv_zina = (("warning", "Nav atrasta zemes vienība: " + ", ".join(neatrasti)
                         + ". Ja tas ir īpašuma numurs, kadastrs.lv apskaties tā zemes vienību apzīmējumus.")
                        if neatrasti else
                        ("info", "VZD kadastra serviss šobrīd nav sasniedzams — rādīta zemes vienības meža "
                                 "daļa pēc Meža valsts reģistra nogabaliem (bez precīzas kadastra robežas).")
                        if any(z.get("tikai_mezs") for z in atrasti) else None)
    if atrasti and auto and ss.get("karte_auto", True):
        ss.karte_auto_zv = ss.karte_auto_zv + [z["kadastrs"] for z in atrasti]
    if atrasti:
        ss.karte_ieslegt_nogabalus = True      # slāni ieslēdz nākamajā pārlādē (pirms logrīka)
        ss.karte_fokuss = [z["kadastrs"] for z in atrasti]
        _mainits(pietuvinat=True)


def _nonemt_zv(kadastrs: str) -> None:
    ss.karte_zv = [z for z in ss.karte_zv if z["kadastrs"] != kadastrs]
    _mainits()


def _zv_ka_objekts(kadastrs: str) -> None:
    z = next(z for z in ss.karte_zv if z["kadastrs"] == kadastrs)
    g = z["geometry"]
    poligoni = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
    for i, c in enumerate(poligoni):
        nos = f"ZV {kadastrs}" + (f" ({i + 1})" if len(poligoni) > 1 else "")
        geom = {"type": "Polygon", "coordinates": [[[round(x, 6), round(y, 6)] for x, y, *_ in r] for r in c]}
        ss.karte_objekti = ss.karte_objekti + [jauns_objekts(geom, nos, statuss=CIRSMAS_STATUSS)]
    ss.karte_fokuss = [kadastrs]
    _mainits(pietuvinat=True)


# Atvērts no "Saglabātie" — atrod zemes vienību (poligoni jau ielādēti, auto iezīmēšana nav vajadzīga)
if ss.get("karte_atvert_kadastru"):
    _meklet_kadastru([ss.pop("karte_atvert_kadastru")], auto=False)
if ss.get("karte_atvert_kadastri"):
    _meklet_kadastru(list(ss.pop("karte_atvert_kadastri")), auto=False)
    if ss.get("karte_atvert_skats"):             # saglabātais kartes skats (nevis pietuvināt zemes vienībām)
        ss.karte_skats = ss.karte_skats_html = ss.pop("karte_atvert_skats")
        ss.karte_pietuvinat = ss.karte_pietuvinat_html = False
        ss.karte_fokuss = ss.karte_fokuss_html = None

# --- Sānjosla: kadastrs -----------------------------------------------------
st.sidebar.header("Meklēt pēc kadastra")
st.sidebar.text_input("Zemes vienības kadastra apzīmējums", key="karte_kad_ievade",
                      placeholder="piem., 80640010066",
                      help="11 cipari (atstarpes nav svarīgas). Vairākus atdali ar komatu. "
                           "Dati: VZD Kadastrālie zemes gabali (INSPIRE), atjauno reizi nedēļā.")
st.sidebar.toggle("Uzreiz iezīmēt cērtamos nogabalus", key="karte_auto",
                  help="Atrodot zemes vienību, kailcirtei un kopšanai atbilstošajiem nogabaliem automātiski "
                       "tiek uzzīmēti poligoni. Kailcirti, kas pārsniedz max platību pēc meža tipa, sadala "
                       "ar atdalošo joslu. Poligonus var labot (✎) vai dzēst.")
st.sidebar.button(":material/search: Atrast kartē", on_click=_meklet_kadastru, use_container_width=True, type="primary")
if ss.karte_zv_zina:
    getattr(st.sidebar, ss.karte_zv_zina[0])(ss.karte_zv_zina[1])
for z in ss.karte_zv:
    with st.sidebar.container(border=True):
        if z.get("tikai_mezs"):
            st.markdown(f":material/location_on: **[{z['kadastrs']}]({z['saite']})** · mežs {z['platiba_graf_ha']:.2f} ha",
                        help="Robeža = Meža valsts reģistra nogabalu apvienojums (VZD serviss nebija "
                             "pieejams). Saite atver kadastrs.lv.")
        else:
            st.markdown(f":material/location_on: **[{z['kadastrs']}]({z['saite']})** · {z['platiba_ha'] or 0:.2f} ha",
                        help=f"Kadastrā reģistrētā platība {z['platiba_ha'] or 0:.2f} ha; pēc robežām "
                             f"(LKS-92) {z['platiba_graf_ha']:.2f} ha. Saite atver kadastrs.lv.")
        b, c = st.columns(2)
        b.button(":material/calculate: Aprēķins", key=f"zv_obj_{z['kadastrs']}", on_click=_zv_ka_objekts,
                 args=(z["kadastrs"],), use_container_width=True,
                 help="Pārņem zemes vienības robežu kā cirsmu un aprēķina tās vērtību. Robežu var "
                      "labot: kartē spied ✎, velc virsotnes — platība, malu garumi un aprēķins atjaunojas.")
        c.button("Noņemt", key=f"zv_del_{z['kadastrs']}", on_click=_nonemt_zv, args=(z["kadastrs"],),
                 use_container_width=True)

# --- Sānjosla: slāņi --------------------------------------------------------
st.sidebar.divider()
st.sidebar.header("Kartes slāņi")
st.sidebar.toggle(VMD_NOGABALI.nosaukums, key="karte_vmd", help=VMD_NOGABALI.apraksts)
st.sidebar.toggle(VEGETACIJA.nosaukums, key="karte_veg", help=VEGETACIJA.apraksts)
caurspidigums = st.sidebar.slider("Slāņu necaurspīdīgums", 0.1, 1.0, 0.6, 0.05, key="karte_opacity",
                                  disabled=not (ss.karte_vmd or ss.karte_veg))
uzraksti = st.sidebar.toggle("Laukumu nosaukumi un platības", value=True, key="karte_uzraksti")
parklajumi = [s_ for s_, ieslegts in ((VMD_NOGABALI, ss.karte_vmd), (VEGETACIJA, ss.karte_veg)) if ieslegts]
st.sidebar.caption("Pamatkarte — ortofoto (LĢIA, jaunākais cikls).")

st.sidebar.divider()
st.sidebar.subheader("Iet uz vietu")
vieta = st.sidebar.text_input(
    "Koordinātas", placeholder="57.1022, 24.5017  vai  LKS-92: 512345 312345",
    help="WGS84 platums, garums (kā Google Maps) vai LKS-92 koordinātas metros.")
if st.sidebar.button("Rādīt kartē", use_container_width=True, disabled=not vieta):
    skaitli = [float(x.replace(",", ".")) for x in re.findall(r"-?\d+(?:[.,]\d+)?", vieta)]
    if len(skaitli) >= 2:
        a, b = skaitli[:2]
        if abs(a) <= 90 and abs(b) <= 180:
            lat, lon = (a, b) if a > b else (b, a)
        else:
            e, n = (a, b) if (a > 440_000 or b < 300_000) else (b, a)
            lat, lon = lks_uz_wgs(e, n)
        ss.karte_skats = ss.karte_skats_html = {"center": [lat, lon], "zoom": 16}
        ss.karte_markieris = [lat, lon]
        ss.karte_pietuvinat = ss.karte_pietuvinat_html = False
        _mainits()
    else:
        st.sidebar.error("Ievadi divas koordinātas.")

# --- Virsraksts ---------------------------------------------------------------
st.title(":material/map: Karte · cirsmu priekšvērtējums")
st.caption(
    "Atrodi zemes vienību pēc kadastra (sānjosla), iezīmē cirsmas kartē — zem kartes redzami tikai "
    "iezīmētie nogabali ar labojamiem datiem, gala aprēķins un Excel akts."
)

# --- Imports ------------------------------------------------------------------


@st.cache_data(show_spinner="Nolasa PDF…")
def _nolasit_pdf(pdf_baiti: bytes):
    cels = os.path.join(tempfile.gettempdir(), f"inv_{hashlib.sha1(pdf_baiti).hexdigest()}.pdf")
    if not os.path.exists(cels):
        with open(cels, "wb") as f:
            f.write(pdf_baiti)
    return parse_inventory_pdf(cels)


def _importet(faili) -> None:
    """KML / GeoJSON / SHP (zip vai .shp+.dbf+.shx+.prj kopā) -> kartes objekti."""
    jauni_faili = []
    for f in faili or []:
        h = hashlib.sha1(f.getvalue()).hexdigest()
        if h not in ss.karte_importeti:
            jauni_faili.append((f.name, f.getvalue(), h))
    if not jauni_faili:
        return
    shp_grupas, citi = grupet_shp_failus([(n, b) for n, b, _ in jauni_faili])
    pievienoti, kludas = [], []
    for nos, b in citi:
        try:
            pievienoti += nolasit_failu(b, nos)
        except Exception as e:  # noqa: BLE001
            kludas.append(f"{nos}: {e}")
    for stem, dalas in shp_grupas.items():
        try:
            pievienoti += nolasit_shp(dalas, stem)
        except Exception as e:  # noqa: BLE001
            kludas.append(f"{stem}.shp: {e}")
    ss.karte_importeti |= {h for _, _, h in jauni_faili}
    ss.karte_imports_zina = kludas
    if pievienoti:
        ss.karte_objekti = ss.karte_objekti + pievienoti
        st.toast(f"Importēti {len(pievienoti)} objekti", icon=":material/upload:")
        _mainits(pietuvinat=True)
    st.rerun()


with st.expander(":material/upload: Importēt figūras (KML, GeoJSON, SHP) vai inventarizācijas PDF",
                 expanded=not ss.karte_objekti and not ss.karte_zv):
    i1, i2 = st.columns(2)
    _importet(i1.file_uploader(
        "Figūras", type=["kml", "geojson", "json", "zip", "shp", "shx", "dbf", "prj", "cpg"],
        accept_multiple_files=True, key=f"karte_imports_{ss.karte_versija}",
        help="KML (Google Earth, LVM GEO), GeoJSON vai Shapefile: ZIP arhīvs vai .shp, .dbf, .shx "
             "un .prj faili kopā. Koordinātas — LKS-92 vai WGS84 (pēc .prj)."))
    for k in ss.get("karte_imports_zina") or []:
        i1.error(k)
    jauns_pdf = i2.file_uploader("Inventarizācijas PDF (VMD vai gabali.lv)", type="pdf", key="karte_pdf",
                                 help="Precīzāki nogabalu dati nekā Meža valsts reģistrā. Robežas paliek "
                                      "no reģistra; aprēķinā — PDF dati.")
    if jauns_pdf and (not ss.get("inv_pdf") or ss.inv_pdf["baiti"] != jauns_pdf.getvalue()):
        ss.inv_pdf = {"baiti": jauns_pdf.getvalue(), "nosaukums": jauns_pdf.name}
        pdf_inv = _nolasit_pdf(ss.inv_pdf["baiti"])
        if pdf_inv.zemes_vieniba and pdf_inv.zemes_vieniba not in [z["kadastrs"] for z in ss.karte_zv]:
            _meklet_kadastru([pdf_inv.zemes_vieniba])
        st.rerun()
    if ss.get("inv_pdf"):
        p1, p2 = i2.columns([4, 1], vertical_alignment="center")
        p1.caption(f":material/description: **{ss.inv_pdf['nosaukums']}**")
        if p2.button("Noņemt", key="karte_pdf_nonemt", use_container_width=True):
            ss.pop("inv_pdf", None)
            st.rerun()

# KML krāsas -> statuss (tikai importētajiem objektiem ar krāsu; pēc piešķiršanas bloks pazūd)
_krasas: dict[str, int] = {}
for _o in ss.karte_objekti:
    if _o.get("krasa"):
        _krasas[_o["krasa"]] = _krasas.get(_o["krasa"], 0) + 1
if _krasas:
    with st.container(border=True):
        st.markdown(f":material/palette: **Importēto krāsu nozīme** — piešķir statusu visiem viena "
                    f"krāsā importētajiem laukumiem ({len(_krasas)} krāsas)")
        for kr, sk in _krasas.items():
            a_, b_, c_ = st.columns([0.4, 3, 1], vertical_alignment="bottom")
            a_.markdown(f"<div style='background:{kr};height:34px;border-radius:4px'></div>",
                        unsafe_allow_html=True)
            izv_ = b_.selectbox(f"{sk} obj.", LAUKUMA_STATUSI, key=f"krasa_{kr}")
            if c_.button("Piemērot", key=f"krasa_btn_{kr}", use_container_width=True):
                for _o in ss.karte_objekti:
                    if _o.get("krasa") == kr:
                        _o["statuss"], _o["krasa"] = izv_, None
                _mainits()
                st.rerun()

objekti: list[dict] = ss.karte_objekti

# --- Nogabalu dati: MVR (pēc kadastra) un/vai inventarizācijas PDF ---------------


inv_pdf, pdf_kluda = None, None
if ss.get("inv_pdf"):
    try:
        inv_pdf = _nolasit_pdf(ss.inv_pdf["baiti"])
    except Exception as e:  # noqa: BLE001
        pdf_kluda = str(e)

zv_kodi = [z["kadastrs"] for z in ss.karte_zv]
if inv_pdf and inv_pdf.zemes_vieniba in zv_kodi:
    ss.karte_aktiva_zv = inv_pdf.zemes_vieniba
if ss.get("karte_aktiva_zv") not in zv_kodi:
    ss.karte_aktiva_zv = zv_kodi[0] if zv_kodi else None
aktiva_zv = ss.karte_aktiva_zv

mvr_df, mvr_kluda = (_mvr_nogabali(aktiva_zv) if aktiva_zv else (None, None))
nog_robezas: dict[str, dict] = {}
inv = None
if inv_pdf is not None and (not aktiva_zv or inv_pdf.zemes_vieniba in (None, aktiva_zv)):
    inv = inv_pdf
elif mvr_df is not None and len(mvr_df):
    inv = uz_inventarizaciju(aktiva_zv, mvr_df)
if mvr_df is not None and len(mvr_df):
    nog_robezas = mvr_robezas(mvr_df)
    if inv is inv_pdf and inv is not None and all(n.kvartals is None for n in inv.nogabali):
        # PDF bez kvartāliem -> MVR apzīmējumus "1.kv. 12" pārveido uz "12"
        nog_robezas = {k.split(" ", 1)[-1]: g for k, g in nog_robezas.items()}
    if inv is not None:
        nog_robezas = {k: g for k, g in nog_robezas.items() if k in {n.apzimejums for n in inv.nogabali}}

# Automātiski iezīmē cērtamos nogabalus tikko atrastajai zemes vienībai
if aktiva_zv in ss.karte_auto_zv and inv is not None and nog_robezas:
    ss.karte_auto_zv = [k for k in ss.karte_auto_zv if k != aktiva_zv]
    jau = set(uzmeritas_visas(objekti, nog_robezas))
    jauni = automatiskas_cirsmas(inv, nog_robezas, nt, izlaist=jau)
    if jauni:
        ss.karte_objekti = objekti = objekti + jauni
        ss.karte_zv_zina = ("success", f"Iezīmēti {len(jauni)} poligoni cērtamajiem nogabaliem "
                                       f"({aktiva_zv}). Labo tos kartē ar ✎ vai dzēs tabulā Objekti.")
        st.toast(ss.karte_zv_zina[1], icon=":material/forest:")
        _mainits()

# --- Iezīmētās cirsmas: rindas (laukums × nogabals) un aprēķins ------------------
cirsmu_rindas = kartes_rindas(objekti, inv, nog_robezas)
aprekins = (aprekinat_kartes(cirsmu_rindas, ss.karte_rindu_lab, inv, nt, **aprekina_param)
            if cirsmu_rindas else None)
uzmerits: dict[str, float] = {}
apjoms_pec_apz: dict[str, float] = {}
if aprekins:
    for r, n in zip(cirsmu_rindas, aprekins.nogabali):
        if r.apz:
            uzmerits[r.apz] = round(uzmerits.get(r.apz, 0) + n.platiba_ha, 2)
            apjoms_pec_apz[r.apz] = apjoms_pec_apz.get(r.apz, 0) + aprekins.apjomi.get(r.atslega, 0)
sakotnejie = {n.apzimejums: novertet_nogabalu(n, nt=nt) for n in inv.nogabali} if inv else {}
blakus_bridinajumi = blakus_kailcirsu_bridinajumi(objekti, inv, nog_robezas, nt)

# --- Karte --------------------------------------------------------------------
def _ar_ikonam(js: str) -> str:
    """[[SVG:nosaukums:#krāsa]] JS veidnē -> iekļauta Material SVG ikona."""
    return re.sub(r"\[\[SVG:(\w+):(#\w+)\]\]", lambda m: _svg(m.group(1), m.group(2)), js)


_OBJEKTI_JS = Template(_ar_ikonam("""
{% macro script(this, kwargs) %}
(function() {
    var fc = {{ this.dati }};
    var fg = {{ this.fg_el.get_name() }};
    var karte = {{ this._parent.get_name() }};
    var STATUSI = {{ this.statusi }};
    var LAUKUMA_STATUSI = {{ this.laukuma_statusi }};
    var BK = window.BK = {karte: karte, fg: fg, izvelets: null, aiznemts: false, iezimesana: false};
    try { BK.iezimesana = window.sessionStorage.getItem("bk_iezimesana") === "1"; } catch (err) {}

    // ---- Paziņošana Python pusei (streamlit-folium nolasa visus fg objektus) ----------
    var taimeris = null;
    BK.pazinot = function(uzreiz) {
        clearTimeout(taimeris);
        taimeris = setTimeout(function() {
            karte.fire("draw:edited", {layers: L.layerGroup()});
        }, uzreiz ? 0 : 700);
    };

    // ---- Stils un izvēle -----------------------------------------------------------
    function krasa(l) { return (l.feature && l.feature.properties.krasa) || "#ff4b4b"; }
    function bazesStils(l) { return {color: krasa(l), weight: 3.5, fillColor: krasa(l),
                                    fillOpacity: 0.25, dashArray: null}; }
    function izvelesStils(l) { return {color: "#ffffff", weight: 5, fillColor: krasa(l),
                                       fillOpacity: 0.4, dashArray: "8 6"}; }
    BK.izveleties = function(l) {
        if (BK.izvelets && BK.izvelets !== l && BK.izvelets.setStyle) BK.izvelets.setStyle(bazesStils(BK.izvelets));
        BK.izvelets = l;
        if (l && l.setStyle) l.setStyle(izvelesStils(l));
        fg.eachLayer(function(x) { if (x.setStyle) {
            x.options.editing = L.extend({}, BK.izvelets === x ? izvelesStils(x) : bazesStils(x));
            x.options.original = L.extend({}, x.options.editing); } });
        if (BK.atjaunotRikus) BK.atjaunotRikus();
        redigesana();
    };

    // ---- Uzraksts (atjaunojas uzreiz pēc virsotnes pārvilkšanas) ---------------------
    function gredzeni(ll) {
        if (!ll.length) return [];
        if (ll[0] instanceof L.LatLng) return [ll];
        return ll.reduce(function(a, x) { return a.concat(gredzeni(x)); }, []);
    }
    function garumsTeksts(d) { return d < 1000 ? d.toFixed(d < 100 ? 1 : 0) + " m" : (d / 1000).toFixed(2) + " km"; }
    function atjaunotUzrakstu(l) {
        if (!(l instanceof L.Polygon) || !L.GeometryUtil || !l.getTooltip()) return;
        var r = gredzeni(l.getLatLngs()), ha = 0, p = 0;
        r.forEach(function(g, i) {
            var a = L.GeometryUtil.geodesicArea(g) / 10000;
            ha += i === 0 ? a : 0;
            for (var j = 0; j < g.length; j++) p += karte.distance(g[j], g[(j + 1) % g.length]);
        });
        var nos = (l.feature && l.feature.properties.nosaukums) || "Laukums";
        l.setTooltipContent(nos + " · " + ha.toFixed(2) + " ha");
    }

    // ---- Objekti ---------------------------------------------------------------------
    function piesaistit(layer) {
        layer.on("click", function(e) {
            if (BK.aiznemts) return;
            L.DomEvent.stopPropagation(e);
            BK.izveleties(layer);
        });
        layer.on("contextmenu", function(e) {
            L.DomEvent.stopPropagation(e);
            if (e.originalEvent) e.originalEvent.preventDefault();
            if (BK.aiznemts) return;
            BK.izveleties(layer);
            BK.izvelne(e.containerPoint, layer);
        });
        layer.on("edit", function() { atjaunotUzrakstu(layer); BK.pazinot(); });
    }
    L.geoJSON(fc, {
        style: function(f) { return {color: f.properties.krasa, weight: 3.5,
                                     fillColor: f.properties.krasa, fillOpacity: 0.25}; },
        pointToLayer: function(f, latlng) { return L.marker(latlng); },
        onEachFeature: function(f, layer) {
            layer.bindTooltip(f.properties.etikete,
                {permanent: {{ this.pastavigi }}, direction: "center", className: "karte-etikete"});
            fg.addLayer(layer);
            piesaistit(layer);
        }
    });
    // Jauna figūra (klikšķis uz nogabala / ZV vai zīmēšanas rīks) — ar savu id, stilu un uzrakstu,
    // lai Python pusei karte nebūtu jāpārzīmē (tad tā nemirgo)
    function jaunsId() { return "j" + Math.random().toString(36).slice(2, 12); }
    BK.pievienot = function(l, props) {
        l.feature = l.feature || {type: "Feature", properties: {}};
        var p = L.extend(l.feature.properties, props || {});
        if (!p.id) p.id = jaunsId();
        if (!p.statuss && l instanceof L.Polygon) p.statuss = "Kailcirte";
        p.krasa = STATUSI[p.statuss] || "#14b8a6";
        if (l.setStyle) l.setStyle(bazesStils(l));
        if (!fg.hasLayer(l)) fg.addLayer(l);
        if (!l.getTooltip()) {
            l.bindTooltip(p.nosaukums || (l instanceof L.Polygon ? "Laukums" : l instanceof L.Polyline ? "Līnija" : "Punkts"),
                          {permanent: {{ this.pastavigi }}, direction: "center", className: "karte-etikete"});
        }
        piesaistit(l);
        atjaunotUzrakstu(l);
        redigesana();
        BK.pazinot(true);
    };
    karte.on("draw:created", function(e) { setTimeout(function() { BK.pievienot(e.layer); }, 0); });

    // ---- Virsotņu vilkšana: tikai izvēlētajai figūrai (no 13. tuvinājuma) -----------------
    // Pārējās figūras paliek tīras — bez virsotnēm un malu garumiem.
    var REDIGET_NO = 13;
    function redigesana() {
        var var_ = karte.getZoom() >= REDIGET_NO && !BK.aiznemts;
        fg.eachLayer(function(l) {
            if (!l.editing) return;
            if (l.setStyle) {   // Leaflet.draw sagaida stilus, ko parasti iestata tā rīkjosla
                var st = BK.izvelets === l ? izvelesStils(l) : bazesStils(l);
                l.options.editing = L.extend({}, st);
                l.options.original = L.extend({}, st);
            }
            try { if (var_ && BK.izvelets === l) { l.editing.enable(); } else { l.editing.disable(); } }
            catch (err) { if (window.console) console.warn("rediģēšana", err); }
        });
        zimetGarumus();
    }
    karte.on("zoomend", redigesana);
    karte.on("draw:drawstart draw:deletestart measurestart", function() { BK.aiznemts = true; redigesana(); });
    karte.on("draw:drawstop draw:deletestop measurefinish", function() {
        setTimeout(function() { BK.aiznemts = false; redigesana(); }, 50); });
    karte.on("draw:deleted", function() { BK.pazinot(true); });
    karte.on("click", function() { if (!BK.aiznemts) BK.izveleties(null); BK.aizvertIzvelni(); });
    setTimeout(redigesana, 300);

    // Pastāvīgie uzraksti — tikai pietuvinot (≥ 15), lai attālinātā kartē nav pārblīvēts;
    // jāpārvieto arī, kad kartes izmērs mainās (iframe ielāde)
    function atjaunot() {
        var redzami = {{ this.pastavigi }} && karte.getZoom() >= 15;
        fg.eachLayer(function(l) {
            if (!(l.getTooltip && l.getTooltip())) return;
            l.closeTooltip();
            if (redzami) l.openTooltip();
        });
    }
    karte.on("resize zoomend", atjaunot);
    setTimeout(atjaunot, 400);

    // ---- Malu garumi izvēlētajai figūrai (kā LVM GEO) --------------------------------
    var garumi = L.layerGroup().addTo(karte);
    function zimetGarumus() {
        garumi.clearLayers();
        if (karte.getZoom() < 14) return;
        var rediget = karte.getZoom() >= REDIGET_NO && !BK.aiznemts;
        fg.eachLayer(function(l) {
            if (!(l instanceof L.Polyline) || l !== BK.izvelets) return;
            var slegts = l instanceof L.Polygon;
            gredzeni(l.getLatLngs()).forEach(function(r) {
                var n = r.length;
                for (var i = 0; i < n; i++) {
                    if (!rediget) {   // rediģējot virsotnes zīmē pats rīks
                        L.circleMarker(r[i], {radius: 5, color: "#fff", weight: 2, fillColor: "#ff4b4b",
                                              fillOpacity: 1, interactive: false}).addTo(garumi);
                    }
                    if (!slegts && i === n - 1) break;
                    var a = r[i], b = r[(i + 1) % n], d = karte.distance(a, b);
                    if (d < 3) continue;
                    var px = karte.latLngToLayerPoint(a).distanceTo(karte.latLngToLayerPoint(b));
                    if (px < 45) continue;   // pārāk īsa mala šajā mērogā
                    L.marker(L.latLng((a.lat + b.lat) / 2, (a.lng + b.lng) / 2), {interactive: false,
                        icon: L.divIcon({className: "seg-garums", html: "<span>" + garumsTeksts(d) + "</span>",
                                         iconSize: null})}).addTo(garumi);
                }
            });
        });
    }
    karte.on("draw:created draw:edited draw:deleted draw:editvertex draw:editmove " +
             "draw:editresize draw:editstop draw:deletestop", function() { setTimeout(zimetGarumus, 0); });
    fg.on("edit", function() { setTimeout(zimetGarumus, 0); });
    setTimeout(zimetGarumus, 450);

    // ---- Darbības ar figūru (kopīgas labā taustiņa izvēlnei un rīkjoslai) ------------
    BK.dzest = function(l) {
        if (!l) return;
        if (l.editing) { try { l.editing.disable(); } catch (err) {} }
        fg.removeLayer(l);
        BK.izvelets = null; BK.aizvertIzvelni(); BK.atjaunotRikus(); zimetGarumus();
        BK.pazinot(true);
    };
    BK.statuss = function(l, s) {
        if (!l || !l.feature) return;
        l.feature.properties.statuss = s;
        l.feature.properties.krasa = STATUSI[s] || "#14b8a6";
        if (l.setStyle) l.setStyle(BK.izvelets === l ? izvelesStils(l) : bazesStils(l));
        BK.aizvertIzvelni();
        BK.pazinot(true);
    };
    BK.sadalit = function(l) {
        if (!l || !l.feature || !(l instanceof L.Polygon)) return;
        l.feature.properties.darbiba = "sadalit";
        BK.aizvertIzvelni();
        BK.pazinot(true);
    };
    BK.pietuvinat = function(l) {
        if (!l) return;
        if (l.getBounds) { karte.fitBounds(l.getBounds(), {padding: [40, 40], maxZoom: 18}); }
        else if (l.getLatLng) { karte.setView(l.getLatLng(), 18); }
        BK.aizvertIzvelni();
    };

    // ---- Labā taustiņa izvēlne -------------------------------------------------------
    var izv = L.DomUtil.create("div", "bk-izvelne", karte.getContainer());
    izv.style.display = "none";
    L.DomEvent.disableClickPropagation(izv);
    L.DomEvent.disableScrollPropagation(izv);
    L.DomEvent.on(izv, "contextmenu", L.DomEvent.preventDefault);
    BK.aizvertIzvelni = function() { izv.style.display = "none"; };
    function punkts(teksts, fn, papild) {
        var a = L.DomUtil.create("div", "bk-punkts" + (papild ? " " + papild : ""), izv);
        a.innerHTML = teksts;
        L.DomEvent.on(a, "click", function(ev) { L.DomEvent.stop(ev); fn(); });
        return a;
    }
    BK.izvelne = function(pt, l, papildPunkti) {
        izv.innerHTML = "";
        if (l) {
            var p = l.feature ? l.feature.properties : {};
            L.DomUtil.create("div", "bk-virsraksts", izv).innerHTML = p.nosaukums || "Objekts";
            if (l instanceof L.Polygon) {
                L.DomUtil.create("div", "bk-grupa", izv).innerHTML = "Cirtes veids / statuss";
                LAUKUMA_STATUSI.forEach(function(s) {
                    punkts("<i style='background:" + STATUSI[s] + "'></i>" + s + (p.statuss === s ? " ✓" : ""),
                           function() { BK.statuss(l, s); }, p.statuss === s ? "bk-aktivs" : "");
                });
                L.DomUtil.create("div", "bk-atdalitajs", izv);
                punkts("[[SVG:content_cut:#7C3AED]] Sadalīt ar atdalošo joslu", function() { BK.sadalit(l); });
            }
            punkts("[[SVG:zoom_in:#2563EB]] Pietuvināt", function() { BK.pietuvinat(l); });
            L.DomUtil.create("div", "bk-atdalitajs", izv);
            punkts("[[SVG:delete:#DC2626]] Dzēst figūru", function() { BK.dzest(l); }, "bk-bistams");
        }
        (papildPunkti || []).forEach(function(x) { punkts(x[0], x[1]); });
        izv.style.display = "block";
        var c = karte.getSize();
        izv.style.left = Math.min(pt.x, c.x - izv.offsetWidth - 6) + "px";
        izv.style.top = Math.min(pt.y, c.y - izv.offsetHeight - 6) + "px";
    };
    document.addEventListener("keydown", function(ev) {
        if (ev.key === "Escape") { BK.aizvertIzvelni(); BK.izveleties(null); }
        if ((ev.key === "Delete" || ev.key === "Backspace") && BK.izvelets && !BK.aiznemts
            && !/input|textarea/i.test((ev.target || {}).tagName || "")) { BK.dzest(BK.izvelets); }
    });

    // ---- Rīkjosla kreisajā pusē: tās pašas darbības izvēlētajai figūrai ---------------
    var Riki = L.Control.extend({
        options: {position: "topleft"},
        onAdd: function() {
            var c = L.DomUtil.create("div", "leaflet-bar bk-riki");
            L.DomEvent.disableClickPropagation(c);
            function poga(ikona, nos, fn) {
                var a = L.DomUtil.create("a", "", c);
                a.href = "#"; a.innerHTML = ikona; a.title = nos;
                L.DomEvent.on(a, "click", function(ev) {
                    L.DomEvent.stop(ev);
                    if (!BK.izvelets) { BK.padoms(a); return; }
                    fn(BK.izvelets, a);
                });
                return a;
            }
            // Iezīmēšanas režīms: klikšķis uz nogabala iezīmē visu nogabalu (citādi — parāda VMD datus)
            var rezims = L.DomUtil.create("a", "bk-rezims", c);
            rezims.href = "#";
            rezims.innerHTML = "[[SVG:add_box:#16A34A]]";
            function atjaunotRezimu() {
                rezims.classList.toggle("bk-aktivs-rikss", BK.iezimesana);
                rezims.title = BK.iezimesana
                    ? "Iezīmēšana IESLĒGTA: klikšķis uz nogabala iezīmē visu nogabalu. Klikšķini, lai izslēgtu."
                    : "Iezīmēt nogabalus ar klikšķi (izslēgts: klikšķis uz nogabala parāda VMD datus)";
                karte.getContainer().classList.toggle("bk-iezimesana", BK.iezimesana);
            }
            L.DomEvent.on(rezims, "click", function(ev) {
                L.DomEvent.stop(ev);
                BK.iezimesana = !BK.iezimesana;
                try { window.sessionStorage.setItem("bk_iezimesana", BK.iezimesana ? "1" : "0"); } catch (err) {}
                atjaunotRezimu();
                karte.closePopup();
            });
            atjaunotRezimu();
            this.pogas = [
                poga("[[SVG:sell:#D97706]]", "Mainīt cirtes veidu (statusu)", function(l, a) {
                    var r = a.getBoundingClientRect(), k = karte.getContainer().getBoundingClientRect();
                    BK.izvelne(L.point(r.right - k.left + 6, r.top - k.top), l);
                }),
                poga("[[SVG:content_cut:#7C3AED]]", "Sadalīt kailcirti ar atdalošo joslu", function(l) { BK.sadalit(l); }),
                poga("[[SVG:zoom_in:#2563EB]]", "Pietuvināt izvēlētajai figūrai", function(l) { BK.pietuvinat(l); }),
                poga("[[SVG:delete:#DC2626]]", "Dzēst izvēlēto figūru (arī Delete taustiņš)", function(l) { BK.dzest(l); }),
            ];
            BK.atjaunotRikus = function() {
                this.pogas.forEach(function(a) { a.classList.toggle("bk-izslegts", !BK.izvelets); });
            }.bind(this);
            BK.atjaunotRikus();
            return c;
        }
    });
    new Riki().addTo(karte);

    // ---- Leģenda ---------------------------------------------------------------------
    var Legenda = L.Control.extend({
        options: {position: "bottomright"},
        onAdd: function() {
            var c = L.DomUtil.create("div", "bk-legenda");
            L.DomEvent.disableClickPropagation(c);
            var r = [["Kailcirte", STATUSI["Kailcirte"]], ["Kopšanas / izlases", STATUSI["Kopšanas cirte"]],
                     ["Apaugums", STATUSI["Apaugums"]]];
            c.innerHTML = r.map(function(x) { return "<div><i style='background:" + x[1] + "'></i>" + x[0] + "</div>"; }).join("")
                + "<div><i class='bk-svitra' style='border-color:#4ade80'></i>atbilst kailcirtei</div>"
                + "<div><i class='bk-svitra' style='border-color:#93c5fd'></i>atbilst kopšanai</div>";
            return c;
        }
    });
    new Legenda().addTo(karte);
    var padomsEl = L.DomUtil.create("div", "bk-padoms", karte.getContainer());
    padomsEl.style.display = "none";
    BK.padoms = function(a) {
        var r = a.getBoundingClientRect(), k = karte.getContainer().getBoundingClientRect();
        padomsEl.innerHTML = "Vispirms izvēlies figūru: klikšķini uz tās (vai labais taustiņš)";
        padomsEl.style.left = (r.right - k.left + 8) + "px";
        padomsEl.style.top = (r.top - k.top + 4) + "px";
        padomsEl.style.display = "block";
        setTimeout(function() { padomsEl.style.display = "none"; }, 2200);
    };
})();
{% endmacro %}
"""))

_NOGABALI_JS = Template(_ar_ikonam("""
{% macro script(this, kwargs) %}
(function() {
    var karte = {{ this._parent.get_name() }};
    function bk() { return window.BK || {}; }
    // Iezīmēt visu nogabalu kā rediģējamu figūru (cirtes veids — pēc sistēmas lēmuma)
    function izveidot(f) {
        var B = bk();
        if (!B.fg || B.aiznemts) return;
        var p = f.properties;
        B.pievienot(L.geoJSON(f.geometry).getLayers()[0],
                    {nosaukums: p.nosaukums_kartei, statuss: p.statuss_kartei});
    }
    // VMD dati + poga "Iezīmēt nogabalu"
    function dati(f, latlng) {
        var el = L.DomUtil.create("div", "nog-popup-saturs");
        el.innerHTML = f.properties.popup;
        var poga = L.DomUtil.create("a", "nog-poga", el);
        poga.href = "#";
        poga.innerHTML = "[[SVG:add_box:#ffffff]] Iezīmēt nogabalu";
        L.DomEvent.on(poga, "click", function(ev) { L.DomEvent.stop(ev); karte.closePopup(); izveidot(f); });
        L.popup({maxWidth: 360}).setLatLng(latlng).setContent(el).openOn(karte);
    }
    var slanis = L.geoJSON({{ this.dati }}, {
        style: function(f) { return f.properties.stils; },
        onEachFeature: function(f, layer) {
            layer.bindTooltip(f.properties.uzraksts, {permanent: true, direction: "center",
                                                     className: "nog-etikete"});
            layer.on("mouseover", function() {
                if (bk().aiznemts) return;
                layer.setStyle({weight: 3.5, color: "#ffffff", opacity: 1});
                var el = layer.getElement && layer.getElement();
                if (el) el.classList.add("nog-spid");
            });
            layer.on("mouseout", function() {
                slanis.resetStyle(layer);
                var el = layer.getElement && layer.getElement();
                if (el) el.classList.remove("nog-spid");
            });
            layer.on("click", function(e) {
                if (bk().aiznemts) return;
                L.DomEvent.stopPropagation(e);
                if (bk().iezimesana) { izveidot(f); } else { dati(f, e.latlng); }
            });
            layer.on("contextmenu", function(e) {
                L.DomEvent.stopPropagation(e);
                if (e.originalEvent) e.originalEvent.preventDefault();
                var B = bk();
                if (!B.izvelne || B.aiznemts) return;
                B.izveleties(null);
                B.izvelne(e.containerPoint, null, [
                    ["[[SVG:add_box:#16A34A]] Iezīmēt nogabalu kā figūru", function() { B.aizvertIzvelni(); izveidot(f); }],
                    ["[[SVG:info:#2563EB]] Nogabala dati (VMD)", function() {
                        B.aizvertIzvelni();
                        dati(f, e.latlng);
                    }],
                ]);
            });
        }
    }).addTo(karte);
    slanis.bringToBack();
    function redzamiba() {
        var z = karte.getZoom();
        slanis.eachLayer(function(l) { var t = l.getTooltip(); if (!t) return;
            if (z >= 15) { l.openTooltip(); } else { l.closeTooltip(); } });
    }
    karte.on("zoomend resize", redzamiba);
    setTimeout(redzamiba, 400);
})();
{% endmacro %}
"""))

# Attālinot — apkārtējās valstis (Ziemeļeiropa) melnām līnijām, nevis tukšs balts fons.
# Dati: static/eiropas_robezas.json (Natural Earth), ielādē vienreiz ar fetch, nevis kartes HTML.
_EIROPA_JS = Template("""
{% macro script(this, kwargs) %}
(function() {
    var karte = {{ this._parent.get_name() }};
    var pane = karte.createPane("valstis");
    pane.style.zIndex = 250;            // virs ortofoto, zem nogabaliem un figūrām
    pane.style.pointerEvents = "none";
    // Streamlit Cloud lietotne darbojas zem /~/+/ — ceļu ņem no kartes (komponentes) adreses.
    // Rezerve: publiskā repozitorija fails GitHub (CORS atļauts).
    var bazes = location.pathname.split("/component/")[0].replace(/\\/$/, "");
    var avoti = [bazes + "/app/static/eiropas_robezas.json", "/app/static/eiropas_robezas.json",
                 "https://raw.githubusercontent.com/duukqq-cmyk/baltu-automatizacija/main/static/eiropas_robezas.json"];
    function ielade(i) {
        if (i >= avoti.length) return Promise.reject("nav pieejams");
        return fetch(avoti[i]).then(function(r) {
            if (!r.ok) throw r.status;
            return r.json();
        }).then(function(fc) {
            if (!fc || !fc.features) throw "nav GeoJSON";
            return fc;
        }).catch(function() { return ielade(i + 1); });
    }
    ielade(0).then(function(fc) {
        var linijas = L.geoJSON(fc, {pane: "valstis", interactive: false, style: function(f) {
            return {color: "#111", weight: f.properties.lv ? 1.8 : 1.1, opacity: .85, fill: false}; }});
        var nosaukumi = L.layerGroup();
        fc.features.forEach(function(f) {
            L.marker(f.properties.etikete, {pane: "valstis", interactive: false, icon: L.divIcon({
                className: "valsts-etikete", iconSize: null,
                html: "<span>" + f.properties.nosaukums + "</span>"})}).addTo(nosaukumi);
        });
        function redzamiba() {
            var z = karte.getZoom();
            if (z <= 10) { linijas.addTo(karte); } else { linijas.remove(); }   // tuvumā traucētu
            if (z <= 7) { nosaukumi.addTo(karte); } else { nosaukumi.remove(); }
        }
        karte.on("zoomend", redzamiba);
        redzamiba();
    }).catch(function() {});
})();
{% endmacro %}
""")

_ZV_JS = Template("""
{% macro script(this, kwargs) %}
(function() {
    var karte = {{ this._parent.get_name() }};
    var STILS = {color: "#facc15", weight: 3.5, dashArray: "8 5", fill: false, opacity: 1};
    L.geoJSON({{ this.dati }}, {
        style: function() { return STILS; },
        onEachFeature: function(f, layer) {
            layer.bindTooltip(f.properties.tooltip, {sticky: true});
            layer.on("mouseover", function() {
                if ((window.BK || {}).aiznemts) return;
                layer.setStyle({weight: 6, dashArray: null});
                var el = layer.getElement && layer.getElement(); if (el) el.classList.add("nog-spid");
            });
            layer.on("mouseout", function() {
                layer.setStyle(STILS);
                var el = layer.getElement && layer.getElement(); if (el) el.classList.remove("nog-spid");
            });
            layer.on("click", function(e) {
                var B = window.BK || {};
                if (!B.fg || B.aiznemts) return;
                L.DomEvent.stopPropagation(e);
                B.pievienot(L.geoJSON(f.geometry).getLayers()[0],
                            {nosaukums: "ZV " + f.properties.kadastrs, statuss: "Kailcirte"});
            });
        }
    }).addTo(karte);
})();
{% endmacro %}
""")

_LATVISKI_JS = Template("""
{% macro script(this, kwargs) %}
if (window.L && L.drawLocal) {
  var d = L.drawLocal.draw, e = L.drawLocal.edit;
  d.toolbar.buttons.polygon = "Zīmēt laukumu (cirsmu)";
  d.toolbar.buttons.polyline = "Zīmēt līniju (mērīt garumu)";
  d.toolbar.buttons.rectangle = "Zīmēt taisnstūri";
  d.toolbar.buttons.marker = "Atzīmēt punktu";
  d.toolbar.actions.text = "Atcelt"; d.toolbar.finish.text = "Pabeigt";
  d.toolbar.undo.text = "Dzēst pēdējo punktu";
  d.handlers.polygon.tooltip.start = "Klikšķini, lai sāktu zīmēt laukumu";
  d.handlers.polygon.tooltip.cont = "Klikšķini, lai turpinātu";
  d.handlers.polygon.tooltip.end = "Klikšķini uz pirmā punkta, lai noslēgtu";
  d.handlers.polyline.tooltip.start = "Klikšķini, lai sāktu līniju";
  d.handlers.polyline.tooltip.cont = "Klikšķini, lai turpinātu";
  d.handlers.polyline.tooltip.end = "Klikšķini uz pēdējā punkta, lai pabeigtu, vai uz pirmā — lai noslēgtu laukumu";
  d.handlers.polyline.error = "<strong>Kļūda:</strong> malas nedrīkst krustoties!";
  d.handlers.rectangle.tooltip.start = "Klikšķini un velc taisnstūri";
  d.handlers.marker.tooltip.start = "Klikšķini kartē, lai atzīmētu punktu";
  d.handlers.simpleshape.tooltip.end = "Atlaid peli, lai pabeigtu";
  e.toolbar.buttons.edit = "Labot objektu robežas";
  e.toolbar.buttons.editDisabled = "Nav ko labot";
  e.toolbar.buttons.remove = "Dzēst objektus";
  e.toolbar.buttons.removeDisabled = "Nav ko dzēst";
  e.toolbar.actions.save.text = "Saglabāt"; e.toolbar.actions.cancel.text = "Atcelt";
  e.toolbar.actions.clearAll.text = "Dzēst visus";
  e.handlers.edit.tooltip.text = "Velc virsotnes, lai labotu robežu";
  e.handlers.edit.tooltip.subtext = "Spied Atcelt, lai atsauktu izmaiņas";
  e.handlers.remove.tooltip.text = "Klikšķini uz objekta, lai to dzēstu";

  // Līnijas rīks: klikšķis atpakaļ uz pirmā punkta noslēdz figūru -> laukums (kā LVM GEO)
  if (!L.Draw.Polyline.prototype._aizversanaIelikta) {
    L.Draw.Polyline.prototype._aizversanaIelikta = true;
    var pievienot = L.Draw.Polyline.prototype.addVertex;
    L.Draw.Polyline.prototype.addVertex = function(latlng) {
      if (this.type === "polyline" && this._markers && this._markers.length >= 3) {
        var a = this._map.latLngToLayerPoint(this._markers[0].getLatLng());
        var b = this._map.latLngToLayerPoint(latlng);
        if (a.distanceTo(b) < 14) { this._aizvert = true; this.completeShape(); return; }
      }
      return pievienot.call(this, latlng);
    };
    // Klikšķis tieši uz pirmā punkta (marķieris pārtver klikšķi, addVertex netiek izsaukts)
    var finisaApstr = L.Draw.Polyline.prototype._updateFinishHandler;
    L.Draw.Polyline.prototype._updateFinishHandler = function() {
      finisaApstr.call(this);
      if (this.type === "polyline" && this._markers && this._markers.length >= 3) {
        if (!this._aizvertKlik) {
          this._aizvertKlik = function() { this._aizvert = true; this.completeShape(); };
        }
        this._markers[0].off("click", this._aizvertKlik, this).on("click", this._aizvertKlik, this);
      }
    };
    var izveidot = L.Draw.Polyline.prototype._fireCreatedEvent;
    L.Draw.Polyline.prototype._fireCreatedEvent = function() {
      if (this.type === "polyline" && this._aizvert) {
        this._aizvert = false;
        var laukums = new L.Polygon(this._poly.getLatLngs(), L.extend({}, this.options.shapeOptions, {fill: true}));
        L.Draw.Feature.prototype._fireCreatedEvent.call(this, laukums);
        return;
      }
      return izveidot.call(this);
    };
  }
}
{% endmacro %}
""")

_STILS = """
<style>
.msvg {display: inline-block; vertical-align: middle; flex: none;}
.karte-etikete {background: rgba(255,255,255,.85); border: 0; box-shadow: none;
  font: 600 11px/1.2 system-ui, sans-serif; padding: 1px 4px; color: #111;}
.karte-etikete:before {display: none;}
.leaflet-draw-tooltip {font-size: 12px;}
.leaflet-editing-icon, .karte-virsotne {border-radius: 50% !important; background: #ff4b4b !important;
  border: 2px solid #fff !important; box-shadow: 0 0 0 1px rgba(0,0,0,.35);
  width: 11px !important; height: 11px !important; margin-left: -5.5px !important; margin-top: -5.5px !important;
  cursor: move;}
.leaflet-editing-icon.leaflet-middle-icon {opacity: .5 !important; width: 8px !important; height: 8px !important;
  margin-left: -4px !important; margin-top: -4px !important; background: #fff !important; cursor: copy;}
.leaflet-draw-guide-dash {background-color: #ff4b4b !important; border-radius: 50%;}
.seg-garums span {background: rgba(17,24,39,.82); color: #fff; font: 600 11px/1 system-ui, sans-serif;
  padding: 2px 4px; border-radius: 3px; white-space: nowrap; transform: translate(-50%, -50%);
  display: inline-block;}
.nog-etikete {background: transparent; border: 0; box-shadow: none; color: #fff;
  font: 700 11px/1 system-ui, sans-serif; text-shadow: 0 0 3px #000, 0 0 2px #000; padding: 0;}
.nog-etikete:before {display: none;}
.nog-popup td {padding: 1px 6px 1px 0; vertical-align: top; font-size: 12px;}
.valsts-etikete span {font: 600 12px/1 system-ui, sans-serif; color: #111; letter-spacing: .02em;
  text-shadow: 0 0 3px #fff, 0 0 3px #fff; white-space: nowrap; transform: translate(-50%, -50%);
  display: inline-block; text-transform: uppercase;}
.nog-spid {filter: drop-shadow(0 0 4px rgba(255,255,255,.9)) drop-shadow(0 0 9px rgba(255,255,255,.55));
  cursor: pointer;}
.bk-izvelne {position: absolute; z-index: 1000; min-width: 210px; background: #fff; border-radius: 8px;
  box-shadow: 0 6px 24px rgba(0,0,0,.28); padding: 4px 0; font: 13px/1.3 system-ui, sans-serif; color: #111;}
.bk-virsraksts {font-weight: 700; padding: 6px 12px 4px; border-bottom: 1px solid #eee; margin-bottom: 2px;
  max-width: 260px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;}
.bk-grupa {font-size: 11px; color: #6b7280; padding: 4px 12px 2px; text-transform: uppercase; letter-spacing: .03em;}
.bk-punkts {padding: 5px 12px; cursor: pointer; white-space: nowrap;}
.bk-punkts:hover {background: #f3f4f6;}
.bk-punkts i {display: inline-block; width: 10px; height: 10px; border-radius: 2px; margin-right: 8px;
  vertical-align: -1px;}
.bk-aktivs {font-weight: 600;}
.bk-bistams {color: #dc2626;}
.bk-atdalitajs {height: 1px; background: #eee; margin: 3px 0;}
.bk-riki a {line-height: 30px !important; display: flex !important; align-items: center; justify-content: center;}
.bk-punkts .msvg {width: 17px; height: 17px; margin: -3px 6px 0 -1px;}
.bk-riki a.bk-izslegts {opacity: .4;}
.bk-padoms {position: absolute; z-index: 1000; background: rgba(17,24,39,.9); color: #fff;
  font: 12px system-ui, sans-serif; padding: 5px 8px; border-radius: 4px; white-space: nowrap;}
.nog-popup td:first-child {color: #666; white-space: nowrap;}
.nog-poga {display: flex; align-items: center; justify-content: center; gap: 6px; margin-top: 8px;
  background: #ff4b4b; color: #fff !important; border-radius: 6px; padding: 6px 10px; font: 600 12px system-ui, sans-serif;
  text-decoration: none;}
.nog-poga:hover {background: #e03e3e;}
.bk-riki a.bk-rezims.bk-aktivs-rikss {background: #dcfce7; box-shadow: inset 0 0 0 2px #16A34A;}
.bk-iezimesana .leaflet-interactive {cursor: copy !important;}
.bk-legenda {background: rgba(255,255,255,.92); border-radius: 6px; padding: 6px 9px; font: 11px/1.5 system-ui, sans-serif;
  color: #111; box-shadow: 0 1px 4px rgba(0,0,0,.3);}
.bk-legenda i {display: inline-block; width: 11px; height: 11px; border-radius: 2px; margin-right: 6px; vertical-align: -1px;}
.bk-legenda i.bk-svitra {background: transparent; border: 2px dashed; width: 9px; height: 9px;}
</style>
"""


def _elements(template: Template, **kw) -> MacroElement:
    el = MacroElement()
    el._template = template
    for k, v in kw.items():
        setattr(el, k, v)
    return el


def _etikete(o: dict) -> str:
    m = mervienibas(o["geometry"])
    if ir_laukums(o):
        mers = f"{m['platiba_ha']:.2f} ha"
    elif o["geometry"]["type"] == "LineString":
        mers = f"{m['garums_m']:.0f} m"
    else:
        mers = ""
    teksts = o["nosaukums"] + (f" · {mers}" if mers else "")
    if o.get("nogabals"):
        teksts += f"<br>nog. {o['nogabals']}"
    return teksts


def _wms(s, opacity: float, overlay: bool) -> folium.WmsTileLayer:
    return folium.WmsTileLayer(
        url=s.url, layers=s.wms_slanis, fmt=s.formats, transparent=s.caurspidigs,
        attr=ATRIBUCIJA, name=s.nosaukums, overlay=overlay, control=False,
        opacity=opacity, max_zoom=21, version="1.1.1",
    )


def _nog_popup(n, apz: str) -> str:
    """VMD (vai PDF) dati nogabala uznirstošajā logā."""
    v0 = sakotnejie.get(apz)
    rindas_ = [("Nogabals", f"<b>{apz}</b>"), ("Platība", f"{n.platiba_ha:.2f} ha"),
               ("Kategorija", n.zemes_veids)]
    if n.ir_mezaudze:
        rindas_ += [("Formula", n.formula or "—"), ("Vecums", f"{n.vecums or '—'} g."),
                    ("Bonitāte", n.bonitate or "—"),
                    ("H / D", f"{n.vid_augstums or '—'} m / {n.vid_caurmers or '—'} cm"),
                    ("Meža tips", meza_tipa_nosaukums(n.meza_tips) or "—"),
                    ("Šķērslaukums", f"{n.skerslaukums:g} m²/ha" if n.skerslaukums else "—"),
                    ("Krāja", f"{n.kraja_m3_ha:.0f} m³/ha" if n.kraja_m3_ha else "—")]
    if apz in uzmerits:
        rindas_.append(("Iezīmēts kartē", f"<b>{uzmerits[apz]:.2f} ha · {apjoms_pec_apz.get(apz, 0):.0f} m³</b>"))
    if v0 is not None:
        rindas_.append(("Sistēmas lēmums", f"<b>{v0.cirtes_nosaukums}</b><br><small>{v0.pamatojums}</small>"))
    for p_ in n.piezimes[:4]:
        rindas_.append(("Piezīme", p_))
    return "<table class='nog-popup'>" + "".join(f"<tr><td>{a}</td><td>{b}</td></tr>" for a, b in rindas_) \
        + "</table>"


def _nogabalu_slanis() -> dict:
    pec_apz = {n.apzimejums: n for n in inv.nogabali}
    features = []
    for apz, g in nog_robezas.items():
        n = pec_apz.get(apz)
        if n is None:
            continue
        v0 = sakotnejie.get(apz)
        veids = v0.cirtes_veids if v0 is not None else None
        if apz in uzmerits:          # iezīmēts — figūra ir virsū, nogabals tikai iezīmēts ar baltu
            stils = {"color": "#ffffff", "weight": 2.5, "fillOpacity": 0.05}
        elif veids == KOPSANA:
            stils = {"color": "#93c5fd", "weight": 2.5, "dashArray": "6 4", "fillOpacity": 0.05,
                     "fillColor": "#93c5fd"}
        elif v0 is not None and v0.atlauta_kailcirte:
            stils = {"color": "#4ade80", "weight": 2.5, "dashArray": "6 4", "fillOpacity": 0.05,
                     "fillColor": "#4ade80"}
        else:
            stils = {"color": "#ffffff", "weight": 1.2, "opacity": 0.9, "fillOpacity": 0.02}
        statuss = VEIDS_STATUSS.get(veids, CIRSMAS_STATUSS) if veids else CIRSMAS_STATUSS
        features.append({"type": "Feature", "geometry": g, "properties": {
            "stils": stils, "uzraksts": str(n.nr), "popup": _nog_popup(n, apz),
            "nosaukums_kartei": ("Kopšana " if statuss == "Kopšanas cirte" else "Cirsma ") + apz,
            "statuss_kartei": statuss}})
    return {"type": "FeatureCollection", "features": features}


def kartes_ievade() -> dict:
    """Viss, no kā atkarīgs kartes HTML (momentuzņēmums)."""
    return {
        "skats": ss.karte_skats_html, "pietuvinat": ss.karte_pietuvinat_html,
        "fokuss": ss.get("karte_fokuss_html"), "objekti": [dict(o) for o in objekti],
        "nogabali": json.dumps(_nogabalu_slanis(), ensure_ascii=False) if (inv and nog_robezas) else None,
        "zv": [dict(z) for z in ss.karte_zv], "markieris": ss.get("karte_markieris"),
    }


def uzbuvet_karti(iev: dict) -> folium.Map:
    objekti = iev["objekti"]
    skats = iev["skats"] or LATVIJA
    m = folium.Map(location=skats["center"], zoom_start=skats["zoom"], tiles=None,
                   control_scale=True, max_zoom=21, prefer_canvas=False)
    _wms(ORTOFOTO, 1.0, overlay=False).add_to(m)
    for slanis in parklajumi:
        _wms(slanis, caurspidigums, overlay=True).add_to(m)

    m.get_root().header.add_child(folium.Element(_STILS))
    m.add_child(_elements(_EIROPA_JS))
    if iev["zv"]:
        zv_fc = {"type": "FeatureCollection", "features": [
            {"type": "Feature", "geometry": z["geometry"], "properties": {
                "kadastrs": z["kadastrs"],
                "tooltip": f"Zemes vienība {z['kadastrs']}"
                           + (f" · {z['platiba_ha']:.2f} ha" if z["platiba_ha"] else "")
                           + " · klikšķis = iezīmēt visu ZV kā figūru"}}
            for z in iev["zv"]]}
        m.add_child(_elements(_ZV_JS, dati=json.dumps(zv_fc, ensure_ascii=False)))
    if iev["nogabali"]:
        m.add_child(_elements(_NOGABALI_JS, dati=iev["nogabali"]))
    fg = folium.FeatureGroup(name="Objekti", control=False).add_to(m)
    dati = uz_geojson(objekti, ar_merijumiem=False)
    for f, o in zip(dati["features"], objekti):
        f["properties"]["etikete"] = _etikete(o)
    m.add_child(_elements(_OBJEKTI_JS, dati=json.dumps(dati, ensure_ascii=False),
                          fg_el=fg, statusi=json.dumps(STATUSI, ensure_ascii=False),
                          laukuma_statusi=json.dumps(LAUKUMA_STATUSI, ensure_ascii=False),
                          pastavigi="true" if uzraksti else "false"))
    m.add_child(_elements(_LATVISKI_JS))
    plugins.Draw(
        feature_group=fg, position="topleft", show_geometry_on_click=False,
        draw_options={
            "polygon": {"allowIntersection": False, "showArea": True, "metric": ["ha", "m"],
                        "precision": {"ha": 2, "m": 0},
                        "shapeOptions": {"color": AKCENTS, "weight": 3.5, "opacity": 1}},
            "polyline": {"metric": True,
                         "shapeOptions": {"color": AKCENTS, "weight": 3.5, "opacity": 1}},
            "rectangle": {"showArea": True, "metric": ["ha", "m"],
                          "shapeOptions": {"color": AKCENTS, "weight": 3.5, "opacity": 1}},
            "circle": False, "circlemarker": False, "marker": True,
        },
        # "edit": True (bool) Leaflet.draw 1.0.x nesaprot -> virsotnes netiek rādītas; jādod objekts
        # Virsotnes velk bez rīka (tuvinot ≥ 15) — labošanas poga nav vajadzīga
        edit_options={"edit": False, "remove": True, "poly": {"allowIntersection": False}},
    ).add_to(m)
    plugins.MeasureControl(position="topleft", primary_length_unit="meters",
                           secondary_length_unit="kilometers", primary_area_unit="hectares",
                           secondary_area_unit="sqmeters", localization="en",
                           active_color=AKCENTS, completed_color=AKCENTS).add_to(m)
    plugins.Fullscreen(position="topright", title="Pilnekrāns", title_cancel="Iziet").add_to(m)
    plugins.LocateControl(position="topright", strings={"title": "Mana atrašanās vieta"},
                          flyTo=True, keepCurrentZoomLevel=False).add_to(m)
    plugins.MousePosition(position="bottomleft", separator=" , ", prefix="WGS84:",
                          num_digits=6).add_to(m)
    if iev["markieris"]:
        folium.Marker(iev["markieris"], tooltip="Meklētā vieta",
                      icon=folium.Icon(color="red", icon="crosshairs", prefix="fa")).add_to(m)
    if iev["pietuvinat"] and (objekti or iev["zv"]):
        fokuss = iev["fokuss"]
        merkis = ([z for z in iev["zv"] if z["kadastrs"] in fokuss] if fokuss else []) \
            or objekti + iev["zv"]
        m.fit_bounds(robezas(merkis), padding=(30, 30), max_zoom=17)
    return m


@st.fragment
def kartes_fragments() -> None:
    # Karti būvē no jauna tikai, ja mainās kas ārpus kartes (imports, tabula, slāņi, zemes vienība…).
    # Izmaiņas, kas veiktas pašā kartē, tajā jau ir — pārzīmējot iframe pārlādētos un lapa "noraustītos".
    atsl = (ss.karte_versija, tuple(s_.nosaukums for s_ in parklajumi), caurspidigums, uzraksti, aktiva_zv,
            inv.zemes_vieniba if inv else None, len(nog_robezas), tuple(z["kadastrs"] for z in ss.karte_zv),
            str(ss.get("karte_markieris")))
    if ss.get("karte_html_atsl") != atsl or ss.get("karte_html_ievade") is None:
        ss.karte_html_ievade = kartes_ievade()
        ss.karte_html_atsl = atsl
    # Tā pati ievade -> identisks HTML -> pārlūks karti nepārlādē
    karte = uzbuvet_karti(ss.karte_html_ievade)
    rez = st_folium(karte, key="karte", height=640, use_container_width=True,
                    returned_objects=["all_drawings", "center", "zoom"])
    if not rez:
        return
    if rez.get("center") and rez.get("zoom"):
        c = rez["center"]
        ss.karte_skats = {"center": [c["lat"], c["lng"]], "zoom": rez["zoom"]}
        ss.karte_pietuvinat = False
        ss.karte_fokuss = None
    zim = rez.get("all_drawings")
    if zim is None or zim == ss.karte_pedejie_zim:
        return
    ss.karte_pedejie_zim = zim
    jauni, mainits = apvienot_ar_zimejumiem(ss.karte_objekti, zim)
    if mainits:
        # Kartes izvēlnes darbības: "Sadalīt ar atdalošo joslu"
        izpilditi = []
        for o in jauni:
            if o.pop("darbiba", None) == "sadalit":
                dalas = sadalit_objektu(o, inv, nog_robezas, nt)
                if len(dalas) == 1:
                    st.toast(f"{o['nosaukums']} nepārsniedz max kailcirtes platību — nav ko dalīt", icon=":material/info:")
                izpilditi += dalas
            else:
                izpilditi.append(o)
        ss.karte_objekti = izpilditi
        ss.karte_tabula_v = ss.get("karte_tabula_v", 0) + 1
        if len(izpilditi) != len(jauni):
            _mainits()           # sadale izveido jaunas figūras — tās jāuzzīmē
        st.rerun(scope="app")


# --- Pogas virs kartes ----------------------------------------------------------
cirtami_nog = [apz for apz, v0 in sakotnejie.items()
               if v0 is not None and v0.cirtams and apz in nog_robezas and apz not in uzmerits]


def _iezimet_cirtamos() -> None:
    jau = set(uzmeritas_visas(ss.karte_objekti, nog_robezas))
    ss.karte_objekti = ss.karte_objekti + automatiskas_cirsmas(inv, nog_robezas, nt, izlaist=jau)
    _mainits()


def _notirit() -> None:
    ss.karte_objekti, ss.karte_importeti, ss.karte_rindu_lab = [], set(), {}
    _mainits()


k1, k2, k3, k4 = st.columns([1.15, 1.35, 1, 3.2], vertical_alignment="center")
if k1.button(":material/zoom_in: Pietuvināt", disabled=not (objekti or ss.karte_zv), use_container_width=True,
             help="Pietuvināt iezīmētajām cirsmām un zemes vienībām"):
    ss.karte_fokuss = ss.karte_fokuss_html = None
    _mainits(pietuvinat=True)
k2.button(f":material/forest: Iezīmēt cērtamos ({len(cirtami_nog)})", disabled=not cirtami_nog,
          on_click=_iezimet_cirtamos, use_container_width=True,
          help="Kailcirtei un kopšanai atbilstošie nogabali (kartē — zaļa / zila svītrlīnija) tiek iezīmēti "
               "pēc to robežām; kailcirti virs max platības sadala ar atdalošo joslu.")
with k3.popover(":material/delete: Notīrīt", disabled=not objekti, use_container_width=True):
    st.write("Dzēst visas figūras un labojumus?")
    st.button("Jā, notīrīt", type="primary", on_click=_notirit, key="karte_notirit_ja")
k4.caption("**Klikšķis uz nogabala** — VMD dati · :material/add_box: rīkjoslā — **iezīmēšanas režīms**: "
           "klikšķis iezīmē visu nogabalu · **klikšķis uz figūras** — izvēlas to: velc virsotnes, malu garumi · "
           "**labais taustiņš** — cirtes veids, sadalīt ar joslu, dzēst.")

kartes_fragments()
objekti = ss.karte_objekti

if len(zv_kodi) > 1:
    st.selectbox("Zemes vienība", zv_kodi, key="karte_aktiva_zv",
                 help="Kuras zemes vienības nogabalu datus izmantot aprēķinā")
if mvr_kluda:
    st.warning(f"Meža valsts reģistra dati nav pieejami: {mvr_kluda}")
if pdf_kluda:
    st.error(f"Neizdevās nolasīt PDF: {pdf_kluda}")
if inv is not None:
    st.caption("Nogabalu dati: " + (f"inventarizācijas PDF **{ss.inv_pdf['nosaukums']}**" if inv is inv_pdf
                                     else "Meža valsts reģistrs (VMD atvērtie dati)")
               + f" · zemes vienība {inv.zemes_vieniba or aktiva_zv or '—'} · {len(inv.nogabali)} nogabali"
               + ("" if nog_robezas else " · robežas nav pieejamas"))

# --- Iezīmētās cirsmas ---------------------------------------------------------------
RINDU_KOLONNAS = {"Nr.": "nr", "Platība ha": "platiba_ha", "Meža tips": "meza_tips", "Formula": "formula",
                  "H m": "vid_augstums", "D cm": "vid_caurmers", "G m²/ha": "skerslaukums",
                  "m³/ha": "kraja_m3_ha"}
assert set(RINDU_KOLONNAS.values()) == set(LABOJAMIE)


def _bazes_vertibas(r, numurs: str) -> dict:
    """Rindas vērtības bez lietotāja labojumiem (salīdzināšanai — vai lauks tiešām labots)."""
    b = {"nr": numurs, "platiba_ha": round(r.platiba_kartes, 2)}
    if r.bazes is not None:
        for lauks in ("formula", "vid_augstums", "vid_caurmers", "skerslaukums", "kraja_m3_ha"):
            b[lauks] = getattr(r.bazes, lauks)
        b["meza_tips"] = meza_tipa_nosaukums(r.bazes.meza_tips)
    return b


def _vienads(a, b) -> bool:
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(float(a) - float(b)) < 1e-6
    return a == b


def _saglabat_rindas(atsl: str, atslegas: list[str], obj_ids: list[str], bazes: list[dict]) -> None:
    kludas = []
    for rinda, izm in ss[atsl].get("edited_rows", {}).items():
        i = int(rinda)
        lab = dict(ss.karte_rindu_lab.get(atslegas[i], {}))
        for kol, v in izm.items():
            if kol == "Cirtes veids":
                if v:
                    for o in ss.karte_objekti:
                        if o["id"] == obj_ids[i]:
                            o["statuss"] = v
                    ss.karte_versija += 1          # krāsa kartē
                continue
            lauks = RINDU_KOLONNAS.get(kol)
            if lauks is None:
                continue
            if v is None or v == "" or (isinstance(v, float) and v != v):
                lab.pop(lauks, None)                # notīrīta šūna -> VMD / PDF / kartes vērtība
                continue
            if lauks == "formula":
                v = " ".join(str(v).split())
                kl = formulas_kluda(v)
                if kl:
                    kludas.append(f"Formula «{v}» netika pieņemta: {kl}. Piemērs: 5B5E vai 6P3E1B80.")
                    continue
            elif lauks == "nr":
                v = str(v).strip()
            if _vienads(v, bazes[i].get(lauks)):
                lab.pop(lauks, None)
            else:
                lab[lauks] = v
        if lab:
            ss.karte_rindu_lab[atslegas[i]] = lab
        else:
            ss.karte_rindu_lab.pop(atslegas[i], None)
    ss.karte_rindu_kludas = kludas
    ss.karte_tabula_v += 1


st.subheader(":material/forest: Iezīmētās cirsmas")
if not cirsmu_rindas:
    if inv is None and not objekti:
        st.info("Sānjoslā atrodi zemes vienību pēc kadastra apzīmējuma — nogabali ar robežām un VMD datiem "
                "parādīsies kartē. Tad iezīmē cirsmas.")
    else:
        st.info("Iezīmē cirsmu: rīkjoslā ieslēdz :material/add_box: iezīmēšanas režīmu un klikšķini uz "
                "nogabaliem, zīmē laukumu ar ⬠ rīku vai spied **Iezīmēt cērtamos**.")
else:
    sakuma_nr = rindu_numuri(cirsmu_rindas, inv)
    tabula, atslegas, obj_ids, bazes = [], [], [], []
    for r, n in zip(cirsmu_rindas, aprekins.nogabali):
        a = r.atslega
        piez = aprekins.piezimes.get(a, [])
        tabula.append({
            "Nr.": aprekins.numuri[a], "Cirtes veids": r.statuss, "Platība ha": round(n.platiba_ha, 2),
            "Meža tips": n.meza_tips or "", "Formula": n.formula or "", "H m": n.vid_augstums, "D cm": n.vid_caurmers,
            "G m²/ha": n.skerslaukums, "m³/ha": n.kraja_m3_ha, "Apjoms m³": aprekins.apjomi.get(a, 0.0),
            "Piez.": ("✎" if ss.karte_rindu_lab.get(a) else "") + ("⚠" if any(p.startswith("⚠") for p in piez) else "")
                     + ("ℹ" if any(p.startswith("ℹ") for p in piez) else ""),
        })
        atslegas.append(a)
        obj_ids.append(r.obj_id)
        bazes.append(_bazes_vertibas(r, sakuma_nr[a]))
    df_r = pd.DataFrame(tabula)
    for k_ in ("Platība ha", "H m", "D cm", "G m²/ha", "m³/ha", "Apjoms m³"):
        df_r[k_] = pd.to_numeric(df_r[k_], errors="coerce")
    atsl_r = f"karte_rindas_{ss.karte_tabula_v}_{ss.karte_versija}"
    st.data_editor(
        df_r, key=atsl_r, on_change=_saglabat_rindas, args=(atsl_r, atslegas, obj_ids, bazes),
        hide_index=True, use_container_width=True, disabled=["Apjoms m³", "Piez."],
        height=min(36 * (len(df_r) + 1) + 3, 36 * 16 + 3),
        column_config={
            "Nr.": st.column_config.TextColumn(width=70, help="Nogabala numurs (vai laukuma nosaukums)."),
            "Cirtes veids": st.column_config.SelectboxColumn(
                options=[*CIRTES_STATUSI, "Neiekļaut"], required=True, width=175,
                help="Mainot, mainās arī laukuma krāsa kartē. Ja laukums ir uz vairākiem nogabaliem, "
                     "mainās visām tā rindām. Neiekļaut — laukums paliek kartē, bet nav aprēķinā."),
            "Platība ha": st.column_config.NumberColumn(
                min_value=0.0, step=0.01, format="%.2f", width=85,
                help="Pēc kartē iezīmētā (LKS-92). Notīri šūnu, lai atgrieztos pie kartes platības."),
            "Meža tips": st.column_config.SelectboxColumn(options=MEZA_TIPI, width=150,
                                                          help="Nosaka max kailcirtes platību."),
            "Formula": st.column_config.TextColumn(
                width=150, help="Mežaudzes formula, piem., 5B5E vai 6P3E1B80 (koeficientu summa 10). "
                                     "Nosaka apjoma sadalījumu pa sugām."),
            "H m": st.column_config.NumberColumn(min_value=0, max_value=50, step=1, format="%d", width=58,
                                                 help="Vidējais augstums. Mainot, krāja = G × veidaugstums(H)."),
            "D cm": st.column_config.NumberColumn(min_value=0, max_value=120, step=1, format="%d", width=58,
                                                  help="Vidējais caurmērs (kailcirtes kritērijs)."),
            "G m²/ha": st.column_config.NumberColumn(min_value=0.0, max_value=80.0, step=0.1, format="%.1f",
                                                     width=75, help="Šķērslaukums. Mainot, krāja = G × "
                                                                    "veidaugstums(H); kopšanai un izlasei — izcērtamais G."),
            "m³/ha": st.column_config.NumberColumn(min_value=0.0, step=1.0, format="%.0f", width=70,
                                                   help="Krāja uz hektāru. Ievadīta vērtība aizstāj G × veidaugstums(H)."),
            "Apjoms m³": st.column_config.NumberColumn(format="%.1f", width=85, help="Cērtamais apjoms (aprēķins)."),
            "Piez.": st.column_config.TextColumn(width=55, help="✎ labots · ⚠ brīdinājums · ℹ informācija"),
        },
    )
    for kl in ss.pop("karte_rindu_kludas", None) or []:
        st.error(kl)
    st.caption("Labo jebkuru šūnu — apjomi un summas pārrēķinās uzreiz. Notīrīta šūna atjauno VMD / PDF / "
               "kartes vērtību. Kailcirtei un apaugumam apjoms = m³/ha × platība; kopšanai un izlasei — "
               "izcērtamais G × veidaugstums × platība.")
    if ss.karte_rindu_lab and st.button(":material/undo: Atiestatīt visus labojumus", key="karte_lab_reset"):
        ss.karte_rindu_lab = {}
        ss.karte_tabula_v += 1
        st.rerun()
    for b in blakus_bridinajumi:
        st.warning(b)
    parkl = parklasanas([o for o in objekti if ir_cirtes_laukums(o)])
    if parkl:
        nos = {o["id"]: o["nosaukums"] for o in objekti}
        st.warning("Laukumi pārklājas: " + "; ".join(f"{nos[a_]} ↔ {nos[b_]} ({m2:.0f} m²)" for a_, b_, m2 in parkl)
                   + " — pārklāšanās platība aprēķinā tiek skaitīta divreiz; precizē robežas kartē.")
    piezimes_visas = [(aprekins.numuri[r.atslega], p) for r in cirsmu_rindas
                      for p in aprekins.piezimes.get(r.atslega, [])]
    if piezimes_visas:
        with st.expander(f"Piezīmes un brīdinājumi ({len(piezimes_visas)})",
                         expanded=any(p.startswith("⚠") for _, p in piezimes_visas)):
            st.markdown("\n".join(f"- **{nr}** — {p}" for nr, p in piezimes_visas))

# --- Gala atskaite -----------------------------------------------------------------------
pa_veidiem = aprekins.pa_cirtes_veidiem() if aprekins else []
platiba_kopa = sum(g_["platiba"] for g_ in pa_veidiem)
if aprekins and aprekins.fin.apjomi:
    fin = aprekins.fin
    st.subheader(":material/summarize: Gala atskaite")
    c = st.columns(5)
    c[0].metric("Cērtamā platība", f"{fmt(platiba_kopa, 2)} ha")
    c[1].metric("Cērtamais apjoms", f"{fmt(fin.kopejais_m3, 0)} m³")
    c[2].metric("Ieņēmumi", f"{fmt(fin.ienemumi_kopa, 0)} €")
    c[3].metric("Max iegādes summa", f"{fmt(fin.max_iegades_summa, 0)} €")
    c[4].metric("Cena", f"{fmt(fin.cena_eur_m3, 2)} €/m³",
                help=f"{fmt(fin.max_iegades_summa / platiba_kopa if platiba_kopa else None, 0)} €/ha")
    st.markdown("**Pa cirtes veidiem**")
    st.dataframe(pd.DataFrame([{"Cirtes veids": g_["statuss"], "Nogabali": ";".join(g_["nogabali"]),
                                "Platība ha": g_["platiba"], "Apjoms m³": g_["m3"]} for g_ in pa_veidiem]),
                 hide_index=True, use_container_width=True,
                 column_config={"Cirtes veids": st.column_config.TextColumn(width=190),
                                "Nogabali": st.column_config.TextColumn(width="large"),
                                "Platība ha": st.column_config.NumberColumn(format="%.2f", width=110),
                                "Apjoms m³": st.column_config.NumberColumn(format="localized", width=110)})
    t2, t3 = st.columns(2, gap="medium")
    with t2:
        st.markdown("**Apjoms pa sugām**")
        kop_m3 = sum(fin.pa_sugam_m3.values()) or 1
        st.dataframe(pd.DataFrame([{"Suga": SUGU_NOSAUKUMI.get(s_, s_), "m³": round(m3, 1),
                                    "Daļa": m3 / kop_m3} for s_, m3 in fin.pa_sugam_m3.items()]),
                     hide_index=True, use_container_width=True,
                     column_config={"m³": st.column_config.NumberColumn(format="localized"),
                                    "Daļa": st.column_config.NumberColumn(format="percent")})
    with t3:
        st.markdown("**Finanses**")
        segums = fin.ienemumi_kopa - fin.izdevumi_kopa
        fr = [{"Pozīcija": "Ieņēmumi no sortimentiem", "EUR": round(fin.ienemumi_kopa)}]
        fr += [{"Pozīcija": p_, "EUR": -round(e)} for p_, e in fin.izdevumi.items()]
        fr += [{"Pozīcija": f"Peļņas rezerve ({fin.pelna / segums:.0%})" if segums else "Peļņas rezerve",
                "EUR": -round(fin.pelna)},
               {"Pozīcija": "Max iegādes summa", "EUR": round(fin.max_iegades_summa)}]
        st.dataframe(pd.DataFrame(fr), hide_index=True, use_container_width=True,
                     column_config={"EUR": st.column_config.NumberColumn(format="localized")})
    with st.expander("Sortimentu aprēķins (apjoms × cena)"):
        st.dataframe(pd.DataFrame([x for x in fin.detalas if x["Apjoms m3"]]), hide_index=True,
                     use_container_width=True,
                     column_config={"Īpatsvars": st.column_config.NumberColumn("Iznākums", format="%.2f")})
    st.caption("Cenas, sortimentu iznākums un izdevumi — lapā **Cenrādis**.")

# --- Provizoriskais akts un saglabāšana -------------------------------------------------
AKTA_LAUKI = ("akts_nosaukums", "akts_novads", "akts_pagasts", "akts_cirsma_eur", "akts_ipasums_eur",
              "akts_attalums", "akts_pievesana", "akts_komentari", "akts_ierobezojumi")


@st.cache_data(ttl=60, show_spinner=False)
def _sinhronizacijas_statuss() -> dict | None:
    g_ = glabatuve()
    ier = g_.iestatijums("eksporta_sinhronizacija") if g_ else None
    return ier["vertiba"] if ier else None


def _laiks(iso: str | None) -> str:
    from datetime import datetime  # noqa: PLC0415
    from zoneinfo import ZoneInfo  # noqa: PLC0415
    if not iso:
        return ""
    return datetime.fromisoformat(iso).astimezone(ZoneInfo("Europe/Riga")).strftime("%d.%m. %H:%M")


def _mapes_statuss(g_) -> str:
    """Teksts zem pogām: vai Excel akts nonāk tīkla mapē."""
    from datetime import datetime, timezone  # noqa: PLC0415
    if g_ is None:
        return ":material/warning: Datubāze nav pieejama — saglabāšana un Excel nosūtīšana uz mapi nedarbojas."
    rindas_ = []
    eid = ss.get("karte_pedejais_eksports")
    e = g_.eksporta_statuss(eid) if eid else None
    if e and e["saglabats"]:
        rindas_.append(f":material/check_circle: **{e['faila_nosaukums']}** saglabāts tīkla mapē "
                       f"{_laiks(e['saglabats'])}.")
    elif e:
        rindas_.append(f":material/schedule: **{e['faila_nosaukums']}** gaida sinhronizāciju ar tīkla mapi"
                       + (f" (kļūda: {e['kluda']})" if e["kluda"] else "") + ".")
    sinh = _sinhronizacijas_statuss()
    if not sinh:
        rindas_.append("Saglabājot Excel akts tiek ielikts datubāzē; tīkla mapē to ieraksta sinhronizācijas "
                       "skripts (`scripts/eksports_uz_mapi.py`), kas vēl nav palaists.")
    else:
        vecums = (datetime.now(timezone.utc) - datetime.fromisoformat(sinh["pedeja_parbaude"])).total_seconds()
        if sinh.get("kluda"):
            rindas_.append(f":material/warning: Mapes sinhronizācija ({sinh.get('dators')}): {sinh['kluda']}")
        elif vecums > 600:
            rindas_.append(f":material/warning: Mapes sinhronizācija nav aktīva kopš {_laiks(sinh['pedeja_parbaude'])} "
                           f"({sinh.get('dators')}) — akti gaida datubāzē.")
        else:
            rindas_.append(f"Saglabājot Excel akts automātiski nonāk mapē **{sinh.get('mape')}**.")
    return "  \n".join(rindas_)


if objekti or ss.karte_zv:
    ielad = ss.get("pv_ielad_karte")
    zv_platiba = sum((z.get("platiba_ha") or z.get("platiba_graf_ha") or 0) for z in ss.karte_zv) or None
    auto_ierobezojumi = "; ".join(dict.fromkeys(
        p.removeprefix("⚠ ").split(" — ")[0] for ps in (aprekins.piezimes.values() if aprekins else [])
        for p in ps if ("aizsargjosla" in p.lower() or "apgrūtinājums" in p.lower())))
    for k_, v_ in (("akts_nosaukums", (ielad or {}).get("nosaukums", "")), ("akts_novads", ""),
                   ("akts_pagasts", ""), ("akts_pievesana", ""), ("akts_komentari", ""),
                   ("akts_ierobezojumi", "")):
        ss.setdefault(k_, v_)
    ss.setdefault("akts_ipasums_eur", None)
    ss.setdefault("akts_cirsma_eur", None)
    ss.setdefault("akts_attalums", None)

    st.subheader(":material/description: Provizoriskais akts un saglabāšana")
    with st.container(border=True):
        a1, a2, a3, a4 = st.columns([2, 1.3, 1.3, 1.1])
        a1.text_input("Nosaukums", key="akts_nosaukums", placeholder="piem., Lejas Ozoli")
        a2.text_input("Novads", key="akts_novads", placeholder="piem., Cēsu")
        a3.text_input("Pagasts", key="akts_pagasts", placeholder="piem., Dzērbenes")
        a4.text_input("Kad. apz.", value=aktiva_zv or "—", disabled=True,
                      help=f"Kopējā platība aktā: {fmt(zv_platiba, 2)} ha (zemes vienības kadastrā)")
        max_summa = aprekins.fin.max_iegades_summa if (aprekins and aprekins.fin.apjomi) else None
        b1_, b2_, b3_ = st.columns([1, 1, 1])
        b1_.number_input("Cirsmas vērtība, €", key="akts_cirsma_eur", min_value=0.0, step=100.0, format="%.0f",
                         placeholder=f"{fmt(max_summa, 0)} (aprēķins)" if max_summa is not None else "aprēķins",
                         help="Tukšs — max iegādes summa no gala atskaites.")
        b2_.number_input("Īpašuma vērtība, €", key="akts_ipasums_eur", min_value=0.0, step=100.0, format="%.0f",
                         placeholder="nav aprēķināta")
        b3_.number_input("Pievešanas attālums, m", key="akts_attalums", min_value=0.0, step=10.0, format="%.0f")
        c1_, c2_, c3_ = st.columns(3)
        c1_.text_area("Pievešanas apstākļi", key="akts_pievesana", height=90)
        c2_.text_area("Komentāri", key="akts_komentari", height=90)
        c3_.text_area("Ierobežojumi / ĪADT / Liegumi", key="akts_ierobezojumi", height=90,
                      placeholder=auto_ierobezojumi or "",
                      help="Tukšs — aktā tiek ierakstīti atrastie apgrūtinājumi (no PDF / VMD datiem), ja tādi ir.")

        def _akta_dati() -> AktaDati:
            return AktaDati(
                nosaukums=ss.akts_nosaukums.strip(), kadastrs=aktiva_zv or "", novads=ss.akts_novads.strip(),
                pagasts=ss.akts_pagasts.strip(), kopeja_platiba=zv_platiba,
                cirsmas_vertiba=ss.akts_cirsma_eur if ss.akts_cirsma_eur is not None else max_summa,
                ipasuma_vertiba=ss.akts_ipasums_eur, pievesana=ss.akts_pievesana.strip(),
                attalums_m=ss.akts_attalums, komentari=ss.akts_komentari.strip(),
                ierobezojumi=ss.akts_ierobezojumi.strip() or auto_ierobezojumi, autors=lietotajs())

        akta_tabula = tabula if cirsmu_rindas else []
        akta_piezimes = [f"{nr} — {p}" for nr, p in (piezimes_visas if cirsmu_rindas else [])]
        mzp_ievade = json.dumps({"o": [o for o in objekti if ir_laukums(o)], "r": nog_robezas,
                                 "z": [z["geometry"] for z in ss.karte_zv]}, sort_keys=True, ensure_ascii=False)

        # Lejupielādes izsauc vēlāk ārpus skripta (st.session_state tur nav pieejams) —
        # tāpēc visas vērtības tiek paņemtas tagad.
        akta_dati_tagad = _akta_dati()

        def _akta_excel(ad: AktaDati = akta_dati_tagad) -> bytes:
            """Excel akts (1. lapa ar MZP attēlu, 2. — gala atskaite). Izsauc tikai, kad vajag."""
            return provizoriskais_akts(ad, akta_tabula, pa_veidiem, aprekins.fin,
                                       mzp_png=mzp_png_kesots(mzp_ievade), piezimes=akta_piezimes)

        def _kartes_dati() -> dict:
            return {
                "versija": 2, "objekti": [dict(o) for o in ss.karte_objekti],
                "kadastri": [z["kadastrs"] for z in ss.karte_zv], "kadastrs": aktiva_zv,
                "skats": ss.get("karte_skats"), "rindu_labojumi": dict(ss.karte_rindu_lab),
                "akts": {k_: ss.get(k_) for k_ in AKTA_LAUKI}, "cenradis": cenradis.uz_json(),
                "pdf_nosaukums": ss.inv_pdf["nosaukums"] if ss.get("inv_pdf") else None,
                "piezimes": ss.akts_komentari,
            }

        g = glabatuve()
        akts_nos = faila_nosaukums(akta_dati_tagad)

        def _saglabat(jauns: bool) -> None:
            with st.spinner("Saglabā un sagatavo Excel aktu…"):
                ad = _akta_dati()
                kops = {"objekti": len(objekti), "platiba_ha": round(platiba_kopa, 2),
                        "zemes_vieniba": aktiva_zv, "datu_avots": "karte",
                        "nogabali": len(cirsmu_rindas)}
                if aprekins and aprekins.fin.apjomi:
                    kops.update(m3=aprekins.fin.kopejais_m3, max_summa=aprekins.fin.max_iegades_summa,
                                cena_eur_m3=aprekins.fin.cena_eur_m3)
                nosaukums = " · ".join(x for x in (ad.nosaukums, aktiva_zv) if x) or "Karte"
                id_ = g.saglabat_priekvertejumu(
                    kadastrs=aktiva_zv, nosaukums=nosaukums, avots="karte", dati=_kartes_dati(),
                    kopsavilkums=kops, autors=lietotajs(),
                    pdf=ss.inv_pdf["baiti"] if (ss.get("inv_pdf") and inv is inv_pdf) else None,
                    pdf_nosaukums=ss.inv_pdf["nosaukums"] if (ss.get("inv_pdf") and inv is inv_pdf) else None,
                    id_=None if (jauns or not ielad) else ielad["id"])
                ss.pv_ielad_karte = {"id": id_, "nosaukums": nosaukums, "piezimes": ss.akts_komentari}
                try:
                    ss.karte_pedejais_eksports = g.pievienot_eksportu(faila_nosaukums(ad), _akta_excel(ad),
                                                                      lietotajs(), id_)
                except Exception as e:  # noqa: BLE001 — darbs saglabāts arī bez Excel
                    st.error(f"Darbs saglabāts, bet Excel aktu neizdevās sagatavot: {e}")
            st.toast(f"Saglabāts: {nosaukums}", icon=":material/save:")

        s1, s2, s3, s4 = st.columns([1.3, 1.3, 1, 1])
        if s1.button(":material/save: " + ("Saglabāt izmaiņas" if ielad else "Saglabāt"), type="primary",
                     use_container_width=True, disabled=g is None or not cirsmu_rindas,
                     help="Saglabā darbu (lapa Saglabātie) un Excel aktu nosūta uz tīkla mapi."):
            _saglabat(jauns=False)
        s2.download_button(":material/download: Excel akts", _akta_excel, file_name=akts_nos,
                           mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                           use_container_width=True, disabled=not cirsmu_rindas, on_click="ignore",
                           help=f"{akts_nos} — 1. lapa: provizoriskais akts ar MZP, 2. lapa: gala atskaite.")

        pdf_param = dict(nosaukums=akta_dati_tagad.nosaukums or (aktiva_zv or ""), autors=lietotajs(),
                         objekti=[o for o in objekti if ir_laukums(o)], robezas=nog_robezas,
                         piezimes=akta_dati_tagad.komentari)

        def _pdf() -> bytes:
            return priekvertejuma_pdf(aprekins.inv, aprekins.vertejumu_saraksts, aprekins.fin, **pdf_param)

        s3.download_button(":material/picture_as_pdf: PDF", _pdf, file_name=f"priekvertejums_{aktiva_zv or 'karte'}.pdf",
                           mime="application/pdf", use_container_width=True, on_click="ignore",
                           disabled=not (aprekins and aprekins.fin.apjomi))
        with s4.popover(":material/more_horiz: Vairāk", use_container_width=True):
            if ielad:
                st.button(":material/library_add: Saglabāt kā jaunu", use_container_width=True,
                          disabled=g is None or not cirsmu_rindas, on_click=_saglabat, args=(True,))
                if st.button(":material/close: Aizvērt saglabāto", use_container_width=True,
                             help="Turpmāk saglabāt kā jaunu darbu"):
                    ss.pop("pv_ielad_karte", None)
                    st.rerun()
            st.download_button(":material/download: Figūras KML", uz_kml(objekti), file_name="cirsmas.kml",
                               mime="application/vnd.google-earth.kml+xml", use_container_width=True,
                               disabled=not objekti, on_click="ignore")
            st.download_button(":material/download: Figūras GeoJSON",
                               json.dumps(uz_geojson(objekti), ensure_ascii=False, indent=1),
                               file_name="cirsmas.geojson", mime="application/geo+json",
                               use_container_width=True, disabled=not objekti, on_click="ignore")
        st.caption(_mapes_statuss(g))

st.divider()
st.caption("Kartes dati: LVM GEO brīvpieejas WMS (ortofoto, LiDAR veģetācijas augstums — LĢIA; "
           "mežaudžu plāns — VMD); zemes vienību robežas — VZD INSPIRE WFS (CC BY 4.0); nogabalu robežas "
           "un dati — VMD Meža valsts reģistra atvērtie dati (CC0). Platības rēķinātas LKS-92 / TM (EPSG:3059).")
