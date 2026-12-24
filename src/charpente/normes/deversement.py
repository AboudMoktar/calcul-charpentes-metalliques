"""Moment critique élastique de déversement, calculé sur le diagramme de moment réel.

Énergie du second ordre d'une barre à section constante (Vlassov) :
    ½ ∫ (E·Iz·v''² + E·Iw·φ''² + G·It·φ'²) dx + λ ∫ My·v''·φ dx + ½ λ ∫ qz·zg·φ² dx = 0
v : déplacement latéral du centre de cisaillement, φ : rotation. Éléments finis à une dimension, interpolation d'Hermite pour v et φ.
Aucun coefficient C1, C2 n'est donc choisi : la forme du diagramme, la hauteur des charges et les maintiens entrent directement dans le calcul.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import scipy.linalg as la

ELEMENTS = 16
_GX = np.array([-0.861136311594053, -0.339981043584856, 0.339981043584856, 0.861136311594053])
_GW = np.array([0.347854845137454, 0.652145154862546, 0.652145154862546, 0.347854845137454])


@dataclass
class Maintien:
    """Point tenu latéralement. z : hauteur du maintien par rapport au centre de cisaillement (mm) ; rotation : la torsion aussi est bloquée."""

    x: float
    z: float = 0.0
    rotation: bool = False


@dataclass
class Conditions:
    debut: str = "fourche"  # fourche (v = φ = 0) | encastre (v' = φ' = 0 en plus) | libre
    fin: str = "fourche"
    maintiens: list[Maintien] = field(default_factory=list)


def _hermite(s, h):
    """Fonctions d'Hermite, dérivées première et seconde, s dans [0, 1]."""
    return (np.array([1 - 3 * s**2 + 2 * s**3, h * (s - 2 * s**2 + s**3), 3 * s**2 - 2 * s**3, h * (s**3 - s**2)]),
            np.array([(-6 * s + 6 * s**2) / h, 1 - 4 * s + 3 * s**2, (6 * s - 6 * s**2) / h, 3 * s**2 - 2 * s]),
            np.array([(-6 + 12 * s) / h**2, (-4 + 6 * s) / h, (6 - 12 * s) / h**2, (6 * s - 2) / h]))


def facteur_critique(L: float, EIz: float, EIw: float, GIt: float, x: np.ndarray, My: np.ndarray, Vz: np.ndarray, zg: float = 0.0,
                     cond: Conditions | None = None, n: int = ELEMENTS) -> float:
    """λ tel que λ·My(x) provoque le déversement. Unités cohérentes (N, mm). `inf` si aucun moment ne déstabilise.

    x, My, Vz : stations le long de la barre ; un saut de Vz au même x est une charge ponctuelle. zg > 0 : charge appliquée au-dessus du centre de cisaillement.
    """
    cond = cond or Conditions()
    m = float(np.abs(My).max(initial=0.0))
    if m == 0:
        return float("inf")
    noeuds = np.unique(np.concatenate([np.linspace(0, L, n + 1), [min(max(t.x, 0.0), L) for t in cond.maintiens]]))
    noeuds = noeuds[np.concatenate([[True], np.diff(noeuds) > 1e-6 * L])]
    ne, nd = len(noeuds) - 1, 4 * len(noeuds)
    K, G = np.zeros((nd, nd)), np.zeros((nd, nd))
    ux, pos = np.unique(x, return_index=True)
    fm = lambda t: np.interp(t, ux, My[pos])  # noqa: E731 — My est continu, sauf moment concentré (traité comme une variation rapide)
    h = np.diff(noeuds)
    v = 4 * np.arange(ne)[:, None] + np.array([0, 1, 4, 5])
    f = v + 2
    for gx, gw in zip(_GX, _GW, strict=True):
        g = (gx + 1) / 2
        o = np.ones(ne)
        H = np.stack([(1 - 3 * g**2 + 2 * g**3) * o, h * (g - 2 * g**2 + g**3), (3 * g**2 - 2 * g**3) * o, h * (g**3 - g**2)], 1)
        H1 = np.stack([(-6 * g + 6 * g**2) / h, (1 - 4 * g + 3 * g**2) * o, (6 * g - 6 * g**2) / h, (3 * g**2 - 2 * g) * o], 1)
        H2 = np.stack([(-6 + 12 * g) / h**2, (-4 + 6 * g) / h, (6 - 12 * g) / h**2, (6 * g - 2) / h], 1)
        w = gw * h / 2
        a = np.einsum("e,ei,ej->eij", w, H2, H2)
        np.add.at(K, (v[:, :, None], v[:, None, :]), EIz * a)
        np.add.at(K, (f[:, :, None], f[:, None, :]), EIw * a + GIt * np.einsum("e,ei,ej->eij", w, H1, H1))
        c = np.einsum("e,ei,ej->eij", w * fm(noeuds[:-1] + g * h), H2, H)
        np.add.at(G, (v[:, :, None], f[:, None, :]), c)
        np.add.at(G, (f[:, None, :], v[:, :, None]), c)
    if zg:
        for i in range(len(x) - 1):
            dv = Vz[i + 1] - Vz[i]
            if dv == 0:
                continue
            # charge répartie entre deux stations, ou ponctuelle si les stations sont confondues
            pts = [(x[i], 1.0)] if x[i + 1] - x[i] < 1e-9 * L else [((x[i] + x[i + 1]) / 2 + g * (x[i + 1] - x[i]) / 2, wg / 2) for g, wg in zip(_GX, _GW, strict=True)]
            for t, wg in pts:
                e = min(int(np.searchsorted(noeuds, t, side="right")) - 1, ne - 1)
                h = noeuds[e + 1] - noeuds[e]
                f = [4 * e + 2, 4 * e + 3, 4 * e + 6, 4 * e + 7]
                H = _hermite((t - noeuds[e]) / h, h)[0]
                G[np.ix_(f, f)] += dv * zg * wg * np.outer(H, H)
    fixes = set()
    for quoi, k in ((cond.debut, 0), (cond.fin, len(noeuds) - 1)):
        if quoi != "libre":
            fixes |= {4 * k, 4 * k + 2} | ({4 * k + 1, 4 * k + 3} if quoi == "encastre" else set())
    # Maintien excentré : v + z·φ = 0, imposé en éliminant v.
    P = np.eye(nd)
    for t in cond.maintiens:
        k = int(np.argmin(np.abs(noeuds - t.x)))
        if 4 * k in fixes:
            continue
        P[4 * k, :] = 0
        P[4 * k, 4 * k + 2] = -t.z
        fixes.add(4 * k)
        if t.rotation:
            fixes.add(4 * k + 2)
    libres = [i for i in range(nd) if i not in fixes]
    P = P[:, libres]
    K, G = P.T @ K @ P, P.T @ G @ P
    # mise à l'échelle, puis plus grande valeur propre de -G x = μ K x : λ = 1/μ
    d = 1 / np.sqrt(np.diag(K))
    K, G = K * np.outer(d, d), G * np.outer(d, d)
    try:
        mu = la.eigh(-G, K, eigvals_only=True, subset_by_index=[len(libres) - 1, len(libres) - 1])[0]
    except la.LinAlgError:
        return 0.0  # barre non tenue
    return 1.0 / mu if mu > 0 else float("inf")


def mcr_uniforme(L: float, EIz: float, EIw: float, GIt: float) -> float:
    """Moment critique sous moment constant, appuis à fourche : solution exacte."""
    return float(np.pi / L * np.sqrt(EIz * (GIt + np.pi**2 * EIw / L**2)))
