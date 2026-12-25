"""Optimisation globale : optimum retrouvé par énumération complète, réanalyse, honnêteté du résultat."""

import itertools

import pytest
from test_detail import catalogue
from test_verification import M

from charpente.domaine.erreurs import DonneesInvalides
from charpente.structure import generateurs
from charpente.structure.modele import CasCharge, ChargeBarre, Combinaison, ModeleStructure, ParametresBarre
from charpente.structure.optimisation import SATISFAIT, Groupe, Optimiseur, groupes_possibles

IPE = [f"IPE {h}" for h in (160, 180, 200, 220, 240, 270, 300, 330, 360, 400, 450, 500)]
HEA = [f"HEA {h}" for h in (120, 140, 160, 180, 200, 220, 240, 260, 280, 300, 320)]


@pytest.fixture(scope="module")
def P():
    return catalogue(*IPE, *HEA)


def portique(q=-12.0, h=2.0, fleche=None):
    m = generateurs.portiques(ModeleStructure(), 12, 5, 5, "HEA 200", "IPE 300", next(iter(M)))
    m.cas = [CasCharge(id="G", poids_propre=True), CasCharge(id="W", nature="Vent")]
    tr = [b.id for b in m.barres if b.nature != "Poteau"]
    m.charges_barres = [ChargeBarre(cas="G", barre=t, q1=q) for t in tr] + [ChargeBarre(cas="W", barre="PO1", direction="x", q1=h)]
    m.combinaisons = [Combinaison(id="U", facteurs={"G": 1.35, "W": 1.5}, origine="Test"), Combinaison(id="S", type="ELS", facteurs={"G": 1.0, "W": 1.0}, origine="Test")]
    m.verifications = [ParametresBarre(barre=t, deversement="empeche", fleche_z=fleche, origine_fleche="Test" if fleche else "") for t in tr]
    return m, [Groupe("Poteaux", [b.id for b in m.barres if b.nature == "Poteau"], "HEA 200", list(HEA)), Groupe("Traverses", tr, "IPE 300", list(IPE))]


@pytest.mark.parametrize("q,h,fleche", [(-12.0, 2.0, None), (-4.0, 6.0, None), (-20.0, 1.0, 250)])
def test_optimum_verifie_par_enumeration(P, q, h, fleche):
    """Tous les couples possibles sont analysés et vérifiés un par un : le résultat doit être satisfaisant et au plus à 4 % de l'optimum."""
    m, g = portique(q, h, fleche)
    r = Optimiseur(m, g, P, M).optimiser()
    assert r.abouti and all(e == SATISFAIT for e in r.final.etats.values())
    o = Optimiseur(*portique(q, h, fleche), P, M)
    tous = [t for a, b in itertools.product(HEA, IPE) for t in [o._evaluer({"Poteaux": a, "Traverses": b}, 0)[0]] if all(e == SATISFAIT for e in t.etats.values())]
    mieux = min(tous, key=lambda t: t.masse)
    assert r.final.masse <= mieux.masse * 1.04, (r.final.profils, mieux.profils)
    assert any(t.profils == r.final.profils for t in tous)  # le résultat annoncé est bien l'un des couples satisfaisants


def test_le_modele_rendu_est_celui_qui_a_ete_verifie(P):
    from charpente.structure.resultats import analyser
    from charpente.structure.verification import verifier_modele

    m, g = portique(-4.0, 1.0)
    r = Optimiseur(m, g, P, M).optimiser()
    assert r.gain > 0 and r.modele is not None and m.barres[0].profil == "HEA 200"  # le modèle d'origine n'est pas touché
    v = verifier_modele(r.modele, analyser(r.modele, P, M), P, M)
    assert all(x.etat == SATISFAIT for x in v.values())
    assert max(x.taux for x in v.values()) == pytest.approx(max(r.final.taux.values()))


def test_aucune_solution_n_est_pas_presentee_comme_une(P):
    m, g = portique(-120.0)
    g[1].candidats = IPE[:4]
    r = Optimiseur(m, g, P, M).optimiser()
    assert not r.abouti and r.modele is None and any("Aucune combinaison" in x for x in r.remarques)


def test_taux_vise_et_refus(P):
    m, g = portique(-6.0)
    a = Optimiseur(m, g, P, M, 0.6).optimiser()
    assert a.abouti and max(t for t in a.final.taux.values()) <= 0.6
    m, g = portique()
    for mauvais in ([], [g[0], g[0]]):
        with pytest.raises(DonneesInvalides):
            Optimiseur(m, mauvais, P, M)
    with pytest.raises(DonneesInvalides):
        Optimiseur(m, g, P, M, 1.5)


def test_groupes():
    m, _ = portique()
    assert set(groupes_possibles(m, "nature")) == {"Poteau, HEA 200", next(k for k in groupes_possibles(m, "nature") if "IPE" in k)}
