"""Word līguma ģenerēšana no sagataves ar {{marķieriem}} (dati/ligumu_sagataves/*.docx).

Marķieri sagatavē (katrs savā rindkopā vai tabulas šūnā):
  {{galva_1}} … {{galva_3}}, {{puses_pardeveji}}, {{puses_pircejs}}, {{pielikuma_datums}}
  {{punkts:SADAĻA:0}}      — sadaļas pirmais punkts (pirms cirsmu tabulas)
  {{#punkti:SADAĻA}}       — prototips sadaļas punktiem (Word numerācija saglabājas)
  {{#apakspunkts}}         — prototips 2.2.1. tipa apakšpunktiem
  {{#turpinajums}}         — prototips punkta turpinājuma rindām (kontaktpersonas)
  {{?e}} / {{?p}}          — rindkopu atstāj tikai e-parakstam / klātienes parakstam
  {{#rinda:cirsmas}}, {{#rinda:akts}} — tabulas prototipa rinda; {{r.*}} / {{a.*}} šūnās
  {{#paraksti}}, {{#akts_rekviziti}} — vieta, kur ievieto ģenerētu tabulu
  {Pārdevējs} u.c.         — teksta lauki (sk. ligumu_gen/teksts.py)
"""
from __future__ import annotations

import copy
import io
import os
import re

import docx
import docx.enum.text
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Cm

from ligumu_gen import teksts as T
from ligumu_gen.modelis import LigumaDati, Sagatavots, kopejie_lauki

SAGATAVJU_MAPE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                              "dati", "ligumu_sagataves")
_XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"


# --- zema līmeņa palīgi -----------------------------------------------------------
def _p_teksts(p) -> str:
    return "".join(t.text or "" for t in p.iter(qn("w:t")))


def _bazes_rpr(p):
    """Pirmā teksta run formatējums bez treknraksta/izcēluma."""
    for r in p.iter(qn("w:r")):
        if r.find(qn("w:t")) is not None:
            rpr = r.find(qn("w:rPr"))
            if rpr is None:
                return None
            rpr = copy.deepcopy(rpr)
            for x in list(rpr):
                if x.tag in (qn("w:b"), qn("w:bCs"), qn("w:highlight")):
                    rpr.remove(x)
            return rpr
    return None


def _uzstadit(p, teksts: str, rpr=None) -> None:
    """Aizstāj rindkopas saturu ar tekstu (**treknraksts** atbalstīts), saglabājot pPr."""
    if rpr is None:
        rpr = _bazes_rpr(p)
    for ch in list(p):
        if ch.tag != qn("w:pPr"):
            p.remove(ch)
    for dala, trekns in T.treknraksts(teksts) or [("", False)]:
        r = p.makeelement(qn("w:r"), {})
        if rpr is not None:
            rp = copy.deepcopy(rpr)
            if trekns:
                rp.insert(0, rp.makeelement(qn("w:b"), {}))
            r.append(rp)
        elif trekns:
            rp = r.makeelement(qn("w:rPr"), {})
            rp.append(rp.makeelement(qn("w:b"), {}))
            r.append(rp)
        # tabulācijas zīmes kā w:tab
        for k, gab in enumerate(dala.split("\t")):
            if k:
                r.append(r.makeelement(qn("w:tab"), {}))
            if gab:
                t = r.makeelement(qn("w:t"), {})
                t.text = gab
                t.set(_XML_SPACE, "preserve")
                r.append(t)
        p.append(r)


def _visas_rindkopas(doc) -> list:
    return list(doc.element.body.iter(qn("w:p")))


def _atrast(doc, markieris: str) -> list:
    return [p for p in _visas_rindkopas(doc) if _p_teksts(p).strip().startswith(markieris)]


def _dzest(el) -> None:
    el.getparent().remove(el)


def _skaitlis(x) -> str:
    if x is None or x == "":
        return ""
    try:
        return f"{float(x):.2f}".replace(".", ",")
    except (TypeError, ValueError):
        return str(x)


OBLIGATIE_MARKIERI = ["{{puses_pardeveji}}", "{{puses_pircejs}}", "{{#apakspunkts}}", "{{#turpinajums}}",
                      "{{#paraksti}}"]


def parbaudit_sagatavi(sagatave: bytes, defin: dict) -> list[str]:
    """Kļūdas augšupielādētā Word sagatavē (trūkstošie marķieri). Tukšs saraksts — der."""
    try:
        doc = docx.Document(io.BytesIO(sagatave))
    except Exception as e:  # noqa: BLE001
        return [f"Fails nav nolasāms kā Word (.docx) dokuments: {e}"]
    teksts = "\n".join(_p_teksts(p) for p in _visas_rindkopas(doc))
    vajag = list(OBLIGATIE_MARKIERI)
    for s in defin["sadalas"]:
        vajag.append("{{#punkti:%s}}" % s["id"])
    vajag.append("{{punkts:%s:0}}" % defin["sadalas"][0]["id"])
    kludas = [f"Trūkst marķiera {m}" for m in vajag if m not in teksts]
    for m in ("{{#rinda:cirsmas}}",):
        if m not in teksts:
            kludas.append(f"Trūkst cirsmu tabulas marķiera {m}")
    return kludas


# --- galvenā funkcija ----------------------------------------------------------------
def generet_ligumu(defin: dict, dati: LigumaDati, rekv: dict, sag: Sagatavots,
                   sagatave: bytes | str | None = None) -> bytes:
    if sagatave is None:
        sagatave = os.path.join(SAGATAVJU_MAPE, defin["sagatave"])
    doc = docx.Document(io.BytesIO(sagatave) if isinstance(sagatave, bytes) else sagatave)
    lauki = kopejie_lauki(dati, rekv)
    dsk = dati.daudzskaitlis

    # galva
    if dati.e_paraksts:
        galva = ["Līguma parakstīšanas datums ir", "pēdējā pievienotā droša elektroniskā paraksta",
                 "laika zīmoga datums"]
    else:
        galva = [T.datums_garais(dati.datums), None, None]
    for i, t in enumerate(galva, 1):
        for p in _atrast(doc, f"{{{{galva_{i}}}}}"):
            _uzstadit(p, t) if t is not None else _dzest(p)

    vienkarsi = {"{{puses_pardeveji}}": sag.puses_pardeveji, "{{puses_pircejs}}": sag.puses_pircejs,
                 "{{pielikuma_datums}}": T.datums_garais(None if dati.e_paraksts else dati.datums)}
    for mk, t in vienkarsi.items():
        for p in _atrast(doc, mk):
            _uzstadit(p, t)

    # punkti
    proto_apaks = (_atrast(doc, "{{#apakspunkts}}") or [None])[0]
    proto_turp = (_atrast(doc, "{{#turpinajums}}") or [None])[0]
    for sid, punkti in sag.sadalas.items():
        pirmais = _atrast(doc, f"{{{{punkts:{sid}:0}}}}")
        cilpa = _atrast(doc, f"{{{{#punkti:{sid}}}}}")
        if not cilpa:
            continue
        proto = cilpa[0]
        atlikusie = list(punkti)
        if pirmais and atlikusie:
            _uzstadit(pirmais[0], atlikusie.pop(0).teksts)
        elif pirmais:
            _dzest(pirmais[0])
        for pk in atlikusie:
            jauna = copy.deepcopy(proto)
            _uzstadit(jauna, pk.teksts, _bazes_rpr(proto))
            proto.addprevious(jauna)
            for nr, t in pk.apakspunkti:
                if proto_apaks is None:
                    continue
                a = copy.deepcopy(proto_apaks)
                _uzstadit(a, f"**{nr}** {t}", _bazes_rpr(proto_apaks))
                proto.addprevious(a)
            for t in pk.turpinajumi:
                if proto_turp is None:
                    continue
                a = copy.deepcopy(proto_turp)
                _uzstadit(a, t, _bazes_rpr(proto_turp))
                proto.addprevious(a)
        _dzest(proto)
    for pr in (proto_apaks, proto_turp):
        if pr is not None and pr.getparent() is not None:
            _dzest(pr)

    # nosacītās rindkopas
    for p in _visas_rindkopas(doc):
        t = _p_teksts(p)
        if t.startswith("{{?e}}") or t.startswith("{{?p}}"):
            paturet = (t.startswith("{{?e}}") == dati.e_paraksts)
            if paturet:
                _uzstadit(p, t[6:])
            else:
                _dzest(p)

    # tabulas
    _rindu_cilpa(doc, "{{#rinda:cirsmas}}", [
        {"r.kadastrs": c.kadastrs, "r.kvartals": c.kvartals, "r.nogabals": c.nogabals,
         "r.cirte": c.cirte, "r.platiba": _skaitlis(c.platiba)} for c in dati.cirsmas], sapludinat=False)
    _rindu_cilpa(doc, "{{#rinda:akts}}", _akta_rindas(dati), sapludinat=True)
    _parakstu_tabula(doc, dati, rekv)
    _akta_rekvizitu_tabula(doc, dati, rekv)
    _pirma_pielikuma_atteli(doc, dati)

    # teksta lauki pārējās rindkopās ({Pārdevējs} pielikumā u.c.)
    for p in _visas_rindkopas(doc):
        t = _p_teksts(p)
        if "{" in t and "{{" not in t:
            _uzstadit(p, T.aizpildit(t, lauki, dsk))

    doc.core_properties.title = f"{defin['nosaukums']} — {dati.ipasuma_nosaukums or dati.kadastra_nr}"
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _akta_rindas(dati: LigumaDati) -> list[dict]:
    ipasums = (f"Ciršanas tiesību pārdošana īpašumā „{dati.ipasuma_nosaukums or T.TUKSS}” "
               f"{dati.novads or T.TUKSS} novads, {dati.pagasts or T.TUKSS} pagasts / kadastra apzīmējums "
               f"{', '.join(dict.fromkeys(c.kadastrs for c in dati.cirsmas if c.kadastrs)) or dati.kadastra_nr}/")
    apl = {a.nr: a for a in dati.apliecinajumi if a.nr}
    viens = next(iter(apl.values())) if len(apl) == 1 else None
    rindas = []
    for c in dati.cirsmas:
        a = apl.get(c.apliecinajums) or viens
        rindas.append({
            "a.ipasums": ipasums, "a.cirte": c.cirte, "a.kvartals": c.kvartals, "a.nogabals": c.nogabals,
            "a.platiba": _skaitlis(c.platiba),
            "a.apliecinajums": (f"Nr. {a.nr}, {T.datums_iss(a.datums)}" if a else ""),
            "a.derigs": T.datums_iss(a.derigs_lidz) if a and a.derigs_lidz else "",
        })
    return rindas


def _rindu_cilpa(doc, markieris: str, rindas: list[dict], sapludinat: bool) -> None:
    for tbl in doc.element.body.iter(qn("w:tbl")):
        for tr in list(tbl.iter(qn("w:tr"))):
            if markieris not in "".join(t.text or "" for t in tr.iter(qn("w:t"))):
                continue
            for i, vert in enumerate(rindas or [{}]):
                jauna = copy.deepcopy(tr)
                for p in jauna.iter(qn("w:p")):
                    t = _p_teksts(p)
                    if "{{" not in t:
                        continue
                    t = t.replace(markieris, "")
                    for k, v in vert.items():
                        t = t.replace("{{" + k + "}}", str(v or ""))
                    t = re.sub(r"\{\{[^}]*\}\}", "", t)
                    _uzstadit(p, t)
                if sapludinat and i > 0:   # pirmā kolonna sapludināta vertikāli
                    tc0 = jauna.findall(qn("w:tc"))[0]
                    tcpr = tc0.find(qn("w:tcPr"))
                    if tcpr is None:
                        tcpr = tc0.makeelement(qn("w:tcPr"), {})
                        tc0.insert(0, tcpr)
                    vm = tcpr.find(qn("w:vMerge"))
                    if vm is None:
                        vm = tcpr.makeelement(qn("w:vMerge"), {})
                        tcpr.append(vm)
                    vm.attrib.pop(qn("w:val"), None)
                    ps = tc0.findall(qn("w:p"))
                    for p in ps[1:]:
                        tc0.remove(p)
                    _uzstadit(ps[0], "")
                tr.addprevious(jauna)
            tbl.remove(tr)
            return


def _tabula_markiera_vieta(doc, markieris: str, rindkopas: tuple[list, list]) -> None:
    """Ievieto 2 kolonnu tabulu bez rāmjiem marķiera vietā. rindkopas: (kreisā, labā) — [(teksts, līdzinājums)]."""
    m = _atrast(doc, markieris)
    if not m:
        return
    marker = m[0]
    rpr = _bazes_rpr(marker)
    tbl = doc.add_table(rows=1, cols=2)
    tbl.autofit = True
    for cell, saturs in zip(tbl.rows[0].cells, rindkopas):
        cell.width = Cm(8.5)
        pirma = True
        for teksts in saturs:
            p = cell.paragraphs[0] if pirma else cell.add_paragraph()
            pirma = False
            p.paragraph_format.space_after = 0
            p.alignment = WD_ALIGN_PARAGRAPH.LEFT
            _uzstadit(p._p, teksts, rpr)
    marker.addprevious(tbl._tbl)
    _dzest(marker)


def _parakstu_tabula(doc, dati: LigumaDati, rekv: dict) -> None:
    kreisa: list[str] = []
    for p in dati.pardeveji:
        kreisa += ["**Pārdevējs:**", "", "", "_______________________________"]
        if p.juridiska:
            kreisa += [f"**{p.vards or ''} vārdā**",
                       f"{p.parstavja_amats or 'valdes loceklis'} {p.parstavis}".strip()]
        else:
            kreisa.append(p.vards or "")
            if p.parstavis:
                kreisa.append(f"pilnvarotā persona {p.parstavis}")
        kreisa.append("")
    parst = rekv.get("parstavji") or []
    idx = dati.parakstitaji or [dati.parstavis]
    laba: list[str] = []
    for i in idx:
        vards = parst[i].get("paraksta_vards", "") if 0 <= i < len(parst) else ""
        laba += ["**Pircējs:**", "", "", "_______________________________",
                 f"**{rekv.get('nosaukums', '')} vārdā**", f"**{vards}**", ""]
    _tabula_markiera_vieta(doc, "{{#paraksti}}", (kreisa, laba))


def _akta_rekvizitu_tabula(doc, dati: LigumaDati, rekv: dict) -> None:
    kreisa = ["**Pārdevējs:**" if not dati.daudzskaitlis else "**Pārdevēji:**", ""]
    for p in dati.pardeveji:
        ident = (f"reģ. Nr. {p.reg_nr}" if p.reg_nr else "") if p.juridiska else (
            f"p.k. {p.personas_kods}" if p.personas_kods else "")
        kreisa += [p.vards or "____________________", ident, p.adrese or "", ""]
    laba = ["**Pircējs:**", "", f"**{rekv.get('nosaukums', '')}**", f"Adrese: {rekv.get('adrese', '')}",
            f"Vien.reģ.Nr. {rekv.get('reg_nr', '')}", f"PVN kods: {rekv.get('pvn', '')}",
            "Norēķinu konts:", rekv.get("banka", "") or T.TUKSS, f"Konts Nr. {rekv.get('konts', '') or T.TUKSS}"]
    _tabula_markiera_vieta(doc, "{{#akts_rekviziti}}", (kreisa, laba))


def _pirma_pielikuma_atteli(doc, dati: LigumaDati) -> None:
    """Apliecinājumu PDF lapas kā attēli aiz virsraksta "1.pielikums"."""
    if not dati.pielikumi:
        return
    import base64

    from ligumu_gen.apliecinajums import lapu_atteli
    virsraksts = next((p for p in _visas_rindkopas(doc) if _p_teksts(p).strip().replace(" ", "") == "1.pielikums"),
                      None)
    if virsraksts is None:
        return
    pec = virsraksts
    atteli = []
    for pl in dati.pielikumi:
        try:
            atteli += lapu_atteli(base64.b64decode(pl["b64"]))
        except Exception:  # noqa: BLE001 — bojāts PDF netraucē līgumam
            continue
    for i, png in enumerate(atteli):
        par = doc.add_paragraph()
        par.alignment = WD_ALIGN_PARAGRAPH.CENTER
        if i:
            par.add_run().add_break(docx.enum.text.WD_BREAK.PAGE)
        par.add_run().add_picture(io.BytesIO(png), width=Cm(16))
        pec.addnext(par._p)
        pec = par._p
