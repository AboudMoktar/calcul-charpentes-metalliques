"""αA et αn : valeurs comparées à la formule appliquée à la main sur des aires connues d'avance ; domaine contrôlé ; effet sur la vérification comparé à un calcul refait avec des charges réduites."""

import numpy as np
import pytest
from test_etages import M, P

from charpente.normes.referentiels import Annexe
from charpente.structure import reductions
from charpente.structure.combinaisons import generer
from charpente.structure.modele import Appui, Barre, CasCharge, ChargeBarre, ChargeSurface, GroupeCharges, ModeleStructure, ParametresBarre, Point, Surface
from charpente.structure.resultats import analyser
from charpente.structure.verification import verifier_modele


def immeuble(etages=5, categorie="B : bureaux", cat90="B : bureaux", q=-3.0):
    """Une travée de 8 m × 6 m par étage, solive au milieu : aires portées connues à la main."""
    m = ModeleStructure(type_analyse="espace")
    plan = ((0, 0), (8, 0), (8, 6), (0, 6))
    for k in range(etages + 1):
        m.points += [Point(id=f"N{k}{i}", x=x, y=y, z=3.0 * k) for i, (x, y) in enumerate(plan)]
        if k:
            m.points += [Point(id=f"S{k}a", x=4, y=0, z=3.0 * k), Point(id=f"S{k}b", x=4, y=6, z=3.0 * k)]
            m.barres += [Barre(id=f"P{k}{i}", i=f"N{k - 1}{i}", j=f"N{k}{i}", profil="HEB300", materiau="S235", nature="Poteau") for i in range(4)]
            m.barres += [Barre(id=f"R{k}{i}", i=f"N{k}{i}", j=f"N{k}{(i + 1) % 4}", profil="HEB300", materiau="S235", nature="Poutre", relache_i=["My", "Mz"], relache_j=["My", "Mz"]) for i in range(4)]
            m.barres.append(Barre(id=f"S{k}", i=f"S{k}a", j=f"S{k}b", profil="HEB300", materiau="S235", nature="Solive", relache_i=["My", "Mz"], relache_j=["My", "Mz"]))
            m.surfaces.append(Surface(id=f"F{k}", barres=[*(f"R{k}{i}" for i in range(4)), f"S{k}"], porteuse=f"S{k}", categorie=categorie, charges=[ChargeSurface(cas="G", q=-4.0), ChargeSurface(cas="Q", q=q)]))
    m.appuis = [Appui(point=f"N0{i}", bloques=["dx", "dy", "dz", "rx", "ry", "rz"]) for i in range(4)]
    m.cas = [CasCharge(id="G", poids_propre=True), CasCharge(id="Q", nature="Exploitation", categorie=cat90)]
    m.combinaisons = generer(m)
    return m, analyser(m, P, M)


@pytest.fixture(scope="module")
def cinq():
    return immeuble()


def test_aire_chargee_et_alpha_a(cinq):
    m, r = cinq
    x = reductions.etudier(m, r, "S3", "alpha_A")
    assert x.grandeur == pytest.approx(4 * 6) and x.permise and x.alpha == pytest.approx(0.92)  # 0,5 + 10/24 = 0,9167
    x = reductions.etudier(m, r, "R30", "alpha_A")  # poutre de rive : la moitié de la solive
    assert x.grandeur == pytest.approx(12, rel=1e-6) and not x.permise and "rien à réduire" in x.motif


def test_alpha_n(cinq):
    m, r = cinq
    for k, n in ((1, 5), (2, 4), (3, 3)):
        x = reductions.etudier(m, r, f"P{k}0", "alpha_n")
        assert x.grandeur == n and x.alpha == pytest.approx(np.ceil((2 + (n - 2) * 0.7) / n * 100 - 1e-9) / 100), k
    assert "plus de deux" in reductions.etudier(m, r, "P40", "alpha_n").motif


def test_categories_c_d_et_minimum():
    m, r = immeuble(3, "C3 : circulation libre du public", "C : réunion", -4.0)
    m.annexe = Annexe(nom="Essai", valeurs={"alpha_A_k": 0.5, "alpha_A_0": 1.0})
    x = reductions.etudier(m, r, "S1", "alpha_A")
    assert x.alpha == 0.6 and "valeur minimale" in x.texte


def test_valeurs_nationales(cinq):
    m = cinq[0].model_copy(deep=True)
    m.annexe = Annexe(nom="Essai", valeurs={"alpha_n_a": 0.7, "alpha_n_b": 0.8, "alpha_A_k": 1.1, "alpha_A_0": 3.5})
    assert reductions.etudier(m, cinq[1], "P10", "alpha_n").alpha == pytest.approx(0.86)
    assert reductions.etudier(m, cinq[1], "S1", "alpha_A").alpha == pytest.approx(0.92)  # 0,77 + 3,5/24 = 0,9158


@pytest.mark.parametrize("casse,mot", [
    (lambda m: m.charges_barres.append(ChargeBarre(cas="Q", barre="S1", q1=-1.0)), "charges directes"), (lambda m: setattr(m.surfaces[0], "categorie", "E1 : stockage"), "A à D"), (lambda m: setattr(m.surfaces[0], "categorie", ""), "A à D"),
    (lambda m: setattr(m.surfaces[0], "categorie", "A : habitation, planchers"), "même catégorie"), (lambda m: setattr(m.surfaces[1].charges[1], "q", -2.0), "même valeur")])
def test_hors_du_domaine(casse, mot):
    m, _ = immeuble()
    casse(m)
    x = reductions.etudier(m, analyser(m, P, M), "P10", "alpha_n")
    assert not x.permise and mot in x.motif and x.alpha == 1


def test_mauvaise_barre_et_calcul_non_superposable(cinq):
    m, r = cinq
    assert "poteau" in reductions.etudier(m, r, "S1", "alpha_n").motif and "poutre" in reductions.etudier(m, r, "P10", "alpha_A").motif
    x = m.model_copy(deep=True)
    x.options.second_ordre = True
    x.combinaisons = x.combinaisons[:2]
    assert "calculée à part" in reductions.etudier(x, analyser(x, P, M), "P10", "alpha_n").motif


def test_deux_cas_sur_la_meme_surface_ne_doublent_pas_l_aire():
    m, _ = immeuble(3)
    m.cas.append(CasCharge(id="Q2", nature="Exploitation", categorie="B : bureaux"))
    for s in m.surfaces:
        s.charges.append(ChargeSurface(cas="Q2", q=-0.8, libelle="Cloisons mobiles"))
    assert reductions.etudier(m, analyser(m, P, M), "S1", "alpha_A").grandeur == pytest.approx(24)


def test_travees_en_plusieurs_cas():
    """Une solive sur deux mailles chargées par deux cas distincts porte la somme des deux aires."""
    m, _ = immeuble(3)
    m.cas = [m.cas[0], *(CasCharge(id=f"Q{i}", nature="Exploitation", categorie="B : bureaux", groupe="T") for i in (1, 2))]
    m.groupes_charges = [GroupeCharges(nom="T", mode="alternes")]
    for k, s in enumerate(m.surfaces, 1):
        s.charges = [s.charges[0], ChargeSurface(cas="Q1", q=-3.0, zone=[[f"N{k}0", f"S{k}a", f"S{k}b", f"N{k}3"]]), ChargeSurface(cas="Q2", q=-3.0, zone=[[f"S{k}a", f"N{k}1", f"N{k}2", f"S{k}b"]])]
    m.combinaisons = generer(m)
    x = reductions.etudier(m, analyser(m, P, M), "S1", "alpha_A")
    assert x.grandeur == pytest.approx(24) and sorted(x.cas) == ["Q1", "Q2"]


def test_effet_sur_la_verification(cinq):
    """Poteau vérifié avec αn : même taux qu'un modèle refait où seule la charge dominante est réduite. Les autres barres ne changent pas."""
    m, r = cinq[0].model_copy(deep=True), cinq[1]
    avant = verifier_modele(m, r, P, M)
    m.verifications = [ParametresBarre(barre="P10", reduction="alpha_n"), ParametresBarre(barre="R10", reduction="alpha_n")]
    apres = verifier_modele(m, r, P, M)
    a = reductions.etudier(m, r, "P10", "alpha_n").alpha
    x = cinq[0].model_copy(deep=True)
    for c in x.combinaisons:
        if c.type == "ELU" and c.facteurs.get("Q") == 1.5:
            c.facteurs["Q"] = 1.5 * a
    refait = verifier_modele(x, analyser(x, P, M), P, M)
    assert apres["P10"].taux == pytest.approx(refait["P10"].taux, rel=1e-9) and apres["P10"].taux < avant["P10"].taux
    assert apres["P20"].taux == avant["P20"].taux and apres["R10"].taux == avant["R10"].taux
    assert any("réduites" in t and "étages" in t for t in apres["P10"].reserves) and any("charges entières gardées" in t for t in apres["R10"].reserves)


def test_jamais_deux_fois_avec_psi(cinq):
    """3.3.2(2)P : une charge déjà réduite par ψ garde sa valeur ; les ELS aussi."""
    m, r = cinq
    x = reductions.etudier(m, r, "P10", "alpha_n")
    r2 = reductions.vue(m, r, x)
    for i, c in r.combinaisons.items():
        v, w = c["facteurs"].get("Q", 0), r2.combinaisons[i]["facteurs"].get("Q", 0)
        assert w == pytest.approx(v * x.alpha if c["type"] == "ELU" and v == 1.5 else v)
    assert r.combinaisons["ELU1"]["facteurs"] == cinq[0].combinaisons[0].facteurs  # l'analyse n'est pas touchée


def test_option_absente_ne_change_aucune_empreinte(cinq):
    m = cinq[0].model_copy(deep=True)
    m.verifications = [ParametresBarre(barre="P10")]
    assert '"reduction"' not in str(m._sans_neuf(m.model_dump(mode="json"))["verifications"]) and "reduction" not in m._sans_neuf(m.model_dump(mode="json"))["verifications"][0]
