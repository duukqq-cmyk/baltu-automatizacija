"""Līgumi → Līgumu mape: saglabātie līgumi (melnraksti un sagatavotie), sagrupēti pēc īpašuma."""
from __future__ import annotations

from collections import defaultdict

import streamlit as st

from views.kopigi import glabatuve
from views.ligumi_sagatavosana import STATUSI, ielasit_dict

ss = st.session_state
VEIDI = {"cirsmas_pirkums": "Cirsmas pirkuma līgumi"}


def _atvert(id_: str) -> None:
    g = glabatuve()
    rec = g.ielasit_ligumu(id_) if g else None
    if not rec:
        ss.lgm_kluda = "Līgums nav atrasts."
        return
    ielasit_dict(rec["dati"])
    ss.lg_id, ss.lg_statuss = rec["id"], rec["statuss"]
    ss.ligumi_rezims = "sagatavot"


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
                k1, k2, k3, k4 = st.columns([4, 2, 1, 1], vertical_alignment="center")
                ikona = "task" if r["statuss"] == "sagatavots" else "edit_note"
                k1.markdown(f":material/{ikona}: **{r['nosaukums'] or '—'}**  \n"
                            f"<small>{STATUSI.get(r['statuss'], r['statuss'])} · mainīts {_laiks(r['mainits'])}"
                            f" · {r['autors'] or '—'}</small>", unsafe_allow_html=True)
                if ss.get("lg_id") == r["id"]:
                    k2.caption(":material/edit: atvērts formā")
                k3.button(":material/open_in_new: Atvērt", key=f"lgm_atv_{r['id']}", on_click=_atvert,
                          args=(r["id"],), use_container_width=True, type="primary")
                if ss.get("lgm_apstiprinat") == r["id"]:
                    k4.button(":material/delete_forever: Tiešām?", key=f"lgm_dz2_{r['id']}", on_click=_dzest,
                              args=(r["id"],), use_container_width=True)
                elif k4.button(":material/delete: Dzēst", key=f"lgm_dz_{r['id']}", use_container_width=True):
                    ss.lgm_apstiprinat = r["id"]
                    st.rerun()
