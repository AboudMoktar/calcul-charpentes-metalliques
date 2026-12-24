from PySide6.QtWidgets import QAbstractItemView, QLineEdit

from ...domaine.erreurs import DonneesInvalides
from ...donnees.projets import CATEGORIES
from ..composants import (Formulaire, Page, Tableau, bloc, bouton, confirmer, ecrire_nombre, libelle, ligne, lire_nombre, liste,
                          liste_unites, recherche, tenter)


class PageHypotheses(Page):
    titre = "Hypothèses"
    soustitre = "Chaque valeur porte son unité, sa norme et son origine. Le logiciel n'en ajoute aucune de lui-même."
    exige_projet = True

    def construire(self):
        self.actions.addWidget(bouton("Ajouter une hypothèse", self.ajouter, "principal"))
        self.alerte = libelle("", "alerte")
        self.corps_l.addWidget(self.alerte)
        self.t = Tableau(["Catégorie", "Code", "Libellé", "Valeur", "Unité", "Norme", "Origine"], etirer=6)
        self.t.active.connect(lambda _: self.modifier())
        f, _ = bloc("Hypothèses de calcul", ligne(recherche(self.t)), self.t,
                    ligne(bouton("Modifier", self.modifier), bouton("Supprimer", self.supprimer, "danger")))
        self.tn = Tableau(["Norme", "Édition", "Retenue"], etirer=0)
        self.tn.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tn.active.connect(lambda _: self.basculer())
        g, _ = bloc("Normes du projet", self.tn, ligne(bouton("Retenir ou retirer", self.basculer)),
                    ligne(bouton("Préciser l'édition", self.editer_norme), bouton("Nouvelle norme", self.nouvelle_norme)))
        g.setFixedWidth(370)
        self.corps_l.addLayout(ligne((f, 1), g, etirer_fin=False), 1)

    def charger(self):
        self.p = self.n.projets.obtenir(self.pid)
        a = self.n.projets.alertes_normes(self.pid)
        self.alerte.setText("\n".join(a))
        self.alerte.setVisible(bool(a))
        self.t.remplir((h.code, [h.categorie, h.code, h.libelle, h.valeur["v"], h.unite, h.norme_code or "—", h.origine])
                       for h in self.p.hypotheses)
        self.retenues = {x.norme_code for x in self.p.normes}
        self.tn.remplir((x.code, [x.code, x.edition, "Oui" if x.code in self.retenues else ""]) for x in self.n.projets.normes())

    def _formulaire(self, h=None):
        def ok():
            t = valeur.text().strip()
            try:
                v = lire_nombre(t, "Valeur")
            except Exception:
                v = t
            if v == t and unite.currentText().strip() not in ("-", ""):
                raise DonneesInvalides("Une valeur avec unité doit être un nombre.")
            if not h and code.text().strip() in {x.code for x in self.p.hypotheses}:
                raise DonneesInvalides("Ce code existe déjà dans le projet.")
            self.n.projets.enregistrer_hypothese(
                self.pid, categorie=cat.currentData(), code=code.text(), libelle=lib.text(), valeur=v,
                unite=unite.currentText().strip() or "-", norme_code=norme.currentData(), origine=origine.text())

        f = Formulaire(self, "Modifier l'hypothèse" if h else "Nouvelle hypothèse", ok)
        cat = f.ajouter("Catégorie", liste(CATEGORIES, h.categorie if h else None))
        code = f.ajouter("Code *", QLineEdit(h.code if h else ""))
        code.setPlaceholderText("Court, sans espace. Exemple : VENT_BASE")
        code.setReadOnly(bool(h))
        lib = f.ajouter("Libellé *", QLineEdit(h.libelle if h else ""))
        valeur = f.ajouter("Valeur *", QLineEdit(ecrire_nombre(h.valeur["v"]) if h else ""))
        unite = f.ajouter("Unité", liste_unites(h.unite if h else "-"))
        norme = f.ajouter("Norme", liste([("Aucune", None)] + [(c, c) for c in sorted(self.retenues)], h.norme_code if h else None))
        origine = f.ajouter("Origine *", QLineEdit(h.origine if h else ""))
        origine.setPlaceholderText("Article de norme, cahier des charges, étude…")
        return f.exec()

    @tenter
    def ajouter(self):
        if self._formulaire():
            self.charger()

    @tenter
    def modifier(self):
        h = next((x for x in self.p.hypotheses if x.code == self.t.cle()), None)
        if h and self._formulaire(h):
            self.charger()

    @tenter
    def supprimer(self):
        c = self.t.cle()
        if c and confirmer(self, f"Supprimer l'hypothèse {c} ? Les résultats qui l'utilisent deviendront périmés.", "Supprimer", danger=True):
            self.n.projets.supprimer_hypothese(self.pid, c)
            self.charger()

    @tenter
    def basculer(self):
        c = self.tn.cle()
        if c:
            self.n.projets.definir_normes(self.pid, sorted(self.retenues ^ {c}))
            self.charger()

    def _norme(self, x=None):
        w = {}

        def ok():
            self.n.projets.enregistrer_norme(*(w[k].currentText() if k == "famille" else w[k].text()
                                               for k in ("code", "intitule", "edition", "famille")))

        f = Formulaire(self, "Norme", ok, intro="Indiquez l'édition exacte appliquée, annexe nationale comprise : elle est reprise dans les rapports.")
        w["code"] = f.ajouter("Code *", QLineEdit(x.code if x else ""))
        w["code"].setReadOnly(bool(x))
        w["intitule"] = f.ajouter("Intitulé *", QLineEdit(x.intitule if x else ""))
        w["edition"] = f.ajouter("Édition *", QLineEdit("" if not x or x.edition == "À préciser" else x.edition))
        w["famille"] = f.ajouter("Famille *", liste(["Eurocodes", "CM66 / NV65"], x.famille if x else "Eurocodes", libre=True))
        if f.exec():
            self.charger()

    @tenter
    def editer_norme(self):
        x = next((x for x in self.n.projets.normes() if x.code == self.tn.cle()), None)
        if x:
            self._norme(x)

    @tenter
    def nouvelle_norme(self):
        self._norme()
