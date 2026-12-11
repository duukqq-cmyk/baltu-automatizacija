"""Teksta palīgi līgumiem: summas vārdiem, datumi, vienskaitlis/daudzskaitlis, {lauku} aizpilde.

Tīra loģika (bez Streamlit) — testējama atsevišķi.
"""
from __future__ import annotations

import re
from datetime import date
from fractions import Fraction
from decimal import ROUND_HALF_UP, Decimal

TUKSS = "________"  # neaizpildīta lauka vieta dokumentā

# --- skaitļi vārdiem ----------------------------------------------------------
_VIENI = ["", "viens", "divi", "trīs", "četri", "pieci", "seši", "septiņi", "astoņi", "deviņi"]
_PADSMIT = ["desmit", "vienpadsmit", "divpadsmit", "trīspadsmit", "četrpadsmit", "piecpadsmit",
            "sešpadsmit", "septiņpadsmit", "astoņpadsmit", "deviņpadsmit"]
_DESMITI = ["", "", "divdesmit", "trīsdesmit", "četrdesmit", "piecdesmit", "sešdesmit",
            "septiņdesmit", "astoņdesmit", "deviņdesmit"]
_GRUPAS = [("", ""), ("tūkstotis", "tūkstoši"), ("miljons", "miljoni"), ("miljards", "miljardi")]


def _vsk(n: int) -> bool:
    """Vai skaitlim lieto vienskaitli (1, 21, 101 …, bet ne 11, 111)."""
    return n % 10 == 1 and n % 100 != 11


def _lidz_1000(n: int) -> str:
    dalas = []
    s, n = divmod(n, 100)
    if s == 1:
        dalas.append("simts")
    elif s > 1:
        dalas.append(f"{_VIENI[s]} simti")
    if 10 <= n < 20:
        dalas.append(_PADSMIT[n - 10])
    else:
        d, v = divmod(n, 10)
        if d:
            dalas.append(_DESMITI[d])
        if v:
            dalas.append(_VIENI[v])
    return " ".join(dalas)


def skaitlis_vardiem(n: int) -> str:
    """123 -> "simts divdesmit trīs"; 2001 -> "divi tūkstoši viens"."""
    n = int(n)
    if n == 0:
        return "nulle"
    if n < 0:
        return "mīnus " + skaitlis_vardiem(-n)
    dalas = []
    grupa = 0
    while n:
        n, g = divmod(n, 1000)
        if g:
            vards = _lidz_1000(g)
            if grupa:
                vsk, dsk = _GRUPAS[grupa]
                vards = f"{vards} {vsk if _vsk(g) else dsk}"
            dalas.insert(0, vards)
        grupa += 1
    return " ".join(dalas)


def _centi(summa) -> tuple[int, int]:
    d = Decimal(str(summa or 0)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    eiro = int(d)
    return eiro, int((d - eiro) * 100)


def eiro_vardiem(summa, centi_vienmer: bool = False) -> str:
    """1250.5 -> "viens tūkstotis divi simti piecdesmit euro un 50 centi"."""
    eiro, c = _centi(summa)
    t = f"{skaitlis_vardiem(eiro)} euro"
    if c or centi_vienmer:
        t += f" un {c:02d} {'cents' if _vsk(c) else 'centi'}"
    return t


def eiro(summa) -> str:
    """Summa dokumentam: 12345.6 -> "12 345,60"."""
    eiro_, c = _centi(summa)
    return f"{eiro_:,}".replace(",", " ") + f",{c:02d}"


def noapalot(summa) -> float:
    return float(Decimal(str(summa or 0)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


# --- datumi -------------------------------------------------------------------
MENESI = ["janvāris", "februāris", "marts", "aprīlis", "maijs", "jūnijs", "jūlijs", "augusts",
          "septembris", "oktobris", "novembris", "decembris"]


MENESI_LOK = ["janvārī", "februārī", "martā", "aprīlī", "maijā", "jūnijā", "jūlijā", "augustā", "septembrī",
              "oktobrī", "novembrī", "decembrī"]


def datums_garais(d: date | None, lokativs: bool = False) -> str:
    """2026-11-26 -> "2026.gada 26.novembris" (lokatīvā: "2026.gada 26.novembrī")."""
    if not d:
        return f"{date.today().year}.gada ___.____________"
    return f"{d.year}.gada {d.day}.{(MENESI_LOK if lokativs else MENESI)[d.month - 1]}"


def datums_iss(d: date | None) -> str:
    """2026-11-26 -> "26.11.2026" (punktu aiz tā liek sagatavē)."""
    return d.strftime("%d.%m.%Y") if d else "___.____.____"


# --- eksemplāru skaits (lokatīvs: "divos eksemplāros") -------------------------
_LOKATIVS = {2: "divos", 3: "trijos", 4: "četros", 5: "piecos", 6: "sešos", 7: "septiņos",
             8: "astoņos", 9: "deviņos", 10: "desmit"}


def eksemplaros(n: int) -> str:
    return f"{_LOKATIVS.get(n, str(n))} identiskos eksemplāros"


# --- Pārdevējs / Pārdevēji ----------------------------------------------------
# sagatavē raksta vienskaitļa formu; ja pārdevēji ir vairāki, to nomaina uz daudzskaitli.
_FORMAS = {  # vsk -> dsk
    "Pārdevējs": "Pārdevēji",      # nominatīvs
    "Pārdevēja": "Pārdevēju",      # ģenitīvs
    "Pārdevējam": "Pārdevējiem",   # datīvs
    "Pārdevēju": "Pārdevējus",     # akuzatīvs
}
_PREP = re.compile(r"^(\w+) (Pārdevēja|Pārdevēju|Pārdevējam)$", re.IGNORECASE)


def _ar_burtu(paraugs: str, vards: str) -> str:
    return vards[0].lower() + vards[1:] if paraugs[:1].islower() else vards


# Cirsma / Nekustamais īpašums — daudzskaitlī, ja līgumā ir vairāki īpašumi
_FORMAS_IP = {
    "Cirsma": "Cirsmas", "Cirsmas": "Cirsmu", "Cirsmai": "Cirsmām", "Cirsmu": "Cirsmas", "Cirsmā": "Cirsmās",
    "Nekustamais īpašums": "Nekustamie īpašumi", "Nekustamā īpašuma": "Nekustamo īpašumu",
    "Nekustamajam īpašumam": "Nekustamajiem īpašumiem", "Nekustamo īpašumu": "Nekustamos īpašumus",
    "Nekustamajā īpašumā": "Nekustamajos īpašumos",
}
_PREP_IP = re.compile(r"^(\w+) (Cirsm\w*|Nekustam\w* īpašum\w*)$", re.IGNORECASE)


def gramatika(atsl: str, daudzskaitlis: bool, ipasumu_dsk: bool = False) -> str | None:
    """{Pārdevējs}, {no Pārdevēja}, {atbildīgs|atbildīgi}, {Cirsma}, {ip:tāda|tādas} -> teksts vai None."""
    if atsl.startswith("ip:") and "|" in atsl:
        vsk, _, dsk = atsl[3:].partition("|")
        return dsk if ipasumu_dsk else vsk
    for vsk, dsk in _FORMAS_IP.items():
        if atsl.lower() == vsk.lower():
            return _ar_burtu(atsl, dsk if ipasumu_dsk else vsk)
    m = _PREP_IP.match(atsl)
    if m and m.group(2) in _FORMAS_IP:
        dsk_dat = "Cirsmām" if m.group(2).startswith("Cirsm") else "Nekustamajiem īpašumiem"
        return f"{m.group(1)} " + (dsk_dat if ipasumu_dsk else m.group(2))
    if "|" in atsl:
        vsk, _, dsk = atsl.partition("|")
        return dsk if daudzskaitlis else vsk
    for vsk, dsk in _FORMAS.items():
        if atsl.lower() == vsk.lower():
            return _ar_burtu(atsl, dsk if daudzskaitlis else vsk)
    m = _PREP.match(atsl)
    if m:  # prievārds + daudzskaitlis vienmēr datīvā: "no Pārdevējiem", "pret Pārdevējiem"
        return f"{m.group(1)} " + _ar_burtu(m.group(2), "Pārdevējiem" if daudzskaitlis else m.group(2))
    return None


LAUKS = re.compile(r"\{([^{}]+)\}")


def aizpildit(sagatave: str, lauki: dict, daudzskaitlis: bool = False,
              trukst: list | None = None, ipasumu_dsk: bool | None = None) -> str:
    """Aizstāj {lauks} ar vērtībām. Tukšs lauks -> "________"; nezināms lauks paliek {redzams}.

    ipasumu_dsk — vairāki īpašumi (Cirsmas, Nekustamie īpašumi); ja None, ņem no lauki["_ipasumu_dsk"].
    """
    if ipasumu_dsk is None:
        ipasumu_dsk = bool(lauki.get("_ipasumu_dsk"))

    def _aizst(m: re.Match) -> str:
        atsl = m.group(1).strip()
        g = gramatika(atsl, daudzskaitlis, ipasumu_dsk)
        if g is not None:
            return g
        if atsl in lauki:
            v = lauki[atsl]
            if v is None or str(v).strip() == "":
                if trukst is not None:
                    trukst.append(atsl)
                return TUKSS
            return str(v)
        if trukst is not None:
            trukst.append(atsl)
        return "{" + atsl + "}"
    return re.sub(r",\s*,", ",", LAUKS.sub(_aizst, sagatave or ""))


def treknraksts(teksts: str) -> list[tuple[str, bool]]:
    """"a **b** c" -> [("a ", False), ("b", True), (" c", False)]."""
    dalas = teksts.split("**")
    return [(d, i % 2 == 1) for i, d in enumerate(dalas) if d]


# --- pārbaudes (tikai brīdinājumi) ---------------------------------------------
def personas_kods_derigs(pk: str) -> bool:
    c = re.sub(r"\D", "", pk or "")
    if len(c) != 11:
        return False
    if c.startswith("32"):  # jaunā formāta kods (no 2017) — bez kontrolcipara pārbaudes
        return True
    svari = [1, 6, 3, 7, 9, 10, 5, 8, 4, 2]
    k = (1101 - sum(int(a) * b for a, b in zip(c, svari))) % 11
    return k == int(c[10])


def iban_derigs(iban: str) -> bool:
    s = re.sub(r"\s", "", iban or "").upper()
    if not re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{10,30}", s):
        return False
    if s.startswith("LV") and len(s) != 21:
        return False
    sk = "".join(str(int(ch, 36)) for ch in s[4:] + s[:4])
    return int(sk) % 97 == 1


# --- domājamās daļas ---------------------------------------------------------------
_SKAITLA_DAT = {1: "vienai", 2: "divām", 3: "trim", 4: "četrām", 5: "piecām", 6: "sešām", 7: "septiņām",
                8: "astoņām", 9: "deviņām"}
_DALAS_DAT = {2: ("pusei", "pusēm"), 3: ("trešdaļai", "trešdaļām"), 4: ("ceturtdaļai", "ceturtdaļām"),
              5: ("piektdaļai", "piektdaļām"), 6: ("sestdaļai", "sestdaļām"), 7: ("septītdaļai", "septītdaļām"),
              8: ("astotdaļai", "astotdaļām"), 9: ("devītdaļai", "devītdaļām"), 10: ("desmitdaļai", "desmitdaļām")}


def dala(teksts) -> Fraction | None:
    """"1/2", "0,5", "50%", "1" -> Fraction; nederīgs/tukšs -> None."""
    t = str(teksts or "").strip().replace(" ", "").replace(",", ".")
    if not t:
        return None
    try:
        if t.endswith("%"):
            return Fraction(t[:-1]) / 100
        return Fraction(t).limit_denominator(1000)
    except (ValueError, ZeroDivisionError):
        return None


def dala_str(fr) -> str:
    return "1" if fr == 1 else f"{fr.numerator}/{fr.denominator}"


def dala_vardiem(fr) -> str:
    """Fraction(1, 2) -> "1/2 (vienai pusei) domājamajai daļai"; 3/4 -> "3/4 (trim ceturtdaļām) domājamajām daļām"."""
    vsk = fr.numerator == 1
    vardi = ""
    if fr.denominator in _DALAS_DAT and fr.numerator in _SKAITLA_DAT:
        vardi = f" ({_SKAITLA_DAT[fr.numerator]} {_DALAS_DAT[fr.denominator][0 if vsk else 1]})"
    return f"{dala_str(fr)}{vardi} {'domājamajai daļai' if vsk else 'domājamajām daļām'}"


def platiba(x) -> str:
    """20.1 -> "20,1"; 3.0 -> "3"; tukšs -> ""."""
    if x is None or x == "":
        return ""
    t = f"{float(x):.4f}".rstrip("0").rstrip(".")
    return t.replace(".", ",")


def decimals_vardiem(x, komats: str = " komats ") -> str:
    """20.1 -> "divdesmit komats viens"; 3.25 -> "trīs komats divdesmit pieci"; 3 -> "trīs"."""
    t = platiba(x)
    if not t:
        return ""
    vesela, _, dala = t.partition(",")
    rez = skaitlis_vardiem(int(vesela))
    if dala:
        nulles = len(dala) - len(dala.lstrip("0"))
        rez += komats + " ".join(["nulle"] * nulles + ([skaitlis_vardiem(int(dala))] if dala.strip("0") else []))
    return rez

