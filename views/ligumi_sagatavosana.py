"""Līgumi → Sagatavot līgumu: forma -> Word līgums (+1. pielikums apliecinājumi, 2. pielikums akts),
iepirkuma akts un izziņa.

Līgumu var saglabāt Līgumu mapē (datubāzē, pēc īpašuma) vai lejupielādēt kā melnraksta failu.
"""
from __future__ import annotations

import base64
import json
import uuid
from datetime import date, datetime

import pandas as pd
import streamlit as st

from ligumu_gen import generet_paketi, pdf_pieejams, uz_pdf, zip_arhivs
from ligumu_gen import teksts as T
from ligumu_gen.apliecinajums import cirtes_veids, nolasit
from ligumu_gen.definicija import LAUKU_APRAKSTI
from ligumu_gen.modelis import (
    Apliecinajums, CirsmasRinda, LigumaDati, Pardevejs, bridinajumi, izveletais_variants, sagatavot,
)
from views.kopigi import glabatuve
from views.ligumi_sagataves import _autors, ieladet, word_sagatave

ss = st.session_state
AUTO = "Automātiski"

# pārdevēja kartītes lauki: lg_p_<uid>_<lauks>
PARD_LAUKI = {"tips": "fiziska", "vards": "", "personas_kods": "", "reg_nr": "", "adrese": "", "talrunis": "",
              "epasts": "", "banka": "", "konts": "", "summa": None, "rokas_nauda": None, "ietur_iin": True,
              "akta_nr": "", "ir_parstavis": False, "parstavis": "", "parstavja_kods": "", "parstavja_amats": "",
              "parstavja_pamats": ""}
VECA_PARD = {"Vārds, uzvārds": "vards", "Personas kods": "personas_kods", "Dzīvesvietas adrese": "adrese",
             "Tālrunis": "talrunis", "E-pasts": "epasts", "Banka": "banka", "Konta Nr.": "konts",
             "Summa EUR": "summa", "Rokas nauda EUR": "rokas_nauda", "Ietur IIN": "ietur_iin", "Akta Nr.": "akta_nr"}
STATUSI = {"melnraksts": "Melnraksts", "sagatavots": "Sagatavots"}
APL_KOL = {"Apliecinājuma Nr.": "", "Izdots": None, "Derīgs līdz": None}
CIRS_KOL = {"Zemes vienības kad. apz.": "", "Kvartāls": "", "Nogabals": "", "Cirtes veids": "",
            "Platība, ha": None, "Apliecinājuma Nr.": ""}
TABULAS = {"lgt_apl": APL_KOL, "lgt_cirsmas": CIRS_KOL}


# --- sesijas stāvoklis -------------------------------------------------------------
def paturet_stavokli() -> None:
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
    pard = []
    for uid in _pard_ids():
        f = {k: ss.get(f"lg_p_{uid}_{k}", v) for k, v in PARD_LAUKI.items()}
        ir_p = bool(f["ir_parstavis"]) or f["tips"] == "juridiska"
        pard.append(Pardevejs(
            vards=_s(f["vards"]), personas_kods=_s(f["personas_kods"]), adrese=_s(f["adrese"]),
            talrunis=_s(f["talrunis"]), epasts=_s(f["epasts"]), banka=_s(f["banka"]),
            konts=_s(f["konts"]).replace(" ", ""), summa=_num(f["summa"]), rokas_nauda=_num(f["rokas_nauda"]) or 0.0,
            ietur_iin=bool(f["ietur_iin"]), akta_nr=_s(f["akta_nr"]), tips=f["tips"], reg_nr=_s(f["reg_nr"]),
            parstavis=_s(f["parstavis"]) if ir_p else "", parstavja_kods=_s(f["parstavja_kods"]) if ir_p else "",
            parstavja_amats=_s(f["parstavja_amats"]) if ir_p else "",
            parstavja_pamats=_s(f["parstavja_pamats"]) if ir_p else ""))
    pard = [p for p in pard if any([p.vards, p.personas_kods, p.reg_nr, p.adrese, p.konts, p.summa])] or [Pardevejs()]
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
        varianti=varianti, izslegti=izslegti, labojumi=labojumi, papildu=papildu,
        pielikumi=list(ss.get("lg_pielikumi", [])))


# --- pārdevēju kartītes ----------------------------------------------------------------
def _pard_ids() -> list[str]:
    if not ss.get("lg_pard_ids"):
        ss.lg_pard_ids = [uuid.uuid4().hex[:6]]
    return ss.lg_pard_ids


def _pievienot_pardeveju() -> None:
    ss.lg_pard_ids = _pard_ids() + [uuid.uuid4().hex[:6]]


def _dzest_pardeveju(uid: str) -> None:
    ss.lg_pard_ids = [x for x in _pard_ids() if x != uid]
    for k in list(ss.keys()):
        if isinstance(k, str) and k.startswith(f"lg_p_{uid}_"):
            del ss[k]


# --- melnraksts (fails / Līgumu mape) --------------------------------------------------
_NESAGLABAT = {"lg_kluda", "lg_id", "lg_statuss", "lg_zinojums"}


def _uz_json(v):
    if isinstance(v, (date, datetime)):
        return {"__datums": v.isoformat()[:10]}
    return v


def _no_json(v):
    if isinstance(v, dict) and set(v) == {"__datums"}:
        return _dat(v["__datums"])
    return v


def _melnraksts_dict(defin: dict) -> dict:
    return {"versija": 2, "veids": defin["id"],
            "lauki": {k: _uz_json(ss[k]) for k in ss.keys() if isinstance(k, str) and k.startswith("lg_")
                      and k not in _NESAGLABAT},
            "tabulas": {n: [{k: _uz_json(v) for k, v in r.items()} for r in ss.get(n, [])] for n in TABULAS}}


def _melnraksts_json(defin: dict) -> bytes:
    return json.dumps(_melnraksts_dict(defin), ensure_ascii=False, indent=1, default=str).encode("utf-8")


def ielasit_dict(d: dict) -> None:
    """Formas stāvoklis no melnraksta (faila vai mapes). Atbalsta arī 1. versijas failus."""
    _notirit()
    if d.get("versija", 1) >= 2:
        for k, v in (d.get("lauki") or {}).items():
            ss[k] = _no_json(v)
    else:  # 1. versija: lauki/datumi/punkti + pārdevēju tabula
        for k, v in (d.get("lauki") or {}).items():
            if v is not None:
                ss[f"lg_{k}"] = v
        for k, v in (d.get("datumi") or {}).items():
            ss[f"lg_{k}"] = _dat(v)
        ss.lg_parakstitaji = d.get("parakstitaji") or []
        for k, v in (d.get("punkti") or {}).items():
            ss[k] = v
        ids = []
        for r in (d.get("tabulas") or {}).get("lgt_pardeveji", []):
            uid = uuid.uuid4().hex[:6]
            ids.append(uid)
            for vec, jaun in VECA_PARD.items():
                if r.get(vec) is not None:
                    ss[f"lg_p_{uid}_{jaun}"] = r[vec]
        ss.lg_pard_ids = ids or [uuid.uuid4().hex[:6]]
    for n, rindas in (d.get("tabulas") or {}).items():
        if n in TABULAS:
            ss[n] = [{**TABULAS[n], **{k: _no_json(v) for k, v in r.items()}} for r in rindas]
            ss[f"{n}_v"] = ss.get(f"{n}_v", 0) + 1


def _ielasit_melnrakstu() -> None:
    f = ss.get("lgu_melnraksts")
    if not f:
        return
    try:
        ielasit_dict(json.loads(f.getvalue().decode("utf-8")))
    except (ValueError, UnicodeDecodeError, AttributeError):
        ss.lg_kluda = "Neizdevās nolasīt melnraksta failu."


def _notirit() -> None:
    for k in list(ss.keys()):
        if isinstance(k, str) and (k.startswith("lg_") or k in TABULAS or k == "lgr_faili"):
            del ss[k]
    for n in TABULAS:
        ss[f"{n}_v"] = ss.get(f"{n}_v", 0) + 1
    ss.lgu_v = ss.get("lgu_v", 0) + 1


def _saglabat_mape(defin: dict, dati: LigumaDati, statuss: str, jauns: bool = False) -> bool:
    g = glabatuve()
    if not g:
        ss.lg_kluda = "Datubāze nav pieejama — nevar saglabāt mapē."
        return False
    nos = ", ".join(p.vards for p in dati.pardeveji if p.vards) or "bez pārdevēja"
    ss.lg_id = g.saglabat_ligumu(veids=defin["id"], ipasums=dati.ipasuma_nosaukums or "Bez īpašuma nosaukuma",
                                 nosaukums=nos, statuss=statuss, dati=_melnraksts_dict(defin), autors=_autors(),
                                 id_=None if jauns else ss.get("lg_id"))
    ss.lg_statuss = statuss
    return True


# --- apliecinājumu PDF -----------------------------------------------------------------
def _pievienot_apliecinajumus() -> None:
    faili = ss.get(f"lgu_apl_{ss.get('lgu_v', 0)}") or []
    rekv = ieladet()[1]
    pl = list(ss.get("lg_pielikumi", []))
    apl = [r for r in ss.get("lgt_apl", []) if _s(r.get("Apliecinājuma Nr.")) or r.get("Izdots")]
    cirs = [r for r in ss.get("lgt_cirsmas", []) if any(_s(v) for v in r.values())]
    zinas = []
    for f in faili:
        b = f.getvalue()
        if any(x["nosaukums"] == f.name for x in pl):
            continue
        pl.append({"nosaukums": f.name, "b64": base64.b64encode(b).decode()})
        try:
            a = nolasit(b)
        except Exception:  # noqa: BLE001
            zinas.append(f"{f.name}: pievienots kā pielikums, bet datus nolasīt neizdevās.")
            continue
        if a.nr and not any(_s(r.get("Apliecinājuma Nr.")) == a.nr for r in apl):
            apl.append({**APL_KOL, "Apliecinājuma Nr.": a.nr, "Izdots": a.derigs_no, "Derīgs līdz": a.derigs_lidz})
        esosas = {(_s(r.get("Zemes vienības kad. apz.")), _s(r.get("Kvartāls")), _s(r.get("Nogabals"))) for r in cirs}
        for r in a.rindas:
            if (r["kadastrs"], r["kvartals"], r["nogabals"]) in esosas:
                continue
            cirs.append({**CIRS_KOL, "Zemes vienības kad. apz.": r["kadastrs"], "Kvartāls": r["kvartals"],
                         "Nogabals": r["nogabals"], "Platība, ha": r["platiba"], "Apliecinājuma Nr.": a.nr,
                         "Cirtes veids": cirtes_veids(r["cirte"], rekv.get("cirtes_veidi") or [])})
        for k, v in (("lg_ipasuma_nosaukums", a.ipasums), ("lg_novads", a.novads), ("lg_pagasts", a.pagasts),
                     ("lg_virsmeznieciba", a.virsmeznieciba)):
            if v and not _s(ss.get(k)):
                ss[k] = v
        pirmais = _pard_ids()[0]
        if a.adresats and not _s(ss.get(f"lg_p_{pirmais}_vards")):
            ss[f"lg_p_{pirmais}_vards"] = a.adresats
        zinas.append(f"{f.name}: apliecinājums Nr. {a.nr or '?'}, {len(a.rindas)} nogabali.")
    ss.lg_pielikumi = pl
    ss.lgt_apl, ss.lgt_cirsmas = apl or [dict(APL_KOL)], cirs or [dict(CIRS_KOL)]
    for n in TABULAS:
        ss[f"{n}_v"] = ss.get(f"{n}_v", 0) + 1
    ss.lgu_v = ss.get("lgu_v", 0) + 1
    if zinas:
        ss.lg_zinojums = "Aizpildīts no apliecinājumiem — pārbaudi:\n" + "\n".join(f"- {z}" for z in zinas)


def _nonemt_pielikumu(nos: str) -> None:
    ss.lg_pielikumi = [x for x in ss.get("lg_pielikumi", []) if x["nosaukums"] != nos]


def _izveleties_agentu() -> None:
    agenti = ieladet()[1].get("agenti") or []
    i = ss.get("lg_agents")
    if i is not None and 0 <= i < len(agenti):
        a = agenti[i]
        ss.lg_kontakts_vards = a.get("vards", "")
        ss.lg_kontakts_talrunis = a.get("talrunis", "")
        ss.lg_kontakts_epasts = a.get("epasts", "")


def _pardeveja_kartite(n: int, uid: str, vairaki: bool, prieksligums: bool) -> None:
    k = lambda x: f"lg_p_{uid}_{x}"  # noqa: E731
    for lauks, v in PARD_LAUKI.items():
        ss.setdefault(k(lauks), v)
    jur = ss[k("tips")] == "juridiska"
    with st.container(border=True):
        g1, g2 = st.columns([6, 1], vertical_alignment="center")
        g1.markdown(f"**{n}. pārdevējs**" + (f" — {ss[k('vards')]}" if ss[k("vards")] else ""))
        if vairaki:
            g2.button(":material/delete: Dzēst", key=f"lgb_dz_{uid}", on_click=_dzest_pardeveju, args=(uid,),
                      use_container_width=True)
        c = st.columns(4, vertical_alignment="bottom")
        c[0].selectbox("Pārdevējs ir", ["fiziska", "juridiska"], key=k("tips"),
                       format_func=lambda x: "Fiziska persona" if x == "fiziska" else "Juridiska persona")
        c[1].text_input("Nosaukums" if jur else "Vārds, uzvārds", key=k("vards"),
                        placeholder="SIA “Mežs”" if jur else "")
        if jur:
            c[2].text_input("Reģistrācijas Nr.", key=k("reg_nr"))
        else:
            c[2].text_input("Personas kods", key=k("personas_kods"), placeholder="000000-00000")
        c[3].text_input("Juridiskā adrese" if jur else "Dzīvesvietas adrese", key=k("adrese"))
        c = st.columns(4, vertical_alignment="bottom")
        c[0].text_input("Tālrunis", key=k("talrunis"))
        c[1].text_input("E-pasts", key=k("epasts"))
        c[2].text_input("Banka", key=k("banka"))
        c[3].text_input("Konta Nr.", key=k("konts"))
        lauki = []   # trešā rinda — tikai vajadzīgie lauki, bez tukšām vietām
        if vairaki:
            lauki.append(lambda c: c.number_input("Summa, EUR", min_value=0.0, step=100.0, format="%.2f",
                                                  key=k("summa"), help="Šī pārdevēja daļa no Pirkuma summas"))
        if prieksligums:
            lauki.append(lambda c: c.number_input("Rokas nauda, EUR", min_value=0.0, step=50.0, format="%.2f",
                                                  key=k("rokas_nauda")))
        if not jur:
            lauki.append(lambda c: c.selectbox("IIN", [True, False], key=k("ietur_iin"),
                                               format_func=lambda x: "Ietur" if x else "Neietur"))
            lauki.append(lambda c: c.text_input("Iepirkuma akta Nr.", key=k("akta_nr"), placeholder="15/26"))
        if lauki:
            for kol, f in zip(st.columns(4, vertical_alignment="bottom"), lauki):
                f(kol)
        if jur:
            st.caption("Juridiskai personai IIN neietur; iepirkuma akts un izziņa netiek veidoti.")
        if not jur:
            st.toggle("Pārdevēju pārstāv pilnvarotā persona", key=k("ir_parstavis"))
        if jur or ss[k("ir_parstavis")]:
            c = st.columns(4, vertical_alignment="bottom")
            c[0].text_input("Pārstāvis (vārds, uzvārds)", key=k("parstavis"))
            if jur:
                c[1].text_input("Amats", key=k("parstavja_amats"), placeholder="valdes loceklis",
                                help="piem. valdes loceklis, valdes priekšsēdētājs, pilnvarotā persona")
            else:
                c[1].text_input("Pārstāvja personas kods", key=k("parstavja_kods"))
            c[2].text_input("Pārstāvības pamats", key=k("parstavja_pamats"),
                            placeholder="statūtu" if jur else "2026.gada 1.decembra pilnvaras Nr. 12",
                            help="Teksts līgumā: “… kas rīkojas uz <pamats> pamata”")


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
    paturet_stavokli()
    visas, rekv = ieladet()
    defin = visas["cirsmas_pirkums"]
    parst = rekv.get("parstavji") or []

    st.caption("Aizpildi formu — sistēma sagatavo Word līgumu (1. pielikums — apliecinājumi, 2. pielikums — "
               "pieņemšanas-nodošanas akts), iepirkuma aktu un izziņu katram pārdevējam. Neaizpildītie lauki "
               "dokumentā paliek kā ________.")
    g = glabatuve()
    with st.container(border=True):
        k1, k2, k3, k4 = st.columns([3, 1.3, 1.3, 1.1], vertical_alignment="center")
        if ss.get("lg_id"):
            k1.markdown(f":material/folder_open: **Līgumu mapē:** Cirsmas pirkuma līgumi – "
                        f"{ss.get('lg_ipasuma_nosaukums') or '—'} · {STATUSI.get(ss.get('lg_statuss'), '')}")
        else:
            k1.markdown(":material/note_add: **Jauns līgums** — vēl nav saglabāts mapē")
        if k2.button(":material/save: Saglabāt mapē", use_container_width=True, disabled=g is None,
                     help="Saglabā melnrakstu Līgumu mapē (pēc īpašuma nosaukuma); vēlāk var atvērt un labot."):
            if _saglabat_mape(defin, _dati(defin), ss.get("lg_statuss") or "melnraksts"):
                st.toast("Saglabāts Līgumu mapē", icon=":material/check:")
        if k3.button(":material/content_copy: Saglabāt kā jaunu", use_container_width=True,
                     disabled=g is None or not ss.get("lg_id"), help="Kopija — piem. līdzīgam līgumam."):
            if _saglabat_mape(defin, _dati(defin), "melnraksts", jauns=True):
                st.toast("Saglabāts kā jauns līgums", icon=":material/check:")
        if k4.button(":material/delete_sweep: Jauns / notīrīt", use_container_width=True):
            _notirit()
            st.rerun()
        with st.expander("Melnraksts failā (.json)"):
            k1, k2 = st.columns(2)
            k1.download_button(":material/download: Lejupielādēt melnrakstu", _melnraksts_json(defin),
                               file_name=f"ligums_{(ss.get('lg_ipasuma_nosaukums') or 'melnraksts').strip()}.json",
                               mime="application/json", use_container_width=True)
            k2.file_uploader("Atvērt melnrakstu", type="json", key="lgu_melnraksts", on_change=_ielasit_melnrakstu,
                             label_visibility="collapsed")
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
        st.caption("Ja pārdevēji ir vairāki, līgumā automātiski būs *Pārdevēji*, summa katram un atsevišķs akts "
                   "un izziņa katram (fiziskām personām).")
        ids = _pard_ids()
        for n, uid in enumerate(ids, 1):
            _pardeveja_kartite(n, uid, len(ids) > 1, bool(ss.get("lg_prieksligums")))
        st.button(":material/person_add: Pievienot pārdevēju", on_click=_pievienot_pardeveju)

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
        st.markdown("**Ciršanas apliecinājumi** — pievieno VMD apliecinājuma PDF: tas būs līguma 1. pielikums, "
                    "un dati (Nr., derīgums, virsmežniecība, nogabali) aizpildīsies automātiski.")
        st.file_uploader("Apliecinājumu PDF", type="pdf", accept_multiple_files=True,
                         key=f"lgu_apl_{ss.get('lgu_v', 0)}", on_change=_pievienot_apliecinajumus,
                         label_visibility="collapsed")
        if ss.get("lg_zinojums"):
            st.info(ss.pop("lg_zinojums"), icon=":material/auto_awesome:")
        for pl in ss.get("lg_pielikumi", []):
            k1, k2 = st.columns([6, 1], vertical_alignment="center")
            k1.markdown(f":material/attach_file: 1. pielikums: {pl['nosaukums']}")
            k2.button(":material/close: Noņemt", key=f"lgb_pl_{pl['nosaukums']}", on_click=_nonemt_pielikumu,
                      args=(pl["nosaukums"],), use_container_width=True)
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
            st.caption("Rokas naudu ieraksti pie pārdevēja (lauks *Rokas nauda*).")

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
        agenti = rekv.get("agenti") or []
        if agenti:
            if ss.get("lg_agents") is not None and ss.lg_agents >= len(agenti):
                ss.lg_agents = None
            k2.selectbox("Pircēja kontaktpersona (aģents)", range(len(agenti)), key="lg_agents", index=None,
                         format_func=lambda i: agenti[i].get("vards", ""), on_change=_izveleties_agentu,
                         placeholder="Izvēlies aģentu…", help="Aģentu sarakstu papildina Sagataves → Rekvizīti")
            k1, k2, k3, k4 = st.columns(4, vertical_alignment="bottom")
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
        if glabatuve() is not None and _saglabat_mape(defin, dati, "sagatavots"):
            st.toast("Līgums saglabāts Līgumu mapē", icon=":material/folder:")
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
