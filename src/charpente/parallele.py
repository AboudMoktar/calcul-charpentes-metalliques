"""Répartition d'un long calcul sur plusieurs processeurs, en processus séparés. Même ordre et mêmes résultats qu'un calcul d'un seul tenant (à 1e-6 près pour les moments critiques, mis en mémoire par processus).

Le parallélisme est un confort, jamais une condition : s'il ne peut pas démarrer (droits, mémoire, antivirus), le calcul se fait dans le processus courant.
Chaque processus fils pose le même verrou réseau que le logiciel.
"""

from __future__ import annotations

import atexit
import multiprocessing as mp
import os
from collections.abc import Callable, Sequence
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool

MAXIMUM = 8
_bassin: ProcessPoolExecutor | None = None
_hors_service = False


def ouvriers() -> int:
    """Processus à employer ; 1 : pas de parallélisme. CHARPENTECALC_PROCESSUS le force."""
    force = os.environ.get("CHARPENTECALC_PROCESSUS", "")
    if force.isdigit():
        return max(1, int(force))
    return 1 if _hors_service or mp.parent_process() is not None else min(MAXIMUM, os.cpu_count() or 1)


def _preparer() -> None:
    from .securite.reseau import verrouiller

    os.environ["OPENBLAS_NUM_THREADS"] = os.environ["OMP_NUM_THREADS"] = "1"
    verrouiller()


def fermer() -> None:
    global _bassin
    if _bassin is not None:
        _bassin.shutdown(wait=False, cancel_futures=True)
        _bassin = None


def repartir(fonction: Callable, elements: Sequence, *contexte, avance: Callable[[int], None] | None = None) -> list | None:
    """fonction(tranche, *contexte) → liste de résultats, un par élément. Rend tous les résultats dans l'ordre, ou None si le calcul doit se faire sur place.

    `fonction` est au niveau d'un module, et une erreur qu'elle lève ressort ici comme dans un calcul ordinaire. avance(n) : éléments faits ; elle peut interrompre."""
    global _bassin, _hors_service
    n = ouvriers()
    if n < 2 or len(elements) < 2 * n:
        return None
    try:
        if _bassin is None:
            _bassin = ProcessPoolExecutor(n, mp_context=mp.get_context("spawn"), initializer=_preparer)
            atexit.register(fermer)
        pas = max(1, len(elements) // (4 * n))
        taches = [_bassin.submit(fonction, elements[i:i + pas], *contexte) for i in range(0, len(elements), pas)]
        r: list = []
        try:
            for t in taches:
                r += t.result()
                if avance:
                    avance(len(r))
        except BaseException:
            for t in taches:
                t.cancel()
            raise
        return r
    except (BrokenProcessPool, OSError, RuntimeError, ImportError, AttributeError):  # AttributeError : fonction ou contexte non transmissible
        fermer()
        _hors_service = True
        return None
