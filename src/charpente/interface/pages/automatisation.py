"""Écran Automatisation : où en est chaque étape du projet, ce qui manque, ce qui est périmé, et un seul bouton pour tout mettre à jour."""

from html import escape

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QPlainTextEdit, QSplitter, QTextBrowser

from ...automatisation import chaine as ch
from ...domaine.erreurs import DonneesInvalides
from ..composants import Formulaire, Page, Tableau, bloc, bouton, confirmer, information, libelle, ligne, tenter

COULEURS = {ch.A_JOUR: "#2B6E8F", ch.VISE: "#2B6E8F", ch.A_REFAIRE: "#B7791F", ch.A_FAIRE: "#B7791F", ch.EN_ERREUR: "#A8261C", ch.A_COMPLETER: "#A8261C", ch.A_DECIDER: "#7A4E9E", ch.A_VISER: "#7A4E9E"}
NIVEAUX = {"A": "Automatique", "B": "Proposé, vous décidez", "C": "Votre visa"}
ECRANS = {"hypotheses": "Hypothèses", "combinaisons": "Structure", "controle": "Structure", "analyse": "Structure", "descente": "Chargements", "barres": "Vérification EC3", "proposition": "Optimisation", "assemblages": "Assemblages",
          "fondations": "Fondations", "plans": "Plans d'exécution", "rapport": "Rapports"}


class PageAutomatisation(Page):
    titre = "Automatisation"
    soustitre = "Les étapes du projet, de la donnée au dossier. Seul ce qui a changé est refait. Un résultat à jour n'est pas un résultat validé : la relecture vous revient."
    exige_projet = True

    def construire(self):
        self.b_visa = bouton("Viser", self.viser)
        self.b_oui, self.b_non = bouton("Accepter la proposition", self.accepter), bouton("Écarter", self.ecarter)
        self.b_tout = bouton("Tout mettre à jour", self.tout, "principal", "Fait dans l'ordre toutes les étapes automatiques qui ne sont pas à jour")
        for w in (self.b_non, self.b_oui, self.b_visa, bouton("Jusqu'à cette étape", self.jusque, aide="Seulement l'étape choisie et celles dont elle dépend"), self.b_tout):
            self.actions.addWidget(w)
        self.bilan = libelle("", "info")
        self.corps_l.addWidget(self.bilan)
        s = QSplitter(Qt.Orientation.Horizontal)
        s.setHandleWidth(12)
        s.setChildrenCollapsible(False)
        self.t = Tableau(["Étape", "État", "Résultat", "Fait le", "Durée (s)", "Qui agit"], etirer=2)
        self.t.choisi.connect(self._montrer)
        self.t.active.connect(lambda i: i in ECRANS and self.f.aller(ECRANS[i]))
        f, v = bloc("Étapes", self.t)
        v.setStretch(1, 1)
        s.addWidget(f)
        self.detail = QTextBrowser()
        self.detail.setOpenLinks(False)
        self.detail.anchorClicked.connect(self._lien)
        g, v = bloc("Détail", self.detail)
        v.setStretch(1, 1)
        s.addWidget(g)
        s.setSizes([720, 420])
        self.corps_l.addWidget(s, 1)
        self.etats: dict[str, ch.Etat] = {}

    def charger(self):
        garde = self.t.cle()
        etats = self.n.automatisation.etat(self.pid)
        self.etats = {x.etape.code: x for x in etats}
        self.t.remplir((x.etape.code, [x.etape.nom, x.statut + (", à relire" if x.alerte and x.statut == ch.A_JOUR else ""), x.resume or (x.manques[0] if x.manques else x.etape.but), x.date, round(x.duree, 1) if x.duree else None, NIVEAUX[x.etape.niveau]]) for x in etats)
        compte = lambda *s: [x.etape.nom.lower() for x in etats if x.statut in s and not (x.etape.niveau == "C" and x.statut == ch.EN_ATTENTE)]  # noqa: E731
        lignes = []
        for titre, noms in (("En erreur", compte(ch.EN_ERREUR)), ("Il manque des données", compte(ch.A_COMPLETER)), ("À mettre à jour", compte(ch.A_FAIRE, ch.A_REFAIRE, ch.EN_ATTENTE)), ("Attend votre décision", compte(ch.A_DECIDER)), ("Attend votre relecture", compte(ch.A_VISER)),
                            ("À jour, avec des points à relire", [x.etape.nom.lower() for x in etats if x.statut == ch.A_JOUR and x.alerte])):
            if noms:
                lignes.append(f"{titre} : {', '.join(noms)}.")
        self.bilan.setText("\n".join(lignes) or "Toutes les étapes sont à jour et visées. Le logiciel ne déclare aucune conformité : elle revient à l'ingénieur responsable.")
        choix = garde or next((x.etape.code for x in etats if x.statut in (ch.EN_ERREUR, ch.A_COMPLETER, ch.A_DECIDER)), "controle")
        self.t.selectionner(choix)
        self._montrer(choix)

    def _montrer(self, code):
        x = self.etats.get(code)
        for w in (self.b_visa, self.b_oui, self.b_non):
            w.setVisible(False)
        if x is None:
            self.detail.setHtml("")
            return
        self.b_visa.setVisible(x.etape.niveau == "C" and x.statut in (ch.A_VISER, ch.A_COMPLETER))
        self.b_oui.setVisible(x.statut == ch.A_DECIDER)
        self.b_non.setVisible(x.statut == ch.A_DECIDER)
        gris = "color:#4C6070"
        h = [f"<h3 style='margin:0'>{escape(x.etape.nom)}</h3><p style='margin:2px 0 8px 0;{gris}'>{escape(x.etape.but)}</p>",
             f"<p><b style='color:{COULEURS.get(x.statut, '#4C6070')}'>{escape(x.statut)}</b><br>{escape(x.resume)}</p>"]
        for titre, liste in (("Il manque", x.manques), ("À relire", x.details)):
            if liste:
                h.append(f"<p style='margin:10px 0 3px 0'><b>{titre}</b></p><ul style='margin:0'>" + "".join(f"<li style='margin-bottom:4px'>{escape(t)}</li>" for t in liste) + "</ul>")
        if x.fichiers:
            h.append("<p style='margin:10px 0 3px 0'><b>Fichiers</b></p>" + "".join(f"<p style='margin:0'><a href='fichier:{escape(f)}'>{escape(f.split('/')[-1])}</a></p>" for f in x.fichiers))
        passages = self.n.automatisation.historique(self.pid, code)
        if passages:
            h.append(f"<p style='margin:12px 0 3px 0'><b>Derniers passages</b></p><p style='margin:0;{gris}'>" + "<br>".join(f"{p.date:%d/%m/%Y %H:%M}, {escape(p.auteur or 'auteur non renseigné')}, version {escape(p.version)} : {escape(p.resume[:110])}" for p in passages[:6]) + "</p>")
        if code in ECRANS:
            h.append(f"<p style='margin-top:12px'><a href='ecran:{ECRANS[code]}'>Ouvrir l'écran {ECRANS[code]}</a></p>")
        self.detail.setHtml("".join(h))

    def _lien(self, url: QUrl):
        genre, _, suite = url.toString().partition(":")
        if genre == "ecran":
            self.f.aller(suite)
        elif (f := self.n.projets.dossier(self.pid) / suite).is_file():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(f)))

    # ------------------------------------------------------------------ actions

    def _lancer(self, jusqu_a=""):
        pid, a = self.pid, self.n.automatisation

        def fini(cr):
            self.f.page("Structure")._pid = None  # le modèle a pu recevoir ses combinaisons
            self.charger()
            t = [f"{len(cr.faites)} étape(s) faite(s) en {sum(d for _, d in cr.faites):.0f} s, {len(cr.gardees)} déjà à jour."]
            if cr.arret:
                self.t.selectionner(next((c for c, x in self.etats.items() if x.statut == ch.EN_ERREUR), None))
                t.append(f"Arrêt. {cr.arret}")
            self.bilan.setText("\n".join([*t, self.bilan.text()]))

        self.f.lancer("Mise à jour du projet", lambda p: a.executer(pid, jusqu_a, p), fini, lambda e: (self.charger(), information(self, str(e))))

    @tenter
    def tout(self):
        self._lancer()

    @tenter
    def jusque(self):
        code = self.t.cle()
        if not code or ch.PAR_CODE[code].niveau == "C":
            raise DonneesInvalides("Choisissez une étape automatique dans le tableau.")
        self._lancer(code)

    @tenter
    def viser(self):
        code = self.t.cle()
        x = self.etats[code]
        if x.manques:
            raise DonneesInvalides(["Avant de viser, complétez :", *x.manques])

        def ok():
            self.n.automatisation.viser(self.pid, code, zone.toPlainText())
            self.charger()

        f = Formulaire(self, f"Viser : {x.etape.nom.lower()}", ok, "J'ai relu", 560, "Votre nom et la date seront inscrits. Le visa tombe dès que ce qu'il couvre change. Il dit que vous avez relu ; il ne remplace pas la signature d'un ingénieur habilité.")
        zone = QPlainTextEdit()
        zone.setFixedHeight(110)
        zone.setPlaceholderText("Ce que vous avez vérifié, et comment sont traités les points que le logiciel laisse ouverts")
        f.ajouter("Commentaire", zone)
        f.exec()

    @tenter
    def accepter(self):
        if confirmer(self, "Remplacer ces profilés dans le modèle ? Une nouvelle révision est créée ; l'ancienne reste consultable. L'analyse, les vérifications et les plans seront à refaire.", "Accepter"):
            self.n.automatisation.decider(self.pid, True)
            self.f.page("Structure")._pid = None
            self.charger()

    @tenter
    def ecarter(self):
        self.n.automatisation.decider(self.pid, False)
        self.charger()
