"""Gala vērtējuma aprēķins Python pusē — tā pati metodika, kas Excel formulās.

Lieto: (1) rezultātu priekšskatījumam lapā, (2) Excel formulu pārbaudei (excel.py salīdzina formulu
rezultātus ar šiem skaitļiem), (3) testiem. Skaitļi netiek noapaļoti — noapaļo tikai attēlojot.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .akts import Akts
from .modelis import CIRTES, SORTIMENTI, SUGAS, Cenas, Parametri


@dataclass
class SugasRez:
    apjoms: float
    sort_m3: dict[str, float]
    ienemumi: dict[str, float]
    izstrade: float
    transports: float

    @property
    def ienemumi_kopa(self) -> float:
        return sum(self.ienemumi.values())

    @property
    def vertiba(self) -> float:
        return self.ienemumi_kopa - self.izstrade - self.transports


@dataclass
class CirtesRez:
    veids: str
    platiba: float
    sugas: dict[str, SugasRez] = field(default_factory=dict)

    @property
    def apjoms(self) -> float:
        return sum(s.apjoms for s in self.sugas.values())

    @property
    def ienemumi(self) -> float:
        return sum(s.ienemumi_kopa for s in self.sugas.values())

    @property
    def izmaksas(self) -> float:
        return sum(s.izstrade + s.transports for s in self.sugas.values())

    @property
    def vertiba(self) -> float:
        return self.ienemumi - self.izmaksas

    @property
    def vertiba_m3(self) -> float:
        return self.vertiba / self.apjoms if self.apjoms else 0.0

    def sortimenti_m3(self) -> dict[str, float]:
        return {k: sum(s.sort_m3[k] for s in self.sugas.values()) for k in SORTIMENTI}


@dataclass
class Rezultats:
    cirtes: dict[str, CirtesRez]
    pelnas_norma: float
    platiba: float
    zemes_cena_ha: float
    papildu_izmaksas: float

    @property
    def apjoms(self) -> float:
        return sum(c.apjoms for c in self.cirtes.values())

    @property
    def ienemumi(self) -> float:
        return sum(c.ienemumi for c in self.cirtes.values())

    @property
    def izmaksas(self) -> float:
        return sum(c.izmaksas for c in self.cirtes.values())

    @property
    def vertiba(self) -> float:
        return sum(c.vertiba for c in self.cirtes.values())

    @property
    def vertiba_m3(self) -> float:
        return self.vertiba / self.apjoms if self.apjoms else 0.0

    @property
    def koksnes_cena(self) -> float:
        return self.vertiba * (1 - self.pelnas_norma)

    @property
    def koksnes_cena_m3(self) -> float:
        return self.koksnes_cena / self.apjoms if self.apjoms else 0.0

    @property
    def zemes_vertiba(self) -> float:
        return self.platiba * self.zemes_cena_ha

    @property
    def gala_cena(self) -> float:
        return self.koksnes_cena + self.zemes_vertiba - self.papildu_izmaksas


def aprekinat(akts: Akts, cenas: Cenas, parametri: Parametri) -> Rezultats:
    cirtes: dict[str, CirtesRez] = {}
    for v in CIRTES:
        c = akts.cirtes.get(v)
        if not c or not c.ir:
            continue
        cr = CirtesRez(veids=v, platiba=c.platiba or 0.0)
        for s in SUGAS:
            apj = c.apjomi.get(s, 0.0)
            ip = c.ipatsvari.get(s, {})
            m3 = {k: apj * ip.get(k, 0.0) for k in SORTIMENTI}
            cr.sugas[s] = SugasRez(
                apjoms=apj, sort_m3=m3,
                ienemumi={k: m3[k] * cenas.cenas[s][k] for k in SORTIMENTI},
                izstrade=apj * cenas.izstrade[s], transports=apj * cenas.transports[s])
        cirtes[v] = cr
    return Rezultats(cirtes=cirtes, pelnas_norma=parametri.pelnas_norma, platiba=akts.platiba or 0.0,
                     zemes_cena_ha=parametri.zemes_cena_ha, papildu_izmaksas=parametri.papildu_izmaksas)
