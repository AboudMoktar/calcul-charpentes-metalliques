"""Les points supposés tenus le sont-ils vraiment ? Flambement d'ensemble des nœuds, et longueur qui en découle.

Une barre vérifiée avec la longueur entre deux nœuds suppose ces nœuds fixes. Deux poteaux liés par une entretoise que rien d'autre ne tient flambent pourtant ensemble. Ici, chaque pièce comprimée n'est plus qu'une bielle :
son effort pousse ses deux points tenus à s'écarter de leur ligne (N/L par unité d'écart), et seule la rigidité élastique de l'ossature s'y oppose. Le flambement propre des barres, entre ces points, n'y est donc pas :
les modes trouvés sont ceux où des points « tenus » se déplacent. Pour un mode α (multiplicateur des charges), et n le plus grand rapport N/Ncr des barres qui y prennent part, chacune entre ses points supposés fixes, l'ossature flambe à un multiplicateur αcr tel que :

    1/αcr ≤ 1/α + n          (Dunkerley : la valeur retenue n'est jamais au-dessus de l'exacte), et Ncr = αcr·N pour chacune de ces barres.

C'est la longueur de flambement d'après le mode d'ensemble que demande l'EN 1993-1-1, 5.2.2(8). Au-delà de α = 10, l'effet est négligé (5.2.1).

Effort retenu : la plus forte compression de chaque barre, toutes combinaisons ELU réunies, comme si elles agissaient ensemble : côté sûr. Les barres tendues n'aident pas. Une barre en traction seule compte pour une demi-rigidité, comme pour αcr. Une barre
à câble ne tient rien.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..domaine.erreurs import ErreurCharpente
from ..domaine.unites import convertir
from .modele import ModeleStructure
from .pieces_continues import Pieces, Troncon
from .resultats import ResultatAnalyse

PART = 0.05  # part du travail de la barre la plus sollicitée par le mode, en dessous de laquelle une barre n'y prend pas part
MODES = 48  # au plus ; au-delà, le dernier α trouvé sert à toutes les barres restantes


@dataclass
class Appel:
    """Ce qu'un mode d'ensemble dit d'une barre dans une direction."""

    alpha: float
    Ncr: float  # αcr·N, en kN, flambement propre des barres compris
    points: tuple[str, str]
    ventre: bool  # le point se déplace par rapport aux bouts de la pièce entière, et non avec l'étage


def compressions(r: ResultatAnalyse, sources: list[str]) -> dict[str, float]:
    """Plus forte compression de chaque barre, kN, sous ces combinaisons."""
    barres = list(r._t)
    t = np.concatenate([r._t[b] for b in barres])
    bornes = np.cumsum([0, *(len(r._t[b]) for b in barres)])[:-1]
    pire = np.zeros(len(t))
    L = r.longueur[t]
    for s in sources:
        p = r._polynomes(s, t)[0]  # N(x), degrés croissants
        for x in (0.0 * L, L / 2, L):
            pire = np.minimum(pire, sum(p[..., k] * x**k for k in range(p.shape[-1])))
    return dict(zip(barres, (-np.minimum.reduceat(pire, bornes)).tolist(), strict=True))


def chercher(m: ModeleStructure, r: ResultatAnalyse, pieces: Pieces, profils: dict, materiaux: dict, sources: list[str]) -> dict[tuple[str, str], Appel] | None:
    """(barre, plan « y » ou « z ») → mode d'ensemble à prendre en compte. None : la rigidité de l'ossature n'a pas pu être employée ; aucun point n'est alors contrôlé."""
    import scipy.sparse as sp
    import scipy.sparse.linalg as spl

    from .analytique import construire
    from .nonlineaire import ChargeCritique

    limite = m.annexe.v("alpha_cr")
    N = compressions(r, sources)
    seuil = 1e-4 * max(N.values(), default=0.0)
    if seuil <= 0:
        return {}
    cordes: dict[tuple, list] = {}  # (point, point, direction) → [effort moyen, [(barre, plan)], chaîne]
    for b in m.barres:
        if N.get(b.id, 0.0) <= seuil or b.cable:
            continue
        pc, R = pieces.chercher(b), pieces._local(b)
        for plan, t, d in (("y", pc.y, R[2]), ("z", pc.z, R[1])):
            if t.libre or m.type_analyse == "plan" and abs(d[1]) > 1e-6:
                continue
            d = d if d[np.abs(d).argmax()] > 0 else -d
            x = cordes.setdefault((*sorted(t.points), *np.round(d, 4).tolist()), [_moyenne(t, N), [], d, t, 0.0])
            x[1].append((b.id, plan))
            E = materiaux[b.materiau]["E"]
            EI = convertir(float(E["valeur"]), E["unite"], "kN/m²") * pieces.raideur(b, d) * 1e-8
            x[4] = max(x[4], x[0] * t.L**2 / (np.pi**2 * EI) if EI > 0 else 0.0)
    if not cordes:
        return {}
    try:
        a = construire(m, profils, materiaux, 1)
        cc = ChargeCritique(a, frozenset(b.id for b in m.barres if b.traction_seule or b.cable))
        n = len(a.noeuds)
        cles = list(cordes)
        pts = {p.id: np.array(p.xyz, float) for p in m.points}
        L = np.array([np.linalg.norm(pts[c[0]] - pts[c[1]]) for c in cles])
        q = np.sqrt(np.array([cordes[c][0] for c in cles]) / L)
        i0, i1 = (np.array([a.noeud_du_point[c[k]] for c in cles]) for k in (0, 1))
        D = np.array([cordes[c][2] for c in cles])
        col = np.repeat(np.arange(len(cles)), 3)
        B = sp.csc_matrix((np.concatenate([(D * q[:, None]).ravel(), -(D * q[:, None]).ravel()]), (np.concatenate([(6 * i1[:, None] + np.arange(3)).ravel(), (6 * i0[:, None] + np.arange(3)).ravel()]), np.concatenate([col, col]))), shape=(6 * n, len(cles)))[cc.libre]
        d = 1 / np.sqrt(cc.K.diagonal())
        K = (sp.diags(d) @ cc.K @ sp.diags(d)).tocsc()
        K.data[np.abs(K.data) < 1e-15] = 0.0
        K.eliminate_zeros()
        lu = spl.splu(K, permc_spec="MMD_AT_PLUS_A", diag_pivot_thresh=0.0, options={"SymmetricMode": True})
        C = (sp.diags(d) @ B).tocsc()
        resoudre = lambda x: lu.solve(np.asarray(C @ x))  # noqa: E731
        k = len(cles)
        if k <= 60:
            mu, V = np.linalg.eigh(C.T @ resoudre(np.eye(k)))
        else:
            op, nb = spl.LinearOperator((k, k), matvec=lambda x: C.T @ resoudre(x), dtype=float), 8
            while True:
                mu, V = spl.eigsh(op, k=min(nb, k - 1), which="LA", v0=np.random.default_rng(0).standard_normal(k), tol=1e-6)
                if mu.min() < 1 / limite or nb >= min(MODES, k - 1):
                    break
                nb *= 2
    except (ErreurCharpente, RuntimeError, np.linalg.LinAlgError, spl.ArpackError):
        return None
    sortie: dict[tuple[str, str], Appel] = {}
    for j in np.argsort(-mu):
        if mu[j] * limite <= 1:
            break
        al, w = 1 / mu[j], V[:, j] ** 2
        u = np.zeros(6 * n)
        u[cc.libre] = d * resoudre(V[:, j])
        u = u.reshape(n, 6)[:, :3]
        avec = np.nonzero(w >= PART * w.max())[0]
        propre = max(cordes[cles[c]][4] for c in avec)
        for c in avec:
            effort, barres, dr, t, _ = cordes[cles[c]]
            ventre = _ventre(pieces, t, dr, u, a, pts)
            for cle in barres:
                if cle not in sortie:  # modes croissants : le premier est le plus sévère
                    sortie[cle] = Appel(float(1 / (1 / al + propre)), float(effort / (1 / al + propre)), t.points, ventre)
    return sortie


def _moyenne(t: Troncon, N: dict[str, float]) -> float:
    """Compression moyenne du tronçon, chaque barre pour sa longueur."""
    l = np.array([min(f, t.fin) - max(d, t.debut) for _, d, f, _ in t.morceaux])  # noqa: E741
    return float(l @ [max(0.0, N.get(i, 0.0)) for i, *_ in t.morceaux] / l.sum()) if len(l) and l.sum() > 0 else 0.0


def _ventre(pieces: Pieces, t: Troncon, d: np.ndarray, u: np.ndarray, a, pts) -> bool:
    """Le mode plie-t-il la pièce entière, de bout en bout, plutôt que d'incliner l'étage ? Écart des points du tronçon à la corde de toute la file de barres alignées, comparé à l'écart entre eux."""
    bouts = pieces.extremites(t)
    if set(bouts) == set(t.points):
        return False
    dep = lambda p: float(u[a.noeud_du_point[p]] @ d)  # noqa: E731
    e0, e1 = bouts
    L = np.linalg.norm(pts[e1] - pts[e0])
    s = [float(np.linalg.norm(pts[p] - pts[e0]) / L) for p in t.points]
    ecarts = [dep(p) - dep(e0) - x * (dep(e1) - dep(e0)) for p, x in zip(t.points, s, strict=True)]
    return abs(ecarts[1] - ecarts[0]) >= 0.5 * abs(dep(t.points[1]) - dep(t.points[0]))
