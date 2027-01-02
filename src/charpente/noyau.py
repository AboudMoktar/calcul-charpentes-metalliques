"""Assemblage des services. L'interface ne parle qu'à cet objet ; il fonctionne aussi sans interface."""

from __future__ import annotations

from pathlib import Path

from sqlalchemy import select

from .automatisation.chaine import ServiceAutomatisation
from .calculs.optimisation import Optimisation
from .calculs.service import ServiceCalculs
from .donnees import sauvegardes
from .donnees.base import Journal, Parametre, ouvrir
from .donnees.catalogues import Catalogues
from .donnees.journalisation import configurer, journal, liberer
from .donnees.projets import ServiceProjets
from .moteurs.registre import Registre
from .paths import Emplacements, emplacements_par_defaut
from .plans.service import ServicePlans
from .rapports.service import ServiceRapports
from .structure.service import ServiceStructure


class Noyau:
    def __init__(self, emp: Emplacements | None = None, sauvegarde_auto: bool = True):
        self.emp = (emp or emplacements_par_defaut()).creer()
        configurer(self.emp.journaux)
        self.messages_demarrage: list[str] = []
        reprise = sauvegardes.reprendre_restauration(self.emp)
        if sauvegarde_auto:
            sauvegardes.automatique_si_necessaire(self.emp)
        self._ouvrir()
        if reprise:
            self.messages_demarrage.insert(0, reprise)
        journal.info("Application ouverte")

    def _ouvrir(self) -> None:
        self._moteur_sql, self.sessions = ouvrir(
            self.emp.base, avant_migration=lambda: sauvegardes.creer(self.emp, "avant-migration"))
        self.projets = ServiceProjets(self.sessions, self.emp, self.utilisateur)
        self.catalogues = Catalogues(self.sessions, self.utilisateur)
        self.registre = Registre(self.sessions, self.emp.moteurs, self.utilisateur)
        self.structure = ServiceStructure(self.sessions, self.projets, self.utilisateur)
        self.calculs = ServiceCalculs(self.sessions, self.registre, self.projets, self.structure, self.utilisateur)
        self.optimisation = Optimisation(self.calculs, self.catalogues)
        self.plans = ServicePlans(self.sessions, self.projets, self.catalogues, self.parametre, self.utilisateur)
        self.rapports = ServiceRapports(self.sessions, self.projets, self.calculs, self.registre, self.structure, self.parametre)
        self.automatisation = ServiceAutomatisation(self.sessions, self.projets, self.structure, self.rapports, self.catalogues, self.utilisateur)
        self.structure.purger()
        self.messages_demarrage = list(self.registre.incidents)

    # -- paramètres

    def parametre(self, cle: str, defaut=""):
        with self.sessions() as s:
            p = s.get(Parametre, cle)
            return p.valeur["v"] if p else defaut

    def definir_parametre(self, cle: str, valeur) -> None:
        with self.sessions.begin() as s:
            s.merge(Parametre(cle=cle, valeur={"v": valeur}))

    def utilisateur(self) -> str:
        return self.parametre("utilisateur", "")

    # -- sauvegardes

    def sauvegarder(self, cible: Path | None = None) -> Path:
        c = sauvegardes.creer(self.emp, "manuelle", cible)
        with self.sessions.begin() as s:
            s.add(Journal(auteur=self.utilisateur(), categorie="Sauvegarde", action="Sauvegarde manuelle créée"))
        return c

    def restaurer(self, chemin: Path) -> Path:
        self.fermer()
        try:
            securite = sauvegardes.restaurer(self.emp, chemin)
        except sauvegardes.RestaurationInachevee:
            self.sessions.configure(bind=None)  # données à moitié remplacées : toute lecture ou écriture est refusée jusqu'au prochain démarrage
            configurer(self.emp.journaux)
            raise
        except BaseException:
            self._rouvrir()
            raise
        self._rouvrir()
        with self.sessions.begin() as s:
            s.add(Journal(auteur=self.utilisateur(), categorie="Sauvegarde", action="Sauvegarde restaurée"))
        return securite

    def _rouvrir(self) -> None:
        configurer(self.emp.journaux)
        self._ouvrir()

    def verifier_integrite(self) -> str:
        from .donnees.base import controler_integrite

        controler_integrite(self.emp.base)
        with self.sessions() as s:
            s.scalar(select(Parametre).limit(1))
        return "Base de données intacte."

    def fermer(self) -> None:
        self._moteur_sql.dispose()
        liberer(self.emp.journaux)
