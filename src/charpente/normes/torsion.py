"""Torsion des barres à section ouverte : torsion uniforme et gauchissement gêné (théorie de Vlassov), puis contraintes sur la ligne moyenne des parois.

Le moment de torsion total T(x), au centre de cisaillement, se partage entre la torsion uniforme et la torsion de gauchissement :
    T = G·It·θ - E·Iw·θ''      θ = dφ/dx, torsion par unité de longueur
    B = -E·Iw·θ'               bimoment ; dB/dx = T - G·It·θ
Entre deux abscisses où T varie linéairement, la solution est exacte : θ = T / (G·It), plus deux exponentielles de longueur a = √(E·Iw / (G·It)).
Un bout est libre de gauchir (B = 0) ou ne gauchit pas (θ = 0). Entre les deux, aucun réglage n'est deviné : l'appelant demande les quatre cas et garde le pire.

Contraintes, avec la convention de signes des barres (My > 0 tend la face z < 0, Mz > 0 tend la face y < 0) :
    σ = N/A - My·z/Iy - Mz·y/Iz + B·ω/Iw       (flexion déviée comprise quand Iyz n'est pas nul)
    q = -∫ t·(dσ/dx) ds depuis un bord libre,   τ = |q|/t + |Tt|·t/It
ω : aire sectorielle, comptée depuis le centre de cisaillement. Élastique et au premier ordre : l'amplification par φ·My revient à l'appelant.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

import numpy as np

OUVERTES = ("I", "IPN", "PRS", "U", "UPN", "L")
CAS = ((False, False), (True, True), (True, False), (False, True))  # gauchissement empêché au début, à la fin
_PAR_PAROI = 9  # points contrôlés sur chaque paroi


@dataclass
class Reponse:
    """Le long de la barre, une ligne par diagramme de T."""

    theta: np.ndarray
    B: np.ndarray
    phi: np.ndarray  # rotation comptée depuis le début de la barre


def repondre(x: np.ndarray, T: np.ndarray, GIt: float, EIw: float, gene: tuple[bool, bool] = (False, False)) -> Reponse:
    """x croissant, répété là où T saute ; T de forme (…, stations). Unités cohérentes."""
    x, T = np.asarray(x, float), np.atleast_2d(np.asarray(T, float))
    L = x[-1] - x[0]
    gauche = np.nonzero(np.diff(x) > 1e-9 * L)[0]  # intervalles de longueur non nulle
    h = np.diff(x)[gauche]
    p0, p1 = T[:, gauche] / GIt, T[:, gauche + 1] / GIt  # torsion uniforme aux deux bouts de chaque intervalle
    noeud = np.zeros(len(x), int)  # rang du nœud de chaque station
    noeud[1:] = np.cumsum(np.diff(x) > 1e-9 * L)
    if EIw <= 0:
        t = T / GIt
        return Reponse(t, np.zeros_like(t), np.concatenate([np.zeros((len(T), 1)), np.cumsum(h * (p0 + p1) / 2, 1)], 1)[:, noeud])
    k = np.sqrt(GIt / EIw)
    e = np.exp(-k * h)
    coth, csch, tanh = (1 + e * e) / (1 - e * e), 2 * e / (1 - e * e), (1 - e) / (1 + e)
    n, pente = len(h) + 1, (p1 - p0) / h
    M, b = np.zeros((n, n)), np.zeros((len(T), n))
    i = np.arange(n - 1)
    # θ' continu : bout droit de l'intervalle précédent, bout gauche du suivant
    M[i + 1, i + 1] += k * coth
    M[i, i] += k * coth
    M[i + 1, i] -= k * csch
    M[i, i + 1] -= k * csch
    b[:, 1:] -= pente + k * (csch * p0 - coth * p1)
    b[:, :-1] += pente + k * (coth * p0 - csch * p1)
    for bout, j in zip(gene, (0, n - 1), strict=True):
        if bout:
            M[j], b[:, j] = 0.0, 0.0
            M[j, j] = 1.0
    th = np.linalg.solve(M, b.T).T
    a0, a1 = th[:, :-1] - p0, th[:, 1:] - p1
    d = np.zeros_like(th)  # θ' aux nœuds
    d[:, :-1] = pente - a0 * k * coth + a1 * k * csch
    d[:, -1] = (pente - a0 * k * csch + a1 * k * coth)[:, -1]
    phi = np.concatenate([np.zeros((len(T), 1)), np.cumsum(h * (p0 + p1) / 2 + (a0 + a1) * tanh / k, 1)], 1)
    return Reponse(th[:, noeud], -EIw * d[:, noeud], phi[:, noeud])


def tenir(x: np.ndarray, T: np.ndarray, GIt: float, EIw: float, gene: tuple[bool, bool], tourne: float = 0.0) -> tuple[np.ndarray, Reponse]:
    """T à une constante près, fixée pour que les deux bouts tournent de « tourne » l'un par rapport à l'autre : 0 pour une barre tenue en torsion à ses deux bouts."""
    T = np.atleast_2d(np.asarray(T, float))
    r = repondre(x, np.vstack([T, np.ones(T.shape[1])]), GIt, EIw, gene)
    c = (tourne - r.phi[:-1, -1]) / r.phi[-1, -1]
    plus = lambda v: v[:-1] + c[:, None] * v[-1]  # noqa: E731
    return T + c[:, None], Reponse(plus(r.theta), plus(r.B), plus(r.phi))


# ------------------------------------------------------------------------------------------ section


@dataclass(frozen=True)
class Parois:
    """Points de contrôle de la ligne moyenne. mm et ses puissances ; y, z comptés depuis le centre de gravité, prolongés jusqu'à la fibre extrême."""

    y: np.ndarray
    z: np.ndarray
    w: np.ndarray  # aire sectorielle
    t: np.ndarray
    Sy: np.ndarray  # ∫ t·z ds, ∫ t·y ds, ∫ t·ω ds depuis les bords libres, avec les propriétés de la ligne moyenne
    Sz: np.ndarray
    Sw: np.ndarray
    Iy: float  # de la ligne moyenne : les flux de cisaillement redonnent exactement V et Tw
    Iz: float
    Iyz: float
    Iw: float
    centre: tuple[float, float]  # centre de cisaillement depuis le centre de gravité


def _squelette(forme: str, d: dict) -> tuple[np.ndarray, list[tuple[int, int, float]], np.ndarray]:
    """Nœuds de la ligne moyenne, parois (nœud, nœud, épaisseur), et fibre extrême associée à chaque nœud."""
    h, b = d["h"], d["b"]
    if forme == "L":
        t = d["t"]
        return np.array([[b, t / 2], [t / 2, t / 2], [t / 2, h]]), [(0, 1, t), (1, 2, t)], np.array([[b, 0.0], [0.0, 0.0], [0.0, h]])
    tw, tf = d["tw"], d["tf"]
    if forme in ("U", "UPN"):
        hm = h - tf
        return (np.array([[b, hm + tf / 2], [tw / 2, hm + tf / 2], [tw / 2, tf / 2], [b, tf / 2]]), [(0, 1, tf), (1, 2, tw), (2, 3, tf)], np.array([[b, h], [0.0, h], [0.0, 0.0], [b, 0.0]]))
    b2, tf2 = d.get("b2") or b, d.get("tf2") or tf
    zh, zb = h - tf / 2, tf2 / 2
    return (np.array([[-b / 2, zh], [0, zh], [b / 2, zh], [-b2 / 2, zb], [0, zb], [b2 / 2, zb]]), [(0, 1, tf), (2, 1, tf), (1, 4, tw), (4, 3, tf2), (4, 5, tf2)],
            np.array([[-b / 2, h], [0, h], [b / 2, h], [-b2 / 2, 0], [0, 0], [b2 / 2, 0]]))


@lru_cache(maxsize=512)
def _parois(forme: str, dims: tuple) -> Parois:
    N, parois, F = _squelette(forme, dict(dims))
    i, j, t = (np.array(c) for c in zip(*parois, strict=True))
    L = np.linalg.norm(N[j] - N[i], axis=1)
    dA = t * L
    g = (dA[:, None] * (N[i] + N[j]) / 2).sum(0) / dA.sum()
    P, F = N - g, F - g
    croise = lambda u, v: float((dA * (2 * u[i] * v[i] + 2 * u[j] * v[j] + u[i] * v[j] + u[j] * v[i]) / 6).sum())  # noqa: E731 — ∫ u·v·t ds, u et v linéaires sur chaque paroi
    Iy, Iz, Iyz = croise(P[:, 1], P[:, 1]), croise(P[:, 0], P[:, 0]), croise(P[:, 0], P[:, 1])

    def sectorielle(pole):
        """ω = ∫ rn ds, avec rn la composante x de r ∧ tangente, comptée depuis le nœud 1 puis recentrée."""
        w, vus = np.zeros(len(P)), {1}
        reste = list(range(len(i)))
        while reste:
            for m in list(reste):
                a, b = int(i[m]), int(j[m])
                if (a in vus) == (b in vus):
                    continue
                r0, r1 = P[a] - pole, P[b] - pole
                saut = r0[0] * r1[1] - r0[1] * r1[0]  # deux fois l'aire balayée de a vers b
                if a in vus:
                    w[b] = w[a] + saut
                else:
                    w[a] = w[b] - saut
                vus |= {a, b}
                reste.remove(m)
        return w - float((dA * (w[i] + w[j]) / 2).sum()) / dA.sum()

    w0 = sectorielle(np.zeros(2))
    Iwy, Iwz = croise(w0, P[:, 0]), croise(w0, P[:, 1])  # ∫ ω·y dA, ∫ ω·z dA depuis le centre de gravité
    D = Iy * Iz - Iyz**2
    # le centre de cisaillement est le pôle pour lequel ces deux intégrales s'annulent
    ys, zs = (Iwz * Iz - Iwy * Iyz) / D, -(Iwy * Iy - Iwz * Iyz) / D
    w = sectorielle(np.array([ys, zs]))
    Iw = croise(w, w)
    # moments statiques accumulés depuis les bords libres, paroi par paroi
    V = np.stack([P[:, 1], P[:, 0], w], 1)
    total = dA[:, None] * (V[i] + V[j]) / 2

    def amont(m, depart):
        """Intégrale sur tout ce qui s'attache au nœud de départ de la paroi m, paroi m exclue."""
        s, vus, pile = np.zeros(3), {m}, [depart]
        while pile:
            k = pile.pop()
            for q in range(len(i)):
                if q not in vus and k in (i[q], j[q]):
                    vus.add(q)
                    s += total[q]
                    pile.append(int(j[q] if i[q] == k else i[q]))
        return s

    s = np.linspace(0, 1, _PAR_PAROI)[:, None]
    cols = [[], [], [], []]
    for m in range(len(i)):
        a, b = V[i[m]], V[j[m]]
        cols[0].append(F[i[m]] + s * (F[j[m]] - F[i[m]]))
        cols[1].append((w[i[m]] + s * (w[j[m]] - w[i[m]]))[:, 0])
        cols[2].append(np.full(len(s), t[m]))
        cols[3].append(amont(m, int(i[m])) + dA[m] * (a * s + (b - a) * s**2 / 2))
    Y, S = np.concatenate(cols[0]), np.concatenate(cols[3])
    grand = max(float(np.ptp(N, axis=0).max()) ** 2, 1.0)
    if Iw < 1e-12 * grand**2 * dA.sum():  # parois concourantes (cornière) : aucun gauchissement de la ligne moyenne
        Iw = 0.0
    return Parois(Y[:, 0], Y[:, 1], np.concatenate(cols[1]), np.concatenate(cols[2]), S[:, 0], S[:, 1], S[:, 2], Iy, Iz, Iyz, Iw, (float(ys), float(zs)))


def parois(forme: str, d: dict) -> Parois:
    return _parois(forme, tuple(sorted((k, float(v)) for k, v in d.items() if v is not None and k in ("h", "b", "tw", "tf", "t", "b2", "tf2"))))


def contraintes(p: Parois, c, N, Vy, Vz, My, Mz, Tt, Tw, B) -> tuple[np.ndarray, np.ndarray]:
    """(σ, τ) de chaque station (ligne) en chaque point (colonne), MPa. c : caractéristiques exactes de la section, congés compris, pour σ."""
    col = lambda v: np.asarray(v, float).reshape(-1, 1)  # noqa: E731
    N, Vy, Vz, My, Mz, Tt, Tw, B = (col(v) for v in (N, Vy, Vz, My, Mz, Tt, Tw, B))
    D = c.Iy * c.Iz - c.Iyz**2
    s = N / c.A - ((My * c.Iz - Mz * c.Iyz) * p.z + (Mz * c.Iy - My * c.Iyz) * p.y) / D
    Dm = p.Iy * p.Iz - p.Iyz**2
    q = ((Vz * p.Iz - Vy * p.Iyz) * p.Sy + (Vy * p.Iy - Vz * p.Iyz) * p.Sz) / Dm
    if p.Iw:
        s = s + B * p.w / p.Iw
        q = q + Tw * p.Sw / p.Iw
    return s, np.abs(q) / p.t + np.abs(Tt) * p.t / c.It
