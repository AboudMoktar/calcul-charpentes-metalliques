from pathlib import Path

from PySide6.QtWidgets import QCheckBox, QFileDialog, QInputDialog, QLineEdit

from ...donnees.projets import STATIQUES
from ..composants import (Formulaire, Page, Tableau, bouton, confirmer, information, ligne, liste, recherche, tenter,
                          zone_texte)


class PageProjets(Page):
    titre = "Projets"
    soustitre = "Double-cliquez sur un projet pour l'ouvrir."

    def construire(self):
        self.actions.addWidget(bouton("Importer un projet", self.importer))
        self.actions.addWidget(bouton("Nouveau projet", self.nouveau, "principal"))
        self.t = Tableau(["Référence", "Désignation", "Client", "Localisation", "Responsable", "État", "Modifié le"], etirer=1)
        self.archives, self.corbeille = QCheckBox("Afficher les archives"), QCheckBox("Corbeille")
        for c in (self.archives, self.corbeille):
            c.toggled.connect(lambda _: self.charger())
        self.corps_l.addLayout(ligne(recherche(self.t, "Rechercher un projet"), self.archives, self.corbeille))
        self.corps_l.addWidget(self.t, 1)
        self.b = {n: bouton(n, a, g) for n, a, g in [
            ("Ouvrir", self.ouvrir, "principal"), ("Modifier", self.modifier, ""), ("Dupliquer", self.dupliquer, ""),
            ("Versions", self.versions, ""), ("Historique", self.historique, ""), ("Exporter", self.exporter, ""),
            ("Archiver", self.archiver, ""), ("Mettre à la corbeille", self.jeter, "danger"),
            ("Restaurer", self.sortir, ""), ("Supprimer définitivement", self.supprimer, "danger")]}
        self.corps_l.addLayout(ligne(*self.b.values()))
        self.t.active.connect(lambda pid: None if self.corbeille.isChecked() else self.f.ouvrir_projet(pid))
        self.t.choisi.connect(lambda _: self._etats())

    def charger(self):
        corb = self.corbeille.isChecked()
        self.archives.setEnabled(not corb)
        self.t.remplir((p.id, [p.reference, p.designation, p.client, p.localisation, p.responsable,
                               "Corbeille" if p.supprime_le else "Archivé" if p.archive else "Actif", p.modifie_le])
                       for p in self.n.projets.lister(archives=self.archives.isChecked(), corbeille=corb))
        self._etats()

    def _etats(self):
        corb, sel = self.corbeille.isChecked(), self.t.cle()
        for n, b in self.b.items():
            b.setVisible((n in ("Restaurer", "Supprimer définitivement")) == corb)
            b.setEnabled(sel is not None)
        if sel and not corb:
            self.b["Archiver"].setText("Désarchiver" if self.n.projets.obtenir(sel).archive else "Archiver")

    def _formulaire(self, p=None):
        champs = {}

        def ok():
            d = {k: (w.toPlainText() if k == "description" else w.currentData() if k == "statique" else w.text())
                 for k, w in champs.items()}
            if p:
                self.n.projets.modifier(p.id, **d)
                self.resultat = p.id
            else:
                self.resultat = self.n.projets.creer(**d).id

        f = Formulaire(self, "Modifier le projet" if p else "Nouveau projet", ok, "Enregistrer" if p else "Créer le projet")
        for k, nom in (("reference", "Référence *"), ("designation", "Désignation *"), ("client", "Client"),
                       ("localisation", "Localisation"), ("responsable", "Responsable")):
            champs[k] = f.ajouter(nom, QLineEdit(getattr(p, k) if p else ""))
        champs["statique"] = f.ajouter("Structure", liste(STATIQUES, p.statique if p else "Non précisé"))
        champs["description"] = f.ajouter("Description", zone_texte(p.description if p else "", 90))
        return f.exec()

    @tenter
    def nouveau(self):
        if self._formulaire():
            self.f.ouvrir_projet(self.resultat)

    @tenter
    def modifier(self):
        if self._formulaire(self.n.projets.obtenir(self.t.cle())):
            if self.t.cle() == self.pid:
                self.f.ouvrir_projet(self.pid, aller=False)
            self.charger()

    @tenter
    def ouvrir(self):
        self.f.ouvrir_projet(self.t.cle())

    @tenter
    def dupliquer(self):
        p = self.n.projets.obtenir(self.t.cle())
        ref, ok = QInputDialog.getText(self, "Dupliquer le projet", "Référence du nouveau projet.\nLes résultats de calcul ne "
                                       "sont pas copiés.", text=f"{p.reference}-copie")
        if ok:
            self.n.projets.dupliquer(p.id, ref)
            self.charger()

    @tenter
    def versions(self):
        from ..dialogues import Versions

        Versions(self, self.n, self.t.cle()).exec()
        self.charger()

    @tenter
    def historique(self):
        from ..dialogues import Historique

        Historique(self, self.n, self.t.cle()).exec()

    @tenter
    def exporter(self):
        p = self.n.projets.obtenir(self.t.cle())
        f, _ = QFileDialog.getSaveFileName(self, "Exporter le projet complet", f"{p.reference}.ccproj", "Projet (*.ccproj)")
        if f:
            self.n.projets.exporter(p.id, Path(f))
            information(self, "Projet exporté avec ses plans, résultats et rapports.\nLes formules des moteurs n'y figurent pas.")

    @tenter
    def importer(self):
        f, _ = QFileDialog.getOpenFileName(self, "Importer un projet", "", "Projet (*.ccproj)")
        if f:
            self.f.ouvrir_projet(self.n.projets.importer(Path(f)).id)

    @tenter
    def archiver(self):
        pid = self.t.cle()
        self.n.projets.archiver(pid, not self.n.projets.obtenir(pid).archive)
        self.charger()

    @tenter
    def jeter(self):
        p = self.n.projets.obtenir(self.t.cle())
        if confirmer(self, f"Mettre « {p.reference} — {p.designation} » à la corbeille ?\nVous pourrez le restaurer.",
                     "Mettre à la corbeille", danger=True):
            self.n.projets.mettre_corbeille(p.id)
            if p.id == self.pid:
                self.f.ouvrir_projet(None)
            self.charger()

    @tenter
    def sortir(self):
        self.n.projets.sortir_corbeille(self.t.cle())
        self.charger()

    @tenter
    def supprimer(self):
        p = self.n.projets.obtenir(self.t.cle())
        ref, ok = QInputDialog.getText(self, "Suppression définitive", "Le projet, ses plans, ses résultats et ses rapports seront "
                                       f"effacés sans retour possible.\nPour confirmer, saisissez la référence exacte : {p.reference}")
        if ok:
            self.n.projets.supprimer_definitivement(p.id, ref)
            self.charger()
