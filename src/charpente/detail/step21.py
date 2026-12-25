"""Lecture et écriture du format texte STEP (ISO 10303-21), support des fichiers IFC. Aucun composant externe."""

from __future__ import annotations

import re
from pathlib import Path

from ..domaine.erreurs import DonneesInvalides


class Ref(int):
    """Renvoi à une entité : #12."""


class Enum(str):
    """Valeur entre points : .BEAM."""


class Type(tuple):
    """Valeur typée : IFCLABEL('x') → ("IFCLABEL", ["x"])."""


ABSENT, DERIVE = None, Enum("*")


# ------------------------------------------------------------------ écriture


def _chaine(t: str) -> str:
    r, tampon = [], []

    def vider():
        if tampon:
            r.append("\\X2\\" + "".join(tampon) + "\\X0\\")
            tampon.clear()

    for c in t:
        if " " <= c <= "~":
            vider()
            r.append({"'": "''", "\\": "\\\\"}.get(c, c))
        else:
            tampon.append(c.encode("utf-16-be").hex().upper())
    vider()
    return "'" + "".join(r) + "'"


def _reel(x: float) -> str:
    if abs(x) < 1e-10:
        return "0."
    t = f"{x:.10G}"
    return t.replace("E", ".E") if "E" in t and "." not in t else t if "." in t else t + "."


def _valeur(v) -> str:
    if v is None:
        return "$"
    if isinstance(v, Ref):
        return f"#{int(v)}"
    if isinstance(v, Enum):
        return "*" if v == "*" else f".{v}."
    if isinstance(v, bool):
        return ".T." if v else ".F."
    if isinstance(v, str):
        return _chaine(v)
    if isinstance(v, int):
        return str(v)
    if isinstance(v, Type):
        return f"{v[0]}({','.join(_valeur(x) for x in v[1])})"
    if isinstance(v, (list, tuple)):
        return "(" + ",".join(_valeur(x) for x in v) + ")"
    return _reel(float(v))


class Ecrivain:
    def __init__(self):
        self.lignes: list[str] = []
        self._vus: dict[str, Ref] = {}

    def __call__(self, type_: str, *args, partage=False) -> Ref:
        """Ajoute une entité. `partage` : réutilise une entité identique déjà écrite."""
        t = f"{type_.upper()}({','.join(_valeur(a) for a in args)})"
        if partage and t in self._vus:
            return self._vus[t]
        r = Ref(len(self.lignes) + 1)
        self.lignes.append(f"#{int(r)}={t};")
        if partage:
            self._vus[t] = r
        return r

    def enregistrer(self, cible: Path, schema: str, nom: str, date: str, auteur: str, logiciel: str, vue: str):
        s = _chaine
        tete = ["ISO-10303-21;", "HEADER;", f"FILE_DESCRIPTION(({s(vue)}),'2;1');", f"FILE_NAME({s(nom)},{s(date)},({s(auteur)}),(''),{s(logiciel)},{s(logiciel)},'');", f"FILE_SCHEMA(({s(schema)}));", "ENDSEC;", "DATA;"]
        cible.write_text("\n".join([*tete, *self.lignes, "ENDSEC;", "END-ISO-10303-21;", ""]), encoding="ascii")


# ------------------------------------------------------------------ lecture

_JETON = re.compile(r"\s*(?:(?P<ref>#\d+)|(?P<reel>[+-]?\d+\.\d*(?:[eE][+-]?\d+)?)|(?P<ent>[+-]?\d+)|(?P<ch>'(?:[^']|'')*')|(?P<enum>\.[A-Za-z0-9_]+\.)|(?P<bin>\"[0-9A-Fa-f]*\")|(?P<mot>[A-Za-z][A-Za-z0-9_]*)|(?P<signe>[(),$*]))", re.S)
_X2, _X, _S = re.compile(r"\\X2\\([0-9A-Fa-f]*)\\X0\\"), re.compile(r"\\X\\([0-9A-Fa-f]{2})"), re.compile(r"\\S\\(.)")


def _texte(t: str) -> str:
    t = t[1:-1].replace("''", "'")
    if "\\" in t:
        t = _X2.sub(lambda m: bytes.fromhex(m[1]).decode("utf-16-be", "replace"), t)
        t = _X.sub(lambda m: bytes.fromhex(m[1]).decode("latin-1"), t)
        t = _S.sub(lambda m: chr(ord(m[1]) + 128), t).replace("\\\\", "\\")
    return t


def _arguments(t: str, i: int) -> tuple[list, int]:
    """Lit une liste entre parenthèses à partir de la position i (sur la parenthèse)."""
    piles: list[list] = []
    noms: list[str | None] = []
    mot = None
    while True:
        m = _JETON.match(t, i)
        if not m:
            raise ValueError(t[i:i + 40])
        i, g = m.end(), m.lastgroup
        v = m[g]
        if g == "signe":
            if v == "(":
                piles.append([])
                noms.append(mot)
                mot = None
                continue
            if v == ")":
                x, n = piles.pop(), noms.pop()
                if not piles:
                    return x, i
                piles[-1].append(Type((n, x)) if n else x)
            elif v == "$":
                piles[-1].append(None)
            elif v == "*":
                piles[-1].append(DERIVE)
        elif g == "ref":
            piles[-1].append(Ref(v[1:]))
        elif g == "reel":
            piles[-1].append(float(v))
        elif g == "ent":
            piles[-1].append(int(v))
        elif g == "ch":
            piles[-1].append(_texte(v))
        elif g == "enum":
            e = v[1:-1].upper()
            piles[-1].append({"T": True, "F": False}.get(e, Enum(e)))
        elif g == "bin":
            piles[-1].append(v)
        else:
            mot = v.upper()


class Fichier:
    """Entités lues à la demande : un gros fichier s'ouvre sans être décodé en entier."""

    MAXI = 400_000_000

    def __init__(self, chemin: Path):
        if chemin.stat().st_size > self.MAXI:
            raise DonneesInvalides("Fichier trop volumineux (400 Mo au plus).")
        t = chemin.read_bytes().decode("latin-1")
        if "ISO-10303-21" not in t[:2000]:
            raise DonneesInvalides("Ce fichier n'est pas un IFC au format texte STEP. Les fichiers .ifcxml et .ifczip ne sont pas lus.")
        m = re.search(r"FILE_SCHEMA\s*\(\s*\(\s*'([^']*)'", t[:20000])
        self.schema = m[1].upper() if m else ""
        self.t = t
        self.pos: dict[int, tuple[str, int]] = {}
        self.par_type: dict[str, list[int]] = {}
        d = t.find("DATA;")
        for m in re.finditer(r"(?:^|;)\s*#(\d+)\s*=\s*([A-Za-z0-9_]+)\s*(?=\()", t[max(d, 0) + 4:]):
            n, k = int(m[1]), m[2].upper()
            self.pos[n] = (k, m.end() + max(d, 0) + 4)
            self.par_type.setdefault(k, []).append(n)
        self._cache: dict[int, list] = {}
        if not self.pos:
            raise DonneesInvalides("Fichier IFC vide ou illisible.")

    def genre(self, r) -> str:
        return self.pos.get(int(r), ("", 0))[0] if isinstance(r, Ref) else ""

    def __getitem__(self, r) -> list:
        r = int(r)
        if r not in self._cache:
            if r not in self.pos:
                raise DonneesInvalides(f"Fichier IFC incomplet : l'entité #{r} manque.")
            try:
                self._cache[r] = _arguments(self.t, self.pos[r][1])[0]
            except (ValueError, IndexError) as e:
                raise DonneesInvalides(f"Fichier IFC illisible à l'entité #{r}.") from e
        return self._cache[r]

    def tous(self, *types) -> list[Ref]:
        return [Ref(n) for t in types for n in self.par_type.get(t.upper(), [])]
