"""Teksta palīgi līgumiem: summas vārdiem, datumi, vienskaitlis/daudzskaitlis, {lauku} aizpilde.

Tīra loģika (bez Streamlit) — testējama atsevišķi.
"""
from __future__ import annotations

import re
from datetime import date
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


def gramatika(atsl: str, daudzskaitlis: bool) -> str | None:
    """{Pārdevējs}, {no Pārdevēja}, {atbildīgs|atbildīgi} -> teksts vai None (nav gramatikas lauks)."""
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
              trukst: list | None = None) -> str:
    """Aizstāj {lauks} ar vērtībām. Tukšs lauks -> "________"; nezināms lauks paliek {redzams}."""
    def _aizst(m: re.Match) -> str:
        atsl = m.group(1).strip()
        g = gramatika(atsl, daudzskaitlis)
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
    return LAUKS.sub(_aizst, sagatave or "")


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
