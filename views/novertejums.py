"""UI: Cirsmas novērtējums — summu kalkulators cirsmas novērtējumiem (PDF, skenēti PDF, foto, Word).

Nav atsevišķa lapa — to izsauc views/mezs.py kā datu avota režīmu. Skenētiem dokumentiem
(OCR) blakus attēlam ir labojama tabula — lai varētu izlabot rokrakstu vai šaubīgu šūnu.
"""
from __future__ import annotations

import copy
import hashlib

import pandas as pd
import streamlit as st

from cirsma.novertejums import (
    FORMATS_PARDODAMA,
    RADITAJI,
    SUGU_SUMMEJAMAS,
    Novertejums,
    dublikati,
    fmt,
    kartot,
    kopsummas,
    parse_novertejums_failu,
    rindas_vertibas,
    sugu_kopsavilkums,
    vertet,
)
from cirsma.ocr import OcrNavPieejams
from views.kopigi import aktivais_cenradis, faili_uz_json, saglabasanas_bloks

_SEC = list(RADITAJI)


FAILU_TIPI = ["pdf", "docx", "jpg", "jpeg", "png", "tif", "tiff", "bmp", "webp"]
OCR_KOLONNAS = {"suga": "Suga", "skaits": "Koku sk.", "kraja": "Krāja", "lietkoksne": "Lietkoksne",
                "ip_kval": "Īp.kval.", "resna": "Resnā", "videja": "Vidējā", "tieva": "Tievā",
                "p_malka": "P.malka", "malka": "Malka", "atlikumi": "Atlikumi", "pardosanai": "Pārdod."}


@st.cache_data(show_spinner="Nolasa dokumentu… (skenētiem — atpazīst tekstu, ~5 s lapā)", max_entries=64)
def _nolasit(dati: bytes, fails: str, _hash: str) -> list[Novertejums]:
    return parse_novertejums_failu(dati, fails)


def _ocr_atsl(n: Novertejums, h: str) -> str:
    return f"{h}|{n.lapa or 0}"


def _piemerot_labojumus(n: Novertejums, lab: dict | None) -> Novertejums:
    """Lietotāja labojumi skenētā dokumenta nolasījumam (galvene un sugu tabula)."""
    if not lab:
        return n
    if lab.get("platiba") is not None:
        n.platiba = lab["platiba"]
    if lab.get("nogabali") is not None:
        n.nogabali = [x.strip() for x in str(lab["nogabali"]).replace(",", ";").split(";") if x.strip()]
    if lab.get("kvartals") is not None:
        n.kvartals = str(lab["kvartals"]).strip()
    if lab.get("sugas") is not None:
        n.sugas = [dict(r) for r in lab["sugas"]]
        lauki = [k for k in SUGU_SUMMEJAMAS if any(r.get(k) is not None for r in n.sugas)]
        n.kopa = dict(n.kopa or {}, **{k: round(sum(r.get(k) or 0 for r in n.sugas), 2) for k in lauki})
        n.kopa["skaits"] = int(sum(r.get("skaits") or 0 for r in n.sugas))
        n.koku_skaits, n.cirsmas_kraja = n.kopa["skaits"], n.kopa.get("kraja")
    return n


def _iestatijumi() -> list[str]:
    ss = st.session_state
    for k in _SEC:
        ss.setdefault(f"nov_radit_{k}", RADITAJI[k]["default"])
    ss.setdefault("nov_radit_sugas", False)

    with st.popover(":material/tune:", help="Kuras summas rādīt"):
        st.markdown("**Rādāmās summas**")
        for k in _SEC:
            r = RADITAJI[k]
            st.toggle(f"{r['label']} ({r['unit']})", key=f"nov_radit_{k}",
                      disabled=r.get("locked", False))
        st.divider()
        st.toggle("Pa sugām — arī koku skaits un sortimentu grupas", key="nov_radit_sugas")
        if st.button("Atjaunot noklusējumu", use_container_width=True):
            for k in _SEC:
                ss[f"nov_radit_{k}"] = RADITAJI[k]["default"]
            ss["nov_radit_sugas"] = False
            st.rerun()
    return [k for k in _SEC if ss[f"nov_radit_{k}"]]


def _kol(k: str) -> str:
    return f"{RADITAJI[k]['label']}, {RADITAJI[k]['unit']}"


def _tabula(df: pd.DataFrame, formati: dict, kopa_kolonna: str | None = None) -> None:
    """Tabula latviskā skaitļu formātā: tukšās šūnas "—" (nevis "None"), skaitļi pa labi,
    KOPĀ rinda (ja kopa_kolonna) treknrakstā."""
    df = df.copy()
    for k, f in formati.items():
        df[k] = df[k].map(f)
    stils = df.style
    if kopa_kolonna:
        stils = stils.apply(lambda r: ["font-weight: 700"] * len(r) if r[kopa_kolonna] == "KOPĀ"
                            else [""] * len(r), axis=1)
    st.dataframe(stils, hide_index=True, use_container_width=True,
                 column_config={k: st.column_config.TextColumn(alignment="right") for k in formati})


def render() -> None:
    teksts, zobrats = st.columns([20, 1])
    with teksts:
        st.caption(
            "Ievelc vienu vai vairākus **cirsmas novērtējumus** — Mežvērtes (viens nogabals) vai "
            "pārdodamo cirsmu (daudz cirsmu vienā PDF), arī skenētus, nofotografētus vai Word failā. "
            "Sistēma saskaita nogabalus un platības; ar :material/tune: vari ieslēgt arī vērtības, krājas, "
            "sortimentus u.c."
        )
    with zobrats:
        raditaji = _iestatijumi()

    augsupladeti = st.file_uploader(
        "Cirsmas novērtējumi — PDF, skenēts PDF, foto vai Word", type=FAILU_TIPI,
        accept_multiple_files=True, key="nov_faili",
        help="Skenētus un nofotografētus novērtējumus sistēma nolasa ar teksta atpazīšanu (OCR) un pārbauda "
             "pēc tabulas kontrolsummām; blakus attēlam nolasīto var izlabot.")
    ss = st.session_state
    if augsupladeti:
        faili = [(f.name, f.getvalue()) for f in augsupladeti]
        ss.nov_faili_sesija = faili              # lai paliek, pārslēdzot lapas
    elif ss.get("nov_faili_sesija"):
        faili = ss.nov_faili_sesija
        k1, k2 = st.columns([4, 1])
        k1.caption(":material/folder_open: Izmanto iepriekš atvērtos failus: "
                   + ", ".join(n for n, _ in faili))
        if k2.button(":material/close: Notīrīt", use_container_width=True):
            ss.pop("nov_faili_sesija", None)
            ss.pop("pv_ielad_novertejums", None)
            st.rerun()
    else:
        st.info(":material/upload: Ievelc šeit cirsmas novērtējumus — PDF, skenētus PDF, foto (JPG, PNG) "
                "vai Word failus (var vairākus uzreiz).")
        return

    ss.setdefault("nov_ocr_lab", {})
    novertejumi: list[Novertejums] = []
    ocr_dok: list[tuple[str, Novertejums]] = []
    for nosaukums, dati in faili:
        h = hashlib.md5(dati).hexdigest()
        try:
            for n in _nolasit(dati, nosaukums, h):
                n = copy.deepcopy(n)
                if n.ocr:
                    n = _piemerot_labojumus(n, ss.nov_ocr_lab.get(_ocr_atsl(n, h)))
                    ocr_dok.append((_ocr_atsl(n, h), n))
                novertejumi.append(n)
        except OcrNavPieejams as e:
            st.error(f"**{nosaukums}**: {e}")
        except Exception as e:  # noqa: BLE001 — rādām lietotājam, turpinām ar pārējiem
            st.error(f"**{nosaukums}**: neizdevās nolasīt — {e}")
    if not novertejumi:
        return

    dup = dublikati(novertejumi)
    if dup:
        st.warning("Tas pats nogabals ir vairākās cirsmās (summās ieskaitīts katru reizi): "
                   + "; ".join(dup))
    for n in novertejumi:
        for b in n.bridinajumi:
            if not (n.ocr and b.startswith(("ℹ", "✎", "⚠ OCR"))):   # skenētiem — pārbaudes blokā
                st.warning(f"**{n.avots}**: {b}")
    if ocr_dok:
        _ocr_parbaude(ocr_dok)

    novertejumi = kartot(novertejumi)
    rindas = [rindas_vertibas(n) for n in novertejumi]
    kop = kopsummas(rindas)

    bez_eur = sum(1 for r in rindas if r["vertiba_kopa"] is None)
    if bez_eur and any(RADITAJI[k].get("eur") for k in raditaji):
        if bez_eur == len(rindas):
            st.info("Šajos PDF nav € vērtību (pārdodamo cirsmu formātā ir tikai apjomi m³).")
        else:
            st.info(f"{bez_eur} no {len(rindas)} cirsmām nav € vērtību — € summās tās nav iekļautas.")

    # --- Vērtība pēc sortimentiem (kalkulators) ---
    _vertibas_sadala(novertejumi)

    # --- Kopsummas ---
    st.subheader("Kopsummas no novērtējumiem")
    pa_rindai = 5
    for i in range(0, len(raditaji), pa_rindai):
        kolonnas = st.columns(pa_rindai)
        for kol, k in zip(kolonnas, raditaji[i:i + pa_rindai]):
            kol.metric(_kol(k), fmt(kop.get(k), RADITAJI[k]["dec"]))

    pa_ipasumiem: dict[str, int] = {}
    for n, r in zip(novertejumi, rindas):
        pa_ipasumiem[n.ipasuma_nosaukums] = pa_ipasumiem.get(n.ipasuma_nosaukums, 0) + r["nogabali"]
    st.caption(" · ".join(f"**{k}**: {v} nog." for k, v in pa_ipasumiem.items()))

    # --- Pa sugām (visi novērtējumi kopā) ---
    _pa_sugam(novertejumi, detalizeti=bool(ss.get("nov_radit_sugas")))

    # --- Pa cirsmām / nogabaliem ---
    st.subheader("Pa nogabaliem")
    ir_cirsmu_nr = any(n.formats == FORMATS_PARDODAMA for n in novertejumi)
    tabulas = [k for k in raditaji if k not in ("nogabali", "cirsmas")]
    ieraksti = []
    for n, r in zip(novertejumi, rindas):
        ier = {"Īpašums": n.ipasuma_nosaukums}
        if ir_cirsmu_nr:
            ier["Cirsma"] = f"nr. {n.cirsmas_nr}" if n.cirsmas_nr else ""
        ier["Nogabals"] = n.nosaukums
        ier["Nog. sk."] = r["nogabali"]
        ier.update({_kol(k): r.get(k) for k in tabulas})
        ieraksti.append(ier)
    kop_ier = {"Īpašums": "KOPĀ"}
    if ir_cirsmu_nr:
        kop_ier["Cirsma"] = f"{len(novertejumi)} cirsm."
    kop_ier["Nogabals"] = ""
    kop_ier["Nog. sk."] = kop["nogabali"]
    kop_ier.update({_kol(k): kop.get(k) for k in tabulas})
    df = pd.DataFrame(ieraksti + [kop_ier])

    formati = {_kol(k): (lambda v, d=RADITAJI[k]["dec"]: fmt(v, d)) for k in tabulas}
    formati["Nog. sk."] = lambda v: fmt(v, 0)
    _tabula(df, formati, kopa_kolonna="Īpašums")

    csv = df.to_csv(index=False, sep=";", decimal=",").encode("utf-8-sig")
    st.download_button(":material/download: Lejupielādēt CSV", csv,
                       file_name="cirsmas_novertejums_kopsavilkums.csv", mime="text/csv")

    v = ss.get("novertejuma_vertiba") or {}
    kadastri = v.get("kadastri") or []
    with st.container(border=True):
        saglabasanas_bloks(
            "novertejums", noklusetais=v.get("nosaukums") or "Cirsmas novērtējums",
            kadastrs=kadastri[0] if kadastri else None,
            dati_fn=lambda: {"faili": faili_uz_json(faili), "kadastri": kadastri,
                             "ocr_labojumi": dict(ss.get("nov_ocr_lab") or {})},
            kopsavilkums={"m3": v.get("m3"), "max_summa": v.get("max_summa"),
                          "cena_eur_m3": (v["max_summa"] / v["m3"]) if v.get("m3") else None,
                          "platiba_ha": v.get("platiba"), "nogabali": len(novertejumi),
                          "datu_avots": "novērtējums"},
            virsraksts="Saglabāt novērtējumu")


_SUGU_KOLONNAS = {"suga": "Suga", "skaits": "Koku skaits", "kraja": "Krāja, m³", "lietkoksne": "Lietkoksne, m³",
                  "resna": "Resnā, m³", "videja": "Vidējā, m³", "tieva": "Tievā, m³", "p_malka": "P.malka, m³",
                  "malka": "Malka, m³", "atlikumi": "Atlikumi, m³", "pardosanai": "Pārdošanai, m³",
                  "dala": "Daļa, %"}
_SUGU_PAMATA = ["suga", "kraja", "lietkoksne", "malka", "pardosanai", "dala"]


def _pa_sugam(novertejumi: list[Novertejums], detalizeti: bool) -> None:
    """Apjoms pa sugām visiem ielādētajiem novērtējumiem kopā (+ KOPĀ rinda)."""
    st.subheader("Apjoms pa sugām")
    rindas, bez_sugam = sugu_kopsavilkums(novertejumi)
    if not rindas:
        st.caption("Sugu tabulas novērtējumos netika nolasītas.")
        return
    kolonnas = list(_SUGU_KOLONNAS) if detalizeti else _SUGU_PAMATA
    kolonnas = [k for k in kolonnas if k == "suga" or any(r.get(k) is not None for r in rindas)]
    kopa = {"suga": "KOPĀ", "dala": 100.0 if any(r["dala"] is not None for r in rindas) else None}
    for k in kolonnas:
        if k not in kopa:
            v = [r[k] for r in rindas if r.get(k) is not None]
            kopa[k] = (sum(v) if k == "skaits" else round(sum(v), 2)) if v else None
    df = pd.DataFrame([{k: r.get(k) for k in kolonnas} for r in rindas + [kopa]]).rename(columns=_SUGU_KOLONNAS)
    formati = {_SUGU_KOLONNAS[k]: (lambda v, d=(0 if k == "skaits" else 1 if k == "dala" else 2): fmt(v, d))
               for k in kolonnas if k != "suga"}
    _tabula(df, formati, kopa_kolonna="Suga")
    if bez_sugam:
        st.warning(f"{bez_sugam} no {len(novertejumi)} novērtējumiem sugu tabula nav nolasīta — "
                   "to apjoms šajā tabulā nav ieskaitīts.")


def _ocr_parbaude(ocr_dok: list[tuple[str, Novertejums]]) -> None:
    """Skenēto dokumentu nolasītais blakus attēlam — ar iespēju izlabot."""
    ss = st.session_state
    bridin = sum(1 for _, n in ocr_dok for b in n.bridinajumi if b.startswith("⚠"))
    labots = sum(1 for a, _ in ocr_dok if ss.nov_ocr_lab.get(a))
    virsr = (f":material/document_scanner: Skenētie dokumenti ({len(ocr_dok)}) — pārbaudi nolasīto"
             + (f" · ⚠ {bridin}" if bridin else "") + (f" · ✎ {labots} laboti" if labots else ""))
    with st.expander(virsr, expanded=bool(bridin) or any(n.platiba is None for _, n in ocr_dok)):
        for i, (atsl, n) in enumerate(ocr_dok):
            if i:
                st.divider()
            k_att, k_dati = st.columns([2, 3], gap="medium")
            if n.attels:
                k_att.image(n.attels, use_container_width=True, caption=n.avots)
            with k_dati:
                st.markdown(f"**{n.avots}** · {n.formats}"
                            + (f" · {n.ipasuma_nosaukums}" if n.saimnieciba or n.kadastrs else ""))
                for b in n.bridinajumi:
                    (st.warning if b.startswith("⚠") else st.caption)(b)
                lab = dict(ss.nov_ocr_lab.get(atsl) or {})
                g1, g2, g3 = st.columns(3)
                plat = g1.number_input("Platība, ha", min_value=0.0, step=0.01, format="%.2f",
                                       value=n.platiba, key=f"ocr_pl_{atsl}")
                nog = g2.text_input("Nogabali", value=";".join(n.nogabali), key=f"ocr_nog_{atsl}",
                                    help="Atdala ar semikolu, piem., 1;2;4")
                kv = g3.text_input("Kvartāls", value=n.kvartals or "", key=f"ocr_kv_{atsl}")
                kol = [k for k in OCR_KOLONNAS if k == "suga" or any(k in r for r in n.sugas)]
                df = pd.DataFrame([{OCR_KOLONNAS[k]: r.get(k) for k in kol} for r in n.sugas])
                red = st.data_editor(df, key=f"ocr_tab_{atsl}", hide_index=True, use_container_width=True,
                                     num_rows="dynamic",
                                     column_config={OCR_KOLONNAS[k]: st.column_config.NumberColumn(format="%.2f")
                                                    for k in kol if k not in ("suga", "skaits")})
                if st.button(":material/check: Pielietot labojumus", key=f"ocr_ok_{atsl}",
                             help="Kopā rinda tiks pārrēķināta no sugām"):
                    sugas = []
                    for r in red.to_dict("records"):
                        if not r.get("Suga"):
                            continue
                        x = {"suga": str(r["Suga"]).strip()}
                        for k in kol[1:]:
                            v = r.get(OCR_KOLONNAS[k])
                            x[k] = None if v is None or v != v else (int(v) if k == "skaits" else float(v))
                        sugas.append(x)
                    lab.update(platiba=plat, nogabali=nog, kvartals=kv, sugas=sugas)
                    ss.nov_ocr_lab[atsl] = lab
                    st.rerun()
                if lab and st.button(":material/undo: Atjaunot nolasīto", key=f"ocr_atj_{atsl}"):
                    ss.nov_ocr_lab.pop(atsl, None)
                    for k in (f"ocr_pl_{atsl}", f"ocr_nog_{atsl}", f"ocr_kv_{atsl}", f"ocr_tab_{atsl}"):
                        ss.pop(k, None)
                    st.rerun()


def _vertibas_sadala(novertejumi: list[Novertejums]) -> None:
    """Precīza cirsmas vērtība: uzmērītie kubi pa sortimentiem × cenrāža cenas − izdevumi."""
    c = aktivais_cenradis()
    vertibas = [vertet(n, c) for n in novertejumi]
    st.subheader(":material/euro: Cirsmas vērtība pēc sortimentiem")
    st.caption("Kubi no novērtējuma (precīzi uzmērīti) → sortimenti pēc Cenrāža kartējuma "
               "(piem., skujkokiem Resnā = zāģbaļķi, Vidējā = sīkbaļķi, Tievā = tara, P. malka = "
               "papīrmalka) × cenas − izdevumi − peļņas rezerve. Cenas, izdevumus un kartējumu maini "
               "lapā **Cenrādis**.")
    m3 = sum(v.m3 for v in vertibas)
    ien = sum(v.ienemumi for v in vertibas)
    izd = sum(v.izdevumi_kopa for v in vertibas)
    maks = sum(v.max_summa for v in vertibas)
    platiba = sum(n.platiba or 0 for n in novertejumi)
    k = st.columns(5)
    k[0].metric("Pārdodamais apjoms", f"{fmt(m3, 2)} m³")
    k[1].metric("Ieņēmumi", f"{fmt(ien, 0)} €")
    k[2].metric("Izdevumi", f"{fmt(izd, 0)} €")
    k[3].metric("Max iegādes summa", f"{fmt(maks, 0)} €")
    k[4].metric("Cena", f"{fmt(maks / m3 if m3 else None, 2)} €/m³",
                help=f"{fmt(maks / platiba if platiba else None, 0)} €/ha")

    ieraksti = []
    for n, v in zip(novertejumi, vertibas):
        ieraksti.append({
            "Īpašums": n.ipasuma_nosaukums,
            "Pārdodams m³": v.m3, "Ieņēmumi €": v.ienemumi, "Izdevumi €": v.izdevumi_kopa,
            "Max summa €": v.max_summa, "€/m³": v.eur_m3, "€/ha": v.eur_ha,
            "Mežvērtes vērtība €": v.mezverte,
            "Starpība pret Mežvērti €": (round(v.ienemumi - v.izdevumi_kopa - v.mezverte, 2)
                                         if v.mezverte is not None else None),
            "Nogabals": n.nosaukums, "Platība ha": n.platiba,
        })
    df = pd.DataFrame(ieraksti)
    if not any(v.mezverte is not None for v in vertibas):     # nav Mežvērtes datu — kolonnas lieki
        df = df.drop(columns=["Mežvērtes vērtība €", "Starpība pret Mežvērti €"])
    _tabula(df, {c_: (lambda x: fmt(x, 2)) for c_ in df.columns if c_ not in ("Īpašums", "Nogabals")})
    if any(v.mezverte is not None for v in vertibas):
        st.caption("Starpība pret Mežvērti = (ieņēmumi − izdevumi) − Mežvērtes cirsmas vērtība.")
    for n, v in zip(novertejumi, vertibas):
        for b in v.bridinajumi:
            st.warning(f"**{n.avots}**: {b}")

    with st.expander("Sortimentu aprēķins"):
        rindas = [dict(r, Nogabals=n.nosaukums) for n, v in zip(novertejumi, vertibas) for r in v.rindas]
        if rindas:
            sdf = (pd.DataFrame(rindas).groupby(["Suga", "Sortiments", "Cena EUR/m³"], sort=False)
                   [["Apjoms m³", "Summa EUR"]].sum().reset_index())
            st.dataframe(sdf, hide_index=True, use_container_width=True,
                         column_config={"Apjoms m³": st.column_config.NumberColumn(format="%.2f"),
                                        "Summa EUR": st.column_config.NumberColumn(format="%.2f")})
    st.session_state.novertejuma_vertiba = {
        "m3": m3, "ienemumi": ien, "izdevumi": izd, "max_summa": maks, "platiba": platiba,
        "kadastri": sorted({n.kadastrs for n in novertejumi if n.kadastrs}),
        "nosaukums": ", ".join(dict.fromkeys(n.ipasuma_nosaukums for n in novertejumi)),
        "tabula": ieraksti,
    }
