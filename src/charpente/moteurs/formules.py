"""Interpréteur local de formules Excel.

But : exécuter TELLES QUELLES les formules des classeurs de l'utilisateur, sur son poste, sans
Excel, sans réécriture et sans envoi. Rien n'est approximé : une fonction non prise en charge
est signalée et bloque l'intégration, elle n'est jamais remplacée par un équivalent supposé.
"""

from __future__ import annotations

import math
import re
from contextvars import ContextVar
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Callable

from ..domaine.erreurs import FormuleNonPriseEnCharge

# --------------------------------------------------------------------------- valeurs


@dataclass(frozen=True)
class ErreurExcel:
    code: str

    def __str__(self) -> str:
        return self.code


DIV0, NA, VALEUR, REF, NOM, NOMBRE = (
    ErreurExcel(c) for c in ("#DIV/0!", "#N/A", "#VALUE!", "#REF!", "#NAME?", "#NUM!")
)
CODES_ERREUR = {"#DIV/0!", "#N/A", "#VALUE!", "#REF!", "#NAME?", "#NUM!", "#NULL!", "#SPILL!", "#CALC!"}


class _Leve(Exception):
    """Propagation interne d'une erreur Excel (#DIV/0!…)."""

    def __init__(self, erreur: ErreurExcel):
        self.erreur = erreur


@dataclass
class Plage:
    """Bloc rectangulaire de valeurs. `origine` = (feuille, ligne, colonne) si c'est une vraie plage."""

    lignes: list[list[Any]]
    origine: tuple[str, int, int] | None = None

    @property
    def nl(self) -> int:
        return len(self.lignes)

    @property
    def nc(self) -> int:
        return len(self.lignes[0]) if self.lignes else 0

    def plat(self):
        for ligne in self.lignes:
            yield from ligne


# --------------------------------------------------------------------------- références

MAX_LIGNES, MAX_COLONNES = 1048576, 16384


@lru_cache(maxsize=65536)
def col_num(lettres: str) -> int:
    n = 0
    for c in lettres.upper():
        n = n * 26 + ord(c) - 64
    return n


@lru_cache(maxsize=16384)
def col_lettres(n: int) -> str:
    s = ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


# --------------------------------------------------------------------------- lexique

_LEX = re.compile(
    r"""
    (?P<esp>[ \t\r\n]+)
  | (?P<txt>"(?:[^"]|"")*")
  | (?P<err>\#(?:DIV/0!|N/A|VALUE!|REF!|NAME\?|NUM!|NULL!|SPILL!|CALC!))
  | (?P<ref>
        (?P<feu>(?:'(?:[^']|'')+'|[A-Za-z_\u00C0-\u024F\[\]][\w.\u00C0-\u024F\[\]]*)!)?
        (?: \$?[A-Za-z]{1,3}\$?[1-9][0-9]*(?::\$?[A-Za-z]{1,3}\$?[1-9][0-9]*)?(?![\w(.])
          | \$?[A-Za-z]{1,3}:\$?[A-Za-z]{1,3}(?![\w(.])
          | \$?[1-9][0-9]*:\$?[1-9][0-9]*(?![\w(.]) )
    )
  | (?P<num>(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)
  | (?P<fct>[A-Za-z_\u00C0-\u024F][\w.\u00C0-\u024F]*\()
  | (?P<nom>(?:'(?:[^']|'')+'!|[A-Za-z_\u00C0-\u024F][\w.\u00C0-\u024F]*!)?[A-Za-z_\\\u00C0-\u024F][\w.\\?\u00C0-\u024F]*(?:\[.*?\]+)?)
  | (?P<op><=|>=|<>|[-+*/^&=<>%(),;{}@:])
    """,
    re.VERBOSE,
)


def _lexemes(texte: str) -> list[tuple[str, str]]:
    pos, sortie = 0, []
    while pos < len(texte):
        m = _LEX.match(texte, pos)
        if not m:
            raise FormuleNonPriseEnCharge("Écriture de formule non reconnue.")
        genre = m.lastgroup
        if genre == "feu":
            genre = "ref"
        if m.group("ref") is not None:
            genre = "ref"
        pos = m.end()
        if genre != "esp":
            sortie.append((genre, m.group()))
    return sortie


# --------------------------------------------------------------------------- arbre

# Nœuds : tuples ("num", v) ("txt", v) ("bool", v) ("err", e) ("ref", feuille, l1, c1, l2, c2)
#         ("nom", n) ("fct", NOM, [args]) ("bin", op, a, b) ("un", op, a) ("mat", [[...]]) ("vide",)

_PRIORITE = {"=": 1, "<>": 1, "<": 1, ">": 1, "<=": 1, ">=": 1, "&": 2, "+": 3, "-": 3, "*": 4, "/": 4, "^": 5}


class _Analyseur:
    def __init__(self, lexemes, feuille: str):
        self.l, self.i, self.feuille = lexemes, 0, feuille

    def voir(self):
        return self.l[self.i] if self.i < len(self.l) else (None, None)

    def prendre(self):
        x = self.voir()
        self.i += 1
        return x

    def exiger(self, op):
        if self.prendre() != ("op", op):
            raise FormuleNonPriseEnCharge("Parenthèses ou séparateurs de formule non reconnus.")

    def expr(self, mini=0):
        a = self.unaire()
        while True:
            g, v = self.voir()
            if g != "op" or v not in _PRIORITE or _PRIORITE[v] <= mini:
                return a
            self.prendre()
            a = ("bin", v, a, self.expr(_PRIORITE[v]))  # tous les opérateurs Excel : associatifs à gauche

    def unaire(self):
        g, v = self.voir()
        if g == "op" and v in "+-@" and v:
            self.prendre()
            # Dans Excel le moins unaire passe avant la puissance : -2^2 = 4.
            return ("un", v, self.unaire())
        return self.postfixe()

    def postfixe(self):
        a = self.atome()
        while self.voir() == ("op", "%"):
            self.prendre()
            a = ("un", "%", a)
        if self.voir() == ("op", ":"):
            raise FormuleNonPriseEnCharge("Plage construite dynamiquement (opérateur « : » entre expressions).")
        return a

    def atome(self):
        g, v = self.prendre()
        if g == "num":
            return ("num", float(v))
        if g == "txt":
            return ("txt", v[1:-1].replace('""', '"'))
        if g == "err":
            return ("err", ErreurExcel(v))
        if g == "ref":
            return analyser_reference(v, self.feuille)
        if g == "fct":
            nom = v[:-1].upper()
            for prefixe in ("_XLFN._XLWS.", "_XLFN.", "_XLWS."):
                nom = nom.removeprefix(prefixe)
            args = []
            if self.voir() == ("op", ")"):
                self.prendre()
                return ("fct", nom, args)
            while True:
                if self.voir()[1] in (",", ")") and self.voir()[0] == "op":
                    args.append(("vide",))
                else:
                    args.append(self.expr())
                g2, v2 = self.prendre()
                if (g2, v2) == ("op", ")"):
                    return ("fct", nom, args)
                if (g2, v2) != ("op", ","):
                    raise FormuleNonPriseEnCharge("Arguments de fonction non reconnus.")
        if g == "nom":
            haut = v.upper()
            if haut in ("TRUE", "FALSE"):
                return ("bool", haut == "TRUE")
            if "[" in v:
                raise FormuleNonPriseEnCharge("Référence structurée de tableau (Tableau[Colonne]).")
            return ("nom", v.split("!")[-1].upper())
        if (g, v) == ("op", "("):
            a = self.expr()
            self.exiger(")")
            return a
        if (g, v) == ("op", "{"):
            lignes, ligne = [], []
            while True:
                ligne.append(self.expr())
                g2, v2 = self.prendre()
                if v2 == ",":
                    continue
                if v2 == ";":
                    lignes.append(ligne)
                    ligne = []
                    continue
                if v2 == "}":
                    lignes.append(ligne)
                    return ("mat", lignes)
                raise FormuleNonPriseEnCharge("Constante matricielle non reconnue.")
        raise FormuleNonPriseEnCharge("Formule incomplète ou non reconnue.")


def analyser_reference(texte: str, feuille: str):
    if "!" in texte:
        f, texte = texte.rsplit("!", 1)
        if f.startswith("'"):
            f = f[1:-1].replace("''", "'")
        if "[" in f:
            raise FormuleNonPriseEnCharge("Lien vers un autre classeur : le moteur doit être autonome.")
        feuille = f
    t = texte.replace("$", "").upper()
    a, _, b = t.partition(":")
    b = b or a

    def couper(x):
        m = re.fullmatch(r"([A-Z]*)(\d*)", x)
        return m.group(1), m.group(2)

    ca, la = couper(a)
    cb, lb = couper(b)
    l1, l2 = (int(la) if la else 1), (int(lb) if lb else MAX_LIGNES)
    c1, c2 = (col_num(ca) if ca else 1), (col_num(cb) if cb else MAX_COLONNES)
    return ("ref", feuille, min(l1, l2), min(c1, c2), max(l1, l2), max(c1, c2))


@lru_cache(maxsize=100_000)
def analyser(formule: str, feuille: str):
    """Transforme « =… » en arbre. Lève FormuleNonPriseEnCharge si l'écriture n'est pas gérée."""
    p = _Analyseur(_lexemes(formule.lstrip("=")), feuille)
    arbre = p.expr()
    if p.i != len(p.l):
        if p.voir()[0] == "op" and p.voir()[1] == ",":
            raise FormuleNonPriseEnCharge("Union de plages.")
        raise FormuleNonPriseEnCharge("Formule partiellement reconnue (intersection de plages ?).")
    return arbre


def parcourir(arbre):
    """Tous les nœuds de l'arbre."""
    pile = [arbre]
    while pile:
        n = pile.pop()
        yield n
        if n[0] == "fct":
            pile.extend(n[2])
        elif n[0] == "bin":
            pile.extend(n[2:])
        elif n[0] == "un":
            pile.append(n[2])
        elif n[0] == "mat":
            for ligne in n[1]:
                pile.extend(ligne)


# --------------------------------------------------------------------------- conversions


def nombre(v) -> float:
    if isinstance(v, bool):
        return 1.0 if v else 0.0
    if isinstance(v, (int, float)):
        return float(v)
    if v is None:
        return 0.0
    if isinstance(v, ErreurExcel):
        raise _Leve(v)
    if isinstance(v, str):
        t = v.strip().replace("\u00a0", "").replace(" ", "")
        if re.fullmatch(r"[+-]?(\d+([.,]\d*)?|[.,]\d+)([eE][+-]?\d+)?%?", t):
            p = t.endswith("%")
            x = float(t.rstrip("%").replace(",", "."))
            return x / 100 if p else x
        raise _Leve(VALEUR)
    raise _Leve(VALEUR)


# Excel écrit les nombres et VRAI/FAUX dans la langue du poste quand il les colle dans un texte ("a"&1,5).
# La langue du classeur est détectée à l'intégration en comparant aux valeurs calculées par Excel.
_LANGUE: ContextVar[str] = ContextVar("langue", default="en")


def texte(v) -> str:
    if isinstance(v, ErreurExcel):
        raise _Leve(v)
    if v is None:
        return ""
    fr = _LANGUE.get() == "fr"
    if isinstance(v, bool):
        return ("VRAI" if v else "FAUX") if fr else ("TRUE" if v else "FALSE")
    if isinstance(v, (int, float)):
        if float(v).is_integer() and abs(v) < 1e15:
            return str(int(v))
        t = f"{v:.15g}"
        return t.replace(".", ",") if fr else t
    return str(v)


def logique(v) -> bool:
    if isinstance(v, ErreurExcel):
        raise _Leve(v)
    if isinstance(v, str):
        if v.upper() in ("TRUE", "VRAI"):
            return True
        if v.upper() in ("FALSE", "FAUX"):
            return False
        raise _Leve(VALEUR)
    return bool(v) if v is not None else False


def _15(x: float) -> float:
    """Excel compare les nombres sur 15 chiffres significatifs."""
    return float(f"{x:.15g}") if math.isfinite(x) else x


def _rang(v) -> int:
    return 2 if isinstance(v, bool) else 1 if isinstance(v, str) else 0


def comparer(a, b) -> int:
    if isinstance(a, ErreurExcel):
        raise _Leve(a)
    if isinstance(b, ErreurExcel):
        raise _Leve(b)
    if a is None:
        a = "" if isinstance(b, str) else False if isinstance(b, bool) else 0.0
    if b is None:
        b = "" if isinstance(a, str) else False if isinstance(a, bool) else 0.0
    if _rang(a) != _rang(b):
        return -1 if _rang(a) < _rang(b) else 1
    if isinstance(a, str):
        a, b = a.casefold(), b.casefold()
    elif not isinstance(a, bool):
        a, b = _15(float(a)), _15(float(b))
    return (a > b) - (a < b)


def _fini(x: float) -> float:
    if isinstance(x, complex) or math.isnan(x) or math.isinf(x):
        raise _Leve(NOMBRE)
    return x


def _puissance(a: float, b: float) -> float:
    if a == 0 and b == 0:
        raise _Leve(NOMBRE)
    if a == 0 and b < 0:
        raise _Leve(DIV0)
    try:
        r = a**b
    except OverflowError:
        raise _Leve(NOMBRE) from None
    return _fini(r)


def _binaire(op: str, a, b):
    if op in ("=", "<>", "<", ">", "<=", ">="):
        c = comparer(a, b)
        return {"=": c == 0, "<>": c != 0, "<": c < 0, ">": c > 0, "<=": c <= 0, ">=": c >= 0}[op]
    if op == "&":
        return texte(a) + texte(b)
    x, y = nombre(a), nombre(b)
    if op == "+":
        return _fini(x + y)
    if op == "-":
        return _fini(x - y)
    if op == "*":
        return _fini(x * y)
    if op == "/":
        if y == 0:
            raise _Leve(DIV0)
        return _fini(x / y)
    return _puissance(x, y)


# --------------------------------------------------------------------------- fonctions

FONCTIONS: dict[str, Callable] = {}
MATRICIELLES: set[str] = set()  # arguments évalués en matrice même hors formule matricielle
VOLATILES = {"NOW", "TODAY", "RAND", "RANDBETWEEN", "RANDARRAY"}
REFERENCES_DYNAMIQUES = {"OFFSET", "INDIRECT"}
PARESSEUSES = {"IF", "IFERROR", "IFNA", "IFS", "SWITCH", "CHOOSE", "ROW", "COLUMN", "ROWS", "COLUMNS",
               "OFFSET", "INDIRECT", "ISBLANK", "ISERROR", "ISERR", "ISNA", "ISNUMBER", "ISTEXT", "ISLOGICAL",
               "ISNONTEXT", "AND", "OR", "XOR"}


def _f(*noms, matrice=False):
    def deco(fn):
        for n in noms:
            FONCTIONS[n] = fn
            if matrice:
                MATRICIELLES.add(n)
        return fn

    return deco


def fonctions_prises_en_charge() -> set[str]:
    return set(FONCTIONS) | PARESSEUSES


def _nombres(args):
    """Règle Excel : dans une plage, textes, logiques et vides sont ignorés ; en argument direct ils comptent."""
    for a in args:
        if isinstance(a, Plage):
            for v in a.plat():
                if isinstance(v, ErreurExcel):
                    raise _Leve(v)
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    yield float(v)
        else:
            yield nombre(a)


def _scalaire(v):
    if isinstance(v, Plage):
        return v.lignes[0][0]
    return v


def _s(args, i, defaut=None):
    if i >= len(args) or args[i] is None:
        return defaut
    return _scalaire(args[i])


def _math1(nom, fn, domaine=None):
    def f(x):
        x = nombre(_scalaire(x))
        if domaine and not domaine(x):
            raise _Leve(NOMBRE)
        try:
            return _fini(fn(x))
        except (OverflowError, ValueError):
            raise _Leve(NOMBRE) from None

    FONCTIONS[nom] = f


for _nom, _fn, _dom in [
    ("ABS", abs, None), ("SQRT", math.sqrt, lambda x: x >= 0), ("EXP", math.exp, None),
    ("LN", math.log, lambda x: x > 0), ("LOG10", math.log10, lambda x: x > 0),
    ("SIN", math.sin, None), ("COS", math.cos, None), ("TAN", math.tan, None),
    ("ASIN", math.asin, lambda x: -1 <= x <= 1), ("ACOS", math.acos, lambda x: -1 <= x <= 1),
    ("ATAN", math.atan, None), ("SINH", math.sinh, None), ("COSH", math.cosh, None), ("TANH", math.tanh, None),
    ("ASINH", math.asinh, None), ("ACOSH", math.acosh, lambda x: x >= 1), ("ATANH", math.atanh, lambda x: -1 < x < 1),
    ("DEGREES", math.degrees, None), ("RADIANS", math.radians, None), ("SIGN", lambda x: float((x > 0) - (x < 0)), None),
    ("INT", lambda x: float(math.floor(x)), None),
    ("EVEN", lambda x: math.copysign(2.0 * math.ceil(_15(abs(x) / 2)), x) if x else 0.0, None),
    ("ODD", lambda x: math.copysign(2.0 * math.ceil(_15((abs(x) - 1) / 2)) + 1 if abs(x) > 1 else 1.0, x or 1), None),
    ("FACT", lambda x: float(math.factorial(int(x))), lambda x: 0 <= x <= 170),
    ("SQRTPI", lambda x: math.sqrt(x * math.pi), lambda x: x >= 0),
]:
    _math1(_nom, _fn, _dom)


def _arrondi(x: float, n: int, mode: str) -> float:
    """Arrondis Excel : demi vers l'extérieur, sur la valeur à 15 chiffres (et non l'arrondi binaire de Python)."""
    from decimal import ROUND_DOWN, ROUND_HALF_UP, ROUND_UP, Decimal, localcontext

    if x == 0:
        return 0.0
    with localcontext() as ctx:
        ctx.prec = 60
        d = Decimal(f"{x:.15g}")
        q = Decimal(1).scaleb(-n)
        m = {"proche": ROUND_HALF_UP, "haut": ROUND_UP, "bas": ROUND_DOWN}[mode]
        return float((d / q).quantize(Decimal(1), rounding=m) * q)


@_f("ROUND")
def _round(x, n=0.0):
    return _arrondi(nombre(_scalaire(x)), int(nombre(_scalaire(n))), "proche")


@_f("ROUNDUP")
def _roundup(x, n=0.0):
    return _arrondi(nombre(_scalaire(x)), int(nombre(_scalaire(n))), "haut")


@_f("ROUNDDOWN", "TRUNC")
def _rounddown(x, n=0.0):
    return _arrondi(nombre(_scalaire(x)), int(nombre(_scalaire(n))), "bas")


@_f("MROUND")
def _mround(x, m):
    x, m = nombre(_scalaire(x)), nombre(_scalaire(m))
    if m == 0:
        return 0.0
    if x * m < 0:
        raise _Leve(NOMBRE)
    return _arrondi(x / m, 0, "proche") * m


@_f("CEILING")
def _ceiling(x, m):
    x, m = nombre(_scalaire(x)), nombre(_scalaire(m))
    if m == 0:
        return 0.0
    if x > 0 > m:
        raise _Leve(NOMBRE)
    return math.ceil(_15(x / m)) * m


@_f("FLOOR")
def _floor(x, m):
    x, m = nombre(_scalaire(x)), nombre(_scalaire(m))
    if m == 0:
        if x == 0:
            return 0.0
        raise _Leve(DIV0)
    if x > 0 > m:
        raise _Leve(NOMBRE)
    return math.floor(_15(x / m)) * m


@_f("CEILING.MATH")
def _ceiling_math(x, m=None, mode=0.0):
    x = nombre(_scalaire(x))
    m = abs(nombre(_scalaire(m))) if m is not None else 1.0
    if m == 0:
        return 0.0
    q = _15(x / m)
    return (math.floor(q) if x < 0 and nombre(_scalaire(mode)) else math.ceil(q)) * m


@_f("FLOOR.MATH")
def _floor_math(x, m=None, mode=0.0):
    x = nombre(_scalaire(x))
    m = abs(nombre(_scalaire(m))) if m is not None else 1.0
    if m == 0:
        return 0.0
    q = _15(x / m)
    return (math.ceil(q) if x < 0 and nombre(_scalaire(mode)) else math.floor(q)) * m


@_f("MOD")
def _mod(a, b):
    a, b = nombre(_scalaire(a)), nombre(_scalaire(b))
    if b == 0:
        raise _Leve(DIV0)
    return a - b * math.floor(_15(a / b))


@_f("QUOTIENT")
def _quotient(a, b):
    a, b = nombre(_scalaire(a)), nombre(_scalaire(b))
    if b == 0:
        raise _Leve(DIV0)
    return float(math.trunc(_15(a / b)))


@_f("POWER")
def _power(a, b):
    return _puissance(nombre(_scalaire(a)), nombre(_scalaire(b)))


@_f("LOG")
def _log(x, base=10.0):
    x, base = nombre(_scalaire(x)), nombre(_scalaire(base))
    if x <= 0 or base <= 0:
        raise _Leve(NOMBRE)
    if base == 1:
        raise _Leve(DIV0)
    return math.log10(x) if base == 10 else math.log(x) / math.log(base)


@_f("ATAN2")
def _atan2(x, y):
    x, y = nombre(_scalaire(x)), nombre(_scalaire(y))
    if x == y == 0:
        raise _Leve(DIV0)
    return math.atan2(y, x)


@_f("PI")
def _pi():
    return math.pi


@_f("SUM")
def _sum(*a):
    return _fini(math.fsum(_nombres(a)))


@_f("SUMSQ")
def _sumsq(*a):
    return _fini(math.fsum(x * x for x in _nombres(a)))


@_f("PRODUCT")
def _product(*a):
    v = list(_nombres(a))
    return _fini(math.prod(v)) if v else 0.0


@_f("AVERAGE")
def _average(*a):
    v = list(_nombres(a))
    if not v:
        raise _Leve(DIV0)
    return math.fsum(v) / len(v)


@_f("MEDIAN")
def _median(*a):
    v = sorted(_nombres(a))
    if not v:
        raise _Leve(NOMBRE)
    m = len(v) // 2
    return v[m] if len(v) % 2 else (v[m - 1] + v[m]) / 2


@_f("MIN")
def _min(*a):
    return min(_nombres(a), default=0.0)


@_f("MAX")
def _max(*a):
    return max(_nombres(a), default=0.0)


@_f("SMALL")
def _small(p, k):
    v, k = sorted(_nombres([p])), int(nombre(_scalaire(k)))
    if not 1 <= k <= len(v):
        raise _Leve(NOMBRE)
    return v[k - 1]


@_f("LARGE")
def _large(p, k):
    v, k = sorted(_nombres([p]), reverse=True), int(nombre(_scalaire(k)))
    if not 1 <= k <= len(v):
        raise _Leve(NOMBRE)
    return v[k - 1]


@_f("RANK", "RANK.EQ")
def _rank(x, p, ordre=0.0):
    x, v = nombre(_scalaire(x)), list(_nombres([p]))
    if x not in v:
        raise _Leve(NA)
    return float(1 + sum(1 for y in v if (y < x if nombre(_scalaire(ordre)) else y > x)))


@_f("COUNT")
def _count(*a):
    n = 0
    for x in a:
        if isinstance(x, Plage):
            n += sum(1 for v in x.plat() if isinstance(v, (int, float)) and not isinstance(v, bool))
        elif isinstance(x, (int, float)):
            n += 1
    return float(n)


@_f("COUNTA")
def _counta(*a):
    return float(sum(sum(1 for v in x.plat() if v is not None) if isinstance(x, Plage) else 1 for x in a))


@_f("COUNTBLANK")
def _countblank(p):
    return float(sum(1 for v in p.plat() if v is None or v == ""))


def _critere(c) -> Callable[[Any], bool]:
    c = _scalaire(c)
    if isinstance(c, str):
        m = re.match(r"(<=|>=|<>|<|>|=)?(.*)", c, re.S)
        op, reste = m.group(1) or "=", m.group(2)
        try:
            cible: Any = nombre(reste) if reste.strip() else ""
        except _Leve:
            cible = {"TRUE": True, "FALSE": False}.get(reste.upper(), reste)
        if isinstance(cible, str) and op in ("=", "<>") and re.search(r"[*?]", cible):
            motif = re.compile(
                "".join({"*": ".*", "?": "."}.get(ch, re.escape(ch)) for ch in cible), re.I | re.S)
            return lambda v: (isinstance(v, str) and bool(motif.fullmatch(v))) == (op == "=")
    else:
        op, cible = "=", 0.0 if c is None else c

    def test(v):
        if isinstance(v, ErreurExcel):
            return False
        if cible == "" and isinstance(cible, str):
            return (v is None or v == "") == (op == "=")
        if v is None:
            return op == "<>"
        if _rang(v) != _rang(cible):
            return op == "<>"
        r = comparer(v, cible)
        return {"=": r == 0, "<>": r != 0, "<": r < 0, ">": r > 0, "<=": r <= 0, ">=": r >= 0}[op]

    return test


def _p(x) -> Plage:
    return x if isinstance(x, Plage) else Plage([[x]])


def _filtre(paires) -> list[bool]:
    masque = None
    for plage, crit in paires:
        t = _critere(crit)
        m = [t(v) for v in _p(plage).plat()]
        if masque is not None and len(m) != len(masque):
            raise _Leve(VALEUR)
        masque = m if masque is None else [a and b for a, b in zip(masque, m)]
    return masque or []


def _choisis(somme, masque):
    v = list(_p(somme).plat())
    if len(v) != len(masque):
        raise _Leve(VALEUR)
    for x, ok in zip(v, masque):
        if ok:
            if isinstance(x, ErreurExcel):
                raise _Leve(x)
            if isinstance(x, (int, float)) and not isinstance(x, bool):
                yield float(x)


@_f("COUNTIF")
def _countif(p, c):
    return float(sum(_filtre([(p, c)])))


@_f("COUNTIFS")
def _countifs(*a):
    return float(sum(_filtre(list(zip(a[::2], a[1::2])))))


@_f("SUMIF")
def _sumif(p, c, s=None):
    return math.fsum(_choisis(s if s is not None else p, _filtre([(p, c)])))


@_f("SUMIFS")
def _sumifs(s, *a):
    return math.fsum(_choisis(s, _filtre(list(zip(a[::2], a[1::2])))))


def _moy(v):
    v = list(v)
    if not v:
        raise _Leve(DIV0)
    return math.fsum(v) / len(v)


@_f("AVERAGEIF")
def _averageif(p, c, s=None):
    return _moy(_choisis(s if s is not None else p, _filtre([(p, c)])))


@_f("AVERAGEIFS")
def _averageifs(s, *a):
    return _moy(_choisis(s, _filtre(list(zip(a[::2], a[1::2])))))


@_f("MINIFS")
def _minifs(s, *a):
    return min(_choisis(s, _filtre(list(zip(a[::2], a[1::2])))), default=0.0)


@_f("MAXIFS")
def _maxifs(s, *a):
    return max(_choisis(s, _filtre(list(zip(a[::2], a[1::2])))), default=0.0)


@_f("SUMPRODUCT", matrice=True)
def _sumproduct(*a):
    ps = [_p(x) for x in a]
    if len({(p.nl, p.nc) for p in ps}) != 1:
        raise _Leve(VALEUR)
    total = []
    for t in zip(*(p.plat() for p in ps)):
        for v in t:
            if isinstance(v, ErreurExcel):
                raise _Leve(v)
        total.append(math.prod(float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else 0.0 for v in t))
    return _fini(math.fsum(total))


@_f("NOT")
def _not(x):
    return not logique(_scalaire(x))


@_f("TRUE")
def _true():
    return True


@_f("FALSE")
def _false():
    return False


@_f("NA")
def _na():
    raise _Leve(NA)


@_f("N")
def _n(x):
    x = _scalaire(x)
    if isinstance(x, ErreurExcel):
        raise _Leve(x)
    return nombre(x) if isinstance(x, (int, float)) else 0.0


@_f("ISEVEN")
def _iseven(x):
    return math.trunc(nombre(_scalaire(x))) % 2 == 0


@_f("ISODD")
def _isodd(x):
    return math.trunc(nombre(_scalaire(x))) % 2 == 1


# --- recherche


def _egal_recherche(cle, v, jokers=False) -> bool:
    if v is None or isinstance(v, ErreurExcel) or _rang(cle) != _rang(v):
        return False
    if jokers and isinstance(cle, str) and re.search(r"[*?]", cle):
        return _critere(cle)(v)
    return comparer(cle, v) == 0


def _position(cle, valeurs: list, mode: int) -> int:
    """MATCH. mode 0 exact, 1 plus grand ≤, -1 plus petit ≥. Renvoie un indice base 0 ou lève #N/A."""
    if isinstance(cle, ErreurExcel):
        raise _Leve(cle)
    if cle is None:
        cle = 0.0
    if mode == 0:
        for i, v in enumerate(valeurs):
            if _egal_recherche(cle, v, True):
                return i
        raise _Leve(NA)
    if mode > 0:
        # Même recherche dichotomique qu'Excel (données supposées triées croissantes).
        bas, haut, trouve = 0, len(valeurs) - 1, -1
        while bas <= haut:
            m = (bas + haut) // 2
            k = m
            while k <= haut and (valeurs[k] is None or isinstance(valeurs[k], ErreurExcel)
                                 or _rang(valeurs[k]) != _rang(cle)):
                k += 1
            if k > haut:
                haut = m - 1
                continue
            if comparer(valeurs[k], cle) <= 0:
                trouve, bas = k, k + 1
            else:
                haut = m - 1
        if trouve < 0:
            raise _Leve(NA)
        return trouve
    trouve = -1
    for i, v in enumerate(valeurs):
        if v is None or isinstance(v, ErreurExcel) or _rang(v) != _rang(cle):
            continue
        if comparer(v, cle) >= 0:
            trouve = i
        else:
            break
    if trouve < 0:
        raise _Leve(NA)
    return trouve


@_f("MATCH")
def _match(cle, p, mode=1.0):
    p, m = _p(p), nombre(_scalaire(mode))
    if p.nl > 1 and p.nc > 1:
        raise _Leve(NA)
    return float(_position(_scalaire(cle), list(p.plat()), (m > 0) - (m < 0)) + 1)


@_f("VLOOKUP")
def _vlookup(cle, t, col, approx=True):
    t, k = _p(t), int(nombre(_scalaire(col)))
    if k < 1:
        raise _Leve(VALEUR)
    if k > t.nc:
        raise _Leve(REF)
    i = _position(_scalaire(cle), [li[0] for li in t.lignes], 1 if logique(_scalaire(approx)) else 0)
    return t.lignes[i][k - 1]


@_f("HLOOKUP")
def _hlookup(cle, t, lig, approx=True):
    t, k = _p(t), int(nombre(_scalaire(lig)))
    if k < 1:
        raise _Leve(VALEUR)
    if k > t.nl:
        raise _Leve(REF)
    return t.lignes[k - 1][_position(_scalaire(cle), t.lignes[0], 1 if logique(_scalaire(approx)) else 0)]


@_f("LOOKUP")
def _lookup(cle, p, r=None):
    p = _p(p)
    if r is None:
        if p.nl >= p.nc:
            source, cible = [li[0] for li in p.lignes], [li[-1] for li in p.lignes]
        else:
            source, cible = p.lignes[0], p.lignes[-1]
    else:
        source, cible = list(p.plat()), list(_p(r).plat())
    return cible[_position(_scalaire(cle), source, 1)]


def _xposition(cle, valeurs, mode, sens):
    cle = _scalaire(cle)
    if isinstance(cle, ErreurExcel):
        raise _Leve(cle)
    ordre = range(len(valeurs)) if sens >= 0 else range(len(valeurs) - 1, -1, -1)
    if abs(sens) == 2:
        ordre = range(len(valeurs))
    for i in ordre:
        if _egal_recherche(cle if cle is not None else 0.0, valeurs[i], mode == 2):
            return i
    if mode in (-1, 1):
        cands = [i for i in ordre if valeurs[i] is not None and not isinstance(valeurs[i], ErreurExcel)
                 and _rang(valeurs[i]) == _rang(cle) and (comparer(valeurs[i], cle) < 0) == (mode == -1)]
        if cands:
            meilleur = cands[0]
            for i in cands[1:]:
                c = comparer(valeurs[i], valeurs[meilleur])
                if (c > 0 and mode == -1) or (c < 0 and mode == 1):
                    meilleur = i
            return meilleur
    return None


@_f("XMATCH")
def _xmatch(cle, p, mode=0.0, sens=1.0):
    i = _xposition(cle, list(_p(p).plat()), int(nombre(_scalaire(mode))), int(nombre(_scalaire(sens))))
    if i is None:
        raise _Leve(NA)
    return float(i + 1)


@_f("XLOOKUP")
def _xlookup(cle, p, r, sinon=None, mode=0.0, sens=1.0):
    p, r = _p(p), _p(r)
    i = _xposition(cle, list(p.plat()), int(nombre(_scalaire(mode))), int(nombre(_scalaire(sens))))
    if i is None:
        if sinon is None:
            raise _Leve(NA)
        return _scalaire(sinon)
    bloc = [r.lignes[i]] if p.nc == 1 else [[li[i]] for li in r.lignes]
    return bloc[0][0] if len(bloc) == 1 and len(bloc[0]) == 1 else Plage(bloc)


@_f("INDEX")
def _index(p, lig=0.0, col=None):
    p = _p(p)
    i = int(nombre(_scalaire(lig)))
    j = None if col is None else int(nombre(_scalaire(col)))
    if j is None:
        if p.nl == 1 and p.nc > 1:
            i, j = 1, i
        else:
            j = 1 if p.nc == 1 else 0
    if i < 0 or j < 0:
        raise _Leve(VALEUR)
    if i > p.nl or j > p.nc:
        raise _Leve(REF)
    if i and j:
        return p.lignes[i - 1][j - 1]
    lignes = p.lignes if not i else [p.lignes[i - 1]]
    return Plage([li if not j else [li[j - 1]] for li in lignes])


# --- texte


@_f("CONCATENATE")
def _concatenate(*a):
    return "".join(texte(_scalaire(x)) for x in a)


@_f("CONCAT")
def _concat(*a):
    return "".join(texte(v) for x in a for v in _p(x).plat())


@_f("TEXTJOIN")
def _textjoin(sep, ignorer, *a):
    v = [texte(v) for x in a for v in _p(x).plat()]
    return texte(_scalaire(sep)).join(t for t in v if t or not logique(_scalaire(ignorer)))


@_f("LEFT")
def _left(t, n=1.0):
    return texte(_scalaire(t))[: max(0, int(nombre(_scalaire(n))))]


@_f("RIGHT")
def _right(t, n=1.0):
    n = int(nombre(_scalaire(n)))
    return texte(_scalaire(t))[-n:] if n > 0 else ""


@_f("MID")
def _mid(t, d, n):
    d, n = int(nombre(_scalaire(d))), int(nombre(_scalaire(n)))
    if d < 1 or n < 0:
        raise _Leve(VALEUR)
    return texte(_scalaire(t))[d - 1: d - 1 + n]


@_f("LEN")
def _len(t):
    return float(len(texte(_scalaire(t))))


@_f("UPPER")
def _upper(t):
    return texte(_scalaire(t)).upper()


@_f("LOWER")
def _lower(t):
    return texte(_scalaire(t)).lower()


@_f("TRIM")
def _trim(t):
    return re.sub(" +", " ", texte(_scalaire(t))).strip(" ")


@_f("VALUE")
def _value(t):
    return nombre(_scalaire(t))


@_f("EXACT")
def _exact(a, b):
    return texte(_scalaire(a)) == texte(_scalaire(b))


@_f("REPT")
def _rept(t, n):
    return texte(_scalaire(t)) * int(nombre(_scalaire(n)))


@_f("FIND")
def _find(a, t, d=1.0):
    i = texte(_scalaire(t)).find(texte(_scalaire(a)), int(nombre(_scalaire(d))) - 1)
    if i < 0:
        raise _Leve(VALEUR)
    return float(i + 1)


@_f("SEARCH")
def _search(a, t, d=1.0):
    a = texte(_scalaire(a))
    motif = "".join({"*": ".*?", "?": "."}.get(c, re.escape(c)) for c in a)
    m = re.compile(motif, re.I | re.S).search(texte(_scalaire(t)), int(nombre(_scalaire(d))) - 1)
    if not m:
        raise _Leve(VALEUR)
    return float(m.start() + 1)


@_f("SUBSTITUTE")
def _substitute(t, a, b, k=None):
    t, a, b = (texte(_scalaire(x)) for x in (t, a, b))
    if not a:
        return t
    if k is None:
        return t.replace(a, b)
    parts, k = t.split(a), int(nombre(_scalaire(k)))
    if k > len(parts) - 1:
        return t
    return a.join(parts[:k]) + b + a.join(parts[k:])


# --- matrices et régressions


def _mat(p) -> list[list[float]]:
    m = []
    for ligne in _p(p).lignes:
        for v in ligne:
            if isinstance(v, ErreurExcel):
                raise _Leve(v)
            if not isinstance(v, (int, float)) or isinstance(v, bool):
                raise _Leve(VALEUR)
        m.append([float(v) for v in ligne])
    return m


@_f("TRANSPOSE", matrice=True)
def _transpose(p):
    return Plage([list(c) for c in zip(*_p(p).lignes)])


@_f("MMULT", matrice=True)
def _mmult(a, b):
    a, b = _mat(a), _mat(b)
    if len(a[0]) != len(b):
        raise _Leve(VALEUR)
    return Plage([[math.fsum(x * y for x, y in zip(li, co)) for co in zip(*b)] for li in a])


def _pivot(m, second):
    """Élimination de Gauss à pivot partiel. Renvoie (déterminant, second membre réduit)."""
    n, det = len(m), 1.0
    m = [li[:] for li in m]
    b = [li[:] for li in second]
    for i in range(n):
        p = max(range(i, n), key=lambda k: abs(m[k][i]))
        if m[p][i] == 0:
            return 0.0, None
        if p != i:
            m[i], m[p], b[i], b[p], det = m[p], m[i], b[p], b[i], -det
        det *= m[i][i]
        for k in range(n):
            if k != i and m[k][i]:
                f = m[k][i] / m[i][i]
                m[k] = [x - f * y for x, y in zip(m[k], m[i])]
                b[k] = [x - f * y for x, y in zip(b[k], b[i])]
    return det, [[x / m[i][i] for x in b[i]] for i in range(n)]


@_f("MDETERM", matrice=True)
def _mdeterm(p):
    m = _mat(p)
    if len(m) != len(m[0]):
        raise _Leve(VALEUR)
    return _pivot(m, [[] for _ in m])[0]


@_f("MINVERSE", matrice=True)
def _minverse(p):
    m = _mat(p)
    if len(m) != len(m[0]):
        raise _Leve(VALEUR)
    _, inv = _pivot(m, [[float(i == j) for j in range(len(m))] for i in range(len(m))])
    if inv is None:
        raise _Leve(NOMBRE)
    return Plage(inv)


def _regression(ys, xs):
    y, x = list(_p(ys).plat()), list(_p(xs).plat())
    if len(x) != len(y):
        raise _Leve(NA)
    c = [(float(a), float(b)) for a, b in zip(x, y)
         if all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (a, b))]
    if len(c) < 2:
        raise _Leve(DIV0)
    mx, my = math.fsum(a for a, _ in c) / len(c), math.fsum(b for _, b in c) / len(c)
    sxx = math.fsum((a - mx) ** 2 for a, _ in c)
    if sxx == 0:
        raise _Leve(DIV0)
    pente = math.fsum((a - mx) * (b - my) for a, b in c) / sxx
    return pente, my - pente * mx


@_f("SLOPE")
def _slope(y, x):
    return _regression(y, x)[0]


@_f("INTERCEPT")
def _intercept(y, x):
    return _regression(y, x)[1]


@_f("FORECAST", "FORECAST.LINEAR")
def _forecast(x0, y, x):
    a, b = _regression(y, x)
    return a * nombre(_scalaire(x0)) + b


# --------------------------------------------------------------------------- évaluation


class ReferenceCirculaire(Exception):
    pass


class Evaluateur:
    """Évalue un ensemble de cellules.

    cellules : {(feuille, ligne, colonne): valeur ou formule « =… »}
    matrices : {(feuille, ligne, colonne d'ancrage): (nb lignes, nb colonnes)} pour les formules matricielles
    noms     : {NOM: formule ou référence}
    """

    def __init__(self, cellules: dict, noms: dict[str, str] | None = None, matrices: dict | None = None,
                 dimensions: dict[str, tuple[int, int]] | None = None, langue: str = "en"):
        self.cellules = cellules
        self.langue = langue
        self.noms = {k.upper(): v for k, v in (noms or {}).items()}
        self.matrices = matrices or {}
        self._ancre = {}
        for (f, l, c), (nl, nc) in self.matrices.items():
            for i in range(nl):
                for j in range(nc):
                    self._ancre[(f, l + i, c + j)] = (f, l, c)
        # Nom de feuille : Excel ignore la casse.
        self._feuilles = {k[0].casefold(): k[0] for k in cellules}
        self.dimensions = dimensions or {}
        if not self.dimensions:
            for f, l, c in cellules:
                a, b = self.dimensions.get(f, (0, 0))
                self.dimensions[f] = (max(a, l), max(b, c))
        self._memo: dict = {}
        self._blocs: dict = {}
        self._en_cours: set = set()

    # -- accès public

    def valeur(self, feuille: str, ligne: int, colonne: int):
        cle = (self._feuilles.get(feuille.casefold(), feuille), ligne, colonne)
        jeton = _LANGUE.set(self.langue)
        try:
            if cle not in self._memo:
                self._precalculer(cle)
            return self._cellule(cle)
        finally:
            _LANGUE.reset(jeton)

    # -- cellules

    def _est_formule(self, cle):
        v = self.cellules.get(cle)
        return isinstance(v, str) and v.startswith("=") and len(v) > 1

    def _antecedents(self, cle):
        """Antécédents statiques directs qui sont eux-mêmes des formules."""
        ancre = self._ancre.get(cle, cle)
        if not self._est_formule(ancre):
            return []
        try:
            arbre = analyser(self.cellules[ancre], ancre[0])
        except FormuleNonPriseEnCharge:
            return []
        sortie = []
        for ref in references(arbre, self.noms, ancre[0]):
            f = self._feuilles.get(ref[1].casefold(), ref[1])
            ml, mc = self.dimensions.get(f, (0, 0))
            for l in range(ref[2], min(ref[4], ml) + 1):
                for c in range(ref[3], min(ref[5], mc) + 1):
                    k = (f, l, c)
                    if self._est_formule(self._ancre.get(k, k)):
                        sortie.append(k)
        return sortie

    def _precalculer(self, cle):
        """Calcule d'abord les antécédents, sans récursion : les longues chaînes de cellules restent possibles."""
        pile, vus = [(cle, False)], set()
        while pile:
            k, pret = pile.pop()
            if k in self._memo:
                continue
            if pret:
                self._cellule(k)
                continue
            if k in vus:
                continue
            vus.add(k)
            pile.append((k, True))
            pile.extend((a, False) for a in self._antecedents(k) if a not in self._memo and a not in vus)

    def _cellule(self, cle):
        if cle in self._memo:
            return self._memo[cle]
        ancre = self._ancre.get(cle)
        if ancre is not None:
            bloc = self._bloc(ancre)
            i, j = cle[1] - ancre[1], cle[2] - ancre[2]
            if isinstance(bloc, Plage):
                i, j = (0 if bloc.nl == 1 else i), (0 if bloc.nc == 1 else j)
                v = bloc.lignes[i][j] if i < bloc.nl and j < bloc.nc else NA
            else:
                v = bloc
            v = 0.0 if v is None else v
        elif not self._est_formule(cle):
            v = self.cellules.get(cle)
            if isinstance(v, str):
                if v in CODES_ERREUR:
                    return ErreurExcel(v)
                if v.startswith("'="):  # texte commençant par « = »
                    return v[1:]
            return v
        else:
            v = self._calculer(cle, False)
            v = 0.0 if v is None else v  # une formule qui renvoie une cellule vide affiche 0
        self._memo[cle] = v
        return v

    def _bloc(self, ancre):
        if ancre not in self._blocs:
            self._blocs[ancre] = self._calculer(ancre, True)
        return self._blocs[ancre]

    def _calculer(self, cle, matriciel):
        if cle in self._en_cours:
            raise ReferenceCirculaire()
        self._en_cours.add(cle)
        try:
            v = self._ev(analyser(self.cellules[cle], cle[0]), cle, matriciel)
            return v if matriciel else self._intersection(v, cle)
        except _Leve as e:
            return e.erreur
        finally:
            self._en_cours.discard(cle)

    def _plage(self, n) -> Plage:
        _, f, l1, c1, l2, c2 = n
        f = self._feuilles.get(f.casefold(), f)
        if f not in self.dimensions:
            raise _Leve(REF)
        ml, mc = self.dimensions[f]
        # Colonne ou ligne entière : on s'arrête à la zone utilisée.
        if l2 == MAX_LIGNES:
            l2 = max(ml, l1)
        if c2 == MAX_COLONNES:
            c2 = max(mc, c1)
        return Plage([[self._cellule((f, l, c)) for c in range(c1, c2 + 1)] for l in range(l1, l2 + 1)], (f, l1, c1))

    # -- arbre

    def _ref_de(self, n, cle):
        """Nœud référence d'un argument (pour ROW, OFFSET…), ou None."""
        if n[0] == "ref":
            return n
        if n[0] == "nom" and n[1] in self.noms:
            return self._ref_de(analyser(self.noms[n[1]], cle[0]), cle)
        if n[0] == "fct" and n[1] in REFERENCES_DYNAMIQUES:
            return self._ref_dynamique(n[1], n[2], cle)
        return None

    def _ref_dynamique(self, nom, args, cle):
        if nom == "INDIRECT":
            t = texte(_scalaire(self._ev(args[0], cle, False)))
            try:
                a = analyser(t, cle[0])
            except FormuleNonPriseEnCharge:
                raise _Leve(REF) from None
            r = self._ref_de(a, cle)
            if r is None:
                raise _Leve(REF)
            return r
        base = self._ref_de(args[0], cle)
        if base is None:
            raise _Leve(VALEUR)

        def arg(i, d):
            if i >= len(args) or args[i][0] == "vide":
                return d
            return int(nombre(_scalaire(self._ev(args[i], cle, False))))

        _, f, l1, c1, l2, c2 = base
        dl, dc = arg(1, 0), arg(2, 0)
        h, w = arg(3, l2 - l1 + 1), arg(4, c2 - c1 + 1)
        l, c = l1 + dl, c1 + dc
        if h == 0 or w == 0:
            raise _Leve(REF)
        la, lb = sorted((l, l + h - (1 if h > 0 else -1)))
        ca, cb = sorted((c, c + w - (1 if w > 0 else -1)))
        if la < 1 or ca < 1:
            raise _Leve(REF)
        return ("ref", f, la, ca, lb, cb)

    def _ev(self, n, cle, mat):
        g = n[0]
        if g in ("num", "txt", "bool"):
            return n[1]
        if g == "err":
            raise _Leve(n[1])
        if g == "vide":
            return None
        if g == "ref":
            if n[2] == n[4] and n[3] == n[5]:
                f = self._feuilles.get(n[1].casefold(), n[1])
                if f not in self.dimensions:
                    raise _Leve(REF)
                return self._cellule((f, n[2], n[3]))
            return self._plage(n)
        if g == "nom":
            if n[1] not in self.noms:
                raise _Leve(NOM)
            return self._ev(analyser(self.noms[n[1]], cle[0]), cle, mat)
        if g == "mat":
            return Plage([[self._ev(x, cle, mat) for x in ligne] for ligne in n[1]])
        if g == "un":
            v = self._ev(n[2], cle, mat)
            if n[1] == "@":
                return self._intersection(v, cle)
            if n[1] == "+":
                return v
            fn = (lambda x: -nombre(x)) if n[1] == "-" else (lambda x: nombre(x) / 100)
            return self._diffuser(lambda x: fn(x), [v], cle, mat)
        if g == "bin":
            a, b = self._ev(n[2], cle, mat), self._ev(n[3], cle, mat)
            return self._diffuser(lambda x, y: _binaire(n[1], x, y), [a, b], cle, mat)
        return self._fonction(n[1], n[2], cle, mat)

    def _intersection(self, v, cle):
        """Intersection implicite : une plage dans un calcul simple donne la cellule de la même ligne/colonne."""
        if not isinstance(v, Plage):
            return v
        if v.nl == 1 and v.nc == 1 or v.origine is None:
            return v.lignes[0][0]
        f, l, c = v.origine
        if v.nc == 1 and l <= cle[1] < l + v.nl:
            return v.lignes[cle[1] - l][0]
        if v.nl == 1 and c <= cle[2] < c + v.nc:
            return v.lignes[0][cle[2] - c]
        raise _Leve(VALEUR)

    def _diffuser(self, fn, vals, cle, mat):
        if not any(isinstance(v, Plage) for v in vals):
            return fn(*vals)
        if not mat and any(isinstance(v, Plage) and v.origine for v in vals):
            return fn(*(self._intersection(v, cle) for v in vals))
        ps = [_p(v) for v in vals]
        nl, nc = max(p.nl for p in ps), max(p.nc for p in ps)

        def elem(p, i, j):
            i, j = (0 if p.nl == 1 else i), (0 if p.nc == 1 else j)
            return p.lignes[i][j] if i < p.nl and j < p.nc else NA

        def un(i, j):
            try:
                return fn(*(elem(p, i, j) for p in ps))
            except _Leve as e:
                return e.erreur

        return Plage([[un(i, j) for j in range(nc)] for i in range(nl)])

    def _fonction(self, nom, args, cle, mat):
        ev = lambda a: self._ev(a, cle, mat)  # noqa: E731
        sc = lambda a: self._intersection(self._ev(a, cle, False), cle)  # noqa: E731

        if nom in PARESSEUSES:
            return self._paresseuse(nom, args, cle, mat, ev, sc)
        fn = FONCTIONS.get(nom)
        if fn is None:
            raise FormuleNonPriseEnCharge(f"Fonction Excel non prise en charge : {nom}.")
        if nom in MATRICIELLES:
            vals = [self._ev(a, cle, True) for a in args]
        else:
            vals = [ev(a) for a in args]
        # Fonctions scalaires : diffusion en formule matricielle, intersection implicite sinon.
        if nom not in _ACCEPTENT_PLAGES and any(isinstance(v, Plage) for v in vals):
            return self._diffuser(lambda *v: fn(*v), vals, cle, mat)
        for i, v in enumerate(vals):
            if i in _POSITIONS_SCALAIRES.get(nom, ()) and isinstance(v, Plage):
                vals[i] = self._intersection(v, cle) if not mat else v.lignes[0][0]
        # Argument volontairement omis à la fin : on laisse la valeur par défaut de la fonction.
        while vals and vals[-1] is None and args[len(vals) - 1][0] == "vide" and len(vals) > 1:
            vals.pop()
            if nom in ("VLOOKUP", "HLOOKUP"):
                vals.append(False)
                break
            if nom in ("ROUND", "MATCH"):
                vals.append(0.0)
                break
        try:
            return fn(*vals)
        except TypeError:
            raise _Leve(VALEUR) from None

    def _essai(self, f):
        try:
            return f()
        except _Leve as e:
            return e.erreur

    def _paresseuse(self, nom, args, cle, mat, ev, sc):
        if nom == "IF":
            cond = ev(args[0])
            if isinstance(cond, Plage) and (mat or cond.origine is None):
                a = ev(args[1]) if len(args) > 1 else True
                b = ev(args[2]) if len(args) > 2 else False
                return self._diffuser(lambda c, x, y: x if logique(c) else y, [cond, a, b], cle, True)
            if logique(self._intersection(cond, cle)):
                return ev(args[1]) if len(args) > 1 else True
            return ev(args[2]) if len(args) > 2 else False
        if nom in ("IFERROR", "IFNA"):
            vise = (lambda v: isinstance(v, ErreurExcel)) if nom == "IFERROR" else (lambda v: v == NA)
            v = self._essai(lambda: ev(args[0]))
            if isinstance(v, Plage):
                alt = ev(args[1])
                if not mat and v.origine:
                    v = self._essai(lambda: self._intersection(v, cle))
                    return alt if vise(v) else v
                return Plage([[_scalaire(alt) if vise(x) else x for x in li] for li in v.lignes])
            if vise(v):
                return ev(args[1])
            if isinstance(v, ErreurExcel):
                raise _Leve(v)
            return v
        if nom == "IFS":
            for c, v in zip(args[::2], args[1::2]):
                if logique(sc(c)):
                    return ev(v)
            raise _Leve(NA)
        if nom == "SWITCH":
            x, reste = sc(args[0]), args[1:]
            if isinstance(x, ErreurExcel):
                raise _Leve(x)
            while len(reste) >= 2:
                if comparer(x, sc(reste[0])) == 0:
                    return ev(reste[1])
                reste = reste[2:]
            if reste:
                return ev(reste[0])
            raise _Leve(NA)
        if nom == "CHOOSE":
            k = int(nombre(sc(args[0])))
            if not 1 <= k < len(args):
                raise _Leve(VALEUR)
            return ev(args[k])
        if nom in ("AND", "OR", "XOR"):
            vals = []
            for a in args:
                v = ev(a)
                if isinstance(v, Plage):
                    for x in v.plat():
                        if isinstance(x, ErreurExcel):
                            raise _Leve(x)
                        if isinstance(x, (bool, int, float)):
                            vals.append(bool(x))
                else:
                    vals.append(logique(v))
            if not vals:
                raise _Leve(VALEUR)
            return all(vals) if nom == "AND" else any(vals) if nom == "OR" else sum(vals) % 2 == 1
        if nom in ("ROW", "COLUMN"):
            if not args:
                return float(cle[1] if nom == "ROW" else cle[2])
            r = self._ref_de(args[0], cle)
            if r is None:
                raise _Leve(VALEUR)
            if mat and nom == "ROW" and r[4] > r[2]:
                return Plage([[float(i)] for i in range(r[2], r[4] + 1)])
            if mat and nom == "COLUMN" and r[5] > r[3]:
                return Plage([[float(i) for i in range(r[3], r[5] + 1)]])
            return float(r[2] if nom == "ROW" else r[3])
        if nom in ("ROWS", "COLUMNS"):
            r = self._ref_de(args[0], cle)
            if r is not None:
                return float(r[4] - r[2] + 1 if nom == "ROWS" else r[5] - r[3] + 1)
            p = _p(ev(args[0]))
            return float(p.nl if nom == "ROWS" else p.nc)
        if nom in REFERENCES_DYNAMIQUES:
            return self._ev(self._ref_dynamique(nom, args, cle), cle, mat)
        # Famille ISxxx : reçoivent les erreurs comme des valeurs.
        tests = {
            "ISBLANK": lambda v: v is None,
            "ISERROR": lambda v: isinstance(v, ErreurExcel),
            "ISERR": lambda v: isinstance(v, ErreurExcel) and v != NA,
            "ISNA": lambda v: v == NA,
            "ISNUMBER": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
            "ISTEXT": lambda v: isinstance(v, str),
            "ISNONTEXT": lambda v: not isinstance(v, str),
            "ISLOGICAL": lambda v: isinstance(v, bool),
        }
        v = self._essai(lambda: ev(args[0]))
        if isinstance(v, Plage):
            if mat:
                return Plage([[tests[nom](x) for x in li] for li in v.lignes])
            v = self._essai(lambda: self._intersection(v, cle))
        return tests[nom](v)


_ACCEPTENT_PLAGES = {
    "SUM", "SUMSQ", "PRODUCT", "AVERAGE", "MEDIAN", "MIN", "MAX", "SMALL", "LARGE", "RANK", "RANK.EQ", "COUNT",
    "COUNTA", "COUNTBLANK", "COUNTIF", "COUNTIFS", "SUMIF", "SUMIFS", "AVERAGEIF", "AVERAGEIFS", "MINIFS", "MAXIFS",
    "SUMPRODUCT", "MATCH", "VLOOKUP", "HLOOKUP", "LOOKUP", "XMATCH", "XLOOKUP", "INDEX", "CONCAT", "TEXTJOIN",
    "TRANSPOSE", "MMULT", "MDETERM", "MINVERSE", "SLOPE", "INTERCEPT", "FORECAST", "FORECAST.LINEAR", "N",
}
_POSITIONS_SCALAIRES = {
    "MATCH": (0, 2), "VLOOKUP": (0, 2, 3), "HLOOKUP": (0, 2, 3), "LOOKUP": (0,), "XLOOKUP": (0,), "XMATCH": (0,),
    "SMALL": (1,), "LARGE": (1,), "RANK": (0,), "RANK.EQ": (0,), "FORECAST": (0,), "FORECAST.LINEAR": (0,),
    "COUNTIF": (1,), "SUMIF": (1,), "AVERAGEIF": (1,), "INDEX": (1, 2),
}


def references(arbre, noms: dict[str, str], feuille: str, _profondeur=0):
    """Références statiques d'un arbre, noms définis compris."""
    for n in parcourir(arbre):
        if n[0] == "ref":
            yield n
        elif n[0] == "nom" and n[1] in noms and _profondeur < 20:
            try:
                yield from references(analyser(noms[n[1]], feuille), noms, feuille, _profondeur + 1)
            except FormuleNonPriseEnCharge:
                continue


def fonctions_utilisees(arbre) -> set[str]:
    return {n[1] for n in parcourir(arbre) if n[0] == "fct"}
