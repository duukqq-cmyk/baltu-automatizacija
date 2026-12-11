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
    vajag = [m for m in OBLIGATIE_MARKIERI if m != "{{#turpinajums}}" or
             any(p.get("tips") == "kontakti" for sd in defin["sadalas"] for p in sd["punkti"])]
    for s in defin["sadalas"]:
        vajag.append("{{#punkti:%s}}" % s["id"])
    vajag.append("{{punkts:%s:0}}" % defin["sadalas"][0]["id"])
    kludas = [f"Trūkst marķiera {m}" for m in vajag if m not in teksts]
    for m in (() if defin.get("zeme") else ("{{#rinda:cirsmas}}",)):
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
        galva = [T.datums_garais(dati.datums, bool(defin.get("datums_lokativa"))), None, None]
    for i, t in enumerate(galva, 1):
        for p in _atrast(doc, f"{{{{galva_{i}}}}}"):
            _uzstadit(p, t) if t is not None else _dzest(p)

    pec_tabulas = T.aizpildit((defin.get("teksti") or {}).get("pec_tabulas", ""), lauki, dsk)
    for p in _atrast(doc, "{{pec_tabulas}}"):   # piezīme aiz cirsmu tabulas (tukša — rindkopu izņem)
        _uzstadit(p, pec_tabulas) if pec_tabulas.strip() else _dzest(p)
    vienkarsi = {"{{puses_pardeveji}}": sag.puses_pardeveji, "{{puses_pircejs}}": sag.puses_pircejs,
                 "{{pielikuma_datums}}": T.datums_garais(None if dati.e_paraksts else dati.datums)}
    for mk, t in vienkarsi.items():
        for p in _atrast(doc, mk):
            _uzstadit(p, t)

    # punkti
    proto_apaks = (_atrast(doc, "{{#apakspunkts}}") or [None])[0]
    proto_apaks_kopija = copy.deepcopy(proto_apaks) if proto_apaks is not None else None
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
            if pk.limenis == 2 and proto_apaks is not None:   # "3.1.1." — bez Word numerācijas
                jauna = copy.deepcopy(proto_apaks)
                _uzstadit(jauna, f"{pk.numurs} {pk.teksts}", _bazes_rpr(proto_apaks))
            else:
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
    if dati.taksacija and defin.get("taksacija"):   # taksāciju pārtaisīs — nogabalus līgumā nenorāda
        _nonemt_kolonnu(doc, "{{#rinda:cirsmas}}", "nogabal")
    if sag.ipasumu_bloki:
        _ipasumu_bloki(doc, sag, proto_apaks_kopija)
    else:
        _rindu_cilpa(doc, "{{#rinda:cirsmas}}", _cirsmu_rindas(dati.cirsmas), sapludinat=False)
    _rindu_cilpa(doc, "{{#rinda:akts}}", _akta_rindas(dati), sapludinat=True)
    _parakstu_tabula(doc, dati, rekv)
    _akta_rekvizitu_tabula(doc, dati, rekv)
    _pirma_pielikuma_atteli(doc, dati)

    # teksta lauki pārējās rindkopās ({Pārdevējs} pielikumā u.c.)
    for p in _visas_rindkopas(doc):
        t = _p_teksts(p)
        if "{" in t and "{{" not in t:
            _uzstadit(p, T.aizpildit(t, lauki, dsk))

    doc.core_properties.title = f"{defin['nosaukums']} — " + \
        ", ".join(ip.nosaukums or ip.kadastra_nr for ip in dati.ipasumi)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _nonemt_kolonnu(doc, markieris: str, virsraksta_dala: str) -> None:
    """Izņem tabulas kolonnu (pēc virsraksta teksta); tās platumu pievieno nākamajai kolonnai."""
    for tbl in doc.element.body.iter(qn("w:tbl")):
        if markieris not in "".join(t.text or "" for t in tbl.iter(qn("w:t"))):
            continue
        rindas = tbl.findall(qn("w:tr"))
        virsr = ["".join(t.text or "" for t in tc.iter(qn("w:t"))).lower() for tc in rindas[0].findall(qn("w:tc"))]
        idx = next((i for i, v in enumerate(virsr) if virsraksta_dala in v), None)
        if idx is None:
            return
        grid = tbl.find(qn("w:tblGrid"))
        cols = grid.findall(qn("w:gridCol")) if grid is not None else []
        if len(cols) == len(virsr) and idx + 1 < len(cols):
            w = int(cols[idx].get(qn("w:w"), 0)) + int(cols[idx + 1].get(qn("w:w"), 0))
            cols[idx + 1].set(qn("w:w"), str(w))
            grid.remove(cols[idx])
        for tr in rindas:
            tcs = tr.findall(qn("w:tc"))
            if len(tcs) == len(virsr):
                if idx + 1 < len(tcs):
                    tcw = tcs[idx + 1].find(f"{qn('w:tcPr')}/{qn('w:tcW')}")
                    tcw0 = tcs[idx].find(f"{qn('w:tcPr')}/{qn('w:tcW')}")
                    if tcw is not None and tcw0 is not None:
                        tcw.set(qn("w:w"), str(int(tcw.get(qn("w:w"), 0)) + int(tcw0.get(qn("w:w"), 0))))
                tr.remove(tcs[idx])
        return


def _cirsmu_rindas(cirsmas) -> list[dict]:
    return [{"r.kadastrs": c.kadastrs, "r.kvartals": c.kvartals, "r.nogabals": c.nogabals,
             "r.cirte": c.cirte, "r.platiba": _skaitlis(c.platiba)} for c in cirsmas]


def _tabula_ar(doc, markieris: str):
    for tbl in doc.element.body.iter(qn("w:tbl")):
        if markieris in "".join(t.text or "" for t in tbl.iter(qn("w:t"))):
            return tbl
    return None


def _ipasumu_bloki(doc, sag: Sagatavots, proto_apaks) -> None:
    """Vairāki īpašumi: katram — apraksta rindkopa, sava cirsmu tabula, "Turpmāk kopā – Cirsma Nr.j.";
    beigās kopsavilkums sagataves "turpmāk – Cirsma." rindkopas vietā."""
    tbl = _tabula_ar(doc, "{{#rinda:cirsmas}}")
    if tbl is None:
        return
    turpmak = tbl.getnext()
    while turpmak is not None and turpmak.tag == qn("w:p") and not _p_teksts(turpmak).strip():
        turpmak = turpmak.getnext()
    if turpmak is None or turpmak.tag != qn("w:p") or not _p_teksts(turpmak).strip().lower().startswith("turpmāk"):
        turpmak = None
    for b in sag.ipasumu_bloki:
        if proto_apaks is not None:
            a = copy.deepcopy(proto_apaks)
            _uzstadit(a, b.apraksts, _bazes_rpr(proto_apaks))
            tbl.addprevious(a)
        t = copy.deepcopy(tbl)
        _rindu_cilpa_tabula(t, "{{#rinda:cirsmas}}", _cirsmu_rindas(b.cirsmas), False)
        tbl.addprevious(t)
        if turpmak is not None:
            n = copy.deepcopy(turpmak)
            _uzstadit(n, b.nosleguma)
            tbl.addprevious(n)
    if turpmak is not None:
        for k in sag.kopsavilkums:
            n = copy.deepcopy(turpmak)
            _uzstadit(n, k)
            turpmak.addprevious(n)
        _dzest(turpmak)
    _dzest(tbl)


def _akta_rindas(dati: LigumaDati) -> list[dict]:
    apl = {a.nr: a for a in dati.apliecinajumi if a.nr}
    viens = next(iter(apl.values())) if len(apl) == 1 else None
    rindas = []
    for j, ip in enumerate(dati.ipasumi):
        ipasums = (f"Ciršanas tiesību pārdošana īpašumā „{ip.nosaukums or T.TUKSS}” "
                   f"{ip.novads or T.TUKSS} novads, {ip.pagasts or T.TUKSS} pagasts / kadastra apzīmējums "
                   f"{', '.join(dict.fromkeys(c.kadastrs for c in ip.cirsmas if c.kadastrs)) or ip.kadastra_nr}/")
        for c in ip.cirsmas or [None]:
            if c is None:
                continue
            a = apl.get(c.apliecinajums) or viens
            rindas.append({
                "_grupa": j, "a.ipasums": ipasums, "a.cirte": c.cirte, "a.kvartals": c.kvartals,
                "a.nogabals": c.nogabals, "a.platiba": _skaitlis(c.platiba),
                "a.apliecinajums": (f"Nr. {a.nr}, {T.datums_iss(a.datums)}" if a else ""),
                "a.derigs": T.datums_iss(a.derigs_lidz) if a and a.derigs_lidz else "",
            })
    return rindas


def _rindu_cilpa(doc, markieris: str, rindas: list[dict], sapludinat: bool) -> None:
    tbl = _tabula_ar(doc, markieris)
    if tbl is not None:
        _rindu_cilpa_tabula(tbl, markieris, rindas, sapludinat)


def _rindu_cilpa_tabula(tbl, markieris: str, rindas: list[dict], sapludinat: bool) -> None:
    """Prototipa rindu pavairo; sapludinat — pirmā kolonna vertikāli sapludināta grupas ("_grupa") robežās."""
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
            if sapludinat and i > 0 and vert.get("_grupa") == rindas[i - 1].get("_grupa"):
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
    """1. pielikuma faili (apliecinājumu PDF lapas, skice) kā attēli aiz virsraksta "1.pielikums"."""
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
            b = base64.b64decode(pl["b64"])
            atteli += lapu_atteli(b) if b[:5] == b"%PDF-" else [b]
        except Exception:  # noqa: BLE001 — bojāts fails netraucē līgumam
            continue
    for i, png in enumerate(atteli):
        par = doc.add_paragraph()
        par.alignment = WD_ALIGN_PARAGRAPH.CENTER
        if i:
            par.add_run().add_break(docx.enum.text.WD_BREAK.PAGE)
        par.add_run().add_picture(io.BytesIO(png), width=Cm(16))
        pec.addnext(par._p)
        pec = par._p


# --- VMD iesniegums meža inventarizācijas datu reģistrēšanai ------------------------------
IESNIEGUMS = "iesniegums_inventarizacijai.docx"


def _aizpildit_markierus(doc, vertibas: dict) -> None:
    for p in _visas_rindkopas(doc):
        t = _p_teksts(p)
        if "{{" not in t:
            continue
        for k, v in vertibas.items():
            t = t.replace("{{" + k + "}}", str(v or ""))
        _uzstadit(p, re.sub(r"\{\{[^}]*\}\}", "", t))


def generet_iesniegumu(dati: LigumaDati, rekv: dict, sagatave: bytes | None = None, ipasums=None) -> bytes:
    """Iesniegums VMD meža inventarizācijas datu reģistrēšanai (taksācijas pārtaisīšanai) — vienam īpašumam."""
    ip = ipasums or dati.ipasumi[0]
    doc = docx.Document(io.BytesIO(sagatave) if sagatave else os.path.join(SAGATAVJU_MAPE, IESNIEGUMS))
    pard = [p for p in dati.pardeveji if p.vards or p.personas_kods or p.reg_nr] or dati.pardeveji
    _rindu_cilpa(doc, "{{#rinda:ipasnieki}}", [
        {"o.vards": p.vards, "o.kods": p.reg_nr if p.juridiska else p.personas_kods, "o.adrese": p.adrese,
         "i.epasts": rekv.get("iesniegums_epasts", "")} for p in pard], sapludinat=False)
    pilnv = next((p for p in pard if p.parstavis and not p.juridiska), None)
    paraksta = [(p.parstavis if (p.parstavis and not p.juridiska) else p.vards) for p in pard]
    zemes_vienibas = ", ".join(dict.fromkeys(c.kadastrs for c in ip.cirsmas if c.kadastrs)) or ip.kadastra_nr
    teritorija = ", ".join(x for x in (f"{ip.pagasts} pagasts" if ip.pagasts else "",
                                       f"{ip.novads} novads" if ip.novads else "") if x)
    _aizpildit_markierus(doc, {
        "i.virsmeznieciba": ip.virsmeznieciba, "i.meznieciba": ip.nodala,
        "i.pilnv_vards": pilnv.parstavis if pilnv else "", "i.pilnv_kods": pilnv.parstavja_kods if pilnv else "",
        "i.ipasums": ip.nosaukums, "i.teritorija": teritorija, "i.kadastra_nr": ip.kadastra_nr,
        "i.zemes_vienibas": zemes_vienibas, "i.paraksta_atsifrejums": ", ".join(x for x in paraksta if x),
        "i.veicejs": rekv.get("inventarizacijas_veicejs", ""), "i.epasts": rekv.get("iesniegums_epasts", ""),
    })
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


# --- zemes pirkums: iesniegumi VZD un pašvaldībai ---------------------------------------
IESNIEGUMS_VZD = "iesniegums_vzd.docx"
IESNIEGUMS_PASVALDIBAI = "iesniegums_pasvaldibai.docx"


def _ipasnieki(dati: LigumaDati) -> list:
    return [p for p in dati.pardeveji if p.vards or p.personas_kods or p.reg_nr] or dati.pardeveji


def _paraksta_vards(p) -> str:
    """Kas paraksta īpašnieka vārdā: "Pēteris Kalns (pilnvarotā persona Jānis Bērziņš)"."""
    if p.parstavis:
        amats = p.parstavja_amats or ("valdes loceklis" if p.juridiska else "pilnvarotā persona")
        return f"{p.vards or T.TUKSS} ({amats} {p.parstavis})"
    return p.vards or T.TUKSS


def _kods(p) -> str:
    return p.reg_nr if p.juridiska else p.personas_kods


def _saglabat(doc) -> bytes:
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def generet_iesniegumu_vzd(dati: LigumaDati, rekv: dict, sagatave: bytes | None = None) -> bytes:
    """Iesniegums Valsts zemes dienestam — kadastra datu reģistrācija atdalāmajai zemes vienībai."""
    doc = docx.Document(io.BytesIO(sagatave) if sagatave else os.path.join(SAGATAVJU_MAPE, IESNIEGUMS_VZD))
    ip = _ipasnieki(dati)
    pilnv = [p for p in ip if p.parstavis]
    kontakti = [", ".join(x for x in (f"tālr. {p.talrunis}" if p.talrunis else "",
                                      f"e-pasts {p.epasts}" if p.epasts else "") if x) for p in ip]
    _aizpildit_markierus(doc, {
        "v.vards": "; ".join(p.vards for p in ip if p.vards),
        "v.kods": "; ".join(_kods(p) for p in ip if _kods(p)),
        "v.kontakti": "; ".join(k for k in kontakti if k),
        "v.pilnv_vards": "; ".join(p.parstavis for p in pilnv),
        "v.pilnv_kods": "; ".join(p.parstavja_kods for p in pilnv if p.parstavja_kods),
        "v.pilnv_kontakti": "",
        "v.zv_kadastrs": dati.zv_kadastrs, "v.kadastra_nr": dati.kadastra_nr,
        "v.paraksta_vards": "; ".join(_paraksta_vards(p) for p in ip),
        "v.datums": "" if dati.e_paraksts or not dati.datums else T.datums_iss(dati.datums) + ".",
    })
    return _saglabat(doc)


def _klonet_grupu(doc, markieris: str, vertibas: list[dict], starp_tuksa: bool = False) -> None:
    """Rindkopas, kas sākas ar markieri (pēc kārtas), atkārto katrai vērtību kopai."""
    proto = _atrast(doc, markieris)
    if not proto:
        return
    for i, v in enumerate(vertibas):
        if i and starp_tuksa:
            tuksa = copy.deepcopy(proto[0])
            _uzstadit(tuksa, "")
            proto[0].addprevious(tuksa)
        for p in proto:
            n = copy.deepcopy(p)
            t = _p_teksts(p).replace(markieris, "", 1)
            for k, x in v.items():
                t = t.replace("{{" + k + "}}", str(x or ""))
            _uzstadit(n, t)
            proto[0].addprevious(n)
    for p in proto:
        _dzest(p)


def generet_iesniegumu_pasvaldibai(dati: LigumaDati, rekv: dict, sagatave: bytes | None = None) -> bytes:
    """Iesniegums pašvaldībai — atļauja sadalīt īpašumu un nosaukuma piešķiršana jaunajam īpašumam."""
    doc = docx.Document(io.BytesIO(sagatave) if sagatave else os.path.join(SAGATAVJU_MAPE, IESNIEGUMS_PASVALDIBAI))
    t = T.TUKSS
    ip = _ipasnieki(dati)
    _klonet_grupu(doc, "{{#ipasnieks}}", [{
        "o.vards": p.vards or t,
        "o.kods": (f"Reģ. Nr. {p.reg_nr or t}" if p.juridiska else f"Personas kods {p.personas_kods or t}"),
        "o.adrese": (f"Jur. adrese: {p.adrese or t}" if p.juridiska else f"Dzīv. {p.adrese or t}"),
    } for p in ip], starp_tuksa=True)
    _klonet_grupu(doc, "{{#paraksts}}", [{"o.vards": _paraksta_vards(p)} for p in ip], starp_tuksa=True)
    platiba = (f"{T.platiba(dati.zv_platiba)} ha ({T.decimals_vardiem(dati.zv_platiba, ', komats, ')})"
               if dati.zv_platiba else f"{t} ha")
    teksts = (f"Lūdzu atļaut sadalīt nekustamo īpašumu ar nosaukumu {dati.ipasuma_nosaukums or t}, kas atrodas "
              f"{dati.pagasts or t} pagastā, {dati.novads or t} novadā, kadastra numurs {dati.kadastra_nr or t}, "
              f"no pašreizējā nekustamā īpašuma atdalot zemes vienību ar kadastra apzīmējumu "
              f"{dati.zv_kadastrs or t}, kuras kopējā platība ir {platiba}. No atdalītās zemes vienības "
              f"sastāvošajam jaunradītajam nekustamajam īpašumam lūdzu piešķirt nosaukumu "
              f"”{dati.jaunais_nosaukums or '____________________'}”.")
    _aizpildit_markierus(doc, {
        "p.adresats": f"{dati.novads or t} novada pašvaldībai", "p.epasts": dati.pasvaldibas_epasts,
        "p.datums": "Datums skatāms laika zīmogā" if dati.e_paraksts else T.datums_garais(dati.datums),
        "p.teksts": teksts, "p.lemuma_epasts": rekv.get("iesniegums_epasts", "") or t,
    })
    for p in _visas_rindkopas(doc):
        x = _p_teksts(p)
        if x.startswith("{{?e}}"):
            _uzstadit(p, x[6:]) if dati.e_paraksts else _dzest(p)
    return _saglabat(doc)
