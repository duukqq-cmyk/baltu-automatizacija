"""Skenētu / nofotografētu cirsmas novērtējumu nolasīšana (OCR) un kontrolsummu labošana.

Paraugi ir sintētiski (izdomāti skaitļi tādā pašā izkārtojumā kā "pārdodamās cirsmas" formātā),
lai repozitorijā nebūtu klientu dokumentu.
"""
import io
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from cirsma.novertejums import (  # noqa: E402
    FORMATS_MEZVERTE, FORMATS_PARDODAMA, _ocr_formats, _ocr_tabulas_rinda, _KOL_PARDODAMA,
    parse_novertejums_failu, parse_novertejums_ocr,
)

# Pārdodamās cirsmas tabula: suga, skaits, krāja, lietkoksne, resnā, vidējā, tievā, malka, atlikumi, pārdod., vid. koks
RINDAS = [
    ("Kopā", 604, 466.78, 391.10, 341.58, 38.18, 11.33, 13.66, 62.02, 404.76, 0.77),
    ("Priede", 130, 262.10, 225.39, 211.82, 10.70, 2.87, 1.02, 35.69, 226.41, 2.02),
    ("Egle", 358, 149.58, 126.11, 100.01, 19.55, 6.55, 4.63, 18.84, 130.74, 0.42),
    ("Bērzs", 43, 36.24, 29.15, 23.72, 3.67, 1.76, 1.91, 5.18, 31.07, 0.84),
    ("Apse", 3, 1.74, 1.47, 1.00, 0.32, 0.15, 0.02, 0.24, 1.49, 0.58),
    ("MAlksnis", 10, 2.66, 1.34, 0.53, 0.81, 0.00, 0.92, 0.40, 2.26, 0.27),
    ("Ozols/Os", 60, 14.46, 7.64, 4.50, 3.14, 0.00, 5.15, 1.67, 12.79, 0.24),
]


def _teksts(rindas=RINDAS, galva=True):
    t = []
    if galva:
        t += ["CIRSMAS NOVERTEJUMS", "Pardod. cirsmas nr. 310882", "Platiba, ha 1,25",
              "Nogabali 3;5", "Kvartals 12", "Cirtes veids Kailcirte"]
    t += ["Apjomi, m3 Vidējais", "Sugas skaits kraja Kopa Resna Videja Tieva Malka Atlikumi apjoms m3"]
    t += [" ".join([r[0], str(r[1])] + [f"{x:.2f}" for x in r[2:]]) for r in rindas]
    t += ["Saglabajamie koki", "Kopa 7/0 7/0 0/0 0/0 19.30 19.30 0.00 0.00"]
    return "\n".join(t)


def _parbaudit(n):
    assert n.formats == FORMATS_PARDODAMA and n.ocr
    pec = {s["suga"]: s for s in n.sugas}
    assert set(pec) == {"Priede", "Egle", "Bērzs", "Apse", "Melnalksnis", "Ozols/Osis"}
    for r in RINDAS[1:]:
        s = pec[{"MAlksnis": "Melnalksnis", "Ozols/Os": "Ozols/Osis"}.get(r[0], r[0])]
        assert [s[k] for k in ["skaits", *_KOL_PARDODAMA]] == pytest.approx(list(r[1:])), r[0]
    assert n.kopa["pardosanai"] == pytest.approx(404.76)


def test_ocr_rindas_tirisana_saglaba_pozicijas():
    suga, v, _ = _ocr_tabulas_rinda("| Egle 9 | 3.23 2.78 1.668 O39 #0.71 0.04 0.42 2.82 0.36]", _KOL_PARDODAMA)
    assert suga == "Egle"
    assert v["skaits"] == 9 and v["kraja"] == 3.23 and v["resna"] is None     # 1.668 — nesalasāms
    assert v["videja"] == 0.39 and v["tieva"] == 0.71 and v["vid_koks"] == 0.36
    assert _ocr_tabulas_rinda("Kops | 1793) 505.88) 325.94, 132.36) 50.98/ 142.61| 116.21] 63.73 442.15 0.28",
                              _KOL_PARDODAMA)[1]["kraja"] == 505.88
    assert _ocr_tabulas_rinda("MAiksnis 31 12.39 7.45 4.28 3.18 000 2.92 2.02 10.38 0.40",
                              _KOL_PARDODAMA)[0] == "MAlksnis"
    assert _ocr_tabulas_rinda("Sugas skaits kraja Kopa Resna", _KOL_PARDODAMA) is None


def test_ocr_teksts_ar_galveni_un_saglabajamajiem():
    n = parse_novertejums_ocr([_teksts()], "skenets.pdf")
    _parbaudit(n)
    assert (n.cirsmas_nr, n.platiba, n.nogabali, n.kvartals) == ("310882", 1.25, ["3", "5"], "12")
    assert (n.saglabajamie, n.saglabajamie_kraja) == (7, 19.30)
    assert n.bridinajumi[0].startswith("ℹ Nolasīts no skenēta attēla")


def test_ocr_varianti_apvienojas_pa_rindam():
    """Katrā variantā cita kļūda — rezultāts pareizs (rinda, kas atbilst kontrolsummām)."""
    a = _teksts().replace("149.58", "149.88").replace("Bērzs 43 36.24", "Bērzs 43 36.24")
    b = _teksts().replace("23.72", "28.72").replace("505", "505")
    n = parse_novertejums_ocr([a, b], "x.jpg")
    _parbaudit(n)
    assert not [x for x in n.bridinajumi if x.startswith(("⚠", "✎"))]


def test_ocr_labo_vienu_sunu_pec_rindas_un_kolonnas():
    viena = _teksts().replace("126.11 100.01", "126.11 180.01")      # rinda: lietkoksne = resnā + …
    n = parse_novertejums_ocr([viena], "x.jpg")
    _parbaudit(n)
    assert any(b.startswith("✎ OCR: Egle resnā 180.01 → 100.01") for b in n.bridinajumi)
    dubulta = _teksts().replace("262.10 225.39", "8262.10 225.39")    # krāja nesakrīt + kolonna
    n = parse_novertejums_ocr([dubulta], "x.jpg")
    _parbaudit(n)
    skaits = _teksts().replace("Egle 358", "Egle 658")                # koku skaits — pēc Kopā un vid. koka
    n = parse_novertejums_ocr([skaits], "x.jpg")
    _parbaudit(n)
    assert any("Egle koku skaits 658 → 358" in b for b in n.bridinajumi)


def test_ocr_bez_kopa_rindas_un_nelabojama_kluda():
    bez = "\n".join(r for r in _teksts().splitlines() if not r.startswith("Kopā 604"))
    n = parse_novertejums_ocr([bez], "x.jpg")
    _parbaudit(n)
    assert any("aprēķināta no sugām" in b for b in n.bridinajumi)
    divas = _teksts().replace("29.15 23.72 3.67", "29.15 23.72 8.67").replace("1.91 5.18", "1.91 9.18")
    n = parse_novertejums_ocr([divas], "x.jpg")
    assert any(b.startswith("⚠ OCR: Bērzs") for b in n.bridinajumi)


def test_briva_galvene_no_word_teksta():
    papild = ("Cirsmas novērtējums\nRēzeknes novads, Kaunatas pagasts\n„Ozolkalni”, Kadastra nr.78000010001\n"
              "Kailcirte, 1.kvartāls. 1;2;4;6 nog., 1,9 ha")
    n = parse_novertejums_ocr([_teksts(galva=False)], "Ozolkalni.docx", papild_teksts=papild)
    _parbaudit(n)
    assert (n.kadastrs, n.novads, n.pagasts, n.saimnieciba) == \
        ("78000010001", "Rēzeknes novads", "Kaunatas pagasts", "Ozolkalni")
    assert (n.kvartals, n.nogabali, n.platiba, n.cirtes_veids) == ("1", ["1", "2", "4", "6"], 1.9, "Kailcirte")


def test_formata_noteiksana_pec_rindu_garuma():
    assert _ocr_formats(_teksts(galva=False)) == FORMATS_PARDODAMA
    mv = "Priede 246 244,10 207,79 0,00 66,70 85,18 22,90 33,01 3,10 33,21 210,89 0,99 5 5\n" * 3
    assert _ocr_formats(mv) == FORMATS_MEZVERTE


# --- Ar Tesseract: sintētisks "skenēts" attēls, foto un Word -------------------------------------

def _tesseract():
    from cirsma.ocr import pieejams
    return pieejams()


def _attels():
    from PIL import Image, ImageDraw, ImageFont
    fonti = os.path.join(os.path.dirname(__file__), "..", "dati", "fonti")
    f = ImageFont.truetype(os.path.join(fonti, "DejaVuSans.ttf"), 30)
    fb = ImageFont.truetype(os.path.join(fonti, "DejaVuSans-Bold.ttf"), 30)
    img = Image.new("RGB", (2400, 1500), "white")
    d = ImageDraw.Draw(img)
    d.text((800, 60), "CIRSMAS NOVĒRTĒJUMS", font=fb, fill="black")
    for i, t in enumerate(["Pārdod. cirsmas nr.   310882", "Platība, ha   1,25", "Nogabali   3;5"]):
        d.text((120, 160 + i * 50), t, font=f, fill="black")
    x0 = [120, 520, 700, 880, 1060, 1240, 1420, 1600, 1780, 1960, 2160]
    d.text((120, 380), "Sugas", font=fb, fill="black")
    for i, r in enumerate(RINDAS):
        y = 440 + i * 56
        for j, v in enumerate([r[0], str(r[1])] + [f"{x:.2f}" for x in r[2:]]):
            w = d.textlength(v, font=fb if j == 0 else f)
            d.text((x0[j] if j == 0 else x0[j] + 150 - w, y), v, font=fb if (j == 0 or i == 0) else f,
                   fill="black")
    d.text((120, 440 + 8 * 56), "Saglabājamie koki", font=fb, fill="black")
    return img


@pytest.mark.skipif(not _tesseract(), reason="Nav Tesseract")
@pytest.mark.parametrize("formats", ["png", "jpg", "pdf", "docx"])
def test_ocr_faili(formats):
    img = _attels()
    buf = io.BytesIO()
    if formats in ("png", "jpg"):
        img.save(buf, "JPEG" if formats == "jpg" else "PNG", quality=70)
    elif formats == "pdf":
        img.save(buf, "PDF", resolution=200)                        # lapa = attēls (kā skeneris)
    else:
        from docx import Document
        from docx.shared import Cm
        doc = Document()
        doc.add_paragraph("Cirsmas novērtējums")
        doc.add_paragraph("„Paraugi”, Kadastra nr. 12340010001")
        p = io.BytesIO()
        img.save(p, "PNG")
        p.seek(0)
        doc.add_picture(p, width=Cm(16))
        doc.save(buf)
    rez = parse_novertejums_failu(buf.getvalue(), f"paraugs.{formats}")
    assert len(rez) == 1
    n = rez[0]
    _parbaudit(n)
    assert n.platiba == 1.25 and n.nogabali == ["3", "5"] and n.attels
    if formats == "docx":
        assert n.kadastrs == "12340010001" and n.saimnieciba == "Paraugi"


def test_neatbalstits_fails():
    with pytest.raises(ValueError):
        parse_novertejums_failu(b"abc", "x.xls")
