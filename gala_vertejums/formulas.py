"""Neliels Excel formulu aprēķinātājs gala vērtējuma darbgrāmatai (openpyxl Workbook atmiņā).

Kāpēc: (1) pārbaudīt, ka visas formulas aprēķinās bez kļūdām un dod tos pašus skaitļus, ko aprēķins Python
pusē (pārbaude Nr. 7–8), bez LibreOffice/Excel serverī; (2) ierakstīt aprēķinātās vērtības failā, lai tās
redz arī priekšskatījumos (telefonā, e-pastā), kas formulas nepārrēķina. Excel atverot pārrēķina visu pats.

Atbalsta tikai to, ko lieto excel.py: skaitļi, teksti, šūnas un diapazoni (arī citā lapā), + − * / ^ &,
salīdzināšana, SUM, IF, ABS, AND, OR, ISERROR, IFERROR, COUNTIF, MIN, MAX, ROUND.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from openpyxl.utils.cell import column_index_from_string, coordinate_from_string


@dataclass(frozen=True)
class Kluda:
    kods: str

    def __str__(self) -> str:
        return self.kods


_TOK = re.compile(r"""
    (?P<ws>\s+)
  | (?P<str>"(?:[^"]|"")*")
  | (?P<ref>(?:(?:'(?:[^']|'')+'|[^\W\d][\w.]*)!)?\$?[A-Z]{1,3}\$?\d+(?::\$?[A-Z]{1,3}\$?\d+)?)(?![\w(])
  | (?P<func>[A-Z][A-Z0-9.]*(?=\())
  | (?P<num>\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)
  | (?P<bool>TRUE|FALSE)
  | (?P<op><=|>=|<>|[-+*/^&=<>(),])
""", re.VERBOSE)

_BIN = {"=": 1, "<>": 1, "<": 1, ">": 1, "<=": 1, ">=": 1, "&": 2, "+": 3, "-": 3, "*": 4, "/": 4, "^": 5}


def _tokeni(f: str) -> list[tuple[str, str]]:
    poz, rez = 0, []
    while poz < len(f):
        m = _TOK.match(f, poz)
        if not m:
            raise SyntaxError(f"Nesaprotama formula pie '{f[poz:poz + 12]}'")
        poz = m.end()
        if m.lastgroup != "ws":
            rez.append((m.lastgroup, m.group(0)))
    return rez


class _Parsetajs:
    def __init__(self, tokeni):
        self.t, self.i = tokeni, 0

    def _skats(self):
        return self.t[self.i] if self.i < len(self.t) else (None, None)

    def _nemt(self, sagaidams=None):
        tok = self._skats()
        if sagaidams and tok[1] != sagaidams:
            raise SyntaxError(f"Gaidīts '{sagaidams}', ir '{tok[1]}'")
        self.i += 1
        return tok

    def izteiksme(self, min_prio=0):
        kreisa = self._unara()
        while True:
            veids, v = self._skats()
            if veids != "op" or v not in _BIN or _BIN[v] <= min_prio:
                return kreisa
            prio = _BIN[v]
            self._nemt()
            laba = self.izteiksme(prio - 1 if v == "^" else prio)    # ^ — no labās, pārējie — no kreisās
            kreisa = ("bin", v, kreisa, laba)

    def _unara(self):
        veids, v = self._skats()
        if veids == "op" and v in "+-":
            self._nemt()
            return ("neg", self._unara()) if v == "-" else self._unara()
        return self._pamats()

    def _pamats(self):
        veids, v = self._nemt()
        if veids == "num":
            return ("val", float(v))
        if veids == "str":
            return ("val", v[1:-1].replace('""', '"'))
        if veids == "bool":
            return ("val", v == "TRUE")
        if veids == "ref":
            return ("ref", v)
        if veids == "func":
            self._nemt("(")
            arg = []
            if self._skats()[1] != ")":
                arg.append(self.izteiksme())
                while self._skats()[1] == ",":
                    self._nemt()
                    arg.append(self.izteiksme())
            self._nemt(")")
            return ("func", v, arg)
        if v == "(":
            x = self.izteiksme()
            self._nemt(")")
            return x
        raise SyntaxError(f"Negaidīts '{v}'")


def _sk(v):
    if isinstance(v, Kluda):
        return v
    if v is None or v == "":
        return 0.0
    if isinstance(v, bool):
        return float(v)
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(str(v))
    except ValueError:
        return Kluda("#VALUE!")


def _patiess(v):
    if isinstance(v, str):
        return Kluda("#VALUE!") if v else False
    v = _sk(v)
    return v if isinstance(v, Kluda) else v != 0


def _plakans(arg):
    for a in arg:
        if isinstance(a, list):
            yield from a
        else:
            yield a


def _salidzinat(op, a, b):
    if isinstance(a, str) or isinstance(b, str):
        a, b = ("" if a is None else str(a)).lower(), ("" if b is None else str(b)).lower()
    else:
        a, b = _sk(a), _sk(b)
    return {"=": a == b, "<>": a != b, "<": a < b, ">": a > b, "<=": a <= b, ">=": a >= b}[op]


class Aprekinatajs:
    def __init__(self, wb):
        self.wb = wb
        self.atmina: dict[tuple[str, str], object] = {}
        self._koki: dict[str, object] = {}

    # --- šūnas
    def _lapa_un_adrese(self, ref: str, lapa: str):
        if "!" in ref:
            l, a = ref.rsplit("!", 1)
            lapa = l[1:-1].replace("''", "'") if l.startswith("'") else l
        else:
            a = ref
        return lapa, a.replace("$", "")

    def _suna(self, lapa: str, adrese: str):
        if lapa not in self.wb.sheetnames:
            return Kluda("#REF!")
        atsl = (lapa, adrese)
        if atsl in self.atmina:
            v = self.atmina[atsl]
            if v is _AprekinaSakums:
                return Kluda("#CIRC!")
            return v
        kol, rinda = coordinate_from_string(adrese)
        c = self.wb[lapa]._cells.get((rinda, column_index_from_string(kol)))
        v = c.value if c is not None else None
        if isinstance(v, str) and v.startswith("="):
            self.atmina[atsl] = _AprekinaSakums
            try:
                v = self.formula(v, lapa)
            except (SyntaxError, ZeroDivisionError, OverflowError, ValueError) as e:
                v = Kluda(f"#ERR! {e}")
        self.atmina[atsl] = v
        return v

    def _diapazons(self, lapa: str, adrese: str) -> list:
        a, b = adrese.split(":")
        k1, r1 = coordinate_from_string(a)
        k2, r2 = coordinate_from_string(b)
        c1, c2 = column_index_from_string(k1), column_index_from_string(k2)
        from openpyxl.utils import get_column_letter
        return [self._suna(lapa, f"{get_column_letter(c)}{r}")
                for r in range(min(r1, r2), max(r1, r2) + 1) for c in range(min(c1, c2), max(c1, c2) + 1)]

    def vertiba(self, lapa: str, adrese: str):
        return self._suna(lapa, adrese.replace("$", ""))

    # --- formulas
    def formula(self, f: str, lapa: str):
        if f not in self._koki:
            p = _Parsetajs(_tokeni(f[1:]))
            koks = p.izteiksme()
            if p.i != len(p.t):
                raise SyntaxError(f"Lieki simboli formulā {f}")
            self._koki[f] = koks
        return self._eval(self._koki[f], lapa)

    def _eval(self, n, lapa):
        veids = n[0]
        if veids == "val":
            return n[1]
        if veids == "ref":
            l, a = self._lapa_un_adrese(n[1], lapa)
            return self._diapazons(l, a) if ":" in a else self._suna(l, a)
        if veids == "neg":
            v = _sk(self._eval(n[1], lapa))
            return v if isinstance(v, Kluda) else -v
        if veids == "bin":
            op = n[1]
            a, b = self._eval(n[2], lapa), self._eval(n[3], lapa)
            for x in (a, b):
                if isinstance(x, Kluda):
                    return x
            if isinstance(a, list) or isinstance(b, list):
                return Kluda("#VALUE!")
            if op == "&":
                return f"{'' if a is None else a}{'' if b is None else b}"
            if op in ("=", "<>", "<", ">", "<=", ">="):
                return _salidzinat(op, a, b)
            a, b = _sk(a), _sk(b)
            for x in (a, b):
                if isinstance(x, Kluda):
                    return x
            if op == "+":
                return a + b
            if op == "-":
                return a - b
            if op == "*":
                return a * b
            if op == "/":
                return a / b if b else Kluda("#DIV/0!")
            return a ** b
        if veids == "func":
            return self._funkcija(n[1], n[2], lapa)
        raise SyntaxError(veids)

    def _funkcija(self, nos, arg, lapa):
        if nos == "IF":
            c = _patiess(self._eval(arg[0], lapa))
            if isinstance(c, Kluda):
                return c
            if c:
                return self._eval(arg[1], lapa) if len(arg) > 1 else True
            return self._eval(arg[2], lapa) if len(arg) > 2 else False
        if nos in ("ISERROR", "IFERROR"):
            v = self._eval(arg[0], lapa)
            kl = isinstance(v, Kluda) or (isinstance(v, list) and any(isinstance(x, Kluda) for x in v))
            if nos == "ISERROR":
                return kl
            return self._eval(arg[1], lapa) if kl else v
        vert = [self._eval(a, lapa) for a in arg]
        visi = list(_plakans(vert))
        if any(isinstance(x, Kluda) for x in visi) and nos != "COUNTIF":
            return next(x for x in visi if isinstance(x, Kluda))
        if nos == "SUM":     # diapazonā teksts un tukšas šūnas netiek skaitīti; tiešie argumenti — kā skaitļi
            s = 0.0
            for v in vert:
                if isinstance(v, list):
                    s += sum(float(x) for x in v if isinstance(x, (int, float)) and not isinstance(x, bool))
                else:
                    x = _sk(v)
                    if isinstance(x, Kluda):
                        return x
                    s += x
            return s
        if nos in ("MIN", "MAX"):
            sk = [float(x) for x in visi if isinstance(x, (int, float)) and not isinstance(x, bool)]
            return (min if nos == "MIN" else max)(sk) if sk else 0.0
        if nos == "ABS":
            v = _sk(vert[0])
            return v if isinstance(v, Kluda) else abs(v)
        if nos == "ROUND":
            v, z = _sk(vert[0]), int(_sk(vert[1]) if len(vert) > 1 else 0)
            return v if isinstance(v, Kluda) else round(v, z)
        if nos in ("AND", "OR"):
            b = [_patiess(x) for x in visi if x is not None]
            if any(isinstance(x, Kluda) for x in b):
                return next(x for x in b if isinstance(x, Kluda))
            return all(b) if nos == "AND" else any(b)
        if nos == "COUNTIF":
            diap, krit = vert[0] if isinstance(vert[0], list) else [vert[0]], vert[1]
            m = re.match(r"^(<=|>=|<>|<|>|=)?(.*)$", str(krit)) if isinstance(krit, str) else None
            op, mer = (m.group(1) or "=", m.group(2)) if m else ("=", krit)
            try:
                mer = float(mer)
            except (TypeError, ValueError):
                pass
            return float(sum(1 for x in diap if not isinstance(x, Kluda) and x is not None
                             and (isinstance(mer, str) == isinstance(x, str)) and _salidzinat(op, x, mer)))
        return Kluda("#NAME?")


class _AprekinaSakums:   # marķieris cikliskām atsaucēm
    pass


def visas_formulas(wb):
    """(lapa, adrese) visām formulu šūnām darbgrāmatā."""
    for ws in wb.worksheets:
        for (r, c), cell in ws._cells.items():
            if isinstance(cell.value, str) and cell.value.startswith("="):
                yield ws.title, cell.coordinate
