"""Neige et vent : coefficients des normes, zones et équilibre des charges posées."""

import math

import pytest

from charpente.domaine.erreurs import DonneesInvalides
from charpente.normes import ec1_climat as ec1
from charpente.structure import climat, generateurs
from charpente.structure.modele import ModeleStructure


def hall(portee=20.0, h=6.0, f=8.0, n=6, ent=5.0, pannes=5):
    return generateurs.portiques(ModeleStructure(), portee, h, f, "HEA", "IPE", "S235", "Articulation", n, ent, "IPEP", pannes)


def test_pression_dynamique():
    """Terrain II, z = 7,30 m, vb = 26 m/s : calcul indépendant, formule par formule (4.3 à 4.8)."""
    p = ec1.pression(26, "II : herbe, obstacles isolés", 7.3)
    x = math.log(7.3 / 0.05)
    assert p.vm == pytest.approx(0.19 * x * 26) and p.Iv == pytest.approx(1 / x)
    assert p.qp == pytest.approx((1 + 7 / x) * 0.625 * (0.19 * x * 26) ** 2 / 1000) == pytest.approx(0.911, abs=5e-4)
    # sous zmin, la hauteur minimale s'applique ; ce(10) du terrain II vaut 2,35 (figure 4.2)
    assert ec1.pression(26, "III : banlieue, village, forêt", 2).qp == ec1.pression(26, "III : banlieue, village, forêt", 5).qp
    q = ec1.pression(26, "II : herbe, obstacles isolés", 10)
    assert q.qp / q.qb == pytest.approx(2.35, abs=0.01)
    for k in ((0, "II : herbe, obstacles isolés", 5), (26, "x", 5), (26, "II : herbe, obstacles isolés", 300)):
        with pytest.raises(DonneesInvalides):
            ec1.pression(*k)


def test_coefficients():
    assert ec1.murs(5, 20) == {"A": -1.2, "B": -0.8, "C": -0.5, "D": 0.7, "E": -0.3}
    assert ec1.murs(10, 16)["D"] == pytest.approx(0.75) and ec1.murs(10, 16)["E"] == pytest.approx(-0.4)
    j = ec1.versants_0(5)
    assert len(j) == 4 and {"F": -1.7, "G": -1.2, "H": -0.6, "I": -0.6, "J": -0.6} in j and {"F": 0, "G": 0, "H": 0, "I": -0.6, "J": 0.2} in j
    assert ec1.versants_0(10)[0]["F"] == pytest.approx(-1.3) and len(ec1.versants_0(2)) == 2
    assert ec1.versants_90(10)[0] == pytest.approx({"F": -1.45, "G": -1.3, "H": -0.65, "I": -0.55})
    assert [ec1.mu1(a) for a in (0, 30, 45, 60, 70)] == pytest.approx([0.8, 0.8, 0.4, 0, 0]) and ec1.mu1(45, True) == 0.8
    assert ec1.neige(0.65, 20) == pytest.approx(0.52)
    with pytest.raises(DonneesInvalides):
        ec1.versants_0(50)


@pytest.mark.parametrize("direction", ["+X", "-X", "+Y", "-Y"])
@pytest.mark.parametrize("f", [6.0, 6.9, 9.0])
def test_zones_couvrent_la_toiture(direction, f):
    B = climat.batiment(hall(f=f, n=4 if direction[1] == "X" else 7))
    z, e = climat.zones_toiture(B, direction)
    aire = lambda n=None: sum((x1 - x0) * (y1 - y0) for k, x0, x1, y0, y1 in z if n in (None, k))  # noqa: E731
    assert aire() == pytest.approx((B.x1 - B.x0) * (B.y1 - B.y0))
    assert aire("F") == pytest.approx(2 * e / 4 * e / 10)
    for i, a in enumerate(z):
        for b in z[i + 1:]:
            assert max(0, min(a[2], b[2]) - max(a[1], b[1])) * max(0, min(a[4], b[4]) - max(a[3], b[3])) < 1e-9
    x = [(a[1] + a[2]) / 2 for a in z if a[0] == "F"] if direction[1] == "X" else [(a[3] + a[4]) / 2 for a in z if a[0] == "F"]
    m = (B.x0 + B.x1) / 2 if direction[1] == "X" else (B.y0 + B.y1) / 2
    assert all((v < m) == (direction[0] == "+") for v in x)


def _quadrillage(B, direction, jeu, cpi, qp, pas=0.02):
    """Résultante calculée autrement : somme de petits carreaux de toiture."""
    z, _ = climat.zones_toiture(B, direction)
    al, fx, fz = math.radians(B.pente), 0.0, 0.0
    nx, ny = round((B.x1 - B.x0) / pas), round((B.y1 - B.y0) / 0.25)
    for i in range(nx):
        x = B.x0 + (i + 0.5) * pas
        for j in range(ny):
            y = B.y0 + (j + 0.5) * 0.25
            c = next(k for k, a, b, c0, d in z if a <= x <= b and c0 <= y <= d)
            p = (jeu[c] - cpi) * qp * pas * 0.25 / math.cos(al)
            s = 1 if x < B.xf else -1
            fx, fz = fx + s * p * math.sin(al), fz - p * math.cos(al)
    return fx, fz


@pytest.mark.parametrize("porteurs", ["arbaletriers", "pannes"])
def test_equilibre_du_vent(porteurs):
    m = hall()
    B = climat.batiment(m)
    assert (B.he, B.hf, len(B.portiques), len(B.poteaux)) == (6, 8, 6, 12) and B.pente == pytest.approx(math.degrees(math.atan(0.2)))
    r = climat.generer(m, climat.Reglages(vb=26, origine="Essai", porteurs=porteurs))
    qp = ec1.pression(26, "II : herbe, obstacles isolés", 8).qp
    assert len(r.cas) == 2 * 4 * 2 + 2 * 1 * 2
    mu = ec1.murs(8, 20)
    c = next(x for x in r.cas if x.nom == "Vent +X, toiture 1, cpi +0,2")
    fx, fy, fz = climat.resultante(r.modele, c.id)
    tx, tz = _quadrillage(B, "+X", ec1.versants_0(B.pente)[0], 0.2, qp)
    assert fz == pytest.approx(tz, rel=3e-3) and fz > 0 and fy == 0  # la toiture est soulevée
    assert fx - tx == pytest.approx(qp * 25 * 6 * (mu["D"] - mu["E"]), rel=5e-3)  # façades : la pression intérieure se compense
    # symétrie : le vent opposé donne l'image miroir
    o = next(x for x in r.cas if x.nom == "Vent -X, toiture 1, cpi +0,2")
    assert climat.resultante(r.modele, o.id) == pytest.approx((-fx, 0, fz))
    y = next(x for x in r.cas if x.nom == "Vent +Y, cpi -0,3")
    fx, fy, fz = climat.resultante(r.modele, y.id)
    tx, tz = _quadrillage(B, "+Y", ec1.versants_90(B.pente)[0], -0.3, qp)
    assert fz == pytest.approx(tz, rel=2e-2) and abs(fx) < 1e-6
    assert any("NON APPLIQUÉ" in t for t in r.notes)


def test_zone_a_sa_place():
    """Portique de rive : sur e/10, G et F au prorata, puis H. e = min(25 ; 16) = 16 m."""
    m = hall()
    r = climat.generer(m, climat.Reglages(vb=26, origine="Essai", directions=("+X",), cpi=(0.2,)))
    B, qp = climat.batiment(m), ec1.pression(26, "II : herbe, obstacles isolés", 8).qp
    ar = next(b for b, y in B.arbaletriers if y == 0 and m.point(m.barre(b).i).x == 0)
    cs = sorted((c for c in r.modele.charges_barres if c.barre == ar and c.cas == r.cas[0].id and c.direction == "z"), key=lambda c: c.a)
    j = ec1.versants_0(B.pente)[0]
    assert cs[0].b == pytest.approx(1.6 / math.cos(math.radians(B.pente)), abs=1e-5)
    # bande de rive 0 à 2,5 m : entièrement en F, qui va jusqu'à e/4 = 4 m
    assert cs[0].q1 == pytest.approx(-(j["F"] - 0.2) * qp * 2.5 * math.cos(math.radians(B.pente)), abs=1e-5)
    ar2 = next(b for b, y in B.arbaletriers if y == 5 and m.point(m.barre(b).i).x == 0)
    c2 = min((c for c in r.modele.charges_barres if c.barre == ar2 and c.cas == r.cas[0].id and c.direction == "z"), key=lambda c: c.a)
    # bande 2,5 à 7,5 m : 1,5 m en F et 3,5 m en G
    assert c2.q1 == pytest.approx(-((j["F"] - 0.2) * 1.5 + (j["G"] - 0.2) * 3.5) * qp * math.cos(math.radians(B.pente)), abs=1e-5)


@pytest.mark.parametrize("porteurs", ["arbaletriers", "pannes"])
def test_neige(porteurs):
    r = climat.generer(hall(), climat.Reglages(sk=0.65, origine="Essai", porteurs=porteurs))
    assert [c.nature for c in r.cas] == ["Neige"] * 3
    assert climat.resultante(r.modele, r.cas[0].id)[2] == pytest.approx(-0.8 * 0.65 * 20 * 25, rel=1e-6)
    assert climat.resultante(r.modele, r.cas[1].id)[2] == pytest.approx(-0.8 * 0.65 * 20 * 25 * 0.75, rel=1e-6)


def test_portique_seul_analyse_et_remplacement():
    from test_verification import M, P

    from charpente.structure import combinaisons
    from charpente.structure.modele import CasCharge
    from charpente.structure.resultats import analyser

    m = generateurs.portiques(ModeleStructure(), 12, 5, 6.5, "HEA200", "IPE300", "S235")
    with pytest.raises(DonneesInvalides, match="entraxe"):
        climat.generer(m, climat.Reglages(sk=0.5, origine="x"))
    m.cas = [CasCharge(id="G", poids_propre=True)]
    reg = climat.Reglages(vb=24, sk=0.5, origine="Essai", longueur=30, entraxe=5, directions=("+X",))
    r = climat.generer(m, reg)
    n = r.modele
    n.combinaisons = combinaisons.generer(n)
    a = analyser(n, P, M)
    v = next(c.id for c in r.cas if c.nature == "Vent")
    fx = a.reactions_noeuds(v)[:, 0].sum()
    assert fx == pytest.approx(-climat.resultante(n, v)[0], abs=1e-6)
    r2 = climat.generer(n, reg)
    assert len(r2.modele.cas) == len(n.cas) and len(r2.modele.charges_barres) == len(n.charges_barres)
    assert all(not {c.id for c in r.cas} & set(k.facteurs) for k in r2.modele.combinaisons)


def test_refus():
    m = hall()
    for reg in (climat.Reglages(), climat.Reglages(vb=26), climat.Reglages(vb=26, origine="x", cpi=())):
        with pytest.raises(DonneesInvalides):
            climat.generer(m, reg)
    b = hall()
    b.points[0].x += 0  # inchangé
    b.barres = [x for x in b.barres if x.nature != "Poteau"]
    with pytest.raises(DonneesInvalides, match="Poteau"):
        climat.batiment(b)
    b = hall()
    next(p for p in b.points if p.z == 8).x += 1
    with pytest.raises(DonneesInvalides):
        climat.batiment(b)


def test_exemple_publie_steel_buildings_in_europe():
    """« Steel Buildings in Europe », bâtiments à un niveau, partie 3, annexe B : vent sur un bâtiment de 60 m sur 16 m, haut de 8 m. Valeurs publiées arrondies."""
    from charpente.normes import ec1_climat as ec1
    from charpente.structure.combinaisons import defaut_aplomb

    terrain = next(t for t in ec1.TERRAINS if t.startswith("III"))
    q = ec1.pression(26, terrain, 8)
    assert q.qb == pytest.approx(0.423, abs=1e-3) and q.qp == pytest.approx(0.659, rel=0.006)
    m = ec1.murs(8, 60)  # vent sur le pignon
    assert {k: round(m[k], 1) for k in "ABCDE"} == {"A": -1.2, "B": -0.8, "C": -0.5, "D": 0.7, "E": -0.3}
    # même collection, partie 4, annexe D : portique de deux poteaux de 6 m, φ publié 3,56e-3 avec des facteurs arrondis à 0,82 et 0,87
    assert defaut_aplomb(6, 2)[0] == pytest.approx(3.56e-3, rel=0.01)


def test_tableau_7_3a_un_versant():
    """Valeurs de la DIN EN 1991-1-4:2010, relues indépendamment du code : F G H, vent à 0° puis à 180°."""
    norme = {5: ((-1.7, -1.2, -0.6), (0, 0, 0), (-2.3, -1.3, -0.8)), 15: ((-0.9, -0.8, -0.3), (0.2, 0.2, 0.2), (-2.5, -1.3, -0.9)),
             30: ((-0.5, -0.5, -0.2), (0.7, 0.7, 0.4), (-1.1, -0.8, -0.8)), 45: ((0, 0, 0), (0.7, 0.7, 0.6), (-0.6, -0.5, -0.7))}
    assert {k: (*ec1.MONO_0[k], ec1.MONO_180[k]) for k in ec1.MONO_0} == norme
