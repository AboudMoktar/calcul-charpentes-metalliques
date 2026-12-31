"""Équilibre statique EQU, situations accidentelles et damiers : comparés à des calculs à la main."""

import numpy as np
import pytest

from charpente.structure import combinaisons, equilibre
from charpente.structure.modele import Appui, Barre, CasCharge, ChargeBarre, ChargePoint, ChargeSurface, ModeleStructure, Point, Surface

pytestmark = pytest.mark.filterwarnings("error")


def _m(pts, barres, appuis, cas, **k):
    return ModeleStructure(type_analyse=k.pop("type_analyse", "espace"), points=[Point(id=i, x=x, y=y, z=z) for i, (x, y, z) in pts.items()], barres=[Barre(id=a + b, i=a, j=b, profil="P", materiau="M") for a, b in barres],
                           appuis=[Appui(point=p, bloques=["dx", "dy", "dz"]) for p in appuis], cas=cas, **k)


G, Q = CasCharge(id="G", poids_propre=True), CasCharge(id="Q", nature="Exploitation", categorie="B : bureaux")


def test_poutre_en_porte_a_faux():
    """Appuis en 0 et 6 m, bout libre à 10 m. Autour de B : 1 kN/m retient sur 6 m (18 kN.m) et renverse sur 4 m (8 kN.m) ; 5 kN en bout, à 4 m."""
    m = _m({"A": (0, 0, 0), "B": (6, 0, 0), "C": (10, 0, 0)}, [("A", "C")], ["A", "B"], [G, Q], type_analyse="plan", charges_points=[ChargePoint(cas="Q", point="C", fz=-5)])
    e = equilibre.controler(m, {"AC": 1.0})
    b = next(x for x in e.aretes if x.de == "B")
    assert b.stabilisant == pytest.approx(0.9 * 18) and b.renversant == pytest.approx(1.1 * 8 + 1.5 * 20) and e.pire is b and b.taux > 1 and "1,5 Q" in b.detail
    a = next(x for x in e.aretes if x.de == "A")
    assert a.renversant == 0 and a.stabilisant == pytest.approx(0.9 * 50)  # tout retient, l'exploitation favorable est ignorée
    m.annexe.valeurs.update(gamma_g_inf_equ=0.8, gamma_g_sup_equ=1.2)
    b = next(x for x in equilibre.controler(m, {"AC": 1.0}).aretes if x.de == "B")
    assert b.stabilisant == pytest.approx(0.8 * 18) and b.renversant == pytest.approx(1.2 * 8 + 30)


def test_batiment_sous_le_vent():
    """Boîte de 6 × 4 m, 3 m de haut, 100 kN au centre. Vent X de 40 kN en tête : autour de x = 6, 120 kN.m contre 300 ; vent Y : autour de y = 4, 120 contre 200."""
    coins = {"A": (0, 0), "B": (6, 0), "C": (6, 4), "D": (0, 4)}
    pts = {**{k: (*v, 0) for k, v in coins.items()}, **{k + "1": (*v, 3) for k, v in coins.items()}}
    cas = [CasCharge(id="G"), CasCharge(id="WX", nature="Vent"), CasCharge(id="WY", nature="Vent"), CasCharge(id="S", nature="Neige", categorie="Neige, altitude ≤ 1000 m")]
    m = _m(pts, [(k, k + "1") for k in coins], list(coins), cas, charges_points=[ChargePoint(cas="G", point=k + "1", fz=-25) for k in coins] + [ChargePoint(cas="WX", point=k + "1", fx=10) for k in coins]
           + [ChargePoint(cas="WY", point=k + "1", fy=10) for k in coins] + [ChargePoint(cas="S", point="B1", fz=-7)])
    e = equilibre.controler(m, dict.fromkeys((b.id for b in m.barres), 0.0))
    r = {frozenset((x.de, x.a)): x for x in e.aretes}
    assert len(r) == 4 and not e.motif
    est, nord = r[frozenset("BC")], r[frozenset("CD")]
    assert (est.stabilisant, est.renversant) == pytest.approx((270, 180)) and (nord.stabilisant, nord.renversant) == pytest.approx((180, 180)) and "WX" in est.detail and "WY" in nord.detail  # la neige, au droit d'un appui ou à l'intérieur, ne renverse pas
    assert r[frozenset("DA")].renversant == 0
    m.points[4].x = m.points[7].x = -1  # têtes déportées, neige dessus : elle accompagne le vent à ψ0 = 0,5, ou domine
    m.charges_points[-1].point = "A1"
    m.charges_points += [ChargePoint(cas="WX", point=k + "1", fx=-20) for k in coins]
    x = {frozenset((x.de, x.a)): x for x in equilibre.controler(m, dict.fromkeys((b.id for b in m.barres), 0.0)).aretes}[frozenset("DA")]
    assert x.renversant == pytest.approx(1.1 * 50 * 1 + 1.5 * 120 + 1.5 * 0.5 * 7) and x.stabilisant == pytest.approx(0.9 * 50 * 6) and "0,75 S" in x.detail


def test_contre_une_integration_independante():
    """Charges trapézoïdales, projetées, locales, de surface, poids propre : parts positives et négatives retrouvées par une somme sur 20 000 points."""
    rng = np.random.default_rng(4)
    pts = {"A": (0, 0, 0), "B": (5, 1, 0.5), "C": (4, 6, 0), "D": (-1, 5, 1), "E": (8, 3, 4), "F": (-3, 2, 5)}
    m = _m(pts, [("A", "E"), ("B", "F"), ("C", "E"), ("D", "F"), ("E", "F")], "ABCD", [G])
    for b in m.barres:
        a, z = sorted(rng.uniform(0, m.longueur(b), 2))
        m.charges_barres += [ChargeBarre(cas="G", barre=b.id, direction="xyz"[k], q1=rng.uniform(-5, 5), q2=rng.uniform(-5, 5), a=a, b=z, repere=("global", "local", "projete")[k]) for k in range(3)]
    lignes, points = equilibre._charges(m, {b.id: 0.7 for b in m.barres}, {})
    assert len(lignes) == 20
    s = (np.arange(20000) + 0.5) / 20000
    for _, _, O, e in equilibre._contour(m)[0]:
        st, dst = equilibre._parts(lignes, points, O, e)
        for k, (_, r0, r1, f0, f1) in enumerate(lignes):
            M = np.cross(r0 + s[:, None] * (r1 - r0) - O, f0 + s[:, None] * (f1 - f0)) @ e * np.linalg.norm(r1 - r0) / len(s)
            assert (dst[k], st[k]) == pytest.approx((M[M > 0].sum(), -M[M < 0].sum()), rel=1e-5, abs=1e-6)


def test_appuis_insuffisants_et_categorie_absente():
    m = _m({"A": (0, 0, 0), "B": (0, 0, 5)}, [("A", "B")], ["A"], [G])
    assert "encastrement" in equilibre.controler(m, {"AB": 1.0}).motif and equilibre.controler(m, {"AB": 1.0}).pire is None
    m = _m({"A": (0, 0, 0), "B": (4, 3, 0)}, [("A", "B")], ["A", "B"], [G])
    e = equilibre.controler(m, {"AB": 1.0})
    assert "alignés" in e.motif and [x.stabilisant for x in e.aretes] == pytest.approx([0.9 * 12.5] * 2)
    m.cas.append(CasCharge(id="X", nature="Exploitation"))
    assert "Catégorie" in equilibre.controler(m, {"AB": 1.0}).motif


def test_surface_et_panneau():
    """Plancher de 4 × 4 m débordant de 1 m des appuis : 2 kN/m² renversent sur 1 m, retiennent sur 3 m."""
    pts = {"A": (0, 0, 3), "B": (4, 0, 3), "C": (4, 4, 3), "D": (0, 4, 3), "a": (0, 0, 0), "b": (3, 0, 0), "c": (3, 4, 0), "d": (0, 4, 0)}
    m = _m(pts, [("A", "B"), ("B", "C"), ("D", "C"), ("A", "D")], "abcd", [CasCharge(id="G")], surfaces=[Surface(id="S", barres=["AB", "BC", "DC", "AD"], porteuse="AB", charges=[ChargeSurface(cas="G", q=-2, origine="essai")])])
    x = {frozenset((x.de, x.a)): x for x in equilibre.controler(m, dict.fromkeys((b.id for b in m.barres), 0.0)).aretes}[frozenset("bc")]
    assert x.renversant == pytest.approx(1.1 * 2 * 4 * 1 * 0.5) and x.stabilisant == pytest.approx(0.9 * 2 * 4 * 3 * 1.5)


def test_combinaisons_accidentelles():
    """G + A + ψ1·Q dominante + ψ2·Q d'accompagnement, une action accidentelle à la fois ; jamais les cas sismiques."""
    m = ModeleStructure(cas=[CasCharge(id="G"), Q, CasCharge(id="V", nature="Vent"), CasCharge(id="CHOC", nature="Accidentelle"), CasCharge(id="GRUE", nature="Accidentelle"), CasCharge(id="SX", nature="Accidentelle", categorie=combinaisons.SEISME)])
    acc = [c for c in combinaisons.generer(m) if c.id.startswith("ACC")]
    f = [c.facteurs for c in acc if "CHOC" in c.facteurs]
    assert {"G": 1, "CHOC": 1} in f and {"G": 1, "CHOC": 1, "Q": 0.5} in f and {"G": 1, "CHOC": 1, "Q": 0.3, "V": 0.2} in f and {"G": 1, "CHOC": 1, "V": 0.2} in f and {"G": 1, "CHOC": 1, "Q": 0.5} in f and len(f) == 4
    assert len(acc) == 8 and all(c.type == "ELU" and "6.11b" in c.origine and "SX" not in c.facteurs and not {"CHOC", "GRUE"} <= set(c.facteurs) for c in acc)
    r = combinaisons.Reglages(accidentelles=False)
    assert not any("CHOC" in c.facteurs for c in combinaisons.generer(m, r))


def test_damiers():
    """Trois travées chargées séparément : les sept dispositions, et la travée du milieu seule, absente sans l'option."""
    m = ModeleStructure(cas=[CasCharge(id="G"), *(CasCharge(id=f"Q{k}", nature="Exploitation", categorie="B : bureaux") for k in (1, 2, 3))])
    sans, avec = combinaisons.generer(m), combinaisons.generer(m, combinaisons.Reglages(damiers=True))
    d = {frozenset(k for k in c.facteurs if k != "G") for c in avec if c.type == "ELU"}
    assert len(d) == 8 and frozenset({"Q1", "Q3"}) in d and not any(set(c.facteurs) & {"Q2"} and "Q1" not in c.facteurs for c in sans)
    assert {tuple(sorted(c.facteurs.items())) for c in sans} <= {tuple(sorted(c.facteurs.items())) for c in avec}


def test_glissement_et_massifs():
    """100 kN au centre, vent de 40 kN : H = 60, V = 90, il faudrait un frottement de 0,67. Des massifs de 1 m³ ajoutent 25 kN à chaque appui."""
    from charpente.structure.modele import Fondation

    coins = {"A": (0, 0), "B": (6, 0), "C": (6, 4), "D": (0, 4)}
    pts = {**{k: (*v, 0) for k, v in coins.items()}, **{k + "1": (*v, 3) for k, v in coins.items()}}
    m = _m(pts, [(k, k + "1") for k in coins], list(coins), [CasCharge(id="G"), CasCharge(id="W", nature="Vent"), CasCharge(id="U", nature="Vent")],
           charges_points=[ChargePoint(cas="G", point=k + "1", fz=-25) for k in coins] + [ChargePoint(cas="W", point=k + "1", fx=10) for k in coins] + [ChargePoint(cas="U", point=k + "1", fz=20) for k in coins])
    p = dict.fromkeys((b.id for b in m.barres), 0.0)
    e = equilibre.controler(m, p)
    g = {x.cas: x for x in e.glissements}
    assert (g["W"].H, g["W"].V, g["W"].frottement) == pytest.approx((60, 90, 2 / 3)) and g["U"].V == pytest.approx(90 - 120) and g["U"].frottement == float("inf") and e.glissements[0].cas == "U" and all(x.massifs == 0 for x in e.aretes)
    m.fondations = [Fondation(id="F", points=list("ABCD"), Bx=1, By=1, h=1, D=1, ax=0.3, ay=0.3)]
    x = {frozenset((x.de, x.a)): x for x in equilibre.controler(m, p).aretes}[frozenset("BC")]
    assert x.massifs == pytest.approx(0.9 * 2 * 25 * 6) and x.taux_avec_massifs == pytest.approx(x.renversant / (x.stabilisant + 270)) and x.taux > x.taux_avec_massifs


def test_groupes_dans_l_equilibre():
    """Deux positions exclusives d'une même charge ne s'ajoutent pas ; un cas lié s'ajoute au sien."""
    m = _m({"A": (0, 0, 0), "B": (6, 0, 0), "C": (10, 0, 0)}, [("A", "C")], ["A", "B"], [G, Q.model_copy(update={"id": "Q1"}), Q.model_copy(update={"id": "Q2"})], type_analyse="plan",
           charges_points=[ChargePoint(cas="Q1", point="C", fz=-5), ChargePoint(cas="Q2", point="C", fz=-3)])
    val = lambda: next(x for x in equilibre.controler(m, {"AC": 0.0}).aretes if x.de == "B").renversant  # noqa: E731
    assert val() == pytest.approx(1.5 * 32)
    from charpente.structure.modele import GroupeCharges

    m.groupes_charges = [GroupeCharges(nom="P", mode="un_seul")]
    m.cas[1].groupe = m.cas[2].groupe = "P"
    assert val() == pytest.approx(1.5 * 20)
    m.cas[2].groupe, m.cas[2].avec = "", "Q1"
    assert val() == pytest.approx(1.5 * 32)
