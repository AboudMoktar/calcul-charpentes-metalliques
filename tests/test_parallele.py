"""Calcul réparti : mêmes résultats, mêmes erreurs, repli sur place."""

import numpy as np
import pytest
from test_solveur_etendu import M, P

from charpente import parallele
from charpente.domaine.erreurs import DonneesInvalides
from charpente.structure import generateurs, resultats, verification
from charpente.structure.modele import CasCharge, ChargeBarre, Combinaison, ModeleStructure


@pytest.fixture
def deux(monkeypatch):
    monkeypatch.setenv("CHARPENTECALC_PROCESSUS", "2")
    monkeypatch.setattr(parallele, "_hors_service", False)
    monkeypatch.setattr(resultats, "SEUIL_PARALLELE", 0)
    monkeypatch.setattr(verification, "SEUIL_PARALLELE", 0)
    yield
    parallele.fermer()


def _modele(facteur=1.0):
    m = generateurs.portiques(ModeleStructure(), 12, 5, 6, "HEA300", "HEA300", "S235", "Encastrement", 4, 5, "HEA100", 4)
    m.cas = [CasCharge(id="G", nom="G", poids_propre=True), CasCharge(id="H", nom="H", nature="Vent")]
    m.charges_barres = [ChargeBarre(cas="G", barre=b.id, q1=-4 * facteur) for b in m.barres if "raverse" in b.nature or "rbal" in b.nature] or [ChargeBarre(cas="G", barre=b.id, q1=-4 * facteur) for b in m.barres]
    m.charges_barres += [ChargeBarre(cas="H", barre=b.id, direction="x", q1=1.0) for b in m.barres if b.nature == "Poteau"]
    m.combinaisons = [Combinaison(id=f"ELU{i}", facteurs={"G": 1 + i / 10, "H": i / 5}, origine="essai") for i in range(12)]
    m.options.second_ordre = True
    return m


def test_reparti_et_sur_place_identiques(deux, monkeypatch):
    m = _modele()
    r2 = resultats.analyser(m, P, M)
    v2 = verification.verifier_modele(m, r2, P, M)
    assert parallele._bassin is not None  # le calcul a bien été réparti
    monkeypatch.setenv("CHARPENTECALC_PROCESSUS", "1")
    r1 = resultats.analyser(m, P, M)
    v1 = verification.verifier_modele(m, r1, P, M)
    assert np.array_equal(r1.extremites, r2.extremites) and np.array_equal(r1.deplacements, r2.deplacements) and r1.cas == r2.cas
    assert list(v1) == list(v2) and all(v1[k].etat == v2[k].etat and v1[k].taux == pytest.approx(v2[k].taux, rel=1e-6) for k in v1)


def test_erreur_d_un_processus_rendue_telle_quelle(deux):
    with pytest.raises(DonneesInvalides, match="Combinaison ELU.*critique"):
        resultats.analyser(_modele(400.0), P, M)


def test_repli_si_les_processus_ne_demarrent_pas(deux, monkeypatch):
    def refuse(*a, **k):
        raise OSError("interdit")

    parallele.fermer()
    monkeypatch.setattr(parallele, "ProcessPoolExecutor", refuse)
    assert parallele.repartir(len, list(range(50))) is None and parallele._hors_service
    assert resultats.analyser(_modele(), P, M).sources("ELU")
