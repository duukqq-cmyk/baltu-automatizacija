"""Līgumi → Sagatavot līgumu: forma -> Word līgums (+2. pielikums), iepirkuma akts un izziņa.

Personas dati (vārdi, personas kodi, konti) netiek saglabāti serverī — tikai šīs sesijas laikā;
melnrakstu var lejupielādēt kā failu un vēlāk atvērt no jauna.
"""
from __future__ import annotations

import json
from datetime import date, datetime

import pandas as pd
import streamlit as st

from ligumu_gen import generet_paketi, pdf_pieejams, uz_pdf, zip_arhivs
from ligumu_gen import teksts as T
from ligumu_gen.definicija import LAUKU_APRAKSTI
from ligumu_gen.modelis import (
    Apliecinajums, CirsmasRinda, LigumaDati, Pardevejs, bridinajumi, izveletais_variants, sagatavot,
)
from views.ligumi_sagataves import ieladet, word_sagatave

ss = st.session_state
AUTO = "Automātiski"

PARD_KOL = {"Vārds, uzvārds": "", "Personas kods": "", "Dzīvesvietas adrese": "", "Tālrunis": "",
            "E-pasts": "", "Banka": "", "Konta Nr.": "", "Summa EUR": None, "Rokas nauda EUR": None,
            "Ietur IIN": True, "Akta Nr.": ""}
APL_KOL = {"Apliecinājuma Nr.": "", "Izdots": None, "Derīgs līdz": None}
CIRS_KOL = {"Zemes vienības kad. apz.": "", "Kvartāls": "", "Nogabals": "", "Cirtes veids": "",
            "Platība, ha": None, "Apliecinājuma Nr.": ""}
TABULAS = {"lgt_pardeveji": PARD_KOL, "lgt_apl": APL_KOL, "lgt_cirsmas": CIRS_KOL}


# --- sesijas stāvoklis -------------------------------------------------------------
def _paturet_stavokli() -> None:
    """Formas lauki paliek, pārslēdzot lapas (Streamlit citādi notīra neredzamu logrīku vērtības)."""
    for k in list(ss.keys()):
        if isinstance(k, str) and k.startswith("lg_"):
            ss[k] = ss[k]


def _dat(x) -> date | None:
    if isinstance(x, datetime):
        return x.date()
    if isinstance(x, date):
        return x
    if isinstance(x, str) and len(x) >= 10:
        try:
            return date.fromisoformat(x[:10])
        except ValueError:
            return None
    return None


def _num(x) -> float | None:
    try:
        if x is None or (isinstance(x, float) and pd.isna(x)) or str(x).strip() == "":
            return None
        return float(str(x).replace(",", ".").replace(" ", ""))
    except ValueError:
        return None


def _s(x) -> str:
    return "" if x is None or (isinstance(x, float) and pd.isna(x)) else str(x).strip()


def _apvienot(nos: str, key: str) -> None:
    izm = ss[key]
    kol = TABULAS[nos]
    rindas = [dict(r) for r in ss[nos]]
    for i, c in izm.get("edited_rows", {}).items():
        rindas[int(i)].update(c)
    for i in sorted(izm.get("deleted_rows", []), reverse=True):
        rindas.pop(int(i))
    for r in izm.get("added_rows", []):
        rindas.append({**kol, **r})
    ss[nos] = rindas
    ss[f"{nos}_v"] = ss.get(f"{nos}_v", 0) + 1


def _tabula(nos: str, column_config: dict, column_order: list | None = None, **kw) -> list[dict]:
    kol = TABULAS[nos]
    ss.setdefault(nos, [dict(kol)])
    key = f"lged_{nos}_{ss.get(f'{nos}_v', 0)}"
    df = pd.DataFrame(ss[nos], columns=list(kol))
    for k in ("Izdots", "Derīgs līdz"):
        if k in df:
            df[k] = df[k].map(_dat)
    st.data_editor(df, key=key, on_change=_apvienot, args=(nos, key), num_rows="dynamic", hide_index=True,
                   use_container_width=True, column_config=column_config, column_order=column_order, **kw)
    return ss[nos]


# --- formas dati -> LigumaDati --------------------------------------------------------
def _dati(defin: dict) -> LigumaDati:
    pard = [Pardevejs(vards=_s(r["Vārds, uzvārds"]), personas_kods=_s(r["Personas kods"]),
                      adrese=_s(r["Dzīvesvietas adrese"]), talrunis=_s(r["Tālrunis"]), epasts=_s(r["E-pasts"]),
                      banka=_s(r["Banka"]), konts=_s(r["Konta Nr."]).replace(" ", ""),
                      summa=_num(r["Summa EUR"]), rokas_nauda=_num(r["Rokas nauda EUR"]) or 0.0,
                      ietur_iin=bool(r["Ietur IIN"]) if r["Ietur IIN"] is not None else True,
                      akta_nr=_s(r["Akta Nr."]))
            for r in ss.get("lgt_pardeveji", [])]
    pard = [p for p in pard if any([p.vards, p.personas_kods, p.adrese, p.konts, p.summa])] or [Pardevejs()]
    apl = [Apliecinajums(_s(r["Apliecinājuma Nr."]), _dat(r["Izdots"]), _dat(r["Derīgs līdz"]))
           for r in ss.get("lgt_apl", []) if _s(r["Apliecinājuma Nr."]) or _dat(r["Izdots"])]
    cirs = [CirsmasRinda(_s(r["Zemes vienības kad. apz."]), _s(r["Kvartāls"]), _s(r["Nogabals"]),
                         _s(r["Cirtes veids"]), _num(r["Platība, ha"]), _s(r["Apliecinājuma Nr."]))
            for r in ss.get("lgt_cirsmas", [])]
    cirs = [c for c in cirs if any([c.kadastrs, c.kvartals, c.nogabals, c.cirte, c.platiba])]

    varianti, izslegti, labojumi = {}, [], {}
    for s in defin["sadalas"]:
        for p in s["punkti"]:
            pid = p["id"]
            if not ss.get(f"lg_iek_{pid}", True):
                izslegti.append(pid)
            v = ss.get(f"lg_var_{pid}")
            if v and v != AUTO:
                varianti[pid] = v
            if ss.get(f"lg_labot_{pid}") and ss.get(f"lg_lab_{pid}", "").strip():
                labojumi[pid] = ss[f"lg_lab_{pid}"]
    papildu = {s["id"]: [x.strip() for x in ss.get(f"lg_pap_{s['id']}", "").split("\n\n") if x.strip()]
               for s in defin["sadalas"]}
    return LigumaDati(
        veids=defin["id"], e_paraksts=ss.get("lg_e_paraksts", True), datums=ss.get("lg_datums"),
        parstavis=ss.get("lg_parstavis", 0), parakstitaji=list(ss.get("lg_parakstitaji", [])),
        pardeveji=pard, ipasuma_nosaukums=ss.get("lg_ipasuma_nosaukums", "").strip(),
        pagasts=ss.get("lg_pagasts", "").strip(), novads=ss.get("lg_novads", "").strip(),
        kadastra_nr=ss.get("lg_kadastra_nr", "").strip(), zg_pagasts=ss.get("lg_zg_pagasts", "").strip(),
        zg_nodalijums=ss.get("lg_zg_nodalijums", "").strip(),
        virsmeznieciba=ss.get("lg_virsmeznieciba", "").strip(), nodala=ss.get("lg_nodala", "").strip(),
        apliecinajumi=apl or [Apliecinajums()], cirsmas=cirs, summa=ss.get("lg_summa") or None,
        prieksligums=ss.get("lg_prieksligums", False), prieksliguma_datums=ss.get("lg_prieksliguma_datums"),
        termins=int(ss.get("lg_termins", 10)), saskanojuma_dienas=int(ss.get("lg_saskanojuma_dienas", 10)),
        kontakts_vards=ss.get("lg_kontakts_vards", "").strip(),
        kontakts_talrunis=ss.get("lg_kontakts_talrunis", "").strip(),
        kontakts_epasts=ss.get("lg_kontakts_epasts", "").strip(),
        varianti=varianti, izslegti=izslegti, labojumi=labojumi, papildu=papildu)


# --- melnraksts (fails) ---------------------------------------------------------------
_VIENKARSIE = ["e_paraksts", "parstavis", "ipasuma_nosaukums", "pagasts", "novads", "kadastra_nr",
               "zg_pagasts", "zg_nodalijums", "virsmeznieciba", "nodala", "summa", "prieksligums", "termins",
               "saskanojuma_dienas", "kontakts_vards", "kontakts_talrunis", "kontakts_epasts"]


def _melnraksts_json(defin: dict) -> bytes:
    d = {"versija": 1, "veids": defin["id"],
         "lauki": {k: ss.get(f"lg_{k}") for k in _VIENKARSIE},
         "datumi": {k: (ss.get(f"lg_{k}").isoformat() if ss.get(f"lg_{k}") else None)
                    for k in ("datums", "prieksliguma_datums")},
         "parakstitaji": list(ss.get("lg_parakstitaji", [])),
         "tabulas": {n: [{k: (v.isoformat() if isinstance(v, date) else v) for k, v in r.items()}
                         for r in ss.get(n, [])] for n in TABULAS},
         "punkti": {k: ss[k] for k in ss.keys() if isinstance(k, str)
                    and k.startswith(("lg_iek_", "lg_var_", "lg_labot_", "lg_lab_", "lg_pap_"))}}
    return json.dumps(d, ensure_ascii=False, indent=1, default=str).encode("utf-8")


def _ielasit_melnrakstu() -> None:
    f = ss.get("lgu_melnraksts")
    if not f:
        return
    try:
        d = json.loads(f.getvalue().decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        ss.lg_kluda = "Neizdevās nolasīt melnraksta failu."
        return
    _notirit()
    for k, v in (d.get("lauki") or {}).items():
        if v is not None:
            ss[f"lg_{k}"] = v
    for k, v in (d.get("datumi") or {}).items():
        ss[f"lg_{k}"] = _dat(v)
    ss.lg_parakstitaji = d.get("parakstitaji") or []
    for n, rindas in (d.get("tabulas") or {}).items():
        if n in TABULAS:
            ss[n] = [{**TABULAS[n], **r} for r in rindas]
            ss[f"{n}_v"] = ss.get(f"{n}_v", 0) + 1
    for k, v in (d.get("punkti") or {}).items():
        ss[k] = v


def _notirit() -> None:
    for k in list(ss.keys()):
        if isinstance(k, str) and (k.startswith("lg_") or k in TABULAS or k == "lgr_faili"):
            del ss[k]
    for n in TABULAS:
        ss[f"{n}_v"] = ss.get(f"{n}_v", 0) + 1


# --- lapa --------------------------------------------------------------------------------
def _punktu_izvele(defin: dict, dati: LigumaDati) -> None:
    sag = sagatavot(defin, dati, ieladet()[1])
    st.caption("Katram punktam vari izvēlēties variantu, izlaist to vai labot tekstu tikai šim līgumam. "
               "Pastāvīgas izmaiņas tekstos — *Sagataves un rekvizīti*.")
    for sn, s in enumerate(defin["sadalas"], 1):
        st.markdown(f"**{sn}. {s['virsraksts']}**")
        gatavie = {p.id: p for p in sag.sadalas.get(s["id"], [])}
        for p in s["punkti"]:
            pid = p["id"]
            pk = gatavie.get(pid)
            k1, k2 = st.columns([1, 5])
            with k1:
                ss.setdefault(f"lg_iek_{pid}", True)
                st.checkbox("Iekļaut", key=f"lg_iek_{pid}",
                            disabled=pid == defin["sadalas"][0]["punkti"][0]["id"],
                            help="Izlaistu punktu nebūs līgumā; numerācija pārkārtojas.")
                if len(p["varianti"]) > 1:
                    auto = izveletais_variants(p, LigumaDati(e_paraksts=dati.e_paraksts,
                                                             prieksligums=dati.prieksligums))
                    st.selectbox("Variants", [AUTO] + [v["nosaukums"] for v in p["varianti"]], key=f"lg_var_{pid}",
                                 format_func=lambda x, a=auto: f"{AUTO} ({a['nosaukums']})" if x == AUTO else x)
                st.toggle("Labot", key=f"lg_labot_{pid}")
            with k2:
                if pk is None:
                    st.caption(f"~~{pid}~~ — izlaists")
                    continue
                if ss.get(f"lg_labot_{pid}"):
                    ss.setdefault(f"lg_lab_{pid}", pk.teksts)
                    st.text_area(f"{pk.numurs}. teksts šim līgumam", key=f"lg_lab_{pid}", height=120,
                                 help="Var lietot arī laukus, piem. {Pārdevējs}. **teksts** — treknrakstā.")
                else:
                    st.markdown(f"**{pk.numurs}.** {pk.teksts}")
                for nr, t in pk.apakspunkti:
                    st.markdown(f"&emsp;**{nr}** {t}")
                for t in pk.turpinajumi:
                    st.markdown(f"&emsp;{t}")
        st.text_area(f"Papildu punkti {sn}. sadaļas beigās (katru atdali ar tukšu rindu)",
                     key=f"lg_pap_{s['id']}", height=80)


def lapa() -> None:
    _paturet_stavokli()
    visas, rekv = ieladet()
    defin = visas["cirsmas_pirkums"]
    parst = rekv.get("parstavji") or []

    st.caption("Aizpildi formu — sistēma sagatavo Word līgumu (ar 2. pielikumu — pieņemšanas-nodošanas aktu), "
               "iepirkuma aktu un izziņu katram pārdevējam. Neaizpildītie lauki dokumentā paliek kā ________. "
               "Personas dati serverī netiek saglabāti.")
    with st.expander(":material/save: Melnraksts — saglabāt failā vai atvērt"):
        k1, k2, k3 = st.columns([2, 2, 1])
        k1.download_button(":material/download: Lejupielādēt melnrakstu (.json)", _melnraksts_json(defin),
                           file_name=f"ligums_{(ss.get('lg_ipasuma_nosaukums') or 'melnraksts').strip()}.json",
                           mime="application/json", use_container_width=True)
        k2.file_uploader("Atvērt melnrakstu", type="json", key="lgu_melnraksts", on_change=_ielasit_melnrakstu,
                         label_visibility="collapsed")
        if k3.button(":material/delete_sweep: Notīrīt formu", use_container_width=True):
            _notirit()
            st.rerun()
        if ss.get("lg_kluda"):
            st.error(ss.pop("lg_kluda"))

    # 1. Līgums
    with st.container(border=True):
        st.markdown("#### :material/contract: Līgums")
        k1, k2, k3 = st.columns(3, vertical_alignment="bottom")
        k1.selectbox("Līguma veids", [defin["nosaukums"]], disabled=True,
                     help="Pārējos līguma veidus pievienosim pēc šī parauga.")
        ss.setdefault("lg_e_paraksts", True)
        k2.selectbox("Parakstīšana", [True, False], key="lg_e_paraksts",
                     format_func=lambda x: "E-paraksts" if x else "Klātienē (ar roku)")
        if not ss.lg_e_paraksts:
            ss.setdefault("lg_datums", date.today())
            k3.date_input("Līguma datums", key="lg_datums", format="DD.MM.YYYY")
        if parst:
            k1, k2 = st.columns(2, vertical_alignment="bottom")
            ss.setdefault("lg_parstavis", 0)
            if ss.lg_parstavis >= len(parst):
                ss.lg_parstavis = 0
            k1.selectbox("Pircēja pārstāvis līgumā", range(len(parst)), key="lg_parstavis",
                         format_func=lambda i: parst[i]["nosaukums"])
            ss.lg_parakstitaji = [i for i in ss.get("lg_parakstitaji", []) if i < len(parst)]
            k2.multiselect("Paraksta Pircēja vārdā", range(len(parst)), key="lg_parakstitaji",
                           format_func=lambda i: parst[i].get("paraksta_vards") or parst[i]["nosaukums"],
                           help="Tukšs — paraksta izvēlētais pārstāvis. Izvēlies, ja paraksta cits vai vairāki.")
        else:
            st.warning("Nav ievadīts neviens Pircēja pārstāvis — pievieno *Sagataves un rekvizīti → Rekvizīti*.")

    # 2. Pārdevēji
    with st.container(border=True):
        st.markdown("#### :material/person: Pārdevēji")
        st.caption("Viena rinda = viens pārdevējs. Ja pārdevēji ir vairāki, līgumā automātiski būs *Pārdevēji*, "
                   "summas katram un atsevišķs akts un izziņa katram.")
        kol = ["Vārds, uzvārds", "Personas kods", "Dzīvesvietas adrese", "Tālrunis", "E-pasts", "Banka", "Konta Nr."]
        if len(ss.get("lgt_pardeveji", [])) > 1:
            kol.append("Summa EUR")
        if ss.get("lg_prieksligums"):
            kol.append("Rokas nauda EUR")
        kol += ["Ietur IIN", "Akta Nr."]
        _tabula("lgt_pardeveji", {
            "Summa EUR": st.column_config.NumberColumn(format="%.2f", min_value=0, help="Šī pārdevēja daļa"),
            "Rokas nauda EUR": st.column_config.NumberColumn(format="%.2f", min_value=0),
            "Ietur IIN": st.column_config.CheckboxColumn(default=True, help="Fiziskai personai — jā"),
            "Akta Nr.": st.column_config.TextColumn(help="Iepirkuma akta Nr., piem. 15/26"),
            "Personas kods": st.column_config.TextColumn(help="000000-00000"),
        }, column_order=kol)

    # 3. Īpašums un cirsma
    with st.container(border=True):
        st.markdown("#### :material/forest: Nekustamais īpašums un cirsma")
        k1, k2, k3, k4 = st.columns(4, vertical_alignment="bottom")
        k1.text_input("Īpašuma nosaukums", key="lg_ipasuma_nosaukums", placeholder="Mežpurvi")
        k2.text_input("Pagasts", key="lg_pagasts", placeholder="bez vārda “pagasts”")
        k3.text_input("Novads", key="lg_novads", placeholder="bez vārda “novads”")
        k4.text_input("Kadastra Nr.", key="lg_kadastra_nr")
        k1, k2, k3, k4 = st.columns(4, vertical_alignment="bottom")
        k1.text_input("ZG pagasts", key="lg_zg_pagasts", placeholder=ss.get("lg_pagasts") or "= pagasts",
                      help="Zemesgrāmatas pagasts; tukšs — tas pats, kas īpašuma pagasts.")
        k2.text_input("ZG nodalījuma Nr.", key="lg_zg_nodalijums", help="Zemesgrāmatas nodalījuma Nr.")
        k3.text_input("Virsmežniecība", key="lg_virsmeznieciba", placeholder="bez vārda “virsmežniecība”")
        k4.text_input("Nodaļa", key="lg_nodala", help="Virsmežniecības nodaļa")
        st.markdown("**Ciršanas apliecinājumi**")
        apl = _tabula("lgt_apl", {
            "Izdots": st.column_config.DateColumn(format="DD.MM.YYYY"),
            "Derīgs līdz": st.column_config.DateColumn(format="DD.MM.YYYY"),
        })
        apl_nr = [_s(r["Apliecinājuma Nr."]) for r in apl if _s(r["Apliecinājuma Nr."])]
        st.markdown("**Cirsma** (tabula līguma 1.1. punktā un aktā)")
        _tabula("lgt_cirsmas", {
            "Cirtes veids": st.column_config.SelectboxColumn(options=rekv.get("cirtes_veidi") or []),
            "Platība, ha": st.column_config.NumberColumn(format="%.2f", min_value=0),
            "Apliecinājuma Nr.": st.column_config.SelectboxColumn(
                options=[""] + apl_nr, help="Kuram apliecinājumam pieder nogabals (aktā). Ja ir viens — var neaizpildīt."),
        })

    # 4. Samaksa
    with st.container(border=True):
        st.markdown("#### :material/euro: Pirkuma summa")
        k1, k2, k3, k4 = st.columns(4, vertical_alignment="bottom")
        for k, v in (("lg_summa", None), ("lg_termins", 10), ("lg_saskanojuma_dienas", 10),
                     ("lg_prieksliguma_datums", None)):
            ss.setdefault(k, v)
        k1.number_input("Pirkuma summa, EUR", min_value=0.0, step=100.0, format="%.2f", key="lg_summa")
        k2.number_input("Samaksas termiņš, d.d.", min_value=1, max_value=90, key="lg_termins",
                        help="Darba dienas pēc līguma noslēgšanas (2.2. punkts).")
        ss.setdefault("lg_prieksligums", False)
        k3.selectbox("Priekšlīgums", [False, True], key="lg_prieksligums",
                     format_func=lambda x: "Bija (rokas nauda)" if x else "Nebija")
        if ss.get("lg_prieksligums"):
            k4.date_input("Priekšlīguma datums", key="lg_prieksliguma_datums", format="DD.MM.YYYY")
            if len(ss.get("lgt_pardeveji", [])) <= 1:
                st.caption("Rokas naudu ieraksti pārdevēju tabulā (kolonna *Rokas nauda EUR*).")

    # 5. Citi
    with st.container(border=True):
        st.markdown("#### :material/handshake: Citi noteikumi un kontakti")
        k1, k2, k3, k4 = st.columns(4, vertical_alignment="bottom")
        k1.number_input("Saskaņojumi (3.6.), d.d.", min_value=1, max_value=90, key="lg_saskanojuma_dienas",
                        help="Darba dienas, kurās Pārdevējs iesniedz krautuvju/ceļu saskaņojumus (3.6. punkts).")
        try:
            if st.user.get("is_logged_in"):
                ss.setdefault("lg_kontakts_vards", st.user.get("name") or "")
                ss.setdefault("lg_kontakts_epasts", st.user.get("email") or "")
        except Exception:  # noqa: BLE001
            pass
        k2.text_input("Pircēja kontaktpersona", key="lg_kontakts_vards", help="3.17. punktā")
        k3.text_input("Kontaktpersonas tālrunis", key="lg_kontakts_talrunis")
        k4.text_input("Kontaktpersonas e-pasts", key="lg_kontakts_epasts")

    dati = _dati(defin)
    with st.expander(":material/format_list_numbered: Līguma punkti — varianti, izlaišana, labojumi un "
                     "priekšskatījums"):
        _punktu_izvele(defin, dati)
        dati = _dati(defin)

    # kopsavilkums un pārbaudes
    sag = sagatavot(defin, dati, rekv)
    if dati.summa or any(p.summa for p in dati.pardeveji):
        st.dataframe(pd.DataFrame([{
            "Pārdevējs": p.vards or "—", "Summa": T.eiro(m.summa), "Izdevumi": T.eiro(m.izdevumi),
            "IIN": T.eiro(m.iin), "Rokas nauda": T.eiro(m.rokas_nauda), "Pārskaitīt": T.eiro(m.atlikums),
        } for p, m in zip(dati.pardeveji, sag.maksajumi)]), hide_index=True, use_container_width=True)
    bridin = bridinajumi(dati, rekv)
    trukst = [LAUKU_APRAKSTI.get(x, x) for x in sag.trukst]
    if trukst:
        bridin.append("Neaizpildīts (dokumentā būs ________): " + ", ".join(trukst))
    for b in bridin:
        st.warning(b, icon=":material/warning:")

    k1, k2 = st.columns([1, 3])
    ar_pdf = k2.checkbox("Arī PDF", value=False, disabled=not pdf_pieejams(),
                         help="Vajag LibreOffice serverī." if not pdf_pieejams() else None)
    if k1.button(":material/description: Sagatavot dokumentus", type="primary", use_container_width=True):
        with st.spinner("Sagatavoju dokumentus…"):
            faili = generet_paketi(defin, dati, rekv, word_sagatave(defin["id"]))
            if ar_pdf:
                faili.update(uz_pdf(faili))
        ss.lgr_faili = faili
    faili = ss.get("lgr_faili")
    if faili:
        with st.container(border=True):
            st.markdown("**Gatavie dokumenti**")
            mime = {"docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    "pdf": "application/pdf"}
            ikonas = {"docx": "article", "xlsx": "table_chart", "pdf": "picture_as_pdf"}
            for nos, b in faili.items():
                ext = nos.rsplit(".", 1)[-1]
                st.download_button(f":material/{ikonas.get(ext, 'download')}: {nos}", b, file_name=nos,
                                   mime=mime.get(ext), key=f"lgr_{nos}")
            st.download_button(":material/folder_zip: Visi vienā ZIP", zip_arhivs(faili),
                               file_name=f"ligums_{(dati.ipasuma_nosaukums or 'dokumenti')}.zip",
                               mime="application/zip", type="primary", key="lgr_zip")
            st.caption("Pārbaudi dokumentu Word pirms parakstīšanas — dati jāsalīdzina ar zemesgrāmatu.")
