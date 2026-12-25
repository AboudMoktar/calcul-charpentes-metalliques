"""Déplacements, rotations, symétries, coupes : la structure transformée doit donner exactement les mêmes efforts."""

import math

import numpy as np
import pytest
from test_structure import MATERIAUX, SECTIONS

from charpente.structure import generateurs
from charpente.structure import transformations as tr
from charpente.structure.analytique import axes_locaux
from charpente.structure.modele import CasCharge, ChargeBarre, ChargePoint, Combinaison, ModeleStructure
from charpente.structure.resultats import analyser


def portique():
    m = generateurs.portiques(ModeleStructure(), 12, 5, 6, "S", "S", "M")
    m.cas = [CasCharge(id="G")]
    m.charges_barres = [ChargeBarre(cas="G", barre=b.id, q1=-8, q2=-3, a=0.5) for b in m.barres if b.nature != "Poteau"] + [ChargeBarre(cas="G", barre="PO1", direction="x", q1=2)]
    m.combinaisons = [Combinaison(id="E", facteurs={"G": 1.0}, origine="Test")]
    m.type_analyse = "espace"
    for a in m.appuis:
        a.bloques = ["dx", "dy", "dz", "rx", "ry", "rz"]
    return m


def efforts(m, b, r=None):
    e = (r or analyser(m, SECTIONS, MATERIAUX)).efforts("E", b)
    return np.array([[np.min(e[k]), np.max(e[k])] for k in ("N", "Vz", "My")])


def test_rotation_et_deplacement_conservent_les_efforts():
    m = portique()
    ref = {b.id: efforts(m, b.id) for b in m.barres}
    n = tr.tourner(tr.deplacer(m, [b.id for b in m.barres], dx=3, dy=-2, dz=1), [b.id for b in m.barres], axe="z", degres=37, centre=(1, 2, 0))
    # la charge horizontale selon X global tourne avec la structure
    c = n.charges_barres.pop()
    for d, v in (("x", math.cos(math.radians(37))), ("y", math.sin(math.radians(37)))):
        n.charges_barres.append(c.model_copy(update={"direction": d, "q1": 2 * v}))
    for b in m.barres:
        assert efforts(n, b.id) == pytest.approx(ref[b.id], abs=1e-6)
        # l'âme suit le mouvement
        z0, z1 = (axes_locaux(x.point(b.i).xyz, x.point(b.j).xyz, x.barre(b.id).angle)[2] for x in (m, n))
        a = math.radians(37)
        assert z1 == pytest.approx([z0[0] * math.cos(a) - z0[1] * math.sin(a), z0[0] * math.sin(a) + z0[1] * math.cos(a), z0[2]], abs=1e-6)


def test_symetrie():
    m = portique()
    g = m.model_copy(deep=True)
    demi = [b.id for b in m.barres if max(m.point(b.i).x, m.point(b.j).x) <= 6 + 1e-9]
    for b in [b.id for b in m.barres if b.id not in demi]:
        g.supprimer_barre(b)
    g.points = [p for p in g.points if p.x <= 6]
    g.appuis = [a for a in g.appuis if any(p.id == a.point for p in g.points)]
    g.barres[0].decalage_y = 30
    r, neuves = tr.symetrie(g, demi, "x", 6)
    assert len(r.barres) == len(m.barres) and len(r.points) == len(m.points) and len(r.appuis) == 2 and len(neuves) == 2
    b, c = r.barre(demi[0]), r.barre(neuves[0])
    axe = lambda x: axes_locaux(r.point(x.i).xyz, r.point(x.j).xyz, x.angle)  # noqa: E731
    d0, d1 = axe(b)[1] * b.decalage_y, axe(c)[1] * c.decalage_y
    assert d1 == pytest.approx([-d0[0], d0[1], d0[2]], abs=1e-9)
    with pytest.raises(Exception, match="existantes"):
        tr.symetrie(r, [x.id for x in r.barres], "x", 6)


def test_couper_ne_change_pas_les_efforts():
    m = portique()
    r0 = analyser(m, SECTIONS, MATERIAUX)
    t = next(b for b in m.barres if b.nature != "Poteau")
    n, (p,) = tr.diviser(m, t.id, distances=[2.345])
    n, neuve = tr.couper(n, t.id, p)
    r1 = analyser(n, SECTIONS, MATERIAUX)
    a, b, c = r0.efforts("E", t.id), r1.efforts("E", t.id), r1.efforts("E", neuve)
    for k in ("N", "Vz", "My"):
        assert (a[k][0], a[k][-1]) == pytest.approx((b[k][0], c[k][-1]), abs=1e-6)
        assert max(max(b[k]), max(c[k])) == pytest.approx(max(a[k]), rel=2e-3, abs=0.02)
    assert n.barre(t.id).relache_j == [] and len(tr.diviser(m, t.id, 4)[1]) == 3


def test_fusion_alignement_groupes_copies():
    m = portique()
    n = tr.deplacer(m, points=[m.points[0].id], dx=0.002)
    n.points.append(m.points[0].model_copy(update={"id": "ZZ"}))
    n.charges_points.append(ChargePoint(cas="G", point="ZZ", fz=-1))
    f, k = tr.fusionner_points(n)
    assert k == 1 and f.charges_points[0].point == m.points[0].id and len(f.points) == len(m.points)
    a = tr.aligner(n, [m.points[1].id, m.points[0].id], "x")
    assert a.point(m.points[0].id).x == m.points[1].x
    assert {b.groupe for b in tr.grouper(m, {"PO1"}, "Façade").barres} == {"Portique1", "Façade"}
    r, ids = tr.copie_tournante(m, [b.id for b in m.barres], "z", 120, (20, 0, 0), 2)
    assert len(ids) == 2 * len(m.barres) and len(r.appuis) == 6
    ref = efforts(m, "PO1", analyser(m, SECTIONS, MATERIAUX))
    q = m.model_copy(deep=True)
    q.charges_barres.pop()
    r.charges_barres = [c for c in r.charges_barres if c.direction == "z"]
    s, u = analyser(q, SECTIONS, MATERIAUX), analyser(r, SECTIONS, MATERIAUX)
    assert ref is not None and efforts(r, ids[0], u) == pytest.approx(efforts(q, m.barres[0].id, s), abs=1e-4)  # points arrondis au micron
