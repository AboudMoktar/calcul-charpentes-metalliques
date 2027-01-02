"""Écran Plans d'exécution : dossier de plans et nomenclatures tirés de la maquette."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QDoubleSpinBox, QFileDialog, QFormLayout, QLineEdit, QSplitter, QTabWidget, QVBoxLayout, QWidget

from ...cao import metal
from ...cao.commandes import Session
from ...cao.document import Dessin
from ...detail.nomenclature import tableaux
from ...detail.pieces import modele_detail
from ...domaine.erreurs import DonneesInvalides
from ..composants import Formulaire, Page, Tableau, bloc, bouton, information, libelle, ligne, lire_nombre, liste, tenter
from ..vue_cao import VueCAO



class PageExecution(Page):
    titre = "Plans d'exécution"
    soustitre = "Plans, nomenclatures, débit et métré tirés de la maquette 3D. Contrôlez chaque plan avant de l'envoyer en atelier."
    exige_projet = True

    def construire(self):
        self.actions.addWidget(bouton("Ajouter une coupe", self.coupe))
        self.actions.addWidget(bouton("Enregistrer le dossier", self.enregistrer, aide="Un PDF de tous les plans, un DXF par plan et les nomenclatures Excel"))
        self.actions.addWidget(bouton("Fichiers NC1", self.nc1, aide="Fabrication numérique, format DSTV : un fichier par repère, relu et comparé à la maquette"))
        self.actions.addWidget(bouton("Produire les plans", self.produire, "principal"))
        s = QSplitter(Qt.Orientation.Horizontal)
        s.setHandleWidth(12)
        s.setChildrenCollapsible(False)
        f = QFormLayout()
        self.format = liste(list(metal.FORMATS), "A3")
        self.rev = QLineEdit("0")
        self.etat = QLineEdit("À vérifier")
        for n, w in (("Format", self.format), ("Révision", self.rev), ("État", self.etat)):
            f.addRow(n, w)
        from ...detail.plans import CONTENU  # la même liste que le dossier : aucun plan ne peut manquer à l'écran

        self.k = {c: QCheckBox(t) for c, t in CONTENU.items()}
        for x in self.k.values():
            x.setChecked(True)
        self.k_cache = QCheckBox("Arêtes cachées")
        self.k_cache.setChecked(True)
        self.t = Tableau(["N°", "Plan", "Échelle"], etirer=1)
        self.t.choisi.connect(self._montrer)
        g, v = bloc("Contenu du dossier", f, *self.k.values(), self.k_cache, self.t)
        v.setStretch(v.count() - 1, 1)
        s.addWidget(g)
        self.onglets = QTabWidget()
        self.onglets.setObjectName("serre")
        w = QWidget()
        wl = QVBoxLayout(w)
        wl.setContentsMargins(0, 8, 0, 0)
        self.vue = VueCAO(lecture=True)
        wl.addWidget(self.vue, 1)
        wl.addLayout(ligne(bouton("Ajuster", lambda: self.vue.s and self.vue.ajuster()), bouton("Modifier dans Dessin 2D", self.modifier), libelle("Molette : zoom. Glisser : déplacer.", "note", False)))
        self.onglets.addTab(w, "Plan")
        self.tables: dict[str, Tableau] = {}
        s.addWidget(self.onglets)
        s.setSizes([360, 860])
        self.corps_l.addWidget(s, 1)
        self.notes = libelle("", "info")
        self.corps_l.addWidget(self.notes)
        self.plans, self._cle, self.d = [], None, None

    def charger(self):
        n = self.n.structure
        self.m = n.charger(self.pid)
        P, _ = n.catalogues(self.m)
        cle = (self.pid, self.m.empreinte(), json.dumps(P, sort_keys=True))
        if cle == self._cle:
            return
        perime = bool(self.plans) and self._cle and self._cle[0] == self.pid
        self._cle, self.d, self.plans = cle, modele_detail(self.m, P), []
        self.t.remplir([])
        self.vue.s = None
        self.vue.update()
        self._nomenclatures()
        t = ["La structure a changé : produisez à nouveau les plans."] if perime else []
        if not self.d.pieces:
            t.append("Dessinez d'abord la structure et donnez un profilé à ses barres.")
        elif not self.m.assemblages:
            t.append("Aucun assemblage défini : les plans montreront les barres jusqu'à la ligne de leurs points, sans platines ni trous.")
        elif bouts := 2 * len(self.m.barres) - len({(a.barre, a.bout) for a in self.m.assemblages}):
            t.append(f"{bouts} bout(s) de barre sans assemblage : leur longueur s'arrête à la ligne des points et n'est pas une longueur de fabrication.")
        self.notes.setText("\n".join([*t, *("• " + a for a in self.d.anomalies[:5])]) or "Choisissez le contenu, puis produisez les plans.")

    def _nomenclatures(self):
        while self.onglets.count() > 1:
            self.onglets.removeTab(1)
        if not self.d.pieces:
            return
        for nom, (c, l) in tableaux(self.d).items():
            t = Tableau(c, etirer=c.index("Coupes") if "Coupes" in c else len(c) - 1)
            t.remplir((i, x) for i, x in enumerate(l))
            self.onglets.addTab(t, nom)

    def _options(self):
        from ...detail.plans import Options

        p = self.n.projets.obtenir(self.pid)
        return Options(self.format.currentData(), p.designation, p.reference, self.n.utilisateur(), self.rev.text().strip() or "0", self.etat.text().strip(), self.k_cache.isChecked())

    @tenter
    def produire(self):
        from ...detail import plans

        choix = tuple(c for c, w in self.k.items() if w.isChecked())
        if not choix:
            raise DonneesInvalides("Cochez au moins un type de plan.")
        d, m, o = self.d, self.m, self._options()
        etats = {i: v.etat for i, v in (self.n.structure.assemblages_connus(self.pid) or {}).items()}
        self.f.lancer("Production des plans", lambda p: plans.dossier(d, m, o, choix, etats, p), self._recus)

    def _recus(self, ps):
        self.plans = ps
        self.t.remplir((i, [p.numero, p.titre, f"1:{p.echelle:g}".replace(".", ",")]) for i, p in enumerate(ps))
        self.onglets.setCurrentIndex(0)
        if ps:
            self.t.selectionner(0)
        self.notes.setText(f"{len(ps)} plans. Un plan n'atteste d'aucune vérification : l'état du calcul figure sur les détails d'assemblage.")

    def _montrer(self, i):
        if i is not None and i < len(self.plans):
            self.vue.ouvrir(Session(Dessin(self.plans[i].doc)))
            self.vue.epaisseurs = True

    @tenter
    def coupe(self):
        from ...detail import plans

        if not self.d or not self.d.pieces:
            raise DonneesInvalides("La maquette est vide.")

        def ok():
            pos, pr = lire_nombre(x.text(), "Position"), pf.value()
            if pos is None:
                raise DonneesInvalides("Donnez la position de la coupe.")
            num = f"{50 + sum(p.numero.startswith('05') for p in self.plans) + 1:03d}"
            p = plans.coupe(self.d, self.m, self._options(), num, ax.currentData(), pos, pr, se.currentData())
            self.plans.append(p)
            self._recus(self.plans)
            self.t.selectionner(len(self.plans) - 1)

        f = Formulaire(self, "Coupe", ok, "Ajouter", intro="Montre les barres rencontrées dans l'épaisseur choisie, vues depuis le plan de coupe.")
        ax = f.ajouter("Plan perpendiculaire à", liste([("X", "x"), ("Y", "y"), ("Z (vue en plan)", "z")]))
        x = f.ajouter("Position (m) *", QLineEdit())
        se = f.ajouter("Regard vers", liste([("Les coordonnées croissantes", 1), ("Les coordonnées décroissantes", -1)]))
        pf = f.ajouter("Profondeur (m)", QDoubleSpinBox())
        pf.setRange(0.05, 500)
        pf.setValue(1)
        f.exec()

    @tenter
    def modifier(self):
        i = self.t.cle()
        if i is None:
            raise DonneesInvalides("Produisez puis choisissez un plan.")
        p = self.plans[i]
        ident = self.n.plans.nouveau_dessin(self.pid, f"{p.numero} {p.titre}"[:120], p.doc, ["Copie d'un plan d'exécution : elle ne suit plus les changements de la structure."])
        self.f.page("Dessin 2D").ouvrir_plan(ident)

    @tenter
    def nc1(self):
        from ...detail import dstv
        from ...detail.pieces import modele_detail

        m, pid = self.n.structure.charger(self.pid), self.pid
        if not m.barres:
            raise DonneesInvalides("Le modèle de structure ne contient aucune barre.")
        d = QFileDialog.getExistingDirectory(self, "Dossier de destination")
        if not d:
            return
        ref = self.n.projets.obtenir(self.pid).reference
        cible = Path(d) / f"{''.join(c if c.isalnum() or c in '-_' else '_' for c in ref)}_nc1_{datetime.now():%Y%m%d_%H%M}"

        def faire(_):
            marque = self.n.structure.marque_export(pid, m)
            fs = dstv.fichiers(modele_detail(m, self.n.structure.catalogues(m)[0]), ref, marque=marque)
            return dstv.enregistrer(fs, cible, marque), len(fs)

        self.f.lancer("Fichiers de fabrication", faire, lambda r: information(self, f"{r[0]} repère(s) sur {r[1]} écrits dans :\n{cible}\n\nLes autres figurent dans « releve.txt », avec la raison de leur refus.\n\n{dstv.AVERTISSEMENT}"))

    @tenter
    def enregistrer(self):
        from ...detail import plans
        from ...rapports.tableurs import excel

        if not self.plans:
            raise DonneesInvalides("Produisez d'abord les plans.")
        d = QFileDialog.getExistingDirectory(self, "Dossier de destination")
        if not d:
            return
        ref = self.n.projets.obtenir(self.pid).reference
        cible = Path(d) / f"{''.join(c if c.isalnum() or c in '-_' else '_' for c in ref)}_plans_{datetime.now():%Y%m%d_%H%M}"
        ps, t = list(self.plans), tableaux(self.d)

        def faire(_):
            r = plans.enregistrer(ps, cible, f"{ref}_" if ref.isalnum() else "")
            excel(t, cible / "nomenclatures.xlsx")
            return r

        self.f.lancer("Enregistrement du dossier", faire, lambda r: information(self, f"{len(ps)} plans et les nomenclatures sont dans :\n{cible}"))
