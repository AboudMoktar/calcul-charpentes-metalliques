from pathlib import Path

from PySide6.QtWidgets import QCheckBox, QFileDialog

from ...calculs.optimisation import RAPPEL
from ...domaine.erreurs import DonneesInvalides
from ...domaine.statuts import ModeCalcul
from ..composants import Page, Tableau, bloc, bouton, confirmer, information, libelle, ligne, liste, recherche, tenter


class PageOptimisation(Page):
    titre = "Optimisation"
    soustitre = "Compare des profilés du catalogue. Chaque variante est recalculée par les moteurs applicables."
    exige_projet = True

    def construire(self):
        self.essai = QCheckBox("Mode essai")
        self.actions.addWidget(self.essai)
        self.actions.addWidget(bouton("Comparer la sélection", self.comparer, "principal"))
        self.element, self.famille = liste([]), liste([])
        self.element.setMinimumWidth(170)
        self.famille.setMinimumWidth(130)
        self.famille.currentIndexChanged.connect(lambda _: self.cat.filtre.definir_colonne(1, self.famille.currentData()))
        self.cat = Tableau(["Profilé", "Famille", "Masse (kg/m)"], multiple=True, etirer=0)
        f, _ = bloc("Profilés à comparer", ligne(libelle("Élément", retour=False), (self.element, 1), etirer_fin=False),
                    ligne(self.famille, (recherche(self.cat, mini=100), 1), etirer_fin=False), self.cat,
                    libelle("Ctrl ou Maj pour en choisir plusieurs.", "note"))
        f.setFixedWidth(360)
        self.t = Tableau(["Profilé", "Masse totale (kg)", "Taux max.", "État", "Détail"])
        self.reserve = libelle(RAPPEL, "info")
        g, _ = bloc("Variantes", self.reserve, self.t, ligne(bouton("Retenir ce profilé", self.retenir), bouton("Exporter en Excel", self.exporter)))
        self.corps_l.addLayout(ligne(f, (g, 1), etirer_fin=False), 1)
        self.c, self.eid = None, None

    def charger(self):
        from ...domaine.unites import convertir

        p = self.n.projets.obtenir(self.pid)
        garde = self.element.currentData()
        self.element.clear()
        for e in p.elements:
            self.element.addItem(e.repere, e.id)
        self.element.setCurrentIndex(max(0, self.element.findData(garde)))
        fam = self.famille.currentData()
        self.famille.clear()
        self.famille.addItem("Toutes familles", "")
        for x in self.n.catalogues.familles():
            self.famille.addItem(x, x)
        self.famille.setCurrentIndex(max(0, self.famille.findData(fam)))
        m = lambda x: x.caracteristiques.get("masse")  # noqa: E731
        self.cat.remplir((x.id, [x.designation, x.famille, convertir(m(x)["valeur"], m(x)["unite"], "kg/m") if m(x) else None])
                         for x in self.n.catalogues.lister("profil"))
        if self.eid not in {e.id for e in p.elements}:
            self.c = None
            self.t.remplir([])
            self.reserve.setText(RAPPEL)

    @tenter
    def comparer(self):
        eid, profils = self.element.currentData(), self.cat.cles()
        if not eid:
            raise DonneesInvalides("Le projet ne contient aucun élément.")
        if not profils:
            raise DonneesInvalides("Sélectionnez au moins un profilé dans la liste.")
        mode = ModeCalcul.ESSAI if self.essai.isChecked() else ModeCalcul.PRODUCTION
        n, pid = self.n, self.pid

        def fini(c):
            self.c, self.eid = c, eid
            r = [RAPPEL] + c.alertes + (["Non traité par les moteurs utilisés : " + ", ".join(c.non_couvert) + "."] if c.non_couvert else [])
            if mode == ModeCalcul.ESSAI:
                r.insert(0, "ESSAI : moteurs non validés, comparaison sans valeur pour un dimensionnement.")
            self.reserve.setText("\n".join(r))
            self.t.remplir((v.profil_id, [v.designation + (" (actuel)" if v.actuel else ""), v.masse_totale, v.taux_max, v.etat, v.detail])
                           for v in c.variantes)

        self.f.lancer("Comparaison des profilés", lambda pr: n.optimisation.comparer(pid, eid, profils, mode, pr), fini)

    @tenter
    def retenir(self):
        v = next((v for v in self.c.variantes if v.profil_id == self.t.cle()), None) if self.c else None
        if v is None:
            return
        if v.etat != "Vérifications satisfaites":
            raise DonneesInvalides(f"{v.designation} : {v.etat.lower()}. Ce profilé ne peut pas être retenu depuis la comparaison.")
        if confirmer(self, f"Affecter {v.designation} à l'élément ? Ses données seront à valider de nouveau, puis à recalculer.", "Retenir"):
            self.n.projets.enregistrer_element(self.pid, self.eid, profil_id=v.profil_id)
            self.f.aller("Éléments structurels")

    @tenter
    def exporter(self):
        if self.c is None:
            raise DonneesInvalides("Lancez d'abord une comparaison.")
        f, _ = QFileDialog.getSaveFileName(self, "Exporter la comparaison", "comparaison.xlsx", "Excel (*.xlsx)")
        if f:
            self.n.rapports.exporter_comparaison(self.c, Path(f))
            information(self, "Comparaison exportée.")
