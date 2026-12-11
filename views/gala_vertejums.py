"""Sadaļa "Gala vērtējums": apsekošanas akts (Excel) -> gala vērtējuma Excel ar formulām.

Prasības: I. Salinieks (SIA "Baltu Koks"), 2026. g. decembris. Loģika — gala_vertejums/ (akts, pārbaudes,
riski, aprēķins, Excel); šī lapa tikai savieno. Standarta cenas glabājas datubāzē (iestatījums
"gala_vertejums_cenas"); pārējās sadaļas un to cenrādis netiek ietekmētas. Stāvoklis: ss.gv_* atslēgas.
"""
from __future__ import annotations

import html

import pandas as pd
import streamlit as st

from atskaites.panelis import CSS as KARTISU_CSS      # vienotas KPI kartītes (kā Atskaitēs)
from gala_vertejums.akts import AktaKluda, nolasit
from gala_vertejums.apstakli import novertet
from gala_vertejums.aprekins import aprekinat
from gala_vertejums.excel import izveidot
from gala_vertejums.modelis import CIRTES_NOSAUKUMI, SORT_NOSAUKUMI, SORTIMENTI, SUGAS, SUGU_NOSAUKUMI, Cenas, Parametri
from gala_vertejums.parbaudes import BRID, KLUDA, OK, parbaudit, sk
from views.ikonas import ik
from views.kopigi import glabatuve, lietotajs

ss = st.session_state
ATSLEGA = "gala_vertejums_cenas"
ZALS, DZINTARS, SARKANS = "#16A34A", "#D97706", "#DC2626"      # lietotnes paletes krāsas
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
KOLONNAS = [SORT_NOSAUKUMI[k] for k in SORTIMENTI] + ["Izstrāde", "Transportēšana"]
ISIE = dict(zip(KOLONNAS, ["Zāģ./fin.", "Gulšņi", "Sīkbaļķis", "Tara", "Papīrm.", "Malka", "Izstrāde", "Transports"]))


# ------------------------------------------------------------------ standarta cenas

# Stāvoklis glabājas ne-logrīku atslēgās (gv__pelna, gv__zeme, gv__papildu, gv_cenas) — logrīku vērtības
# katrā palaidienā aizpilda no tām, atzvani ieraksta atpakaļ. Tā vērtības nepazūd, pārslēdzot lapas.

def _sakt() -> None:
    if "gv_standarts" not in ss:
        g = glabatuve()
        ier = g.iestatijums(ATSLEGA) if g else None
        ss.gv_standarts = Cenas.no_json(ier["vertiba"]) if ier else Cenas()
        ss.gv_meta = {"mainits": ier["mainits"], "autors": ier["autors"]} if ier else None
        ss.gv_cenas = Cenas.no_json(ss.gv_standarts.uz_json())
        ss.gv__pelna = round(ss.gv_standarts.pelnas_norma * 100, 2)
        ss.gv__zeme, ss.gv__papildu, ss.gv_versija = 0.0, 0.0, 0
    for k in ("pelna", "zeme", "papildu"):
        ss[f"gv_w_{k}"] = ss[f"gv__{k}"]


def _param(k: str) -> None:
    ss[f"gv__{k}"] = float(ss[f"gv_w_{k}"] or 0)


def _tabula_mainita() -> None:
    """Datu redaktora izmaiņas -> ss.gv_cenas; jauna atslēga, lai redaktors sāk no saglabātajām vērtībām."""
    izm = ss.get(f"gv_cenu_tabula_{ss.gv_versija}", {}).get("edited_rows", {})
    c = ss.gv_cenas
    for rinda, kol in izm.items():
        s = SUGAS[int(rinda)]
        for nos, v in kol.items():
            v = float(v or 0)
            if nos == "Izstrāde":
                c.izstrade[s] = v
            elif nos == "Transportēšana":
                c.transports[s] = v
            else:
                c.cenas[s][next(k for k in SORTIMENTI if SORT_NOSAUKUMI[k] == nos)] = v
    ss.gv_versija += 1


def _df(c: Cenas) -> pd.DataFrame:
    rindas = [[c.cenas[s][k] for k in SORTIMENTI] + [c.izstrade[s], c.transports[s]] for s in SUGAS]
    return pd.DataFrame(rindas, columns=KOLONNAS, index=pd.Index(SUGAS, name="Suga"))


def _cenas_mainitas() -> bool:
    a, b = ss.gv_cenas.uz_json(), ss.gv_standarts.uz_json()
    del a["pelnas_norma"], b["pelnas_norma"]
    return a != b or abs(ss.gv__pelna / 100 - ss.gv_standarts.pelnas_norma) > 1e-9


def _saglabat_standartu() -> None:
    g = glabatuve()
    if not g:
        return
    c = Cenas.no_json(ss.gv_cenas.uz_json())
    c.pelnas_norma = ss.gv__pelna / 100
    g.saglabat_iestatijumu(ATSLEGA, c.uz_json(), autors=lietotajs())
    ier = g.iestatijums(ATSLEGA)
    ss.gv_standarts, ss.gv_meta = c, {"mainits": ier["mainits"], "autors": ier["autors"]}
    st.toast("Standarta cenas saglabātas", icon=":material/save:")


def _atjaunot_standartu() -> None:
    ss.gv_cenas = Cenas.no_json(ss.gv_standarts.uz_json())
    ss.gv__pelna = round(ss.gv_standarts.pelnas_norma * 100, 2)
    ss.gv_versija += 1


def _cenu_avots() -> str:
    if _cenas_mainitas():
        return "standarta cenas ar šim vērtējumam mainītām vērtībām"
    m = ss.gv_meta
    if m:
        return f"standarta cenas (saglabātas {m['mainits'][:10]}{', ' + m['autors'] if m.get('autors') else ''})"
    return "standarta cenas pēc gala vērtējuma prasībām (2026. g. decembris)"


# ------------------------------------------------------------------ aprēķins (kešots)

@st.cache_data(show_spinner=False, max_entries=20)
def _akts(saturs: bytes, nosaukums: str):
    return nolasit(saturs, nosaukums)


@st.cache_data(show_spinner=False, max_entries=20)
def _sagatavot(saturs: bytes, nosaukums: str, cenas_json: dict, zeme: float, papildu: float, avots: str):
    akts = _akts(saturs, nosaukums)
    cenas = Cenas.no_json(cenas_json)
    par = Parametri(pelnas_norma=cenas.pelnas_norma, zemes_cena_ha=zeme, papildu_izmaksas=papildu)
    P = parbaudit(akts, cenas)
    apst = novertet(akts)
    rez = aprekinat(akts, cenas, par)
    fails = izveidot(akts, cenas, par, P, apst, rez, cenu_avots=avots)
    return akts, P, apst, rez, fails


# ------------------------------------------------------------------ attēlošana

def _kartites(rez) -> str:
    def k(nos, v, vien, z, apaksa=""):
        d = f'<div class="bk-d neitr"><span class="s">{html.escape(apaksa)}</span></div>' if apaksa else ""
        return (f'<div class="bk-kpi" title="{html.escape(nos)}: {sk(v)} {vien}"><div class="bk-l">{html.escape(nos)}'
                f'</div><div class="bk-v">{sk(v, z)}<small>{vien}</small></div>{d}</div>')
    return KARTISU_CSS + '<div class="bk-grid g4">' + "".join([
        k("Cērtamais apjoms", rez.apjoms, "m³", 2,
          f"{len(rez.cirtes)} {'cirtes veids' if len(rez.cirtes) == 1 else 'cirtes veidi'}"),
        k("Vērtība uz celma", rez.vertiba, "€", 0, f"{sk(rez.vertiba_m3)} €/m³"),
        k("Koksnes pirkuma cena", rez.koksnes_cena, "€", 0, f"{sk(rez.koksnes_cena_m3)} €/m³"),
        k("Gala pirkuma cena", rez.gala_cena, "€", 0, " · ".join(filter(None, [
            f"+ zeme {sk(rez.zemes_vertiba, 0)} €" if rez.zemes_vertiba else "",
            f"− papildu {sk(rez.papildu_izmaksas, 0)} €" if rez.papildu_izmaksas else ""])) or "bez zemes vērtības"),
    ]) + "</div>"


def _statuss_ik(statuss: str, veikta: bool = True) -> str:
    if not veikta:
        return ik("radio_button_unchecked", "#6b7280")
    return {OK: ik("check_circle", ZALS), BRID: ik("warning", DZINTARS), KLUDA: ik("error", SARKANS)}[statuss]


def _parbaudes(P) -> None:
    for p in P.saraksts:
        st.markdown(f"{_statuss_ik(p.statuss, p.veikta)}&nbsp; {p.nosaukums}", unsafe_allow_html=True)
        if p.pazinojumi:
            st.markdown("\n".join(f"- {'**' + z.vieta + '** — ' if z.vieta else ''}{z.teksts}" for z in p.pazinojumi))


def _riski(akts, apst) -> None:
    riski = [a for a in apst if a.risks]
    if not riski:
        st.markdown(f"{ik('check_circle', ZALS)}&nbsp; Aktā nav atzīmētu apstākļu, kas prasītu pārskatīt izmaksas.",
                    unsafe_allow_html=True)
    for a in riski:
        st.markdown(f"{ik('warning', DZINTARS)}&nbsp; **{a.raditajs}** — {a.vertiba}", unsafe_allow_html=True)
        st.caption(a.ietekme)
    with st.expander(f"Visi apstākļi no akta ({len(apst)})"):
        st.dataframe(pd.DataFrame([{"Rādītājs": a.raditajs, "Apsekošanas aktā": a.vertiba,
                                    "Risks": "jā" if a.risks else ""} for a in apst]),
                     hide_index=True, width="stretch")
    kom = [(n, akts.komentari.get(k)) for k, n in (("pievesana", "Pievešana, reljefs"), ("visparigi", "Vispārīgi"),
                                                    ("kaimini", "Kaimiņu īpašumi")) if akts.komentari.get(k)]
    if kom:
        with st.expander("Apsekotāja komentāri"):
            for n, t in kom:
                st.markdown(f"**{n}.** {t}")


def _aprekins(rez) -> None:
    rindas = [{"Cirtes veids": CIRTES_NOSAUKUMI[v], "Platība, ha": c.platiba, "Apjoms, m³": c.apjoms,
               "Ieņēmumi, €": c.ienemumi, "Izmaksas, €": c.izmaksas, "Vērtība uz celma, €": c.vertiba,
               "€/m³": c.vertiba_m3} for v, c in rez.cirtes.items()]
    rindas.append({"Cirtes veids": "Kopā", "Platība, ha": sum(c.platiba for c in rez.cirtes.values()),
                   "Apjoms, m³": rez.apjoms, "Ieņēmumi, €": rez.ienemumi, "Izmaksas, €": rez.izmaksas,
                   "Vērtība uz celma, €": rez.vertiba, "€/m³": rez.vertiba_m3})
    df = pd.DataFrame(rindas)
    st.dataframe(df.style.format({k: sk for k in df.columns if k != "Cirtes veids"}), hide_index=True,
                 width="stretch")
    st.caption(f"Koksnes pirkuma cena = vērtība uz celma × (1 − {sk(rez.pelnas_norma * 100)} %) · "
               f"gala cena = koksnes pirkuma cena + zemes vērtība − papildu izmaksas. "
               f"Sortimentu sadalījums pa sugām — Excel failā.")


def _cenu_tabula() -> None:
    st.data_editor(
        _df(ss.gv_cenas), key=f"gv_cenu_tabula_{ss.gv_versija}", width="stretch", on_change=_tabula_mainita,
        column_config={k: st.column_config.NumberColumn(ISIE[k], help=k, min_value=0.0, step=0.5, format="%.2f",
                                                        required=True) for k in KOLONNAS})
    st.caption("€/m³. " + " · ".join(f"{s} — {n}" for s, n in SUGU_NOSAUKUMI.items()))
    mainitas = _cenas_mainitas()
    m = ss.gv_meta
    if mainitas:
        st.caption(":material/edit: Cenas vai peļņas norma mainītas šim vērtējumam — saglabā kā standartu, ja tās "
                   "jālieto turpmāk.")
    elif m:
        st.caption(f"Standarts saglabāts {m['mainits'][:10]}" + (f" · {m['autors']}" if m.get("autors") else ""))
    else:
        st.caption("Sākotnējās standarta cenas (vēl nav mainītas).")
    b1, b2, _ = st.columns([1, 1, 1.4])
    b1.button("Saglabāt kā standartu", icon=":material/save:", on_click=_saglabat_standartu, width="stretch",
              disabled=not mainitas or glabatuve() is None,
              help="Cenas un peļņas norma visiem turpmākajiem vērtējumiem")
    b2.button("Atjaunot standartu", icon=":material/restart_alt:", on_click=_atjaunot_standartu, width="stretch",
              disabled=not mainitas)


# ------------------------------------------------------------------ lapa

_sakt()
st.title(":material/price_check: Gala vērtējums")
st.caption("Apsekošanas akts (Excel) → gala vērtējums: vērtība uz celma, pirkuma cena, datu pārbaude un riski. "
           "Visi aprēķini gatavajā failā ir Excel formulās.")

kreisa, laba = st.columns([1, 2.5], gap="large")

with kreisa:
    fails = st.file_uploader("Apsekošanas akts (.xlsx)", type=["xlsx", "xlsm"], key="gv_fails")
    with st.container(border=True):
        st.markdown("**Parametri**")
        st.number_input("Peļņas norma, %", min_value=0.0, max_value=100.0, step=0.5, format="%.2f",
                        key="gv_w_pelna", on_change=_param, args=("pelna",))
        st.number_input("Zemes cena, €/ha", min_value=0.0, step=100.0, format="%.2f", key="gv_w_zeme",
                        on_change=_param, args=("zeme",))
        st.number_input("Papildu izmaksas, €", min_value=0.0, step=100.0, format="%.2f", key="gv_w_papildu",
                        on_change=_param, args=("papildu",),
                        help="Piem. sagatavošanas darbi (stigošana, dastošana, robežu atjaunošana).")
        st.caption("Tās pašas vērtības var mainīt arī gatavajā Excel failā.")

with laba:
    if not fails:
        st.info("Ievelc aizpildītu apsekošanas aktu (.xlsx) — gala vērtējums parādīsies šeit. Cenas un izmaksas "
                "pa sugām var mainīt pēc augšupielādes (cilne „Cenas un izmaksas”).", icon=":material/upload_file:")
        st.stop()
    cenas = Cenas.no_json(ss.gv_cenas.uz_json())
    cenas.pelnas_norma = ss.gv__pelna / 100
    try:
        with st.spinner("Sagatavo gala vērtējumu…"):
            akts, P, apst, rez, xlsx = _sagatavot(fails.getvalue(), fails.name, cenas.uz_json(), ss.gv__zeme,
                                                  ss.gv__papildu, _cenu_avots())
    except AktaKluda as e:
        st.error(str(e), icon=":material/error:")
        st.stop()

    vieta = ", ".join(filter(None, [f"{akts.pagasts} pag." if akts.pagasts else None,
                                    f"{akts.novads} nov." if akts.novads else None]))
    st.markdown(f"### {akts.nosaukums or 'Īpašums bez nosaukuma'} &nbsp;·&nbsp; {akts.kadastrs or '—'}")
    st.caption(" · ".join(filter(None, [vieta, akts.piedavajuma_veids,
                                        f"{sk(akts.platiba)} ha" if akts.platiba is not None else None,
                                        f"apsekots {akts.datums}" if akts.datums else None, akts.apsekoja])))

    st.html(_kartites(rez))

    riski = sum(a.risks for a in apst)
    if P.kludas:
        st.warning(f"Datu pārbaudē {P.kludas} {'neatbilstība' if P.kludas == 1 else 'neatbilstības'} — skat. zemāk. "
                   "Fails ir sagatavots; trūkstošos datus var ievadīt tā dzeltenajās šūnās, un viss pārrēķinās.",
                   icon=":material/warning:")
    st.download_button(f"Lejupielādēt {xlsx.nosaukums}", xlsx.saturs, file_name=xlsx.nosaukums, mime=XLSX,
                       type="primary", icon=":material/download:", width="stretch")

    # cilņu nosaukumi nemainās no cenām (citādi, labojot cenas, Streamlit pārslēgtu uz pirmo cilni)
    t1, t2, t3, t4 = st.tabs(["Datu pārbaude", f"Riski · {riski}" if riski else "Riski", "Aprēķins",
                              "Cenas un izmaksas"])
    with t1:
        _parbaudes(P)
    with t2:
        _riski(akts, apst)
    with t3:
        _aprekins(rez)
    with t4:
        _cenu_tabula()
