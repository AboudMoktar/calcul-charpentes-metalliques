"""IFC dans l'écran Plans : barres et longueurs proposées. La lecture elle-même est dans detail.ifc."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ..domaine.erreurs import DonneesInvalides


@dataclass
class BarreIfc:
    identifiant: str
    nature: str
    nom: str
    profil_lu: str
    longueur: float | None
    unite: str = "m"


def lire(chemin: Path) -> list[BarreIfc]:
    from ..detail import ifc

    try:
        lues, _ = ifc.lire(chemin)
    except DonneesInvalides:
        raise
    except Exception as e:
        raise DonneesInvalides("Fichier IFC illisible.") from e
    return [BarreIfc(x.guid, x.nature, x.nom, x.profil, x.longueur) for x in lues]
