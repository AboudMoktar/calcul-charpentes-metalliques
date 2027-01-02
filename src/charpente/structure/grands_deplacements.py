"""Grands déplacements et câbles : équilibre écrit sur la structure déformée, combinaison par combinaison.

Poutre : élément corotationnel à deux nœuds. Un repère suit la corde de chaque tronçon ; dans ce repère les déformations restent petites et le matériau élastique.
L'effort normal comprend l'allongement dû à la courbure (déformation moyenne d'une poutre peu arquée). Références : Crisfield, « A consistent co-rotational formulation
for non-linear, three-dimensional beam elements », 1990 ; Battini et Pacoste, « Co-rotational beam elements with warping effects in instability problems », 2002.
Câble : segments droits articulés, sans flexion ni compression, longueur à vide connue. Le poids est posé aux nœuds des segments.

Le chargement est appliqué par pas. Chaque pas est accepté si l'équilibre est atteint, si la rigidité tangente est définie positive (équilibre stable) et si le mouvement
est celui que laissent attendre les rigidités avant et après le pas : un saut vers un équilibre lointain, après un claquage, est ainsi refusé. Sinon le pas est réduit, puis le calcul s'arrête en donnant la part de charge supportée : aucun résultat n'est rendu.
La rigidité tangente est obtenue par différences finies des efforts. Elle ne sert qu'à avancer : le résultat ne dépend que de l'équilibre, contrôlé à chaque pas.

Un about articulé, semi-rigide ou glissant a ses propres mouvements, liés à ceux du nœud par des ressorts ; un bras rigide tourne avec son nœud.
Seuils d'instabilité : à chaque pas, μ est la plus petite part de rigidité que les efforts laissent à la structure, K·φ = μ·Km·φ, où Km est la rigidité de la même position sans ses efforts. μ vaut 1 sans charge et
s'annule à la charge critique : 1 - P/Pcr pour une barre comprimée, 1 - (M/Mcr)² pour un déversement. Le prolongement de μ jusqu'à zéro donne le seuil, le pas est resserré à son approche, et un seuil dépassé est
dit même si un équilibre stable existe encore après lui : une structure imparfaite passe d'une forme à l'autre sans que rien ne s'annule.

Les charges gardent leur direction. Non traité : plasticité, gauchissement, charges suiveuses, vibrations des câbles.

Inconnues : six par nœud (trois translations, une rotation finie), plus celles des abouts articulés ou glissants. Ni septième degré de liberté (gauchissement), ni décalage du centre de cisaillement.
Ce que l'élément voit, essai à l'appui (tests/test_flexion_torsion.py) : torsion uniforme, couplage de la flexion et de la torsion, déversement élastique sans gauchissement.
Ce qu'il ne voit pas : le flambement par torsion, ou par flexion et torsion, sous effort normal. L'effort normal n'y réduit pas la raideur de torsion (terme N·i0² de Wagner).
Un moment concentré garde son axe dans l'espace : il n'est pas conservatif, et la stabilité n'est alors jugée que sur la partie symétrique de la rigidité.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import scipy.sparse as sp
import scipy.sparse.linalg as spl

from ..domaine.erreurs import DonneesInvalides
from . import nonlineaire as nl
from . import solveur as sv
from .analytique import Analytique

DIVISIONS = 16  # tronçons par barre : l'erreur baisse comme son carré, 1,5 % sur les déplacements d'une ossature à αcr = 1,9, 0,3 % à 2,7
PRECISION, PLANCHER = 1e-9, 1e-7  # résidu d'équilibre visé, rapporté aux charges ; toléré quand l'arrondi empêche de descendre plus bas
PAS, PAS_MIN = 0.5, 1 / 512
ITERATIONS = 40
DETENDU = 1e-7  # part de rigidité axiale gardée par une barre ou un câble détendu
RIGIDE, RIGIDE_AXE = 1e5, 1e3  # liaisons non relâchées d'un about, en multiple des rigidités de la barre en rotation et en traction
SAUT = 1.25  # mouvement d'un pas, rapporté à la moyenne des deux que prévoient les rigidités tangentes avant et après lui. Sur un chemin suivi d'assez près, il en vaut 0,7 à 1,15 ; au-delà, le pas est coupé
SUIVIS, SUIVIS_MAX = 3, 24  # modes suivis au moins, et davantage tant que tous sont sous AFFAIBLIE : deux parties sans lien ont chacune le leur, et l'une ne doit pas cacher le seuil de l'autre
AFFAIBLIE = 0.35  # part de rigidité restante sous laquelle le prolongement jusqu'à zéro annonce un seuil ; au-dessus, la structure s'assouplit sans seuil distinct
PAS_SEUIL = 1 / 64  # plus petit pas à l'approche d'un seuil : sa place est donnée à 2 % de la charge près
APPOINT = 1e-9  # appoint de rigidité des mouvements sans raideur, dans la seule matrice tangente


class ChargeLimite(sv.Instabilite):
    """La structure ne supporte pas toute la charge. part : fraction atteinte en équilibre stable."""

    def __init__(self, texte: str, noeuds: list[int] | None = None, nature: sv.Diagnostic = sv.Diagnostic.INSTABLE, part: float = 0.0):
        super().__init__(texte, noeuds, nature)
        self.part = part


# -- rotations finies


def _tilde(v: np.ndarray) -> np.ndarray:
    x, y, z = np.moveaxis(v, -1, 0)
    o = np.zeros_like(x)
    return np.stack([np.stack([o, -z, y], -1), np.stack([z, o, -x], -1), np.stack([-y, x, o], -1)], -2)


def exp(v: np.ndarray) -> np.ndarray:
    """Matrice de la rotation d'axe v et d'angle |v|."""
    t2 = (v * v).sum(-1)[..., None, None]
    t = np.sqrt(t2)
    petit = t < 1e-4
    s = np.where(petit, 1 - t2 / 6 + t2**2 / 120, np.sin(t) / np.where(petit, 1, t))
    c = np.where(petit, 0.5 - t2 / 24 + t2**2 / 720, (1 - np.cos(t)) / np.where(petit, 1, t2))
    V = _tilde(v)
    return np.eye(3) + s * V + c * (V @ V)


def log(R: np.ndarray) -> np.ndarray:
    """Vecteur de la rotation R, d'angle inférieur à π."""
    v = np.stack([R[..., 2, 1] - R[..., 1, 2], R[..., 0, 2] - R[..., 2, 0], R[..., 1, 0] - R[..., 0, 1]], -1) / 2
    s = np.linalg.norm(v, axis=-1)
    c = (np.trace(R, axis1=-2, axis2=-1) - 1) / 2
    t = np.arctan2(s, c)
    return v * np.where(s < 1e-5, 1 + s**2 / 6, t / np.where(s < 1e-5, 1, s))[..., None]


def _inverse_tangente(v: np.ndarray) -> np.ndarray:
    """T⁻¹ : variation du vecteur de rotation = T⁻¹(v) · variation de rotation dans l'espace."""
    t2 = (v * v).sum(-1)[..., None, None]
    t = np.sqrt(t2)
    petit = t < 1e-3
    d = np.where(petit, 1.0, t)
    c = np.where(petit, 1 / 12 + t2 / 720, (1 - d / 2 / np.tan(d / 2)) / d**2)
    V = _tilde(v)
    return np.eye(3) - V / 2 + c * (V @ V)


def _t(M: np.ndarray) -> np.ndarray:
    return np.swapaxes(M, -1, -2)


def _fois(M: np.ndarray, v: np.ndarray) -> np.ndarray:
    return (M @ v[..., None])[..., 0]


# -- éléments


@dataclass
class _Poutres:
    t: np.ndarray  # rangs dans le modèle analytique
    X: np.ndarray  # corde d'origine, (t, 3)
    L: np.ndarray
    R0: np.ndarray  # colonnes : axes locaux d'origine
    EA: np.ndarray
    GI: np.ndarray
    k: dict  # rigidité de flexion des deux bouts, selon l'axe de rotation 1 (y) ou 2 (z) : (raideur directe, croisée)
    phi: np.ndarray
    q: np.ndarray  # charge répartie, repère global (t, 3, 2)
    chaud: np.ndarray
    tendue: np.ndarray  # en traction seule

    def _forme(self, u1, u2, R1, R2):
        """Repère de la corde, sa longueur, axes y des bouts et leur moyenne, rotations des bouts dans ce repère, déformation axiale moyenne (courbure comprise)."""
        L = self.L
        du = u2 - u1
        c = self.X + du
        lc = np.linalg.norm(c, axis=-1)
        e1 = c / lc[..., None]
        allonge = ((2 * self.X + du) * du).sum(-1) / (lc + L)
        T1, T2 = R1 @ self.R0, R2 @ self.R0
        a1, a2 = T1[..., 1], T2[..., 1]
        m = (a1 + a2) / 2
        e3 = np.cross(e1, m)
        e3 = e3 / np.linalg.norm(e3, axis=-1)[..., None]
        E = np.stack([e1, np.cross(e3, e1), e3], -1)
        t1, t2 = log(_t(E) @ T1), log(_t(E) @ T2)
        arc = sum(2 * t1[..., i] ** 2 - t1[..., i] * t2[..., i] + 2 * t2[..., i] ** 2 for i in (1, 2)) / 30
        return E, lc, (a1, a2, m), t1, t2, allonge / L + arc

    def deformations(self, u1, u2, R1, R2):
        """Ce qui déforme le tronçon : allongement moyen, torsion, rotations de flexion des deux bouts, (…, t, 6)."""
        _, _, _, t1, t2, eps = self._forme(u1, u2, R1, R2)
        return np.stack([eps, t2[..., 0] - t1[..., 0], t1[..., 1], t2[..., 1], t1[..., 2], t2[..., 2]], -1)

    def raideurs(self, detendues: np.ndarray) -> np.ndarray:
        """Efforts conjugués de ces déformations, par unité de chacune : (t, 6, 6)."""
        D = np.zeros((len(self.L), 6, 6))
        D[:, 0, 0], D[:, 1, 1] = self.EA * self.L * np.where(detendues, DETENDU, 1.0), self.GI / self.L
        for i in (1, 2):
            d, x = self.k[i]
            D[:, 2 * i, 2 * i] = D[:, 2 * i + 1, 2 * i + 1] = d
            D[:, 2 * i, 2 * i + 1] = D[:, 2 * i + 1, 2 * i] = x
        return D

    def __call__(self, u1, u2, R1, R2, charge: float, detail: bool = False, detendues: np.ndarray | None = None):
        """Efforts internes moins charges des tronçons aux deux bouts, repère global (…, t, 12). detendues : barres à tenir pour détendues, au lieu d'en juger ici."""
        L = self.L
        E, lc, (a1, a2, m), t1, t2, eps = self._forme(u1, u2, R1, R2)
        # efforts conjugués des déformations
        N = self.EA * eps - charge * self.chaud
        N = np.where(self.tendue & (N < 0) if detendues is None else detendues, DETENDU * N, N)
        m1, m2 = np.zeros_like(t1), np.zeros_like(t2)
        m2[..., 0] = self.GI / L * (t2[..., 0] - t1[..., 0])
        m1[..., 0] = -m2[..., 0]
        for i in (1, 2):
            d, x = self.k[i]
            g = N * L / 30
            m1[..., i] = d * t1[..., i] + x * t2[..., i] + g * (4 * t1[..., i] - t2[..., i])
            m2[..., i] = x * t1[..., i] + d * t2[..., i] + g * (4 * t2[..., i] - t1[..., i])
        m1, m2 = _fois(_t(_inverse_tangente(t1)), m1), _fois(_t(_inverse_tangente(t2)), m2)
        # équilibre du tronçon : les moments des bouts donnent les efforts tranchants par la rotation du repère de la corde
        p, p1, p2 = _fois(_t(E), m), _fois(_t(E), a1), _fois(_t(E), a2)
        s = m1 + m2
        h = p[..., 0] / p[..., 1]
        f = np.zeros((*lc.shape, 12))
        f[..., 0], f[..., 6] = -N, N
        f[..., 2] = -(h * s[..., 0] + s[..., 1]) / lc
        f[..., 1] = s[..., 2] / lc
        f[..., 7], f[..., 8] = -f[..., 1], -f[..., 2]
        for k, mk, pk in ((3, m1, p1), (9, m2, p2)):
            f[..., k:k + 3] = mk
            f[..., k] -= pk[..., 1] / p[..., 1] / 2 * s[..., 0]
            f[..., k + 1] += pk[..., 0] / p[..., 1] / 2 * s[..., 0]
        q = charge * np.einsum("...ji,...je->...ie", E, self.q)
        f = f + _encastrement(q, L, self.phi)
        F = np.concatenate([_fois(E, f[..., i:i + 3]) for i in (0, 3, 6, 9)], -1)
        return (F, f, q, N) if detail else F


def _encastrement(q: np.ndarray, L: np.ndarray, phi: np.ndarray) -> np.ndarray:
    """Réactions d'encastrement d'une charge répartie linéaire (…, t, 3, 2), comme au premier ordre."""
    f = np.zeros((*q.shape[:-2], 12))
    a, b = q[..., 0], q[..., 1]
    f[..., 0], f[..., 6] = -L * (2 * a[..., 0] + b[..., 0]) / 6, -L * (a[..., 0] + 2 * b[..., 0]) / 6
    for d, r, s in ((1, 5, 1.0), (2, 4, -1.0)):
        x, y = a[..., d], b[..., d]
        dm = (y - x) * L**2 / 120 * phi[:, d - 1] / (1 + phi[:, d - 1])
        f[..., d], f[..., d + 6] = -L * (7 * x + 3 * y) / 20 - 2 * dm / L, -L * (3 * x + 7 * y) / 20 + 2 * dm / L
        f[..., r], f[..., r + 6] = -s * L**2 * (3 * x + 2 * y) / 60 - s * dm, s * L**2 * (2 * x + 3 * y) / 60 - s * dm
    return f


@dataclass
class _Cables:
    t: np.ndarray
    X: np.ndarray
    L: np.ndarray
    vide: np.ndarray  # allongement de pose, (L - L0) / L0 : positif si le câble est posé tendu, négatif s'il a du mou
    EA: np.ndarray
    f: np.ndarray  # charge de chaque bout, (t, 2, 3), repère global
    chaud: np.ndarray

    def __call__(self, u1, u2, charge: float, pose: float):
        """Effort dans chaque segment, sa direction et sa longueur."""
        du = u2 - u1
        c = self.X + du
        lc = np.linalg.norm(c, axis=1)
        L0 = self.L / (1 + pose * self.vide)
        N = self.EA * (((2 * self.X + du) * du).sum(1) / (lc + self.L) + self.L - L0) / L0 - charge * self.chaud
        return np.where(N < 0, DETENDU * N, N), c / lc[:, None], lc, L0


class Systeme:
    """Une combinaison : inconnues, efforts et rigidité tangente."""

    def __init__(self, a: Analytique, traction: set[str], cables: dict[str, float]):
        lache, S = sv.liaisons(a)
        self.a, n = a, len(a.noeuds)
        self.n = n
        cable = np.array([b in cables for b in a.barre_du_troncon], bool)
        X = a.noeuds[a.connexion[:, 1]] - a.noeuds[a.connexion[:, 0]]
        R0, p, L = _t(a.rotation), a.proprietes, a.longueur
        qg = np.einsum("tij,tje->tie", R0, a.q[0])
        t = np.nonzero(~cable)[0]
        phi = np.stack([sv._phi(a, 1), sv._phi(a, 2)], 1)
        raide = lambda ei, f: ((4 + f) * ei / L / (1 + f), (2 - f) * ei / L / (1 + f))  # noqa: E731
        k = {1: raide(p[:, 1], phi[:, 1]), 2: raide(p[:, 2], phi[:, 0])}
        self.poutres = _Poutres(t, X[t], L[t], R0[t], p[t, 0], p[t, 3], {i: (d[t], x[t]) for i, (d, x) in k.items()}, phi[t], qg[t], a.thermique[0, t],
                                np.array([a.barre_du_troncon[i] in traction for i in t], bool))
        c = np.nonzero(cable)[0]
        bouts = np.stack([(2 * qg[c, :, 0] + qg[c, :, 1]) / 6, (qg[c, :, 0] + 2 * qg[c, :, 1]) / 6], 1) * L[c, None, None]
        self.cables = _Cables(c, X[c], L[c], np.array([cables[a.barre_du_troncon[i]] for i in c], float), p[c, 0], bouts, a.thermique[0, c])
        # abouts : un bout articulé ou semi-rigide a sa propre rotation, un bout qui glisse a aussi ses propres translations
        self.noeud = a.connexion[t]
        self.triade, self.point = self.noeud.copy(), self.noeud.copy()
        self.bras = np.repeat((a.excentre if a.excentre is not None else np.zeros((len(L), 3)))[t][:, None], 2, 1).copy()
        noeud, glisse, axes, bras, tourne, coule = [], [], [], [], [], []
        ng = 0
        for m, i in enumerate(t):
            for e in (0, 1):
                l3, r3 = lache[i, 6 * e:6 * e + 3], lache[i, 6 * e + 3:6 * e + 6]
                if l3.any() or r3.any():
                    self.triade[m, e] = n + len(noeud)
                    noeud.append(a.connexion[i, e])
                    axes.append(R0[i])
                    bras.append(self.bras[m, e].copy())
                    tourne.append(np.where(r3, S[i, 6 * e + 3:6 * e + 6], RIGIDE * p[i, 1:4].max() / L[i]))
                    coule.append(np.where(l3, 0.0, RIGIDE_AXE * p[i, 0] / L[i]) if l3.any() else np.zeros(3))
                    glisse.append(n + ng if l3.any() else -1)
                    if l3.any():
                        self.point[m, e], self.bras[m, e] = n + ng, 0.0
                        ng += 1
        nh = len(noeud)
        self.hn, self.hg = np.array(noeud, int), np.array(glisse, int)
        self.hR, self.hb = np.array(axes).reshape(nh, 3, 3), np.array(bras).reshape(nh, 3)
        self.hk, self.ht = np.array(tourne).reshape(nh, 3), np.array(coule).reshape(nh, 3)
        # inconnues : six par nœud, puis trois rotations par about, puis trois translations par about glissant
        self.nt, self.nd = n + ng, 6 * n + 3 * nh + 3 * ng
        rot = lambda m: np.where(m[..., None] < n, 6 * m[..., None] + 3, 6 * n + 3 * (m[..., None] - n)) + np.arange(3)  # noqa: E731
        tra = lambda m: np.where(m[..., None] < n, 6 * m[..., None], 6 * n + 3 * nh + 3 * (m[..., None] - n)) + np.arange(3)  # noqa: E731
        self.ddl = np.concatenate([x for e in (0, 1) for x in (tra(self.point[:, e]), rot(self.triade[:, e]), rot(self.noeud[:, e]))], 1)
        self.ddl_c = np.concatenate([tra(a.connexion[c, 0]), tra(a.connexion[c, 1])], 1)
        self.ddl_h = np.concatenate([tra(self.hn), rot(self.hn), tra(np.where(self.hg < 0, self.hn, self.hg)), rot(n + np.arange(nh))], 1)
        bloque = np.concatenate([a.bloque.ravel(), np.zeros(3 * nh + 3 * ng, bool)])
        if a.bloque[:, [1, 3, 5]].all():  # structure plane : les abouts ne bougent que dans le plan
            bloque[6 * n:] = np.concatenate([np.tile([True, False, True], nh), np.tile([False, True, False], ng)])
        self.libre = ~bloque
        reste = np.zeros(3 * nh + 3 * ng)
        self.ressorts = np.concatenate([a.ressorts.ravel() if a.ressorts is not None else np.zeros(6 * n), reste])
        self.f = np.concatenate([a.f_noeuds[0].ravel(), reste])
        self.impose = a.imposes[0] if a.imposes is not None and a.imposes.any() else None
        # appoint : une rotation que rien ne retient, un nœud de câble détendu
        ref = np.zeros(self.nd)
        np.maximum.at(ref, self.ddl[:, [3, 4, 5, 12, 13, 14]].ravel(), np.repeat(p[t, 1:4].max(axis=1) / L[t], 6))
        np.maximum.at(ref, self.ddl_h[:, 3:6].ravel(), np.repeat(self.hk.max(axis=1, initial=0.0) / RIGIDE, 3))
        np.maximum.at(ref, self.ddl_c.ravel(), np.repeat(p[c, 0] / L[c], 6))
        tenus = np.union1d(self.triade.ravel(), self.hn)
        ref[: 6 * n].reshape(n, 6)[np.setdiff1d(np.arange(n), tenus), 3:] = 1 / APPOINT  # nœud sans poutre : sa rotation n'a pas de sens
        self.appoint = APPOINT * ref
        groupes = (self.ddl, self.ddl_c, self.ddl_h)
        self._ij = (np.concatenate([np.repeat(d, d.shape[1], 1).ravel() for d in groupes] + [np.arange(self.nd)]),
                    np.concatenate([np.tile(d, (1, d.shape[1])).ravel() for d in groupes] + [np.arange(self.nd)]))
        self.angulaire = np.concatenate([np.tile([False] * 3 + [True] * 3, n), np.ones(3 * nh, bool), np.zeros(3 * ng, bool)])
        self.echelle = np.where(self.angulaire, max(float(np.median(L)), 1e-3), 1.0)

    # -- état : translations (nœuds, puis abouts glissants) et rotations (nœuds, puis abouts)

    def depart(self):
        return np.zeros((self.nt, 3)), np.tile(np.eye(3), (self.n + len(self.hn), 1, 1))

    def avancer(self, etat, d):
        u, R = etat
        noeuds, fin = d[: 6 * self.n].reshape(-1, 6), 6 * self.n + 3 * len(self.hn)
        w = np.concatenate([noeuds[:, 3:], d[6 * self.n:fin].reshape(-1, 3)])
        return u + np.concatenate([noeuds[:, :3], d[fin:].reshape(-1, 3)]), exp(w) @ R

    def imposer(self, etat, charge: float):
        """Pose les déplacements d'appui de ce pas."""
        if self.impose is None:
            return etat
        u, R = etat[0].copy(), etat[1].copy()
        b, n = self.a.bloque, self.n
        u[:n][b[:, :3]] = charge * self.impose[:, :3][b[:, :3]]
        w = np.where(b[:, 3:], charge * self.impose[:, 3:], 0.0)
        qui = np.nonzero(self.impose[:, 3:].any(axis=1))[0]
        R[qui] = exp(w[qui])
        return u, R

    def _bouts(self, etat):
        """Mouvements des deux bouts des tronçons, et bras rigides dans leur position actuelle."""
        u, R = etat
        b = [_fois(R[self.noeud[:, e]], self.bras[:, e]) for e in (0, 1)]
        return [u[self.point[:, e]] + b[e] - self.bras[:, e] for e in (0, 1)] + [R[self.triade[:, e]] for e in (0, 1)], b

    def _jeu(self, u, R, uh, Rh):
        """Mouvements relatifs d'un about et de son nœud, dans les axes de la barre : rotation, translation."""
        A = R @ self.hR
        return np.concatenate([log(_t(A) @ Rh @ self.hR), _fois(_t(A), uh + self.hb - u - _fois(R, self.hb))], -1)

    def _abouts(self, u, R, uh, Rh):
        """Efforts des ressorts d'about sur (translation, rotation) du nœud puis de l'about, repère global."""
        A, B = R @ self.hR, Rh @ self.hR
        psi = log(_t(A) @ B)
        m = _fois(A, _fois(_t(_inverse_tangente(psi)), self.hk * psi))
        b = _fois(R, self.hb)
        d = uh + self.hb - u - b  # de la position que le nœud donne à l'about, à celle qu'il occupe
        f = _fois(A, self.ht * _fois(_t(A), d))
        return np.concatenate([-f, -m - np.cross(b + d, f), f, m], -1)

    def _etat_abouts(self, etat):
        u, R = etat
        uh = u[self.hn] + _fois(R[self.hn], self.hb) - self.hb
        g = self.hg >= 0
        uh[g] = u[self.hg[g]]
        return u[self.hn], R[self.hn], uh, R[self.n:]

    def residu(self, etat, charge: float, pose: float = 1.0) -> np.ndarray:
        """Charges moins efforts internes, tous mouvements compris."""
        u = etat[0]
        r = charge * self.f
        if len(self.poutres.t):
            x, b = self._bouts(etat)
            r = r - np.bincount(self.ddl.ravel(), self._sur_noeuds(self.poutres(*x, charge), b).ravel(), minlength=self.nd)
        if len(self.cables.t):
            c = self.a.connexion[self.cables.t]
            N, e, _, _ = self.cables(u[c[:, 0]], u[c[:, 1]], charge, pose)
            f = np.concatenate([N[:, None] * e + charge * self.cables.f[:, 0], -N[:, None] * e + charge * self.cables.f[:, 1]], 1)
            r = r + np.bincount(self.ddl_c.ravel(), f.ravel(), minlength=self.nd)
        if len(self.hn):
            r = r - np.bincount(self.ddl_h.ravel(), self._abouts(*self._etat_abouts(etat)).ravel(), minlength=self.nd)
        if self.ressorts.any():
            r = r - self.ressorts * self.mouvements(etat)
        return r

    @staticmethod
    def _sur_noeuds(f, b):
        """(t, 18) efforts des bouts reportés : force, moment sur la rotation de l'about, moment du bras sur celle du nœud."""
        return np.concatenate([f[:, 0:6], np.cross(b[0], f[:, 0:3]), f[:, 6:12], np.cross(b[1], f[:, 6:9])], 1)

    def mouvements(self, etat, depuis=None) -> np.ndarray:
        """Déplacements et vecteurs de rotation, dans l'ordre des inconnues. depuis : autre état d'où ils sont comptés ; la rotation d'un état à l'autre reste petite quand la rotation totale passe π."""
        u, w = (etat[0], log(etat[1])) if depuis is None else (etat[0] - depuis[0], log(etat[1] @ _t(depuis[1])))
        n = self.n
        return np.concatenate([np.concatenate([u[:n], w[:n]], 1).ravel(), w[n:].ravel(), u[n:].ravel()])

    def materielle(self, etat, charge: float, pose: float = 1.0) -> sp.csc_matrix:
        """Rigidité de la structure dans sa position actuelle, sans l'effet des efforts : K = K matérielle + K des efforts. Sert à mesurer ce que les efforts ont retiré.

        Km = Bᵀ·D·B, B étant la variation des déformations à la position actuelle. Les câbles gardent l'effet de leur tension, sans lequel ils n'ont aucune raideur en travers."""
        return self.tangente(etat, charge, pose, efforts=False)

    def tangente(self, etat, charge: float, pose: float = 1.0, efforts: bool = True) -> sp.csc_matrix:
        u = etat[0]
        nt = len(self.poutres.t)
        K18 = np.zeros((nt, 18, 18))
        if nt:
            x0, b = self._bouts(etat)
            k, h, L = np.zeros((nt, 12, 12)), 1e-6, self.poutres.L[:, None]
            f, _, _, N = self.poutres(*x0, charge, detail=True)
            detendues = self.poutres.tendue & (N < 0)
            f = self.poutres(*x0, charge, detendues=detendues) if efforts else np.zeros((nt, 12))
            B6 = np.zeros((nt, 6, 12))
            for j in range(3, 12):
                d, x = h * np.eye(3)[j % 3], list(x0)
                if j // 3 == 2:
                    x[1] = x[1] + L * d
                else:
                    x[2 + j // 6] = exp(d) @ x[2 + j // 6]
                if efforts:
                    k[:, :, j] = (self.poutres(*x, charge, detendues=detendues) - f) / (h * L if j // 3 == 2 else h)
                else:
                    B6[:, :, j] = (self.poutres.deformations(*x) - self.poutres.deformations(*x0)) / (h * L if j // 3 == 2 else h)
            if not efforts:
                B6[:, :, :3] = -B6[:, :, 6:9]
                k = _t(B6) @ self.poutres.raideurs(detendues) @ B6
            k[:, :, :3] = -k[:, :, 6:9]  # une translation d'ensemble ne change rien
            B = np.zeros((nt, 12, 18))
            B[:, range(6), range(6)] = B[:, range(6, 12), range(9, 15)] = 1.0
            B[:, 0:3, 6:9], B[:, 6:9, 15:18] = -_tilde(b[0]), -_tilde(b[1])
            K18 = _t(B) @ k @ B
            for e in (0, 1):
                F, i = f[:, 6 * e:6 * e + 3], slice(6 + 9 * e, 9 + 9 * e)
                K18[:, i, i] += b[e][:, :, None] * F[:, None, :] - (b[e] * F).sum(1)[:, None, None] * np.eye(3)
        c = self.a.connexion[self.cables.t]
        kc = np.zeros((len(c), 6, 6))
        if len(c):
            N, e, lc, L0 = self.cables(u[c[:, 0]], u[c[:, 1]], charge, pose)
            ee = e[:, :, None] * e[:, None, :]
            tendu = N > 0
            g = (self.cables.EA * np.where(tendu, 1.0, DETENDU) / L0)[:, None, None] * ee + (np.where(tendu, N, 0.0) / lc)[:, None, None] * (np.eye(3) - ee)
            kc[:, :3, :3] = kc[:, 3:, 3:] = g
            kc[:, :3, 3:] = kc[:, 3:, :3] = -g
        nh = len(self.hn)
        kh = np.zeros((nh, 12, 12))
        if nh:
            y0, h = self._etat_abouts(etat), 1e-6
            jeu = np.zeros((nh, 6, 12))
            for j in range(12):
                d, v = h * np.eye(3)[j % 3], []
                for s in (1, -1):  # différence centrée : ces ressorts sont si raides que l'erreur d'une différence simple compterait
                    y = list(y0)
                    y[j // 3] = exp(s * d) @ y[j // 3] if j // 3 % 2 else y[j // 3] + s * d
                    v.append((self._abouts if efforts else self._jeu)(*y))
                (kh if efforts else jeu)[:, :, j] = (v[0] - v[1]) / (2 * h)
            if not efforts:
                kh = _t(jeu) @ (np.concatenate([self.hk, self.ht], 1)[:, :, None] * jeu)
        K = sp.csc_matrix((np.concatenate([K18.ravel(), kc.ravel(), kh.ravel(), self.ressorts + self.appoint]), self._ij), shape=(self.nd, self.nd))
        K = K[self.libre][:, self.libre]
        return ((K + K.T) / 2).tocsc()


class _Facteur:
    """K + μ·diag K factorisée. stable : la matrice est définie positive. None si elle est singulière."""

    def __init__(self, K: sp.csc_matrix, mu: float = 0.0):
        d = np.abs(K.diagonal())
        self.d = 1 / np.sqrt(np.maximum(d, 1e-14 * max(d.max(initial=1.0), 1e-30)))
        self.S = (sp.diags(self.d) @ K @ sp.diags(self.d) + mu * sp.identity(K.shape[0])).tocsc()
        try:
            self.lu = spl.splu(self.S, permc_spec="MMD_AT_PLUS_A", diag_pivot_thresh=0.0, options={"SymmetricMode": True})
        except RuntimeError:
            self.lu = None
        self.stable = self.lu is not None and bool((self.lu.U.diagonal() > 0).all() and (self.lu.perm_r == self.lu.perm_c).all())

    def __call__(self, r: np.ndarray) -> np.ndarray | None:
        if self.lu is None:
            return None
        b = self.d * r
        x = self.lu.solve(b)
        x += self.lu.solve(b - self.S @ x)
        return self.d * x if np.isfinite(x).all() else None


def _norme(s: Systeme, r: np.ndarray, ref: float) -> float:
    return float(np.abs(r[s.libre] / s.echelle[s.libre]).max(initial=0.0) / ref)


def _equilibrer(s: Systeme, etat, charge: float, pose: float, ref: float):
    """Équilibre sous cette part de charge, à partir d'un état voisin. None s'il n'est pas atteint. Rend (état, rigidité factorisée, itérations).

    Méthode de Newton. Pour des câbles encore mous, une seconde tentative n'accepte que des progrès, avec une raideur d'appoint décroissante."""
    etat = s.imposer(etat, charge)
    r = _newton(s, etat, charge, pose, ref)
    return r if r is not None or not len(s.cables.t) else _prudent(s, etat, charge, pose, ref)


def _borne(s: Systeme, x: np.ndarray, part: float, angle: float) -> np.ndarray:
    """Déplacement complet d'une itération, réduit s'il dépasse cette part de la structure ou cet angle."""
    d = np.zeros(s.nd)
    d[s.libre] = x
    taille = float(np.ptp(s.a.noeuds, axis=0).max())
    grand = np.abs(d[~s.angulaire]).max(initial=0.0) / (part * taille), np.abs(d[s.angulaire]).max(initial=0.0) / angle
    return d / max(1.0, *grand)


def _newton(s: Systeme, etat, charge: float, pose: float, ref: float):
    r = s.residu(etat, charge, pose)
    avant, plat = np.inf, 0
    for tour in range(1, ITERATIONS + 1):
        e = _norme(s, r, ref)
        K = _Facteur(s.tangente(etat, charge, pose))
        x = K(r[s.libre])
        plat = plat + 1 if e > 0.5 * avant else 0
        if e <= PRECISION or e <= PLANCHER and plat >= 2:
            return etat, K, tour
        if x is None or not np.isfinite(e):
            return None
        if plat > 12:
            return None
        avant = min(avant, e)
        etat = s.avancer(etat, _borne(s, x, 0.5, 1.0))
        r = s.residu(etat, charge, pose)
    return None


def _prudent(s: Systeme, etat, charge: float, pose: float, ref: float):
    r = s.residu(etat, charge, pose)
    e, mu = _norme(s, r, ref), 1e-3
    for tour in range(1, 4 * ITERATIONS + 1):
        K = s.tangente(etat, charge, pose)
        if e <= PRECISION:
            return etat, _Facteur(K), tour
        x = _Facteur(K, mu)(r[s.libre])
        for alpha in (1.0, 0.3, 0.1, 0.03) if x is not None else ():
            essai = s.avancer(etat, alpha * _borne(s, x, 0.1, 0.5))
            re = s.residu(essai, charge, pose)
            ee = _norme(s, re, ref)
            if np.isfinite(ee) and ee < e * (1 - 0.1 * alpha):
                etat, r, e, mu = essai, re, ee, mu / 5
                break
        else:
            mu *= 10
            if mu > 1e3:
                return None
    return None


def _guirlande(s: Systeme, etat):
    """Première forme des câbles : un arc de la longueur voulue, du côté où la charge les tire. Ne sert que de point de départ."""
    a, u = s.a, etat[0].copy()
    combien = np.bincount(a.connexion.ravel(), minlength=s.n)
    par_barre: dict[str, list[int]] = {}
    for m, t in enumerate(s.cables.t):
        par_barre.setdefault(a.barre_du_troncon[t], []).append(m)
    for ms in par_barre.values():
        ts = s.cables.t[ms]
        L = float(a.longueur[ts].sum())
        axe = a.rotation[ts[0], 0]
        charge = s.cables.f[ms].sum(axis=(0, 1))
        travers = charge - axe * (charge @ axe)
        w = float(np.linalg.norm(travers))
        if w < 1e-9:
            continue
        v, EA = float(s.cables.vide[ms[0]]), float(s.cables.EA[ms[0]])
        # tension H d'un câble tendu entre deux points fixes : EA·(v + w²/(24·H²)) = H, avec w la charge totale
        H = max(np.roots([1.0, -EA * v, 0.0, -EA * w * w / 24]).real.max(), 1e-9)
        fleche = min(w * L / (8 * H), 0.5 * L)
        for t in ts[1:]:
            k = a.connexion[t, 0]
            if combien[k] == 2 and not a.bloque[k, :3].any():
                x = a.debut[t] / L
                u[k] += 4 * fleche * x * (1 - x) * travers / w
    return u, etat[1]


def _saute(s: Systeme, avant, K0: _Facteur | None, apres, K1: _Facteur, c0: tuple, c1: tuple) -> bool:
    """Le mouvement de ce pas dépasse-t-il ce que prévoient les rigidités aux deux bouts ? c0, c1 : (part de charge, part de pose)."""
    if K0 is None:
        return False
    taille = lambda x: np.inf if x is None else float(np.abs(x * s.echelle[s.libre]).max(initial=0.0))  # noqa: E731
    prevu = (taille(K0(s.residu(s.imposer(avant, c1[0]), *c1)[s.libre])) + taille(K1(s.residu(s.imposer(apres, c0[0]), *c0)[s.libre]))) / 2
    fait = s.mouvements(apres, avant)
    return taille(fait[s.libre]) > SAUT * prevu + 1e-9


def _reste(s: Systeme, etat, K: _Facteur, charge: float) -> tuple[np.ndarray, np.ndarray, np.ndarray] | None:
    """Plus petites parts de rigidité laissées par les efforts, croissantes ; leurs modes (colonnes, mouvements libres) et le produit de ceux-ci par la rigidité matérielle. None si elles n'ont pas pu être calculées."""
    D = sp.diags(K.d)
    M = (D @ s.materielle(etat, charge) @ D).tocsc()
    n = M.shape[0]
    try:
        if n <= SUIVIS_MAX + 1:
            import scipy.linalg as la

            w, v = la.eigh(K.S.toarray(), M.toarray())
            w, v = w[:SUIVIS_MAX], v[:, :SUIVIS_MAX]
        else:
            k, w = SUIVIS, np.zeros(1)
            while w.max() < AFFAIBLIE and k <= SUIVIS_MAX:
                w, v = spl.eigsh(K.S, k=k, M=(M + M.T) / 2, sigma=0.0, OPinv=spl.LinearOperator((n, n), matvec=K.lu.solve, dtype=float), which="LM", v0=np.random.default_rng(0).standard_normal(n), tol=1e-4)
                k *= 2
    except (RuntimeError, ValueError, spl.ArpackError):
        return None
    o = np.argsort(w)
    return w[o], K.d[:, None] * v[:, o], np.asarray(M @ v[:, o]) / K.d[:, None]


@dataclass
class _Mode:
    """Un mode suivi le long du chargement."""

    charge: float
    reste: float
    forme: np.ndarray  # mouvements libres
    part: float = np.inf  # seuil annoncé
    forme_au_seuil: np.ndarray | None = None
    bas: float = 1.0  # plus petite rigidité restante vue
    fin: float = np.inf  # charge où le prolongement de la rigidité s'annule
    franchi: bool = False  # le seuil annoncé est derrière, et la rigidité remonte : la structure a changé de forme


class _Seuil:
    """Suit les plus petites rigidités restantes le long du chargement, mode par mode, et annonce la part de charge où l'une s'annulerait."""

    def __init__(self, s: Systeme):
        self.s, self.modes = s, []  # type: list[_Mode]
        self.part, self.franchi, self.reste, self.fin, self.bas = np.inf, False, 1.0, np.inf, 1.0
        self._forme, self._avant = None, 0.0

    @property
    def forme(self) -> np.ndarray | None:
        if self._forme is None:
            return None
        f = np.zeros(self.s.nd)
        f[self.s.libre] = self._forme
        return f

    def noter(self, etat, K: _Facteur, charge: float) -> None:
        r = _reste(self.s, etat, K, charge)
        if r is None:
            return
        w, V, MV = r
        ressemble = np.abs(np.array([x.forme for x in self.modes]).reshape(len(self.modes), -1) @ MV) if self.modes else np.zeros((0, len(w)))
        neufs, pris = [], set()
        for j, m in enumerate(w):
            i = max((i for i in range(len(self.modes)) if i not in pris), key=lambda i: ressemble[i, j], default=None)  # noqa: B023
            if i is not None and ressemble[i, j] > 0.5:
                pris.add(i)
                x = self.modes[i]
            else:  # mode nouveau parmi les plus bas : il n'était pas plus bas que les autres au pas d'avant
                x = _Mode(self._avant, 1.0 if not self.modes else max(y.reste for y in self.modes), V[:, j])
            self._suivre(x, float(m), V[:, j], charge)
            neufs.append(x)
        for i, x in enumerate(self.modes):
            if i not in pris and not x.franchi and charge > x.part and w[-1] > x.reste:  # sorti des plus bas après son seuil : sa rigidité est remontée
                x.franchi = True
            if i not in pris and (x.franchi or x.part < np.inf):
                neufs.append(x)
        self.modes, self._avant = neufs, charge
        self.reste = float(w[0])
        suivis = [x for x in self.modes if not x.franchi]
        self.fin = min((x.fin for x in suivis if x.charge == charge), default=np.inf)
        passes = [x for x in self.modes if x.franchi]
        self.franchi = bool(passes)
        x = min(passes or self.modes, key=lambda x: x.part)
        self.part, self._forme, self.bas = x.part, x.forme_au_seuil, x.bas

    @staticmethod
    def _suivre(x: _Mode, m: float, forme: np.ndarray, charge: float) -> None:
        c0, m0 = x.charge, x.reste
        x.fin = charge + m * (charge - c0) / (m0 - m) if m < m0 else np.inf
        x.charge, x.reste, x.forme, x.bas = charge, m, forme, min(x.bas, m)
        if x.franchi:  # le chemin est celui d'une autre forme : il n'annonce plus rien du premier seuil
            return
        if charge > x.part:
            if m > m0:
                x.franchi = True
            elif m < AFFAIBLIE:  # annoncé trop tôt : la rigidité baisse encore
                x.part, x.forme_au_seuil = max(x.part, min(x.fin, charge + PAS_SEUIL)), forme
        elif m < AFFAIBLIE and x.fin < x.part:
            x.part, x.forme_au_seuil = x.fin, forme

    def pas(self, fait: float, pas: float) -> float:
        """Resserre le pas tant que le seuil annoncé est devant."""
        devant = (min(self.part, self.fin) if self.part > fait else self.fin) - fait
        return min(pas, max(devant / 2, PAS_SEUIL)) if 0 < devant < 2 * pas and self.reste < 0.9 else pas


def _parcourir(s: Systeme, etat, ref: float, pose: bool, dire, seuil: _Seuil | None = None) -> tuple:
    """Fait monter la charge (ou la tension de pose) de 0 à 1. Rend (état, nombre d'itérations)."""
    part = lambda x: (0.0, x) if pose else (x, 1.0)  # noqa: E731
    if not s.libre.any():
        return s.imposer(etat, part(1.0)[0]), 1
    fait, pas, total = 0.0, 1.0 if pose else PAS, 0
    premier = not pose and bool(len(s.cables.t)) and not (s.cables.vide > 0).any()  # câbles encore sans forme : leur première position est cherchée, aucun mouvement n'est prévisible
    K = None if premier else _Facteur(s.tangente(etat, *part(0.0)))
    while fait < 1:
        but = min(1.0, fait + pas)
        r = _equilibrer(s, _guirlande(s, etat) if premier else etat, *part(but), ref)
        if r is None and premier:
            r = _equilibrer(s, etat, *part(but), ref)
        if r is not None and r[1].stable and not _saute(s, etat, K, r[0], r[1], part(fait), part(but)):
            etat, K, fait, total, premier = r[0], r[1], but, total + r[2], False
            pas = min(2 * pas, 0.5)
            if seuil:
                seuil.noter(etat, K, fait)
                pas = seuil.pas(fait, pas)
            continue
        pas /= 2
        if pas < PAS_MIN:
            dire(etat, fait, r is not None and not r[1].stable)
    return etat, total


def combinaison(a0: Analytique, facteurs: np.ndarray, traction: set[str], cables: dict[str, float], phi: float = 0.0, direction: str = "+X") -> nl.Etat:
    """Équilibre sous une combinaison. cables : allongement de pose de chaque câble, (longueur posée - longueur à vide) / longueur à vide."""
    a = nl._restreindre(a0, facteurs)
    if phi:
        nl._aplomb(a, phi, direction)
    s = Systeme(a, traction, cables)
    etat = s.depart()
    force = max(float(np.abs(s.f / s.echelle).max(initial=0)), float(np.abs(a.q[0] * a.longueur[:, None, None]).max(initial=0)), float(np.abs(a.thermique).max(initial=0)),
                float((s.cables.EA * np.abs(s.cables.vide)).max(initial=0)) * 1e-2)
    if s.impose is not None:
        force = max(force, float(np.abs(s.residu(s.imposer(etat, 1e-3), 1e-3) / s.echelle).max()) * 1e-1)
    ref = max(force, 1.0)  # kN : sous une charge infime, l'arrondi des liaisons raides fixe la précision

    seuil = _Seuil(s)

    def echec(quoi):
        def dire(e, fait, instable):
            if quoi == "charge" and seuil.franchi:  # la structure avait déjà quitté sa forme : c'est ce premier seuil qui compte
                noeuds, ou = _ou(s, seuil.forme, True)
                raise ChargeLimite(f"La structure perd sa stabilité{ou} vers {100 * seuil.part:.0f} % de cette combinaison, par bifurcation : sa rigidité y tombe à {100 * seuil.bas:.0f} %, puis elle quitte sa forme pour une autre, que le calcul a suivie jusqu'à {100 * fait:.0f} %. Aucun résultat n'est rendu.", noeuds, part=seuil.part)
            K = s.tangente(e, fait if quoi == "charge" else 0.0, 1.0 if quoi == "charge" else fait)
            forme = nl._forme_instable(K, s.libre, s.materielle(e, fait) if quoi == "charge" else None)
            noeuds, ou = _ou(s, forme, quoi == "charge")
            part = f"{100 * fait:.0f} %"
            if quoi == "pose":
                raise ChargeLimite(f"La tension de pose des câbles n'est pas équilibrée au-delà de {part}{ou} : la structure qui les retient cède ou bouge librement.", noeuds, part=0.0)
            if instable:
                raise ChargeLimite(f"La structure perd sa stabilité{ou} vers {part} de cette combinaison, par bifurcation : elle quitte sa forme pour une autre. Aucun résultat n'est rendu.", noeuds, part=fait)
            if seuil.reste < AFFAIBLIE and seuil.fin - fait < 0.05:  # la rigidité s'annule ici, et aucun équilibre voisin n'existe au-delà
                raise ChargeLimite(f"La structure perd sa stabilité{ou} vers {part} de cette combinaison, par point limite : sa rigidité s'épuise, et aucun équilibre voisin n'existe sous une charge plus forte. Aucun résultat n'est rendu.", noeuds, part=fait)
            raise ChargeLimite(f"Aucun équilibre stable n'a été trouvé au-delà de {part} de cette combinaison{ou}. Le calcul s'arrête sans que la perte de stabilité soit établie. Aucun résultat n'est rendu.", noeuds, sv.Diagnostic.CONVERGENCE, fait)
        return dire

    tours = 0
    if len(s.cables.t) and (s.cables.vide > 0).any():
        etat, tours = _parcourir(s, etat, ref, True, echec("pose"))
    etat, n_ = _parcourir(s, etat, ref, False, echec("charge"), seuil)
    e = _rendre(s, etat, tours + n_, ref)
    e.stabilite = {"reste": seuil.reste, "seuil": float(seuil.part if seuil.franchi or 1 <= seuil.part < np.inf else max(seuil.fin, 1.0))}
    if seuil.franchi:
        _, ou = _ou(s, seuil.forme, True)
        e.stabilite["texte"] = f"seuil d'instabilité franchi{ou} vers {100 * seuil.part:.0f} % de cette combinaison, par bifurcation (rigidité tombée à {100 * seuil.bas:.0f} %)"
    return e


def _ou(s: Systeme, forme: np.ndarray | None, charge: bool) -> tuple[list[int], str]:
    """Nœuds qui bougent le plus dans ce mode, et leur désignation."""
    a, n = s.a, len(s.a.noeuds)
    if forme is None:
        return [], ""
    f = forme[: 6 * n].reshape(-1, 6)
    d = np.linalg.norm(f[:, :3], axis=1)
    noeuds = [int(i) for i in np.argsort(-d)[:4] if d[i] > 0.5 * d.max() > 0]
    ou = " en " + ", ".join(a.points[i] for i in noeuds) if noeuds else ""
    if noeuds and charge and _tourne(a, f, noeuds[0]):
        ou += " (la barre y tourne sur elle-même : déversement. Tenez sa semelle comprimée, ou choisissez un profil plus raide en torsion)"
    return noeuds, ou


def _tourne(a: Analytique, forme: np.ndarray, noeud: int) -> bool:
    """Dans cette forme instable, la barre qui passe par ce nœud tourne-t-elle sur son axe ? Un flambement par flexion ne la tourne pas ; un déversement la tourne d'un angle de l'ordre du déplacement divisé par la portée."""
    t = np.nonzero((a.connexion == noeud).any(axis=1))[0]
    return bool(len(t)) and max(abs(a.rotation[i, 0] @ forme[noeud, 3:]) for i in t) > 0.1 * float(np.linalg.norm(forme[noeud, :3]))  # rad par mètre


def _rendre(s: Systeme, etat, tours: int, ref: float) -> nl.Etat:
    a, n, nt = s.a, s.n, len(s.a.longueur)
    ext, q = np.zeros((nt, 12)), np.zeros((nt, 3, 2))
    inactives = set()
    if len(s.poutres.t):
        _, f, ql, N = s.poutres(*s._bouts(etat)[0], 1.0, detail=True)
        ext[s.poutres.t], q[s.poutres.t] = f, ql
        inactives |= {a.barre_du_troncon[t] for t in s.poutres.t[s.poutres.tendue & (N <= 0)]}
    if len(s.cables.t):
        c = a.connexion[s.cables.t]
        N, e, _, _ = s.cables(etat[0][c[:, 0]], etat[0][c[:, 1]], 1.0, 1.0)
        # le poids fait varier la tension le long de chaque segment ; sa part transversale est portée par la forme du câble, non par une flexion
        ext[s.cables.t, 0], ext[s.cables.t, 6] = -N - (s.cables.f[:, 0] * e).sum(1), N - (s.cables.f[:, 1] * e).sum(1)
        q[s.cables.t, 0] = np.einsum("tj,tij,tie->te", e, a.rotation[s.cables.t], a.q[0, s.cables.t])
        lache = {a.barre_du_troncon[t] for t in s.cables.t} - {a.barre_du_troncon[t] for t in s.cables.t[N > 0]}
        inactives |= lache
    r = s.residu(etat, 1.0)
    u = s.mouvements(etat)
    R = -r[: 6 * n]
    U = u[: 6 * n]
    libre = s.libre[: 6 * n]
    reste = float(np.abs(R[libre]).max(initial=0.0))
    sv.reactions(a, R, U, libre)
    # contrôle indépendant de la résolution : forces, puis moments écrits sur la structure déformée
    x = a.noeuds + etat[0][:n]
    F = a.f_noeuds[0].copy()
    somme = R.reshape(n, 6)[:, :3].sum(axis=0) + F[:, :3].sum(axis=0) + np.einsum("tji,tj->ti", a.rotation, (a.q[0, ..., 0] + a.q[0, ..., 1]) / 2 * a.longueur[:, None]).sum(axis=0)
    ech = np.abs(R).sum() + np.abs(F).max(initial=0) + 1e-30
    eq = float(max(np.abs(somme).max(), reste) / ech)
    if not np.isfinite(U).all() or not np.isfinite(x).all() or eq > sv.EQUILIBRE_MAX:
        raise sv.Instabilite("L'équilibre n'est pas vérifié avec une précision suffisante : aucun résultat n'est rendu.", nature=sv.Diagnostic.NUMERIQUE)
    return nl.Etat(U.reshape(n, 6), R.reshape(n, 6), ext, q, tours, sorted(inactives), 1.0, eq, [])
