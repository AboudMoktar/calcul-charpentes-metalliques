from pathlib import Path

from PySide6.QtWidgets import QFileDialog, QFormLayout, QLineEdit

from ... import NOM_APPLICATION, __version__
from ...plans import dwg, ocr
from ...securite.reseau import est_verrouille
from ..composants import Page, bloc, bouton, information, libelle, ligne, tenter


class PageParametres(Page):
    titre = "Paramètres"

    def construire(self):
        self.actions.addWidget(bouton("Enregistrer", self.enregistrer, "principal"))
        self.nom, self.societe, self.oda = QLineEdit(), QLineEdit(), QLineEdit()
        self.nom.setPlaceholderText("Repris dans les validations et l'historique")
        self.societe.setPlaceholderText("Affichée sur la page de garde des rapports")
        self.oda.setPlaceholderText("Facultatif : ODAFileConverter.exe, pour écrire en DWG")
        g = QFormLayout()
        g.setHorizontalSpacing(14)
        g.setVerticalSpacing(10)
        g.addRow("Votre nom", self.nom)
        g.addRow("Société", self.societe)
        g.addRow("Convertisseur DWG", ligne((self.oda, 1), bouton("Choisir", self.choisir), etirer_fin=False))
        f, _ = bloc("Général", g)
        self.corps_l.addWidget(f)
        self.etat = libelle("")
        self.corps_l.addWidget(bloc("Confidentialité et composants", self.etat)[0])
        self.lieu = libelle("")
        self.corps_l.addWidget(bloc("Emplacement des données", self.lieu, ligne(
            bouton("Ouvrir le dossier", self.dossier), bouton("Ouvrir le journal", self.journal), bouton("Historique complet", self.historique), bouton("Licences des composants", self.licences)))[0])
        self.corps_l.addStretch(1)

    @tenter
    def licences(self):
        import sys

        d = Path(getattr(sys, "_MEIPASS", "")) / "licences"
        if not getattr(sys, "_MEIPASS", "") or not d.is_dir():
            information(self, "Les textes de licence sont livrés avec l'installateur Windows, dans le dossier « licences ».")
            return
        from .rapports import ouvrir

        ouvrir(d)

    def charger(self):
        self.nom.setText(self.n.utilisateur())
        self.societe.setText(self.n.parametre("societe", ""))
        self.oda.setText(self.n.parametre("oda", ""))
        self.etat.setText("\n".join([
            f"{NOM_APPLICATION}, version {__version__}",
            "Connexions réseau : " + ("bloquées par le logiciel" if est_verrouille() else "verrou inactif (mode développement)"),
            "Télémétrie : aucune",
            "Lecture DWG : directe, de R11 à 2018 et suivantes. Écriture DWG : " + ("disponible" if dwg.trouver(self.n.parametre("oda", "")) else "demande ODA File Converter, non trouvé sur ce poste"),
            "Lecture et écriture IFC : disponibles (barres et profilés)",
            "Reconnaissance de texte des plans numérisés (OCR) : " + ("disponible, sur ce poste" if ocr.disponible() else "non installée"),
            "Interprétation automatique des plans par IA : non disponible"]))
        e = self.n.emp
        self.lieu.setText(f"Dossier : {e.racine}\nbase : projets et résultats\nprojets : plans et rapports\n"
                          "moteurs : vos formules, confidentiel\nsauvegardes : sauvegardes\njournaux : journal technique")

    @tenter
    def enregistrer(self):
        for k, w in (("utilisateur", self.nom), ("societe", self.societe), ("oda", self.oda)):
            self.n.definir_parametre(k, w.text().strip())
        self.charger()
        information(self, "Paramètres enregistrés.")

    @tenter
    def choisir(self):
        f, _ = QFileDialog.getOpenFileName(self, "Convertisseur ODA", "", "Programme (*.exe);;Tous (*)")
        if f:
            self.oda.setText(f)

    @tenter
    def dossier(self):
        from .rapports import ouvrir

        ouvrir(self.n.emp.racine)

    @tenter
    def journal(self):
        from .rapports import ouvrir

        ouvrir(Path(self.n.emp.journaux) / "application.log")

    @tenter
    def historique(self):
        from ..dialogues import Historique

        Historique(self, self.n).exec()
