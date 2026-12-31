"""Panneaux plans (tôles, voiles, planchers, diaphragmes) reliés aux barres : maillage et élément de coque plate à quatre nœuds.

Maillage. Chaque panneau a quatre coins, qui sont des points du modèle. Sa grille passe par tous les points du modèle posés sur lui et par tous les nœuds des panneaux voisins : les maillages se raccordent nœud à
nœud, sans interpolation. Un intervalle se coupe toujours en 2, 4, 8… : deux panneaux de mailles différentes ont des nœuds emboîtés. Une barre posée sur une ligne de la grille est reliée à chacun de ses nœuds.

Élément. Flexion : Mindlin, cisaillement interpolé en composantes covariantes (MITC4 : Bathe et Dvorkin, 1985). Plan : quatre nœuds et modes incompatibles corrigés (QM6 : Taylor, Beresford et Wilson, 1976).
Rotation autour de la normale : liée à la rotation moyenne de la matière par un terme de pénalité (Hughes et Brezzi, 1989). Élastique linéaire, petits déplacements. Unités : m, kN.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from functools import cached_property

import numpy as np
import scipy.sparse as sp
from scipy.spatial import cKDTree

from ..domaine.erreurs import DonneesInvalides
from .modele import DDL, ModeleStructure, Panneau

TOL = 1e-3  # m, comme entre un point et une barre
MAX = 20_000  # mailles
HORS_PLAN = 1e-4  # membrane : part de la raideur hors plan gardée, pour que ses nœuds intérieurs restent tenus
G2 = 1 / math.sqrt(3)
GAUSS = [(x, y) for x in (-G2, G2) for y in (-G2, G2)]
EFFORTS_PANNEAU = {"nx": "kN/m", "ny": "kN/m", "nxy": "kN/m", "mx": "kN.m/m", "my": "kN.m/m", "mxy": "kN.m/m", "qx": "kN/m", "qy": "kN/m"}


# ------------------------------------------------------------------ géométrie


def axes(C: np.ndarray) -> np.ndarray:
    """Axes d'un panneau, en lignes : x du premier au deuxième coin, z normal (sens des coins), y."""
    x = (C[1] - C[0]) / np.linalg.norm(C[1] - C[0])
    n = np.cross(C[2] - C[0], C[3] - C[1])
    z = n / np.linalg.norm(n)
    y = np.cross(z, x)
    return np.array([x, y / np.linalg.norm(y), z])


def en_tournant(m: ModeleStructure, ids: list[str]) -> list[str]:
    """Quatre points rangés en faisant le tour ; le premier choisi reste le premier."""
    C = np.array([m.point(i).xyz for i in ids], float)
    c = C - C.mean(0)
    _, _, V = np.linalg.svd(c)
    a = np.arctan2(c @ V[1], c @ V[0])
    r = [ids[k] for k in np.argsort(a)]
    k = r.index(ids[0])
    return r[k:] + r[:k]


def defauts(p: Panneau, pts: dict) -> list[str]:
    """Ce qui empêche ce panneau d'être maillé."""
    if manque := [c for c in p.points if c not in pts]:
        return [f"Panneau {p.id} : point inexistant : {', '.join(manque)}."]
    if len(set(p.points)) != 4:
        return [f"Panneau {p.id} : ses quatre coins doivent être quatre points différents."]
    C = np.array([pts[c].xyz for c in p.points])
    cotes = [np.linalg.norm(C[(k + 1) % 4] - C[k]) for k in range(4)]
    n = np.cross(C[2] - C[0], C[3] - C[1])
    if min(cotes) < 10 * TOL or np.linalg.norm(n) < 1e-9:
        return [f"Panneau {p.id} : un côté est nul, ou ses coins ne sont pas donnés en tournant."]
    z = n / np.linalg.norm(n)
    if (h := float(np.ptp(C @ z))) > TOL:
        return [f"Panneau {p.id} : ses coins ne sont pas dans un même plan (écart de {h * 1000:.1f} mm).".replace(".", ",", 1)]
    sens = [float(np.cross(C[(k + 1) % 4] - C[k], C[(k + 2) % 4] - C[(k + 1) % 4]) @ z) / cotes[k] / cotes[(k + 1) % 4] for k in range(4)]
    if min(sens) < 0.17:  # angle de moins de 10° ou de plus de 170°
        return [f"Panneau {p.id} : donnez ses coins en tournant, sans angle rentrant ni angle plat."]
    if p.epaisseur / 1000 > min(cotes) / 4:
        return [f"Panneau {p.id} : trop épais pour un calcul de plaque."]
    return []


def _reperer(C: np.ndarray, P: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Coordonnées (s, t) de 0 à 1 des points P sur le quadrilatère C, et s'ils sont dessus."""
    R = axes(C)
    c, p = (C - C[0]) @ R.T, (P - C[0]) @ R.T
    st = np.full((len(P), 2), 0.5)
    for _ in range(25):
        s, t = st[:, :1], st[:, 1:]
        f = (1 - s) * (1 - t) * c[0, :2] + s * (1 - t) * c[1, :2] + s * t * c[2, :2] + (1 - s) * t * c[3, :2] - p[:, :2]
        ds = (1 - t) * (c[1, :2] - c[0, :2]) + t * (c[2, :2] - c[3, :2])
        dt = (1 - s) * (c[3, :2] - c[0, :2]) + s * (c[2, :2] - c[1, :2])
        det = ds[:, 0] * dt[:, 1] - ds[:, 1] * dt[:, 0]
        det = np.where(np.abs(det) < 1e-12, 1e-12, det)
        pas = np.stack([f[:, 0] * dt[:, 1] - f[:, 1] * dt[:, 0], ds[:, 0] * f[:, 1] - ds[:, 1] * f[:, 0]], 1) / det[:, None]
        st = np.clip(st - pas, -3, 4)
        if np.abs(pas).max(initial=0) < 1e-14:
            break
    q = _position(C, np.clip(st[:, 0], 0, 1), np.clip(st[:, 1], 0, 1))
    return np.clip(st, 0, 1), np.linalg.norm(q - P, axis=1) < TOL


def _position(C, s, t):
    s, t = np.asarray(s)[..., None], np.asarray(t)[..., None]
    return (1 - s) * (1 - t) * C[0] + s * (1 - t) * C[1] + s * t * C[2] + (1 - s) * t * C[3]


@dataclass
class Maillage:
    noeuds: np.ndarray  # (n, 3)
    points: list[str]  # point du modèle à cet endroit, ou « »
    noms: list[str]
    mailles: np.ndarray  # (q, 4) rangs des nœuds
    panneau: list[str]  # de chaque maille
    cotes: dict[tuple[str, int], np.ndarray]  # nœuds de chaque côté, dans l'ordre


def mailler(m: ModeleStructure) -> Maillage:
    pts = {p.id: p for p in m.points}
    coins = [np.array([pts[c].xyz for c in p.points], float) for p in m.panneaux]
    P = np.array([p.xyz for p in m.points], float)
    longs = [(max(np.linalg.norm(C[1] - C[0]), np.linalg.norm(C[2] - C[3])), max(np.linalg.norm(C[3] - C[0]), np.linalg.norm(C[2] - C[1]))) for C in coins]
    lignes = [[[0.0, 1.0], [0.0, 1.0]] for _ in coins]

    def noeuds(k):
        s, t = np.meshgrid(*lignes[k])
        return _position(coins[k], s.ravel(), t.ravel())

    def raccorder(nuage):
        """Fait passer les grilles par tous les nœuds posés sur elles, jusqu'à ce que plus rien ne change."""
        for _ in range(12):
            tout = np.concatenate([nuage, *(noeuds(k) for k in range(len(coins)))])
            if len(tout) > 4 * MAX:
                break
            change = False
            for k, C in enumerate(coins):
                boite = np.all((tout >= C.min(0) - TOL) & (tout <= C.max(0) + TOL), axis=1)
                ici = tout[boite]
                st, dessus = _reperer(C, ici)
                loin = cKDTree(noeuds(k)).query(ici[dessus])[0] > TOL
                for d in (0, 1):
                    for v in st[dessus][loin, d]:
                        if min(abs(v - x) for x in lignes[k][d]) * longs[k][d] > TOL / 2:
                            lignes[k][d].append(float(v))
                            change = True
                    lignes[k][d].sort()
            if not change:
                return
        raise DonneesInvalides("Panneaux : leurs maillages ne se raccordent pas. Deux panneaux se touchent sans doute de biais : placez des points communs, ou coupez-les au droit du raccord.")

    raccorder(P)
    for k, p in enumerate(m.panneaux):
        pas = p.maille or max(longs[k]) / 8
        for d in (0, 1):
            x = lignes[k][d]
            neuf = [0.0]
            for a, b in zip(x, x[1:], strict=False):
                n = 2 ** max(0, math.ceil(math.log2((b - a) * longs[k][d] / pas) - 1e-9))
                neuf += [a + (b - a) * i / n for i in range(1, n + 1)]
            lignes[k][d] = neuf
    if sum((len(a) - 1) * (len(b) - 1) for a, b in lignes) > MAX:
        raise DonneesInvalides(f"Panneaux : plus de {MAX} mailles. Augmentez la taille de maille.")
    raccorder(P)
    if (total := sum((len(a) - 1) * (len(b) - 1) for a, b in lignes)) > MAX:
        raise DonneesInvalides(f"Panneaux : {total} mailles, {MAX} au plus. Augmentez la taille de maille.")
    # numérotation : un nœud par endroit
    grilles = [noeuds(k) for k in range(len(coins))]
    tout = np.concatenate([P, *grilles])
    arbre = cKDTree(tout)
    rep = np.arange(len(tout))
    for i, j in sorted(arbre.query_pairs(TOL)):
        rep[j] = min(rep[j], rep[i])
    for i in range(len(tout)):
        rep[i] = rep[rep[i]]
    mailles, de, cotes, debut = [], [], {}, len(P)
    for k, p in enumerate(m.panneaux):
        ns, nt = len(lignes[k][0]), len(lignes[k][1])
        g = rep[debut:debut + ns * nt].reshape(nt, ns)
        debut += ns * nt
        mailles.append(np.stack([g[:-1, :-1], g[:-1, 1:], g[1:, 1:], g[1:, :-1]], -1).reshape(-1, 4))
        de += [p.id] * (ns - 1) * (nt - 1)
        for c, v in enumerate((g[0], g[:, -1], g[-1, ::-1], g[::-1, 0]), 1):
            cotes[p.id, c] = v
    M = np.concatenate(mailles)
    utiles, rang = np.unique(M, return_inverse=True)
    neuf = np.full(len(tout), -1)
    neuf[utiles] = np.arange(len(utiles))
    noms_p = [p.id for p in m.points]
    points = [noms_p[i] if i < len(P) else "" for i in utiles]
    premier = {}
    for q, i in enumerate(M.ravel()):
        premier.setdefault(int(i), de[q // 4])
    X = tout[utiles]
    noms = [x or f"{premier[int(i)]} en ({', '.join(f'{v:.2f}'.replace('.', ',') for v in c)})".replace(", ", " ; ") for x, i, c in zip(points, utiles, X, strict=True)]
    return Maillage(X, points, noms, rang.reshape(-1, 4), de, {k: neuf[v] for k, v in cotes.items()})


# ------------------------------------------------------------------ élément


def _formes(xi, eta):
    n = np.array([(1 - xi) * (1 - eta), (1 + xi) * (1 - eta), (1 + xi) * (1 + eta), (1 - xi) * (1 + eta)]) / 4
    d = np.array([[-(1 - eta), 1 - eta, 1 + eta, -(1 + eta)], [-(1 - xi), -(1 + xi), 1 + xi, 1 - xi]]) / 4
    return n, d


def _jacobien(x, xi, eta):
    """x : (q, 4, 2). J (q, 2, 2) = [[x,ξ y,ξ], [x,η y,η]], son déterminant, dérivées des fonctions de forme selon x et y (q, 2, 4)."""
    n, d = _formes(xi, eta)
    J = np.einsum("da,qai->qdi", d, x)
    return n, J, np.linalg.det(J), np.linalg.solve(J, np.broadcast_to(d, (len(x), 2, 4)))


def _b_membrane(g):
    """(q, 3, 24) ; ordre local par nœud : u, v, w, θx, θy, θz."""
    B = np.zeros((len(g), 3, 24))
    B[:, 0, 0::6] = B[:, 2, 1::6] = g[:, 0]
    B[:, 1, 1::6] = B[:, 2, 0::6] = g[:, 1]
    return B


def _b_flexion(g):
    """Courbures de u = z·θy, v = -z·θx."""
    B = np.zeros((len(g), 3, 24))
    B[:, 0, 4::6] = g[:, 0]
    B[:, 1, 3::6] = -g[:, 1]
    B[:, 2, 4::6], B[:, 2, 3::6] = g[:, 1], -g[:, 0]
    return B


def _b_cisaillement(x, xi, eta, J):
    """Distorsions γxz, γyz : composantes covariantes prises au milieu des côtés, puis ramenées aux axes."""
    c = np.zeros((len(x), 2, 24))
    for e in (-1, 1):
        n, d = _formes(0, e)
        t = np.einsum("a,qai->qi", d[0], x)  # x,ξ au milieu du côté η = e
        k = (1 + e * eta) / 2
        c[:, 0, 2::6] += k * d[0]
        c[:, 0, 4::6] += k * n * t[:, :1]
        c[:, 0, 3::6] -= k * n * t[:, 1:]
        n, d = _formes(e, 0)
        t = np.einsum("a,qai->qi", d[1], x)
        k = (1 + e * xi) / 2
        c[:, 1, 2::6] += k * d[1]
        c[:, 1, 4::6] += k * n * t[:, :1]
        c[:, 1, 3::6] -= k * n * t[:, 1:]
    return np.linalg.solve(J, c)


def _matiere(E, nu):
    C = np.zeros((len(E), 3, 3))
    k = E / (1 - nu**2)
    C[:, 0, 0] = C[:, 1, 1] = k
    C[:, 0, 1] = C[:, 1, 0] = nu * k
    C[:, 2, 2] = E / (2 * (1 + nu))
    return C


class Coques:
    """Mailles de tous les panneaux. prop : (q, 3) épaisseur (m), E (kN/m²), ν, et une quatrième colonne s'il y a des membranes : part de la raideur hors plan gardée. R : (q, 3, 3) axes du panneau de chaque maille."""

    def __init__(self, noeuds: np.ndarray, mailles: np.ndarray, prop: np.ndarray, R: np.ndarray):
        self.mailles, self.prop, self.R = mailles, prop, R
        X = noeuds[mailles]
        self.x = np.einsum("qij,qaj->qai", R, X - X[:, :1])[..., :2]
        self.n = 6 * len(noeuds)
        self.ddl = (6 * mailles[:, :, None] + np.arange(6)).reshape(-1, 24)
        self.T = np.zeros((len(mailles), 24, 24))
        for k in range(8):
            self.T[:, 3 * k:3 * k + 3, 3 * k:3 * k + 3] = R
        self.masses = self.raideur_noeuds = np.zeros(len(noeuds))
        self.aire = sum(_jacobien(self.x, *g)[2] for g in GAUSS)

    def _incompatibles(self, xi, eta, J0, d0, det):
        """Modes 1 - ξ² et 1 - η², dérivés avec le jacobien du centre : l'élément rend un effort constant exact, même déformé."""
        d = np.zeros((len(det), 2, 2))
        d[:, 0, 0], d[:, 1, 1] = -2 * xi, -2 * eta
        g = np.linalg.solve(J0, d) * (d0 / det)[:, None, None]
        B = np.zeros((len(det), 3, 4))
        B[:, 0, 0::2] = B[:, 2, 1::2] = g[:, 0]
        B[:, 1, 1::2] = B[:, 2, 0::2] = g[:, 1]
        return B

    def rigidites(self) -> np.ndarray:
        """(q, 24, 24) en repère global."""
        t, E, nu = self.prop.T[:3]
        h = self.prop[:, 3] if self.prop.shape[1] > 3 else np.ones(len(t))
        C = _matiere(E, nu)
        cis = C[:, 2, 2] * t
        q = len(t)
        K, kua, kaa = np.zeros((q, 24, 24)), np.zeros((q, 24, 4)), np.zeros((q, 4, 4))
        _, J0, d0, _ = _jacobien(self.x, 0, 0)
        for xi, eta in GAUSS:
            n, J, det, g = _jacobien(self.x, xi, eta)
            Bm, Bf, Bc, Bi = _b_membrane(g), _b_flexion(g), _b_cisaillement(self.x, xi, eta, J), self._incompatibles(xi, eta, J0, d0, det)
            Bz = np.zeros((q, 24))  # θz - (v,x - u,y)/2
            Bz[:, 5::6], Bz[:, 1::6], Bz[:, 0::6] = n, -g[:, 0] / 2, g[:, 1] / 2
            K += np.einsum("qki,qkl,qlj,q->qij", Bm, C, Bm, t * det, optimize=True) + np.einsum("qki,qkl,qlj,q->qij", Bf, C, Bf, h * t**3 / 12 * det, optimize=True)
            K += np.einsum("qki,qkj,q->qij", Bc, Bc, h * cis * 5 / 6 * det, optimize=True) + PENALITE * np.einsum("qi,qj,q->qij", Bz, Bz, cis * det)
            kua += np.einsum("qki,qkl,qlj,q->qij", Bm, C, Bi, t * det, optimize=True)
            kaa += np.einsum("qki,qkl,qlj,q->qij", Bi, C, Bi, t * det, optimize=True)
        K -= kua @ np.linalg.solve(kaa, kua.transpose(0, 2, 1))
        K = self.T.transpose(0, 2, 1) @ K @ self.T
        return (K + K.transpose(0, 2, 1)) / 2

    @cached_property
    def K(self):
        return self.matrice()

    def matrice(self):
        k = self.rigidites()
        return sp.csc_matrix((k.ravel(), (np.repeat(self.ddl, 24, axis=1).ravel(), np.tile(self.ddl, (1, 24)).ravel())), shape=(self.n, self.n))

    def pression(self, q: np.ndarray) -> np.ndarray:
        """(n, 6) forces aux nœuds d'une charge uniforme par maille, q : (mailles, 3) en repère global, kN/m²."""
        f = np.zeros(self.n)
        for g in GAUSS:
            n, _, det, _ = _jacobien(self.x, *g)
            v = np.einsum("a,q,qi->qai", n, det, q)
            for i in range(3):
                np.add.at(f, 6 * self.mailles + i, v[..., i])
        return f.reshape(-1, 6)

    def efforts(self, U: np.ndarray) -> np.ndarray:
        """(q, 8) efforts au centre des mailles, dans les axes du panneau : nx, ny, nxy (kN/m), mx, my, mxy (kN.m/m), qx, qy (kN/m). Un moment positif tend la face du côté de z."""
        t, E, nu = self.prop.T[:3]
        h = self.prop[:, 3] if self.prop.shape[1] > 3 else np.ones(len(t))
        C = _matiere(E, nu)
        u = np.einsum("qij,qj->qi", self.T, U.ravel()[self.ddl])
        _, J, _, g = _jacobien(self.x, 0, 0)
        J0, d0 = J, np.linalg.det(J)
        # les modes incompatibles n'apportent rien au centre
        n = np.einsum("qij,qjk,qk->qi", C, _b_membrane(g), u) * t[:, None]
        m = np.einsum("qij,qjk,qk->qi", C, _b_flexion(g), u) * (h * t**3 / 12)[:, None]
        q = np.einsum("qjk,qk->qj", _b_cisaillement(self.x, 0, 0, J0), u) * (h * C[:, 2, 2] * t * 5 / 6)[:, None]
        assert (d0 > 0).all()
        return np.concatenate([n, m, q], 1)


def charger(m: ModeleStructure, g: Maillage, matieres: dict, n: int, icas: dict[str, int], f: np.ndarray) -> Coques:
    """Mailles prêtes pour le calcul (n nœuds en tout). Ajoute à f (cas, n, 6) les charges des panneaux, poids propre compris."""
    pts, par_id = {p.id: p for p in m.points}, {p.id: p for p in m.panneaux}
    R = {p.id: axes(np.array([pts[c].xyz for c in p.points], float)) for p in m.panneaux}
    prop = np.array([(par_id[i].epaisseur / 1000, matieres[par_id[i].materiau].E, matieres[par_id[i].materiau].nu) for i in g.panneau])
    if any(p.membrane for p in m.panneaux):
        prop = np.column_stack([prop, [HORS_PLAN if par_id[i].membrane else 1.0 for i in g.panneau]])
    X = np.concatenate([g.noeuds, np.zeros((n - len(g.noeuds), 3))])
    c = Coques(X, g.mailles, prop, np.array([R[i] for i in g.panneau]))
    de = np.array(g.panneau)
    rho = np.nan_to_num(np.array([0.0 if par_id[i].membrane else matieres[par_id[i].materiau].rho for i in g.panneau]))  # le poids du plancher est dans ses charges
    surf = rho / 1000 * prop[:, 0]  # t/m²
    c.masses = -c.pression(np.stack([0 * surf, 0 * surf, -surf], 1))[:, 2]
    c.raideur_noeuds = np.zeros(n)
    np.maximum.at(c.raideur_noeuds, g.mailles.ravel(), np.repeat(prop[:, 1] * prop[:, 0] ** 3 / 12, 4))
    for x in m.cas:
        if x.poids_propre:
            f[icas[x.id], :, 2] -= c.masses * m.gravite
    for ch in m.charges_panneaux:
        r = R[ch.panneau]
        v = r[2] if ch.direction == "n" else np.eye(3)["xyz".index(ch.direction)]
        if ch.projete:
            v = v * abs(v @ r[2])
        f[icas[ch.cas]] += c.pression(np.where((de == ch.panneau)[:, None], v * ch.q, 0.0))
    return c


def masses_aux_coins(m: ModeleStructure, a, masses: np.ndarray) -> np.ndarray:
    """Masses des nœuds d'un maillage reportées aux quatre coins du panneau, seuls à porter une force : la somme et le centre de gravité ne changent pas."""
    r, tenus, pts = masses.copy(), set(a.noeud_du_point.values()), {p.id: np.array(p.xyz) for p in m.points}
    for p in m.panneaux:
        q = np.array([x == p.id for x in a.panneaux])
        ici = np.array([k for k in np.unique(a.coques.mailles[q]) if k not in tenus and r[k] > 0], int)
        if not len(ici):
            continue
        s, t = _reperer(np.array([pts[c] for c in p.points]), a.noeuds[ici])[0].T
        for c, w in zip(p.points, ((1 - s) * (1 - t), s * (1 - t), s * t, (1 - s) * t), strict=True):
            r[a.noeud_du_point[c]] += float(w @ r[ici])
        r[ici] = 0.0
    return r


PENALITE = 0.1  # part du module de cisaillement : au-delà le maillage grossier se raidit, en deçà rien ne change (tests/test_panneaux.py)


def von_mises(e: np.ndarray, t: np.ndarray) -> np.ndarray:
    """Contrainte équivalente la plus forte des deux faces, MPa. e : (…, q, 8)."""
    r = np.zeros(e.shape[:-1])
    for s in (-1, 1):
        x, y, xy = (e[..., k] / t + s * 6 * e[..., k + 3] / t**2 for k in range(3))
        r = np.maximum(r, np.sqrt(np.maximum(x * x - x * y + y * y + 3 * xy * xy, 0)))
    return r / 1000


def bloques(m: ModeleStructure, g: Maillage) -> np.ndarray:
    """(n, 6) mouvements bloqués par les appuis continus des côtés."""
    b = np.zeros((len(g.noeuds), 6), bool)
    for p in m.panneaux:
        for c, ddl in p.appuis.items():
            b[g.cotes[p.id, int(c)]] |= [d in ddl for d in DDL]
    return b


@dataclass
class Bilan:
    panneau: str
    contrainte: float  # MPa
    source: str
    deplacement: float  # m
    source_u: str
    mailles: int


def bilan(r) -> list[Bilan]:
    """Contrainte équivalente la plus forte (combinaisons ELU, sinon cas) et déplacement le plus fort (combinaisons ELS, sinon les mêmes) de chaque panneau."""
    if not r.panneaux:
        return []
    elu = r.sources("ELU") or r.cas_reels
    els = r.sources("ELS") or elu
    v, qui = r.von_mises(elu)
    u = np.array([np.linalg.norm(r.deplacement_noeuds(s)[:, :3], axis=1) for s in els])
    de, sortie = np.array(r.panneaux), []
    for p in r.noms_panneaux:
        q = np.nonzero(de == p)[0]
        k = int(q[np.argmax(v[q])])
        n = np.unique(r.mailles[q])
        i, j = np.unravel_index(int(np.argmax(u[:, n])), (len(els), len(n)))
        sortie.append(Bilan(p, float(v[k]), qui[k], float(u[i, n[j]]), els[i], len(q)))
    return sortie


def grandes_fleches(m: ModeleStructure, r) -> list[str]:
    """Panneaux dont la surface se creuse de plus de leur épaisseur : la théorie des petites flèches n'y est plus juste."""
    sources, de, pts, trop = r.sources("ELU") or r.cas_reels, np.array(r.panneaux), {p.id: np.array(p.xyz) for p in m.points}, []
    U = np.array([r.deplacement_noeuds(s)[:, :3] for s in sources])
    rang = {p: k for k, p in enumerate(r.points)}
    for p in m.panneaux:
        if p.membrane:
            continue  # elle suit ses barres et ne porte rien hors de son plan
        q = de == p.id
        n, z = np.unique(r.mailles[q]), r.mailles_axes[q][0][2]
        s, t = _reperer(np.array([pts[c] for c in p.points]), r.noeuds[n])[0].T
        w = U @ z
        coins = w[:, [rang[c] for c in p.points]] @ np.array([(1 - s) * (1 - t), s * (1 - t), s * t, (1 - s) * t])
        f = float(np.abs(w[:, n] - coins).max()) * 1000
        if f > p.epaisseur:
            trop.append(f"{p.id} ({f:.0f} mm pour {p.epaisseur:g} mm d'épaisseur)".replace(".", ","))
    if not trop:
        return []
    return ["Panneaux qui se creusent de plus de leur épaisseur : " + ", ".join(trop[:8]) + ("…" if len(trop) > 8 else "") + ". Une tôle aussi souple travaille aussi en traction entre ses bords, ce que ce calcul néglige : "
            "sa flèche et ses moments sont surestimés, et la traction qu'elle exerce sur les barres de bord n'est pas comptée. Ajoutez des raidisseurs ou épaississez-la."]
