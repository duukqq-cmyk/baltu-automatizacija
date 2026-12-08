"""Līguma dati, aprēķini (IIN, rokas nauda, pārskaitāmā summa) un punktu teksta sagatavošana.

Rezultāts `sagatavot(...)` — gatavi teksti katrai dokumenta vietai; to ievieto Word sagatavē
(ligumu_gen/docx_gen.py) un Excel aktā/izziņā (ligumu_gen/xlsx_gen.py).
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field, replace
from datetime import date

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

    @property
    def daudzskaitlis(self) -> bool:
        return len(self.pardeveji) > 1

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
        zinami = set(cls.__dataclass_fields__)
        return cls(**{k: v for k, v in d.items() if k in zinami})


# --- aprēķins ------------------------------------------------------------------
@dataclass
class Maksajums:
    summa: float
    izdevumi: float
    iin: float
    rokas_nauda: float
    atlikums: float          # pārskaitāms pārdevējam pēc līguma


def maksajumi(dati: LigumaDati, rekv: dict) -> list[Maksajums]:
    """Katram pārdevējam: summa, IIN (no summas − izdevumi%), rokas nauda, pārskaitāmā summa."""
    izd_p = float(rekv.get("izdevumi_proc", 25)) / 100
    iin_p = float(rekv.get("iin_proc", 10)) / 100
    rez = []
    for p in dati.pardeveji:
        s = p.summa if (dati.daudzskaitlis and p.summa is not None) else (
            dati.summa if not dati.daudzskaitlis else 0.0)
        s = T.noapalot(s or 0)
        izd = T.noapalot(s * izd_p)
        iin = T.noapalot((s - izd) * iin_p) if (p.ietur_iin and not p.juridiska) else 0.0
        rok = T.noapalot(p.rokas_nauda or 0) if dati.prieksligums else 0.0
        rez.append(Maksajums(s, izd, iin, rok, T.noapalot(s - iin - rok)))
    return rez


def bridinajumi(dati: LigumaDati, rekv: dict) -> list[str]:
    """Pārbaudes pirms ģenerēšanas (ģenerēt drīkst arī ar brīdinājumiem)."""
    b = []
    if not dati.summa:
        b.append("Nav norādīta Pirkuma summa.")
    if dati.daudzskaitlis:
        kopa = sum(T.noapalot(p.summa or 0) for p in dati.pardeveji)
        if dati.summa and abs(kopa - T.noapalot(dati.summa)) > 0.005:
            b.append(f"Pārdevēju summu kopsumma ({T.eiro(kopa)} EUR) nesakrīt ar Pirkuma summu "
                     f"({T.eiro(dati.summa)} EUR).")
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
    if not dati.cirsmas or not any(c.kadastrs or c.kvartals or c.nogabals for c in dati.cirsmas):
        b.append("Nav aizpildīta cirsmu tabula.")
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


def kopejie_lauki(dati: LigumaDati, rekv: dict) -> dict:
    parst = rekv.get("parstavji") or []
    p = parst[dati.parstavis] if 0 <= dati.parstavis < len(parst) else {}
    return {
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
    }


def pardeveja_lauki(p: Pardevejs, m: Maksajums) -> dict:
    ident = (f"reģ. Nr. {p.reg_nr or T.TUKSS}" if p.juridiska
             else f"personas kods {p.personas_kods or T.TUKSS}")
    return {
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


def izveletais_variants(punkts: dict, dati: LigumaDati, papildu: set[str] | None = None) -> dict:
    """Lietotāja izvēle -> variants, kura nosacījums atbilst -> pirmais variants bez nosacījuma."""
    varianti = punkts["varianti"]
    izv = dati.varianti.get(punkts["id"])
    if izv:
        for v in varianti:
            if v.get("nosaukums") == izv:
                return v
    aktivie = {"e_paraksts" if dati.e_paraksts else "klatiene",
               "prieksligums" if dati.prieksligums else "bez_prieksliguma",
               "taksacija" if dati.taksacija else "bez_taksacijas"} | (papildu or set())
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
    turpinajumi: list[str] = field(default_factory=list)


@dataclass
class Sagatavots:
    puses_pardeveji: str
    puses_pircejs: str
    sadalas: dict[str, list[Punkts]]
    maksajumi: list[Maksajums]
    trukst: list[str]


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
    trukst: list[str] = []
    dsk = dati.daudzskaitlis
    maks = maksajumi(dati, rekv)
    lauki = kopejie_lauki(dati, rekv)
    iev = defin["ievads"]

    dalas = []
    for p, m in zip(dati.pardeveji, maks):
        lf = {**lauki, **pardeveja_lauki(p, m)}
        t = T.aizpildit(iev["pardevejs_juridiska" if p.juridiska else "pardevejs_fiziska"], lf, False, trukst)
        if p.parstavis:
            t += ", " + T.aizpildit(iev["parstavis_juridiska" if p.juridiska else "parstavis_fiziska"], lf,
                                    False, trukst)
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
        for p in s["punkti"]:
            if p["id"] in dati.izslegti:
                continue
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
            lf = {**lauki, **pardeveja_lauki(pa, m), "rokas_punkts": rokas_nr.get(i, "")}
            nos = {"ar_rokas_naudu" if m.rokas_nauda else "bez_rokas_naudas"}
            tekst = T.aizpildit(dati.labojumi.get(p["id"]) or izveletais_variants(p, dati, nos)["teksts"],
                                lf, False, trukst)
            if dsk:
                tekst = T.aizpildit(defin.get("samaksa", {}).get("pardeveja_prefikss", "{vards}: "), lf,
                                    False, trukst) + tekst
            sadalas[sid].append(Punkts(p["id"], nr, tekst))
            continue
        tekst = T.aizpildit(dati.labojumi.get(p["id"]) or izveletais_variants(p, dati)["teksts"], lauki, dsk, trukst)
        pk = Punkts(p["id"], nr, tekst)
        if p.get("tips") == "samaksa":
            pk.apakspunkti = _samaksas_apakspunkti(defin, dati, rekv, nr, lauki, maks, trukst)
        elif p.get("tips") == "kontakti":
            kt = defin["kontakti"]
            pk.turpinajumi.append(T.aizpildit(kt["pircejs"], lauki, dsk, trukst))
            for pa, m in zip(dati.pardeveji, maks):
                pk.turpinajumi.append(T.aizpildit(kt["pardevejs"], {**lauki, **pardeveja_lauki(pa, m)},
                                                  False, trukst))
        sadalas[sid].append(pk)
    return Sagatavots(puses_p, puses_f, sadalas, maks, sorted(set(trukst)))
