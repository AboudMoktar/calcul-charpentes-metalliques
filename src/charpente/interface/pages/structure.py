"""Écran Structure : modélisation, charges, combinaisons, contrôles, analyse et lecture des résultats."""

from __future__ import annotations

import re
from html import escape

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QCheckBox, QDoubleSpinBox, QInputDialog, QLineEdit, QListWidget, QListWidgetItem, QMenu, QPlainTextEdit, QSpinBox, QSplitter, QTabWidget, QTextBrowser, QVBoxLayout, QWidget
from pydantic import ValidationError

from ...domaine.erreurs import DonneesInvalides, ErreurCharpente
from ...rapports.donnees import nombre_fr
from ...structure import climat, explication, generateurs, parties, selection, transformations
from ...structure.combinaisons import PSI, Reglages, categorie_probable, defaut_aplomb, reglages
from ...structure.modele import (APPUIS_USUELS, DDL, SAISIE, LIAISONS_USUELLES, NATURES_CAS, TYPES_COMBINAISON, FAMILLES, Appui, Barre, CasCharge,
                                 ChargeBarre, ChargePanneau, ChargePoint, Combinaison, DeplacementImpose, ModeleStructure, Panneau, Phase, Point)
from ...structure.panneaux import en_tournant
from ...structure.phases import absentes
from ...structure.phases import constats as constats_phases
from ...structure.resultats import EFFORTS
from ...structure.solveur import Instabilite
from ...structure.verification import section_du_catalogue
from ..composants import (Formulaire, Page, Tableau, bloc, bouton, confirmer, ecrire_nombre, information, libelle, ligne, lire_nombre, liste, recherche, tenter,
                          zone_texte)
from ..couleurs import MODES, par_champ, par_contrainte, par_etat, par_taux
from ..explorateur import Explorateur
from ..style import COULEURS_STATUT
from ..vue3d import DIAGRAMMES, DIAGRAMMES_PANNEAUX, ENVELOPPE, VUES, Vue3D, files_et_niveaux
from . import etages
from .elements import NATURES

ANNULATIONS = 100
SEUIL_FOND = 300_000  # tronçons × combinaisons : au-delà, les tableaux se préparent hors de l'interface


def _clair(e: ValidationError) -> str:
    noms = {"string_pattern_mismatch": "l'identifiant ne contient ni espace, ni virgule, ni point-virgule",
            "string_too_short": "une valeur obligatoire est vide", "finite_number": "nombre non valide"}
    return " ; ".join(dict.fromkeys(noms.get(x["type"], x["msg"].removeprefix("Value error, ")) for x in e.errors()))


def _nb(w: QLineEdit, nom: str, defaut: float | None = 0.0) -> float | None:
    v = lire_nombre(w.text(), nom)
    return defaut if v is None else v


def _etiquettes(f, c):
    """Désignation et origine d'une charge directe : ce qui la distingue d'une charge de surface au même endroit. Rend de quoi les lire."""
    lib = f.ajouter("Désignation", QLineEdit(c.libelle if c else ""))
    lib.setPlaceholderText("Cloison, équipement, garde-corps…")
    org = f.ajouter("Origine", QLineEdit(c.origine if c else ""))
    org.setPlaceholderText("Plan, fiche du fabricant, norme…")
    return lambda: {"libelle": lib.text().strip(), "origine": org.text().strip(), "source": SAISIE}


def _aide(w, texte: str):
    if isinstance(w, QLineEdit | QPlainTextEdit):
        w.setPlaceholderText("Facultatif")
    w.setToolTip(texte)
    return w


def lignes_resultats(r, progres=None) -> list[tuple[str, tuple]]:
    """(barre, (N min, N max, |Vy|, |Vz|, |Mt|, My min, My max, |Mz|, flèche z en mm ou None)) de toutes les barres, sans limite de nombre."""
    sources, els = r.sources("ELU") or r.cas_reels, r.sources("ELS")
    barres = list(r._t)
    env = r.enveloppes(sources, barres)
    fl = r.fleches_groupees(barres, els, progres)["fleche_z"] if els else None
    lignes = []
    for k, b in enumerate(barres):
        e = env[b]
        ab = lambda q, e=e: max(abs(e[q][0].valeur), abs(e[q][1].valeur))  # noqa: E731
        lignes.append((b, (*(round(x, 2) + 0.0 for x in (e["N"][0].valeur, e["N"][1].valeur, ab("Vy"), ab("Vz"), ab("Mt"), e["My"][0].valeur, e["My"][1].valeur, ab("Mz"))),
                           None if fl is None else round(abs(float(fl[k])) * 1000, 2))))
    return lignes


def html_barre(m, i, r, verif, contrainte=None) -> str:
    """Volet d'une barre : données, efforts déterminants avec leur combinaison, contrôles et leur justification. Uniquement des résultats du solveur et de la vérification."""
    b = m.barre(i)
    gris, h = "color:#4C6070", [f"<h3 style='margin:0'>{escape(b.id)}</h3><p style='margin:2px 0 8px 0;color:#4C6070'>{escape(' · '.join(x for x in (b.nature, b.groupe) if x))}</p>",
                                f"<p style='margin:0'>{escape(b.profil or 'Profilé à définir')}, {escape(b.materiau or 'matériau à définir')}<br>{escape(b.i)} → {escape(b.j)}, {nombre_fr(m.longueur(b), 5)} m</p>"]
    if r is None or i not in r._t:
        return "".join([*h, f"<p style='{gris}'>Pas de résultat à jour pour cette barre.</p>"])
    sources = r.sources("ELU") or r.cas_reels
    e = r.enveloppe(i, sources)
    lignes = []
    for k in EFFORTS:
        for x, sens in zip(e[k], ("min", "max"), strict=True):
            if abs(x.valeur) > 1e-6 and (sens == "max" or abs(x.valeur - e[k][1].valeur) > 1e-9):
                lignes.append(f"<tr><td>{k} {sens}</td><td align='right'><b>{nombre_fr(x.valeur, 3)}</b></td><td>&nbsp; <a href='combi:{escape(x.source)}:{k}'>{escape(x.source)}</a></td><td style='{gris}'>&nbsp; à {nombre_fr(x.x, 3)} m</td></tr>")
    h.append(f"<p style='margin:12px 0 3px 0'><b>Efforts déterminants{', ELU' if r.sources('ELU') else ''}</b><br><span style='{gris}'>kN et kN.m, combinaison, abscisse</span></p>" + (f"<table cellspacing='2' style='white-space:nowrap'>{''.join(lignes)}</table>" if lignes else "<p>Aucun effort.</p>"))
    if r.sources("ELS"):
        f = r.fleches(i, r.sources("ELS"))["fleche_z"]
        if f.source:
            h.append(f"<p style='margin:6px 0'>Flèche z : <b>{nombre_fr(abs(f.valeur) * 1000, 4)} mm</b> sous <a href='combi:{escape(f.source)}:u'>{escape(f.source)}</a></p>")
    if contrainte:
        h.append(f"<p style='margin:6px 0'>|N|/A + |My|/Wy + |Mz|/Wz : <b>{nombre_fr(contrainte[0], 4)} MPa</b> sous {escape(contrainte[1])}<br><span style='{gris}'>Section brute, sans flambement ni cisaillement.</span></p>")
    v = (verif or {}).get(i)
    if v is None:
        h.append(f"<p style='margin:12px 0 3px 0'><b>Contrôles EC3</b></p><p style='margin:0;{gris}'>Barre non vérifiée. <a href='ecran:Vérification EC3'>Ouvrir la vérification</a></p>")
        return "".join(h)
    h.append(f"<p style='margin:12px 0 3px 0'><b>Contrôles EC3 : <span style='color:{COULEURS_STATUT.get(v.etat, '#1D2A35')}'>{escape(v.etat)}</span></b></p>")
    if v.motif:
        h.append(f"<p>{escape(v.motif)}</p>")
    for c in sorted((c for c in v.controles if c.etat != "non_applicable"), key=lambda c: -(c.taux if c.taux is not None else 0 if c.remplie else 9))[:6]:
        h.append(f"<p style='margin:5px 0 0 0'><b>{nombre_fr(c.taux, 3) if c.taux is not None else 'Condition remplie' if c.remplie else 'Non vérifié'}{' partiel' if c.partiel else ''}</b> {escape(c.libelle)}<br><span style='{gris}'>{escape(c.article)}"
                 + (f", <a href='combi:{escape(c.source)}:'>{escape(c.source)}</a>" if c.source else "") + "</span></p>")
    h.append("<p style='margin-top:10px'><a href='ecran:Vérification EC3'>Justification complète</a></p>")
    return "".join(h)


def html_point(m, i, r, source) -> str:
    p = m.point(i)
    h = [f"<h3 style='margin:0'>{escape(i)}</h3><p>{nombre_fr(p.x)} ; {nombre_fr(p.y)} ; {nombre_fr(p.z)} m</p>"]
    if source and source in r.sources() and i in r.points:
        k = r.points.index(i)
        u, R = r.deplacement_noeuds(source)[k], r.reactions_noeuds(source)[k]
        h.append(f"<p><b>Déplacements, {escape(source)}</b><br>" + "<br>".join(f"{n} = {nombre_fr(float(v) * 1000, 4)} {q}" for n, v, q in zip(("ux", "uy", "uz", "θx", "θy", "θz"), u, ["mm"] * 3 + ["mrad"] * 3, strict=True)) + "</p>")
        if any(a.point == i for a in m.appuis):
            h.append("<p><b>Réactions</b><br>" + "<br>".join(f"{n} = {nombre_fr(float(v), 4)} {q}" for n, v, q in zip(("Rx", "Ry", "Rz", "Mx", "My", "Mz"), R, ["kN"] * 3 + ["kN.m"] * 3, strict=True)) + "</p>")
    return "".join(h)


class PageStructure(Page):
    titre = "Structure"
    soustitre = "Unités : m, kN, kN.m. Z vers le haut."
    exige_projet = True

    # ------------------------------------------------------------------ construction

    def construire(self):
        gen, menu = bouton("Générer     "), QMenu(self)
        for nom, a in (("Bâtiment à étages", self.gen_etages), ("Portiques", self.gen_portiques), ("Poutre continue", self.gen_poutre), ("Ferme à treillis", self.gen_ferme),
                       ("Répéter la sélection", self.repeter), ("Charge de surface sur la sélection", self.surface), ("Neige et vent", self.climat), ("Séisme", self.seisme), ("Phases de montage", self.phases)):
            menu.addAction(nom).triggered.connect(lambda _=False, a=a: a())
        gen.setMenu(menu)
        mod, menu2 = bouton("Transformer     "), QMenu(self)
        for nom, a in (("Déplacer", self.tr_deplacer), ("Tourner", self.tr_tourner), ("Copie symétrique", self.tr_symetrie), ("Copie tournante", self.tr_copie), ("Aligner des points", self.tr_aligner), (None, None),
                       ("Diviser une barre", self.tr_diviser), ("Couper une barre en un point", self.tr_couper), ("Réunir les points voisins", self.tr_fusion), (None, None),
                       ("Grouper", self.tr_grouper), ("Poser sur les barres porteuses", self.tr_poser), (None, None), ("Extraire la sélection dans un projet", self.extraire)):
            menu2.addAction(nom).triggered.connect(lambda _=False, a=a: a()) if nom else menu2.addSeparator()
        mod.setMenu(menu2)
        self.b_annuler = bouton("Annuler", self.annuler, aide="Ctrl+Z")
        self.b_refaire = bouton("Rétablir", self.refaire, aide="Ctrl+Y")
        for w in (self.b_annuler, self.b_refaire, gen, mod, bouton("Contrôler", self.controler),
                  bouton("Options", self.options, aide="Second ordre, défaut d'aplomb, charge critique, modes propres"),
                  bouton("Créer les éléments", self.elements, aide="Crée ou met à jour un élément du projet par barre"),
                  bouton("Analyser", self.analyser, "principal")):
            self.actions.addWidget(w)
        for seq, a in (("Ctrl+Z", self.annuler), ("Ctrl+Y", self.refaire), ("Delete", self.supprimer_selection)):
            QShortcut(QKeySequence(seq), self, a, context=Qt.ShortcutContext.WidgetWithChildrenShortcut)
        s = QSplitter(Qt.Orientation.Horizontal)
        s.setHandleWidth(12)
        s.setChildrenCollapsible(False)
        self.onglets = QTabWidget()
        self.onglets.setObjectName("serre")
        self.t: dict[str, Tableau] = {}
        for cle, nom, cols, etirer in (
                ("points", "Points", ["Point", "X (m)", "Y (m)", "Z (m)", "Appui"], 4),
                ("barres", "Barres", ["Barre", "De", "À", "L (m)", "Profilé", "Matériau", "Nature", "Liaisons"], 7),
                ("charges", "Charges", ["Cas", "Sur", "Genre", "Direction", "Valeur", "Désignation"], 4),
                ("cas", "Cas", ["Cas", "Nom", "Nature", "Poids propre"], 1),
                ("combinaisons", "Combinaisons", ["Nom", "Type", "Coefficients", "Origine"], 2),
                ("resultats", "Résultats", ["Barre", "N min", "N max", "|Vy|", "|Vz|", "|Mt|", "My min", "My max", "|Mz|", "f (mm)", "Taux", "Groupe"], 11)):
            t = Tableau(cols, multiple=cle in ("points", "barres", "charges"), etirer=etirer)
            w = QWidget()
            v = QVBoxLayout(w)
            v.setContentsMargins(0, 10, 0, 0)
            v.setSpacing(8)
            if cle in ("points", "barres", "charges", "resultats"):
                v.addLayout(self._filtres(cle, t))
            v.addWidget(t, 1)
            v.addLayout(self._boutons(cle))
            self.t[cle] = t
            self.onglets.addTab(w, nom)
        self.explorateur = Explorateur()
        self.explorateur.choisi.connect(self._depuis_explorateur)
        self.explorateur.ouvrir.connect(self.f.aller)
        self.onglets.addTab(self.explorateur, "Explorateur")
        self.t["panneaux"] = Tableau(["Panneau", "t (mm)", "σ (MPa)", "Sous", "u (mm)", "Matériau", "Coins", "Côtés tenus"], multiple=True, etirer=7)
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 10, 0, 0)
        v.setSpacing(8)
        v.addWidget(libelle("Tôles, voiles et planchers plans, reliés aux barres et aux points posés sur eux. Pour en créer un, choisissez ses quatre coins dans la vue (Ctrl). "
                            "σ : contrainte équivalente élastique. Le voilement et les attaches ne sont pas vérifiés.", "note"))
        v.addWidget(self.t["panneaux"], 1)
        v.addLayout(ligne(bouton("Ajouter", self.ajouter_panneau), bouton("Modifier", self.modifier_panneau), bouton("Charger", self.charger_panneaux), bouton("Supprimer", lambda: self.supprimer("panneaux"), "danger")))
        self.onglets.addTab(w, "Panneaux")
        self.t["panneaux"].choisi.connect(lambda i: (setattr(self.vue, "panneau_sel", i or ""), self.vue.update()))
        self.t["panneaux"].active.connect(lambda _: self.modifier_panneau())
        self.onglets.currentChanged.connect(lambda i: i == 6 and self._explorer())
        self.note_resultats = libelle("", "note")
        self.onglets.widget(5).layout().insertWidget(0, self.note_resultats)
        self.t["points"].choisi.connect(lambda _: self._depuis_tableau())
        self.t["barres"].choisi.connect(lambda _: self._depuis_tableau())
        self.t["cas"].choisi.connect(lambda i: (setattr(self.vue, "cas_visible", i or ""), self.vue.update()))
        self.t["resultats"].choisi.connect(lambda i: i and self._montrer_barre(i))
        self.t["resultats"].active.connect(lambda i: i and self.vue.ajuster([i]))
        for cle, a in (("points", self.modifier_point), ("barres", self.modifier_barres), ("cas", self.modifier_cas),
                       ("combinaisons", self.modifier_combinaison), ("charges", self.modifier_charge)):
            self.t[cle].active.connect(lambda _, a=a: a())
        s.addWidget(self.onglets)

        self.vue = Vue3D()
        self.vue.selection_changee.connect(self._depuis_vue)
        self.vue.double_clic.connect(lambda g, i: self.modifier_point(i) if g == "point" else self.modifier_barres([i]))
        self.vue.point_choisi.connect(self._dessiner)
        self.vue.menu_demande.connect(self._menu_vue)
        self.vue.vue_changee.connect(lambda n: self.c_vue.setCurrentIndex(self.c_vue.findData(n)))
        self.vue.filtre_change.connect(self._etat_filtre)
        self.vue.decrire = self._resume_barre
        self.c_vue = liste(list(VUES), "Face XZ")
        self.c_vue.activated.connect(lambda _: self.vue.definir_vue(self.c_vue.currentData()))
        self.k_dessin = QCheckBox("Dessiner")
        self.k_dessin.setToolTip("Cliquez un point de départ puis d'arrivée. Dans une vue à plat, un clic dans le vide crée un point sur la grille.")
        self.k_dessin.toggled.connect(self._mode_dessin)
        self.pas = QDoubleSpinBox()
        self.pas.setRange(0.01, 10)
        self.pas.setValue(0.5)
        self.pas.setSuffix(" m")
        self.pas.setToolTip("Pas d'accrochage du dessin")
        self.pas.valueChanged.connect(lambda v: setattr(self.vue, "pas", v))
        self.k_noms, self.k_sections = QCheckBox("Noms"), QCheckBox("Profilés")
        self.k_noms.setChecked(True)
        self.k_reperes = QCheckBox("Files et niveaux")
        self.k_reperes.setToolTip("Files au droit des appuis, niveaux au droit des barres horizontales, tirés du modèle")
        for k, a in ((self.k_noms, "noms"), (self.k_sections, "sections"), (self.k_reperes, "reperes")):
            k.toggled.connect(lambda v, a=a: (setattr(self.vue, a, v), self.vue.update()))
        self.c_source, self.c_diag, self.c_amp = liste([]), liste(list(DIAGRAMMES.items())), liste([("× 0,5", .5), ("× 1", 1.), ("× 2", 2.), ("× 4", 4.)], 1.)
        self.c_source.setMinimumWidth(140)
        for c in (self.c_source, self.c_diag, self.c_amp):
            c.currentIndexChanged.connect(lambda _: self._tracer())
        self.c_couleur = liste(list(MODES.items()))
        self.c_couleur.setToolTip("Couleur des barres. Une barre sans résultat reste grise.")
        self.c_couleur.currentIndexChanged.connect(lambda _: self._colorer())
        self.info = libelle("", "info")
        self.b_affichage, menu3 = bouton("Affichage     "), QMenu(self)
        for nom, a, touche in (("Isoler la sélection", self._isoler, "I"), ("Masquer la sélection", self._masquer, "H"), ("Tout montrer", self.vue.tout_montrer, "A"), (None, None, ""),
                               ("Sélectionner par groupe, niveau, profilé…", self.selectionner_par, "Ctrl+F"), ("Trancher le modèle…", self.trancher, ""), ("Isoler le niveau de la sélection", self._isoler_niveau, ""), (None, None, ""),
                               ("Enregistrer cette vue…", self.garder_vue, "")):
            menu3.addAction(f"{nom}\t{touche}" if touche else nom).triggered.connect(lambda _=False, a=a: a()) if nom else menu3.addSeparator()
        self.menu_vues = menu3.addMenu("Vues enregistrées")
        self.menu_vues.aboutToShow.connect(self._lister_vues)
        self.b_affichage.setMenu(menu3)
        self.menu_affichage = menu3
        self.b_detail = bouton("Détail", aide="Montrer ou cacher le volet de la barre choisie")
        self.b_detail.setCheckable(True)
        self.b_detail.setChecked(True)
        self.b_detail.toggled.connect(lambda v: self.detail.setVisible(v))
        self.detail = QTextBrowser()
        self.detail.setOpenLinks(False)
        self.detail.anchorClicked.connect(self._lien)
        self.detail.setMinimumWidth(255)
        QShortcut(QKeySequence("Ctrl+F"), self, self.selectionner_par, context=Qt.ShortcutContext.WidgetWithChildrenShortcut)
        volet = QSplitter(Qt.Orientation.Horizontal)
        volet.setHandleWidth(8)
        volet.setChildrenCollapsible(False)
        volet.addWidget(self.vue)
        volet.addWidget(self.detail)
        volet.setSizes([600, 285])
        volet.setStretchFactor(0, 1)
        f, v = bloc("", ligne(self.c_vue, bouton("Ajuster", self.vue.ajuster, aide="Touche F"), self.b_affichage, self.k_dessin, self.pas, None, self.b_detail, etirer_fin=False), volet,
                    ligne(self.k_noms, self.k_sections, self.k_reperes, None, self.c_couleur, etirer_fin=False), ligne(self.c_source, self.c_diag, self.c_amp), self.info)
        v.setStretch(1, 1)
        s.addWidget(f)
        s.setSizes([470, 760])
        self.corps_l.addWidget(s, 1)

        self.m, self._pid, self._avant, self._apres, self.sale = ModeleStructure(), None, [], [], False
        self._marque = None  # révision du projet que cet écran montre
        self.resultat = self._controles = self._lignes_de = self._lignes = None
        self.valeurs_couleur: dict[str, tuple[float, str]] = {}
        self.etat_texte = ""
        self.minuterie = QTimer(self)
        self.minuterie.setSingleShot(True)
        self.minuterie.setInterval(20000)
        self.minuterie.timeout.connect(self.quitter)

    def _boutons(self, cle):
        b = {"points": [("Ajouter", self.ajouter_point), ("Modifier", self.modifier_point), ("Appui", self.appui), ("Charger", self.charger_points), ("Tassement", self.tasser_points)],
             "barres": [("Ajouter", self.ajouter_barre), ("Modifier", self.modifier_barres), ("Charger", self.charger_barres)],
             "charges": [("Modifier", self.modifier_charge)], "cas": [("Ajouter", self.ajouter_cas), ("Modifier", self.modifier_cas)],
             "combinaisons": [("Générer EN 1990", self.generer_en1990), ("Composition", self.composition), ("Ajouter", self.ajouter_combinaison), ("Modifier", self.modifier_combinaison)], "resultats": []}[cle]
        w = [bouton(n, a) for n, a in b]
        if cle == "resultats":
            return ligne(bouton("Réactions d'appui", self.reactions), bouton("Hypothèses et qualité", self.qualite))
        return ligne(*w, bouton("Supprimer", lambda: self.supprimer(cle), "danger"))

    # ------------------------------------------------------------------ état, annulation, enregistrement

    def charger(self):
        ailleurs = self._pid == self.pid and self.n.structure.marque(self.pid) != self._marque  # version restaurée, sauvegarde reprise ou autre écran : l'ancien modèle ne doit pas être réenregistré par-dessus
        if self._pid != self.pid or ailleurs:
            perdu = self.m if ailleurs and self.sale else None
            if not ailleurs:
                self.quitter()
            self.minuterie.stop()
            self._marque = self.n.structure.marque(self.pid)
            self._pid, self._avant, self._apres, self.sale = self.pid, [perdu] if perdu else [], [], False
            self.m = self.n.structure.charger(self.pid)
            self.vue.alertes = set()
            self.vue.vue = "Face XZ" if self.m.type_analyse == "plan" else "3D"
            self.c_vue.setCurrentIndex(max(0, self.c_vue.findData(self.vue.vue)))
            self.vue._cadre()
            self._afficher(neuf=True)
            if perdu:
                information(self, "La structure a été changée ailleurs (autre écran, version reprise ou sauvegarde restaurée) pendant que vos dernières modifications n'étaient pas enregistrées. C'est l'autre état qui est affiché. « Annuler » remet le vôtre à sa place.")
        else:
            self._afficher()

    def quitter(self) -> None:
        """Enregistre le travail en cours : appelé en changeant d'écran, à la fermeture et 20 s après une modification."""
        self.minuterie.stop()
        if self._pid and self.sale:
            self.n.structure.enregistrer(self._pid, self.m)
            self.sale = False
            self._marque = self.n.structure.marque(self._pid)

    def changer(self, neuf: ModeleStructure) -> None:
        self._avant = [*self._avant[-ANNULATIONS + 1:], self.m]
        self._apres = []
        self._poser(neuf)

    def _poser(self, m):
        self.m, self.sale = m, True
        self.vue.alertes = set()
        self.minuterie.start()
        self._afficher()

    @tenter
    def annuler(self):
        if self._avant:
            self._apres.append(self.m)
            self._poser(self._avant.pop())

    @tenter
    def refaire(self):
        if self._apres:
            self._avant.append(self.m)
            self._poser(self._apres.pop())

    def copie(self) -> ModeleStructure:
        return self.m.model_copy(deep=True)

    def _afficher(self, neuf=False):
        m = self.m
        self.b_annuler.setEnabled(bool(self._avant))
        self.b_refaire.setEnabled(bool(self._apres))
        ap = {a.point: a for a in m.appuis}
        noms_ap = {tuple(v): k for k, v in APPUIS_USUELS.items()}
        self._bloque = True
        self.t["points"].remplir((p.id, [p.id, p.x, p.y, p.z, (ap[p.id].texte if ap[p.id].ressorts else noms_ap.get(tuple(ap[p.id].bloques), ap[p.id].texte)) if p.id in ap else "—"])
                                 for p in m.points)
        noms_l = {tuple(v): k for k, v in LIAISONS_USUELLES.items()}
        li = lambda r: noms_l.get(tuple(r), "libre " + "/".join(r))  # noqa: E731
        self.t["barres"].remplir((b.id, [b.id, b.i, b.j, round(m.longueur(b), 4), b.profil or "À définir", b.materiau or "À définir", b.nature,
                                         li(b.relache_i) + (f" – {li(b.relache_j)}" if b.relache_i != b.relache_j else "") + (", semi-rigide" if b.raideur_i or b.raideur_j else "")]) for b in m.barres)
        lignes = []
        for k, c in enumerate(m.charges_barres):
            v = nombre_fr(c.q1) + (f" à {nombre_fr(c.q2)}" if c.q2 is not None else "") + {"repartie": " kN/m", "ponctuelle": " kN", "moment": " kN.m", "thermique": " °C"}[c.genre]
            ou = f", à {nombre_fr(c.a)} m" if c.genre != "repartie" else f", de {nombre_fr(c.a)} m à {nombre_fr(c.b) + ' m' if c.b is not None else 'la fin'}" \
                if c.a or c.b is not None else ""
            lignes.append((("b", k), [c.cas, c.barre, {"repartie": "Répartie", "ponctuelle": "Ponctuelle", "moment": "Moment", "thermique": "Température"}[c.genre],
                                      f"{c.direction.upper() if c.repere != 'local' else c.direction} {({'global': 'global', 'local': 'local', 'projete': 'projeté'})[c.repere]}",
                                      v + ou]))
        for k, c in enumerate(m.charges_points):
            v = " ; ".join(f"{n} {nombre_fr(x)}" for n, x in zip(("Fx", "Fy", "Fz", "Mx", "My", "Mz"), c.vecteur, strict=True) if x)
            lignes.append((("p", k), [c.cas, c.point, "Sur un point", "global", v or "Nulle"]))
        for k, c in enumerate(m.deplacements_imposes):
            v = " ; ".join(f"{n} {nombre_fr(x)} {'mm' if n[0] == 'd' else 'mrad'}" for n, x in zip(DDL, c.vecteur, strict=True) if x)
            lignes.append((("d", k), [c.cas, c.point, "Déplacement d'appui", "global", v or "Nul"]))
        for s in m.surfaces:
            lignes += [(("f", s.id, k), [c.cas, s.id, "Surface de charge", ("Normale" if c.direction == "n" else c.direction.upper()) + (" projetée" if c.projete else ""), f"{nombre_fr(c.q)} kN/m², écran Chargements"]) for k, c in enumerate(s.charges)]
        for k, c in enumerate(m.charges_panneaux):
            lignes.append((("s", k), [c.cas, c.panneau, "Surface", ("Normale" if c.direction == "n" else c.direction.upper()) + (" projetée" if c.projete else ""), f"{nombre_fr(c.q)} kN/m²"]))
        surf = {s.id: s for s in m.surfaces}
        nom = {"b": lambda k: m.charges_barres[k[1]].libelle, "p": lambda k: m.charges_points[k[1]].libelle, "d": lambda k: "", "s": lambda k: m.charges_panneaux[k[1]].libelle, "f": lambda k: surf[k[1]].charges[k[2]].libelle}
        self.t["charges"].remplir((k, [*x, nom[k[0]](k)]) for k, x in lignes)
        self.t["cas"].remplir((c.id, [c.id, c.nom, c.nature, "Oui" if c.poids_propre else ""]) for c in m.cas)
        self.t["combinaisons"].remplir((c.id, [c.id, c.type, " + ".join(f"{nombre_fr(v)} {k}" for k, v in c.facteurs.items()), c.origine]) for c in m.combinaisons)
        self._bloque = False
        self.vue.definir(m, garder=not neuf)
        self._resultats()
        if self.onglets.currentIndex() == 6:
            self._explorer()

    def _explorer(self):
        """Arborescence à jour : modèle à l'écran, constats de contrôle, derniers résultats encore valables, révisions."""
        s, pid = self.n.structure, self._pid
        if not pid:
            return
        a_jour = not self.sale
        self.explorateur.remplir(self.m, s.controler(self.m) if self.m.barres else (), s.etat(pid) if a_jour else "à refaire, modèle modifié", s.verifications_connues(pid) if a_jour else None,
                                 s.assemblages_connus(pid) if a_jour else None, [(r.revision, f"{r.date:%d/%m/%Y %H:%M}", r.auteur) for r in s.revisions(pid)],
                                 s.bilan(pid) if a_jour and self.m.barres else None)

    def _depuis_explorateur(self, barres, points):
        self._bloque = True
        self.vue.choisir(barres, points)
        self._bloque = False
        self._detail()

    # ------------------------------------------------------------------ sélection

    def _depuis_tableau(self):
        if getattr(self, "_bloque", False):
            return
        self._bloque = True
        i = self.onglets.currentIndex()
        self.vue.choisir(self.t["barres"].cles() if i == 1 else (), self.t["points"].cles() if i == 0 else ())
        self._bloque = False
        self._detail()

    def _depuis_vue(self):
        if getattr(self, "_bloque", False):
            return
        self._bloque = True
        if self.vue.barres_sel:
            cible = "resultats" if self.onglets.currentIndex() == 5 else "barres"
            if self.onglets.currentIndex() != 6:
                self.onglets.setCurrentIndex(5 if cible == "resultats" else 1)
            self.t[cible].selectionner_tous(self.vue.barres_sel)
        elif self.vue.points_sel:
            self.onglets.setCurrentIndex(0)
            self.t["points"].selectionner_tous(self.vue.points_sel)
        self._bloque = False
        self._detail()

    def _montrer_barre(self, i):
        if not getattr(self, "_bloque", False):
            self._bloque = True
            self.vue.choisir([i])
            self._bloque = False
        self._detail()

    def _barres(self) -> list[str]:
        r = [b.id for b in self.m.barres if b.id in self.vue.barres_sel]
        if not r:
            raise DonneesInvalides("Choisissez d'abord une ou plusieurs barres, dans la vue (Ctrl pour en ajouter) ou dans le tableau.")
        return r

    def _points(self) -> list[str]:
        r = [p.id for p in self.m.points if p.id in self.vue.points_sel]
        if not r:
            raise DonneesInvalides("Choisissez d'abord un ou plusieurs points, dans la vue ou dans le tableau.")
        return r

    def _detail(self):
        sel = self.vue.barres_sel
        t = self.etat_texte
        if len(sel) > 1:
            t = f"{len(sel)} barre(s) choisie(s), {nombre_fr(sum(self.m.longueur(self.m.barre(i)) for i in sel), 5)} m"
        elif len(sel) == 1 and (r := self.resultat) and (i := next(iter(sel))) in r._t and (src := self.c_source.currentData()) and src not in r.formes:
            # efforts sous la combinaison affichée ; le volet, lui, donne ceux qui gouvernent
            e = r.enveloppe(i, r.sources(src.removeprefix(ENVELOPPE)) if src.startswith(ENVELOPPE) else [src])
            unite = lambda k: "kN.m" if k.startswith("M") else "kN"  # noqa: E731
            t = f"{i}, {self.c_source.currentText()} : " + (", ".join(f"{k} de {nombre_fr(a.valeur, 4)} à {nombre_fr(b.valeur, 4)} {unite(k)}" for k in EFFORTS for a, b in [e[k]] if max(abs(a.valeur), abs(b.valeur)) > 1e-6)
                                                             or "aucun effort")
        self.info.setText(t)
        if len(sel) == 1 and (b := next(iter(sel))) in self.vue._geo.rang:
            self.detail.setHtml(html_barre(self.m, b, self.resultat, self._verif(), self.valeurs_couleur.get(b)))
        elif len(self.vue.points_sel) == 1 and self.resultat:
            self.detail.setHtml(html_point(self.m, next(iter(self.vue.points_sel)), self.resultat, self.c_source.currentData()))
        else:
            self.detail.setHtml("<p style='color:#4C6070'>Choisissez une barre : ses efforts déterminants, leur combinaison et ses contrôles s'affichent ici.</p>"
                                "<p style='color:#4C6070'>Ctrl et glisser : sélection par cadre. Vers la droite, les barres entières ; vers la gauche, tout ce que le cadre touche.</p>"
                                "<p style='color:#4C6070'>Clic droit : isoler, masquer, sélectionner.</p>")

    def _verif(self) -> dict | None:
        """Contrôles EC3 déjà faits, seulement s'ils valent pour le modèle à l'écran."""
        return self._controles if self.resultat is not None else None

    def _resume_barre(self, i) -> str:
        v = (self._verif() or {}).get(i)
        if v is None:
            return ""
        return f"{v.etat}" + (f", taux {nombre_fr(v.taux, 3)}, {v.dominant.libelle.lower()} sous {v.dominant.source}" if v.taux is not None and v.dominant else "")

    def _lien(self, url):
        """Liens du volet : « combi:ELU5:My » montre cette combinaison et ce diagramme ; « ecran:Vérification EC3 » ouvre l'écran."""
        genre, _, suite = url.toString().partition(":")
        if genre == "ecran":
            i = next(iter(self.vue.barres_sel), None)
            self.f.aller(suite)
            p = self.f.page(suite)
            if i and hasattr(p, "t") and hasattr(p.t, "selectionner"):
                p.t.selectionner(i)
            return
        source, _, eff = suite.partition(":")
        if (k := self.c_source.findData(source)) >= 0:
            self.c_source.setCurrentIndex(k)
        if eff and (k := self.c_diag.findData(eff)) >= 0:
            self.c_diag.setCurrentIndex(k)

    # ------------------------------------------------------------------ affichage : filtres, tranches, vues, couleurs

    def _filtres(self, cle, t):
        if cle != "resultats":
            return ligne(recherche(t, "Filtrer ce tableau", 160))
        self.f_taux = QDoubleSpinBox()
        self.f_taux.setRange(0, 5)
        self.f_taux.setSingleStep(0.05)
        self.f_taux.setSpecialValueText("Tous les taux")
        self.f_taux.setPrefix("Taux ≥ ")
        self.f_taux.valueChanged.connect(lambda v: t.filtre.definir_bornes(10, v or None, None))
        return ligne(recherche(t, "Filtrer ce tableau", 160), self.f_taux, bouton("Montrer ces barres", self._montrer_filtrees, aide="Isole dans la vue les barres retenues par le filtre"))

    @tenter
    def _montrer_filtrees(self):
        t = self.t["resultats"]
        ids = [t.modele.cles[k] for k in t.filtre.ordre]
        if not ids:
            raise DonneesInvalides("Le filtre ne retient aucune barre.")
        self.vue.isoler(ids) if len(ids) < len(self.m.barres) else self.vue.tout_montrer()

    def _etat_filtre(self):
        n = int(self.vue.visibles().sum())
        self.b_affichage.setText("Affichage     " if n == len(self.vue._geo.barres) else f"Affichage : {n}     ")

    def _menu_vue(self, pos):
        self.menu_affichage.exec(pos)

    @tenter
    def _isoler(self):
        self.vue.isoler(self._barres())

    @tenter
    def _masquer(self):
        self.vue.masquer(self._barres())

    @tenter
    def _isoler_niveau(self):
        """Tranche horizontale autour du niveau de la barre choisie."""
        b = self.m.barre(self._barres()[0])
        z = max(self.m.point(b.i).z, self.m.point(b.j).z)
        self.vue.couper((2, z - 0.05, z + 0.05))

    @tenter
    def trancher(self):
        if not self.m.points:
            raise DonneesInvalides("Aucune géométrie.")
        X, Y, Z = files_et_niveaux(self.m)
        choix = [(f"File {n} (X = {nombre_fr(v)} m)", (0, v)) for n, v in X] + [(f"File {n} (Y = {nombre_fr(v)} m)", (1, v)) for n, v in Y] + [(f"Niveau {n}", (2, v)) for n, v in Z]

        def ok():
            axe = c_axe.currentData()
            lo, hi = _nb(de, "De", None), _nb(a_, "À", None)
            if lo is None or hi is None or hi < lo:
                raise DonneesInvalides("Indiquez une tranche : « à » doit être supérieur ou égal à « de ».")
            self.vue.couper((axe, lo, hi))
            self.vue.ajuster()

        f = self._former("Trancher le modèle", ok, action="Montrer", intro="Seules les barres qui passent dans la tranche restent affichées. Le modèle et le calcul ne changent pas.")
        rep = f.ajouter("Repère", liste([("Choisir une file ou un niveau", None), *choix]))
        c_axe = f.ajouter("Direction", liste([("X", 0), ("Y", 1), ("Z", 2)], 2))
        p = [[q.xyz[k] for q in self.m.points] for k in range(3)]
        de, a_ = f.ajouter("De (m)", QLineEdit(ecrire_nombre(min(p[2])))), f.ajouter("À (m)", QLineEdit(ecrire_nombre(max(p[2]))))

        def remplir():
            if (v := rep.currentData()) is not None:
                c_axe.setCurrentIndex(v[0])
                de.setText(ecrire_nombre(round(v[1] - 0.05, 4)))
                a_.setText(ecrire_nombre(round(v[1] + 0.05, 4)))

        rep.activated.connect(lambda _: remplir())
        f.exec()

    @tenter
    def selectionner_par(self):
        """Recherche rapide : identifiant, groupe, nature, profilé, matériau ou niveau."""
        if not self.m.barres:
            raise DonneesInvalides("Le modèle ne contient aucune barre.")
        P = {p.id: p.z for p in self.m.points}
        niveaux = {n: [b.id for b in self.m.barres if abs(P[b.i] - v) < 0.05 and abs(P[b.j] - v) < 0.05] for n, v in files_et_niveaux(self.m)[2]}

        def valeurs(champ):
            return sorted({getattr(b, champ) or "Non renseigné" for b in self.m.barres})

        def ok():
            t, c = texte.text().strip().casefold(), critere.currentData()
            r = [b.id for b in self.m.barres
                 if (not t or (b.id.casefold() == t if exact.isChecked() else t in b.id.casefold()))
                 and (c is None or (b.id in set(niveaux[c[1]]) if c[0] == "niveau" else (getattr(b, c[0]) or "Non renseigné") == c[1]))]
            if not r:
                raise DonneesInvalides("Aucune barre ne correspond.")
            self.vue.choisir({*self.vue.barres_sel, *r} if ajouter.isChecked() else r)
            self._depuis_vue()
            if len(r) < len(self.m.barres):
                self.vue.ajuster(r)

        f = self._former("Sélectionner des barres", ok, action="Sélectionner")
        texte = f.ajouter("Nom de barre", QLineEdit())
        texte.setPlaceholderText("Tout ou partie du nom")
        exact = f.ajouter("", QCheckBox("Nom exact"))
        noms = {"groupe": "Groupe", "nature": "Nature", "profil": "Profilé", "materiau": "Matériau"}
        critere = f.ajouter("Et", liste([("Toutes les barres", None), *((f"Niveau {n} ({len(v)})", ("niveau", n)) for n, v in niveaux.items() if v), *((f"{q} : {v}", (c, v)) for c, q in noms.items() for v in valeurs(c))]))
        ajouter = f.ajouter("", QCheckBox("Ajouter à la sélection en cours"))
        texte.setFocus()
        f.exec()

    def _cle_vues(self) -> str:
        return f"vues_{self._pid}"

    @tenter
    def garder_vue(self):
        nom, ok = QInputDialog.getText(self, "Enregistrer cette vue", "Nom de la vue : angle, zoom, barres isolées et tranche")
        if ok and nom.strip():
            v = {**self.n.parametre(self._cle_vues(), {}), nom.strip()[:60]: {**self.vue.etat_vue(), "couleur": self.c_couleur.currentData(), "diagramme": self.c_diag.currentData()}}
            self.n.definir_parametre(self._cle_vues(), v)

    def _lister_vues(self):
        self.menu_vues.clear()
        vues = self.n.parametre(self._cle_vues(), {}) if self._pid else {}
        if not vues:
            self.menu_vues.addAction("Aucune vue enregistrée").setEnabled(False)
        for nom, d in vues.items():
            self.menu_vues.addAction(nom).triggered.connect(lambda _=False, d=d: self.reprendre_vue(d))
        if vues:
            sup = self.menu_vues.addMenu("Supprimer")
            for nom in vues:
                sup.addAction(nom).triggered.connect(lambda _=False, n=nom: self.n.definir_parametre(self._cle_vues(), {k: v for k, v in self.n.parametre(self._cle_vues(), {}).items() if k != n}))

    def reprendre_vue(self, d: dict):
        self.vue.reprendre_vue(d)
        self.c_vue.setCurrentIndex(self.c_vue.findData(self.vue.vue))
        for c, k in ((self.c_couleur, "couleur"), (self.c_diag, "diagramme")):
            if (i := c.findData(d.get(k))) >= 0:
                c.setCurrentIndex(i)

    @tenter
    def _colorer(self):
        """Couleurs tirées des seuls résultats à jour. Sans résultat, la légende le dit et rien n'est coloré."""
        mode, m, self.valeurs_couleur = self.c_couleur.currentData(), self.m, {}
        if not mode or not m.barres:
            self.vue.colorer(None)
        elif mode in ("profil", "groupe", "nature", "materiau"):
            self.vue.colorer(*par_champ(m, mode))
        elif mode == "contrainte":
            if self.resultat is None:
                self.vue.colorer({}, "Contrainte : analyse à refaire")
            else:
                c, titre, legende, self.valeurs_couleur = par_contrainte(m, self.resultat, self.n.structure.catalogues(m)[0])
                self.vue.colorer(c, titre, legende)
        elif self._verif() is None:
            self.vue.colorer({}, "Barres non vérifiées : lancez l'écran « Vérification EC3 »")
        else:
            self.vue.colorer(*(par_taux if mode == "taux" else par_etat)(m, self._verif()))
        self._detail()

    # ------------------------------------------------------------------ saisie : outils

    def _former(self, titre, valider, **k) -> Formulaire:
        def ok():
            try:
                valider()
            except ValidationError as e:
                raise DonneesInvalides(_clair(e).capitalize() + ".") from None

        return Formulaire(self, titre, ok, **k)

    def _catalogue(self, f, nom, genre, courant=""):
        x = self.n.catalogues.lister(genre)
        v = [(f"{p.designation}" + (f"  ({p.famille})" if genre == "profil" else ""), p.cle) for p in x]
        return f.ajouter(nom, liste([("À définir", ""), *v], courant))

    def _angles(self, f, nom, courant):
        inv = {tuple(v): k for k, v in LIAISONS_USUELLES.items()}
        c = liste([(k, v) for k, v in LIAISONS_USUELLES.items()], None)
        if tuple(courant) not in inv:
            c.addItem("Libre " + "/".join(courant), list(courant))
        c.setCurrentIndex(next(i for i in range(c.count()) if tuple(c.itemData(i)) == tuple(courant)))
        return f.ajouter(nom, c)

    # ------------------------------------------------------------------ points et appuis

    def _point(self, p: Point | None):
        def ok():
            m = self.copie()
            c = {k: _nb(w, k.upper()) for k, w in xyz.items()}
            if p:
                m.renommer("point", p.id, nom.text().strip())
                q = m.point(nom.text().strip())
                for k, v in c.items():
                    setattr(q, k, v)
            else:
                m.points.append(Point(id=nom.text().strip(), **c))
                if [x.id for x in m.points].count(nom.text().strip()) > 1:
                    raise DonneesInvalides(f"« {nom.text().strip()} » existe déjà.")
            Point(id=nom.text().strip(), **c)
            self.changer(m)

        f = self._former(f"Point {p.id}" if p else "Nouveau point", ok)
        nom = f.ajouter("Nom *", QLineEdit(p.id if p else self.m.libre("N", "points")))
        xyz = {k: f.ajouter(f"{k.upper()} (m)", QLineEdit(ecrire_nombre(getattr(p, k)) if p else "0")) for k in "xyz"}
        f.exec()

    @tenter
    def ajouter_point(self):
        self._point(None)

    def modifier_point(self, i=None):
        i = i if isinstance(i, str) else self.t["points"].cle()
        if i:
            self._point(self.m.point(i))

    @tenter
    def appui(self):
        ids = self._points()
        actuel = next((a for a in self.m.appuis if a.point == ids[0]), None)

        def ok():
            m = self.copie()
            m.appuis = [a for a in m.appuis if a.point not in ids]
            b = [d for d, k in cases.items() if k.isChecked()]
            k_ = {d: v for d, w in raides.items() if (v := _nb(w, f"Raideur {d}"))}
            m.appuis += [Appui(point=i, bloques=b, ressorts=k_) for i in ids] if b or k_ else []
            self.changer(m)

        f = self._former("Appui en " + ", ".join(ids[:6]) + ("…" if len(ids) > 6 else ""), ok, intro="Cochez les mouvements bloqués, dans le repère global. Rien de coché : appui retiré.")
        usuel = f.ajouter("Appui usuel", liste([("Personnalisé", None), *APPUIS_USUELS.items()]))
        noms = {"dx": "Déplacement X", "dy": "Déplacement Y", "dz": "Déplacement Z", "rx": "Rotation autour de X", "ry": "Rotation autour de Y", "rz": "Rotation autour de Z"}
        cases = {d: f.ajouter("", QCheckBox(noms[d])) for d in DDL}
        for d, k in cases.items():
            k.setChecked(bool(actuel and d in actuel.bloques))
        raides = {d: f.ajouter(f"Raideur {d} ({'kN/m' if d[0] == 'd' else 'kN.m/rad'})", _aide(QLineEdit(ecrire_nombre(actuel.ressorts[d]) if actuel and d in actuel.ressorts else ""), "Appui élastique, si ce mouvement n'est pas bloqué")) for d in DDL}
        usuel.activated.connect(lambda _: usuel.currentData() and [k.setChecked(d in usuel.currentData()) for d, k in cases.items()])
        f.exec()

    # ------------------------------------------------------------------ panneaux

    def _panneau(self, points: list[str], p: Panneau | None = None):
        from ...structure.panneaux import defauts

        def ok():
            m = self.copie()
            x = Panneau(id=nom.text().strip(), points=points, epaisseur=_nb(ep, "Épaisseur", None) or 0, materiau=mat.currentData() or "", maille=_nb(maille, "Maille"), nature=nature.text().strip(),
                        appuis={k: w.currentData().split(",") for k, w in cotes.items() if w.currentData()})
            if faux := defauts(x, {q.id: q for q in m.points}):
                raise DonneesInvalides(faux[0])
            if p:
                m.renommer("panneau", p.id, x.id)
                m.panneaux = [x if y.id == x.id else y for y in m.panneaux]
            elif any(y.id == x.id for y in m.panneaux):
                raise DonneesInvalides(f"« {x.id} » existe déjà.")
            else:
                m.panneaux.append(x)
                m.type_analyse = "espace"
            self.changer(m)

        f = self._former(f"Panneau {p.id}" if p else "Nouveau panneau", ok, largeur=600, intro=f"Coins : {', '.join(points)}. Le panneau est relié à toutes les barres posées le long de ses bords et à tous les points posés sur lui.")
        nom = f.ajouter("Nom *", QLineEdit(p.id if p else self.m.libre("D", "panneaux")))
        ep = f.ajouter("Épaisseur (mm) *", QLineEdit(ecrire_nombre(p.epaisseur) if p else ""))
        mat = self._catalogue(f, "Matériau *", "materiau", p.materiau if p else next((b.materiau for b in self.m.barres if b.materiau), ""))
        maille = f.ajouter("Taille de maille (m)", _aide(QLineEdit(ecrire_nombre(p.maille) if p and p.maille else ""), "Vide : un huitième du plus grand côté. Divisez-la par deux et comparez : c'est le seul contrôle de la précision des contraintes."))
        nature = f.ajouter("Nature", _aide(QLineEdit(p.nature if p else ""), "Voile, plancher, diaphragme…"))
        choix = [("Libre ou porté par les barres", ""), ("Articulé au sol", "dx,dy,dz"), ("Encastré", ",".join(DDL)), ("Appui vertical seul", "dz")]
        cotes = {}
        for k in range(4):
            a = ",".join(p.appuis.get(str(k + 1), ())) if p else ""
            cotes[str(k + 1)] = f.ajouter(f"Côté {points[k]} – {points[(k + 1) % 4]}", liste([*choix, *([(a, a)] if a not in [v for _, v in choix] else [])], a))
        f.exec()

    @tenter
    def ajouter_panneau(self):
        ids = self._points()
        if len(ids) != 4:
            raise DonneesInvalides(f"Choisissez les quatre coins du panneau dans la vue, avec la touche Ctrl ({len(ids)} choisi(s)).")
        self._panneau(en_tournant(self.m, ids))

    @tenter
    def modifier_panneau(self):
        i = self.t["panneaux"].cle()
        if not i:
            raise DonneesInvalides("Choisissez un panneau dans le tableau.")
        p = next(x for x in self.m.panneaux if x.id == i)
        self._panneau(list(p.points), p)

    @tenter
    def charger_panneaux(self):
        ids = self.t["panneaux"].cles()
        if not ids:
            raise DonneesInvalides("Choisissez un ou plusieurs panneaux dans le tableau.")
        self._charge_panneau(ids)

    def _charge_panneau(self, ids, c: ChargePanneau | None = None, rang=None):
        cas = self._exiger_cas()

        def ok():
            q = _nb(val, "Valeur", None)
            if not q:
                raise DonneesInvalides("La valeur est obligatoire.")
            m = self.copie()
            neuves = [ChargePanneau(cas=kc.currentData(), panneau=i, direction=di.currentData(), q=q, projete=pr.isChecked(), **eti()) for i in ids]
            if rang is None:
                m.charges_panneaux += neuves
            else:
                m.charges_panneaux[rang] = neuves[0]
            self.changer(m)

        f = self._former("Charge sur " + ", ".join(ids[:5]) + ("…" if len(ids) > 5 else ""), ok, intro="Charge uniforme sur tout le panneau. Direction Z : vers le bas, la valeur est négative. Le poids propre vient du cas qui le demande.")
        kc = f.ajouter("Cas de charge", liste(cas, c.cas if c else cas[0][1]))
        di = f.ajouter("Direction", liste([("Z, verticale", "z"), ("X", "x"), ("Y", "y"), ("Normale au panneau (vent, pression)", "n")], c.direction if c else "z"))
        val = f.ajouter("Valeur (kN/m²) *", QLineEdit(ecrire_nombre(c.q) if c else ""))
        pr = f.ajouter("", QCheckBox("Rapportée à la surface projetée (neige)"))
        pr.setChecked(bool(c and c.projete))
        eti = _etiquettes(f, c)
        f.exec()

    # ------------------------------------------------------------------ barres

    @tenter
    def ajouter_barre(self):
        def ok():
            m = self.copie()
            b = Barre(id=nom.text().strip(), i=i.currentData(), j=j.currentData(), profil=profil.currentData(), materiau=mat.currentData(),
                      nature=nature.currentText().strip(), angle=_nb(angle, "Angle"), relache_i=li.currentData(), relache_j=lj.currentData())
            if b.i == b.j:
                raise DonneesInvalides("Choisissez deux points différents.")
            if any(x.id == b.id for x in m.barres):
                raise DonneesInvalides(f"« {b.id} » existe déjà.")
            m.barres.append(b)
            self.changer(m)

        if len(self.m.points) < 2:
            raise DonneesInvalides("Créez d'abord au moins deux points.")
        pts = [p.id for p in self.m.points]
        sel = [p for p in pts if p in self.vue.points_sel]
        d = self.m.barres[-1] if self.m.barres else None
        f = self._former("Nouvelle barre", ok)
        nom = f.ajouter("Nom *", QLineEdit(self.m.libre("B", "barres")))
        i = f.ajouter("Origine", liste(pts, sel[0] if sel else pts[0]))
        j = f.ajouter("Extrémité", liste(pts, sel[1] if len(sel) > 1 else pts[-1]))
        profil = self._catalogue(f, "Profilé", "profil", d.profil if d else "")
        mat = self._catalogue(f, "Matériau", "materiau", d.materiau if d else "")
        nature = f.ajouter("Nature", liste(NATURES, "", libre=True))
        angle = f.ajouter("Rotation de la section (°)", QLineEdit("0"))
        li, lj = self._angles(f, "Liaison à l'origine", []), self._angles(f, "Liaison à l'extrémité", [])
        f.exec()

    def modifier_barres(self, ids=None):
        try:
            ids = ids if isinstance(ids, list) else self._barres()
        except ErreurCharpente as e:
            information(self, str(e))
            return
        bs = [self.m.barre(i) for i in ids]
        b, seul = bs[0], len(bs) == 1

        def ok():
            m = self.copie()
            if seul:
                m.renommer("barre", b.id, nom.text().strip())
            for x in bs:
                y = m.barre(nom.text().strip() if seul else x.id)
                y.profil, y.materiau, y.angle = profil.currentData(), mat.currentData(), _nb(angle, "Angle")
                y.traction_seule = ts.isChecked()
                y.tension_pose = y.surlongueur = 0.0
                y.cable = ca.isChecked()
                pose, mou = _nb(tp, "Tension de pose"), _nb(sl, "Surlongueur")
                if not y.cable and (pose or mou):
                    raise DonneesInvalides("La tension de pose et la surlongueur ne concernent qu'un câble : cochez « Câble ».")
                if pose and mou:
                    raise DonneesInvalides("Un câble est posé tendu ou avec du mou, pas les deux : videz l'une des deux cases.")
                y.tension_pose, y.surlongueur = pose, mou
                if y.cable:
                    m.options.grands_deplacements, m.options.second_ordre = True, False
                y.decalage_y, y.decalage_z = _nb(dy, "Décalage y"), _nb(dz, "Décalage z")
                y.raideur_i, y.raideur_j = {}, {}
                y.relache_i, y.relache_j, y.nature = li.currentData(), lj.currentData(), nature.currentText().strip()
                y.raideur_i, y.raideur_j = ({k: v for k in ("My", "Mz") if (v := _nb(raides[bout, k], f"Raideur {k}"))} for bout in "ij")
                if seul:
                    y.i, y.j = i.currentData(), j.currentData()
                    if y.i == y.j:
                        raise DonneesInvalides("Choisissez deux points différents.")
            if seul:
                Barre.model_validate(m.barre(nom.text().strip()).model_dump())
            self.changer(m)

        f = self._former(f"Barre {b.id}" if seul else f"{len(bs)} barres", ok, intro="" if seul else "Ces valeurs seront appliquées à toutes les barres choisies.")
        if seul:
            nom = f.ajouter("Nom *", QLineEdit(b.id))
            pts = [p.id for p in self.m.points]
            i, j = f.ajouter("Origine", liste(pts, b.i)), f.ajouter("Extrémité", liste(pts, b.j))
        profil, mat = self._catalogue(f, "Profilé", "profil", b.profil), self._catalogue(f, "Matériau", "materiau", b.materiau)
        nature = f.ajouter("Nature", liste(NATURES, b.nature, libre=True))
        angle = f.ajouter("Rotation de la section (°)", QLineEdit(ecrire_nombre(b.angle)))
        li, lj = self._angles(f, "Liaison à l'origine", b.relache_i), self._angles(f, "Liaison à l'extrémité", b.relache_j)
        raides = {(bout, k): f.ajouter(f"Raideur {k}, {nom_} (kN.m/rad)", _aide(QLineEdit(ecrire_nombre(d[k]) if k in d else ""), "Assemblage semi-rigide : valeur à justifier, EN 1993-1-8, 6.3. Vide : liaison choisie ci-dessus"))
                  for bout, nom_, d in (("i", "origine", b.raideur_i), ("j", "extrémité", b.raideur_j)) for k in ("My", "Mz")}
        dy = f.ajouter("Décalage de l'axe, y local (mm)", QLineEdit(ecrire_nombre(b.decalage_y)))
        dz = f.ajouter("Décalage de l'axe, z local (mm)", QLineEdit(ecrire_nombre(b.decalage_z)))
        ts = f.ajouter("", QCheckBox("Travaille en traction seule (contreventement souple)"))
        ts.setChecked(b.traction_seule)
        ca = f.ajouter("", _aide(QCheckBox("Câble (ni flexion ni compression)"), "Demande l'analyse en grands déplacements, cochée d'office. La résistance du câble et de ses ancrages n'est pas vérifiée."))
        ca.setChecked(b.cable)
        tp = f.ajouter("Câble : tension de pose (kN)", _aide(QLineEdit(ecrire_nombre(b.tension_pose)), "Effort du câble posé, avant les charges, ses deux bouts tenus à leur place."))
        sl = f.ajouter("Câble : surlongueur (%)", _aide(QLineEdit(ecrire_nombre(b.surlongueur)), "Longueur à vide en plus de la distance entre les deux bouts : un câble qui pend."))
        f.exec()

    def _mode_dessin(self, actif):
        self.vue.dessin, self.vue.depart = actif, None
        if actif and self.vue.vue not in VUES:
            self.vue.definir_vue(self.c_vue.currentData())
        self.vue.update()

    def _dessiner(self, s):
        m, neuf = self.copie(), False
        if not isinstance(s, str):
            p = Point(id=m.libre("N", "points"), x=s[0], y=s[1], z=s[2])
            m.points.append(p)
            s, neuf = p.id, True
        d = self.vue.depart
        if d is None or d == s:
            self.vue.depart = s
            if neuf:
                self.changer(m)
            self.vue.depart = s
            self.vue.update()
            return
        if not any({b.i, b.j} == {d, s} for b in m.barres):
            x = m.barres[-1] if m.barres else None
            m.barres.append(Barre(id=m.libre("B", "barres"), i=d, j=s, profil=x.profil if x else "", materiau=x.materiau if x else ""))
            neuf = True
        if neuf:
            self.changer(m)
        self.vue.depart = s
        self.vue.update()

    # ------------------------------------------------------------------ transformations

    def _choix(self):
        if not (self.vue.barres_sel or self.vue.points_sel):
            raise DonneesInvalides("Choisissez d'abord des barres ou des points, dans la vue ou dans le tableau.")
        return dict(barres=set(self.vue.barres_sel), points=[p.id for p in self.m.points if p.id in self.vue.points_sel])

    def _transformer(self, titre, fn, champs, intro="", action="Appliquer"):
        """champs : (clé, libellé, valeur initiale ou liste). fn reçoit les valeurs lues et rend un modèle, ou un modèle et une précision."""
        def ok():
            v = {k: (w.currentData() if hasattr(w, "currentData") else w.text().strip() if isinstance(d, str) else _nb(w, n, None)) for (k, n, d), w in zip(champs, ws, strict=True)}
            r = fn(**v)
            self.changer(r[0] if isinstance(r, tuple) else r)

        f = self._former(titre, ok, action=action, intro=intro)
        ws = [f.ajouter(n, liste(d) if isinstance(d, list) else QLineEdit(d if isinstance(d, str) else ecrire_nombre(d))) for _, n, d in champs]
        f.exec()

    AXES = [("X", "x"), ("Y", "y"), ("Z", "z")]

    @tenter
    def tr_deplacer(self):
        c = self._choix()
        self._transformer("Déplacer", lambda x, y, z: transformations.deplacer(self.m, **c, dx=x or 0, dy=y or 0, dz=z or 0), [(k, f"Déplacement {k.upper()} (m)", 0.0) for k in "xyz"],
                          "Les barres reliées aux points déplacés suivent.")

    def _centre(self):
        ids = self._choix()
        pts = [self.m.point(p) for p in ids["points"]] or [self.m.point(p) for b in self.m.barres if b.id in ids["barres"] for p in (b.i, b.j)]
        return [("cx", "Centre X (m)", pts[0].x), ("cy", "Centre Y (m)", pts[0].y), ("cz", "Centre Z (m)", pts[0].z)]

    @tenter
    def tr_tourner(self):
        c = self._choix()
        self._transformer("Tourner", lambda axe, a, cx, cy, cz: transformations.tourner(self.m, **c, axe=axe, degres=a or 0, centre=(cx or 0, cy or 0, cz or 0)),
                          [("axe", "Autour de", [("Z", "z"), ("Y", "y"), ("X", "x")]), ("a", "Angle (°)", 90.0), *self._centre()], "Les charges gardent leur direction globale.")

    @tenter
    def tr_symetrie(self):
        ids = self._barres()
        x = max(self.m.point(p).x for i in ids for p in (self.m.barre(i).i, self.m.barre(i).j))
        self._transformer("Copie symétrique", lambda axe, pos: transformations.symetrie(self.m, ids, axe, pos or 0), [("axe", "Plan perpendiculaire à", self.AXES), ("pos", "Position du plan (m)", x)],
                          "Copie aussi appuis, charges et assemblages. Le sens des charges n'est pas inversé : contrôlez-les.", "Copier")

    @tenter
    def tr_copie(self):
        ids = self._barres()
        self._transformer("Copie tournante", lambda axe, a, n, cx, cy, cz: transformations.copie_tournante(self.m, ids, axe, a or 0, (cx or 0, cy or 0, cz or 0), int(n or 1)),
                          [("axe", "Autour de", [("Z", "z"), ("Y", "y"), ("X", "x")]), ("a", "Angle entre copies (°)", 90.0), ("n", "Nombre de copies", 3.0), *self._centre()], "", "Copier")

    @tenter
    def tr_aligner(self):
        ids = self._points()
        self._transformer("Aligner des points", lambda axe, v: transformations.aligner(self.m, ids, axe, v), [("axe", "Même coordonnée", self.AXES), ("v", f"Valeur (m), vide : celle de {ids[0]}", None)])

    @tenter
    def tr_diviser(self):
        i = self._barres()[0]

        def f(n, d):
            ds = [lire_nombre(x, "Distance") for x in d.split(";") if x.strip()]
            return transformations.diviser(self.m, i, int(n or 0), ds or None)

        self._transformer(f"Diviser {i}", f, [("n", "Parts égales", 2.0), ("d", "Ou distances depuis l'origine (m), séparées par ;", "")], "Pose des points sur la barre, qui reste d'une seule pièce.")

    @tenter
    def tr_couper(self):
        i = self._barres()[0]
        b = self.m.barre(i)
        sur = []
        for p in self.m.points:
            if p.id not in (b.i, b.j):
                try:
                    transformations.couper(self.m, i, p.id)
                    sur.append(p.id)
                except DonneesInvalides:
                    pass
        if not sur:
            raise DonneesInvalides(f"Aucun point entre les deux bouts de {i}. Posez-en un avec « Diviser une barre ».")
        self._transformer(f"Couper {i}", lambda p: transformations.couper(self.m, i, p), [("p", "Au point", sur)], "Deux pièces encastrées l'une à l'autre. Leurs maintiens latéraux sont à redéfinir.", "Couper")

    @tenter
    def tr_fusion(self):
        self._transformer("Réunir les points voisins", lambda t: transformations.fusionner_points(self.m, (t or 0) / 1000), [("t", "Écart maximal (mm)", 5.0)])

    @tenter
    def tr_grouper(self):
        ids = self._barres()
        self._transformer("Grouper", lambda nom: transformations.grouper(self.m, set(ids), nom), [("nom", "Nom du groupe, vide : retirer du groupe", self.m.barre(ids[0]).groupe)],
                          "Un groupe sert à choisir des barres ensemble et à leur imposer un même profilé dans l'optimisation.")

    @tenter
    def tr_poser(self):
        ids = self._barres()
        cat = self.n.structure.catalogues(self.m)[0]
        s = {}
        for c, x in cat.items():
            try:
                s[c] = section_du_catalogue(c, x)
            except ErreurCharpente:
                pass
        m, n = transformations.poser(self.m, ids, s)
        self.changer(m)
        information(self, f"{n} barre(s) décalée(s) au-dessus de leur support. L'analyse n'en tient compte que si l'option « barres décalées » est cochée.")

    # ------------------------------------------------------------------ suppression

    @tenter
    def supprimer_selection(self):
        if self.vue.barres_sel or self.vue.points_sel:
            m = self.copie()
            for b in self.vue.barres_sel:
                m.supprimer_barre(b)
            for p in self.vue.points_sel:
                m.supprimer_point(p)
            self.changer(m)

    def supprimer(self, cle):
        ids = self.t[cle].cles()
        if not ids:
            return
        m = self.copie()
        if cle == "points":
            liees = {b.id for b in m.barres if b.i in ids or b.j in ids}
            liees |= {p.id for p in m.panneaux if set(p.points) & set(ids)}
            if liees and not confirmer(self, f"{len(liees)} barre(s) ou panneau(x) relié(s) à ces points seront aussi supprimés.", "Supprimer", danger=True):
                return
            for i in ids:
                m.supprimer_point(i)
        elif cle == "barres":
            for i in ids:
                m.supprimer_barre(i)
        elif cle == "cas":
            if not confirmer(self, f"Supprimer le cas {ids[0]}, ses charges et ses coefficients dans les combinaisons ?", "Supprimer", danger=True):
                return
            m.supprimer_cas(ids[0])
        elif cle == "panneaux":
            for i in ids:
                m.supprimer_panneau(i)
        elif cle == "combinaisons":
            m.combinaisons = [c for c in m.combinaisons if c.id not in ids]
        else:
            m.charges_barres = [c for k, c in enumerate(m.charges_barres) if ("b", k) not in ids]
            m.charges_points = [c for k, c in enumerate(m.charges_points) if ("p", k) not in ids]
            m.charges_panneaux = [c for k, c in enumerate(m.charges_panneaux) if ("s", k) not in ids]
            for s in m.surfaces:
                s.charges = [c for k, c in enumerate(s.charges) if ("f", s.id, k) not in ids]
            m.deplacements_imposes = [c for k, c in enumerate(m.deplacements_imposes) if ("d", k) not in ids]
        self.changer(m)

    # ------------------------------------------------------------------ charges, cas, combinaisons

    def _exiger_cas(self):
        if not self.m.cas:
            raise DonneesInvalides("Créez d'abord un cas de charge (onglet Cas).")
        return [(f"{c.id} {c.nom}".strip(), c.id) for c in self.m.cas]

    def _charge_barre(self, ids, c: ChargeBarre | None = None, rang=None):
        cas = self._exiger_cas()

        def ok():
            m = self.copie()
            r = g.currentData() == "repartie"
            d = dict(cas=kc.currentData(), genre=g.currentData(), repere=rep.currentData(), direction=di.currentData(), q1=_nb(q1, "Valeur", None),
                     q2=_nb(q2, "Valeur à la fin", None) if r else None, a=_nb(a, "Début"), b=_nb(b, "Fin", None) if r else None)
            if d["q1"] is None:
                raise DonneesInvalides("La valeur est obligatoire.")
            for i in ids:
                lg = m.longueur(m.barre(i))
                if d["a"] > lg + 1e-3 or (d["b"] or 0) > lg + 1e-3:
                    raise DonneesInvalides(f"{i} ne mesure que {nombre_fr(lg, 5)} m.")
            neuves = [ChargeBarre(barre=i, **d, **eti()) for i in ids]
            if rang is None:
                m.charges_barres += neuves
            else:
                m.charges_barres[rang] = neuves[0]
            self.changer(m)

        f = self._former("Charge sur " + ", ".join(ids[:5]) + ("…" if len(ids) > 5 else ""), ok, intro="Direction Z global : une charge vers le bas est négative.")
        kc = f.ajouter("Cas de charge", liste(cas, c.cas if c else cas[0][1]))
        g = f.ajouter("Genre", liste([("Répartie (kN/m)", "repartie"), ("Ponctuelle (kN)", "ponctuelle"), ("Moment (kN.m)", "moment"), ("Température (°C)", "thermique")], c.genre if c else "repartie"))
        rep = f.ajouter("Repère", liste([("Global", "global"), ("Global, sur la longueur projetée (neige)", "projete"), ("Local de la barre (pression)", "local")],
                                        c.repere if c else "global"))
        di = f.ajouter("Direction", liste([("X", "x"), ("Y", "y"), ("Z", "z")], c.direction if c else "z"))
        q1 = f.ajouter("Valeur *", QLineEdit(ecrire_nombre(c.q1) if c else ""))
        q2 = f.ajouter("Valeur à la fin", QLineEdit(ecrire_nombre(c.q2) if c else ""))
        q2.setPlaceholderText("Vide : charge constante")
        a = f.ajouter("Début ou position (m)", QLineEdit(ecrire_nombre(c.a) if c else "0"))
        b = f.ajouter("Fin (m)", QLineEdit(ecrire_nombre(c.b) if c else ""))
        b.setPlaceholderText("Vide : jusqu'au bout")
        maj = lambda *_: [f.form.setRowVisible(w, g.currentData() == "repartie") for w in (q2, b)]  # noqa: E731
        g.currentIndexChanged.connect(maj)
        maj()
        eti = _etiquettes(f, c)
        f.exec()

    def _charge_point(self, ids, c: ChargePoint | None = None, rang=None):
        cas = self._exiger_cas()

        def ok():
            m = self.copie()
            v = {k: _nb(w, k) for k, w in w6.items()}
            if not any(v.values()):
                raise DonneesInvalides("Indiquez au moins une force ou un moment.")
            neuves = [ChargePoint(cas=kc.currentData(), point=i, **v, **eti()) for i in ids]
            if rang is None:
                m.charges_points += neuves
            else:
                m.charges_points[rang] = neuves[0]
            self.changer(m)

        f = self._former("Charge en " + ", ".join(ids[:5]) + ("…" if len(ids) > 5 else ""), ok, intro="Repère global. Vers le bas : Fz négatif.")
        kc = f.ajouter("Cas de charge", liste(cas, c.cas if c else cas[0][1]))
        w6 = {k: f.ajouter(f"{k.capitalize()} ({'kN' if k[0] == 'f' else 'kN.m'})", QLineEdit(ecrire_nombre(getattr(c, k)) if c else ""))
              for k in ("fx", "fy", "fz", "mx", "my", "mz")}
        eti = _etiquettes(f, c)
        f.exec()

    @tenter
    def charger_barres(self):
        self._charge_barre(self._barres())

    @tenter
    def charger_points(self):
        self._charge_point(self._points())

    def _tassement(self, ids, c: DeplacementImpose | None = None, rang=None):
        cas = self._exiger_cas()

        def ok():
            m = self.copie()
            v = {k: _nb(w, k) for k, w in w6.items()}
            if not any(v.values()):
                raise DonneesInvalides("Indiquez au moins un déplacement ou une rotation.")
            neufs = [DeplacementImpose(cas=kc.currentData(), point=i, **v) for i in ids]
            if rang is None:
                m.deplacements_imposes += neufs
            else:
                m.deplacements_imposes[rang] = neufs[0]
            self.changer(m)

        f = self._former("Déplacement d'appui en " + ", ".join(ids[:5]) + ("…" if len(ids) > 5 else ""), ok, intro="Tassement différentiel, sur un mouvement bloqué par l'appui. Repère global ; vers le bas : dz négatif.")
        kc = f.ajouter("Cas de charge", liste(cas, c.cas if c else cas[0][1]))
        w6 = {k: f.ajouter(f"{k} ({'mm' if k[0] == 'd' else 'mrad'})", QLineEdit(ecrire_nombre(getattr(c, k)) if c else "")) for k in DDL}
        f.exec()

    @tenter
    def tasser_points(self):
        self._tassement(self._points())

    @tenter
    def modifier_charge(self):
        k = self.t["charges"].cle()
        if k and k[0] == "f":
            self.f.aller("Chargements")
        elif k and k[0] == "b":
            c = self.m.charges_barres[k[1]]
            self._charge_barre([c.barre], c, k[1])
        elif k and k[0] == "d":
            c = self.m.deplacements_imposes[k[1]]
            self._tassement([c.point], c, k[1])
        elif k and k[0] == "s":
            c = self.m.charges_panneaux[k[1]]
            self._charge_panneau([c.panneau], c, k[1])
        elif k:
            c = self.m.charges_points[k[1]]
            self._charge_point([c.point], c, k[1])

    def _cas(self, c: CasCharge | None):
        def ok():
            m = self.copie()
            ident = code.text().strip()
            x = CasCharge(id=ident, nom=nom.text().strip(), nature=nature.currentData(), poids_propre=pp.isChecked(), origine=origine.text().strip(), categorie=cat.currentData(), groupe=gr.currentData() or "", avec=av.currentData() or "", famille=fam.currentData() or "", genere=c.genere if c else "", source_distincte=dist.isChecked() and nature.currentData() == "Permanente")
            if c:
                m.renommer("cas", c.id, ident)
                m.cas = [x if y.id == ident else y for y in m.cas]
            elif any(y.id == ident for y in m.cas):
                raise DonneesInvalides(f"« {ident} » existe déjà.")
            else:
                m.cas.append(x)
            self.changer(m)

        f = self._former(f"Cas {c.id}" if c else "Nouveau cas de charge", ok)
        code = f.ajouter("Code *", QLineEdit(c.id if c else ""))
        code.setPlaceholderText("Court : G, Q, S, W1")
        nom = f.ajouter("Nom", QLineEdit(c.nom if c else ""))
        nature = f.ajouter("Nature", liste(NATURES_CAS, c.nature if c else "Permanente"))
        cat = f.ajouter("Catégorie EN 1990", liste([("Non précisée", ""), *((k, k) for k in PSI)], c.categorie if c else ""))
        pp = f.ajouter("", QCheckBox("Ajouter le poids propre des barres"))
        pp.setChecked(bool(c and c.poids_propre))
        origine = f.ajouter("Origine des valeurs", QLineEdit(c.origine if c else ""))
        gr = f.ajouter("Groupe de charges", _aide(liste([("Règle habituelle de sa nature", ""), *((g.nom, g.nom) for g in self.m.groupes_charges)], c.groupe if c else ""), "Les groupes se créent dans l'écran Chargements."))
        fam = f.ajouter("Origine, si permanente", liste([("Non classée", ""), *((x, x) for x in FAMILLES)], c.famille if c else ""))
        fam.setToolTip("Sert au tableau des charges permanentes par origine, dans la descente de charges.")
        dist = f.ajouter("", QCheckBox("Origine distincte du poids de l'ouvrage : favorable ou défavorable à part"))
        dist.setToolTip("EN 1990, tableau A1.2(B), note 3 : les permanentes d'une même origine prennent toutes le même coefficient. Cochée, cette origine prend à son tour le coefficient contraire des autres.")
        dist.setChecked(bool(c and c.source_distincte))
        av = f.ajouter("N'existe qu'avec", _aide(liste([("Indépendant", ""), *((x.id, x.id) for x in self.m.cas if x.nature not in ("Permanente", "Accidentelle") and x is not c)], c.avec if c else ""),
                                                 "Freinage d'un pont, poussée d'un liquide : ce cas n'est combiné qu'en présence de l'autre."))
        f.exec()

    @tenter
    def ajouter_cas(self):
        self._cas(None)

    @tenter
    def modifier_cas(self):
        if self.t["cas"].cle():
            self._cas(next(c for c in self.m.cas if c.id == self.t["cas"].cle()))

    def _combinaison(self, c: Combinaison | None):
        self._exiger_cas()

        def ok():
            m = self.copie()
            fact = {k: v for k, w in coef.items() if (v := _nb(w, f"Coefficient de {k}", None))}
            if not fact:
                raise DonneesInvalides("Indiquez au moins un coefficient non nul.")
            if not origine.text().strip():
                raise DonneesInvalides("L'origine des coefficients est obligatoire (norme, article, édition).")
            x = Combinaison(id=code.text().strip(), nom=nom.text().strip(), type=typ.currentData(), facteurs=fact, origine=origine.text().strip())
            if x.id in {y.id for y in m.cas} or any(y.id == x.id and (c is None or y.id != c.id) for y in m.combinaisons):
                raise DonneesInvalides(f"« {x.id} » est déjà utilisé par un cas ou une combinaison.")
            m.combinaisons = [x if c and y.id == c.id else y for y in m.combinaisons] + ([] if c else [x])
            self.changer(m)

        f = self._former(f"Combinaison {c.id}" if c else "Nouvelle combinaison", ok,
                         intro="Le logiciel ne propose aucun coefficient : reprenez ceux de la norme et de l'édition retenues dans le projet.")
        code = f.ajouter("Code *", QLineEdit(c.id if c else self.m.libre("ELU", "combinaisons")))
        nom = f.ajouter("Nom", QLineEdit(c.nom if c else ""))
        typ = f.ajouter("Type", liste(TYPES_COMBINAISON, c.type if c else "ELU"))
        if not c:
            typ.currentIndexChanged.connect(lambda _: code.setText(self.m.libre(typ.currentData() if typ.currentData() != "Autre" else "C", "combinaisons")))
        coef = {x.id: f.ajouter(f"Coefficient de {x.id}", QLineEdit(ecrire_nombre(c.facteurs.get(x.id)) if c else "")) for x in self.m.cas}
        origine = f.ajouter("Origine *", QLineEdit(c.origine if c else (self.m.combinaisons[-1].origine if self.m.combinaisons else "")))
        origine.setPlaceholderText("Norme, article, édition")
        f.exec()

    @tenter
    def ajouter_combinaison(self):
        self._combinaison(None)

    @tenter
    def composition(self):
        """Pourquoi chaque charge est dans la combinaison choisie, avec quel coefficient, et pourquoi les autres n'y sont pas."""
        c = next((c for c in self.m.combinaisons if c.id == self.t["combinaisons"].cle()), None)
        if c is None:
            raise DonneesInvalides("Choisissez une combinaison dans le tableau.")
        f = Formulaire(self, f"Combinaison {c.id}", lambda: None, "Fermer", 900, f"{c.nom or 'Sans nom'}. {c.origine}")
        t = Tableau(["Cas", "Nom", "Rôle", "Coefficient", "D'où il vient", "Pourquoi"], etirer=5)
        termes = [*explication.expliquer(self.m, c), *explication.absents(self.m, c)]
        t.remplir((x.cas, [x.cas, x.nom, x.role.capitalize(), nombre_fr(x.coefficient) if x.role != "absente" else "—", x.decomposition, x.raison]) for x in termes)
        t.setMinimumHeight(min(520, 80 + 30 * len(termes)))
        f.form.addRow(t)
        detail = libelle("", "info")
        f.form.addRow(detail)
        t.choisi.connect(lambda k: detail.setText(next((f"{x.cas} : {x.raison}" for x in termes if x.cas == k), "")))
        f.exec()

    @tenter
    def modifier_combinaison(self):
        if self.t["combinaisons"].cle():
            self._combinaison(next(c for c in self.m.combinaisons if c.id == self.t["combinaisons"].cle()))

    # ------------------------------------------------------------------ générateurs

    def _generer(self, titre, fabriquer, intro=""):
        f = self._former(titre, lambda: (self.changer(fabriquer()), setattr(self, "_neuf", True)), action="Générer", intro=intro)
        self._neuf = False
        return f

    def _apres_generation(self, f):
        if f.exec() and self._neuf:
            v = "3D" if self.m.type_analyse == "espace" else "Face XZ"
            self.c_vue.setCurrentIndex(self.c_vue.findData(v))
            self.vue.definir_vue(v)

    def _espace(self):
        """Décalage proposé pour ne pas superposer une nouvelle structure à l'existante."""
        return max((p.x for p in self.m.points), default=-2.0) + 2.0

    @tenter
    def gen_portiques(self):
        f = self._generer("Portiques", lambda: generateurs.portiques(
            self.m, _nb(l, "Portée"), _nb(h, "Hauteur"), _nb(fa, "Faîtage"), po.currentData(), tr.currentData(), ma.currentData(), pied.currentData(),
            nb.value(), _nb(en, "Entraxe"), pa.currentData(), np_.value(), _nb(x0, "Position X")), "Deux versants. Pour une traverse horizontale, faîtage = hauteur des poteaux.")
        l, h = f.ajouter("Portée (m)", QLineEdit("12")), f.ajouter("Hauteur des poteaux (m)", QLineEdit("5"))
        fa = f.ajouter("Hauteur au faîtage (m)", QLineEdit("6"))
        po, tr = self._catalogue(f, "Profilé des poteaux", "profil"), self._catalogue(f, "Profilé des traverses", "profil")
        ma = self._catalogue(f, "Matériau", "materiau")
        pied = f.ajouter("Pieds de poteaux", liste(["Articulation", "Encastrement", "Articulation, torsion bloquée"], "Articulation"))
        nb = f.ajouter("Nombre de portiques", QSpinBox())
        nb.setRange(1, 200)
        en = f.ajouter("Entraxe selon Y (m)", QLineEdit("6"))
        pa = self._catalogue(f, "Profilé des pannes", "profil")
        np_ = f.ajouter("Pannes par versant", QSpinBox())
        np_.setRange(0, 40)
        np_.setValue(4)
        x0 = f.ajouter("Position X de départ (m)", QLineEdit(ecrire_nombre(self._espace())))
        maj = lambda *_: [f.form.setRowVisible(w, nb.value() > 1) for w in (en, pa, np_)]  # noqa: E731
        nb.valueChanged.connect(maj)
        maj()
        self._apres_generation(f)

    @tenter
    def gen_etages(self):
        etages.ouvrir(self)

    @tenter
    def gen_poutre(self):
        f = self._generer("Poutre continue", lambda: generateurs.poutre_continue(
            self.m, [lire_nombre(x, "Travée") for x in tr.text().split(";") if x.strip()], pr.currentData(), ma.currentData(), _nb(x0, "Position X")))
        tr = f.ajouter("Travées (m)", QLineEdit("6 ; 6"))
        tr.setToolTip("Séparées par un point-virgule")
        pr, ma = self._catalogue(f, "Profilé", "profil"), self._catalogue(f, "Matériau", "materiau")
        x0 = f.ajouter("Position X de départ (m)", QLineEdit(ecrire_nombre(self._espace())))
        self._apres_generation(f)

    @tenter
    def gen_ferme(self):
        f = self._generer("Ferme à treillis", lambda: generateurs.ferme(
            self.m, _nb(l, "Portée"), _nb(h, "Hauteur"), n.value(), g.currentData(), me.currentData(), am.currentData(), ma.currentData(), _nb(x0, "Position X")),
            "Membrures parallèles continues, montants et diagonales articulés.")
        l, h = f.ajouter("Portée (m)", QLineEdit("18")), f.ajouter("Hauteur (m)", QLineEdit("1,5"))
        n = f.ajouter("Panneaux", QSpinBox())
        n.setRange(2, 60)
        n.setSingleStep(2)
        n.setValue(8)
        g = f.ajouter("Type", liste(["Pratt", "Howe", "Warren"], "Pratt"))
        me, am = self._catalogue(f, "Profilé des membrures", "profil"), self._catalogue(f, "Profilé de l'âme", "profil")
        ma = self._catalogue(f, "Matériau", "materiau")
        x0 = f.ajouter("Position X de départ (m)", QLineEdit(ecrire_nombre(self._espace())))
        self._apres_generation(f)

    @tenter
    def repeter(self):
        ids = self._barres()
        f = self._generer("Répéter la sélection", lambda: generateurs.repeter(self.m, ids, *(_nb(w, k) for k, w in d.items()), n.value()),
                          "Copie les barres choisies avec leurs appuis et leurs charges. Aux points communs à deux copies, les charges sur points s'ajoutent : contrôlez-les.")
        d = {k: f.ajouter(f"Décalage {k} (m)", QLineEdit("0")) for k in "XYZ"}
        n = f.ajouter("Nombre de copies", QSpinBox())
        n.setRange(1, 200)
        self._apres_generation(f)

    @tenter
    def surface(self):
        ids, cas = self._barres(), self._exiger_cas()
        f = self._generer("Charge de surface", lambda: generateurs.charge_surfacique(
            self.m, ids, _nb(q, "Charge", None) or 0.0, kc.currentData(), *rep.currentData()),
            f"Répartie sur les {len(ids)} barres parallèles choisies : chacune reçoit la moitié de l'écart avec ses voisines.")
        kc = f.ajouter("Cas de charge", liste(cas, cas[0][1]))
        q = f.ajouter("Charge (kN/m²) *", QLineEdit())
        q.setPlaceholderText("Vers le bas : négative")
        rep = f.ajouter("Direction", liste([("Verticale, par surface réelle", ("z", "global")), ("Verticale, par surface horizontale (neige)", ("z", "projete")),
                                            ("Perpendiculaire à la surface (vent), axe z local", ("z", "local"))]))
        f.exec()

    @tenter
    def climat(self):
        if not self.m.barres:
            raise DonneesInvalides("Créez d'abord le bâtiment.")
        seul = len({round(self.m.point(p).y, 3) for b in self.m.barres if b.nature == "Poteau" for p in (b.i, b.j)}) < 2
        pannes = any(b.nature == "Panne" for b in self.m.barres)

        def ok():
            r = climat.Reglages(vb=_nb(vb, "vb") or 0.0, terrain=te.currentData(), rho=_nb(rho, "ρ"), c0=_nb(c0, "c0"), directions=tuple(k for k, w in di.items() if w.isChecked()),
                                cpi=tuple(dict.fromkeys(v for w, t in ((ci1, "cpi 1"), (ci2, "cpi 2")) if (v := _nb(w, t, None)) is not None)), sk=_nb(sk, "sk") or 0.0, ce=_nb(ce, "Ce"), ct=_nb(ct, "Ct"),
                                retenue=ret.isChecked(), altitude_haute=alt.isChecked(), porteurs=po.currentData() if pannes else "arbaletriers",
                                longueur=_nb(lo, "Longueur") if seul else None, entraxe=_nb(en, "Entraxe") if seul else None, origine=org.text().strip())
            x = climat.generer(self.m, r, remp.isChecked())
            self.changer(x.modele)
            self._notes_climat = [f"{len(x.cas)} cas de charge créés. Les combinaisons générées seront refaites à la prochaine analyse.", *x.notes]

        f = self._former("Neige et vent, EN 1991-1-3 et 1-4", ok, action="Générer", largeur=640,
                         intro="Bâtiment fermé, deux versants symétriques ou toiture-terrasse, faîtage selon Y. Coefficients recommandés : votre annexe nationale peut en fixer d'autres. vb et sk se lisent sur la carte de votre pays ; rien n'est proposé.")
        vb = f.ajouter("Vent, vitesse de référence vb (m/s)", QLineEdit())
        te = f.ajouter("Terrain (tableau 4.1)", liste(list(climat.ec1.TERRAINS), list(climat.ec1.TERRAINS)[2]))
        di = {k: QCheckBox(k) for k in ("+X", "-X", "+Y", "-Y")}
        w = QWidget()
        w.setLayout(ligne(*di.values()))
        f.ajouter("Directions du vent", w)
        for k in di.values():
            k.setChecked(True)
        ci1, ci2 = QLineEdit("0,2"), QLineEdit("-0,3")
        w = QWidget()
        w.setLayout(ligne(ci1, ci2, etirer_fin=False))
        f.ajouter("Pression intérieure cpi (7.2.9)", w)
        rho, c0 = QLineEdit("1,25"), QLineEdit("1")
        w = QWidget()
        w.setLayout(ligne(rho, c0, etirer_fin=False))
        f.ajouter("ρ (kg/m³) et orographie c0", w)
        sk = f.ajouter("Neige au sol sk (kN/m²)", QLineEdit())
        ce, ct = QLineEdit("1"), QLineEdit("1")
        w = QWidget()
        w.setLayout(ligne(ce, ct, etirer_fin=False))
        f.ajouter("Ce et Ct (5.2)", w)
        ret, alt = f.ajouter("", QCheckBox("Glissement de la neige empêché")), f.ajouter("", QCheckBox("Site à plus de 1000 m d'altitude"))
        if seul:
            lo, en = f.ajouter("Longueur du bâtiment (m) *", QLineEdit()), f.ajouter("Entraxe des portiques (m) *", QLineEdit())
        if pannes:
            po = f.ajouter("Charges de toiture portées par", liste([("Les pannes", "pannes"), ("Les arbalétriers", "arbaletriers")], "pannes"))
        org = f.ajouter("Origine de vb et sk *", QLineEdit())
        org.setPlaceholderText("Carte, annexe nationale, étude…")
        remp = f.ajouter("", QCheckBox("Remplacer les cas déjà générés"))
        remp.setChecked(True)
        if f.exec():
            information(self, "\n\n".join(self._notes_climat), "Neige et vent")

    @tenter
    def seisme(self):
        from ...structure import seisme as si
        from ...structure import seisme_modal

        if not self.m.barres or not self.m.appuis:
            raise DonneesInvalides("Créez d'abord la structure, ses appuis et ses charges permanentes.")

        def remplir():
            for w, v in zip((S, TB, TC, TD), si.SOLS[genre.currentData()][sol.currentData()], strict=True):
                w.setText(ecrire_nombre(v))

        def ok():
            sp = si.Spectre(_nb(ag, "ag"), _nb(S, "S"), _nb(TB, "TB"), _nb(TC, "TC"), _nb(TD, "TD"), _nb(q, "q"), _nb(beta, "β"))
            if methode.currentData() == "modale":
                v = _nb(avg, "avg")
                vertical = si.Spectre(v, 1.0, 0.05, 0.15, 1.0, min(1.5, sp.q), sp.beta) if v else None  # EN 1998-1, 3.2.2.3 et tableau 3.4 ; q au plus 1,5 (3.2.2.5(6))
                x = seisme_modal.generer(self.m, *self.n.structure.catalogues(self.m), sp, org.text(), vertical)
            else:
                x = si.generer(self.m, *self.n.structure.catalogues(self.m), sp, org.text(), reg.isChecked())
            self.changer(x.modele)
            self._notes_seisme = x.notes

        f = self._former("Séisme, EN 1998-1", ok, action="Générer", largeur=640,
                         intro="Structure en acier peu dissipative (DCL). ag se lit sur la carte sismique de votre pays, la classe de sol dans le rapport géotechnique ; rien n'est proposé. S, TB, TC et TD sont les valeurs recommandées, à confirmer avec l'annexe nationale.")
        methode = f.ajouter("Méthode", _aide(liste([("Forces latérales (4.3.3.2), bâtiment régulier", "laterale"), ("Analyse modale (4.3.3.3), tout bâtiment", "modale")], "laterale"),
                            "L'analyse modale combine tous les modes de vibration utiles. Elle crée plus de combinaisons."))
        ag = f.ajouter("ag = γI·agR (m/s²) *", QLineEdit())
        genre = f.ajouter("Type de spectre (3.2.2.2)", liste([("Type 1, magnitude au-delà de 5,5", 1), ("Type 2, magnitude jusqu'à 5,5", 2)], 1))
        sol = f.ajouter("Classe de sol (tableau 3.1)", liste(list("ABCDE"), "B"))
        S, TB, TC, TD = (f.ajouter(t, QLineEdit()) for t in ("S", "TB (s)", "TC (s)", "TD (s)"))
        q = f.ajouter("Coefficient de comportement q, de 1 à 2", QLineEdit("1,5"))
        beta = f.ajouter("Borne inférieure β", QLineEdit("0,2"))
        avg = f.ajouter("avg vertical (m/s²), modale", _aide(QLineEdit(), "Vide : composante verticale non prise en compte. À étudier au-delà de 2,5 m/s² pour les cas du 4.3.3.5.2(1) : grandes portées, consoles, poutres portant des poteaux."))
        org = f.ajouter("Origine de ag et du sol *", QLineEdit())
        reg = f.ajouter("", QCheckBox("Bâtiment régulier en élévation (4.2.3.3)"))
        reg.setToolTip("Demandé par les forces latérales. À justifier par vous.")
        methode.currentIndexChanged.connect(lambda _: (avg.setEnabled(methode.currentData() == "modale"), reg.setEnabled(methode.currentData() != "modale")))
        avg.setEnabled(False)
        for w in (genre, sol):
            w.currentIndexChanged.connect(lambda _: remplir())
        remplir()
        if f.exec():
            information(self, "\n\n".join([*self._notes_seisme, "Les combinaisons générées par le logiciel seront refaites à la prochaine analyse ; sinon, générez-les."]), "Séisme")

    @tenter
    def phases(self, choix=None):
        """Une phase à la fois : on en choisit une, ou « Nouvelle phase », préremplie avec les barres sélectionnées et pas encore posées."""
        if not self.m.barres:
            raise DonneesInvalides("Créez d'abord la structure.")
        posees = {b for p in self.m.phases for b in p.barres}
        sel = [b.id for b in self.m.barres if b.id in self.vue.barres_sel and b.id not in posees]

        def lire(w, connus, quoi):
            noms = [x for x in re.split(r"[\s;,]+", w.toPlainText().strip()) if x]
            groupes = {}
            if quoi == "barre":
                for b in self.m.barres:
                    for g in {b.groupe, b.nature} - {""}:
                        groupes.setdefault(g.replace(" ", "_").casefold(), []).append(b.id)
            r = [y for x in noms for y in ([x] if x in connus else groupes.get(x.casefold()) or [x])]
            if faux := [x for x in r if x not in connus]:
                raise DonneesInvalides(f"Phase : {quoi} inconnu(e) : {', '.join(faux[:6])}.")
            return list(dict.fromkeys(r))

        def ok():
            m = self.copie()
            k = quelle.currentData()
            if sup.isChecked():
                if k is None:
                    raise DonneesInvalides("Choisissez la phase à supprimer.")
                del m.phases[k]
            else:
                barres, points = {b.id for b in m.barres}, {a.point for a in m.appuis}
                x = Phase(id=nom.text().strip().replace(" ", "_"), nom=nom.text().strip(), barres=lire(zb, barres, "barre"), retirees=lire(zr, barres, "barre"), appuis=lire(za, points, "appui"),
                          appuis_retires=lire(zo, points, "appui"), cas=[i for i, w in cas.items() if w.checkState() == Qt.CheckState.Checked])
                if k is None:
                    m.phases.append(x)
                else:
                    m.phases[k] = x
                if faux := constats_phases(m):
                    raise DonneesInvalides(faux[0])
            self.changer(m)

        def remplir():
            k = quelle.currentData()
            p = self.m.phases[k] if k is not None else Phase(id="x", nom=f"Phase {len(self.m.phases) + 1}", barres=sel, cas=[])
            nom.setText(p.nom or p.id)
            for w, v in ((zb, p.barres), (zr, p.retirees), (za, p.appuis), (zo, p.appuis_retires)):
                w.setPlainText(", ".join(v))
            for i, w in cas.items():
                ailleurs = next((q.nom or q.id for n, q in enumerate(self.m.phases) if i in q.cas and n != k), "")
                w.setCheckState(Qt.CheckState.Checked if i in p.cas else Qt.CheckState.Unchecked)
                w.setFlags(Qt.ItemFlag.ItemIsUserCheckable | (Qt.ItemFlag.NoItemFlags if ailleurs else Qt.ItemFlag.ItemIsEnabled))
                w.setToolTip(f"Déjà appliqué : {ailleurs}" if ailleurs else "")

        f = self._former("Phases de montage", ok, largeur=640, intro="Chaque phase pose des barres, qui portent leur poids dès ce moment, et applique des charges à ce qui est déjà en place. Les barres et les charges "
                         "qui ne sont dans aucune phase arrivent à la fin. Les efforts s'ajoutent d'une phase à l'autre ; chaque état provisoire est vérifié. Calcul au premier ordre.")
        quelle = f.ajouter("Phase", liste([("Nouvelle phase, à la suite", None), *((f"{n + 1}. {p.nom or p.id} ({len(p.barres)} barres)", n) for n, p in enumerate(self.m.phases))], choix))
        nom = f.ajouter("Nom *", QLineEdit())
        aide = "Noms séparés par des virgules. Un nom de groupe ou de nature désigne toutes ses barres : écrivez les espaces avec « _ »."
        zb, zr = (f.ajouter(t, _aide(zone_texte(hauteur=54), aide)) for t in ("Barres posées", "Barres retirées (étais)"))
        za, zo = (f.ajouter(t, _aide(zone_texte(hauteur=36), "Points d'appui, séparés par des virgules. Un appui qui n'est cité nulle part est là dès le début.")) for t in ("Appuis mis en place", "Appuis retirés"))
        lc = f.ajouter("Charges de cette phase", _aide(QListWidget(), "Une charge n'agit que sur ce qui est déjà en place. Les charges non cochées arrivent avec l'ouvrage terminé."))
        lc.setFixedHeight(130)
        cas = {c.id: QListWidgetItem(f"{c.id} {c.nom}".strip(), lc) for c in self.m.cas if c.categorie != "Séisme"}
        sup = f.ajouter("", QCheckBox("Supprimer cette phase"))
        quelle.currentIndexChanged.connect(lambda _: remplir())
        remplir()
        f.exec()

    @tenter
    def extraire(self):
        ids = self._barres()
        self.quitter()
        self.n.structure.verifier_pret(self.pid)
        fait: list[tuple[str, float]] = []
        trop = len(self.m.combinaisons) > parties.MAX

        def ok():
            choix = [x for x in re.split(r"[\s;,]+", co.toPlainText().strip()) if x] if trop else None
            if trop and not choix:
                raise DonneesInvalides("Indiquez les combinaisons à reprendre.")
            fait.append(self.n.structure.extraire_partie(self.pid, ids, ref.text().strip(), des.text().strip(), choix))

        p = self.n.projets.obtenir(self.pid)
        f = self._former("Extraire dans un nouveau projet", ok, action="Extraire", intro=f"{len(ids)} barre(s). Aux points où elles étaient reliées au reste, elles reçoivent les déplacements de la structure complète : "
                         "elles retrouvent donc les mêmes efforts, ce qui est vérifié. Ces déplacements ne changent plus ensuite : après une modification importante, revenez à la structure complète.")
        ref, des = f.ajouter("Référence *", QLineEdit(f"{p.reference}-P1")), f.ajouter("Désignation", QLineEdit(f"Partie de {p.reference}"))
        if trop:
            co = f.ajouter("Combinaisons *", _aide(zone_texte(hauteur=54), f"Ce projet en a {len(self.m.combinaisons)}. Indiquez celles qui vous intéressent, séparées par des virgules."))
        if f.exec() and fait:
            information(self, f"Projet {ref.text().strip()} créé. Écart avec la structure complète : {100 * fait[0][1]:.1e} %. Vous le trouverez dans l'écran Projets.", "Partie extraite")

    @tenter
    def options(self):
        o = self.m.options

        def ok():
            m = self.copie()
            n = m.options
            n.second_ordre, n.charge_critique, n.modes, n.excentricites = so.isChecked(), cc.isChecked(), mo.value(), ex.isChecked()
            n.cisaillement, n.defaut_arc, n.grands_deplacements = ci.isChecked(), arc.isChecked(), gd.isChecked()
            if n.grands_deplacements:
                if n.defaut_arc:
                    raise DonneesInvalides("Le défaut en arc n'est pas introduit en grands déplacements : gardez l'analyse au second ordre, ou décochez-le.")
                n.second_ordre = False  # déjà compris
            elif any(b.cable for b in m.barres):
                raise DonneesInvalides("Cette structure a des câbles : ils demandent les grands déplacements.")
            if n.defaut_arc and not n.second_ordre:
                raise DonneesInvalides("Le défaut en arc demande l'analyse au second ordre : cochez aussi « Second ordre ».")
            n.defaut_aplomb, n.direction_aplomb, n.origine_aplomb = _nb(phi, "φ"), di.currentData(), org.text().strip()
            n.masses = {k: v for k, w in ma.items() if (v := _nb(w, f"Masse de {k}"))}
            if n.defaut_aplomb and not n.origine_aplomb:
                raise DonneesInvalides("Indiquez l'origine du défaut d'aplomb.")
            self.changer(m)

        f = self._former("Options d'analyse", ok, largeur=600, intro="Au second ordre, chaque combinaison est calculée séparément sur la structure déformée.")
        so, cc = f.ajouter("", QCheckBox("Second ordre (P-Δ et P-δ)")), f.ajouter("", QCheckBox("Multiplicateur critique αcr de chaque combinaison"))
        so.setChecked(o.second_ordre)
        gd = f.ajouter("", _aide(QCheckBox("Grands déplacements et câbles"), "Équilibre sur la structure déformée, sans limite sur les rotations. Comprend le second ordre.\nPlus long : comptez plusieurs fois le temps du second ordre."))
        gd.setChecked(o.grands_deplacements)
        cc.setChecked(o.charge_critique)
        ex = f.ajouter("", QCheckBox("Prendre en compte les barres décalées (bras rigides)"))
        ex.setChecked(o.excentricites)
        ci = f.ajouter("", QCheckBox("Déformation d'effort tranchant (Timoshenko)"))
        ci.setChecked(o.cisaillement)
        arc = f.ajouter("", QCheckBox("Défaut en arc des barres comprimées qui l'exigent (5.3.2(6))"))
        arc.setToolTip("e0/L du tableau 5.1 selon la courbe de flambement, par charges équivalentes, dans un sens, dans l'autre, puis dans celui où chaque barre fléchit déjà.\n"
                       "Chaque combinaison ELU concernée est calculée jusqu'à six fois de plus.")
        arc.setChecked(o.defaut_arc)
        phi = f.ajouter("Défaut d'aplomb φ (rad)", QLineEdit(ecrire_nombre(o.defaut_aplomb)))
        di = f.ajouter("Direction du défaut", liste(["+X", "-X", "+Y", "-Y"], o.direction_aplomb))
        org = f.ajouter("Origine du défaut", QLineEdit(o.origine_aplomb))

        def proposer():
            h = max((p.z for p in self.m.points), default=0) - min((p.z for p in self.m.points), default=0)
            v, t = defaut_aplomb(h, max(1, len(self.m.appuis)))
            phi.setText(ecrire_nombre(round(v, 6)))
            org.setText(t + f" ; h = {nombre_fr(h, 4)} m, m = {max(1, len(self.m.appuis))} poteaux, à ajuster")

        f.ajouter("", bouton("Calculer φ selon EN 1993-1-1, 5.3.2", proposer))
        mo = f.ajouter("Modes propres", QSpinBox())
        mo.setRange(0, 50)
        mo.setValue(o.modes)
        ma = {c.id: f.ajouter(f"Part de {c.id} prise comme masse", QLineEdit(ecrire_nombre(o.masses.get(c.id)))) for c in self.m.cas if c.categorie != "Séisme"}
        f.exec()

    @tenter
    def generer_en1990(self):
        self._exiger_cas()

        def ok():
            r = Reglages(_nb(gs, "γG,sup"), _nb(gi, "γG,inf"), _nb(gq, "γQ"), expression=exp.currentData(), xi=_nb(xi, "ξ"), geo=geo.isChecked(), gamma_g_geo=r0.gamma_g_geo, gamma_q_geo=r0.gamma_q_geo, accident=r0.accident, psi={k: tuple(_nb(w, k) for w in ws) for k, ws in ps.items()} | {k: v for k, v in PSI.items() if k not in ps},
                         elu=elu.isChecked(), els_caracteristique=car.isChecked(), els_frequente=fr.isChecked(), els_quasi_permanente=qp.isChecked(), accidentelles=acc.isChecked(), damiers=dam.isChecked(), origine=origine.text().strip(), gamma_pont=r0.gamma_pont)
            if not r.origine:
                raise DonneesInvalides("L'origine des coefficients est obligatoire.")
            m = self.copie()
            selection.creer(m, *self.n.structure.catalogues(m), r, tri.isChecked(), [] if remp.isChecked() else m.combinaisons)
            self.changer(m)

        f = self._former("Combinaisons EN 1990", ok, action="Générer", largeur=620,
                         intro="Coefficients recommandés par la norme : votre annexe nationale peut en fixer d'autres. Vérifiez-les avant de générer.")
        r0 = reglages(self.m)  # valeurs de l'annexe nationale du projet, ou recommandées
        gs, gi, gq = f.ajouter("γG défavorable", QLineEdit(ecrire_nombre(r0.gamma_g_sup))), f.ajouter("γG favorable", QLineEdit(ecrire_nombre(r0.gamma_g_inf))), f.ajouter("γQ", QLineEdit(ecrire_nombre(r0.gamma_q)))
        exp = f.ajouter("Expression ELU", _aide(liste([("(6.10)", "6.10"), ("(6.10a) et (6.10b)", "6.10ab"), ("(6.10a) permanentes seules, et (6.10b)", "6.10a permanentes seules")], r0.expression), "Choix de l'annexe nationale (EN 1990, tableau A1.2(B), note 1). Il se règle pour tout le projet dans l'écran Hypothèses."))
        xi = f.ajouter("ξ, dans (6.10b)", QLineEdit(ecrire_nombre(r0.xi)))
        maj = lambda *_: f.form.setRowVisible(xi, exp.currentData() != "6.10")  # noqa: E731
        exp.currentIndexChanged.connect(maj)
        maj()
        ps = {}
        for k in dict.fromkeys(categorie_probable(c) for c in self.m.cas if c.nature != "Permanente"):
            if k in PSI:
                ps[k] = [QLineEdit(ecrire_nombre(v)) for v in r0.psi[k]]
                w = QWidget()
                w.setLayout(ligne(*ps[k], etirer_fin=False))
                f.ajouter(f"ψ0, ψ1, ψ2 — {k}", w)
        elu, car = f.ajouter("", QCheckBox("ELU fondamentales")), f.ajouter("", QCheckBox("ELS caractéristiques"))
        fr, qp = f.ajouter("", QCheckBox("ELS fréquentes")), f.ajouter("", QCheckBox("ELS quasi permanentes"))
        elu.setChecked(True)
        car.setChecked(True)
        tri = f.ajouter("", QCheckBox("Ne garder que celles qui peuvent gouverner"))
        tri.setToolTip("Toutes les combinaisons sont générées et analysées au premier ordre, puis seules sont gardées celles qui peuvent commander une barre, un assemblage ou un appui. Conseillé avec un pont roulant.")
        tri.setChecked(selection.a_trier(self.m))
        acc, dam = QCheckBox("Situations accidentelles (6.11b)"), QCheckBox("Exploitation en damier : chaque cas présent ou absent")
        acc.setChecked(True)
        dam.setToolTip("Sans cette option, tous les cas d'exploitation sont pris ensemble. En damier, chaque travée ou niveau chargé par son propre cas peut l'être seul : c'est souvent plus sévère pour une poutre continue.")
        if any(c.nature == "Accidentelle" and c.categorie != "Séisme" for c in self.m.cas):
            f.ajouter("", acc)
        if sum(c.nature == "Exploitation" for c in self.m.cas) > 1:
            f.ajouter("", dam)
        geo = QCheckBox("Jeu C pour le sol (approche 1 de l'EN 1997-1)")
        geo.setChecked(r0.geo)
        if self.m.fondations or r0.geo:
            f.ajouter("", geo)
        remp = f.ajouter("", QCheckBox("Remplacer les combinaisons existantes"))
        remp.setChecked(not self.m.combinaisons)
        origine = f.ajouter("Origine *", QLineEdit(r0.origine))
        f.exec()

    # ------------------------------------------------------------------ contrôle et analyse

    @tenter
    def controler(self):
        c = self.n.structure.controler(self.m)
        self.vue.alertes = {x.objet for x in c if x.objet}
        self.vue.update()
        b, a = [x.texte for x in c if x.gravite == "bloquant"], [x.texte for x in c if x.gravite != "bloquant"]
        t = (["À corriger avant l'analyse :", *("• " + x for x in b[:15])] if b else ["Aucun point bloquant."]) + \
            (["", "À vérifier :", *("• " + x for x in a[:15])] if a else [])
        information(self, "\n".join(t), "Contrôle du modèle")

    @tenter
    def analyser(self):
        self.quitter()
        self.n.structure.enregistrer(self.pid, self.m)
        n, pid = self.n, self.pid

        def fini(_):
            self.vue.alertes = set()
            self.onglets.setCurrentIndex(5)
            if self.c_diag.currentData() is None:
                self.c_diag.setCurrentIndex(self.c_diag.findData("My"))
            self._resultats()

        def echec(e):
            if isinstance(e, Instabilite):
                self.vue.alertes = set()
            else:
                self.vue.alertes = {x.objet for x in n.structure.controler(self.m) if x.objet and x.gravite == "bloquant"} if isinstance(e, ErreurCharpente) else set()
            self.vue.update()
            from ..composants import erreur

            erreur(self, e, str(getattr(e, "nature", "Analyse impossible")))

        self.f.lancer("Analyse de la structure", lambda p: n.structure.analyser(pid, p), fini, echec)

    @tenter
    def elements(self):
        if not self.m.barres:
            raise DonneesInvalides("Le modèle ne contient aucune barre.")
        self.quitter()
        self.n.structure.enregistrer(self.pid, self.m)
        b = self.n.structure.synchroniser_elements(self.pid)
        t = [f"{len(b['crees'])} élément(s) créé(s), {len(b['modifies'])} mis à jour. Ils restent à valider dans « Éléments structurels »."]
        if b["conflits"]:
            t.append("Repères déjà utilisés par des éléments saisis à la main, non modifiés : " + ", ".join(b["conflits"][:20]) + ".")
        if b["orphelins"]:
            t.append("Éléments dont la barre n'existe plus, à supprimer vous-même si besoin : " + ", ".join(b["orphelins"][:20]) + ".")
        information(self, "\n\n".join(t))

    # ------------------------------------------------------------------ résultats

    def _resultats(self):
        s = self.n.structure
        d = s.derniere(self.pid) if self.pid else None
        etat = "absente"
        if d:
            etat = s.etat(self.pid)
            if self.sale:
                etat = etat if s._empreinte(self.m) == d[0].empreinte else "périmée"
        self.resultat = d[1] if d and etat == "à jour" else None  # un résultat périmé n'est jamais dessiné sur le modèle actuel
        self._controles = s.verifications_connues(self.pid) if self.resultat is not None and not self.sale else None
        m = self.m
        self.etat_texte = f"{len(m.points)} point(s), {len(m.barres)} barre(s), analyse {'plane' if m.type_analyse == 'plan' else 'dans l’espace'}. " + {
            "absente": "Pas encore analysé.", "périmée": "Le modèle a changé : relancez l'analyse.", "à jour": "Analyse à jour.",
            "inexploitable": next(iter(d[1].avertissements), "") if d else ""}[etat]
        r = self.resultat
        self.c_source.blockSignals(True)
        garde = self.c_source.currentData()
        self.c_source.clear()
        for t in ("ELU", "ELS") if r else ():
            if r.sources(t):
                self.c_source.addItem(f"Enveloppe {t}", ENVELOPPE + t)
        for x in r.formes if r else []:
            self.c_source.addItem(x, x)
        for x in r.sources() if r else []:
            self.c_source.addItem(x if x in r.cas else f"{x} ({r.combinaisons[x]['type']})", x)
        elu = r.sources("ELU") if r else []
        self.c_source.setCurrentIndex(max(0, self.c_source.findData(garde if self.c_source.findData(garde) >= 0 else (elu[0] if elu else None))))
        self.c_source.blockSignals(False)
        self.c_diag.blockSignals(True)
        for k in range(self.c_diag.count() - 1, -1, -1):
            if str(self.c_diag.itemData(k) or "").startswith("P:") and not (r and r.panneaux):
                self.c_diag.removeItem(k)
        if r and r.panneaux and self.c_diag.findData("P:vm") < 0:
            for nom, k in DIAGRAMMES_PANNEAUX.items():
                self.c_diag.addItem(nom, k)
        self.c_diag.blockSignals(False)
        for w in (self.c_source, self.c_diag, self.c_amp):
            w.setEnabled(r is not None)
        if r:
            els = r.sources("ELS")
            self._remplir_resultats(r)
            t = ("Enveloppe des combinaisons ELU" if elu else "Enveloppe des cas de charge (aucune combinaison ELU)") + ", en kN et kN.m. Traction positive. " \
                "Les extrêmes d'une ligne peuvent venir de combinaisons différentes." + (" f : flèche z par rapport à la corde de la barre, combinaisons ELS." if els else "") \
                + ("" if self._controles else " Taux : après l'écran « Vérification EC3 ».")
            self.note_resultats.setText(t + ("\nÀ lire : " + " ".join(r.avertissements) if r.avertissements else ""))
        else:
            self.t["resultats"].remplir([])
            self.note_resultats.setText(self.etat_texte)
        self._remplir_panneaux(r)
        self._tracer()
        self._colorer()

    def _remplir_resultats(self, r):
        """Efforts extrêmes de toutes les barres. Le calcul est gardé tant que l'analyse est la même ; sur une grande structure il se fait hors de l'interface."""
        if self._lignes_de is not r:
            self._lignes_de, self._lignes = r, None
            if len(r.longueur) * len(r.combinaisons) > SEUIL_FOND:
                self.t["resultats"].remplir([])
                self.f.lancer("Lecture des résultats", lambda p: lignes_resultats(r, p), lambda x: self._poser_lignes(r, x))
                return
            self._lignes = lignes_resultats(r)
        if self._lignes is not None:
            self._poser_lignes(r, self._lignes)

    def _poser_lignes(self, r, lignes):
        if self._lignes_de is not r:
            return  # une autre analyse est passée entre-temps
        self._lignes = lignes
        v, groupe = self._controles or {}, {b.id: b.groupe for b in self.m.barres}
        self.t["resultats"].remplir((b, [b, *x, round(v[b].taux, 3) if b in v and v[b].taux is not None else None, groupe.get(b, "")]) for b, x in lignes)

    def _remplir_panneaux(self, r):
        from ...structure.panneaux import bilan

        b = {x.panneau: x for x in bilan(r)} if r else {}
        self.t["panneaux"].remplir((p.id, [p.id, p.epaisseur, *((round(b[p.id].contrainte, 1), b[p.id].source, round(b[p.id].deplacement * 1000, 2)) if p.id in b else (None, "", None)),
                                           p.materiau or "À définir", ", ".join(p.points), " ; ".join(f"{k} : {', '.join(v)}" for k, v in p.appuis.items()) or "—"]) for p in self.m.panneaux)

    def _tracer(self):
        r = self.resultat
        src = self.c_source.currentData() if r else None
        self.vue.cas_visible = src if r and src in r.cas else (self.t["cas"].cle() or "") if self.onglets.currentIndex() == 3 else ""
        self.vue.absentes = absentes(self.m, src) if r else set()
        self.vue.montrer_resultat(r, self.c_source.currentData() if r else None, ("u" if self.c_source.currentData() in r.formes else self.c_diag.currentData()) if r and self.c_source.currentData() else None,
                                  self.c_amp.currentData() or 1.0)
        if r:
            self._detail()

    @tenter
    def reactions(self):
        from ..dialogues import _Dialogue

        r, src = self.resultat, self.c_source.currentData()
        if r is None:
            raise DonneesInvalides("Lancez d'abord l'analyse.")
        if src.startswith(ENVELOPPE):
            raise DonneesInvalides("Une enveloppe mélange plusieurs combinaisons : choisissez un cas ou une combinaison.")
        d = _Dialogue(self, f"Réactions d'appui — {src}", 760, 420)
        t = Tableau(["Point", "Rx (kN)", "Ry (kN)", "Rz (kN)", "Mx (kN.m)", "My (kN.m)", "Mz (kN.m)"], etirer=0)
        if src in r.formes:
            raise DonneesInvalides("Une forme propre n'a pas de réactions : choisissez un cas ou une combinaison.")
        R = r.reactions_noeuds(src)
        ap = {a.point for a in self.m.appuis}
        lignes = [(p, [p, *(round(float(v), 4) + 0.0 for v in R[k])]) for k, p in enumerate(r.points) if p in ap]
        lignes.append(("t", ["Somme", *(round(sum(x[1][c] for x in lignes), 4) + 0.0 for c in (1, 2, 3)), None, None, None]))
        t.remplir(lignes)
        d.v.addWidget(t, 1)
        d.v.addWidget(libelle("Action de l'appui sur la structure, repère global. Rz positif : l'appui pousse vers le haut.", "note"))
        d.v.addLayout(ligne(None, bouton("Fermer", d.accept), etirer_fin=False))
        d.exec()

    @tenter
    def qualite(self):
        r = self.resultat
        if r is None:
            raise DonneesInvalides("Lancez d'abord l'analyse.")
        q = r.qualite
        information(self, "\n".join([
            f"{r.solveur}, {r.date.replace('T', ' à ')}", f"{q['noeuds']} nœuds, {q['troncons']} tronçons", f"Écart d'équilibre global : {q['equilibre']:.1e} (admis 1e-6)",
            f"Résidu : {q['residu']:.1e}", f"Conditionnement réciproque : {q['rcond']:.1e}", "", "Hypothèses :", *("• " + x for x in r.hypotheses), "",
            "Non traité :", *("• " + x for x in r.non_traite), *(["", "Avertissements :", *("• " + x for x in r.avertissements)] if r.avertissements else [])]),
            "Hypothèses et qualité numérique")


