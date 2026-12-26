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
    assert len(fenetre.boutons) == 21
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

    def saisir(origine):
        def go():
            d = app.activeModalWidget()
            e = [d.form.itemAt(i, d.form.ItemRole.FieldRole).widget() for i in range(d.form.rowCount())]
            assert [x.text() for x in e[3:7]] == ["1,2", "0,15", "0,5", "2"]  # tableau 3.2, sol B
            e[0].setText("2")
            e[9].setText(origine)
            e[10].setChecked(True)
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
