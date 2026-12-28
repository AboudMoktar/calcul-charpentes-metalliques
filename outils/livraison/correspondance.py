"""Le programme livré est-il bien construit à partir de ce code source ?

    python correspondance.py <dossier du programme installé> <racine du dépôt au commit voulu>

1. Chaque module Python du dépôt est compilé, puis comparé instruction par instruction à celui que contient l'exécutable.
2. Chaque ressource est comparée octet par octet.
Python 3.13 et PyInstaller requis. Rien n'est exécuté."""

import hashlib
import sys
import types
from pathlib import Path

from PyInstaller.archive.readers import CArchiveReader


def forme(c):
    """Tout ce qui définit un objet code, sauf le chemin du fichier, que PyInstaller raccourcit."""
    const = tuple(forme(x) if isinstance(x, types.CodeType) else (type(x).__name__, sorted(map(repr, x)) if isinstance(x, frozenset) else repr(x)) for x in c.co_consts)
    return c.co_name, c.co_qualname, c.co_code, const, c.co_names, c.co_varnames, c.co_freevars, c.co_cellvars, c.co_flags, c.co_argcount, c.co_posonlyargcount, c.co_kwonlyargcount, c.co_firstlineno, c.co_linetable, c.co_exceptiontable


def comparer(programme: Path, depot: Path) -> dict:
    exe = next(p for p in (programme / "CalculCharpentes.exe", programme / "CalculCharpentes") if p.is_file())
    a = CArchiveReader(str(exe))
    pyz = a.open_embedded_archive(next(n for n in a.toc if n.upper().startswith("PYZ")))
    src = depot / "src"
    attendus = {".".join(f.relative_to(src).with_suffix("").parts).removesuffix(".__init__"): f for f in sorted((src / "charpente").rglob("*.py"))}
    livres = {n for n in pyz.toc if n.split(".")[0] == "charpente"}
    differents = [n for n in sorted(livres & set(attendus)) if (lu := pyz.extract(n)) is None or forme(lu) != forme(compile(attendus[n].read_bytes(), "x", "exec", dont_inherit=True))]
    res, faux = src / "charpente" / "ressources", []
    fichiers = [f for f in sorted(res.rglob("*")) if f.is_file() and "__pycache__" not in f.parts]
    for f in fichiers:
        g = next((d / "charpente" / "ressources" / f.relative_to(res) for d in (programme / "_internal", programme) if (d / "charpente" / "ressources" / f.relative_to(res)).is_file()), None)
        if g is None or hashlib.sha256(g.read_bytes()).digest() != hashlib.sha256(f.read_bytes()).digest():
            faux.append(f.name)
    return {"modules du dépôt": len(attendus), "modules livrés": len(livres), "différents": differents, "absents du programme": sorted(set(attendus) - livres), "inconnus du dépôt": sorted(livres - set(attendus)),
            "ressources": len(fichiers), "ressources différentes": faux}


if __name__ == "__main__":
    r = comparer(Path(sys.argv[1]), Path(sys.argv[2]))
    for k, v in r.items():
        print(f"{k} : {v}")
    sys.exit(bool(r["différents"] or r["inconnus du dépôt"] or r["ressources différentes"]))
