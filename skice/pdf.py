"""Skices lapas -> PDF (fpdf2). Fonti iegulti (apakškopa), fona karte kā JPEG."""
from __future__ import annotations

import io
import os
from contextlib import ExitStack

from fpdf import FPDF

from .lapa import FONTI, Ops


def _rgb(c: str) -> tuple[int, int, int]:
    c = c.lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def _jpeg(attels) -> io.BytesIO:
    b = io.BytesIO()
    attels.convert("RGB").save(b, "JPEG", quality=88)
    b.seek(0)
    return b


def _renderet(pdf: FPDF, ops: Ops) -> None:
    klipi: list[ExitStack] = []
    for o in ops:
        t = o["t"]
        if t == "path":
            with pdf.new_path(0, 0) as p:
                st = p.style
                st.stroke_color = o["stroke"]
                st.fill_color = o["fill"]
                st.stroke_width = o["lw"] if o["stroke"] else None
                st.stroke_join_style = o.get("join", "miter")
                st.intersection_rule = "evenodd"
                st.auto_close = False
                for r in o["rings"]:
                    p.move_to(*r[0])
                    for q in r[1:]:
                        p.line_to(*q)
                    if o["close"]:
                        p.close()
        elif t == "circle":
            stils = "DF" if o["stroke"] and o["fill"] else "F" if o["fill"] else "D"
            if o["stroke"]:
                pdf.set_draw_color(*_rgb(o["stroke"]))
                pdf.set_line_width(o["lw"])
            if o["fill"]:
                pdf.set_fill_color(*_rgb(o["fill"]))
            r = o["r"]
            pdf.ellipse(o["x"] - r, o["y"] - r, 2 * r, 2 * r, style=stils)
        elif t == "text":
            pdf.set_font("DejaVu", "B" if o["bold"] else "", o["pt"])
            x = o["x"] - (o["w"] / 2 if o["align"] == "c" else o["w"] if o["align"] == "r" else 0)
            if o["halo"]:
                # balts kontūrs zem teksta; fpdf2 teksta kontūras biezumu raksta punktos, tāpēc × 72/25,4
                with pdf.local_context(text_mode="STROKE", draw_color=(255, 255, 255), line_width=o["halo"] * 72 / 25.4):
                    pdf.text(x, o["y"], o["s"])
            pdf.set_text_color(*_rgb(o["color"]))
            pdf.text(x, o["y"], o["s"])
        elif t == "clip":
            x0, y0, x1, y1 = o["r"]
            es = ExitStack()
            es.enter_context(pdf.rect_clip(x0, y0, x1 - x0, y1 - y0))
            klipi.append(es)
        elif t == "unclip":
            if klipi:
                klipi.pop().close()
        elif t == "image":
            pdf.image(_jpeg(o["img"]), o["x"], o["y"], o["w"], o["h"])
    while klipi:
        klipi.pop().close()


def uz_pdf(lapas: list[Ops], virsraksts: str = "Cirsmas skice") -> bytes:
    pdf = FPDF(unit="mm", format="A4")
    pdf.set_auto_page_break(False)
    pdf.set_margins(0, 0, 0)
    pdf.add_font("DejaVu", "", os.path.join(FONTI, "DejaVuSans.ttf"))
    pdf.add_font("DejaVu", "B", os.path.join(FONTI, "DejaVuSans-Bold.ttf"))
    pdf.set_title(virsraksts)
    pdf.set_creator("Procesu automatizācijas platforma · Cirsmas skice")
    pdf.set_display_mode("fullpage")
    for ops in lapas:
        pdf.add_page()
        _renderet(pdf, ops)
    return bytes(pdf.output())
