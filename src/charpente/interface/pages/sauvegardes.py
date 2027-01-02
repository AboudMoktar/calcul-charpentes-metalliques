from pathlib import Path

from PySide6.QtWidgets import QApplication, QFileDialog

from ...donnees import sauvegardes
from ...donnees.sauvegardes import RestaurationInachevee
from ...moteurs.registre import CodeNonAutorise
from ..composants import Page, Tableau, bloc, bouton, confirmer, information, libelle, ligne, tenter


class PageSauvegardes(Page):
    titre = "Sauvegardes"
    soustitre = "Une sauvegarde automatique est faite chaque jour au premier démarrage. Copiez-en régulièrement une hors de ce poste."

    def construire(self):
        self.actions.addWidget(bouton("Vérifier la base", self.verifier))
        self.actions.addWidget(bouton("Sauvegarder maintenant", self.sauver, "principal"))
        self.t = Tableau(["Date", "Type", "Taille (Mo)", "Version", "Fichier"])
        f, _ = bloc("Projets, catalogues, résultats et plans", self.t,
                    ligne(bouton("Restaurer", self.restaurer), bouton("Restaurer depuis un fichier", self.fichier),
                          bouton("Enregistrer une copie", self.copier), bouton("Ouvrir le dossier", self.dossier)))
        self.corps_l.addWidget(f, 1)
        g, _ = bloc("Moteurs de calcul (confidentiel)",
                    libelle("Les moteurs issus de vos classeurs ne figurent jamais dans les sauvegardes ci-dessus. Leur sauvegarde séparée "
                            "contient vos formules : gardez-la sur un support que vous maîtrisez.", "note"),
                    ligne(bouton("Sauvegarder les moteurs", self.sauver_moteurs), bouton("Réintégrer des moteurs", self.lire_moteurs)))
        self.corps_l.addWidget(g)

    def charger(self):
        self.s = {str(s.chemin): s for s in sauvegardes.lister(self.n.emp)}
        noms = {"automatique": "Automatique", "manuelle": "Manuelle", "avant-restauration": "Avant restauration", "avant-reprise": "Avant reprise d'une restauration", "avant-migration": "Avant mise à jour"}
        self.t.remplir((k, [s.date, noms.get(s.genre, s.genre), round(s.taille / 1e6, 2), s.version, s.chemin.name]) for k, s in self.s.items())

    @tenter
    def verifier(self):
        information(self, self.n.verifier_integrite())

    @tenter
    def sauver(self):
        self.n.sauvegarder()
        self.charger()

    def _restaurer(self, chemin):
        if confirmer(self, "Remplacer toutes les données actuelles par cette sauvegarde ?\nL'état actuel est d'abord sauvegardé : vous pourrez y revenir.",
                     "Restaurer", danger=True):
            try:
                self.n.restaurer(Path(chemin))
            except RestaurationInachevee as e:
                information(self, f"{e}\n\nLe logiciel va se fermer.")
                QApplication.exit(0)
                return
            self.f.ouvrir_projet(None)
            self.charger()
            information(self, "Sauvegarde restaurée.")

    @tenter
    def restaurer(self):
        if self.t.cle():
            self._restaurer(self.t.cle())

    @tenter
    def fichier(self):
        f, _ = QFileDialog.getOpenFileName(self, "Choisir une sauvegarde", "", "Sauvegarde (*.zip)")
        if f:
            self._restaurer(f)

    @tenter
    def copier(self):
        f, _ = QFileDialog.getSaveFileName(self, "Enregistrer une sauvegarde", "sauvegarde_charpentes.zip", "Sauvegarde (*.zip)")
        if f:
            self.n.sauvegarder(Path(f))
            information(self, "Copie enregistrée.")

    @tenter
    def dossier(self):
        from .rapports import ouvrir

        ouvrir(self.n.emp.sauvegardes)

    @tenter
    def sauver_moteurs(self):
        if not confirmer(self, "Ce fichier contiendra les formules de vos moteurs. Enregistrez-le sur un support que vous maîtrisez, "
                               "jamais dans un dossier synchronisé en ligne.", "Continuer"):
            return
        f, _ = QFileDialog.getSaveFileName(self, "Sauvegarde confidentielle des moteurs", "moteurs.ccmoteurs", "Moteurs (*.ccmoteurs)")
        if f:
            self.n.registre.exporter_confidentiel(Path(f))
            information(self, "Moteurs sauvegardés.")

    @tenter
    def lire_moteurs(self):
        f, _ = QFileDialog.getOpenFileName(self, "Réintégrer des moteurs", "", "Moteurs (*.ccmoteurs)")
        if f:
            try:
                r = self.n.registre.importer_confidentiel(Path(f))
            except CodeNonAutorise as e:
                q = ("Cette sauvegarde contient des programmes. Ils s'exécuteront avec vos droits, sans protection particulière :\n\n• " + "\n• ".join(e.programmes)
                     + "\n\nNe les autorisez que si vous les avez écrits, ou si vous faites confiance à leur auteur.")
                if not confirmer(self, q, "Autoriser ces programmes", danger=True):
                    return
                r = self.n.registre.importer_confidentiel(Path(f), code_autorise=True)
            information(self, ("Moteurs réintégrés : " + ", ".join(r) + ". Relancez leur contrôle de concordance puis validez-les.") if r
                        else "Aucun moteur à réintégrer : ils sont déjà présents.")
