"""Solveur linéaire statique d'ossatures planes et spatiales (méthode des déplacements).

Élément : barre droite d'Euler-Bernoulli à 12 degrés de liberté, section constante, relâchements par condensation statique.
Références des matrices : théorie classique des ossatures (par exemple McGuire, Gallagher, Ziemian, Matrix Structural Analysis).

Le solveur refuse de rendre un résultat douteux : mécanisme, matrice trop mal conditionnée ou équilibre non vérifié.
Il ne connaît ni la base, ni les projets, ni les normes.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

import numpy as np
import scipy.sparse as sp
import scipy.sparse.linalg as spl

from .. import __version__
from ..domaine.erreurs import DonneesInvalides
from .analytique import Analytique

NOM = "Solveur linéaire interne"
VERSION = "1.4"
SIGNATURE = f"{NOM} {VERSION}, logiciel {__version__}"  # une mise à jour du logiciel périme les analyses faites avant elle, même si le solveur lui-même n'a pas changé
HYPOTHESES = [
    "Analyse élastique linéaire au premier ordre, petits déplacements",
    "Barres droites à section constante, déformation d'effort tranchant négligée (Euler-Bernoulli)",
    "Charges appliquées sur l'axe des barres",
    "Torsion uniforme seule, sans gauchissement",
]
NON_TRAITE = ["effets du second ordre", "flambement et déversement", "imperfections", "plasticité", "assemblages semi-rigides",
              "barres travaillant en traction seule", "appuis pouvant se soulever ou se déplacer", "résistance des sections"]

# Un vrai mécanisme laisse un conditionnement réciproque entre 1e-17 et 1e-13 après mise à l'échelle ; une ossature saine reste au-dessus de 1e-9.
RCOND_SINGULIER, RCOND_FRAGILE = 1e-12, 1e-9
EQUILIBRE_MAX = 1e-6


class Diagnostic(StrEnum):
    """Pourquoi une analyse ne rend aucun résultat."""

    CONTRAINTE = "Modèle insuffisamment contraint"  # mécanisme : la structure ou une barre bouge sans se déformer
    INSTABLE = "Modèle instable"  # charge critique dépassée
    CONVERGENCE = "Calcul non convergent"
    NUMERIQUE = "Erreur numérique"  # équilibre non vérifié à la précision exigée


class Instabilite(DonneesInvalides):
    """Aucun résultat n'est rendu ; `nature` dit pourquoi."""

    def __init__(self, texte: str, noeuds: list[int] | None = None, nature: Diagnostic = Diagnostic.CONTRAINTE):
        super().__init__(texte)
        self.noeuds, self.nature = noeuds or [], nature


@dataclass
class Solution:
    deplacements: np.ndarray  # (cas, n, 6) repère global : m, rad
    reactions: np.ndarray  # (cas, n, 6) : kN, kN.m
    extremites: np.ndarray  # (cas, t, 12) efforts aux extrémités des tronçons, repère local
    rcond: float
    residu: float
    equilibre: float
    avertissements: list[str]


def _rigidites(a: Analytique) -> np.ndarray:
    """(t, 12, 12) en repère local. Ordre : u, v, w, θx, θy, θz à l'origine puis à l'extrémité."""
    L, p = a.longueur, a.proprietes
    k = np.zeros((len(L), 12, 12))

    def poser(i, j, v):
        k[:, i, j] = v
        k[:, j, i] = v

    ea, ga = p[:, 0] / L, p[:, 3] / L
    for d, v in ((0, ea), (3, ga)):
        poser(d, d, v)
        poser(d + 6, d + 6, v)
        poser(d, d + 6, -v)
    # Flexion dans le plan x-y (EIz) : v, θz ; dans le plan x-z (EIy) : w, θy avec w' = -θy.
    for t, r, ei, s in ((1, 5, p[:, 2], 1.0), (2, 4, p[:, 1], -1.0)):
        phi = _phi(a, t)
        a12, a6, a4, a2 = 12 * ei / L**3 / (1 + phi), s * 6 * ei / L**2 / (1 + phi), (4 + phi) * ei / L / (1 + phi), (2 - phi) * ei / L / (1 + phi)
        poser(t, t, a12)
        poser(t + 6, t + 6, a12)
        poser(t, t + 6, -a12)
        poser(t, r, a6)
        poser(t, r + 6, a6)
        poser(t + 6, r, -a6)
        poser(t + 6, r + 6, -a6)
        poser(r, r, a4)
        poser(r + 6, r + 6, a4)
        poser(r, r + 6, a2)
    return k


def _phi(a: Analytique, d: int) -> np.ndarray:
    """Φ = 12·EI/(G·Av·L²) de Timoshenko, pour l'effort tranchant selon y (d = 1) ou z (d = 2). Nul sans déformation d'effort tranchant."""
    return 12 * a.proprietes[:, 3 - d] / (a.proprietes[:, 5 + d] * a.longueur**2)


def transformation(a: Analytique) -> np.ndarray:
    """(t, 12, 12) des déplacements des nœuds, repère global, à ceux des bouts de barre, repère local. Bras rigide : u + θ × e."""
    T = np.zeros((len(a.longueur), 12, 12))
    for i in range(4):
        T[:, 3 * i:3 * i + 3, 3 * i:3 * i + 3] = a.rotation
    if a.excentre is not None and a.excentre.any():
        x, y, z = a.excentre.T
        o = np.zeros_like(x)
        bras = a.rotation @ np.array([[o, z, -y], [-z, o, x], [y, -x, o]]).transpose(2, 0, 1)
        T[:, 0:3, 3:6] = T[:, 6:9, 9:12] = bras
    return T


def _encastrement(a: Analytique) -> np.ndarray:
    """(cas, t, 12) réactions d'encastrement parfait dues aux charges réparties linéaires."""
    L = a.longueur
    f = np.zeros((*a.q.shape[:2], 12))
    q1, q2 = a.q[..., 0], a.q[..., 1]
    f[..., 0], f[..., 6] = -L * (2 * q1[..., 0] + q2[..., 0]) / 6 + a.thermique, -L * (q1[..., 0] + 2 * q2[..., 0]) / 6 - a.thermique
    for d, r, s in ((1, 5, 1.0), (2, 4, -1.0)):
        a1, a2 = q1[..., d], q2[..., d]
        f[..., d], f[..., d + 6] = -L * (7 * a1 + 3 * a2) / 20, -L * (3 * a1 + 7 * a2) / 20
        f[..., r], f[..., r + 6] = -s * L**2 * (3 * a1 + 2 * a2) / 60, s * L**2 * (2 * a1 + 3 * a2) / 60
        # effort tranchant : seule la part antisymétrique de la charge change, son moment d'encastrement m devient m/(1 + Φ)
        phi = _phi(a, d)
        dm = (a2 - a1) * L**2 / 120 * phi / (1 + phi)
        f[..., r] -= s * dm
        f[..., r + 6] -= s * dm
        f[..., d] -= 2 * dm / L
        f[..., d + 6] += 2 * dm / L
    return f


def liaisons(a: Analytique) -> tuple[np.ndarray, np.ndarray]:
    """(t, 12) bouts non solidaires de leur nœud, et raideur de cette liaison : 0 si elle est libre."""
    s = a.raideur if a.raideur is not None else np.zeros(a.relache.shape)
    return a.relache | (s > 0), np.where(a.relache, 0.0, s)


def _condenser(a: Analytique, k: np.ndarray, f: np.ndarray, controler: bool = True) -> None:
    """Élimine les bouts libres ou semi-rigides, par groupes de tronçons liés de la même façon.

    Bout r relié à son nœud par une raideur S : (krr + S)·ur = S·Ur - krg·Ug - fr. S = 0 redonne la liaison libre."""
    lache, S = liaisons(a)
    avec = np.nonzero(lache.any(axis=1))[0]
    if not len(avec):
        return
    motifs, rang = np.unique(lache[avec], axis=0, return_inverse=True)
    for i, motif in enumerate(motifs):
        t = avec[rang.ravel() == i]
        r, g = np.nonzero(motif)[0], np.nonzero(~motif)[0]
        s = S[np.ix_(t, r)]
        Dg = s[:, :, None] * np.eye(len(r))
        krr, krg = k[np.ix_(t, r, r)] + Dg, k[np.ix_(t, r, g)]
        mauvais = ()
        if controler:
            d = np.sqrt(np.einsum("tii->ti", krr))
            mauvais = np.nonzero(~(np.linalg.cond(krr / (d[:, :, None] * d[:, None, :])) <= 1e12))[0]
        if len(mauvais):
            m = t[mauvais[0]]
            raise Instabilite(f"{a.barre_du_troncon[m]} : ses liaisons d'extrémité la laissent tourner ou glisser librement sur elle-même.", list(a.connexion[m]))
        fr = f[:, t][:, :, r]
        x = np.linalg.solve(krr, np.concatenate([krg, fr.transpose(1, 2, 0), Dg], axis=2))
        xg, xf, xs = x[:, :, :len(g)], x[:, :, len(g):-len(r)], x[:, :, -len(r):]
        ou = np.arange(len(t))
        neuf = np.zeros((len(t), 12, 12))
        neuf[np.ix_(ou, g, g)] = k[np.ix_(t, g, g)] - krg.transpose(0, 2, 1) @ xg
        neuf[np.ix_(ou, r, g)] = Dg @ xg
        neuf[np.ix_(ou, g, r)] = krg.transpose(0, 2, 1) @ xs
        neuf[np.ix_(ou, r, r)] = Dg - Dg @ xs
        ft = f[:, t]
        ft[:, :, g] -= (krg.transpose(0, 2, 1) @ xf).transpose(2, 0, 1)
        ft[:, :, r] = (Dg @ xf).transpose(2, 0, 1)
        f[:, t] = ft
        k[t] = (neuf + neuf.transpose(0, 2, 1)) / 2


def imposer(a: Analytique, K, F: np.ndarray, imposes: np.ndarray | None) -> tuple[np.ndarray, np.ndarray]:
    """Reporte les déplacements imposés aux appuis dans F. Rend (F corrigé, U imposé) ; F garde sa valeur pour les réactions."""
    if imposes is None or not imposes.any():
        return F, np.zeros(F.shape)
    U = np.where(a.bloque.ravel(), imposes.reshape(F.shape), 0.0)
    return F - (K @ U.T).T, U


def appuis(a: Analytique, K, F: np.ndarray, imposes: np.ndarray | None):
    """Ajoute les appuis élastiques et les panneaux à K, puis les déplacements imposés."""
    if a.ressorts is not None and a.ressorts.any():
        K = (K + sp.diags(a.ressorts.ravel())).tocsc()
    if a.coques is not None:
        K = (K + a.coques.K).tocsc()
    return K, *imposer(a, K, F, imposes)


def reactions(a: Analytique, R: np.ndarray, U: np.ndarray, libre: np.ndarray) -> None:
    """Remplace le résidu des mouvements libres par la réaction du ressort qui les retient, s'il y en a un."""
    R[..., libre] = 0.0
    if a.ressorts is not None and a.ressorts.any():
        k = a.ressorts.ravel()
        R[..., k > 0] = -k[k > 0] * U[..., k > 0]


def resoudre(a: Analytique, seuil: float | None = None) -> Solution:
    n, nt, nc = len(a.noeuds), len(a.longueur), len(a.cas)
    avert: list[str] = []
    k, fe = _rigidites(a), _encastrement(a)
    _condenser(a, k, fe)
    T = transformation(a)
    kg = np.einsum("tji,tjk,tkl->til", T, k, T, optimize=True)
    fg = np.einsum("tji,ctj->cti", T, fe, optimize=True)
    ddl = np.concatenate([6 * a.connexion[:, :1] + np.arange(6), 6 * a.connexion[:, 1:] + np.arange(6)], axis=1)
    K = sp.csc_matrix((kg.ravel(), (np.repeat(ddl, 12, axis=1).ravel(), np.tile(ddl, (1, 12)).ravel())), shape=(6 * n, 6 * n))
    F = a.f_noeuds.reshape(nc, 6 * n).copy()
    for c in range(nc):
        np.subtract.at(F[c], ddl.ravel(), fg[c].ravel())
    libre = ~a.bloque.ravel()
    K, Fl, U = appuis(a, K, F, a.imposes)
    fixes = _rotations_libres(a, K, Fl, libre, avert)
    rcond = 1.0
    if libre.any():
        Kff = (K + fixes)[libre][:, libre].tocsc()
        U[:, libre], rcond = _factoriser(a, Kff, Fl[:, libre].T, libre, RCOND_SINGULIER if seuil is None else seuil)
        if rcond < RCOND_FRAGILE:
            avert.append("Matrice de rigidité mal conditionnée : contrôlez les barres très raides ou très souples et les longueurs très courtes.")
    # -- contrôles : le résultat n'est rendu que s'il satisfait l'équilibre
    R = (K @ U.T).T - F
    echelle = np.maximum(np.maximum(np.abs(F).max(axis=1), np.abs(fg).max(axis=(1, 2)) if nt else 0), np.abs(Fl).max(axis=1)) + 1e-30
    residu = float((np.abs(R[:, libre]).max(axis=1) / echelle).max()) if libre.any() else 0.0
    reactions(a, R, U, libre)
    bruit = 1e3 * np.finfo(float).eps * float(np.abs(K.diagonal()).max(initial=0.0)) * np.abs(U).max(axis=1)  # arrondi inévitable du produit K·U, en kN
    equilibre = _equilibre(a, R.reshape(nc, n, 6), bruit)
    if not np.isfinite(U).all() or residu > EQUILIBRE_MAX or equilibre > EQUILIBRE_MAX:
        raise Instabilite("L'équilibre n'est pas vérifié avec une précision suffisante : aucun résultat n'est rendu. "
                          "Cherchez une partie presque instable ou des rigidités très différentes.", nature=Diagnostic.NUMERIQUE)
    ul = np.einsum("tij,ctj->cti", T, U[:, ddl], optimize=True)
    ext = np.einsum("tij,ctj->cti", k, ul, optimize=True) + fe
    return Solution(U.reshape(nc, n, 6), R.reshape(nc, n, 6), ext, rcond, residu, equilibre, avert)


class Gabarit:
    """Structure creuse de la matrice d'une ossature : la même pour toutes ses combinaisons et toutes ses itérations. Seules les valeurs sont refaites."""

    def __init__(self, a: Analytique):
        n = 6 * len(a.noeuds)
        self.n, self.T, self.k0 = n, transformation(a), _rigidites(a)
        self.ddl = np.concatenate([6 * a.connexion[:, :1] + np.arange(6), 6 * a.connexion[:, 1:] + np.arange(6)], axis=1)
        cle = np.tile(self.ddl, (1, 12)).ravel().astype(np.int64) * n + np.repeat(self.ddl, 12, axis=1).ravel()
        barres = len(cle)
        if a.coques is not None:
            fixe = a.coques.K.tocoo()
            cle = np.concatenate([cle, fixe.col.astype(np.int64) * n + fixe.row])
        self._cles, self._ou = np.unique(cle, return_inverse=True)
        self._ou, reste = self._ou.ravel()[:barres], self._ou.ravel()[barres:]
        self._fixe = np.bincount(reste, fixe.data, minlength=len(self._cles)) if a.coques is not None else None  # panneaux : leur raideur ne change pas d'une combinaison à l'autre
        self.lignes, self.colonnes = (self._cles % n).astype(np.int32), (self._cles // n).astype(np.int32)
        self.debuts = np.concatenate([[0], np.cumsum(np.bincount(self.colonnes, minlength=n))]).astype(np.int32)
        self.libre = ~a.bloque.ravel()
        rang = np.cumsum(self.libre) - 1
        self._libres = np.nonzero(self.libre[self.lignes] & self.libre[self.colonnes])[0]
        self._lf, cf = rang[self.lignes[self._libres]].astype(np.int32), rang[self.colonnes[self._libres]]
        self.nf = int(self.libre.sum())
        self._df = np.concatenate([[0], np.cumsum(np.bincount(cf, minlength=self.nf))]).astype(np.int32)
        i = 6 * np.arange(len(a.noeuds))[:, None, None] + 3
        self._blocs = self.position(i + np.arange(3)[None, :, None], i + np.arange(3)[None, None, :])
        if a.ressorts is not None and a.ressorts.any():
            q = np.nonzero(a.ressorts.ravel())[0]
            self._ressorts = self.position(q, q), a.ressorts.ravel()[q]
        else:
            self._ressorts = None

    def position(self, lignes, colonnes) -> np.ndarray:
        return np.searchsorted(self._cles, np.asarray(colonnes, np.int64) * self.n + lignes)

    def valeurs(self, k: np.ndarray) -> np.ndarray:
        """Valeurs assemblées, appuis élastiques compris. k : (t, 12, 12) en repère local, liaisons condensées."""
        g = np.matmul(self.T.transpose(0, 2, 1), np.matmul(k, self.T))
        v = np.bincount(self._ou, g.ravel(), minlength=len(self._cles))
        if self._fixe is not None:
            v = v + self._fixe
        if self._ressorts:
            v[self._ressorts[0]] += self._ressorts[1]
        return v

    def matrice(self, v: np.ndarray):
        return sp.csc_matrix((v, self.lignes, self.debuts), shape=(self.n, self.n))

    def matrice_libre(self, v: np.ndarray, fixes) -> sp.csc_matrix:
        """Partie des mouvements libres ; fixes : rotations sans rigidité, ajoutées sur les blocs des nœuds."""
        if fixes.nnz:
            c = fixes.tocoo()
            v = v.copy()
            np.add.at(v, self.position(c.row, c.col), c.data)
        return sp.csc_matrix((v[self._libres], self._lf, self._df), shape=(self.nf, self.nf))

    def blocs(self, v: np.ndarray) -> np.ndarray:
        return v[self._blocs]


def gabarit(a: Analytique) -> Gabarit:
    g = getattr(a, "_gabarit", None)
    if g is None:
        g = a._gabarit = Gabarit(a)
    return g


def _rotations_libres(a, K, F, libre, avert, blocs=None):
    """Un nœud dont toutes les barres sont articulées tourne sans rien solliciter : on fixe cette rotation, sans effet sur le reste.

    K est semi-définie positive : une direction sans rigidité dans le bloc du nœud n'est couplée à rien. L'opération est donc exacte,
    sauf si un moment extérieur agit dans cette direction, ce qui est une erreur du modèle.
    """
    n = len(a.noeuds)
    lignes, colonnes, valeurs, fixes = [], [], [], 0
    if blocs is None:
        coo = K.tocoo()
        meme = (coo.row // 6 == coo.col // 6) & (coo.row % 6 >= 3) & (coo.col % 6 >= 3)
        blocs = np.zeros((n, 3, 3))
        np.add.at(blocs, (coo.row[meme] // 6, coo.row[meme] % 6 - 3, coo.col[meme] % 6 - 3), coo.data[meme])
    ref = np.zeros(n)
    for e in (0, 1):  # rigidité de flexion usuelle au nœud, pour juger ce qui est nul
        np.maximum.at(ref, a.connexion[:, e], a.proprietes[:, 1:4].max(axis=1) / a.longueur)
    if a.coques is not None:
        np.maximum(ref, a.coques.raideur_noeuds, out=ref)
    # examen groupé : seuls les nœuds où une rotation manque de rigidité demandent un traitement
    tenu = ~libre.reshape(n, 6)[:, 3:]
    essai = blocs.copy()
    essai[np.broadcast_to(tenu[:, :, None] | tenu[:, None, :], essai.shape)] = 0.0
    essai[:, range(3), range(3)] += np.where(tenu, np.maximum(ref, 1e-300)[:, None], 0.0)
    for i in np.nonzero(np.linalg.eigvalsh(essai)[:, 0] <= 2e-9 * ref)[0]:
        i = int(i)
        d = [3 + j for j in range(3) if libre[6 * i + 3 + j]]
        if not d:
            continue
        loc = [j - 3 for j in d]
        w, v = np.linalg.eigh(blocs[i][np.ix_(loc, loc)])
        for val, vec in zip(w, v.T, strict=True):
            if val > 1e-9 * ref[i]:
                continue
            m = np.abs(F[:, [6 * i + j for j in d]] @ vec)
            if m.max(initial=0) > 1e-9 * (1 + np.abs(F).max()):
                raise Instabilite(f"{a.points[i]} : un moment y agit alors qu'aucune barre ni aucun appui ne peut le reprendre.", [i])
            fixes += 1
            for p, x in zip(d, vec, strict=True):
                for q, y in zip(d, vec, strict=True):
                    lignes.append(6 * i + p)
                    colonnes.append(6 * i + q)
                    valeurs.append(ref[i] * x * y)
    if fixes:
        avert.append(f"{fixes} rotation(s) de nœud entièrement articulé fixée(s) : sans influence sur les efforts.")
    return sp.csc_matrix((valeurs, (lignes, colonnes)), shape=K.shape)


class NonDefiniePositive(Exception):
    """La rigidité, effets du second ordre compris, a un pivot négatif : la charge critique est dépassée."""


def _factoriser(a, Kff, Ff, libre, seuil=RCOND_SINGULIER, definie: bool = False, garder: dict | None = None):
    """definie : lève NonDefiniePositive si un pivot est négatif, au lieu de rendre l'équilibre instable. garder : reçoit la factorisation, pour d'autres résolutions."""
    diag = Kff.diagonal()
    index = np.nonzero(libre)[0]
    if definie and (diag <= 0).any():
        raise NonDefiniePositive
    if (diag <= 0).any():
        _signaler(a, index[np.nonzero(diag <= 0)[0]] // 6)
    d = 1 / np.sqrt(diag)
    S = sp.diags(d) @ Kff @ sp.diags(d)
    S = ((S + S.T) / 2).tocsc()
    try:
        lu = spl.splu(S, permc_spec="MMD_AT_PLUS_A", diag_pivot_thresh=0.0, options={"SymmetricMode": True})
        piv = lu.U.diagonal()
        if definie and (piv < 0).any():
            raise NonDefiniePositive
        piv = np.abs(piv)
        singulier = piv.min() < min(1e-14, seuil) * piv.max()
    except RuntimeError:
        singulier = True
    rcond = 1.0
    if not singulier and garder is None:  # une factorisation gardée est provisoire : le conditionnement est estimé sur la dernière
        inv = spl.LinearOperator(S.shape, matvec=lu.solve, rmatvec=lu.solve, dtype=float)
        rcond = 1.0 / (spl.norm(S, 1) * (spl.onenormest(inv) if S.shape[0] > 4 else np.linalg.norm(np.linalg.inv(S.toarray()), 1)))
        singulier = not np.isfinite(rcond) or rcond < seuil
    if singulier:
        _signaler(a, _mode_de_mecanisme(S, d, index))
    x = lu.solve(d[:, None] * Ff)
    x += lu.solve(d[:, None] * Ff - S @ x)  # un raffinement itératif
    if garder is not None:
        garder.update(lu=lu, d=d)
    return (d[:, None] * x).T, float(rcond)


def _affiner(garde: dict, Kff, Ff, x) -> np.ndarray | None:
    """Résout Kff·x = Ff avec la factorisation d'une matrice voisine, par corrections successives. None si cela ne converge pas vite."""
    lu, d = garde["lu"], garde["d"]
    but = 1e-13 * float(np.abs(d * Ff).max(initial=0.0))
    avant = np.inf
    for _ in range(25):
        res = d * (Ff - Kff @ x)
        e = float(np.abs(res).max(initial=0.0))
        if e <= but or e < 1e-11 * float(np.abs(d * Ff).max(initial=0.0)) and e > 0.5 * avant:
            return x
        if e > 0.5 * avant:
            return None
        avant, x = e, x + d * lu.solve(res)
    return None


def _mode_de_mecanisme(S, d, index) -> np.ndarray:
    """Forme du mécanisme par itération inverse sur la matrice légèrement décalée : désigne les nœuds qui bougent."""
    lu = spl.splu((S + 1e-10 * sp.identity(S.shape[0])).tocsc())
    v = np.random.default_rng(0).standard_normal(S.shape[0])
    for _ in range(4):
        v = lu.solve(v)
        v /= np.linalg.norm(v)
    u = np.abs(d * v)
    trans = index % 6 < 3
    cible = u if not trans.any() or u[trans].max() < 1e-9 * u.max() else np.where(trans, u, 0)
    return index[cible > 0.5 * cible.max()] // 6


def _signaler(a, noeuds):
    noeuds = sorted(set(int(i) for i in noeuds))
    noms = [a.points[i] for i in noeuds]
    raise Instabilite("Structure instable (mécanisme) : elle peut bouger librement en " + ", ".join(noms[:6]) + ("…" if len(noms) > 6 else "") +
                      ". Ajoutez un appui, un contreventement ou encastrez une liaison.", noeuds)


def _equilibre(a: Analytique, R: np.ndarray, bruit: np.ndarray | float = 0.0) -> float:
    """Écart relatif entre la somme des réactions et la somme des charges, forces et moments par rapport à l'origine.

    bruit : arrondi du calcul (kN), cas par cas. Un tassement qui ne met rien en effort laisse des réactions de cet ordre : les comparer à elles-mêmes ferait refuser une structure saine."""
    L, q = a.longueur, a.q
    x0, ux = a.noeuds[a.connexion[:, 0]] + (a.excentre if a.excentre is not None else 0), a.rotation[:, 0]
    res = np.einsum("tji,ctj->cti", a.rotation, (q[..., 0] + q[..., 1]) / 2 * L[None, :, None])
    # moment d'une charge linéaire : ∫ (x0 + s u) × q(s) ds
    m1 = np.einsum("tji,ctj->cti", a.rotation, (q[..., 0] + 2 * q[..., 1]) / 6 * L[None, :, None] ** 2)
    forces = res.sum(axis=1) + a.f_noeuds[..., :3].sum(axis=1)
    moments = (np.cross(x0[None], res) + np.cross(ux[None], m1)).sum(axis=1) + a.f_noeuds[..., 3:].sum(axis=1) \
        + np.cross(a.noeuds[None], a.f_noeuds[..., :3]).sum(axis=1)
    rf, rm = R[..., :3].sum(axis=1), (R[..., 3:] + np.cross(a.noeuds[None], R[..., :3])).sum(axis=1)
    taille = max(float(np.ptp(a.noeuds, axis=0).max()), 1e-3) + float(np.abs(a.noeuds).max())
    ref = np.abs(res).sum(axis=(1, 2)) + np.abs(a.f_noeuds[..., :3]).sum(axis=(1, 2)) + np.abs(a.f_noeuds[..., 3:]).sum(axis=(1, 2)) / taille
    if a.imposes is not None and a.imposes.any():  # sans charge, un tassement met tout de même les appuis en effort
        ref = ref + np.abs(R[..., :3]).sum(axis=(1, 2)) + bruit / EQUILIBRE_MAX
    ref = np.where(ref > 0, ref, 1.0)
    return float(max((np.abs(forces + rf).max(axis=1) / ref).max(), (np.abs(moments + rm).max(axis=1) / (ref * taille)).max()))
