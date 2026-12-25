"""Barres décalées : solutions exactes, puis comparaison à un modèle dont les bras rigides sont de vraies barres très raides."""

import numpy as np
import pytest
from test_structure import EA, EI, ENC, SECTIONS, extremes, modele

from charpente.structure.analytique import controler
from charpente.structure.modele import Barre, CasCharge, ChargeBarre, ChargePoint, Combinaison, ModeleStructure, Point
from charpente.structure.modele import Appui
from charpente.structure.resultats import ResultatAnalyse, analyser

M_ = {"M": {"E": {"valeur": 210000, "unite": "MPa"}, "G": {"valeur": 81000, "unite": "MPa"}, "rho": {"valeur": 7850, "unite": "kg/m³"}}}


def _console(actif, second=False):
    m = modele({"A": (0, 0), "B": (4, 0)}, [("P", "A", "B")], {"A": ENC}, noeuds=[dict(point="B", fx=-100)], combis=[dict(id="E", facteurs={"G": 1.0})])
    m.barres[0].decalage_z = 300
    m.options.excentricites, m.options.second_ordre = actif, second
    return m


def test_console_a_effort_excentre():
    """Effort normal appliqué au point, barre 300 mm au-dessus : moment constant P·e, flèche P·e·L²/(2EI)."""
    from test_structure import MATERIAUX

    r = analyser(_console(True), SECTIONS, MATERIAUX)
    e = extremes(r, s="G")
    assert e["N"] == pytest.approx((-100, -100)) and [abs(x) for x in e["My"]] == pytest.approx([30, 30])
    w = r.deformee("G", "P")["u"][-1]
    assert abs(w[2]) == pytest.approx(30 * 16 / (2 * EI), rel=1e-6)
    assert w[0] == pytest.approx(-100 * 4 / EA, rel=1e-6)  # l'axe de la barre ne fait que se raccourcir
    ap = r.reactions_noeuds("G")[r.points.index("A")]
    assert ap == pytest.approx([100, 0, 0, 0, 0, 0], abs=1e-9)
    bis = ResultatAnalyse.depuis_json(r.en_json())
    assert np.array_equal(bis.excentre, r.excentre)
    # sans l'option, le décalage n'a aucun effet et un avertissement le dit
    m = _console(False)
    assert extremes(analyser(m, SECTIONS, MATERIAUX), s="G")["My"] == pytest.approx((0, 0), abs=1e-9)
    assert any("décalées" in c.texte for c in controler(m, SECTIONS, MATERIAUX))


def test_second_ordre_excentre():
    """Colonne à charge excentrée : M(encastrement) = P·e / cos(kL) (formule de la sécante)."""
    from test_structure import MATERIAUX

    P, L = 100.0, 4.0
    r = analyser(_console(True, True), SECTIONS, MATERIAUX)
    k = np.sqrt(P / EI)
    m = np.abs(extremes(r, s="E")["My"])
    # l'encastrement est au point : la barre y arrive par le bras ; le moment y vaut P (e + flèche) = P e / cos kL
    assert m.max() == pytest.approx(P * 0.3 / np.cos(k * L), rel=2e-3)


def test_identique_a_des_bras_presque_rigides():
    g = np.random.default_rng(4)
    raide = lambda n: {k: ({**v, "valeur": v["valeur"] * n} if k in ("A", "Iy", "Iz", "It") else v) for k, v in SECTIONS["S"].items()}  # noqa: E731
    sections = {"S": SECTIONS["S"], "R": raide(1e3)}
    for _ in range(6):
        p = {"A": (0, 0, 0), "B": tuple(g.uniform(1, 4, 3)), "C": tuple(g.uniform(4, 8, 3))}
        dy, dz = g.uniform(150, 300, 2) * g.choice([-1, 1], 2)
        ang = float(g.uniform(0, 90))
        charges = [ChargeBarre(cas="G", barre="X", q1=-5, q2=-9, a=0.3), ChargeBarre(cas="G", barre="X", genre="ponctuelle", q1=7, a=0.8, direction="y"),
                   ]
        base = dict(type_analyse="espace", cas=[CasCharge(id="G")], combinaisons=[Combinaison(id="E", facteurs={"G": 1}, origine="t")])
        m = ModeleStructure(points=[Point(id=k, x=v[0], y=v[1], z=v[2]) for k, v in p.items()], appuis=[Appui(point="A", bloques=ENC), Appui(point="C", bloques=["dx", "dy", "dz"])],
                            barres=[Barre(id="X", i="A", j="B", profil="S", materiau="M", angle=ang, decalage_y=dy, decalage_z=dz), Barre(id="Y", i="B", j="C", profil="S", materiau="M")],
                            charges_barres=charges, charges_points=[ChargePoint(cas="G", point="B", fx=3, fy=-4, fz=-10)], **base)
        m.options.excentricites = True
        r = analyser(m, sections, M_)
        from charpente.structure.analytique import axes_locaux

        R = axes_locaux(p["A"], p["B"], ang)
        e = (R[1] * dy + R[2] * dz) / 1000
        q = {**p, "A2": tuple(np.array(p["A"]) + e), "B2": tuple(np.array(p["B"]) + e)}
        m2 = m.model_copy(deep=True)
        m2.options.excentricites = False
        m2.points = [Point(id=k, x=v[0], y=v[1], z=v[2]) for k, v in q.items()]
        m2.barres[0].i, m2.barres[0].j, m2.barres[0].decalage_y, m2.barres[0].decalage_z = "A2", "B2", 0, 0
        m2.barres += [Barre(id="RA", i="A", j="A2", profil="R", materiau="M"), Barre(id="RB", i="B", j="B2", profil="R", materiau="M")]
        # l'écart suit a/n + b/n² (n : raideur) : trois raideurs donnent la limite des bras infiniment rigides
        rs = [analyser(m2, {**sections, "R": raide(n)}, M_) for n in (2e2, 4e2, 8e2)]
        limite = lambda x, y, z: (8 * np.array(z) - 6 * np.array(y) + np.array(x)) / 3  # noqa: E731
        for b in ("X", "Y"):
            a_, s = r.efforts("G", b), [x.efforts("G", b) for x in rs]
            ref = max(np.abs(a_[k]).max() for k in ("N", "Vy", "Vz", "My", "Mz"))
            for k in ("N", "Vy", "Vz", "My", "Mz", "Mt"):
                assert np.abs(np.array(a_[k]) - limite(*(x[k] for x in s))).max() < 0.01 * ref, (b, k)
        d1, *ds = (x.deformee("G", "X") for x in (r, *rs))
        assert np.abs(d1["u"] - limite(*(d["u"] for d in ds))).max() < 1e-3 * np.abs(d1["u"]).max() and np.allclose(d1["position"], ds[0]["position"])
