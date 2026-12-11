"""Skices lapa -> SVG priekšskatījumam (tās pašas operācijas, kas PDF)."""
from __future__ import annotations

import base64
import io
from xml.sax.saxutils import escape

from .lapa import PT, Ops

FONTS = "DejaVu Sans, Verdana, Geneva, sans-serif"


def _n(v: float) -> str:
    return f"{v:.2f}".rstrip("0").rstrip(".")


def uz_svg(ops: Ops) -> str:
    d, defs, atverti = [], [], 0
    for o in ops:
        t = o["t"]
        if t == "path":
            cels = " ".join("M" + " L".join(f"{_n(x)} {_n(y)}" for x, y in r) + (" Z" if o["close"] else "")
                            for r in o["rings"])
            d.append(f'<path d="{cels}" fill="{o["fill"] or "none"}" fill-rule="evenodd" '
                     f'stroke="{o["stroke"] or "none"}" stroke-width="{_n(o["lw"])}" '
                     f'stroke-linejoin="{o.get("join", "miter")}"/>')
        elif t == "circle":
            d.append(f'<circle cx="{_n(o["x"])}" cy="{_n(o["y"])}" r="{_n(o["r"])}" fill="{o["fill"] or "none"}" '
                     f'stroke="{o["stroke"] or "none"}" stroke-width="{_n(o["lw"])}"/>')
        elif t == "text":
            anchor = {"l": "start", "c": "middle", "r": "end"}[o["align"]]
            halo = (f' stroke="#fff" stroke-width="{_n(o["halo"])}" stroke-linejoin="round" paint-order="stroke"'
                    if o["halo"] else "")
            d.append(f'<text x="{_n(o["x"])}" y="{_n(o["y"])}" font-size="{_n(o["pt"] * PT)}" '
                     f'font-weight="{700 if o["bold"] else 400}" text-anchor="{anchor}" fill="{o["color"]}"{halo}>'
                     f'{escape(o["s"])}</text>')
        elif t == "clip":
            x0, y0, x1, y1 = o["r"]
            i = len(defs)
            defs.append(f'<clipPath id="k{i}"><rect x="{_n(x0)}" y="{_n(y0)}" width="{_n(x1 - x0)}" height="{_n(y1 - y0)}"/></clipPath>')
            d.append(f'<g clip-path="url(#k{i})">')
            atverti += 1
        elif t == "unclip" and atverti:
            d.append("</g>")
            atverti -= 1
        elif t == "image":
            b = io.BytesIO()
            o["img"].convert("RGB").save(b, "JPEG", quality=80)
            d.append(f'<image x="{_n(o["x"])}" y="{_n(o["y"])}" width="{_n(o["w"])}" height="{_n(o["h"])}" '
                     f'preserveAspectRatio="none" href="data:image/jpeg;base64,{base64.b64encode(b.getvalue()).decode()}"/>')
    d += ["</g>"] * atverti
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 210 297" width="840" height="1188" '
            f'font-family="{FONTS}"><defs>{"".join(defs)}</defs><rect width="210" height="297" fill="#fff"/>'
            + "".join(d) + "</svg>")
