"""Ce que le logiciel installé doit contenir. La recette de l'exécutable écarte des modules pour alléger l'installateur : si le code en emploie un, tout marche ici et rien ne marche sur le PC.

Défaut D67 : scipy.optimize, employé par le pied sous deux moments, était écarté depuis la 0.15.0."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

RACINE = Path(__file__).parents[1]
sys.path.insert(0, str(RACINE / "packaging"))
import manifeste  # noqa: E402


def _ecarte(nom: str) -> bool:
    return any(nom == x or nom.startswith(x + ".") for x in manifeste.exclus())


def test_aucun_module_employe_n_est_ecarte_de_l_installateur():
    fautes = {m: ou for m, ou in manifeste.modules().items() if _ecarte(m)}
    assert not fautes, f"Écartés de l'installateur mais employés : {fautes}"


def test_le_releve_voit_les_imports_au_milieu_d_une_fonction():
    """D67 venait de là : l'import de scipy.optimize n'est pas en tête de fichier. Le relevé doit aussi distinguer un module d'une fonction."""
    m = manifeste.modules()
    assert "pied_biaxial" in m["scipy.optimize"] and "scipy.optimize.linprog" not in m
    assert {"numpy", "scipy.sparse.linalg", "PySide6.QtWidgets", "OCP.gp", "onnxruntime", "reportlab.platypus"} <= set(m)


def test_les_dependances_employees_sont_declarees_et_figees():
    """Code, pyproject.toml et versions de l'installateur se correspondent."""
    noms = {d.lower().replace("_", "-"): m for d, m in manifeste.distributions().items()}
    # shiboken6 et OCP-proxy accompagnent PySide6 et OCP ; pydantic-core, pydantic
    accompagnent = {"shiboken6", "cadquery-ocp-proxy", "pydantic-core", "pyside6", "pyside6-addons", "cadquery-ocp"}
    assert not {d: m for d, m in noms.items() if d not in manifeste.declarees() | accompagnent}, "employées sans être déclarées dans pyproject.toml"
    assert not {d: m for d, m in noms.items() if d not in manifeste.figees() | accompagnent}, "employées sans version figée pour l'installateur"
    assert manifeste.declarees() <= manifeste.figees(), "déclarées sans version figée"


def test_les_modules_employes_se_chargent_sans_ceux_qui_sont_ecartes():
    """Un module gardé peut lui-même en demander un qui est écarté : SciPy charge ses parties l'une par l'autre. Chacun est chargé puis, pour l'optimisation, employé."""
    scipy = sorted(m for m in manifeste.modules() if m.startswith("scipy"))
    code = f"""
import importlib, sys
ECARTES = {manifeste.exclus()!r}
class Barrage:
    def find_spec(self, nom, chemin=None, cible=None):
        if any(nom == x or nom.startswith(x + ".") for x in ECARTES):
            raise ModuleNotFoundError(f"écarté : {{nom}}", name=nom)
sys.meta_path.insert(0, Barrage())
for m in {scipy!r}:
    importlib.import_module(m)
from scipy.optimize import linprog
from scipy.spatial import cKDTree
assert linprog([1, 1], A_eq=[[1, 1]], b_eq=[1], method="highs").status == 0
assert cKDTree([[0, 0], [1, 1]]).query([0.1, 0])[1] == 0
"""
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, encoding="utf-8", errors="replace")
    assert r.returncode == 0, r.stderr[-1500:]


def test_un_module_introuvable_arrete_la_construction(monkeypatch):
    monkeypatch.setattr(manifeste, "noms_importes", lambda: {"math": "a:1", "math.sqrt": "a:1", "scipy.nexistepas": "b:2"})
    with pytest.raises(SystemExit, match="scipy.nexistepas introuvable"):
        manifeste.modules()


def test_le_manifeste_nomme_modules_et_ressources(tmp_path):
    d = json.loads(manifeste.ecrire(tmp_path / "m" / "manifeste.json").read_text("utf-8"))
    assert "scipy.optimize" in d["modules"] and "DejaVuSans.ttf" in d["ressources"] and all(len(h) == 64 for h in d["ressources"].values())
    recette = (RACINE / "packaging" / "CalculCharpentes.spec").read_text("utf-8")
    assert "manifeste.json" in recette and "manifeste.ecrire" in (RACINE / "packaging" / "construire.py").read_text("utf-8")
