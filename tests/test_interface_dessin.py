"""Dessin 2D, maquette et plans d'exécution, pilotés à la souris et au clavier."""

import math

import pytest

pytestmark = pytest.mark.interface
QtWidgets = pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from test_interface import app, attendre, fenetre, messages  # noqa: E402, F401

from charpente.cao.document import courbe  # noqa: E402

G, D = Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton


@pytest.fixture
def cao(app, fenetre, noyau):  # noqa: F811
    p = noyau.projets.creer(reference="C1", designation="Dessin")
    fenetre.ouvrir_projet(p.id)
    fenetre.aller("Dessin 2D")
    pg = fenetre.page("Dessin 2D")
    pg.vue.ajuster((0, 0, 1000, 700))
    app.processEvents()
    return pg


def clic(pg, p, b=G, m=Qt.KeyboardModifier.NoModifier):
    q = pg.vue.ecran(p).toPoint()
    QTest.mouseMove(pg.vue, q)
    QTest.mouseClick(pg.vue, b, m, q)


def taper(pg, t):
    pg.saisie.setFocus()
    QTest.keyClicks(pg.saisie, t)
    QTest.keyClick(pg.saisie, Qt.Key.Key_Return)


def test_dessiner_a_la_souris(app, cao, messages):  # noqa: F811
    pg = cao
    pg.outils["Ligne"].click()
    assert "Premier point" in pg.l_invite.text()
    clic(pg, (100, 100))
    clic(pg, (500, 100))
    clic(pg, (500, 400), D)  # clic droit : fin
    assert pg.s.demande is None
    (e,) = pg.s.d.entites()
    assert courbe(e).elements[0].longueur == pytest.approx(400, abs=3)
    a = courbe(e).elements[0].b
    # l'accrochage donne exactement le bout de la ligne précédente
    taper(pg, "L")
    clic(pg, (a[0] + 2, a[1] + 2))
    taper(pg, "@0;200")
    taper(pg, "")
    f = pg.s.d.entites()[1]
    assert courbe(f).elements[0].a == a and courbe(f).elements[0].b == pytest.approx((a[0], a[1] + 200))
    # orthogonal
    pg.k_ortho.setChecked(True)
    pg.k_acc.setChecked(False)
    taper(pg, "L")
    clic(pg, (100, 300))
    clic(pg, (300, 320))
    pg._echap()
    x = courbe(pg.s.d.entites()[2]).elements[0]
    assert x.a[1] == x.b[1]
    assert messages == []


def test_selection_et_poignees(app, cao):  # noqa: F811
    pg = cao
    d = pg.s.d
    a, b = d.ligne((100, 100), (400, 100)), d.cercle((600, 300), 80)
    clic(pg, (200, 100))
    assert pg.s.sel == [a] and pg.l_sel.text() == "Ligne" and "300 mm" in pg.l_geo.text()
    # poignée du bout : clic, puis destination
    pg.k_acc.setChecked(False)
    clic(pg, (400, 100))
    assert pg.vue._poignee
    clic(pg, (400, 300))
    n = pg.s.sel[0]
    assert courbe(n).elements[0].b == pytest.approx((400, 300), abs=3) and courbe(n).elements[0].a == (100, 100)
    # fenêtre de droite à gauche : prend ce qu'elle touche ; de gauche à droite : seulement ce qu'elle contient
    v = pg.vue

    def fenetre_(p, q):
        i, j = v.ecran(p).toPoint(), v.ecran(q).toPoint()
        QTest.mousePress(v, G, pos=i)
        QTest.mouseMove(v, QPoint((i.x() + j.x()) // 2, (i.y() + j.y()) // 2))
        QTest.mouseMove(v, j)
        QTest.mouseRelease(v, G, pos=j)

    fenetre_((560, 200), (720, 420))
    assert pg.s.sel == []
    fenetre_((720, 420), (560, 200))
    assert pg.s.sel == [b]
    # une propriété changée s'applique à la sélection, puis s'annule
    pg.p_coul.setCurrentIndex(pg.p_coul.findData(14))
    pg.p_coul.activated.emit(pg.p_coul.currentIndex())
    assert pg.s.sel[0].dxf.color == 14
    pg.annuler()
    assert b in d.entites()
    pg.vue.setFocus()
    pg.s.sel = [b]
    QTest.keyClick(pg.vue, Qt.Key.Key_Delete)
    assert b not in d.entites()


def test_calques_dans_l_ecran(app, cao):  # noqa: F811
    pg = cao
    pg.s.d.ligne((0, 0), (100, 0), layer="0")
    assert pg.s.d.calque == "PROFILES"
    pg._calques()
    r = next(i for i in range(pg.tc.rowCount()) if pg.tc.item(i, 0).text() == "0")
    pg._clic_calque(r, 1)
    assert pg.s.d.visibles() == [] and pg.vue.traces == {}
    pg._clic_calque(r, 1)
    pg._clic_calque(r, 2)
    pg.s.sel = pg.s.d.entites()
    pg._lancer("Effacer")
    assert "verrouillé" in pg.l_invite.text() and len(pg.s.d.entites()) == 1


def test_enregistrement_automatique(app, cao, fenetre, noyau):  # noqa: F811
    pg = cao
    pg.s.d.cercle((0, 0), 50)
    i = pg.plan_id
    fenetre.aller("Projets")
    from charpente.cao.document import Dessin

    d = Dessin.ouvrir(noyau.plans.chemin(noyau.plans.obtenir(i)))
    assert [e.dxftype() for e in d.entites()] == ["CIRCLE"] and noyau.plans.obtenir(i).statut == "À valider"
    # le plan validé puis modifié n'est plus validé
    noyau.plans.valider(i, "Moi")
    fenetre.aller("Dessin 2D")
    fenetre.page("Dessin 2D").s.d.ligne((0, 0), (1, 1))
    fenetre.aller("Projets")
    assert noyau.plans.obtenir(i).statut == "À valider"


def test_pdf_depuis_le_dessin(app, cao, monkeypatch, tmp_path):  # noqa: F811
    pg = cao
    pg.s.d.rectangle((0, 0), (4000, 2500))
    from charpente.interface.pages import cao as m

    monkeypatch.setattr(m.QFileDialog, "getSaveFileName", lambda *a: (str(tmp_path / "x.pdf"), ""))
    monkeypatch.setattr(m.Formulaire, "exec", lambda f: f._valider())
    pg.exporter_pdf()
    assert (tmp_path / "x.pdf").stat().st_size > 500, pg.l_invite.text()


def test_maquette_et_plans(app, fenetre, noyau, messages, monkeypatch, tmp_path):  # noqa: F811
    pytest.importorskip("OCP")
    from test_detail import portique

    from charpente.donnees.catalogues import ApercuImport
    from charpente.sections import bibliotheque as bib

    m, P = portique()
    noyau.catalogues.importer("profil", ApercuImport([x for x in bib.lignes() if x["designation"] in P]), bib.SOURCE)
    noyau.catalogues.importer("materiau", ApercuImport(bib.lignes_aciers()), bib.SOURCE_ACIERS)
    for b in m.barres:
        b.profil = noyau.catalogues.trouver("profil", b.profil).cle
    p = noyau.projets.creer(reference="H1", designation="Portique")
    noyau.structure.enregistrer(p.id, m)
    fenetre.ouvrir_projet(p.id)
    fenetre.aller("Maquette 3D")
    pg = fenetre.page("Maquette 3D")
    assert messages == [] and len(pg.d.pieces) > 100
    pg.vue.choisir({"PO1"})
    pg._depuis_vue(["PO1"])
    assert "HEA" in pg.fiche.toPlainText() and pg.arbre.selectedItems()
    pg.coupe.setCurrentIndex(1)
    assert pg.vue.coupe
    from charpente.interface.pages import maquette as mq

    monkeypatch.setattr(mq.QFileDialog, "getSaveFileName", lambda *a: (str(tmp_path / a[2].replace("H1", "H1 é")), ""))
    pg.ifc()
    pg.step()
    attendre(app)
    assert (tmp_path / "H1 é.ifc").exists() and (tmp_path / "H1 é.step").exists()
    messages.clear()
    fenetre.aller("Plans d'exécution")
    pg = fenetre.page("Plans d'exécution")
    pg.k["fabrication"].setChecked(False)
    pg.produire()
    attendre(app)
    assert messages == [] and pg.t.modele.rowCount() == len(pg.plans) > 5 and pg.vue.traces
    from charpente.interface.pages import execution as ex

    monkeypatch.setattr(ex.QFileDialog, "getExistingDirectory", lambda *a: str(tmp_path))
    pg.enregistrer()
    attendre(app)
    (d,) = tmp_path.glob("H1_plans_*")
    assert len(list(d.glob("*.dxf"))) == len(pg.plans) and list(d.glob("*.pdf")) and (d / "nomenclatures.xlsx").exists()
    import openpyxl

    wb = openpyxl.load_workbook(d / "nomenclatures.xlsx")
    assert {"Ensembles", "Débit", "Métré"} <= set(wb.sheetnames)
    pg.modifier()
    assert fenetre.pages.currentWidget() is fenetre.page("Dessin 2D") and len(fenetre.page("Dessin 2D").s.d.entites()) > 20
    # la structure change : les plans produits ne sont plus proposés
    m2 = noyau.structure.charger(p.id)
    m2.barres[0].decalage_z = 5
    noyau.structure.enregistrer(p.id, m2)
    fenetre.aller("Plans d'exécution")
    assert pg.plans == [] and "a changé" in pg.notes.text()


def test_import_ifc_dans_l_ecran(app, fenetre, noyau, messages, tmp_path):  # noqa: F811
    from test_detail import _etranger

    from charpente.interface.pages.import_ifc import DialogueIfc

    _etranger(tmp_path / "x.ifc", "IFC4")
    p = noyau.projets.creer(reference="I1", designation="IFC")
    fenetre.ouvrir_projet(p.id)
    fenetre.aller("Maquette 3D")
    d = DialogueIfc(fenetre.page("Maquette 3D"), tmp_path / "x.ifc")
    assert d.tol.text() == "300"
    d.accepter()
    m = noyau.structure.charger(p.id)
    assert len(m.barres) == 3 and all(b.profil == "" for b in m.barres) and "sans appui" in messages[-1]
    assert math.isfinite(m.longueur(m.barres[0]))


def test_optimisation_de_la_structure(app, fenetre, noyau, messages, monkeypatch):  # noqa: F811
    from test_optimisation_structure import portique as cas

    from charpente.donnees.catalogues import ApercuImport
    from charpente.interface.pages import optimisation as op
    from charpente.sections import bibliotheque as bib

    noyau.catalogues.importer("profil", ApercuImport(bib.lignes(["IPE", "HEA"])), bib.SOURCE)
    noyau.catalogues.importer("materiau", ApercuImport(bib.lignes_aciers()), bib.SOURCE_ACIERS)
    m, _ = cas(-4.0, 1.0)
    for b in m.barres:
        b.profil, b.materiau = noyau.catalogues.trouver("profil", b.profil).cle, "S235"
    p = noyau.projets.creer(reference="O1", designation="Opti")
    noyau.structure.enregistrer(p.id, m)
    fenetre.ouvrir_projet(p.id)
    fenetre.aller("Optimisation")
    pg = fenetre.page("Optimisation")
    assert pg.tg.rowCount() == 2
    pg.chercher()
    attendre(app)
    assert messages == [] and pg.r.abouti and pg.r.gain > 0 and "de moins" in pg.lr.text()
    monkeypatch.setattr(op, "confirmer", lambda *a, **k: True)
    pg.appliquer()
    n = noyau.structure.charger(p.id)
    assert n.barres[0].profil != m.barres[0].profil or n.barres[-1].profil != m.barres[-1].profil
    assert noyau.structure.etat(p.id) != "à jour"


def test_ecran_plaques(app, fenetre, messages):  # noqa: F811
    fenetre.aller("Plaques")
    pg = fenetre.page("Plaques")
    pg.trous.setPlainText("400 ; 400 ; 600 ; 600")
    pg.eff["gauche"][0].setText("-50")
    pg.eff["droite"][0].setText("-50")
    pg.calculer()
    attendre(app)
    assert messages == [] and "Voilement élastique" in pg.res.text() and "Flèche maximale" in pg.res.text()
    for i in range(pg.champ.count()):
        pg.champ.setCurrentIndex(i)
        assert not pg.carte.grab().isNull()
    pg.pts.setPlainText("10 ; 20")
    pg.calculer()
    assert "incomplète" in messages[-1]
