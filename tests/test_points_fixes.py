"""Points dits fixes (EN 1993-1-1, 5.2.1) : les cinq ossatures sur 957 tirées au hasard où l'Ncr retenu dépasse l'αcr exact. Étude : outils/validation/depassements_points_fixes.py."""

import gzip
import json
from pathlib import Path

import pytest
from test_verification import M, P

from charpente.structure.modele import ModeleStructure
from charpente.structure.resultats import analyser
from charpente.structure.verification import verifier_modele

RACINE = Path(__file__).parents[1]
MODELES = json.loads(gzip.decompress((RACINE / "outils" / "validation" / "depassements_points_fixes.json.gz").read_bytes()))
OPENSEES = json.loads((Path(__file__).parent / "reference_opensees_points_fixes.json").read_text("utf-8"))


def _verifier(d, k=1.0):
    from test_audit_0_26_0 import HEA

    m = ModeleStructure.model_validate(d)
    m.options.charge_critique = True
    for c in m.charges_points:
        c.fx, c.fy, c.fz = c.fx * k, c.fy * k, c.fz * k
    r = analyser(m, P | HEA, M)
    return r.complements["alpha_cr"]["U"], verifier_modele(m, r, P | HEA, M)


@pytest.mark.parametrize("nom", list(MODELES))
def test_depassement_sans_fausse_validation(nom):
    """αcr du logiciel contre OpenSees. L'Ncr retenu est trop grand de 4 à 56 %, mais la barre la plus comprimée n'est qu'au quart de sa résistance, et 12 % de charge en plus suffisent pour que le logiciel refuse de conclure."""
    a, v = _verifier(MODELES[nom])
    assert a == pytest.approx(OPENSEES[nom], rel=0.025)
    assert 8 < a < 10 and max(x.taux for x in v.values()) < 0.3
    _, w = _verifier(MODELES[nom], 1.12)
    assert "Incomplet" in {x.etat for x in w.values()}
