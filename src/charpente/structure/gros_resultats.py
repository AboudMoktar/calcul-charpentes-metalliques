"""Résultats trop gros pour la mémoire : les états complets des combinaisons vont dans des fichiers de travail, un par grandeur, sans arrondi ni compression.

Un fichier est lu par adressage : le système n'en charge que les pages utiles, et tous les processus de calcul lisent le même, sans copie.
Ces fichiers se refont : la base garde la révision du modèle, les combinaisons, les hypothèses, et l'empreinte de chaque fichier. Elle dit ainsi, après un nouveau calcul, si les résultats sont les mêmes.
Absents ou altérés, l'analyse est « absente » et se relance ; rien n'est lu à moitié."""

from __future__ import annotations

import atexit
import hashlib
import shutil
from pathlib import Path

import numpy as np

from ..domaine.erreurs import IntegriteCompromise

GRANDEURS = ("deplacements", "reactions", "extremites", "q")
SEUIL = 2e8  # octets : au-delà, les états vont sur le disque


def octets(noeuds: int, troncons: int, etats: int) -> float:
    return 8.0 * etats * (12 * noeuds + 18 * troncons)


class Ecriture:
    """Reçoit les états un par un. Rien n'est gardé en mémoire."""

    def __init__(self, dossier: Path):
        self.dossier = Path(dossier)
        for d in list(_a_effacer):
            effacer(d)
        self.commencer()

    def commencer(self) -> None:
        self.fermer()
        shutil.rmtree(self.dossier, ignore_errors=True)
        self.dossier.mkdir(parents=True)
        self.f = {n: open(self.dossier / f"{n}.f8", "wb") for n in GRANDEURS}  # noqa: SIM115 : fermés par finir ou abandonner
        self.h = {n: hashlib.blake2b(digest_size=32) for n in GRANDEURS}
        self.n, self.forme = dict.fromkeys(GRANDEURS, 0), {}

    def ajouter(self, nom: str, t: np.ndarray) -> None:
        """t : (états, …)."""
        t = np.ascontiguousarray(t, dtype="<f8")
        if self.forme.setdefault(nom, t.shape[1:]) != t.shape[1:]:
            raise ValueError(f"{nom} : forme {t.shape[1:]} au lieu de {self.forme[nom]}")
        self.f[nom].write(t.data)
        self.h[nom].update(t.data)
        self.n[nom] += len(t)

    def finir(self) -> dict[str, dict]:
        self.fermer()
        return {n: {"forme": [self.n[n], *self.forme[n]], "empreinte": self.h[n].hexdigest()} for n in GRANDEURS}

    def fermer(self) -> None:
        for f in getattr(self, "f", {}).values():
            f.close()

    def abandonner(self) -> None:
        self.fermer()
        shutil.rmtree(self.dossier, ignore_errors=True)


def lire(dossier: Path, fichiers: dict[str, dict], controler: bool = True) -> dict[str, np.ndarray]:
    """Tableaux en lecture seule. controler : taille et empreinte comparées à celles qui ont été enregistrées."""
    r = {}
    for nom, d in fichiers.items():
        p, n = Path(dossier) / f"{nom}.f8", 8 * int(np.prod(d["forme"]))
        if not p.is_file() or p.stat().st_size != n:
            raise IntegriteCompromise("Les résultats complets de cette analyse ne sont plus sur ce poste : relancez l'analyse.")
        if controler:
            h = hashlib.blake2b(digest_size=32)
            with open(p, "rb") as f:
                while bloc := f.read(1 << 24):
                    h.update(bloc)
            if h.hexdigest() != d["empreinte"]:
                raise IntegriteCompromise("Les résultats complets de cette analyse ont été altérés : relancez l'analyse.")
        r[nom] = np.asarray(np.memmap(p, dtype="<f8", mode="r", shape=tuple(d["forme"])))
    return r


_a_effacer: set[Path] = set()


def effacer(dossier: Path | str) -> None:
    """Efface un dossier temporaire, et ceux qui n'ont pas pu l'être avant. Windows refuse d'effacer un fichier encore ouvert : il est repris à l'analyse suivante, et à la fermeture du logiciel."""
    _a_effacer.add(Path(dossier))
    for d in list(_a_effacer):
        shutil.rmtree(d, ignore_errors=True)
        if not d.exists():
            _a_effacer.discard(d)


@atexit.register
def _finir() -> None:
    import gc

    gc.collect()
    for d in list(_a_effacer):
        effacer(d)


def place_libre(dossier: Path) -> float:
    d = Path(dossier)
    while not d.is_dir():
        d = d.parent
    return float(shutil.disk_usage(d).free)
