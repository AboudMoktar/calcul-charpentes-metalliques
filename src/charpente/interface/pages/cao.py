"""Écran Dessin 2D : dessins du projet, ruban d'outils, calques, propriétés, ligne de commande."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QFormLayout, QHBoxLayout, QLineEdit, QMenu, QSplitter, QTableWidget, QTableWidgetItem, QTabWidget, QToolButton, QVBoxLayout, QWidget)

from ...cao import metal
from ...cao.commandes import OUTILS, Session
from ...cao.document import EPAISSEURS, Dessin, boite, courbe, nouveau
from ...domaine.erreurs import DonneesInvalides, ErreurCharpente
from ...plans import dwg
from ..composants import Formulaire, Page, bouton, confirmer, ecrire_nombre, libelle, ligne, lire_nombre, liste, tenter
from ..vue_cao import MODES, VueCAO

COULEURS = [(256, "Du calque"), (7, "Noir"), (14, "Rouge"), (34, "Brun"), (96, "Vert"), (174, "Bleu"), (214, "Violet"), (8, "Gris"), (1, "Rouge vif"), (3, "Vert vif"), (5, "Bleu vif")]


def _teinte(aci: int) -> QColor:
    from ezdxf.colors import aci2rgb

    if aci in (7, 256, 0):
        return QColor("black")
    return QColor(*aci2rgb(abs(aci)))


def _pastille(c: QColor) -> QIcon:
    p = QPixmap(14, 14)
    p.fill(c)
    return QIcon(p)


class PageCAO(Page):
    titre = "Dessin 2D"
    soustitre = ""
    exige_projet = True

    def construire(self):
        self.racine.setContentsMargins(14, 10, 14, 10)
        self.racine.setSpacing(8)
        self.c_dessin = QComboBox()
        self.c_dessin.setMinimumWidth(230)
        self.c_dessin.activated.connect(lambda _: self._choisir(self.c_dessin.currentData()))
        fichier, m = bouton("Fichier     "), QMenu(self)
        for nom, a in (("Nouveau dessin", self.nouveau), ("Ouvrir un DXF ou un DWG", self.importer), ("Renommer", self.renommer), ("Supprimer", self.supprimer), (None, None), ("Enregistrer une copie DXF", self.exporter_dxf), ("Exporter en PDF", self.exporter_pdf)):
            m.addAction(nom).triggered.connect(lambda _=False, a=a: a()) if nom else m.addSeparator()
        fichier.setMenu(m)
        self.b_annuler, self.b_refaire = bouton("Annuler", self.annuler, aide="Ctrl+Z"), bouton("Rétablir", self.refaire, aide="Ctrl+Y")
        self.b_enr = bouton("Enregistrer", self.enregistrer, "principal", "Ctrl+S")
        for w in (self.c_dessin, fichier, self.b_annuler, self.b_refaire, self.b_enr):
            self.actions.addWidget(w)
        # ruban : un onglet par famille d'outils
        self.ruban = QTabWidget()
        self.ruban.setObjectName("serre")
        self.ruban.setFixedHeight(112)
        self.outils: dict[str, QToolButton] = {}
        for g in ("Dessiner", "Modifier", "Annoter", "Charpente"):
            w = QWidget()
            h = QVBoxLayout(w)
            h.setContentsMargins(4, 6, 4, 2)
            h.setSpacing(4)
            noms = [n for n, x in OUTILS.items() if x[1] == g]
            moitie = -(-len(noms) // 2) if len(noms) > 9 else len(noms)
            for rang in (noms[:moitie], noms[moitie:]):
                r = QHBoxLayout()
                r.setSpacing(4)
                for n in rang:
                    b = QToolButton()
                    b.setText(n)
                    b.setCheckable(True)
                    b.setToolTip(f"{n}, raccourci {OUTILS[n][0].split('/')[0]}")
                    b.clicked.connect(lambda _=False, n=n: self._lancer(n))
                    r.addWidget(b)
                    self.outils[n] = b
                r.addStretch(1)
                h.addLayout(r)
            h.addStretch(1)
            self.ruban.addTab(w, g)
        self.corps_l.setSpacing(6)
        self.corps_l.addWidget(self.ruban)

        s = QSplitter(Qt.Orientation.Horizontal)
        s.setHandleWidth(8)
        s.setChildrenCollapsible(False)
        z = QWidget()
        v = QVBoxLayout(z)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)
        self.vue = VueCAO()
        self.vue.selection_changee.connect(self._selection)
        self.vue.curseur.connect(lambda t: self.l_xy.setText(t))
        self.vue.erreur.connect(lambda t: self._dire(t, True))
        self.vue.clavier.connect(self._frappe)
        v.addWidget(self.vue, 1)
        self.l_invite = libelle("", "", False)
        self.l_invite.setMinimumWidth(300)
        self.saisie = QLineEdit()
        self.saisie.setPlaceholderText("Commande, coordonnées (100;50, @100;0, @100<45) ou valeur")
        self.saisie.returnPressed.connect(self._entree)
        self.l_xy = libelle("", "note", False)
        self.l_xy.setMinimumWidth(170)
        v.addLayout(ligne(self.l_invite, (self.saisie, 1), self.l_xy, etirer_fin=False))
        self.k_acc, self.k_ortho, self.k_grille, self.k_ep = QCheckBox("Accrochage"), QCheckBox("Orthogonal"), QCheckBox("Grille"), QCheckBox("Épaisseurs")
        self.k_acc.setChecked(True)
        self.k_ep.setChecked(True)
        self.pas = QLineEdit("100")
        self.pas.setFixedWidth(64)
        self.pas.setToolTip("Pas de la grille")
        self.pas.editingFinished.connect(self._aides)
        modes = bouton("Modes d'accrochage     ")
        mm = QMenu(self)
        for c, n in MODES.items():
            a = mm.addAction(n)
            a.setCheckable(True)
            a.setChecked(c in self.vue.modes)
            a.toggled.connect(lambda on, c=c: self.vue.modes.add(c) if on else self.vue.modes.discard(c))
        modes.setMenu(mm)
        for k in (self.k_acc, self.k_ortho, self.k_grille, self.k_ep):
            k.toggled.connect(lambda _: self._aides())
        self.ech = QLineEdit()
        self.ech.setFixedWidth(64)
        self.ech.setToolTip("Échelle du plan : règle la taille des textes, cotes et tirets")
        self.ech.editingFinished.connect(self._echelle)
        v.addLayout(ligne(self.k_acc, modes, self.k_ortho, self.k_grille, self.pas, self.k_ep, bouton("Ajuster", lambda: self.vue.ajuster()), None, libelle("Échelle 1 :", "note", False), self.ech, etirer_fin=False))
        s.addWidget(z)

        self.volets = QTabWidget()
        self.volets.setObjectName("serre")
        c = QWidget()
        cl = QVBoxLayout(c)
        cl.setContentsMargins(0, 8, 0, 0)
        self.tc = QTableWidget(0, 5)
        self.tc.setHorizontalHeaderLabels(["Calque", "Vu", "Verrou", "Couleur", "Ép."])
        self.tc.verticalHeader().setVisible(False)
        self.tc.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.tc.cellClicked.connect(self._clic_calque)
        self.tc.cellDoubleClicked.connect(lambda r, _: self._calque_courant(r))
        for i, w in enumerate((112, 32, 46, 52, 40)):
            self.tc.setColumnWidth(i, w)
        cl.addWidget(self.tc)
        self.l_calque = libelle("", "note")
        cl.addWidget(self.l_calque)
        cl.addLayout(ligne(bouton("Courant", lambda: self._calque_courant(self.tc.currentRow())), bouton("Ajouter", self.ajouter_calque), bouton("Retirer", self.retirer_calque)))
        self.volets.addTab(c, "Calques")
        p = QWidget()
        pl = QVBoxLayout(p)
        pl.setContentsMargins(0, 8, 0, 0)
        self.l_sel = libelle("", "note")
        pl.addWidget(self.l_sel)
        self.fp = QFormLayout()
        self.p_calque, self.p_coul, self.p_type, self.p_ep = QComboBox(), QComboBox(), QComboBox(), QComboBox()
        for a, t in COULEURS:
            self.p_coul.addItem(_pastille(_teinte(a)), t, a)
        for e, t in ((-1, "Du calque"), *((x, "Fine par défaut" if x == -3 else f"{x / 100:.2f} mm".replace(".", ",")) for x in EPAISSEURS)):
            self.p_ep.addItem(t, e)
        self.p_texte, self.p_haut = QLineEdit(), QLineEdit()
        for n, w in (("Calque", self.p_calque), ("Couleur", self.p_coul), ("Type de ligne", self.p_type), ("Épaisseur", self.p_ep), ("Texte", self.p_texte), ("Hauteur", self.p_haut)):
            self.fp.addRow(n, w)
            if isinstance(w, QComboBox):
                w.wheelEvent = lambda e: e.ignore()
        self.p_calque.activated.connect(lambda _: self._propriete("layer", self.p_calque.currentText()))
        self.p_coul.activated.connect(lambda _: self._propriete("color", self.p_coul.currentData()))
        self.p_type.activated.connect(lambda _: self._propriete("linetype", self.p_type.currentText()))
        self.p_ep.activated.connect(lambda _: self._propriete("lineweight", self.p_ep.currentData()))
        self.p_texte.editingFinished.connect(lambda: self._propriete_texte("text"))
        self.p_haut.editingFinished.connect(lambda: self._propriete_texte("height"))
        pl.addLayout(self.fp)
        self.l_geo = libelle("", "note")
        self.l_geo.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        pl.addWidget(self.l_geo)
        pl.addStretch(1)
        self.volets.addTab(p, "Propriétés")
        s.addWidget(self.volets)
        s.setSizes([900, 300])
        self.corps_l.addWidget(s, 1)
        ctx = Qt.ShortcutContext.WidgetWithChildrenShortcut
        for seq, a in (("Ctrl+Z", self.annuler), ("Ctrl+Y", self.refaire), ("Ctrl+S", self.enregistrer), ("Ctrl+A", self.tout), ("F3", self.k_acc.toggle), ("F8", self.k_ortho.toggle), ("F7", self.k_grille.toggle), ("Escape", self._echap)):
            QShortcut(QKeySequence(seq), self, a, context=ctx)
        self.plan_id, self.s, self._pid, self._cat = None, None, None, None

    # -- dessins du projet

    def charger(self):
        self.plans = {p.id: p for p in self.n.projets.obtenir(self.pid).plans if p.format in ("DXF", "DWG")}
        if self._pid != self.pid or self.plan_id not in self.plans:
            self._pid, self.plan_id, self.s = self.pid, None, None
        self._cat = None
        self._liste()
        if self.s is None and self.plans:
            self._choisir(next(reversed(self.plans)))
        elif self.s is None:
            self.n.plans.nouveau_dessin(self.pid, "Dessin 1", nouveau(10, True))
            self.charger()

    def _liste(self):
        self.c_dessin.clear()
        for p in self.plans.values():
            self.c_dessin.addItem(p.nom, p.id)
        self.c_dessin.setCurrentIndex(max(0, self.c_dessin.findData(self.plan_id)))

    def ouvrir_plan(self, plan_id: str):
        """Depuis un autre écran."""
        self.f.aller("Dessin 2D")
        self._choisir(plan_id)

    def _choisir(self, plan_id):
        if plan_id == self.plan_id and self.s:
            return
        self.quitter()
        p = self.plans[plan_id]
        d = Dessin.ouvrir(self.n.plans.chemin(p))
        self.plan_id = plan_id
        self.s = Session(d, self._profils)
        x = self.n.projets.obtenir(self.pid)
        self.s.memoire["projet"] = {"projet": x.designation, "reference": x.reference, "auteur": self.n.utilisateur()}
        self.vue.ouvrir(self.s)
        self.s.apres.append(self._etat)
        d.change.append(lambda r, a: self._calques() if r is None else None)
        self.c_dessin.setCurrentIndex(self.c_dessin.findData(plan_id))
        self.ech.setText(ecrire_nombre(d.echelle))
        self._calques()
        self._selection()
        self._etat()
        self.vue.setFocus()

    def _profils(self):
        """Profilés du catalogue dont la forme est connue."""
        if self._cat is None:
            from ...structure.verification import section_du_catalogue

            self._cat = {}
            for x in self.n.catalogues.lister("profil"):
                try:
                    s = section_du_catalogue(x.cle, x.caracteristiques)
                    self._cat[x.designation] = (s.forme, s.d)
                except ErreurCharpente:
                    continue
        return self._cat

    def quitter(self):
        if self.s and self.s.d.modifie and self.plan_id:
            self.s.abandonner()
            self.n.plans.enregistrer_dessin(self.plan_id, self.s.d)

    @tenter
    def enregistrer(self):
        if self.s:
            self.n.plans.enregistrer_dessin(self.plan_id, self.s.d)
            self._dire("Dessin enregistré.")

    def _nom(self, titre, courant, fait):
        def ok():
            if not w.text().strip():
                raise DonneesInvalides("Donnez un nom au dessin.")
            fait(w.text().strip(), k.currentData() if k else None)

        f = Formulaire(self, titre, ok)
        w = f.ajouter("Nom *", QLineEdit(courant))
        k = f.ajouter("Échelle du plan", liste([(f"1:{e:g}".replace(".", ","), e) for e in metal.ECHELLES], 10)) if titre.startswith("Nouveau") else None
        f.exec()

    @tenter
    def nouveau(self):
        def fait(nom, e):
            i = self.n.plans.nouveau_dessin(self.pid, nom, nouveau(e, True))
            self.quitter()
            self.s = None
            self.charger()
            self._choisir(i)

        self._nom("Nouveau dessin", f"Dessin {len(self.plans) + 1}", fait)

    @tenter
    def renommer(self):
        self._nom("Renommer le dessin", self.plans[self.plan_id].nom, lambda n, _: (self.n.plans.renommer(self.plan_id, n), self.charger()))

    @tenter
    def supprimer(self):
        if confirmer(self, f"Supprimer « {self.plans[self.plan_id].nom} » du projet ?", "Supprimer", danger=True):
            self.n.plans.supprimer(self.plan_id)
            self.plan_id = self.s = None
            self.charger()

    @tenter
    def importer(self):
        f, _ = QFileDialog.getOpenFileName(self, "Ouvrir un dessin", "", "Dessins (*.dxf *.dwg)")
        if f:
            n, pid = self.n, self.pid

            def fini(p):
                self.quitter()
                self.s = None
                self.charger()
                self._choisir(p.id)

            self.f.lancer("Lecture du dessin", lambda _: n.plans.importer(pid, Path(f)), fini)

    @tenter
    def exporter_dxf(self):
        f, _ = QFileDialog.getSaveFileName(self, "Enregistrer une copie", self.plans[self.plan_id].nom.removesuffix(".dxf") + ".dxf", "DXF (*.dxf);;DWG (*.dwg)")
        if not f:
            return
        if f.lower().endswith(".dwg"):
            import tempfile

            with tempfile.TemporaryDirectory() as td:
                self.s.d.exporter(Path(td) / "d.dxf")
                dwg.convertir_en_dwg(Path(td) / "d.dxf", Path(f), self.n.parametre("oda", ""))
        else:
            self.s.d.exporter(Path(f))
        self._dire(f"Copie enregistrée : {Path(f).name}.")

    @tenter
    def exporter_pdf(self):
        from ...cao.trace import en_pdf

        d = self.s.d
        b = self.vue.emprise()
        if not b:
            raise DonneesInvalides("Le dessin est vide.")
        l, h = (b[2] - b[0]) / d.echelle, (b[3] - b[1]) / d.echelle
        possible = [k for k, (x, y) in metal.FORMATS.items() if x + 1 >= l and y + 1 >= h]

        def ok():
            n = lire_nombre(e.text(), "Échelle")
            if not n or n <= 0:
                raise DonneesInvalides("L'échelle doit être positive.")
            x, y = metal.FORMATS[fo.currentData()]
            if (b[2] - b[0]) / n > x + 1 or (b[3] - b[1]) / n > y + 1:
                raise DonneesInvalides(f"Le dessin ne tient pas dans un {fo.currentData()} à cette échelle : il occupe {(b[2] - b[0]) / n:.0f} × {(b[3] - b[1]) / n:.0f} mm.")
            f, _ = QFileDialog.getSaveFileName(self, "Exporter en PDF", self.plans[self.plan_id].nom.removesuffix(".dxf") + ".pdf", "PDF (*.pdf)")
            if f:
                o = ((b[0] + b[2]) / 2 - x * n / 2, (b[1] + b[3]) / 2 - y * n / 2)
                en_pdf([(d.doc, x, y, n, o)], f)
                self._dire(f"PDF enregistré : {Path(f).name}, échelle 1:{n:g}.")

        q = Formulaire(self, "Exporter en PDF", ok, "Exporter", intro="Le dessin est centré sur la feuille, à l'échelle exacte.")
        fo = q.ajouter("Format", liste(list(metal.FORMATS), possible[0] if possible else "A0"))
        e = q.ajouter("Échelle 1 :", QLineEdit(ecrire_nombre(d.echelle)))
        q.exec()

    # -- commandes

    def _lancer(self, n):
        try:
            self.s.lancer(n)
            self._etat()
        except ErreurCharpente as e:
            self._dire(str(e), True)
        self.vue.setFocus()

    def _frappe(self, t):
        self.saisie.setFocus()
        self.saisie.insert(t)

    def _entree(self):
        t = self.saisie.text()
        self.saisie.clear()
        try:
            self.s.ecrire(t, self.vue._point_courant())
        except ErreurCharpente as e:
            self._dire(str(e), True)
        if self.s.demande is None or self.s.demande.genre in ("point", "objet", "selection"):
            self.vue.setFocus()

    def _echap(self):
        self.saisie.clear()
        self.vue.annuler_saisie()
        self._etat()

    def _dire(self, t, erreur=False):
        self.l_invite.setText(t)
        self.l_invite.setStyleSheet(f"color: {'#A8261C' if erreur else '#4C6070'}")

    def _etat(self):
        d = self.s.demande
        for n, b in self.outils.items():
            b.setChecked(n == self.s.nom)
        if d:
            t = f"{self.s.nom} : {d.invite}"
            if d.genre in ("nombre", "choix") and d.defaut is not None:
                t += f" [{ecrire_nombre(d.defaut)}]"
            self._dire((self.s.message + "  " if self.s.message else "") + t, bool(self.s.message))
            if d.genre == "choix" and self.isVisible():
                self._proposer(d)
            elif d.genre in ("nombre", "texte"):
                self.saisie.setFocus()
        elif self.s.message:
            self._dire(self.s.message)
        else:
            self._dire("Choisissez un outil ou tapez une commande.")
        self.b_annuler.setEnabled(bool(self.s.d.avant))
        self.b_refaire.setEnabled(bool(self.s.d.apres))
        self._selection()

    def _proposer(self, d):
        """Liste courte : menu sous la ligne de commande. Liste longue : complétion à la frappe."""
        if len(d.options) > 14:
            from PySide6.QtWidgets import QCompleter

            c = QCompleter(d.options, self.saisie)
            c.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
            c.setFilterMode(Qt.MatchFlag.MatchContains)
            self.saisie.setCompleter(c)
            self.saisie.setFocus()
            return
        self.saisie.setCompleter(None)
        m = QMenu(self)
        for o in d.options:
            m.addAction(o).triggered.connect(lambda _=False, o=o: (self.s.envoyer(o), self.vue.setFocus()) if self.s.demande is d else None)
        m.popup(self.saisie.mapToGlobal(self.saisie.rect().bottomLeft()))

    @tenter
    def annuler(self):
        if self.s.demande:
            self.s.abandonner()
        self.s.d.annuler()
        self.s._prevenir()

    @tenter
    def refaire(self):
        if not self.s.demande:
            self.s.d.retablir()
            self.s._prevenir()

    def tout(self):
        self.s.sel = [e for e in self.s.d.visibles() if self.s.d.modifiable(e)]
        self.vue.update()
        self._selection()

    def _aides(self):
        v = self.vue
        v.accroche, v.ortho, v.grille, v.epaisseurs = self.k_acc.isChecked(), self.k_ortho.isChecked(), self.k_grille.isChecked(), self.k_ep.isChecked()
        try:
            v.pas = max(lire_nombre(self.pas.text(), "Pas") or 100, 1e-3)
        except ErreurCharpente as e:
            self._dire(str(e), True)
        v._invalider()

    def _echelle(self):
        try:
            n = lire_nombre(self.ech.text(), "Échelle")
            if n and self.s and abs(n - self.s.d.echelle) > 1e-9:
                self.s.d.regler_echelle(n)
                self._etat()
        except ErreurCharpente as e:
            self._dire(str(e), True)
            self.ech.setText(ecrire_nombre(self.s.d.echelle))

    # -- calques

    def _calques(self):
        d = self.s.d
        ls = sorted(d.doc.layers, key=lambda k: k.dxf.name.casefold())
        self.tc.setRowCount(len(ls))
        for i, k in enumerate(ls):
            n = k.dxf.name
            for j, t in enumerate((n, "●" if not (k.is_off() or k.is_frozen()) else "○", "✕" if k.is_locked() else "–", "", "" if k.dxf.lineweight < 0 else f"{k.dxf.lineweight / 100:.2f}".replace(".", ","))):
                it = QTableWidgetItem(t)
                it.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
                if j == 0 and n == d.calque:
                    f = it.font()
                    f.setBold(True)
                    it.setFont(f)
                if j == 3:
                    it.setIcon(_pastille(_teinte(k.color)))
                if j in (1, 2):
                    it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.tc.setItem(i, j, it)
        self.l_calque.setText(f"Calque courant : {d.calque}. Un clic sur « Vu », « Verrou » ou « Couleur » le modifie.")
        for c, xs in ((self.p_calque, [k.dxf.name for k in ls]), (self.p_type, ["BYLAYER", *sorted(t.dxf.name for t in d.doc.linetypes if t.dxf.name.upper() not in ("BYLAYER", "BYBLOCK"))])):
            c.clear()
            c.addItems(xs)

    def _clic_calque(self, r, c):
        n = self.tc.item(r, 0).text()
        k = self.s.d.doc.layers.get(n)
        if c == 1:
            if n == self.s.d.calque and not k.is_off():
                self._dire("Le calque courant reste visible.", True)
                return
            self.s.d.modifier_calque(n, visible=k.is_off() or k.is_frozen())
        elif c == 2:
            self.s.d.modifier_calque(n, verrouille=not k.is_locked())
        elif c == 3:
            m = QMenu(self)
            for a, t in COULEURS[1:]:
                m.addAction(_pastille(_teinte(a)), t).triggered.connect(lambda _=False, a=a: (self.s.d.modifier_calque(n, couleur=a), self._etat()))
            m.popup(self.tc.viewport().mapToGlobal(self.tc.visualItemRect(self.tc.item(r, c)).bottomLeft()))
        elif c == 4:
            m = QMenu(self)
            for e in EPAISSEURS[1:]:
                m.addAction(f"{e / 100:.2f} mm".replace(".", ",")).triggered.connect(lambda _=False, e=e: (self.s.d.modifier_calque(n, epaisseur=e), self._etat()))
            m.popup(self.tc.viewport().mapToGlobal(self.tc.visualItemRect(self.tc.item(r, c)).bottomLeft()))
        self._etat()

    def _calque_courant(self, r):
        if r >= 0:
            n = self.tc.item(r, 0).text()
            k = self.s.d.doc.layers.get(n)
            if k.is_off() or k.is_frozen() or k.is_locked():
                self._dire("Un calque masqué ou verrouillé ne peut pas devenir courant.", True)
                return
            self.s.d.calque = n
            self._calques()

    @tenter
    def ajouter_calque(self):
        def ok():
            self.s.d.ajouter_calque(nom.text(), c.currentData(), t.currentText(), e.currentData())
            self._etat()

        f = Formulaire(self, "Nouveau calque", ok)
        nom = f.ajouter("Nom *", QLineEdit())
        c = f.ajouter("Couleur", liste([(t, a) for a, t in COULEURS[1:]], 7))
        t = f.ajouter("Type de ligne", liste(sorted(x.dxf.name for x in self.s.d.doc.linetypes if x.dxf.name.upper() not in ("BYLAYER", "BYBLOCK")), "CONTINUOUS"))
        e = f.ajouter("Épaisseur", liste([(f"{x / 100:.2f} mm".replace(".", ","), x) for x in EPAISSEURS[1:]], 25))
        f.exec()

    @tenter
    def retirer_calque(self):
        r = self.tc.currentRow()
        if r >= 0:
            self.s.d.supprimer_calque(self.tc.item(r, 0).text())
            self._etat()

    # -- propriétés

    def _selection(self):
        if self.s is None:
            return
        es, d = self.s.sel, self.s.d
        self._muet = True
        commun = lambda k, x: x[0] if len(set(x)) == 1 else None  # noqa: E731
        if es:
            self.l_sel.setText(f"{len(es)} objets" if len(es) > 1 else {"LINE": "Ligne", "LWPOLYLINE": "Polyligne", "CIRCLE": "Cercle", "ARC": "Arc", "TEXT": "Texte", "MTEXT": "Texte", "DIMENSION": "Cote", "HATCH": "Hachures",
                                                                         "INSERT": "Bloc", "ELLIPSE": "Ellipse", "POINT": "Point"}.get(es[0].dxftype(), es[0].dxftype()))
            v = (commun("layer", [e.dxf.layer for e in es]), commun("color", [e.dxf.get("color", 256) for e in es]), commun("linetype", [e.dxf.get("linetype", "BYLAYER") for e in es]), commun("lineweight", [e.dxf.get("lineweight", -1) for e in es]))
        else:
            self.l_sel.setText("Aucune sélection : ces réglages s'appliquent aux prochains objets.")
            v = (d.calque, d.couleur, d.type_ligne, d.epaisseur)
        self.p_calque.setCurrentIndex(self.p_calque.findText(v[0]) if v[0] else -1)
        self.p_coul.setCurrentIndex(self.p_coul.findData(v[1]) if v[1] is not None else -1)
        self.p_type.setCurrentIndex(next((i for i in range(self.p_type.count()) if v[2] and self.p_type.itemText(i).upper() == v[2].upper()), -1))
        self.p_ep.setCurrentIndex(self.p_ep.findData(v[3]) if v[3] is not None else -1)
        tx = [e for e in es if e.dxftype() in ("TEXT", "MTEXT", "DIMENSION")]
        un = len(es) == 1 and bool(tx)
        self.fp.setRowVisible(self.p_texte, un)
        self.fp.setRowVisible(self.p_haut, bool(tx) and all(e.dxftype() != "DIMENSION" for e in tx) and len(tx) == len(es))
        if un:
            self.p_texte.setText(es[0].text if es[0].dxftype() == "MTEXT" else es[0].dxf.get("text", ""))
        if tx and tx[0].dxftype() != "DIMENSION":
            self.p_haut.setText(ecrire_nombre(round(tx[0].dxf.char_height if tx[0].dxftype() == "MTEXT" else tx[0].dxf.height, 4)))
        g = ""
        if len(es) == 1:
            f = lambda x: f"{x:.2f}".rstrip("0").rstrip(".").replace(".", ",")  # noqa: E731
            c, b = courbe(es[0]), boite(es[0])
            if c:
                g = f"Longueur {f(sum(x.longueur for x in c.elements))} mm"
                x = c.elements[0]
                if len(c.elements) == 1 and hasattr(x, "r"):
                    g += f"\nRayon {f(x.r)} mm\nCentre {f(x.c[0])} ; {f(x.c[1])}"
                elif len(c.elements) == 1:
                    g += f"\nDe {f(x.a[0])} ; {f(x.a[1])}\nÀ {f(x.b[0])} ; {f(x.b[1])}"
            if b:
                g += f"\nEncombrement {f(b[2] - b[0])} × {f(b[3] - b[1])} mm"
        elif len(es) > 1:
            L = [sum(x.longueur for x in c.elements) for e in es if (c := courbe(e))]
            g = f"Longueur cumulée {sum(L):.1f} mm".replace(".", ",") if L else ""
        self.l_geo.setText(g.strip())
        self._muet = False

    def _propriete(self, k, v):
        if getattr(self, "_muet", False) or self.s is None:
            return
        d = self.s.d
        try:
            if self.s.sel:
                self.s.sel = d.proprietes(self.s.sel, **{k: v})
            elif k == "layer":
                d.calque = v
                self._calques()
            else:
                setattr(d, {"color": "couleur", "linetype": "type_ligne", "lineweight": "epaisseur"}[k], v)
        except ErreurCharpente as e:
            self._dire(str(e), True)
        self._etat()
        self.vue.update()

    def _propriete_texte(self, k):
        if getattr(self, "_muet", False) or not self.s or not self.s.sel:
            return
        e, w = self.s.sel[0], self.p_texte if k == "text" else self.p_haut
        try:
            actuel = (e.text if e.dxftype() == "MTEXT" else e.dxf.get("text", "")) if k == "text" else round(e.dxf.char_height if e.dxftype() == "MTEXT" else e.dxf.height, 4)
            v = w.text() if k == "text" else lire_nombre(w.text(), "Hauteur")
            if v and v != actuel:
                self._propriete(k, v)
        except ErreurCharpente as x:
            self._dire(str(x), True)



