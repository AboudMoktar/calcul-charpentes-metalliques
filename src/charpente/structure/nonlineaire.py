"""Analyses combinaison par combinaison : second ordre géométrique, barres en traction seule, charge critique ; et modes propres.

Second ordre : K + Kg(N), petites rotations, effort normal réactualisé jusqu'à convergence. Les barres sont découpées pour saisir l'effet P-δ.
Kg : matrice géométrique cohérente d'une poutre d'Euler-Bernoulli (flexion dans les deux plans). Les modes de torsion ne sont pas couverts.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace

import numpy as np
import scipy.sparse as sp
import scipy.sparse.linalg as spl

from ..domaine.erreurs import DonneesInvalides
from . import solveur as sv
from .analytique import Analytique

DIVISIONS = 4
RELANCES = 40  # fois où une structure devenue instable, ses croix détendues, est retendue
ITERATIONS = 80
DETENDUE = 1e-7  # part de rigidité axiale laissée à une barre détendue
PRECISION = 1e-6


def _geometrique(a: Analytique, N: np.ndarray) -> np.ndarray:
    """(t, 12, 12) pour N > 0 en traction."""
    L, k = a.longueur, np.zeros((len(a.longueur), 12, 12))

    def poser(i, j, v):
        k[:, i, j] = v
        k[:, j, i] = v

    for t, r, s in ((1, 5, 1.0), (2, 4, -1.0)):
        a1, a2, a3, a4 = 6 * N / (5 * L), s * N / 10, 2 * N * L / 15, -N * L / 30
        poser(t, t, a1)
        poser(t + 6, t + 6, a1)
        poser(t, t + 6, -a1)
        poser(t, r, a2)
        poser(t, r + 6, a2)
        poser(t + 6, r, -a2)
        poser(t + 6, r + 6, -a2)
        poser(r, r, a3)
        poser(r + 6, r + 6, a3)
        poser(r, r + 6, a4)
    return k


def _restreindre(a: Analytique, c: np.ndarray) -> Analytique:
    """Une seule combinaison, vue comme un cas unique."""
    somme = lambda t: None if t is None else np.tensordot(c, t, 1)[None]  # noqa: E731
    return replace(a, cas=["C"], f_noeuds=somme(a.f_noeuds), q=somme(a.q), thermique=somme(a.thermique), imposes=somme(a.imposes))


@dataclass
class Etat:
    deplacements: np.ndarray  # (n, 6)
    reactions: np.ndarray
    extremites: np.ndarray  # (t, 12)
    q: np.ndarray  # (t, 3, 2), défaut d'aplomb compris
    iterations: int
    inactives: list[str] = field(default_factory=list)
    rcond: float = 1.0
    equilibre: float = 0.0
    avertissements: list[str] = field(default_factory=list)
    stabilite: dict | None = None  # grands déplacements : part de rigidité restante, seuil d'instabilité, texte si le seuil est franchi


def _aplomb(a: Analytique, phi: float, direction: str) -> None:
    """Ajoute φ fois chaque charge verticale, horizontalement (EN 1993-1-1, 5.3.2(7))."""
    axe, signe = "XY".index(direction[1]), 1.0 if direction[0] == "+" else -1.0
    a.f_noeuds[..., axe] += signe * phi * np.abs(a.f_noeuds[..., 2])
    z, h = a.rotation[:, :, 2], a.rotation[:, :, axe]  # composantes locales des axes globaux Z et X ou Y
    qz = np.einsum("ti,ctie->cte", z, a.q)  # part verticale de la charge
    a.q = a.q + signe * phi * np.einsum("ti,cte->ctie", h, np.abs(qz))


def combinaison(a0: Analytique, facteurs: np.ndarray, second_ordre: bool, traction: set[str], phi: float = 0.0, direction: str = "+X", depart: Etat | None = None, arc: tuple[np.ndarray, np.ndarray] | None = None) -> Etat:
    """arc : charges équivalentes aux défauts en arc, sur les nœuds (n, 6) et les tronçons (t, 3, 2). depart : état du premier ordre, d'où partent les itérations du second. Il n'influe que sur leur nombre."""
    gb = sv.gabarit(a0)
    a = _restreindre(a0, facteurs)
    if phi:
        _aplomb(a, phi, direction)
    if arc is not None:
        a.f_noeuds, a.q = a.f_noeuds + arc[0], a.q + arc[1]
    n, nt = len(a.noeuds), len(a.longueur)
    souples = np.array([b in traction for b in a.barre_du_troncon])
    actives = np.ones(nt, bool)
    N = np.zeros(nt)
    if depart is not None:
        inactives = set(depart.inactives)
        actives = np.array([b not in inactives for b in a.barre_du_troncon])
        N = np.where(actives, (depart.extremites[:, 6] - depart.extremites[:, 0]) / 2, 0.0)
        N = np.where(souples, np.maximum(N, 0.0), N)
    ddl, T, libre = gb.ddl, gb.T, gb.libre
    f0 = sv._encastrement(a)
    avert: list[str] = []
    relances = 0
    vus: dict[bytes, int] = {}  # répartitions des barres tendues sous lesquelles la structure était instable
    final = False
    garde: dict = {}  # factorisation d'un tour précédent, tant que les mêmes barres sont tendues : les tours suivants s'en servent, le dernier est toujours refait en entier
    for tour in range(1, ITERATIONS + len(traction) + 1):  # une grande ossature peut demander un tour par tirant
        k = gb.k0.copy()
        # Barre détendue : elle ne reprend plus d'effort normal, mais garde sa flexion et porte toujours son poids jusqu'à ses nœuds.
        k[np.ix_(~actives, [0, 6], [0, 6])] *= DETENDUE
        if second_ordre:
            k = k + _geometrique(a, N)
        f = f0.copy()
        _sans_dilatation(a, f, actives)
        sv._condenser(a, k, f, tour == 1)
        valeurs = gb.valeurs(k)
        K = gb.matrice(valeurs)
        F = a.f_noeuds.reshape(1, 6 * n) - np.bincount(ddl.ravel(), np.matmul(f[0][:, None, :], T)[:, 0].ravel(), minlength=6 * n)
        avert = []
        Fl, U = sv.imposer(a, K, F, a.imposes)
        r = sv._rotations_libres(a, K, Fl, libre, avert, gb.blocs(valeurs))
        U = U[0]
        rcond, provisoire = 1.0, False
        if libre.any():
            Kff = gb.matrice_libre(valeurs, r)
            x = sv._affiner(garde, Kff, Fl[0, libre], garde["x"]) if garde and not final else None
            provisoire = second_ordre and not final
            try:
                if x is None:
                    garde.clear()  # l'ancienne factorisation est rendue avant d'en faire une autre : deux à la fois doublent la mémoire
                    x, rcond = sv._factoriser(a, Kff, Fl[:, libre].T, libre, 1e-17 if (~actives).any() else sv.RCOND_SINGULIER, second_ordre and bool(N.any()), garde if second_ordre and not final else None)
                    x = x[0]
                if provisoire:
                    garde["x"] = x
            except sv.NonDefiniePositive:
                garde.clear()
                # Les deux diagonales d'une croix peuvent se détendre ensemble (raccourcissement des poteaux) : la structure penche un peu et l'une se retend.
                forme = _forme_instable(Kff, libre)
                if forme is not None and Fl[0] @ forme < 0:  # le signe d'un mode est arbitraire : la structure penche dans le sens où les charges la poussent
                    forme = -forme
                vus[actives.tobytes()] = vus.get(actives.tobytes(), 0) + 1
                if forme is not None and vus[actives.tobytes()] % 2 == 0:  # même état déjà rencontré : les charges poussent à peine, c'est l'autre diagonale qui se tend
                    forme = -forme
                if (~actives).any() and relances < RELANCES and forme is not None and _retendre(a, forme, ddl, actives, seule=relances >= 3):
                    relances += 1
                    continue
                raise _flambement(a, forme) from None
            U[libre] = x
        ext = np.einsum("tij,tj->ti", k, np.einsum("tij,tj->ti", T, U[ddl])) + f[0]
        neuf = (ext[:, 6] - ext[:, 0]) / 2
        # barres en traction seule : l'allongement décide, une barre détendue redevient active si elle s'allonge
        change, ecarts = False, []
        if souples.any():
            ul = np.einsum("tij,tj->ti", T, U[ddl])
            d = ul[:, 6] - ul[:, 0] - a.thermique[0] * a.longueur / a.proprietes[:, 0]
            ref = 1e-7 * max(float(np.abs(neuf[actives]).max(initial=0)), 1e-6)
            for b in dict.fromkeys(a.barre_du_troncon[t] for t in np.nonzero(souples)[0]):
                ts = np.array(a.troncons[b])
                essai = float(d[ts].sum() / a.longueur[ts].sum() * a.proprietes[ts[0], 0])  # effort normal qu'elle prendrait, kN
                veut = essai > ref if not actives[ts[0]] else essai >= -ref  # à effort nul, elle garde son état
                if actives[ts[0]] != veut:
                    ecarts.append((abs(essai), b, veut))
            ecarts.sort(reverse=True)
            # Si les états oscillent, seules changent les barres les plus éloignées de leur état, puis une seule à la fois. Le chemin suivi n'influe que sur le nombre de tours : l'état rendu est contrôlé de la même façon.
            for _, b, veut in ecarts if tour <= 8 and relances < 3 else [e for e in ecarts if e[0] >= ecarts[0][0] / 2] if tour <= ITERATIONS / 2 else ecarts[:1]:
                actives[a.troncons[b]] = veut
                change = True
                garde.clear()
        stable = np.abs(neuf - N).max(initial=0) <= PRECISION * max(1e-9, np.abs(neuf).max(initial=0))
        N = np.where(actives, np.where(souples, np.maximum(neuf, 0.0), neuf), 0.0)
        if not change and (stable or not second_ordre):
            if not provisoire:
                break
            final = True  # convergé : dernière résolution avec sa propre factorisation, qui contrôle la stabilité et le conditionnement
        else:
            final = False
    else:
        if change:
            raise DonneesInvalides("Barres en traction seule : aucune répartition stable des barres tendues et détendues n'a été trouvée.")
        raise sv.Instabilite("L'analyse au second ordre ne converge pas : la structure est proche de sa charge critique.", nature=sv.Diagnostic.CONVERGENCE)
    R = (K @ U - F[0])
    residu = np.abs(R[libre]).max(initial=0.0)
    sv.reactions(a, R, U, libre)
    # équilibre des forces ; au second ordre, celui des moments s'écrit sur la structure déformée
    res = np.einsum("tji,tj->ti", a.rotation, (a.q[0, ..., 0] + a.q[0, ..., 1]) / 2 * a.longueur[:, None]).sum(axis=0) + a.f_noeuds[0, :, :3].sum(axis=0)
    ech = np.abs(R).sum() + np.abs(Fl).max() + 1e-30
    eq = float(max(np.abs(res + R.reshape(n, 6)[:, :3].sum(axis=0)).max(), residu) / ech)
    if not np.isfinite(U).all() or eq > sv.EQUILIBRE_MAX:
        raise sv.Instabilite("L'équilibre n'est pas vérifié avec une précision suffisante : aucun résultat n'est rendu.", nature=sv.Diagnostic.NUMERIQUE)
    if second_ordre:  # effort tranchant normal à la corde déformée : le moment est alors continu d'un nœud à l'autre, effet P-Δ compris
        L = a.longueur
        for d, r, s in ((1, 5, -1.0), (2, 4, 1.0)):
            q0, q1 = a.q[0, :, d, 0], a.q[0, :, d, 1]
            v = (-s * ext[:, r + 6] - s * ext[:, r] - (2 * q0 + q1) * L**2 / 6) / L
            ext[:, d], ext[:, d + 6] = v, -(v + (q0 + q1) / 2 * L)
    return Etat(U.reshape(n, 6), R.reshape(n, 6), ext, a.q[0].copy(), tour, sorted({a.barre_du_troncon[t] for t in np.nonzero(~actives)[0]}), rcond, eq, avert)


def _sans_dilatation(a: Analytique, f: np.ndarray, actives: np.ndarray) -> None:
    """Une barre détendue se dilate librement : elle ne pousse plus sur ses nœuds."""
    t = np.nonzero(~actives)[0]
    f[:, t, 0] -= a.thermique[:, t]
    f[:, t, 6] += a.thermique[:, t]


def premier_ordre(a: Analytique, facteurs: dict[str, np.ndarray], traction: set[str], depart: bool = False) -> dict[str, Etat]:
    """Même résultat que `combinaison` au premier ordre, pour toutes les combinaisons à la fois.

    À barres tendues données, la structure est linéaire : chaque état n'est factorisé qu'une fois, avec tous les cas de charge, puis les combinaisons s'en déduisent.

    depart : les états ne servent que de point de départ au second ordre, qui estime lui-même le conditionnement de chacun."""
    n, nt, nc = len(a.noeuds), len(a.longueur), len(a.cas)
    noms = [b for b in a.troncons if b in traction]
    ts = [np.array(a.troncons[b]) for b in noms]
    M = np.zeros((len(noms), nt))
    for i, t in enumerate(ts):
        M[i, t] = a.proprietes[t[0], 0] / a.longueur[t].sum()  # allongement → effort qu'elle prendrait
    gb = sv.gabarit(a)
    ddl, T, libre, k0, f0 = gb.ddl, gb.T, gb.libre, gb.k0, sv._encastrement(a)
    charge = np.einsum("tji,ctj->cti", a.rotation, (a.q[..., 0] + a.q[..., 1]) / 2 * a.longueur[None, :, None]).sum(axis=1) + a.f_noeuds[..., :3].sum(axis=1)

    def etat(actives):
        k, f = k0.copy(), f0.copy()
        k[np.ix_(~actives, [0, 6], [0, 6])] *= DETENDUE
        _sans_dilatation(a, f, actives)
        sv._condenser(a, k, f)
        fg = np.matmul(f[:, :, None, :], T)[:, :, 0]
        valeurs = gb.valeurs(k)
        K = gb.matrice(valeurs)
        F = a.f_noeuds.reshape(nc, 6 * n) - np.array([np.bincount(ddl.ravel(), x.ravel(), minlength=6 * n) for x in fg])
        avert: list[str] = []
        Fl, U = sv.imposer(a, K, F, a.imposes)
        r, rcond = sv._rotations_libres(a, K, Fl, libre, avert, gb.blocs(valeurs)), 1.0
        if libre.any():
            U[:, libre], rcond = sv._factoriser(a, gb.matrice_libre(valeurs, r), Fl[:, libre].T, libre, 1e-17 if (~actives).any() else sv.RCOND_SINGULIER, garder={} if depart else None)
        ul = np.einsum("tij,ctj->cti", T, U[:, ddl], optimize=True)
        d = ul[..., 6] - ul[..., 0] - a.thermique * a.longueur / a.proprietes[:, 0]
        return U, (K @ U.T).T - F, np.einsum("tij,ctj->cti", k, ul, optimize=True) + f, d @ M.T, np.abs(Fl).max(axis=1), rcond, avert

    sorties: dict[str, Etat] = {}
    attente = {tuple([True] * len(noms)): dict.fromkeys(facteurs)}
    for tour in range(1, ITERATIONS + len(noms) + 1):
        suite: dict[tuple, dict] = {}
        for cle, ids in attente.items():
            tendues, actives = np.array(cle, bool), np.ones(nt, bool)
            for i in np.nonzero(~tendues)[0]:
                actives[ts[i]] = False
            U, R, ext, allonge, Fmax, rcond, avert = etat(actives)
            for i in ids:
                c = facteurs[i]
                e, essai = np.tensordot(c, ext, 1), c @ allonge
                N = (e[:, 6] - e[:, 0]) / 2
                ref = 1e-7 * max(float(np.abs(N[actives]).max(initial=0)), 1e-6)
                veut = np.where(tendues, essai >= -ref, essai > ref)
                ecarts = np.nonzero(veut != tendues)[0]
                if len(ecarts):
                    if tour > 8:  # si les états oscillent, une seule barre change à la fois
                        ecarts = ecarts[[np.argmax(np.abs(essai[ecarts]))]]
                    neuf = tendues.copy()
                    neuf[ecarts] = veut[ecarts]
                    suite.setdefault(tuple(neuf.tolist()), {})[i] = None
                    continue
                u, r = c @ U, c @ R
                residu = np.abs(r[libre]).max(initial=0.0)
                sv.reactions(a, r, u, libre)
                r = r.reshape(n, 6)
                eq = float(max(np.abs(c @ charge + r[:, :3].sum(axis=0)).max(), residu) / (np.abs(r).sum() + np.abs(c) @ Fmax + 1e-30))
                if not np.isfinite(u).all() or eq > sv.EQUILIBRE_MAX:
                    raise sv.Instabilite(f"Combinaison {i} : l'équilibre n'est pas vérifié avec une précision suffisante, aucun résultat n'est rendu.", nature=sv.Diagnostic.NUMERIQUE)
                sorties[i] = Etat(u.reshape(n, 6), r, e, np.tensordot(c, a.q, 1), tour, [noms[j] for j in np.nonzero(~tendues)[0]], rcond, eq, avert)
        attente = suite
        if not attente:
            return {i: sorties[i] for i in facteurs}
    i = next(iter(next(iter(attente.values()))))
    raise DonneesInvalides(f"Combinaison {i} : aucune répartition stable des barres tendues et détendues n'a été trouvée (barres en traction seule).")


def _flambement(a: Analytique, forme) -> sv.Instabilite:
    if forme is None:
        return sv.Instabilite("La charge dépasse la charge critique de la structure : elle flambe sous cette combinaison.", nature=sv.Diagnostic.INSTABLE)
    d = np.linalg.norm(forme.reshape(-1, 6)[:, :3], axis=1)
    noeuds = [int(i) for i in np.argsort(-d)[:6] if d[i] > 0.5 * d.max()]
    return sv.Instabilite("La charge critique est dépassée : flambement en " + ", ".join(a.points[i] for i in noeuds) + ". Renforcez ces barres ou maintenez-les.", noeuds, sv.Diagnostic.INSTABLE)


def _forme_instable(K, libre, K0=None) -> np.ndarray | None:
    """Forme que prend la structure quand elle perd sa stabilité. K0, rigidité sans charge : la forme est celle dont la rigidité a le plus baissé, K·φ = μ·K0·φ, μ le plus petit. Sans K0, celle de plus petite rigidité après mise à l'échelle, qui peut désigner une barre élancée que rien n'a affaiblie."""
    e = sp.diags(1 / np.sqrt(np.abs((K if K0 is None else K0).diagonal()) + 1e-30))
    S = (e @ K @ e).tocsc()
    S = ((S + S.T) / 2).tocsc()
    try:
        if K0 is not None:
            S0 = (e @ K0 @ e).tocsc()
            S0 = ((S0 + S0.T) / 2).tocsc()
            lu = spl.splu((S + 0.05 * S0).tocsc(), permc_spec="MMD_AT_PLUS_A", diag_pivot_thresh=0.01, options={"SymmetricMode": True})
            _, v = spl.eigsh(S, k=1, M=S0, sigma=-0.05, OPinv=spl.LinearOperator(S.shape, matvec=lu.solve, dtype=float), which="LM", v0=np.random.default_rng(0).standard_normal(S.shape[0]))
            u = np.zeros(len(libre))
            u[libre] = e @ v[:, 0]
            return u
        # même ordre d'élimination que la résolution ; celui que choisirait eigsh remplit la matrice et prend des minutes sur une grande ossature
        lu = spl.splu((S + 1e-2 * sp.identity(S.shape[0], format="csc")).tocsc(), permc_spec="MMD_AT_PLUS_A", diag_pivot_thresh=0.01, options={"SymmetricMode": True})
        inverse = spl.LinearOperator(S.shape, matvec=lu.solve, dtype=float)
        _, v = spl.eigsh(S, k=1, sigma=-1e-2, OPinv=inverse, which="LM", v0=np.random.default_rng(0).standard_normal(S.shape[0]))
    except (RuntimeError, spl.ArpackError):
        return None
    u = np.zeros(len(libre))
    u[libre] = e @ v[:, 0]
    return u


def _retendre(a: Analytique, u: np.ndarray, ddl, actives, seule: bool = False) -> bool:
    """Réactive les barres détendues que le mouvement instable allonge le plus. Faux si aucune ne s'y oppose : l'instabilité est réelle. seule : une à la fois, la plus allongée."""
    ul = np.einsum("tij,tj->ti", sv.transformation(a), u[ddl])
    d = ul[:, 6] - ul[:, 0]
    barres = {b: float(d[ts].sum()) for b, ts in a.troncons.items() if not actives[ts[0]]}
    maxi = max(map(abs, barres.values()), default=0.0)
    choix = [b for b, x in barres.items() if x > maxi / 2] if maxi > 1e-9 * np.abs(u).max() else []
    for b in sorted(choix, key=barres.get, reverse=True)[:1] if seule else choix:
        actives[a.troncons[b]] = True
    return bool(choix)


def _systeme(a: Analytique, k: np.ndarray):
    n = len(a.noeuds)
    ddl = np.concatenate([6 * a.connexion[:, :1] + np.arange(6), 6 * a.connexion[:, 1:] + np.arange(6)], axis=1)
    T = sv.transformation(a)
    g = np.einsum("tji,tjk,tkl->til", T, k, T, optimize=True)
    return sp.csc_matrix((g.ravel(), (np.repeat(ddl, 12, axis=1).ravel(), np.tile(ddl, (1, 12)).ravel())), shape=(6 * n, 6 * n))


def _ressorts(a: Analytique, K):
    return sv.appuis(a, K, np.zeros((1, K.shape[0])), None)[0]


def _elimination(a: Analytique, k: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Bouts libres ou semi-rigides : transformation des déplacements des nœuds à ceux des bouts, à appliquer à k et à la matrice géométrique, et rigidité des liaisons."""
    tout, lien = np.tile(np.eye(12), (len(k), 1, 1)), np.zeros((len(k), 12, 12))
    lache, S = sv.liaisons(a)
    for t in np.nonzero(lache.any(axis=1))[0]:
        r, g = np.nonzero(lache[t])[0], np.nonzero(~lache[t])[0]
        P, D = np.zeros((12, 12)), np.diag(S[t, r])
        P[np.ix_(g, g)] = np.eye(len(g))
        P[np.ix_(r, g)] = -np.linalg.solve(k[t][np.ix_(r, r)] + D, k[t][np.ix_(r, g)])
        P[np.ix_(r, r)] = np.linalg.solve(k[t][np.ix_(r, r)] + D, D)
        tout[t] = P
        e = (P - np.eye(12))[r]  # rotation relative du bout et de son nœud
        lien[t] = e.T @ D @ e
    return tout, lien


class ChargeCritique:
    """αcr (EN 1993-1-1, 5.2.1) et formes : plus petits multiplicateurs positifs des efforts normaux N qui font flamber la structure.

    Barres en traction seule : demi-rigidité axiale. Pour une croix, c'est la rigidité d'une seule diagonale tendue ; pour une barre isolée, une valeur prudente."""

    def __init__(self, a: Analytique, traction: set[str] = frozenset()):
        self.a, self.libre = a, ~a.bloque.ravel()
        k = sv._rigidites(a)
        t = np.array([b in traction for b in a.barre_du_troncon], bool)
        k[np.ix_(t, [0, 6], [0, 6])] *= 0.5
        self.P, lien = _elimination(a, k)
        k = self.k = self.P.transpose(0, 2, 1) @ k @ self.P + lien
        K = _ressorts(a, _systeme(a, k))
        K = K + sv._rotations_libres(a, K, np.zeros((1, K.shape[0])), self.libre, [])
        self.K, self.lu = K[self.libre][:, self.libre].tocsc(), []

    def __call__(self, N: np.ndarray, modes: int = 1) -> tuple[np.ndarray, np.ndarray]:
        if (N >= 0).all():
            return np.full(modes, np.inf), np.zeros((modes, len(self.a.noeuds), 6))
        G = _systeme(self.a, self.P.transpose(0, 2, 1) @ _geometrique(self.a, N) @ self.P)
        return _propres(self.a, self.K, -G[self.libre][:, self.libre].tocsc(), modes, self.libre, self.lu)


def charge_critique(a: Analytique, N: np.ndarray, modes: int = 1, traction: set[str] = frozenset()) -> tuple[np.ndarray, np.ndarray]:
    return ChargeCritique(a, traction)(N, modes)


def _propres(a, K, B, modes, libre, garde: list | None = None):
    """Plus petits λ > 0 de K x = λ B x, K définie positive. garde : factorisation de K, réutilisée d'un appel à l'autre."""
    n, m = len(a.noeuds), K.shape[0]
    d = 1 / np.sqrt(K.diagonal())
    D = sp.diags(d)
    K, B = (D @ K @ D).tocsc(), (D @ B @ D).tocsc()
    K, B = (K + K.T) / 2, (B + B.T) / 2
    if m <= 60:
        import scipy.linalg as la

        mu, v = la.eigh(B.toarray(), K.toarray())
        mu, v = mu[::-1][:modes], v[:, ::-1][:, :modes]
    else:
        garde = [] if garde is None else garde
        if not garde:
            K = K.tocsc()
            K.data[np.abs(K.data) < 1e-15] = 0.0  # résidus d'arrondi des liaisons libres : K a une diagonale unité, ils ne portent rien mais relient de fausses inconnues et décuplent la factorisation
            K.eliminate_zeros()
            garde.append(spl.splu(K.tocsc(), permc_spec="MMD_AT_PLUS_A", diag_pivot_thresh=0.0, options={"SymmetricMode": True}))
        lu = garde[0]
        inv = spl.LinearOperator(K.shape, matvec=lu.solve, dtype=float)
        mu, v = spl.eigsh(B, k=min(modes, m - 2), M=K, Minv=inv, which="LA", v0=np.random.default_rng(0).standard_normal(m), tol=1e-9)
        o = np.argsort(-mu)
        mu, v = mu[o], v[:, o]
    lam, forme = np.full(modes, np.inf), np.zeros((modes, 6 * n))
    for i, x in enumerate(mu):
        if x > 1e-12:
            lam[i] = 1 / x
            u = d * v[:, i]
            forme[i, libre] = u
            t = forme[i].reshape(n, 6)[:, :3]
            forme[i] /= max(np.abs(t).max(), 1e-30)
    return lam, forme.reshape(modes, n, 6)


def masses_nodales(a: Analytique, masses_cas: np.ndarray, gravite: float, propre: float = 0.0) -> np.ndarray:
    """Masse de chaque nœud, en t : barres, plus les charges verticales descendantes des cas choisis, divisées par g.

    propre : part du poids propre déjà présente dans ces cas ; la masse des barres n'est comptée qu'une fois."""
    n = len(a.noeuds)
    m = np.zeros(n)
    demi = a.longueur * np.nan_to_num(a.proprietes[:, 5]) / 2 / 1000 * max(0.0, 1 - propre)  # t
    for e in (0, 1):
        np.add.at(m, a.connexion[:, e], demi)
    if a.coques is not None:
        m += a.coques.masses * max(0.0, 1 - propre)
    f = np.tensordot(masses_cas, a.f_noeuds, 1)[:, 2]
    qz = np.einsum("ti,tie->te", a.rotation[:, :, 2], np.tensordot(masses_cas, a.q, 1))
    m += np.maximum(-f, 0) / gravite
    np.add.at(m, a.connexion[:, 0], np.maximum(-(2 * qz[:, 0] + qz[:, 1]) / 6 * a.longueur, 0) / gravite)
    np.add.at(m, a.connexion[:, 1], np.maximum(-(qz[:, 0] + 2 * qz[:, 1]) / 6 * a.longueur, 0) / gravite)
    return m


def modes_propres(a: Analytique, masses_cas: np.ndarray, modes: int, gravite: float, propre: float = 0.0, masses: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Fréquences (Hz), formes et masses modales effectives (part de la masse totale selon X, Y, Z).

    Masses concentrées aux nœuds : barres, plus les charges verticales descendantes des cas choisis, divisées par g ; ou celles de `masses`, en t.
    """
    n, m = len(a.noeuds), masses_nodales(a, masses_cas, gravite, propre) if masses is None else masses
    if not m.any():
        raise DonneesInvalides("Modes propres : aucune masse. Renseignez la masse linéique des profilés ou choisissez des cas de charge.")
    k = sv._rigidites(a)
    sv._condenser(a, k, np.zeros((1, len(a.longueur), 12)))
    libre = ~a.bloque.ravel()
    K = _ressorts(a, _systeme(a, k))
    K = K + sv._rotations_libres(a, K, np.zeros((1, 6 * n)), libre, [])
    M = np.zeros((n, 6))
    M[:, :3] = m[:, None]
    M = M.ravel()
    w2, phi = _propres(a, K[libre][:, libre].tocsc(), sp.diags(M[libre]).tocsc(), modes, libre)
    part = np.zeros((modes, 3))
    for i in range(modes):
        p = phi[i, :, :3]
        g = (m[:, None] * p**2).sum()
        if g > 0:
            part[i] = (m[:, None] * p).sum(axis=0) ** 2 / g / m.sum()
    return np.sqrt(w2) / (2 * np.pi), phi, part


def deplacements_unitaires(a: Analytique, forces: np.ndarray, traction: set[str] = frozenset()) -> np.ndarray:
    """Déplacements (k, n, 6) sous k jeux de forces nodales (k, n, 3) seules, au premier ordre, contreventements en demi-rigidité comme pour αcr."""
    b = Analytique(**{**a.__dict__, "cas": [str(i) for i in range(len(forces))], "f_noeuds": np.concatenate([forces, np.zeros_like(forces)], 2),
                      "q": np.zeros((len(forces), *a.q.shape[1:])), "thermique": np.zeros((len(forces), a.q.shape[1])), "proprietes": a.proprietes.copy()})
    t = np.array([x in traction for x in a.barre_du_troncon], bool)
    b.proprietes[t, 0] *= 0.5
    return sv.resoudre(b).deplacements
