from PySide6.QtWidgets import QLineEdit, QSpinBox

from ...domaine.erreurs import DonneesInvalides
from ..composants import (Formulaire, Page, Tableau, bouton, confirmer, ecrire_nombre, information, libelle, ligne, lire_nombre,
                          liste, recherche, tenter)

NATURES = ["Poutre", "Poteau", "Panne", "Lisse", "Traverse", "Arbalétrier", "Contreventement", "Diagonale", "Montant", "Membrure supérieure", "Membrure inférieure", "Sablière", "Potelet", "Jambage", "Linteau", "Buton", "Solive", "Poutre de plancher", "Poutre de roulement", "Corbeau", "Assemblage"]
SOLLICITATIONS = ["Traction", "Compression", "Flexion", "Flexion composée", "Cisaillement", "Torsion"]


class PageElements(Page):
    titre = "Éléments structurels"
    soustitre = "Seuls les éléments dont les données sont validées peuvent être calculés."
    exige_projet = True

    def construire(self):
        self.actions.addWidget(bouton("Ajouter un élément", self.ajouter, "principal"))
        self.t = Tableau(["Repère", "Nature", "Fonction", "Profilé", "Matériau", "Longueur", "Unité", "Qté", "Sollicitations",
                          "Données", "Source"], multiple=True)
        self.t.active.connect(lambda _: self.modifier())
        self.t.choisi.connect(lambda _: self._detail())
        self.corps_l.addLayout(ligne(recherche(self.t, "Rechercher un élément")))
        self.corps_l.addWidget(self.t, 1)
        self.detail = libelle("", "info")
        self.corps_l.addWidget(self.detail)
        self.corps_l.addLayout(ligne(
            bouton("Valider les données", self.valider, "principal", "Atteste que les données de l'élément ont été contrôlées"),
            bouton("Modifier", self.modifier), bouton("Données des moteurs", self.donnees),
            bouton("Calculer", self.calculer), bouton("Supprimer", self.supprimer, "danger")))

    def charger(self):
        self.p = self.n.projets.obtenir(self.pid)
        self.par_id = {e.id: e for e in self.p.elements}
        self.t.remplir((e.id, [e.repere, e.nature, e.fonction, e.profil.designation if e.profil else None,
                               e.materiau.designation if e.materiau else None, e.longueur, e.longueur_unite, e.quantite,
                               ", ".join(e.sollicitations or []), "Validées" if e.valide else "À valider", e.source])
                       for e in self.p.elements)
        self._detail()

    def _detail(self):
        e = self.par_id.get(self.t.cle())
        if e is None:
            self.detail.setText("Ajoutez un élément, ou créez-en depuis un plan." if not self.par_id else "Sélectionnez un élément.")
            return
        plans = {x.id: x.statut for x in self.p.plans}
        pb = self.n.projets.problemes_element(e, plans)
        plan = self.n.calculs.planifier(self.pid, e.id)
        t = [f"{e.repere} : " + (f"données validées par {e.valide_par} le {e.valide_le:%d/%m/%Y}." if e.valide else "données à valider.")] + pb
        t.append("Moteurs prévus : " + ", ".join(f"{x.moteur_id}{'' if x.executable else ' (indisponible)'}" for x in plan.etapes) + "."
                 if plan.etapes else "Aucun moteur affecté par la matrice de routage.")
        self.detail.setText("\n".join(t))

    def _formulaire(self, e=None):
        cat = self.n.catalogues
        profils = [(f"{x.designation}  ({x.famille})", x.id) for x in cat.lister("profil")]
        mats = [(x.designation, x.id) for x in cat.lister("materiau")]

        def ok():
            self.n.projets.enregistrer_element(
                self.pid, e.id if e else None, repere=repere.text(), nature=nature.currentText().strip(),
                fonction=fonction.text().strip(), configuration=config.text().strip(),
                sollicitations=[x.strip() for x in soll.currentText().split(",") if x.strip()],
                profil_id=profil.currentData(), materiau_id=mat.currentData(), longueur=lire_nombre(lg.text(), "Longueur"),
                longueur_unite=lu.currentData(), quantite=qte.value(), appuis=appuis.text().strip())

        f = Formulaire(self, f"Élément {e.repere}" if e else "Nouvel élément", ok, intro="" if profils else
                       "Le catalogue de profilés est vide : importez le vôtre dans « Matériaux et profilés ».")
        repere = f.ajouter("Repère *", QLineEdit(e.repere if e else ""))
        nature = f.ajouter("Nature *", liste(NATURES, e.nature if e else "", libre=True))
        fonction = f.ajouter("Fonction structurelle", QLineEdit(e.fonction if e else ""))
        config = f.ajouter("Configuration", QLineEdit(e.configuration if e else ""))
        soll = f.ajouter("Sollicitations", liste(SOLLICITATIONS, ", ".join(e.sollicitations or []) if e else "", libre=True))
        soll.setToolTip("Plusieurs sollicitations : séparez-les par une virgule")
        profil = f.ajouter("Profilé *", liste([("À définir", None), *profils], e.profil_id if e else None))
        mat = f.ajouter("Matériau *", liste([("À définir", None), *mats], e.materiau_id if e else None))
        lg, lu = QLineEdit(ecrire_nombre(e.longueur) if e else ""), liste(["m", "cm", "mm"], e.longueur_unite if e else "m")
        f.form.addRow("Longueur *", ligne((lg, 1), lu, etirer_fin=False))
        qte = f.ajouter("Quantité", QSpinBox())
        qte.setRange(1, 99999)
        qte.setValue(e.quantite if e else 1)
        appuis = f.ajouter("Conditions d'appui", QLineEdit(e.appuis if e else ""))
        return f.exec()

    @tenter
    def ajouter(self):
        if self._formulaire():
            self.charger()

    @tenter
    def modifier(self):
        e = self.par_id.get(self.t.cle())
        if e and self._formulaire(e):
            self.charger()

    @tenter
    def valider(self):
        ids = self.t.cles()
        if not ids:
            return
        noms = ", ".join(self.par_id[i].repere for i in ids)
        if confirmer(self, f"Attestez-vous avoir contrôlé les données de : {noms} ?", "Valider les données"):
            pb = []
            for i in ids:
                try:
                    self.n.projets.valider_element(i, self.n.utilisateur())
                except DonneesInvalides as x:
                    pb.append(str(x))
            self.charger()
            if pb:
                raise DonneesInvalides(pb)

    @tenter
    def donnees(self):
        from ..dialogues import DonneesMoteurs

        i = self.t.cle()
        if i:
            m = [x.moteur_id for x in self.n.calculs.planifier(self.pid, i).etapes]
            if not m:
                information(self, "Aucun moteur n'est affecté à cet élément. Complétez la matrice de routage dans « Moteurs de calcul ».")
            elif DonneesMoteurs(self, self.n, self.pid, i, m).exec():
                self.charger()

    @tenter
    def calculer(self):
        if self.t.cles():
            self.f.page("Résultats").lancer_calcul(self.t.cles())

    @tenter
    def supprimer(self):
        ids = self.t.cles()
        if ids and confirmer(self, "Supprimer : " + ", ".join(self.par_id[i].repere for i in ids) +
                             " ?\nLes résultats déjà calculés restent dans l'historique.", "Supprimer", danger=True):
            for i in ids:
                self.n.projets.supprimer_element(i)
            self.charger()
