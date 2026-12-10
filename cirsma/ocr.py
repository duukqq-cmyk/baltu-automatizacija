"""Skenētu un nofotografētu dokumentu nolasīšana (OCR) — cirsmas novērtējumiem.

Tesseract (pytesseract) + vienkārša priekšapstrāde ar Pillow/numpy:
  * attēls tiek pagriezts pēc EXIF un (ja vajag) pēc Tesseract OSD (90/180/270°);
  * mazi attēli palielināti līdz ~2500 px garākajā malā;
  * divi varianti — pelēktoņu un binarizēts (adaptīvs slieksnis); labāko izvēlas
    novertejums.py pēc tabulas kontrolsummām.
Avoti: skenēts PDF (lapas bez teksta), attēli (JPG, PNG, TIFF …) un Word (.docx) ar iekļautiem
attēliem (teksts no Word tiek izmantots galvenes datiem — kadastrs, platība, nogabali).

Serverī vajag Tesseract programmu: Streamlit Cloud — packages.txt rinda "tesseract-ocr".
"""
from __future__ import annotations

import io
import os
import re
import zipfile

import numpy as np
from PIL import Image, ImageFilter, ImageOps

ATTELU_PAPLASINAJUMI = (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp")
MERKA_IZMERS = 2500            # px garākajā malā


class OcrNavPieejams(RuntimeError):
    """Serverī nav Tesseract."""


def pieejams() -> bool:
    try:
        import pytesseract  # noqa: PLC0415
        pytesseract.get_tesseract_version()
        return True
    except Exception:  # noqa: BLE001
        return False


def _pytesseract():
    try:
        import pytesseract  # noqa: PLC0415
        pytesseract.get_tesseract_version()
        return pytesseract
    except Exception as e:  # noqa: BLE001
        raise OcrNavPieejams("Skenētu dokumentu nolasīšanai serverī nav uzstādīts Tesseract OCR "
                             "(Streamlit Cloud: packages.txt -> tesseract-ocr).") from e


# --- Attēlu iegūšana -------------------------------------------------------------------------

def pdf_lapu_atteli(dati: bytes, lapas: list[int] | None = None, dpi: int = 300) -> dict[int, Image.Image]:
    """{lapas nr (1-bāzēts): attēls} norādītajām (vai visām) PDF lapām."""
    import pdfplumber  # noqa: PLC0415
    rez = {}
    with pdfplumber.open(io.BytesIO(dati)) as pdf:
        for i, p in enumerate(pdf.pages, start=1):
            if lapas is None or i in lapas:
                rez[i] = p.to_image(resolution=dpi).original.convert("RGB")
    return rez


def docx_saturs(dati: bytes) -> tuple[str, list[Image.Image]]:
    """Word dokumenta teksts (rindkopas un tabulas) un iekļautie attēli (dokumenta secībā)."""
    from docx import Document  # noqa: PLC0415
    doc = Document(io.BytesIO(dati))
    rindas = [p.text for p in doc.paragraphs if p.text.strip()]
    for t in doc.tables:
        for r in t.rows:
            sunas = []
            for c in r.cells:
                if not sunas or c.text != sunas[-1]:      # apvienotās šūnas atkārtojas
                    sunas.append(c.text)
            rindas.append(" ".join(x.strip() for x in sunas if x.strip()))
    atteli = []
    with zipfile.ZipFile(io.BytesIO(dati)) as z:
        nosaukumi = sorted((n for n in z.namelist() if n.startswith("word/media/")),
                           key=lambda n: [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", n)])
        for n in nosaukumi:
            if os.path.splitext(n)[1].lower() in ATTELU_PAPLASINAJUMI:
                try:
                    atteli.append(Image.open(io.BytesIO(z.read(n))).convert("RGB"))
                except Exception:  # noqa: BLE001 — piem., EMF
                    pass
    return "\n".join(rindas), atteli


def attels_no_baitiem(dati: bytes) -> Image.Image:
    img = Image.open(io.BytesIO(dati))
    img = ImageOps.exif_transpose(img)       # telefona foto — pareizā orientācija
    return img.convert("RGB")


# --- Priekšapstrāde un atpazīšana -----------------------------------------------------------

def _palielinat(g: Image.Image) -> Image.Image:
    garaka = max(g.size)
    if garaka < 2000:
        k = MERKA_IZMERS / garaka
        g = g.resize((int(g.width * k), int(g.height * k)), Image.LANCZOS)
    return g


def _binarizet(g: Image.Image) -> Image.Image:
    """Adaptīvs slieksnis (lokālais vidējais) — noņem ēnas un nevienmērīgu apgaismojumu foto."""
    a = np.asarray(g, dtype=np.float32)
    vid = np.asarray(g.filter(ImageFilter.BoxBlur(25)), dtype=np.float32)
    return Image.fromarray(np.where(a < vid - 12, 0, 255).astype(np.uint8))


def _pagriezt(img: Image.Image, pt) -> Image.Image:
    """Tesseract OSD: ja teksts ir pagriezts par 90/180/270°, pagriež atpakaļ."""
    try:
        osd = pt.image_to_osd(img, config="--psm 0")
        m = re.search(r"Rotate:\s*(\d+)", osd)
        c = re.search(r"Orientation confidence:\s*([\d.]+)", osd)
        if m and int(m.group(1)) and (not c or float(c.group(1)) > 1.5):
            return img.rotate(-int(m.group(1)), expand=True)
    except Exception:  # noqa: BLE001 — OSD nav vai par maz teksta
        pass
    return img


def atpazit(img: Image.Image) -> list[str]:
    """Attēls -> teksta varianti (pelēktoņu, binarizēts)."""
    pt = _pytesseract()
    g = _palielinat(ImageOps.grayscale(img))
    g = _pagriezt(g, pt)
    konf = "--psm 6 -c preserve_interword_spaces=1"
    return [pt.image_to_string(v, lang="eng", config=konf) for v in (g, _binarizet(g))]


def siktels(img: Image.Image, platums: int = 900) -> bytes:
    """Neliels JPEG lietotāja salīdzināšanai ar nolasīto."""
    k = min(1.0, platums / img.width)
    t = img.resize((int(img.width * k), int(img.height * k))) if k < 1 else img
    buf = io.BytesIO()
    t.convert("RGB").save(buf, format="JPEG", quality=80)
    return buf.getvalue()
