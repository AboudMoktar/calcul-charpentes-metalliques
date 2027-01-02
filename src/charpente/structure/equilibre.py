"""Équilibre statique d'ensemble (EN 1990, 6.4.1(1)a, EQU) : la structure, prise comme un corps rigide posé sur ses appuis, tient-elle par son seul poids ?

Ce contrôle ne lit pas l'analyse : il ne connaît que la géométrie, les charges et les appuis. Pour chaque arête du contour des appuis, il compare les moments qui retiennent et ceux qui renversent.

- Les actions permanentes sont partagées en part stabilisante et part déstabilisante, morceau de charge par morceau de charge : un porte-à-faux renverse, le reste retient (6.4.3.1(4)).
- Une action variable ne compte que si elle renverse. Exploitation : sa seule part défavorable, action libre. Neige, vent, pont roulant : un cas entier à la fois.
- Les cas d'un groupe « un seul à la fois » ne s'ajoutent pas. Les cas déclarés incompatibles sont ici ajoutés quand même : côté sûr.
- Ni l'ancrage, ni l'encastrement en pied ne sont comptés. Un appui est un simple contact. Le poids du béton des massifs définis est donné à part, avec ce qu'il suppose : des ancrages capables de le soulever.

Un résultat défavorable ne condamne donc pas la structure : il dit que ses ancrages et ses massifs sont indispensables, et avec quel moment ils sont sollicités.
Le glissement et le soulèvement d'ensemble sont donnés comme une demande : l'effort horizontal, ce qui reste d'effort vertical, et le frottement qu'il faudrait. Aucune résistance n'est supposée.
Ce module ne vérifie donc ni le sol, ni les ancrages, ni l'interaction entre le sol et la structure : voyez les contrôles des fondations et des pieds de poteau.
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass, field

import numpy as np

from .modele import ModeleStructure

ARTICLE = "EN 1990:2002, 6.4.2(1), (6.7), et tableau A1.2(A)"
CARREAUX = 10  # par côté de panneau
COMPOSITIONS = 20000  # façons de réunir les actions, essayées toutes au glissement
BETON = 25.0  # kN/m³, béton armé (EN 1991-1-1, tableau A.1)


def _rapport(a: float, b: float) -> float:
    return a / b if b > 1e-9 else float("inf") if a > 1e-9 else 0.0


@dataclass
class Arete:
    de: str  # appuis qui la portent
    a: str
    stabilisant: float  # kN.m, valeur de calcul
    renversant: float
    detail: str  # actions retenues et leurs coefficients
    massifs: float = 0.0  # kN.m, ce que le poids des massifs définis ajoute, coefficient compris

    @property
    def taux(self) -> float:
        return _rapport(self.renversant, self.stabilisant)

    @property
    def taux_avec_massifs(self) -> float:
        return _rapport(self.renversant, self.stabilisant + self.massifs)


@dataclass
class Glissement:
    """Demande d'ensemble sous une action dominante. Aucun frottement n'est supposé."""

    cas: str
    H: float  # kN, résultante horizontale de calcul
    V: float  # kN, résultante verticale qui reste, vers le bas positive
    detail: str

    @property
    def frottement(self) -> float:
        return self.H / self.V if self.V > 1e-9 else float("inf")  # soulevée : aucun frottement ne suffit


@dataclass
class Equilibre:
    aretes: list[Arete]
    motif: str = ""  # pourquoi le contrôle n'est pas fait, ou jusqu'où il va
    glissements: list[Glissement] = field(default_factory=list)

    @property
    def pire(self) -> Arete | None:
        return max(self.aretes, key=lambda x: x.taux, default=None)


def _charges(m: ModeleStructure, poids: dict[str, float], plaques: dict[str, float]):
    """Charges réparties (cas, r0, r1, f0, f1) en kN/m sur un segment, et charges ponctuelles (cas, r, F, M). poids : kN/m par barre ; plaques : kN/m² par panneau."""
    from .analytique import axes_locaux
    from .panneaux import axes

    pts = {p.id: np.array(p.xyz, float) for p in m.points}
    barres = {b.id: b for b in m.barres}
    lignes, points = [], []
    bas = np.array([0.0, 0.0, -1.0])
    pp = [c.id for c in m.cas if c.poids_propre]
    for i, p in poids.items():
        b = barres[i]
        lignes += [(c, pts[b.i], pts[b.j], bas * p, bas * p) for c in pp]
    for c in m.charges_effectives:
        b = barres[c.barre]
        A, B = pts[b.i], pts[b.j]
        L = float(np.linalg.norm(B - A))
        u, k = (B - A) / L, "xyz".index(c.direction)
        v = axes_locaux(tuple(A), tuple(B), b.angle)[k] if c.repere == "local" else np.eye(3)[k]
        if c.genre == "ponctuelle":
            points.append((c.cas, A + u * c.a, v * c.q1, np.zeros(3)))
        elif c.genre == "repartie":
            f = float(np.sqrt(max(0.0, 1 - u[k] ** 2))) if c.repere == "projete" else 1.0
            fin = min(L if c.b is None else c.b, L)
            lignes.append((c.cas, A + u * c.a, A + u * fin, v * c.q1 * f, v * (c.q1 if c.q2 is None else c.q2) * f))
    for c in m.charges_points:
        points.append((c.cas, pts[c.point], np.array([c.fx, c.fy, c.fz]), np.array([c.mx, c.my, c.mz])))
    s = (np.arange(CARREAUX) + 0.5) / CARREAUX
    for p in m.panneaux:
        C = np.array([pts[x] for x in p.points])
        n = axes(C)[2]
        ds = [(c, bas * plaques[p.id]) for c in pp]
        for c in m.charges_panneaux:
            if c.panneau == p.id:
                v = n if c.direction == "n" else np.eye(3)["xyz".index(c.direction)]
                ds.append((c.cas, v * c.q * (abs(float(v @ n)) if c.projete else 1.0)))
        for x in s:
            for y in s:
                du, dv = (1 - y) * (C[1] - C[0]) + y * (C[2] - C[3]), (1 - x) * (C[3] - C[0]) + x * (C[2] - C[1])
                r, da = (1 - x) * (1 - y) * C[0] + x * (1 - y) * C[1] + x * y * C[2] + (1 - x) * y * C[3], float(np.linalg.norm(np.cross(du, dv))) / CARREAUX**2
                points += [(c, r, q * da, np.zeros(3)) for c, q in ds]
    return lignes, points


def _contour(m: ModeleStructure) -> tuple[list[tuple[str, str, np.ndarray, np.ndarray]], str]:
    """Arêtes (appui, appui, origine, axe) autour desquelles la structure peut basculer vers l'extérieur."""
    from scipy.spatial import ConvexHull, QhullError

    pts = {p.id: np.array(p.xyz, float) for p in m.points}
    ids = [a.point for a in m.appuis if "dz" in a.bloques or a.ressorts.get("dz")]
    if len(ids) < 2:
        return [], "Moins de deux appuis verticaux : la structure ne tient que par son encastrement."
    X = np.array([pts[i] for i in ids])
    d = X[:, :2] - X[:, :2].mean(axis=0)
    _, sv, V = np.linalg.svd(d, full_matrices=False)
    if sv[0] < 1e-6:
        return [], "Appuis à l'aplomb l'un de l'autre : la structure ne tient que par son encastrement."
    if len(ids) == 2 or sv[1] < 1e-6 * sv[0]:  # appuis alignés : bascule autour des deux bouts seulement
        t = d @ V[0]
        k0, k1 = int(t.argmin()), int(t.argmax())
        u = np.array([*V[0], 0.0])
        e = np.cross([0.0, 0.0, 1.0], u)
        return [(ids[k1], ids[k1], X[k1], e), (ids[k0], ids[k0], X[k0], -e)], "" if m.type_analyse == "plan" else "Appuis alignés : hors de leur ligne, seul leur encastrement tient la structure."
    try:
        h = ConvexHull(X[:, :2]).vertices  # sens direct
    except QhullError:
        return [], "Contour des appuis illisible."
    r = []
    for a, b in zip(h, np.roll(h, -1), strict=True):
        e = X[b] - X[a]
        r.append((ids[a], ids[b], X[a], e / np.linalg.norm(e)))
    return r, ""


def _parts(lignes, points, O, e) -> tuple[np.ndarray, np.ndarray]:
    """Moments de chaque charge autour de l'axe : part qui retient, part qui renverse, positives toutes deux."""
    st, dst = [np.zeros(0)], [np.zeros(0)]
    if lignes:
        r0, r1, f0, f1 = (np.array([x[k] for x in lignes]) for k in (1, 2, 3, 4))
        L, dr, df = np.linalg.norm(r1 - r0, axis=1), r1 - r0, f1 - f0
        # moment par mètre, du second degré en s ∈ [0, 1] ; positif quand il renverse
        c, b, a = np.cross(r0 - O, f0) @ e, (np.cross(r0 - O, df) + np.cross(dr, f0)) @ e, np.cross(dr, df) @ e
        ech = np.abs(a) + np.abs(b) + np.abs(c) + 1e-300
        with np.errstate(divide="ignore", invalid="ignore"):
            D = np.sqrt(np.maximum(0, b * b - 4 * a * c))
            quad = np.abs(a) > 1e-12 * ech
            q = -(b + np.where(b >= 0, D, -D)) / 2
            s1, s2 = np.where(quad, q / a, -c / b), np.where(quad, c / q, 1.0)
        bornes = np.sort(np.stack([np.zeros(len(L)), *(np.clip(np.nan_to_num(s, nan=0.0, posinf=1.0, neginf=0.0), 0, 1) for s in (s1, s2)), np.ones(len(L))]), axis=0)
        P = lambda s: s * (c + s * (b / 2 + s * a / 3))  # noqa: E731
        M = np.diff(np.stack([P(s) for s in bornes]), axis=0) * L
        st.append(np.maximum(-M, 0).sum(axis=0))
        dst.append(np.maximum(M, 0).sum(axis=0))
    if points:
        r, F, C = (np.array([x[k] for x in points]) for k in (1, 2, 3))
        M = (np.cross(r - O, F) + C) @ e
        st.append(np.maximum(-M, 0))
        dst.append(np.maximum(M, 0))
    return np.concatenate(st), np.concatenate(dst)


def controler(m: ModeleStructure, poids: dict[str, float], plaques: dict[str, float] | None = None) -> Equilibre:
    """poids : kN/m de chaque barre ; plaques : kN/m² de chaque panneau. Coefficients de l'annexe nationale du projet, ou recommandés."""
    from .combinaisons import APLOMB, PONT, SEISME, STABILISATION, TOITS, categorie_probable, reglages

    contour, motif = _contour(m)
    if not contour:
        return Equilibre([], motif)
    r = reglages(m)
    tous = [c for c in m.cas if c.nature not in ("Permanente", "Accidentelle") and c.categorie not in (APLOMB, STABILISATION, SEISME)]
    suite = {c.id: [x.id for x in tous if x.avec == c.id] for c in tous}
    var = [c for c in tous if not c.avec]
    seuls = {g.nom for g in m.groupes_charges if g.mode == "un_seul"}
    if sans := [c.id for c in var if categorie_probable(c) not in r.psi] + [c.id for c in tous if c.avec and categorie_probable(c) not in r.psi]:
        return Equilibre([], "Catégorie EN 1990 à choisir pour : " + ", ".join(sans) + ".")
    gsup, ginf = m.annexe.v("gamma_g_sup_equ"), m.annexe.v("gamma_g_inf_equ")
    lignes, points = _charges(m, poids, plaques or {})
    cas = np.array([x[0] for x in (*lignes, *points)])
    masques = {c.id: cas == c.id for c in m.cas}
    f = lambda v: f"{v:g}".replace(".", ",")  # noqa: E731
    aretes = []
    for de, a, O, e in contour:
        st, dst = _parts(lignes, points, O, e)
        G = [c.id for c in m.cas if c.nature == "Permanente"]
        retient, renverse = sum(float(st[masques[c]].sum()) for c in G), sum(float(dst[masques[c]].sum()) for c in G)
        plus = lambda i, dst=dst: sum(float(dst[masques[x]].sum()) for x in suite[i])  # noqa: E731  # cas liés : leur part défavorable
        libres, un = [], {}
        for c in var:
            if c.nature in ("Exploitation", "Autre") and categorie_probable(c) != PONT:
                x = (c.id, float(dst[masques[c.id]].sum()) + plus(c.id), categorie_probable(c))
                if c.groupe in seuls:
                    un[c.groupe] = max(un.get(c.groupe, x), x, key=lambda t: t[1])
                else:
                    libres.append(x)
        libres += un.values()
        net = lambda c, dst=dst, st=st, plus=plus: float((dst - st)[masques[c.id]].sum()) + plus(c.id)  # noqa: E731
        entiers = []
        ponts: dict[str, list] = {}
        for c in var:
            if categorie_probable(c) == PONT:
                ponts.setdefault(c.groupe, []).append(c)  # une position à la fois dans chaque groupe ; deux voies agissent ensemble
        for choix in (*ponts.values(), [c for c in var if c.nature == "Neige"], [c for c in var if c.nature == "Vent"]):
            if pire := max(((net(c), c) for c in choix), key=lambda x: x[0], default=None):
                entiers.append((pire[1].id, pire[0], categorie_probable(pire[1])))
        meilleur = (0.0, "")
        for toits in (False, True):  # l'entretien des toitures ne se cumule ni avec la neige ni avec le vent (EN 1991-1-1, 3.3.2(1))
            pris = [x for x in (*libres, *entiers) if x[1] > 1e-9 and (x in libres or x[2] == PONT if toits else x[2] != TOITS)]
            gq = lambda x: r.gamma_pont if x[2] == PONT else r.gamma_q  # noqa: E731
            exploit = [x for x in pris if x in libres and x[2] != TOITS]
            for tete in [exploit, [x for x in pris if x[2] == TOITS], *([x] for x in pris if x not in libres)]:  # l'exploitation des planchers est une seule action, dominante ou non
                if not tete:
                    continue
                k = [(x[0], gq(x) * (1.0 if x in tete else r.psi[x[2]][0]), x[1]) for x in pris]
                total = sum(g * v for _, g, v in k)
                if total > meilleur[0]:
                    meilleur = (total, " + ".join(f"{f(round(g, 3))} {i}" for i, g, _ in k if g))
        aretes.append(Arete(de, a, ginf * retient, gsup * renverse + meilleur[0], f"{f(ginf)} G stabilisant ; {f(gsup)} G déstabilisant" + (f" + {meilleur[1]}" if meilleur[1] else ""), ginf * _massifs(m, O, e)))
    return Equilibre(aretes, motif, _glissements(m, r, lignes, points, var, suite, gsup, ginf))


def _massifs(m: ModeleStructure, O: np.ndarray, e: np.ndarray) -> float:
    """Moment du poids du béton des fondations définies, chacune au droit de son appui. L'axe reste la ligne des appuis : côté sûr."""
    from .fondations import quantites

    pts = {p.id: np.array(p.xyz, float) for p in m.points}
    n = np.cross([0.0, 0.0, 1.0], e)  # vers l'intérieur
    return sum(max(0.0, float((pts[p] - O) @ n)) * quantites(f)[0] * BETON for f in m.fondations for p in f.points if p in pts)


def _glissements(m, r, lignes, points, var, suite, gsup, ginf) -> list[Glissement]:
    from .combinaisons import PONT, TOITS, categorie_probable

    F: dict[str, list[np.ndarray]] = {}
    for c, r0, r1, f0, f1 in lignes:
        F.setdefault(c, []).append((f0 + f1) / 2 * float(np.linalg.norm(r1 - r0)))
    for c, _, f, _ in points:
        F.setdefault(c, []).append(f)
    S = {c: np.sum(v, axis=0) for c, v in F.items()}
    z = np.zeros(3)
    perm = [v for c in m.cas if c.nature == "Permanente" for v in F.get(c.id, ())]
    G = sum((v * (gsup if v[2] > 0 else ginf) for v in perm), z)
    sortie, cat = [], {c.id: categorie_probable(c) for c in var}
    gq = lambda i: r.gamma_pont if cat[i] == PONT else r.gamma_q  # noqa: E731
    seuls = {g.nom for g in m.groupes_charges if g.mode == "un_seul"}
    climat = lambda i: cat[i] not in (PONT, TOITS) and next(c.nature for c in var if c.id == i) in ("Vent", "Neige")  # noqa: E731

    def lot(c) -> str:
        """Cas qui s'excluent : positions d'un pont, neiges, vents, groupe dont un seul cas agit."""
        return f"pont {c.groupe}" if cat[c.id] == PONT else c.nature if c.nature in ("Vent", "Neige", "Thermique") else f"groupe {c.groupe}" if c.groupe in seuls else f"cas {c.id}"

    total = {c.id: S.get(c.id, z) + sum((S.get(x, z) for x in suite[c.id]), z) for c in var}
    demande = lambda T: (math.hypot(T[0], T[1]) / -T[2] if T[2] < -1e-9 else math.inf, T[2])  # noqa: E731
    for c in var:
        t = total[c.id]
        if math.hypot(t[0], t[1]) < 1e-6 and t[2] <= 1e-6:
            continue  # ne pousse ni ne soulève
        T, det, pris = G + gq(c.id) * t, [f"{ginf:g} G", f"{gq(c.id):g} {c.id}"], {lot(c)}
        ids = [c.id]
        lots: dict[str, list] = {}
        for x in var:
            if lot(x) not in pris and math.hypot(*total[x.id]) > 1e-9:
                lots.setdefault(lot(x), [None]).append(x)
        if math.prod(len(v) for v in lots.values()) <= COMPOSITIONS:  # toutes les compositions ; au-delà, de proche en proche
            k = {x.id: gq(x.id) * r.psi[cat[x.id]][0] for x in var}
            admis = lambda q: not (any(cat[x.id] == TOITS for x in (c, *q)) and any(climat(x.id) for x in (c, *q)))  # noqa: E731
            pire = max(([x for x in q if x] for q in itertools.product(*lots.values()) if admis([x for x in q if x])), key=lambda q: demande(T + sum((k[x.id] * total[x.id] for x in q), z)))
            T = T + sum((k[x.id] * total[x.id] for x in pire), z)
            det += [f"{k[x.id]:g} {x.id}" for x in pire]
            pris |= set(lots)
        while True:  # une autre action qui pousse dans le même sens, ou soulève, l'accompagne à ψ0 ; la plus défavorable d'abord
            choix = [(demande(T + gq(x.id) * r.psi[cat[x.id]][0] * total[x.id]), x) for x in var
                     if lot(x) not in pris and not any(cat[x.id] == TOITS and climat(i) or cat[i] == TOITS and climat(x.id) for i in ids)]  # entretien des toitures : ni avec la neige ni avec le vent
            d, x = max(choix, key=lambda y: y[0], default=((0.0, 0.0), None))
            if x is None or d <= (demande(T)[0] + 1e-9, T[2] + 1e-9):
                break
            k = gq(x.id) * r.psi[cat[x.id]][0]
            T = T + k * total[x.id]
            det.append(f"{k:g} {x.id}")
            pris.add(lot(x))
            ids.append(x.id)
        sortie.append(Glissement(c.id, float(math.hypot(T[0], T[1])), float(-T[2]), " + ".join(det).replace(".", ",")))
    return sorted(sortie, key=lambda x: -x.frottement)
