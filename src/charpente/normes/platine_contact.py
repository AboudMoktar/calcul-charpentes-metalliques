"""Répartition des efforts sous une platine de pied de poteau, sans supposer où se trouve le centre de compression.

La platine est une poutre élastique de la largeur d'appui, posée sur un béton qui ne travaille qu'en compression (raideur Ec/h) et retenue par des files de tiges qui ne travaillent qu'en traction (raideur E·As/Lb).
Elle donne la traction des tiges avant toute redistribution : c'est elle qu'il faut pour une rupture fragile du béton autour des ancrages, où l'EN 1992-4 (6.1) n'admet pas la répartition plastique
de l'EN 1993-1-8, 6.2.8. Hypothèses : deux files de tiges, poteau rigide au droit de la platine, flexion dans un seul plan. Unités : N, mm.

Étude et comparaison : docs/ETUDE_D1.md, outils/etude_pied_poteau.py (programme séparé, sans code commun).
"""

from __future__ import annotations

from functools import lru_cache

import numpy as np
from scipy.linalg import solveh_banded

from ..domaine.erreurs import DonneesInvalides


@lru_cache(maxsize=20000)
def traction_elastique(N: float, M: float, hp: float, bp: float, tp: float, bras: float, entraxe: float, As: float, Lb: float, Ec: float, profondeur: float, E: float = 210000.0) -> tuple[float, float]:
    """(traction de la file la plus chargée, position du centre de compression), N compression positive, M ≥ 0. As : aire des tiges d'une file ; bras : entre axes des semelles."""
    fixes = sorted({round(v, 6) for v in (-hp / 2, hp / 2, -entraxe / 2, entraxe / 2, -bras / 2, bras / 2)})
    x = [fixes[0]]
    for a, b in zip(fixes, fixes[1:], strict=False):  # des nœuds exactement sous les semelles et les tiges
        k = max(1, int(np.ceil((b - a) / (hp / 60))))
        x += [a + (b - a) * i / k for i in range(1, k + 1)]
    x = np.array(x)
    n, dx = len(x) - 1, np.diff(x)
    aire = np.zeros(n + 1)
    aire[:-1] += dx / 2
    aire[1:] += dx / 2
    ks, kt, EI = Ec / profondeur * bp * aire, E * As / Lb, E * bp * tp**3 / 12
    ou = lambda v: int(np.argmin(np.abs(x - v)))  # noqa: E731
    tiges, semelles = [ou(-entraxe / 2), ou(entraxe / 2)], [ou(-bras / 2), ou(bras / 2)]
    nd = 2 * (n + 1)
    base = np.zeros((4, nd))  # bande supérieure de la rigidité de flexion
    i = np.arange(n)
    a, b, c, d = 12 * EI / dx**3, 6 * EI / dx**2, 4 * EI / dx, 2 * EI / dx
    for (r, s), v in {(0, 0): a, (0, 1): b, (0, 2): -a, (0, 3): b, (1, 1): c, (1, 2): -b, (1, 3): d, (2, 2): a, (2, 3): -b, (3, 3): c}.items():
        np.add.at(base, (3 - (s - r), 2 * i + s), v)
    F = np.zeros(nd)
    F[2 * semelles[0]] = N / 2 - M / bras
    F[2 * semelles[1]] = N / 2 + M / bras
    contact, tendu = np.ones(n + 1, bool), np.array([N / 2 < M / bras, False])
    for _ in range(100):
        K = base.copy()
        K[3, 0::2] += np.where(contact, ks, 0.0) + 1e-9 * ks.sum()
        for q in (0, 1):
            if tendu[q]:
                K[3, 2 * tiges[q]] += kt
        try:
            w = solveh_banded(K, F, check_finite=False)[0::2]
        except np.linalg.LinAlgError:
            raise DonneesInvalides("Platine de pied : aucun équilibre entre le béton comprimé et les tiges tendues.") from None
        nc, nt = w > 0, w[tiges] < 0
        if (nc == contact).all() and (nt == tendu).all():
            break
        contact, tendu = nc, nt
    else:
        raise DonneesInvalides("Platine de pied : le contact avec le béton ne se stabilise pas.")
    p, T = np.where(contact, ks * w, 0.0), np.where(tendu, -kt * w[tiges], 0.0)
    if abs(p.sum() - T.sum() - N) > 1e-3 * (abs(N) + abs(M) / bras) or abs((p * x).sum() - (T * x[tiges]).sum() - M) > 1e-3 * (abs(M) + abs(N) * bras):
        raise DonneesInvalides("Platine de pied : l'équilibre n'est pas vérifié.")
    return float(T.max()), float((p * x).sum() / p.sum()) if p.sum() > 0 else 0.0
