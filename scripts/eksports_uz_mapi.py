"""Excel aktu sinhronizācija uz uzņēmuma tīkla mapi (\\\\FS01-BALT\\...\\!Attālinātā apsekošana).

Lietotne darbojas mākonī (Streamlit Cloud), un uzņēmuma failu serveris no turienes nav
sasniedzams. Tāpēc lietotne, saglabājot karti, ieliek Excel aktu datubāzē (tabula `eksporti`),
un šis skripts — palaists jebkurā uzņēmuma tīkla datorā, kas redz FS01-BALT — paņem jaunos
aktus un saglabā tos mapē. Lietotnē redzams, vai sinhronizācija darbojas.

Uzstādīšana (vienreiz, Windows):
  1. Python 3.11+, repozitorija kopija (git clone), `pip install "psycopg[binary]"`.
  2. Repozitorija saknē fails .env.local ar rindu  DATABASE_URL=postgresql://...  (tā pati
     datubāze, kas Streamlit Secrets).
  3. Task Scheduler: palaist pie datora ieslēgšanas
       python scripts\\eksports_uz_mapi.py --cikls 60
     (vai ik minūti bez --cikls). Lietotājam jābūt ar rakstīšanas tiesībām mapē.

Palaišana:
  python scripts/eksports_uz_mapi.py                  # vienreiz
  python scripts/eksports_uz_mapi.py --cikls 60       # nepārtraukti, ik 60 s
  python scripts/eksports_uz_mapi.py --mape "D:\\Akti" # cita mape (piem., testam)
"""
from __future__ import annotations

import argparse
import os
import socket
import sys
import time
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from glabatuve import Glabatuve  # noqa: E402

NOKLUSETA_MAPE = r"\\FS01-BALT\Group$\@DEPARTAMENTI\NĪ,cirsmas\Mežsaimniecība\Meza_fonds\!Attālinātā apsekošana"
STATUSA_ATSLEGA = "eksporta_sinhronizacija"


def _ierakstit(mape: str, nosaukums: str, saturs: bytes) -> str:
    """Ieraksta failu (pa virsu tā paša darba iepriekšējai versijai). Ja fails atvērts Excel —
    saglabā blakus ar laika zīmogu, lai nekas nepazūd. Atgriež faktisko faila nosaukumu."""
    cels = os.path.join(mape, nosaukums)
    pagaidu = cels + ".tmp"
    with open(pagaidu, "wb") as f:
        f.write(saturs)
    try:
        os.replace(pagaidu, cels)
        return nosaukums
    except PermissionError:
        stem, ext = os.path.splitext(nosaukums)
        cits = f"{stem}_{datetime.now():%Y%m%d-%H%M}{ext}"
        os.replace(pagaidu, os.path.join(mape, cits))
        return cits


def viens_cikls(g: Glabatuve, mape: str) -> int:
    if not os.path.isdir(mape):
        raise FileNotFoundError(f"Mape nav pieejama: {mape}")
    saglabati = 0
    for e in g.gaidosie_eksporti():
        try:
            fakt = _ierakstit(mape, e["faila_nosaukums"], e["saturs"])
            g.atzimet_eksportu(e["id"])
            saglabati += 1
            print(f"{datetime.now():%H:%M:%S}  saglabāts: {fakt}")
        except OSError as kl:
            g.atzimet_eksportu(e["id"], kluda=str(kl))
            print(f"{datetime.now():%H:%M:%S}  KĻŪDA {e['faila_nosaukums']}: {kl}", file=sys.stderr)
    return saglabati


def _statuss(g: Glabatuve, mape: str, kluda: str | None) -> None:
    g.saglabat_iestatijumu(STATUSA_ATSLEGA, {
        "mape": mape, "dators": socket.gethostname(), "kluda": kluda,
        "pedeja_parbaude": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }, vesture=False)


def main() -> None:
    for plusma in (sys.stdout, sys.stderr):      # Windows konsolē garumzīmes nedrīkst apturēt skriptu
        try:
            plusma.reconfigure(errors="replace")
        except AttributeError:
            pass
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    a.add_argument("--mape", default=os.environ.get("EKSPORTA_MAPE", NOKLUSETA_MAPE))
    a.add_argument("--cikls", type=int, default=0, help="atkārtot ik N sekundes (0 — vienreiz)")
    arg = a.parse_args()
    g = Glabatuve.no_konfiguracijas()
    g.izveidot()
    print(f"Datubāze: {g.apraksts} · mape: {arg.mape}")
    while True:
        kluda = None
        try:
            viens_cikls(g, arg.mape)
        except Exception as e:  # noqa: BLE001 — turpina nākamajā ciklā
            kluda = str(e)
            print(f"{datetime.now():%H:%M:%S}  KĻŪDA: {e}", file=sys.stderr)
        try:
            _statuss(g, arg.mape, kluda)
        except Exception as e:  # noqa: BLE001
            print(f"Statusu neizdevās ierakstīt: {e}", file=sys.stderr)
        if not arg.cikls:
            break
        time.sleep(arg.cikls)


if __name__ == "__main__":
    main()
