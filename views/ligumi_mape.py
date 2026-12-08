"""Līgumi → Līgumu mape: saglabātie līgumi (melnraksti un sagatavotie), sagrupēti pēc īpašuma."""
from __future__ import annotations

from collections import defaultdict

import streamlit as st

from ligumu_gen.definicija import NOKLUSETAS_DEFINICIJAS
from views.kopigi import glabatuve
from views.ligumi_sagatavosana import STATUSI, ielasit_dict

ss = st.session_state
VEIDI = {k: d.get("mape", d["nosaukums"]) for k, d in NOKLUSETAS_DEFINICIJAS.items()}


def _atvert(id_: str) -> None:
    g = glabatuve()
    rec = g.ielasit_ligumu(id_) if g else None
    if not rec:
        ss.lgm_kluda = "Līgums nav atrasts."
        return
    ielasit_dict(rec["dati"])
    ss.lg_id, ss.lg_statuss = rec["id"], rec["statuss"]
    ss.ligumi_rezims = "sagatavot"


def _uz_pirkuma_ligumu(id_: str) -> None:
    """Priekšlīguma dati -> jauns Cirsmas pirkuma līgums (rokas nauda kā samaksāta pēc priekšlīguma)."""
    _atvert(id_)
    if ss.get("ligumi_rezims") != "sagatavot":
        return
    ss.lg_prieksliguma_datums = None if ss.get("lg_e_paraksts", True) else ss.get("lg_datums")
    ss.lg_veids, ss.lg_prieksligums = "cirsmas_pirkums", True
    for k in ("lg_id", "lg_statuss", "lg_pielikumi", "lg_taksacija", "lg_datums"):
        ss.pop(k, None)


def _dzest(id_: str) -> None:
    g = glabatuve()
    if g:
        g.dzest_ligumu(id_)
    if ss.get("lg_id") == id_:
        ss.pop("lg_id", None)
    ss.pop("lgm_apstiprinat", None)


def _laiks(x: str | None) -> str:
    return (x or "")[:16].replace("T", " ")


def lapa() -> None:
    g = glabatuve()
    if g is None:
        st.warning("Datubāze nav pieejama — Līgumu mape nedarbojas.")
        return
    if ss.get("lgm_kluda"):
        st.error(ss.pop("lgm_kluda"))
    st.caption("Saglabātie līgumi — melnraksti un sagatavotie. Atver, lai turpinātu, labotu vai sagatavotu "
               "dokumentus no jauna. Līgums mapē nonāk, nospiežot *Saglabāt mapē* vai *Sagatavot dokumentus*.")
    meklet = st.text_input("Meklēt", placeholder="īpašuma nosaukums vai pārdevējs", label_visibility="collapsed")
    saraksts = g.ligumu_saraksts(meklet)
    if not saraksts:
        st.info(":material/folder_open: Mapē vēl nav neviena līguma." if not meklet else "Nekas netika atrasts.")
        return
    mapes: dict[tuple, list] = defaultdict(list)
    for r in saraksts:
        mapes[(r["veids"], r["ipasums"] or "Bez īpašuma nosaukuma")].append(r)
    for (veids, ipasums), ligumi in sorted(mapes.items(), key=lambda x: x[0][1].lower()):
        with st.expander(f":material/folder: {VEIDI.get(veids, veids)} – {ipasums}  ({len(ligumi)})",
                         expanded=bool(meklet)):
            for r in ligumi:
                k1, k2, k3, k4 = st.columns([4, 1.6, 1, 1], vertical_alignment="center")
                ikona = "task" if r["statuss"] == "sagatavots" else "edit_note"
                atverts = " · atvērts formā" if ss.get("lg_id") == r["id"] else ""
                k1.markdown(f":material/{ikona}: **{r['nosaukums'] or '—'}**  \n"
                            f"<small>{STATUSI.get(r['statuss'], r['statuss'])} · mainīts {_laiks(r['mainits'])}"
                            f" · {r['autors'] or '—'}{atverts}</small>", unsafe_allow_html=True)
                if r["veids"] == "cirsmas_prieksligums":
                    k2.button(":material/arrow_forward: Pirkuma līgums", key=f"lgm_pl_{r['id']}",
                              on_click=_uz_pirkuma_ligumu, args=(r["id"],), use_container_width=True,
                              help="Jauns Cirsmas pirkuma līgums ar šī priekšlīguma datiem")
                k3.button(":material/open_in_new: Atvērt", key=f"lgm_atv_{r['id']}", on_click=_atvert,
                          args=(r["id"],), use_container_width=True, type="primary")
                if ss.get("lgm_apstiprinat") == r["id"]:
                    k4.button(":material/delete_forever: Tiešām?", key=f"lgm_dz2_{r['id']}", on_click=_dzest,
                              args=(r["id"],), use_container_width=True)
                elif k4.button(":material/delete: Dzēst", key=f"lgm_dz_{r['id']}", use_container_width=True):
                    ss.lgm_apstiprinat = r["id"]
                    st.rerun()
