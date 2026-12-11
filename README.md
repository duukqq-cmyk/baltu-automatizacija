# ⚙️ Procesu automatizācijas platforma (Baltu Investments atlases uzdevumi)

Viena Streamlit lietotne ar sākuma izvēlni un trim moduļiem:

1. **🌲 Meža inventarizācijas analīze** (1. uzdevums, obligātais) —
   inventarizācijas PDF → kailcirtes atlase → apjomi pa sugām → sortimentu
   matrica → maksimālā cirsmas iegādes summa + gala atskaite.
2. **📄 Līgumu datu izvilkšana** (2. uzdevums) — PDF līgumi → strukturēti dati
   (puses, summas, datumi, termiņi, īpašie nosacījumi) → tabula, Excel un
   e-pasta kopsavilkums, ar validācijas brīdinājumiem šaubīgiem laukiem.

## Kā tas strādā

```
PDF ──► parser.py ──► rules.py ──► sortiment.py ──► report.py
        (nolasa       (atlasa       (apjomi, sugu     (teksta +
        taksācijas    kailcirtes    sadalījums,       Excel
        datus)        nogabalus)    matrica, EUR)     atskaite)
```

1. **Datu nolasīšana** (`cirsma/parser.py`) — `pdfplumber` izvelk taksācijas
   tabulu: nogabals, platība, mežaudzes formula, bonitāte, vid. caurmērs,
   vecums, krāja m³/ha. Formulas turpinājumi nākamajā rindā tiek apvienoti.
2. **Cirtes veida noteikšana** (`cirsma/rules.py`) — noteikumu dzinējs: valdošā suga
   sasniegusi galvenās cirtes vecumu (pēc sugas un bonitātes grupas) VAI
   valdaudzes caurmēru (P/E/B); baltalksnis — ≥ 25 g. vai ≥ 16 cm. Citādi kopšana pēc šķērslaukuma. Katram
   nogabalam tiek saglabāts lēmuma pamatojums (audits/izsekojamība).
3. **Apjomi** (`cirsma/sortiment.py`) — krāja × platība; sadalījums pa sugām
   pēc mežaudzes formulas (piem. `4Ba3B37 2Ba26 1A47` = 60% Ba, 30% B, 10% A).
   Formulas parsētājs ir noturīgs pret PDF ekstrakcijā pazudušām atstarpēm
   (atkāpšanās gramatika ar koeficientu kontrolsummu = 10).
4. **Finanses** — sortimentu iznākuma matrica (īpatsvari × cenas pa sugām),
   izdevumi EUR/m³ (ciršana, pievešana, transports), peļņas rezerve % →
   **maksimālā iegādes summa** un cena EUR/m³.
5. **Atskaite** (`cirsma/report.py`) — teksta kopsavilkums pamācības formātā
   + Excel ar 3 lapām (kopsavilkums, nogabalu vērtējums ar pamatojumiem,
   sortimentu aprēķins).

## 🪓 Cirtes veidi, cenrādis un saglabāšana

Sīkāk — [UZLABOJUMI.md](UZLABOJUMI.md).

- **Cirtes veids katram nogabalam** (`cirsma/cirtes.py`, `cirsma/rules.py`): kailcirte vai
  **kailcirte pēc caurmēra** (max 5 ha sausieņos, 2 ha pārējos; lielāku sadala ar 0,5 ha atdalošo
  joslu) → kopšanas cirte (G − (Gmin+1) ≥ 4, apjoms = izcērtamais G × veidaugstums × platība) → necirst.
  Izlases cirti (Gkrit+1) un **apaugumu** (cērt visu krāju) izvēlas manuāli.
  Baltalksnis — kailcirte no 25 g. vai 16 cm.
- **Cenrādis** (`views/cenradis.py`, `cirsma/cenradis.py`): viena cena katram sortimentam un viens
  izdevumu komplekts (ciršana, pievešana, transports, peļņas rezerve) visiem cirtes veidiem; atšķiras
  tikai sortimentu iznākums % — *galvenā cirte* (kailcirtes, izlases) un *kopšana* (kopšana, apaugums).
  Noteikumi, novērtējuma kartējums; saglabā datubāzē ar vēsturi. Vecā formāta cenrāži migrē paši.
- **Saglabātie** (`views/saglabatie.py`, `glabatuve.py`): priekšvērtējums (avota PDF, labojumi, kartes
  poligoni, cenas, rezultāts) — meklē pēc kadastra. Datubāze: `DATABASE_URL` (Postgres) vai SQLite
  `dati/baltu.db`.
- **PDF atskaite** (`cirsma/pdf_atskaite.py`) ar cirsmu skici; teksts monday/e-pastam.
- **Karte**: atrodot zemes vienību, cērtamie nogabali tiek iezīmēti automātiski (kailcirte virs limita —
  sagriezta: kailcirte + josla + kailcirte); laukuma statuss nosaka cirtes veidu; brīdina, ja
  saskarošās kailcirtes kopā pārsniedz limitu.

## 🧮 Cirsmas novērtējums (summu kalkulators)

Otrais režīms lapā *Meža inventarizācija* (`views/novertejums.py`, loģika `cirsma/novertejums.py`).
Ievelc vienu vai vairākus **CIRSMAS NOVĒRTĒJUMS** — PDF, **skenētu PDF, foto (JPG/PNG/TIFF) vai Word**
→ sistēma nolasa katru cirsmu un saskaita summas.

**Skenēti dokumenti (OCR)** (`cirsma/ocr.py`): Tesseract (serverī `packages.txt` → `tesseract-ocr`),
attēls tiek pagriezts, palielināts un binarizēts; katra tabulas rinda tiek pārbaudīta ar kontrolsummām
(lietkoksne = Resnā+Vidējā+Tievā; krāja = lietkoksne + malka + atlikumi; kolonnu summa = Kopā), un
nesalasīts cipars tiek atjaunots no tām (labojums redzams brīdinājumā). Sadaļā *Skenētie dokumenti —
pārbaudi nolasīto* blakus attēlam var izlabot galveni (platība, nogabali, kvartāls) un sugu tabulu.
Rokrakstu (piem., ar roku ierakstītu platību) OCR nenolasa droši — to pārbauda cilvēks.
Formātu atpazīst automātiski: **Mežvērte** (viens nogabals, ar € vērtībām) vai **pārdodamās cirsmas**
("Pārdod. cirsmas nr.", daudz cirsmu vienā PDF pa lapām, cirsmā var būt vairāki nogabali, tikai m³). Pēc noklusējuma rāda **nogabalu skaitu un platību**;
ar ⚙️ var ieslēgt vērtības (kopā / cirsmas / biomasas, €/ha, €/m³), krājas, sortimentus un koku skaitu.
**Apjoms pa sugām** vienmēr redzams — visu ielādēto novērtējumu kubi saskaitīti katrai sugai (krāja,
lietkoksne, malka, pārdošanai, daļa %, KOPĀ rinda); ar ⚙️ var pievienot koku skaitu un sortimentu
grupas (resnā / vidējā / tievā, p. malka, atlikumi). Ja kādam novērtējumam sugu tabula nav nolasīta,
lietotne to pasaka. **Vērtība pēc sortimentiem**: uzmērītie kubi (Resnā/Vidējā/Tievā/P.malka/Malka)
→ sortimenti × Cenrāža cenas − izdevumi − peļņas rezerve, salīdzinājums ar Mežvērtes vērtību. Brīdina par dublikātiem un nesakrītošām PDF kontrolsummām; CSV eksports.

## 📝 Līgumi — sagatavošana no formas

Sadaļa **Līgumi** (`views/ligumi.py`) — trīs režīmi: *Sagatavot līgumu*, *Sagataves un rekvizīti*,
*Datu izvilkšana no PDF* (iepriekšējā līgumu lapa).

- **Līguma veidi:** Cirsmas pirkuma līgums un Cirsmas pirkuma līguma priekšlīgums (ja taksācija jāpārtaisa —
  līgumā bez nogabaliem + VMD iesniegums meža inventarizācijas datu reģistrēšanai; skice kā 1. pielikums).
  Līgumu mapē priekšlīgumu var pārvērst par pirkuma līgumu.
- **Cirsmas pirkuma līgums** (`ligumu_gen/`): forma → Word līgums ar 2. pielikumu (pieņemšanas-nodošanas akts)
  + iepirkuma akts un izziņa (Excel) katram pārdevējam; PDF, ja serverī ir LibreOffice.
- Viens vai vairāki pārdevēji — *Pārdevējs/Pārdevēji* un locījumi mainās automātiski; summas, IIN
  (no summas − 25 % izdevumi, 10 %), rokas nauda un pārskaitāmā summa katram pārdevējam; summas vārdiem.
- Mainīgie punkti — varianti (piem., kas saskaņo krautuves; e-paraksts / klātienē), punktu izlaišana,
  teksta labošana tikai šim līgumam un papildu punkti.
- Punktu teksti, varianti, Pircēja rekvizīti un pārstāvji glabājas datubāzē (ar vēsturi), nevis repozitorijā.
  Word noformējums — `dati/ligumu_sagataves/cirsmas_pirkuma_ligums.docx` ({{marķieri}}, sk. `ligumu_gen/docx_gen.py`).
- Personas dati serverī netiek saglabāti; melnrakstu var lejupielādēt kā .json un atvērt vēlāk.

## Palaišana

```bash
pip install -r requirements.txt

# Komandrinda
python cli.py dati/Nogabalu_raksturojosie_raditaji_64560020029.pdf \
    --excel atskaite.xlsx --txt atskaite.txt

# Apvienotā web saskarne (sākuma logā izvēlies moduli)
streamlit run app.py

# Testi (pamācības piemērs, gabali.lv paraugi dati/gabali/, līgumu ekstrakcija)
pytest tests/ -v
```

## Datu avoti: VMD un gabali.lv

Formāts tiek atpazīts automātiski (`parse_inventory_pdf`) — lietotājam nekas nav jāizvēlas.

```
VMD PDF ──────► parser.py (parse_vmd_pdf) ─┐
                                           ├─► Nogabals (kopīgs modelis) ─► rules ─► sortiment ─► report
gabali.lv PDF ► gabali.py ─────────────────┘
```

**gabali.lv** (`cirsma/gabali.py`) — LaTeX ģenerēts PDF ar tabulas līnijām:
- garumzīmes (¯ ˇ ,) PDF ir atsevišķas rakstzīmes — tās tiek apvienotas ar burtiem pēc koordinātām;
- tabula tiek nolasīta pa šūnām (`find_tables`), nevis ar regex; rinda lapas apakšā bez
  vertikālajām līnijām tiek nolasīta pēc tās pašas tabulas kolonnu robežām;
- papildu atribūti: **faktiskā krāja pa sugām**, kopējā krāja, biezība, šķērslaukums, koku skaits,
  VMD plānotā darbība, aizsargjoslas, plantācijas audze, 2. stāvs, pēdējā cirte, bojājumi, komentāri;
- formulas daļa pēc `+` (sugas zem 5%, piem. `7B2E1P75+M75`) koeficientu summā neietilpst.

**Apjoms pa sugām**: ja avotā ir sugu tabula, izmanto faktiskās sugu proporcijas un kopējo krāju
(precīzāk nekā sadalījums pēc formulas koeficientiem); citādi — pēc formulas kā līdz šim.
Atskaitē redzama izmantotā metode.

**Riska karogi** (kailcirtes lēmumu nemaina, bet parāda speciālistam):
- ⚠ aizsargjoslas/apgrūtinājumi (īpaši ūdens objektu, kods 4002…) — arī VMD failiem;
- ⚠ VMD plāno citu cirti, nevis kailcirti (vai otrādi — ℹ);
- ⚠ kontrolsummas: krāja × platība pret kopējo krāju; sugu krāju summa pret kopējo (>10% un >3 m³);
- ℹ plantācijas audze, jaunaudze (<20 g., cērtama tikai sugas dēļ), 2. stāvs, bojājumi, komentāri.

Nogabalu numuri dažādos kvartālos atkārtojas — ja īpašumā ir vairāki kvartāli, atskaitē
nogabals tiek apzīmēts kā `3.kv. 12.nog`.

## Manuāli labojumi nogabalu tabulā

Web saskarnē nogabalu tabula ir rediģējama (abiem avotiem): **Cirtes veids, Platība, Meža tips,
Formula, Augstums, Caurmērs, Šķērslaukums G, Krāja m³/ha, Bonitāte, Vecums, Apjoms m³**. Pēc katra
labojuma viss tiek pārrēķināts (`cirsma/labojumi.py`):

- formula (piem. `5B5E`) → sugu sadalījums pēc jaunās formulas; nederīga formula netiek pieņemta;
- augstums vai G → krāja = G × veidaugstums(valdošā suga, H), ja krāja nav labota manuāli;
- meža tips → mainās kailcirtes platības limits;
- bonitāte / vecums / caurmērs → kailcirtes kritēriji tiek pārvērtēti no jauna;
- platība / krāja → apjoms = krāja × platība (sugu proporcijas saglabājas);
- apjoms → manuāli ievadītais aizstāj aprēķināto (sugu proporcijas saglabājas);
- cirtes veids → manuāls lēmums aizstāj sistēmas lēmumu (pamatojumā redzams arī sistēmas lēmums);
- dzēsta šūna → atjauno PDF vērtību; poga "Atiestatīt visus labojumus" atjauno visu.

Labotie nogabali tiek atzīmēti ar ✎ tabulā, teksta un Excel atskaitē. Oriģinālie PDF dati netiek mainīti.

gabali.lv avotam pie katra nogabala redzama arī PDF papildu informācija (kolonna "Info no PDF",
sadaļa zem tabulas un atskaitēs): "Nogabala meža inventarizācija veikta …", 2. stāvs,
platību sadalījums, pēdējā cirte, plānotā darbība u.c.

## 2. modulis: līgumu datu izvilkšana

- `cirsma/ligumi.py` — divi ekstrakcijas režīmi:
  - **Deterministiskais** (regex heiristikas latviešu līgumiem) — strādā bez
    ārējiem servisiem; katram laukam validācijas piezīmes (⚠ = manuāla pārbaude).
  - **MI režīms** (Claude API, ja sānjoslā ievada API atslēgu) — noturīgs pret
    brīvu formātu; MI atbilde tiek krusteniski validēta pret deterministisko
    ekstrakciju (summu nesakritība → brīdinājums).
- Paraugu līgumi (izdomāti uzņēmumi un dati): `dati/ligumi/` — ģenerēti ar
  `python scripts/gen_paraugi.py`.
- Kļūdu apstrāde: tukšs/skenēts PDF → skaidrs brīdinājums; neatrasts lauks →
  ⚠ piezīme, nevis kluss izlaidums; reģ. nr. garuma kontrole; summas konteksta
  pārbaude ("pirkuma maksa"/"nomas maksa" vs vienkārši lielākais skaitlis).

## 3. modulis: 📊 Atskaites (leadu metriki no monday.com)

Savāc datus no iepirkumu agentu monday boardiem caur monday GraphQL API un aprēķina
CEO metrikus (dokuments *Monday_metrics*).

```
monday API ──► atskaites/monday.py ──► modelis.py ──────────────► metrikas.py ──► eksports.py
(boardi,       (lapošana, limiti,      (kolonnu karte, rindas      (periods,        (Excel 6 lapas,
 rindas)        kļūdas)                 → leadi pēc kadastra Nr.)   definīcijas)     teksts)
```

**Lead definīcija:** 1 lead = 1 **īpašuma** kadastra Nr. Visas zemes vienības (monday rindas)
vienā īpašumā = 1 lead, platība un m³ summējas. Viens īpašnieks ar 2 īpašumiem = 2 leadi;
2 īpašnieki vienam īpašumam = 1 lead. Rinda bez īpašuma Nr. tiek piesaistīta īpašumam pēc
zemes vienības apz. vai tālruņa (ja viennozīmīgi); citādi kļūst par atsevišķu leadu un
nonāk sadaļā "Datu kvalitāte". **Atjaunots** = tas pats īpašums atkal pēc >365 dienām.

**Metriki** (katrs notikums periodā pēc sava datuma): leadi kopā / unikāli / atjaunoti /
kvalitatīvi / mērķa / proaktīvi; kvalificēti + vid. laiks; priekšvērtējumi + laiks +
dienā/nedēļā/mēnesī; tikšanās; apsekoti + laiks līdz gala piedāvājumam; nopirkti
(gab., m³, ha, EUR, cenas samazinājums pret maks. gala piedāvājumu); atteikti + iemesli.
Papildus: sadalījums pa agentiem, piltuve tagad (pēc grupām), leadu tabula.

**Kolonnas** tiek atpazītas automātiski pēc nosaukuma (sk. `LAUKI` failā `atskaites/modelis.py`);
sasaisti un grupu nozīmi var mainīt cilnē *Iestatījumi* (saglabājas
`dati/monday_konfiguracija.json`, nav repozitorijā). Ja boardā kolonnas nav, metriks netiek
izdomāts — tas paliek "—" ar piezīmi; trūkstošās kolonnas var izveidot boardā no cilnes
*Iestatījumi → Board standarts*.

```bash
# Tokens: monday → profila bilde → Developers → My access tokens
# Web: ieliec .streamlit/secrets.toml rindu  MONDAY_API_TOKEN = "..."  (vai ievadi sānjoslā)
export MONDAY_API_TOKEN=...
python scripts/monday_atskaite.py --menesis 2026-10 --excel oktobris.xlsx   # ieplānojams ar cron
python scripts/monday_atskaite.py --demo                                     # bez API
```

Demo režīms (`atskaites/demo.py`) ļauj sadaļu izmēģināt bez tokena.

## 4. modulis: 🗺️ Karte (beta) — cirsmu atzīmēšana, mērījumi un pārrēķins

`views/karte.py`, loģika `karte/`:

- **Slāņi** (`karte/slani.py`) — tikai trīs (LVM GEO brīvpieejas WMS): ortofoto (pamatne), VMD
  nogabali un izlīdzinātie veģetācijas vainagi (LiDAR). Sānjoslā — slāņu ieslēgšana, caurspīdīgums
  un nogabalu numuri.
- **Cirsmu iezīmēšana** — klikšķis uz nogabala parāda VMD datus (ar pogu *Iezīmēt nogabalu*);
  rīkjoslas pogā ieslēdzams **iezīmēšanas režīms**, kurā klikšķis uzreiz iezīmē visu nogabalu.
  Figūras var zīmēt arī brīvi; rediģēšanas punkti un malu garumi redzami tikai izvēlētajai figūrai.
  Krāsas: kailcirte — sarkana, kopšanas / izlases — zila, apaugums — pelēks.
- **Zem kartes — tikai iezīmētie nogabali** (`karte/cirsmas.py`): figūra × nogabals = viena rinda
  (Nr., cirtes veids, platība pēc kartes, meža tips, formula, H, D, G, m³/ha, apjoms). Viss rediģējams
  un pārrēķinās uzreiz; cirtes veida maiņa pārkrāso figūru. Zem tabulas — **Gala atskaite** (platības un
  apjomi pa cirtes veidiem, pa sugām, finanses, sortimenti).
- **Provizoriskais akts (Excel)** (`cirsma/akts.py`, veidne `dati/veidnes/provizoriskais_akts.xlsx`):
  1. lapa *Priekšvērtējums* aizpildīta no rezultātiem, MZP = ortofoto ar iezīmētajām cirsmām
  (`karte/mzp.py`); 2. lapa *Gala atskaite* — apjomi pa sugām un cirtes veidiem, sortimenti, finanses.
  Faila nosaukums `NĪ_<nosaukums>_<kadastrs>.xlsx`.
- **Saglabāšana tīkla mapē** — poga *Saglabāt* saglabā darbu datubāzē un ieliek Excel aktu rindā
  (tabula `eksporti`); `scripts/eksports_uz_mapi.py`, palaists uzņēmuma tīkla datorā, to ieraksta
  `\\FS01-BALT\Group$\@DEPARTAMENTI\NĪ,cirsmas\Mežsaimniecība\Meza_fonds\!Attālinātā apsekošana`
  (uzstādīšana — skripta sākumā). Lietotnē redzams, vai sinhronizācija strādā.
- **Meklēšana pēc kadastra** (`karte/kadastrs.py`) — ievadi zemes vienības kadastra apzīmējumu
  (11 cipari, var vairākus): robeža no VZD "Kadastrālie zemes gabali (INSPIRE)" WFS (CC BY 4.0,
  atjauno reizi nedēļā) tiek iezīmēta kartē, karte pietuvinās un ieslēdzas VMD nogabalu slānis.
  Ielādējot inventarizācijas PDF, tā zemes vienība tiek atrasta automātiski. Rāda reģistrēto un
  grafisko (LKS-92) platību; robežu var pievienot kā objektu.
- **Nogabali no Meža valsts reģistra** (`karte/mvr.py`, `scripts/mvr_dati.py`) — atrodot zemes
  vienību, tiek ielādēti tās nogabali ar robežām un taksācijas datiem (formula, vecums, bonitāte,
  H, D, krāja) no VMD atvērtajiem datiem (CC0). GitHub Actions (`.github/workflows/mvr-dati.yml`)
  reizi ceturksnī lejupielādē reģistru (~650 MB) un publicē to Release `mvr-dati` kā mazus failus
  `mvr_XXXX.parquet` pa kadastra teritorijām; aplikācija ielādē tikai vajadzīgo. Ja repozitorijs ir
  privāts, Streamlit Secrets jābūt `MVR_GITHUB_TOKEN` (fine-grained tokens ar *Contents: Read-only*). Kartē nogabali
  ir klikšķināmi (VMD dati, kailcirtes atbilstība). Ja ielādēts inventarizācijas PDF, aprēķinā
  izmanto PDF datus, bet robežas — no reģistra.
- **Automātiska sadale pa nogabaliem** (`karte/cirsmas.py`) — figūra tiek sadalīta pa nogabaliem pēc
  robežu pārklāšanās (LKS-92); sīkas malu pārklāšanās (< 0,01 ha vai < 2 % nogabala un < 10 % figūras)
  un daļa ārpus nogabaliem tiek pieskaitīta lielākajai daļai, lai kopējā platība = figūras platība.
- **VZD piekļuve caur Latvijas serveri** — VZD datu servisi atbild tikai Latvijas IP adresēm
  (pārbaudīts no ~50 valstu serveriem). Uz Latvijas VPS (Nano IT, Rīga) ar
  `scripts/proxy_uzstadit.sh` tiek uzlikts Squid starpniekserveris ar paroli, kas laiž cauri tikai
  HTTPS uz `*.gov.lv`, `*.kadastrs.lv`, `*.geolatvija.lv`, `*.lvm.lv`, `*.lvmgeo.lv`. Aplikācija to
  izmanto, ja Streamlit Secrets ir `VZD_PROXY = "http://baltu:<parole>@<IP>:38129"`; bez tā
  zemes vienību meklē pēc MVR nogabaliem (meža daļa).
- **Zīmēšana un mērījumi** — laukumi, līnijas, taisnstūri, punkti (Leaflet.draw, latviski), robežu
  labošana un dzēšana, ātrais mērīšanas rīks, GPS atrašanās vieta, pāreja uz WGS84 / LKS-92 koordinātām.
  Platības un garumi tiek rēķināti **LKS-92 / TM (EPSG:3059)**; pārklāšanās tiek atzīmēta.
- **Imports / eksports** — KML (arī tīmekļa karšu zīmēšanas rīku `ExtendedData COLOR`), GeoJSON un
  **SHP** (.zip vai .shp + .dbf + .shx + .prj; koordinātas pārveido no .prj, bez tā pieņem LKS-92);
  importēto krāsu nozīmi var piešķirt statusam ar vienu klikšķi. Eksports: KML, GeoJSON, Excel.
- **Pārrēķins** (`karte/cirsmas.py`) — apjoms un iegādes summa pārrēķinās ar tiem pašiem moduļiem
  kā Meža inventarizācijas sadaļā; platība ir figūras platība kartē (nogabals netiek sadalīts
  automātiski — kailcirti virs limita sadali kartē ar atdalošo joslu, sistēma brīdina).

## 5. modulis: ✏️ Cirsmas skice

Sadaļa **Cirsmas skice** (`views/skice.py`, loģika `skice/`) — cirsmas robeža → A4 PDF skice ar
virsotņu koordinātu tabulu, mērogā, ar ziemeļu bultu, lineāro mērogu un apliecinājumu.

- **Ievade:** KML / KMZ (poligoni ar caurumiem, MultiGeometry, līnijas un GPS trases `gx:Track`;
  ja failā ir tikai punkti — kontūra no tiem), SHP (ZIP vai atsevišķi faili; LKS-92 abi varianti —
  False Northing −6 000 000 un 0, LKS-2020, WGS84; bez `.prj` — pēc koordinātām), GeoJSON, kā arī
  **laukumi no Kartes** (nolasa `karte_objekti`, Karti nemaina). Kvartālu, nogabalu, kadastru un
  īpašumu ņem no atribūtiem vai nosaukuma (`12/5`, `kv. 12 nog. 6, 7`, `3.kv. 12`).
- **Koordinātas:** LKS-92 TM vai **LKS-2020 TM** — pārrēķins ar LĢIA oficiālo NTv2 virsmu
  `dati/lks/LKS92toLKS2020NTv2.gsb` (2023-07-11), bez interneta; pārbaudīts pret PROJ. Tabulā X/Y
  secību var mainīt; zem tabulas norādīta sistēma.
- **Kontūra:** numerācija pulksteņrādītāja virzienā no ZR stūra (vai kā failā), bez atkārtota beigu
  punkta; vienkāršošana GPS trasēm (Duglass–Pekers, brīdina, ja platība mainās > 0,5 %); pārbaudes —
  robeža krusto sevi, nenoslēgta līnija, kadastrā ne 11 cipari, ārpus Latvijas.
- **Mērogs:** vienmēr 1:5000 (iesniegšanai); savām vajadzībām var izvēlēties 1:1000–1:25000. Ja cirsma
  neietilpst lapā, rīks brīdina. Gara tabula sadalās divās kolonnās vai turpinās nākamajā lapā.
- **Fona karte:** LVM GEO ortofoto vai topokarte, virsū kadastra robežas / VMD nogabali (tie paši slāņi
  kā Kartē, `karte/slani.py`); pieprasa serveris, ja vajag — caur `VZD_PROXY`.
- **Rezultāts:** PDF (viena vai visas cirsmas vienā failā), SHP slānis (visas cirsmas ar platību un
  atribūtiem, izvēlētajā sistēmā) un koordinātas CSV. Nākamās cirsmas manto aizpildītos laukus.

## 6. modulis: 💶 Gala vērtējums

Sadaļa **Gala vērtējums** (`views/gala_vertejums.py`, loģika `gala_vertejums/`) — aizpildīts
**apsekošanas akts** (Excel, lapa "Apsekošana") → `Īpašuma_nosaukums_Kadastra_numurs_Gala_vērtējums.xlsx`.
Prasības: I. Salinieks (SIA "Baltu Koks"), 2026. g. decembris. Pārējās sadaļas un to cenrādis netiek
ietekmēti.

- **Nolasīšana** (`akts.py`): lauki pēc etiķetēm, ne fiksētām adresēm; 4 ciršu bloki (kailcirte, kopšanas,
  izlases, apaugums) — platība, sugu cērtamie m³, sortimentu %; apstākļi, sagatavošanas darbi, komentāri,
  nogabalu ierobežojumi. Akta nosauktie diapazoni netiek lietoti (daļa norāda uz nepareizām šūnām).
  Sortimentu grupas: A klase + finieris A/B/C + ZB → zāģbaļķis/finieris; gulsnis; SB; tara; PM;
  kamīnmalka + malka. Apsekotāja apjomi netiek mainīti.
- **Aprēķins** (`aprekins.py`, tas pats Excel formulās): sortimenta m³ = sugas m³ × %; ieņēmumi = m³ × cena;
  izstrāde / transports = sugas m³ × €/m³; vērtība uz celma = ieņēmumi − izmaksas; koksnes pirkuma cena =
  vērtība × (1 − peļņas norma); gala cena = koksnes cena + platība × zemes cena − papildu izmaksas.
- **Excel** (`excel.py`): Kopsavilkums, Cenas_sortimenti, lapa katram paredzētajam cirtes veidam,
  Avots_piezīmes. Visi aprēķini — formulas; dzeltenās šūnas maināmas (cenas, izmaksas, peļņa, zemes cena,
  papildu izmaksas, sortimentu %); sugas un sortimenti bez apjoma paslēpti (formulas paliek); apmales,
  2 zīmes aiz komata, krāsas pēc apstiprinātā parauga. Dzīvas pārbaudes (Atbilst / Neatbilst) mainās līdz
  ar labojumiem failā.
- **Datu pārbaude** (`parbaudes.py`): obligātie lauki, sugu summa = cirtes "Kopā", ciršu summa = kopējais
  apjoms, sortimentu % = 100 %, sortimentu m³ = sugas m³ (arī akta pašam aprēķinātie m³), platība ≤
  īpašuma platība, formulas bez kļūdām, kopsavilkums = detalizētie aprēķini, cenas sortimentiem ar apjomu.
  Nekas netiek aizstāts ar pieņēmumiem. Formulas pārbauda `formulas.py` — neliels Excel formulu
  aprēķinātājs (bez LibreOffice serverī); tas arī ieraksta aprēķinātās vērtības failā priekšskatījumiem.
- **Riski** (`apstakli.py`): 13 akta rādītāji; izceļ tos, kas var palielināt izmaksas vai ierobežot
  darbību (pievešana > 500 m, slikti apstākļi, sezonāla izstrāde, krautuve jāsaskaņo, robežas jāatjauno,
  sagatavošanas darbi, aizsargjoslas, ierobežojumi, komentāros: mitrs, rises, applūdis, trupe u.c.).
  Izmaksas netiek mainītas — tiek norādīts, ko pārskatīt.
- **Standarta cenas**: cilnē "Cenas un izmaksas" — "Saglabāt kā standartu" (datubāzē, iestatījums
  `gala_vertejums_cenas`, ar vēsturi).

## Verifikācija pret pamācības piemēru

(Tikai kailcirtes, kā pamācībā. Ar jaunajiem noteikumiem šim īpašumam klāt nāk 5.nog kopšanas cirte, 21 m³.)

| Rādītājs | Pamācībā | Sistēmas rezultāts |
|---|---|---|
| Kailcirtes nogabali | 1;3;4;7;8;12 | 1;3;4;7;8;12 ✅ |
| Cērtamais apjoms | 1039 m³ | 1038.94 m³ ✅ |
| E / B / A / Ba / Bl | 34 / 499 / 102 / 391 / 12 m³ | 33.98 / 498.55 / 102.30 / 391.38 / 12.72 ✅ |
| Ieņēmumi | 56 322.14 EUR | 56 321.34 EUR ✅ |
| Max iegādes summa | 28 249 EUR | 28 248 EUR ✅ (±1 EUR noapaļošana) |
| Cena | 27.19 EUR/m³ | 27.19 EUR/m³ ✅ |

## Pieņēmumi

- Valdošā suga = pirmā (lielākā) komponente mežaudzes formulā; tās vecums —
  no formulas (ja nav, izmanto audzes vecumu no kolonnas "vecums").
- Sortimentu īpatsvari un cenas ņemti no pamācības matricas kā noklusējums;
  tie ir konfigurējami (Streamlit sānjoslā vai kodā `NOKLUSEJUMA_MATRICA`).
- Sugas bez savas matricas kolonnas (piem., Bl — blīgzna) nonāk kolonnā "Citi"
  (100% malka), tāpat kā pamācības piemērā.
- Nogabali, kas nav mežaudze (lauces, bebru applūdinājumi u.tml.), netiek vērtēti.
- Melnalksnis VMD formulās var būt gan `M`, gan `Ma` — abi tiek apstrādāti vienādi.

## Kļūdu apstrāde un robustums

- Ja PDF nav nolasāms (cits formāts, skenēts attēls) — skaidra kļūda ar
  ieteikumu (OCR / manuāla pārbaude), nevis kluss nepareizs rezultāts.
- Formulas kontrolsumma: koeficientiem jāsummējas uz 10; ja ne — nogabals
  tiek marķēts manuālai pārbaudei, nevis rēķināts nepareizi.
- Nezināma valdošā suga → "manuāla pārbaude", konservatīvi NEatļaujot kailcirti.
- Aprēķini ir 100% deterministiski (Python, ne LLM) — auditējami un atkārtojami.

## Iespējamie nākamie soļi produkcijai

- **E-pasta plūsma**: n8n/Make scenārijs — PDF pienāk e-pastā → API izsauc šo
  aprēķinu → atskaite automātiski aiziet atpakaļ speciālistam.
- **LLM ekstrakcijas rezerves slānis**: ja PDF izkārtojums atšķiras no VMD
  standarta, Claude/GPT API ar strikti definētu JSON shēmu + kontrolsummu
  validāciju pret deterministiskajiem aprēķiniem.
- Vēsturisko aprēķinu datubāze un cenu matricas versiju pārvaldība.
