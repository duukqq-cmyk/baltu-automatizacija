"""Sadaļa "Cirsmas skice": cirsmas robeža (KML / KMZ / SHP / GeoJSON vai Kartes laukumi) -> A4 PDF skice
ar virsotņu koordinātu tabulu LKS-92 vai LKS-2020 sistēmā.

Viss šīs sadaļas darbs ir views/skice.py un skice/ — Kartes laukumus tikai nolasa (ss.karte_objekti),
pārējās sadaļas netiek mainītas. Stāvoklis: ss.sk_* atslēgas.
"""
from __future__ import annotations

import hashlib
import re
from datetime import date

import streamlit as st

from skice.eksports import koordinatas_csv, shp_zip
from skice.fons import PAMATI, VIRSU, fona_attels
from skice.geometrija import Iestatijumi, apstradat
from skice.ievade import nolasit_failus, no_kartes_objektiem
from skice.koordinatas import IZVADES_KS, KS
from skice.lapa import APLIECINAJUMS, FORMAS_LAUKI, ha, izkartot, zimet
from skice.pdf import uz_pdf
from skice.svg import uz_svg

ss = st.session_state

VMD = {   # VMD teritoriālais iedalījums kopš 2024. gada 1. aprīļa (5 virsmežniecības, 26 mežniecības)
    "Kurzemes": ["Grobiņas", "Kuldīgas", "Saldus", "Talsu", "Ventspils"],
    "Centra": ["Bauskas", "Dobeles", "Inčukalna", "Ogres", "Tukuma"],
    "Vidzemes": ["Cēsu", "Limbažu", "Madonas", "Smiltenes", "Valkas", "Valmieras"],
    "Austrumu": ["Alūksnes", "Balvu", "Gulbenes", "Ludzas", "Rēzeknes"],
    "Dienvidu": ["Aizkraukles", "Daugavpils", "Jēkabpils", "Krāslavas", "Preiļu"],
}
CIRTES = ["kailcirte pēc caurmēra", "kailcirte pēc vecuma", "izlases cirte pēc caurmēra", "izlases cirte pēc vecuma",
          "sanitārā kailcirte", "sanitārā izlases cirte", "rekonstruktīvā cirte", "kopšanas cirte", "ainavu cirte",
          "cita cirte"]
MANTOT = ("ipasums", "kad", "datums", "adrese", "virsm", "mezn", "cv", "piez", "cert")
KRASAS = {"#000000": "Melna", "#ff4b4b": "Sarkana"}
MEROGI = {"5000": "1:5000", "1000": "1:1000", "2000": "1:2000", "10000": "1:10000",
          "25000": "1:25000"}
VIENK = {0.0: "Nē", 0.5: "0,5 m pielaide", 1.0: "1 m pielaide", 2.0: "2 m pielaide", 5.0: "5 m pielaide"}
BEZ_FONA = "Bez fona"


# ------------------------------------------------------------------ stāvoklis

IEST_NOKL = {"ks": "92", "asis": "en", "merogs": "5000", "vienk": 0.0, "num": "cw", "krasa": "#000000",
             "kaimini": False, "josla": True, "fons": BEZ_FONA, "virsu": [], "intens": 100, "peleks": False}

# Stāvoklis: dati glabājas ne-logrīku atslēgās (sk_cirsmas, sk_formas, sk__iest, sk__izv), logrīku atslēgas
# (sk_w_*, sk_f_*, sk_izv_w) katrā palaidienā aizpilda no tām, bet atzvani ieraksta izmaiņas atpakaļ.
# Tā vērtības nepazūd, pārslēdzot lapas (Streamlit notīra neredzamu logrīku vērtības).


def _sakt() -> None:
    ss.setdefault("sk_cirsmas", [])
    ss.setdefault("sk_avoti", [])
    ss.setdefault("sk_formas", {})
    ss.setdefault("sk_pedeja", None)
    ss.setdefault("sk_paraksts", None)
    ss.setdefault("sk__izv", 0)
    iest = ss.setdefault("sk__iest", {})
    for k, v in IEST_NOKL.items():
        iest.setdefault(k, v)
    if iest["merogs"] not in MEROGI:             # vecās sesijas "auto"
        iest["merogs"] = "5000"


def _uz_logrikiem() -> None:
    """Saglabātās vērtības -> logrīku atslēgas (pirms logrīku zīmēšanas)."""
    for k, v in ss.sk__iest.items():
        ss[f"sk_w_{k}"] = v
    if ss.sk_cirsmas:
        if ss.sk__izv >= len(ss.sk_cirsmas):
            ss.sk__izv = 0
        ss.sk_izv_w = ss.sk__izv
        f = _forma(ss.sk_cirsmas[ss.sk__izv])
        for k in FORMAS_LAUKI:
            ss[f"sk_f_{k}"] = f[k] if k == "datums" else (f.get(k) or (None if k in ("virsm", "mezn", "cv") else ""))


def _iest_mainits(k: str) -> None:
    v = ss[f"sk_w_{k}"]
    if v is None and k in ("ks", "asis"):          # segmentu izvēlē nevar "atvēlēties" no visām
        return
    ss.sk__iest[k] = v


def _jauna_forma(c) -> dict:
    p = ss.sk_pedeja
    f = {k: (p[k] if p else "") for k in MANTOT}
    if not p:
        f["datums"], f["cert"] = date.today(), APLIECINAJUMS
    f["kv"], f["nog"] = c.info.get("kv", ""), c.info.get("nog", "")
    if c.info.get("kad"):
        f["kad"] = c.info["kad"]
    if c.info.get("ipasums"):
        f["ipasums"] = c.info["ipasums"]
    return f


def _forma(c) -> dict:
    if c.id not in ss.sk_formas:
        ss.sk_formas[c.id] = _jauna_forma(c)
        ss.sk_pedeja = dict(ss.sk_formas[c.id])
    return ss.sk_formas[c.id]


def _forma_skatam(c) -> dict:
    """Forma eksportam / visu PDF: neatvērtām cirsmām — mantotā (netiek saglabāta, lai mantošana strādā)."""
    return ss.sk_formas.get(c.id) or _jauna_forma(c)


def _izv_mainita() -> None:
    ss.sk__izv = ss.sk_izv_w
    ss.sk_pedeja = dict(_forma(ss.sk_cirsmas[ss.sk__izv]))


def _saglabat_lauku(k: str) -> None:
    f = _forma(ss.sk_cirsmas[ss.sk__izv])
    v = ss[f"sk_f_{k}"]
    f[k] = v if k == "datums" else (v or "")
    if k == "mezn" and v and not f.get("virsm"):    # mežniecība -> virsmežniecība
        v0 = v.split()[0]
        virs = next((vm for vm, m in VMD.items() if v0 in m), None)
        if virs:
            f["virsm"] = f"{virs} virsmežniecība"
    ss.sk_pedeja = dict(f)


def _jaunas_cirsmas(cirsmas, avoti) -> None:
    ss.sk_cirsmas, ss.sk_avoti, ss.sk_formas, ss.sk_pedeja, ss.sk__izv = cirsmas, avoti, {}, None, 0
    ss.pop("sk_visas_pdf", None)


def _no_kartes() -> None:
    _jaunas_cirsmas(no_kartes_objektiem(ss.get("karte_objekti") or []), [])


def _vienkarsot_2m() -> None:
    ss.sk__iest["vienk"] = 2.0


def _iestatijumi() -> Iestatijumi:
    i = ss.sk__iest
    return Iestatijumi(ks=i["ks"], asis=i["asis"], merogs=i["merogs"], vienkarsot=float(i["vienk"]),
                       numeracija=i["num"], krasa=i["krasa"], kaimini=i["kaimini"], merogjosla=i["josla"])


@st.cache_data(show_spinner=False, ttl=3600, max_entries=64)
def _fons(bbox, ks, w_mm, h_mm, pamats, virsu, intens, peleks):
    return fona_attels(bbox, ks, w_mm, h_mm, pamats, virsu, intens, peleks)


def _fona_iestatijumi() -> tuple:
    i = ss.sk__iest
    return (None if i["fons"] == BEZ_FONA else i["fons"]), tuple(i["virsu"] or ()), int(i["intens"]), bool(i["peleks"])


def _lapas(c, iest: Iestatijumi, forma: dict, ar_fonu: bool = True):
    """(izkārtojums, lapas, fona kļūda vai None)."""
    L = izkartot(c, forma, iest)
    pamats, virsu, intens, peleks = _fona_iestatijumi()
    fons, kluda = None, None
    if ar_fonu and (pamats or virsu):
        x0, y0, x1, y1 = L.karte
        bbox = tuple(round(v, 1) for v in L.kartes_bbox())
        try:
            fons = _fons(bbox, iest.ks, x1 - x0, y1 - y0, pamats, virsu, intens, peleks)
        except Exception as e:  # noqa: BLE001 — skice bez fona, kļūdu parāda
            kluda = str(e)
    return L, zimet(L, fons, ss.sk_cirsmas), kluda


def _nosaukums(c) -> str:
    f = ss.sk_formas.get(c.id) or c.info
    kvn = " ".join(filter(None, [f"{f.get('kv')}. kv." if f.get("kv") else "", f"{f.get('nog')}. nog." if f.get("nog") else ""]))
    return c.nosaukums or kvn or f"Cirsma {c.id + 1}"


def _faila_vards(f: dict, visas: bool = False) -> str:
    drosi = lambda s: re.sub(r"[^\w .-]+", "_", str(s)).strip().replace(" ", "_")  # noqa: E731
    d = [drosi(f.get("ipasums")) if f.get("ipasums") else "", f"kv{drosi(f['kv'])}" if f.get("kv") else "",
         f"nog{drosi(str(f['nog']).replace(' ', ''))}" if f.get("nog") else ""]
    return ("Cirsmu_skices" if visas else "Cirsmas_skice") + "".join("_" + x for x in d if x)


# ------------------------------------------------------------------ lapa

_sakt()
st.title(":material/draw: Cirsmas skice")
st.caption("Cirsmas robeža no KML, KMZ, SHP (ZIP vai .shp + .dbf + .prj) vai GeoJSON — skice ar virsotņu "
           "koordinātu tabulu PDF formātā.")
# tukšā stāvokļa paziņojums vienā līmenī un augstumā ar failu lauku
st.markdown("""<style>
.st-key-sk_tukss [data-testid="stAlertContainer"] {min-height: 68px; display: flex; align-items: center;}
</style>""", unsafe_allow_html=True)

kreisa, laba = st.columns([1, 1.3], gap="large")

with kreisa:
    faili = st.file_uploader("Cirsmas robeža", label_visibility="collapsed", accept_multiple_files=True,
                             type=["kml", "kmz", "zip", "shp", "shx", "dbf", "prj", "cpg", "geojson", "json"], key="sk_faili")
    if faili:
        paraksts = hashlib.sha1("|".join(f"{f.name}:{f.size}" for f in faili).encode()).hexdigest()
        if paraksts != ss.sk_paraksts:
            ss.sk_paraksts = paraksts
            try:
                _jaunas_cirsmas(*nolasit_failus([(f.name, f.getvalue()) for f in faili]))
            except Exception as e:  # noqa: BLE001
                _jaunas_cirsmas([], [])
                st.error(f"Failus neizdevās nolasīt: {e}", icon=":material/error:")
    _uz_logrikiem()
    kartes = [o for o in (ss.get("karte_objekti") or []) if (o.get("geometry") or {}).get("type") in ("Polygon", "MultiPolygon")]
    if kartes:
        st.button(f"Ņemt laukumus no Kartes ({len(kartes)})", icon=":material/map:", on_click=_no_kartes)
    for a in ss.sk_avoti:
        if a.kluda:
            st.caption(f":material/error: **{a.nosaukums}** — {a.kluda}")
        else:
            st.caption(f":material/check: **{a.nosaukums}** · {KS.get(a.ks, a.ks)}{' (pēc koordinātām)' if a.minets else ''}"
                       f" · {a.skaits} {'cirsma' if a.skaits == 1 else 'cirsmas'}")
    if any(a.minets for a in ss.sk_avoti):
        st.caption("Failam nav .prj — koordinātu sistēma noteikta pēc koordinātu vērtībām (pieņemta LKS-92).")

    if ss.sk_cirsmas:
        iest = _iestatijumi()
        if len(ss.sk_cirsmas) > 1:
            st.selectbox(f"Cirsma ({len(ss.sk_cirsmas)} kopā)", list(range(len(ss.sk_cirsmas))), key="sk_izv_w",
                         on_change=_izv_mainita,
                         format_func=lambda i: f"{i + 1}. {_nosaukums(ss.sk_cirsmas[i])} · "
                                               f"{ha(apstradat(ss.sk_cirsmas[i], iest).platiba_ha)} ha")
        cb = lambda k: {"on_change": _saglabat_lauku, "args": (k,), "key": f"sk_f_{k}"}  # noqa: E731
        with st.container(border=True):
            st.markdown("**Skices dati**")
            st.text_input("Īpašuma nosaukums", placeholder="piem. DEMES", **cb("ipasums"))
            k1, k2 = st.columns(2)
            k1.text_input("Kadastra apzīmējums", placeholder="11 cipari", **cb("kad"))
            k2.date_input("Datums", format="DD.MM.YYYY", **cb("datums"))
            st.text_input("Novads, pagasts (virsraksta rinda)", placeholder="piem. Dienvidkurzemes novada Rucavas pagasta",
                          **cb("adrese"))
            k1, k2 = st.columns(2)
            virs = [f"{v} virsmežniecība" for v in VMD]
            cur = ss.get("sk_f_virsm")
            k1.selectbox("Virsmežniecība", virs + ([cur] if cur and cur not in virs else []), index=None,
                         placeholder="izvēlies vai ieraksti", accept_new_options=True, **cb("virsm"))
            vm = next((v for v in VMD if (ss.get("sk_f_virsm") or "").startswith(v)), None)
            mez = [f"{m} mežniecība" for m in (VMD[vm] if vm else [m for l in VMD.values() for m in l])]
            cur = ss.get("sk_f_mezn")
            k2.selectbox("Mežniecība", mez + ([cur] if cur and cur not in mez else []), index=None,
                         placeholder="izvēlies vai ieraksti", accept_new_options=True, **cb("mezn"))
            k1, k2 = st.columns(2)
            k1.text_input("Kvartāls", **cb("kv"))
            k2.text_input("Nogabals", placeholder="piem. 5 vai 5, 6", **cb("nog"))
            cur = ss.get("sk_f_cv")
            st.selectbox("Cirtes veids", CIRTES + ([cur] if cur and cur not in CIRTES else []), index=None,
                         placeholder="izvēlies vai ieraksti", accept_new_options=True, **cb("cv"))
            st.text_input("Piezīmes", placeholder="piem. Uzmērīšana veikta ar GPS …", **cb("piez"))
            st.text_area("Apliecinājuma teksts", height=90, **cb("cert"))
            if len(ss.sk_cirsmas) > 1:
                st.caption("Nākamās cirsmas manto šos laukus; kvartālu, nogabalu un kadastru ņem no faila, ja tie tur ir.")

        with st.expander(":material/tune: Iestatījumi", expanded=True):
            st.segmented_control("Koordinātu sistēma skicē", list(IZVADES_KS), format_func=IZVADES_KS.get, key="sk_w_ks", on_change=_iest_mainits, args=("ks",))
            st.segmented_control("Kolonnas tabulā", ["en", "ne"], key="sk_w_asis", on_change=_iest_mainits, args=("asis",),
                                 format_func={"en": "X = austrumi, Y = ziemeļi", "ne": "X = ziemeļi, Y = austrumi"}.get)
            k1, k2 = st.columns(2)
            k1.selectbox("Mērogs", list(MEROGI), format_func=MEROGI.get, key="sk_w_merogs", on_change=_iest_mainits, args=("merogs",),
                         help="Iesniegšanai — 1:5000. Citu mērogu izvēlies, ja skice vajadzīga savām vajadzībām.")
            k2.selectbox("Vienkāršot kontūru", list(VIENK), format_func=VIENK.get, key="sk_w_vienk", on_change=_iest_mainits, args=("vienk",),
                         help="GPS trasēm: atmet virsotnes, kas no taisnes atšķiras mazāk par pielaidi.")
            k1, k2 = st.columns(2)
            k1.selectbox("Virsotņu numerācija", ["cw", "fails"], key="sk_w_num", on_change=_iest_mainits, args=("num",),
                         format_func={"cw": "Pulksteņrādītāja virzienā no ZR", "fails": "Kā failā"}.get)
            k2.selectbox("Robežas krāsa", list(KRASAS), format_func=KRASAS.get, key="sk_w_krasa", on_change=_iest_mainits, args=("krasa",))
            st.toggle("Pārējās cirsmas pelēkā krāsā", key="sk_w_kaimini", on_change=_iest_mainits, args=("kaimini",))
            st.toggle("Lineārais mērogs zem kartes", key="sk_w_josla", on_change=_iest_mainits, args=("josla",))

        with st.expander(":material/layers: Fona karte"):
            st.selectbox("Fons", [BEZ_FONA, *PAMATI], key="sk_w_fons", on_change=_iest_mainits, args=("fons",))
            st.pills("Virsū", list(VIRSU), selection_mode="multi", key="sk_w_virsu", on_change=_iest_mainits, args=("virsu",))
            st.slider("Fona intensitāte, %", 20, 100, step=5, key="sk_w_intens", on_change=_iest_mainits, args=("intens",))
            st.toggle("Pelēktoņos", key="sk_w_peleks", on_change=_iest_mainits, args=("peleks",))
            st.caption("LVM GEO slāņi (tie paši, kas Kartē).")

with laba:
    if not ss.sk_cirsmas:
        with st.container(key="sk_tukss"):
            st.info("Ievelc failu ar cirsmas robežu — skice parādīsies šeit.", icon=":material/draw:")
        st.stop()
    iest = _iestatijumi()
    c = ss.sk_cirsmas[ss.sk__izv]
    f = _forma(c)
    with st.spinner("Veido skici…"):
        L, lapas, fona_kluda = _lapas(c, iest, f)
    g = L.g
    virs = f"{len(g.virsotnes)}" + (f" (no {g.virsotnes0})" if g.virsotnes0 != len(g.virsotnes) else "")
    st.markdown(f"#### {ha(g.platiba_ha)} ha &nbsp;·&nbsp; 1:{L.merogs} &nbsp;·&nbsp; {virs} virsotnes &nbsp;·&nbsp; "
                f"{IZVADES_KS[iest.ks]}")
    br = list(L.bridinajumi) + ([f"Fona karte: {fona_kluda}"] if fona_kluda else [])
    if br:
        st.warning("\n".join(f"- {b}" for b in br), icon=":material/warning:")
        if iest.vienkarsot == 0 and len(g.virsotnes) > 60:
            st.button("Vienkāršot ar 2 m pielaidi", icon=":material/timeline:", on_click=_vienkarsot_2m)

    vards = _faila_vards(f)
    virsraksts = "Cirsmas skice " + " ".join(filter(None, [f.get("ipasums"), f"{f['kv']}. kv." if f.get("kv") else "",
                                                            f"{f['nog']}. nog." if f.get("nog") else ""]))
    k1, k2, k3, k4 = st.columns([1.2, 1.5, 0.7, 0.7], vertical_alignment="bottom")
    k1.download_button(":material/picture_as_pdf: PDF", uz_pdf(lapas, virsraksts), file_name=vards + ".pdf",
                       mime="application/pdf", type="primary", width="stretch")
    n = len(ss.sk_cirsmas)
    if n > 1:
        visu_atsl = (iest, _fona_iestatijumi(), repr([_forma_skatam(ci) for ci in ss.sk_cirsmas]))
        if ss.get("sk_visas_pdf") and ss.sk_visas_pdf[0] == visu_atsl:
            k2.download_button(f":material/download: Visas ({n}) vienā PDF", ss.sk_visas_pdf[1],
                               file_name=_faila_vards(_forma_skatam(ss.sk_cirsmas[0]), True) + ".pdf", mime="application/pdf",
                               width="stretch")
        elif k2.button(f":material/picture_as_pdf: Visas ({n}) vienā PDF", width="stretch"):
            visas, kludas = [], set()
            prog = st.progress(0.0, "Veido skices…")
            for i, ci in enumerate(ss.sk_cirsmas):
                _, lp, kl = _lapas(ci, iest, _forma_skatam(ci))
                visas += lp
                if kl:
                    kludas.add(kl)
                prog.progress((i + 1) / n, f"Veido skices… {i + 1}/{n}")
            prog.empty()
            ss.sk_visas_pdf = (visu_atsl, uz_pdf(visas, "Cirsmu skices"))
            if kludas:
                st.warning("Fona karte: " + "; ".join(kludas), icon=":material/warning:")
            st.rerun()
    sfx = "LKS2020" if iest.ks == "20" else "LKS92"
    rindas = []
    for i, ci in enumerate(ss.sk_cirsmas):
        gi, fi = apstradat(ci, iest), _forma_skatam(ci)
        rindas.append((gi, {"NR": i + 1, "IPASUMS": fi.get("ipasums"), "KAD_APZ": fi.get("kad"), "KVARTALS": fi.get("kv"),
                            "NOGABALS": fi.get("nog"), "PLATIBA_HA": gi.platiba_ha, "CIRTES_V": fi.get("cv"),
                            "VIRSOTNES": len(gi.virsotnes), "DATUMS": str(fi.get("datums") or "")}))
    k3.download_button("SHP", shp_zip(rindas, iest.ks, f"cirsmas_{sfx}"), file_name=f"Cirsmas_{sfx}_SHP.zip",
                       mime="application/zip", help="Visas cirsmas kā SHP slānis izvēlētajā koordinātu sistēmā",
                       width="stretch")
    k4.download_button("CSV", koordinatas_csv(g, iest), file_name=vards.replace("Cirsmas_skice", "Koordinatas") + ".csv",
                       mime="text/csv", help="Šīs cirsmas virsotņu koordinātas", width="stretch")

    with st.container(border=True):
        st.image(uz_svg(lapas[0]), width="stretch")
    if len(lapas) > 1:
        with st.expander(f"Koordinātu tabulas turpinājums ({len(lapas) - 1} lapa{'s' if len(lapas) > 2 else ''})"):
            for lp in lapas[1:]:
                st.image(uz_svg(lp), width="stretch")
    st.caption("Drukājot PDF, izvēlies „Faktiskais izmērs / 100 %”, lai mērogs būtu precīzs.")
