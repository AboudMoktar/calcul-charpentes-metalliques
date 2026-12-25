"""Plaques : solutions de référence de Timoshenko et Woinowsky-Krieger, tests de base et propriétés."""

import math

import numpy as np
import pytest

from charpente.domaine.erreurs import DonneesInvalides
from charpente.structure.plaques import BORDS, ChargePlaque, Ouverture, Plaque, calculer

E, NU = 210000.0, 0.3


def D(t):
    return E * t**3 / 12 / (1 - NU**2)


@pytest.mark.parametrize("rapport,w,mx,my", [(1.0, 0.00406, 0.0479, 0.0479), (1.5, 0.00772, 0.0812, 0.0498), (2.0, 0.01013, 0.1017, 0.0464)])
def test_appuyee_pression_uniforme(rapport, w, mx, my):
    """Timoshenko, table 8 : a petit côté, w = α q a⁴ / D, moments au centre."""
    a, t, q = 1000.0, 8.0, 0.01
    r = calculer(Plaque(rapport * a, a, t, E, NU, charges=[ChargePlaque("surface", q)], maille=a / 40))
    assert np.nanmax(r.w) == pytest.approx(w * q * a**4 / D(t), rel=0.01)
    j, i = r.m.shape[0] // 2, r.m.shape[1] // 2
    assert abs(r.m[j, i, 1]) == pytest.approx(mx * q * a**2, rel=0.01)  # flexion selon le petit côté
    assert abs(r.m[j, i, 0]) == pytest.approx(my * q * a**2, rel=0.015)
    assert r.reaction == pytest.approx(-q * a * a * rapport, rel=1e-9)


def test_encastree():
    """Timoshenko, table 35 : w = 0,00126 q a⁴/D, moment d'encastrement 0,0513 q a², au centre 0,0231 q a²."""
    a, t, q = 1000.0, 8.0, 0.01
    r = calculer(Plaque(a, a, t, E, NU, dict.fromkeys(BORDS, "encastre"), charges=[ChargePlaque("surface", q)], maille=a / 60))
    assert np.nanmax(r.w) == pytest.approx(0.00126 * q * a**4 / D(t), rel=0.015)
    j = r.m.shape[0] // 2
    m = r.m[j, :, 0]
    # valeur au bord extrapolée depuis les deux premiers centres d'éléments
    assert abs(m[0] + (m[0] - m[1]) / 2) == pytest.approx(0.0513 * q * a**2, rel=0.03)
    assert abs(m[len(m) // 2]) == pytest.approx(0.0231 * q * a**2, rel=0.02)


def test_charge_concentree():
    a, t, P = 1000.0, 8.0, 1000.0
    r = calculer(Plaque(a, a, t, E, NU, charges=[ChargePlaque("point", P, a / 2, a / 2)], maille=a / 50))
    assert np.nanmax(r.w) == pytest.approx(0.01160 * P * a**2 / D(t), rel=0.01)


@pytest.mark.parametrize("t", [1.0, 5.0, 20.0])
def test_pas_de_verrouillage(t):
    """La flèche réduite reste la même de 1/1000 à 1/50 d'épaisseur."""
    a, q = 1000.0, 1e-3
    r = calculer(Plaque(a, a, t, E, NU, charges=[ChargePlaque("surface", q)], maille=a / 24))
    assert np.nanmax(r.w) * D(t) / q / a**4 == pytest.approx(0.00406, rel=0.02)


def test_console_en_flexion():
    """Bande encastrée à un bout, Poisson nul : une poutre."""
    L, b, t, q = 1000.0, 100.0, 10.0, 0.002
    r = calculer(Plaque(L, b, t, E, 0.0, {"gauche": "encastre", "droite": "libre", "bas": "libre", "haut": "libre"}, charges=[ChargePlaque("surface", q)], maille=20))
    assert np.nanmax(r.w) == pytest.approx(q * L**4 / 8 / (E * t**3 / 12), rel=3e-3)
    assert abs(r.m[0, 0, 0]) == pytest.approx(q * (L - 10) ** 2 / 2, rel=5e-3)


def test_traction_uniforme_exacte():
    """Champ constant : exact quel que soit le maillage."""
    c = [ChargePlaque("bord", bord="gauche", n=100), ChargePlaque("bord", bord="droite", n=100), ChargePlaque("bord", bord="haut", n=-40), ChargePlaque("bord", bord="bas", n=-40)]
    r = calculer(Plaque(700, 400, 10, E, NU, charges=c, maille=90))
    assert np.allclose(r.n[..., 0], 100) and np.allclose(r.n[..., 1], -40) and np.allclose(r.n[..., 2], 0, atol=1e-7)
    assert np.allclose(r.vm, math.sqrt(10**2 + 10 * 4 + 4**2))
    assert np.nanmax(r.u[..., 0]) == pytest.approx(700 / E * (10 + NU * 4))
    tc = [ChargePlaque("bord", bord=b, t=30) for b in BORDS]
    r = calculer(Plaque(700, 400, 10, E, NU, charges=tc, maille=90))
    assert np.allclose(r.n[..., 2], 30) and np.allclose(r.n[..., :2], 0, atol=1e-7)


def test_poutre_dans_son_plan():
    """Console élancée chargée au bout, dans le plan : flexion plus cisaillement (Timoshenko)."""
    L, h, t, V = 1000.0, 100.0, 10.0, 1000.0
    r = calculer(Plaque(L, h, t, E, NU, tenus={"gauche": "xy"}, charges=[ChargePlaque("bord", bord="droite", t=V / h)], maille=12.5))
    I = t * h**3 / 12  # noqa: E741
    G_ = E / 2 / (1 + NU)
    assert np.nanmax(np.abs(r.u[:, -1, 1])) == pytest.approx(V * L**3 / 3 / E / I + V * L * 6 / 5 / G_ / h / t, rel=0.01)


@pytest.mark.parametrize("rapport,k", [(1.0, 4.0), (2.0, 4.0), (1.4142, 4.5), (0.5, 6.25)])
def test_voilement_compression(rapport, k):
    """σcr = k π² D / (b² t), k = (m b/a + a/(m b))²."""
    b, t = 800.0, 6.0
    c = [ChargePlaque("bord", bord="gauche", n=-10), ChargePlaque("bord", bord="droite", n=-10)]
    r = calculer(Plaque(rapport * b, b, t, E, NU, charges=c, maille=b / 32), modes=3)
    assert r.voilement[0] * 10 == pytest.approx(k * math.pi**2 * D(t) / b**2, rel=0.01)
    assert r.voilement == sorted(r.voilement)


def test_voilement_cisaillement():
    """Plaque carrée appuyée en cisaillement pur : k = 9,34 (Timoshenko et Gere)."""
    b, t = 800.0, 6.0
    r = calculer(Plaque(b, b, t, E, NU, charges=[ChargePlaque("bord", bord=x, t=10) for x in BORDS], maille=b / 40), modes=2)
    assert r.voilement[0] * 10 == pytest.approx(9.34 * math.pi**2 * D(t) / b**2, rel=0.015)


def test_pas_de_voilement_en_traction():
    c = [ChargePlaque("bord", bord="gauche", n=10), ChargePlaque("bord", bord="droite", n=10), ChargePlaque("bord", bord="haut", n=5), ChargePlaque("bord", bord="bas", n=5)]
    assert calculer(Plaque(800, 800, 6, E, NU, charges=c), modes=2).voilement == []


def test_ouverture_et_convergence():
    """Traction d'une plaque percée d'une ouverture : équilibre sur la section réduite, et résultat stable quand la maille diminue."""
    c = [ChargePlaque("bord", bord="gauche", n=100), ChargePlaque("bord", bord="droite", n=100)]
    f = lambda m: calculer(Plaque(1000, 600, 10, E, NU, ouvertures=[Ouverture(400, 200, 600, 400)], charges=c, maille=m))  # noqa: E731
    r = f(20)
    i = int(np.searchsorted(r.x, 500)) - 1
    dy = np.diff(r.y)
    assert np.nansum(r.n[:, i, 0] * dy) == pytest.approx(100 * 600, rel=0.01)
    assert np.isnan(r.vm[~r.plein]).all()
    a, b = (np.nanmax(f(m).u[..., 0]) for m in (25, 12.5))
    assert a == pytest.approx(b, rel=0.01)


def test_appuis_ponctuels_et_equilibre():
    p = Plaque(1000, 1000, 10, E, NU, dict.fromkeys(BORDS, "libre"), appuis=[(0, 0), (1000, 0), (0, 1000), (1000, 1000)], charges=[ChargePlaque("surface", 0.005)], maille=25)
    r = calculer(p)
    assert np.nanmax(r.w) == pytest.approx(0.0257 * 0.005 * 1000**4 / D(10), rel=0.03)  # Timoshenko, table 40 : plaque sur quatre angles, ν = 0,3
    assert r.reaction == pytest.approx(-5000)


def test_refus():
    c = [ChargePlaque("surface", 0.01)]
    for p in (Plaque(1000, 1000, 10), Plaque(1000, 1000, 10, bords=dict.fromkeys(BORDS, "libre"), charges=c), Plaque(-1, 1000, 10, charges=c), Plaque(1000, 1000, 600, charges=c),
              Plaque(1000, 1000, 10, charges=[ChargePlaque("bord", bord="gauche", n=10)]), Plaque(1000, 1000, 10, charges=c, ouvertures=[Ouverture(0, 0, 2000, 10)]),
              Plaque(1000, 1000, 10, charges=c, maille=1), Plaque(1000, 1000, 10, bords={"gauche": "appuye", "droite": "libre", "bas": "libre", "haut": "libre"}, charges=c)):
        with pytest.raises(DonneesInvalides):
            calculer(p)


def test_avertissement_grande_fleche():
    r = calculer(Plaque(1000, 1000, 5, E, NU, charges=[ChargePlaque("surface", 0.01)]))
    assert any("membrane" in a for a in r.avertissements)
