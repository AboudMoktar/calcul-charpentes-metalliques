"""Ancrages EN 1992-4 comparés à des calculs publiés, produits par des logiciels tiers.

CIVILAXIS : exemple résolu, quatre tiges M20 à tête (civilaxis.com/anchor-bolt, lu le 25/12/2026).
SKYCIV : note type « Base Plate Design Report, EN », HE 240 B tendu (skyciv.com, lu le 25/12/2026).
IDEA : note de calcul publiée, bord en cisaillement (scribd 707550619, lu le 25/12/2026).
"""

import math

import pytest

from charpente.domaine.erreurs import DonneesInvalides
from charpente.domaine.qualification import etat_global
from charpente.normes import ancrages_beton as ab


def c(cs, code):
    return next(x for x in cs if x.code == code)


def test_cone_civilaxis():
    b = ab.Beton(30, 200, 60, 20, 400, 400, 600)
    N, v = ab.cone(b, ab.Groupe(2, 2, 280, 280, 400, 400))
    assert v["N0Rk,c"][0] == pytest.approx(137.9, abs=0.05) and v["Ac,N/A0c,N"][0] == pytest.approx(2.151, abs=1e-3) and v["ψs,N"][0] == 1
    assert (N / 1e3, N / 1.5e3) == pytest.approx((296.6, 197.7), abs=0.1)
    r = ab.groupe_tendu(b, ab.Groupe(2, 2, 280, 280, 400, 400), 245, 640, 800, 100e3)
    assert c(r, "ancrage_acier").valeurs["Rd"][0] == pytest.approx(130.7, abs=0.05) and c(r, "ancrage_cone").taux == pytest.approx(0.506, abs=1e-3)


def test_element_etroit_extraction_et_eclatement_skyciv():
    """Fondation de 500 × 500 × 350 mm, tiges de 12 mm à 75 mm des bords : 63,22 kN au cône, 339,29 kN à l'extraction, 48,16 kN à l'éclatement d'une tige."""
    b, g = ab.Beton(25, 300, 60, 12, 75, 75, 350), ab.Groupe(2, 2, 350, 350, 75, 75)
    N, v = ab.cone(b, g)
    assert v["hef retenu"][0] == pytest.approx(116.7, abs=0.05) and N / 1.5e3 == pytest.approx(63.22, abs=0.02)
    r = ab.groupe_tendu(b, g, 84.3, 640, 800, 50e3)
    assert c(r, "ancrage_extraction").valeurs["Rd"][0] == pytest.approx(339.29, abs=0.05) and c(r, "ancrage_cone").taux == pytest.approx(0.79, abs=5e-3)
    assert ab.eclatement(b, 75, 75, 1, 0) / 1.5e3 == pytest.approx(48.16, abs=0.02)


def test_bord_en_cisaillement_idea():
    """fck = 25 MPa, d = 12 mm, lf = 144 mm, exposants 0,14 et 0,07 (bord à 75 mm) : V0Rk,c = 11,0 kN."""
    assert ab.bord_unitaire(25, 12, 144, 75) / 1e3 == pytest.approx(11.0, abs=0.05)


def test_ce_qui_n_est_pas_calcule_reste_non_verifie():
    g = ab.Groupe(1, 2, 0, 200, 400, 800)
    b = ab.Beton(25, 400, 60, 24, 400, 400, 800)
    r = ab.groupe_tendu(b, g, 353, 240, 400, 50e3)
    assert c(r, "ancrage_fendage").etat == "non_traite" and etat_global(r) == "Incomplet"
    r = ab.groupe_tendu(ab.Beton(25, 400, 60, 24, 400, 400, 800, armature_fendage=True), g, 353, 240, 400, 50e3)
    assert c(r, "ancrage_fendage").etat == "non_applicable" and etat_global(r) == "Contrôles satisfaits"
    for k in ({"hef": 900}, {"dh": 20}, {"cx": 0}, {"fck": 5}):
        with pytest.raises(DonneesInvalides):
            ab.Beton(**{**dict(fck=25, hef=400, dh=60, d=24, cx=400, cy=400, h=800), **k})


def test_sens_de_variation():
    """Plus d'ancrage, de bord ou de béton n'aggrave jamais un taux ; plus d'effort ne l'améliore jamais."""
    g = ab.Groupe(1, 2, 0, 200, 300, 700)
    base = dict(fck=25, hef=300, dh=60, d=24, cx=300, cy=300, h=700)

    def pire(N=60e3, V=20e3, **k):
        b = ab.Beton(**{**base, **k})
        t, v = ab.groupe_tendu(b, g, 353, 240, 400, N), ab.groupe_cisaille(b, ab.Groupe(2, 2, 400, 200, 300, 300), 353, 240, 400, V)
        return max(x.taux for x in [*t, *v, *ab.interaction(t, v)] if x.taux is not None)

    u = pire()
    assert pire(fck=35) < u and pire(cy=400) <= u and pire(N=70e3) > u and pire(V=30e3) > u and pire(fissure=False) < u
    assert math.isfinite(u)


def test_interaction():
    t, v = [ab._c("ancrage_acier", "", "", 60, 100, ""), ab._c("ancrage_cone", "", "", 50, 100, "")], [ab._c("ancrage_acier_V", "", "", 80, 100, ""), ab._c("ancrage_bord", "", "", 50, 100, "")]
    r = ab.interaction(t, v)
    assert r[0].taux == pytest.approx(1.0) and r[1].taux == pytest.approx(2 * 0.5**1.5)
