"""Stabilité d'une ossature selon le rang exact de sa matrice (SVD dense), et générateur d'ossatures mutilées au hasard."""

from collections import Counter

import numpy as np
from test_structure import ART, ENC, MATERIAUX, SECTIONS, modele

from charpente.domaine.erreurs import DonneesInvalides
from charpente.structure import solveur
from charpente.structure.analytique import construire


def verdict(a) -> str:
    """« liaison », « charge », « instable », « limite » ou « stable », sans passer par la factorisation du solveur."""
    k, f = solveur._rigidites(a), solveur._encastrement(a)
    try:
        solveur._condenser(a, k, f)
    except solveur.Instabilite:
        return "liaison"
    n = len(a.noeuds)
    K, F = np.zeros((6 * n, 6 * n)), a.f_noeuds.reshape(len(a.cas), -1).copy()
    for t in range(len(a.longueur)):
        T = np.kron(np.eye(4), a.rotation[t])
        d = np.r_[6 * a.connexion[t, 0] + np.arange(6), 6 * a.connexion[t, 1] + np.arange(6)]
        K[np.ix_(d, d)] += T.T @ k[t] @ T
        F[:, d] -= f[:, t] @ T
    libre = ~a.bloque.ravel()
    for i in range(n):  # rotation propre d'un nœud entièrement articulé : sans effet, sauf si un moment y agit
        d = [6 * i + 3 + j for j in range(3) if libre[6 * i + 3 + j]]
        if d:
            for val, vec in zip(*(lambda w, v: (w, v.T))(*np.linalg.eigh(K[np.ix_(d, d)])), strict=True):
                if val <= 1e-6:
                    if np.abs(F[:, d] @ vec).max() > 1e-6:
                        return "charge"
                    K[np.ix_(d, d)] += 1e4 * np.outer(vec, vec)
    K = K[np.ix_(libre, libre)]
    if not K.size:
        return "stable"
    e = np.sqrt(np.maximum(np.diag(K), 1e-30))
    s = np.linalg.svd(K / np.outer(e, e), compute_uv=False)
    return "instable" if s[-1] < 1e-12 * s[0] else "limite" if s[-1] < 1e-10 * s[0] else "stable"


def ossature(graine: int):
    r = np.random.default_rng(1000 + graine)
    plan = bool(r.integers(2))
    nx, nz = r.integers(1, 4), r.integers(1, 4)
    ny = 1 if plan else r.integers(1, 3)
    e = 0 if r.random() < .5 else .3
    P = {(i, j, k): (i * 4 + r.uniform(-e, e), j * 5. * (not plan), k * 3 + r.uniform(-e, e)) for i in range(nx + 1) for j in range(ny) for k in range(nz + 1)}
    LI = [[], ["My", "Mz"], ["Mt", "My", "Mz"], ["N"], ["Vz"]]
    LJ = [[], ["My", "Mz"], ["Mt", "My", "Mz"], ["My"]]
    B = []
    nom = lambda p: "N" + "".join(map(str, p))  # noqa: E731

    def barre(p, q, proba):
        if q in P and r.random() < proba:
            B.append(dict(id=f"B{len(B)}", i=nom(p), j=nom(q), profil=["S", "T"][r.integers(2)], relache_i=LI[r.choice(5, p=[.45, .38, .09, .04, .04])],
                          relache_j=LJ[r.choice(4, p=[.5, .35, .05, .1])]))

    for i, j, k in P:
        barre((i, j, k), (i, j, k + 1), .92)
        if k:
            barre((i, j, k), (i + 1, j, k), .92)
            barre((i, j, k), (i, j + 1, k), .92)
        barre((i, j, k), (i + 1, j, k + 1), .25)
        barre((i, j, k), (i, j + 1, k + 1), .25)
    appuis = {nom(p): [ENC, ART, ["dz"], ["dx", "dz"], ["dy", "dz"]][r.choice(5, p=[.3, .4, .15, .1, .05])] for p in P if p[2] == 0 and r.random() < .8}
    if not B or not appuis:
        return None
    return modele({nom(p): c for p, c in P.items()}, B, appuis, [dict(barre=B[0]["id"], q1=-3)], [dict(point=B[0]["j"], fx=1.0, fz=-2.0)], plan=plan)


def comparer(graines) -> tuple[Counter, list]:
    bilan, desaccords = Counter(), []
    for n in graines:
        m = ossature(n)
        if m is None:
            continue
        try:
            a = construire(m, SECTIONS, MATERIAUX)
        except DonneesInvalides:
            bilan["refus avant calcul"] += 1
            continue
        v = verdict(a)
        bilan[v] += 1
        try:
            solveur.resoudre(a)
            accepte = True
        except solveur.Instabilite:
            accepte = False
        if v != "limite" and accepte != (v == "stable"):
            desaccords.append((n, v, accepte))
    return bilan, desaccords


if __name__ == "__main__":
    import sys

    print(comparer(range(int(sys.argv[1]))))
