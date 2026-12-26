"""Séisme par forces latérales : exemple du Centre commun de recherche européen (EUR 25204), spectre publié, oscillateur exact, chaîne complète."""

import math

import numpy as np
import pytest

from charpente.domaine.erreurs import DonneesInvalides
from charpente.structure import seisme as si
from charpente.structure.combinaisons import generer
from charpente.structure.modele import Appui, Barre, CasCharge, ChargePoint, ModeleStructure, Point
from charpente.structure.resultats import analyser

G = 9.81


@pytest.fixture(scope="module")
def cat():
    from charpente.sections import bibliotheque as bib

    return {p["cle"]: p["caracteristiques"] for p in bib.lignes()}, {(p.get("cle") or p["designation"].replace(" ", "")): p["caracteristiques"] for p in bib.lignes_aciers()}


def test_exemple_jrc_batiment_de_six_niveaux():
    """EUR 25204, chapitre 2 : ag = 0,25 g, sol B, q = 3, T1 = 0,92 et 0,68 s, 2 362 t, λ = 0,85."""
    S, TB, TC, TD = si.SOLS[1]["B"]
    assert (S, TB, TC, TD) == (1.2, 0.15, 0.5, 2.0)
    s = si.Spectre(0.25 * G, S, TB, TC, TD, q=1.5)  # le logiciel refuse q = 3 ; au-delà de TB, Sd est en 1/q
    m, z = np.array([372, 396, 396, 396, 396, 408.0]), np.array([19, 16, 13, 10, 7, 4.0])
    for T1, Fb, Fi in ((0.92, 2676, (703, 630, 512, 394, 276, 162)), (0.68, 3621, (951, 852, 692, 533, 373, 220))):
        F = s.Sd(T1) * 1.5 / 3 * 2362 * 0.85
        assert F == pytest.approx(Fb, rel=1e-3)
        assert si.forces_laterales(F, m, z) == pytest.approx(np.array(Fi), abs=1.5)


def test_spectre_publie_et_continuite():
    """Sol A, ag = 1,26 m/s², q = 1,5 : ordonnées d'un exemple publié à 0 ; 0,15 ; 0,4 ; 2 s, et borne β·ag."""
    s = si.Spectre(1.26, *si.SOLS[1]["A"], q=1.5)
    assert [round(s.Sd(T), 2) for T in (0, 0.15, 0.4, 2.0)] == [0.84, 2.1, 2.1, 0.42] and s.Sd(3.0) == pytest.approx(0.252)
    for T in (s.TB, s.TC, s.TD):
        assert s.Sd(T - 1e-9) == pytest.approx(s.Sd(T + 1e-9), rel=1e-6)
    with pytest.raises(DonneesInvalides, match="dissipatives"):
        si.Spectre(1.26, *si.SOLS[1]["A"], q=4)


def test_cqc():
    assert si.cqc(np.array([3.0, 4.0]), np.array([1.0, 0.1])) == pytest.approx(5.0, rel=5e-3)  # modes éloignés : racine de la somme des carrés
    assert si.cqc(np.array([3.0, 4.0]), np.array([1.0, 1.0])) == pytest.approx(7.0)  # modes confondus : somme


def _portique(masse=20.0):
    """Portique spatial 6 × 6 × 4 m, pieds encastrés, masse en tête."""
    m = ModeleStructure(type_analyse="espace")
    for x in (0, 6):
        for y in (0, 6):
            m.points += [Point(id=f"P{x}{y}", x=x, y=y), Point(id=f"T{x}{y}", x=x, y=y, z=4)]
            m.barres.append(Barre(id=f"C{x}{y}", i=f"P{x}{y}", j=f"T{x}{y}", profil="HEA200", materiau="S235", nature="Poteau"))
            m.appuis.append(Appui(point=f"P{x}{y}", bloques=["dx", "dy", "dz", "rx", "ry", "rz"]))
            m.charges_points.append(ChargePoint(cas="G", point=f"T{x}{y}", fz=-masse / 4 * G))
    for a, b in (("00", "60"), ("06", "66"), ("00", "06"), ("60", "66")):
        m.barres.append(Barre(id=f"B{a}{b}", i=f"T{a}", j=f"T{b}", profil="IPE300", materiau="S235", nature="Poutre"))
    m.cas = [CasCharge(id="G", poids_propre=True), CasCharge(id="Q", nature="Exploitation", categorie="E : stockage")]
    return m


def _spectre(**k):
    return si.Spectre(2.0, *si.SOLS[1]["B"], **k)


def test_chaine_complete(cat):
    P, M = cat
    m = _portique()
    x = si.generer(m, P, M, _spectre(), "essai", True)
    acier = 4 * 4 * 42.3 / 1000 + 4 * 6 * 42.2 / 1000
    assert x.masse == pytest.approx(20 + acier, rel=2e-3)  # le poids propre n'est compté qu'une fois
    assert not m.charges_points[4:] and len(m.cas) == 2  # le modèle d'origine n'a pas changé
    # période : 2π·√(m/k), k lue dans une analyse statique séparée
    e = _portique()
    e.cas.append(CasCharge(id="H", nature="Autre", categorie="Vent"))
    e.charges_points += [ChargePoint(cas="H", point=f"T{a}{b}", fx=2.5) for a in (0, 6) for b in (0, 6)]
    r = analyser(e, P, M)
    k = 10 / r.deplacement_noeuds("H")[r.points.index("T00"), 0]
    haut = 20 + 4 * 6 * 42.2 / 1000 + 2 * 4 * 42.3 / 1000
    assert x.T1["X"] == pytest.approx(2 * math.pi * math.sqrt(haut / k), rel=0.02)
    assert x.Fb["X"] == pytest.approx(_spectre().Sd(x.T1["X"]) * x.masse, rel=0.02)
    # résultante posée : l'effort à la base, amplifié par la torsion accidentelle (δ = 1,3 aux deux files)
    F = sum(c.fx for c in x.modele.charges_points if c.cas == "SX")
    assert F == pytest.approx(1.3 * x.Fb["X"], rel=2e-3)
    m2 = x.modele
    m2.combinaisons = generer(m2, limite=1000)
    sis = [c for c in m2.combinaisons if c.id.startswith("SIS")]
    assert len(sis) == 8 and all(c.facteurs["G"] == 1 and c.facteurs["Q"] == 0.8 for c in sis)
    assert {(c.facteurs["SX"], c.facteurs["SY"]) for c in sis} == {(a * s, b * t) for a, b in ((1, 0.3), (0.3, 1)) for s in (1, -1) for t in (1, -1)}
    assert not any({"SX", "SY"} & set(c.facteurs) for c in m2.combinaisons if not c.id.startswith("SIS"))
    r = analyser(m2, P, M)
    assert float(r.reactions_noeuds(sis[0].id)[:, 0].sum()) == pytest.approx(-F, rel=1e-6)
    # une seconde génération remplace la première
    y = si.generer(m2, P, M, _spectre(q=1.0), "essai", True)
    assert sum(c.categorie == "Séisme" for c in y.modele.cas) == 2 and y.Fb["X"] == pytest.approx(1.5 * x.Fb["X"], rel=1e-6)


def test_refus(cat):
    P, M = cat
    with pytest.raises(DonneesInvalides, match="origine"):
        si.generer(_portique(), P, M, _spectre(), " ", True)
    with pytest.raises(DonneesInvalides, match="régulier"):
        si.generer(_portique(), P, M, _spectre(), "essai", False)
    with pytest.raises(DonneesInvalides, match="4.3.3.2.1"):
        si.generer(_portique(3000), P, M, _spectre(), "essai", True)  # période trop longue pour la méthode


def test_masse_modale_sans_double_compte(cat):
    P, M = cat
    m = _portique()
    m.options.modes, m.options.masses = 3, {"G": 1.0}
    f1 = analyser(m, P, M).complements["modes"][0]["frequence"]
    m.cas[0].poids_propre = False
    f2 = analyser(m, P, M).complements["modes"][0]["frequence"]
    assert f1 == pytest.approx(f2, rel=1e-9)
