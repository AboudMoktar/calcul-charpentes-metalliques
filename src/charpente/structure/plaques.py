"""Plaque rectangulaire par éléments finis : flexion, effort dans le plan et voilement élastique.

Flexion : élément de Mindlin à 4 nœuds, cisaillement interpolé (MITC4), sans verrouillage pour les plaques minces.
Dans le plan : quadrilatère à 4 nœuds avec modes incompatibles (Q6). Voilement : (K + λ Kg) φ = 0, contraintes de membrane réelles.
Matériau élastique linéaire, petits déplacements. Unités : mm, N, MPa.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
import scipy.sparse as sp
import scipy.sparse.linalg as spl

from ..domaine.erreurs import DonneesInvalides

BORDS = ("gauche", "droite", "bas", "haut")
APPUIS = {"libre": "Libre", "appuye": "Appuyé", "encastre": "Encastré"}
NON_TRAITE = ["plasticité et effort membranaire de grande flèche", "contact et décollement", "fatigue", "concentrations de contraintes aux angles rentrants des ouvertures", "résistance post-critique (EN 1993-1-5)"]
G = 1 / math.sqrt(3)


@dataclass
class Ouverture:
    x0: float
    y0: float
    x1: float
    y1: float


@dataclass
class ChargePlaque:
    """genre « surface » : q (MPa) sur le rectangle donné, ou partout. « point » : fz (N) en (x0, y0). « bord » : nx et nxy, forces par mm (N/mm), traction positive, sur un bord."""

    genre: str
    q: float = 0.0
    x0: float | None = None
    y0: float | None = None
    x1: float | None = None
    y1: float | None = None
    bord: str = ""
    n: float = 0.0
    t: float = 0.0


@dataclass
class Plaque:
    L: float
    H: float
    t: float
    E: float = 210000.0
    nu: float = 0.3
    bords: dict[str, str] = field(default_factory=lambda: dict.fromkeys(BORDS, "appuye"))  # flexion
    tenus: dict[str, str] = field(default_factory=dict)  # dans le plan : "x", "y", "xy" ; vide : appuis isostatiques
    ouvertures: list[Ouverture] = field(default_factory=list)
    appuis: list[tuple[float, float]] = field(default_factory=list)  # appuis ponctuels en flexion
    charges: list[ChargePlaque] = field(default_factory=list)
    maille: float = 0.0  # 0 : automatique


@dataclass
class ResultatPlaque:
    x: np.ndarray  # lignes de la grille
    y: np.ndarray
    plein: np.ndarray  # (ny, nx) éléments présents
    w: np.ndarray  # (ny+1, nx+1) mm, nan hors matière
    u: np.ndarray  # (ny+1, nx+1, 2) mm
    m: np.ndarray  # (ny, nx, 3) mx, my, mxy, N.mm/mm, au centre des éléments
    n: np.ndarray  # (ny, nx, 3) nx, ny, nxy, N/mm
    vm: np.ndarray  # (ny, nx) von Mises, plus grande des deux faces, MPa
    reaction: float  # somme des réactions verticales, N
    charge: float
    equilibre: float
    voilement: list[float] = field(default_factory=list)  # multiplicateurs critiques des efforts dans le plan
    formes: list[np.ndarray] = field(default_factory=list)
    avertissements: list[str] = field(default_factory=list)


def _formes(xi, eta):
    n = np.array([(1 - xi) * (1 - eta), (1 + xi) * (1 - eta), (1 + xi) * (1 + eta), (1 - xi) * (1 + eta)]) / 4
    dx = np.array([-(1 - eta), (1 - eta), (1 + eta), -(1 + eta)]) / 4
    dy = np.array([-(1 - xi), -(1 + xi), (1 + xi), (1 - xi)]) / 4
    return n, dx, dy


def _b_flexion(xi, eta, a, b):
    """Courbures (3 × 12) et distorsions MITC4 (2 × 12). Degrés par nœud : w, βx, βy, avec u = z βx."""
    _, dx, dy = _formes(xi, eta)
    dx, dy = dx / a, dy / b
    B = np.zeros((3, 12))
    B[0, 1::3], B[1, 2::3], B[2, 1::3], B[2, 2::3] = dx, dy, dy, dx
    S = np.zeros((2, 12))
    for e, k in ((-1, (1 - eta) / 2), (1, (1 + eta) / 2)):
        n, d, _ = _formes(0, e)
        S[0, 0::3] += k * d / a
        S[0, 1::3] += k * n
    for x, k in ((-1, (1 - xi) / 2), (1, (1 + xi) / 2)):
        n, _, d = _formes(x, 0)
        S[1, 0::3] += k * d / b
        S[1, 2::3] += k * n
    return B, S


def _matrices(a, b, t, E, nu):
    """Rigidités d'un élément de demi-côtés a, b : flexion (12), membrane condensée (8), et de quoi retrouver les efforts."""
    C = E / (1 - nu**2) * np.array([[1, nu, 0], [nu, 1, 0], [0, 0, (1 - nu) / 2]])
    D, Cs = C * t**3 / 12, np.eye(2) * E / (2 * (1 + nu)) * t * 5 / 6
    kf, kuu, kua, kaa = np.zeros((12, 12)), np.zeros((8, 8)), np.zeros((8, 4)), np.zeros((4, 4))
    for xi in (-G, G):
        for eta in (-G, G):
            B, S = _b_flexion(xi, eta, a, b)
            kf += (B.T @ D @ B + S.T @ Cs @ S) * a * b
            _, dx, dy = _formes(xi, eta)
            Bm = np.zeros((3, 8))
            Bm[0, 0::2], Bm[1, 1::2], Bm[2, 0::2], Bm[2, 1::2] = dx / a, dy / b, dy / b, dx / a
            Bi = np.array([[-2 * xi / a, 0, 0, 0], [0, 0, 0, -2 * eta / b], [0, -2 * eta / b, -2 * xi / a, 0]])
            kuu += Bm.T @ C @ Bm * t * a * b
            kua += Bm.T @ C @ Bi * t * a * b
            kaa += Bi.T @ C @ Bi * t * a * b
    km = kuu - kua @ np.linalg.solve(kaa, kua.T)
    _, dx, dy = _formes(0, 0)
    Bm = np.zeros((3, 8))
    Bm[0, 0::2], Bm[1, 1::2], Bm[2, 0::2], Bm[2, 1::2] = dx / a, dy / b, dy / b, dx / a
    return kf, km, D @ _b_flexion(0, 0, a, b)[0], C @ Bm * t  # au centre, les modes incompatibles n'apportent rien


def _lignes(L, points, pas):
    """Grille passant par tous les points imposés, régulière entre eux."""
    p = sorted({0.0, float(L), *(float(x) for x in points if 0 < x < L)})
    p = [x for i, x in enumerate(p) if i == 0 or x - p[i - 1] > 1e-6 * L]
    r = [0.0]
    for a, b in zip(p, p[1:], strict=False):
        n = max(1, math.ceil((b - a) / pas - 1e-9))
        r += [a + (b - a) * k / n for k in range(1, n + 1)]
    return np.array(r)


def controler(p: Plaque) -> None:
    pb = []
    if min(p.L, p.H, p.t, p.E) <= 0 or not 0 <= p.nu < 0.5:
        pb.append("Dimensions, épaisseur et module doivent être positifs, et le coefficient de Poisson compris entre 0 et 0,5.")
    elif p.t > min(p.L, p.H) / 4:
        pb.append("Épaisseur trop grande pour un calcul de plaque.")
    for o in p.ouvertures:
        if not (0 <= o.x0 < o.x1 <= p.L and 0 <= o.y0 < o.y1 <= p.H):
            pb.append("Une ouverture sort de la plaque ou n'a pas de surface.")
    for c in p.charges:
        if c.genre == "point" and not (c.x0 is not None and c.y0 is not None and 0 <= c.x0 <= p.L and 0 <= c.y0 <= p.H):
            pb.append("Une charge ponctuelle est hors de la plaque.")
        if c.genre == "bord" and c.bord not in BORDS:
            pb.append("Bord inconnu.")
        if c.genre == "surface" and c.x0 is not None and not (0 <= c.x0 < c.x1 <= p.L and 0 <= c.y0 < c.y1 <= p.H):
            pb.append("Une zone chargée sort de la plaque ou n'a pas de surface.")
    if not p.charges:
        pb.append("Aucune charge.")
    if pb:
        raise DonneesInvalides(pb)


def calculer(p: Plaque, modes: int = 0) -> ResultatPlaque:
    controler(p)
    pas = p.maille or min(p.L, p.H) / 24
    if (p.L / pas) * (p.H / pas) > 60000:
        raise DonneesInvalides("Maillage trop fin : 60 000 éléments au plus. Augmentez la taille de maille.")
    px = [v for o in p.ouvertures for v in (o.x0, o.x1)] + [a[0] for a in p.appuis] + [v for c in p.charges for v in (c.x0, c.x1) if v is not None]
    py = [v for o in p.ouvertures for v in (o.y0, o.y1)] + [a[1] for a in p.appuis] + [v for c in p.charges for v in (c.y0, c.y1) if v is not None]
    x, y = _lignes(p.L, px, pas), _lignes(p.H, py, pas)
    nx, ny = len(x) - 1, len(y) - 1
    cx, cy = np.meshgrid((x[1:] + x[:-1]) / 2, (y[1:] + y[:-1]) / 2)
    plein = np.ones((ny, nx), bool)
    for o in p.ouvertures:
        plein &= ~((cx > o.x0) & (cx < o.x1) & (cy > o.y0) & (cy < o.y1))
    if not plein.any():
        raise DonneesInvalides("Les ouvertures ne laissent plus de matière.")
    N = lambda i, j: j * (nx + 1) + i  # noqa: E731
    jj, ii = np.nonzero(plein)
    noeuds = np.stack([N(ii, jj), N(ii + 1, jj), N(ii + 1, jj + 1), N(ii, jj + 1)], 1)
    nn = (nx + 1) * (ny + 1)
    actif = np.zeros(nn, bool)
    actif[noeuds.ravel()] = True
    X, Y = np.meshgrid(x, y)
    X, Y = X.ravel(), Y.ravel()
    a, b = np.diff(x)[ii] / 2, np.diff(y)[jj] / 2
    genres, cache = {}, []
    quel = np.zeros(len(ii), int)
    for k, c in enumerate(zip(np.round(a, 9), np.round(b, 9), strict=True)):
        if c not in genres:
            genres[c] = len(cache)
            cache.append(_matrices(a[k], b[k], p.t, p.E, p.nu))
        quel[k] = genres[c]
    kf, km, mf, mm = (np.array([z[i] for z in cache]) for i in range(4))
    ddf = (3 * noeuds[:, :, None] + np.arange(3)).reshape(-1, 12)
    ddm = (2 * noeuds[:, :, None] + np.arange(2)).reshape(-1, 8)
    assembler = lambda k, d, n: sp.csc_matrix((k.ravel(), (np.repeat(d, d.shape[1], 1).ravel(), np.tile(d, (1, d.shape[1])).ravel())), shape=(n, n))  # noqa: E731
    Kf, Km = assembler(kf[quel], ddf, 3 * nn), assembler(km[quel], ddm, 2 * nn)
    # -- charges
    F, Fm = np.zeros(3 * nn), np.zeros(2 * nn)
    sur = {"gauche": X == 0, "droite": X == x[-1], "bas": Y == 0, "haut": Y == y[-1]}
    for c in p.charges:
        if c.genre == "surface":
            dans = np.ones(len(ii), bool) if c.x0 is None else (cx[jj, ii] > c.x0) & (cx[jj, ii] < c.x1) & (cy[jj, ii] > c.y0) & (cy[jj, ii] < c.y1)
            np.add.at(F, 3 * noeuds[dans], (c.q * a * b)[dans, None])
        elif c.genre == "point":
            k = int(np.argmin(np.where(actif, np.hypot(X - c.x0, Y - c.y0), np.inf)))
            if math.hypot(X[k] - c.x0, Y[k] - c.y0) > 1e-6 * (p.L + p.H):
                raise DonneesInvalides("Une charge ponctuelle tombe dans une ouverture.")
            F[3 * k] += c.q
        else:
            i = np.nonzero(sur[c.bord] & actif)[0]
            s = (Y if c.bord in ("gauche", "droite") else X)[i]
            normal, sens = (0, -1 if c.bord == "gauche" else 1) if c.bord in ("gauche", "droite") else (1, -1 if c.bord == "bas" else 1)
            for k in range(len(i) - 1):
                l = (s[k + 1] - s[k]) / 2
                for q in (i[k], i[k + 1]):
                    Fm[2 * q + normal] += sens * c.n * l
                    Fm[2 * q + 1 - normal] += sens * c.t * l
    # -- flexion
    fixe = np.repeat(~actif, 3)
    for bo, g in p.bords.items():
        i = np.nonzero(sur[bo] & actif)[0]
        if g in ("appuye", "encastre"):
            fixe[3 * i] = True  # appui « doux » : la rotation le long du bord reste libre
        if g == "encastre":
            fixe[3 * i + 1] = fixe[3 * i + 2] = True
    for ax, ay in p.appuis:
        k = int(np.argmin(np.where(actif, np.hypot(X - ax, Y - ay), np.inf)))
        fixe[3 * k] = True
    libre = ~fixe
    W = np.zeros(3 * nn)
    if F.any() or modes:
        W[libre] = _resoudre(Kf, F, libre, "La plaque n'est pas assez tenue en flexion : ajoutez des appuis.")
    R = Kf @ W - F
    # -- dans le plan
    U = np.zeros(2 * nn)
    avert = []
    if Fm.any():
        fixm = np.repeat(~actif, 2)
        for bo, g in p.tenus.items():
            i = np.nonzero(sur[bo] & actif)[0]
            for k, d in enumerate("xy"):
                if d in g:
                    fixm[2 * i + k] = True
        if not any(p.tenus.values()):  # trois blocages isostatiques : sans effet si les efforts de bord s'équilibrent
            s = Fm.reshape(-1, 2).sum(0)
            mz = float((X * Fm[1::2] - Y * Fm[0::2]).sum())
            ref = np.abs(Fm).sum()
            if np.abs(s).max() > 1e-6 * ref or abs(mz) > 1e-6 * ref * (p.L + p.H):
                raise DonneesInvalides("Les efforts de bord ne s'équilibrent pas : chargez aussi le bord opposé, ou tenez un bord dans le plan.")
            ia = np.nonzero(actif)[0]
            k0 = ia[np.argmin(X[ia] + Y[ia])]
            k1 = ia[np.argmax(X[ia] - Y[ia])]
            fixm[2 * k0] = fixm[2 * k0 + 1] = fixm[2 * k1 + 1] = True
        lm = ~fixm
        U[lm] = _resoudre(Km, Fm, lm, "La plaque n'est pas assez tenue dans son plan.")
    M = np.einsum("tij,tj->ti", mf[quel], W[ddf])
    Ne = np.einsum("tij,tj->ti", mm[quel], U[ddm])
    grille = lambda v: _placer(v, plein, jj, ii)  # noqa: E731
    vm = np.zeros(len(ii))
    for s in (-1, 1):
        sg = Ne / p.t + s * 6 * M / p.t**2
        vm = np.maximum(vm, np.sqrt(sg[:, 0] ** 2 - sg[:, 0] * sg[:, 1] + sg[:, 1] ** 2 + 3 * sg[:, 2] ** 2))
    charge = float(F[0::3].sum())
    reac = float(R[0::3][fixe[0::3] & actif].sum())
    ref = np.abs(F[0::3]).sum()
    eq = abs(charge + reac) / ref if ref else 0.0
    if eq > 1e-6 or not np.isfinite(W).all():
        raise DonneesInvalides("L'équilibre n'est pas vérifié : aucun résultat n'est rendu.")
    nan = lambda v: np.where(actif, v, np.nan).reshape(ny + 1, nx + 1)  # noqa: E731
    r = ResultatPlaque(x, y, plein, nan(W[0::3]), np.stack([nan(U[0::2]), nan(U[1::2])], -1), grille(M), grille(Ne), grille(vm), reac, charge, eq, avertissements=avert)
    f = float(np.nanmax(np.abs(r.w)))
    if f > p.t / 2:
        avert.append(f"Flèche de {f:.1f} mm, supérieure à la demi-épaisseur : l'effet de membrane, négligé, n'est plus petit. La flèche réelle est plus faible, les contraintes se répartissent autrement.".replace(".", ",", 1))
    if len(ii) < 64:
        avert.append("Maillage grossier : réduisez la maille et comparez.")
    if modes and Fm.any():
        r.voilement, r.formes = _voilement(p, Kf, Ne, noeuds, a, b, ddf, libre, nn, modes, nan)
        if r.voilement and r.voilement[0] <= 1:
            avert.insert(0, "La plaque voile avant d'atteindre ces efforts (multiplicateur critique inférieur à 1).")
    return r


def _placer(v, plein, jj, ii):
    r = np.full((*plein.shape, *v.shape[1:]), np.nan)
    r[jj, ii] = v
    return r


def _resoudre(K, F, libre, message):
    k = K[libre][:, libre].tocsc()
    d = 1 / np.sqrt(np.maximum(k.diagonal(), 1e-300))
    S = (sp.diags(d) @ k @ sp.diags(d)).tocsc()
    try:
        lu = spl.splu(S, permc_spec="MMD_AT_PLUS_A", diag_pivot_thresh=0.0, options={"SymmetricMode": True})
    except RuntimeError:
        raise DonneesInvalides(message) from None
    piv = np.abs(lu.U.diagonal())
    if piv.min() < 1e-13 * piv.max():
        raise DonneesInvalides(message)
    x = lu.solve(d * F[libre])
    x += lu.solve(d * F[libre] - S @ x)
    return d * x


def _voilement(p, Kf, Ne, noeuds, a, b, ddf, libre, nn, modes, nan):
    """Plus petits multiplicateurs positifs des efforts dans le plan."""
    mini = (Ne[:, 0] + Ne[:, 1]) / 2 - np.hypot((Ne[:, 0] - Ne[:, 1]) / 2, Ne[:, 2])
    if mini.min() > -1e-9 * np.abs(Ne).max():
        return [], []  # aucune compression, dans aucune direction : pas de voilement possible
    kg = np.zeros((len(a), 4, 4))
    for xi in (-G, G):
        for eta in (-G, G):
            _, dx, dy = _formes(xi, eta)
            gx, gy = dx[None] / a[:, None], dy[None] / b[:, None]
            kg += (a * b)[:, None, None] * (Ne[:, 0, None, None] * gx[:, :, None] * gx[:, None] + Ne[:, 1, None, None] * gy[:, :, None] * gy[:, None]
                                            + Ne[:, 2, None, None] * (gx[:, :, None] * gy[:, None] + gy[:, :, None] * gx[:, None]))
    d = 3 * noeuds
    Kg = sp.csc_matrix((kg.ravel(), (np.repeat(d, 4, 1).ravel(), np.tile(d, (1, 4)).ravel())), shape=(3 * nn, 3 * nn))
    K, Q = Kf[libre][:, libre].tocsc(), -Kg[libre][:, libre].tocsc()
    # Q x = μ K x, μ = 1/λ : les plus grandes valeurs positives de μ
    try:
        lu = spl.splu(K, permc_spec="MMD_AT_PLUS_A", diag_pivot_thresh=0.0, options={"SymmetricMode": True})
        mu, v = spl.eigsh(Q, k=min(modes, K.shape[0] - 2), M=K, Minv=spl.LinearOperator(K.shape, lu.solve, dtype=float), which="LA", v0=np.random.default_rng(0).standard_normal(K.shape[0]), tol=1e-8, maxiter=3000)
    except (RuntimeError, spl.ArpackError):
        raise DonneesInvalides("Le calcul de voilement n'a pas convergé.") from None
    r, formes = [], []
    for i in np.argsort(-mu):
        if mu[i] > 1e-12:
            u = np.zeros(3 * nn)
            u[libre] = v[:, i]
            w = u[0::3]
            r.append(float(1 / mu[i]))
            formes.append(nan(w / np.abs(w).max()))
    return r, formes
