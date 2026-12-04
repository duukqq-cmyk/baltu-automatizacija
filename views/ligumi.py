"""Sadaļa "Līgumi": līgumu sagatavošana no formas, sagatavju (punktu tekstu) uzturēšana un
datu izvilkšana no PDF līgumiem.

Viss līgumu darbs ir tikai šajā sadaļā (views/ligumi*.py, ligumu_gen/) — priekšaprēķinu sadaļas
(Meža inventarizācija, Cenrādis, Karte, Saglabātie) netiek mainītas.
"""
import streamlit as st

from views import ligumi_izvilksana, ligumi_mape, ligumi_sagatavosana, ligumi_sagataves

REZIMI = {
    "sagatavot": ":material/edit_document: Sagatavot līgumu",
    "mape": ":material/folder_open: Līgumu mape",
    "sagataves": ":material/tune: Sagataves un rekvizīti",
    "izvilkt": ":material/upload_file: Datu izvilkšana no PDF / Word",
}

ss = st.session_state
_iel = ss.get("pv_ielad_ligumi")
if _iel and ss.get("_ligumi_ielad_redzets") is not _iel:   # tikko atvērts no "Saglabātie"
    ss._ligumi_ielad_redzets = _iel
    ss.ligumi_rezims = "izvilkt"
ss.setdefault("ligumi_rezims", "sagatavot")

ligumi_sagatavosana.paturet_stavokli()   # formas dati paliek, pārslēdzot režīmus
st.title(":material/description: Līgumi")
rezims = st.segmented_control("Režīms", list(REZIMI), format_func=REZIMI.get, key="ligumi_rezims",
                              label_visibility="collapsed") or "sagatavot"

if rezims == "sagatavot":
    ligumi_sagatavosana.lapa()
elif rezims == "mape":
    ligumi_mape.lapa()
elif rezims == "sagataves":
    ligumi_sagataves.lapa()
else:
    ligumi_izvilksana.lapa()
