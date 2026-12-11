"""Sākuma lapa — moduļa izvēle.

Visas sadaļas ir vienādās kartītēs vienotā režģī (3 kolonnas): ikona + virsraksts, īss apraksts un
poga "Atvērt" kartītes apakšā (vienā līmenī visās kartītēs). Kartītes vienā rindā ir vienāda augstuma.
Jaunu sadaļu pievieno, ierakstot to sarakstā KARTITES.
"""
import streamlit as st

from views.ikonas import SADALAS, sadalas_ik

# (sadaļas atslēga, virsraksts, apraksts — viens teikums: ko dara un ko dod)
KARTITES: list[tuple[str, str, str]] = [
    ("mezs", "Meža inventarizācija",
     "Cirsmas vērtība no inventarizācijas datiem vai cirsmas novērtējumiem (arī skenētiem) — cirtes "
     "veidi, apjomi pa sugām un sortimentiem un maksimālā iegādes summa."),
    ("gala", "Gala vērtējums",
     "Apsekošanas akts → gala vērtējums Excel: vērtība uz celma, pirkuma cena, datu pārbaude un riski."),
    ("ligumi", "Līgumi",
     "Cirsmas pirkuma līgumi un priekšlīgumi ar aktiem un izziņām. Datu izvilkšana no esošiem līgumiem."),
    ("atskaites", "Atskaites",
     "Iepirkumu agentu leadi un pārdošanas piltuves rādītāji no monday.com."),
    ("karte", "Karte",
     "Ortofoto, VMD nogabali un vainagi. Cirsmu iezīmēšana, aprēķins pēc platības un provizoriskā akta "
     "Excel."),
    ("skice", "Cirsmas skice",
     "Cirsmas skice PDF formātā ar koordinātu tabulu — no KML, SHP vai Kartes."),
    ("saglabatie", "Saglabātie darbi",
     "Saglabātie aprēķini un līgumi. Meklēšana pēc kadastra numura."),
    ("cenradis", "Cenrādis",
     "Sortimentu cenas, izdevumi un ciršanas noteikumi, ko izmanto visi aprēķini."),
]

KOLONNAS = 3

# Vienāda augstuma kartītes: kolonnas izstiepjas līdz rindas augstumam, kartīte aizpilda kolonnu,
# un poga tiek nobīdīta uz kartītes apakšu.
st.markdown("""<style>
[data-testid="stHorizontalBlock"]:has(div[class*="st-key-kartite_"]) {align-items: stretch;}
[data-testid="stColumn"]:has(div[class*="st-key-kartite_"]) > div {height: 100%;}
[data-testid="stLayoutWrapper"]:has(> div[class*="st-key-kartite_"]) {flex: 1 1 auto; display: flex;}
div[class*="st-key-kartite_"] {flex: 1 1 auto; height: 100%; display: flex; flex-direction: column;}
div[class*="st-key-apaksa_"],
div[class*="st-key-kartite_"] > div:has(> div[class*="st-key-apaksa_"]) {margin-top: auto;}
div[class*="st-key-kartite_"] h4 {padding-top: 0;}
div[class*="st-key-kartite_"] p {margin-bottom: 0.25rem;}
div[class*="st-key-apaksa_"] {padding-top: 0.6rem;}
</style>""", unsafe_allow_html=True)

st.title(":material/home: Procesu automatizācijas platforma")

for sakums in range(0, len(KARTITES), KOLONNAS):
    kolonnas = st.columns(KOLONNAS, gap="medium")
    for kol, (atsl, virsraksts, apraksts) in zip(kolonnas, KARTITES[sakums:sakums + KOLONNAS]):
        with kol:
            with st.container(border=True, key=f"kartite_{atsl}"):
                st.markdown(f"#### {sadalas_ik(atsl)}&nbsp; {virsraksts}", unsafe_allow_html=True)
                st.markdown(apraksts)
                # poga vienmēr kartītes apakšā (vienā līmenī visās kartītēs rindā)
                with st.container(key=f"apaksa_{atsl}"):
                    if st.button("Atvērt", icon=":material/arrow_forward:", key=f"uz_{atsl}",
                                 type="primary", use_container_width=True):
                        st.switch_page(SADALAS[atsl][2])
