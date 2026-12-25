"""Modèle de détail : solides exacts, STEP et IFC contrôlés par des outils indépendants (OpenCASCADE, IfcOpenShell)."""

import math

import numpy as np
import pytest

from charpente.detail import ifc
from charpente.detail import solides as so
from charpente.detail.maillage import maillage
from charpente.detail.pieces import modele_detail, polygone
from charpente.detail.step21 import Ecrivain, Enum
from charpente.sections import bibliotheque as bib
from charpente.structure import generateurs
from charpente.structure.assemblages import proposer
from charpente.structure.modele import Assemblage, Barre, ModeleStructure, Point
from charpente.structure.verification import section_du_catalogue


def catalogue(*noms):
    r = {}
    for x in bib.lignes():
        d = x["designation"]
        if d.replace(" ", "") in {n.replace(" ", "") for n in noms}:
            r[d] = x["caracteristiques"]
    return r


def section(nom, P):
    return section_du_catalogue(nom, P[nom])


def portique():
    """Portique à deux pentes avec un assemblage de chaque type, contreventements, pannes décalées et tubes."""
    noms = ("HEA 200", "IPE 300", "IPE 160", "L 70 x 70 x 7", "UPN 200", "CHS 114.3 x 5 H", "RHS 120 x 60 x 5 H", "IPN 200")
    P = catalogue(*noms)
    cle = {n.replace(" ", ""): n for n in P}
    g = lambda n: cle[n.replace(" ", "")]  # noqa: E731
    m = generateurs.portiques(ModeleStructure(), 12, 5, 6.2, g("HEA 200"), g("IPE 300"), "S235", "Articulation", 3, 5, g("IPE 160"), 3)
    arb = [b for b in m.barres if b.nature not in ("Poteau", "Panne")]
    pot = [b for b in m.barres if b.nature == "Poteau"]
    s = lambda b: section(b.profil, P)  # noqa: E731
    a = m.assemblages
    for k, b in enumerate(arb):
        p = next((p for p in pot if p.j in (b.i, b.j)), None)
        if p:
            a.append(Assemblage(id=f"E{k}", type="encastrement" if k % 3 else "platine_articulee", barre=b.id, bout="i" if b.i == p.j else "j", support=p.id,
                                cotes=proposer("encastrement" if k % 3 else "platine_articulee", s(b), s(p)) | ({"tr": 10} if k % 3 else {})))
        if m.point(b.j).x == 6 and m.point(b.i).x < 6:
            a.append(Assemblage(id=f"F{k}", type="continuite", barre=b.id, bout="j", cotes=proposer("continuite", s(b), None)))
    for k, p in enumerate(pot):
        a.append(Assemblage(id=f"P{k}", type="pied", barre=p.id, cotes=proposer("pied", s(p), None)))
    y = sorted({p.y for p in m.points})
    n = lambda x, yy, z: next(p.id for p in m.points if math.dist(p.xyz, (x, yy, z)) < 1e-6)  # noqa: E731
    m.points += [Point(id="LA", x=0, y=y[0], z=2.5), Point(id="LB", x=0, y=y[1], z=2.5)]
    m.barres.append(Barre(id="LI1", i="LA", j="LB", profil=g("IPE 160"), materiau="S235", nature="Lisse"))
    a.append(Assemblage(id="V1", type="plat_ame", barre="LI1", bout="i", support=n_pot(m, 0, y[0]), face="ame", cotes=proposer("plat_ame", section(g("IPE 160"), P), None, 12), diametre=12))
    m.barres.append(Barre(id="CV1", i=n(0, y[1], 0), j=n(0, y[2], 5), profil=g("L 70 x 70 x 7"), materiau="S235", nature="Contreventement", traction_seule=True))
    a.append(Assemblage(id="G1", type="gousset", barre="CV1", bout="j", support=n_pot(m, 0, y[2]), diametre=16, cotes=proposer("gousset", section(g("L 70 x 70 x 7"), P), None, 16)))
    for k, x in enumerate(("UPN 200", "CHS 114.3 x 5 H", "RHS 120 x 60 x 5 H", "IPN 200")):
        m.points += [Point(id=f"Q{k}", x=15 + k, y=0, z=0), Point(id=f"R{k}", x=16 + k, y=2, z=1.5)]
        m.barres.append(Barre(id=f"X{k}", i=f"Q{k}", j=f"R{k}", profil=g(x), materiau="S355", angle=25 * k, nature="Poutre", decalage_y=10, decalage_z=-20, groupe="Divers"))
    return m, P


def n_pot(m, x, y):
    return next(b.id for b in m.barres if b.nature == "Poteau" and m.point(b.i).x == x and m.point(b.i).y == y)


@pytest.fixture(scope="module")
def detail():
    m, P = portique()
    return m, modele_detail(m, P)


def test_pieces(detail):
    m, d = detail
    assert [a for a in d.anomalies if "grugeage" not in a] == []
    g = {k: sum(p.genre == k for p in d.pieces) for k in ("Profilé", "Platine", "Plat", "Gousset", "Raidisseur", "Boulon", "Tige", "Soudure")}
    assert g["Profilé"] == len(m.barres) and g["Plat"] == g["Gousset"] == 1 and all(v > 0 for v in g.values())
    assert g["Tige"] == 4 * sum(a.type == "pied" for a in m.assemblages)
    e = next(a for a in m.assemblages if a.type == "encastrement")
    b, pot = next(p for p in d.pieces if p.id == e.barre), next(p for p in d.pieces if p.id == e.support)
    # la poutre s'arrête à la semelle du poteau, plus la platine : 95 + tp, mesuré horizontalement à l'axe
    x = abs(b.monde((b.corps[0].debut[0] if e.bout == "i" else b.corps[0].fin[0], 0, 0))[0] - m.point(m.barre(e.support).i).x * 1000)
    assert x == pytest.approx(95 + e.cotes["tp"], abs=1e-6)
    assert len([h for h in pot.percages]) >= 2 * sum(1 for k, v in e.cotes.items() if k[0] == "r" and k[1:].isdigit() and v > 0)
    pl = next(p for p in d.pieces if p.id == f"{e.id}-P")
    assert pl.volume == pytest.approx(e.cotes["hp"] * e.cotes["bp"] * e.cotes["tp"] - len(pl.corps[0].boucles[1:]) * math.pi * 11**2 * e.cotes["tp"], rel=1e-9)


def test_reperes_identiques_pour_pieces_identiques(detail):
    m, d = detail
    pot = [p for p in d.pieces if p.nature == "Poteau"]
    assert 1 <= len({p.repere for p in pot}) < len(pot)
    pieds = {p.repere for p in d.pieces if p.genre == "Platine" and p.assemblage.startswith("P")}
    assert len(pieds) == 1


def test_solides_exacts(detail):
    so = pytest.importorskip("charpente.detail.solides")
    pytest.importorskip("OCP")
    _, d = detail
    for p in d.pieces:
        if p.genre == "Soudure":
            continue
        v = so.volume(so.solide(p, percer=False))
        assert v == pytest.approx(p.volume if len(p.corps) == 1 else v, rel=1e-3), p.id  # contours affichés en segments, solides en vrais arcs
        assert v > 0
        if p.percages:
            trous = sum(math.pi * h.d**2 / 4 * h.t for h in p.percages)
            assert v - so.volume(so.solide(p)) == pytest.approx(trous, rel=2e-3), p.id


def test_maillage_ferme(detail):
    """Le volume des triangles (théorème de la divergence) redonne celui de la pièce : surface fermée, normales vers l'extérieur."""
    _, d = detail
    for p in d.pieces:
        if len(p.corps) > 1:
            continue
        t, n, _ = maillage(p, 24)
        q = t - t.reshape(-1, 3).mean(0)
        v = np.einsum("ti,ti->t", q[:, 0], np.cross(q[:, 1], q[:, 2])).sum() / 6
        assert abs(v) == pytest.approx(p.volume, rel=4e-3), p.id  # arcs remplacés par quelques segments
        g = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
        s = np.sign((g * n).sum(1)[np.linalg.norm(g, axis=1) > 1e-3])
        assert (s > 0).all() or (s < 0).all(), p.id


def test_step(detail, tmp_path):
    pytest.importorskip("OCP")
    from OCP.STEPControl import STEPControl_Reader

    from charpente.detail import solides as so

    _, d = detail
    f = tmp_path / "été.step"
    n = so.exporter_step(d, f)
    (tmp_path / "a.step").write_bytes(f.read_bytes())
    r = STEPControl_Reader()
    r.ReadFile(str(tmp_path / "a.step"))
    r.TransferRoots()
    ps = [p for p in d.pieces if p.genre != "Soudure"]
    assert n == len(ps) and so.volume(r.OneShape()) == pytest.approx(sum(so.volume(so.solide(p)) for p in ps), rel=1e-6)


def test_interferences(detail):
    pytest.importorskip("OCP")
    from charpente.detail import solides as so
    from charpente.detail.pieces import ModeleDetail

    _, d = detail
    ps = [p for p in d.pieces if p.id in ("X0", "PO1")]
    assert so.interferences(ModeleDetail(ps, [])) == []
    import copy

    j = copy.deepcopy(ps[0])
    j.id, j.origine = "bis", ps[0].origine + ps[0].R[0] * 100
    r = so.interferences(ModeleDetail([ps[0], j], []))
    assert len(r) == 1 and r[0].volume == pytest.approx(so.volume(so.solide(ps[0], False)) * (1 - 100 / ps[0].longueur), rel=1e-3)


def test_ifc_valide_et_exact(detail, tmp_path):
    """Contrôle indépendant : schéma et règles EXPRESS, puis géométrie recalculée par IfcOpenShell."""
    ios = pytest.importorskip("ifcopenshell")
    from ifcopenshell import geom, validate
    import logging

    import ifcopenshell.util.shape as us

    m, d = detail
    ifc.exporter(d, m, tmp_path / "a.ifc", "ÉTÉ-01", "Hall d'essai", "Mokhtar", "cle")
    messages = []

    class Relais(logging.Handler):
        def emit(self, x):
            messages.append(x.getMessage())

    log = logging.getLogger("ifc")
    log.addHandler(Relais())
    f = ios.open(str(tmp_path / "a.ifc"))
    validate.validate(f, log, express_rules=True)
    assert messages == []
    assert f.by_type("IfcProject")[0].Name == "ÉTÉ-01"
    s = geom.settings()
    s.set("use-world-coords", True)
    ps, vus = {p.id: p for p in d.pieces}, 0
    for o in f.by_type("IfcBuildingElement"):
        if o.Representation is None:
            continue
        p, g = ps[o.Name], geom.create_shape(s, o).geometry
        trous = sum(math.pi * h.d**2 / 4 * h.t for h in p.percages)
        assert us.get_volume(g) * 1e9 == pytest.approx(p.volume - trous, rel=1.2e-2 if p.forme == "CHS" else 4e-3), o.Name  # facettes
        v, w = us.get_vertices(g), maillage(p)[0].reshape(-1, 3) / 1000
        assert np.abs(v.min(0) - w.min(0)).max() < 2e-3 and np.abs(v.max(0) - w.max(0)).max() < 2e-3, o.Name
        vus += 1
    assert vus == sum(p.genre not in ("Boulon", "Tige", "Soudure") for p in d.pieces)


def test_aller_retour_ifc(detail, tmp_path):
    m, d = detail
    ifc.exporter(d, m, tmp_path / "a.ifc", "R", "D", cle="cle")
    lues, anomalies = ifc.lire(tmp_path / "a.ifc")
    assert anomalies == [] and len(lues) == len(m.barres)
    r, notes = ifc.vers_modele(ModeleStructure(), lues, {x.profil: x.profil for x in lues}, {x.materiau: x.materiau for x in lues})
    assert notes == [] and r.type_analyse == "espace"
    for b in m.barres:
        c = r.barre(b.id)
        assert (c.profil, c.materiau, c.nature, c.groupe) == (b.profil, b.materiau, b.nature, b.groupe)
        assert c.angle % 360 == pytest.approx(b.angle, abs=1e-2)
        # la ligne des points est conservée, pas l'axe décalé
        for u, v in ((b.i, c.i), (b.j, c.j)):
            assert r.point(v).xyz == pytest.approx(m.point(u).xyz, abs=1e-6)
    # réexport : les identifiants d'origine sont conservés
    from test_detail import portique

    ifc.exporter(modele_detail(r, portique()[1]), r, tmp_path / "b.ifc", "Autre", "Autre", cle="autre")
    assert {x.nom: x.guid for x in ifc.lire(tmp_path / "b.ifc")[0]} == {x.nom: x.guid for x in lues}


def _etranger(chemin, schema):
    """Fichier comme en produisent d'autres logiciels : pouces, extrusions coupées, éléments répétés, facettes seules, axes qui ne se touchent pas."""
    e = Ecrivain()
    pt = lambda *v: e("IfcCartesianPoint", [float(x) for x in v])  # noqa: E731
    di = lambda *v: e("IfcDirection", [float(x) for x in v])  # noqa: E731
    base = e("IfcSIUnit", Enum("*"), Enum("LENGTHUNIT"), Enum("MILLI"), Enum("METRE"))
    pouce = e("IfcConversionBasedUnit", None, Enum("LENGTHUNIT"), "INCH", e("IfcMeasureWithUnit", 25.4, base))
    e("IfcUnitAssignment", [pouce])
    ax = lambda o, z=None, x=None: e("IfcAxis2Placement3D", pt(*o), di(*z) if z else None, di(*x) if x else None)  # noqa: E731
    prof = e("IfcIShapeProfileDef", Enum("AREA"), "W12x26", e("IfcAxis2Placement2D", pt(0, 0), None), 6.49, 12.22, 0.23, 0.38, 0.4, *([None, None] if schema == "IFC4" else []))
    ext = e("IfcExtrudedAreaSolid", prof, ax((0, 0, 0)), di(0, 0, 1), 100.0)
    coupe = e("IfcBooleanClippingResult", Enum("DIFFERENCE"), ext, e("IfcHalfSpaceSolid", e("IfcPlane", ax((0, 0, 99))), False))
    rep = lambda t, *i: e("IfcProductDefinitionShape", None, None, [e("IfcShapeRepresentation", None, "Body", t, list(i))])  # noqa: E731
    fin = [Enum("COLUMN")] if schema == "IFC4" else []
    base_pl = e("IfcLocalPlacement", None, ax((10, 20, 0)))
    e("IfcColumn", "0" * 22, None, "C'1 é", None, None, e("IfcLocalPlacement", base_pl, ax((0, 0, 0))), rep("Clipping", coupe), None, *fin)
    carte = e("IfcRepresentationMap", ax((0, 0, 0)), e("IfcShapeRepresentation", None, "Body", "SweptSolid", [ext]))
    mi = e("IfcMappedItem", carte, e("IfcCartesianTransformationOperator3D", None, None, pt(0, 0, 0), 1.0, None))
    fin = [Enum("BEAM")] if schema == "IFC4" else []
    # poutre horizontale selon X, qui s'arrête à 7 pouces de l'axe du poteau
    p = e("IfcBeam", "1" * 22, None, "B1", None, None, e("IfcLocalPlacement", base_pl, ax((7, 0, 90), (1, 0, 0), (0, 1, 0))), rep("MappedRepresentation", mi), None, *fin)
    e("IfcRelAssociatesMaterial", "2" * 22, None, None, None, [p], e("IfcMaterial", "A992", *([None, None] if schema == "IFC4" else [])))
    s = [pt(x, y, z) for x in (0, 50) for y in (0, 2) for z in (0, 3)]
    faces = [e("IfcFace", [e("IfcFaceOuterBound", e("IfcPolyLoop", [s[i] for i in f]), True)]) for f in ((0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3))]
    e("IfcMember", "3" * 22, None, "D1", None, "RHS 3x2", e("IfcLocalPlacement", None, ax((200, 0, 0))), rep("Brep", e("IfcFacetedBrep", e("IfcClosedShell", faces))), None, *([Enum("BRACE")] if schema == "IFC4" else []))
    e("IfcMember", "4" * 22, None, "Vide", None, None, None, None, None, *([None] if schema == "IFC4" else []))
    e.enregistrer(chemin, schema, "x", "2026-01-01T00:00:00", "", "Autre", "")


@pytest.mark.parametrize("schema", ["IFC2X3", "IFC4"])
def test_ifc_d_un_autre_logiciel(tmp_path, schema):
    _etranger(tmp_path / "x.ifc", schema)
    lues, anomalies = ifc.lire(tmp_path / "x.ifc")
    b = {x.nom: x for x in lues}
    k = 0.0254
    c = b["C'1 é"]
    assert c.nature == "Poteau" and c.profil == "W12x26" and c.longueur == pytest.approx(100 * k) and c.a == pytest.approx([10 * k, 20 * k, 0])
    assert c.dimensions["h"] == pytest.approx(12.22 * 25.4, abs=1e-3)
    p = b["B1"]
    assert p.materiau == "A992" and p.a == pytest.approx([17 * k, 20 * k, 90 * k]) and p.b == pytest.approx([117 * k, 20 * k, 90 * k])
    q = b["D1"]
    assert q.methode == "déduit des facettes" and sorted(map(tuple, (q.a.round(6), q.b.round(6)))) == [pytest.approx((200 * k, k, 1.5 * k)), pytest.approx((250 * k, k, 1.5 * k))]
    assert any("sans géométrie" in a for a in anomalies) and any("facettes" in a for a in anomalies)
    # sans tolérance : deux barres séparées. Avec 300 mm : la poutre rejoint l'axe du poteau
    m0, _ = ifc.vers_modele(ModeleStructure(), lues, {}, {})
    m1, notes = ifc.vers_modele(ModeleStructure(), lues, {}, {}, 0.3)
    assert len(m0.points) == 6 and m1.point(m1.barre("B1").i).xyz == pytest.approx((10 * k, 20 * k, 90 * k), abs=1e-6) and "1 bout" in notes[0]
    assert m1.barre("B1").profil == "" and not m1.appuis  # rien d'inventé


def test_ecran_maquette(tmp_path):
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    from charpente.interface.rendu_gl import RenduIndisponible
    from charpente.interface.vue_solide import VueSolide

    _ = QApplication.instance() or QApplication([])
    m, P = portique()
    v = VueSolide()
    v.resize(500, 350)
    v.definir(modele_detail(m, P))
    v.grab()
    # le clic retrouve la pièce visible au premier plan, calcul indépendant du pilote graphique
    p = next(p for p in v.d.pieces if p.id == "X1")
    v.ajuster({"X1"})
    from PySide6.QtCore import QPointF

    assert v.sous(QPointF(*v.ecran(p.monde((p.longueur / 2, 0, 0)))[0])) == "X1"
    v.masques = {"Profilés"}
    v._construire()
    assert all(q.genre != "Profilé" for q in v._vues)
    v.masques = set()
    v._construire()
    v.ajuster()
    try:
        im = v.image(300, 200)
        assert len({im.pixel(x, y) for x in range(0, 300, 7) for y in range(0, 200, 7)}) > 1
    except RenduIndisponible as e:
        assert "vue solide" in str(e)


def test_soude_et_eclisse(tmp_path):
    from charpente.detail.nomenclature import tableaux
    from charpente.detail.plans import Options, plan_assemblage

    P = catalogue("HEB 200", "IPE 300")
    cle = {n.replace(" ", ""): n for n in P}
    ipe, heb = cle["IPE300"], cle["HEB200"]
    m = ModeleStructure(points=[Point(id="A", x=0, y=0, z=0), Point(id="B", x=0, y=0, z=4), Point(id="C", x=2, y=0, z=4.2), Point(id="D", x=5, y=0, z=4.5)])
    m.barres = [Barre(id="P", i="A", j="B", profil=heb, materiau="S235", nature="Poteau"), Barre(id="T1", i="B", j="C", profil=ipe, materiau="S235", nature="Poutre"), Barre(id="T2", i="D", j="C", profil=ipe, materiau="S235", nature="Poutre")]
    s = section(ipe, P)
    m.assemblages = [Assemblage(id="S", type="soude", barre="T1", bout="i", support="P", cotes=proposer("soude", s, None)),
                     Assemblage(id="E", type="eclisse", barre="T1", bout="j", support="T2", diametre=16, cotes=proposer("eclisse", s, None, 16))]
    d = modele_detail(m, P)
    assert not d.anomalies
    na = int(m.assemblages[1].cotes["na"])
    assert sum(p.genre == "Couvre-joint" for p in d.pieces) == 4 and sum(p.genre == "Boulon" for p in d.pieces) == 2 * (2 * 4 + na)
    pieces = {p.id: p for p in d.pieces}
    assert len(pieces["T1"].percages) == len(pieces["T2"].percages) == 8 + na
    assert not so.interferences(d)
    # les trous des couvre-joints et ceux des barres sont en face
    for p in d.pieces:
        if p.genre == "Couvre-joint" and p.id.startswith("E-S"):
            c = [p.monde((0, *polygone(b).mean(0))) for b in p.corps[0].boucles[1:]]
            t = [q.monde(h.centre) for q in (pieces["T1"], pieces["T2"]) for h in q.percages]
            assert all(min(np.linalg.norm(x - y) for y in t) < 0.6 for x in c)
    assert sum(x[1] for x in tableaux(d)["Plats"][1]) == 4
    for a in ("S", "E"):
        assert plan_assemblage([a], d, m, Options(), "01").doc is not None
