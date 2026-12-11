"""Cenrādis — viens cenu un normatīvu avots visām sadaļām.

Satur:
  * sortimentu cenas EUR/m³ pa sugām — vienādas visiem cirtes veidiem;
  * sortimentu iznākumu (%) divās grupās: galvenā cirte (kailcirte, kailcirte pēc caurmēra,
    izlases cirte) un kopšana (kopšanas cirte, apaugums) — tievākiem kokiem nav zāģbaļķu;
  * izdevumus EUR/m³ (vienādi visiem cirtes veidiem) un peļņas rezervi;
  * ciršanas noteikumus (max kailcirtes platības, šķērslaukuma sliekšņi);
  * cirsmas novērtējuma kolonnu kartējumu uz sortimentiem (resnā -> zāģbaļķi utt.).

Glabājas datubāzē kā JSON (atslēga "cenradis_varianti"), ar izmaiņu vēsturi. Vecais formāts
(atsevišķas matricas un izdevumi katram cirtes veidam) tiek nolasīts un pārveidots automātiski.
"""
from __future__ import annotations

import copy
from dataclasses import asdict, dataclass, field

from .cirtes import (
    APAUGUMS, CIRSANAS_VEIDI, IZLASES, KAILCIRTE, KAILCIRTE_CAURM, KOPSANA, Noteikumi,
)
from .sortiment import (
    CITI, NOKLUSEJUMA_IZDEVUMI, NOKLUSEJUMA_KOPSANAS_MATRICA, NOKLUSEJUMA_MATRICA,
    NOKLUSEJUMA_PELNAS_REZERVE,
)

ATSLEGA = "cenradis"
VEIDI = CIRSANAS_VEIDI

# Sortimentu iznākuma grupas: kurš cirtes veids lieto kuru iznākumu
GALVENA, KOPSANAS = "galvena", "kopsana"
IZNAKUMA_GRUPAS = {GALVENA: "Galvenā cirte", KOPSANAS: "Kopšana"}
VEIDA_GRUPA = {KAILCIRTE: GALVENA, KAILCIRTE_CAURM: GALVENA, IZLASES: GALVENA,
               KOPSANA: KOPSANAS, APAUGUMS: KOPSANAS}

# Cirsmas novērtējuma kolonnas (lietkoksnes daļas + malka)
NOV_KOLONNAS = {
    "ip_kval": "Īp. kvalitāte", "resna": "Resnā", "videja": "Vidējā", "tieva": "Tievā",
    "p_malka": "P. malka", "malka": "Malka",
}

NOKLUSEJUMA_KARTEJUMS: dict[str, dict[str, str]] = {
    "P": {"ip_kval": "A klase", "resna": "Zāģbaļķi", "videja": "Sīkbaļķi", "tieva": "Tara",
          "p_malka": "Papīrmalka", "malka": "Malka"},
    "E": {"ip_kval": "Zāģbaļķi", "resna": "Zāģbaļķi", "videja": "Sīkbaļķi", "tieva": "Tara",
          "p_malka": "Papīrmalka", "malka": "Malka"},
    "B": {"ip_kval": "Finieris A", "resna": "Finieris B", "videja": "Finieris C", "tieva": "Tara",
          "p_malka": "Papīrmalka", "malka": "Malka"},
    "A": {"ip_kval": "Zāģbaļķi", "resna": "Zāģbaļķi", "videja": "Tara", "tieva": "Tara",
          "p_malka": "Papīrmalka", "malka": "Malka"},
    "Ma": {"ip_kval": "Zāģbaļķi", "resna": "Zāģbaļķi", "videja": "Zāģbaļķi", "tieva": "Tara",
           "p_malka": "Tara", "malka": "Malka"},
    "Ba": {"ip_kval": "Tara", "resna": "Tara", "videja": "Tara", "tieva": "Tara",
           "p_malka": "Tara", "malka": "Malka"},
    "Oz/Os": {"ip_kval": "Zāģbaļķi", "resna": "Zāģbaļķi", "videja": "Tara", "tieva": "Tara",
              "p_malka": "Kamīnmalka", "malka": "Kamīnmalka"},
    CITI: {k: "Malka" for k in NOV_KOLONNAS},
}


def apvienot_matricas(galvena: dict, kopsana: dict) -> dict[str, dict[str, tuple[float, float, float]]]:
    """Divas matricas {kolonna: {sortiments: (cena, daļa)}} -> {kolonna: {sortiments: (cena, galv., kopš.)}}.

    Cena — no galvenās cirtes matricas (ja sortiments ir tikai kopšanā — no tās)."""
    rez: dict[str, dict[str, tuple[float, float, float]]] = {}
    for kol in list(dict.fromkeys([*galvena, *kopsana])):
        g, k = galvena.get(kol, {}), kopsana.get(kol, {})
        rez[kol] = {}
        for sort in list(dict.fromkeys([*g, *k])):
            cena = (g.get(sort) or k.get(sort))[0]
            rez[kol][sort] = (float(cena), float(g[sort][1]) if sort in g else 0.0,
                              float(k[sort][1]) if sort in k else 0.0)
    return rez


def _noklusejuma_sortimenti() -> dict[str, dict[str, tuple[float, float, float]]]:
    return apvienot_matricas(NOKLUSEJUMA_MATRICA, NOKLUSEJUMA_KOPSANAS_MATRICA)


def _sortimenti_no_json(d: dict) -> dict[str, dict[str, tuple[float, float, float]]]:
    return {kol: {s: (float(x[0]), float(x[1]), float(x[2])) for s, x in sort.items()}
            for kol, sort in d.items()}


def _sortimenti_no_veca(matricas: dict) -> dict[str, dict[str, tuple[float, float, float]]]:
    """Vecais formāts: {"kailcirte": {kol: {sort: [cena, daļa]}}, "kopsana": {...}, "izlases": {...}}."""
    def m(veids):
        return {k: {s: (float(x[0]), float(x[1])) for s, x in sort.items()}
                for k, sort in (matricas.get(veids) or {}).items()}
    galv = m(KAILCIRTE) or m(IZLASES) or copy.deepcopy(NOKLUSEJUMA_MATRICA)
    kops = m(KOPSANA) or copy.deepcopy(NOKLUSEJUMA_KOPSANAS_MATRICA)
    return apvienot_matricas(galv, kops)


def _izdevumi_no_json(d) -> dict[str, float]:
    """Jaunais formāts {pozīcija: EUR/m³}; vecais {cirtes veids: {pozīcija: EUR/m³}} -> kailcirtes."""
    if not d:
        return dict(NOKLUSEJUMA_IZDEVUMI)
    if all(isinstance(x, dict) for x in d.values()):
        vecie = d.get(KAILCIRTE) or next(iter(d.values()))
        return {p: float(x) for p, x in vecie.items()}
    return {p: float(x) for p, x in d.items()}


@dataclass
class Cenradis:
    # kolonna -> sortiments -> (cena EUR/m³, iznākums galvenajā cirtē, iznākums kopšanā)
    sortimenti: dict[str, dict[str, tuple[float, float, float]]] = field(
        default_factory=_noklusejuma_sortimenti)
    izdevumi: dict[str, float] = field(default_factory=lambda: dict(NOKLUSEJUMA_IZDEVUMI))
    pelnas_rezerve: float = NOKLUSEJUMA_PELNAS_REZERVE
    noteikumi: Noteikumi = field(default_factory=Noteikumi)
    kartejums: dict[str, dict[str, str]] = field(default_factory=lambda: copy.deepcopy(NOKLUSEJUMA_KARTEJUMS))

    # --- aprēķinu formā --------------------------------------------------------
    def matrica(self, grupa: str = GALVENA) -> dict[str, dict[str, tuple[float, float]]]:
        """{kolonna: {sortiments: (cena, daļa)}} vienai iznākuma grupai (tikai sortimenti ar daļu > 0)."""
        i = 1 if grupa == GALVENA else 2
        rez = {}
        for kol, sort in self.sortimenti.items():
            m = {s: (x[0], x[i]) for s, x in sort.items() if x[i] > 0}
            if m:
                rez[kol] = m
        return rez

    @property
    def matricas(self) -> dict[str, dict[str, dict[str, tuple[float, float]]]]:
        """Cirtes veids -> sortimentu matrica (aprēķinu modulim sortiment.aprekinat)."""
        grupas = {g: self.matrica(g) for g in IZNAKUMA_GRUPAS}
        return {v: grupas[VEIDA_GRUPA[v]] for v in VEIDI}

    def aprekina_parametri(self) -> dict:
        """Parametri sortiment.aprekinat(...): matricas, izdevumi un peļņas rezerve."""
        return {"matricas": self.matricas, "izdevumi_eur_m3": dict(self.izdevumi),
                "pelnas_rezerve": self.pelnas_rezerve}

    # --- JSON --------------------------------------------------------------
    def uz_json(self) -> dict:
        return {
            "versija": 2,
            "sortimenti": {k: {s: list(x) for s, x in sort.items()} for k, sort in self.sortimenti.items()},
            "izdevumi": dict(self.izdevumi),
            "pelnas_rezerve": self.pelnas_rezerve,
            "noteikumi": asdict(self.noteikumi),
            "kartejums": self.kartejums,
        }

    @classmethod
    def no_json(cls, d: dict | None) -> "Cenradis":
        c = cls()
        if not d:
            return c
        if d.get("sortimenti"):
            c.sortimenti = _sortimenti_no_json(d["sortimenti"])
        elif d.get("matricas"):                       # vecais formāts (pa cirtes veidiem)
            c.sortimenti = _sortimenti_no_veca(d["matricas"])
        if d.get("izdevumi"):
            c.izdevumi = _izdevumi_no_json(d["izdevumi"])
        if d.get("pelnas_rezerve") is not None:
            c.pelnas_rezerve = float(d["pelnas_rezerve"])
        if d.get("noteikumi"):
            zinami = set(Noteikumi.__dataclass_fields__)
            c.noteikumi = Noteikumi(**{k: v for k, v in d["noteikumi"].items() if k in zinami})
        for k, kart in (d.get("kartejums") or {}).items():
            c.kartejums[k] = dict(kart)
        return c

    # --- palīgi ------------------------------------------------------------
    def cena(self, kolonna: str, sortiments: str) -> float | None:
        x = self.sortimenti.get(kolonna, {}).get(sortiments)
        return x[0] if x else None

    def bridinajumi(self) -> list[str]:
        """Iznākuma summas ≠ 100 % u.c. konfigurācijas kļūdas."""
        k = []
        for kol, sort in self.sortimenti.items():
            for i, grupa in ((1, GALVENA), (2, KOPSANAS)):
                summa = sum(x[i] for x in sort.values())
                if sort and abs(summa - 1) > 0.001:
                    k.append(f"{kol} / {IZNAKUMA_GRUPAS[grupa]}: iznākuma summa {summa:.1%} (jābūt 100 %)")
        for kol, kart in self.kartejums.items():
            for lauks, sort in kart.items():
                if self.cena(kol, sort) is None:
                    k.append(f"Novērtējuma kartējums {kol} / {NOV_KOLONNAS.get(lauks, lauks)}: "
                             f"sortimentam '{sort}' nav cenas")
        return k


# ---------------------------------------------------------------------------
# Varianti: katrai cenrāža sadaļai (cilnei) vairāki nosaukti varianti, viens — noklusējums
# ---------------------------------------------------------------------------

ATSLEGA_VARIANTI = "cenradis_varianti"
SADALAS = ["sortimenti", "izdevumi", "kartejums", "noteikumi"]
SADALU_NOSAUKUMI = {
    "sortimenti": "Cenas un sortimenti", "izdevumi": "Izdevumi un peļņa",
    "kartejums": "Novērtējuma kartējums", "noteikumi": "Noteikumi",
}
PAMATA = "Pamata"


def sadalas_dati(c: Cenradis, sadala: str) -> dict:
    """Vienas sadaļas dati JSON formā."""
    j = c.uz_json()
    if sadala == "sortimenti":
        return {"sortimenti": j["sortimenti"]}
    if sadala == "izdevumi":
        return {"izdevumi": j["izdevumi"], "pelnas_rezerve": j["pelnas_rezerve"]}
    if sadala == "kartejums":
        return {"kartejums": j["kartejums"]}
    return {"noteikumi": j["noteikumi"]}


def ar_sadalu(c: Cenradis, sadala: str, dati: dict) -> Cenradis:
    """Atgriež cenrāža kopiju, kurā vienas sadaļas dati aizstāti."""
    j = copy.deepcopy(c.uz_json())
    if sadala == "sortimenti":
        j["sortimenti"] = dati["sortimenti"]
    elif sadala == "izdevumi":
        j["izdevumi"] = _izdevumi_no_json(dati["izdevumi"])
        j["pelnas_rezerve"] = dati["pelnas_rezerve"]
    elif sadala == "kartejums":
        j["kartejums"] = dati["kartejums"]
    else:
        j["noteikumi"] = dati["noteikumi"]
    return Cenradis.no_json(j)


def _variantu_migracija(sadalas: dict) -> dict:
    """Vecās cilnes (kailcirte / kopsana / izlases ar atsevišķām matricām, izdevumi pa cirtes
    veidiem) -> jaunās (sortimenti; izdevumi visiem cirtes veidiem). Variantu nosaukumi saglabājas."""
    sadalas = copy.deepcopy(sadalas)
    if "sortimenti" not in sadalas and KAILCIRTE in sadalas:
        kail, kops = sadalas[KAILCIRTE], sadalas.get(KOPSANA) or {}
        kops_var = kops.get("varianti") or {}
        kops_nokl = kops_var.get(kops.get("noklusejums")) or next(iter(kops_var.values()), None)
        varianti = {}
        for nos, d in (kail.get("varianti") or {}).items():
            kops_d = kops_var.get(nos) or kops_nokl
            matricas = {KAILCIRTE: d.get("matrica") or {}}
            if kops_d:
                matricas[KOPSANA] = kops_d.get("matrica") or {}
            varianti[nos] = {"sortimenti": {k: {s: list(x) for s, x in sort.items()}
                                            for k, sort in _sortimenti_no_veca(matricas).items()}}
        if varianti:
            nokl = kail.get("noklusejums") if kail.get("noklusejums") in varianti else next(iter(varianti))
            sadalas["sortimenti"] = {"noklusejums": nokl, "varianti": varianti}
    for s in (KAILCIRTE, KOPSANA, IZLASES):
        sadalas.pop(s, None)
    izd = sadalas.get("izdevumi")
    if izd:
        for d in (izd.get("varianti") or {}).values():
            d["izdevumi"] = _izdevumi_no_json(d.get("izdevumi"))
    return sadalas


@dataclass
class CenrazaVarianti:
    """{sadaļa: {"noklusejums": nosaukums, "varianti": {nosaukums: sadaļas dati}}}"""
    sadalas: dict[str, dict] = field(default_factory=dict)

    @classmethod
    def no_cenradis(cls, c: Cenradis, nosaukums: str = PAMATA) -> "CenrazaVarianti":
        return cls({s: {"noklusejums": nosaukums, "varianti": {nosaukums: sadalas_dati(c, s)}}
                    for s in SADALAS})

    @classmethod
    def no_json(cls, d: dict | None) -> "CenrazaVarianti":
        v = cls.no_cenradis(Cenradis())
        for s, x in _variantu_migracija((d or {}).get("sadalas") or {}).items():
            if s in SADALAS and x.get("varianti"):
                nokl = x.get("noklusejums") if x.get("noklusejums") in x["varianti"] else next(iter(x["varianti"]))
                v.sadalas[s] = {"noklusejums": nokl, "varianti": dict(x["varianti"])}
        return v

    def uz_json(self) -> dict:
        return {"sadalas": copy.deepcopy(self.sadalas)}

    def nosaukumi(self, sadala: str) -> list[str]:
        return list(self.sadalas[sadala]["varianti"])

    def noklusejums(self, sadala: str) -> str:
        return self.sadalas[sadala]["noklusejums"]

    def noklusejuma_izvele(self) -> dict[str, str]:
        return {s: self.noklusejums(s) for s in SADALAS}

    def kompozicija(self, izvele: dict[str, str] | None = None) -> Cenradis:
        """Cenrādis no katras sadaļas izvēlētā (vai noklusējuma) varianta."""
        c = Cenradis()
        for s in SADALAS:
            nos = (izvele or {}).get(s)
            if nos not in self.sadalas[s]["varianti"]:
                nos = self.noklusejums(s)
            c = ar_sadalu(c, s, self.sadalas[s]["varianti"][nos])
        return c

    # --- darbības ar variantiem ------------------------------------------------
    def izveidot(self, sadala: str, nosaukums: str, no: str | None = None) -> None:
        nosaukums = nosaukums.strip()
        if not nosaukums:
            raise ValueError("Ievadi varianta nosaukumu")
        if nosaukums in self.sadalas[sadala]["varianti"]:
            raise ValueError(f"Variants '{nosaukums}' jau ir")
        avots = no if no in self.sadalas[sadala]["varianti"] else self.noklusejums(sadala)
        self.sadalas[sadala]["varianti"][nosaukums] = copy.deepcopy(self.sadalas[sadala]["varianti"][avots])

    def parsaukt(self, sadala: str, vecais: str, jaunais: str) -> None:
        jaunais = jaunais.strip()
        v = self.sadalas[sadala]["varianti"]
        if not jaunais or jaunais == vecais:
            return
        if jaunais in v:
            raise ValueError(f"Variants '{jaunais}' jau ir")
        self.sadalas[sadala]["varianti"] = {(jaunais if k == vecais else k): x for k, x in v.items()}
        if self.sadalas[sadala]["noklusejums"] == vecais:
            self.sadalas[sadala]["noklusejums"] = jaunais

    def dzest(self, sadala: str, nosaukums: str) -> None:
        if nosaukums == self.noklusejums(sadala):
            raise ValueError("Noklusējuma variantu nevar dzēst — vispirms iestati citu par noklusējumu")
        self.sadalas[sadala]["varianti"].pop(nosaukums, None)

    def iestatit_noklusejumu(self, sadala: str, nosaukums: str) -> None:
        if nosaukums in self.sadalas[sadala]["varianti"]:
            self.sadalas[sadala]["noklusejums"] = nosaukums

    def atjaunot_dati(self, sadala: str, nosaukums: str, dati: dict) -> None:
        self.sadalas[sadala]["varianti"][nosaukums] = copy.deepcopy(dati)
