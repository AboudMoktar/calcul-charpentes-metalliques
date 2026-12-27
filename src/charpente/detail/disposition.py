"""Place des pièces autour d'un nœud : obstacles pris comme des polyèdres convexes, longueur libre d'une barre, contour d'un gousset qui les évite.

Tout est géométrique, en mm. Les arrondis des profilés sont couverts par des boîtes un peu plus larges ; le contrôle final reste celui des solides exacts (`solides.interferences`).
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass

import numpy as np

JEU = 8.0  # mm, entre une barre ou un gousset et la pièce voisine


@dataclass
class Convexe:
    """Points x tels que A·x <= b, repère global."""

    A: np.ndarray
    b: np.ndarray
    bas: np.ndarray
    haut: np.ndarray
    sommets: np.ndarray | None = None  # de la pièce elle-même, sans le jeu

    def gonfle(self, jeu: float) -> Convexe:
        return Convexe(self.A, self.b + jeu, self.bas - jeu, self.haut + jeu, self.sommets)

    def borne(self, n: np.ndarray, d: float) -> Convexe:
        """Réduit aux points tels que n·x <= d."""
        return Convexe(np.vstack([self.A, n]), np.append(self.b, d), self.bas, self.haut, self.sommets)

    def devant(self, n: np.ndarray, d: float) -> bool:
        """La pièce, sans son jeu, dépasse-t-elle du côté n·x > d ?"""
        return float((self.sommets @ n).max()) > d + 0.5


def _enveloppe(q: np.ndarray) -> np.ndarray:
    """Enveloppe convexe plane, sens direct (chaîne monotone)."""
    p = sorted({(round(float(a), 6), round(float(b), 6)) for a, b in q})
    if len(p) < 3:
        return np.array(p)
    croix = lambda o, a, b: (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])  # noqa: E731
    r = []
    for s in (p, p[::-1]):
        h = []
        for x in s:
            while len(h) > 1 and croix(h[-2], h[-1], x) <= 1e-9:
                h.pop()
            h.append(x)
        r += h[:-1]
    return np.array(r)


def rectangles(forme: str, d: dict, q: np.ndarray) -> list[np.ndarray]:
    """Section décomposée en rectangles (y, z), congés compris par excès."""
    r = lambda y0, y1, z0, z1: np.array([(y0, z0), (y1, z0), (y1, z1), (y0, z1)], float)  # noqa: E731
    (y0, z0), (y1, z1) = q.min(0), q.max(0)
    if forme in ("I", "IPN", "PRS") and "tf" in d and "tw" in d:
        c, tf, tw = (d.get("r") or 0.0), d["tf"], d["tw"]
        conges = [r(-tw / 2 - c / 2, tw / 2 + c / 2, a, b) for a, b in ((z1 - tf - c / 2, z1 - tf), (z0 + tf, z0 + tf + c / 2))] if c else []
        return [r(y0, y1, z1 - tf, z1), r(y0, y1, z0, z0 + tf), r(-tw / 2, tw / 2, z0, z1), *conges]
    if forme == "L":
        t = d["t"]
        return [r(y0, y0 + t, z0, z1), r(y0, y1, z0, z0 + t)]
    if forme in ("U", "UPN") and "tf" in d and "tw" in d:
        return [r(y0, y0 + d["tw"], z0, z1), r(y0, y1, z1 - 1.3 * d["tf"], z1), r(y0, y1, z0, z0 + 1.3 * d["tf"])]
    return [_enveloppe(q)]


def convexes(p) -> list[Convexe]:
    """Pièce (profilé ou plat) en polyèdres convexes. Refaits seulement si la pièce a été coupée, déplacée ou retaillée depuis. À ne pas modifier : la liste est partagée."""
    cle = (p.forme, p.genre, p.R.tobytes(), p.origine.tobytes(), tuple(p.dimensions.items()), *((tuple(c.debut), tuple(c.fin), tuple(q.tobytes() for q in c.leger) if c.leger else repr(c.boucles[0])) for c in p.corps))
    memo = p.__dict__.get("_convexes")
    if memo is None or memo[0] != cle:
        memo = p.__dict__["_convexes"] = (cle, _convexes(p))
    return memo[1]


def _convexes(p) -> list[Convexe]:
    r = []
    for c in p.corps:
        q = np.vstack([c.points()[0]])
        for poly in rectangles(p.forme, p.dimensions, q) if p.genre == "Profilé" else [_enveloppe(q)]:
            e = np.roll(poly, -1, 0) - poly
            n = np.column_stack([np.zeros(len(e)), e[:, 1], -e[:, 0]]) / np.linalg.norm(e, axis=1)[:, None]
            A = [*n, np.array([-1.0, c.debut[1], c.debut[2]]), np.array([1.0, -c.fin[1], -c.fin[2]])]
            b = [*(n[:, 1:] * poly).sum(1), -c.debut[0], c.fin[0]]
            k = np.array([np.linalg.norm(a) for a in A])
            A, b = np.array(A) / k[:, None], np.array(b) / k
            G = A @ p.R  # local → global
            un = np.column_stack([np.ones(len(poly)), poly])
            s = np.concatenate([np.column_stack([un @ f, poly]) for f in (c.debut, c.fin)]) @ p.R + p.origine
            r.append(Convexe(G, b + G @ p.origine, s.min(0), s.max(0), s))
    return r


def boite(origine, R, x0, x1, y0, y1, z0, z1) -> Convexe:
    A = np.concatenate([R, -R])
    o = R @ origine
    b = np.array([x1 + o[0], y1 + o[1], z1 + o[2], -x0 - o[0], -y0 - o[1], -z0 - o[2]])
    s = np.array([origine + x * R[0] + y * R[1] + z * R[2] for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)])
    return Convexe(A, b, s.min(0), s.max(0), s)


_TRIPLETS: dict[int, np.ndarray] = {}


def sommets_communs(a: Convexe, b: Convexe) -> np.ndarray:
    """Sommets de l'intersection de deux convexes ; vide s'ils ne se touchent pas."""
    if (a.bas > b.haut).any() or (b.bas > a.haut).any():
        return np.zeros((0, 3))
    A, h = np.concatenate([a.A, b.A]), np.concatenate([a.b, b.b])
    n = len(A)
    if n not in _TRIPLETS:
        _TRIPLETS[n] = np.array(list(itertools.combinations(range(n), 3)))
    t = _TRIPLETS[n]
    M, d = A[t], h[t]
    # règle de Cramer, vectorisée
    c = np.cross(M[:, 1], M[:, 2])
    det = (M[:, 0] * c).sum(1)
    ok = np.abs(det) > 1e-6
    M, d, c, det = M[ok], d[ok], c[ok], det[ok]
    x = (d[:, :1] * c + d[:, 1:2] * np.cross(M[:, 2], M[:, 0]) + d[:, 2:] * np.cross(M[:, 0], M[:, 1])) / det[:, None]
    return x[(x @ A.T <= h + 1e-5).all(1)]


def intervalles(zones: list[Convexe], obstacles: list[Convexe], origine, x) -> list[tuple[float, float]]:
    """Portions de l'axe (origine, x) où une des zones rencontre un obstacle."""
    r = []
    for z in zones:
        for o in obstacles:
            s = sommets_communs(z, o)
            if len(s):
                u = (s - origine) @ x
                r.append((float(u.min()), float(u.max())))
    return r


def depart_libre(iv: list[tuple[float, float]], depart: float, longueur: float) -> float:
    """Plus petite distance >= depart après laquelle `longueur` mm sont libres."""
    while True:
        gene = [b for a, b in iv if a < depart + longueur - 1e-6 and b > depart + 1e-6]
        if not gene:
            return depart
        depart = max(gene)


def _separes(p: np.ndarray, q: np.ndarray) -> bool:
    """Deux polygones convexes plans sont-ils disjoints ? (axes séparateurs)"""
    for a in (p, q):
        e = np.roll(a, -1, 0) - a
        lg = np.linalg.norm(e, axis=1)
        n = np.column_stack([e[:, 1], -e[:, 0]])[lg > 0.01] / lg[lg > 0.01, None]  # sommets confondus : pas de direction
        u, v = p @ n.T, q @ n.T
        if ((u.max(0) <= v.min(0) + 0.05) | (v.max(0) <= u.min(0) + 0.05)).any():
            return True
    return False


def empreintes(obstacles: list[Convexe], tranche: Convexe, origine, u, v) -> list[np.ndarray]:
    """Traces convexes des obstacles dans l'épaisseur d'un plat, en coordonnées (u, v) de son plan."""
    r = []
    for o in obstacles:
        s = sommets_communs(tranche, o)
        if len(s) > 2:
            e = _enveloppe(np.column_stack([(s - origine) @ u, (s - origine) @ v]))
            if len(e) > 2:
                r.append(e)
    return r


def contact(tete: np.ndarray, p0: np.ndarray, d: np.ndarray, borne: tuple[float, float], vise: float, mini: float, traces: list[np.ndarray]) -> tuple[float, float] | None:
    """Cordon (a, b) le long de p0 + s·d, le moins sollicité : (1 + 6·e/L)/L, à égalité en dessous de ce que donne `vise` centré ; puis le plus court.
    L'enveloppe du cordon et de la tête du gousset ne doit atteindre aucune trace."""
    choix = []
    for L in (L for L in (40, 60, 80, 100, 120, 150, 180, 220, 260, 300) if L >= mini):
        lo, hi = borne[0] + L / 2, borne[1] - L / 2
        choix += [(max((1 + 6 * abs(c) / L) / L, 1 / vise), L, c) for c in range(-450, 451, 10) if lo <= c <= hi]
    for _, L, c in sorted(choix):
        e = _enveloppe(np.vstack([tete, p0 + d * (c - L / 2), p0 + d * (c + L / 2)]))
        if all(_separes(e, t) for t in traces):
            return float(c - L / 2), float(c + L / 2)
    return None


def enveloppe(q) -> np.ndarray:
    return _enveloppe(np.asarray(q, float))
