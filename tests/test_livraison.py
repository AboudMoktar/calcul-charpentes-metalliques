"""Ce que le logiciel installé doit contenir. La recette de l'exécutable écarte des modules pour alléger l'installateur : si le code en emploie un, tout marche ici et rien ne marche sur le PC.

Défaut D67 : scipy.optimize, employé par le pied sous deux moments, était écarté depuis la 0.15.0. D68 : scipy.spatial, pendant le développement de la 0.17.0."""

import ast
import subprocess
import sys
from pathlib import Path

RACINE = Path(__file__).parents[1]
SOURCES = RACINE / "src"

# Employés s'ils sont là, jamais nécessaires : le code prévoit leur absence.
FACULTATIFS: set[str] = set()


def exclus() -> list[str]:
    """Liste `excludes` de la recette PyInstaller."""
    arbre = ast.parse((RACINE / "packaging" / "CalculCharpentes.spec").read_text("utf-8"))
    return next(ast.literal_eval(k.value) for n in ast.walk(arbre) if isinstance(n, ast.Call) for k in n.keywords if k.arg == "excludes")


def employes() -> dict[str, str]:
    """Tout module extérieur importé par le logiciel, y compris au milieu d'une fonction : là où un import absent ne se voit qu'à l'usage."""
    r = {}
    for f in sorted(SOURCES.rglob("*.py")):
        for n in ast.walk(ast.parse(f.read_text("utf-8"))):
            if isinstance(n, ast.Import):
                noms = [a.name for a in n.names]
            elif isinstance(n, ast.ImportFrom) and not n.level and n.module:
                noms = [n.module, *(f"{n.module}.{a.name}" for a in n.names)]
            else:
                continue
            for x in noms:
                r.setdefault(x, f"{f.relative_to(RACINE)}:{n.lineno}")
    return r


def test_aucun_module_employe_n_est_ecarte_de_l_installateur():
    fautes = {m: ou for m, ou in employes().items() if m not in FACULTATIFS and any(m == x or m.startswith(x + ".") for x in exclus())}
    assert not fautes, f"Écartés de l'installateur mais employés : {fautes}"


def test_les_modules_employes_se_chargent_sans_ceux_qui_sont_ecartes():
    """Un module gardé peut lui-même en demander un qui est écarté : SciPy charge ses parties l'une par l'autre."""
    scipy = sorted(m for m in employes() if m.startswith("scipy"))
    code = f"""
import importlib, sys
ECARTES = {exclus()!r}
class Barrage:
    def find_spec(self, nom, chemin=None, cible=None):
        if any(nom == x or nom.startswith(x + ".") for x in ECARTES):
            raise ModuleNotFoundError(f"écarté : {{nom}}", name=nom)
sys.meta_path.insert(0, Barrage())
for m in {scipy!r}:
    try:
        importlib.import_module(m)
    except ModuleNotFoundError as e:
        if e.name != m or "écarté" in str(e):
            raise
from scipy.optimize import linprog
from scipy.spatial import cKDTree
assert linprog([1, 1], A_eq=[[1, 1]], b_eq=[1], method="highs").status == 0
assert cKDTree([[0, 0], [1, 1]]).query([0.1, 0])[1] == 0
"""
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-1500:]
