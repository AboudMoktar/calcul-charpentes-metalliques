"""Ce que l'exécutable doit contenir, relevé dans le code : modules extérieurs, y compris ceux qui ne sont importés qu'au milieu d'une fonction, et ressources.

Trois usages : les essais comparent ce relevé à la recette et aux dépendances déclarées ; la construction le joint à l'exécutable ; l'exécutable, une fois installé, charge chaque module et relit chaque ressource (« --essai »).
"""

import ast
import hashlib
import importlib
import json
import sys
import tomllib
from importlib.metadata import packages_distributions
from pathlib import Path

RACINE = Path(__file__).parents[1]
SOURCES = RACINE / "src"
RESSOURCES = SOURCES / "charpente" / "ressources"

# Modules absents par nature d'un des deux systèmes ; le code les demande derrière un contrôle du système.
SELON_LE_SYSTEME = {"winreg", "msvcrt", "resource"}


def exclus() -> list[str]:
    """Liste `excludes` de la recette PyInstaller."""
    arbre = ast.parse((RACINE / "packaging" / "CalculCharpentes.spec").read_text("utf-8"))
    return next(ast.literal_eval(k.value) for n in ast.walk(arbre) if isinstance(n, ast.Call) for k in n.keywords if k.arg == "excludes")


def noms_importes() -> dict[str, str]:
    """Nom importé -> premier endroit. « from a import b » donne a et a.b : b peut être un module comme une fonction."""
    r = {}
    for f in sorted(SOURCES.rglob("*.py"), key=lambda f: (f.name == "essai.py", f)):  # le contrôle embarqué en dernier : il cite, il n'emploie pas
        for n in ast.walk(ast.parse(f.read_text("utf-8"))):
            if isinstance(n, ast.Import):
                noms = [a.name for a in n.names]
            elif isinstance(n, ast.ImportFrom) and not n.level and n.module:
                noms = [n.module, *(f"{n.module}.{a.name}" for a in n.names if a.name != "*")]
            else:
                continue
            for x in noms:
                r.setdefault(x, f"{f.relative_to(RACINE).as_posix()}:{n.lineno}")
    return r


def modules() -> dict[str, str]:
    """Parmi les noms importés, les vrais modules, contrôlés en les chargeant. Un module introuvable arrête la construction."""
    r = {}
    for nom, ou in noms_importes().items():
        if nom.split(".")[0] in SELON_LE_SYSTEME | {"charpente"}:
            continue
        try:
            importlib.import_module(nom)
        except ModuleNotFoundError as e:
            parent, _, dernier = nom.rpartition(".")
            if parent and hasattr(importlib.import_module(parent), dernier):
                continue  # une fonction ou une classe
            raise SystemExit(f"{ou} : module {nom} introuvable ({e})") from None
        r[nom] = ou
    return r


def distributions() -> dict[str, str]:
    """Paquets extérieurs nécessaires -> un module qui les demande."""
    connus = packages_distributions()
    r = {}
    for nom in modules():
        racine = nom.split(".")[0]
        if racine not in sys.stdlib_module_names:
            for d in connus.get(racine, [f"inconnu : {racine}"]):
                r.setdefault(d, nom)
    return r


def _nom(ligne: str) -> str:
    for c in "<>=~!;[ ":
        ligne = ligne.split(c)[0]
    return ligne.strip().lower().replace("_", "-")


def declarees() -> set[str]:
    return {_nom(x) for x in tomllib.loads((RACINE / "pyproject.toml").read_text("utf-8"))["project"]["dependencies"]}


def figees() -> set[str]:
    """Versions exactes de l'installateur."""
    return {_nom(x) for x in (RACINE / "packaging" / "requirements-windows.txt").read_text("utf-8").splitlines() if x.strip() and not x.startswith("#")}


def ecrire(cible: Path) -> Path:
    cible.parent.mkdir(parents=True, exist_ok=True)
    fichiers = {f.relative_to(RESSOURCES).as_posix(): hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted(RESSOURCES.rglob("*")) if f.is_file() and "__pycache__" not in f.parts}
    cible.write_text(json.dumps({"modules": sorted(modules()), "ressources": fichiers}, ensure_ascii=False, indent=1), "utf-8")
    return cible
