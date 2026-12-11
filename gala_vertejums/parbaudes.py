"""Automātiskā datu pārbaude pirms gala vērtējuma (prasību 11. punkts).

Pārbaudes neko nelabo un neaizstāj ar pieņēmumiem — tās tikai ziņo. Katrai pārbaudei ir statuss
("ok" / "bridinajums" / "kluda") un paziņojumi ar vietu (cirtes veids, suga).
Formulu pārbaudes (7., 8.) aizpilda excel.py pēc faila izveides, aprēķinot formulas.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .akts import Akts
from .modelis import CIRTES_LAPAS, CIRTES_NOSAUKUMI, SORT_NOSAUKUMI, SORTIMENTI, SUGAS, Cenas

PIELAIDE_PROC = 0.0001      # 0,01 procentpunkts
PIELAIDE_M3 = 0.01

OK, BRID, KLUDA = "ok", "bridinajums", "kluda"
_SVARS = {OK: 0, BRID: 1, KLUDA: 2}


@dataclass
class Pazinojums:
    limenis: str
    teksts: str
    vieta: str = ""


@dataclass
class Parbaude:
    atsl: str
    nosaukums: str
    pazinojumi: list[Pazinojums] = field(default_factory=list)
    veikta: bool = True

    @property
    def statuss(self) -> str:
        return max((p.limenis for p in self.pazinojumi), key=_SVARS.get, default=OK)

    def kluda(self, teksts: str, vieta: str = "") -> None:
        self.pazinojumi.append(Pazinojums(KLUDA, teksts, vieta))

    def bridinajums(self, teksts: str, vieta: str = "") -> None:
        self.pazinojumi.append(Pazinojums(BRID, teksts, vieta))


@dataclass
class Parbaudes:
    saraksts: list[Parbaude]

    def __getitem__(self, atsl: str) -> Parbaude:
        return next(p for p in self.saraksts if p.atsl == atsl)

    @property
    def pazinojumi(self) -> list[Pazinojums]:
        return [x for p in self.saraksts for x in p.pazinojumi]

    @property
    def kludas(self) -> int:
        return sum(x.limenis == KLUDA for x in self.pazinojumi)

    @property
    def bridinajumi(self) -> int:
        return sum(x.limenis == BRID for x in self.pazinojumi)


def sk(x: float, z: int = 2) -> str:
    """12345.678 -> '12 345,68' (latviskais pieraksts)."""
    t = f"{x:,.{z}f}".replace(",", " ").replace(".", ",")
    return t.replace("-", "−") if x < 0 else t


def proc(x: float) -> str:
    return f"{sk(x * 100)} %"


def parbaudit(akts: Akts, cenas: Cenas) -> Parbaudes:
    P = Parbaudes([
        Parbaude("dati", "Obligātā informācija aktā"),
        Parbaude("sugas", "Koku sugu apjomu summa sakrīt ar cirtes apjomu"),
        Parbaude("cirtes", "Visu ciršu apjomu summa sakrīt ar kopējo cērtamo apjomu"),
        Parbaude("proc", "Sortimentu % summa katrai sugai ir 100 %"),
        Parbaude("m3", "Sortimentu apjomu summa sakrīt ar sugas apjomu"),
        Parbaude("platiba", "Ciršu un apauguma platība nepārsniedz īpašuma platību"),
        Parbaude("formulas", "Visas aprēķinu formulas darbojas korekti", veikta=False),
        Parbaude("kopsavilkums", "Kopsavilkums sakrīt ar detalizētajiem aprēķiniem", veikta=False),
        Parbaude("cenas", "Cenas norādītas visiem sortimentiem ar apjomu"),
    ])

    # 1. obligātā informācija — nekas netiek aizstāts ar pieņēmumiem
    d = P["dati"]
    for lauks, nos, lim in (("nosaukums", "īpašuma nosaukums", KLUDA), ("kadastrs", "kadastra numurs", KLUDA),
                            ("platiba", "īpašuma kopplatība (z.v. kopā, ha)", KLUDA),
                            ("datums", "apsekošanas datums", BRID), ("apsekoja", "apsekotājs", BRID),
                            ("kraja", "kopējā koksnes krāja (z.v. kopā, m³)", BRID),
                            ("inv_gads", "meža inventarizācijas gads", BRID), ("taksacija", "taksācijas statuss", BRID)):
        if getattr(akts, lauks) in (None, ""):
            d.pazinojumi.append(Pazinojums(lim, f"Aktā nav norādīts: {nos}."))
    if akts.kadastrs and not re.fullmatch(r"\d{11}", akts.kadastrs):
        d.bridinajums(f"Kadastra numurs „{akts.kadastrs}” nav 11 cipari.")
    if not akts.paredzetas:
        d.kluda("Aktā nav neviena cirtes veida ar cērtamo apjomu.")
    for v in akts.paredzetas:
        c = akts.cirtes[v]
        if c.apjoms <= 0:
            d.bridinajums(f"Norādīta platība {sk(c.platiba or 0)} ha, bet nav cērtamā apjoma.", CIRTES_NOSAUKUMI[v])
        elif not c.platiba:
            d.bridinajums("Norādīts cērtamais apjoms, bet nav platības (ha).", CIRTES_NOSAUKUMI[v])
    if akts.kraja and akts.certamais > akts.kraja + PIELAIDE_M3:
        d.bridinajums(f"Cērtamais apjoms {sk(akts.certamais)} m³ pārsniedz kopējo koksnes krāju {sk(akts.kraja)} m³.")
    if akts.procenti_skaitlos:
        d.bridinajums("Sortimentu % aktā ievadīti kā skaitļi (piem. 55, nevis 55 %) — nolasīti kā procenti.")

    # 2. sugu apjomi = cirtes "Kopā"
    for v in akts.paredzetas:
        c = akts.cirtes[v]
        if c.akta_kopa is not None and abs(c.apjoms - c.akta_kopa) > PIELAIDE_M3:
            P["sugas"].kluda(f"Sugu apjomu summa {sk(c.apjoms)} m³, aktā „Kopā” {sk(c.akta_kopa)} m³ "
                             f"(starpība {sk(c.apjoms - c.akta_kopa)} m³).", CIRTES_NOSAUKUMI[v])

    # 3. visas cirtes = kopējais cērtamais apjoms
    if akts.certamais_akta is None:
        P["cirtes"].bridinajums("Aktā nav norādīts „Kopā cērtamais apjoms, m3” — nav ar ko salīdzināt.")
    elif abs(akts.certamais - akts.certamais_akta) > PIELAIDE_M3:
        P["cirtes"].kluda(f"Ciršu apjomu summa {sk(akts.certamais)} m³, aktā kopā {sk(akts.certamais_akta)} m³ "
                          f"(starpība {sk(akts.certamais - akts.certamais_akta)} m³).")

    # 4.–5. sortimentu % un m³
    for v in akts.paredzetas:
        c, vieta = akts.cirtes[v], CIRTES_NOSAUKUMI[v]
        lapa = CIRTES_LAPAS[v]
        for s in SUGAS:
            apj, summa = c.apjomi.get(s, 0.0), c.ipatsvaru_summa(s)
            if apj <= 0:
                if summa > 0:
                    P["proc"].bridinajums(f"{s}: norādīti sortimentu % ({proc(summa)}), bet nav apjoma.", vieta)
                continue
            if summa <= 0:
                P["proc"].kluda(f"{s} ({sk(apj)} m³): aktā nav norādīts sortimentu sadalījums — ieņēmumi netiek "
                                f"aprēķināti. Ievadi % gala vērtējuma lapā {lapa}.", vieta)
                P["m3"].kluda(f"{s}: sortimentu apjoms 0,00 m³ no {sk(apj)} m³.", vieta)
                continue
            if abs(summa - 1) > PIELAIDE_PROC:
                P["proc"].kluda(f"{s}: sortimentu summa {proc(summa)} (jābūt 100 %). Procenti nav laboti.", vieta)
                P["m3"].kluda(f"{s}: sortimentu apjoms {sk(apj * summa)} m³ no {sk(apj)} m³.", vieta)
                continue
            # akta paša aprēķinātie m³ — vai visi % ir ieskaitīti?
            rindas = c.akta_rindas.get(s, [])
            bez_m3 = [r for r in rindas if r.m3_akta is None]
            akta_m3 = sum(r.m3_akta or 0 for r in rindas)
            if bez_m3:
                nos = ", ".join(f"„{r.etikete}” {proc(r.ipatsvars)}" for r in bez_m3)
                P["m3"].bridinajums(f"{s}: aktā sortimentam {nos} nav aprēķināts m³ (akta summa {sk(akta_m3)} m³ "
                                    f"no {sk(apj)} m³). Gala vērtējumā ieskaitīti visi norādītie %.", vieta)
            elif rindas and abs(akta_m3 - apj) > PIELAIDE_M3:
                P["m3"].bridinajums(f"{s}: akta sortimentu m³ summa {sk(akta_m3)} m³ ≠ {sk(apj)} m³.", vieta)

    # 6. platība
    if akts.platiba is None:
        P["platiba"].kluda("Nav īpašuma kopplatības — nevar pārbaudīt (un aprēķināt zemes vērtību).")
    elif akts.cirsu_platiba > akts.platiba + 1e-6:
        P["platiba"].kluda(f"Ciršu un apauguma platība {sk(akts.cirsu_platiba)} ha pārsniedz īpašuma kopplatību "
                           f"{sk(akts.platiba)} ha.")

    parbaudit_cenas(P, akts, cenas)
    return P


def parbaudit_cenas(P: Parbaudes, akts: Akts, cenas: Cenas) -> None:
    """Sortiments ar apjomu, bet cena 0 €/m³ — ieņēmumi par to būs 0 (cenas var mainīt, tāpēc atsevišķi)."""
    pc = P["cenas"]
    pc.pazinojumi.clear()
    for v in akts.paredzetas:
        c = akts.cirtes[v]
        for s in SUGAS:
            apj = c.apjomi.get(s, 0.0)
            for k in SORTIMENTI:
                ip = c.ipatsvari.get(s, {}).get(k, 0.0)
                if apj and ip and not cenas.cenas[s][k]:
                    pc.bridinajums(f"{s}: {SORT_NOSAUKUMI[k].lower()} {proc(ip)} ({sk(apj * ip)} m³), bet cena "
                                   f"0 €/m³ — ieņēmumi par šo sortimentu 0 €.", CIRTES_NOSAUKUMI[v])
