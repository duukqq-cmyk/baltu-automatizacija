"""Līgumu sagatavju definīcijas (punktu teksti un varianti) un uzņēmuma rekvizītu noklusējumi.

Noklusējumi šeit ir sākumpunkts; lietotne glabā labotās versijas datubāzē (iestatījumi
ATSLEGA_DEFINICIJAS / ATSLEGA_REKVIZITI), tāpēc Simona var mainīt tekstus un pievienot variantus
bez koda izmaiņām.

Teksta lauki punktos:
  {lauks}                 — dati no formas (sk. LAUKU_APRAKSTI)
  {Pārdevējs} {Pārdevēja} {Pārdevējam} {Pārdevēju}
                          — automātiski kļūst par "Pārdevēji/Pārdevēju/Pārdevējiem/Pārdevējus",
                            ja pārdevēji ir vairāki
  {no Pārdevēja} {pret Pārdevēju} …
                          — ar prievārdu; vairākiem -> "no Pārdevējiem", "pret Pārdevējiem"
  {atbildīgs|atbildīgi}   — pirmais vārds vienam pārdevējam, otrais — vairākiem
  **teksts**              — treknrakstā

Uzņēmuma bankas konts, pārstāvju vārdi un pilnvaras šeit NAV (repozitorijs ir publisks) —
tos ievada lietotnē (Līgumi → Sagataves → Rekvizīti).
"""
from __future__ import annotations

import copy

ATSLEGA_DEFINICIJAS = "ligumi_definicijas"
ATSLEGA_REKVIZITI = "ligumi_rekviziti"
ATSLEGA_WORD = "ligumi_word_sagataves"   # {līguma veids: base64 .docx} — augšupielādēta Word sagatave

CIRTES_VEIDI = [
    "Kailcirte", "Kailcirte pēc caurmēra", "Izlases cirte", "Izlases cirte pēc caurmēra",
    "Kopšanas cirte", "Kopšanas cirte jaunaudzē", "Sanitārā izlases cirte",
    "Cirte pēc VMD sanitārā atzinuma", "Rekonstruktīvā vienlaidus cirte",
    "Rekonstruktīvā izlases cirte", "Citas vienlaidus cirtes", "Citas izlases cirtes",
    "Kokmateriālu krautuves, pievešanas ceļi",
]

# Nosacījumi variantiem: varianti ar nosacījumu tiek izvēlēti automātiski
NOSACIJUMI = {
    "—": "bez nosacījuma",
    "e_paraksts": "ja paraksta elektroniski",
    "klatiene": "ja paraksta klātienē (ar roku)",
    "prieksligums": "ja bija priekšlīgums (rokas nauda)",
    "bez_prieksliguma": "ja nebija priekšlīguma",
    "taksacija": "ja taksācija jāpārtaisa",
    "bez_taksacijas": "ja taksācija nav jāpārtaisa",
    "ar_rokas_naudu": "pārdevējam ir rokas nauda",
    "viens_ipasums": "līgumā ir viens īpašums",
    "vairaki_ipasumi": "līgumā ir vairāki īpašumi",
    "viens_ipasnieks": "viens pārdevējs",
    "kopipasums": "vairāki pārdevēji (kopīpašums)",
    "bez_rokas_naudas": "pārdevējam nav rokas naudas",
    "ar_liz": "zemes pirkums: ir lauksaimniecībā izmantojamā zeme (Altum)",
    "bez_liz": "zemes pirkums: nav lauksaimniecībā izmantojamās zemes",
    "fiziska": "vismaz viens pārdevējs ir fiziska persona",
}

CIRTES_VEIDI_PRIEKSLIGUMS = ["Galvenā cirte", "Kopšanas cirte", "Sanitārā cirte", "Rekonstruktīvā cirte",
                             "Plantācijas audze"]

LAUKU_APRAKSTI = {
    "ipasuma_nosaukums": "Nekustamā īpašuma nosaukums",
    "pagasts": "Pagasts", "novads": "Novads", "kadastra_nr": "Īpašuma kadastra Nr.",
    "zg_pagasts": "Zemesgrāmatas pagasts", "zg_nodalijums": "Zemesgrāmatas nodalījuma Nr.",
    "virsmeznieciba": "Virsmežniecība", "nodala": "Virsmežniecības nodaļa",
    "zv_kadastrs": "Atdalāmās zemes vienības kadastra apzīmējums", "zv_platiba": "Zemes vienības platība, ha",
    "zv_platiba_vardiem": "Platība vārdiem", "altum_summa": "Altum atlīdzināmie ieguldījumi, EUR",
    "altum_summa_vardiem": "Altum summa vārdiem", "rajona_tiesa": "Rajona tiesa (zemesgrāmata)",
    "gads": "Līguma gads", "eksemplari_zg": "\"trijos identiskos eksemplāros\" (pušu skaits + zemesgrāmata)",
    "ip_nosaukums": "Īpašuma nosaukums (vairāki īpašumi)", "ip_pagasts": "Īpašuma pagasts (vairāki īpašumi)",
    "ip_novads": "Īpašuma novads (vairāki īpašumi)", "ip_kadastra_nr": "Īpašuma kadastra Nr. (vairāki īpašumi)",
    "apliecinajumi": "Apliecinājumi (datums + Nr., sagatavots automātiski)",
    "summa": "Pirkuma summa EUR (12 345,00)", "summa_vardiem": "Pirkuma summa vārdiem",
    "termins": "Samaksas termiņš darba dienās", "termins_vardiem": "Termiņš vārdiem",
    "saskanojuma_dienas": "Dienas saskaņojumu iesniegšanai (3.6.)",
    "saskanojuma_dienas_vardiem": "Tās pašas dienas vārdiem",
    "eksemplari": "\"divos identiskos eksemplāros\" (pēc pušu skaita)",
    "prieksliguma_datums": "Priekšlīguma datums (dd.mm.gggg)",
    "kontakts_vards": "Pircēja kontaktpersona", "kontakts_talrunis": "Kontaktpersonas tālrunis",
    "kontakts_epasts": "Kontaktpersonas e-pasts",
    "f_nosaukums": "Pircēja nosaukums", "f_reg_nr": "Pircēja reģ. Nr.", "f_adrese": "Pircēja adrese",
    "parstavja_teksts": "Pircēja pārstāvja teksts (\"tās valdes locekļa … personā …\")",
    # viena pārdevēja lauki (pārdevēju teikumos, samaksā un kontaktos)
    "vards": "Pārdevēja vārds, uzvārds / nosaukums", "personas_kods": "Personas kods",
    "reg_nr": "Reģistrācijas Nr. (juridiskai personai)",
    "identifikators": "\"personas kods …\" vai \"reģ. Nr. …\"",
    "parstavis": "Pārdevēja pārstāvis / pilnvarotā persona", "parstavja_kods": "Pārstāvja personas kods",
    "parstavja_amats": "Pārstāvja amats (valdes loceklis …)", "parstavja_pamats": "Pārstāvības pamats",
    "adrese": "Dzīvesvietas adrese", "talrunis": "Tālrunis", "epasts": "E-pasts",
    "banka": "Banka", "konts": "Konta Nr.",
    "pardeveja_summa": "Šī pārdevēja summa EUR", "pardeveja_summa_vardiem": "Tā pati vārdiem",
    "rokas_nauda": "Rokas nauda EUR", "rokas_nauda_vardiem": "Rokas nauda vārdiem",
    "atlikums": "Pārskaitāmā summa EUR", "atlikums_vardiem": "Pārskaitāmā summa vārdiem",
    "iin": "IIN EUR", "iin_vardiem": "IIN vārdiem",
    "rokas_punkts": "Šī pārdevēja rokas naudas punkta Nr.",
    "rokas_termins": "Rokas naudas samaksas termiņš, darba dienas",
    "rokas_termins_vardiem": "Tas pats vārdiem",
    "nr:<punkta id>": "Cita punkta numurs, piem. {nr:apliecinajumi} -> 1.5",
}

# Punkta "tips":  ""        — parasts punkts
#                 "samaksa" — zem punkta automātiski 2.2.1., 2.2.2. … (pēc pārdevējiem un priekšlīguma)
#                 "kontakti"— zem punkta pārstāvju rindas (Pircēja pārstāvis, katrs Pārdevējs)
_STD = "Standarta"

CIRSMAS_PIRKUMS: dict = {
    "id": "cirsmas_pirkums",
    "nosaukums": "Cirsmas pirkuma līgums",
    "sagatave": "cirsmas_pirkuma_ligums.docx",
    "faila_prefikss": "Cirsmas_pirkuma_ligums",
    "versija": 2,
    "mape": "Cirsmas pirkuma līgumi",
    "apliecinajumi": True,         # apliecinājumu PDF = 1. pielikums, apliecinājumu tabula formā
    "akts_un_izzina": True,        # iepirkuma akts + izziņa fiziskām personām
    "cirtes_veidi": "cirtes_veidi",
    "ievads": {
        "pardevejs_fiziska": "**{vards}**, personas kods {personas_kods}, dzīvesvietas adrese: {adrese}",
        "pardevejs_juridiska": "**{vards}**, vienotais reģistrācijas Nr. {reg_nr}, juridiskā adrese: {adrese}",
        "parstavis_fiziska": "ko pārstāv pilnvarotā persona {parstavis}, personas kods {parstavja_kods}, kas "
                             "rīkojas uz {parstavja_pamats} pamata",
        "parstavis_juridiska": "ko pārstāv {parstavja_amats} {parstavis}, kas rīkojas uz {parstavja_pamats} pamata",
        "pardevejs_beigas": ", turpmāk – **Pārdevējs**, no vienas puses, un",
        "pardeveji_beigas": ", turpmāk kopā – **Pārdevēji**, no vienas puses, un",
        "pardeveja_nr": ", turpmāk – **Pārdevējs Nr.{pardeveja_nr}**",
        "pircejs": "**{f_nosaukums}**, vienotais reģistrācijas Nr.{f_reg_nr}, turpmāk – **Pircējs**, "
                   "juridiskā adrese: {f_adrese}, {parstavja_teksts}, no otras puses, turpmāk kopā – "
                   "Puses, noslēdz šādu līgumu:",
    },
    "samaksa": {
        "pardeveja_virsraksts": "{vards}, {identifikators}:",
        "rokas_nauda": "**{rokas_nauda} EUR** ({rokas_nauda_vardiem}){sadalijums_rokas} ir samaksājis {Pārdevējam} saskaņā "
                       "ar {prieksliguma_datums}. {Cirsmas} pirkuma līguma priekšlīgumu kā Rokas naudu uz "
                       "{Pārdevēja} {banka} norēķinu kontu Nr. {konts};",
        "atlikums_pec_rokas": "**{atlikums} EUR** ({atlikums_vardiem}){sadalijums_atlikums} {termins_vardiem} ({termins}) darba "
                              "dienu laikā pēc šī līguma noslēgšanas pārskaita uz {Pārdevēja} "
                              "{rokas_punkts}.punktā norādīto norēķinu kontu.",
        "atlikums": "**{atlikums} EUR** ({atlikums_vardiem}){sadalijums_atlikums} {termins_vardiem} ({termins}) darba dienu "
                    "laikā pēc šī līguma noslēgšanas pārskaita uz {Pārdevēja} {banka} norēķinu kontu "
                    "Nr. {konts};",
        "iin": "**{iin} EUR** ({iin_vardiem}){sadalijums_iin} kā iedzīvotāju ienākumu nodokli iemaksā valsts budžetā "
               "normatīvajos aktos noteiktajā kārtībā.",
    },
    "kontakti": {
        "pircejs": "Pircēja pārstāvis: {kontakts_vards}, tālr. {kontakts_talrunis}, e-pasts: {kontakts_epasts}.",
        "pardevejs": "Pārdevējs: {vards}, tālr. {talrunis}, e-pasts: {epasts}.",
    },
    "sadalas": [
        {"id": "prieksmets", "virsraksts": "Līguma priekšmets", "punkti": [
            {"id": "pardod", "varianti": [
                {"nosaukums": "Viens īpašums", "nosacijums": "viens_ipasums", "teksts":
                    "{Pārdevējs} pārdod Pircējam un Pircējs pērk {no Pārdevēja} augoša meža izstrādes tiesības "
                    "{Pārdevējam} piederošā nekustamā īpašuma, kura nosaukums ir **“{ipasuma_nosaukums}”**, kas "
                    "atrodas {pagasts} **pagastā**, {novads} **novadā**, kadastra **Nr.** {kadastra_nr}, "
                    "turpmāk – Nekustamais īpašums:"},
                {"nosaukums": "Vairāki īpašumi", "nosacijums": "vairaki_ipasumi", "teksts":
                    "{Pārdevējs} pārdod Pircējam un Pircējs pērk {no Pārdevēja} augoša meža izstrādes tiesības "
                    "{Pārdevējam} piederošajos nekustamajos īpašumos:"},
            ]},
            {"id": "zemesgramata", "varianti": [
                {"nosaukums": "Viens īpašnieks", "nosacijums": "viens_ipasnieks", "teksts": "{zg_teksts}"},
                {"nosaukums": "Kopīpašums", "nosacijums": "kopipasums", "teksts":
                    "{Pārdevējam} uz kopīpašuma tiesību pamata pieder {ipasumu_nosaukumi}, {dalas_teksts}. "
                    "{zg_teksts}"},
            ]},
            {"id": "apliecinajumi", "varianti": [{"nosaukums": "Standarta", "teksts":
                "{Pārdevēja} ciršanas tiesības apliecina {virsmeznieciba} virsmežniecības, {nodala} nodaļas "
                "{apliecinajumi} koku ciršanai, turpmāk – Apliecinājumi, kuru kopijas ir šī līguma "
                "1. pielikums."}]},
            {"id": "garantija", "varianti": [{"nosaukums": "Standarta", "teksts":
                "{Pārdevējs} garantē, ka šī līguma noslēgšanas brīdī {Nekustamais īpašums} un {Cirsma} nav "
                "nevienam citam atsavināti, nav ieķīlāti un nav apgrūtināti ar parādiem un par tiem "
                "nepastāv strīds."}]},
        ]},
        {"id": "samaksa", "virsraksts": "Pirkuma summa un samaksas kārtība", "punkti": [
            {"id": "summa", "apaks": "pa_cirsmam", "varianti": [
                {"nosaukums": "Viens īpašums", "nosacijums": "viens_ipasums", "teksts":
                    "Saskaņā ar Pušu vienošanos **līguma summa** par augoša meža izstrādes tiesībām un Cirsmā "
                    "iegūtajiem kokmateriāliem tiek noteikta **{summa} EUR** ({summa_vardiem}), turpmāk – "
                    "Pirkuma summa."},
                {"nosaukums": "Vairāki īpašumi", "nosacijums": "vairaki_ipasumi", "teksts":
                    "Saskaņā ar Pušu vienošanos **līguma summa** par augoša meža izstrādes tiesībām un Cirsmās "
                    "iegūtajiem kokmateriāliem tiek noteikta **{summa} EUR** ({summa_vardiem}), turpmāk kopā – "
                    "Pirkuma summa, un to veido:"},
            ]},
            {"id": "sadalijums", "nosacijums": "kopipasums", "apaks": "pa_pardevejiem", "varianti": [
                {"nosaukums": _STD, "teksts": "{sadalijuma_teksts}"}]},
            {"id": "kartiba", "tips": "samaksa", "varianti": [{"nosaukums": "Standarta", "teksts":
                "Pirkuma summu Pircējs samaksā šādā kārtībā:"}]},
            {"id": "vertiba", "varianti": [{"nosaukums": "Standarta", "teksts":
                "Puses apliecina, ka viņi labi apzinās pārdotās un nopirktās meža koksnes uz celma vērtību "
                "un atsakās celt prasību par šī līguma atcelšanu vai Pirkuma summas maiņu nesamērīgu "
                "zaudējumu dēļ, saskaņā ar LR Civillikuma 2042.- 2046.pantiem."}]},
        ]},
        {"id": "citi", "virsraksts": "Citi noteikumi", "punkti": [
            {"id": "stavoklis", "varianti": [{"nosaukums": "Standarta", "teksts":
                "Pircējs apliecina, ka viņam ir zināms {Cirsmas} faktiskais stāvoklis un tas neizvirzīs "
                "{pret Pārdevēju} nekādas pretenzijas sakarā ar {Cirsmai} piemītošajiem apslēptajiem "
                "trūkumiem."}]},
            {"id": "tiesibas", "varianti": [{"nosaukums": "Standarta", "teksts":
                "Pirkuma summas samaksas brīdī Pircējs iegūst neierobežotas augošu koku izstrādes tiesības "
                "{Cirsmā} un īpašuma tiesības uz izstrādātajiem kokiem saskaņā ar {Cirsmas} ciršanas "
                "Apliecinājumiem."}]},
            {"id": "tresas_personas", "varianti": [{"nosaukums": "Standarta", "teksts":
                "{Cirsmas} izstrādes darbu veikšanai Pircējs ir tiesīgs pieaicināt trešās personas."}]},
            {"id": "likumi", "varianti": [{"nosaukums": "Standarta", "teksts":
                "Pircējam ir pienākums, izstrādājot Cirsmas, ievērot Latvijas Republikas spēkā esošos "
                "likumus, noteikumus un normatīvos aktus."}]},
            {"id": "termins", "varianti": [{"nosaukums": "Standarta", "teksts":
                "Pircējs apņemas izstrādāt {Cirsmu} maksimāli ātrā termiņā."}]},
            {"id": "krautuves", "varianti": [
                {"nosaukums": "Pārdevējs saskaņo", "teksts":
                    "{Pārdevējs} apņemas nodrošināt, ka pirms mežizstrādes darbu uzsākšanas tiek saskaņotas "
                    "kokmateriālu krautuves vietas un pievešanas ceļi, t.sk. ar attiecīgajiem nekustamo "
                    "īpašumu īpašniekiem vai tiesiskajiem valdītājiem, ja kokmateriālu izvešanai "
                    "nepieciešams izmantot trešo personu īpašumā esošus nekustamos īpašumus. {Pārdevējs} "
                    "apņemas iegūt šo personu rakstveida piekrišanu šādu darbību veikšanai un iesniegt "
                    "Pircējam, {saskanojuma_dienas_vardiem} ({saskanojuma_dienas}) darba dienu laikā pēc "
                    "līguma parakstīšanas."},
                {"nosaukums": "Pircējs saskaņo", "teksts":
                    "Pircējs apņemas nodrošināt, ka pirms mežizstrādes darbu uzsākšanas tiek saskaņotas "
                    "kokmateriālu krautuves vietas un pievešanas ceļi, t.sk. ar attiecīgajiem nekustamo "
                    "īpašumu īpašniekiem vai tiesiskajiem valdītājiem, ja kokmateriālu izvešanai "
                    "nepieciešams izmantot trešo personu īpašumā esošus nekustamos īpašumus."},
            ]},
            {"id": "pasakumi", "varianti": [{"nosaukums": "Standarta", "teksts":
                "{Pārdevējs} apņemas veikt visus nepieciešamos pasākumus, lai nodrošinātu Pircēja tiesības "
                "veikt {Cirsmas} izstrādi, t.sk., pagarināt ciršanas apliecinājumus, ja tas nepieciešams."}]},
            {"id": "atsavinasana", "varianti": [{"nosaukums": "Standarta", "teksts":
                "{Pārdevējam} līdz šī līguma darbības beigām nav tiesību bez Pircēja rakstiskas piekrišanas "
                "{Nekustamo īpašumu} vai tā daļu dāvināt, atsavināt (pilnībā vai daļēji) vai apgrūtināt ar "
                "lietu tiesībām."}]},
            {"id": "atbildiba", "varianti": [{"nosaukums": "Standarta", "teksts":
                "Pircējs uzņemas pilnu Civiltiesisko atbildību par iespējamo kaitējumu nodarīšanu {Cirsmas} "
                "izstrādes laikā."}]},
            {"id": "zaudejumi", "varianti": [{"nosaukums": "Standarta", "teksts":
                "Par šajā līgumā augstāk uzņemto saistību pārkāpumu, kas Pircējam padara neiespējamu vai "
                "apgrūtina šajā līgumā norādīto kokmateriālu sagatavošanu, transportēšanu vai citas ar to "
                "saistītās darbības, {Pārdevējs} apņemas maksāt Pircējam radušos zaudējumus."}]},
            {"id": "mezsaimnieciba", "varianti": [{"nosaukums": "Standarta", "teksts":
                "Par mežsaimnieciskajiem darbiem pēc mežizstrādes darbu pabeigšanas {Cirsmā} LR normatīvajos "
                "aktos noteiktajā kārtībā ir {atbildīgs|atbildīgi} {Pārdevējs}."}]},
            {"id": "uzglabasana", "varianti": [{"nosaukums": "Standarta", "teksts":
                "{Pārdevējs} piekrīt, ka Pircējs kokmateriālus uzglabā {Nekustamajā īpašumā} līdz {Cirsmas} "
                "pilnīgai izstrādei."}]},
            {"id": "sakopsana", "varianti": [{"nosaukums": "Standarta", "teksts":
                "Pircējs apņemas pēc Cirsmu izstrādes un kokmateriālu izvešanas pabeigšanas informēt par to "
                "{Pārdevēju}, sakopt apaļkoku krautuves vietu, savācot mežizstrādes rezultātā radušos "
                "atkritumus un kokmateriālu atliekas, kā arī veikt mežizstrādes laikā izmantoto pievešanas "
                "un izvešanas ceļu sakārtošanu ārpus Cirsmu robežām. Ceļu sakārtošana ietver mežizstrādes "
                "tehnikas radīto risu nolīdzināšanu un būtisku ceļa seguma bojājumu novēršanu, ciktāl tie "
                "radušies Pircēja veiktās saimnieciskās darbības rezultātā, nodrošinot ceļu turpmāku "
                "izmantošanu atbilstoši to paredzētajam lietošanas veidam. Pircējam nav pienākuma veikt ceļu "
                "vispārēju atjaunošanu, uzlabošanu vai novērst bojājumus, kas nav radušies Pircēja darbības "
                "rezultātā."}]},
            {"id": "personas_dati", "varianti": [{"nosaukums": "Standarta", "teksts":
                "Pircējam ir tiesības apstrādāt {no Pārdevēja} iegūtos personas datus ar mērķi nodrošināt "
                "līgumā noteikto saistību izpildi, ievērojot normatīvajos aktos noteiktās prasības šādu datu "
                "apstrādei un aizsardzībai. Ar līgumā noteikto saistību izpildi Puses saprot arī personas "
                "datu nodošanu kompetentām valsts un pašvaldības institūcijām un to speciālistiem."}]},
            {"id": "akts", "varianti": [{"nosaukums": "Standarta", "teksts":
                "Līgums tiek uzskatīts par izbeigtu pēc Pieņemšanas – nodošanas akta, kas ir šī līguma "
                "2. pielikums, turpmāk – Akts, abu Pušu parakstīšanas vai brīdī, kad Akts saskaņā ar šo "
                "līgumu uzskatāms par pieņemtu bez iebildumiem. Pircējs Aktu iesniedz {Pārdevējam}, "
                "nosūtot to uz šajā līgumā norādīto {Pārdevēja} elektroniskā pasta adresi vai ierakstītā "
                "pasta sūtījumā uz {Pārdevēja} līgumā norādīto adresi. Ja {Pārdevējs} 20 (divdesmit) dienu "
                "laikā no Akta saņemšanas dienas neiesniedz Pircējam parakstītu Aktu vai rakstveida "
                "pretenzijas, Akts uzskatāms par pieņemtu bez {Pārdevēja} iebildumiem. Ja {Pārdevējs} "
                "minētajā termiņā iesniedz rakstveida pretenzijas, Akts netiek uzskatīts par pieņemtu līdz "
                "pretenzijās norādīto trūkumu novēršanai vai Pušu rakstveida vienošanās panākšanai par to "
                "atrisināšanu."}]},
            {"id": "stridi", "varianti": [{"nosaukums": "Standarta", "teksts":
                "Visi strīdi, kuri rodas sakarā ar šo līgumu un kurus kāda no Pusēm nevar atrisināt sarunu "
                "ceļā, tiek nodoti izskatīšanai Latvijas Republikas tiesā saskaņā ar Latvijas Republikas "
                "normatīvajiem aktiem."}]},
            {"id": "kontakti", "tips": "kontakti", "varianti": [{"nosaukums": "Standarta", "teksts":
                "Puses vienojas, ka līgumsaistību izpildē tās sazināsies savā starpā, izmantojot šādus "
                "pārstāvjus un rekvizītus:"}]},
            {"id": "parakstisana", "varianti": [
                {"nosaukums": "Elektroniski", "nosacijums": "e_paraksts", "teksts":
                    "Šo līgumu Puses paraksta ar drošu elektronisko parakstu, kurš satur laika zīmogu. "
                    "Līguma parakstīšanas datums ir pēdējā pievienotā droša elektroniskā paraksta un tā laika "
                    "zīmoga datums. Pusēm ir pieejams abpusēji parakstītais līgums elektroniskā formātā."},
                {"nosaukums": "Klātienē", "nosacijums": "klatiene", "teksts":
                    "Šis līgums sastādīts latviešu valodā, {eksemplari}, katrai Pusei pa eksemplāram, visiem "
                    "eksemplāriem ir vienāds juridisks spēks."},
            ]},
        ]},
    ],
}


def _no_pirkuma(pid: str) -> dict:
    return copy.deepcopy(next(p for sd in CIRSMAS_PIRKUMS["sadalas"] for p in sd["punkti"] if p["id"] == pid))


def _p(id_: str, teksts: str, **kw) -> dict:
    return {"id": id_, "varianti": [{"nosaukums": _STD, "teksts": teksts}], **kw}


CIRSMAS_PRIEKSLIGUMS: dict = {
    "id": "cirsmas_prieksligums",
    "nosaukums": "Cirsmas pirkuma līguma priekšlīgums",
    "sagatave": "cirsmas_prieksligums.docx",
    "faila_prefikss": "Cirsmas_prieksligums",
    "versija": 2,
    "mape": "Cirsmas priekšlīgumi",
    "datums_lokativa": True,       # "2026.gada 8.decembrī"
    "rokas_nauda_vienmer": True,   # rokas nauda tiek maksāta pēc priekšlīguma
    "taksacija": True,             # jautājums "Taksācija jāpārtaisa" + VMD iesniegums
    "pielikums": "Skice (1. pielikums)",
    "cirtes_veidi": "cirtes_veidi_prieksligums",
    "ievads": copy.deepcopy(CIRSMAS_PIRKUMS["ievads"]),
    "samaksa": {"pardeveja_prefikss": "**{vards}**: "},   # vairākiem pārdevējiem maksājumu punktos
    "teksti": {"pec_tabulas": "**Piezīme:** Pēc iestigošanas {Cirsmas} platība var mainīties 10 % robežās, savukārt "
                              "cirtes veids un nogabalu numerācija var tikt precizēta cirsmu sagatavošanas procesā."},
    "kontakti": copy.deepcopy(CIRSMAS_PIRKUMS["kontakti"]),
    "sadalas": [
        {"id": "prieksmets", "virsraksts": "Līguma priekšmets", "punkti": [
            {"id": "pardod", "varianti": [
                {"nosaukums": "Viens īpašums", "nosacijums": "viens_ipasums", "teksts":
                    "{Pārdevējs} apņemas pārdot un nodot Pircējam izstrādei un Pircējs apņemas nopirkt un "
                    "pieņemt {no Pārdevēja} augoša meža izstrādes tiesības {Pārdevējam} piederošā nekustamā "
                    "īpašuma, kura nosaukums ir: **”{ipasuma_nosaukums}”, {pagasts} pag., {novads} nov.**, "
                    "kadastra Nr. **{kadastra_nr}**, turpmāk – Nekustamais īpašums. Puses vienojas par augoša "
                    "meža izstrādes tiesībām Nekustamajā īpašumā šādi:"},
                {"nosaukums": "Vairāki īpašumi", "nosacijums": "vairaki_ipasumi", "teksts":
                    "{Pārdevējs} apņemas pārdot un nodot Pircējam izstrādei un Pircējs apņemas nopirkt un "
                    "pieņemt {no Pārdevēja} augoša meža izstrādes tiesības {Pārdevējam} piederošajos "
                    "nekustamajos īpašumos:"},
            ]},
            {"id": "zemesgramata", "varianti": [
                {"nosaukums": "Viens īpašnieks", "nosacijums": "viens_ipasnieks", "teksts": "{zg_teksts}"},
                {"nosaukums": "Kopīpašums", "nosacijums": "kopipasums", "teksts":
                    "{Pārdevējam} uz kopīpašuma tiesību pamata pieder {ipasumu_nosaukumi}, {dalas_teksts}. "
                    "{zg_teksts}"},
            ]},
            _p("stavoklis", "Augošs mežs tiek pārdots Pircējam tādā stāvoklī, kādā tas atrodas šī līguma "
                            "noslēgšanas dienā. Pircējam šis stāvoklis ir zināms un viņš piekrīt pirkt {Cirsmu} "
                            "{ip:tāda, kāda tā|tādas, kādas tās} ir."),
            _p("garantija", "{Pārdevējs} garantē, ka šī līguma noslēgšanas brīdī {Nekustamais īpašums} un {Cirsma} "
                            "nav nevienam citam atsavināti, nav ieķīlāti un nav apgrūtināti ar parādiem."),
            {"id": "apliecinajumi", "varianti": [
                {"nosaukums": "Pārdevējs pasūta", "nosacijums": "bez_taksacijas", "teksts":
                    "{Pārdevējs}, sadarbojoties ar Pircēju, apņemas divu (2) mēnešu laikā pēc šī līguma "
                    "noslēgšanas pasūtīt un izņemt {Cirsmas} ciršanas apliecinājumus. Ar ciršanas apliecinājumu "
                    "sagatavošanu saistītās izmaksas apmaksā Pircējs."},
                {"nosaukums": "Pircējs pasūta, taksācija", "nosacijums": "taksacija", "teksts":
                    "Pircējs, sadarbojoties {ar Pārdevēju}, apņemas divu (2) mēnešu laikā pēc šī līguma "
                    "noslēgšanas pasūtīt un saņemt ciršanas apliecinājumus. Puses vienojas, ka {Pārdevējs} "
                    "piekrīt meža inventarizācijas datu aktualizēšanai, kas nepieciešama {ip:plānotās Cirsmas|plānoto Cirsmu} "
                    "veikšanai, un Pircējs nodrošina tās sagatavošanu pirms ciršanas apliecinājumu saņemšanas. "
                    "Ar ciršanas apliecinājumu sagatavošanu saistītās izmaksas apmaksā Pircējs."},
            ]},
            _p("pirkuma_ligums", "Puses apņemas noslēgt {Cirsmas} pirkuma līgumu piecu (5) darba dienu laikā pēc "
                                 "{nr:apliecinajumi}. punktā minēto {Cirsmas} ciršanas apliecinājumu saņemšanas."),
        ]},
        {"id": "samaksa", "virsraksts": "Pirkuma summa un samaksas kārtība", "punkti": [
            {"id": "summa", "apaks": "pa_cirsmam", "varianti": [
                {"nosaukums": "Viens īpašums", "nosacijums": "viens_ipasums", "teksts":
                    "Saskaņā ar Pušu vienošanos **līguma summa** par Cirsmas izstrādes tiesībām un izstrādē "
                    "iegūtajiem kokmateriāliem tiek noteikta **{summa} EUR** ({summa_vardiem}), turpmāk – "
                    "Pirkuma summa."},
                {"nosaukums": "Vairāki īpašumi", "nosacijums": "vairaki_ipasumi", "teksts":
                    "Saskaņā ar Pušu vienošanos **līguma summa** par izstrādes tiesībām un izstrādē iegūtajiem "
                    "kokmateriāliem tiek noteikta **{summa} EUR** ({summa_vardiem}), turpmāk kopā – Pirkuma "
                    "summa, un to veido:"},
            ]},
            {"id": "sadalijums", "nosacijums": "kopipasums", "apaks": "pa_pardevejiem", "varianti": [
                {"nosaukums": _STD, "teksts": "{sadalijuma_teksts}"}]},
            _p("rokas_nauda", "{Cirsmas} pirkuma līguma noslēgšanas nodrošināšanai, pēc šī līguma noslēgšanas "
                              "{rokas_termins_vardiem} ({rokas_termins}) darba dienu laikā Pircējs apņemas samaksāt "
                              "Pirkuma summas daļu kā **Rokas naudu {rokas_nauda} EUR** ({rokas_nauda_vardiem}){sadalijums_rokas}, "
                              "veicot maksājumu uz {Pārdevēja} norēķinu kontu {banka} Nr. {konts}.",
               tips="maksajums", maksajums="rokas_nauda"),
            {"id": "atlikums", "tips": "maksajums", "maksajums": "atlikums", "varianti": [
                {"nosaukums": "Pēc rokas naudas", "nosacijums": "ar_rokas_naudu", "teksts":
                    "Pirkuma summas daļu {atlikums} EUR ({atlikums_vardiem}) apmērā{sadalijums_atlikums} Pircējs samaksās "
                    "{termins_vardiem} ({termins}) darba dienu laikā pēc {Cirsmas} pirkuma līguma noslēgšanas, "
                    "ieskaitot {rokas_punkts}.punktā norādītajā {Pārdevēja} kontā."},
                {"nosaukums": "Bez rokas naudas", "nosacijums": "bez_rokas_naudas", "teksts":
                    "Pirkuma summas daļu {atlikums} EUR ({atlikums_vardiem}) apmērā{sadalijums_atlikums} Pircējs samaksās "
                    "{termins_vardiem} ({termins}) darba dienu laikā pēc {Cirsmas} pirkuma līguma noslēgšanas, "
                    "ieskaitot {Pārdevēja} {banka} norēķinu kontā Nr. {konts}."},
            ]},
            _p("iin", "Pirkuma summas daļu {iin} EUR ({iin_vardiem}) apmērā{sadalijums_iin} Pircējs apņemas kā iedzīvotāju "
                      "ienākuma nodokli iemaksāt valsts budžetā normatīvajos aktos noteiktajā kārtībā.",
               tips="maksajums", maksajums="iin"),
            _p("vertiba", "Puses apliecina, ka labi apzinās {Cirsmas} vērtību, un atsakās celt prasību par šī līguma "
                          "atcelšanu vai Pirkuma summas maiņu nesamērīgu zaudējumu dēļ, saskaņā ar LR Civillikuma "
                          "2042. - 2046.pantiem."),
            _p("rokas_neizpilde", "Ja Rokas nauda netiek samaksāta piecu (5) darba dienu laikā pēc samaksas "
                                  "termiņa iestāšanās, šis līgums uzskatāms par atceltu."),
            _p("neizpilde", "Ja Līgums netiek izpildīts no Pusēm neatkarīgu iemeslu dēļ (tostarp, ja Valsts meža "
                            "dienests neizsniedz Līguma {nr:pardod}. punktā paredzēto ciršu veikšanai nepieciešamos "
                            "ciršanas apliecinājumus un tas nav saistīts ne ar vienas Puses rīcību vai bezdarbību), "
                            "{Pārdevējs} atmaksā Pircējam saņemto Rokas naudu pilnā apmērā. Ja Līgums netiek "
                            "izpildīts {Pārdevēja} vainas dēļ, {Pārdevējs} atmaksā Pircējam Rokas naudu divkāršā "
                            "apmērā. Ja Līgums netiek izpildīts Pircēja vainas dēļ, Pircējs zaudē tiesības prasīt "
                            "Rokas naudas atmaksu, saskaņā ar Civillikuma 1730. pantu. Vainīgā Puse papildus "
                            "atlīdzina otrai Pusei Līguma neizpildes rezultātā radušos zaudējumus."),
        ]},
        {"id": "citi", "virsraksts": "Citi noteikumi", "punkti": [
            _p("stavoklis_zinams", "Pircējs apliecina, ka Pircējam ir zināms {Cirsmas} faktiskais stāvoklis un tas "
                                   "neizvirzīs {pret Pārdevēju} nekādas pretenzijas sakarā ar {Cirsmai} "
                                   "piemītošajiem apslēptajiem trūkumiem."),
            _p("riciba", "Pēc visas Pirkuma summas samaksas Pircējam ir tiesības rīkoties {ar Cirsmu} pēc saviem "
                         "ieskatiem, t.sk., pieaicināt trešās personas {Cirsmas} izstrādei."),
            _p("likumi", "Pircējam ir pienākums, izstrādājot {Cirsmu}, ievērot Latvijas Republikas spēkā esošos "
                         "likumus, noteikumus un normatīvos aktus."),
            _p("termins", "Pircējs apņemas izstrādāt {Cirsmu} maksimāli ātrā termiņā."),
            {"id": "krautuves", "varianti": [
                {"nosaukums": "Pārdevējs nodrošina", "teksts":
                    "{Pārdevējs} apņemas nodrošināt kokmateriālu pievešanas ceļus un plānoto krautuves vietu visā "
                    "šī līguma darbības laikā, saskaņā ar šim līgumam pievienoto skici, kas ir neatņemama līguma "
                    "sastāvdaļa un ir šī līguma 1. pielikums."},
                {"nosaukums": "Pircējs nodrošina", "teksts":
                    "Pircējs apņemas nodrošināt kokmateriālu pievešanas ceļus un plānoto krautuves vietu visā šī "
                    "līguma darbības laikā, saskaņā ar šim līgumam pievienoto skici, kas ir neatņemama līguma "
                    "sastāvdaļa un ir šī līguma 1. pielikums."},
            ]},
            _p("pasakumi", "{Pārdevējs} apņemas veikt visus nepieciešamos pasākumus, lai nodrošinātu Pircēja "
                           "tiesības veikt {Cirsmas} izstrādi, t.sk., pagarināt ciršanas apliecinājumus, ja tas "
                           "nepieciešams."),
            _p("atsavinasana", "{Pārdevējam} līdz {Cirsmas} pirkuma līguma darbības beigām nav tiesību bez Pircēja "
                               "rakstiskas piekrišanas {Nekustamo īpašumu} vai tā daļu dāvināt, atsavināt (pilnībā vai "
                               "daļēji) vai apgrūtināt ar lietu tiesībām."),
            _p("atbildiba", "Pircējs uzņemas pilnu civiltiesisko atbildību par iespējamo kaitējumu nodarīšanu "
                            "mežizstrādes darbu laikā."),
            _p("zaudejumi", "Par augstāk uzņemto saistību pārkāpumu, kas Pircējam padara neiespējamu vai apgrūtina "
                            "šajā līgumā norādīto kokmateriālu sagatavošanu, transportēšanu vai citas ar to saistītās "
                            "darbības, {Pārdevējs} apņemas maksāt Pircējam radušos zaudējumus."),
            _p("mezsaimnieciba", "Par mežsaimnieciskajiem darbiem pēc mežizstrādes darbu pabeigšanas {Cirsmā} LR "
                                 "normatīvajos aktos noteiktajā kārtībā ir {atbildīgs|atbildīgi} {Pārdevējs}."),
            _p("uzglabasana", "{Pārdevējs} piekrīt, ka Pircējs kokmateriālus uzglabā {Nekustamajā īpašumā} līdz "
                              "{Cirsmas} pilnīgai izstrādei."),
            _p("sakopsana", _no_pirkuma("sakopsana")["varianti"][0]["teksts"]),
            _p("personas_dati", _no_pirkuma("personas_dati")["varianti"][0]["teksts"]),
            _p("speks", "Šis līgums stājas spēkā tā parakstīšanas brīdī un darbojas līdz saistību pilnīgai "
                        "izpildei vai atcelšanai {nr:rokas_neizpilde}.punktā noteiktajā gadījumā."),
            _p("akts", "{Cirsmas} pirkuma līgums tiek uzskatīts par izbeigtu pēc Pieņemšanas – nodošanas akta, "
                       "turpmāk – Akts, abu Pušu parakstīšanas vai brīdī, kad Akts saskaņā ar šo līgumu uzskatāms "
                       "par pieņemtu bez iebildumiem. Pircējs Aktu iesniedz {Pārdevējam}, nosūtot to uz šajā līgumā "
                       "norādīto {Pārdevēja} elektroniskā pasta adresi vai ierakstītā pasta sūtījumā uz "
                       "{Pārdevēja} līgumā norādīto adresi. Ja {Pārdevējs} 20 (divdesmit) dienu laikā no Akta "
                       "saņemšanas dienas neiesniedz Pircējam parakstītu Aktu vai rakstveida pretenzijas, Akts "
                       "uzskatāms par pieņemtu bez {Pārdevēja} iebildumiem. Ja {Pārdevējs} minētajā termiņā "
                       "iesniedz rakstveida pretenzijas, Akts netiek uzskatīts par pieņemtu līdz pretenzijās "
                       "norādīto trūkumu novēršanai vai Pušu rakstveida vienošanās panākšanai par to atrisināšanu."),
            _p("stridi", _no_pirkuma("stridi")["varianti"][0]["teksts"]),
            _p("kontakti", "Puses vienojas, ka līgumsaistību izpildē tās sazināsies savā starpā, izmantojot šādus "
                           "pārstāvjus un to kontaktinformāciju.", tips="kontakti"),
            _no_pirkuma("parakstisana"),
        ]},
    ],
}

def _l2(id_: str, teksts: str, **kw) -> dict:
    """Apakšpunkts (3.1.1.) iepriekšējam punktam."""
    return _p(id_, teksts, limenis=2, **kw)


ZEMES_PIRKUMS: dict = {
    "id": "zemes_pirkums",
    "nosaukums": "Zemes pirkuma līgums (atdalāma zemes vienība)",
    "sagatave": "zemes_pirkuma_ligums.docx",
    "faila_prefikss": "Zemes_pirkuma_ligums",
    "versija": 2,
    "mape": "Zemes pirkuma līgumi",
    "zeme": True,              # forma: atdalāmā zemes vienība, LIZ; iesniegumi VZD un pašvaldībai
    "bez_iin": True,           # IIN par kapitāla pieaugumu deklarē pārdevējs pats
    "ievads": {**CIRSMAS_PIRKUMS["ievads"],
               "pircejs": "**{f_nosaukums}**, vienotais reģistrācijas Nr.{f_reg_nr}, juridiskā adrese: {f_adrese}, "
                          "turpmāk – **Pircējs**, {parstavja_teksts}, turpmāk kopā – Puses, noslēdz šādu pirkuma "
                          "līgumu:"},
    "sadalas": [
        {"id": "prieksmets", "virsraksts": "Līguma priekšmets", "punkti": [
            _p("pardod", "{Pārdevējs} pārdod un Pircējs pērk zemes vienību {zv_platiba} ({zv_platiba_vardiem}) ha "
                         "platībā ar kadastra apzīmējumu {zv_kadastrs}, turpmāk – Īpašums. Zemes vienība tiks "
                         "atdalīta no nekustamā īpašuma, kura nosaukums ir “{ipasuma_nosaukums}”, {pagasts} "
                         "pagasts, {novads} novads, kadastra Nr. {kadastra_nr}, turpmāk – Nekustamais īpašums."),
            {"id": "zemesgramata", "varianti": [
                {"nosaukums": "Viens īpašnieks", "nosacijums": "viens_ipasnieks", "teksts": "{zg_teksts}"},
                {"nosaukums": "Kopīpašums", "nosacijums": "kopipasums", "teksts":
                    "{Pārdevējam} uz kopīpašuma tiesību pamata pieder Nekustamais īpašums, {dalas_teksts}. "
                    "{zg_teksts}"},
            ]},
        ]},
        {"id": "samaksa", "virsraksts": "Pirkuma summas samaksas kārtība", "punkti": [
            _p("summa", "Īpašuma pirkuma summa ir **{summa} EUR** ({summa_vardiem}), turpmāk – Pirkuma summa."),
            _p("sadalijums", "{sadalijuma_teksts}", nosacijums="kopipasums", apaks="pa_pardevejiem"),
            {"id": "samaksa", "tips": "maksajums", "maksajums": "atlikums", "varianti": [
                {"nosaukums": "Viens pārdevējs", "nosacijums": "viens_ipasnieks", "teksts":
                    "Pircējs apņemas samaksāt Pirkuma summu Pārdevējam, pārskaitot Pārdevēja {banka} norēķinu "
                    "kontā Nr. {konts} {termins_vardiem} ({termins}) darba dienu laikā pēc šī līguma "
                    "parakstīšanas."},
                {"nosaukums": "Vairāki pārdevēji", "nosacijums": "kopipasums", "teksts":
                    "Pircējs apņemas samaksāt Pārdevējam pienākošos Pirkuma summas daļu **{atlikums} EUR** "
                    "({atlikums_vardiem}), pārskaitot Pārdevēja {banka} norēķinu kontā Nr. {konts} "
                    "{termins_vardiem} ({termins}) darba dienu laikā pēc šī līguma parakstīšanas."},
            ]},
            _p("vertiba", "Puses paziņo, ka, noslēdzot šo līgumu, tās labi apzinās Īpašuma vērtību un atsakās celt "
                          "viena pret otru prasības par šī līguma atcelšanu vai Pirkuma summas maiņu nesamērīgu "
                          "zaudējumu dēļ."),
            _p("neizpilde", "Ja Pirkuma summa netiek samaksāta piecu (5) darba dienu laikā pēc {nr:samaksa}.punktā "
                            "norādītā termiņa iestāšanās, tad šis līgums tiek uzskatīts par atceltu."),
            _p("iin", "{Pārdevējam} ir zināms, ka saskaņā ar likuma “Par iedzīvotāju ienākuma nodokli” "
                      "noteikumiem {viņam|viņiem} ir pienākums deklarēt un samaksāt iedzīvotāju ienākuma nodokli, ja "
                      "no Nekustamā īpašuma atsavināšanas ir gūts kapitāla pieaugums.", nosacijums="fiziska"),
            {"id": "atmaksa", "varianti": [
                {"nosaukums": "Ar LIZ", "nosacijums": "ar_liz", "teksts":
                    "{Pārdevējs} apņemas atmaksāt Pircējam samaksāto Pirkuma summu par Nekustamo īpašumu un citus "
                    "ar šī līguma noslēgšanu un nostiprināšanu zemesgrāmatā saistītos izdevumus piecu (5) darba "
                    "dienu laikā pēc Pircēja pieprasījuma, ja, nostiprinot Pircēja īpašuma tiesību, izrādīsies, ka "
                    "zemesgrāmatā ir reģistrēti Nekustamā īpašuma apgrūtinājumi, kas ir šķērslis Pircēja īpašuma "
                    "tiesības nostiprināšanai, vai ir nostiprinātas lietu vai saistību tiesības, un mēneša laikā "
                    "pēc Pircēja brīdinājuma saņemšanas {Pārdevējs} nav {nodrošinājis|nodrošinājuši} minēto "
                    "apgrūtinājumu dzēšanu."},
                {"nosaukums": "Bez LIZ", "nosacijums": "bez_liz", "teksts":
                    "{Pārdevējs} apņemas atmaksāt Pircējam samaksāto Pirkuma summu par Īpašumu un citus ar šī "
                    "līguma noslēgšanu un nostiprināšanu zemesgrāmatā saistītos izdevumus piecu (5) darba dienu "
                    "laikā pēc Pircēja pieprasījuma, ja, nostiprinot Pircēja īpašuma tiesību, izrādīsies, ka "
                    "zemesgrāmatā ir reģistrēti Nekustamā īpašuma apgrūtinājumi, kas ir šķērslis Pircēja īpašuma "
                    "tiesības nostiprināšanai, vai ir nostiprinātas lietu vai saistību tiesības, un {Pārdevējs} "
                    "mēneša laikā pēc Pircēja brīdinājuma saņemšanas nav {nodrošinājis|nodrošinājuši} to dzēšanu."},
            ]},
            _p("altum", "{Pārdevējs} apņemas atmaksāt Pircējam samaksāto Pirkuma summu par Nekustamo īpašumu, ja "
                        "Akciju sabiedrība “Attīstības finanšu institūcija Altum”, reģ.nr. 50103744891, turpmāk – "
                        "Altum, ir pieņēmusi lēmumu izmantot Nekustamā īpašuma pirmpirkuma tiesības.",
               nosacijums="ar_liz"),
            _p("altum_ieguldijumi", "Altum kā Latvijas zemes fondam, izmantojot Nekustamā īpašuma pirmpirkuma "
                                    "tiesības, jāatlīdzina Pircējam arī ar šī Nekustamā īpašuma darījuma "
                                    "noslēgšanu saistītie Pircēja ieguldījumi, tai skaitā notāra pakalpojumi un "
                                    "izdevumi saistībā ar Nekustamā īpašuma vizuālo apsekošanu, izpēti un "
                                    "novērtēšanu, **{altum_summa} EUR** ({altum_summa_vardiem}).",
               nosacijums="ar_liz"),
        ]},
        {"id": "pienakumi", "virsraksts": "Pušu tiesības un pienākumi", "punkti": [
            _p("pardevejs_apliecina", "{Pārdevējs} apliecina, ka:"),
            {"id": "laulatais", "limenis": 2, "nosacijums": "fiziska", "varianti": [
                {"nosaukums": "Laulātais piekrīt", "teksts": "{Pārdevēja} {laulātais piekrīt|laulātie piekrīt} "
                                                             "Īpašuma pārdošanai;"},
                {"nosaukums": "Nav laulībā", "teksts": "{Pārdevējs} nav laulībā;"},
                {"nosaukums": "Nav kopmanta", "teksts": "Nekustamais īpašums nav laulāto kopmanta;"},
            ]},
            _l2("brivs", "šī līguma noslēgšanas brīdī Nekustamais īpašums nav nevienam citam atsavināts, ieķīlāts, "
                         "nodots lietošanā, tas nav apgrūtināts ar parādiem un saistībām, par to nav strīdu tiesā un "
                         "nepastāv citu šķēršļu tā atsavināšanai;"),
            _l2("nav_liz", "Īpašuma sastāvā nav lauksaimniecībā izmantojamās zemes;", nosacijums="bez_liz"),
            _l2("nin", "nekustamā īpašuma nodoklis par periodu līdz {gads}.gada beigām ir samaksāts."),
            _p("pircejs_apliecina", "Pircējs apliecina, ka:"),
            _l2("apsekojis", "ir apsekojis Īpašumu, iepazinies ar tā faktisko stāvokli, dabā ierādītajām zemes "
                             "vienības robežām, un piekrīt to pirkt tādā stāvoklī, kādā tas bija apskates brīdī;"),
            _l2("pamatkapitals", "Pircēja pamatkapitāls 100 % apmērā pieder vienam Latvijas Republikas pilsonim un "
                                 "vienai kapitālsabiedrībai, kuras pamatkapitāls 100 % apmērā pieder vienam Latvijas "
                                 "Republikas pilsonim."),
            _p("pariet", "Īpašums pāriet Pircēja īpašumā un valdījumā bez īpašām formalitātēm ar tā nostiprināšanas "
                         "brīdi zemesgrāmatā uz Pircēja vārda."),
            {"id": "nostiprinajums", "varianti": [
                {"nosaukums": "Ar LIZ", "nosacijums": "ar_liz", "teksts":
                    "Puses apņemas nekavējoties pēc Pirkuma summas samaksas un zemes vienības atdalīšanas procesa "
                    "pabeigšanas, tostarp pašvaldības lēmuma par nosaukuma piešķiršanu saņemšanas un, ja "
                    "nepieciešams, aktualizēta zemes robežu plāna sagatavošanas, parakstīt nostiprinājuma lūgumu "
                    "par Īpašuma īpašuma tiesību nostiprināšanu uz Pircēja vārda. Iesniedzot nostiprinājuma "
                    "lūgumu zemesgrāmatā, tam pievienojams Altum lēmums, kas apliecina Altum atteikšanos izmantot "
                    "Nekustamā īpašuma pirmpirkuma tiesības."},
                {"nosaukums": "Bez LIZ", "nosacijums": "bez_liz", "teksts":
                    "Puses apņemas nekavējoties pēc Pirkuma summas samaksas un zemes vienības atdalīšanas procesa "
                    "pabeigšanas, tostarp pašvaldības lēmuma par nosaukuma piešķiršanu saņemšanas un, ja "
                    "nepieciešams, aktualizēta zemes robežu plāna sagatavošanas, parakstīt nostiprinājuma lūgumu "
                    "par Īpašuma īpašuma tiesību nostiprināšanu uz Pircēja vārda."},
            ]},
            {"id": "izdevumi", "varianti": [
                {"nosaukums": "Ar LIZ", "nosacijums": "ar_liz", "teksts":
                    "Visus izdevumus, kas saistīti ar īpašuma tiesības nostiprināšanu zemesgrāmatā uz Pircēja "
                    "vārda, tai skaitā valsts un kancelejas nodevu, un zemes vienības atdalīšanu apmaksā Pircējs."},
                {"nosaukums": "Bez LIZ", "nosacijums": "bez_liz", "teksts":
                    "Visus izdevumus, kas saistīti ar īpašuma tiesības nostiprināšanu zemesgrāmatā uz Pircēja "
                    "vārda, tai skaitā valsts un kancelejas nodevu, un zemes vienības atdalīšanu (ja tas "
                    "nepieciešams) apmaksā Pircējs."},
            ]},
            _p("pasvaldiba", "Pircējs trīs (3) darba dienu laikā pēc šī līguma noslēgšanas iesniegs {novads} novada "
                             "pašvaldībā dokumentus nosūtīšanai Altum lēmuma pieņemšanai par atteikšanos no "
                             "Nekustamā īpašuma pirmpirkuma tiesībām.", nosacijums="ar_liz"),
        ]},
        {"id": "citi", "virsraksts": "Citi noteikumi", "punkti": [
            _p("speks", "Šis līgums stājas spēkā tā parakstīšanas brīdī un ir spēkā līdz pilnīgai Pušu saistību "
                        "izpildei vai līguma atcelšanai saskaņā ar līguma noteikumiem."),
            _p("grozijumi", "Jebkuri šī līguma grozījumi, papildinājumi izdarāmi tikai Pusēm rakstiski vienojoties. "
                            "Tie stājas spēkā pēc to parakstīšanas un ir šī līguma neatņemama sastāvdaļa."),
            _p("regulejums", "Attiecības, kas nav atrunātas šajā līgumā, tiek regulētas saskaņā ar Latvijas "
                             "Republikas normatīvajiem tiesību aktiem. Strīdi starp Pusēm tiek atrisināti "
                             "savstarpējas vienošanās ceļā. Gadījumā, ja Puses nespēj vienoties, strīdi tiek risināti "
                             "Latvijas Republikas tiesā saskaņā ar Latvijas Republikā spēkā esošo normatīvo aktu "
                             "noteikumiem."),
            _p("saprotams", "Parakstot šo līgumu, Puses apliecina, ka tām ir saprotams šī līguma saturs, nozīme un "
                            "sekas, tas noslēgts labprātīgi un atbilstoši abu Pušu interesēm."),
            {"id": "eksemplari", "varianti": [
                {"nosaukums": "Klātienē", "nosacijums": "klatiene", "teksts":
                    "Šis līgums ir sagatavots {eksemplari_zg} latviešu valodā, pa vienam eksemplāram katrai no "
                    "Pusēm, viens iesniedzams {rajona_tiesa} rajona tiesas zemesgrāmatā. Visiem eksemplāriem ir "
                    "vienāds juridiskais spēks."},
                {"nosaukums": "Elektroniski", "nosacijums": "e_paraksts", "teksts":
                    "Šo līgumu Puses paraksta ar drošu elektronisko parakstu, kurš satur laika zīmogu. Līguma "
                    "parakstīšanas datums ir pēdējā pievienotā droša elektroniskā paraksta un tā laika zīmoga "
                    "datums. Līgums iesniedzams {rajona_tiesa} rajona tiesas zemesgrāmatā."},
            ]},
        ]},
    ],
}


NOKLUSETAS_DEFINICIJAS: dict[str, dict] = {d["id"]: d for d in (CIRSMAS_PIRKUMS, CIRSMAS_PRIEKSLIGUMS,
                                                                 ZEMES_PIRKUMS)}

NOKLUSETIE_REKVIZITI: dict = {
    "nosaukums": "SIA “BALTU KOKS”",
    "reg_nr": "42103036409",
    "pvn": "LV42103036409",
    "adrese": "Vecā ostmala 10, Liepāja, LV-3401",
    "banka": "",       # piem. "AS Swedbank" — ievada lietotnē
    "konts": "",
    "izdevumi_proc": 25.0,   # IIN bāze = summa − izdevumi (25 %)
    "iin_proc": 10.0,
    "cirtes_veidi": CIRTES_VEIDI,
    "cirtes_veidi_prieksligums": CIRTES_VEIDI_PRIEKSLIGUMS,
    "iesniegums_epasts": "",          # VMD inventarizācijas iesniegumā — e-pasts atbildēm
    "inventarizacijas_veicejs": "",   # VMD iesniegumā — meža inventarizācijas veicējs
    "agenti": [],    # [{"vards", "talrunis", "epasts"}] — Pircēja kontaktpersonas (aģenti)
    # [{"nosaukums": "Valdes loceklis R. M.", "teksts": "tās valdes locekļa … personā, kurš rīkojas …",
    #   "paraksta_vards": "Vārds Uzvārds"}]
    "parstavji": [],
}


DEFINICIJU_VERSIJA = 2   # 2: vairāki īpašumi, domājamās daļas


def _papildinat_punktus(d: dict, nokl: dict) -> None:
    """Vecākai saglabātai definīcijai pievieno jaunos punktus un variantus ar nosacījumiem (lietotāja
    teksti paliek). Izlaistie punkti netiek atjaunoti, ja versija jau ir jaunākā."""
    for sn, s_nokl in enumerate(nokl["sadalas"]):
        s = next((x for x in d["sadalas"] if x["id"] == s_nokl["id"]), None)
        if s is None:
            continue
        ids = [p["id"] for p in s["punkti"]]
        for i, p in enumerate(s_nokl["punkti"]):
            esosais = next((x for x in s["punkti"] if x["id"] == p["id"]), None)
            if esosais is None:
                pirms = next((s_nokl["punkti"][k]["id"] for k in range(i - 1, -1, -1)
                              if s_nokl["punkti"][k]["id"] in ids), None)
                s["punkti"].insert(ids.index(pirms) + 1 if pirms else 0, copy.deepcopy(p))
                ids = [x["id"] for x in s["punkti"]]
                continue
            for k in ("apaks", "nosacijums", "tips", "maksajums"):
                if k in p and k not in esosais:
                    esosais[k] = p[k]
            nosac = {v.get("nosacijums") for v in esosais["varianti"]}
            jauni = [copy.deepcopy(v) for v in p["varianti"] if v.get("nosacijums") and v["nosacijums"] not in nosac]
            if jauni:   # vecais vienīgais variants kļūst par "viena" gadījuma variantu
                for v in esosais["varianti"]:
                    if not v.get("nosacijums"):
                        v["nosacijums"] = next((x["nosacijums"] for x in p["varianti"]
                                                if x["nosaukums"] == v.get("nosaukums")), None) or \
                            p["varianti"][0].get("nosacijums", "")
                esosais["varianti"] += jauni


def definicija(saglabatas: dict | None, id_: str) -> dict:
    """Saglabātā definīcija (ja ir) vai noklusējums; trūkstošos tekstus papildina no noklusējuma."""
    nokl = copy.deepcopy(NOKLUSETAS_DEFINICIJAS[id_])
    if not (saglabatas and id_ in saglabatas):
        return nokl
    d = copy.deepcopy(saglabatas[id_])
    versija = d.get("versija", 1)
    for k, v in nokl.items():
        if k not in d:
            d[k] = v
        elif isinstance(v, dict):
            d[k] = {**v, **d[k]}
    if versija < DEFINICIJU_VERSIJA:
        _papildinat_punktus(d, nokl)
        d["versija"] = DEFINICIJU_VERSIJA
    return d


def rekviziti(saglabatie: dict | None) -> dict:
    r = copy.deepcopy(NOKLUSETIE_REKVIZITI)
    r.update({k: v for k, v in (saglabatie or {}).items() if v not in (None,)})
    return r


# --- plakana tabula redaktoram (viena rinda = viens punkta variants) ---------------
TABULAS_KOLONNAS = ["Sadaļa", "Punkts", "Tips", "Variants", "Nosacījums", "Teksts"]
TIPS_PARASTS = "parasts"
BEZ_NOSACIJUMA = "—"


def _tukss(x) -> str:
    x = str(x or "").strip()
    return "" if x in (TIPS_PARASTS, BEZ_NOSACIJUMA, "None", "nan") else x


def uz_tabulu(defin: dict) -> list[dict]:
    rindas = []
    for s in defin["sadalas"]:
        for p in s["punkti"]:
            for v in p["varianti"]:
                tips = "apakspunkts" if p.get("limenis") == 2 else (p.get("tips") or TIPS_PARASTS)
                rindas.append({"Sadaļa": s["id"], "Punkts": p["id"], "Tips": tips,
                               "Variants": v.get("nosaukums", ""),
                               "Nosacījums": v.get("nosacijums") or BEZ_NOSACIJUMA,
                               "Teksts": v.get("teksts", "")})
    return rindas


def no_tabulas(defin: dict, rindas: list[dict]) -> dict:
    """Atjauno sadaļu punktus no tabulas (secība = rindu secība). Sadaļu virsrakstus ņem no defin."""
    jauna = copy.deepcopy(defin)
    virsraksti = {s["id"]: s["virsraksts"] for s in defin["sadalas"]}
    sadalas: dict[str, dict] = {}
    for r in rindas:
        sid = str(r.get("Sadaļa") or "").strip()
        pid = str(r.get("Punkts") or "").strip()
        teksts = str(r.get("Teksts") or "").strip()
        if not sid or not pid or not teksts:
            continue
        s = sadalas.setdefault(sid, {"id": sid, "virsraksts": virsraksti.get(sid, sid), "punkti": []})
        p = next((x for x in s["punkti"] if x["id"] == pid), None)
        if p is None:
            # punkta papildu atslēgas (piem. "maksajums") paliek no esošās definīcijas
            orig = next((x for sd in defin["sadalas"] for x in sd["punkti"] if x["id"] == pid), {})
            p = {**{k: v for k, v in orig.items() if k not in ("id", "varianti", "tips", "limenis")}, "id": pid,
                 "varianti": []}
            if _tukss(r.get("Tips")) == "apakspunkts":
                p["limenis"] = 2
            elif _tukss(r.get("Tips")):
                p["tips"] = _tukss(r["Tips"])
            s["punkti"].append(p)
        v = {"nosaukums": str(r.get("Variants") or "").strip() or f"Variants {len(p['varianti']) + 1}",
             "teksts": teksts}
        if _tukss(r.get("Nosacījums")):
            v["nosacijums"] = _tukss(r["Nosacījums"])
        p["varianti"].append(v)
    # sadaļu secība kā sagatavē (tajā ir fiksētas vietas katrai sadaļai)
    jauna["sadalas"] = [sadalas.get(s["id"], {"id": s["id"], "virsraksts": s["virsraksts"], "punkti": []})
                        for s in defin["sadalas"]]
    return jauna
