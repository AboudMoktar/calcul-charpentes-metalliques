"""Rigidité des assemblages reprise dans l'analyse : accord entre les deux calculs, et signalement quand elle est négligée."""

import copy

import pytest

from charpente.conception import atelier
from charpente.conception.programme import Programme
from charpente.sections import bibliotheque as bib
from charpente.structure import rigidites as rg
from charpente.structure.assemblages import verifier_assemblages
from charpente.structure.bilan import bilan_projet
from charpente.structure.resultats import analyser

_L = bib.lignes()
P, F = {x["cle"]: x["caracteristiques"] for x in _L}, {x["cle"]: x["famille"] for x in _L}
M = {x["designation"].replace(" ", ""): x["caracteristiques"] for x in bib.lignes_aciers()}


@pytest.fixture(scope="module")
def c():
    return atelier.concevoir(Programme(longueur=10, nefs=[8], portiques=3, hauteur=4, vb=24, sk=0.6, pied="Encastrement", origine_site="essai", origine_charges="essai"), P, M, F)


def test_analyse_et_assemblages_d_accord(c):
    """La raideur inscrite dans chaque barre est celle que donne l'assemblage sous les efforts de l'analyse finale, ou sa valeur réduite."""
    assert c.abouti
    rig, _ = rg.calculer(c.modele, c.resultat, P, M)
    mous = [x for x in rig.values() if x.classe != "rigide"]
    assert mous and not rg.negligees(c.modele, rig)
    for x in mous:
        b = c.modele.barre(x.barre)
        lu = (b.raideur_i if x.bout == "i" else b.raideur_j)["My"] * 1e6
        assert min(abs(lu / x.courbe.Sini - 1), abs(lu * x.courbe.eta / x.courbe.Sini - 1)) <= rg.ECART
        assert abs(x.M) <= x.courbe.MRd


def test_rigidite_negligee_signalee(c):
    m = copy.deepcopy(c.modele)
    for b in m.barres:
        b.raideur_i, b.raideur_j = {}, {}
    r = analyser(m, P, M)
    a = verifier_assemblages(m, r, P, M)
    texte = " ".join(bilan_projet(m, "à jour", r, c.verification, a).manques)
    assert "traite comme rigides" in texte and any("reprenez les rigidités" in t for x in a.values() for t in x.reserves)
    assert "traite comme rigides" not in " ".join(bilan_projet(c.modele, "à jour", c.resultat, c.verification, c.attaches.verification).manques)
    # la reprise depuis un modèle rigide retrouve la même solution
    r2, rig, _ = rg.reprendre(m, P, M, lambda q: analyser(q, P, M))
    assert not rg.negligees(m, rig) and {x.classe for x in rig.values()} <= {"rigide", "semi-rigide"}


def test_portee_d_un_arbaletrier_en_deux_pieces(c):
    ar = next(b for b in c.modele.barres if b.groupe == "Arbalétriers")
    assert rg._portee(c.modele, ar.id) == pytest.approx(2 * c.modele.longueur(ar) * 1e3)
