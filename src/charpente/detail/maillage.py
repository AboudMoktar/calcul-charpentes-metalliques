"""Triangles et arêtes d'une pièce, pour l'affichage. Les trous des profilés y sont omis : les boulons les recouvrent."""

from __future__ import annotations

import numpy as np
from ezdxf.math.triangulation import mapbox_earcut_2d

from .pieces import Corps, Piece

COS_ARETE = np.cos(np.radians(25))
_bouts: dict = {}


def _triangles_bout(boucles: list[np.ndarray]) -> np.ndarray:
    """Indices des triangles couvrant le contour percé."""
    cle = tuple(b.tobytes() for b in boucles)
    if cle not in _bouts:
        if len(_bouts) > 2000:
            _bouts.clear()
        p = np.vstack(boucles)
        ind = {(float(x), float(y)): i for i, (x, y) in enumerate(p)}
        t = [[ind[float(v.x), float(v.y)] for v in tri] for tri in mapbox_earcut_2d([tuple(q) for q in boucles[0]], [[tuple(q) for q in b] for b in boucles[1:]])]
        t = np.array(t, int).reshape(-1, 3)
        a, b, c = p[t[:, 0]], p[t[:, 1]], p[t[:, 2]]
        s = (b - a)[:, 0] * (c - a)[:, 1] - (b - a)[:, 1] * (c - a)[:, 0]
        t[s < 0] = t[s < 0][:, ::-1]
        _bouts[cle] = t
    return _bouts[cle]


def _corps(c: Corps, pas: int):
    boucles = c.points(pas)
    p = np.vstack(boucles)
    un = np.column_stack([np.ones(len(p)), p])
    v0, v1 = np.column_stack([un @ c.debut, p]), np.column_stack([un @ c.fin, p])
    tri, nor, ar = [], [], []
    k = 0
    for b in boucles:
        n = len(b)
        i = np.arange(k, k + n)
        j = np.roll(i, -1)
        k += n
        d = p[j] - p[i]
        nl = np.column_stack([np.zeros(n), d[:, 1], -d[:, 0]])
        nl /= np.linalg.norm(nl, axis=1)[:, None]
        tri += [np.stack([v0[i], v0[j], v1[j]], 1), np.stack([v0[i], v1[j], v1[i]], 1)]
        nor += [nl, nl]
        vive = (nl * np.roll(nl, 1, axis=0)).sum(1) < COS_ARETE
        ar += [np.stack([v0[i], v0[j]], 1), np.stack([v1[i], v1[j]], 1), np.stack([v0[i], v1[i]], 1)[vive]]
    t = _triangles_bout(boucles)
    for v, plan, s in ((v0, c.debut, -1), (v1, c.fin, 1)):
        nb = s * np.array([1, -plan[1], -plan[2]])
        nb = nb / np.linalg.norm(nb)
        tri.append(v[t[:, ::s]])
        nor.append(np.tile(nb, (len(t), 1)))
    return np.concatenate(tri), np.concatenate(nor), np.concatenate(ar)


def maillage(p: Piece, pas: int = 3) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(t, 3, 3) triangles, (t, 3) normales, (a, 2, 3) arêtes, en mm dans le repère global."""
    r = [_corps(c, 6 if p.genre not in ("Boulon", "Tige") else 2) if pas == 3 else _corps(c, pas) for c in p.corps]
    t, n, a = (np.concatenate(x) for x in zip(*r, strict=True))
    return t @ p.R + p.origine, n @ p.R, a @ p.R + p.origine
