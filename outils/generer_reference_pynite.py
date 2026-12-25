"""Régénère tests/reference_pynite.json. Environnement : pip install -r tests/requirements-pynite.txt, puis python outils/generer_reference_pynite.py"""

import json
import platform
import sys
from importlib.metadata import version
from pathlib import Path

RACINE = Path(__file__).parent.parent
sys.path[:0] = [str(RACINE / "src"), str(RACINE / "tests")]
import test_structure as t  # noqa: E402

ref = {"outil": f"PyNiteFEA {version('PyNiteFEA')}, numpy {version('numpy')}, scipy {version('scipy')}, Python {platform.python_version()}",
       "unites": "m, rad, kN, kN.m", "cas": [t.resultats_pynite(g) for g in t.GRAINES]}
t.REFERENCE.write_text(json.dumps(ref, ensure_ascii=False, separators=(",", ":")), "utf-8")
print(ref["outil"], "-", len(ref["cas"]), "ossatures")
