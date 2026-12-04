"""VMD ciršanas apliecinājuma PDF (Meža valsts reģistra izdruka): datu nolasīšana un lapu attēli
līguma 1. pielikumam."""
from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from datetime import date

# mēneša vārda sākums (der ģenitīvam "decembra" un datīvam "decembrim")
_MENESI = [("janv", 1), ("febr", 2), ("mart", 3), ("aprī", 4), ("maij", 5), ("jūn", 6), ("jūl", 7),
           ("aug", 8), ("sept", 9), ("okt", 10), ("nov", 11), ("dec", 12)]


@dataclass
class ApliecinajumaDati:
    nr: str = ""
    ipasums: str = ""
    adresats: str = ""
    virsmeznieciba: str = ""
    novads: str = ""
    pagasts: str = ""
    derigs_no: date | None = None
    derigs_lidz: date | None = None
    rindas: list[dict] = field(default_factory=list)   # kadastrs, kvartals, nogabals, cirte, platiba


def _datums(g, d, m) -> date | None:
    men = next((n for sak, n in _MENESI if m.lower().startswith(sak)), None)
    try:
        return date(int(g), men, int(d)) if men else None
    except ValueError:
        return None


def teksts_no_pdf(pdf: bytes) -> str:
    import pdfplumber  # noqa: PLC0415
    with pdfplumber.open(io.BytesIO(pdf)) as d:
        return "\n".join(p.extract_text() or "" for p in d.pages)


def nolasit(pdf: bytes) -> ApliecinajumaDati:
    """Nolasa apliecinājuma datus. Nezināmi lauki paliek tukši (nekad neizmet kļūdu par saturu)."""
    t = teksts_no_pdf(pdf)
    a = ApliecinajumaDati()
    if m := re.search(r"APLIECIN[ĀA]JUMS\s+NR\.?\s*(\d+)", t, re.I):
        a.nr = m.group(1)
    if m := re.search(r"Īpašumā:\s*(.+)", t):
        a.ipasums = m.group(1).strip()
    if m := re.search(r"Adresāts:\s*(.+)", t):
        a.adresats = m.group(1).strip()
    if m := re.search(r"Virsmežniecība\s+(.+?)\s+virsmežniecība", t, re.I):
        a.virsmeznieciba = m.group(1).strip()
    if m := re.search(r"Administratīvās teritorijas nosaukums\s+(.+?)\s+novads\s*,\s*(.+?)\s+pagasts", t):
        a.novads, a.pagasts = m.group(1).strip(), m.group(2).strip()
    if m := re.search(r"derīgs\s*no\s*(\d{4})\.\s*gada\s+(\d{1,2})\.\s*(\w+)\s+līdz\s+(\d{4})\.\s*gada\s+"
                      r"(\d{1,2})\.\s*(\w+)", t, re.I):
        a.derigs_no = _datums(*m.group(1, 2, 3))
        a.derigs_lidz = _datums(*m.group(4, 5, 6))
    for m in re.finditer(r"^(.*?)\s*(\d{11})\s+(\d+)\s+(\d+[A-Za-z]?)\s+(\d+(?:[.,]\d+)?)\s*$", t, re.M):
        cirte = re.sub(r"^\d+\s+", "", m.group(1).strip())   # bez cirsmas Nr.
        a.rindas.append({"kadastrs": m.group(2), "kvartals": m.group(3), "nogabals": m.group(4),
                         "cirte": cirte, "platiba": float(m.group(5).replace(",", "."))})
    return a


def cirtes_veids(teksts: str, iespejas: list[str]) -> str:
    """Apliecinājuma "cirtes izpildes veids" -> tuvākā izvēlne no saraksta (vai pats teksts)."""
    t = (teksts or "").strip()
    for v in iespejas:
        if v.lower() == t.lower():
            return v
    for v in sorted(iespejas, key=len, reverse=True):
        if v.lower() in t.lower():
            return v
    return t


def lapu_atteli(pdf: bytes, dpi: int = 150) -> list[bytes]:
    """PDF lapas kā PNG attēli (ievietošanai Word 1. pielikumā)."""
    import pypdfium2 as pdfium  # noqa: PLC0415 — nāk līdzi pdfplumber
    doc = pdfium.PdfDocument(pdf)
    atteli = []
    try:
        for i in range(len(doc)):
            img = doc[i].render(scale=dpi / 72).to_pil()
            buf = io.BytesIO()
            img.save(buf, format="PNG", optimize=True)
            atteli.append(buf.getvalue())
    finally:
        doc.close()
    return atteli
