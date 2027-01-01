"""Emplacements locaux, strictement séparés du code source.

<Données>/
  base/          base SQLite
  projets/       plans importés et rapports, un dossier par projet
  moteurs/       définitions des moteurs — CONFIDENTIEL, jamais exporté avec un projet
  sauvegardes/   sauvegardes automatiques et manuelles
  resultats/     états complets des grosses analyses, qui se refont ; ni sauvegardés, ni exportés
  journaux/      journaux techniques (sans formule ni valeur confidentielle)
"""

import os
import sys
from dataclasses import dataclass
from pathlib import Path

from . import NOM_COURT


MARQUE_PORTABLE = "portable.txt"


@dataclass(frozen=True)
class Emplacements:
    racine: Path

    @property
    def base(self) -> Path:
        return self.racine / "base" / "charpente.db"

    @property
    def projets(self) -> Path:
        return self.racine / "projets"

    @property
    def moteurs(self) -> Path:
        return self.racine / "moteurs"

    @property
    def sauvegardes(self) -> Path:
        return self.racine / "sauvegardes"

    @property
    def resultats(self) -> Path:
        """États complets des grosses analyses, un dossier par projet. Ils se refont : ni sauvegardés, ni exportés."""
        return self.racine / "resultats"

    @property
    def journaux(self) -> Path:
        return self.racine / "journaux"

    def creer(self) -> "Emplacements":
        for d in (self.base.parent, self.projets, self.moteurs, self.sauvegardes, self.journaux):
            d.mkdir(parents=True, exist_ok=True)
        return self


def emplacements_par_defaut() -> Emplacements:
    force = os.environ.get("CHARPENTECALC_HOME")
    if force:
        return Emplacements(Path(force))
    if getattr(sys, "frozen", False) and (Path(sys.executable).parent / MARQUE_PORTABLE).is_file():
        return Emplacements(Path(sys.executable).parent / "donnees")  # version portable : tout reste dans le dossier du logiciel
    if sys.platform == "win32":
        # %LOCALAPPDATA% n'est ni itinérant ni synchronisé par OneDrive : les données restent sur ce poste.
        return Emplacements(Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local")) / NOM_COURT)
    return Emplacements(Path.home() / ".local/share" / NOM_COURT)


def ressource(nom: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).parent.parent)) / "charpente" / "ressources"
    return base / nom
