"""Līguma dati, aprēķini (IIN, rokas nauda, pārskaitāmā summa) un punktu teksta sagatavošana.

Rezultāts `sagatavot(...)` — gatavi teksti katrai dokumenta vietai; to ievieto Word sagatavē
(ligumu_gen/docx_gen.py) un Excel aktā/izziņā (ligumu_gen/xlsx_gen.py).
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field, replace
from datetime import date
from fractions import Fraction

from ligumu_gen import teksts as T


@dataclass
class Pardevejs:
    vards: str = ""
    personas_kods: str = ""
    adrese: str = ""
    talrunis: str = ""
    epasts: str = ""
    banka: str = ""
    konts: str = ""
    summa: float | None = None        # vairākiem pārdevējiem — katra daļa; vienam = Pirkuma summa
    rokas_nauda: float = 0.0
    ietur_iin: bool = True
    akta_nr: str = ""
    tips: str = "fiziska"            # "fiziska" | "juridiska"
    reg_nr: str = ""                 # juridiskai personai
    parstavis: str = ""              # pilnvarotā persona (fiziskai) / valdes loceklis u.c. (juridiskai)
    parstavja_kods: str = ""         # pārstāvja personas kods
    parstavja_amats: str = ""        # piem. "valdes loceklis", "valdes priekšsēdētājs", "pilnvarotā persona"
    parstavja_pamats: str = ""       # "statūtu" / "2026.gada 1.decembra pilnvaras Nr. 12"

    @property
    def juridiska(self) -> bool:
        return self.tips == "juridiska"


@dataclass
class CirsmasRinda:
    kadastrs: str = ""               # zemes vienības kadastra apzīmējums
    kvartals: str = ""
    nogabals: str = ""
    cirte: str = ""
    platiba: float | None = None
    apliecinajums: str = ""          # apliecinājuma Nr. (aktā); tukšs — ja apliecinājums ir viens


@dataclass
class Apliecinajums:
    nr: str = ""
    datums: date | None = None
    derigs_lidz: date | None = None


@dataclass
class Ipasums:
    """Nekustamais īpašums ar savu cirsmu. Pirmais īpašums glabājas LigumaDati pamatlaukos."""
    nosaukums: str = ""
    pagasts: str = ""
    novads: str = ""
    kadastra_nr: str = ""
    zg_pagasts: str = ""
    zg_nodalijums: str = ""
    virsmeznieciba: str = ""
    nodala: str = ""
    cirsmas: list[CirsmasRinda] = field(default_factory=list)
    summa: float | None = None            # cena par šī īpašuma Cirsmu
    rokas_nauda: float | None = None      # rokas nauda par šo Cirsmu (kopā visiem pārdevējiem)
    dalas: list[str] = field(default_factory=list)   # domājamās daļas pārdevēju secībā: "1/2", "3/4"


@dataclass
class LigumaDati:
    veids: str = "cirsmas_pirkums"
    e_paraksts: bool = True
    datums: date | None = None                 # klātienē parakstot
    parstavis: int = 0                         # indekss rekvizītu "parstavji" sarakstā
    parakstitaji: list[int] = field(default_factory=list)  # tukšs -> pārstāvis
    pardeveji: list[Pardevejs] = field(default_factory=lambda: [Pardevejs()])
    ipasuma_nosaukums: str = ""
    pagasts: str = ""
    novads: str = ""
    kadastra_nr: str = ""
    zg_pagasts: str = ""
    zg_nodalijums: str = ""
    virsmeznieciba: str = ""
    nodala: str = ""
    apliecinajumi: list[Apliecinajums] = field(default_factory=lambda: [Apliecinajums()])
    cirsmas: list[CirsmasRinda] = field(default_factory=lambda: [CirsmasRinda()])
    summa: float | None = None
    prieksligums: bool = False
    prieksliguma_datums: date | None = None
    termins: int = 10
    saskanojuma_dienas: int = 10
    rokas_termins: int = 10                    # priekšlīgumā: rokas naudas samaksa pēc parakstīšanas
    taksacija: bool = False                    # priekšlīgumā: taksācija jāpārtaisa -> VMD iesniegums
    kontakts_vards: str = ""
    kontakts_talrunis: str = ""
    kontakts_epasts: str = ""
    # punktu izvēles šim līgumam
    varianti: dict[str, str] = field(default_factory=dict)       # punkta id -> varianta nosaukums
    izslegti: list[str] = field(default_factory=list)            # izlaistie punkti
    labojumi: dict[str, str] = field(default_factory=dict)       # punkta id -> gatavs teksts
    papildu: dict[str, list[str]] = field(default_factory=dict)  # sadaļas id -> papildu punkti
    pielikumi: list[dict] = field(default_factory=list)          # [{"nosaukums", "b64"}] apliecinājumu PDF
    # vairāki īpašumi un domājamās daļas
    ipasuma_summa: float | None = None       # 1. īpašuma cena (ja īpašumi ir vairāki)
    rokas_kopa: float | None = None          # 1. īpašuma (vai vienīgā) rokas nauda kopā
    dalas: list[str] = field(default_factory=list)                # 1. īpašuma domājamās daļas
    citi_ipasumi: list[Ipasums] = field(default_factory=list)    # 2., 3. … īpašums
    # zemes pirkums (atdalāma zemes vienība)
    zv_kadastrs: str = ""                    # atdalāmās zemes vienības kadastra apzīmējums
    zv_platiba: float | None = None          # ha
    jaunais_nosaukums: str = ""              # jaunā īpašuma nosaukums (pašvaldības iesniegumā)
    liz: bool = False                        # sastāvā ir lauksaimniecībā izmantojamā zeme -> Altum
    altum_summa: float | None = None         # Pircēja ieguldījumi, ko atlīdzina Altum
    rajona_tiesa: str = ""                   # "Latgales" -> "Latgales rajona tiesas zemesgrāmatā"
    pasvaldibas_epasts: str = ""

    @property
    def daudzskaitlis(self) -> bool:
        return len(self.pardeveji) > 1

    @property
    def vairaki_ipasumi(self) -> bool:
        return bool(self.citi_ipasumi)

    @property
    def ipasumi(self) -> list[Ipasums]:
        pirmais = Ipasums(self.ipasuma_nosaukums, self.pagasts, self.novads, self.kadastra_nr,
                          self.zg_pagasts or self.pagasts, self.zg_nodalijums, self.virsmeznieciba, self.nodala,
                          self.cirsmas, self.ipasuma_summa if self.citi_ipasumi else self.summa,
                          self.rokas_kopa, self.dalas)
        return [pirmais] + [replace(ip, zg_pagasts=ip.zg_pagasts or ip.pagasts) for ip in self.citi_ipasumi]

    def uz_json(self) -> dict:
        d = asdict(self)
        for k, v in list(d.items()):
            if isinstance(v, date):
                d[k] = v.isoformat()
        for a in d["apliecinajumi"]:
            for k in ("datums", "derigs_lidz"):
                if isinstance(a[k], date):
                    a[k] = a[k].isoformat()
        return d

    @classmethod
    def no_json(cls, d: dict) -> "LigumaDati":
        def _dat(x):
            return date.fromisoformat(x) if isinstance(x, str) and x else (x or None)
        d = dict(d)
        d["pardeveji"] = [Pardevejs(**p) for p in d.get("pardeveji", [])] or [Pardevejs()]
        d["cirsmas"] = [CirsmasRinda(**c) for c in d.get("cirsmas", [])]
        d["apliecinajumi"] = [Apliecinajums(nr=a.get("nr", ""), datums=_dat(a.get("datums")),
                                            derigs_lidz=_dat(a.get("derigs_lidz")))
                              for a in d.get("apliecinajumi", [])]
        for k in ("datums", "prieksliguma_datums"):
            d[k] = _dat(d.get(k))
        d["citi_ipasumi"] = [Ipasums(**{**ip, "cirsmas": [CirsmasRinda(**c) for c in ip.get("cirsmas", [])]})
                             for ip in d.get("citi_ipasumi", [])]
        zinami = set(cls.__dataclass_fields__)
        return cls(**{k: v for k, v in d.items() if k in zinami})


# --- aprēķins ------------------------------------------------------------------
@dataclass
class MaksajumaDala:
    """Viena pārdevēja maksājums par viena īpašuma Cirsmu."""
    ipasums: int             # 1, 2, …
    dala: Fraction
    summa: float
    iin: float
    rokas_nauda: float
    atlikums: float


@dataclass
class Maksajums:
    summa: float
    izdevumi: float
    iin: float
    rokas_nauda: float
    atlikums: float          # pārskaitāms pārdevējam pēc līguma
    dalas: list[MaksajumaDala] = field(default_factory=list)


def dalu_matrica(dati: LigumaDati) -> list[list[Fraction]]:
    """[īpašums][pārdevējs] -> domājamā daļa. Viens pārdevējs -> 1; daļas nav norādītas -> vienādas
    (vai, vecajos melnrakstos, pēc pārdevēju summām)."""
    n = len(dati.pardeveji)
    ips = dati.ipasumi
    if n == 1:
        return [[Fraction(1)] for _ in ips]
    nav_dalu = all(not any(T.dala(x) for x in ip.dalas) for ip in ips)
    summas = [Fraction(str(p.summa or 0)) for p in dati.pardeveji]
    if nav_dalu and sum(summas) > 0:                       # vecais modelis: summa katram pārdevējam
        return [[s / sum(summas) for s in summas] for _ in ips]
    rez = []
    for ip in ips:
        d = [T.dala(ip.dalas[i]) if i < len(ip.dalas) else None for i in range(n)]
        rez.append([Fraction(1, n)] * n if all(x is None for x in d) else [x or Fraction(0) for x in d])
    return rez


def maksajumi(dati: LigumaDati, rekv: dict) -> list[Maksajums]:
    """Katram pārdevējam: summa, IIN (no summas − izdevumi%), rokas nauda, pārskaitāmā summa —
    pa īpašumiem pēc domājamām daļām un kopā."""
    izd_p = float(rekv.get("izdevumi_proc", 25)) / 100
    iin_p = float(rekv.get("iin_proc", 10)) / 100
    ips = dati.ipasumi
    m = dalu_matrica(dati)
    rokas_pa_ipasumiem = dati.prieksligums and any(ip.rokas_nauda for ip in ips)
    rez = []
    for i, p in enumerate(dati.pardeveji):
        dalas = []
        for j, ip in enumerate(ips):
            d = m[j][i]
            a = T.noapalot(float(Fraction(str(ip.summa or 0)) * d))
            izd = T.noapalot(a * izd_p)
            iin = T.noapalot((a - izd) * iin_p) if (p.ietur_iin and not p.juridiska) else 0.0
            if rokas_pa_ipasumiem:
                rok = T.noapalot(float(Fraction(str(ip.rokas_nauda or 0)) * d))
            else:   # vecais modelis — rokas nauda pie pārdevēja
                rok = T.noapalot(p.rokas_nauda or 0) if (dati.prieksligums and j == 0) else 0.0
            dalas.append(MaksajumaDala(j + 1, d, a, iin, rok, T.noapalot(a - iin - rok)))
        s = T.noapalot(sum(x.summa for x in dalas))
        rez.append(Maksajums(s, T.noapalot(s * izd_p), T.noapalot(sum(x.iin for x in dalas)),
                             T.noapalot(sum(x.rokas_nauda for x in dalas)),
                             T.noapalot(sum(x.atlikums for x in dalas)), dalas))
    return rez


def bridinajumi(dati: LigumaDati, rekv: dict, defin: dict | None = None) -> list[str]:
    """Pārbaudes pirms ģenerēšanas (ģenerēt drīkst arī ar brīdinājumiem)."""
    zeme = bool(defin and defin.get("zeme"))
    b = []
    if not dati.summa:
        b.append("Nav norādīta Pirkuma summa.")
    if dati.daudzskaitlis:
        for j, (ip, d) in enumerate(zip(dati.ipasumi, dalu_matrica(dati)), 1):
            if sum(d) != 1:
                kur = f" ({j}. īpašumā)" if dati.vairaki_ipasumi else ""
                b.append(f"Domājamo daļu summa{kur} ir {T.dala_str(sum(d))}, nevis 1.")
    if dati.vairaki_ipasumi:
        for j, ip in enumerate(dati.ipasumi, 1):
            if not ip.summa:
                b.append(f"{j}. īpašumam nav norādīta summa.")
    for i, p in enumerate(dati.pardeveji, 1):
        kas = p.vards or f"{i}. pārdevējs"
        if not p.vards:
            b.append(f"{i}. pārdevējam nav vārda, uzvārda.")
        if not p.juridiska and p.personas_kods and not T.personas_kods_derigs(p.personas_kods):
            b.append(f"{kas}: personas kods neizskatās derīgs ({p.personas_kods}).")
        if p.konts and not T.iban_derigs(p.konts):
            b.append(f"{kas}: konta Nr. neizskatās pēc derīga IBAN ({p.konts}).")
    for m, p in zip(maksajumi(dati, rekv), dati.pardeveji):
        if m.atlikums < 0:
            b.append(f"{p.vards or 'Pārdevējs'}: rokas nauda un IIN pārsniedz summu.")
    for j, ip in enumerate([] if zeme else dati.ipasumi, 1):
        if not any(c.kadastrs or c.kvartals or c.nogabals for c in ip.cirsmas):
            b.append(f"Nav aizpildīta {j}. īpašuma cirsmu tabula." if dati.vairaki_ipasumi
                     else "Nav aizpildīta cirsmu tabula.")
    if not rekv.get("parstavji"):
        b.append("Rekvizītos nav ievadīts neviens Pircēja pārstāvis (Sagataves → Rekvizīti).")
    return b


# --- teksta sagatavošana ---------------------------------------------------------
def _apliecinajumi_teksts(apl: list[Apliecinajums]) -> str:
    apl = [a for a in apl if a.nr or a.datums]
    if not apl:
        return T.TUKSS
    datumi = {a.datums for a in apl}
    nr = " un ".join(f"Nr. {a.nr or T.TUKSS}" for a in apl)
    vards = "Apliecinājums" if len(apl) == 1 else "Apliecinājumi"
    if len(datumi) == 1:
        d = next(iter(datumi))
        return (f"{T.datums_iss(d)}. " if d else "") + f"{vards} {nr}"
    return f"{vards} " + " un ".join(
        f"Nr. {a.nr or T.TUKSS} ({T.datums_iss(a.datums)}.)" for a in apl)


def _saraksts(x: list[str]) -> str:
    """["a", "b", "c"] -> "a, b un c"."""
    return x[0] if len(x) == 1 else ", ".join(x[:-1]) + " un " + x[-1] if x else ""


def _eur(x: float) -> str:
    return f"{T.eiro(x)} EUR ({T.eiro_vardiem(x)})"


def ipasumu_lauki(dati: LigumaDati, maks: list[Maksajums] | None = None) -> dict:
    """Teksti par vairākiem īpašumiem un domājamām daļām (gatavi, bez {laukiem})."""
    ips = dati.ipasumi
    vairaki = len(ips) > 1
    dsk = dati.daudzskaitlis
    t = T.TUKSS
    gen = "Pārdevēju" if dsk else "Pārdevēja"
    if vairaki:
        zg = (f"{gen} īpašuma tiesības uz Nekustamo īpašumu Nr. 1 ir nostiprinātas {ips[0].zg_pagasts or t} "
              f"pagasta zemesgrāmatas nodalījumā Nr. {ips[0].zg_nodalijums or t}")
        zg += ", savukārt " + ", ".join(f"uz Nekustamo īpašumu Nr. {j} – {ip.zg_pagasts or t} pagasta "
                                       f"zemesgrāmatas nodalījumā Nr. {ip.zg_nodalijums or t}"
                                       for j, ip in enumerate(ips[1:], 2)) + "."
    else:
        zg = (f"{gen} īpašuma {'tiesības' if dsk else 'tiesība'} uz Nekustamo īpašumu ir "
              f"{'nostiprinātas' if dsk else 'nostiprināta'} {ips[0].zg_pagasts or t} pagasta zemesgrāmatas "
              f"nodalījumā Nr. {ips[0].zg_nodalijums or t}.")
    rez = {"_ipasumu_dsk": vairaki, "zg_teksts": zg,
           "ipasumu_nosaukumi": _saraksts([f"Nekustamais īpašums Nr. {j}" for j in range(1, len(ips) + 1)])
           if vairaki else "Nekustamais īpašums",
           "dalas_teksts": "", "sadalijuma_teksts": ""}
    if not dsk:
        return rez
    m = dalu_matrica(dati)
    vienadas_visur = all(row == m[0] for row in m)
    katra = " no katra Nekustamā īpašuma" if vairaki else " no Nekustamā īpašuma"
    if vienadas_visur and len(set(m[0])) == 1:
        rez["dalas_teksts"] = f"katram Pārdevējam piederot {T.dala_vardiem(m[0][0])}{katra}"
    else:
        def _rinda(row):
            return ", ".join(f"Pārdevējam Nr. {i} – {T.dala_vardiem(d)}" for i, d in enumerate(row, 1) if d)
        rez["dalas_teksts"] = ("piederot" + katra + " " + _rinda(m[0])) if vienadas_visur else "piederot " + \
            "; ".join(f"Nekustamajā īpašumā Nr. {j}: {_rinda(row)}" for j, row in enumerate(m, 1))
    if maks:
        if vienadas_visur and len(set(m[0])) == 1:
            beigas = ", un to veido:" if vairaki else "."
            rez["sadalijuma_teksts"] = (
                f"Pirkuma summa tiek sadalīta starp Pārdevējiem vienādās daļās, atbilstoši katram Pārdevējam "
                f"piederošajai {T.dala_vardiem(m[0][0])}, t.i. – katram Pārdevējam pienākas "
                f"**{T.eiro(maks[0].summa)} EUR** ({T.eiro_vardiem(maks[0].summa)}){beigas}")
        else:
            rez["sadalijuma_teksts"] = ("Pirkuma summa tiek sadalīta starp Pārdevējiem atbilstoši katram Pārdevējam "
                                        "piederošajām domājamajām daļām:")
    return rez


def kopejie_lauki(dati: LigumaDati, rekv: dict, maks: list[Maksajums] | None = None) -> dict:
    parst = rekv.get("parstavji") or []
    p = parst[dati.parstavis] if 0 <= dati.parstavis < len(parst) else {}
    return {**ipasumu_lauki(dati, maks),
        "ipasuma_nosaukums": dati.ipasuma_nosaukums, "pagasts": dati.pagasts, "novads": dati.novads,
        "kadastra_nr": dati.kadastra_nr, "zg_pagasts": dati.zg_pagasts or dati.pagasts,
        "zg_nodalijums": dati.zg_nodalijums, "virsmeznieciba": dati.virsmeznieciba, "nodala": dati.nodala,
        "apliecinajumi": _apliecinajumi_teksts(dati.apliecinajumi),
        "summa": T.eiro(dati.summa) if dati.summa else "", "summa_vardiem":
            T.eiro_vardiem(dati.summa) if dati.summa else "",
        "termins": dati.termins, "termins_vardiem": T.skaitlis_vardiem(dati.termins),
        "saskanojuma_dienas": dati.saskanojuma_dienas,
        "rokas_termins": dati.rokas_termins, "rokas_termins_vardiem": T.skaitlis_vardiem(dati.rokas_termins),
        "saskanojuma_dienas_vardiem": T.skaitlis_vardiem(dati.saskanojuma_dienas),
        "eksemplari": T.eksemplaros(len(dati.pardeveji) + 1),
        "prieksliguma_datums": T.datums_iss(dati.prieksliguma_datums),
        "kontakts_vards": dati.kontakts_vards, "kontakts_talrunis": dati.kontakts_talrunis,
        "kontakts_epasts": dati.kontakts_epasts,
        "f_nosaukums": rekv.get("nosaukums", ""), "f_reg_nr": rekv.get("reg_nr", ""),
        "f_adrese": rekv.get("adrese", ""), "parstavja_teksts": p.get("teksts", ""),
        "zv_kadastrs": dati.zv_kadastrs, "zv_platiba": T.platiba(dati.zv_platiba),
        "zv_platiba_vardiem": T.decimals_vardiem(dati.zv_platiba) if dati.zv_platiba else "",
        "altum_summa": T.eiro(dati.altum_summa) if dati.altum_summa else "",
        "altum_summa_vardiem": T.eiro_vardiem(dati.altum_summa) if dati.altum_summa else "",
        "rajona_tiesa": dati.rajona_tiesa, "gads": (dati.datums or date.today()).year,
        "eksemplari_zg": T.eksemplaros(len(dati.pardeveji) + 2),
    }


def _sadalijums(m: Maksajums, lauks: str) -> str:
    """", tai skaitā 5 000,00 EUR (…) par Cirsmu Nr. 1 un …," — ja maksājums ir par vairākām Cirsmām
    (aiz tā sekojošais komats sagatavē saplūst: aizpildit() ",," -> ",")."""
    dalas = [d for d in m.dalas if getattr(d, lauks)]
    if len(m.dalas) < 2 or len(dalas) < 1:
        return ""
    return ", tai skaitā " + _saraksts([f"{_eur(getattr(d, lauks))} par Cirsmu Nr. {d.ipasums}" for d in dalas]) + ","


def pardeveja_lauki(p: Pardevejs, m: Maksajums, nr: int | None = None) -> dict:
    ident = (f"reģ. Nr. {p.reg_nr or T.TUKSS}" if p.juridiska
             else f"personas kods {p.personas_kods or T.TUKSS}")
    return {
        "pardeveja_nr": nr or "", "sadalijums_summa": _sadalijums(m, "summa"),
        "sadalijums_rokas": _sadalijums(m, "rokas_nauda"), "sadalijums_atlikums": _sadalijums(m, "atlikums"),
        "sadalijums_iin": _sadalijums(m, "iin"),
        "vards": p.vards, "personas_kods": p.personas_kods, "reg_nr": p.reg_nr, "identifikators": ident,
        "parstavis": p.parstavis, "parstavja_kods": p.parstavja_kods,
        "parstavja_amats": p.parstavja_amats or ("valdes loceklis" if p.juridiska else "pilnvarotā persona"),
        "parstavja_pamats": p.parstavja_pamats, "adrese": p.adrese, "talrunis": p.talrunis,
        "epasts": p.epasts, "banka": p.banka, "konts": p.konts,
        "pardeveja_summa": T.eiro(m.summa), "pardeveja_summa_vardiem": T.eiro_vardiem(m.summa),
        "rokas_nauda": T.eiro(m.rokas_nauda), "rokas_nauda_vardiem": T.eiro_vardiem(m.rokas_nauda),
        "atlikums": T.eiro(m.atlikums), "atlikums_vardiem": T.eiro_vardiem(m.atlikums),
        "iin": T.eiro(m.iin), "iin_vardiem": T.eiro_vardiem(m.iin),
    }


def aktivie_nosacijumi(dati: LigumaDati) -> set[str]:
    return {"e_paraksts" if dati.e_paraksts else "klatiene",
            "prieksligums" if dati.prieksligums else "bez_prieksliguma",
            "taksacija" if dati.taksacija else "bez_taksacijas",
            "vairaki_ipasumi" if dati.vairaki_ipasumi else "viens_ipasums",
            "kopipasums" if dati.daudzskaitlis else "viens_ipasnieks",
            "ar_liz" if dati.liz else "bez_liz"} | \
        ({"fiziska"} if any(not p.juridiska for p in dati.pardeveji) else set())


def izveletais_variants(punkts: dict, dati: LigumaDati, papildu: set[str] | None = None) -> dict:
    """Lietotāja izvēle -> variants, kura nosacījums atbilst -> pirmais variants bez nosacījuma."""
    varianti = punkts["varianti"]
    izv = dati.varianti.get(punkts["id"])
    if izv:
        for v in varianti:
            if v.get("nosaukums") == izv:
                return v
    aktivie = aktivie_nosacijumi(dati) | (papildu or set())
    for v in varianti:
        if v.get("nosacijums") in aktivie:
            return v
    bez_nos = [v for v in varianti if not v.get("nosacijums")]
    return (bez_nos or varianti)[0]


@dataclass
class Punkts:
    id: str
    numurs: str                   # "2.2"
    teksts: str
    apakspunkti: list[tuple[str, str]] = field(default_factory=list)   # (numurs, teksts)
    limenis: int = 1              # 2 — iepriekšējā punkta apakšpunkts ("3.1.1."), Word bez numerācijas
    turpinajumi: list[str] = field(default_factory=list)


@dataclass
class IpasumaBloks:
    apraksts: str                 # "1.1.1. ”Ozolkalni”, … Nekustamajā īpašumā Nr.1 šādi:"
    nosleguma: str                # "Turpmāk kopā – Cirsma Nr.1."
    cirsmas: list[CirsmasRinda]


@dataclass
class Sagatavots:
    puses_pardeveji: str
    puses_pircejs: str
    sadalas: dict[str, list[Punkts]]
    maksajumi: list[Maksajums]
    trukst: list[str]
    ipasumu_bloki: list[IpasumaBloks] = field(default_factory=list)   # tikai, ja īpašumi ir vairāki
    kopsavilkums: list[str] = field(default_factory=list)              # "Cirsma Nr.1 un … kopā – Cirsmas."


def _apaks_generets(veids: str, nr: str, dati: LigumaDati, maks: list[Maksajums]) -> list[tuple[str, str]]:
    """Automātiski apakšpunkti: summa pa Cirsmām, sadalījums pa pārdevējiem."""
    ips = dati.ipasumi
    if veids == "pa_cirsmam" and len(ips) > 1:
        r = [(f"{nr}.{j}.", f"par Cirsmu Nr. {j} – {_eur(ip.summa or 0)};") for j, ip in enumerate(ips, 1)]
        r[-1] = (r[-1][0], r[-1][1][:-1] + ".")
        return r
    if veids == "pa_pardevejiem" and dati.daudzskaitlis:
        m = dalu_matrica(dati)
        if all(row == m[0] for row in m) and len(set(m[0])) == 1:    # vienādas daļas
            if len(ips) < 2:
                return []
            r = [(f"{nr}.{j}.", f"par Cirsmu Nr. {j} – {_eur(d.summa)};")
                 for j, d in enumerate(maks[0].dalas, 1)]
        else:
            r = [(f"{nr}.{i}.", f"Pārdevējam Nr. {i} ({p.vards or T.TUKSS}) – {_eur(mk.summa)}"
                                 f"{_sadalijums(mk, 'summa')};")
                 for i, (p, mk) in enumerate(zip(dati.pardeveji, maks), 1)]
        r[-1] = (r[-1][0], r[-1][1][:-1] + ".")
        return r
    return []


def _samaksas_apakspunkti(defin: dict, dati: LigumaDati, rekv: dict, nr: str,
                          lauki: dict, maks: list[Maksajums], trukst: list) -> list[tuple[str, str]]:
    s = defin["samaksa"]
    rez: list[tuple[str, str]] = []
    vairaki = dati.daudzskaitlis
    for i, (p, m) in enumerate(zip(dati.pardeveji, maks), 1):
        pref = f"{nr}.{i}" if vairaki else nr
        if vairaki:
            rez.append((f"{pref}.", T.aizpildit(s["pardeveja_virsraksts"], {**lauki, **pardeveja_lauki(p, m)},
                                                False, trukst)))
        lf = {**lauki, **pardeveja_lauki(p, m)}
        rindas = []
        if dati.prieksligums and m.rokas_nauda:
            rindas.append("rokas_nauda")
            lf["rokas_punkts"] = f"{pref}.1"
            rindas.append("atlikums_pec_rokas")
        else:
            rindas.append("atlikums")
        if m.iin:
            rindas.append("iin")
        for j, r in enumerate(rindas, 1):
            # samaksas rindas vienmēr par vienu pārdevēju -> vienskaitlis
            rez.append((f"{pref}.{j}.", T.aizpildit(s[r], lf, False, trukst)))
    return rez


def _maksajuma_summa(veids: str | None, m: Maksajums) -> float:
    return {"rokas_nauda": m.rokas_nauda, "iin": m.iin}.get(veids or "", m.atlikums)


def sagatavot(defin: dict, dati: LigumaDati, rekv: dict) -> Sagatavots:
    if defin.get("rokas_nauda_vienmer") and not dati.prieksligums:
        dati = replace(dati, prieksligums=True)
    if not defin.get("taksacija") and dati.taksacija:
        dati = replace(dati, taksacija=False)
    if defin.get("bez_iin"):   # zemes pirkums — IIN deklarē pārdevējs pats
        dati = replace(dati, pardeveji=[replace(p, ietur_iin=False) for p in dati.pardeveji])
    if not defin.get("zeme") and dati.liz:
        dati = replace(dati, liz=False)
    trukst: list[str] = []
    dsk = dati.daudzskaitlis
    maks = maksajumi(dati, rekv)
    lauki = kopejie_lauki(dati, rekv, maks)
    iev = defin["ievads"]
    aktivie = aktivie_nosacijumi(dati)

    dalas = []
    for nr, (p, m) in enumerate(zip(dati.pardeveji, maks), 1):
        lf = {**lauki, **pardeveja_lauki(p, m, nr)}
        t = T.aizpildit(iev["pardevejs_juridiska" if p.juridiska else "pardevejs_fiziska"], lf, False, trukst)
        if p.parstavis:
            t += ", " + T.aizpildit(iev["parstavis_juridiska" if p.juridiska else "parstavis_fiziska"], lf,
                                    False, trukst)
        if dsk and iev.get("pardeveja_nr"):
            t += T.aizpildit(iev["pardeveja_nr"], lf, False, trukst)
        dalas.append(t)
    beigas = iev["pardeveji_beigas"] if dsk else iev["pardevejs_beigas"]
    puses_p = "; ".join(dalas) + T.aizpildit(beigas, lauki, dsk, trukst)
    puses_f = T.aizpildit(iev["pircejs"], lauki, dsk, trukst)

    # 1) secība un numerācija (lai {nr:punkts} atsauces var aizpildīt pirms teksta)
    plans: list[tuple[int, str, dict | None, int | None, str]] = []   # (sadaļa, nr, punkts, pārdevējs, papildu)
    numuri: dict[str, str] = {}
    rokas_nr: dict[int, str] = {}
    for sn, s in enumerate(defin["sadalas"], 1):
        k = 0
        k2 = 0   # 2. līmeņa punktu skaitītājs
        for p in s["punkti"]:
            if p["id"] in dati.izslegti or (p.get("nosacijums") and p["nosacijums"] not in aktivie):
                continue
            if p.get("limenis") == 2 and k:
                k2 += 1
                plans.append((sn, f"{sn}.{k}.{k2}.", p, None, ""))
                numuri.setdefault(p["id"], f"{sn}.{k}.{k2}")
                continue
            k2 = 0
            if p.get("tips") == "maksajums":   # punkts katram pārdevējam (ja summa > 0)
                for i, m in enumerate(maks):
                    if _maksajuma_summa(p.get("maksajums"), m) == 0:
                        continue
                    k += 1
                    plans.append((sn, f"{sn}.{k}", p, i, ""))
                    numuri.setdefault(p["id"], f"{sn}.{k}")
                    if p.get("maksajums") == "rokas_nauda":
                        rokas_nr[i] = f"{sn}.{k}"
                continue
            k += 1
            plans.append((sn, f"{sn}.{k}", p, None, ""))
            numuri.setdefault(p["id"], f"{sn}.{k}")
        for t in dati.papildu.get(s["id"], []):
            if t.strip():
                k += 1
                plans.append((sn, f"{sn}.{k}", None, None, t))
    lauki = {**lauki, **{f"nr:{pid}": nr for pid, nr in numuri.items()}}

    # 2) teksti
    sadalas: dict[str, list[Punkts]] = {s["id"]: [] for s in defin["sadalas"]}
    for sn, nr, p, i, papildu_teksts in plans:
        sid = defin["sadalas"][sn - 1]["id"]
        if p is None:
            sadalas[sid].append(Punkts(f"papildu_{sid}_{len(sadalas[sid])}", nr,
                                       T.aizpildit(papildu_teksts, lauki, dsk, trukst)))
            continue
        if i is not None:   # maksājuma punkts vienam pārdevējam — vienskaitlī
            pa, m = dati.pardeveji[i], maks[i]
            lf = {**lauki, **pardeveja_lauki(pa, m, i + 1), "rokas_punkts": rokas_nr.get(i, "")}
            nos = {"ar_rokas_naudu" if m.rokas_nauda else "bez_rokas_naudas"}
            tekst = T.aizpildit(dati.labojumi.get(p["id"]) or izveletais_variants(p, dati, nos)["teksts"],
                                lf, False, trukst)
            if dsk:
                tekst = T.aizpildit(defin.get("samaksa", {}).get("pardeveja_prefikss", "{vards}: "), lf,
                                    False, trukst) + tekst
            sadalas[sid].append(Punkts(p["id"], nr, tekst))
            continue
        tekst = T.aizpildit(dati.labojumi.get(p["id"]) or izveletais_variants(p, dati)["teksts"], lauki, dsk, trukst)
        pk = Punkts(p["id"], nr, tekst, limenis=2 if nr.endswith(".") else 1)
        if p.get("apaks"):
            pk.apakspunkti = _apaks_generets(p["apaks"], nr, dati, maks)
        if p.get("tips") == "samaksa":
            pk.apakspunkti = _samaksas_apakspunkti(defin, dati, rekv, nr, lauki, maks, trukst)
        elif p.get("tips") == "kontakti":
            kt = defin["kontakti"]
            pk.turpinajumi.append(T.aizpildit(kt["pircejs"], lauki, dsk, trukst))
            for i, (pa, m) in enumerate(zip(dati.pardeveji, maks), 1):
                pk.turpinajumi.append(T.aizpildit(kt["pardevejs"], {**lauki, **pardeveja_lauki(pa, m, i)},
                                                  False, trukst))
        sadalas[sid].append(pk)
    bloki, kopsav = [], []
    if dati.vairaki_ipasumi:
        ipt = {"apraksts": "**{ip_numurs}** ”{ip_nosaukums}”, {ip_pagasts} pag., {ip_novads} nov., kadastra Nr. "
                           "{ip_kadastra_nr}, turpmāk – Nekustamais īpašums Nr.{ip_nr}. Puses vienojas par augoša "
                           "meža izstrādes tiesībām un izstrādē iegūstamajiem kokmateriāliem Nekustamajā īpašumā "
                           "Nr.{ip_nr} šādi:",
               "nosleguma": "Turpmāk kopā – Cirsma Nr.{ip_nr}.",
               "kopa": "{cirsmu_saraksts} turpmāk kopā – Cirsmas. {ipasumu_saraksts} turpmāk kopā – "
                       "Nekustamie īpašumi.", **(defin.get("ipasumi") or {})}
        pirmais = next((pk for pk in sadalas[defin["sadalas"][0]["id"]]), None)
        bazes_nr = pirmais.numurs if pirmais else "1.1"
        ips = dati.ipasumi
        for j, ip in enumerate(ips, 1):
            il = {**lauki, "ip_numurs": f"{bazes_nr}.{j}.", "ip_nr": j, "ip_nosaukums": ip.nosaukums,
                  "ip_pagasts": ip.pagasts, "ip_novads": ip.novads, "ip_kadastra_nr": ip.kadastra_nr}
            bloki.append(IpasumaBloks(T.aizpildit(ipt["apraksts"], il, dsk, trukst),
                                      T.aizpildit(ipt["nosleguma"], il, dsk, trukst), ip.cirsmas))
        kl = {**lauki, "cirsmu_saraksts": _saraksts([f"Cirsma Nr.{j}" for j in range(1, len(ips) + 1)]),
              "ipasumu_saraksts": _saraksts([f"Nekustamais īpašums Nr.{j}" for j in range(1, len(ips) + 1)])}
        kopsav = [T.aizpildit(ipt["kopa"], kl, dsk, trukst)]
    return Sagatavots(puses_p, puses_f, sadalas, maks, sorted(set(trukst)), bloki, kopsav)
