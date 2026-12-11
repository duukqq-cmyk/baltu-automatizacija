"""Eksports: visas cirsmas kā SHP slānis (ZIP) un vienas cirsmas koordinātas CSV."""
from __future__ import annotations

import io
import struct
import zipfile
from datetime import date

from .geometrija import Apstradata, Iestatijumi
from .ievade import gredzena_laukums, robezas
from .koordinatas import PRJ
from .lapa import ha, koord

LAUKI = [("NR", "N", 6, 0), ("IPASUMS", "C", 80, 0), ("KAD_APZ", "C", 20, 0), ("KVARTALS", "C", 10, 0),
         ("NOGABALS", "C", 40, 0), ("PLATIBA_HA", "N", 12, 2), ("CIRTES_V", "C", 60, 0), ("VIRSOTNES", "N", 6, 0),
         ("DATUMS", "C", 10, 0)]


def _lauks(v, garums: int) -> bytes:
    """UTF-8, nepārgriežot burtu pa vidu, papildināts ar atstarpēm."""
    o = b""
    for ch in str("" if v is None else v):
        b = ch.encode("utf-8")
        if len(o) + len(b) > garums:
            break
        o += b
    return o.ljust(garums, b" ")


def shp_faili(rindas: list[tuple[Apstradata, dict]], ks: str) -> dict[str, bytes]:
    """[(apstrādāta ģeometrija, atribūti)] -> {"shp","shx","dbf","prj","cpg"} baiti (poligonu slānis)."""
    ieraksti = []
    for g, _ in rindas:
        gred = []
        for pl in g.dalas:
            for i, r in enumerate(pl):
                cw = gredzena_laukums(r) <= 0
                q = r if (cw if i == 0 else not cw) else r[::-1]      # ārējais CW, caurumi CCW
                gred.append(list(q) + [q[0]])
        pts = [p for r in gred for p in r]
        ieraksti.append((gred, pts, robezas(gred), 44 + 4 * len(gred) + 16 * len(pts)))
    B = robezas([r for gred, *_ in ieraksti for r in gred])
    shp_len = 100 + sum(8 + e[3] for e in ieraksti)

    def galva(garums: int) -> bytes:
        return (struct.pack(">i", 9994) + b"\0" * 20 + struct.pack(">i", garums // 2) + struct.pack("<ii", 1000, 5)
                + struct.pack("<4d", *B) + b"\0" * 32)

    shp, shx, p = bytearray(galva(shp_len)), bytearray(galva(100 + 8 * len(ieraksti))), 100
    for i, (gred, pts, bb, garums) in enumerate(ieraksti):
        shx += struct.pack(">ii", p // 2, garums // 2)
        shp += struct.pack(">ii", i + 1, garums // 2) + struct.pack("<i4dii", 5, *bb, len(gred), len(pts))
        k = 0
        for r in gred:
            shp += struct.pack("<i", k)
            k += len(r)
        for x, y in pts:
            shp += struct.pack("<2d", x, y)
        p += 8 + garums
    hl, rl = 32 + 32 * len(LAUKI) + 1, 1 + sum(f[2] for f in LAUKI)
    sod = date.today()
    dbf = bytearray(struct.pack("<BBBBIHH", 3, sod.year - 1900, sod.month, sod.day, len(rindas), hl, rl) + b"\0" * 20)
    for nos, tips, garums, dec in LAUKI:
        dbf += nos.encode("ascii").ljust(11, b"\0") + tips.encode() + b"\0" * 4 + bytes([garums, dec]) + b"\0" * 14
    dbf += b"\r"
    for _, atr in rindas:
        dbf += b" "
        for nos, tips, garums, dec in LAUKI:
            v = atr.get(nos)
            if tips == "N":
                dbf += (f"{float(v):.{dec}f}" if v not in (None, "") else "").rjust(garums).encode("ascii")
            else:
                dbf += _lauks(v, garums)
    dbf += b"\x1a"
    return {"shp": bytes(shp), "shx": bytes(shx), "dbf": bytes(dbf), "prj": PRJ[ks].encode("ascii"), "cpg": b"UTF-8"}


def shp_zip(rindas: list[tuple[Apstradata, dict]], ks: str, baze: str) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        for ext, d in shp_faili(rindas, ks).items():
            z.writestr(f"{baze}.{ext}", d)
    return b.getvalue()


def koordinatas_csv(g: Apstradata, iest: Iestatijumi) -> bytes:
    """Nr.;X;Y ar komatu decimāldaļā (Excel LV), UTF-8 ar BOM."""
    ne = iest.asis == "ne"
    r = ["Nr.;X;Y"] + [f"{v.nr};{koord(v.y if ne else v.x)};{koord(v.x if ne else v.y)}" for v in g.virsotnes]
    r += ["", "Koordinātu sistēma;" + ("LKS-2020 TM" if iest.ks == "20" else "LKS-92 TM"),
          "Platība, ha;" + ha(g.platiba_ha)]
    return ("﻿" + "\r\n".join(r)).encode("utf-8")
