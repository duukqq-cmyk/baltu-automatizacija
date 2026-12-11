"""Apsekošanas akta piezīmes un riski (prasību 7. punkts).

Katram rādītājam: vērtība no akta + vai tas ir risks (var palielināt izstrādes izmaksas, samazināt
realizējamo apjomu vai ierobežot saimniecisko darbību) + ko pārskatīt. Standarta izmaksas netiek mainītas.

Brīvā teksta komentāros riska pazīmes meklē pēc vārdu saknēm (mitr…, rises, trup…, bebr…); atrastie vārdi
tiek parādīti, lai cilvēks var izvērtēt kontekstu. Noliegums tieši pirms vārda ("nav mitrs") netiek skaitīts.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .akts import Akts
from .parbaudes import sk

ATTALUMS_RISKS_M = 500          # pievešanas attālums, virs kura palielinās pievešanas izmaksas

SAKNES = {
    "mitrums": ("mitr", "pārmitr", "slapj", "zem ūdens", "applūd", "pārplūst", "purv", "mīkst", "rises", "ieplak",
                "staignāj", "dumbr"),
    "reljefs": ("kalnain", "grav", "nogāz", "paugur"),
    "pievesana": ("sarežģīt", "grūt"),
    "piekluve": ("apgriešan", "caurbraucam", "aizaug", "servitūt", "pāri liz", "pa liz", "caur liz", "nav ceļ"),
    "sezona": ("sausā laikā", "sasal", "tikai ziemā"),
    "bebri": ("bebr", "applūd", "dambi", "pārplūst", "zem ūdens"),
    "kvalitate": ("trup", "deguš", "izliek", "līk", "kvalitāte slikt", "slikta kvalitāt", "bruk", "vējgāz",
                  "vējlauz", "kaltuš", "piepe", "mizgrauz", "bojāt"),
    "infrastruktura": ("elektrolīn", "metāl", "gāzes vad", "sociāli jūtīg"),
}
_NOLIEGUMI = {"nav", "bez", "ne", "nē", "nekur"}
_AR_NAKAMO = ("sarežģīt", "grūt")       # parāda kopā ar nākamo vārdu: "sarežģīta pievešana"


@dataclass
class Apstaklis:
    raditajs: str
    vertiba: str
    risks: bool = False
    ietekme: str = ""       # kāpēc risks un ko pārskatīt


def atrast(teksts: str, grupa: str) -> list[str]:
    """Teksta vārdi/frāzes, kas atbilst grupas saknēm (secībā, bez atkārtojumiem)."""
    t = teksts or ""
    atrasti: list[tuple[int, str, str]] = []
    for sakne in SAKNES[grupa]:
        nakamais = r"(?:\s+\w+)?" if sakne in _AR_NAKAMO else ""
        for m in re.finditer(r"(?<!\w)" + re.escape(sakne) + r"\w*" + nakamais, t, flags=re.IGNORECASE):
            pirms = re.findall(r"\w+", t[max(0, m.start() - 12):m.start()].lower())
            if pirms and pirms[-1] in _NOLIEGUMI:
                continue
            v = m.group(0)
            atrasti.append((m.start(), sakne, v if v.isupper() or re.search(r"\b[A-ZĀČĒĢĪĶĻŅŠŪŽ]{2,}\b", v)
                            else v.lower()))
    redz, rez = set(), []
    for _, sakne, v in sorted(atrasti):          # viens vārds katrai saknei: "mitras", nevis "mitras, mitra, mitrs"
        if sakne not in redz and v.lower() not in {x.lower() for x in rez}:
            redz.add(sakne)
            rez.append(v)
    return rez


def _teikumi(teksts: str, saknes: tuple[str, ...]) -> list[str]:
    """Teikuma daļas (līdz komatam / punktam), kurās minēta kāda no saknēm: "Reljefs līdzens"."""
    dalas = [t.strip(" .") for t in re.split(r"[.!?;,]\s*", teksts or "")]
    return [t for t in dalas if t and any(re.search(r"(?<!\w)" + s, t, re.IGNORECASE) for s in saknes)]


def _ar(vertiba: str, vardi: list[str]) -> str:
    return vertiba + (f" · komentārā: {', '.join(vardi)}" if vardi else "")


def novertet(akts: Akts) -> list[Apstaklis]:
    ap = akts.apstakli
    kom = " ".join(filter(None, [akts.komentari.get("pievesana"), akts.komentari.get("visparigi")]))
    kom_piev = akts.komentari.get("pievesana") or ""
    rez: list[Apstaklis] = []

    def pievienot(raditajs, vertiba, risks=False, ietekme=""):
        rez.append(Apstaklis(raditajs, vertiba or "Nav norādīts", bool(risks), ietekme if risks else ""))

    # 1. pievešanas attālums
    att = ap.get("pievesanas_attalums")
    pievienot("Pievešanas attālums", f"{sk(att, 0)} m" if att is not None else None,
              att is not None and att > ATTALUMS_RISKS_M,
              f"Attālums virs {ATTALUMS_RISKS_M} m — palielina pievešanas izmaksas. Pārskati izstrādes izmaksas.")

    # 2. ciršanas apstākļi (+ pamežs)
    cirs, pam = ap.get("cirsanas_apstakli"), ap.get("pamezs")
    v = " · ".join(filter(None, [cirs, f"pamežs: {pam}" if pam else None]))
    pievienot("Ciršanas apstākļi", v, cirs == "slikti" or pam == "biezs",
              "Sarežģīti ciršanas apstākļi vai biezs pamežs — palielina izstrādes izmaksas. Pārskati izstrādes izmaksas.")

    # 3. pievešanas apstākļi
    piev, vardi = ap.get("pievesanas_apstakli"), atrast(kom_piev, "pievesana")
    pievienot("Pievešanas apstākļi", _ar(piev or "Nav norādīts", vardi), piev == "slikti" or vardi,
              "Sarežģīta pievešana — palielina pievešanas izmaksas. Pārskati izstrādes izmaksas.")

    # 4. izstrādes sezonalitāte
    laiks, vardi = ap.get("izstrades_laiks"), atrast(kom, "sezona")
    pievienot("Izstrādes sezonalitāte", _ar(laiks or "Nav norādīts", vardi),
              (laiks and laiks != "viss gads") or vardi,
              "Izstrāde iespējama tikai noteiktā sezonā — ietekmē darbu laiku, var sadārdzināt izstrādi.")

    # 5. augsne un reljefs (aktā nav atsevišķa lauka — no komentāriem)
    teik = _teikumi(kom, ("reljef", "relfej", "augsn"))
    vardi = atrast(kom, "mitrums") + atrast(kom, "reljefs")
    v = "; ".join(teik[:2])
    if vardi:
        v = (v + " · " if v else "") + "pazīmes: " + ", ".join(dict.fromkeys(vardi))
    pievienot("Augsnes un reljefa raksturojums", v or "Komentāros nav norādīts", vardi,
              "Mitra vai mīksta augsne / sarežģīts reljefs — rises, ierobežota tehnika, var palielināt izstrādes "
              "un pievešanas izmaksas.")

    # 6. piekļuve īpašumam
    piek, vardi = ap.get("kokvedeja_piekluve"), atrast(kom, "piekluve")
    pievienot("Piekļuve īpašumam", _ar(f"kokvedējs {piek}" if piek else "Nav norādīts", vardi),
              piek in ("pie servitūta", "uz LIZ/bezseguma") or vardi,
              "Ierobežota kokvedēja piekļuve — var būt jāsaskaņo vai jāsakārto ceļš, iespējamas papildu izmaksas.")

    # 7. krautuve
    kr = ap.get("krautuve")
    pievienot("Krautuves izveides iespējas", kr, kr == "jāsaskaņo",
              "Krautuves vieta jāsaskaņo — iespējamas papildu izmaksas vai kavējumi.")

    # 8. robežas un kupicas
    rob, kup = ap.get("robezas"), ap.get("kupicas")
    v = " · ".join(filter(None, [f"robežas: {rob}" if rob else None, f"kupicas: {kup}" if kup else None]))
    pievienot("Robežu un kupicu stāvoklis", v, rob in ("nav", "jāatjauno") or kup in ("nav", "jāatjauno"),
              "Robežas vai kupicas jāatjauno — papildu sagatavošanas izmaksas (Kopsavilkums → Papildu izmaksas).")

    # 9. sagatavošanas darbi
    darbi = [f"{nos.lower()} {sk(d) + ' ' + vien if d is not None else ''}".strip()
             + (f" ({veids.lower()})" if veids else "") for nos, veids, d, vien in akts.sagatavosana]
    pievienot("Nepieciešamie sagatavošanas darbi", "; ".join(darbi) if darbi else "Nav norādīti", bool(darbi),
              "Sagatavošanas darbiem ir izmaksas — iekļauj tās Kopsavilkumā (Papildu izmaksas).")

    # 10. bebru applūdinājumi (komentāri, nogabalu apraksti, LIZ meliorācija)
    vardi = atrast(kom, "bebri")
    nog = [f"{n.nr}. nog.: {n.formula}" for n in akts.nogabali if atrast(n.formula, "bebri")]
    liz = [f"LIZ ({veids.lower()}): {mel}" for veids, _, mel in akts.liz if "bebr" in mel.lower()]
    v = "; ".join(filter(None, ["komentārā: " + ", ".join(vardi) if vardi else "", *nog, *liz]))
    pievienot("Bebru applūdinājumi", v or "Nav atzīmēti", bool(v),
              "Applūdušas platības — var ierobežot izstrādi un samazināt realizējamo apjomu.")

    # 11. aizsargjoslas (nogabalu tabula)
    aizs = [f"{n.nr}. nog.: {i}" for n in akts.nogabali for i in n.ierobezojumi
            if not i.startswith(("biotops", "kultūras piemineklis: piemineklis"))]
    pievienot("Aizsargjoslas", "; ".join(aizs) or "Nav atzīmētas", bool(aizs),
              "Aizsargjoslās cirtes ierobežotas — pārbaudi, vai cērtamais apjoms nav jāsamazina.")

    # 12. saimnieciskās darbības ierobežojumi
    ier = ap.get("ierobezojumi")
    ir_ier = bool(ier) and ier.strip().lower() not in ("nav", "-", "—")
    bio = [f"{n.nr}. nog.: {i}" for n in akts.nogabali for i in n.ierobezojumi
           if i.startswith(("biotops", "kultūras piemineklis: piemineklis"))]
    v = "; ".join(filter(None, [ier if ier else None, *bio]))
    pievienot("Saimnieciskās darbības ierobežojumi", v or "Nav norādīti", ir_ier or bio,
              "Ierobežojumi var aizliegt vai ierobežot plānoto cirti — pārbaudi atļauto apjomu pirms piedāvājuma.")

    # 13. citi komentāri un riski
    vardi = atrast(kom, "kvalitate") + atrast(kom, "infrastruktura")
    citi = []
    if (akts.taksacija or "").lower().startswith("jāpārtaisa"):
        citi.append(f"taksācija jāpārtaisa (inventarizācija {akts.inv_gads or '—'})")
    if vardi:
        citi.append("komentārā: " + ", ".join(vardi))
    pievienot("Citi apsekotāja komentāri un riski", "; ".join(citi) or "Skat. komentārus zemāk", bool(citi),
              "Koksnes kvalitāte vai neprecīza taksācija — var samazināt realizējamo apjomu vai zāģbaļķu iznākumu. "
              "Pārskati apjomus un sortimentu %.")
    return rez
