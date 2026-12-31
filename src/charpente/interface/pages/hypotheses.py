from datetime import date

from PySide6.QtWidgets import QAbstractItemView, QCheckBox, QFormLayout, QLineEdit, QWidget

from ...domaine.erreurs import DonneesInvalides
from ...donnees.projets import CATEGORIES
from ...normes.referentiels import DOMAINES, PARAMETRES, Annexe
from ...structure.combinaisons import PSI
from ..composants import (Formulaire, Page, Tableau, bloc, bouton, confirmer, defilant, ecrire_nombre, information, libelle, ligne, lire_nombre, liste,
                          liste_unites, recherche, tenter)


class PageHypotheses(Page):
    titre = "Hypothèses"
    soustitre = "Chaque valeur porte son unité, sa norme et son origine. Le logiciel n'en ajoute aucune de lui-même."
    exige_projet = True

    def construire(self):
        self.actions.addWidget(bouton("Référentiels", self.referentiels))
        self.actions.addWidget(bouton("Annexe nationale", self.annexe))
        self.actions.addWidget(bouton("Ajouter une hypothèse", self.ajouter, "principal"))
        self.alerte = libelle("", "alerte")
        self.corps_l.addWidget(self.alerte)
        self.l_annexe = libelle("", "info")
        self.corps_l.addWidget(self.l_annexe)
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
        self.l_annexe.setText(self.n.structure.charger(self.pid).annexe.avertissement())
        a = self.n.projets.alertes_normes(self.pid)
        self.alerte.setText("\n".join(a))
        self.alerte.setVisible(bool(a))
        self.t.remplir((h.code, [h.categorie, h.code, h.libelle, h.valeur["v"], h.unite, h.norme_code or "—", h.origine])
                       for h in self.p.hypotheses)
        self.retenues = {x.norme_code for x in self.p.normes}
        self.tn.remplir((x.code, [x.code, x.edition, "Oui" if x.code in self.retenues else ""]) for x in self.n.projets.normes())

    @tenter
    def referentiels(self):
        """Ce que le logiciel sait calculer, texte par texte, et ce qui reste à écrire."""
        f = Formulaire(self, "Référentiels réglementaires", lambda: None, "Fermer", 1120,
                       "Les textes ne se mélangent jamais. « Opérationnel » vaut dans les limites écrites en face. « Non réalisé » : aucun calcul n'existe, l'emplacement est seulement prévu.")
        t = Tableau(["Référentiel", "Domaine", "Texte", "État", "Limites"], etirer=4)
        t.setMinimumHeight(380)
        t.remplir((d.cle, [d.referentiel, d.nom, d.texte, d.statut, d.limites]) for d in DOMAINES.values())
        f.form.addRow(t)
        f.exec()

    @tenter
    def annexe(self):
        s = self.n.structure
        m = s.charger(self.pid)
        a, w = m.annexe, {}

        def ok():
            v = {}
            for k, p in PARAMETRES.items():
                x = lire_nombre(w[k].text(), p.nom)
                if x is not None and abs(x - p.recommande) > 1e-9:
                    v[k] = x
            psi = {}
            for k, ws in wp.items():
                x = tuple(lire_nombre(z.text(), k) for z in ws)
                if None in x:
                    raise DonneesInvalides(f"{k} : trois valeurs ψ attendues.")
                if x != tuple(map(float, PSI[k])):
                    psi[k] = x
            if conf.isChecked() and not (nom.text().strip() and self.n.utilisateur()):
                raise DonneesInvalides("Pour confirmer, nommez l'annexe et renseignez votre nom dans « Paramètres ».")
            try:
                neuf = Annexe(nom=nom.text().strip(), edition=ed.text().strip(), confirmee=conf.isChecked(), par=self.n.utilisateur() if conf.isChecked() else "", le=f"{date.today():%d/%m/%Y}" if conf.isChecked() else "", valeurs=v, psi=psi, expression=exp.currentData(), accident=acc.currentData())
            except ValueError as e:
                raise DonneesInvalides(str(e.errors()[0]["msg"]).removeprefix("Value error, ") + ".") from None
            change = any(neuf.v(k) != a.v(k) for k in ("gamma_g_sup", "gamma_g_inf", "gamma_q", "gamma_pont", "xi", "gamma_g_geo", "gamma_q_geo")) or (neuf.psi, neuf.expression, neuf.accident) != (a.psi, a.expression, a.accident)
            m.annexe = neuf
            m.reglages = m.reglages.model_copy(update={"gamma_m0": neuf.v("gamma_m0"), "gamma_m1": neuf.v("gamma_m1"), "gamma_m2": neuf.v("gamma_m2"), "origine": neuf.origine("EN 1993-1-1, 6.1(1)")})
            s.enregistrer(self.pid, m, "Annexe nationale modifiée")
            self.f.page("Structure")._pid = None
            self._a_regenerer = change and bool(m.combinaisons)

        f = Formulaire(self, "Annexe nationale et paramètres", ok, largeur=640,
                       intro="Valeurs affichées : recommandations des Eurocodes, sauf celles que vous avez changées. Relevez chaque valeur dans l'annexe applicable. Le logiciel n'en connaît aucune.")
        nom, ed = f.ajouter("Annexe nationale", QLineEdit(a.nom)), f.ajouter("Édition", QLineEdit(a.edition))
        nom.setPlaceholderText("Titre exact du document")
        exp = f.ajouter("Expression des ELU", liste([("(6.10)", "6.10"), ("(6.10a) et (6.10b)", "6.10ab"), ("(6.10a) permanentes seules, et (6.10b)", "6.10a permanentes seules")], a.expression))
        exp.setToolTip("EN 1990, tableau A1.2(B), note 1 : le choix appartient à l'annexe nationale. (6.10a) et (6.10b) vont ensemble, la plus sévère des deux gouverne.")
        acc = f.ajouter("Variable dominante pendant un accident", liste([("ψ1, valeur fréquente", "psi1"), ("ψ2, valeur quasi permanente", "psi2")], a.accident))
        acc.setToolTip("EN 1990, tableau A1.3 : le choix appartient à l'annexe nationale.")
        z = QWidget()
        g = QFormLayout(z)
        for k, p in PARAMETRES.items():
            w[k] = QLineEdit(ecrire_nombre(round(a.v(k), 6)))
            w[k].setToolTip(p.clause)
            g.addRow(p.nom, w[k])
        wp = {}
        for k, t in PSI.items():
            wp[k] = [QLineEdit(ecrire_nombre(x)) for x in a.psi.get(k, t)]
            c = QWidget()
            c.setLayout(ligne(*wp[k], etirer_fin=False))
            g.addRow(f"ψ0, ψ1, ψ2 — {k}", c)
        d = defilant(z)
        d.setMinimumHeight(320)
        f.form.addRow(d)
        conf = f.ajouter("", QCheckBox("J'ai contrôlé ces valeurs dans l'annexe nationale applicable au projet"))
        conf.setChecked(a.confirmee)
        self._a_regenerer = False
        if f.exec():
            self.charger()
            if self._a_regenerer:
                information(self, "Les coefficients des combinaisons ont changé. Les combinaisons générées par le logiciel seront refaites à la prochaine analyse ; celles saisies à la main sont à revoir.")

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
