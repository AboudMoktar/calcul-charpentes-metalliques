"""Rigidité des assemblages contre deux exemples publiés, et cohérence de la courbe moment-rotation.

WJ : Weynand et Jaspart, atelier Eurocode 3, Bruxelles 2014. SCIA : « Design example of a joint with extended end plate »."""

import math

import pytest
from test_assemblages import S235, K, joint_wj, section

from charpente.domaine.erreurs import DonneesInvalides
from charpente.normes import ec3_assemblages as ea
from charpente.normes import ec3_rigidite as ri


def test_wj_composant_par_composant():
    p, poutre, poteau = joint_wj()
    p.rangees = [60]  # l'exemple ne compte que la rangée supérieure
    r = ri.encastrement(p, poutre, S235, poteau, K, Lb=47.4)
    c = r.composants
    assert (c["k1"], c["k2"], c["k3, rangée 1"], c["k4, rangée 1"], c["k10"]) == pytest.approx((3.004, 8.589, 7.728, 11.59, 5.30), rel=0.01)
    assert c["k5, rangée 1"] == pytest.approx(14.73, rel=0.02)
    assert r.Sini / 1e6 == pytest.approx(6234, rel=0.01) and r.MRd / 1e6 == pytest.approx(22.91, rel=0.01)
    assert r.secante(r.MRd * 0.6) == r.Sini and r.Sini / r.eta / 1e6 == pytest.approx(3117, rel=0.01)


def test_scia_platine_debordante_deux_rangees():
    # rangées à 245,4 ; 175,4 et 35,4 mm du centre de compression ; semelle de 9,2 mm ; platine de 305 mm
    p = ea.PlatineEncastrement(140, 305, 12, 70, [40, 110, 250], 80, ea.Boulon(16, "8.8"), 5, 3, S235)
    r = ri.encastrement(p, section("IPE 220"), S235, ea.Poteau(section("HEB 140"), S235), K, Lb=38.8)
    c = r.composants
    assert (c["k3, rangée 1"], c["k3, rangée 2"], c["k4, rangée 1"], c["k4, rangée 2"]) == pytest.approx((5.73, 5.59, 8.59, 8.39), rel=0.01)
    assert c["k5, rangée 1"] == pytest.approx(7.55, rel=0.03) and c["k5, rangée 2"] == pytest.approx(7.57, rel=0.05)  # α lu sur la figure 6.11 par les auteurs
    assert c["k2"] == pytest.approx(8.70, rel=0.01) and c["keq"] == pytest.approx(3.35, rel=0.01) and r.z == pytest.approx(216.42, rel=5e-3)
    assert r.Sini / 1e9 == pytest.approx(11.6, rel=0.01) and "k5, rangée 3" not in c


def test_courbe_moment_rotation():
    p, poutre, poteau = joint_wj()
    r = ri.encastrement(p, poutre, S235, poteau, K)
    c = r.courbe()
    assert c[0] == (0.0, 0.0) and c[-1][1] == r.MRd and all(a[0] < b[0] and a[1] < b[1] for a, b in zip(c, c[1:], strict=False))
    assert r.Sini / r.secante(r.MRd) == pytest.approx(1.5**2.7) and c[1][0] == pytest.approx(2 / 3 * r.MRd / r.Sini)


def test_classement():
    p, poutre, poteau = joint_wj()
    r = ri.encastrement(p, poutre, S235, poteau, K)
    I = 2772e4
    k = 210000 * I
    assert r.classe(I, 25 * k / r.Sini * 1.01) == "rigide" and r.classe(I, 25 * k / r.Sini * 0.99) == "semi-rigide" and r.classe(I, 0.5 * k / r.Sini * 0.99) == "articulé"
    assert r.classe(I, 8 * k / r.Sini * 1.01, 8.0) == "rigide"


def test_effet_des_dimensions():
    """Une platine plus épaisse, un poteau raidi, des moments équilibrés de part et d'autre : la rigidité ne peut que croître."""
    p, poutre, poteau = joint_wj()
    s0 = ri.encastrement(p, poutre, S235, poteau, K).Sini
    p.tp = 20
    s1 = ri.encastrement(p, poutre, S235, poteau, K).Sini
    p.raidisseur_comprime, p.t_raidisseur = True, 10
    s2 = ri.encastrement(p, poutre, S235, poteau, K)
    s3 = ri.encastrement(p, poutre, S235, ea.Poteau(poteau.section, S235, 0.0), K).Sini
    assert s0 < s1 < s2.Sini < s3 and math.isinf(s2.composants["k2"])


def test_pied_de_poteau():
    """Tableau 6.12 : relu à la main pour un pied fléchi sans effort normal, puis bornes selon l'excentricité."""
    from charpente.sections import bibliotheque as bib
    from charpente.structure.verification import section_du_catalogue

    s = section_du_catalogue("HEA300", next(x["caracteristiques"] for x in bib.lignes(["HEA"]) if x["cle"] == "HEA300"))
    p = ea.PiedPoteau(500, 400, 30, S235, 25, tiges=4, d_tige=24, entraxe=400, pince=50, ecart=200, a=8)
    r = ri.pied(p, s, K, 0.0, 60e6)
    c = r.composants
    kt, kc = 1 / (1 / c["k15"] + 1 / c["k16"]), c["k13"]
    assert r.Sini == pytest.approx(210000 * 338**2 / (1 / kt + 1 / kc)) and c["k16"] == pytest.approx(1.6 * 353 / (8 * 24 + 60 + 14.75), rel=0.27)
    comprime = ri.pied(p, s, K, 1000e3, 30e6)
    assert comprime.Sini == pytest.approx(210000 * 276**2 * kc / 2)  # toute la platine comprimée
    # avec compression : déformation des deux composants écrite directement, φ = (T/kT + C/kC)/(E·z)
    N, M, zc, zt, z = 200e3, 60e6, 138.0, 200.0, 338.0
    phi = ((M - N * zc) / z / kt + (M + N * zt) / z / kc) / (210000 * z)
    assert ri.pied(p, s, K, N, M).Sini == pytest.approx(M / phi) and M / phi > r.Sini
    phi = ((M + 50e3 * zc) / z / kt + (M - 50e3 * zt) / z / kc) / (210000 * z)
    assert ri.pied(p, s, K, -50e3, M).Sini == pytest.approx(M / phi)
    assert r.classe_pied(18260e4, 5000) == "semi-rigide" and r.classe_pied(18260e4, 5000, 0.4) == "rigide"
    with pytest.raises(DonneesInvalides):
        ri.pied(ea.PiedPoteau(500, 400, 30, S235, 25), s, K, 0, 1e6)
