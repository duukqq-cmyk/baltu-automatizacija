"""Līgumi → Sagatavot līgumu: forma -> Word līgums (+1. pielikums apliecinājumi, 2. pielikums akts),
iepirkuma akts un izziņa.

Līgumu var saglabāt Līgumu mapē (datubāzē, pēc īpašuma) vai lejupielādēt kā melnraksta failu.
"""
from __future__ import annotations

import base64
import re
import uuid
from datetime import date, datetime

import pandas as pd
import streamlit as st

from ligumu_gen import generet_paketi, pdf_pieejams, uz_pdf, zip_arhivs
from ligumu_gen import teksts as T
from ligumu_gen.apliecinajums import cirtes_veids, nolasit
from ligumu_gen.definicija import LAUKU_APRAKSTI
from ligumu_gen.modelis import (
    Apliecinajums, CirsmasRinda, Ipasums, LigumaDati, Pardevejs, bridinajumi, izveletais_variants, sagatavot,
)
from views.kopigi import glabatuve
from views.ligumi_sagataves import _autors, ieladet, word_sagatave

ss = st.session_state
AUTO = "Automātiski"
# varianti, kurus nosaka formas dati (izvēle nav vajadzīga)
AUTO_NOSACIJUMI = {"ar_rokas_naudu", "bez_rokas_naudas", "vairaki_ipasumi", "viens_ipasums", "kopipasums",
                   "viens_ipasnieks", "ar_liz", "bez_liz"}

# pārdevēja kartītes lauki: lg_p_<uid>_<lauks>
PARD_LAUKI = {"tips": "fiziska", "vards": "", "personas_kods": "", "reg_nr": "", "adrese": "", "talrunis": "",
              "epasts": "", "banka": "", "konts": "", "ietur_iin": True,
              "akta_nr": "", "ir_parstavis": False, "parstavis": "", "parstavja_kods": "", "parstavja_amats": "",
              "parstavja_pamats": ""}
VECA_PARD = {"Vārds, uzvārds": "vards", "Personas kods": "personas_kods", "Dzīvesvietas adrese": "adrese",
             "Tālrunis": "talrunis", "E-pasts": "epasts", "Banka": "banka", "Konta Nr.": "konts",
             "Summa EUR": "summa", "Rokas nauda EUR": "rokas_nauda", "Ietur IIN": "ietur_iin", "Akta Nr.": "akta_nr"}
STATUSI = {"melnraksts": "Melnraksts", "sagatavots": "Sagatavots"}
# Tabulās visas kolonnas ir teksts (tukšs = tukšs, nevis "None"); izvēlnēm tukšā vērtība ir "—".
TUKSS = "—"
APL_KOL = {"Apliecinājuma Nr.": "", "Izdots": "", "Derīgs līdz": ""}
CIRS_KOL = {"Zemes vienības kad. apz.": "", "Kvartāls": "", "Nogabals": "", "Cirtes veids": TUKSS,
            "Platība, ha": "", "Apliecinājuma Nr.": TUKSS}
IZVELNES = {"Cirtes veids", "Apliecinājuma Nr."}
DATUMI = {"Izdots", "Derīgs līdz"}
TABULAS = {"lgt_apl": APL_KOL, "lgt_cirsmas": CIRS_KOL}   # + lgt_cirsmas_<uid> katram nākamajam īpašumam
# nākamo īpašumu lauki: lg_ip_<uid>_<lauks>; daļas: lg_dala_<pārdevēja uid> (1. īpašums), lg_ip_<uid>_dala_<p uid>
IP_LAUKI = ("nosaukums", "pagasts", "novads", "kadastra_nr", "zg_pagasts", "zg_nodalijums", "virsmeznieciba",
            "nodala")


def _kol(nos: str) -> dict | None:
    return TABULAS.get(nos) or (CIRS_KOL if nos.startswith("lgt_cirsmas_") else None)


def _visas_tabulas() -> list[str]:
    return list(TABULAS) + [f"lgt_cirsmas_{u}" for u in ss.get("lg_ip_ids", [])]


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
    if isinstance(x, str) and (m := re.fullmatch(r"\s*(\d{1,2})\.(\d{1,2})\.(\d{4})\.?\s*", x)):
        try:
            return date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        except ValueError:
            return None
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
    if x is None or (isinstance(x, float) and pd.isna(x)) or str(x).strip() == TUKSS:
        return ""
    return str(x).strip()


def _sunai(kol: str, v, izvelnes: bool = True) -> str:
    """Vērtība tabulas šūnai (teksts)."""
    if izvelnes and kol in IZVELNES:
        return _s(v) or TUKSS
    if kol in DATUMI:
        d = _dat(v)
        return d.strftime("%d.%m.%Y") if d else _s(v)
    if kol == "Platība, ha":
        n = _num(v)
        return f"{n:.2f}".replace(".", ",") if n is not None else ""
    return _s(v)


def _apvienot(nos: str, key: str) -> None:
    izm = ss[key]
    kol = _kol(nos)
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
    kol = _kol(nos)
    ss.setdefault(nos, [dict(kol)])
    key = f"lged_{nos}_{ss.get(f'{nos}_v', 0)}"
    df = pd.DataFrame([{k: _sunai(k, r.get(k), nos.startswith("lgt_cirsmas")) for k in kol} for r in ss[nos]],
                      columns=list(kol))
    st.data_editor(df, key=key, on_change=_apvienot, args=(nos, key), num_rows="dynamic", hide_index=True,
                   use_container_width=True, column_config=column_config, column_order=column_order, **kw)
    return ss[nos]


# --- formas dati -> LigumaDati --------------------------------------------------------
def _pk(defin: dict, veids: str, pid: str) -> str:
    """Punkta izvēļu atslēga (atsevišķa katram līguma veidam)."""
    return f"lg_{veids}_{defin['id']}__{pid}"


def _cirsmas(nos: str) -> list[CirsmasRinda]:
    cirs = [CirsmasRinda(_s(r["Zemes vienības kad. apz."]), _s(r["Kvartāls"]), _s(r["Nogabals"]),
                         _s(r["Cirtes veids"]), _num(r["Platība, ha"]), _s(r["Apliecinājuma Nr."]))
            for r in ss.get(nos, [])]
    return [c for c in cirs if any([c.kadastrs, c.kvartals, c.nogabals, c.cirte, c.platiba])]


def _dati(defin: dict) -> LigumaDati:
    pard, pard_uid = [], []
    for uid in _pard_ids():
        f = {k: ss.get(f"lg_p_{uid}_{k}", v) for k, v in PARD_LAUKI.items()}
        ir_p = bool(f["ir_parstavis"]) or f["tips"] == "juridiska"
        pard.append(Pardevejs(
            vards=_s(f["vards"]), personas_kods=_s(f["personas_kods"]), adrese=_s(f["adrese"]),
            talrunis=_s(f["talrunis"]), epasts=_s(f["epasts"]), banka=_s(f["banka"]),
            konts=_s(f["konts"]).replace(" ", ""),
            ietur_iin=bool(f["ietur_iin"]), akta_nr=_s(f["akta_nr"]), tips=f["tips"], reg_nr=_s(f["reg_nr"]),
            parstavis=_s(f["parstavis"]) if ir_p else "", parstavja_kods=_s(f["parstavja_kods"]) if ir_p else "",
            parstavja_amats=_s(f["parstavja_amats"]) if ir_p else "",
            parstavja_pamats=_s(f["parstavja_pamats"]) if ir_p else ""))
        pard_uid.append(uid)
    aktivi = [i for i, p in enumerate(pard) if any([p.vards, p.personas_kods, p.reg_nr, p.adrese, p.konts])]
    pard_uid = [pard_uid[i] for i in aktivi] if aktivi else pard_uid[:1]
    pard = [pard[i] for i in aktivi] or [Pardevejs()]
    ip_ids = [] if defin.get("zeme") else list(ss.get("lg_ip_ids", []))
    vairaki_ip = bool(ip_ids)
    citi = [Ipasums(**{k: _s(ss.get(f"lg_ip_{u}_{k}")) for k in IP_LAUKI}, cirsmas=_cirsmas(f"lgt_cirsmas_{u}"),
                    summa=_num(ss.get(f"lg_ip_{u}_summa")), rokas_nauda=_num(ss.get(f"lg_ip_{u}_rokas")),
                    dalas=[_s(ss.get(f"lg_ip_{u}_dala_{pu}")) for pu in pard_uid])
            for u in ip_ids]
    ipasuma_summa = _num(ss.get("lg_ipasuma_summa")) if vairaki_ip else None
    summa = (round(sum(x or 0 for x in [ipasuma_summa] + [c.summa for c in citi]), 2) or None) if vairaki_ip \
        else (ss.get("lg_summa") or None)
    apl = [Apliecinajums(_s(r["Apliecinājuma Nr."]), _dat(r["Izdots"]), _dat(r["Derīgs līdz"]))
           for r in ss.get("lgt_apl", []) if _s(r["Apliecinājuma Nr."]) or _dat(r["Izdots"])]
    cirs = _cirsmas("lgt_cirsmas")

    varianti, izslegti, labojumi = {}, [], {}
    for s in defin["sadalas"]:
        for p in s["punkti"]:
            pid = p["id"]
            if not ss.get(_pk(defin, "iek", pid), True):
                izslegti.append(pid)
            v = ss.get(_pk(defin, "var", pid))
            if v and v != AUTO:
                varianti[pid] = v
            if ss.get(_pk(defin, "labot", pid)) and ss.get(_pk(defin, "lab", pid), "").strip():
                labojumi[pid] = ss[_pk(defin, "lab", pid)]
    papildu = {s["id"]: [x.strip() for x in ss.get(_pk(defin, "pap", s["id"]), "").split("\n\n") if x.strip()]
               for s in defin["sadalas"]}
    return LigumaDati(
        veids=defin["id"], e_paraksts=ss.get("lg_e_paraksts", True), datums=ss.get("lg_datums"),
        parstavis=ss.get("lg_parstavis", 0), parakstitaji=list(ss.get("lg_parakstitaji", [])),
        pardeveji=pard, ipasuma_nosaukums=_s(ss.get("lg_ipasuma_nosaukums")),
        pagasts=_s(ss.get("lg_pagasts")), novads=_s(ss.get("lg_novads")),
        kadastra_nr=_s(ss.get("lg_kadastra_nr")), zg_pagasts=_s(ss.get("lg_zg_pagasts")),
        zg_nodalijums=_s(ss.get("lg_zg_nodalijums")),
        virsmeznieciba=_s(ss.get("lg_virsmeznieciba")), nodala=_s(ss.get("lg_nodala")),
        apliecinajumi=apl or [Apliecinajums()], cirsmas=cirs, summa=summa,
        ipasuma_summa=ipasuma_summa, rokas_kopa=_num(ss.get("lg_rokas_kopa")),
        dalas=[_s(ss.get(f"lg_dala_{pu}")) for pu in pard_uid], citi_ipasumi=citi,
        zv_kadastrs=_s(ss.get("lg_zv_kadastrs")), zv_platiba=_num(ss.get("lg_zv_platiba")),
        jaunais_nosaukums=_s(ss.get("lg_jaunais_nosaukums")), liz=bool(defin.get("zeme")) and bool(ss.get("lg_liz")),
        altum_summa=_num(ss.get("lg_altum_summa")), rajona_tiesa=_s(ss.get("lg_rajona_tiesa")),
        pasvaldibas_epasts=_s(ss.get("lg_pasvaldibas_epasts")),
        prieksligums=bool(defin.get("rokas_nauda_vienmer")) or ss.get("lg_prieksligums", False),
        prieksliguma_datums=ss.get("lg_prieksliguma_datums"),
        termins=int(ss.get("lg_termins", 10)), saskanojuma_dienas=int(ss.get("lg_saskanojuma_dienas", 10)),
        rokas_termins=int(ss.get("lg_rokas_termins", 10)),
        taksacija=bool(defin.get("taksacija")) and bool(ss.get("lg_taksacija")),
        kontakts_vards=_s(ss.get("lg_kontakts_vards")),
        kontakts_talrunis=_s(ss.get("lg_kontakts_talrunis")),
        kontakts_epasts=_s(ss.get("lg_kontakts_epasts")),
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
        if isinstance(k, str) and (k.startswith(f"lg_p_{uid}_") or k.endswith(f"dala_{uid}")):
            del ss[k]


# --- īpašumi ------------------------------------------------------------------------------
def _pievienot_ipasumu() -> None:
    if not ss.get("lg_ip_ids") and not ss.get("lg_ipasuma_summa"):   # līdzšinējā summa — 1. īpašumam
        ss.lg_ipasuma_summa = ss.get("lg_summa")
    ss.lg_ip_ids = list(ss.get("lg_ip_ids", [])) + [uuid.uuid4().hex[:6]]


def _dzest_ipasumu(uid: str | None) -> None:
    """Dzēš īpašumu; pirmo (uid None) aizstāj ar otro."""
    ids = list(ss.get("lg_ip_ids", []))
    if uid is None:   # 2. īpašuma dati pārceļas uz 1. vietu
        if not ids:
            return
        uid = ids[0]
        for k, mk in [(x, f"lg_{'ipasuma_nosaukums' if x == 'nosaukums' else x}") for x in IP_LAUKI] + \
                     [("summa", "lg_ipasuma_summa"), ("rokas", "lg_rokas_kopa")]:
            ss[mk] = ss.get(f"lg_ip_{uid}_{k}", None if k in ("summa", "rokas") else "")
        for pu in _pard_ids():
            ss[f"lg_dala_{pu}"] = ss.get(f"lg_ip_{uid}_dala_{pu}", "")
        ss.lgt_cirsmas = ss.get(f"lgt_cirsmas_{uid}", [dict(CIRS_KOL)])
        ss.lgt_cirsmas_v = ss.get("lgt_cirsmas_v", 0) + 1
    ss.lg_ip_ids = [x for x in ids if x != uid]
    for k in list(ss.keys()):
        if isinstance(k, str) and (k.startswith(f"lg_ip_{uid}_") or k.startswith(f"lgt_cirsmas_{uid}")):
            del ss[k]
    if not ss.lg_ip_ids and ss.get("lg_ipasuma_summa"):   # atkal viens īpašums — summa kļūst par Pirkuma summu
        ss.lg_summa = ss.pop("lg_ipasuma_summa")


# --- melnraksts (fails / Līgumu mape) --------------------------------------------------
_NESAGLABAT = {"lg_kluda", "lg_id", "lg_statuss", "lg_zinojums"}
PIELIKUMU_TIPI = ["pdf", "png", "jpg", "jpeg"]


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
            "tabulas": {n: [{k: _uz_json(v) for k, v in r.items()} for r in ss.get(n, [])] for n in _visas_tabulas()}}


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
    for k in [k for k in list(ss.keys()) if isinstance(k, str)]:   # vecās punktu atslēgas (līdz 12.2026)
        m = re.fullmatch(r"lg_(iek|var|labot|lab|pap)_(?!cirsmas_)(.+)", k)
        if m:
            ss[f"lg_{m.group(1)}_cirsmas_pirkums__{m.group(2)}"] = ss.pop(k)
    for n, rindas in (d.get("tabulas") or {}).items():
        if _kol(n):
            ss[n] = [{**_kol(n), **{k: _no_json(v) for k, v in r.items()}} for r in rindas]
            ss[f"{n}_v"] = ss.get(f"{n}_v", 0) + 1
    _migret_summas()


def _migret_summas() -> None:
    """Līdz 12.2026 summa un rokas nauda bija pie katra pārdevēja -> domājamās daļas un rokas nauda kopā."""
    from fractions import Fraction
    ids = _pard_ids()
    summas = [_num(ss.get(f"lg_p_{u}_summa")) or 0 for u in ids]
    if len(ids) > 1 and sum(summas) > 0 and not any(_s(ss.get(f"lg_dala_{u}")) for u in ids):
        kopa = sum(summas)
        for u, x in zip(ids, summas):
            ss[f"lg_dala_{u}"] = T.dala_str(Fraction(str(x)) / Fraction(str(kopa)))
        if not ss.get("lg_summa"):
            ss.lg_summa = kopa
    rokas = sum(_num(ss.get(f"lg_p_{u}_rokas_nauda")) or 0 for u in ids)
    if rokas and not ss.get("lg_rokas_kopa"):
        ss.lg_rokas_kopa = rokas
    for u in ids:
        ss.pop(f"lg_p_{u}_summa", None)
        ss.pop(f"lg_p_{u}_rokas_nauda", None)


def _notirit() -> None:
    for k in list(ss.keys()):
        if isinstance(k, str) and (k.startswith("lg_") or (k.startswith("lgt_") and not k.endswith("_v"))
                                   or k == "lgr_faili"):
            del ss[k]
    for n in TABULAS:
        ss[f"{n}_v"] = ss.get(f"{n}_v", 0) + 1
    ss.lgu_v = ss.get("lgu_v", 0) + 1


def _ipasumu_nosaukumi(dati: LigumaDati) -> str:
    return ", ".join(ip.nosaukums for ip in dati.ipasumi if ip.nosaukums)


def _saglabat_mape(defin: dict, dati: LigumaDati, statuss: str, jauns: bool = False) -> bool:
    g = glabatuve()
    if not g:
        ss.lg_kluda = "Datubāze nav pieejama — nevar saglabāt mapē."
        return False
    nos = ", ".join(p.vards for p in dati.pardeveji if p.vards) or "bez pārdevēja"
    ss.lg_id = g.saglabat_ligumu(veids=defin["id"], ipasums=_ipasumu_nosaukumi(dati) or "Bez īpašuma nosaukuma",
                                 nosaukums=nos, statuss=statuss, dati=_melnraksts_dict(defin), autors=_autors(),
                                 id_=None if jauns else ss.get("lg_id"))
    ss.lg_statuss = statuss
    _mapes_ieraksti.clear()
    return True


# --- apliecinājumu PDF -----------------------------------------------------------------
def _pievienot_apliecinajumus() -> None:
    faili = ss.get(f"lgu_apl_{ss.get('lgu_v', 0)}") or []
    rekv = ieladet()[1]
    pl = list(ss.get("lg_pielikumi", []))
    apl = [r for r in ss.get("lgt_apl", []) if _s(r.get("Apliecinājuma Nr.")) or r.get("Izdots")]
    # īpašumi: (nosaukuma atslēga, cirsmu tabula); apliecinājums nonāk īpašumā ar tādu pašu nosaukumu,
    # citādi — pirmajā vēl neaizpildītajā
    ipasumi = [("lg_ipasuma_nosaukums", "lg_pagasts", "lg_novads", "lg_virsmeznieciba", "lgt_cirsmas")] + \
        [(f"lg_ip_{u}_nosaukums", f"lg_ip_{u}_pagasts", f"lg_ip_{u}_novads", f"lg_ip_{u}_virsmeznieciba",
          f"lgt_cirsmas_{u}") for u in ss.get("lg_ip_ids", [])]
    tabulas = {ip[4]: [r for r in ss.get(ip[4], []) if any(_s(v) for v in r.values())] for ip in ipasumi}

    def _norm(x) -> str:
        return re.sub(r"[\W_]+", "", _s(x)).lower()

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
        ip = next((x for x in ipasumi if a.ipasums and _norm(ss.get(x[0])) == _norm(a.ipasums)), None) or \
            next((x for x in ipasumi if not _s(ss.get(x[0])) and not tabulas[x[4]]), None) or ipasumi[0]
        cirs = tabulas[ip[4]]
        esosas = {(_s(r.get("Zemes vienības kad. apz.")), _s(r.get("Kvartāls")), _s(r.get("Nogabals"))) for r in cirs}
        for r in a.rindas:
            if (r["kadastrs"], r["kvartals"], r["nogabals"]) in esosas:
                continue
            cirs.append({**CIRS_KOL, "Zemes vienības kad. apz.": r["kadastrs"], "Kvartāls": r["kvartals"],
                         "Nogabals": r["nogabals"], "Platība, ha": r["platiba"], "Apliecinājuma Nr.": a.nr,
                         "Cirtes veids": cirtes_veids(r["cirte"], rekv.get("cirtes_veidi") or [])})
        for k, v in zip(ip[:4], (a.ipasums, a.pagasts, a.novads, a.virsmeznieciba)):
            if v and not _s(ss.get(k)):
                ss[k] = v
        pirmais = _pard_ids()[0]
        if a.adresats and not _s(ss.get(f"lg_p_{pirmais}_vards")):
            ss[f"lg_p_{pirmais}_vards"] = a.adresats
        zinas.append(f"{f.name}: apliecinājums Nr. {a.nr or '?'}, {len(a.rindas)} nogabali.")
    ss.lg_pielikumi = pl
    ss.lgt_apl = apl or [dict(APL_KOL)]
    for n, rindas in tabulas.items():
        ss[n] = rindas or [dict(CIRS_KOL)]
    for n in _visas_tabulas():
        ss[f"{n}_v"] = ss.get(f"{n}_v", 0) + 1
    ss.lgu_v = ss.get("lgu_v", 0) + 1
    if zinas:
        ss.lg_zinojums = "Aizpildīts no apliecinājumiem — pārbaudi:\n" + "\n".join(f"- {z}" for z in zinas)


def _pievienot_pielikumu() -> None:
    faili = ss.get(f"lgu_pl_{ss.get('lgu_v', 0)}") or []
    pl = list(ss.get("lg_pielikumi", []))
    for f in faili:
        if not any(x["nosaukums"] == f.name for x in pl):
            pl.append({"nosaukums": f.name, "b64": base64.b64encode(f.getvalue()).decode()})
    ss.lg_pielikumi = pl
    ss.lgu_v = ss.get("lgu_v", 0) + 1


def _pielikumu_saraksts() -> None:
    for pl in ss.get("lg_pielikumi", []):
        k1, k2 = st.columns([6, 1], vertical_alignment="center")
        k1.markdown(f":material/attach_file: {pl['nosaukums']}")
        k2.button(":material/close: Noņemt", key=f"lgb_pl_{pl['nosaukums']}", on_click=_nonemt_pielikumu,
                  args=(pl["nosaukums"],), use_container_width=True)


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


def _rindas(lauki: list, kolonnas: int = 4) -> None:
    """Lauki pēc kārtas 4 kolonnu rindās (visi vienā līmenī, bez tukšām vietām starp tiem)."""
    for i in range(0, len(lauki), kolonnas):
        for kol, f in zip(st.columns(kolonnas, vertical_alignment="bottom"), lauki[i:i + kolonnas]):
            f(kol)


def _pardeveja_kartite(n: int, uid: str, vairaki: bool, akts: bool, iin: bool = True) -> None:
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
        if not jur and iin:
            lauki.append(lambda c: c.selectbox("IIN", [True, False], key=k("ietur_iin"),
                                               format_func=lambda x: "Ietur" if x else "Neietur"))
            if akts:
                lauki.append(lambda c: c.text_input("Iepirkuma akta Nr.", key=k("akta_nr"), placeholder="15/26"))
        _rindas(lauki)
        if jur and iin:
            st.caption("Juridiskai personai IIN neietur" + ("; akts un izziņa netiek veidoti." if akts else "."))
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
        gatavie: dict[str, list] = {}
        for pk in sag.sadalas.get(s["id"], []):
            gatavie.setdefault(pk.id, []).append(pk)
        for p in s["punkti"]:
            pid = p["id"]
            k_iek, k_var, k_labot, k_lab = (_pk(defin, x, pid) for x in ("iek", "var", "labot", "lab"))
            k1, k2 = st.columns([1, 5])
            with k1:
                ss.setdefault(k_iek, True)
                st.checkbox("Iekļaut", key=k_iek, disabled=pid == defin["sadalas"][0]["punkti"][0]["id"],
                            help="Izlaistu punktu nebūs līgumā; numerācija pārkārtojas.")
                if len(p["varianti"]) > 1 and not any(v.get("nosacijums") in AUTO_NOSACIJUMI for v in p["varianti"]):
                    auto = izveletais_variants(p, LigumaDati(e_paraksts=dati.e_paraksts, taksacija=dati.taksacija,
                                                             prieksligums=dati.prieksligums))
                    opcijas = [AUTO] + [v["nosaukums"] for v in p["varianti"]]
                    if ss.get(k_var) not in opcijas:
                        ss[k_var] = AUTO
                    st.selectbox("Variants", opcijas, key=k_var,
                                 format_func=lambda x, a=auto: f"{AUTO} ({a['nosaukums']})" if x == AUTO else x)
                st.toggle("Labot", key=k_labot)
            with k2:
                gatavi = gatavie.get(pid)
                if not gatavi:
                    st.caption("— netiek iekļauts")
                    continue
                if ss.get(k_labot):
                    ss.setdefault(k_lab, gatavi[0].teksts)
                    st.text_area(f"{gatavi[0].numurs}. teksts šim līgumam", key=k_lab, height=120,
                                 help="Var lietot arī laukus, piem. {Pārdevējs}. **teksts** — treknrakstā.")
                else:
                    for pk in gatavi:
                        st.markdown(f"**{pk.numurs}.** {pk.teksts}")
                for pk in gatavi:
                    for nr, t in pk.apakspunkti:
                        st.markdown(f"&emsp;**{nr}** {t}")
                    for t in pk.turpinajumi:
                        st.markdown(f"&emsp;{t}")
        st.text_area(f"Papildu punkti {sn}. sadaļas beigās (katru atdali ar tukšu rindu)",
                     key=_pk(defin, "pap", s["id"]), height=80)


def _augsas_josla(defin: dict) -> None:
    """Statuss un saglabāšana mapē — viena rinda."""
    g = glabatuve()
    k1, k2, k3 = st.columns([4, 1.2, 1], vertical_alignment="center")
    if ss.get("lg_id"):
        k1.markdown(f":material/folder_open: {defin.get('mape', 'Līgumi')} – "
                    f"**{_ipasumu_nosaukumi(_dati(defin)) or '—'}** · {STATUSI.get(ss.get('lg_statuss'), '')}")
    else:
        k1.markdown(":material/note_add: Jauns līgums")
    if g is not None and k2.button(":material/save: Saglabāt mapē", use_container_width=True,
                                   help="Saglabā Līgumu mapē; vēlāk var atvērt un turpināt."):
        if _saglabat_mape(defin, _dati(defin), ss.get("lg_statuss") or "melnraksts"):
            st.toast("Saglabāts Līgumu mapē", icon=":material/check:")
    if k3.button(":material/add: Jauns", use_container_width=True, help="Notīrīt formu"):
        _notirit()
        st.rerun()
    if ss.get("lg_kluda"):
        st.error(ss.pop("lg_kluda"))


def _ligums_bloks(visas: dict, defin: dict, parst: list) -> None:
    with st.container(border=True):
        st.markdown("#### :material/contract: Līgums")
        ss.setdefault("lg_e_paraksts", True)
        lauki = [lambda c: c.selectbox("Līguma veids", list(visas), key="lg_veids",
                                       format_func=lambda x: visas[x]["nosaukums"]),
                 lambda c: c.selectbox("Parakstīšana", [True, False], key="lg_e_paraksts",
                                       format_func=lambda x: "E-paraksts" if x else "Klātienē (ar roku)")]
        if not ss.lg_e_paraksts:
            ss.setdefault("lg_datums", date.today())
            lauki.append(lambda c: c.date_input("Līguma datums", key="lg_datums", format="DD.MM.YYYY"))
        if visas[ss.lg_veids].get("taksacija"):
            ss.setdefault("lg_taksacija", False)
            lauki.append(lambda c: c.selectbox(
                "Taksācija", [False, True], key="lg_taksacija",
                format_func=lambda x: "Jāpārtaisa" if x else "Nav jāpārtaisa",
                help="Ja jāpārtaisa — līgumā nenorāda nogabalus un katram īpašumam tiek sagatavots VMD "
                     "iesniegums meža inventarizācijas datu reģistrēšanai."))
        _rindas(lauki)
        if not parst:
            st.warning("Nav ievadīts neviens Pircēja pārstāvis — pievieno *Sagataves un rekvizīti → Rekvizīti*.")
            return
        k1, k2, _, _ = st.columns(4, vertical_alignment="bottom")
        ss.setdefault("lg_parstavis", 0)
        if ss.lg_parstavis >= len(parst):
            ss.lg_parstavis = 0
        k1.selectbox("Pircēja pārstāvis", range(len(parst)), key="lg_parstavis",
                     format_func=lambda i: parst[i]["nosaukums"])
        if len(parst) > 1:
            ss.lg_parakstitaji = [i for i in ss.get("lg_parakstitaji", []) if i < len(parst)]
            k2.multiselect("Paraksta Pircēja vārdā", range(len(parst)), key="lg_parakstitaji",
                           format_func=lambda i: parst[i].get("paraksta_vards") or parst[i]["nosaukums"],
                           placeholder="tas pats pārstāvis", help="Izvēlies, ja paraksta cits vai vairāki.")


def _ipasuma_kartite(j: int, uid: str | None, defin: dict, rekv: dict, vmd: bool, apl_nr: list[str],
                     vairaki: bool, rokas: bool) -> None:
    """Viens īpašums. 1. īpašuma lauki — lg_ipasuma_nosaukums u.c. (kā līdz šim), nākamie — lg_ip_<uid>_*."""
    pirkums = bool(defin.get("apliecinajumi"))
    if uid is None:
        k = {"nosaukums": "lg_ipasuma_nosaukums", **{x: f"lg_{x}" for x in IP_LAUKI if x != "nosaukums"},
             "summa": "lg_ipasuma_summa", "rokas": "lg_rokas_kopa"}
        tab, dala = "lgt_cirsmas", "lg_dala_{}"
    else:
        k = {x: f"lg_ip_{uid}_{x}" for x in IP_LAUKI + ("summa", "rokas")}
        tab, dala = f"lgt_cirsmas_{uid}", f"lg_ip_{uid}_dala_{{}}"
    if vairaki:
        g1, g2 = st.columns([6, 1], vertical_alignment="center")
        g1.markdown(f"**Nekustamais īpašums Nr. {j}**" + (f" — {ss[k['nosaukums']]}" if ss.get(k["nosaukums"]) else ""))
        g2.button(":material/delete: Dzēst", key=f"lgb_dzip_{uid or 'pirmais'}", on_click=_dzest_ipasumu,
                  args=(uid,), use_container_width=True)
    c = st.columns(4, vertical_alignment="bottom")
    c[0].text_input("Īpašuma nosaukums", key=k["nosaukums"], placeholder="Mežpurvi")
    c[1].text_input("Pagasts", key=k["pagasts"], placeholder="bez vārda “pagasts”")
    c[2].text_input("Novads", key=k["novads"], placeholder="bez vārda “novads”")
    c[3].text_input("Kadastra Nr.", key=k["kadastra_nr"])
    _lidzigi_mape(ss.get(k["nosaukums"]))
    lauki = [lambda c: c.text_input("ZG pagasts", key=k["zg_pagasts"], placeholder=ss.get(k["pagasts"]) or "= pagasts",
                                    help="Zemesgrāmatas pagasts; tukšs — tas pats, kas īpašuma pagasts."),
             lambda c: c.text_input("ZG nodalījuma Nr.", key=k["zg_nodalijums"], help="Zemesgrāmatas nodalījuma Nr.")]
    if vmd:
        lauki += [lambda c: c.text_input("Virsmežniecība", key=k["virsmeznieciba"],
                                         placeholder="bez vārda “virsmežniecība”"),
                  lambda c: c.text_input("Nodaļa" if pirkums else "Mežniecība", key=k["nodala"],
                                         help="VMD virsmežniecības nodaļa / mežniecība")]
    if vairaki:
        ss.setdefault(k["summa"], None)
        lauki.append(lambda c: c.number_input(f"Summa par Cirsmu Nr. {j}, EUR", min_value=0.0, step=100.0,
                                              format="%.2f", key=k["summa"]))
        if rokas:
            ss.setdefault(k["rokas"], None)
            lauki.append(lambda c: c.number_input("Rokas nauda, EUR", min_value=0.0, step=100.0, format="%.2f",
                                                  key=k["rokas"], help="Kopā visiem pārdevējiem; sadalās pēc daļām."))
    pard = _pard_ids()
    if len(pard) > 1:
        for n, pu in enumerate(pard, 1):
            vards = _s(ss.get(f"lg_p_{pu}_vards"))
            lauki.append(lambda c, pu=pu, n=n, vards=vards: c.text_input(
                f"Daļa — {vards or f'{n}. pārdevējs'}", key=dala.format(pu), placeholder=f"1/{len(pard)}",
                help="Domājamā daļa no īpašuma (1/2, 1/3, 0,25 …). Tukšs — visiem vienādās daļās."))
    _rindas(lauki)

    st.markdown(f"**Cirsma Nr. {j}**" if vairaki else "**Cirsma**")
    kol = ["Zemes vienības kad. apz.", "Kvartāls", "Nogabals", "Cirtes veids", "Platība, ha"]
    if not pirkums and ss.get("lg_taksacija"):
        kol.remove("Nogabals")
    if pirkums:
        kol.append("Apliecinājuma Nr.")
    _tabula(tab, {
        "Cirtes veids": st.column_config.SelectboxColumn(
            options=[TUKSS] + (rekv.get(defin.get("cirtes_veidi", "cirtes_veidi")) or [])),
        "Platība, ha": st.column_config.TextColumn(validate=r"^(\d+([.,]\d+)?)?$", help="piem. 1,26"),
        "Apliecinājuma Nr.": st.column_config.SelectboxColumn(
            options=[TUKSS] + apl_nr, help="Kuram apliecinājumam pieder nogabals (aktā)."),
    }, column_order=kol)


@st.cache_data(ttl=60, show_spinner=False)
def _mapes_ieraksti(nosaukums: str) -> list[dict]:
    g = glabatuve()
    return g.ligumu_saraksts(nosaukums) if g else []


def _lidzigi_mape(nosaukums: str | None) -> None:
    """Brīdina, ja Līgumu mapē jau ir līgums par tādu pašu īpašumu (lai netaisa dublikātus).
    Katru ierakstu rāda vienreiz (lgx_dubl_raditi notīra lapas sākumā)."""
    nos = _s(nosaukums)
    if len(nos) < 3:
        return
    norm = lambda x: re.sub(r"[\W_]+", "", x).lower()  # noqa: E731
    raditi = ss.setdefault("lgx_dubl_raditi", set())
    try:
        ieraksti = [r for r in _mapes_ieraksti(nos) if r["id"] != ss.get("lg_id") and r["id"] not in raditi
                    and any(norm(x) == norm(nos) for x in (r["ipasums"] or "").split(","))]
    except Exception:  # noqa: BLE001
        return
    if not ieraksti:
        return
    from ligumu_gen.definicija import NOKLUSETAS_DEFINICIJAS
    from views.ligumi_mape import _atvert
    for r in ieraksti[:3]:
        raditi.add(r["id"])
        veids = NOKLUSETAS_DEFINICIJAS.get(r["veids"], {}).get("mape", r["veids"])
        k1, k2 = st.columns([6, 1], vertical_alignment="center")
        k1.info(f"Līgumu mapē jau ir: **{veids} – {r['ipasums']}** · {r['nosaukums'] or '—'} · "
                f"{STATUSI.get(r['statuss'], r['statuss'])} · {r['autors'] or '—'}, {(r['mainits'] or '')[:10]}",
                icon=":material/content_copy:")
        k2.button(":material/open_in_new: Atvērt", key=f"lgb_dubl_{r['id']}", on_click=_atvert, args=(r["id"],),
                  use_container_width=True, help="Atver saglabāto līgumu (šīs formas dati tiks aizstāti).")


def _pasvaldibu_epasti(rekv: dict) -> dict:
    return {k.lower(): v for k, v in (rekv.get("pasvaldibu_epasti") or {}).items()}


def _zemes_bloks(defin: dict, rekv: dict) -> None:
    """Zemes pirkums: nekustamais īpašums, no kura atdala zemes vienību; LIZ; dati iesniegumiem."""
    with st.container(border=True):
        st.markdown("#### :material/landscape: Nekustamais īpašums un atdalāmā zemes vienība")
        c = st.columns(4, vertical_alignment="bottom")
        c[0].text_input("Īpašuma nosaukums", key="lg_ipasuma_nosaukums", placeholder="Mežpurvi")
        c[1].text_input("Pagasts", key="lg_pagasts", placeholder="bez vārda “pagasts”")
        c[2].text_input("Novads", key="lg_novads", placeholder="bez vārda “novads”")
        c[3].text_input("Kadastra Nr.", key="lg_kadastra_nr")
        _lidzigi_mape(ss.get("lg_ipasuma_nosaukums"))
        ss.setdefault("lg_liz", False)
        _rindas([
            lambda c: c.text_input("ZG pagasts", key="lg_zg_pagasts", placeholder=ss.get("lg_pagasts") or "= pagasts",
                                   help="Zemesgrāmatas pagasts; tukšs — tas pats, kas īpašuma pagasts."),
            lambda c: c.text_input("ZG nodalījuma Nr.", key="lg_zg_nodalijums"),
            lambda c: c.text_input("Rajona tiesa", key="lg_rajona_tiesa", placeholder="Zemgales",
                                   help="“… iesniedzams Zemgales rajona tiesas zemesgrāmatā”"),
            lambda c: c.selectbox("Lauksaimniecības zeme", [False, True], key="lg_liz",
                                  format_func=lambda x: "Ir LIZ (Altum)" if x else "Nav LIZ",
                                  help="Ja īpašumā ir lauksaimniecībā izmantojamā zeme — līgumā Altum "
                                       "pirmpirkuma tiesību punkti."),
        ])
        epasti = _pasvaldibu_epasti(rekv)
        if not _s(ss.get("lg_pasvaldibas_epasts")) and epasti.get(_s(ss.get("lg_novads")).lower()):
            ss.lg_pasvaldibas_epasts = epasti[_s(ss.lg_novads).lower()]
        ss.setdefault("lg_zv_platiba", None)
        nos = _s(ss.get("lg_ipasuma_nosaukums"))
        lauki = [
            lambda c: c.text_input("Zemes vienības kad. apz.", key="lg_zv_kadastrs",
                                   help="Atdalāmās zemes vienības kadastra apzīmējums"),
            lambda c: c.number_input("Platība, ha", min_value=0.0, step=0.1, format="%.2f", key="lg_zv_platiba"),
            lambda c: c.text_input("Jaunā īpašuma nosaukums", key="lg_jaunais_nosaukums",
                                   placeholder=f"{nos} mežs" if nos else "tukšs — ierakstīs paši",
                                   help="Pašvaldības iesniegumam. Tukšs — iesniegumā paliek vieta, ko aizpildīt."),
            lambda c: c.text_input("Pašvaldības e-pasts", key="lg_pasvaldibas_epasts",
                                   help="Iesniegumam pašvaldībai; atceras katram novadam."),
        ]
        pard = _pard_ids()
        if len(pard) > 1:
            for n, pu in enumerate(pard, 1):
                vards = _s(ss.get(f"lg_p_{pu}_vards"))
                lauki.append(lambda c, pu=pu, n=n, vards=vards: c.text_input(
                    f"Daļa — {vards or f'{n}. pārdevējs'}", key=f"lg_dala_{pu}", placeholder=f"1/{len(pard)}",
                    help="Domājamā daļa no īpašuma (1/2, 1/3, 0,25 …). Tukšs — visiem vienādās daļās."))
        _rindas(lauki)


def _atcereties_pasvaldibu(rekv: dict, dati: LigumaDati) -> None:
    """Pašvaldības e-pastu saglabā rekvizītos (nākamreiz aizpildīsies pats)."""
    if not (dati.novads and dati.pasvaldibas_epasts):
        return
    epasti = dict(rekv.get("pasvaldibu_epasti") or {})
    if epasti.get(dati.novads) == dati.pasvaldibas_epasts:
        return
    g = glabatuve()
    if g is None:
        return
    from ligumu_gen.definicija import ATSLEGA_REKVIZITI
    epasti[dati.novads] = dati.pasvaldibas_epasts
    try:
        g.saglabat_iestatijumu(ATSLEGA_REKVIZITI, {**rekv, "pasvaldibu_epasti": epasti}, _autors())
        for k in ("ligumi_def", "ligumi_rekv", "ligumi_def_meta", "ligumi_word"):   # ieladet() no jauna
            ss.pop(k, None)
    except Exception:  # noqa: BLE001 — nav kritiski
        pass


def _ipasuma_bloks(defin: dict, rekv: dict) -> None:
    pirkums = bool(defin.get("apliecinajumi"))
    ids = list(ss.get("lg_ip_ids", []))
    vairaki = bool(ids)
    rokas = bool(defin.get("rokas_nauda_vienmer") or ss.get("lg_prieksligums"))
    vmd = pirkums or (bool(defin.get("taksacija")) and bool(ss.get("lg_taksacija")))
    with st.container(border=True):
        st.markdown("#### :material/forest: " + ("Nekustamie īpašumi un cirsmas" if vairaki
                                                 else "Nekustamais īpašums un cirsma"))
        apl_nr: list[str] = []
        if pirkums:
            st.markdown("**Ciršanas apliecinājumi** — pievieno VMD apliecinājuma PDF: tas būs līguma 1. pielikums, "
                        "un dati aizpildīsies automātiski.")
            st.file_uploader("Apliecinājumu PDF", type="pdf", accept_multiple_files=True,
                             key=f"lgu_apl_{ss.get('lgu_v', 0)}", on_change=_pievienot_apliecinajumus,
                             label_visibility="collapsed")
            if ss.get("lg_zinojums"):
                st.info(ss.pop("lg_zinojums"), icon=":material/auto_awesome:")
            _pielikumu_saraksts()
            datums = r"^(\d{1,2}\.\d{1,2}\.\d{4}\.?)?$"
            apl = _tabula("lgt_apl", {
                "Izdots": st.column_config.TextColumn(help="dd.mm.gggg", validate=datums),
                "Derīgs līdz": st.column_config.TextColumn(help="dd.mm.gggg", validate=datums),
            })
            apl_nr = [_s(r["Apliecinājuma Nr."]) for r in apl if _s(r["Apliecinājuma Nr."])]

        for j, uid in enumerate([None] + ids, 1):
            if vairaki:
                with st.container(border=True):
                    _ipasuma_kartite(j, uid, defin, rekv, vmd, apl_nr, True, rokas)
            else:
                _ipasuma_kartite(j, uid, defin, rekv, vmd, apl_nr, False, rokas)
        st.button(":material/add_home: Pievienot īpašumu", on_click=_pievienot_ipasumu,
                  help="Līgumā vairāki nekustamie īpašumi — katram sava cirsma un summa.")

        if defin.get("pielikums"):
            st.markdown(f"**{defin['pielikums']}**")
            st.file_uploader(defin["pielikums"], type=PIELIKUMU_TIPI, accept_multiple_files=True,
                             key=f"lgu_pl_{ss.get('lgu_v', 0)}", on_change=_pievienot_pielikumu,
                             label_visibility="collapsed")
            _pielikumu_saraksts()


def _samaksas_bloks(defin: dict, rekv: dict) -> None:
    with st.container(border=True):
        st.markdown("#### :material/euro: Pirkuma summa")
        for k, v in (("lg_summa", None), ("lg_termins", 10), ("lg_rokas_termins", 10), ("lg_rokas_kopa", None),
                     ("lg_saskanojuma_dienas", 10), ("lg_prieksliguma_datums", None), ("lg_prieksligums", False)):
            ss.setdefault(k, v)
        vairaki = bool(ss.get("lg_ip_ids")) and not defin.get("zeme")
        dati = _dati(defin)
        lauki = []
        if vairaki:
            kopa = T.eiro(dati.summa) if dati.summa else "—"
            lauki.append(lambda c: c.text_input("Pirkuma summa, EUR", value=kopa, disabled=True,
                                                help="Kopā par visām Cirsmām (summas — pie īpašumiem)."))
        else:
            lauki.append(lambda c: c.number_input("Pirkuma summa, EUR", min_value=0.0, step=100.0, format="%.2f",
                                                  key="lg_summa"))
        rokas = bool(defin.get("rokas_nauda_vienmer") or ss.get("lg_prieksligums"))
        if defin.get("zeme"):
            lauki.append(lambda c: c.number_input("Samaksas termiņš, d.d.", min_value=1, max_value=90,
                                                  key="lg_termins", help="Darba dienas pēc līguma parakstīšanas."))
            if ss.get("lg_liz"):
                ss.setdefault("lg_altum_summa", None)
                lauki.append(lambda c: c.number_input("Altum atlīdzināmie ieguldījumi, EUR", min_value=0.0,
                                                      step=50.0, format="%.2f", key="lg_altum_summa",
                                                      help="Notārs, apsekošana, izpēte, novērtēšana — ja Altum "
                                                           "izmanto pirmpirkuma tiesības."))
        elif defin.get("rokas_nauda_vienmer"):
            if not vairaki:
                lauki.append(lambda c: c.number_input("Rokas nauda, EUR", min_value=0.0, step=100.0, format="%.2f",
                                                      key="lg_rokas_kopa", help="Kopā visiem pārdevējiem."))
            lauki.append(lambda c: c.number_input("Rokas nauda, d.d.", min_value=1, max_value=90,
                                                  key="lg_rokas_termins", help="Rokas naudas samaksa — darba "
                                                  "dienas pēc priekšlīguma noslēgšanas."))
            lauki.append(lambda c: c.number_input("Atlikums, d.d.", min_value=1, max_value=90, key="lg_termins",
                                                  help="Pārējās summas samaksa — darba dienas pēc Cirsmas "
                                                       "pirkuma līguma noslēgšanas."))
        else:
            lauki.append(lambda c: c.number_input("Samaksas termiņš, d.d.", min_value=1, max_value=90,
                                                  key="lg_termins", help="Darba dienas pēc līguma noslēgšanas."))
            lauki.append(lambda c: c.selectbox("Priekšlīgums", [False, True], key="lg_prieksligums",
                                               format_func=lambda x: "Bija (rokas nauda)" if x else "Nebija"))
            if rokas:
                lauki.append(lambda c: c.date_input("Priekšlīguma datums", key="lg_prieksliguma_datums",
                                                    format="DD.MM.YYYY"))
                if not vairaki:
                    lauki.append(lambda c: c.number_input("Samaksātā rokas nauda, EUR", min_value=0.0, step=100.0,
                                                          format="%.2f", key="lg_rokas_kopa",
                                                          help="Kopā visiem pārdevējiem."))
        _rindas(lauki)
        if dati.summa and (not defin.get("bez_iin") or dati.daudzskaitlis):
            maks = sagatavot(defin, dati, rekv).maksajumi
            r = [{"Pārdevējs": p.vards or "—", "Summa": T.eiro(m.summa), "IIN": T.eiro(m.iin),
                  "Rokas nauda": T.eiro(m.rokas_nauda), "Pārskaitīt": T.eiro(m.atlikums)}
                 for p, m in zip(dati.pardeveji, maks)]
            for x in r:
                if not dati.prieksligums:
                    x.pop("Rokas nauda")
                if defin.get("bez_iin"):
                    x.pop("IIN")
            st.dataframe(pd.DataFrame(r), hide_index=True, use_container_width=True)


def _kontaktu_bloks(defin: dict, rekv: dict) -> None:
    with st.container(border=True):
        st.markdown("#### :material/handshake: Kontakti")
        try:
            if st.user.get("is_logged_in"):
                ss.setdefault("lg_kontakts_vards", st.user.get("name") or "")
                ss.setdefault("lg_kontakts_epasts", st.user.get("email") or "")
        except Exception:  # noqa: BLE001
            pass
        agenti = rekv.get("agenti") or []
        k1, k2, k3, k4 = st.columns(4, vertical_alignment="bottom")
        if agenti:
            if ss.get("lg_agents") is not None and ss.lg_agents >= len(agenti):
                ss.lg_agents = None
            k1.selectbox("Aģents", range(len(agenti)), key="lg_agents", index=None,
                         format_func=lambda i: agenti[i].get("vards", ""), on_change=_izveleties_agentu,
                         placeholder="Izvēlies…", help="Aizpilda Pircēja kontaktpersonu. Sarakstu papildina "
                                                       "Sagataves → Rekvizīti.")
        k2.text_input("Pircēja kontaktpersona", key="lg_kontakts_vards")
        k3.text_input("Tālrunis", key="lg_kontakts_talrunis")
        k4.text_input("E-pasts", key="lg_kontakts_epasts")
        if any("{saskanojuma_dienas" in v["teksts"] for s in defin["sadalas"] for p in s["punkti"]
               for v in p["varianti"]):
            k1, *_ = st.columns(4, vertical_alignment="bottom")
            k1.number_input("Saskaņojumi, d.d.", min_value=1, max_value=90, key="lg_saskanojuma_dienas",
                            help="Darba dienas, kurās Pārdevējs iesniedz krautuvju/ceļu saskaņojumus.")


def _rezultati(dati: LigumaDati) -> None:
    faili = ss.get("lgr_faili")
    if not faili:
        return
    with st.container(border=True):
        st.markdown("**Gatavie dokumenti**")
        mime = {"docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                "pdf": "application/pdf"}
        ikonas = {"docx": "article", "xlsx": "table_chart", "pdf": "picture_as_pdf"}
        for nos, b in faili.items():
            ext = nos.rsplit(".", 1)[-1].lower()
            st.download_button(f":material/{ikonas.get(ext, 'image')}: {nos}", b, file_name=nos,
                               mime=mime.get(ext), key=f"lgr_{nos}")
        st.download_button(":material/folder_zip: Visi vienā ZIP", zip_arhivs(faili),
                           file_name=f"ligums_{(_ipasumu_nosaukumi(dati).replace(', ', '_') or 'dokumenti')}.zip",
                           mime="application/zip", type="primary", key="lgr_zip")


def lapa() -> None:
    paturet_stavokli()
    ss.lgx_dubl_raditi = set()
    visas, rekv = ieladet()
    if ss.get("lg_veids") not in visas:
        ss.lg_veids = next(iter(visas))
    defin = visas[ss.lg_veids]
    parst = rekv.get("parstavji") or []

    _augsas_josla(defin)
    _ligums_bloks(visas, defin, parst)
    defin = visas[ss.lg_veids]

    with st.container(border=True):
        st.markdown("#### :material/person: Pārdevēji")
        ids = _pard_ids()
        for n, uid in enumerate(ids, 1):
            _pardeveja_kartite(n, uid, len(ids) > 1, bool(defin.get("akts_un_izzina")), not defin.get("bez_iin"))
        st.button(":material/person_add: Pievienot pārdevēju", on_click=_pievienot_pardeveju)

    if defin.get("zeme"):
        _zemes_bloks(defin, rekv)
    else:
        _ipasuma_bloks(defin, rekv)
    _samaksas_bloks(defin, rekv)
    if any(p.get("tips") == "kontakti" for s in defin["sadalas"] for p in s["punkti"]):
        _kontaktu_bloks(defin, rekv)

    dati = _dati(defin)
    with st.expander(":material/format_list_numbered: Līguma punkti — varianti, labojumi, priekšskatījums"):
        _punktu_izvele(defin, dati)
        dati = _dati(defin)

    sag = sagatavot(defin, dati, rekv)
    sakts = bool(dati.summa or dati.ipasuma_nosaukums or dati.vairaki_ipasumi or any(p.vards for p in dati.pardeveji))
    bridin = bridinajumi(dati, rekv, defin) if sakts else []   # tukšai formai brīdinājumus nerāda
    trukst = [LAUKU_APRAKSTI.get(x, x) for x in sag.trukst if not x.endswith("_vardiem")]
    if trukst and sakts:
        bridin.append("Neaizpildīts (dokumentā būs ________): " + ", ".join(dict.fromkeys(trukst)))
    if bridin:
        st.warning("\n".join(f"- {b}" for b in bridin), icon=":material/warning:")

    k1, k2, _ = st.columns([1.3, 1, 2.7], vertical_alignment="center")
    ar_pdf = pdf_pieejams() and k2.checkbox("Arī PDF")
    if k1.button(":material/description: Sagatavot dokumentus", type="primary", use_container_width=True):
        with st.spinner("Sagatavoju dokumentus…"):
            faili = generet_paketi(defin, dati, rekv, word_sagatave(defin["id"]))
            if ar_pdf:
                faili.update(uz_pdf(faili))
        ss.lgr_faili = faili
        if defin.get("zeme"):
            _atcereties_pasvaldibu(rekv, dati)
        if glabatuve() is not None and _saglabat_mape(defin, dati, "sagatavots"):
            st.toast("Saglabāts Līgumu mapē", icon=":material/folder:")
    _rezultati(dati)
