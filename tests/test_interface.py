"""L'interface est pilotée comme le ferait un utilisateur, sans écran."""

import pytest
from conftest import SOURCES, integrer

pytestmark = pytest.mark.interface
QtWidgets = pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtCore import Qt, QThreadPool  # noqa: E402

from charpente.domaine.erreurs import DonneesInvalides  # noqa: E402
from charpente.interface import composants  # noqa: E402
from charpente.interface.fenetre import Fenetre  # noqa: E402
from charpente.interface.integration import Assistant  # noqa: E402
from charpente.interface.style import feuille  # noqa: E402
from charpente.paths import ressource  # noqa: E402
from charpente.repartition.dispatcher import Regle  # noqa: E402


@pytest.fixture(scope="session")
def app():
    a = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    a.setStyleSheet(feuille(ressource("")))
    return a


@pytest.fixture
def messages(monkeypatch):
    m = []
    monkeypatch.setattr(composants, "boite", lambda parent, icone, titre, texte: m.append(texte))
    return m


def attendre(app):
    for _ in range(5):
        QThreadPool.globalInstance().waitForDone(20000)
        app.processEvents()


@pytest.fixture
def fenetre(app, noyau, messages):
    f = Fenetre(noyau)
    f.show()
    yield f
    f.close()


def test_tous_les_ecrans_sans_projet(app, fenetre, messages):
    assert len(fenetre.boutons) == 12
    for nom in fenetre.boutons:
        fenetre.aller(nom)
        app.processEvents()
    assert messages == []


def test_statut_en_attente_affiche(app, fenetre):
    fenetre.aller("Moteurs de calcul")
    p = fenetre.page("Moteurs de calcul")
    statuts = [p.t.modele.item(r, 2).text() for r in range(p.t.modele.rowCount())]
    assert statuts == ["En attente d'intégration"] * 17
    assert "Aucune formule n'est présente" in p.detail.toPlainText()
    assert not p.b["valider"].isEnabled() and not p.b["controler"].isEnabled()


def test_ecrans_avec_donnees_et_calcul(app, fenetre, projet, classeurs, messages, monkeypatch):
    n, (p, eid) = fenetre.noyau, projet
    integrer(n, classeurs, sources=SOURCES)
    n.calculs.enregistrer_regle(Regle("M05"))
    fenetre.ouvrir_projet(p.id)
    e = fenetre.page("Éléments structurels")
    e.t.selectionner(eid)
    assert "M05" in e.detail.text()
    e.calculer()
    attendre(app)
    r = fenetre.page("Résultats")
    assert r.t.modele.rowCount() == 1
    r.t.selectionner(next(iter(r.r)))
    t = r.detail.toPlainText()
    assert "22 mm" in t and "Flambement (fictif)" in t and "Testeur" in t
    for nom in fenetre.boutons:
        fenetre.aller(nom)
        app.processEvents()
    o = fenetre.page("Optimisation")
    fenetre.aller("Optimisation")
    o.cat.selectAll()
    o.comparer()
    attendre(app)
    assert o.t.modele.rowCount() == 3
    fenetre.aller("Rapports")
    fenetre.page("Rapports").generer("pdf")
    attendre(app)
    assert fenetre.page("Rapports").t.modele.rowCount() == 1
    assert messages == []


def test_assistant_complet(app, fenetre, classeurs, messages, tmp_path):
    n = fenetre.noyau
    a = Assistant(fenetre, n, "M04")
    a.lire(classeurs[0])
    attendre(app)
    assert "Toutes les formules sont prises en charge" in a.resume.text()
    a.aller(1)

    def regler(ed, adresse, **v):
        r = next(i for i, (p, _) in enumerate(ed.fiches) if p.adresse == adresse)
        ed.t.setCurrentCell(r, 1)
        for k, x in v.items():
            w = ed.w[k]
            if isinstance(w, QtWidgets.QLineEdit):
                w.setText(x)
            elif w.isEditable():
                w.setCurrentText(x)
            else:
                w.setCurrentIndex(w.findData(x))
        ed.t.item(r, 0).setCheckState(Qt.CheckState.Checked)

    regler(a.e, "Calcul!B3", source="profil.h", minimum="0")
    regler(a.e, "Calcul!B4", source="hypothese.")
    a.suivant()
    assert a.pile.currentIndex() == 1 and "liaison incomplète" in a.alerte.text()
    regler(a.e, "Calcul!B4", source="hypothese.Y0")
    a.suivant()
    assert a.pile.currentIndex() == 2
    regler(a.s, "Calcul!B9")
    regler(a.s, "Calcul!B10", nature="taux_travail")
    a.suivant()
    assert "seuil explicite" in a.alerte.text()
    regler(a.s, "Calcul!B10", seuil="1,0")
    regler(a.s, "Calcul!B11", ok="OK", nok="KO")
    a.suivant()
    assert a.pile.currentIndex() == 3
    a.suivant()
    assert "domaine de validité" in a.alerte.text()
    a.garder()
    assert n.registre.etat("M04").statut == "En préparation"

    b = Assistant(fenetre, n, "M04")  # reprise du brouillon
    b.lire(classeurs[0])
    attendre(app)
    assert len(b.e.cochees()) == 3 and len(b.s.cochees()) == 3
    b.i["nom"].setText("Fictif")
    b.i["domaine_validite"].setPlainText("Test")
    b.i["non_couvert"].setPlainText("Flambement\nDéversement")
    b.integrer()
    m = n.registre.moteur("M04")
    assert m.statut.value == "Intégré" and m.metadonnees.non_couvert == ["Flambement", "Déversement"]
    assert {x.nature: x.seuil for x in m.sorties}["taux_travail"] == 1.0 and m.entrees[0].source == "profil.h"
    assert len(n.registre.cas("M04")) == 1 and n.registre.brouillon("M04") is None
    fenetre.aller("Moteurs de calcul")
    p = fenetre.page("Moteurs de calcul")
    p.t.selectionner("M04")
    assert "Mettre à jour" in p.b["integrer"].text()
    c = Assistant(fenetre, n, "M04")  # mise à jour : réglages repris de la version active
    c.lire(classeurs[1])
    attendre(app)
    assert len(c.e.cochees()) == 3 and "contrôlez chaque cellule" in c.resume.text()
    assert messages == []


def test_plan_dxf_a_l_ecran(app, fenetre, projet, tmp_path, messages):
    from test_plans_rapports import _dxf

    n, (p, _) = fenetre.noyau, projet
    n.plans.importer(p.id, _dxf(tmp_path / "a.dxf"))
    fenetre.ouvrir_projet(p.id)
    fenetre.aller("Plans")
    pg = fenetre.page("Plans")
    assert pg.tb.modele.rowCount() == 4 and len(pg.vue.barres) == 4
    pg.tb.selectionner(0)
    assert pg.vue.barres[0].pen().widthF() == 4
    assert messages == []


def test_erreurs_affichees_sans_detail_technique(app, fenetre, messages):
    composants.erreur(fenetre, DonneesInvalides("Message clair"))
    composants.erreur(fenetre, ValueError("contenu confidentiel"))
    assert messages[0] == "Message clair" and "confidentiel" not in messages[1]


def test_saisie_des_nombres():
    assert composants.lire_nombre("1 234,5") == 1234.5 and composants.lire_nombre("") is None
    with pytest.raises(Exception, match="n'est pas un nombre"):
        composants.lire_nombre("abc")
    assert composants.ecrire_nombre(0.4) == "0,4" and composants.ecrire_nombre(6.0) == "6"


def test_tri_et_filtre(app):
    t = composants.Tableau(["A", "B"])
    t.remplir([(1, ["x", 10.0]), (2, ["y", 9.0]), (3, ["z", 100.0])])
    t.sortByColumn(1, Qt.SortOrder.AscendingOrder)
    assert [t.filtre.index(r, 0).data() for r in range(3)] == ["y", "x", "z"]
    t.filtre.definir("Z")
    assert t.filtre.rowCount() == 1
