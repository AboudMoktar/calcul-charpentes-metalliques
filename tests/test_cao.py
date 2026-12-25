"""Noyau de dessin 2D : géométrie exacte, édition, annulation, aller-retour DXF."""

import math

import ezdxf
import numpy as np
import pytest

from charpente.cao.document import Dessin, courbe
from charpente.cao.geometrie import Arc, Courbe, Seg, arc_par_trois_points, intersections, raccord
from charpente.cao.trace import Traceur, en_pdf
from charpente.domaine.erreurs import DonneesInvalides


@pytest.fixture
def d():
    return Dessin()


def longueur(e):
    return sum(x.longueur for x in courbe(e).elements)


def empreinte(d):
    """Contenu du dessin, indépendant des identifiants."""
    return sorted((e.dxftype(), e.dxf.layer, tuple(round(v, 6) for x in (courbe(e).elements if courbe(e) else []) for v in (*x.point(0), *x.point(0.3), *x.point(1))),
                   (e.text if e.dxftype() == "MTEXT" else e.dxf.text if e.dxf.is_supported("text") else "").replace("\\P", "\n"), tuple(round(v, 6) for p, _ in d.poignees(e) for v in p)) for e in d.entites())


def test_intersections_exactes():
    assert intersections(Seg((0, 0), (10, 10)), Seg((0, 10), (10, 0))) == [pytest.approx((5, 5))]
    assert intersections(Seg((0, 0), (1, 0)), Seg((2, -1), (2, 1))) == []
    c = Arc((0, 0), 5, 0, 2 * math.pi)
    assert sorted(intersections(Seg((-10, 3), (10, 3)), c)) == [pytest.approx((-4, 3)), pytest.approx((4, 3))]
    assert len(intersections(Seg((-10, 5), (10, 5)), c)) == 1  # tangente
    assert sorted(intersections(c, Arc((8, 0), 5, 0, 2 * math.pi))) == [pytest.approx((4, -3)), pytest.approx((4, 3))]
    demi = Arc((0, 0), 5, 0, math.pi)
    assert intersections(Seg((0, -10), (0, 10)), demi) == [pytest.approx((0, 5))]


def test_proprietes_aleatoires():
    """Sur 400 cas : point le plus proche, morceaux et décalages vérifiés par échantillonnage."""
    r = np.random.default_rng(1)
    for _ in range(400):
        e = Seg(tuple(r.uniform(-5, 5, 2)), tuple(r.uniform(-5, 5, 2))) if r.random() < 0.5 else Arc(tuple(r.uniform(-5, 5, 2)), r.uniform(0.5, 4), r.uniform(-4, 4), r.uniform(0.2, 6.2) * r.choice([-1, 1]))
        p = tuple(r.uniform(-6, 6, 2))
        t, q = e.proche(p)
        ech = [e.point(x) for x in np.linspace(0, 1, 400)]
        assert math.dist(p, q) <= min(math.dist(p, z) for z in ech) + 1e-9 and math.dist(e.point(t), q) < 1e-9
        a, b = sorted(r.uniform(0, 1, 2))
        m = e.morceau(a, b)
        assert m.point(0) == pytest.approx(e.point(a)) and m.point(1) == pytest.approx(e.point(b)) and m.longueur == pytest.approx(e.longueur * (b - a))
        o = e.decaler(0.3)
        assert all(min(math.dist(o.point(x), z) for z in ech) == pytest.approx(0.3, abs=2e-2) for x in (0.2, 0.5, 0.8))
        u = e.direction(0.5)
        v = (o.point(0.5)[0] - e.point(0.5)[0], o.point(0.5)[1] - e.point(0.5)[1])
        assert u[0] * v[1] - u[1] * v[0] == pytest.approx(0.3)  # à gauche


def test_raccord_tangent():
    r = raccord(Seg((0, 0), (10, 0)), Seg((0, 0), (0, 10)), 2, (8, 0), (0, 8))
    assert r[0].b == pytest.approx((2, 0)) and r[1].a == pytest.approx((0, 2)) and r[2].c == pytest.approx((2, 2))
    a, b, c = raccord(Seg((0, 0), (10, 1)), Seg((3, 8), (6, -2)), 1.5, (1, 0.1), (3.3, 7))
    for s, t in ((a, 0.0), (b, 1.0)):
        u, v = s.direction(), c.direction(t)
        assert abs(u[0] * v[1] - u[1] * v[0]) < 1e-9
    assert raccord(Seg((0, 0), (10, 0)), Seg((0, 0), (0, 10)), 11, (8, 0), (0, 8)) is None
    assert raccord(Seg((0, 0), (10, 0)), Seg((0, 5), (10, 5)), 1, (8, 0), (0, 5)) is None


def test_decalage_de_polyligne():
    c = Courbe([Seg((0, 0), (10, 0)), Seg((10, 0), (10, 10)), Seg((10, 10), (0, 10)), Seg((0, 10), (0, 0))], True)
    i, x = c.decalee(1), c.decalee(-1)
    assert sum(e.longueur for e in i.elements) == pytest.approx(32) and sum(e.longueur for e in x.elements) == pytest.approx(48)
    q = Courbe([Seg((0, 0), (10, 0)), Arc((10, 5), 5, -math.pi / 2, math.pi), Seg((10, 10), (0, 10))])
    o = q.decalee(2)
    assert o.elements[1].r == pytest.approx(3) and o.elements[0].b == pytest.approx((10, 2)) and o.elements[2].a == pytest.approx((10, 8))
    assert Courbe([Arc((0, 0), 5, 0, 2 * math.pi)], True).decalee(6) is None


def test_ajuster(d):
    h = d.ligne((0, 0), (100, 0))
    for x in (20, 60):
        d.ligne((x, -10), (x, 10))
    r = d.ajuster(h, (40, 1))
    assert sorted(longueur(e) for e in r) == pytest.approx([20, 40])
    c = d.cercle((40, 50), 10)
    d.ligne((40, 30), (40, 70))
    (a,) = d.ajuster(c, (49, 50))
    assert a.dxftype() == "ARC" and longueur(a) == pytest.approx(10 * math.pi) and courbe(a).elements[0].point(0.5) == pytest.approx((30, 50))
    p = d.polyligne([(200, 0), (300, 0), (300, 100)])
    d.ligne((250, -5), (250, 5))
    d.ligne((290, 50), (310, 50))
    r = d.ajuster(p, (299, 1))
    assert sorted(longueur(e) for e in r) == pytest.approx([50, 50])
    with pytest.raises(DonneesInvalides):
        d.ajuster(d.ligne((0, 500), (10, 500)), (5, 500))


def test_prolonger(d):
    mur = d.ligne((100, -50), (100, 50))
    e = d.prolonger(d.ligne((0, 0), (40, 10)), (39, 10))
    assert courbe(e).elements[0].b == pytest.approx((100, 25))
    a = d.arc((60, 0), (75, 15), (90, 0))  # demi-cercle de centre (75, 0)
    with pytest.raises(DonneesInvalides):
        d.prolonger(a, (90, 0), [mur])
    d.ligne((70, -40), (80, -40))
    d.ligne((60, -5), (90, -5))
    e = d.prolonger(a, (89, 1))
    assert courbe(e).elements[0].point(0)[1] == pytest.approx(-5) or courbe(e).elements[0].point(1)[1] == pytest.approx(-5)
    p = d.prolonger(d.polyligne([(0, 200), (50, 200), (50, 100)]), (50, 101))
    assert longueur(p) == pytest.approx(50 + 200 - 12.5)  # rencontre la première ligne prolongée, y = x / 4


def test_couper_joindre_exploser(d):
    e = d.ligne((0, 0), (100, 0))
    a, b = d.couper(e, (30, 0))
    j = d.joindre([a, b])
    assert longueur(j) == pytest.approx(100)
    r = d.rectangle((0, 0), (50, 20))
    o = d.couper(r, (25, 0), (50, 10))
    assert len(o) == 1 and longueur(o[0]) == pytest.approx(140 - 35)
    x = d.exploser([d.rectangle((0, 100), (50, 120))])
    assert len(x) == 4 and longueur(d.joindre(x)) == pytest.approx(140)
    assert courbe(d.entites()[-1]).fermee


def test_raccord_et_chanfrein(d):
    r = d.raccorder(d.ligne((0, 0), (100, 0)), d.ligne((0, 0), (0, 100)), 10, (90, 0), (0, 90))
    assert [e.dxftype() for e in r] == ["LINE", "LINE", "ARC"] and longueur(r[2]) == pytest.approx(5 * math.pi)
    p = d.rectangle((200, 0), (300, 50))
    (q,) = d.raccorder(p, p, 5, (250, 0), (300, 25))
    assert longueur(q) == pytest.approx(300 - 10 + 2.5 * math.pi) and courbe(q).fermee
    (q,) = d.raccorder(q, q, 5, (200, 25), (240, 0))
    assert longueur(q) == pytest.approx(300 - 20 + 5 * math.pi)
    c = d.chanfreiner(d.ligne((0, 200), (100, 200)), d.ligne((100, 200), (100, 300)), 3, 4, (10, 200), (100, 290))
    assert longueur(c[2]) == pytest.approx(5)


def test_transformations_et_cotes(d):
    c = d.cote("horizontale", (0, 0), (1234, 50), (0, 200))
    t = [e for e in c.virtual_entities() if e.dxftype() in ("TEXT", "MTEXT")]
    assert t[0].plain_text() == "1234"
    (c2,) = d.mettre_echelle([c], (0, 0), 0.5)
    assert next(e for e in c2.virtual_entities() if e.dxftype() == "MTEXT").plain_text() == "617"
    c3 = d.bouger_poignee(c2, 1, (700.5, 0))
    assert next(e for e in c3.virtual_entities() if e.dxftype() == "MTEXT").plain_text() == "700,5"
    al = d.cote("alignee", (0, 0), (300, 400), (0, 100))
    assert next(e for e in al.virtual_entities() if e.dxftype() == "MTEXT").plain_text() == "500"
    ray = d.cote("rayon", (0, 0), (30, 40))
    assert "50" in next(e for e in ray.virtual_entities() if e.dxftype() == "MTEXT").plain_text()
    ang = d.cote("angulaire", (0, 0), (100, 0), (0, 100), (50, 50))
    assert "90" in next(e for e in ang.virtual_entities() if e.dxftype() == "MTEXT").plain_text()
    e = d.ligne((10, 0), (20, 0))
    (r,) = d.tourner([e], (0, 0), 90)
    assert courbe(r).elements[0].b == pytest.approx((0, 20), abs=1e-9)
    (s,) = d.symetrie([r], (5, 0), (5, 1))
    assert courbe(s).elements[0].a == pytest.approx((10, 10), abs=1e-9) and r in d.entites()
    tx = d.texte((0, 0), "HEA 200")
    (ty,) = d.symetrie([tx], (100, 0), (100, 1))
    m = ty.ocs().to_wcs(ezdxf.math.Vec3(1, 0, 0))
    assert m.x > 0 and ty.dxf.rotation % 360 == pytest.approx(0, abs=1e-6)
    assert len(d.reseau([e for e in d.entites() if e.dxftype() == "LINE"][:1], 3, 2, 100, 50)) == 5
    q = d.reseau_polaire([d.cercle((50, 0), 5)], (0, 0), 4)
    assert sorted(tuple(round(v, 6) + 0.0 for v in (x.dxf.center.x, x.dxf.center.y)) for x in q) == [(-50, 0), (0, -50), (0, 50)]


def test_etirer(d):
    p = d.rectangle((0, 0), (100, 40))
    c = d.cote("horizontale", (0, 0), (100, 0), (0, -20))
    t = d.cercle((90, 20), 5)
    r = d.etirer([p, c, t], (80, -10, 120, 60), (0, 0), (50, 0))
    assert longueur(r[0]) == pytest.approx(2 * 150 + 80) and r[2].dxf.center.x == pytest.approx(140)
    assert next(e for e in r[1].virtual_entities() if e.dxftype() == "MTEXT").plain_text() == "150"


def test_hachures_et_blocs(d):
    r = d.rectangle((0, 0), (100, 50))
    t = d.cercle((50, 25), 10)
    h = d.hachure([r, t], "SOLID")
    assert len(h.paths) == 2
    x = [d.ligne((200, 0), (300, 0)), d.ligne((300, 100), (300, 0)), d.ligne((200, 0), (300, 100))]
    assert len(d.hachure(x).paths) == 1
    with pytest.raises(DonneesInvalides):
        d.hachure(x[:2])
    i = d.creer_bloc("PLATINE", [r, t], (0, 0))
    assert d.blocs() == ["PLATINE"] and r not in d.entites()
    d.inserer("PLATINE", (500, 0), 2, 90)
    q, n = d.accrocher((499, 201), 5)
    assert q == pytest.approx((500, 200)) and n == "extremite"
    assert len(d.exploser([i])) == 2


def test_calques(d):
    e = d.ligne((0, 0), (10, 0))
    d.ajouter_calque("Divers", 3)
    (e,) = d.proprietes([e], layer="Divers", color=1)
    d.modifier_calque("Divers", verrouille=True)
    with pytest.raises(DonneesInvalides, match="verrouillé"):
        d.supprimer([e])
    d.modifier_calque("Divers", visible=False)
    assert d.visibles() == []
    d.annuler()
    assert d.visibles() == [e]
    with pytest.raises(DonneesInvalides):
        d.supprimer_calque("Divers")
    d.annuler()  # déverrouillage
    d.supprimer([e])


def test_accrochages(d):
    d.ligne((0, 0), (100, 0))
    d.ligne((50, -50), (50, 50))
    d.cercle((200, 0), 20)
    s = lambda p, **k: d.accrocher(p, 5, **k)  # noqa: E731
    assert s((1, 1)) == (pytest.approx((0, 0)), "extremite")
    assert s((51, 1))[1] in ("intersection", "milieu") and s((51, 1))[0] == pytest.approx((50, 0))
    assert s((201, 1)) == (pytest.approx((200, 0)), "centre") and s((219, 1)) == (pytest.approx((220, 0)), "quadrant")
    assert s((71, 1), depuis=(70, 40)) == (pytest.approx((70, 0)), "perpendiculaire")
    q, n = s((195, 18), depuis=(100, 0), modes={"tangente"})
    assert n == "tangente" and (q[0] - 200) * (q[0] - 100) + q[1] ** 2 == pytest.approx(0, abs=1e-6)
    assert s((30, 2)) == (pytest.approx((30, 0)), "proche") and s((30, 20)) is None


def test_annulation_integrale(d):
    """Une suite d'opérations de toutes sortes, entièrement annulée puis rétablie : le dessin repasse exactement par les mêmes états."""
    etats = [empreinte(d)]

    def pas(f):
        f()
        etats.append(empreinte(d))

    u = lambda i=0: d.entites()[i]  # noqa: E731
    pas(lambda: d.rectangle((0, 0), (100, 50)))
    pas(lambda: d.cercle((50, 25), 10))
    pas(lambda: d.hachure(d.entites()))
    pas(lambda: d.cote("horizontale", (0, 0), (100, 0), (0, -20)))
    pas(lambda: d.decaler(u(), 5, (200, 25)))
    pas(lambda: d.exploser([u()]))
    pas(lambda: d.deplacer(d.entites(), (0, 0), (30, 40)))
    pas(lambda: d.regler_echelle(20))
    pas(lambda: d.symetrie(d.entites()[:3], (0, 0), (0, 10)))
    pas(lambda: d.creer_bloc("X", d.entites()[-3:], (0, 0)))
    pas(lambda: d.supprimer(d.entites()[:2]))
    assert len(d.avant) == len(etats) - 1
    for e in reversed(etats[:-1]):
        d.annuler()
        assert empreinte(d) == e
    assert d.annuler() is None
    for e in etats[1:]:
        d.retablir()
        assert empreinte(d) == e
    assert d.retablir() is None


def test_aller_retour_dxf(d, tmp_path):
    d.rectangle((0, 0), (100, 50))
    d.arc((0, 0), (5, 5), (10, 0))
    d.texte((0, 0), "Été : « HEA 200 »\n2 lignes")
    d.cote("verticale", (0, 0), (0, 50), (-20, 0))
    d.hachure([d.entites()[0]])
    d.annuler()
    d.retablir()
    d.enregistrer(tmp_path / "é.dxf")
    assert not d.modifie
    q = Dessin.ouvrir(tmp_path / "é.dxf")
    assert empreinte(q) == empreinte(d) and q.echelle == d.echelle
    a = ezdxf.readfile(tmp_path / "é.dxf").audit()
    assert not a.errors and not a.fixes
    (tmp_path / "x.dxf").write_text("rien")
    with pytest.raises(DonneesInvalides):
        Dessin.ouvrir(tmp_path / "x.dxf")


def test_trace_et_pdf(d, tmp_path):
    e = d.ligne((0, 0), (100, 0), layer="0")
    p = Traceur(d.doc).tracer([e])
    assert len(p) == 1 and p[0].genre == "trait" and p[0].chemins == [[("M", 0, 0), ("L", 100, 0)]] and p[0].couleur == "#000000"
    t = d.texte((0, 10), "Ø22")
    assert Traceur(d.doc).tracer([t])[0].genre == "plein"
    d.cote("horizontale", (0, 0), (100, 0), (0, -20))
    d.hachure([d.cercle((50, 50), 10)])
    en_pdf([(d.doc, 420, 297, 1, (-10, -100))], tmp_path / "a.pdf")
    import pypdfium2 as pdfium

    pg = pdfium.PdfDocument(tmp_path / "a.pdf")[0]
    assert pg.get_size() == pytest.approx((420 / 25.4 * 72, 297 / 25.4 * 72), abs=0.1)
    im = pg.render(scale=25.4 / 72 * 4).to_numpy()  # 4 pixels par mm
    # la ligne de (0,0) à (100,0) : à 10 mm du bord gauche et 100 mm du bas, à l'échelle 1
    y = int((297 - 100) * 4)
    noir = np.nonzero(im[y - 1:y + 2].min(axis=(0, 2)) < 120)[0]
    assert noir.min() == pytest.approx(40, abs=2) and noir.max() == pytest.approx(440, abs=2)
