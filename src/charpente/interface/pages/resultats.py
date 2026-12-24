from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QLineEdit, QSplitter, QTextBrowser

from ...domaine.erreurs import DonneesInvalides, ErreurCharpente
from ...domaine.statuts import ModeCalcul
from ..composants import Formulaire, Page, Tableau, bouton, information, ligne, recherche, tenter, zone_texte
from ..dialogues import html_resultat


class PageResultats(Page):
    titre = "Résultats"
    soustitre = "Chaque calcul est conservé. Un résultat devient périmé dès qu'une donnée ou un moteur change."
    exige_projet = True

    def construire(self):
        self.essai = QCheckBox("Mode essai")
        self.essai.setToolTip("Autorise les moteurs intégrés mais non validés. Résultats inutilisables pour un dimensionnement.")
        self.actions.addWidget(self.essai)
        self.actions.addWidget(bouton("Calculer tout le projet", self.tout, "principal"))
        self.t = Tableau(["Élément", "Moteur", "Niveau atteint", "Taux max.", "Vérifications", "État", "Date"], etirer=2)
        self.t.choisi.connect(self._montrer)
        self.hist = QCheckBox("Afficher tout l'historique")
        self.hist.toggled.connect(lambda _: self.charger())
        self.corps_l.addLayout(ligne(recherche(self.t, "Rechercher un résultat"), self.hist))
        s = QSplitter(Qt.Orientation.Horizontal)
        s.setHandleWidth(12)
        s.addWidget(self.t)
        self.detail = QTextBrowser()
        self.detail.setOpenLinks(False)
        s.addWidget(self.detail)
        s.setSizes([690, 420])
        s.setChildrenCollapsible(False)
        self.corps_l.addWidget(s, 1)
        self.corps_l.addLayout(ligne(bouton("Recalculer cet élément", self.recalculer),
                                     bouton("Valider ce résultat", self.valider, aide="Validation nominative par une personne compétente")))

    def charger(self):
        self.r = {x.execution.id: x for x in self.n.calculs.resultats(self.pid, derniers=not self.hist.isChecked())}
        self.t.remplir((i, [x.execution.element_repere, x.execution.moteur_id, x.niveau_affiche, x.resultat.taux_max,
                            f"{sum(c.etat == 'satisfait' for c in x.resultat.controles)} / {len(x.resultat.controles)}"
                            if x.resultat.controles else "Aucune",
                            {True: "À jour", False: "Périmé", None: "Élément supprimé"}[x.a_jour]
                            if x.resultat.mode == ModeCalcul.PRODUCTION else "Essai", x.execution.date])
                       for i, x in self.r.items())
        self._montrer(self.t.cle())

    def _montrer(self, cle):
        x = self.r.get(cle)
        self.detail.setHtml(html_resultat(x) if x else "<p style='color:#4C6070'>" + (
            "Sélectionnez un résultat pour voir ses données, ses vérifications et sa traçabilité." if self.r else
            "Aucun calcul pour ce projet. Validez les données des éléments, puis lancez le calcul.") + "</p>")

    def lancer_calcul(self, ids=None):
        mode = ModeCalcul.ESSAI if self.essai.isChecked() else ModeCalcul.PRODUCTION
        n, pid = self.n, self.pid

        def travail(progres):
            if ids is None:
                return n.calculs.calculer_projet(pid, mode, progres)
            noms, r = {e.id: e.repere for e in n.projets.obtenir(pid).elements}, []
            for k, i in enumerate(ids, 1):
                try:
                    _, x = n.calculs.calculer(pid, i, mode)
                    r.append((noms[i], x, "" if x else "Aucun moteur affecté : complétez la matrice de routage."))
                except ErreurCharpente as e:
                    r.append((noms[i], [], str(e)))
                progres(k, len(ids))
            return r

        def fini(r):
            self.f.aller("Résultats")
            refus = [f"{a} : {m}" for a, _, m in r if m]
            if refus:
                information(self, "Éléments non calculés :\n\n" + "\n".join(refus[:20]) +
                            (f"\n… et {len(refus) - 20} autre(s)." if len(refus) > 20 else ""), "Calcul terminé")

        self.f.lancer("Calcul en cours", travail, fini)

    @tenter
    def tout(self):
        if not self.n.projets.obtenir(self.pid).elements:
            raise DonneesInvalides("Le projet ne contient aucun élément.")
        self.lancer_calcul()

    @tenter
    def recalculer(self):
        x = self.r.get(self.t.cle())
        if x:
            if x.a_jour is None:
                raise DonneesInvalides("Cet élément n'existe plus dans le projet.")
            self.lancer_calcul([x.execution.element_id])

    @tenter
    def valider(self):
        x = self.r.get(self.t.cle())
        if not x:
            return
        f = Formulaire(self, "Valider le résultat", lambda: self.n.calculs.valider_resultat(x.execution.id, nom.text(), just.toPlainText()),
                       "Valider ce résultat", intro="Vous attestez, en votre nom, avoir contrôlé ce résultat. Cette validation ne remplace pas "
                                                    "la revue indépendante par un ingénieur structure qualifié.")
        nom = f.ajouter("Nom *", QLineEdit(self.n.utilisateur()))
        just = f.ajouter("Justification *", zone_texte("", 80, "Contrôles réalisés, réserves"))
        if f.exec():
            self.charger()


