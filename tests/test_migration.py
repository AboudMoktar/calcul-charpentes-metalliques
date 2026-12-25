"""Une installation 0.1.0 (données synthétiques, produites par la vraie version 0.1.0) s'ouvre en 0.2.0 sans rien perdre."""

import shutil
import sqlite3
from pathlib import Path

import pytest

from charpente.donnees import sauvegardes
from charpente.noyau import Noyau
from charpente.paths import Emplacements

SOURCE = Path(__file__).parent / "donnees_0_1_0"


@pytest.fixture
def ancien(tmp_path):
    e = Emplacements(tmp_path / "d").creer()
    cx = sqlite3.connect(e.base)
    cx.executescript((SOURCE / "base.sql").read_text("utf-8"))
    cx.close()
    for i in ("M05", "M07"):
        d = e.moteurs / i / "1"
        d.mkdir(parents=True)
        shutil.copyfile(SOURCE / i / "definition.json.txt", d / "moteur.json")
        shutil.copyfile(SOURCE / i / "cas.json.txt", d / "cas.json")
    return e


def test_ouverture_d_une_base_0_1_0(ancien):
    n = Noyau(ancien, sauvegarde_auto=False)
    etats = {e.identifiant: e.statut for e in n.registre.etats()}
    # Conservés : retiré après usage, intégré, brouillon, cité par une règle. Les emplacements vides jamais utilisés disparaissent.
    assert etats == {"M05": "En attente d'intégration", "M07": "En validation", "M09": "Préparé", "M12": "En attente d'intégration"}
    assert n.registre.incidents == []  # les empreintes calculées par la 0.1.0 restent valables
    assert n.registre.creer("Nouveau") == "M0013"
    p = n.projets.lister()[0]
    r = n.calculs.resultats(p.id)
    assert len(r) == 2 and {x.execution.moteur_id for x in r} == {"M05", "M07"} and len(n.calculs.regles()) == 2
    assert n.registre.controler("M07").suffisant
    n.registre.valider("M07", "Testeur", "Synthétique")
    assert n.projets.versions(p.id)[0].libelle == "v1"
    n.projets.restaurer_version(p.id, 1)  # instantané antérieur au modèle de structure
    assert n.structure.charger(p.id).barres == []
    assert [s.genre for s in sauvegardes.lister(ancien)] == ["avant-migration"]
    n.fermer()
    m = Noyau(ancien, sauvegarde_auto=False)  # seconde ouverture : aucune nouvelle migration
    assert len(sauvegardes.lister(ancien)) == 1 and m.verifier_integrite()
    sauvegarde = sauvegardes.lister(ancien)[0].chemin
    m.restaurer(sauvegarde)  # une sauvegarde 0.1.0 reste restaurable
    assert "M07" in m.registre.identifiants() and m.registre.etat("M07").statut == "En validation"
    m.fermer()
