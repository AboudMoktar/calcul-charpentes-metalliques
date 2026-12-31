"""Bâtiment à étages de référence, écrit en modèle compressé pour `ossature_opensees.py`.

    python outils/validation/batiment_etages.py <contrevente|portiques_x|portiques> <sortie.modele.json.gz>"""

import gzip
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[2] / "src"))
from charpente.sections import bibliotheque as bib
from charpente.structure import etages
from charpente.structure.modele import ModeleStructure

P = {x["cle"]: x["caracteristiques"] for x in bib.lignes()}
M = {x["cle"]: x["caracteristiques"] for x in bib.lignes_aciers()}
TUBE = next(k for k in P if k.startswith("CHS139.7"))


def batiment(systeme="contrevente", **k) -> etages.Batiment:
    """Trois travées de 6 m, deux de 5 m, trois niveaux, un escalier, une zone d'archives."""
    d = dict(travees_x=[6, 6, 6], travees_y=[5, 5], hauteurs=[3.5, 3.2, 3.2], materiau="S355", poteau="HEB220", poutre="IPE400", solive="IPE270", contreventement=TUBE, systeme=systeme, plancher="aucun" if systeme == "portiques" else "treillis",
             couches=[("Dalle et bac", 2.5, "Note de référence"), ("Finitions", 1.0, "Note de référence")], couches_toiture=[("Étanchéité et bac", 1.0, "Note de référence")], q=2.5, origine_q="Note de référence", q_toiture=0.4,
             origine_q_toiture="Note de référence", sk=0.45, vb=26, origine_climat="Note de référence", tremies=[etages.Tremie([1, 2], 2, 1, 1.0, 3.5, 1.0, 4.0, 1.5, 2.5)],
             zones=[etages.Zone([1], (3, 3), (1, 2), 7.5, "E : stockage", "Archives", "Note de référence")])
    return etages.Batiment(**{**d, **k})


if __name__ == "__main__":
    m, _ = etages.generer(ModeleStructure(), batiment(sys.argv[1]))
    etages.preparer(m, P, M)
    Path(sys.argv[2]).write_bytes(gzip.compress(json.dumps({"modele": m.model_dump(mode="json")}).encode(), mtime=0))
