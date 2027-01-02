"""Les points supposés tenus le sont-ils vraiment ? Flambement d'ensemble des nœuds, et longueur qui en découle.

Une barre vérifiée avec la longueur entre deux nœuds suppose ces nœuds fixes. Deux poteaux liés par une entretoise que rien d'autre ne tient flambent pourtant ensemble. Ici, chaque pièce comprimée n'est plus qu'une bielle :
son effort pousse ses deux points tenus à s'écarter de leur ligne (N/L par unité d'écart), et seule la rigidité élastique de l'ossature s'y oppose. Le flambement propre des barres, entre ces points, n'y est donc pas :
les modes trouvés sont ceux où des points « tenus » se déplacent. Pour un mode α (multiplicateur des charges), et n le plus grand rapport N/Ncr des barres qui y prennent part, chacune entre ses points supposés fixes, l'ossature flambe à un multiplicateur αcr tel que :

    1/αcr ≤ 1/α + n          (Dunkerley : la valeur retenue n'est jamais au-dessus de l'exacte), et Ncr = αcr·N pour chacune de ces barres.

C'est la longueur de flambement d'après le mode d'ensemble que demande l'EN 1993-1-1, 5.2.2(8). Au-delà de α = 10, l'effet est négligé (5.2.1).

Deux passes. D'abord la plus forte compression de chaque barre, toutes combinaisons ELU réunies, sans l'aide des barres tendues : si aucun mode n'est sous 10, tout est tenu. Sinon, combinaison par combinaison, avec les efforts de chacune, traction
comprise : la membrure tendue d'une ferme retient le pied de ses âmes. La plus petite valeur d'αcr sert alors à la barre, avec sa plus forte compression. Une barre en traction seule compte pour une demi-rigidité, comme pour αcr.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from ..domaine.erreurs import ErreurCharpente
from ..domaine.unites import convertir
from .modele import ModeleStructure
from .pieces_continues import Pieces, Troncon
from .resultats import ResultatAnalyse

PART = 0.05  # part du travail de la barre la plus sollicitée par le mode, en dessous de laquelle une barre n'y prend pas part
MODES = 64  # au plus


@dataclass
class Appel:
    """Ce qu'un mode d'ensemble dit d'une barre dans une direction."""

    alpha: float  # αcr de l'ossature, flambement propre des barres du mode compris
    Ncr: float  # αcr·N, en kN
    points: tuple[str, str]
    ventre: bool  # le point se déplace par rapport aux bouts de la pièce entière, et non avec l'étage
    source: str  # combinaison ; vide : toutes ensemble


@dataclass
class _Corde:
    """Pièce comprimée entre deux points supposés tenus, dans une direction."""

    troncon: Troncon
    d: np.ndarray
    L: float  # entre les deux points, m
    propre: float  # L²/(π²·EI), 1/kN : N fois cette valeur est N/Ncr entre points fixes
    barres: list[tuple[str, str]] = field(default_factory=list)


def compressions(r: ResultatAnalyse, sources: list[str]) -> tuple[list[str], np.ndarray]:
    """(barres, effort normal moyen de chacune sous chaque combinaison (combinaisons, barres), kN, compression positive)."""
    barres = list(r._t)
    t = np.concatenate([r._t[b] for b in barres])
    bornes = np.cumsum([0, *(len(r._t[b]) for b in barres)])[:-1]
    L = r.longueur[t]
    total = np.add.reduceat(L, bornes)
    N = np.zeros((len(sources), len(barres)))
    for k, s in enumerate(sources):
        p = r._polynomes(s, t)[0]  # N(x), degrés croissants
        N[k] = -np.add.reduceat(sum(p[:, i] * L ** (i + 1) / (i + 1) for i in range(p.shape[1])), bornes) / total
    return barres, N


class _Ossature:
    """Rigidité élastique de l'ossature, et cordes des pièces comprimées."""

    def __init__(self, m: ModeleStructure, cordes: list[_Corde], profils: dict, materiaux: dict):
        import scipy.sparse as sp
        import scipy.sparse.linalg as spl

        from .analytique import construire
        from .nonlineaire import ChargeCritique

        self.a = a = construire(m, profils, materiaux, 1)
        cc = ChargeCritique(a, frozenset(b.id for b in m.barres if b.traction_seule or b.cable))
        self.libre, n, k = cc.libre, len(a.noeuds), len(cordes)
        i0, i1 = (np.array([a.noeud_du_point[c.troncon.points[q]] for c in cordes]) for q in (0, 1))
        D = np.array([c.d / np.sqrt(c.L) for c in cordes])
        col = np.tile(np.repeat(np.arange(k), 3), 2)
        lig = np.concatenate([(6 * i[:, None] + np.arange(3)).ravel() for i in (i1, i0)])
        B = sp.csr_matrix((np.concatenate([D.ravel(), -D.ravel()]), (lig, col)), shape=(6 * n, k))[self.libre]
        self.d = 1 / np.sqrt(cc.K.diagonal())
        E = sp.diags(self.d)
        K = (E @ cc.K @ E).tocsc()
        K = (K + K.T) / 2
        K.data[np.abs(K.data) < 1e-15] = 0.0
        K.eliminate_zeros()
        self.K, self.B, self.n = K.tocsc(), (E @ B).tocsc(), n
        self.lu = spl.splu(self.K, permc_spec="MMD_AT_PLUS_A", diag_pivot_thresh=0.0, options={"SymmetricMode": True})

    def modes(self, n: np.ndarray, seuil: float) -> list[tuple[float, np.ndarray, np.ndarray]]:
        """(1/α, travail de chaque corde, déplacements des nœuds) des modes où 1/α > seuil, du plus sévère au moins sévère. n : effort de chaque corde, kN, compression positive."""
        import scipy.sparse as sp
        import scipy.sparse.linalg as spl

        G, m = (self.B @ sp.diags(n) @ self.B.T).tocsc(), self.K.shape[0]
        if m <= 60:
            import scipy.linalg as la

            mu, V = la.eigh(G.toarray(), self.K.toarray())
        else:
            inv, nb = spl.LinearOperator((m, m), matvec=self.lu.solve, dtype=float), 4
            while True:
                mu, V = spl.eigsh(G, k=min(nb, m - 2), M=self.K, Minv=inv, which="LA", v0=np.random.default_rng(0).standard_normal(m), tol=1e-5)
                if mu.min() <= seuil or nb >= min(MODES, m - 2):
                    break
                nb *= 2
        r = []
        for j in np.argsort(-mu):
            if mu[j] <= seuil:
                break
            u = np.zeros(6 * self.n)
            u[self.libre] = self.d * V[:, j]
            r.append((float(mu[j]), np.maximum(n, 0.0) * np.asarray(self.B.T @ V[:, j]) ** 2, u.reshape(self.n, 6)[:, :3]))
        return r


def chercher(m: ModeleStructure, r: ResultatAnalyse, pieces: Pieces, profils: dict, materiaux: dict, sources: list[str], dans_analyse: bool = False) -> dict[tuple[str, str], Appel] | None:
    """(barre, plan « y » ou « z ») → mode d'ensemble à prendre en compte. None : la rigidité de l'ossature n'a pas pu être employée ; aucun point n'est alors contrôlé.

    dans_analyse : le balancement des étages est déjà dans les efforts (second ordre avec défaut d'aplomb) ; seul compte le flambement d'une pièce entière entre ses bouts."""
    limite = m.annexe.v("alpha_cr")
    noms, N = compressions(r, sources)
    rang = {b: k for k, b in enumerate(noms)}
    plus = N.max(axis=0, initial=0.0)
    seuil = 1e-4 * plus.max(initial=0.0)
    if seuil <= 0:
        return {}
    pts = {p.id: np.array(p.xyz, float) for p in m.points}
    cordes: dict[tuple, _Corde] = {}
    for b in m.barres:
        if b.cable or np.abs(N[:, rang[b.id]]).max() <= seuil:
            continue
        pc, R = pieces.chercher(b), pieces._local(b)
        E = materiaux[b.materiau]["E"]
        for plan, t, d in (("y", pc.y, R[2]), ("z", pc.z, R[1])):
            if t.libre or m.type_analyse == "plan" and abs(d[1]) > 1e-6:
                continue
            d = d if d[np.abs(d).argmax()] > 0 else -d
            c = cordes.setdefault((*sorted(t.points), *np.round(d, 4).tolist()), _Corde(t, d, float(np.linalg.norm(pts[t.points[1]] - pts[t.points[0]])), 0.0))
            EI = convertir(float(E["valeur"]), E["unite"], "kN/m²") * pieces.raideur(b, d) * 1e-8
            c.propre = max(c.propre, t.L**2 / (np.pi**2 * EI) if EI > 0 else 0.0)
            c.barres.append((b.id, plan))
    liste = list(cordes.values())
    if not liste:
        return {}
    P = np.zeros((len(liste), len(noms)))  # part de chaque barre dans l'effort moyen de la corde
    for k, c in enumerate(liste):
        for i, d, f, _ in c.troncon.morceaux:
            P[k, rang[i]] += max(0.0, min(f, c.troncon.fin) - max(d, c.troncon.debut))
    P /= P.sum(1, keepdims=True)
    F = N @ P.T  # (combinaisons, cordes)
    try:
        o = _Ossature(m, liste, profils, materiaux)
        fort = np.maximum(F.max(axis=0), 0.0)
        lus = [(s, n, o.modes(n, 1 / limite)) for s, n in [("", fort)]]
        touche = lambda modes: any(not dans_analyse or _ventre(pieces, liste[c], u, o.a, pts) for _, w, u in modes for c in np.nonzero(w >= PART * w.max())[0])  # noqa: E731
        if not touche(lus[0][2]):
            return {}
        if len(sources) > 1 or (F < 0).any():
            lus = [(s, n, o.modes(n, 1 / limite)) for s, n in zip(sources, F, strict=True) if n.max() > seuil]
    except (ErreurCharpente, RuntimeError, np.linalg.LinAlgError):  # ArpackError en est une
        return None
    sortie: dict[tuple[str, str], Appel] = {}
    for s, n, modes in lus:
        for mu, w, u in modes:
            avec = np.nonzero(w >= PART * w.max())[0]
            alpha = 1 / (mu + max(n[c] * liste[c].propre for c in avec))
            for c in avec:
                x = liste[c]
                for cle in x.barres:
                    if cle not in sortie or alpha < sortie[cle].alpha:
                        sortie[cle] = Appel(float(alpha), float(alpha * fort[c]), x.troncon.points, _ventre(pieces, x, u, o.a, pts), s)
    return sortie


def _ventre(pieces: Pieces, c: _Corde, u: np.ndarray, a, pts) -> bool:
    """Le mode plie-t-il la pièce entière, de bout en bout, plutôt que d'incliner l'étage ? Écart des points du tronçon à la corde de toute la file de barres alignées, comparé à l'écart entre eux."""
    t, bouts = c.troncon, pieces.extremites(c.troncon)
    if set(bouts) == set(t.points):
        return False
    dep = lambda p: float(u[a.noeud_du_point[p]] @ c.d)  # noqa: E731
    e0, e1 = bouts
    L = np.linalg.norm(pts[e1] - pts[e0])
    x = [float(np.linalg.norm(pts[p] - pts[e0]) / L) for p in t.points]
    ecarts = [dep(p) - dep(e0) - v * (dep(e1) - dep(e0)) for p, v in zip(t.points, x, strict=True)]
    return abs(ecarts[1] - ecarts[0]) >= 0.5 * abs(dep(t.points[1]) - dep(t.points[0]))
