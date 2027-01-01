"""Fenêtre principale : navigation, projet courant, tâches en cours."""

from __future__ import annotations

import json

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (QButtonGroup, QHBoxLayout, QLabel, QMainWindow, QProgressBar, QPushButton, QScrollArea, QSplitter, QStackedWidget,
                               QVBoxLayout, QWidget)

from .. import NOM_APPLICATION, __version__
from ..domaine.erreurs import Interrompu
from ..paths import ressource
from .composants import Tache, erreur, information, libelle, occupe
from .pages.assemblages import PageAssemblages
from .palette import Palette, entrees
from .pages.fondations import PageFondations
from .pages.automatisation import PageAutomatisation
from .pages.cao import PageCAO
from .pages.catalogues import PageCatalogues
from .pages.chargements import PageChargements
from .pages.equipements import PageEquipements
from .pages.variantes import PageVariantes
from .pages.conception import PageConception
from .pages.elements import PageElements
from .pages.execution import PageExecution
from .pages.hypotheses import PageHypotheses
from .pages.maquette import PageMaquette
from .pages.moteurs import PageMoteurs
from .pages.optimisation import PageOptimisation
from .pages.parametres import PageParametres
from .pages.plaques import PagePlaques
from .pages.plans import PagePlans
from .pages.projets import PageProjets
from .pages.rapports import PageRapports
from .pages.resultats import PageResultats
from .pages.sauvegardes import PageSauvegardes
from .pages.structure import PageStructure
from .pages.tableau_bord import PageTableauBord
from .pages.verifications import PageVerifications

NAVIGATION = [
    ("", [("Tableau de bord", PageTableauBord), ("Projets", PageProjets)]),
    ("Projet ouvert", [("Automatisation", PageAutomatisation), ("Plans", PagePlans), ("Dessin 2D", PageCAO), ("Hypothèses", PageHypotheses), ("Conception", PageConception), ("Structure", PageStructure), ("Chargements", PageChargements), ("Équipements", PageEquipements), ("Maquette 3D", PageMaquette), ("Vérification EC3", PageVerifications), ("Assemblages", PageAssemblages), ("Fondations", PageFondations), ("Éléments structurels", PageElements),
                       ("Résultats", PageResultats), ("Optimisation", PageOptimisation), ("Variantes", PageVariantes), ("Plans d'exécution", PageExecution), ("Rapports", PageRapports)]),
    ("Bibliothèque", [("Matériaux et profilés", PageCatalogues), ("Moteurs de calcul", PageMoteurs)]),
    ("Outils", [("Plaques", PagePlaques)]),
    ("Application", [("Sauvegardes", PageSauvegardes), ("Paramètres", PageParametres)]),
]


class Fenetre(QMainWindow):
    def __init__(self, noyau):
        super().__init__()
        self.noyau, self.projet_id = noyau, None
        self.setWindowTitle(NOM_APPLICATION)
        self.setWindowIcon(QIcon(str(ressource("icone.png"))))
        self.resize(1320, 820)
        self.setMinimumSize(1024, 640)
        centre = QWidget()
        self.setCentralWidget(centre)
        h = QHBoxLayout(centre)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)

        nav = QWidget()
        nav.setObjectName("nav")
        nav.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        nav.setFixedWidth(212)
        cadre = QVBoxLayout(nav)
        cadre.setContentsMargins(0, 0, 0, 0)
        self.nav, interieur = nav, QWidget()
        interieur.setObjectName("nav")
        interieur.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        zone = QScrollArea()
        zone.setObjectName("defilenav")
        zone.setWidgetResizable(True)
        zone.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        zone.setWidget(interieur)
        cadre.addWidget(zone)
        nl = QVBoxLayout(interieur)
        nl.setContentsMargins(0, 16, 0, 10)
        nl.setSpacing(0)
        for t, nom in (("Calcul Charpentes", "marque"), (f"Métalliques — version {__version__}", "sousmarque")):
            x = QLabel(t)
            x.setObjectName(nom)
            x.setContentsMargins(18, 0, 8, 0)
            nl.addWidget(x)
        nl.addSpacing(10)
        self.pages, self.boutons, self.groupe = QStackedWidget(), {}, QButtonGroup(self)
        self.pages.setObjectName("pages")

        droite = QVBoxLayout()
        droite.setContentsMargins(0, 0, 0, 0)
        droite.setSpacing(0)
        barre = QWidget()
        barre.setObjectName("barre")
        barre.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        barre.setFixedHeight(46)
        bl = QHBoxLayout(barre)
        bl.setContentsMargins(14, 0, 24, 0)
        self.lib_projet = libelle("Aucun projet ouvert", "projetcourant", False)
        self.lib_etat = libelle("", "note", False)
        self.progression = QProgressBar()
        self.progression.setFixedWidth(170)
        self.progression.setVisible(False)
        self.b_arret = QPushButton("Interrompre")
        self.b_arret.clicked.connect(self.interrompre)
        self.b_arret.setVisible(False)
        b_nav = QPushButton("☰")
        b_nav.setToolTip("Masquer ou montrer le menu, Ctrl+B")
        b_nav.setFixedWidth(38)
        b_nav.clicked.connect(self.basculer_menu)
        bl.addWidget(b_nav)
        bl.addSpacing(8)
        bl.addWidget(self.lib_projet)
        bl.addStretch(1)
        b_cherche = QPushButton("Rechercher   Ctrl+K")
        b_cherche.setToolTip("Écran, barre, point, groupe ou projet")
        b_cherche.clicked.connect(self.chercher)
        bl.addWidget(b_cherche)
        bl.addSpacing(8)
        bl.addWidget(self.lib_etat)
        bl.addWidget(self.progression)
        bl.addWidget(self.b_arret)
        droite.addWidget(barre)
        droite.addWidget(self.pages, 1)

        for titre, ecrans in NAVIGATION:
            if titre:
                g = QLabel(titre)
                g.setObjectName("groupe")
                nl.addWidget(g)
            for nom, classe in ecrans:
                b = QPushButton(nom)
                b.setCheckable(True)
                p = classe(self)
                self.pages.addWidget(p)
                self.groupe.addButton(b)
                self.boutons[nom] = (b, p)
                b.clicked.connect(lambda _=False, n=nom: self.aller(n))
                nl.addWidget(b)
        nl.addStretch(1)
        hors = QLabel("Fonctionne sans Internet")
        hors.setObjectName("groupe")
        nl.addWidget(hors)
        h.addWidget(nav)
        h.addLayout(droite, 1)
        for i, nom in enumerate(list(self.boutons)[:9], 1):
            QShortcut(QKeySequence(f"Ctrl+{i}"), self, lambda n=nom: self.aller(n))
        QShortcut(QKeySequence("Ctrl+B"), self, self.basculer_menu)
        QShortcut(QKeySequence("Ctrl+K"), self, self.chercher)
        self._restaurer_disposition()
        dernier = noyau.parametre("dernier_projet", "")
        if any(p.id == dernier for p in noyau.projets.lister(archives=True)):
            self.ouvrir_projet(dernier, aller=False)
        self.aller("Tableau de bord")

    # -- espace de travail : chacun retrouve ses largeurs de volets et son menu

    def basculer_menu(self) -> None:
        self.nav.setVisible(not self.nav.isVisible())

    def chercher(self) -> None:
        if self.pages.isEnabled():
            Palette(self, entrees(self)).exec()

    def _volets(self):
        for nom, (_, p) in self.boutons.items():
            for i, s in enumerate(p.findChildren(QSplitter)):
                yield f"{nom}/{i}", s

    def _restaurer_disposition(self) -> None:
        self._plein = False
        try:
            d = json.loads(self.noyau.parametre("disposition", "") or "{}")
            for k, s in self._volets():
                t = d.get(k)
                if isinstance(t, list) and len(t) == s.count() and sum(t) > 0:
                    s.setSizes([int(x) for x in t])
            self.nav.setVisible(d.get("menu", True) is not False)
            if d.get("fenetre") and not d.get("plein"):
                self.resize(max(1024, int(d["fenetre"][0])), max(640, int(d["fenetre"][1])))
            self._plein = bool(d.get("plein"))
        except (ValueError, TypeError, KeyError):
            pass  # disposition illisible : celle d'origine convient

    def _garder_disposition(self) -> None:
        d = {k: s.sizes() for k, s in self._volets() if s.isVisible() or sum(s.sizes())}
        d |= {"menu": not self.nav.isHidden(), "fenetre": [self.width(), self.height()], "plein": self.isMaximized()}
        self.noyau.definir_parametre("disposition", json.dumps(d))

    def page(self, nom):
        return self.boutons[nom][1]

    def _quitter_page(self) -> None:
        """Laisse l'écran affiché enregistrer son travail en cours."""
        q = getattr(self.pages.currentWidget(), "quitter", None)
        if q:
            try:
                q()
            except Exception as e:  # noqa: BLE001
                erreur(self, e, "Enregistrement impossible")

    def aller(self, nom: str) -> None:
        self._quitter_page()
        b, p = self.boutons[nom]
        b.setChecked(True)
        self.pages.setCurrentWidget(p)
        try:
            p.rafraichir()
        except Exception as e:  # noqa: BLE001
            erreur(self, e, "Affichage impossible")

    def ouvrir_projet(self, pid: str | None, aller=True) -> None:
        self._quitter_page()
        self.projet_id = pid
        if pid:
            p = self.noyau.projets.obtenir(pid)
            self.lib_projet.setText(f"{p.reference} — {p.designation}"[:110])
            self.noyau.definir_parametre("dernier_projet", pid)
            if aller:
                self.aller("Structure")
        else:
            self.lib_projet.setText("Aucun projet ouvert")

    def lancer(self, texte: str, fn, fini, echec=None) -> None:
        """Travail long hors de l'interface, avec progression visible."""
        self.lib_etat.setText(texte)
        self.progression.setRange(0, 0)
        self.progression.setVisible(True)
        self.pages.setEnabled(False)
        occupe(True)

        def cloture():
            self.lib_etat.setText("")
            self.progression.setVisible(False)
            self.b_arret.setVisible(False)
            self.pages.setEnabled(True)
            occupe(False)

        def reussi(r):
            cloture()
            try:
                fini(r)
            except Exception as e:  # noqa: BLE001
                erreur(self, e)

        def rate(e):
            cloture()
            if isinstance(e, Interrompu):
                self.lib_etat.setText(f"{texte} : interrompu.")
                return
            (echec or (lambda x: erreur(self, x)))(e)

        def avance(i, n):
            self.progression.setRange(0, n)
            self.b_arret.setVisible(True)
            self.progression.setValue(i)

        self._tache = Tache(fn, reussi, rate, avance)
        self._tache.lancer()

    def interrompre(self):
        """Le travail s'arrête à sa prochaine étape."""
        self._tache.arret = True
        self.b_arret.setVisible(False)
        self.lib_etat.setText("Interruption…")

    def montrer_incidents(self):
        if self.noyau.messages_demarrage:
            information(self, "\n\n".join(self.noyau.messages_demarrage), "À vérifier au démarrage")

    def closeEvent(self, e):
        self._quitter_page()
        self._garder_disposition()
        self.noyau.fermer()
        super().closeEvent(e)
