"""Dialogue d'import des barres d'un IFC : rien n'entre dans le modèle avant votre accord, profilé par profilé."""

from __future__ import annotations

from collections import Counter

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QDialog, QDialogButtonBox, QLineEdit, QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout

from ...detail import ifc
from ...domaine.erreurs import DonneesInvalides
from ...rapports.donnees import nombre_fr
from ...structure.modele import ModeleStructure
from ..composants import bouton, erreur, information, libelle, ligne, lire_nombre, liste


class DialogueIfc(QDialog):
    def __init__(self, page, chemin):
        super().__init__(page)
        self.page = page
        self.setWindowTitle(f"Importer {chemin.name}")
        self.resize(820, 600)
        self.lues, anomalies = ifc.lire(chemin)
        n = page.n
        v = QVBoxLayout(self)
        v.setSpacing(10)
        c = Counter(x.methode for x in self.lues)
        v.addWidget(libelle(f"{len(self.lues)} barres lues : " + ", ".join(f"{k} {t}" for t, k in c.items()) + ". Ce sont des propositions : contrôlez profilés, axes et liaisons avant tout calcul.", "info"))
        if anomalies:
            v.addWidget(libelle("\n".join("• " + a for a in anomalies), "alerte"))
        onglets = QTabWidget()
        self.choix = {}
        for genre, titre, attr in (("profil", "Profilés", "profil"), ("materiau", "Matériaux", "materiau")):
            cat = [(x.designation, x.cle) for x in n.catalogues.lister(genre)]
            compte = Counter(getattr(x, attr) for x in self.lues)
            t = QTableWidget(len(compte), 3)
            t.setHorizontalHeaderLabels(["Lu dans le fichier", "Barres", "Au catalogue"])
            t.verticalHeader().setVisible(False)
            for i, (nom, k) in enumerate(sorted(compte.items())):
                dim = next((x.dimensions for x in self.lues if getattr(x, attr) == nom), {}) if genre == "profil" else {}
                for j, txt in enumerate((nom or "Sans nom", str(k))):
                    it = QTableWidgetItem(txt)
                    it.setFlags(Qt.ItemFlag.ItemIsEnabled)
                    it.setToolTip(", ".join(f"{a} = {b}" for a, b in dim.items()))
                    t.setItem(i, j, it)
                trouve = n.catalogues.trouver(genre, nom) if nom else None
                w = liste([("À définir plus tard", ""), *cat], trouve.cle if trouve else "")
                t.setCellWidget(i, 2, w)
                self.choix[genre, nom] = w
            t.horizontalHeader().setStretchLastSection(True)
            t.setColumnWidth(0, 300)
            onglets.addTab(t, f"{titre} ({len(compte)})")
        t = QTableWidget(len(self.lues), 6)
        t.setHorizontalHeaderLabels(["Barre", "Nature", "Profilé lu", "Matériau", "Longueur (m)", "Axe"])
        t.verticalHeader().setVisible(False)
        for i, x in enumerate(self.lues[:5000]):
            for j, z in enumerate((x.nom, x.nature, x.profil, x.materiau, nombre_fr(x.longueur, 5), x.methode)):
                it = QTableWidgetItem(z)
                it.setFlags(Qt.ItemFlag.ItemIsEnabled)
                t.setItem(i, j, it)
        t.horizontalHeader().setStretchLastSection(True)
        onglets.addTab(t, f"Barres ({len(self.lues)})")
        v.addWidget(onglets, 1)
        self.tol = QLineEdit("0" if c.get("axe du fichier") == len(self.lues) else "300")
        self.tol.setMaximumWidth(90)
        v.addLayout(ligne(libelle("Raccorder les bouts distants de moins de (mm)", retour=False), self.tol))
        self.remplacer = QCheckBox("Remplacer la structure actuelle du projet")
        self.vide = not page.m.barres
        self.remplacer.setVisible(not self.vide)
        v.addWidget(self.remplacer)
        bb = QDialogButtonBox()
        ok = bouton("Ajouter à la structure", self.accepter, "principal")
        ok.setEnabled(bool(self.lues))
        bb.addButton(ok, QDialogButtonBox.ButtonRole.ActionRole)
        bb.addButton(bouton("Annuler"), QDialogButtonBox.ButtonRole.RejectRole)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)

    def accepter(self):
        try:
            tol = (lire_nombre(self.tol.text(), "Distance") or 0) / 1000
            if not 0 <= tol <= 5:
                raise DonneesInvalides("La distance de raccordement doit être comprise entre 0 et 5000 mm.")
            m = ModeleStructure() if self.vide or self.remplacer.isChecked() else self.page.m
            cl = lambda g: {n: w.currentData() for (k, n), w in self.choix.items() if k == g}  # noqa: E731
            r, notes = ifc.vers_modele(m, self.lues, cl("profil"), cl("materiau"), tol)
        except Exception as e:  # noqa: BLE001
            erreur(self, e)
            return
        p = self.page
        p.n.structure.enregistrer(p.pid, r, "Barres importées d'un IFC")
        p.f.page("Structure")._pid = None
        self.accept()
        p.rafraichir()
        information(p, f"{len(r.barres) - len(m.barres)} barres ajoutées, encastrées entre elles, sans appui ni charge : complétez-les dans Structure." + ("\n\n" + "\n".join("• " + x for x in notes[:12]) if notes else ""))
