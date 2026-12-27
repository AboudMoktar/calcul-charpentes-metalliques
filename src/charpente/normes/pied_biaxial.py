"""Pied de poteau en I ou en H sous un effort normal et deux moments.

L'EN 1993-1-8 (6.2.8) ne traite qu'un moment dans le plan de l'âme. Méthode du logiciel, par le théorème statique :
- béton comprimé à fjd au plus, sur la seule zone d'appui de 6.2.5 (semelles et âme élargies de c, dans la platine) ;
- tiges en traction seule, chacune à la part que lui donne le tronçon en T sans effet de levier (6.2.6.11 et tableau 6.2) : rupture de la tige ou flexion de la platine ;
- équilibre exact de N et des deux moments. Le plus fort multiple commun λ de (My, Mz) tenu avec N constant est cherché par programmation linéaire : tout champ d'efforts en équilibre qui ne
  dépasse aucune résistance donne une borne inférieure, si la platine et les tiges sont ductiles.

Le béton des ancrages est fragile : sa sollicitation vient d'une répartition élastique distincte (`tractions_elastiques`), section plane, béton ne tirant pas.
Un pied dont les tiges ne sont pas à l'extérieur des semelles n'a pas de traction de platine programmée : ses tiges ne comptent pas.
"""

from __future__ import annotations

from functools import lru_cache

import numpy as np

from ..domaine.erreurs import DonneesInvalides


@lru_cache(maxsize=512)
def zone(h: float, b: float, tf: float, tw: float, c: float, hp: float, bp: float, n: int = 14) -> np.ndarray:
    """Zone d'appui découpée en cellules : lignes (y, z, aire), en mm."""
    zh, yb = min(hp / 2, h / 2 + c), min(bp / 2, b / 2 + c)
    zi, yw = max(0.0, h / 2 - tf - c), min(yb, tw / 2 + c)
    r = []

    def pave(y0, y1, z0, z1, ny, nz):
        if y1 - y0 < 1e-9 or z1 - z0 < 1e-9:
            return
        dy, dz = (y1 - y0) / ny, (z1 - z0) / nz
        r.extend((y0 + (i + 0.5) * dy, z0 + (j + 0.5) * dz, dy * dz) for i in range(ny) for j in range(nz))

    pave(-yb, yb, zi, zh, n, 4)
    pave(-yb, yb, -zh, -zi, n, 4)
    pave(-yw, yw, -zi, zi, 2, n)
    return np.array(r)


def positions(tiges: int, entraxe: float, ecart: float) -> np.ndarray:
    """(y, z) des tiges, comme la maquette les pose : deux files de part et d'autre, ou une seule dans l'axe si l'entraxe est nul."""
    if entraxe <= 0:
        return np.array([((i - (tiges - 1) / 2) * ecart, 0.0) for i in range(tiges)]).reshape(-1, 2)
    if tiges % 2:
        raise DonneesInvalides(f"{tiges} tiges d'ancrage : deux files égales demandent un nombre pair.")
    par = tiges // 2
    return np.array([((i - (par - 1) / 2) * ecart, s * entraxe / 2) for s in (-1, 1) for i in range(par)]).reshape(-1, 2)


@lru_cache(maxsize=20000)
def multiple(dims: tuple, pos: tuple, fjd: float, F: float, N: float, My: float, Mz: float) -> float:
    """λ : plus forte fraction commune des deux moments tenue sous N (compression positive). 0 si N seul ne passe pas. F : résistance d'une tige en traction."""
    from scipy.optimize import linprog

    Z, P = zone(*dims), np.array(pos, float).reshape(-1, 2)
    e = max(dims[0], 1.0)  # moments rapportés à la hauteur, pour des coefficients du même ordre
    np_, nt = len(Z), len(P)
    f0 = max(abs(N), fjd * Z[:, 2].sum() / 10, 1.0)
    A = np.zeros((3, np_ + nt + 1))
    A[0, :np_], A[0, np_: np_ + nt] = Z[:, 2] * fjd, -F
    A[1, :np_], A[1, np_: np_ + nt], A[1, -1] = Z[:, 2] * fjd * Z[:, 1] / e, -F * P[:, 1] / e, -abs(My) / e
    A[2, :np_], A[2, np_: np_ + nt], A[2, -1] = Z[:, 2] * fjd * Z[:, 0] / e, -F * P[:, 0] / e, -abs(Mz) / e
    c = np.zeros(np_ + nt + 1)
    c[-1] = -1.0
    s = linprog(c, A_eq=A / f0, b_eq=np.array([N, 0.0, 0.0]) / f0, bounds=[(0, 1)] * (np_ + nt) + [(0, 1e6)], method="highs")
    return float(-s.fun) if s.status == 0 else 0.0


def tractions_elastiques(dims: tuple, P: np.ndarray, N: float, My: float, Mz: float, As: float, Lb: float, Ec: float, profondeur: float, E: float = 210000.0) -> np.ndarray:
    """Traction de chaque tige avant toute redistribution, en N : platine indéformable sur la zone d'appui, béton ne tirant pas, tiges ne poussant pas. N compression positive."""
    Z = zone(*dims)
    k, kt = Ec / profondeur * Z[:, 2], E * As / Lb
    G = np.column_stack([np.ones(len(Z)), Z[:, 0], Z[:, 1]])
    T = np.column_stack([np.ones(len(P)), P[:, 0], P[:, 1]])
    S = np.array([N, abs(Mz), abs(My)], float)
    q = np.array([1e-9, 0.0, 0.0])
    L = np.array([1.0, dims[1], dims[0]])  # échelle des inconnues
    energie = lambda v: 0.5 * float((k * np.maximum(G @ v, 0) ** 2).sum() + kt * (np.minimum(T @ v, 0) ** 2).sum()) - float(S @ v)  # noqa: E731
    for _ in range(200):  # Newton sur une énergie convexe : une seule solution
        w, t = G @ q, T @ q
        g = G.T @ (k * np.maximum(w, 0)) + T.T @ (kt * np.minimum(t, 0)) - S
        if np.abs(g / L).max() < 1e-7 * max(1.0, np.abs(S / L).max()):
            return np.maximum(-kt * t, 0.0)
        H = (G * (k * (w > 0))[:, None]).T @ G + (T * (kt * (t < 0))[:, None]).T @ T + np.diag(1e-9 * k.sum() * L**2)
        d, pas, e0 = np.linalg.solve(H, -g), 1.0, energie(q)
        while energie(q + pas * d) > e0 + 1e-4 * pas * float(g @ d) and pas > 1e-6:
            pas /= 2
        q = q + pas * d
    raise DonneesInvalides("Platine de pied : aucun équilibre élastique entre le béton comprimé et les tiges tendues.")
