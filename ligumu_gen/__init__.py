"""Līgumu sagatavošana: forma -> Word līgums (ar 2. pielikumu), iepirkuma akts un izziņa (Excel).

    from ligumu_gen import generet_paketi
    faili = generet_paketi(definicija, dati, rekviziti)   # {faila nosaukums: baiti}
"""
from __future__ import annotations

import io
import os
import re
import shutil
import subprocess
import tempfile
import zipfile

from ligumu_gen import docx_gen, xlsx_gen
from ligumu_gen.modelis import LigumaDati, sagatavot


def _dross(nos: str) -> str:
    nos = re.sub(r"[^\w\- ]+", "", nos, flags=re.UNICODE).strip().replace(" ", "_")
    return nos[:60] or "ligums"


def generet_paketi(defin: dict, dati: LigumaDati, rekv: dict,
                   word_sagatave: bytes | None = None) -> dict[str, bytes]:
    sag = sagatavot(defin, dati, rekv)
    pamats = _dross("_".join(ip.nosaukums or ip.kadastra_nr for ip in dati.ipasumi if ip.nosaukums or ip.kadastra_nr)
                    or "ligums")
    faili = {f"{defin.get('faila_prefikss', 'Ligums')}_{pamats}.docx":
             docx_gen.generet_ligumu(defin, dati, rekv, sag, word_sagatave)}
    if defin.get("taksacija") and dati.taksacija:   # VMD iesniegums katram īpašumam
        for ip in dati.ipasumi:
            nos = _dross(ip.nosaukums or ip.kadastra_nr or pamats)
            faili[f"Iesniegums_inventarizacijai_{nos}.docx"] = docx_gen.generet_iesniegumu(dati, rekv, ipasums=ip)
    if defin.get("zeme"):   # atdalāma zemes vienība — iesniegumi VZD un pašvaldībai
        faili[f"Iesniegums_VZD_{pamats}.docx"] = docx_gen.generet_iesniegumu_vzd(dati, rekv)
        faili[f"Iesniegums_pasvaldibai_{pamats}.docx"] = docx_gen.generet_iesniegumu_pasvaldibai(dati, rekv)
    parst = rekv.get("parstavji") or []
    idx = (dati.parakstitaji or [dati.parstavis])[0]
    paraksta_vards = parst[idx].get("paraksta_vards", "") if 0 <= idx < len(parst) else ""
    for i, (p, m) in enumerate(zip(dati.pardeveji, sag.maksajumi), 1):
        if not defin.get("akts_un_izzina") or p.juridiska:   # juridiska persona izraksta rēķinu — akts un IIN izziņa nav vajadzīgi
            continue
        suf = f"_{_dross(p.vards)}" if dati.daudzskaitlis else ""
        if dati.daudzskaitlis and not p.vards:
            suf = f"_{i}"
        faili[f"Iepirkuma_akts_{pamats}{suf}.xlsx"] = xlsx_gen.akts(dati, rekv, p, m, paraksta_vards)
        faili[f"Izzina_{pamats}{suf}.xlsx"] = xlsx_gen.izzina(dati, p, m)
    import base64
    for j, pl in enumerate(dati.pielikumi, 1):
        bazes, ext = os.path.splitext(pl.get("nosaukums") or f"pielikums_{j}.pdf")
        faili[f"1_pielikums_{_dross(bazes)}{ext.lower() or '.pdf'}"] = base64.b64decode(pl["b64"])
    return faili


def pdf_pieejams() -> bool:
    return shutil.which("soffice") is not None or shutil.which("libreoffice") is not None


def uz_pdf(faili: dict[str, bytes], taimauts: int = 120) -> dict[str, bytes]:
    """DOCX/XLSX -> PDF ar LibreOffice (ja instalēts). Atgriež tikai izdevušos PDF."""
    faili = {k: v for k, v in faili.items() if not k.lower().endswith(".pdf")}
    exe = shutil.which("soffice") or shutil.which("libreoffice")
    if not exe:
        return {}
    rez = {}
    with tempfile.TemporaryDirectory() as d:
        celi = []
        for nos, b in faili.items():
            c = os.path.join(d, nos)
            with open(c, "wb") as f:
                f.write(b)
            celi.append(c)
        try:
            subprocess.run([exe, "--headless", "--convert-to", "pdf", "--outdir", d, *celi],
                           capture_output=True, timeout=taimauts, check=False,
                           env={**os.environ, "HOME": d})
        except (subprocess.TimeoutExpired, OSError):
            return {}
        for nos in faili:
            pdf = os.path.splitext(nos)[0] + ".pdf"
            c = os.path.join(d, pdf)
            if os.path.exists(c):
                with open(c, "rb") as f:
                    rez[pdf] = f.read()
    return rez


def zip_arhivs(faili: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for nos, b in faili.items():
            z.writestr(nos, b)
    return buf.getvalue()


__all__ = ["LigumaDati", "generet_paketi", "pdf_pieejams", "uz_pdf", "zip_arhivs", "sagatavot"]
