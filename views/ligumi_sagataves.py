"""Līgumi → Sagataves un rekvizīti: punktu teksti un varianti, uzņēmuma rekvizīti, pārstāvji.

Glabājas datubāzes iestatījumos (ar izmaiņu vēsturi), nevis repozitorijā.
"""
from __future__ import annotations

import base64
import copy
import os
from datetime import date

import pandas as pd
import streamlit as st

from ligumu_gen.definicija import (
    ATSLEGA_DEFINICIJAS, ATSLEGA_REKVIZITI, ATSLEGA_WORD, LAUKU_APRAKSTI, NOKLUSETAS_DEFINICIJAS, NOSACIJUMI,
    TABULAS_KOLONNAS, definicija, no_tabulas, rekviziti, uz_tabulu,
)
from ligumu_gen import generet_paketi
from ligumu_gen.docx_gen import SAGATAVJU_MAPE, parbaudit_sagatavi
from ligumu_gen.modelis import CirsmasRinda, LigumaDati, Pardevejs
from views.kopigi import glabatuve, lietotajs


def _autors() -> str | None:
    try:
        if st.user.get("is_logged_in"):
            return st.user.get("email") or st.user.get("name")
    except Exception:  # noqa: BLE001
        pass
    return lietotajs()


def word_sagatave(defin_id: str) -> bytes | None:
    """Augšupielādētā Word sagatave (ja ir), citādi None — tad lieto noklusēto no repozitorija."""
    ieladet()
    return (st.session_state.get("ligumi_word") or {}).get(defin_id)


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
        w = g.iestatijums(ATSLEGA_WORD) if g else None
        ss.ligumi_word = {k: base64.b64decode(v) for k, v in ((w or {}).get("vertiba") or {}).items() if v}
        ss.ligumi_def_meta = {k: (x or {}).get("mainits") and f"{x['mainits'][:16].replace('T', ' ')} · "
                              f"{x.get('autors') or '—'}" for k, x in (("def", d), ("rekv", r), ("word", w))}
    return ss.ligumi_def, ss.ligumi_rekv


def _saglabat(atslega: str, vertiba) -> bool:
    g = glabatuve()
    if not g:
        st.error("Datubāze nav pieejama — nevar saglabāt.")
        return False
    g.saglabat_iestatijumu(atslega, vertiba, _autors())
    for k in ("ligumi_def", "ligumi_rekv", "ligumi_def_meta", "ligumi_word"):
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
        st.markdown("**Aģenti** — Pircēja kontaktpersonas (līguma 3.17. punktā izvēlas no saraksta)")
        ag = st.data_editor(
            pd.DataFrame(rekv.get("agenti") or [], columns=["vards", "talrunis", "epasts"]), num_rows="dynamic",
            hide_index=True, use_container_width=True,
            key=f"ligumi_agenti_red_{st.session_state.get('ligumi_red_v', 0)}",
            column_config={"vards": st.column_config.TextColumn("Vārds, uzvārds", required=True),
                           "talrunis": st.column_config.TextColumn("Tālrunis"),
                           "epasts": st.column_config.TextColumn("E-pasts")})
        st.markdown("**VMD iesniegums meža inventarizācijai** (priekšlīgumam, ja taksācija jāpārtaisa)")
        k1, k2 = st.columns(2)
        jauns["iesniegums_epasts"] = k1.text_input("E-pasts iesniegumā", rekv.get("iesniegums_epasts", ""),
                                                   help="VMD atbildēm — iesnieguma īpašnieka tabulā")
        jauns["inventarizacijas_veicejs"] = k2.text_input("Meža inventarizācijas veicējs",
                                                          rekv.get("inventarizacijas_veicejs", ""))
        st.markdown("**Cirtes veidi** — izvēlne cirsmu tabulā (katrs savā rindā)")
        k1, k2 = st.columns(2)
        cirtes = k1.text_area("Pirkuma līgums", "\n".join(rekv.get("cirtes_veidi") or []), height=180)
        cirtes_p = k2.text_area("Priekšlīgums", "\n".join(rekv.get("cirtes_veidi_prieksligums") or []), height=180)
        if st.form_submit_button(":material/save: Saglabāt rekvizītus", type="primary"):
            jauns["parstavji"] = [{k: str(r.get(k) or "").strip() for k in ("nosaukums", "teksts", "paraksta_vards")}
                                  for r in par.to_dict("records") if str(r.get("nosaukums") or "").strip()]
            jauns["cirtes_veidi"] = [x.strip() for x in cirtes.splitlines() if x.strip()]
            jauns["cirtes_veidi_prieksligums"] = [x.strip() for x in cirtes_p.splitlines() if x.strip()]
            jauns["agenti"] = [{k: str(r.get(k) or "").strip() for k in ("vards", "talrunis", "epasts")}
                               for r in ag.to_dict("records") if str(r.get("vards") or "").strip()]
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
            "Tips": st.column_config.SelectboxColumn(options=["parasts", "apakspunkts", "samaksa", "maksajums",
                                                              "kontakti"], width="small",
                                                     help="apakspunkts — iepriekšējā punkta apakšpunkts (3.1.1.); "
                                                          "samaksa — zem punkta automātiski 2.2.1., 2.2.2. …; maksajums — "
                                                          "punkts katram pārdevējam ar viņa summu; kontakti — "
                                                          "pārstāvju rindas"),
            "Variants": st.column_config.TextColumn(width="small"),
            "Nosacījums": st.column_config.SelectboxColumn(options=list(NOSACIJUMI), width="small",
                                                           help="; ".join(f"{k} — {v}" for k, v in NOSACIJUMI.items())),
            "Teksts": st.column_config.TextColumn(width="large", required=True),
        })

    st.markdown("**Ievads, samaksas un kontaktu rindas**")
    jauns = no_tabulas(defin, red.to_dict("records"))
    nosaukumi = {
        "pardevejs_fiziska": "Pārdevējs — fiziska persona", "pardevejs_juridiska": "Pārdevējs — juridiska persona",
        "parstavis_fiziska": "Pilnvarotā persona (fiziskai personai)",
        "parstavis_juridiska": "Pārstāvis (juridiskai personai)", "pardevejs_beigas": "Beigas vienam pārdevējam",
        "pardeveji_beigas": "Beigas vairākiem pārdevējiem", "pircejs": "Pircējs",
        "pardeveja_virsraksts": "Virsraksts katram pārdevējam (vairāki)",
        "pardeveja_prefikss": "Pārdevēja vārds maksājuma punktā (vairāki)",
        "rokas_nauda": "Rokas nauda (ja bija priekšlīgums)", "atlikums_pec_rokas": "Pārskaitījums pēc rokas naudas",
        "atlikums": "Pārskaitījums (bez priekšlīguma)", "iin": "IIN",
        "pec_tabulas": "Piezīme aiz cirsmu tabulas (tukšs — nav piezīmes)",
    }
    virsraksti = {"ievads": "Līguma puses", "samaksa": "Samaksas teksti katram pārdevējam",
                  "kontakti": "Kontaktpersonu rindas", "teksti": "Citi teksti"}
    for grupa, gv in virsraksti.items():
        if not defin.get(grupa):
            continue
        with st.expander(gv):
            for atsl, teksts in defin[grupa].items():
                nos = {"pircejs": "Pircēja pārstāvis", "pardevejs": "Pārdevējs"}.get(atsl) if grupa == "kontakti" \
                    else nosaukumi.get(atsl, atsl)
                jauns[grupa][atsl] = st.text_area(nos or atsl, teksts, height=90,
                                                  key=f"ligumi_{defin_id}_{grupa}_{atsl}_"
                                                      f"{st.session_state.get('ligumi_red_v', 0)}")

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
        _word_cilne(visas, rekv, meta)


def _word_cilne(visas: dict, rekv: dict, meta: dict) -> None:
    st.caption("Word sagatave nosaka līguma noformējumu: fonti, atkāpes, galvene/kājene, logo, numerācija, "
               "tabulas un 2. pielikuma (akta) teksts. Punktu teksti tajā ir **{{marķieri}}** — tos aizpilda "
               "no cilnes *Punktu teksti*.")
    with st.expander(":material/help: Kā labot Word sagatavi"):
        st.markdown(
            "1. Lejupielādē pašreizējo sagatavi un atver to Word.\n"
            "2. Maini noformējumu vai nemainīgo tekstu (piem., 2. pielikumu, virsrakstus, galveni).\n"
            "3. **Neizdzēs rindkopas ar `{{…}}` marķieriem** — tajās ievieto līguma datus un punktus. "
            "Marķiera rindkopas formatējums (fonts, atkāpe, numerācija) tiek piemērots ievietotajam tekstam.\n"
            "4. Saglabā kā .docx un augšupielādē šeit. Sistēma pārbauda marķierus un uztaisa izmēģinājuma "
            "līgumu; ja kaut kas trūkst, sagatave netiek saglabāta.\n\n"
            "Svarīgākie marķieri: `{{puses_pardeveji}}`, `{{puses_pircejs}}`, `{{punkts:prieksmets:0}}`, "
            "`{{#punkti:prieksmets}}`, `{{#punkti:samaksa}}`, `{{#punkti:citi}}`, `{{#apakspunkts}}`, "
            "`{{#turpinajums}}`, `{{#rinda:cirsmas}}` (cirsmu tabulas rinda), `{{#paraksti}}`, "
            "`{{#akts_rekviziti}}`, `{{#rinda:akts}}`, `{{?e}}` (tikai e-parakstam).")
    for did, d in visas.items():
        st.markdown(f"**{d['nosaukums']}**")
        augsupladeta = word_sagatave(did)
        noklusetais_cels = os.path.join(SAGATAVJU_MAPE, d["sagatave"])
        with open(noklusetais_cels, "rb") as f:
            nokluseta = f.read()
        if augsupladeta:
            st.caption(f":material/check_circle: Lieto augšupielādēto sagatavi ({meta.get('word') or ''}).")
        else:
            st.caption("Lieto sākotnējo sagatavi (no Simonas parauga).")
        k1, k2, k3 = st.columns(3, vertical_alignment="bottom")
        k1.download_button(":material/download: Lejupielādēt pašreizējo", augsupladeta or nokluseta,
                           file_name=d["sagatave"], use_container_width=True, key=f"lgw_lej_{did}",
                           mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
        if augsupladeta:
            k2.download_button(":material/history: Lejupielādēt sākotnējo", nokluseta, file_name=d["sagatave"],
                               use_container_width=True, key=f"lgw_sak_{did}")
            if k3.button(":material/restart_alt: Atjaunot sākotnējo", use_container_width=True, key=f"lgw_atj_{did}"):
                jaunas = {k: base64.b64encode(v).decode() for k, v in (st.session_state.get("ligumi_word") or {}).items()
                          if k != did}
                if _saglabat(ATSLEGA_WORD, jaunas):
                    st.rerun()
        fails = st.file_uploader("Augšupielādēt jaunu Word sagatavi (.docx)", type="docx",
                                 key=f"lgw_aug_{did}_{st.session_state.get('ligumi_red_v', 0)}")
        if fails is not None:
            baiti = fails.getvalue()
            kludas = parbaudit_sagatavi(baiti, d)
            if not kludas:
                try:  # izmēģinājuma līgums ar parauga datiem
                    generet_paketi(d, LigumaDati(
                        pardeveji=[Pardevejs(vards="Pārbaude", summa=None)], summa=1000, datums=date.today(),
                        cirsmas=[CirsmasRinda("1", "1", "1", "Kailcirte", 1.0)]), rekv, baiti)
                except Exception as e:  # noqa: BLE001
                    kludas.append(f"Ar šo sagatavi neizdevās izveidot līgumu: {e}")
            if kludas:
                st.error("Sagatave netika saglabāta:\n\n" + "\n".join(f"- {k}" for k in kludas))
            elif st.button(f":material/save: Saglabāt „{fails.name}” kā sagatavi", type="primary",
                           key=f"lgw_sagl_{did}"):
                jaunas = {k: base64.b64encode(v).decode() for k, v in (st.session_state.get("ligumi_word") or {}).items()}
                jaunas[did] = base64.b64encode(baiti).decode()
                if _saglabat(ATSLEGA_WORD, jaunas):
                    st.success("Word sagatave saglabāta — jaunie līgumi tiks veidoti pēc tās.")
                    st.rerun()
            else:
                st.success("Sagatave ir derīga — vari saglabāt.")
