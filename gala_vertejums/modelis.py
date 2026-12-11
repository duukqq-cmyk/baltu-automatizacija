"""Gala vērtējuma kopīgie jēdzieni: koku sugas, sortimentu grupas, cirtes veidi, standarta cenas.

Metodika — pēc SIA "Baltu Koks" prasībām (I. Salinieks, 2026. g. decembris):
  sortimenta apjoms = sugas apjoms × īpatsvars;  ieņēmumi = sortimenta apjoms × cena;
  izstrāde / transports = sugas apjoms × €/m³;    vērtība uz celma = ieņēmumi − izstrāde − transports;
  koksnes pirkuma cena = vērtība uz celma × (1 − peļņas norma);
  gala pirkuma cena = koksnes pirkuma cena + platība × zemes cena − papildu izmaksas.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

# ---------------------------------------------------------------- koku sugas (aprēķina kolonnas)

SUGAS: tuple[str, ...] = ("P", "E", "B", "M", "A", "Ba", "Oz/Os", "Citi")
SUGU_NOSAUKUMI = {
    "P": "priede", "E": "egle", "B": "bērzs", "M": "melnalksnis", "A": "apse", "Ba": "baltalksnis",
    "Oz/Os": "ozols, osis", "Citi": "pārējās sugas",
}
# Apsekošanas akta kolonnu virsraksti -> suga
AKTA_SUGAS = {"p": "P", "e": "E", "b": "B", "ma": "M", "m": "M", "a": "A", "ba": "Ba", "oz/os": "Oz/Os",
              "oz": "Oz/Os", "os": "Oz/Os", "citi": "Citi"}

# ---------------------------------------------------------------- sortimentu grupas

SORTIMENTI: tuple[str, ...] = ("zag", "gul", "sik", "tara", "pm", "malka")
SORT_NOSAUKUMI = {
    "zag": "Zāģbaļķis/finieris", "gul": "Gulšņi", "sik": "Sīkbaļķis", "tara": "Tara", "pm": "Papīrmalka",
    "malka": "Malka",
}


def _norm(t) -> str:
    """'Finieris A ,%' -> 'finieris a';  'A klase, % ' -> 'a klase'."""
    t = re.sub(r"[%:,]", " ", str(t or "")).lower()
    return re.sub(r"\s+", " ", t).strip()


# Apsekošanas aktā norādītie sortimenti -> gala vērtējuma grupa (prasību 4. punkts)
AKTA_SORTIMENTI = {
    "a klase": "zag", "finieris a": "zag", "finieris b": "zag", "finieris c": "zag", "zb": "zag",
    "gulsnis": "gul", "gulšņi": "gul",
    "sb": "sik",
    "tara": "tara",
    "pm": "pm",
    "kamīnmalka": "malka", "malka": "malka",
}


def akta_sortiments(etikete) -> str | None:
    return AKTA_SORTIMENTI.get(_norm(etikete))


# ---------------------------------------------------------------- cirtes veidi

CIRTES: tuple[str, ...] = ("kail", "kops", "izl", "apaug")
CIRTES_NOSAUKUMI = {"kail": "Kailcirte", "kops": "Kopšanas cirte", "izl": "Izlases cirte", "apaug": "Apaugums"}
CIRTES_LAPAS = {"kail": "Kailcirtes", "kops": "Kopšanas", "izl": "Izlases", "apaug": "Apaugums"}


def akta_cirte(virsraksts) -> str | None:
    """Akta bloka virsraksts ('Kailcirte ', 'Kopšanas cirte', …) -> cirtes veids."""
    t = _norm(virsraksts)
    for atsl, prefikss in (("kail", "kailcirt"), ("kops", "kopšan"), ("izl", "izlas"), ("apaug", "apaugum")):
        if t.startswith(prefikss):
            return atsl
    return None


# ---------------------------------------------------------------- standarta cenas un izmaksas (€/m³)

_STANDARTA = {   # suga: (zāģ./fin., gulšņi, sīkbaļķis, tara, papīrmalka, malka, izstrāde)
    "P": (110, 79, 80, 65, 55, 40, 16),
    "E": (115, 89, 80, 70, 55, 40, 16),
    "B": (110, 0, 70, 70, 55, 40, 17),
    "M": (70, 0, 60, 60, 40, 40, 16),
    "A": (80, 0, 60, 60, 40, 37, 18),
    "Ba": (55, 0, 55, 55, 40, 40, 18),
    "Oz/Os": (100, 0, 50, 50, 36, 36, 19),
    "Citi": (0, 0, 0, 0, 0, 35, 22),
}
STANDARTA_TRANSPORTS = 8.0      # kokvedējs, €/m³
STANDARTA_PELNA = 0.15          # no koksnes vērtības uz celma


@dataclass
class Cenas:
    """Sortimentu realizācijas cenas, izstrādes un transportēšanas izmaksas pa sugām (€/m³) + peļņas norma."""
    cenas: dict[str, dict[str, float]] = field(default_factory=lambda: {
        s: dict(zip(SORTIMENTI, map(float, v[:6]))) for s, v in _STANDARTA.items()})
    izstrade: dict[str, float] = field(default_factory=lambda: {s: float(v[6]) for s, v in _STANDARTA.items()})
    transports: dict[str, float] = field(default_factory=lambda: {s: STANDARTA_TRANSPORTS for s in SUGAS})
    pelnas_norma: float = STANDARTA_PELNA

    def uz_json(self) -> dict:
        return {"cenas": self.cenas, "izstrade": self.izstrade, "transports": self.transports,
                "pelnas_norma": self.pelnas_norma}

    @classmethod
    def no_json(cls, d: dict | None) -> "Cenas":
        c = cls()
        d = d or {}
        for s in SUGAS:
            for k in SORTIMENTI:
                v = ((d.get("cenas") or {}).get(s) or {}).get(k)
                if v is not None:
                    c.cenas[s][k] = float(v)
            for nos in ("izstrade", "transports"):
                v = (d.get(nos) or {}).get(s)
                if v is not None:
                    getattr(c, nos)[s] = float(v)
        if d.get("pelnas_norma") is not None:
            c.pelnas_norma = float(d["pelnas_norma"])
        return c


@dataclass
class Parametri:
    """Vērtējuma parametri, ko lietotājs var ievadīt pirms faila sagatavošanas (Excel tos var mainīt arī vēlāk)."""
    pelnas_norma: float = STANDARTA_PELNA
    zemes_cena_ha: float = 0.0
    papildu_izmaksas: float = 0.0
