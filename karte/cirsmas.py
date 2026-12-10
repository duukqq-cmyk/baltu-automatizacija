"""Kartē iezīmētās cirsmas -> rediģējamas rindas -> aprēķins.

Rinda = viena kartē iezīmēta laukuma daļa vienā nogabalā (laukums, kas pārklāj vairākus
nogabalus, dod vairākas rindas). Laukums, kas nav uz neviena zināma nogabala (piem.,
apaugums lauksaimniecības zemē), ir viena rinda bez nogabala datiem — tos ievada lietotājs.
Platība seko uzzīmētajam: laukuma malas ārpus nogabaliem un sīkas pārklāšanās ar kaimiņu
nogabalu tiek pieskaitītas laukuma lielākajai daļai, tāpēc rindu platību summa = uzzīmētais.

Rindas dati — no VMD (Meža valsts reģistrs) vai inventarizācijas PDF; lietotājs var labot
numuru, platību, meža tipu, formulu, augstumu, caurmēru, šķērslaukumu un krāju (m³/ha).
Cirtes veids = laukuma statuss kartē (tabulā mainot, mainās arī krāsa kartē).
Aprēķins — tie paši moduļi kā Meža inventarizācijā (labojumi -> rules -> sortiment).
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field

from cirsma.cirtes import (
    APAUGUMS, IZLASES, KAILCIRTE, KAILCIRTE_CAURM, KOPSANA, MEZA_TIPU_GRUPAS, NOKLUSEJUMA_NOTEIKUMI,
    Noteikumi,
)
from cirsma.labojumi import Labojums, nogabala_atslega, novertet_ar_labojumiem, piemerot_labojumu
from cirsma.parser import Inventarizacija, Nogabals
from cirsma.rules import Vertejums
from cirsma.sortiment import FinansuRezultats, aprekinat, vertejuma_apjoms

from .geometrija import ir_laukums, lks_geometrija

# Kartes laukuma statuss -> cirtes veids aprēķinā (secība = tabulas izvēlne)
CIRTES_STATUSI: dict[str, str] = {
    "Kailcirte": KAILCIRTE, "Kailcirte pēc caurmēra": KAILCIRTE_CAURM, "Kopšanas cirte": KOPSANA,
    "Izlases cirte": IZLASES, "Apaugums": APAUGUMS,
}
VEIDS_STATUSS = {v: k for k, v in CIRTES_STATUSI.items()}
KAILCIRTES_STATUSI = ("Kailcirte", "Kailcirte pēc caurmēra")

MIN_DALA_HA = 0.01        # mazāka pārklāšanās ar nogabalu ir zīmēšanas neprecizitāte ...
MIN_DALA_NOG = 0.02       # ... ja tā ir < 2 % no nogabala
MIN_DALA_LAUK = 0.10      #     un < 10 % no uzzīmētā laukuma

# Lietotāja labojamie lauki (tabulas kolonnas) -> Labojums lauks
LABOJAMIE = ("nr", "platiba_ha", "meza_tips", "formula", "vid_augstums", "vid_caurmers",
             "skerslaukums", "kraja_m3_ha")
MEZA_TIPI = [nos for nos, _ in MEZA_TIPU_GRUPAS.values()]
_KODS_UZ_NOSAUKUMU = {k.lower(): nos for k, (nos, _) in MEZA_TIPU_GRUPAS.items()}


def meza_tipa_nosaukums(tips: str | None) -> str | None:
    """'Dm' -> 'Damaksnis'; nosaukums paliek; nezināms — kā ir."""
    if not tips:
        return None
    t = " ".join(str(tips).split())
    return _KODS_UZ_NOSAUKUMU.get(t.lower(), t)


def ir_cirtes_laukums(o: dict) -> bool:
    return o.get("statuss") in CIRTES_STATUSI and ir_laukums(o)


def nozimiga_dala(ha: float, nog_ha: float, lauk_ha: float) -> bool:
    """Vai laukuma daļa nogabalā ir īsta cirsmas daļa (nevis malas pārklāšanās)."""
    return ha >= MIN_DALA_HA and (ha >= MIN_DALA_NOG * nog_ha or ha >= MIN_DALA_LAUK * lauk_ha)


@dataclass
class KartesRinda:
    atslega: str                  # "<objekta id>|<nogabals>" — stabila labojumiem
    obj_id: str
    obj_nosaukums: str
    apz: str | None               # nogabala apzīmējums (None — laukums nav uz zināma nogabala)
    statuss: str
    platiba_kartes: float         # ha (LKS-92), daļa no uzzīmētā laukuma
    bazes: Nogabals | None        # nogabala dati (VMD/PDF)
    arpus_ha: float = 0.0         # pieskaitītā platība ārpus nogabala (malas, kaimiņu nogabalu sīkas daļas)

    @property
    def veids(self) -> str:
        return CIRTES_STATUSI[self.statuss]


def kartes_rindas(objekti: list[dict], inv: Inventarizacija | None,
                  nogabalu_robezas: dict[str, dict] | None) -> list[KartesRinda]:
    """Kartes cirtes laukumi -> rindas (laukums × nogabals)."""
    pec_apz = {n.apzimejums: n for n in inv.nogabali} if inv else {}
    robezas = {k: lks_geometrija(g) for k, g in (nogabalu_robezas or {}).items() if k in pec_apz}
    rindas: list[KartesRinda] = []
    for o in objekti:
        if not ir_cirtes_laukums(o):
            continue
        g = lks_geometrija(o["geometry"])
        kopa = g.area / 10_000
        dalas: dict[str, float] = {}
        if o.get("nogabals") in pec_apz:                    # manuāli piesaistīts nogabalam
            dalas = {o["nogabals"]: kopa}
        else:
            for apz, ng in robezas.items():
                if g.intersects(ng):
                    ha = g.intersection(ng).area / 10_000
                    if nozimiga_dala(ha, ng.area / 10_000, kopa):
                        dalas[apz] = ha
        if not dalas:
            rindas.append(KartesRinda(f"{o['id']}|-", o["id"], o["nosaukums"], None, o["statuss"],
                                      round(kopa, 4), None))
            continue
        atlikums = kopa - sum(dalas.values())
        lielaka = max(dalas, key=dalas.get)
        for apz, ha in dalas.items():
            papild = atlikums if (apz == lielaka and atlikums > 0) else 0.0
            rindas.append(KartesRinda(f"{o['id']}|{apz}", o["id"], o["nosaukums"], apz, o["statuss"],
                                      round(ha + papild, 4), pec_apz[apz], round(papild, 4)))
    return sorted(rindas, key=_kartosanas_atslega)


def _kartosanas_atslega(r: KartesRinda) -> tuple:
    """Pēc kvartāla un nogabala numura; laukumi bez nogabala — beigās pēc nosaukuma."""
    if r.bazes is None:
        return (1, 0, 0, r.obj_nosaukums)
    kv = r.bazes.kvartals or ""
    return (0, int(kv) if kv.isdigit() else 10**6, r.bazes.nr, r.obj_nosaukums)


def rindu_numuri(rindas: list[KartesRinda], inv: Inventarizacija | None,
                 labojumi: dict[str, dict] | None = None) -> dict[str, str]:
    """Rindas numurs tabulā un atskaitēs: nogabala nr. (ar kvartālu, ja to ir vairāki),
    laukumam bez nogabala — tā nosaukums; lietotāja ievadītais numurs ir noteicošais."""
    vairaki_kv = bool(inv and inv.vairaki_kvartali)
    bazes = {}
    for r in rindas:
        if r.apz:
            bazes[r.atslega] = r.apz if vairaki_kv else str(r.bazes.nr)
        else:
            bazes[r.atslega] = r.obj_nosaukums
    skaits: dict[str, int] = {}
    for b in bazes.values():
        skaits[b] = skaits.get(b, 0) + 1
    rez, nr = {}, {}
    for r in rindas:
        b = bazes[r.atslega]
        if skaits[b] > 1:
            nr[b] = nr.get(b, 0) + 1
            b = f"{b} ({nr[b]})"
        rez[r.atslega] = ((labojumi or {}).get(r.atslega, {}).get("nr") or b).strip()
    return rez


def _rindas_nogabals(r: KartesRinda, numurs: str) -> Nogabals:
    """Nogabala kopija ar kartes platību (krāja m³/ha × platība; sugas — kā proporcijas)."""
    if r.bazes is None:
        n = Nogabals(nr=0, platiba_ha=r.platiba_kartes, zemes_veids="Nav nogabala datu", avots="Karte")
    else:
        n = copy.deepcopy(r.bazes)
        n.platiba_ha = r.platiba_kartes
        n.kopeja_kraja_m3 = None              # inventarizācijas kopējā krāja — visam nogabalam
        n.kartes_dalas = None
        if n.kraja_m3_ha is None and n.sugu_kraja:
            n.kraja_m3_ha = round(sum(s.kraja_m3_ha or 0 for s in n.sugu_kraja), 1) or None
        for s in n.sugu_kraja:                # sugu krājas — tikai proporcijām (m³/ha × platība)
            s.kraja_m3 = None
    n.meza_tips = meza_tipa_nosaukums(n.meza_tips)
    n.nosaukums = numurs
    return n


def rindas_labojums(r: KartesRinda, lab: dict | None) -> Labojums:
    """Lietotāja labojumi + cirtes veids no laukuma statusa."""
    lab = lab or {}
    return Labojums(cirtes_veids=r.veids, **{k: lab.get(k) for k in LABOJAMIE if k != "nr"})


@dataclass
class KartesAprekins:
    rindas: list[KartesRinda]
    numuri: dict[str, str]
    nogabali: list[Nogabals]                  # rindu nogabali pēc labojumiem (tabulai)
    vertejumi: dict[str, Vertejums]           # atslēga -> vērtējums (rindām ar datiem)
    fin: FinansuRezultats
    inv: Inventarizacija                      # rindu "inventarizācija" atskaitēm
    apjomi: dict[str, float] = field(default_factory=dict)
    piezimes: dict[str, list[str]] = field(default_factory=dict)

    @property
    def vertejumu_saraksts(self) -> list[Vertejums]:
        return [self.vertejumi[r.atslega] for r in self.rindas if r.atslega in self.vertejumi]

    def pa_cirtes_veidiem(self) -> list[dict]:
        """[{statuss, nogabali, platiba, m3}] statusu secībā (tikai esošie).

        m³ — no finanšu aprēķina (tas pats noapaļojums kā kopsummā)."""
        rez = []
        for statuss, veids in CIRTES_STATUSI.items():
            rr = [r for r in self.rindas if r.statuss == statuss]
            if not rr:
                continue
            m3 = (self.fin.pa_veidiem.get(veids) or {}).get("m3")
            rez.append({"statuss": statuss,
                        "nogabali": [self.numuri[r.atslega] for r in rr],
                        "platiba": round(sum(n.platiba_ha for r, n in zip(self.rindas, self.nogabali)
                                             if r.statuss == statuss), 2),
                        "m3": m3 if m3 is not None else round(sum(self.apjomi.get(r.atslega, 0.0) for r in rr), 2)})
        return rez


def aprekinat_kartes(rindas: list[KartesRinda], labojumi: dict[str, dict] | None,
                     inv: Inventarizacija | None, nt: Noteikumi = NOKLUSEJUMA_NOTEIKUMI,
                     **aprekina_parametri) -> KartesAprekins:
    """Rindas + labojumi -> vērtējumi un finanses (kailcirtes nesadala — seko uzzīmētajam)."""
    labojumi = labojumi or {}
    numuri = rindu_numuri(rindas, inv, labojumi)
    nogabali, lab = [], {}
    for i, r in enumerate(rindas):
        nogabali.append(_rindas_nogabals(r, numuri[r.atslega]))
        lab[nogabala_atslega(i)] = rindas_labojums(r, labojumi.get(r.atslega))
    vert = novertet_ar_labojumiem(nogabali, lab, nt, dalit_kailcirti=False)
    pec_idx = {v.indekss: v for v in vert}
    fin = aprekinat(vert, **aprekina_parametri)
    vertejumi, apjomi, piezimes, laboti = {}, {}, {}, []
    for i, r in enumerate(rindas):
        v = pec_idx.get(i)
        n = v.nogabals if v else piemerot_labojumu(nogabali[i], lab[nogabala_atslega(i)])
        laboti.append(n)
        p: list[str] = []
        if v is None:
            p.append("⚠ Nav audzes datu — ievadi formulu un krāju (vai G un H)")
        else:
            vertejumi[r.atslega] = v
            apjomi[r.atslega] = round(vertejuma_apjoms(v)[0], 2)
            p += [b for b in v.bridinajumi if not b.startswith("✎ Manuāli labots: cirtes veids")]
            if v.cirtams and not n.kraja_m3_ha and v.cirtes_veids not in (KOPSANA, IZLASES):
                p.append("⚠ Nav krājas (m³/ha) — ievadi krāju vai šķērslaukumu un augstumu")
        if r.arpus_ha >= 0.01:
            p.append(f"ℹ {r.arpus_ha:.2f} ha no laukuma ir ārpus nogabala robežām — pieskaitīti šim nogabalam")
        if p:
            piezimes[r.atslega] = p
    inv_r = Inventarizacija(zemes_vieniba=inv.zemes_vieniba if inv else None,
                            ipasums=inv.ipasums if inv else None, nogabali=laboti,
                            avots=inv.avots if inv else "Karte")
    return KartesAprekins(rindas, numuri, laboti, vertejumi, fin, inv_r, apjomi, piezimes)
