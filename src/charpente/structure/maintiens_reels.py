"""Les points supposés tenus le sont-ils vraiment ? Flambement d'ensemble des nœuds, et longueur qui en découle.

Une barre vérifiée avec la longueur entre deux nœuds suppose ces nœuds fixes. Deux poteaux liés par une entretoise que rien d'autre ne tient flambent pourtant ensemble. Ici, chaque pièce comprimée n'est plus qu'une bielle :
son effort pousse ses deux points tenus à s'écarter de leur ligne (N/L par unité d'écart), et seule la rigidité élastique de l'ossature s'y oppose. Le flambement propre des barres, entre ces points, n'y est donc pas :
les modes trouvés sont ceux où des points « tenus » se déplacent. Pour un mode α (multiplicateur des charges), chaque barre qui s'y courbe ajoute son propre flambement, entre ses points supposés fixes. Avec U, l'énergie de flexion de chaque barre dans ce mode :

    1/αcr = 1/α + Σ U·(N/Ncr) / Σ U          et Ncr = αcr·N pour chacune des barres qui se déplacent.

Ce n'est pas une borne démontrée : le mode réel diffère de celui des bielles. Prendre le plus grand N/Ncr au lieu de la moyenne en donnerait une (Dunkerley), mais bien plus basse, et des refus à tort. Comparé au αcr exact sur un millier d'ossatures tirées au
hasard, le résultat n'a jamais été au-dessus (VALIDATION_SOLVEUR).

C'est la longueur de flambement d'après le mode d'ensemble que demande l'EN 1993-1-1, 5.2.2(8). Si α, sans le flambement propre des barres, dépasse 10, les points sont dits tenus : c'est le critère des nœuds fixes de 5.2.1, celui de la
formule (5.2), où le flambement des poteaux entre étages n'entre pas non plus.

Chaque combinaison garde son Ncr. Prendre le αcr de l'une avec l'effort normal d'une autre donnerait un Ncr trop grand pour la première.

Deux passes. D'abord la plus forte compression de chaque barre, toutes combinaisons ELU réunies, sans l'aide des barres tendues : si aucun mode n'est sous 10, tout est tenu. Sinon, combinaison par combinaison, avec les efforts de chacune, traction
comprise : la membrure tendue d'une ferme retient le pied de ses âmes. Une barre en traction seule compte pour une demi-rigidité, comme pour αcr.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from ..domaine.erreurs import ErreurCharpente
from ..domaine.qualification import Controle
from ..domaine.unites import convertir
from .modele import ModeleStructure
from .pieces_continues import Pieces, Troncon
from .resultats import ResultatAnalyse

PART = 0.05  # part du travail de la barre la plus sollicitée par le mode, en dessous de laquelle une barre n'y prend pas part
RETENUE = 1e-4  # part de l'énergie de déformation du mode, pour une barre qui le retient. À 1e-3, 4 traverses sur 966 tirées au hasard étaient satisfaites au premier ordre et refusées au second ; à 1e-4, aucune sur 947
BANDE = 50_000_000  # nombres rangés au plus pour une factorisation par bandes, 400 Mo
MODES = 512  # au plus ; au-delà, les barres qu'aucun de ces modes ne touche ne sont pas dites tenues
PENCHEE = 0.9  # cosinus : un défaut d'aplomb couvre les déplacements à 25° au plus de sa direction. À 45°, il serait trop faible de 30 % dans chacun des deux plans de la barre


@dataclass
class Appel:
    """Ce qu'un mode d'ensemble dit d'une barre dans une direction."""

    alpha: float  # αcr de l'ossature, flambement propre des barres du mode compris
    Ncr: float  # αcr·N sous cette combinaison, en kN
    points: tuple[str, str]
    ventre: bool  # le point se déplace par rapport aux bouts de la pièce entière, et non avec l'étage
    source: str  # combinaison


@dataclass
class Fixite:
    """Ce qui est établi des points supposés tenus."""

    appels: dict[tuple[str, str], dict[str, Appel]] = field(default_factory=dict)  # (barre, plan « y » ou « z ») → combinaison → mode d'ensemble le plus sévère
    tenus: set[tuple[str, str]] = field(default_factory=set)  # contrôlés : l'ossature n'a aucun mode sous la limite
    calmes: set[tuple[str, str]] = field(default_factory=set)  # contrôlés : de tels modes existent, mais la barre, peu chargée ou peu déplacée, n'y prend pas part
    manquent: set[tuple[str, str]] = field(default_factory=set)  # non contrôlés : rigidité inexploitable, ou trop de modes
    versent: dict[str, tuple[float, tuple[str, str], str]] = field(default_factory=dict)  # voir deversements
    retiennent: dict[str, dict[str, float]] = field(default_factory=dict)  # barre → combinaison → αcr : sans y flamber, elle retient l'ossature par sa flexion ou son effort normal. Ses efforts grandissent au second ordre


@dataclass
class _Corde:
    """Pièce comprimée entre deux points supposés tenus, dans une direction."""

    troncon: Troncon
    d: np.ndarray
    L: float  # entre les deux points, m
    propre: float  # L²/(π²·EI), 1/kN : N fois cette valeur est N/Ncr entre points fixes
    tourne: tuple[bool, bool]  # bout articulé dans ce plan : la barre ne s'y courbe pas avec le nœud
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
        self.libre, n, k, self.k = cc.libre, len(a.noeuds), len(cordes), cc.k
        i0, i1 = (np.array([a.noeud_du_point[c.troncon.points[q]] for c in cordes]) for q in (0, 1))
        D = np.array([c.d / np.sqrt(c.L) for c in cordes])
        X = a.noeuds[i1] - a.noeuds[i0]
        self.bouts, self.dir, self.L = (i0, i1), D * np.sqrt([[c.L] for c in cordes]), np.array([c.L for c in cordes])
        self.axe = np.cross(X / np.linalg.norm(X, axis=1)[:, None], self.dir)  # rotation d'un nœud autour de cet axe : pente de la barre dans la direction étudiée
        self.EI = np.array([c.troncon.L**2 / c.propre / np.pi**2 if c.propre else 0.0 for c in cordes])
        self.libres = np.array([c.tourne for c in cordes])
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
        self.ordre: tuple[np.ndarray, int] | None = None  # numérotation qui resserre la bande
        self.lu = spl.splu(self.K, permc_spec="MMD_AT_PLUS_A", diag_pivot_thresh=0.0, options={"SymmetricMode": True})

    def modes(self, n: np.ndarray, seuil: float) -> list[tuple[float, np.ndarray, np.ndarray]]:
        """(1/α, travail de chaque corde, déplacements des nœuds) des modes où 1/α > seuil, du plus sévère au moins sévère. n : effort de chaque corde, kN, compression positive. « plein » dit ensuite si tous y sont."""
        import scipy.sparse as sp
        import scipy.sparse.linalg as spl

        G, m = (self.B @ sp.diags(n) @ self.B.T).tocsc(), self.K.shape[0]
        if m <= 60:
            import scipy.linalg as la

            mu, V = la.eigh(G.toarray(), self.K.toarray())
            self.plein = True
        else:
            nb, A = 4, (seuil * self.K - G).tocsc()
            defini = self._defini(A)
            if defini:  # seuil·K - G définie positive : aucun mode au-dessus du seuil
                self.plein = True
                return []
            if defini is None:  # loi d'inertie de Sylvester : cette matrice a autant de pivots négatifs qu'il y a de modes au-dessus du seuil
                try:
                    lu = spl.splu(A, permc_spec="MMD_AT_PLUS_A", diag_pivot_thresh=0.0, options={"SymmetricMode": True})
                    if (lu.perm_r == lu.perm_c).all():
                        nb = int((lu.U.diagonal() < 0).sum())
                        if not nb:
                            self.plein = True
                            return []
                        nb += 1  # un de plus, sous le seuil : il montre que tous y sont
                except RuntimeError:  # pivot nul : la recherche ordinaire décide
                    pass
            inv = spl.LinearOperator((m, m), matvec=self.lu.solve, dtype=float)
            while True:
                mu, V = spl.eigsh(G, k=min(nb, m - 2), M=self.K, Minv=inv, which="LA", v0=np.random.default_rng(0).standard_normal(m), tol=1e-5)
                self.plein = bool(mu.min() <= seuil)
                if self.plein or nb >= min(MODES, m - 2):
                    break
                nb *= 4
        r = []
        for j in np.argsort(-mu):
            if mu[j] <= seuil:
                break
            u = np.zeros(6 * self.n)
            u[self.libre] = self.d * V[:, j]
            r.append((float(mu[j]), np.maximum(n, 0.0) * np.asarray(self.B.T @ V[:, j]) ** 2, u.reshape(self.n, 6)))
        return r

    def _defini(self, A) -> bool | None:
        """Matrice définie positive ? Factorisation de Cholesky par bandes, vingt fois plus rapide qu'une factorisation générale sur un grand bâtiment. None : bande trop large."""
        import scipy.linalg as la
        from scipy.sparse.csgraph import reverse_cuthill_mckee

        if self.ordre is None or self.ordre[1] != A.nnz:
            self.ordre = np.argsort(reverse_cuthill_mckee(A, symmetric_mode=True)), A.nnz
        rang, A = self.ordre[0], A.tocoo()
        i, j = rang[A.row], rang[A.col]
        bas = i >= j
        i, j, v = i[bas], j[bas], A.data[bas]
        h = int((i - j).max(initial=0)) + 1
        if h * A.shape[0] > BANDE:
            return None
        ab = np.zeros((h, A.shape[0]))
        ab[i - j, j] = v
        try:
            la.cholesky_banded(ab, lower=True, overwrite_ab=True, check_finite=False)
        except la.LinAlgError:
            return False
        return True

    def retenue(self, u: np.ndarray) -> np.ndarray:
        """Énergie de déformation de chaque barre du modèle dans un mode."""
        e = u[self.a.connexion].reshape(-1, 12)
        return np.einsum("ti,tij,tj->t", e, self.k, e) / 2

    def courbure(self, u: np.ndarray) -> np.ndarray:
        """Énergie de flexion de chaque corde dans un mode, d'après la rotation de ses bouts par rapport à la ligne qui les joint."""
        psi = ((u[self.bouts[1], :3] - u[self.bouts[0], :3]) * self.dir).sum(1) / self.L
        a, b = ((u[i, 3:] * self.axe).sum(1) - psi for i in self.bouts)
        la, lb = self.libres.T
        a, b = np.where(la, np.where(lb, 0.0, -b / 2), a), np.where(lb, np.where(la, 0.0, -a / 2), b)
        return 2 * self.EI / self.L * (a * a + a * b + b * b)


def chercher(m: ModeleStructure, r: ResultatAnalyse, pieces: Pieces, profils: dict, materiaux: dict, sources: list[str], penchees: tuple[np.ndarray, ...] = (), second: bool = False) -> Fixite:
    """second : l'analyse est au second ordre ; les efforts des barres qui retiennent l'ossature sont alors déjà amplifiés.

    penchees : directions où l'analyse au second ordre porte un défaut d'aplomb. Le balancement des étages y est déjà dans les efforts (5.2.2(7)b) ; seul compte alors le flambement d'une pièce entière entre ses bouts. Dans les autres directions, rien n'a fait pencher l'ossature, et tous les modes comptent."""
    limite = m.annexe.v("alpha_cr")
    noms, N = compressions(r, sources)
    rang = {b: k for k, b in enumerate(noms)}
    plus = N.max(axis=0, initial=0.0)
    seuil = 1e-4 * plus.max(initial=0.0)
    if seuil <= 0:
        return Fixite()
    pts = {p.id: np.array(p.xyz, float) for p in m.points}
    cordes: dict[tuple, _Corde] = {}
    for b in m.barres:
        if b.cable or np.abs(N[:, rang[b.id]]).max() <= seuil:
            continue
        pc, R = pieces.chercher(b), pieces._local(b)
        E = materiaux[b.materiau]["E"]
        for plan, t, d in (("y", pc.y, R[2]), ("z", pc.z, R[1])):
            if m.type_analyse == "plan" and abs(d[1]) > 1e-6:
                continue
            d = d if d[np.abs(d).argmax()] > 0 else -d
            c = cordes.setdefault((*sorted(t.points), *np.round(d, 4).tolist()), _Corde(t, d, float(np.linalg.norm(pts[t.points[1]] - pts[t.points[0]])), 0.0, _articule(pieces, t, "My" if plan == "y" else "Mz")))
            EI = convertir(float(E["valeur"]), E["unite"], "kN/m²") * pieces.raideur(b, d) * 1e-8
            c.propre = max(c.propre, t.L**2 / (np.pi**2 * EI) if EI > 0 else 0.0)
            c.barres.append((b.id, plan))
    liste = list(cordes.values())
    cles = {c for x in liste for c in x.barres}
    if not liste:
        return Fixite()
    P = np.zeros((len(liste), len(noms)))  # part de chaque barre dans l'effort moyen de la corde
    for k, c in enumerate(liste):
        for i, d, f, _ in c.troncon.morceaux:
            P[k, rang[i]] += max(0.0, min(f, c.troncon.fin) - max(d, c.troncon.debut))
    P /= P.sum(1, keepdims=True)
    F = N @ P.T  # (combinaisons, cordes)
    try:
        o = _Ossature(m, liste, profils, materiaux)
        fort = np.maximum(F.max(axis=0), 0.0)
        lus = [(sources[0], fort, o.modes(fort, 1 / limite))]
        plein = o.plein
        dans = [any(abs(float(c.d @ q)) >= PENCHEE for q in penchees) for c in liste]
        compte = lambda c, u: not dans[c] or _ventre(pieces, liste[c], u, o.a, pts)  # noqa: E731
        if plein and not lus[0][2]:
            return Fixite(tenus=cles)
        if (len(sources) > 1 or (F < 0).any()) and any(compte(c, u) for _, w, u in lus[0][2] for c in np.nonzero(w >= PART * w.max())[0]):
            lus, plein = [], True
            for s, n in zip(sources, F, strict=True):
                if n.max() > seuil:
                    lus.append((s, n, o.modes(n, 1 / limite)))
                    plein &= o.plein
            if plein and not any(modes for *_, modes in lus):
                return Fixite(tenus=cles)
    except (ErreurCharpente, RuntimeError, np.linalg.LinAlgError):  # ArpackError en est une
        return Fixite(manquent=cles)
    sortie, bougent, tiennent, p0 = {}, set(), {}, np.array([c.propre for c in liste])
    for s, n, modes in lus:
        for mu, w, u in modes:
            avec = np.nonzero(w >= PART * w.max())[0]
            e = o.courbure(u)
            propre = float((np.maximum(n, 0.0) * p0) @ e / e.sum()) if e.sum() > 0 else max(n[c] * p0[c] for c in avec)
            alpha = 1 / (mu + propre)
            if not second:
                E, siennes = o.retenue(u), {i for c in avec for i, _ in liste[c].barres}
                for i in {o.a.barre_du_troncon[t] for t in np.nonzero(E >= RETENUE * E.max())[0]} - siennes:
                    vus = tiennent.setdefault(i, {})
                    vus[s] = min(float(alpha), vus.get(s, np.inf))
            for c in avec:
                x = liste[c]
                bougent |= set(x.barres)
                if not compte(c, u):
                    continue
                for cle in x.barres:
                    vus = sortie.setdefault(cle, {})
                    if s not in vus or alpha < vus[s].alpha:
                        vus[s] = Appel(float(alpha), float(alpha * n[c]), x.troncon.points, _ventre(pieces, x, u, o.a, pts), s)
    restent = cles - bougent
    return Fixite(sortie, calmes=restent, retiennent=tiennent) if plein else Fixite(sortie, manquent=restent, retiennent=tiennent)


def deversements(m: ModeleStructure, r: ResultatAnalyse, pieces: Pieces, profils: dict, materiaux: dict, sources: list[str]) -> dict[str, tuple[float, tuple[str, str], str]]:
    """Points supposés tenir une poutre fléchie contre le déversement, et que l'ossature laisse se déplacer en travers : deux poutres liées seulement entre elles versent ensemble. Rend barre → (α, points, combinaison).

    Entre deux points supposés tenus, v (déplacement en travers) et θ (rotation autour de l'axe) varient en ligne droite. Le moment y fournit le travail ∫M·v''·θ, soit -Σ Δv·(Mj·θj - Mi·θi)/L, écrit comme la différence de deux carrés : une semelle comprimée,
    l'autre tendue. Un mode sous la limite de 5.2.1 où des points bougent interdit de conclure. Négligés : la raideur de gauchissement, côté sûr ; la hauteur des charges au-dessus de l'axe et l'effort normal, que chercher() juge à part, côté non sûr."""
    import scipy.sparse as sp

    limite = m.annexe.v("alpha_cr")
    h = {b.id: float(profils[b.profil]["h"]["valeur"]) / 1e3 for b in m.barres if not b.cable and profils[b.profil].get("h") and profils[b.profil].get("tw")}
    pts = {p.id: np.array(p.xyz, float) for p in m.points}
    cordes: dict[tuple, _Corde] = {}
    axes: dict[tuple, np.ndarray] = {}  # demi-hauteur, vers la face z > 0
    for b in m.barres:
        if b.cable:
            continue
        pc, R = pieces.chercher(b), pieces._local(b)
        if b.id not in h or m.type_analyse == "plan" and abs(R[1][1]) > 1e-6:
            continue
        t, d = pc.z, R[1]
        d = d if d[np.abs(d).argmax()] > 0 else -d
        cle = (*sorted(t.points), *np.round(d, 4).tolist())
        c = cordes.setdefault(cle, _Corde(t, d, float(np.linalg.norm(pts[t.points[1]] - pts[t.points[0]])), 0.0, (True, True)))
        axes.setdefault(cle, R[2] * h[b.id] / 2)
        c.barres.append((b.id, "z"))
    liste = list(cordes.values())
    if not liste:
        return {}
    ou = np.zeros((len(liste), 2), int), np.zeros((len(liste), 2)), np.zeros((len(liste), 2))  # élément de calcul, abscisse sur lui, sens de l'axe z, à chaque bout
    for q, c in enumerate(liste):
        t = c.troncon
        for bout, x in enumerate((t.debut, t.fin)):
            i, a0, b0, sx = min(t.morceaux, key=lambda z, x=x: max(z[1] - x, x - z[2], 0.0))
            x_ = min(max(x - a0 if sx > 0 else b0 - x, 0.0), b0 - a0)  # abscisse sur cette barre
            tr = np.asarray(r._t[i])
            e = tr[int(np.clip(np.searchsorted(r.debut[tr], x_, "right") - 1, 0, len(tr) - 1))]
            ou[0][q, bout], ou[1][q, bout], ou[2][q, bout] = e, x_ - r.debut[e], t.signes.get(i, (1.0, 1.0))[1]
    puis = ou[1].ravel()[:, None] ** np.arange(4)
    Mb = np.stack([((r._polynomes(s, ou[0].ravel())[4] * puis).sum(1) * ou[2].ravel()).reshape(-1, 2) for s in sources])  # moments aux deux bouts, dans les axes de la barre vérifiée
    M0 = np.abs(Mb).max(axis=2)
    M0[M0 < 1e-3 * M0.max(initial=0.0)] = 0.0
    if not M0.any():
        return {}
    retenues: list[int] = []  # une combinaison dont les moments sont, à 2 % près, ceux d'une autre en moins fort n'apprend rien de plus
    V = Mb.reshape(len(sources), -1)
    for s in np.argsort(-np.abs(V).max(axis=1)):
        if M0[s].any() and not any(np.abs(V[s] - np.clip(V[s] @ V[q] / (V[q] @ V[q]), 0, 1) * V[q]).max() <= 0.02 * np.abs(V[q]).max() for q in retenues):
            retenues.append(int(s))
    sortie: dict = {}
    try:
        o = _Ossature(m, liste, profils, materiaux)
        vers = np.array([np.cross(axes[c], x.d) / np.sqrt(x.L) for c, x in cordes.items()])
        H = np.array([2 * np.linalg.norm(axes[c]) for c in cordes])
        col = np.tile(np.repeat(np.arange(len(liste)), 3), 2)
        lig = np.concatenate([(6 * o.bouts[b][:, None] + 3 + np.arange(3)).ravel() for b in (1, 0)])
        E, B0 = sp.diags(o.d), o.B
        for s in retenues:
            m0 = M0[s]
            g = Mb[s] / np.where(m0 > 0, m0, 1.0)[:, None]
            T = (E @ sp.csr_matrix((np.concatenate([(vers * g[:, 1:]).ravel(), -(vers * g[:, :1]).ravel()]), (lig, col)), shape=(6 * o.n, len(liste)))[o.libre]).tocsc()
            o.B = sp.hstack([B0 + T, B0 - T]).tocsc()
            tout = np.concatenate([m0 / H, -m0 / H])
            for mu, _, u in o.modes(tout, 1 / limite):
                w = (tout * np.asarray(o.B.T @ (u.ravel()[o.libre] / o.d)) ** 2).reshape(2, -1).sum(0)
                for k in np.nonzero((m0 > 0) & (w >= PART * w.max()))[0]:
                    for i, _plan in liste[k].barres:
                        if i not in sortie or 1 / mu < sortie[i][0]:
                            sortie[i] = (float(1 / mu), liste[k].troncon.points, sources[s])
    except (ErreurCharpente, RuntimeError, np.linalg.LinAlgError):
        return {i: (0.0, pieces.chercher(pieces._par_id[i]).z.points, sources[0]) for i in h}
    return sortie


def premier_ordre_insuffisant(m: ModeleStructure, r: ResultatAnalyse, profils: dict, materiaux: dict) -> dict[str, tuple[float, str]]:
    """Barre → (αcr, combinaison), pour les barres dont les efforts grandissent au second ordre parce que l'ossature flambe d'ensemble sous la limite de 5.2.1. Vide si l'analyse est déjà au second ordre. Sert aux assemblages et aux fondations."""
    if r.complements.get("second_ordre"):
        return {}
    f = chercher(m, r, Pieces(m, r, profils), profils, materiaux, r.sources("ELU"))
    sortie: dict[str, tuple[float, str]] = {}
    for b, q in [*f.retiennent.items(), *((b, {s: x.alpha for s, x in v.items()}) for (b, _), v in f.appels.items())]:
        sortie[b] = min(sortie.get(b, (np.inf, "")), min((x, s) for s, x in q.items()))
    return sortie


def controle_second_ordre(alpha: float, source: str) -> Controle:
    """Pour un assemblage ou une fondation : ses efforts viennent d'un premier ordre que l'ossature n'admet pas."""
    return Controle("second_ordre", "Efforts du premier ordre", "EN 1993-1-1, 5.2.1", None, source=source, motif=f"l'ossature flambe d'ensemble vers {alpha:.2f} fois les charges ELU sous {source} (moins de 10)".replace(".", ",", 1)
                    + " : les efforts transmis ici grandissent au second ordre et ne sont pas connus. Écran Structure, options d'analyse : cochez « Second ordre », avec un défaut d'aplomb")


def _articule(pieces: Pieces, t: Troncon, moment: str) -> tuple[bool, bool]:
    r = []
    for n, (i, *_) in zip(t.points, (t.morceaux[0], t.morceaux[-1]), strict=True):
        b = pieces._par_id[i]
        r.append(moment in (b.relache_i if b.i == n else b.relache_j if b.j == n else ()))
    return tuple(r)


def _ventre(pieces: Pieces, c: _Corde, u: np.ndarray, a, pts) -> bool:
    """Le mode plie-t-il la pièce entière, de bout en bout, plutôt que d'incliner l'étage ? Écart des points du tronçon à la corde de toute la file de barres alignées, comparé à l'écart entre eux."""
    t, bouts = c.troncon, pieces.extremites(c.troncon)
    if set(bouts) == set(t.points):
        return False
    dep = lambda p: float(u[a.noeud_du_point[p], :3] @ c.d)  # noqa: E731
    e0, e1 = bouts
    L = np.linalg.norm(pts[e1] - pts[e0])
    x = [float(np.linalg.norm(pts[p] - pts[e0]) / L) for p in t.points]
    ecarts = [dep(p) - dep(e0) - v * (dep(e1) - dep(e0)) for p, v in zip(t.points, x, strict=True)]
    return abs(ecarts[1] - ecarts[0]) >= 0.5 * abs(dep(t.points[1]) - dep(t.points[0]))
