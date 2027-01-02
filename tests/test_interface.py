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
    assert len(fenetre.boutons) == 25
    for nom in fenetre.boutons:
        fenetre.aller(nom)
        app.processEvents()
    assert messages == []


def test_bibliotheque_vide_puis_en_attente(app, fenetre):
    fenetre.aller("Moteurs de calcul")
    p = fenetre.page("Moteurs de calcul")
    assert p.t.modele.rowCount() == 0 and "Aucun moteur" in p.detail.toPlainText()
    for k in range(25):
        fenetre.noyau.registre.creer(f"Calcul {k}", "Fictif")
    p.charger()
    assert [p.t.modele.item(r, 3).text() for r in range(p.t.modele.rowCount())] == ["En attente d'intégration"] * 25
    assert "Aucune formule n'est présente" in p.detail.toPlainText()
    assert not p.b["valider"].isEnabled() and not p.b["controler"].isEnabled() and p.b["supprimer"].isEnabled()


def test_ecrans_avec_donnees_et_calcul(app, fenetre, projet, classeurs, messages, monkeypatch):
    n, (p, eid) = fenetre.noyau, projet
    integrer(n, classeurs, sources=SOURCES)
    n.calculs.enregistrer_regle(Regle("M05"))
    fenetre.ouvrir_projet(p.id)
    fenetre.aller("Éléments structurels")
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
    n.registre.creer("Moteur M04", identifiant="M04")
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
    assert n.registre.etat("M04").statut == "Préparé"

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


def test_ecran_structure(app, fenetre, projet, messages):
    from charpente.structure import generateurs
    from charpente.structure.modele import CasCharge, ChargeBarre, Combinaison

    n, (p, _) = fenetre.noyau, projet
    v = lambda a, u: {"valeur": a, "unite": u}  # noqa: E731
    prof = n.catalogues.trouver("profil", "TEST 100")
    n.catalogues.enregistrer("profil", "TEST 100", {**prof.caracteristiques, "A": v(50, "cm²"), "Iy": v(4000, "cm⁴")}, "Fictif", "TEST")
    n.catalogues.enregistrer("materiau", "ACIER-TEST", {"E": v(210000, "MPa")}, "Fictif")
    fenetre.ouvrir_projet(p.id)
    s = fenetre.page("Structure")
    assert fenetre.pages.currentWidget() is s
    s.changer(generateurs.portiques(s.m, 12, 5, 6, "TEST100", "TEST100", "ACIERTEST"))
    assert s.t["barres"].modele.rowCount() == 4 and len(s.m.appuis) == 2
    s.annuler()
    assert s.m.barres == [] and s.b_refaire.isEnabled()
    s.refaire()
    m = s.copie()
    m.cas = [CasCharge(id="G", poids_propre=True)]
    m.charges_barres = [ChargeBarre(cas="G", barre=b.id, q1=-5) for b in m.barres if b.nature == "Arbalétrier"]
    m.combinaisons = [Combinaison(id="ELU1", facteurs={"G": 1.2}, origine="Fictif"), Combinaison(id="ELS1", type="ELS", facteurs={"G": 1}, origine="Fictif")]
    s.changer(m)
    s.analyser()
    attendre(app)
    assert messages == [] and s.resultat is not None and s.t["resultats"].modele.rowCount() == 4
    for k in range(s.c_diag.count()):
        s.c_diag.setCurrentIndex(k)
        s.vue.grab()
    for vue in ("3D", "Dessus XY", "Côté YZ", "Face XZ"):
        s.vue.definir_vue(vue)
        s.vue.grab()
    s.vue.choisir([m.barres[0].id])
    assert "ELU1" in s.info.text()
    s.elements()
    assert {e.repere for e in n.projets.obtenir(p.id).elements} == {"P1", *(b.id for b in m.barres)} and "créé" in messages.pop()
    # dessin : du haut d'un poteau à un point nouveau sur la grille
    s.k_dessin.setChecked(True)
    s._dessiner(m.barres[0].j)
    s._dessiner((-2.0, 0.0, 5.0))
    assert len(s.m.barres) == 5 and s.resultat is None and "relancez" in s.etat_texte
    fenetre.aller("Projets")  # quitter l'écran enregistre
    assert len(n.structure.charger(p.id).barres) == 5 and n.structure.etat(p.id) == "périmée"
    fenetre.aller("Structure")
    s.vue.choisir()
    s.supprimer_selection()  # rien de choisi : rien n'est supprimé
    s.t["barres"].selectionner(s.m.barres[-1].id)
    s.supprimer("barres")
    s.analyser()
    attendre(app)
    assert "point" in s.etat_texte and messages == []
    m = s.copie()
    m.appuis = m.appuis[:1]
    m.appuis[0].bloques = ["dz"]
    s.changer(m)
    s.analyser()
    attendre(app)
    assert "instable" in messages.pop() and s.resultat is None


def test_espace_de_travail_memorise(app, noyau, messages):
    from PySide6.QtWidgets import QSplitter

    f = Fenetre(noyau)
    f.show()
    f.aller("Plaques")
    app.processEvents()
    s = f.page("Plaques").findChildren(QSplitter)[0]
    s.setSizes([600, 400])
    app.processEvents()
    attendu = s.sizes()
    f.basculer_menu()
    fermer = noyau.fermer
    noyau.fermer = lambda: None
    f.close()
    noyau.fermer = fermer
    g = Fenetre(noyau)
    g.show()
    assert g.nav.isHidden()
    g.aller("Plaques")
    app.processEvents()
    a, b = g.page("Plaques").findChildren(QSplitter)[0].sizes(), attendu
    assert a[0] / sum(a) == pytest.approx(b[0] / sum(b), abs=0.03)
    noyau.definir_parametre("disposition", "{abîmée")
    Fenetre(noyau)  # une disposition illisible n'empêche pas l'ouverture


def test_neige_et_vent_a_l_ecran(app, fenetre, messages, monkeypatch, tmp_path):
    from PySide6.QtWidgets import QFormLayout, QLineEdit

    from charpente.interface.pages import structure as ps
    from charpente.structure import generateurs
    from charpente.structure.modele import ModeleStructure

    n = fenetre.noyau
    p = n.projets.creer(reference="C", designation="x")
    n.structure.enregistrer(p.id, generateurs.portiques(ModeleStructure(), 20, 6, 8, "HEA", "IPE", "S235", "Articulation", 5, 5, "IPEP", 4))
    fenetre.ouvrir_projet(p.id, aller=False)
    fenetre.aller("Structure")
    page = fenetre.page("Structure")

    def remplir(f):
        champ = {f.form.itemAt(i, QFormLayout.ItemRole.LabelRole).widget().text(): f.form.itemAt(i, QFormLayout.ItemRole.FieldRole).widget()
                 for i in range(f.form.rowCount()) if f.form.itemAt(i, QFormLayout.ItemRole.LabelRole)}
        f._valider()
        assert f.message.text()  # rien n'est proposé : vb et sk sont demandés
        f.grab().save(str(tmp_path / "climat.png"))
        for k, v in (("Vent, vitesse de référence vb (m/s)", "26"), ("Neige au sol sk (kN/m²)", "0,45"), ("Origine de vb et sk *", "Essai")):
            assert isinstance(champ[k], QLineEdit)
            champ[k].setText(v)
        f._valider()
        return f.result()

    monkeypatch.setattr(ps.Formulaire, "exec", remplir)
    dits = []
    monkeypatch.setattr(ps, "information", lambda parent, texte, titre="": dits.append(texte))
    page.climat()
    assert sum(c.nature == "Vent" for c in page.m.cas) == 20 and sum(c.nature == "Neige" for c in page.m.cas) == 3
    assert "NON APPLIQUÉ" in dits[0] and {page.m.barre(c.barre).nature for c in page.m.charges_barres} == {"Panne", "Poteau"}
    page.annuler()
    assert not page.m.cas and not messages


def test_pdf_converti_a_l_ecran(app, fenetre, messages, monkeypatch, tmp_path):
    from PySide6.QtWidgets import QFileDialog
    from test_fond import _image, _pdf

    from charpente.interface.pages import plans as pp

    n = fenetre.noyau
    p = n.projets.creer(reference="C", designation="x")
    fenetre.ouvrir_projet(p.id, aller=False)
    fenetre.aller("Plans")
    page = fenetre.page("Plans")
    _pdf(tmp_path / "p.pdf")
    _image(tmp_path / "s.jpg")
    monkeypatch.setattr(pp.Formulaire, "exec", lambda f: (f._valider(), f.result())[1])
    for nom, genre in (("p.pdf", "LINE"), ("s.jpg", "IMAGE")):
        fenetre.aller("Plans")
        monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, nom=nom: (str(tmp_path / nom), ""))
        page.importer()
        attendre(app)
        page.t.selectionner(next(i for i, x in page.plans.items() if x.nom == nom))
        app.processEvents()
        assert page.b_conv.isVisible()
        page.convertir()
        attendre(app)
        d = fenetre.page("Dessin 2D")
        assert len(d.s.d.msp.query(genre)) >= 1
    assert not messages


def test_travail_long_interrompu(app, fenetre, messages):
    import threading

    pas, suite, finis = threading.Event(), threading.Event(), []

    def travail(avance):
        for i in range(1000):
            try:
                avance(i, 1000)
            except Exception:  # noqa: BLE001 — un calcul qui rattrape ses erreurs ne doit pas avaler l'interruption
                continue
            pas.set()
            suite.wait(10)
        return "fini"

    fenetre.lancer("Essai", travail, finis.append)
    assert pas.wait(10)
    app.processEvents()
    assert fenetre.b_arret.isVisible() and not fenetre.pages.isEnabled()
    fenetre.b_arret.click()
    suite.set()
    attendre(app)
    assert not finis and not messages and fenetre.pages.isEnabled() and not fenetre.b_arret.isVisible() and "interrompu" in fenetre.lib_etat.text()


def test_conception_de_l_ecran_a_la_structure(app, fenetre, noyau, messages, monkeypatch):
    """Programme saisi, aperçu, conception, adoption : la structure enregistrée est analysée, vérifiée, et ses plans se produisent."""
    from charpente.conception.programme import Ouverture, Programme
    from charpente.interface.pages import conception as pc
    from charpente.sections import bibliotheque as bib

    for p in bib.lignes(["IPE", "HEA", "L à ailes égales"]):
        noyau.catalogues.enregistrer("profil", p["designation"], p["caracteristiques"], "essai", p["famille"])
    for p in bib.lignes_aciers():
        noyau.catalogues.enregistrer("materiau", p["designation"], p["caracteristiques"], "essai")
    pid = noyau.projets.creer(reference="C1", designation="Conception").id
    fenetre.ouvrir_projet(pid, aller=False)
    fenetre.aller("Conception")
    page = fenetre.page("Conception")
    page.concevoir()  # sans origine des charges : refus expliqué
    assert "origine" in messages[-1]
    prog = Programme(longueur=10, nefs=[8], portiques=3, hauteur=4, vb=24, sk=0.6, origine_site="Essai", origine_charges="Essai", ouvertures=[Ouverture(face="avant", axe=2, largeur=1.5, hauteur=2.2)])
    page.remplir(prog)
    assert page.programme() == prog
    page.apercu()
    assert "non dimensionné" in page.l_vue.text()
    page.concevoir()
    QThreadPool.globalInstance().waitForDone(300000)
    attendre(app)
    assert page.c.abouti and page.t_roles.model().rowCount() >= 7
    monkeypatch.setattr(pc, "confirmer", lambda *a, **k: True)
    page.adopter()
    QThreadPool.globalInstance().waitForDone(120000)
    attendre(app)
    s = noyau.structure
    assert s.etat(pid) == "à jour" and s.charger(pid).programme["portiques"] == 3
    assert {x.etat for x in s.verifications(pid).values()} == {"Contrôles satisfaits"}
    fenetre.aller("Projets")
    fenetre.aller("Conception")
    assert page.programme() == prog  # le programme est retrouvé
    # explorateur : l'arborescence reprend le modèle, un clic choisit les barres dans la vue
    fenetre.aller("Structure")
    st = fenetre.page("Structure")
    st.onglets.setCurrentIndex(6)
    arbre = st.explorateur.arbre
    racines = {arbre.topLevelItem(i).text(0): arbre.topLevelItem(i) for i in range(arbre.topLevelItemCount())}
    assert set(racines) >= {"Programme de conception", "Barres", "Appuis", "Cas de charge", "Combinaisons", "Assemblages", "Résultats", "Alertes", "Historique"}
    pannes = next(racines["Barres"].child(i) for i in range(racines["Barres"].childCount()) if racines["Barres"].child(i).text(0) == "Pannes")
    arbre.setCurrentItem(pannes)
    assert st.vue.barres_sel == {b.id for b in st.m.barres if b.groupe == "Pannes"}
    # note de calcul : l'origine de la solution, ses hypothèses et l'annexe non confirmée y figurent
    import pypdfium2 as pdfium

    f = noyau.rapports.generer(pid, "pdf")
    texte = "".join(p.get_textpage().get_text_range() for p in pdfium.PdfDocument(f))
    assert "Conception automatique" in texte and "NON CONFIRMÉE" in texte and "Hypothèses et limites" in texte


def test_appui_elastique_tassement_et_liaison_semi_rigide_a_l_ecran(app, fenetre, noyau, messages, monkeypatch):
    """Les nouvelles données du solveur se saisissent, s'affichent, se modifient et se suppriment à l'écran."""
    from charpente.interface.pages import structure as ps
    from charpente.structure import generateurs
    from charpente.structure.modele import CasCharge, ModeleStructure

    pid = noyau.projets.creer(reference="S9", designation="Solveur").id
    m = generateurs.poutre_continue(ModeleStructure(), [6, 6], "S", "M")
    m.cas = [CasCharge(id="G")]
    noyau.structure.enregistrer(pid, m)
    fenetre.ouvrir_projet(pid, aller=False)
    fenetre.aller("Structure")
    page = fenetre.page("Structure")
    valeurs = {}

    vus = []
    monkeypatch.setattr(ps.Formulaire, "ajouter", lambda f, nom, w, o=ps.Formulaire.ajouter: (vus.append((nom, w)), o(f, nom, w))[1])

    def executer(f):
        for nom, w in vus:
            for debut, v in valeurs.items():
                if nom.startswith(debut) and hasattr(w, "setText"):
                    w.setText(v)
        f._valider()
        vus.clear()

    monkeypatch.setattr(ps.Formulaire, "exec", executer)
    milieu = page.m.barres[0].j if len(page.m.barres) > 1 else page.m.points[1].id
    monkeypatch.setattr(page, "_points", lambda: [milieu])
    valeurs = {"dz (mm)": "-5"}
    page.tasser_points()
    assert page.m.deplacements_imposes[0].dz == -5
    valeurs = {"Raideur dx": "1200"}
    page.appui()
    assert next(x for x in page.m.appuis if x.point == milieu).ressorts == {"dx": 1200}
    valeurs = {"Raideur My, origine": "900"}
    page.modifier_barres([page.m.barres[0].id])
    assert page.m.barres[0].raideur_i == {"My": 900}
    page.options()
    assert not messages, messages


def test_cable_et_grands_deplacements_a_l_ecran(app, fenetre, noyau, messages, monkeypatch):
    """Cocher « Câble » coche l'analyse qu'il demande ; l'écran refuse ce qui n'est pas traité et montre le résultat."""
    from PySide6.QtCore import QTimer
    from test_grands_deplacements import SEC, _porteur
    from test_structure import MATERIAUX

    noyau.catalogues.enregistrer("profil", "CAB", SEC["CAB"], "Essai", "Essai")
    noyau.catalogues.enregistrer("materiau", "M", MATERIAUX["M"], "Essai")
    m = _porteur()
    m.barres[0].tension_pose = 0.0
    m.barres[0].cable = False
    pid = noyau.projets.creer(reference="CB", designation="Câble").id
    noyau.structure.enregistrer(pid, m)
    fenetre.ouvrir_projet(pid, aller=False)
    fenetre.aller("Structure")
    page = fenetre.page("Structure")

    def remplir(cases, champs):
        def go():
            d = app.activeModalWidget()
            for w in d.findChildren(QtWidgets.QCheckBox):
                for debut, v in cases.items():
                    if w.text().startswith(debut):
                        w.setChecked(v)
            for w in d.findChildren(QtWidgets.QLineEdit):
                for aide, v in champs.items():
                    if aide in w.toolTip():
                        w.setText(v)
            d._valider()
            if d.isVisible():
                messages.append(d.message.text())
                d.reject()
        QTimer.singleShot(0, go)

    remplir({}, {"Effort du câble posé": "5"})
    page.modifier_barres(["c"])
    assert "cochez « Câble »" in messages.pop() and not page.m.barres[0].cable
    remplir({"Câble": True}, {"Effort du câble posé": "5", "Longueur à vide": "2"})
    page.modifier_barres(["c"])
    assert "pas les deux" in messages.pop()
    remplir({"Câble": True}, {"Effort du câble posé": "5"})
    page.modifier_barres(["c"])
    assert page.m.barres[0].cable and page.m.barres[0].tension_pose == 5 and page.m.options.grands_deplacements
    remplir({"Grands déplacements": False}, {})
    page.options()
    assert "cette structure a des câbles" in messages.pop().lower() and page.m.options.grands_deplacements
    remplir({"Grands déplacements": True, "Second ordre": True}, {})
    page.options()
    assert page.m.options.grands_deplacements and not page.m.options.second_ordre and not messages
    page.analyser()
    attendre(app)
    r = noyau.structure.derniere(pid)[1]
    assert not messages and r.enveloppe("c", ["E"])["N"][1].valeur == pytest.approx(99.73, abs=0.1)


def test_ecran_fondations(app, fenetre, noyau, messages, monkeypatch):
    """Sol saisi, fondations proposées puis modifiées : l'écran, le bilan, les plans et le rapport suivent."""
    import pypdfium2 as pdfium
    from PySide6.QtCore import QTimer
    from test_fondations import _modele

    from charpente.interface.pages import fondations as pf
    from charpente.sections import bibliotheque as bib

    p = next(x for x in bib.lignes() if x["cle"] == "HEA200")
    noyau.catalogues.enregistrer("profil", p["designation"], p["caracteristiques"], "bibliothèque", p["famille"])
    a = next(x for x in bib.lignes_aciers() if x["designation"].replace(" ", "") == "S235")
    noyau.catalogues.enregistrer("materiau", a["designation"], a["caracteristiques"], "bibliothèque")
    m = _modele()
    m.options.second_ordre = True  # αcr = 2,96 : au premier ordre, la semelle est « Incomplet »
    m.fondations, m.sols = [], []
    pid = noyau.projets.creer(reference="F", designation="Fondations").id
    noyau.structure.enregistrer(pid, m)
    fenetre.ouvrir_projet(pid, aller=False)
    fenetre.aller("Fondations")
    page = fenetre.page("Fondations")
    monkeypatch.setattr(pf, "confirmer", lambda *a, **k: True)
    page.proposer()
    assert "géotechnique" in messages.pop()  # aucun sol : rien n'est supposé

    def remplir(faire):
        def go():
            d = app.activeModalWidget()
            faire(d, d.findChildren(QtWidgets.QLineEdit))
            d._valider()
            if d.isVisible():
                messages.append(d.message.text())
                d.reject()

        QTimer.singleShot(50, go)

    def sol(d, e):
        for k, t in enumerate(["S1", "Sable", "", "18", "", "30", "0", "", "30", "", "", "20", "0,3"]):
            e[k].setText(t)

    remplir(sol)
    page.sols()
    assert "origine" in messages.pop() and not noyau.structure.charger(pid).sols
    remplir(lambda d, e: (sol(d, e), e[2].setText("Rapport d'essai")))
    page.sols()
    assert noyau.structure.charger(pid).sols[0].phi == 30 and not messages

    def base(d, e):
        for w, t in zip(e, ("1", "0,6", "25", "50", "25"), strict=True):
            w.setText(t)

    assert any("Fondations et sol" in x for x in noyau.structure.bilan(pid).manques)
    remplir(base)
    page.proposer()
    attendre(app)
    assert not messages, messages
    assert page.t.modele.rowCount() == 1 and page.v["F1"].etat == "Contrôles satisfaits"
    b = noyau.structure.bilan(pid)
    assert b.fondations.taux <= 1 and not any("ondation" in x for x in b.manques)
    noyau.structure.verifications(pid)
    texte = "\n".join(q.get_textpage().get_text_range() for q in pdfium.PdfDocument(noyau.rapports.generer(pid, "pdf")))
    assert "Vérification des fondations" in texte and "Rapport d'essai" in texte and "Portance du sol" in texte
    page.t.selectionner("F1")
    remplir(lambda d, e: next(x for x in e if x.text() == ec(page.m.fondations[0].Bx)).setText("0,7"))
    from charpente.interface.composants import ecrire_nombre as ec

    page.modifier()
    assert page.m.fondations[0].Bx == 0.7 and not page.v  # l'ancien résultat a disparu
    page.verifier()
    attendre(app)
    assert page.v["F1"].etat != "Contrôles satisfaits"
    page.t.selectionner("F1")
    page.supprimer()
    assert not noyau.structure.charger(pid).fondations


def test_tous_les_plans_du_dossier_sont_proposes_a_l_ecran(app, fenetre):
    from charpente.detail.plans import CONTENU

    fenetre.aller("Plans d'exécution")
    assert set(fenetre.page("Plans d'exécution").k) == set(CONTENU) >= {"toiture", "montage", "percage", "fondations"}


def test_seisme_a_l_ecran(app, fenetre, noyau, messages, monkeypatch):
    from PySide6.QtCore import QTimer
    from test_seisme import _portique

    from charpente.sections import bibliotheque as bib

    for p in bib.lignes():
        if p["cle"] in ("HEA200", "IPE300"):
            noyau.catalogues.enregistrer("profil", p["designation"], p["caracteristiques"], "b", p["famille"])
    a = next(x for x in bib.lignes_aciers() if x["designation"].replace(" ", "") == "S235")
    noyau.catalogues.enregistrer("materiau", a["designation"], a["caracteristiques"], "b")
    pid = noyau.projets.creer(reference="SE", designation="Séisme").id
    noyau.structure.enregistrer(pid, _portique())
    fenetre.ouvrir_projet(pid, aller=False)
    fenetre.aller("Structure")
    page = fenetre.page("Structure")

    def saisir(origine, modale=False):
        def go():
            d = app.activeModalWidget()
            e = [d.form.itemAt(i, d.form.ItemRole.FieldRole).widget() for i in range(d.form.rowCount())]
            assert [x.text() for x in e[4:8]] == ["1,2", "0,15", "0,5", "2"]  # tableau 3.2, sol B
            e[1].setText("2")
            e[11].setText(origine)
            e[12].setChecked(True)
            if modale:
                e[0].setCurrentIndex(1)
                e[10].setText("1,8")
            d._valider()
            if d.isVisible():
                messages.append(d.message.text())
                d.reject()
        QTimer.singleShot(50, go)

    saisir("")
    page.seisme()
    assert "origine" in messages[0] and len(page.m.cas) == 2
    messages.clear()
    saisir("Valeur d'essai")
    page.seisme()
    assert "effort à la base" in messages[0] and {"SX", "SY"} <= {c.id for c in page.m.cas}
    # l'analyse modale remplace les forces latérales ; ses combinaisons se refont et se calculent
    messages.clear()
    saisir("Valeur d'essai", modale=True)
    page.seisme()
    assert "modes calculés" in messages.pop() and "SM1" in {c.id for c in page.m.cas} and not {"SX", "SY"} & {c.id for c in page.m.cas}

    def coefficients():
        d = app.activeModalWidget()
        for w in d.findChildren(QtWidgets.QLineEdit):
            if not w.text():
                w.setText("Essai")
        d._valider()

    QTimer.singleShot(50, coefficients)
    page.generer_en1990()
    page.analyser()
    attendre(app)
    assert not messages and any(c.startswith("SIS") for c in noyau.structure.derniere(pid)[1].sources("ELU"))


def test_phases_et_partie_a_l_ecran(app, fenetre, noyau, messages):
    """Deux phases saisies, une refusée, une supprimée ; l'état provisoire se lit comme une combinaison ; une partie part dans un projet à elle."""
    from PySide6.QtCore import QTimer
    from test_phases import _continue, _etayee
    from test_structure import MATERIAUX, SECTIONS

    noyau.catalogues.enregistrer("profil", "S", SECTIONS["S"], "Essai", "Essai")
    noyau.catalogues.enregistrer("materiau", "M", MATERIAUX["M"], "Essai")

    def ouvrir(ref, m):
        pid = noyau.projets.creer(reference=ref, designation=ref).id
        noyau.structure.enregistrer(pid, m)
        fenetre.ouvrir_projet(pid, aller=False)
        fenetre.aller("Structure")
        return pid, fenetre.page("Structure")

    def saisir(champs, quelle=None):
        def go():
            d = app.activeModalWidget()
            e = {}
            for i in range(d.form.rowCount()):
                w = d.form.itemAt(i, d.form.ItemRole.FieldRole).widget()
                lab = d.form.itemAt(i, d.form.ItemRole.LabelRole)
                e[(lab.widget().text() if lab and lab.widget() else "") or w.text()] = w
            if quelle is not None:
                e["Phase"].setCurrentIndex(quelle)
            for k, v in champs.items():
                w = next(x for n, x in e.items() if n.startswith(k))
                if isinstance(v, list):
                    for n in range(w.count()):
                        w.item(n).setCheckState(Qt.CheckState.Checked if w.item(n).text().split()[0] in v else Qt.CheckState.Unchecked)
                    continue
                w.setChecked(v) if isinstance(v, bool) else w.setPlainText(v) if isinstance(w, QtWidgets.QPlainTextEdit) else w.setText(v)
            d._valider()
            if d.isVisible():
                messages.append(d.message.text())
                d.reject()
        QTimer.singleShot(50, go)

    pid, page = ouvrir("PH", _etayee([]))
    saisir({"Barres posées": "9"})
    page.phases()
    assert "inconnu" in messages.pop() and not page.m.phases
    saisir({"Nom": "Coulage étayé", "Barres posées": "1", "Charges": ["G"]})
    page.phases()
    saisir({"Nom": "Décoffrage", "Appuis retirés": "M"})
    page.phases()
    saisir({"Nom": "Erreur", "Barres posées": "1"})
    page.phases()
    assert "figure déjà" in messages.pop() and [p.id for p in page.m.phases] == ["Coulage_étayé", "Décoffrage"] and page.m.phases[0].cas == ["G"]
    page.analyser()
    attendre(app)
    r = noyau.structure.derniere(pid)[1]
    assert not messages and r.enveloppe("1", ["G"])["My"][1].valeur == pytest.approx(45) and "Coulage_étayé" in r.sources("ELU")
    page.c_source.setCurrentIndex(page.c_source.findData("E"))
    assert page.vue.absentes == set()
    page.c_source.setCurrentIndex(page.c_source.findData("Coulage_étayé"))
    assert page.vue.absentes == set() and page.vue.grab()
    saisir({"Supprimer": True}, quelle=2)
    page.phases()
    assert [p.id for p in page.m.phases] == ["Coulage_étayé"] and not messages

    pid, page = ouvrir("EN", _continue([]))
    page.analyser()
    attendre(app)
    page._barres = lambda: ["1"]
    saisir({"Référence": "EN-P1"})
    page.extraire()
    assert "EN-P1 créé" in messages.pop() and not messages
    neuf = next(p for p in noyau.projets.lister() if p.reference == "EN-P1")
    assert [b.id for b in noyau.structure.charger(neuf.id).barres] == ["1"]


# ------------------------------------------------------------------ 0.17.0


@pytest.fixture
def grand_projet(app, fenetre, noyau):
    """EXEMPLE-1 enregistré dans un projet, analysé et ouvert sur l'écran Structure."""
    import gzip
    import json
    from pathlib import Path

    from charpente.donnees.catalogues import ApercuImport
    from charpente.sections import bibliotheque as bib
    from charpente.structure.modele import ModeleStructure

    noyau.catalogues.importer("profil", ApercuImport(bib.lignes()), bib.SOURCE)
    noyau.catalogues.importer("materiau", ApercuImport(bib.lignes_aciers()), bib.SOURCE_ACIERS)
    pid = noyau.projets.creer(reference="EX1", designation="Petit hall").id
    f = Path(__file__).parents[1] / "demonstrations" / "0.16.0" / "EXEMPLE-1.modele.json.gz"
    noyau.structure.enregistrer(pid, ModeleStructure.model_validate(json.loads(gzip.decompress(f.read_bytes()))["modele"]))
    fenetre.ouvrir_projet(pid)
    s = fenetre.page("Structure")
    s.analyser()
    attendre(app)
    return fenetre, s, pid


def test_d62_verifications_toujours_affichees_en_revenant(app, grand_projet, messages):
    """En 0.16.0, quitter l'écran « Vérification EC3 » puis y revenir faisait disparaître des résultats pourtant à jour."""
    f, s, _ = grand_projet
    p = f.page("Vérification EC3")
    f.aller("Vérification EC3")
    p.verifier()
    attendre(app)
    n = len(p.v)
    f.aller("Structure")
    f.aller("Vérification EC3")
    assert n == len(s.m.barres) == len(p.v) and p.t.modele.item(0, 6).text() == "Contrôles satisfaits" and messages == []
    # taux repris dans l'écran Structure, dans ses couleurs et dans le volet de la barre
    f.aller("Structure")
    s.c_couleur.setCurrentIndex(s.c_couleur.findData("taux"))
    assert len(s.vue.couleurs) == n and "Non calculé" not in " ".join(t for _, t in s.vue.legende_couleurs[1])
    s.vue.choisir(["AR1"])
    s._depuis_vue()
    h = s.detail.toPlainText()
    v = p.v["AR1"]
    assert v.dominant.libelle in h and v.dominant.source in h and "Contrôles satisfaits" in h
    s.f_taux.setValue(0.8)
    assert s.t["resultats"].filtre.rowCount() == sum(x.taux >= 0.8 for x in p.v.values()) > 0
    s._montrer_filtrees()
    assert set(s.vue.isolees) == {b for b, x in p.v.items() if x.taux >= 0.8}
    # modèle modifié : plus aucun résultat n'est montré
    s.changer(s.copie().model_copy(update={"gravite": 9.8}))
    assert s.resultat is None and s.vue.couleurs == {} and s.t["resultats"].modele.rowCount() == 0 and "Pas de résultat à jour" in s.detail.toPlainText()


def test_diagrammes_et_enveloppes_viennent_du_solveur(app, grand_projet, messages):
    import numpy as np

    _, s, _ = grand_projet
    r, v = s.resultat, s.vue
    elu = r.sources("ELU")
    for eff in ("N", "Vz", "My", "Mz", "Mt"):
        v.montrer_resultat(r, elu[3], eff)
        t, _, courbes, _, _ = v._preparer_trace()
        for k in range(0, len(t), 11):
            e = r.efforts(elu[3], r.barres[t[k]], 21)[eff]
            assert np.abs(courbes[0][k]).max() <= np.abs(e).max() + 1e-9
    v.montrer_resultat(r, "≡ELU", "My")
    t, _, (bas, haut), _, _ = v._preparer_trace()
    assert (bas <= haut).all() and haut.max() == pytest.approx(max(x["My"][1].valeur for x in r.enveloppes(elu).values()), rel=0.02)
    assert not v.grab().isNull()
    v.montrer_resultat(r, elu[0], "R")
    assert not v.grab().isNull()
    v.montrer_resultat(r, elu[0], "u")
    _, _, _, _, u = v._preparer_trace()
    assert np.linalg.norm(u, axis=2).max() == pytest.approx(max(np.linalg.norm(r.deformee(elu[0], b, 41)["u"], axis=1).max() for b in r._t), rel=5e-3)
    s._lien(__import__("PySide6.QtCore", fromlist=["QUrl"]).QUrl(f"combi:{elu[5]}:Mz"))
    assert s.c_source.currentData() == elu[5] and s.c_diag.currentData() == "Mz" and messages == []


def test_isoler_trancher_cadre_et_vues_enregistrees(app, grand_projet, monkeypatch, messages):
    from PySide6.QtCore import QPointF

    from charpente.interface.pages import structure as ps

    _, s, _ = grand_projet
    v, n = s.vue, len(s.m.barres)
    v.isoler(["PO1", "PO2"])
    assert v.visibles().sum() == 2 and "2" in s.b_affichage.text() and len(s.m.barres) == n  # le modèle ne change pas
    v.masquer(["PO1"])
    assert [v._geo.barres[k] for k in v.visibles().nonzero()[0]] == ["PO2"]
    v.tout_montrer()
    z = max(p.z for p in s.m.points)
    v.couper((2, z - 0.01, z + 0.01))
    assert 0 < v.visibles().sum() < n
    monkeypatch.setattr(ps.QInputDialog, "getText", lambda *a: ("Faîtage", True))
    s.garder_vue()
    vu, angle = v.visibles().copy(), v._angles
    v.tout_montrer()
    v.definir_vue("Dessus XY")
    s._lister_vues()
    s.reprendre_vue(s.n.parametre(s._cle_vues())["Faîtage"])
    assert (v.visibles() == vu).all() and v._angles == angle
    v.tout_montrer()
    v.definir_vue("Face XZ")
    coin = QPointF(v.width(), v.height())
    assert len(v.dans_cadre(QPointF(0, 0), coin)) == n and len(v.dans_cadre(coin, QPointF(0, 0))) == n
    e = v.ecran(v._geo.P[v._geo.ind[s.m.barre("PO1").i]])[0]
    touche = v.dans_cadre(QPointF(e[0] + 3, e[1] + 3), QPointF(e[0] - 3, e[1] - 3))
    assert "PO1" in touche and "PO1" not in v.dans_cadre(QPointF(e[0] - 3, e[1] - 3), QPointF(e[0] + 3, e[1] + 3)) and messages == []
    s.onglets.setCurrentIndex(1)
    v.choisir(["PO1", "PO3", "AR2"])
    assert set(s.t["barres"].cles()) == {"PO1", "PO3", "AR2"}  # toute la sélection suit dans le tableau, plus seulement la première


def test_clavier_de_la_vue_et_recherche_rapide(app, grand_projet, messages):
    from PySide6.QtTest import QTest

    from charpente.interface.palette import Palette, entrees

    f, s, _ = grand_projet
    v = s.vue
    v.choisir(["PO1"])
    QTest.keyClick(v, Qt.Key.Key_I)
    assert v.visibles().sum() == 1
    QTest.keyClick(v, Qt.Key.Key_A)
    assert v.visibles().all()
    QTest.keyClick(v, Qt.Key.Key_2)
    assert v.vue == "Face XZ" and s.c_vue.currentData() == "Face XZ"
    QTest.keyClick(v, Qt.Key.Key_Escape)
    assert not v.barres_sel
    p = Palette(f, entrees(f))
    p.champ.setText("AR3")
    assert p.liste.item(0).text().startswith("AR3")
    p._lancer()
    assert v.barres_sel == {"AR3"}
    p = Palette(f, entrees(f))
    p.champ.setText("fondat")
    p._lancer()
    assert f.pages.currentWidget() is f.page("Fondations") and messages == []


def test_tableau_de_50_000_lignes(app):
    """Remplissage, tri, filtre et sélection multiple : rien n'est fabriqué par cellule."""
    import time

    t = composants.Tableau(["Barre", "N", "État"], multiple=True)
    debut = time.perf_counter()
    t.remplir((k, [f"B{k}", float(-k), "Non satisfait" if k % 1000 == 0 else "Contrôles satisfaits"]) for k in range(50_000))
    t.sortByColumn(1, Qt.SortOrder.AscendingOrder)
    assert t.filtre.index(0, 0).data() == "B49999"
    t.selectionner_tous(range(100, 5000))
    assert sorted(t.cles()) == list(range(100, 5000))
    t.filtre.definir_colonne(2, "Non satisfait")
    assert t.filtre.rowCount() == 50 and sorted(t.cles()) == [1000, 2000, 3000, 4000]  # la sélection survit au filtre, pour ce qui est encore là
    t.filtre.definir_colonne(2, "")
    t.filtre.definir_bornes(1, -10, None)
    assert t.filtre.rowCount() == 11
    assert time.perf_counter() - debut < 20  # large : 1 à 2 s sur le poste d'essai


def test_ecrans_utilisables_en_petit_et_en_haute_resolution(app, grand_projet):
    """1024 × 640, la plus petite fenêtre admise, puis 3840 × 2160 : la vue garde une taille utile et le menu ne sort pas de l'écran."""
    f, s, _ = grand_projet
    for taille in ((1024, 640), (1920, 1080), (3840, 2160)):
        f.resize(*taille)
        app.processEvents()
        assert s.vue.width() >= 360 and s.vue.height() >= 200 and f.width() <= max(taille[0], 1500), taille
        assert not f.grab().isNull()


def test_points_d_une_grande_structure_ne_cachent_pas_ses_barres(app):
    """Vue de loin, une ossature de trois mille barres ne montrait que les pastilles noires de ses points. Elles reviennent en zoomant ; un point choisi reste marqué."""
    import importlib.util
    from pathlib import Path

    import numpy as np
    from PySide6.QtGui import QImage

    from charpente.interface.vue3d import Vue3D

    spec = importlib.util.spec_from_file_location("performances", Path(__file__).parents[1] / "outils" / "validation" / "performances.py")
    b = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(b)
    m = b.ossature(3000)
    v = Vue3D()
    v.resize(500, 400)
    v.definir(m)
    v.reperes = v.noms = False
    v.ajuster()

    def noirs():
        im = v.grab().toImage().convertToFormat(QImage.Format.Format_RGB888)
        t = np.frombuffer(im.constBits(), np.uint8).reshape(im.height(), im.bytesPerLine())[:, : 3 * im.width()].reshape(im.height(), im.width(), 3)
        return int((t.max(axis=2) < 70).sum()), int((t.min(axis=2) < 215).sum())  # pixels noirs, pixels dessinés (hors grille claire)

    noir, dessin = noirs()
    v.choisir((), [m.points[0].id])
    assert v.points_sel == {m.points[0].id}
    v.echelle *= 12
    assert noir < dessin / 4  # les barres restent visibles. Une part, non un nombre de pixels : l'épaisseur des traits et les polices changent d'un système à l'autre
    assert noirs()[0] > 300  # de près, les points sont là


def test_diagramme_avec_une_barre_choisie_mais_masquee(app):
    """Isoler une partie de la structure en gardant ailleurs une barre choisie : le dessin du diagramme s'arrêtait en erreur."""
    import importlib.util
    from pathlib import Path

    from charpente.interface.vue3d import Vue3D
    from charpente.structure.resultats import analyser

    spec = importlib.util.spec_from_file_location("performances", Path(__file__).parents[1] / "outils" / "validation" / "performances.py")
    b = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(b)
    m = b.ossature(1000)
    r = analyser(m, *b.catalogues())
    v = Vue3D()
    v.resize(500, 400)
    v.definir(m)
    v.ajuster()
    for grandeur in ("My", "N", "Vz", "u"):
        v.montrer_resultat(r, "ELU1", grandeur)
        for source in ("ELU1", "≡ELU") if grandeur != "u" else ("ELU1",):
            v.montrer_resultat(r, source, grandeur)
            v.choisir([m.barres[0].id])
            for reste in ([x.id for x in m.barres[1:]], [m.barres[-1].id], [m.barres[0].id]):
                v.isoler(reste)
                assert not v.grab().isNull()
            v.tout_montrer()


def test_d69_poutre_de_roulement_garde_son_reglage(app, noyau, monkeypatch):
    """Ouvrir puis valider les paramètres d'une poutre de roulement effaçait « semelle_seule » : Mz n'était plus compté deux fois."""
    from charpente.interface.fenetre import Fenetre
    from charpente.interface.pages import verifications as pv
    from charpente.structure.modele import Barre, ModeleStructure, ParametresBarre, Point

    pid = noyau.projets.creer(reference="D69", designation="Essai").id
    m = ModeleStructure(points=[Point(id="A", x=0), Point(id="B", x=6), Point(id="C", x=12)], barres=[Barre(id="R", i="A", j="B"), Barre(id="S", i="B", j="C")], verifications=[ParametresBarre(barre="R", semelle_seule=True)])
    noyau.structure.enregistrer(pid, m)
    f = Fenetre(noyau)
    f.ouvrir_projet(pid, aller=False)
    f.aller("Vérification EC3")
    page = f.page("Vérification EC3")
    monkeypatch.setattr(page.t, "cles", lambda: ["R", "S"])
    monkeypatch.setattr(pv.Formulaire, "exec", lambda self: self._valider())
    page.parametres()
    v = noyau.structure.charger(pid).tous_parametres()
    assert len(v) == 2 and v["R"].semelle_seule and not v["S"].semelle_seule
    f.close()


def test_d69_reglage_de_poutre_de_roulement_visible(app, fenetre, monkeypatch, messages):
    """Le réglage se lit et se change dans le formulaire ; s'il diffère d'une barre à l'autre, la case à demi cochée laisse à chacune le sien."""
    from charpente.structure.modele import Barre, ModeleStructure, ParametresBarre, Point

    n = fenetre.noyau
    pid = n.projets.creer(reference="D69B", designation="Roulement").id
    n.structure.enregistrer(pid, ModeleStructure(points=[Point(id="A", x=0), Point(id="B", x=6), Point(id="C", x=12)], barres=[Barre(id="R", i="A", j="B"), Barre(id="S", i="B", j="C")],
                                                 verifications=[ParametresBarre(barre="R", semelle_seule=True)]))
    fenetre.ouvrir_projet(pid)
    fenetre.aller("Vérification EC3")
    p = fenetre.page("Vérification EC3")
    vu = []

    def formulaire(ids, agir):
        def exec_(f):
            c = next(x for x in f.findChildren(QtWidgets.QCheckBox) if "semelle supérieure seule" in x.text())
            vu.append(c.checkState())
            agir(c)
            f._valider()
            return 1

        monkeypatch.setattr("charpente.interface.composants.Formulaire.exec", exec_)
        monkeypatch.setattr(p.t, "cles", lambda: ids)
        p.parametres()
        return {i: n.structure.charger(pid).parametres(i).semelle_seule for i in "RS"}

    E = Qt.CheckState
    assert formulaire(["R"], lambda c: None) == {"R": True, "S": False}
    assert formulaire(["R", "S"], lambda c: None) == {"R": True, "S": False}
    assert formulaire(["R", "S"], lambda c: c.setCheckState(E.Checked)) == {"R": True, "S": True}
    assert formulaire(["S"], lambda c: c.setChecked(False)) == {"R": True, "S": False}
    assert vu == [E.Checked, E.PartiallyChecked, E.PartiallyChecked, E.Checked] and messages == []


def test_ecran_plans_annonce_la_lecture_directe_du_dwg(app, fenetre):
    from charpente.plans.service import FORMATS

    pid = fenetre.noyau.projets.creer(reference="DWG", designation="Plans").id
    fenetre.ouvrir_projet(pid)
    fenetre.aller("Plans")
    t = fenetre.page("Plans").notes.text()
    assert ".dwg" in FORMATS and "DWG est lu directement" in t and "ODA" not in t


def test_panneaux_a_l_ecran(app, fenetre, noyau, messages, monkeypatch):
    """Quatre points choisis dans le désordre, un panneau, sa charge, l'analyse, les couleurs de chaque résultat, une modification, une suppression."""
    from PySide6.QtCore import QTimer
    from test_panneaux import _boite

    from charpente.donnees.catalogues import ApercuImport
    from charpente.interface.vue3d import DIAGRAMMES_PANNEAUX
    from charpente.sections import bibliotheque as bib
    from charpente.structure.modele import Combinaison

    noyau.catalogues.importer("profil", ApercuImport(bib.lignes()), bib.SOURCE)
    noyau.catalogues.importer("materiau", ApercuImport(bib.lignes_aciers()), bib.SOURCE_ACIERS)
    m = _boite()
    m.panneaux, m.charges_panneaux, m.cas[0].poids_propre = [], [], True
    for b in m.barres:
        b.profil, b.materiau = {"H": "HEA200", "I": "IPE300"}[b.profil], "S235"
    m.combinaisons = [Combinaison(id="E", facteurs={"G": 1.35, "Q": 1.5}, origine="essai"), Combinaison(id="S", type="ELS", facteurs={"G": 1, "Q": 1}, origine="essai")]
    pid = noyau.projets.creer(reference="PAN", designation="Plancher").id
    noyau.structure.enregistrer(pid, m)
    fenetre.ouvrir_projet(pid, aller=False)
    fenetre.aller("Structure")
    page = fenetre.page("Structure")

    def saisir(champs):
        def go():
            d = app.activeModalWidget()
            for i in range(d.form.rowCount()):
                w, lab = d.form.itemAt(i, d.form.ItemRole.FieldRole).widget(), d.form.itemAt(i, d.form.ItemRole.LabelRole)
                nom = lab.widget().text() if lab and lab.widget() else ""
                for k, v in champs.items():
                    if nom.startswith(k):
                        w.setText(v) if hasattr(w, "setText") else w.setCurrentIndex(w.findData(v))
            d._valider()
            if d.isVisible():
                messages.append(d.message.text())
                d.reject()
        QTimer.singleShot(50, go)

    page.ajouter_panneau()
    assert "Choisissez d'abord" in messages.pop()
    page.vue.choisir((), ["T00", "T10", "T01"])
    page.ajouter_panneau()
    assert "3 choisi" in messages.pop()
    page.vue.choisir((), ["T00", "T11", "T10", "T01"])
    saisir({"Nom": "D1"})
    page.ajouter_panneau()
    assert "0" in messages.pop() and not page.m.panneaux  # épaisseur oubliée
    saisir({"Nom": "D1", "Épaisseur": "12", "Matériau": "S235", "Taille": "0,8"})
    page.ajouter_panneau()
    p = page.m.panneaux[0]
    assert not messages and p.points[0] == "T00" and {p.points[1], p.points[3]} == {"T10", "T01"} and p.epaisseur == 12
    page.t["panneaux"].selectionner("D1")
    assert page.vue.panneau_sel == "D1" and page.vue.grab()
    saisir({"Cas": "Q", "Valeur": "-3"})
    page.charger_panneaux()
    assert page.m.charges_panneaux[0].q == -3
    page.analyser()
    attendre(app)
    r = noyau.structure.derniere(pid)[1]
    assert not messages and r.reactions[r.cas.index("Q"), :, 2].sum() == pytest.approx(72)
    for source in ("≡ELU", "E", "Q"):
        page.c_source.setCurrentIndex(page.c_source.findData(source))
        for k in (*DIAGRAMMES_PANNEAUX.values(), "u", "My"):
            page.c_diag.setCurrentIndex(page.c_diag.findData(k))
            assert page.c_diag.currentData() == k and not page.vue.grab().isNull()
    import pypdfium2 as pdfium

    texte = "\n".join(q.get_textpage().get_text_range() for q in pdfium.PdfDocument(noyau.rapports.generer(pid, "pdf")))
    assert "Contrainte équivalente" in texte and "voilement et les attaches des panneaux ne sont pas" in " ".join(texte.split())
    page.t["panneaux"].selectionner("D1")
    saisir({"Nom": "TOLE", "Côté": "dz"})
    page.modifier_panneau()
    assert page.m.panneaux[0].id == "TOLE" and page.m.charges_panneaux[0].panneau == "TOLE" and page.m.panneaux[0].appuis == {str(k): ["dz"] for k in range(1, 5)}
    page.t["panneaux"].selectionner("TOLE")
    page.supprimer("panneaux")
    assert not page.m.panneaux and not page.m.charges_panneaux and page.c_diag.findData("P:vm") < 0 and not messages


def test_chargements_puis_automatisation_a_l_ecran(app, fenetre, noyau, messages, monkeypatch):
    """Un niveau chargé en trois saisies, une trémie, tout le projet mis à jour d'un bouton, la descente de charges, un visa."""
    from PySide6.QtCore import QTimer
    from test_automatisation import _petit

    from charpente.donnees.catalogues import ApercuImport
    from charpente.sections import bibliotheque as bib

    noyau.catalogues.importer("profil", ApercuImport(bib.lignes()), bib.SOURCE)
    noyau.catalogues.importer("materiau", ApercuImport(bib.lignes_aciers()), bib.SOURCE_ACIERS)
    m = _petit()
    m.surfaces = []
    pid = noyau.projets.creer(reference="CH", designation="Bâtiment").id
    noyau.structure.enregistrer(pid, m)
    fenetre.ouvrir_projet(pid, aller=False)

    def saisir(champs):
        def go():
            d = app.activeModalWidget()
            for i in range(d.form.rowCount()):
                w, lab = d.form.itemAt(i, d.form.ItemRole.FieldRole).widget(), d.form.itemAt(i, d.form.ItemRole.LabelRole)
                nom = lab.widget().text() if lab and lab.widget() else ""
                for k, v in champs.items():
                    if nom.startswith(k):
                        w.setPlainText(v) if hasattr(w, "setPlainText") else w.setText(v) if hasattr(w, "setText") else w.setCurrentIndex(w.findData(v))
            d._valider()
            if d.isVisible():
                messages.append(d.message.text())
                d.reject()
        QTimer.singleShot(50, go)

    fenetre.aller("Chargements")
    p = fenetre.page("Chargements")
    for z in (3.0, 6.0):
        saisir({"Barres": z, "Usage": "B : bureaux"})
        p.ajouter()
        for cas, q in (("G", "-2,5"), ("Q", "-3")):
            saisir({"Cas": cas, "Valeur": q, "Origine": "essai"})
            p.ajouter_charge()
    assert not messages and [(s.id, len(s.barres), len(s.charges)) for s in p.m.surfaces] == [("S1", 5, 2), ("S2", 5, 2)] and p.tc.model().rowCount() == 2
    p.vue.choisir((), ["A2", "E2", "F2"])
    p.t.selectionner("S2")
    p.vue.points_sel = {"A2", "E2", "F2"}
    p.tremie()
    assert len(p.m.surfaces[1].ouvertures) == 1 and not messages and p.vue.grab()
    p.descendre()
    assert "analyse" in messages.pop()

    fenetre.aller("Automatisation")
    a = fenetre.page("Automatisation")
    a.tout()
    attendre(app)
    assert not messages and a.etats["rapport"].statut == "À jour" and "étape(s) faite(s)" in a.bilan.text()
    for code in a.etats:
        a.t.selectionner(code)
        a._montrer(code)
        assert a.etats[code].etape.nom in a.detail.toPlainText()
    a.t.selectionner("hypotheses")
    a._montrer("hypotheses")
    assert a.b_visa.isVisibleTo(a)
    saisir({"Commentaire": "Charges relues"})
    a.viser()
    assert a.etats["hypotheses"].statut == "Visé" and not messages
    fenetre.aller("Chargements")
    p.descendre()
    assert p.onglets.currentIndex() == 1 and [p.td.tabText(i) for i in range(p.td.count())] == ["Équilibre par cas", "Charges permanentes par origine", "Surfaces", "Poteaux", "Appuis", "Équilibre EQU", "Trajet des surfaces"] and not messages
    p.t.selectionner("S2")
    p._montrer("S2")
    p.supprimer()
    assert len(p.m.surfaces) == 1
    fenetre.aller("Automatisation")
    assert a.etats["analyse"].statut != "À jour" and a.etats["plans"].statut != "À faire"


def test_options_accident_et_damier_a_l_ecran(app, fenetre, noyau, messages):
    """Les deux options n'apparaissent que si le modèle les justifie, et sont retenues pour la prochaine régénération."""
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QCheckBox
    from test_automatisation import _petit

    from charpente.structure.modele import CasCharge, ChargePoint

    m = _petit()
    m.cas += [CasCharge(id="Q2", nature="Exploitation", categorie="B : bureaux"), CasCharge(id="CHOC", nature="Accidentelle")]
    m.charges_points += [ChargePoint(cas="Q2", point="A2", fz=-1), ChargePoint(cas="CHOC", point="A1", fx=50)]
    pid = noyau.projets.creer(reference="AC", designation="Essai").id
    noyau.structure.enregistrer(pid, m)
    fenetre.ouvrir_projet(pid, aller=False)
    fenetre.aller("Structure")
    p, vus = fenetre.page("Structure"), []

    def go():
        d = app.activeModalWidget()
        cases = {c.text(): c for c in d.findChildren(QCheckBox)}
        vus.extend(cases)
        next(c for t, c in cases.items() if "damier" in t).setChecked(True)
        d._valider()

    QTimer.singleShot(50, go)
    p.generer_en1990()
    assert not messages and any("6.11b" in t for t in vus)
    f = [set(c.facteurs) for c in p.m.combinaisons]
    assert {"G", "Q2"} in f and {"G", "Q"} in f and any("CHOC" in x for x in f) and p.m.selection["reglages"]["damiers"]


def test_doublons_groupes_et_composition_a_l_ecran(app, fenetre, noyau, messages, monkeypatch):
    """Un double comptage montré, justifié, puis retiré ; une charge partagée par travées ; un groupe ; la composition d'une combinaison."""
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QCheckBox
    from test_groupes_charges import _plancher

    from charpente.donnees.catalogues import ApercuImport
    from charpente.interface.composants import Tableau
    from charpente.interface.pages import chargements
    from charpente.sections import bibliotheque as bib
    from charpente.structure.modele import SAISIE, Appui, ChargeBarre

    noyau.catalogues.importer("profil", ApercuImport(bib.lignes()), bib.SOURCE)
    noyau.catalogues.importer("materiau", ApercuImport(bib.lignes_aciers()), bib.SOURCE_ACIERS)
    m = _plancher()
    for b in m.barres:
        b.profil, b.materiau = "IPE200", "S235"
    m.appuis = [Appui(point=p.id, bloques=["dx", "dy", "dz", "rx", "ry", "rz"]) for p in m.points if p.id.startswith("P")]
    m.charges_barres = [ChargeBarre(cas="G", barre="S4", q1=-6, source=SAISIE)]
    pid = noyau.projets.creer(reference="DB", designation="Essai").id
    noyau.structure.enregistrer(pid, m)
    fenetre.ouvrir_projet(pid, aller=False)
    fenetre.aller("Chargements")
    p = fenetre.page("Chargements")
    onglet = lambda t: p.onglets.setCurrentIndex(next(i for i in range(p.onglets.count()) if p.onglets.tabText(i) == t))  # noqa: E731

    def saisir(champs, fin=None):
        def go():
            d = app.activeModalWidget()
            for i in range(d.form.rowCount()):
                w, lab = d.form.itemAt(i, d.form.ItemRole.FieldRole), d.form.itemAt(i, d.form.ItemRole.LabelRole)
                w = w.widget() if w else None
                nom = lab.widget().text() if lab and lab.widget() else w.text() if isinstance(w, QCheckBox) else ""
                for k, v in champs.items():
                    if nom.startswith(k):
                        w.setChecked(v) if isinstance(w, QCheckBox) else w.setText(v) if hasattr(w, "setText") else w.setCurrentIndex(w.findData(v))
            if fin:
                fin(d)
            d._valider()
            if d.isVisible():
                messages.append(d.message.text())
                d.reject()
        QTimer.singleShot(50, go)

    onglet("Doubles comptages")
    d, = p.doubles.values()
    assert d.niveau == "probable" and p.tdb.model().rowCount() == 1 and p.vue.barres_sel == {"S4"}
    saisir({"Pourquoi": ""})
    p.distinctes()
    assert "pourquoi" in messages.pop()
    saisir({"Pourquoi": "Seconde chape"})
    p.distinctes()
    assert not messages and p.m.independances[0].motif == "Seconde chape" and next(iter(p.doubles.values())).declare
    p.oublier()
    monkeypatch.setattr(chargements, "confirmer", lambda *a, **k: True)
    p.retirer_directe()
    assert not messages and not p.m.charges_barres and not p.doubles
    onglet("Origine des charges")
    assert p.tr.model().rowCount() == 2
    onglet("Surfaces")
    p.t.selectionner("F")
    p.tc.selectionner(1)
    saisir({"Travées selon": "x"})
    p.par_travees()
    assert not messages and [g.mode for g in p.m.groupes_charges] == ["alternes"] and len(p.m.cas) == 4
    p.t.selectionner("F")
    p.tc.selectionner(2)
    saisir({"Origine": "programme, page 3"})
    p.modifier_charge()
    assert p.m.surfaces[0].charges[2].zone and p.m.surfaces[0].charges[2].origine == "programme, page 3"  # la zone survit à une modification
    onglet("Groupes de charges")
    p.tg.selectionner(("g", p.m.groupes_charges[0].nom))
    saisir({"Règle": "un_seul", "Action distincte": True})
    p.modifier_groupe()
    assert not messages and p.m.groupes_charges[0].mode == "un_seul" and p.m.groupes_charges[0].distincte and all(c.groupe for c in p.m.cas[1:])
    saisir({"Seconde": p.m.cas[1].id})
    p.incompatibles()
    assert not messages and len(p.m.incompatibles) == 1
    p.tg.selectionner(("i", 0))
    p.supprimer_groupe()
    assert not messages and not p.m.incompatibles

    fenetre.aller("Structure")
    s = fenetre.page("Structure")
    saisir({"Expression": "6.10ab"})
    s.generer_en1990()
    assert not messages and any("(6.10a)" in c.origine for c in s.m.combinaisons)
    c = next(c for c in s.m.combinaisons if "(6.10b)" in c.origine and len(c.facteurs) == 2)
    s.t["combinaisons"].selectionner(c.id)
    lu = []

    def lire(d):
        t = d.findChild(Tableau).model()
        lu.extend([t.index(i, j).data() for j in range(6)] for i in range(t.rowCount()))

    saisir({}, lire)
    s.composition()
    assert not messages and len(lu) == len(s.m.cas) and any("ξ" in str(x[4]) for x in lu) and any("Un seul cas du groupe" in str(x[5]) for x in lu)


def test_batiment_a_etages_a_l_ecran(app, fenetre, noyau, messages, monkeypatch):
    """L'assistant crée le bâtiment, ses combinaisons, et se rouvre rempli ; une erreur de saisie dit quoi écrire."""
    from PySide6.QtCore import QTimer

    from charpente.donnees.catalogues import ApercuImport
    from charpente.interface.pages import etages as pe
    from charpente.sections import bibliotheque as bib

    noyau.catalogues.importer("profil", ApercuImport(bib.lignes()), bib.SOURCE)
    noyau.catalogues.importer("materiau", ApercuImport(bib.lignes_aciers()), bib.SOURCE_ACIERS)
    dits = []
    monkeypatch.setattr(pe, "information", lambda p, t, titre="": dits.append(t))
    pid = noyau.projets.creer(reference="ET", designation="Bureaux").id
    fenetre.ouvrir_projet(pid, aller=False)
    fenetre.aller("Structure")
    p = fenetre.page("Structure")
    vu = {}

    def saisir(champs):
        def go():
            d = app.activeModalWidget()
            vu.update({k: x.text() for k, x in d.champs.items() if hasattr(x, "text")} | {k: x.toPlainText() for k, x in d.champs.items() if hasattr(x, "toPlainText")})
            for k, v in champs.items():
                x = d.champs[k]
                x.setPlainText(v) if hasattr(x, "setPlainText") else x.setText(v) if hasattr(x, "setText") else x.setCurrentIndex(x.findData(v))
            d._valider()
            if d.isVisible():
                messages.append(d.message.text())
                d.reject()
        QTimer.singleShot(50, go)

    base = dict(tx="2 x 6", ty="5", h="3 ; 3", materiau="S355", poteau="HEB200", poutre="IPE360", solive="IPE240", contreventement=next(x["cle"] for x in bib.lignes() if x["cle"].startswith("CHS139.7")), couches="Dalle ; 2,5 ; note 1\nChape ; 0,8 ; note 2", couches_toiture="Bac et étanchéité ; 0,9 ; fiche",
                q="2,5", oq="programme", tremies="1 ; B1 ; 1 ; 3,5 ; 1 ; 4 ; 1,5 ; 2,5", zones="1 ; A1 ; 7,5 ; E ; Archives ; programme")
    saisir({**base, "tremies": "1 ; 7 ; 1 ; 2 ; 1 ; 2"})
    p.gen_etages()
    assert "premier axe" in messages.pop() and not p.m.barres
    saisir({**base, "materiau": ""})
    p.gen_etages()
    assert "matériau" in messages.pop()
    saisir(base)
    p.gen_etages()
    attendre(app)
    assert not messages and len(p.m.barres) > 50 and p.m.combinaisons and "combinaisons" in dits[-1] and "Ce que ce modèle suppose" in dits[-1]
    assert [len(s.charges) for s in p.m.surfaces] == [4, 1] and p.vue.grab()
    n = len(p.m.barres)
    saisir({"h": "3 ; 3 ; 3"})
    p.gen_etages()
    attendre(app)
    assert not messages and vu["tx"] == "6 ; 6" and vu["couches"].startswith("Dalle ; 2,5 ; note 1") and vu["tremies"] == base["tremies"] and "Archives" in vu["zones"] and len(p.m.barres) > n
    assert max(x.z for x in p.m.points) == 9
    p.annuler()
    assert len(p.m.barres) == n and p.m.combinaisons
    p.refaire()
    assert max(x.z for x in p.m.points) == 9 and p.m.combinaisons
    p.m.batiment = None
    p.gen_etages()
    assert "déjà une structure" in messages.pop()


def test_etat_provisoire_dessine_sans_les_barres_a_venir(app, grand_projet):
    """L'état d'une phase ne montre des efforts que sur les barres en place ; les autres sont en pointillé."""
    from charpente.structure.modele import Phase

    s = grand_projet[1]
    m = s.m.model_copy(deep=True)
    m.combinaisons = [c for c in m.combinaisons if c.type == "ELU"][:2]
    m.selection = {}  # deux combinaisons posées à la main : sinon, le projet d'une version passée referait les siennes avant l'analyse
    ys = sorted({round(m.point(a.point).y, 3) for a in m.appuis})
    la = [b.id for b in m.barres if all(m.point(p).y <= ys[1] + 1e-3 for p in (b.i, b.j))]
    m.phases = [Phase(id="T1", barres=la, cas=["G"])]
    s.changer(m)
    s.analyser()
    attendre(app)
    s.c_diag.setCurrentIndex(s.c_diag.findData("My"))
    s.c_source.setCurrentIndex(s.c_source.findData("T1"))
    assert s.vue.absentes == {b.id for b in m.barres} - set(la) and {s.resultat.barres[t] for t in s.vue._preparer_trace()[0]} == set(la) and s.vue.grab()
    s.c_source.setCurrentIndex(s.c_source.findData(m.combinaisons[0].id))
    assert not s.vue.absentes and len({s.resultat.barres[t] for t in s.vue._preparer_trace()[0]}) == len(m.barres)


def test_formulaire_plus_haut_que_l_ecran(app, grand_projet):
    """Un hall a des dizaines de cas : le formulaire défile, ses boutons restent dans l'écran, sa saisie est lue."""
    from PySide6.QtCore import QTimer

    s = grand_projet[1]
    vu = {}

    def go():
        d = app.activeModalWidget()
        vu["haut"], vu["zone"] = d.height(), len(d.findChildren(QtWidgets.QScrollArea))
        vu["bouton"] = d.ok.mapTo(d, d.ok.rect().bottomLeft()).y()
        champs = [w for w in d.findChildren(QtWidgets.QLineEdit) if w.isEnabled()]
        champs[-1].setText("0,25")
        d._valider()
        d.reject()

    QTimer.singleShot(100, go)
    s.options()
    ecran = app.primaryScreen().availableGeometry().height()
    assert vu["zone"] and vu["bouton"] < vu["haut"] <= ecran and 0.25 in s.m.options.masses.values()


def test_equipements_a_l_ecran(app, fenetre, noyau, messages, monkeypatch):
    """Un pont roulant saisi, refusé tant qu'il manque une donnée, généré, vérifié, rangé en bibliothèque, puis repris dans un autre projet."""
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QMessageBox
    from test_ponts import PONT10, halle, voies

    from charpente.donnees.catalogues import ApercuImport
    from charpente.interface.pages import equipements as ecran
    from charpente.sections import bibliotheque as bib

    monkeypatch.setattr(ecran, "confirmer", lambda *a, **k: True)
    noyau.catalogues.importer("profil", ApercuImport(bib.lignes()), bib.SOURCE)
    noyau.catalogues.importer("materiau", ApercuImport(bib.lignes_aciers()), bib.SOURCE_ACIERS)
    noyau.definir_parametre("utilisateur", "Ingénieur")
    m = halle()
    for b in m.barres:
        b.profil = "HEB300"
    pid = noyau.projets.creer(reference="PR", designation="Halle").id
    noyau.structure.enregistrer(pid, m)
    fenetre.ouvrir_projet(pid, aller=False)
    fenetre.aller("Équipements")
    p = fenetre.page("Équipements")
    p.vue.choisir([b for f in voies(m) for b in f])

    def remplir(valeurs):
        def go():
            d = app.activeModalWidget()
            for k, v in valeurs.items():
                w = d.champs[k]
                if hasattr(w, "setPlainText"):
                    w.setPlainText(v)
                elif hasattr(w, "setText"):
                    w.setText(str(v).replace(".", ","))
                else:
                    w.setCurrentIndex(w.findData(v))
            d._valider()
        QTimer.singleShot(50, go)

    remplir({"levage": 100.0, "origine": "Fiche 12, indice B"})
    p.ajouter()
    e = noyau.structure.charger(pid).equipements[0]
    assert e.voies == voies(m) and "Il manque encore" in messages[-1] and "Empattement" in messages[-1]
    p.generer()
    attendre(app)
    assert "données manquantes" in messages[-1] and len(noyau.structure.charger(pid).cas) == 1
    remplir({**PONT10, "nom": "Pont 10 t"})
    p.modifier()
    p.generer()
    attendre(app)
    assert "états gardés" in messages[-1]
    m = noyau.structure.charger(pid)
    assert len(m.cas) > 10 and p.te.modele.rowCount() == len(m.cas) - 1 and p.tv.modele.rowCount() > 10 and "φ2 = 1,134" in p.cr.toPlainText()
    p.verifier()
    assert noyau.structure.charger(pid).equipements[0].verifie.startswith("Ingénieur le ")
    remplir({"code": "ABC 10 t"})
    p.ranger()
    assert noyau.structure.charger(pid).equipements[0].fiche == "ABC 10 t, indice 1" and "identique" in p.cr.toPlainText()
    remplir({"levage": 120.0})
    p.modifier()
    x = noyau.structure.charger(pid).equipements[0]
    assert x.verifie == "" and "données différentes : Charge levée" in p.cr.toPlainText() and "analyse est bloquée" in p.cr.toPlainText()
    autre = noyau.projets.creer(reference="PR2", designation="Autre").id
    noyau.structure.enregistrer(autre, halle())
    fenetre.ouvrir_projet(autre, aller=False)
    fenetre.aller("Équipements")
    remplir({"choix": "ABC 10 t"})
    p.prendre()
    y = noyau.structure.charger(autre).equipements[0]
    assert y.donnees["levage"] == 100.0 and y.verifie and not y.voies
    p.supprimer()
    assert noyau.structure.charger(autre).equipements == []


def test_variantes_a_l_ecran(app, fenetre, noyau, messages, monkeypatch, tmp_path):
    """Deux variantes définies, calculées, comparées avec et sans poids, exportées ; l'une est retenue par l'utilisateur, jamais par le logiciel."""
    from openpyxl import load_workbook
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QFileDialog
    from test_etages import TUBE, batiment

    from charpente.donnees.catalogues import ApercuImport
    from charpente.interface.pages import variantes as ecran
    from charpente.sections import bibliotheque as bib
    from charpente.structure import etages
    from charpente.structure.modele import ModeleStructure

    monkeypatch.setattr(ecran, "confirmer", lambda *a, **k: True)
    noyau.catalogues.importer("profil", ApercuImport(bib.lignes()), bib.SOURCE)
    noyau.catalogues.importer("materiau", ApercuImport(bib.lignes_aciers()), bib.SOURCE_ACIERS)
    m, _ = etages.generer(ModeleStructure(), batiment(travees_x=[6, 6], travees_y=[5], hauteurs=[3.5], zones=[], tremies=[], maintien="Essai", contreventement=TUBE))
    etages.preparer(m, *noyau.structure.catalogues(m))
    m.options.second_ordre = False
    pid = noyau.projets.creer(reference="VA", designation="Variantes").id
    noyau.structure.enregistrer(pid, m)
    fenetre.ouvrir_projet(pid, aller=False)
    fenetre.aller("Variantes")
    p = fenetre.page("Variantes")

    def remplir(valeurs):
        def go():
            d = app.activeModalWidget()
            for k, v in valeurs.items():
                w = next(x for c, x in d.champs.items() if c.startswith(k))
                w.setText(v) if hasattr(w, "setText") else w.setCurrentIndex(w.findData(v))
            d._valider()
        QTimer.singleShot(50, go)

    remplir({"nom": "Trois travées", "travees_x": "3 x 4"})
    p.ajouter()
    remplir({"nom": "Poteaux forts", "Poteau": "HEB300"})
    p.ajouter()
    assert [d["id"] for d in noyau.structure.charger(pid).variantes] == ["V1", "V2"] and not messages
    p.calculer()
    attendre(app)
    assert "3 modèles calculés" in messages[-1] and p.tc.modele.columnCount() == 5
    assert not any("Note" in p.tc.modele.item(r, 0).text() for r in range(p.tc.modele.rowCount()))
    remplir({"masse": "1", "pieces": "2"})
    p.poids()
    assert any("Note" in p.tc.modele.item(r, 0).text() for r in range(p.tc.modele.rowCount()))
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (str(tmp_path / "v.xlsx"), ""))
    p.exporter()
    wb = load_workbook(tmp_path / "v.xlsx")
    assert wb.sheetnames == ["Comparaison", "Définitions", "Réserves", "Poids et prix"] and wb["Comparaison"].max_column == 5
    remplir({"kg": "2", "devise": "€", "origine": "Essai"})
    p.prix()
    assert p.etats == {"V1": "périmée", "V2": "périmée", "ACTUELLE": "périmée"}  # un prix change le coût de toutes
    p.calculer()
    attendre(app)
    assert any("Coût estimé" in p.tc.modele.item(r, 0).text() for r in range(p.tc.modele.rowCount()))
    p.t.selectionner("V2")
    p.retenir()
    m = noyau.structure.charger(pid)
    assert all(b.profil == "HEB300" for b in m.barres if b.nature == "Poteau") and p.etats["V1"] == "périmée"


def test_modification_non_enregistree_rendue_apres_un_changement_ailleurs(app, fenetre, noyau, messages):
    """Enregistrement refusé en quittant l'écran, puis modèle changé par un autre écran : au retour, le travail était jeté, sans message et sans annulation possible."""
    from test_automatisation import _petit

    pid = noyau.projets.creer(reference="ECR", designation="d").id
    noyau.structure.enregistrer(pid, _petit())
    fenetre.ouvrir_projet(pid)
    fenetre.aller("Structure")
    p = fenetre.page("Structure")
    x = p.copie()
    x.barres[0].profil = "IPE330"
    p.changer(x)
    autre = noyau.structure.charger(pid)
    autre.annexe.nom = "Annexe X"
    noyau.structure.enregistrer(pid, autre)  # ce que fait tout autre écran, pendant que le travail attend encore
    p.charger()
    assert p.m.annexe.nom == "Annexe X" and any("« Annuler » remet le vôtre" in t for t in messages)
    p.annuler()
    assert p.m.barres[0].profil == "IPE330"
