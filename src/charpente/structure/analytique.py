"""Modèle analytique : nœuds et tronçons déduits du modèle physique, avec la correspondance dans les deux sens.

Le modèle physique n'est jamais modifié. Une barre est découpée à chaque point qu'elle traverse et à chaque début, fin ou
position de charge, ce qui rend les efforts exacts entre deux nœuds.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from ..domaine.erreurs import DonneesInvalides, ErreurUnite
from ..domaine.unites import convertir
from .modele import DDL, RELACHEMENTS, Barre, ModeleStructure

TOLERANCE = 1e-3  # m : en dessous, un point est considéré comme posé sur la barre
PRESQUE = 0.05  # m : entre les deux, un raccord manqué est probable et signalé


@dataclass
class Constat:
    gravite: str  # "bloquant" | "avertissement"
    texte: str
    objet: tuple[str, str] | None = None  # ("barre", "B1") pour le montrer à l'écran


@dataclass
class Section:
    """Valeurs en m et kN, converties depuis les catalogues. NaN : non fournie."""

    nom: str
    A: float
    Iy: float
    Iz: float
    It: float
    masse: float  # kg/m


@dataclass
class Matiere:
    nom: str
    E: float  # kN/m²
    G: float


@dataclass
class Analytique:
    noeuds: np.ndarray  # (n, 3)
    noeud_du_point: dict[str, int]
    points: list[str]  # nom affiché de chaque nœud : point, ou « B1 à 2,50 m »
    connexion: np.ndarray  # (t, 2)
    barre_du_troncon: list[str]
    debut: np.ndarray  # (t,) abscisse de début sur la barre
    longueur: np.ndarray
    rotation: np.ndarray  # (t, 3, 3) lignes = axes locaux x, y, z
    proprietes: np.ndarray  # (t, 6) EA, EIy, EIz, GIt, A, masse
    relache: np.ndarray  # (t, 12) bool
    bloque: np.ndarray  # (n, 6) bool
    cas: list[str]
    f_noeuds: np.ndarray  # (cas, n, 6)
    q: np.ndarray  # (cas, t, 3, 2) charge répartie locale au début et à la fin du tronçon
    troncons: dict[str, list[int]] = field(default_factory=dict)


def axes_locaux(a, b, angle: float) -> np.ndarray:
    """x : de l'origine vers l'extrémité. z : vers le haut (barre verticale : vers -X global). y = z × x.

    La section est posée âme verticale : l'inertie forte Iy travaille dans le plan x-z. `angle` la fait tourner autour de x.
    """
    x = np.asarray(b, float) - np.asarray(a, float)
    x /= np.linalg.norm(x)
    haut = np.array([0.0, 0.0, 1.0])
    if abs(x[2]) > 1 - 1e-9:
        haut = np.array([-1.0, 0.0, 0.0]) * np.sign(x[2])
    y = np.cross(haut, x)
    y /= np.linalg.norm(y)
    z = np.cross(x, y)
    if angle:
        c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
        y, z = c * y + s * z, -s * y + c * z
    return np.array([x, y, z])


def lire_section(nom: str, car: dict) -> Section:
    def v(code, unite):
        c = car.get(code)
        return convertir(float(c["valeur"]), c["unite"], unite) if c else math.nan

    return Section(nom, v("A", "m²"), v("Iy", "m⁴"), v("Iz", "m⁴"), v("It", "m⁴"), v("masse", "kg/m"))


def lire_matiere(nom: str, car: dict) -> Matiere:
    def v(code, unite):
        c = car.get(code)
        return convertir(float(c["valeur"]), c["unite"], unite) if c else math.nan

    e, g, nu = v("E", "kN/m²"), v("G", "kN/m²"), v("nu", "-")
    if math.isnan(g) and not math.isnan(e) and not math.isnan(nu):
        g = e / (2 * (1 + nu))  # matériau isotrope
    return Matiere(nom, e, g)


def _manques(m: ModeleStructure, b: Barre, s: Section | None, mat: Matiere | None, poids: bool) -> list[str]:
    if s is None or mat is None:
        return [x for x, y in (("profilé", s), ("matériau", mat)) if y is None]
    besoin = {"A": s.A, "E": mat.E}
    if m.type_analyse == "espace":
        besoin |= {"Iy": s.Iy, "Iz": s.Iz, "It": s.It, "G (ou nu)": mat.G}
    elif round(b.angle) % 180 == 90:
        besoin["Iz"] = s.Iz
    else:
        besoin["Iy"] = s.Iy
    if poids:
        besoin["masse"] = s.masse
    return [f"{k} de {s.nom if k not in ('E', 'G (ou nu)') else mat.nom}" for k, v in besoin.items() if not v > 0]


def controler(m: ModeleStructure, sections: dict[str, dict], materiaux: dict[str, dict]) -> list[Constat]:
    """Tout ce qui empêche ou fragilise l'analyse, avant de la lancer."""
    c: list[Constat] = []
    bloquer = lambda t, o=None: c.append(Constat("bloquant", t, o))  # noqa: E731
    avertir = lambda t, o=None: c.append(Constat("avertissement", t, o))  # noqa: E731
    for liste, quoi in ((m.points, "point"), (m.barres, "barre"), (m.cas, "cas de charge"), (m.combinaisons, "combinaison")):
        ids = [x.id for x in liste]
        for d in sorted({i for i in ids if ids.count(i) > 1}) if len(set(ids)) != len(ids) else []:
            bloquer(f"Identifiant de {quoi} en double : {d}.")
    if not m.barres:
        bloquer("Le modèle ne contient aucune barre.")
    if not m.appuis:
        bloquer("Aucun appui : la structure n'est tenue par rien.")
    pts = {p.id: p for p in m.points}
    # -- points
    cases: dict[tuple, list[str]] = {}
    for p in m.points:
        k = tuple(math.floor(v / TOLERANCE + 0.5) for v in p.xyz)
        for d in np.ndindex(3, 3, 3):
            for q in cases.get((k[0] + d[0] - 1, k[1] + d[1] - 1, k[2] + d[2] - 1), []):
                if math.dist(pts[q].xyz, p.xyz) < TOLERANCE:
                    bloquer(f"Points confondus : {q} et {p.id}. Gardez-en un seul, sinon leurs barres ne sont pas reliées.", ("point", p.id))
        cases.setdefault(k, []).append(p.id)
    # -- barres
    saines, vues = [], {}
    longueurs: dict[str, float] = {}
    manques: dict[tuple, list[str]] = {}
    poids = any(x.poids_propre for x in m.cas)
    for b in m.barres:
        o = ("barre", b.id)
        if b.i not in pts or b.j not in pts:
            bloquer(f"{b.id} : point d'extrémité inexistant.", o)
            continue
        longueurs[b.id] = math.dist(pts[b.i].xyz, pts[b.j].xyz)
        if b.i == b.j or longueurs[b.id] < TOLERANCE:
            bloquer(f"{b.id} : longueur nulle.", o)
            continue
        k = frozenset((b.i, b.j))
        if k in vues:
            bloquer(f"{b.id} et {vues[k]} sont superposées.", o)
        vues[k] = b.id
        saines.append(b)
        cle = (b.profil, b.materiau, round(b.angle) % 180)
        if cle not in manques:
            try:
                s = lire_section(b.profil, sections[b.profil]) if b.profil in sections else None
                mat = lire_matiere(b.materiau, materiaux[b.materiau]) if b.materiau in materiaux else None
                manques[cle] = _manques(m, b, s, mat, poids)
            except ErreurUnite as e:
                manques[cle] = [str(e)]
        man = manques[cle]
        if man:
            bloquer(f"{b.id} : donnée manquante : {', '.join(man)}.", o)
        if m.type_analyse == "plan" and round(b.angle) % 90 != 0:
            bloquer(f"{b.id} : une section inclinée sort du plan, choisissez l'analyse dans l'espace.", o)
    if m.type_analyse == "plan" and len({round(p.y, 6) for p in m.points}) > 1:
        bloquer("Analyse plane : tous les points doivent avoir la même coordonnée Y. Choisissez l'analyse dans l'espace.")
    if m.type_analyse == "plan" and (any(x.fy or x.mx or x.mz for x in m.charges_points) or any(
            (x.repere != "local" and x.direction == "y") if x.genre != "moment" else x.direction != "y" for x in m.charges_barres)):
        bloquer("Analyse plane : une charge agit hors du plan XZ.")
    _raccords(m, saines, pts, avertir)
    # -- appuis
    for a in m.appuis:
        if a.point not in pts:
            bloquer(f"Appui sur un point inexistant : {a.point}.")
    if len({a.point for a in m.appuis}) != len(m.appuis):
        bloquer("Un point porte deux appuis.")
    _continuite(m, saines, pts, bloquer, avertir)
    # -- charges
    cas, noms_b, ids_sains = {x.id for x in m.cas}, {b.id for b in m.barres}, {b.id for b in saines}
    for x in m.charges_points:
        if x.cas not in cas or x.point not in pts:
            bloquer(f"Charge sur un point ou un cas inexistant ({x.point}, {x.cas}).")
    for x in m.charges_barres:
        if x.cas not in cas or x.barre not in noms_b:
            bloquer(f"Charge sur une barre ou un cas inexistant ({x.barre}, {x.cas}).")
        elif x.barre in ids_sains:
            lg = longueurs[x.barre]
            if x.a > lg + TOLERANCE or (x.b is not None and x.b > lg + TOLERANCE):
                bloquer(f"Charge hors de la barre {x.barre}, longue de {lg:.3f} m.", ("barre", x.barre))
    if not m.cas:
        bloquer("Aucun cas de charge.")
    charges = {x.cas for x in m.charges_points} | {x.cas for x in m.charges_barres} | {x.id for x in m.cas if x.poids_propre}
    for x in m.cas:
        if x.id not in charges:
            avertir(f"Le cas {x.id} ne contient aucune charge.")
    for x in m.combinaisons:
        inconnus = sorted(set(x.facteurs) - cas)
        if inconnus:
            bloquer(f"La combinaison {x.id} cite des cas inexistants : {', '.join(inconnus)}.")
    if not m.combinaisons:
        avertir("Aucune combinaison : seuls les cas de charge seront disponibles, sans enveloppe ELU ni ELS.")
    return c


def _raccords(m, barres, pts, avertir):
    """Points posés près d'une barre sans la toucher : raccord probablement manqué."""
    if len(barres) * len(pts) > 4_000_000:
        avertir("Structure trop grande pour rechercher les raccords manqués : contrôlez-les à l'écran.")
        return
    if not barres:
        return
    P, noms = np.array([p.xyz for p in pts.values()]), list(pts)
    for b in barres:
        a, d = np.array(pts[b.i].xyz), np.array(pts[b.j].xyz) - np.array(pts[b.i].xyz)
        lg = np.linalg.norm(d)
        u = d / lg
        t = (P - a) @ u
        proches = np.nonzero((t > -PRESQUE) & (t < lg + PRESQUE))[0]
        ecarts = np.linalg.norm(P[proches] - a - t[proches, None] * u, axis=1)
        for k, ecart in zip(proches, ecarts, strict=True):
            if TOLERANCE <= ecart < PRESQUE and noms[k] not in (b.i, b.j):
                avertir(f"{noms[k]} passe à {ecart * 1000:.0f} mm de {b.id} sans y être relié.", ("point", noms[k]))


def _continuite(m, barres, pts, bloquer, avertir):
    """Parties séparées et sans appui, points isolés."""
    parent = {p: p for p in pts}

    def racine(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    utiles, nuage = set(), _Nuage(pts)
    for b in barres:
        chemin = [p for _, p in nuage.sur(b)]
        utiles.update(chemin)
        for a, z in zip(chemin, chemin[1:], strict=False):
            parent[racine(a)] = racine(z)
    for p in pts:
        if p not in utiles:
            avertir(f"Le point {p} n'est relié à aucune barre.", ("point", p))
    for a in m.appuis:
        if a.point in pts and a.point not in utiles:
            avertir(f"L'appui en {a.point} ne tient aucune barre.", ("point", a.point))
    tenues = {racine(a.point) for a in m.appuis if a.point in utiles}
    libres: dict[str, list[str]] = {}
    for b in barres:
        r = racine(b.i)
        if r not in tenues:
            libres.setdefault(r, []).append(b.id)
    for ids in libres.values():
        bloquer("Partie sans aucun appui : " + ", ".join(ids[:8]) + ("…" if len(ids) > 8 else "") + ".", ("barre", ids[0]))


class _Nuage:
    """Points du modèle, préparés une fois pour toutes les barres."""

    def __init__(self, pts: dict):
        self.pts, self.noms = pts, list(pts)
        self.P = np.array([p.xyz for p in pts.values()], float).reshape(-1, 3)

    def sur(self, b: Barre) -> list[tuple[float, str]]:
        """Points posés sur la barre, extrémités comprises, triés par abscisse."""
        a = np.array(self.pts[b.i].xyz)
        d = np.array(self.pts[b.j].xyz) - a
        lg = float(np.linalg.norm(d))
        u = d / lg
        r = self.P - a
        t = r @ u
        k = np.nonzero((t > TOLERANCE) & (t < lg - TOLERANCE))[0]
        k = k[np.linalg.norm(r[k] - t[k, None] * u, axis=1) < TOLERANCE]
        milieu = sorted((float(t[i]), self.noms[i]) for i in k if self.noms[i] not in (b.i, b.j))
        return [(0.0, b.i), *milieu, (lg, b.j)]


def construire(m: ModeleStructure, sections: dict[str, dict], materiaux: dict[str, dict]) -> Analytique:
    bloquants = [c.texte for c in controler(m, sections, materiaux) if c.gravite == "bloquant"]
    if bloquants:
        raise DonneesInvalides(bloquants)
    pts = {p.id: p for p in m.points}
    noeuds, noms, de_point = [], [], {}

    def noeud_point(p):
        if p not in de_point:
            de_point[p] = len(noeuds)
            noeuds.append(pts[p].xyz)
            noms.append(p)
        return de_point[p]

    par_barre: dict[str, list] = {}
    for ch in m.charges_barres:
        par_barre.setdefault(ch.barre, []).append(ch)
    icas = {c.id: k for k, c in enumerate(m.cas)}
    conn, nom_b, debut, lgs, rot, prop, rel = [], [], [], [], [], [], []
    q_troncons: list[dict[int, np.ndarray]] = []
    f_sup: list[tuple[int, int, np.ndarray]] = []
    troncons: dict[str, list[int]] = {}
    nuage = _Nuage(pts)
    lu_s = {k: lire_section(k, v) for k, v in sections.items() if any(b.profil == k for b in m.barres)}
    lu_m = {k: lire_matiere(k, v) for k, v in materiaux.items() if any(b.materiau == k for b in m.barres)}
    for b in m.barres:
        sur = nuage.sur(b)
        lg = sur[-1][0]
        coupes = {0.0: b.i, lg: b.j}
        coupes.update({t: p for t, p in sur})
        for ch in par_barre.get(b.id, []):
            for x in ([ch.a] if ch.genre != "repartie" else [ch.a, lg if ch.b is None else ch.b]):
                x = min(x, lg)
                if all(abs(x - t) > TOLERANCE for t in coupes):
                    coupes[x] = None
        abscisses = sorted(coupes)
        a, u = np.array(pts[b.i].xyz), (np.array(pts[b.j].xyz) - np.array(pts[b.i].xyz)) / lg
        R = axes_locaux(pts[b.i].xyz, pts[b.j].xyz, b.angle)
        ids = {}
        for t in abscisses:
            if coupes[t] is not None:
                ids[t] = noeud_point(coupes[t])
            else:
                ids[t] = len(noeuds)
                noeuds.append(tuple(a + t * u))
                noms.append(f"{b.id} à {t:.3f} m".replace(".", ","))
        s, mat = lu_s[b.profil], lu_m[b.materiau]
        if m.type_analyse == "plan":  # hors du plan tout est bloqué : ces valeurs n'interviennent pas
            iy, iz = (1.0, s.Iz) if round(b.angle) % 180 == 90 else (s.Iy, 1.0)
            it, g = 1.0, 1.0
        else:
            iy, iz, it, g = s.Iy, s.Iz, s.It, mat.G
        premier = len(conn)
        for t0, t1 in zip(abscisses, abscisses[1:], strict=False):
            conn.append((ids[t0], ids[t1]))
            nom_b.append(b.id)
            debut.append(t0)
            lgs.append(t1 - t0)
            rot.append(R)
            prop.append((mat.E * s.A, mat.E * iy, mat.E * iz, g * it, s.A, s.masse))
            r = np.zeros(12, bool)
            if t0 == 0.0:
                r[:6] = [x in b.relache_i for x in RELACHEMENTS]
            if t1 == lg:
                r[6:] = [x in b.relache_j for x in RELACHEMENTS]
            rel.append(r)
            q_troncons.append({})
        troncons[b.id] = list(range(premier, len(conn)))

        def ajouter(cas, k, q0, q1):
            d = q_troncons[k].setdefault(cas, np.zeros((3, 2)))
            d[:, 0] += q0
            d[:, 1] += q1

        for c in m.cas:
            if c.poids_propre:
                ql = R @ np.array([0, 0, -s.masse * m.gravite / 1000])
                for k in troncons[b.id]:
                    ajouter(icas[c.id], k, ql, ql)
        for ch in par_barre.get(b.id, []):
            axe = "xyz".index(ch.direction)
            v = np.eye(3)[axe] if ch.repere == "local" else R @ np.eye(3)[axe]
            if ch.genre != "repartie":
                t = min(abscisses, key=lambda x, p=min(ch.a, lg): abs(x - p))
                f = np.zeros(6)
                f[(0 if ch.genre == "ponctuelle" else 3):(3 if ch.genre == "ponctuelle" else 6)] = R.T @ v * ch.q1
                f_sup.append((icas[ch.cas], ids[t], f))
                continue
            if ch.repere == "projete":
                v = v * math.sqrt(max(0.0, 1 - u[axe] ** 2))
            q1, q2, fin = ch.q1, ch.q1 if ch.q2 is None else ch.q2, lg if ch.b is None else min(ch.b, lg)
            val = lambda x, q1=q1, q2=q2, a0=ch.a, fin=fin: q1 + (q2 - q1) * (x - a0) / (fin - a0)  # noqa: E731
            for k in troncons[b.id]:
                x0, x1 = debut[k], debut[k] + lgs[k]
                if x0 >= ch.a - TOLERANCE and x1 <= fin + TOLERANCE:
                    ajouter(icas[ch.cas], k, v * val(x0), v * val(x1))
    n, t, nc = len(noeuds), len(conn), len(m.cas)
    bloque = np.zeros((n, 6), bool)
    for ap in m.appuis:
        if ap.point in de_point:
            bloque[de_point[ap.point]] = [d in ap.bloques for d in DDL]
    if m.type_analyse == "plan":
        bloque[:, [1, 3, 5]] = True
    f = np.zeros((nc, n, 6))
    perdues = []
    for ch in m.charges_points:
        if ch.point in de_point:
            f[icas[ch.cas], de_point[ch.point]] += ch.vecteur
        else:
            perdues.append(ch.point)
    if perdues:
        raise DonneesInvalides("Charge appliquée sur un point relié à aucune barre : " + ", ".join(sorted(set(perdues))) + ".")
    for c, k, v in f_sup:
        f[c, k] += v
    q = np.zeros((nc, t, 3, 2))
    for k, d in enumerate(q_troncons):
        for c, v in d.items():
            q[c, k] = v
    return Analytique(np.array(noeuds, float), de_point, noms, np.array(conn, int), nom_b, np.array(debut), np.array(lgs), np.array(rot),
                      np.array(prop, float), np.array(rel), bloque, [c.id for c in m.cas], f, q, troncons)
