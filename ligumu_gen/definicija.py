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
}

LAUKU_APRAKSTI = {
    "ipasuma_nosaukums": "Nekustamā īpašuma nosaukums",
    "pagasts": "Pagasts", "novads": "Novads", "kadastra_nr": "Īpašuma kadastra Nr.",
    "zg_pagasts": "Zemesgrāmatas pagasts", "zg_nodalijums": "Zemesgrāmatas nodalījuma Nr.",
    "virsmeznieciba": "Virsmežniecība", "nodala": "Virsmežniecības nodaļa",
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
    "rokas_punkts": "Rokas naudas punkta Nr. (2.2.1)",
}

# Punkta "tips":  ""        — parasts punkts
#                 "samaksa" — zem punkta automātiski 2.2.1., 2.2.2. … (pēc pārdevējiem un priekšlīguma)
#                 "kontakti"— zem punkta pārstāvju rindas (Pircēja pārstāvis, katrs Pārdevējs)
CIRSMAS_PIRKUMS: dict = {
    "id": "cirsmas_pirkums",
    "nosaukums": "Cirsmas pirkuma līgums",
    "sagatave": "cirsmas_pirkuma_ligums.docx",
    "ievads": {
        "pardevejs_fiziska": "**{vards}**, personas kods {personas_kods}, dzīvesvietas adrese: {adrese}",
        "pardevejs_juridiska": "**{vards}**, vienotais reģistrācijas Nr. {reg_nr}, juridiskā adrese: {adrese}",
        "parstavis_fiziska": "ko pārstāv pilnvarotā persona {parstavis}, personas kods {parstavja_kods}, kas "
                             "rīkojas uz {parstavja_pamats} pamata",
        "parstavis_juridiska": "ko pārstāv {parstavja_amats} {parstavis}, kas rīkojas uz {parstavja_pamats} pamata",
        "pardevejs_beigas": ", turpmāk – **Pārdevējs**, no vienas puses, un",
        "pardeveji_beigas": ", turpmāk kopā – **Pārdevēji**, no vienas puses, un",
        "pircejs": "**{f_nosaukums}**, vienotais reģistrācijas Nr.{f_reg_nr}, turpmāk – **Pircējs**, "
                   "juridiskā adrese: {f_adrese}, {parstavja_teksts}, no otras puses, turpmāk kopā – "
                   "Puses, noslēdz šādu līgumu:",
    },
    "samaksa": {
        "pardeveja_virsraksts": "{vards}, {identifikators}:",
        "rokas_nauda": "**{rokas_nauda} EUR** ({rokas_nauda_vardiem}) ir samaksājis {Pārdevējam} saskaņā "
                       "ar {prieksliguma_datums}. Cirsmas pirkuma līguma priekšlīgumu kā Rokas naudu uz "
                       "{Pārdevēja} {banka} norēķinu kontu Nr. {konts};",
        "atlikums_pec_rokas": "**{atlikums} EUR** ({atlikums_vardiem}) {termins_vardiem} ({termins}) darba "
                              "dienu laikā pēc šī līguma noslēgšanas pārskaita uz {Pārdevēja} "
                              "{rokas_punkts}.punktā norādīto norēķinu kontu.",
        "atlikums": "**{atlikums} EUR** ({atlikums_vardiem}) {termins_vardiem} ({termins}) darba dienu "
                    "laikā pēc šī līguma noslēgšanas pārskaita uz {Pārdevēja} {banka} norēķinu kontu "
                    "Nr. {konts};",
        "iin": "**{iin} EUR** ({iin_vardiem}) kā iedzīvotāju ienākumu nodokli iemaksā valsts budžetā "
               "normatīvajos aktos noteiktajā kārtībā.",
    },
    "kontakti": {
        "pircejs": "Pircēja pārstāvis: {kontakts_vards}, tālr. {kontakts_talrunis}, e-pasts: {kontakts_epasts}.",
        "pardevejs": "Pārdevējs: {vards}, tālr. {talrunis}, e-pasts: {epasts}.",
    },
    "sadalas": [
        {"id": "prieksmets", "virsraksts": "Līguma priekšmets", "punkti": [
            {"id": "pardod", "varianti": [{"nosaukums": "Standarta", "teksts":
                "{Pārdevējs} pārdod Pircējam un Pircējs pērk {no Pārdevēja} augoša meža izstrādes tiesības "
                "{Pārdevējam} piederošā nekustamā īpašuma, kura nosaukums ir **“{ipasuma_nosaukums}”**, kas "
                "atrodas {pagasts} **pagastā**, {novads} **novadā**, kadastra **Nr.** {kadastra_nr}, "
                "turpmāk – Nekustamais īpašums:"}]},
            {"id": "zemesgramata", "varianti": [{"nosaukums": "Standarta", "teksts":
                "{Pārdevēja} īpašuma tiesība uz Nekustamo īpašumu ir nostiprināta {zg_pagasts} pagasta "
                "zemesgrāmatas nodalījumā Nr. {zg_nodalijums}."}]},
            {"id": "apliecinajumi", "varianti": [{"nosaukums": "Standarta", "teksts":
                "{Pārdevēja} ciršanas tiesības apliecina {virsmeznieciba} virsmežniecības, {nodala} nodaļas "
                "{apliecinajumi} koku ciršanai, turpmāk – Apliecinājumi, kuru kopijas ir šī līguma "
                "1. pielikums."}]},
            {"id": "garantija", "varianti": [{"nosaukums": "Standarta", "teksts":
                "{Pārdevējs} garantē, ka šī līguma noslēgšanas brīdī Nekustamais īpašums un Cirsma nav "
                "nevienam citam atsavināti, nav ieķīlāti un nav apgrūtināti ar parādiem un par tiem "
                "nepastāv strīds."}]},
        ]},
        {"id": "samaksa", "virsraksts": "Pirkuma summa un samaksas kārtība", "punkti": [
            {"id": "summa", "varianti": [{"nosaukums": "Standarta", "teksts":
                "Saskaņā ar Pušu vienošanos **līguma summa** par augoša meža izstrādes tiesībām un Cirsmā "
                "iegūtajiem kokmateriāliem tiek noteikta **{summa} EUR** ({summa_vardiem}), turpmāk – "
                "Pirkuma summa."}]},
            {"id": "kartiba", "tips": "samaksa", "varianti": [{"nosaukums": "Standarta", "teksts":
                "Pirkuma summu Pircējs samaksā šādā kārtībā:"}]},
            {"id": "vertiba", "varianti": [{"nosaukums": "Standarta", "teksts":
                "Puses apliecina, ka viņi labi apzinās pārdotās un nopirktās meža koksnes uz celma vērtību "
                "un atsakās celt prasību par šī līguma atcelšanu vai Pirkuma summas maiņu nesamērīgu "
                "zaudējumu dēļ, saskaņā ar LR Civillikuma 2042.- 2046.pantiem."}]},
        ]},
        {"id": "citi", "virsraksts": "Citi noteikumi", "punkti": [
            {"id": "stavoklis", "varianti": [{"nosaukums": "Standarta", "teksts":
                "Pircējs apliecina, ka viņam ir zināms Cirsmas faktiskais stāvoklis un tas neizvirzīs "
                "{pret Pārdevēju} nekādas pretenzijas sakarā ar Cirsmai piemītošajiem apslēptajiem "
                "trūkumiem."}]},
            {"id": "tiesibas", "varianti": [{"nosaukums": "Standarta", "teksts":
                "Pirkuma summas samaksas brīdī Pircējs iegūst neierobežotas augošu koku izstrādes tiesības "
                "Cirsmā un īpašuma tiesības uz izstrādātajiem kokiem saskaņā ar Cirsmas ciršanas "
                "Apliecinājumiem."}]},
            {"id": "tresas_personas", "varianti": [{"nosaukums": "Standarta", "teksts":
                "Cirsmas izstrādes darbu veikšanai Pircējs ir tiesīgs pieaicināt trešās personas."}]},
            {"id": "likumi", "varianti": [{"nosaukums": "Standarta", "teksts":
                "Pircējam ir pienākums, izstrādājot Cirsmas, ievērot Latvijas Republikas spēkā esošos "
                "likumus, noteikumus un normatīvos aktus."}]},
            {"id": "termins", "varianti": [{"nosaukums": "Standarta", "teksts":
                "Pircējs apņemas izstrādāt Cirsmu maksimāli ātrā termiņā."}]},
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
                "veikt Cirsmas izstrādi, t.sk., pagarināt ciršanas apliecinājumus, ja tas nepieciešams."}]},
            {"id": "atsavinasana", "varianti": [{"nosaukums": "Standarta", "teksts":
                "{Pārdevējam} līdz šī līguma darbības beigām nav tiesību bez Pircēja rakstiskas piekrišanas "
                "Nekustamo īpašumu vai tā daļu dāvināt, atsavināt (pilnībā vai daļēji) vai apgrūtināt ar "
                "lietu tiesībām."}]},
            {"id": "atbildiba", "varianti": [{"nosaukums": "Standarta", "teksts":
                "Pircējs uzņemas pilnu Civiltiesisko atbildību par iespējamo kaitējumu nodarīšanu Cirsmas "
                "izstrādes laikā."}]},
            {"id": "zaudejumi", "varianti": [{"nosaukums": "Standarta", "teksts":
                "Par šajā līgumā augstāk uzņemto saistību pārkāpumu, kas Pircējam padara neiespējamu vai "
                "apgrūtina šajā līgumā norādīto kokmateriālu sagatavošanu, transportēšanu vai citas ar to "
                "saistītās darbības, {Pārdevējs} apņemas maksāt Pircējam radušos zaudējumus."}]},
            {"id": "mezsaimnieciba", "varianti": [{"nosaukums": "Standarta", "teksts":
                "Par mežsaimnieciskajiem darbiem pēc mežizstrādes darbu pabeigšanas Cirsmā LR normatīvajos "
                "aktos noteiktajā kārtībā ir {atbildīgs|atbildīgi} {Pārdevējs}."}]},
            {"id": "uzglabasana", "varianti": [{"nosaukums": "Standarta", "teksts":
                "{Pārdevējs} piekrīt, ka Pircējs kokmateriālus uzglabā Nekustamajā īpašumā līdz Cirsmas "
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

NOKLUSETAS_DEFINICIJAS: dict[str, dict] = {CIRSMAS_PIRKUMS["id"]: CIRSMAS_PIRKUMS}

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
    "agenti": [],    # [{"vards", "talrunis", "epasts"}] — Pircēja kontaktpersonas (aģenti)
    # [{"nosaukums": "Valdes loceklis R. M.", "teksts": "tās valdes locekļa … personā, kurš rīkojas …",
    #   "paraksta_vards": "Vārds Uzvārds"}]
    "parstavji": [],
}


def definicija(saglabatas: dict | None, id_: str) -> dict:
    """Saglabātā definīcija (ja ir) vai noklusējums; trūkstošos tekstus papildina no noklusējuma."""
    nokl = copy.deepcopy(NOKLUSETAS_DEFINICIJAS[id_])
    if not (saglabatas and id_ in saglabatas):
        return nokl
    d = copy.deepcopy(saglabatas[id_])
    for k, v in nokl.items():
        if k not in d:
            d[k] = v
        elif isinstance(v, dict):
            d[k] = {**v, **d[k]}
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
                rindas.append({"Sadaļa": s["id"], "Punkts": p["id"], "Tips": p.get("tips") or TIPS_PARASTS,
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
            p = {"id": pid, "varianti": []}
            if _tukss(r.get("Tips")):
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
