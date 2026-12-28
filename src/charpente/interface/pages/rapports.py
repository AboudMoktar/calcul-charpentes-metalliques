import os
import shutil
import subprocess
import sys
from pathlib import Path

from PySide6.QtWidgets import QFileDialog

from ...domaine.erreurs import DonneesInvalides
from ...rapports.donnees import rassembler
from ..composants import Page, Tableau, bloc, bouton, libelle, ligne, tenter


GRANDE = 500  # barres au-delà desquelles l'état du projet se calcule hors de l'interface


def ouvrir(chemin: Path) -> None:
    """Ouvre un fichier local avec le programme associé du poste."""
    if not Path(chemin).exists():
        raise DonneesInvalides("Fichier introuvable sur le disque.")
    if os.name == "nt":
        os.startfile(chemin)  # noqa: S606
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(chemin)])


class PageRapports(Page):
    titre = "Rapports"
    soustitre = "Les rapports citent les vérifications faites, non satisfaites et non traitées. Ils ne contiennent aucune formule de moteur."
    exige_projet = True

    def construire(self):
        for nom, g, p in (("Export CSV", "csv", ""), ("Export Excel", "xlsx", ""), ("Note complète PDF", "complet", ""), ("Note de calcul PDF", "pdf", "principal")):
            self.actions.addWidget(bouton(nom, lambda x=g: self.generer(x), p, "Toutes les barres, charges et réactions en annexe : des centaines de pages pour une grande structure" if g == "complet" else ""))
        self.constat = libelle("")
        f, _ = bloc("État du projet à reporter", self.constat)
        self.corps_l.addWidget(f)
        self.t = Tableau(["Type", "Fichier", "Date", "Empreinte"], etirer=1)
        self.t.active.connect(lambda _: self.ouvrir())
        g, _ = bloc("Rapports générés", self.t, ligne(bouton("Ouvrir", self.ouvrir), bouton("Enregistrer une copie", self.copier)))
        self.corps_l.addWidget(g, 1)

    def charger(self):
        s, pid = self.n.structure, self.pid
        lire = lambda _=None: rassembler(self.n.projets, self.n.calculs, s, pid).conclusion  # noqa: E731
        ecrire = lambda c: self.constat.setText("\n".join("• " + x for x in c))  # noqa: E731
        if s.etat(pid) == "à jour" and s.verifications_connues(pid) is None and len(s.derniere(pid)[1]._t) > GRANDE:
            self.constat.setText("Vérifications en cours…")
            self.f.lancer("Vérifications du projet", lire, ecrire)
        else:
            ecrire(lire())
        self.r = {x.id: x for x in self.n.rapports.lister(self.pid)}
        self.t.remplir((i, [x.type, Path(x.fichier).name, x.date, x.empreinte[:12]]) for i, x in self.r.items())

    def generer(self, genre):
        n, pid = self.n, self.pid
        self.f.lancer("Génération du rapport", lambda _: n.rapports.generer(pid, "pdf" if genre == "complet" else genre, genre == "complet"), lambda f: (self.charger(), self._selection(f)))

    def _selection(self, f):
        i = next((i for i, x in self.r.items() if Path(x.fichier).name == f.name), None)
        self.t.selectionner(i)

    @tenter
    def ouvrir(self):
        if self.t.cle():
            ouvrir(self.n.rapports.chemin(self.r[self.t.cle()]))

    @tenter
    def copier(self):
        if self.t.cle():
            src = self.n.rapports.chemin(self.r[self.t.cle()])
            f, _ = QFileDialog.getSaveFileName(self, "Enregistrer une copie", src.name)
            if f:
                shutil.copyfile(src, f)
