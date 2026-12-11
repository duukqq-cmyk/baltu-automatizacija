"""Cirsmas novērtējuma PDF nolasīšana un summēšana.

Atbalstītie formāti (atpazīst automātiski):

* **Mežvērte** — "CIRSMAS NOVĒRTĒJUMS" ar galveni "Saimniecība: … Kadastrs: …",
  viens nogabals, ir € vērtības (cirsmas, biomasas, kopā).
* **Pārdodamās cirsmas** — "CIRSMAS NOVĒRTĒJUMS / Pārdod. cirsmas nr. …",
  viena cirsma lapā (PDF var saturēt daudzas), cirsmā var būt vairāki nogabali,
  tikai apjomi (m³) — € vērtību nav.

Viens PDF var saturēt vairākas cirsmas: teksts tiek dalīts pa lapām, un lapa
bez virsraksta tiek pievienota iepriekšējai cirsmai (turpinājums).

Skenēti PDF, foto (JPG/PNG/TIFF …) un Word (.docx) ar tabulas attēlu tiek nolasīti ar OCR
(cirsma/ocr.py): teksts tiek sakārtots tādā pašā formā kā PDF teksts, tad tiek pārbaudītas
tabulas kontrolsummas (lietkoksne = resnā + vidējā + tievā; krāja = lietkoksne + malka +
atlikumi; pārdodamais = lietkoksne + malka; sugu summa = Kopā) un viena kļūdaini nolasīta
šūna rindā tiek izlabota automātiski (ar atzīmi), pārējais — brīdinājums.

Tīra loģika bez Streamlit — UI ir views/novertejums.py.
"""
from __future__ import annotations

import difflib
import io
import os
import re
import unicodedata
from dataclasses import dataclass, field

import pdfplumber

FORMATS_MEZVERTE = "Mežvērte"
FORMATS_PARDODAMA = "Pārdodamā cirsma"

# ---------------------------------------------------------------------------
# Skaitļi
# ---------------------------------------------------------------------------

_DEC_RE = re.compile(r"^-?\d+[.,]\d+$")
_INT_RE = re.compile(r"^-?\d+$")


def skaitlis(s: str | None) -> float | None:
    """'35 038,99' -> 35038.99 ; '0.52' -> 0.52 ; '1' -> 1.0 ; '' -> None"""
    if s is None:
        return None
    s = s.replace(" ", " ").replace(" ", "").strip().replace(",", ".")
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        return None


def fmt(v: float | None, dec: int = 2) -> str:
    """Latviskais formāts: atstarpe tūkstošiem, komats decimāldaļai."""
    if v is None or v != v:  # None vai NaN
        return "—"
    return f"{v:,.{dec}f}".replace(",", " ").replace(".", ",")


def _skaits_un_decimali(tokeni: list[str]) -> tuple[int | None, list[float]]:
    """Koku skaits var būt ar tūkstošu atstarpi ('1 453 751,52 ...'), tāpēc visus
    veselos skaitļus pirms pirmā decimālskaitļa savienojam vienā."""
    dalas: list[str] = []
    i = 0
    while i < len(tokeni) and _INT_RE.match(tokeni[i]):
        dalas.append(tokeni[i])
        i += 1
    skaits = int("".join(dalas)) if dalas else None
    decimali = [v for v in (skaitlis(t) for t in tokeni[i:]) if v is not None]
    return skaits, decimali


def _veselie_beigas(tokeni: list[str]) -> list[int]:
    """Veselie skaitļi aiz pēdējā decimālskaitļa — saglabājamo koku skaits."""
    pedejais = max((i for i, t in enumerate(tokeni) if _DEC_RE.match(t)), default=-1)
    return [int(t) for t in tokeni[pedejais + 1:] if _INT_RE.match(t)]


# Sugu nosaukumi dažādos formātos → vienots nosaukums
_SUGU_SINONIMI = {
    "BAlksnis": "Baltalksnis",
    "MAlksnis": "Melnalksnis",
    "Ozols/Os": "Ozols/Osis",
}


def _suga(nosaukums: str) -> str:
    return _SUGU_SINONIMI.get(nosaukums, nosaukums)


# ---------------------------------------------------------------------------
# Datu modelis
# ---------------------------------------------------------------------------

# Mežvērtes sugu tabulas kolonnas aiz koku skaita (secība kā PDF)
_KOL_MEZVERTE = ["kraja", "lietkoksne", "ip_kval", "resna", "videja", "tieva",
                 "p_malka", "malka", "atlikumi", "pardosanai", "vid_koks"]
# Pārdodamās cirsmas tabula (nav īp. kvalitātes un P.malkas)
_KOL_PARDODAMA = ["kraja", "lietkoksne", "resna", "videja", "tieva",
                  "malka", "atlikumi", "pardosanai", "vid_koks"]
SUGU_SUMMEJAMAS = ["skaits", "kraja", "lietkoksne", "resna", "videja", "tieva",
                   "p_malka", "malka", "atlikumi", "pardosanai"]


@dataclass
class Novertejums:
    """Viena cirsma (Mežvērtē — viens nogabals; pārdodamām cirsmām — var būt vairāki)."""
    fails: str
    formats: str = ""
    lapa: int | None = None          # PDF lapa, kur sākas šī cirsma (1-bāzēta)
    saimnieciba: str = ""
    ipasnieks: str = ""
    novads: str = ""
    pagasts: str = ""
    kadastrs: str = ""
    mezsaimnieciba: str = ""
    iecirknis: str = ""
    cirsmas_nr: str = ""
    kvartals: str = ""
    nogabali: list = field(default_factory=list)   # ["5"] vai ["01", "03", ...]
    platiba: float | None = None
    uzmerija: str = ""
    datums: str = ""
    cirtes_veids: str = ""
    koku_skaits: int | None = None
    kopa: dict = field(default_factory=dict)       # "Kopā" rinda
    sugas: list = field(default_factory=list)      # [{suga, skaits, kraja, ...}]
    saglabajamie: int | None = None
    saglabajamie_kraja: float | None = None
    cirsmas_kraja: float | None = None
    cirsmas_vertiba: float | None = None
    biomasas_apjoms: float | None = None
    biomasas_vertiba: float | None = None
    vertiba_kopa: float | None = None
    bridinajumi: list = field(default_factory=list)
    ocr: bool = False                              # nolasīts no skenēta attēla
    attels: bytes | None = None                    # OCR — sīktēls (JPEG) salīdzināšanai
    ocr_labojumi: int = 0                          # cik šūnas izlabotas pēc kontrolsummām

    @property
    def nogabali_teksts(self) -> str:
        return ", ".join(self.nogabali) if self.nogabali else "?"

    @property
    def nosaukums(self) -> str:
        return f"{self.kvartals or '?'}. kv. {self.nogabali_teksts}. nog."

    @property
    def ipasums(self) -> str:
        """Kas identificē īpašumu dublikātu pārbaudei un grupēšanai."""
        if self.kadastrs:
            return self.kadastrs
        if self.mezsaimnieciba:
            return f"{self.fails_bez_pap} / {self.mezsaimnieciba}-{self.iecirknis}"
        return self.fails_bez_pap

    @property
    def ipasuma_nosaukums(self) -> str:
        if self.saimnieciba:
            return f"{self.saimnieciba} ({self.kadastrs})" if self.kadastrs else self.saimnieciba
        return self.fails_bez_pap

    @property
    def fails_bez_pap(self) -> str:
        return os.path.splitext(os.path.basename(self.fails))[0] if self.fails else "—"

    @property
    def avots(self) -> str:
        return f"{self.fails}, {self.lapa}. lpp." if self.lapa else self.fails


# ---------------------------------------------------------------------------
# Parsētāji
# ---------------------------------------------------------------------------

def _nem(pattern: str, teksts: str, flags=0) -> str:
    m = re.search(pattern, teksts, flags)
    return m.group(1).strip() if m else ""


_MEZVERTE_SUGA_RE = re.compile(
    r"^([A-ZĀČĒĢĪĶĻŅŠŪŽ][a-zāčēģīķļņšūž]+(?:\s[a-zāčēģīķļņšūž]+)?)\s+(\d[\d\s,.]*)$"
)


def _parse_mezverte(teksts: str, n: Novertejums) -> None:
    n.formats = FORMATS_MEZVERTE
    n.saimnieciba = _nem(r"Saimniecība:\s*(.*?)\s*Īpašnieks:", teksts)
    n.ipasnieks = _nem(r"Īpašnieks:\s*(.*?)\s*Uzmērīja:", teksts)
    n.uzmerija = _nem(r"Īpašnieks:.*?Uzmērīja:\s*([^\n]+?)\s*$", teksts, re.M)
    n.novads = _nem(r"Novads:\s*(.*?)\s*Kadastrs:", teksts)
    n.pagasts = _nem(r"Pagasts:\s*(.*?)\s*Kvartāls:", teksts)
    n.kadastrs = _nem(r"Kadastrs:\s*(\d+)", teksts)
    n.kvartals = _nem(r"Kvartāls:\s*(\S+)", teksts)
    nog = _nem(r"(?<!A\.)Nogabals:\s*(\S+)", teksts)
    a_nog = _nem(r"A\.Nogabals:\s*(\S+)", teksts)
    if nog:
        n.nogabali = [f"{nog}/{a_nog}" if a_nog and a_nog != "0" else nog]
    n.platiba = skaitlis(_nem(r"Platība:\s*([\d\s]*[.,]?\d+)\s*ha", teksts))
    n.datums = _nem(r"Uzmērīšanas datums:\s*(\d{1,2}\.\d{1,2}\.\d{4})", teksts)
    n.cirtes_veids = _nem(r"Meža izmantošanas veids:\s*(.+)", teksts)
    ks = _nem(r"Koku skaits:\s*([\d\s]+?)\s*gab", teksts)
    n.koku_skaits = int(ks.replace(" ", "")) if ks else None

    summa = r"\s*([\d\s]+,\d+)"
    n.cirsmas_kraja = skaitlis(_nem(r"Cirsmas krāja, m3:" + summa, teksts))
    n.cirsmas_vertiba = skaitlis(_nem(r"Cirsmas vērtība, €:" + summa, teksts))
    n.biomasas_apjoms = skaitlis(_nem(r"Biomasas apjoms, ber\.m3:" + summa, teksts))
    n.biomasas_vertiba = skaitlis(_nem(r"Biomasas vērtība, €:" + summa, teksts))
    n.vertiba_kopa = skaitlis(_nem(r"Vērtība kopā, €:" + summa, teksts))

    for rinda in teksts.splitlines():
        rinda = rinda.strip()
        if rinda.startswith("Kopā:"):
            tok = rinda[len("Kopā:"):].split()
            skaits, dec = _skaits_un_decimali(tok)
            if len(dec) >= len(_KOL_MEZVERTE):
                n.kopa = {"skaits": skaits, **dict(zip(_KOL_MEZVERTE, dec))}
                beigas = _veselie_beigas(tok)
                n.saglabajamie = beigas[0] if beigas else 0
            continue
        m = _MEZVERTE_SUGA_RE.match(rinda)
        if not m or m.group(1) in ("Kopā", "Sugas", "Mežvērte"):
            continue
        tok = m.group(2).split()
        skaits, dec = _skaits_un_decimali(tok)
        if skaits is None or len(dec) < len(_KOL_MEZVERTE):
            continue
        beigas = _veselie_beigas(tok)
        n.sugas.append({"suga": _suga(m.group(1)), "skaits": skaits,
                        **dict(zip(_KOL_MEZVERTE, dec)),
                        "saglabajamie": beigas[0] if beigas else 0})

    if n.vertiba_kopa is None:
        n.bridinajumi.append("Nav nolasīta 'Vērtība kopā'.")
    if None not in (n.cirsmas_vertiba, n.biomasas_vertiba, n.vertiba_kopa):
        if abs(n.cirsmas_vertiba + n.biomasas_vertiba - n.vertiba_kopa) > 0.05:
            n.bridinajumi.append("Cirsmas + biomasas vērtība nesakrīt ar 'Vērtība kopā'.")


def _tabulas_rinda(rinda: str, kolonnas: list[str]) -> tuple[str, dict] | None:
    """'Egle 659 165,78 137,17 ...' -> ('Egle', {...}); 'Kopā 2407 ...' -> ('Kopā', {...})."""
    tok = rinda.split()
    if len(tok) < 2 + len(kolonnas) or not re.match(r"^[A-Za-zĀ-ž]", tok[0]):
        return None
    vards = tok[0]
    skaits, dec = _skaits_un_decimali(tok[1:])
    if skaits is None or len(dec) != len(kolonnas):
        return None
    return vards, {"skaits": skaits, **dict(zip(kolonnas, dec))}


def _parse_pardodama(teksts: str, n: Novertejums) -> None:
    n.formats = FORMATS_PARDODAMA
    n.cirsmas_nr = _nem(r"Pārdod\.\s*cirsmas nr\.\s*(\S+)", teksts)
    n.mezsaimnieciba = _nem(r"Mežsaimniecība\s+(\S+)", teksts)
    n.iecirknis = _nem(r"Iecirknis\s+(\S+)", teksts)
    n.kvartals = _nem(r"Kvartāls\s+(\S+)", teksts)
    nog = _nem(r"^Nogabali\s+(.+?)\s*$", teksts, re.M)
    n.nogabali = [x.strip() for x in re.split(r"[,;]", nog) if x.strip()]
    n.platiba = skaitlis(_nem(r"Platība,\s*ha\s+(\d+(?:[.,]\d+)?)", teksts))
    n.cirtes_veids = _nem(r"Cirtes veids\s+(\S+)", teksts)
    n.datums = _nem(r"Dastoja\s+(\d{1,2}\.\d{1,2}\.\d{4})", teksts)

    sadala = "apjomi"
    for rinda in teksts.splitlines():
        rinda = rinda.strip()
        if rinda.startswith("Saglabājamie koki"):
            sadala = "saglabajamie"
            continue
        if sadala == "apjomi":
            r = _tabulas_rinda(rinda, _KOL_PARDODAMA)
            if not r:
                continue
            vards, vert = r
            if vards == "Kopā":
                n.kopa = vert
            else:
                n.sugas.append({"suga": _suga(vards), **vert})
        elif rinda.startswith("Kopā") and "/" in rinda:
            # "Kopā 8 / 4 8 / 4 0 / 0 0 / 0 11,24 11,24 0,00 0,00"
            m = re.match(r"Kopā\s+(\d+)\s*/", rinda)
            dec = [skaitlis(t) for t in rinda.split() if _DEC_RE.match(t)]
            if m:
                n.saglabajamie = int(m.group(1))
            if dec:
                n.saglabajamie_kraja = dec[0]

    if n.kopa:
        n.koku_skaits = n.kopa.get("skaits")
        n.cirsmas_kraja = n.kopa.get("kraja")
    if n.saglabajamie is None:
        n.saglabajamie = 0


def parse_novertejums_teksts(teksts: str, fails: str = "", lapa: int | None = None) -> Novertejums:
    """Nolasa vienu cirsmu no teksta. Formātu atpazīst automātiski."""
    if "CIRSMAS NOVĒRTĒJUMS" not in teksts.upper():
        raise ValueError("Neizskatās pēc cirsmas novērtējuma PDF.")

    n = Novertejums(fails=fails, lapa=lapa)
    if re.search(r"Pārdod\.\s*cirsmas nr\.|Lielumu tabula", teksts):
        _parse_pardodama(teksts, n)
    elif "Saimniecība:" in teksts or "Mežvērte" in teksts:
        _parse_mezverte(teksts, n)
    else:
        raise ValueError("Nezināms cirsmas novērtējuma formāts (nav ne Mežvērtes, "
                         "ne pārdodamās cirsmas galvenes).")

    if not n.nogabali and n.platiba is None and not n.kopa:
        raise ValueError(f"Formāts '{n.formats}' atpazīts, bet neizdevās nolasīt ne nogabalus, "
                         "ne platību, ne apjomus.")

    # Kontrolsummas
    if not n.nogabali:
        n.bridinajumi.append("Nav nolasīts nogabala numurs.")
    if n.platiba is None:
        n.bridinajumi.append("Nav nolasīta platība.")
    if not n.kopa:
        n.bridinajumi.append("Nav nolasīta apjomu 'Kopā' rinda.")
    if n.sugas and n.kopa:
        if abs(sum(s["kraja"] for s in n.sugas) - n.kopa["kraja"]) > 0.05 * max(1, len(n.sugas)):
            n.bridinajumi.append("Sugu krāju summa nesakrīt ar 'Kopā' rindu.")
    return n


def _sadalit_cirsmas(lapas: list[str]) -> list[tuple[int, str]]:
    """Lapas → cirsmas. Lapa ar virsrakstu sāk jaunu cirsmu; lapa bez tā ir turpinājums."""
    cirsmas: list[tuple[int, str]] = []
    for i, t in enumerate(lapas, start=1):
        if not t.strip():
            continue
        if "CIRSMAS NOVĒRTĒJUMS" in t.upper() or not cirsmas:
            cirsmas.append((i, t))
        else:
            sak, iepr = cirsmas[-1]
            cirsmas[-1] = (sak, iepr + "\n" + t)
    return cirsmas


def parse_novertejums_pdf(dati: bytes | str, fails: str = "") -> list[Novertejums]:
    """Nolasa PDF (baiti vai ceļš) → visas tajā esošās cirsmas.

    Ja kāda cirsma nav nolasāma, tā tiek atgriezta ar brīdinājumu tikai tad, ja
    vismaz kaut kas ir nolasīts; ja PDF vispār nesatur atpazīstamu cirsmu — ValueError.
    """
    fails = fails or (os.path.basename(dati) if isinstance(dati, str) else "")
    avots = io.BytesIO(dati) if isinstance(dati, (bytes, bytearray)) else dati
    with pdfplumber.open(avots) as pdf:
        lapas = [(p.extract_text() or "") for p in pdf.pages]

    if not any(t.strip() for t in lapas):
        raise ValueError("PDF nesatur tekstu (iespējams, skenēts attēls) — nav ko nolasīt.")

    dalas = _sadalit_cirsmas(lapas)
    vairakas = len(dalas) > 1
    rezultats, kludas = [], []
    for lapa, teksts in dalas:
        try:
            rezultats.append(parse_novertejums_teksts(teksts, fails, lapa if vairakas else None))
        except ValueError as e:
            kludas.append(f"{lapa}. lpp.: {e}" if vairakas else str(e))
    if not rezultats:
        raise ValueError("; ".join(kludas) or "Nav atrasta neviena cirsma.")
    if kludas:
        rezultats[0].bridinajumi.append("Dažas lapas netika nolasītas — " + "; ".join(kludas))
    return rezultats


# ---------------------------------------------------------------------------
# Skenēti dokumenti (OCR)
# ---------------------------------------------------------------------------

def _bez_garumzimem(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", t) if not unicodedata.combining(c))


def _atslega(t: str) -> str:
    return re.sub(r"[^a-z/]", "", _bez_garumzimem(t).lower())


# Vārdi, kuriem OCR (angļu valodas modelis) zaudē garumzīmes — atjauno pirms parsēšanas.
# Tikai burti; pieturzīmes (punkts, komats, kols) paliek tādas, kā nolasītas.
_VARDI = [
    "NOVĒRTĒJUMS", "Pārdod", "Mežsaimniecība", "Iecirknis", "Virsmežniecība", "Mežniecība", "Bijusī",
    "mežniecība", "Kvartāls", "Nogabali", "Platība", "Pievešanas", "Attālums", "Izstrādes", "Līg.veids",
    "krāja", "Kopā", "Resnā", "Vidējā", "Tievā", "Vidējais", "Saglabājamie", "Šķērslaukums", "Ekoloģ",
    "Sēkl", "Necērt", "Saimniecība", "Īpašnieks", "Uzmērīja", "Nogabals", "A.Nogabals", "Meža",
    "izmantošanas", "Vērtība", "vērtība", "Uzmērīšanas", "pēc", "caurmēra", "Kopšanas", "Izlases", "Īp.kval",
]
_VARDU_KARTE = {_atslega(v): v for v in _VARDI}
# Sugu nosaukumi tabulās (abi formāti) — OCR kļūdas labo pēc līdzības
_SUGAS_OCR = ["Kopā", "Priede", "Egle", "Bērzs", "Apse", "MAlksnis", "BAlksnis", "Melnalksnis", "Baltalksnis",
              "Ozols/Os", "Ozols", "Osis", "Liepa", "Kļava", "Goba", "Vīksna", "Blīgzna", "Citi"]
_SUGU_KARTE = {_atslega(x): x for x in _SUGAS_OCR}


def _atjaunot_vardu(v: str) -> str:
    """'Platiba,' -> 'Platība,'; 'Kvartals' -> 'Kvartāls' (pieturzīmes — kā OCR nolasījis)."""
    pamats = v.rstrip(".,:;")
    k = _atslega(pamats)
    if len(k) >= 3 and k in _VARDU_KARTE:
        return _VARDU_KARTE[k] + v[len(pamats):]
    return v


def _suga_ocr(vards: str) -> str | None:
    k = _atslega(vards)
    if not k:
        return None
    if k in _SUGU_KARTE:
        return _SUGU_KARTE[k]
    lidz = difflib.get_close_matches(k, list(_SUGU_KARTE), n=1, cutoff=0.7)
    return _SUGU_KARTE[lidz[0]] if lidz else None


_SAGLABAJAMO_RE = re.compile(r"(?<![\d.,])\d{1,4}\s*/\s*\d{1,4}(?![\d.,])")


def _ocr_vertiba(t: str):
    """Viens OCR žetons -> ("int", str) | ("dec", float) | ("slikts", None) | None (nav skaitlis).

    Tabulās visi apjomi ir ar 2 decimālēm — citāds pieraksts (1.668, 4.2) ir OCR kļūda."""
    t = t.strip(".,:;/\\").translate(str.maketrans("OoIlS", "00115"))
    if not any(c.isdigit() for c in t):
        return None
    if sum(c.isdigit() for c in t) < max(1, len(t) - 1):
        return ("slikts", None)
    if re.fullmatch(r"\d+", t):
        return ("int", t)
    if re.fullmatch(r"\d+[.,]\d{2}", t):
        return ("dec", float(t.replace(",", ".")))
    return ("slikts", None)


def _ocr_tabulas_rinda(rinda: str, kolonnas: list[str]) -> tuple[str, dict, list[int]] | None:
    """OCR tabulas rinda -> (suga, {skaits, kolonnas…}, saglabājamie) vai None.

    Šūnu pozīcijas saglabājas: nesalasāma šūna ir None (to aprēķina pēc kontrolsummām)."""
    t = re.sub(r"[|\[\]{}()“”‘’'\"`_—–#»«<>!]", " ", rinda)
    tok = t.split()
    i = next((j for j, x in enumerate(tok) if any(c.isdigit() for c in x)), None)
    if not i:
        return None
    suga = _suga_ocr("".join(tok[:i]))
    if suga is None:
        return None
    vertibas = [v for v in (_ocr_vertiba(x) for x in tok[i:]) if v is not None]
    vajag = 1 + len(kolonnas)
    # Koku skaits ar tūkstošu atstarpi ("1 453 …")
    if (len(vertibas) > vajag and vertibas[0][0] == "int" and vertibas[1][0] == "int"
            and len(vertibas[0][1]) <= 3 and len(vertibas[1][1]) == 3):
        vertibas = [("int", vertibas[0][1] + vertibas[1][1])] + vertibas[2:]
    if len(vertibas) < vajag:
        return None
    skaits = int(vertibas[0][1]) if vertibas[0][0] == "int" else None
    dec = []
    for veids, v in vertibas[1:vajag]:
        dec.append(v if veids == "dec" else (int(v) / 100 if veids == "int" else None))
    aste = [int(v) for veids, v in vertibas[vajag:] if veids == "int"]
    return suga, {"skaits": skaits, **dict(zip(kolonnas, dec))}, aste


def _ocr_formats(teksts: str) -> str:
    t = _bez_garumzimem(teksts).lower()
    if "saimnieciba:" in t or "mezverte" in t:
        return FORMATS_MEZVERTE
    if "pardod" in t and "cirsmas nr" in t or "lielumu tabula" in t:
        return FORMATS_PARDODAMA
    # Pēc rindu garuma: pārdodamā — skaits + 9 decimāli, Mežvērte — skaits + 11
    garumi = []
    for r in teksts.splitlines():
        n = sum(1 for x in r.split() if _ocr_vertiba(x) is not None)
        if n >= 8 and not _SAGLABAJAMO_RE.search(r):
            garumi.append(n)
    return FORMATS_MEZVERTE if garumi and sorted(garumi)[len(garumi) // 2] >= 12 else FORMATS_PARDODAMA


def _ocr_sadalit(teksts: str, formats: str) -> tuple[str, list[tuple[str, dict, list[int]]], dict | None]:
    """OCR teksts -> (galvenes teksts ar atjaunotām garumzīmēm, tabulas rindas, saglabājamo Kopā)."""
    kolonnas = _KOL_MEZVERTE if formats == FORMATS_MEZVERTE else _KOL_PARDODAMA
    galvene, rindas, saglabajamie = [], [], None
    for rinda in teksts.splitlines():
        rinda = rinda.strip()
        if not rinda:
            continue
        if len(_SAGLABAJAMO_RE.findall(rinda)) >= 2:          # "Kopā 7/0 7/0 0/0 0/0 19.30 …"
            t = re.sub(r"[|\[\]{}()_—–#]", " ", rinda).split()
            if t and _suga_ocr(t[0]) == "Kopā" and saglabajamie is None:
                m = _SAGLABAJAMO_RE.search(rinda)
                dec = [v for v in (_ocr_vertiba(x) for x in t) if v and v[0] == "dec"]
                saglabajamie = {"skaits": int(m.group(0).split("/")[0]), "kraja": dec[0][1] if dec else None}
            continue
        r = _ocr_tabulas_rinda(rinda, kolonnas)
        if r:
            rindas.append(r)
        else:
            galvene.append(" ".join(_atjaunot_vardu(v) for v in rinda.split()))
    return "\n".join(galvene), rindas, saglabajamie


# Brīvā teksta galvene (Word dokumenti, e-pasti): "Rēzeknes novads, Kaunatas pagasts",
# "„Ozolkalni”, Kadastra nr.78000010001", "Kailcirte, 1.kvartāls. 1;2;4;6 nog., 1,9 ha"
_CIRTES_VARDI = ["Kailcirte pēc caurmēra", "Kailcirte", "Kopšanas cirte", "Izlases cirte",
                 "Sanitārā cirte", "Apaugums"]


def _brivas_galvenes_dati(teksts: str, n: Novertejums) -> None:
    t = teksts.replace(" ", " ")
    if not n.kadastrs:
        m = re.search(r"[Kk]adastr\w*\.?\s*(?:nr\.?|apz\.?|Nr\.?|numurs)?\s*:?\s*(\d[\d\s]{9,15}\d)", t)
        if m and len(re.sub(r"\D", "", m.group(1))) == 11:
            n.kadastrs = re.sub(r"\D", "", m.group(1))
    if not n.novads:
        m = re.search(r"([A-ZĀČĒĢĪĶĻŅŠŪŽ][\wāčēģīķļņšūž]+)\s+novad", t)
        if m:
            n.novads = f"{m.group(1)} novads"
    if not n.pagasts:
        m = re.search(r"([A-ZĀČĒĢĪĶĻŅŠŪŽ][\wāčēģīķļņšūž]+)\s+pagast", t)
        if m:
            n.pagasts = f"{m.group(1)} pagasts"
    if not n.saimnieciba:
        m = re.search(r"[„\"“«]\s*([^\"”“»\n]{2,40}?)\s*[\"”“»]", t)
        if m:
            n.saimnieciba = m.group(1).strip()
    if not n.kvartals or n.kvartals == "0":
        m = re.search(r"\b([1-9]\d*)\s*\.?\s*kv(?:art[aā]ls|\.)", t, re.I)
        if m:
            n.kvartals = m.group(1)
    if not n.nogabali:
        m = re.search(r"((?:\d+\s*[;,]\s*)*\d+)\s*\.?\s*nog\b", t, re.I)
        if m:
            n.nogabali = [x.strip() for x in re.split(r"[;,]", m.group(1)) if x.strip()]
    if n.platiba is None:
        m = re.search(r"(\d+[.,]\d+)\s*ha\b", t)
        if m:
            n.platiba = skaitlis(m.group(1))
    if not n.cirtes_veids or n.cirtes_veids == "00":
        zemais = t.lower()
        n.cirtes_veids = next((c for c in _CIRTES_VARDI if c.lower() in zemais), n.cirtes_veids)


_LIETKOKSNE_DALAS = ["ip_kval", "resna", "videja", "tieva", "p_malka"]
_SUMMEJAMIE_LAUKI = ["kraja", "lietkoksne", "ip_kval", "resna", "videja", "tieva", "p_malka", "malka",
                     "atlikumi", "pardosanai"]
def _tol(termini) -> float:
    """Pieļaujamā noapaļošanas kļūda: katra šūna noapaļota līdz 0,01 (±0,005)."""
    return 0.0051 * len(termini) + 0.0005


def _rindas_vienadojumi(r: dict) -> list[tuple[str, list[tuple[str, int]]]]:
    """Rindas kontrolsummas: (nosaukums, [(lauks, zīme)]) — summa ar zīmēm = 0.
    Lauki, kuru rindā nav (piem., P.malka pārdodamo cirsmu formātā), netiek iekļauti."""
    dalas = [f for f in _LIETKOKSNE_DALAS if f in r]
    return [
        ("lietkoksne", [("lietkoksne", 1)] + [(f, -1) for f in dalas]),
        ("krāja", [("kraja", 1), ("lietkoksne", -1), ("malka", -1), ("atlikumi", -1)]),
        ("pārdodamais", [("pardosanai", 1), ("lietkoksne", -1), ("malka", -1)]),
    ]


def _atlikums(r: dict, termini) -> float | None:
    if any(r.get(f) is None for f, _ in termini):
        return None
    return sum(z * r[f] for f, z in termini)


def _sakrit(r: dict) -> bool:
    """Visas šūnas nolasītas un visas kontrolsummas sakrīt."""
    for _, t in _rindas_vienadojumi(r):
        a = _atlikums(r, t)
        if a is None or abs(a) > _tol(t):
            return False
    return True


def _aizpildit_tuksas(r: dict) -> list[tuple[str, None, float]]:
    """Nenolasītas šūnas (None), ko var aprēķināt no vienādojuma ar tieši vienu nezināmo."""
    rez, mainits = [], True
    while mainits:
        mainits = False
        for _, t in _rindas_vienadojumi(r):
            tuksas = [(f, z) for f, z in t if r.get(f) is None]
            if len(tuksas) != 1:
                continue
            f, z = tuksas[0]
            v = round(-sum(zz * r[ff] for ff, zz in t if ff != f) / z, 2)
            if v >= -0.005:
                r[f] = max(v, 0.0)
                rez.append((f, None, r[f]))
                mainits = True
    return rez


def _labot_rindu(r: dict) -> tuple[list[tuple[str, float | None, float]], bool]:
    """Aizpilda nenolasītās šūnas; ja kontrolsummas joprojām nesakrīt un tās var izlabot, mainot
    TIEŠI vienu šūnu — izlabo. Atgriež ([(lauks, vecā, jaunā)], vai rinda tagad sakrīt)."""
    izm = _aizpildit_tuksas(r)
    if _sakrit(r):
        return izm, True
    vien = [t for _, t in _rindas_vienadojumi(r)]
    if any(_atlikums(r, t) is None for t in vien):
        return izm, False
    slikti = [t for t in vien if abs(_atlikums(r, t)) > _tol(t)]
    kandidati = {}
    for f in {f for t in slikti for f, _ in t}:
        termini = next(t for t in slikti if any(x == f for x, _ in t))
        z = dict(termini)[f]
        jauna = round(r[f] - _atlikums(r, termini) / z, 2)
        if jauna >= 0 and _sakrit(dict(r, **{f: jauna})):
            kandidati[f] = jauna
    if len(kandidati) == 1:
        f, jauna = next(iter(kandidati.items()))
        vec, r[f] = r[f], jauna
        return izm + [(f, vec, jauna)], True
    return izm, False


_LAUKU_NOS = {"kraja": "krāja", "lietkoksne": "lietkoksne", "ip_kval": "īp. kval.", "resna": "resnā",
              "videja": "vidējā", "tieva": "tievā", "p_malka": "p. malka", "malka": "malka",
              "atlikumi": "atlikumi", "pardosanai": "pārdodamais", "skaits": "koku skaits"}


def _apvienot_rindas(versijas: list[dict]) -> dict:
    """Viena un tā pati tabulas rinda no vairākiem OCR variantiem -> rinda, kas atbilst kontrolsummām.

    Ja kāda versija sakrīt pati — to; citādi šūnas, kurās varianti atšķiras, kombinē, līdz
    rinda sakrīt (mazāk izmaiņu pret pirmo versiju — labāk)."""
    import itertools  # noqa: PLC0415
    for v in versijas:
        if _sakrit(v):
            return dict(v)
    bazes = dict(versijas[0])
    for f in bazes:                          # nenolasītās šūnas — no cita varianta
        if bazes[f] is None:
            bazes[f] = next((v.get(f) for v in versijas[1:] if v.get(f) is not None), None)
    atskiras = [f for f in bazes if f != "suga"
                and len({v.get(f) for v in versijas if v.get(f) is not None}) > 1]
    if 0 < len(atskiras) <= 8:
        labakais = None
        for komb in itertools.product(range(len(versijas)), repeat=len(atskiras)):
            r = dict(bazes, **{f: versijas[i].get(f) for f, i in zip(atskiras, komb)})
            if _sakrit(r):
                izm = sum(1 for i in komb if i)
                if labakais is None or izm < labakais[0]:
                    labakais = (izm, r)
        if labakais:
            return labakais[1]
    return bazes


def parbaudit_kontrolsummas(n: Novertejums) -> None:
    """OCR rezultāta pārbaude un labošana (rindas un Kopā). Brīdinājumi -> n.bridinajumi."""
    for r in n.sugas:
        labots, sakrit = _labot_rindu(r)
        for f, vec, jauna in labots:
            n.ocr_labojumi += 1
            n.bridinajumi.append(f"✎ OCR: {r['suga']} {_LAUKU_NOS.get(f, f)} "
                                 + (f"{vec:.2f} → " if vec is not None else "nenolasīts → ")
                                 + f"{jauna:.2f} (pēc rindas kontrolsummas)")
    if n.kopa and n.sugas and not _labot_rindu(dict(n.kopa))[1] and all(_sakrit(r) for r in n.sugas):
        # Kopā rinda ar vairākām kļūdām, bet sugas pareizas -> Kopā no sugām
        n.kopa = {}
        n.bridinajumi.append("ℹ OCR: 'Kopā' rinda nolasīta ar kļūdām — aprēķināta no sugām")
    elif n.kopa:
        for f, vec, jauna in _labot_rindu(n.kopa)[0]:
            n.bridinajumi.append(f"✎ OCR: Kopā {_LAUKU_NOS.get(f, f)} "
                                 + (f"{vec:.2f} → " if vec is not None else "nenolasīts → ")
                                 + f"{jauna:.2f} (pēc rindas kontrolsummas)")
    if n.sugas and n.kopa:
        _labot_pec_kolonnam(n)
    for r in n.sugas:
        if not _sakrit(r):
            n.bridinajumi.append(f"⚠ OCR: {r['suga']} — rindas summas nesakrīt, pārbaudi skaitļus")
    if n.sugas and not n.kopa:
        n.kopa = {f: round(sum(s.get(f) or 0 for s in n.sugas), 2) for f in _SUMMEJAMIE_LAUKI
                  if any(s.get(f) is not None for s in n.sugas)}
        n.kopa["skaits"] = sum(s.get("skaits") or 0 for s in n.sugas)
        if not any("Kopā' rinda" in b for b in n.bridinajumi):
            n.bridinajumi.append("ℹ OCR: 'Kopā' rinda nav nolasīta — aprēķināta no sugām")
    elif n.sugas:
        for f in _SUMMEJAMIE_LAUKI + ["skaits"]:
            if n.kopa.get(f) is None or not any(s.get(f) is not None for s in n.sugas):
                continue
            summa = sum(s.get(f) or 0 for s in n.sugas)
            if abs(summa - n.kopa[f]) > (0.6 if f == "skaits" else 0.0051 * (len(n.sugas) + 1) + 0.0005):
                n.bridinajumi.append(f"⚠ OCR: sugu {_LAUKU_NOS.get(f, f)} summa {summa:.2f} ≠ Kopā "
                                     f"{n.kopa[f]:.2f} — iespējams, nav nolasīta kāda suga vai skaitlis")
                break
    if n.kopa:
        n.koku_skaits = n.kopa.get("skaits")
        n.cirsmas_kraja = n.kopa.get("kraja")


def _vid_koks_sakrit(r: dict) -> bool:
    if not r.get("skaits") or r.get("kraja") is None or r.get("vid_koks") is None:
        return True
    return abs(r["kraja"] / r["skaits"] - r["vid_koks"]) <= 0.0051 + 0.01 * r["vid_koks"]


def _labot_pec_kolonnam(n: Novertejums) -> None:
    """Viena kļūdaina šūna kolonnā: Kopā − sugu summa = kļūda; izlabo, ja ir tieši viena suga,
    kurai pēc labojuma sakrīt rindas kontrolsummas (koku skaitam — vidējais koks = krāja / skaits)."""
    for f in _SUMMEJAMIE_LAUKI + ["skaits"]:
        if n.kopa.get(f) is None or any(s.get(f) is None for s in n.sugas):
            continue
        d = round(n.kopa[f] - sum(s[f] for s in n.sugas), 2)
        if abs(d) <= (0.6 if f == "skaits" else 0.0051 * (len(n.sugas) + 1) + 0.0005):
            continue
        kandidati = []
        for r in n.sugas:
            jauna = round(r[f] + d) if f == "skaits" else round(r[f] + d, 2)
            if jauna < 0:
                continue
            test = dict(r, **{f: jauna})
            if f == "skaits":
                if not _vid_koks_sakrit(r) and _vid_koks_sakrit(test):
                    kandidati.append((r, jauna))
            elif not _sakrit(r) and _sakrit(test):
                kandidati.append((r, jauna))
        if len(kandidati) == 1:
            r, jauna = kandidati[0]
            n.bridinajumi.append(f"✎ OCR: {r['suga']} {_LAUKU_NOS.get(f, f)} "
                                 f"{r[f]:g} → {jauna:g} (pēc kolonnas Kopā)")
            r[f] = jauna
            n.ocr_labojumi += 1


def _kvalitate(n: Novertejums) -> tuple:
    """Pamata varianta izvēlei: vairāk sugu, vairāk sakrītošu rindu, ir Kopā."""
    return (len(n.sugas), sum(1 for r in n.sugas if _sakrit(r)), bool(n.kopa) and _sakrit(n.kopa))


def parse_novertejums_ocr(teksti: list[str], fails: str = "", lapa: int | None = None,
                          papild_teksts: str = "") -> Novertejums:
    """OCR teksta varianti (viena lapa / attēls) -> apvienots nolasījums.

    Galvene — no labākā varianta; katra tabulas rinda — versija, kas atbilst kontrolsummām
    (ja varianti atšķiras), tad atlikušās kļūdas labo / atzīmē parbaudit_kontrolsummas."""
    varianti = []
    for t in teksti:
        formats = _ocr_formats(papild_teksts + "\n" + t)
        teksts, rindas, saglab = _ocr_sadalit(t, formats)
        n = Novertejums(fails=fails, lapa=lapa, ocr=True)
        try:
            (_parse_mezverte if formats == FORMATS_MEZVERTE else _parse_pardodama)(teksts, n)
        except Exception:  # noqa: BLE001 — nākamais variants
            continue
        n.sugas, n.kopa = [], {}
        for suga, vert, aste in rindas:
            if suga == "Kopā":
                if not n.kopa:
                    n.kopa = vert
                    if formats == FORMATS_MEZVERTE and aste:
                        n.saglabajamie = aste[0]
            elif not any(x["suga"] == _suga(suga) for x in n.sugas):
                n.sugas.append({"suga": _suga(suga), **vert,
                                **({"saglabajamie": aste[0] if aste else 0} if formats == FORMATS_MEZVERTE else {})})
        if saglab:
            n.saglabajamie, n.saglabajamie_kraja = saglab["skaits"], saglab["kraja"]
        if n.saglabajamie is None:
            n.saglabajamie = 0
        for nog in list(n.nogabali):                   # OCR atkritumi nogabalu rindā
            if not re.fullmatch(r"\d{1,3}[a-z]?(/\d+)?", nog):
                n.nogabali.remove(nog)
        if n.cirtes_veids in ("00", "0"):
            n.cirtes_veids = ""
        if not re.fullmatch(r"0*[1-9]\d{0,3}", n.kvartals or ""):    # "0", "~" u.c. OCR atkritumi
            n.kvartals = ""
        _brivas_galvenes_dati(papild_teksts + "\n" + teksts, n)
        varianti.append(n)
    varianti = [v for v in varianti if v.sugas or v.kopa]
    if not varianti:
        raise ValueError("Skenētajā dokumentā neizdevās atpazīt cirsmas novērtējuma tabulu — "
                         "pārbaudi, vai attēls ir ass un tabula redzama visa.")
    varianti.sort(key=_kvalitate, reverse=True)
    for v in varianti:
        if not v.platiba:                      # 0 ha nav iespējams — nav nolasīts (piem., rokraksts)
            v.platiba = None
    n = varianti[0]
    # Galvenes lauki, ko pamata variants nenolasīja — no citiem variantiem
    for lauks in ("platiba", "nogabali", "kvartals", "cirtes_veids", "kadastrs", "cirsmas_nr", "datums",
                  "saimnieciba", "novads", "pagasts", "mezsaimnieciba", "iecirknis"):
        if not getattr(n, lauks):
            vert = next((getattr(v, lauks) for v in varianti[1:] if getattr(v, lauks)), None)
            if vert:
                setattr(n, lauks, vert)
    platibas = {v.platiba for v in varianti if v.platiba}
    if len(platibas) > 1:
        n.bridinajumi.append("⚠ OCR: platība nolasīta dažādi (" + " / ".join(f"{x:g}" for x in sorted(platibas))
                             + " ha) — pārbaudi")
    n.sugas = [_apvienot_rindas([r] + [x for v in varianti[1:] for x in v.sugas if x["suga"] == r["suga"]])
               for r in n.sugas]
    kopas = [v.kopa for v in varianti if v.kopa]
    if kopas:
        n.kopa = _apvienot_rindas(kopas)
    parbaudit_kontrolsummas(n)
    if not n.nogabali:
        n.bridinajumi.append("Nav nolasīts nogabala numurs.")
    if n.platiba is None:
        n.bridinajumi.append("Nav nolasīta platība.")
    n.bridinajumi.insert(0, "ℹ Nolasīts no skenēta attēla (OCR) — pārbaudi platību, nogabalus un "
                            "cirtes veidu (rokrakstu nevar nolasīt)")
    return n


def parse_novertejums_failu(dati: bytes, fails: str) -> list[Novertejums]:
    """Jebkurš atbalstītais fails -> cirsmas: teksta PDF, skenēts PDF, attēls vai Word (.docx)."""
    from . import ocr  # noqa: PLC0415
    ext = os.path.splitext(fails.lower())[1]
    if ext == ".pdf":
        with pdfplumber.open(io.BytesIO(dati)) as pdf:
            # Skenēta lapa = attēls pāri lielākajai lapas daļai. Skenera iebūvētais OCR teksts
            # mēdz būt kļūdains (piem., 130.74 -> 190.74), tāpēc tādas lapas lasa paši.
            skenetas = [i for i, p in enumerate(pdf.pages, start=1)
                        if sum(im["width"] * im["height"] for im in p.images) > 0.5 * p.width * p.height]
            ir_teksts = any("CIRSMAS NOVĒRTĒJUMS" in (p.extract_text() or "").upper() for p in pdf.pages)
        if ir_teksts and not skenetas:
            return parse_novertejums_pdf(dati, fails)
        atteli = ocr.pdf_lapu_atteli(dati, skenetas or None)
        rez, kludas = [], []
        for lapa, img in atteli.items():
            try:
                n = parse_novertejums_ocr(ocr.atpazit(img), fails, lapa if len(atteli) > 1 else None)
                n.attels = ocr.siktels(img)
                rez.append(n)
            except ValueError as e:
                kludas.append(f"{lapa}. lpp.: {e}" if len(atteli) > 1 else str(e))
        if not rez:
            raise ValueError("; ".join(kludas) or "PDF nav nevienas lapas")
        if kludas:
            rez[0].bridinajumi.append("Dažas lapas netika nolasītas — " + "; ".join(kludas))
        return rez
    if ext == ".docx":
        teksts, atteli = ocr.docx_saturs(dati)
        if "CIRSMAS NOV" in teksts.upper() and re.search(r"^\s*Kop[aā]:?\s+\d", teksts, re.M):
            try:                                        # Word ar īstu tabulu (nevis attēlu)
                return [parse_novertejums_ocr([teksts], fails)]
            except ValueError:
                pass
        if not atteli:
            raise ValueError("Word dokumentā nav ne cirsmas novērtējuma tabulas, ne attēla ar to.")
        rez = []
        for i, img in enumerate(atteli):
            try:
                n = parse_novertejums_ocr(ocr.atpazit(img), fails, None, papild_teksts=teksts)
            except ValueError:
                continue
            n.attels = ocr.siktels(img)
            if len(atteli) > 1:
                n.lapa = i + 1
            rez.append(n)
        if not rez:
            raise ValueError("Word dokumenta attēlos neizdevās atpazīt cirsmas novērtējuma tabulu.")
        return rez
    if ext in ocr.ATTELU_PAPLASINAJUMI:
        img = ocr.attels_no_baitiem(dati)
        n = parse_novertejums_ocr(ocr.atpazit(img), fails)
        n.attels = ocr.siktels(img)
        return [n]
    raise ValueError(f"Neatbalstīts faila tips: {ext or fails}")


# ---------------------------------------------------------------------------
# Rādītāji un summēšana
# ---------------------------------------------------------------------------

# label, mērvienība, decimāles, noklusējums; locked = vienmēr rādīts;
# atvasinats = dalījums; eur = pieejams tikai formātos ar cenām
RADITAJI: dict[str, dict] = {
    "nogabali":         dict(label="Nogabali", unit="gab.", dec=0, default=True, locked=True),
    "platiba":          dict(label="Platība", unit="ha", dec=2, default=True, locked=True),
    "cirsmas":          dict(label="Cirsmas", unit="gab.", dec=0, default=False),
    "vertiba_kopa":     dict(label="Vērtība kopā", unit="€", dec=2, default=False, eur=True),
    "cirsmas_vertiba":  dict(label="Cirsmas vērtība", unit="€", dec=2, default=False, eur=True),
    "biomasas_vertiba": dict(label="Biomasas vērtība", unit="€", dec=2, default=False, eur=True),
    "eur_ha":           dict(label="Vērtība uz ha", unit="€/ha", dec=0, default=False, atvasinats=True, eur=True),
    "eur_m3":           dict(label="Vērtība uz m³", unit="€/m³", dec=2, default=False, atvasinats=True, eur=True),
    "cirsmas_kraja":    dict(label="Cirsmas krāja", unit="m³", dec=2, default=False),
    "m3_ha":            dict(label="Krāja uz ha", unit="m³/ha", dec=1, default=False, atvasinats=True),
    "pardosanai":       dict(label="Paredzēts pārdošanai", unit="m³", dec=2, default=False),
    "lietkoksne":       dict(label="Lietkoksne", unit="m³", dec=2, default=False),
    "malka":            dict(label="Malka", unit="m³", dec=2, default=False),
    "atlikumi":         dict(label="Atlikumi", unit="m³", dec=2, default=False),
    "biomasas_apjoms":  dict(label="Biomasas apjoms", unit="ber. m³", dec=2, default=False),
    "koku_skaits":      dict(label="Koku skaits", unit="gab.", dec=0, default=False),
    "saglabajamie":     dict(label="Saglabājamie koki", unit="gab.", dec=0, default=False),
}


def _dal(a, b):
    return a / b if a is not None and b else None


def rindas_vertibas(n: Novertejums) -> dict:
    k = n.kopa or {}
    v = {
        "nogabali": len(n.nogabali) or 1,
        "cirsmas": 1,
        "platiba": n.platiba,
        "vertiba_kopa": n.vertiba_kopa,
        "cirsmas_vertiba": n.cirsmas_vertiba,
        "biomasas_vertiba": n.biomasas_vertiba,
        "cirsmas_kraja": n.cirsmas_kraja if n.cirsmas_kraja is not None else k.get("kraja"),
        "pardosanai": k.get("pardosanai"),
        "lietkoksne": k.get("lietkoksne"),
        "malka": k.get("malka"),  # P.malka (papīrmalka) ir lietkoksnē, ne malkā
        "atlikumi": k.get("atlikumi"),
        "biomasas_apjoms": n.biomasas_apjoms,
        "koku_skaits": n.koku_skaits if n.koku_skaits is not None else k.get("skaits"),
        "saglabajamie": n.saglabajamie,
    }
    v["eur_ha"] = _dal(v["vertiba_kopa"], v["platiba"])
    v["eur_m3"] = _dal(v["vertiba_kopa"], v["cirsmas_kraja"])
    v["m3_ha"] = _dal(v["cirsmas_kraja"], v["platiba"])
    return v


def kopsummas(rindas: list[dict]) -> dict:
    kop = {}
    for key, r in RADITAJI.items():
        if r.get("atvasinats"):
            continue
        vertibas = [x[key] for x in rindas if x.get(key) is not None]
        kop[key] = sum(vertibas) if vertibas else None
    # €/ha un €/m³ — tikai no cirsmām, kurām € vērtība ir (citādi platība "atšķaidītu" cenu)
    ar_eur = [x for x in rindas if x.get("vertiba_kopa") is not None]
    kop["eur_ha"] = _dal(sum(x["vertiba_kopa"] for x in ar_eur),
                         sum(x["platiba"] or 0 for x in ar_eur)) if ar_eur else None
    kop["eur_m3"] = _dal(sum(x["vertiba_kopa"] for x in ar_eur),
                         sum(x["cirsmas_kraja"] or 0 for x in ar_eur)) if ar_eur else None
    kop["m3_ha"] = _dal(kop.get("cirsmas_kraja"), kop.get("platiba"))
    return kop


def sugu_kopsavilkums(novertejumi: list[Novertejums]) -> tuple[list[dict], int]:
    """Apjomi pa sugām visiem novērtējumiem kopā, sakārtoti pēc krājas (lielākā vispirms).

    Katrai sugai — SUGU_SUMMEJAMAS summas (None, ja nevienā novērtējumā nav šī lauka) un "dala" —
    sugas krājas daļa no kopējās krājas, %. Otrā vērtība — cik novērtējumiem sugu tabula nav
    nolasīta (to apjoms pa sugām nav ieskaitīts).
    """
    kop: dict[str, dict] = {}
    bez_sugam = 0
    for n in novertejumi:
        if not n.sugas:
            bez_sugam += 1
            continue
        for s in n.sugas:
            r = kop.setdefault(s["suga"], {"suga": s["suga"], **dict.fromkeys(SUGU_SUMMEJAMAS)})
            for k in SUGU_SUMMEJAMAS:
                if s.get(k) is not None:
                    r[k] = (r[k] or 0) + s[k]
    rindas = sorted(kop.values(), key=lambda r: -(r["kraja"] or 0))
    kraja_kopa = sum(r["kraja"] or 0 for r in rindas)
    for r in rindas:
        for k in SUGU_SUMMEJAMAS:
            if r[k] is not None:
                r[k] = int(r[k]) if k == "skaits" else round(r[k], 2)
        r["dala"] = round(r["kraja"] / kraja_kopa * 100, 1) if r["kraja"] is not None and kraja_kopa else None
    return rindas, bez_sugam


def dublikati(novertejumi: list[Novertejums]) -> list[str]:
    """Nogabali, kas parādās vairāk nekā vienā cirsmā (tā paša īpašuma un kvartāla)."""
    redzeti: dict[tuple, str] = {}
    dup = []
    for n in novertejumi:
        for nog in n.nogabali:
            atsl = (n.ipasums, n.kvartals, nog.lstrip("0") or "0")
            if atsl in redzeti:
                dup.append(f"{n.kvartals}. kv. {nog}. nog. ({n.avots} = {redzeti[atsl]})")
            else:
                redzeti[atsl] = n.avots
    return dup


def _nat(s: str):
    s = (s or "").split("/")[0]
    return (int(s), "") if s.isdigit() else (10**9, s)


def kartot(novertejumi: list[Novertejums]) -> list[Novertejums]:
    return sorted(novertejumi, key=lambda n: (n.ipasums, _nat(n.kvartals),
                                              _nat(n.nogabali[0] if n.nogabali else "")))


# ---------------------------------------------------------------------------
# Vērtība pēc sortimentiem (precīzi uzmērīti kubi × cenrāža cenas − izdevumi)
# ---------------------------------------------------------------------------

_SUGA_KOLONNA = {
    "Priede": "P", "Egle": "E", "Bērzs": "B", "Apse": "A", "Baltalksnis": "Ba",
    "Melnalksnis": "Ma", "Ozols": "Oz/Os", "Osis": "Oz/Os", "Ozols/Osis": "Oz/Os",
}
_NOV_LAUKI = ["ip_kval", "resna", "videja", "tieva", "p_malka", "malka"]


def suga_uz_kolonnu(suga: str) -> str:
    from .sortiment import CITI
    return _SUGA_KOLONNA.get(suga, CITI)


@dataclass
class NovertejumaVertiba:
    rindas: list[dict]               # suga, kolonna, sortiments, m3, cena, eur
    m3: float
    ienemumi: float
    izdevumi: dict[str, float]
    izdevumi_kopa: float
    pelna: float
    max_summa: float
    eur_m3: float | None
    eur_ha: float | None
    mezverte: float | None           # cirsmas vērtība no PDF (Mežvērte), salīdzinājumam
    bridinajumi: list[str] = field(default_factory=list)


def vertet(n: Novertejums, cenradis) -> NovertejumaVertiba:
    """Cirsmas vērtība: katras sugas Resnā/Vidējā/Tievā/P.malka/Malka m³ -> sortimenti
    (cenrāža kartējums) × kailcirtes cenas; izdevumi € /m³ × pārdodamais apjoms.

    Pārdodamo cirsmu formātā P.malka nav atdalīta — Tievā tiek sadalīta starp tievās un
    p.malkas sortimentiem pēc kailcirtes matricas īpatsvariem.
    """
    from .cenradis import GALVENA
    matrica = cenradis.matrica(GALVENA)
    bridin: list[str] = []
    agg: dict[tuple[str, str, str], float] = {}

    def pievienot(suga: str, kol: str, sort: str, m3: float) -> None:
        if m3:
            agg[(suga, kol, sort)] = agg.get((suga, kol, sort), 0.0) + m3

    for s in n.sugas:
        kol = suga_uz_kolonnu(s.get("suga", ""))
        kart = cenradis.kartejums.get(kol) or cenradis.kartejums.get("Citi", {})
        p_malka_atseviski = s.get("p_malka") is not None
        for lauks in _NOV_LAUKI:
            m3 = s.get(lauks) or 0.0
            if not m3:
                continue
            sort = kart.get(lauks, "Malka")
            if lauks == "tieva" and not p_malka_atseviski:
                s_t, s_p = sort, kart.get("p_malka", sort)
                if s_t != s_p:
                    ip_t = matrica.get(kol, {}).get(s_t, (0, 0))[1]
                    ip_p = matrica.get(kol, {}).get(s_p, (0, 0))[1]
                    dala_p = ip_p / (ip_t + ip_p) if (ip_t + ip_p) > 0 else 0.0
                    pievienot(s["suga"], kol, s_t, m3 * (1 - dala_p))
                    pievienot(s["suga"], kol, s_p, m3 * dala_p)
                    continue
            pievienot(s["suga"], kol, sort, m3)

    rindas = []
    for (suga, kol, sort), m3 in agg.items():
        cena = cenradis.cena(kol, sort)
        if cena is None:
            bridin.append(f"{suga}: sortimentam '{sort}' nav cenas (kolonna {kol}) — vērtība 0")
            cena = 0.0
        rindas.append({"Suga": suga, "Sortiments": sort, "Apjoms m³": round(m3, 2),
                       "Cena EUR/m³": cena, "Summa EUR": round(m3 * cena, 2)})

    m3 = sum(r["Apjoms m³"] for r in rindas)
    ienemumi = sum(r["Summa EUR"] for r in rindas)
    izdevumi = {p: round(likme * m3, 2) for p, likme in cenradis.izdevumi.items()}
    izd_kopa = sum(izdevumi.values())
    segums = ienemumi - izd_kopa
    pelna = segums * cenradis.pelnas_rezerve
    max_summa = segums - pelna
    if not n.sugas:
        bridin.append("Sugu tabula netika nolasīta — vērtību nevar aprēķināt")
    return NovertejumaVertiba(
        rindas=rindas, m3=round(m3, 2), ienemumi=round(ienemumi, 2), izdevumi=izdevumi,
        izdevumi_kopa=round(izd_kopa, 2), pelna=round(pelna, 2), max_summa=round(max_summa, 2),
        eur_m3=round(max_summa / m3, 2) if m3 else None,
        eur_ha=round(max_summa / n.platiba, 2) if n.platiba else None,
        mezverte=n.cirsmas_vertiba, bridinajumi=bridin,
    )
