from pathlib import Path

from PySide6.QtWidgets import QCheckBox, QFileDialog, QLineEdit, QTabWidget, QVBoxLayout, QWidget

from ...domaine.erreurs import DonneesInvalides
from ...donnees.catalogues import CARACTERISTIQUES_MATERIAU, CARACTERISTIQUES_PROFIL, ecrire_modele, lire_catalogue
from ..composants import (Formulaire, Page, Tableau, bouton, confirmer, ecrire_nombre, information, libelle, ligne, lire_nombre, liste,
                          recherche, tenter)

COURTS = {"profil": ["h", "b", "tw", "tf", "A", "masse", "Iy", "Iz", "Wely", "Wply"], "materiau": ["fy", "fu", "E", "G", "nu", "rho"]}


class PageCatalogues(Page):
    titre = "Matériaux et profilés"
    soustitre = "Catalogue vide à l'installation : importez le vôtre. Le logiciel n'invente aucune caractéristique."

    def construire(self):
        self.actions.addWidget(bouton("Modèle à compléter", self.modele, aide="Fichier CSV vide avec les colonnes attendues"))
        self.actions.addWidget(bouton("Ajouter", self.ajouter))
        self.actions.addWidget(bouton("Importer un catalogue", self.importer, "principal"))
        self.onglets, self.t = QTabWidget(), {}
        for genre, nom in (("profil", "Profilés"), ("materiau", "Matériaux")):
            ref = CARACTERISTIQUES_PROFIL if genre == "profil" else CARACTERISTIQUES_MATERIAU
            t = Tableau((["Famille"] if genre == "profil" else []) + ["Désignation"] + [f"{c} ({ref[c][1]})" for c in COURTS[genre]] + ["Source"])
            t.active.connect(lambda _: self.modifier())
            w = QWidget()
            v = QVBoxLayout(w)
            v.setContentsMargins(0, 12, 0, 0)
            v.setSpacing(10)
            tete = ligne(recherche(t, "Rechercher une désignation"))
            if genre == "profil":
                self.famille = liste([])
                self.famille.setMinimumWidth(150)
                self.famille.currentIndexChanged.connect(lambda _, t=t: t.filtre.definir_colonne(0, self.famille.currentData()))
                tete.insertWidget(1, self.famille)
            v.addLayout(tete)
            v.addWidget(t, 1)
            v.addLayout(ligne(bouton("Voir ou modifier", self.modifier), bouton("Supprimer", self.supprimer, "danger")))
            self.t[genre] = t
            self.onglets.addTab(w, nom)
        self.corps_l.addWidget(self.onglets, 1)
        self.compte = libelle("", "note")
        self.corps_l.addWidget(self.compte)

    @property
    def genre(self):
        return ("profil", "materiau")[self.onglets.currentIndex()]

    def charger(self):
        from ...domaine.unites import convertir

        for genre, t in self.t.items():
            ref = CARACTERISTIQUES_PROFIL if genre == "profil" else CARACTERISTIQUES_MATERIAU
            v = lambda x, c, ref=ref: (convertir(x.caracteristiques[c]["valeur"], x.caracteristiques[c]["unite"], ref[c][1])  # noqa: E731
                                       if c in x.caracteristiques else None)
            t.remplir((x.id, ([x.famille] if genre == "profil" else []) + [x.designation] + [v(x, c) for c in COURTS[genre]] + [x.source])
                      for x in self.n.catalogues.lister(genre))
        fam = self.famille.currentData()
        self.famille.clear()
        self.famille.addItem("Toutes familles", "")
        for x in self.n.catalogues.familles():
            self.famille.addItem(x, x)
        self.famille.setCurrentIndex(max(0, self.famille.findData(fam)))
        self.compte.setText(f"{self.t['profil'].modele.rowCount()} profilé(s), {self.t['materiau'].modele.rowCount()} matériau(x).")

    @tenter
    def modele(self):
        f, _ = QFileDialog.getSaveFileName(self, "Enregistrer le modèle", f"modele_{self.genre}.csv", "CSV (*.csv)")
        if f:
            ecrire_modele(Path(f), self.genre)
            information(self, "Modèle enregistré. Ouvrez-le dans Excel, complétez-le, puis importez-le. Les colonnes inutiles peuvent rester vides.")

    @tenter
    def importer(self):
        genre = self.genre
        f, _ = QFileDialog.getOpenFileName(self, "Importer un catalogue", "", "Catalogues (*.xlsx *.xlsm *.csv)")
        if not f:
            return
        a = lire_catalogue(Path(f), genre)
        intro = f"{len(a.lignes)} ligne(s) exploitable(s)."
        notes = a.erreurs + a.doublons
        if notes:
            intro += "\n\nÀ vérifier :\n" + "\n".join("• " + x for x in notes[:12]) + (f"\n… et {len(notes) - 12} autre(s)." if len(notes) > 12 else "")
        d = Formulaire(self, "Importer un catalogue", lambda: self._importer(genre, a, source.text(), remplacer.isChecked()), "Importer", 600, intro)
        source = d.ajouter("Source *", QLineEdit())
        source.setPlaceholderText("Éditeur, norme de produit, édition")
        remplacer = d.ajouter("", QCheckBox("Mettre à jour les désignations déjà présentes"))
        if d.exec():
            self.charger()
            information(self, self.bilan)

    def _importer(self, genre, a, source, remplacer):
        n, deja = self.n.catalogues.importer(genre, a, source, remplacer)
        self.bilan = f"{n} ajouté(s), {deja} déjà présent(s) " + ("et mis à jour si différents." if remplacer else "et laissés inchangés.")

    def _formulaire(self, x=None):
        genre = self.genre
        ref = CARACTERISTIQUES_PROFIL if genre == "profil" else CARACTERISTIQUES_MATERIAU
        w = {}

        def ok():
            c = {}
            for k, (e, u) in w.items():
                v = lire_nombre(e.text(), ref[k][0])
                if v is not None:
                    if v < 0:
                        raise DonneesInvalides(f"{ref[k][0]} : valeur négative.")
                    c[k] = {"valeur": v, "unite": u}
            if not source.text().strip():
                raise DonneesInvalides("La source est obligatoire.")
            if not x and self.n.catalogues.trouver(genre, des.text()):
                raise DonneesInvalides("Cette désignation existe déjà.")
            self.n.catalogues.enregistrer(genre, des.text(), c, source.text(), fam.text() if fam else "")

        f = Formulaire(self, x.designation if x else "Nouvelle entrée", ok, largeur=460)
        fam = f.ajouter("Famille", QLineEdit(x.famille if x else "")) if genre == "profil" else None
        des = f.ajouter("Désignation *", QLineEdit(x.designation if x else ""))
        des.setReadOnly(bool(x))
        source = f.ajouter("Source *", QLineEdit(x.source if x else ""))
        from PySide6.QtWidgets import QFormLayout

        from ..composants import defilant

        z = QWidget()
        g = QFormLayout(z)
        g.setContentsMargins(0, 0, 8, 0)
        for k, (nom, u) in ref.items():
            c = x.caracteristiques.get(k) if x else None
            unite = c["unite"] if c else u
            e = QLineEdit(ecrire_nombre(c["valeur"]) if c else "")
            w[k] = (e, unite)
            g.addRow(f"{nom} {k} ({unite})", e)
        s = defilant(z)
        s.setMinimumHeight(300)
        f.form.addRow(s)
        if f.exec():
            self.charger()

    @tenter
    def ajouter(self):
        self._formulaire()

    @tenter
    def modifier(self):
        x = next((x for x in self.n.catalogues.lister(self.genre) if x.id == self.t[self.genre].cle()), None)
        if x:
            self._formulaire(x)

    @tenter
    def supprimer(self):
        i = self.t[self.genre].cle()
        if i and confirmer(self, "Supprimer cette entrée du catalogue ?", "Supprimer", danger=True):
            self.n.catalogues.supprimer(self.genre, i)
            self.charger()


