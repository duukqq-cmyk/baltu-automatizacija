"""Līgumi → Sagataves un rekvizīti: punktu teksti un varianti, uzņēmuma rekvizīti, pārstāvji.

Glabājas datubāzes iestatījumos (ar izmaiņu vēsturi), nevis repozitorijā.
"""
from __future__ import annotations

import copy
import os

import pandas as pd
import streamlit as st

from ligumu_gen.definicija import (
    ATSLEGA_DEFINICIJAS, ATSLEGA_REKVIZITI, LAUKU_APRAKSTI, NOKLUSETAS_DEFINICIJAS, NOSACIJUMI,
    TABULAS_KOLONNAS, definicija, no_tabulas, rekviziti, uz_tabulu,
)
from ligumu_gen.docx_gen import SAGATAVJU_MAPE
from views.kopigi import glabatuve, lietotajs


def _autors() -> str | None:
    try:
        if st.user.get("is_logged_in"):
            return st.user.get("email") or st.user.get("name")
    except Exception:  # noqa: BLE001
        pass
    return lietotajs()


def ieladet() -> tuple[dict, dict]:
    """(visas definīcijas {id: def}, rekvizīti) — no datubāzes vai noklusējumi. Kešots sesijā."""
    ss = st.session_state
    if "ligumi_def" not in ss:
        g = glabatuve()
        d = g.iestatijums(ATSLEGA_DEFINICIJAS) if g else None
        r = g.iestatijums(ATSLEGA_REKVIZITI) if g else None
        saglabatas = (d or {}).get("vertiba") or {}
        ss.ligumi_def = {k: definicija(saglabatas, k) for k in NOKLUSETAS_DEFINICIJAS}
        ss.ligumi_rekv = rekviziti((r or {}).get("vertiba"))
        ss.ligumi_def_meta = {k: (x or {}).get("mainits") and f"{x['mainits'][:16].replace('T', ' ')} · "
                              f"{x.get('autors') or '—'}" for k, x in (("def", d), ("rekv", r))}
    return ss.ligumi_def, ss.ligumi_rekv


def _saglabat(atslega: str, vertiba) -> bool:
    g = glabatuve()
    if not g:
        st.error("Datubāze nav pieejama — nevar saglabāt.")
        return False
    g.saglabat_iestatijumu(atslega, vertiba, _autors())
    for k in ("ligumi_def", "ligumi_rekv", "ligumi_def_meta"):
        st.session_state.pop(k, None)
    st.session_state.ligumi_red_v = st.session_state.get("ligumi_red_v", 0) + 1  # redaktori no jauna
    return True


def _rekvizitu_redaktors(rekv: dict) -> None:
    st.caption("Pircēja dati līgumā, aktā un izziņā. Bankas konts un pārstāvju pilnvaras glabājas "
               "tikai datubāzē (repozitorijs ir publisks).")
    with st.form("ligumi_rekv_forma"):
        k1, k2 = st.columns(2)
        jauns = dict(rekv)
        jauns["nosaukums"] = k1.text_input("Nosaukums", rekv.get("nosaukums", ""))
        jauns["reg_nr"] = k2.text_input("Reģistrācijas Nr.", rekv.get("reg_nr", ""))
        jauns["adrese"] = k1.text_input("Juridiskā adrese", rekv.get("adrese", ""))
        jauns["pvn"] = k2.text_input("PVN kods", rekv.get("pvn", ""))
        jauns["banka"] = k1.text_input("Banka (aktā)", rekv.get("banka", ""), placeholder="AS Swedbank")
        jauns["konts"] = k2.text_input("Konta Nr. (aktā)", rekv.get("konts", ""))
        jauns["izdevumi_proc"] = k1.number_input("Izdevumi IIN aprēķinam, %", 0.0, 100.0,
                                                 float(rekv.get("izdevumi_proc", 25)), 1.0)
        jauns["iin_proc"] = k2.number_input("IIN likme, %", 0.0, 100.0, float(rekv.get("iin_proc", 10)), 0.5)

        st.markdown("**Pircēja pārstāvji** — kurš paraksta līgumu")
        st.caption("Teksts līgumā seko pēc juridiskās adreses, piem.: *tās valdes locekļa Vārda Uzvārda "
                   "personā, kurš rīkojas uz statūtu pamata* vai *tās pilnvarotās … personā, kura rīkojas uz "
                   "ģenerālpilnvaras Nr. … pamata, ko … apliecinājusi zvērināta notāre …*")
        df = pd.DataFrame(rekv.get("parstavji") or [], columns=["nosaukums", "teksts", "paraksta_vards"])
        par = st.data_editor(
            df, num_rows="dynamic", hide_index=True, use_container_width=True, key=f"ligumi_parst_red_{st.session_state.get('ligumi_red_v', 0)}",
            column_config={
                "nosaukums": st.column_config.TextColumn("Nosaukums izvēlnē", width="small", required=True),
                "teksts": st.column_config.TextColumn("Teksts līgumā (pārstāvības pamats)", width="large"),
                "paraksta_vards": st.column_config.TextColumn("Vārds, uzvārds pie paraksta", width="small"),
            })
        cirtes = st.text_area("Cirtes veidi (katrs savā rindā) — izvēlne cirsmu tabulā",
                              "\n".join(rekv.get("cirtes_veidi") or []), height=180)
        if st.form_submit_button(":material/save: Saglabāt rekvizītus", type="primary"):
            jauns["parstavji"] = [{k: str(r.get(k) or "").strip() for k in ("nosaukums", "teksts", "paraksta_vards")}
                                  for r in par.to_dict("records") if str(r.get("nosaukums") or "").strip()]
            jauns["cirtes_veidi"] = [x.strip() for x in cirtes.splitlines() if x.strip()]
            if _saglabat(ATSLEGA_REKVIZITI, jauns):
                st.success("Rekvizīti saglabāti.")
                st.rerun()


def _punktu_redaktors(defin_id: str, visas: dict) -> None:
    defin = visas[defin_id]
    st.caption("Katra rinda ir viena punkta variants. Punkti līgumā seko tabulas secībā. Vairākas rindas ar "
               "vienu **Punkta** id = varianti, starp kuriem izvēlas, sagatavojot līgumu. **Nosacījums** — "
               "variants tiek izvēlēts automātiski (piem., e-paraksts / klātienē). Lai izņemtu punktu, dzēs "
               "tā rindas; lai pievienotu jaunu, ieraksti jaunu Punkta id. Garu tekstu ērtāk labot, divreiz "
               "uzklikšķinot uz šūnas.")
    with st.expander(":material/help: Lauki, ko var lietot tekstā"):
        st.markdown(
            "- `{Pārdevējs}` `{Pārdevēja}` `{Pārdevējam}` `{Pārdevēju}` — vairākiem pārdevējiem kļūst "
            "*Pārdevēji / Pārdevēju / Pārdevējiem / Pārdevējus*\n"
            "- `{no Pārdevēja}`, `{pret Pārdevēju}` — ar prievārdu (vairākiem: *no Pārdevējiem*)\n"
            "- `{atbildīgs|atbildīgi}` — pirmais vārds vienam pārdevējam, otrais vairākiem\n"
            "- `**teksts**` — treknrakstā\n")
        st.dataframe(pd.DataFrame([{"Lauks": "{" + k + "}", "Nozīme": v} for k, v in LAUKU_APRAKSTI.items()]),
                     hide_index=True, use_container_width=True)
    sadalas = [s["id"] for s in defin["sadalas"]]
    rindas = pd.DataFrame(uz_tabulu(defin), columns=TABULAS_KOLONNAS)
    red = st.data_editor(
        rindas, num_rows="dynamic", hide_index=True, use_container_width=True,
        key=f"ligumi_punkti_red_{defin_id}_{st.session_state.get('ligumi_red_v', 0)}",
        column_config={
            "Sadaļa": st.column_config.SelectboxColumn(options=sadalas, required=True, width="small"),
            "Punkts": st.column_config.TextColumn(required=True, width="small"),
            "Tips": st.column_config.SelectboxColumn(options=["parasts", "samaksa", "kontakti"], width="small",
                                                     help="samaksa — zem punkta automātiski 2.2.1., 2.2.2. …; "
                                                          "kontakti — pārstāvju rindas"),
            "Variants": st.column_config.TextColumn(width="small"),
            "Nosacījums": st.column_config.SelectboxColumn(options=list(NOSACIJUMI), width="small",
                                                           help="; ".join(f"{k} — {v}" for k, v in NOSACIJUMI.items())),
            "Teksts": st.column_config.TextColumn(width="large", required=True),
        })

    st.markdown("**Ievads, samaksas un kontaktu rindas**")
    jauns = no_tabulas(defin, red.to_dict("records"))
    for grupa, nosaukumi in (("ievads", {"pardevejs_viens": "Pārdevējs (viens)",
                                         "pardevejs_katrs": "Katrs pārdevējs (vairāki)",
                                         "pardeveji_beigas": "Beigas vairākiem pārdevējiem",
                                         "pircejs": "Pircējs"}),
                             ("samaksa", {"pardeveja_virsraksts": "Virsraksts katram pārdevējam (vairāki)",
                                          "rokas_nauda": "Rokas nauda (ja bija priekšlīgums)",
                                          "atlikums_pec_rokas": "Pārskaitījums pēc rokas naudas",
                                          "atlikums": "Pārskaitījums (bez priekšlīguma)",
                                          "iin": "IIN"}),
                             ("kontakti", {"pircejs": "Pircēja pārstāvis", "pardevejs": "Pārdevējs"})):
        with st.expander({"ievads": "Līguma puses", "samaksa": "Samaksas kārtības apakšpunkti (2.2.x.)",
                          "kontakti": "Kontaktpersonu rindas"}[grupa]):
            for atsl, nos in nosaukumi.items():
                jauns[grupa][atsl] = st.text_area(nos, defin[grupa].get(atsl, ""), height=90,
                                                  key=f"ligumi_{defin_id}_{grupa}_{atsl}_{st.session_state.get('ligumi_red_v', 0)}")

    k1, k2, _ = st.columns([1, 1, 2])
    if k1.button(":material/save: Saglabāt tekstus", type="primary", use_container_width=True):
        visas2 = copy.deepcopy(visas)
        visas2[defin_id] = jauns
        if _saglabat(ATSLEGA_DEFINICIJAS, visas2):
            st.success("Teksti saglabāti — jaunie līgumi tiks veidoti pēc tiem.")
            st.rerun()
    if k2.button(":material/restart_alt: Atjaunot sākotnējos", use_container_width=True,
                 help="Atjauno tekstus, kā tie bija Simonas paraugā (vēsture saglabājas)."):
        visas2 = copy.deepcopy(visas)
        visas2[defin_id] = copy.deepcopy(NOKLUSETAS_DEFINICIJAS[defin_id])
        if _saglabat(ATSLEGA_DEFINICIJAS, visas2):
            st.rerun()

    g = glabatuve()
    vest = g.iestatijuma_vesture(ATSLEGA_DEFINICIJAS, 10) if g else []
    if vest:
        with st.expander(":material/history: Izmaiņu vēsture"):
            st.dataframe(pd.DataFrame([{"Laiks": v["mainits"][:16].replace("T", " "), "Autors": v["autors"]}
                                       for v in vest]), hide_index=True, use_container_width=True)


def lapa() -> None:
    visas, rekv = ieladet()
    if glabatuve() is None:
        st.warning("Datubāze nav pieejama — rāda sākotnējos tekstus; izmaiņas nevarēs saglabāt.")
    meta = st.session_state.get("ligumi_def_meta") or {}
    cilnes = st.tabs([":material/article: Punktu teksti", ":material/badge: Rekvizīti un pārstāvji",
                      ":material/draft: Word sagatave"])
    with cilnes[0]:
        if meta.get("def"):
            st.caption(f"Pēdējās izmaiņas: {meta['def']}")
        ids = list(visas)
        defin_id = st.selectbox("Līguma veids", ids, format_func=lambda k: visas[k]["nosaukums"]) \
            if len(ids) > 1 else ids[0]
        _punktu_redaktors(defin_id, visas)
    with cilnes[1]:
        if meta.get("rekv"):
            st.caption(f"Pēdējās izmaiņas: {meta['rekv']}")
        _rekvizitu_redaktors(rekv)
    with cilnes[2]:
        st.caption("Word sagatave nosaka noformējumu (fonts, atkāpes, numerācija, tabulas, 2. pielikums). "
                   "Punktu teksti tajā ir {{marķieri}} — tos aizpilda no cilnes *Punktu teksti*.")
        for d in visas.values():
            cels = os.path.join(SAGATAVJU_MAPE, d["sagatave"])
            if os.path.exists(cels):
                with open(cels, "rb") as f:
                    st.download_button(f":material/download: {d['sagatave']}", f.read(), file_name=d["sagatave"])
