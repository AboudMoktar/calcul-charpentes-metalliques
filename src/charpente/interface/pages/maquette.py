"""Écran Maquette 3D : pièces solides, explorateur, propriétés, interférences, exports STEP et IFC."""

from __future__ import annotations

import html
import json
from collections import defaultdict
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QFileDialog, QMenu, QSplitter, QTextBrowser, QTreeWidget, QTreeWidgetItem

from ...detail.pieces import PLATS, PROFILES, SOUDURES, modele_detail
from ...domaine.erreurs import DonneesInvalides
from ...rapports.donnees import nombre_fr
from ..composants import Page, bloc, bouton, ecrire_nombre, information, libelle, ligne, liste, tenter
from ..vue3d import VUES
from ..vue_solide import FAMILLES, VueSolide


class PageMaquette(Page):
    titre = "Maquette 3D"
    soustitre = "Une pièce représentée n'est pas une pièce vérifiée."
    exige_projet = True

    def construire(self):
        ex, menu = bouton("Exporter     "), QMenu(self)
        for nom, a in (("IFC4 (maquette BIM)", self.ifc), ("STEP (solides exacts)", self.step), ("Image PNG de la vue", self.image)):
            menu.addAction(nom).triggered.connect(lambda _=False, a=a: a())
        ex.setMenu(menu)
        self.actions.addWidget(bouton("Importer un IFC", self.importer_ifc))
        self.actions.addWidget(bouton("Chercher les interférences", self.interferences))
        self.actions.addWidget(bouton("Contrôler le montage", self.montage, aide="Rondelles à plat, passage d'une douille, mise en place des vis, jeu entre pièces voisines sans lien"))
        self.actions.addWidget(ex)
        s = QSplitter(Qt.Orientation.Horizontal)
        s.setHandleWidth(12)
        s.setChildrenCollapsible(False)
        self.arbre = QTreeWidget()
        self.arbre.setHeaderHidden(True)
        self.arbre.setSelectionMode(QTreeWidget.SelectionMode.ExtendedSelection)
        self.arbre.itemSelectionChanged.connect(self._depuis_arbre)
        self.arbre.itemDoubleClicked.connect(lambda i, _: self.vue.ajuster(self._ids(i)))
        self.classement = liste([("Par nature", "nature"), ("Par groupe", "groupe"), ("Par profilé", "designation"), ("Par repère", "repere")])
        self.classement.currentIndexChanged.connect(lambda _: self._arbre())
        g, _ = bloc("Explorateur", self.classement, self.arbre)
        s.addWidget(g)
        self.vue = VueSolide()
        self.vue.piece_choisie.connect(self._depuis_vue)
        self.c_vue = liste(list(VUES), "3D")
        self.c_vue.activated.connect(lambda _: self.vue.definir_vue(self.c_vue.currentData()))
        self.k = {}
        for f in FAMILLES:
            c = QCheckBox(f)
            c.setChecked(True)
            c.toggled.connect(lambda v, f=f: self._masquer(f, v))
            self.k[f] = c
        self.k_rep = QCheckBox("Repères")
        self.k_rep.toggled.connect(lambda v: (setattr(self.vue, "reperes", v), self.vue.update()))
        self.b_iso = bouton("Isoler", self.isoler, aide="N'affiche que la sélection. Un second appui rétablit tout.")
        self.couleur = liste([("Couleurs : nature", ""), ("Couleurs : contrôles", "etat")])
        self.couleur.currentIndexChanged.connect(lambda _: self._colorer())
        self.coupe = liste([("Sans coupe", None), ("Coupe X, vers +", (0, 1)), ("Coupe X, vers −", (0, -1)), ("Coupe Y, vers +", (1, 1)), ("Coupe Y, vers −", (1, -1)), ("Coupe Z, vers le haut", (2, 1)), ("Coupe Z, vers le bas", (2, -1))])
        from PySide6.QtWidgets import QSlider

        self.position = QSlider(Qt.Orientation.Horizontal)
        self.position.setRange(0, 1000)
        self.position.setValue(500)
        self.position.setFixedWidth(150)
        self.position.setEnabled(False)
        self.coupe.currentIndexChanged.connect(lambda _: self._couper())
        self.position.valueChanged.connect(lambda _: self._couper())
        self.l_coupe = libelle("", "note", False)
        c, v = bloc("", ligne(self.c_vue, bouton("Ajuster", lambda: self.vue.ajuster(self.vue.sel or None)), self.b_iso, *self.k.values(), self.k_rep), self.vue,
                    ligne(self.couleur, self.coupe, self.position, self.l_coupe))
        v.setStretch(1, 1)
        s.addWidget(c)
        self.fiche = QTextBrowser()
        d, _ = bloc("Propriétés", self.fiche, ligne(bouton("Modifier dans Structure", self.modifier)))
        s.addWidget(d)
        s.setSizes([230, 760, 260])
        self.corps_l.addWidget(s, 1)
        self.notes = libelle("", "info")
        self.corps_l.addWidget(self.notes)
        self._cle, self.d = None, None

    def charger(self):
        n = self.n.structure
        self.m = n.charger(self.pid)
        P, _ = n.catalogues(self.m)
        cle = (self.pid, self.m.empreinte(), json.dumps(P, sort_keys=True))  # valeurs comprises : un profilé corrigé sous le même nom change les pièces
        if cle != self._cle:
            neuf = self._cle is None or self._cle[0] != self.pid
            self.d, self._cle = modele_detail(self.m, P), cle
            self.m = self.d.modele or self.m  # bracons compris
            self.vue.isolees = None
            self.b_iso.setText("Isoler")
            self.vue.definir(self.d, ajuster=neuf)
            self._arbre()
            self._couper()
        else:
            self.m = self.d.modele or self.m
        self._colorer()
        self._noter()

    def _noter(self):
        a = self.d.anomalies
        if self.couleur.currentData() == "etat":
            self.notes.setText("Vert : contrôles réalisés satisfaits. Rouge : non satisfait. Jaune : vérification incomplète ou impossible. Gris : non vérifié, ou analyse périmée. Orangé : sélection.")
            return
        t = [f"{sum(p.genre in PROFILES for p in self.d.pieces)} profilés, {sum(p.genre in PLATS for p in self.d.pieces)} plats, {nombre_fr(sum(p.masse for p in self.d.pieces if p.genre in (*PROFILES, *PLATS)) / 1000, 4)} t. "
             "Les bouts sans assemblage défini s'arrêtent à la ligne des points."] if self.d.pieces else ["Dessinez d'abord la structure et donnez un profilé à ses barres."]
        self.notes.setText("\n".join(t + ["• " + x for x in a[:6]] + ([f"… et {len(a) - 6} autres remarques."] if len(a) > 6 else [])))

    # -- explorateur

    def _arbre(self):
        if self.d is None:
            return
        self._bloque = True
        self.arbre.clear()
        k, groupes = self.classement.currentData(), {b.id: b.groupe for b in self.m.barres}
        dossiers = defaultdict(list)
        for p in self.d.pieces:
            if p.genre in PROFILES:
                dossiers[(groupes.get(p.id) if k == "groupe" else getattr(p, k)) or {"nature": "Sans nature", "groupe": "Sans groupe"}.get(k, "—")].append(p)
        portees = defaultdict(list)
        for p in self.d.pieces:
            if p.genre in PLATS:
                portees[p.barre].append(p)
        self._items = {}
        for nom, ps in sorted(dossiers.items()):
            t = QTreeWidgetItem([f"{nom} ({len(ps)})"])
            self.arbre.addTopLevelItem(t)
            for p in ps:
                i = QTreeWidgetItem([f"{p.id}   {p.designation}"])
                i.setData(0, Qt.ItemDataRole.UserRole, p.id)
                t.addChild(i)
                self._items[p.id] = i
                for q in portees[p.id]:
                    j = QTreeWidgetItem([f"{q.repere}   {q.genre} {q.designation}"])
                    j.setData(0, Qt.ItemDataRole.UserRole, q.id)
                    i.addChild(j)
                    self._items[q.id] = j
        self._bloque = False

    def _ids(self, i) -> set[str]:
        r = {i.data(0, Qt.ItemDataRole.UserRole)} - {None}
        for k in range(i.childCount()):
            r |= self._ids(i.child(k))
        return r

    def _depuis_arbre(self):
        if getattr(self, "_bloque", False):
            return
        ids = set()
        for i in self.arbre.selectedItems():
            ids |= self._ids(i) if i.data(0, Qt.ItemDataRole.UserRole) is None else {i.data(0, Qt.ItemDataRole.UserRole)}
        self.vue.choisir(ids)
        self._fiche()

    def _depuis_vue(self, ids):
        self._bloque = True
        self.arbre.clearSelection()
        for i in ids:
            if i in self._items:
                self._items[i].setSelected(True)
                self.arbre.scrollToItem(self._items[i])
        self._bloque = False
        self._fiche()

    # -- propriétés

    def _fiche(self):
        ps = [p for p in self.d.pieces if p.id in self.vue.sel]
        if not ps:
            self.fiche.setHtml("<p style='color:#4C6070'>Choisissez une pièce dans la vue ou dans l'explorateur. Ctrl pour en ajouter.</p>")
            return
        n = nombre_fr
        if len(ps) > 1:
            r = [("Pièces", str(len(ps))), ("Masse", f"{n(sum(p.masse for p in ps), 5)} kg"), ("Longueur de profilés", f"{n(sum(p.longueur for p in ps if p.genre in PROFILES) / 1000, 5)} m")]
        else:
            p = ps[0]
            r = [("Identifiant", p.id), ("Type", p.genre), ("Repère", p.repere), ("Désignation", p.designation), ("Matériau", p.materiau), ("Nature", p.nature), ("Portée par", p.barre if p.barre != p.id else ""),
                 ("Assemblage", p.assemblage), ("Longueur", f"{n(p.longueur, 6)} mm" if p.genre in PROFILES else ""), ("Masse", f"{n(p.masse, 4)} kg"), ("Origine", " ; ".join(n(round(float(v) / 1000, 4)) for v in p.origine) + " m"),
                 ("Axe", " ; ".join(n(round(float(v), 3)) for v in p.R[0]))]
            if p.genre in PROFILES:
                b = self.m.barre(p.id)
                li = lambda x: "encastrée" if not x else "libre " + "/".join(x)  # noqa: E731
                r += [("Points", f"{b.i} → {b.j}"), ("Rotation", f"{n(b.angle)}°"), ("Liaison à l'origine", li(b.relache_i)), ("Liaison à l'extrémité", li(b.relache_j)), ("Groupe", b.groupe),
                      ("Décalage y ; z", f"{n(b.decalage_y)} ; {n(b.decalage_z)} mm" if b.decalage_y or b.decalage_z else ""), ("Perçages", str(len(p.percages)) if p.percages else ""),
                      ("Assemblages", ", ".join(a.id for a in self.m.assemblages if p.id in (a.barre, a.support)))]
                v = (self.n.structure.verifications_connues(self.pid) or {}).get(p.id)
                r.append(("Vérification EC3", f"{v.etat}, taux {n(v.taux, 3)}" if v and v.taux is not None else v.etat if v else "Non réalisée"))
                r += [(k, f"{ecrire_nombre(round(x, 3))} mm") for k, x in p.dimensions.items()]
        self.fiche.setHtml("<table cellspacing='0' cellpadding='3' width='100%'>" + "".join(f"<tr><td style='color:#4C6070; white-space:nowrap'>{a}</td><td>{html.escape(str(b))}</td></tr>" for a, b in r if b) + "</table>")

    # -- affichage

    def _masquer(self, f, v):
        self.vue.masques = self.vue.masques - {f} if v else self.vue.masques | {f}
        self.vue._construire()

    @tenter
    def isoler(self):
        if self.vue.isolees is None and not self.vue.sel:
            raise DonneesInvalides("Choisissez d'abord les pièces à isoler.")
        self.vue.isolees = set(self.vue.sel) if self.vue.isolees is None else None
        self.b_iso.setText("Tout afficher" if self.vue.isolees else "Isoler")
        self.vue._construire()
        self.vue.ajuster()

    def _colorer(self):
        if self.couleur.currentData() == "etat":
            s = self.n.structure
            e = {i: v.etat for i, v in (s.verifications_connues(self.pid) or {}).items()}
            e |= {i: v.etat for i, v in (s.assemblages_connus(self.pid) or {}).items()}
            self.vue.etats = e
            self.l_coupe.setText("")
        else:
            self.vue.etats = None
            self.l_coupe.setText("")
        self.vue.colorer()
        self._noter()

    def _couper(self):
        c = self.coupe.currentData()
        self.position.setEnabled(c is not None)
        if c is None or not len(self.vue._tri):
            self.vue.coupe = None
        else:
            v = self.vue._tri[..., c[0]]
            x = float(v.min() + (v.max() - v.min()) * self.position.value() / 1000)
            self.vue.coupe = (c[0], x, c[1])
            self.l_coupe.setText(f"{'XYZ'[c[0]]} = {nombre_fr(round(x / 1000, 3))} m")
        self.vue.redessiner()

    # -- actions

    @tenter
    def modifier(self):
        ids = {p.barre or p.id for p in self.d.pieces if p.id in self.vue.sel} & {b.id for b in self.m.barres}
        if not ids:
            raise DonneesInvalides("Choisissez une barre.")
        self.f.aller("Structure")
        s = self.f.page("Structure")
        s.vue.choisir(ids)
        s.modifier_barres(sorted(ids))

    @tenter
    def interferences(self):
        from ...detail import solides

        d = self.d
        if not d.pieces:
            raise DonneesInvalides("Aucune pièce à contrôler.")

        def fini(r):
            if not r:
                information(self, "Aucune interférence entre pièces d'acier, boulons compris.", "Interférences")
                return
            self.vue.choisir({x for i in r for x in (i.a, i.b)})
            t = "\n".join(f"{i.a} et {i.b} : {nombre_fr(i.volume / 1000, 3)} cm³" for i in r[:18])
            information(self, f"{len(r)} interférence(s), pièces mises en évidence dans la vue.\n\n{t}" + ("\n…" if len(r) > 18 else ""), "Interférences")

        self.f.lancer("Recherche des interférences", lambda p: solides.interferences(d, avance=p), fini)

    @tenter
    def montage(self):
        from ...detail import montage

        d = self.d
        if not d or not d.pieces:
            raise DonneesInvalides("Aucune pièce à contrôler.")

        def fini(r):
            if not r:
                information(self, f"Aucun défaut de montage trouvé. Douille supposée de 1,5 fois le surplat, {montage.JEU_PIECES:g} mm entre pièces sans lien : à confirmer avec l'outillage de l'atelier.", "Montage")
                return
            self.vue.choisir({x for i in r for x in (i.piece, i.voisine)})
            t = "\n".join(f"{i.genre} : {i.piece}, près de {i.voisine} ({i.detail})" for i in r[:18])
            information(self, f"{len(r)} défaut(s) de montage, pièces mises en évidence dans la vue.\n\n{t}" + ("\n…" if len(r) > 18 else ""), "Montage")

        self.f.lancer("Contrôle du montage", lambda p: montage.controler(d, avance=p), fini)

    def _cible(self, titre, nom, filtre):
        if not self.d or not self.d.pieces:
            raise DonneesInvalides("Aucune pièce à exporter.")
        ref = self.n.projets.obtenir(self.pid).reference
        f, _ = QFileDialog.getSaveFileName(self, titre, f"{ref}{nom}", filtre)
        return Path(f) if f else None

    @tenter
    def step(self):
        from ...detail import solides

        c, d = self._cible("Exporter en STEP", ".step", "STEP (*.step)"), self.d
        if c:
            marque = self.n.structure.marque_export(self.pid, self.m)
            self.f.lancer("Export STEP", lambda p: solides.exporter_step(d, c, avance=p, marque=marque), lambda n: information(self, f"{n} pièces enregistrées dans {c.name}. Les soudures ne sont pas exportées."))

    @tenter
    def ifc(self):
        from ...detail import ifc

        c = self._cible("Exporter en IFC", ".ifc", "IFC (*.ifc)")
        if c:
            p = self.n.projets.obtenir(self.pid)
            n = ifc.exporter(self.d, self.m, c, p.reference, p.designation, self.n.utilisateur(), cle=self.pid, marque=self.n.structure.marque_export(self.pid, self.m))
            information(self, f"{n} pièces enregistrées dans {c.name}.")

    @tenter
    def importer_ifc(self):
        from .import_ifc import DialogueIfc

        f, _ = QFileDialog.getOpenFileName(self, "Importer un IFC", "", "IFC (*.ifc)")
        if f:
            DialogueIfc(self, Path(f)).exec()

    @tenter
    def image(self):
        c = self._cible("Enregistrer l'image", ".png", "Image (*.png)")
        if c and not self.vue.image(facteur=2.0).save(str(c)):
            raise DonneesInvalides("L'image n'a pas pu être enregistrée.")


__all__ = ["PageMaquette", "SOUDURES"]
