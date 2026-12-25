"""Chaîne modèle, combinaisons, analyse, Eurocode 3 ; combinaisons EN 1990 et charges de surface."""

import math

import pytest

from charpente.domaine.erreurs import DonneesInvalides
from charpente.sections import bibliotheque as bib
from charpente.structure import generateurs
from charpente.structure.combinaisons import Reglages, defaut_aplomb, generer
from charpente.structure.modele import (CasCharge, ChargeBarre, ChargePoint, Combinaison, MaintienLateral, ModeleStructure, ParametresBarre)
from charpente.structure.resultats import analyser
from charpente.structure.verification import bilan, section_du_catalogue, verifier_modele

P = {x["cle"]: x["caracteristiques"] for x in bib.lignes(["IPE", "HEA", "HEB", "L à ailes égales", "UPE", "Tubes ronds laminés à chaud"])}
M = {x["cle"]: x["caracteristiques"] for x in bib.lignes_aciers()}


def poutre(profil="IPE300", L=6.0, q=-20.0, **v):
    m = generateurs.poutre_continue(ModeleStructure(), [L], profil, "S235")
    m.cas = [CasCharge(id="G")]
    m.charges_barres = [ChargeBarre(cas="G", barre="P1", q1=q)]
    m.combinaisons = [Combinaison(id="U", facteurs={"G": 1.0}, origine="Test"), Combinaison(id="S", type="ELS", facteurs={"G": 0.7}, origine="Test")]
    m.verifications = [ParametresBarre(barre="P1", **v)]
    return m


def verifier(m):
    return verifier_modele(m, analyser(m, P, M), P, M)


def test_poutre_simple_calculee_a_la_main():
    x = verifier(poutre(deversement="empeche", fleche_z=250, origine_fleche="Exigence du projet"))["P1"]
    c = {k.code: k for k in x.controles}
    assert c["flexion_y"].taux == pytest.approx(90e6 / (628.4e3 * 235), rel=2e-3)  # qL²/8, Wpl,y du catalogue
    assert c["tranchant_z"].taux == pytest.approx(60e3 / (2568 * 235 / math.sqrt(3)), rel=5e-3)
    f = 5 * 14 * 6000**4 / (384 * 210000 * 8356e4)
    assert c["fleche_z"].taux == pytest.approx(f / 24, rel=2e-3) and x.etat == "Contrôles satisfaits"


def test_deversement_et_maintiens():
    t = [verifier(poutre(**v))["P1"].taux for v in (dict(charge="haut"), dict(charge="centre"), dict(maintiens=[MaintienLateral(x=2), MaintienLateral(x=4)]), dict(deversement="empeche"))]
    assert t[0] > t[1] > t[2] > t[3]


def test_etats_et_reserves():
    x = verifier(poutre(q=-60, deversement="empeche"))["P1"]
    assert x.etat == "Non satisfait" and x.taux > 1 and any("flèche non vérifiée" in r for r in x.reserves) and any("αcr" in r for r in x.reserves)
    v = verifier(poutre(exclue=True))
    assert v["P1"].etat == "Exclue" and "EXCLUES" in " ".join(bilan(v)) and "conforme" not in " ".join(bilan(v)).lower()
    m = poutre()
    m.combinaisons = m.combinaisons[1:]
    with pytest.raises(DonneesInvalides, match="ELU"):
        verifier(m)


def test_catalogue_incomplet_ou_incoherent():
    sans = {k: v for k, v in P["IPE300"].items() if k != "forme"}
    m = poutre()
    r = analyser(m, P, M)
    x = verifier_modele(m, r, {"IPE300": sans}, M)["P1"]
    assert x.etat == "Impossible" and "forme" in x.motif and x.taux is None
    with pytest.raises(DonneesInvalides, match="s'écarte"):
        section_du_catalogue("X", {**P["IPE300"], "Iy": {"valeur": 5000, "unite": "cm⁴"}})
    x = verifier_modele(m, r, P, {"S235": {"E": M["S235"]["E"]}})["P1"]
    assert x.etat == "Impossible" and "fy" in x.motif


def test_acier_epais():
    from charpente.structure.verification import acier_du_catalogue

    assert acier_du_catalogue("S235", M["S235"], 40).fy == 235 and acier_du_catalogue("S235", M["S235"], 40.5).fy == 215
    with pytest.raises(DonneesInvalides, match="80 mm"):
        acier_du_catalogue("S235", M["S235"], 90)


def test_reglages_sans_effet_sur_l_analyse():
    a, b = poutre(), poutre(Lcr_z=2.0)
    b.reglages.gamma_m1 = 1.1
    assert a.empreinte_analyse() == b.empreinte_analyse() and a.empreinte() != b.empreinte()


# ---------------------------------------------------------------- EN 1990


def _cas():
    m = ModeleStructure()
    m.cas = [CasCharge(id="G"), CasCharge(id="Q", nature="Exploitation", categorie="B : bureaux"), CasCharge(id="S", nature="Neige", categorie="Neige, altitude ≤ 1000 m"),
             CasCharge(id="W1", nature="Vent"), CasCharge(id="W2", nature="Vent")]
    return m


def test_combinaisons_en_1990():
    c = generer(_cas())
    f = [(x.type, x.facteurs) for x in c]
    assert ("ELU", {"G": 1.35, "Q": 1.5, "S": 0.75, "W1": 0.9}) in f  # Q dominant : 1,5·0,5 et 1,5·0,6
    assert ("ELU", {"G": 1.35, "Q": 1.05, "S": 0.75, "W2": 1.5}) in f and ("ELU", {"G": 1.0, "W1": 1.5}) in f and ("ELU", {"G": 1.35}) in f
    assert ("ELS", {"G": 1.0, "Q": 0.7, "S": 1.0, "W1": 0.6}) in f
    assert not any({"W1", "W2"} <= set(x) for _, x in f)  # deux vents ne soufflent pas ensemble
    assert len({(t, tuple(sorted(x.items()))) for t, x in f}) == len(f) and len({x.id for x in c}) == len(c)
    assert all("EN 1990" in x.origine for x in c)


def test_combinaisons_refusees_sans_categorie():
    m = _cas()
    m.cas[1].categorie = ""
    with pytest.raises(DonneesInvalides, match="catégorie EN 1990.*Q"):
        generer(m)
    m.cas = m.cas[1:]
    with pytest.raises(DonneesInvalides, match="permanent"):
        generer(m)


def test_frequentes_et_quasi_permanentes():
    c = [x for x in generer(_cas(), Reglages(elu=False, els_caracteristique=False, els_frequente=True)) if "Q dominant" in x.nom and "W1" not in x.facteurs]
    assert {"G": 1.0, "Q": 0.5} in [x.facteurs for x in c]  # ψ1 = 0,5 et ψ2 de la neige = 0


def test_defaut_d_aplomb():
    phi, o = defaut_aplomb(8, 2)
    assert phi == pytest.approx(1 / 200 * 2 / math.sqrt(8) * math.sqrt(0.75)) and "5.3.2(3)a" in o
    assert defaut_aplomb(2, 1)[0] == pytest.approx(1 / 200) and defaut_aplomb(50, 1)[0] == pytest.approx(1 / 300)


# ---------------------------------------------------------------- charges de surface


@pytest.mark.parametrize("repere,surface", [("global", 2 * math.hypot(6, 1) * 5), ("projete", 12 * 5)])
def test_charge_surfacique_conserve_la_resultante(repere, surface):
    m = generateurs.portiques(ModeleStructure(), 12, 5, 6, "HEA200", "IPE300", "S235", "Encastrement", 2, 5, "IPE200", 5)
    m.cas = [CasCharge(id="S", nature="Neige")]
    m = generateurs.charge_surfacique(m, [b.id for b in m.barres if b.nature == "Panne"], -0.8, "S", "z", repere)
    r = analyser(m, P, M)
    assert r.reactions_noeuds("S")[:, 2].sum() == pytest.approx(0.8 * surface, rel=1e-6)


def test_charge_surfacique_refus():
    m = generateurs.portiques(ModeleStructure(), 12, 5, 6, "HEA200", "IPE300", "S235")
    m.cas = [CasCharge(id="S")]
    with pytest.raises(DonneesInvalides, match="parallèles"):
        generateurs.charge_surfacique(m, [b.id for b in m.barres], -1, "S")


def test_ferme_complete_et_second_ordre():
    m = generateurs.ferme(ModeleStructure(), 18, 1.5, 6, "Pratt", "HEA140", "L70X70X7", "S235")
    m.cas = [CasCharge(id="G", poids_propre=True)]
    m.charges_points = [ChargePoint(cas="G", point=p.id, fz=-12) for p in m.points if p.z > 1]
    m.combinaisons = [Combinaison(id="U", facteurs={"G": 1.35}, origine="Test")]
    for b in m.barres:
        if b.nature in ("Montant", "Diagonale"):
            m.verifications.append(ParametresBarre(barre=b.id, flexion_negligee="Treillis : flexion due au seul poids propre"))
    m.options.second_ordre = m.options.charge_critique = True
    r = analyser(m, P, M)
    v = verifier_modele(m, r, P, M)
    assert r.complements["alpha_cr"]["U"] > 1 and all(x.taux is not None and x.etat != "Impossible" for x in v.values())
    assert not any("premier ordre" in t for x in v.values() for t in x.reserves)
