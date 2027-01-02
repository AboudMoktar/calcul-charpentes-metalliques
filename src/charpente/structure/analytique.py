"""Modèle analytique : nœuds et tronçons déduits du modèle physique, avec la correspondance dans les deux sens.

Le modèle physique n'est jamais modifié. Une barre est découpée à chaque point qu'elle traverse et à chaque début, fin ou
position de charge, ce qui rend les efforts exacts entre deux nœuds.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import numpy as np
from scipy.spatial import cKDTree

from ..domaine.erreurs import DonneesInvalides, ErreurUnite
from ..domaine.unites import convertir
from .modele import DDL, RELACHEMENTS, Barre, ModeleStructure

if TYPE_CHECKING:
    from .panneaux import Coques

MONTRES = 40  # problèmes cités dans un message d'erreur
PETIT = 300  # points ou barres : au-delà, les voisins sont cherchés dans un arbre spatial
TOLERANCE = 1e-3  # m : en dessous, un point est considéré comme posé sur la barre
VERTICALE = 1e-3  # pente horizontale en dessous de laquelle une barre est orientée comme un poteau (1 mm par mètre)
DIVISIONS_CABLE = 24  # segments droits d'un câble : flèche et tension à 0,1 % de la chaînette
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
    Avy: float = math.nan
    Avz: float = math.nan


@dataclass
class Matiere:
    nom: str
    E: float  # kN/m²
    G: float
    alpha: float = math.nan  # 1/K
    nu: float = math.nan
    rho: float = math.nan  # kg/m³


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
    proprietes: np.ndarray  # (t, 8) EA, EIy, EIz, GIt, A, masse, GAvy, GAvz ; ces deux derniers infinis si la déformation d'effort tranchant est négligée
    relache: np.ndarray  # (t, 12) bool
    bloque: np.ndarray  # (n, 6) bool
    cas: list[str]
    f_noeuds: np.ndarray  # (cas, n, 6)
    q: np.ndarray  # (cas, t, 3, 2) charge répartie locale au début et à la fin du tronçon
    thermique: np.ndarray  # (cas, t) effort de blocage E·A·α·ΔT, kN
    troncons: dict[str, list[int]] = field(default_factory=dict)
    excentre: np.ndarray | None = None  # (t, 3) m, repère global : du nœud à l'axe de la barre, par un bras rigide
    raideur: np.ndarray | None = None  # (t, 12) liaisons semi-rigides d'extrémité, kN.m/rad ; 0 : aucune
    ressorts: np.ndarray | None = None  # (n, 6) appuis élastiques, kN/m et kN.m/rad
    imposes: np.ndarray | None = None  # (cas, n, 6) déplacements d'appui, m et rad
    coques: Coques | None = None  # mailles des panneaux
    panneaux: list[str] = field(default_factory=list)  # panneau de chaque maille


def axes_locaux(a, b, angle: float) -> np.ndarray:
    """x : de l'origine vers l'extrémité. z : vers le haut (barre verticale : vers -X global). y = z × x.

    La section est posée âme verticale : l'inertie forte Iy travaille dans le plan x-z. `angle` la fait tourner autour de x.
    """
    x = np.asarray(b, float) - np.asarray(a, float)
    x /= np.linalg.norm(x)
    haut = np.array([0.0, 0.0, 1.0])
    if math.hypot(x[0], x[1]) < VERTICALE:  # un aplomb imparfait ne doit pas faire pivoter la section d'un quart de tour
        haut = np.array([-1.0, 0.0, 0.0]) * np.sign(x[2])
    y = np.cross(haut, x)
    y /= np.linalg.norm(y)
    z = np.cross(x, y)
    if angle:
        c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
        y, z = c * y + s * z, -s * y + c * z
    return np.array([x, y, z])


def section_droite(angle: float) -> bool | None:
    """True : section posée à plat (90°, 270°). False : âme verticale (0°, 180°). None : section inclinée."""
    r = angle % 180
    if min(r, 180 - r) < 1e-9:
        return False
    return True if abs(r - 90) < 1e-9 else None


def lire_section(nom: str, car: dict) -> Section:
    def v(code, unite):
        c = car.get(code)
        return convertir(float(c["valeur"]), c["unite"], unite) if c else math.nan

    return Section(nom, v("A", "m²"), v("Iy", "m⁴"), v("Iz", "m⁴"), v("It", "m⁴"), v("masse", "kg/m"), v("Avy", "m²"), v("Avz", "m²"))


def lire_matiere(nom: str, car: dict) -> Matiere:
    def v(code, unite):
        c = car.get(code)
        return convertir(float(c["valeur"]), c["unite"], unite) if c else math.nan

    e, g, nu = v("E", "kN/m²"), v("G", "kN/m²"), v("nu", "-")
    if math.isnan(g) and not math.isnan(e) and not math.isnan(nu):
        g = e / (2 * (1 + nu))  # matériau isotrope
    if math.isnan(nu) and e > 0 and g > 0:
        nu = e / (2 * g) - 1
    return Matiere(nom, e, g, v("alpha", "1/K"), nu, v("rho", "kg/m³"))


def _manques(m: ModeleStructure, b: Barre, s: Section | None, mat: Matiere | None, poids: bool) -> list[str]:
    if s is None or mat is None:
        return [x for x, y in (("profilé", s), ("matériau", mat)) if y is None]
    besoin = {"A": s.A, "E": mat.E}
    if m.type_analyse == "espace":
        besoin |= {"Iy": s.Iy, "Iz": s.Iz, "It": s.It, "G (ou nu)": mat.G}
    elif section_droite(b.angle):
        besoin["Iz"] = s.Iz
    else:
        besoin["Iy"] = s.Iy
    if poids:
        besoin["masse"] = s.masse
    return [f"{k} de {s.nom if k not in ('E', 'G (ou nu)') else mat.nom}" for k, v in besoin.items() if not v > 0]


def _invraisemblances(s: Section, mat: Matiere) -> list[str]:
    """Erreurs d'unité au catalogue : seules des bornes physiques très larges sont utilisées."""
    r = []
    for nom, i in (("Iy", s.Iy), ("Iz", s.Iz)):
        if s.A > 0 and i > 0 and not 0.002 <= (g := math.sqrt(i / s.A)) <= 2:
            r.append(f"{s.nom} : {nom} et A donnent un rayon de giration de {g * 1000:.3g} mm. Vérifiez leurs unités au catalogue.".replace(".", ",", 1))
    if mat.E > 0 and not 1e6 <= mat.E <= 1e9:
        r.append(f"{mat.nom} : module E de {mat.E / 1e6:.3g} GPa. Vérifiez son unité au catalogue.".replace(".", ",", 1))
    return r


def controler(m: ModeleStructure, sections: dict[str, dict], materiaux: dict[str, dict]) -> list[Constat]:
    """Tout ce qui empêche ou fragilise l'analyse, avant de la lancer."""
    c: list[Constat] = []
    bloquer = lambda t, o=None: c.append(Constat("bloquant", t, o))  # noqa: E731
    avertir = lambda t, o=None: c.append(Constat("avertissement", t, o))  # noqa: E731
    for liste, quoi in ((m.points, "point"), (m.barres, "barre"), (m.cas, "cas de charge"), (m.combinaisons, "combinaison"), (m.panneaux, "panneau")):
        ids = [x.id for x in liste]
        for d in sorted({i for i in ids if ids.count(i) > 1}) if len(set(ids)) != len(ids) else []:
            bloquer(f"Identifiant de {quoi} en double : {d}.")
    if not m.barres:
        bloquer("Le modèle ne contient aucune barre.")
    effectives = m.charges_barres
    if m.surfaces:
        from .surfaces import defauts, derivees

        pb, avis = defauts(m)
        for t in pb:
            bloquer(t)
        for t in avis:
            avertir(t)
        if not pb:
            effectives = [*m.charges_barres, *derivees(m)]
    if not m.appuis and not any(p.appuis for p in m.panneaux):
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
    if not m.options.excentricites and any(b.decalage_y or b.decalage_z for b in m.barres):
        avertir("Des barres sont décalées de leur ligne de points, mais l'analyse ignore ces excentricités. Activez-les dans Options pour les prendre en compte.")
    # -- barres
    saines, vues = [], {}
    vus_v: set = set()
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
        pente = [(pts[b.j].xyz[k] - pts[b.i].xyz[k]) / longueurs[b.id] for k in (0, 1)]
        if m.type_analyse == "espace" and VERTICALE <= math.hypot(*pente) < 0.05 and abs(pente[1]) > 0.05 * abs(pente[0]):
            avertir(f"{b.id} est presque vertical ({math.hypot(*pente) * 1000:.0f} mm par mètre) : sa section est orientée comme celle d'une poutre. "
                    "Contrôlez l'inertie sollicitée, ou redressez-le.", o)
        cle = (b.profil, b.materiau, section_droite(b.angle))
        if cle not in manques:
            try:
                s = lire_section(b.profil, sections[b.profil]) if b.profil in sections else None
                mat = lire_matiere(b.materiau, materiaux[b.materiau]) if b.materiau in materiaux else None
                manques[cle] = _manques(m, b, s, mat, poids)
                if s and mat and (b.profil, b.materiau) not in vus_v:
                    vus_v.add((b.profil, b.materiau))
                    for t in _invraisemblances(s, mat):
                        avertir(t, o)
            except ErreurUnite as e:
                manques[cle] = [str(e)]
        man = manques[cle]
        if man:
            bloquer(f"{b.id} : donnée manquante : {', '.join(man)}.", o)
        if m.type_analyse == "plan" and section_droite(b.angle) is None:
            bloquer(f"{b.id} : une section inclinée sort du plan, choisissez l'analyse dans l'espace.", o)
    if m.type_analyse == "plan" and len({round(p.y, 6) for p in m.points}) > 1:
        bloquer("Analyse plane : tous les points doivent avoir la même coordonnée Y. Choisissez l'analyse dans l'espace.")
    if m.type_analyse == "plan" and (any(x.fy or x.mx or x.mz for x in m.charges_points) or any(
            (x.repere != "local" and x.direction == "y") if x.genre != "moment" else x.direction != "y" for x in effectives)):
        bloquer("Analyse plane : une charge agit hors du plan XZ.")
    _raccords(m, saines, pts, avertir)
    _croisements(saines, pts, avertir)
    # -- appuis
    for a in m.appuis:
        if a.point not in pts:
            bloquer(f"Appui sur un point inexistant : {a.point}.")
    tenus = {a.point: a for a in m.appuis}
    for x in m.deplacements_imposes:
        if x.cas not in {c.id for c in m.cas} or x.point not in pts:
            bloquer(f"Déplacement imposé sur un point ou un cas inexistant ({x.point}, {x.cas}).")
        elif [d for d, v in zip(DDL, x.vecteur, strict=True) if v and (x.point not in tenus or d not in tenus[x.point].bloques)]:
            bloquer(f"{x.point} : un déplacement ne s'impose que sur un mouvement bloqué par l'appui.", ("point", x.point))
        elif m.type_analyse == "plan" and (x.dy or x.rx or x.rz):
            bloquer("Analyse plane : un déplacement imposé sort du plan XZ.")
    if m.options.cisaillement:
        for k in sorted({b.profil for b in saines}):
            if k in sections and not (lire_section(k, sections[k]).Avy > 0 and lire_section(k, sections[k]).Avz > 0):
                bloquer(f"{k} : aires de cisaillement Avy et Avz absentes du catalogue, la déformation d'effort tranchant ne peut pas être calculée.")
    if len({a.point for a in m.appuis}) != len(m.appuis):
        bloquer("Un point porte deux appuis.")
    _continuite(m, saines, pts, bloquer, avertir)
    if m.panneaux:
        _panneaux(m, pts, materiaux, poids, bloquer, avertir)
    # -- charges
    par_id = {b.id: b for b in m.barres}
    cas, noms_b, ids_sains = {x.id for x in m.cas}, {b.id for b in m.barres}, {b.id for b in saines}
    for x in m.charges_points:
        if x.cas not in cas or x.point not in pts:
            bloquer(f"Charge sur un point ou un cas inexistant ({x.point}, {x.cas}).")
    for x in effectives:
        if x.cas not in cas or x.barre not in noms_b:
            bloquer(f"Charge sur une barre ou un cas inexistant ({x.barre}, {x.cas}).")
        elif x.barre in ids_sains:
            lg = longueurs[x.barre]
            o, b = ("barre", x.barre), par_id[x.barre]
            if x.a > lg + TOLERANCE or (x.b is not None and x.b > lg + TOLERANCE):
                bloquer(f"Charge hors de la barre {x.barre}, longue de {lg:.3f} m.", o)
            elif x.genre == "thermique":
                if b.materiau in materiaux and not materiaux[b.materiau].get("alpha"):
                    bloquer(f"{x.barre} : dilatation thermique α absente du matériau {b.materiau}.", o)
            elif x.genre == "repartie" and (lg if x.b is None else min(x.b, lg)) - x.a <= 2 * TOLERANCE:
                bloquer(f"{x.barre} : charge répartie sur une longueur nulle, elle serait ignorée. Corrigez son début ou sa fin.", o)
            elif x.genre != "repartie" and _sur_about_libre(x, b, pts, lg):
                bloquer(f"{x.barre} : charge posée sur un about dont la liaison est libre dans cette direction. Écartez-la de plus de 1 mm, ou "
                        "appliquez-la au point.", o)
            elif x.repere == "projete" and math.dist(pts[b.i].xyz, pts[b.j].xyz) - abs(
                    pts[b.j].xyz["xyz".index(x.direction)] - pts[b.i].xyz["xyz".index(x.direction)]) < TOLERANCE:
                avertir(f"{x.barre} est parallèle à sa charge projetée : cette charge est nulle.", o)
    from .doublons import CERTAIN, chercher

    for d in chercher(m, sections, materiaux):
        if d.ouvert:
            (bloquer if d.niveau == CERTAIN else avertir)(d.texte, ("barre", d.elements[0]) if d.elements[0] in noms_b else None)
    if not m.cas:
        bloquer("Aucun cas de charge.")
    for i in sorted(cas & {x.id for x in m.combinaisons}):
        bloquer(f"« {i} » désigne à la fois un cas de charge et une combinaison : renommez l'un des deux.")
    charges = {x.cas for x in m.charges_points} | {x.cas for x in effectives} | {x.id for x in m.cas if x.poids_propre} | {x.cas for x in m.deplacements_imposes} | {x.cas for x in m.charges_panneaux}
    for x in m.cas:
        if x.id not in charges:
            avertir(f"Le cas {x.id} ne contient aucune charge.")
    if any(b.traction_seule for b in m.barres) and not m.combinaisons:
        bloquer("Des barres travaillent en traction seule : définissez les combinaisons, car les cas de charge ne se superposent plus.")
    if m.options.second_ordre and not m.combinaisons:
        bloquer("Analyse au second ordre : définissez les combinaisons, chacune est calculée séparément.")
    if m.options.defaut_aplomb and not (m.options.second_ordre or m.options.grands_deplacements):
        avertir("Le défaut d'aplomb n'est appliqué que dans l'analyse au second ordre ou en grands déplacements.")
    _non_lineaire(m, bloquer)
    if m.phases:
        from .phases import constats

        for t in constats(m):
            bloquer(t)
    from .generees import anciennes

    for t in [*constats_sismiques(m), *anciennes(m)]:
        avertir(t)
    if m.equipements or any(x.source.startswith("Équipement ") for x in [*m.charges_points, *m.charges_barres]):
        from .equipements import constats as des_equipements

        for niveau, t in des_equipements(m):
            (bloquer if niveau == "bloquant" else avertir)(t)
    if m.options.defaut_arc and not m.options.second_ordre:
        avertir("Le défaut en arc n'est introduit que dans l'analyse au second ordre.")
    for v in m.verifications:
        if v.barre in ids_sains and any(t.x > longueurs[v.barre] + TOLERANCE for t in v.maintiens):
            avertir(f"{v.barre} : maintien latéral placé au-delà de la barre.", ("barre", v.barre))
    for x in m.combinaisons:
        inconnus = sorted(set(x.facteurs) - cas)
        if inconnus:
            bloquer(f"La combinaison {x.id} cite des cas inexistants : {', '.join(inconnus)}.")
        if not any(x.facteurs.values()):
            bloquer(f"La combinaison {x.id} n'a aucun coefficient non nul : elle donnerait des efforts nuls.")
    if m.combinaisons:
        cites = {k for x in m.combinaisons for k, v in x.facteurs.items() if v}
        oublies = [x.id for x in m.cas if x.id in charges and x.id not in cites]
        if oublies:
            avertir("Cas chargé absent de toutes les combinaisons : " + ", ".join(oublies) + ". Ses effets n'entrent dans aucune enveloppe.")
    if not m.combinaisons:
        avertir("Aucune combinaison : seuls les cas de charge seront disponibles, sans enveloppe ELU ni ELS.")
    return c


def _raccords(m, barres, pts, avertir):
    """Points posés près d'une barre sans la toucher : raccord probablement manqué."""
    if not barres:
        return
    nuage = _Nuage(pts)
    P, noms = nuage.P, nuage.noms
    for b in barres:
        a, d = np.array(pts[b.i].xyz), np.array(pts[b.j].xyz) - np.array(pts[b.i].xyz)
        lg = np.linalg.norm(d)
        u = d / lg
        ici = nuage.autour(a + d / 2, lg / 2 + 2 * PRESQUE)
        t_ici = (P[ici] - a) @ u
        garde = (t_ici > -PRESQUE) & (t_ici < lg + PRESQUE)
        proches, t = ici[garde], t_ici[garde]
        ecarts = np.linalg.norm(P[proches] - a - t[:, None] * u, axis=1)
        for k, ecart in zip(proches, ecarts, strict=True):
            if TOLERANCE <= ecart < PRESQUE and noms[k] not in (b.i, b.j):
                avertir(f"{noms[k]} passe à {ecart * 1000:.0f} mm de {b.id} sans y être relié.", ("point", noms[k]))


SISMIQUE = "Séisme : la structure ou ses charges ont changé depuis que les forces sismiques ont été établies. Refaites « Générer > Séisme »."


SANS_SISMIQUE = "Séisme : les forces sismiques n'entrent dans aucune combinaison, donc rien n'est vérifié au séisme. Générez les combinaisons EN 1990."


def constats_sismiques(m: ModeleStructure) -> list[str]:
    """Forces sismiques établies pour un autre état de la structure, ou absentes des combinaisons."""
    cas = {c.id for c in m.cas if c.categorie == "Séisme"}
    if not cas:
        return []
    perimee = m.seisme and m.seisme.get("empreinte") and m.seisme["empreinte"] != m.empreinte_dynamique()
    return [*([SISMIQUE] if perimee else []), *([SANS_SISMIQUE] if m.combinaisons and not any(cas & set(c.facteurs) for c in m.combinaisons) else [])]


def _points_du_panneau(x, pts: dict) -> list[str]:
    """Points du modèle posés sur ce panneau, donc reliés à lui. Vide s'il est mal défini."""
    from .panneaux import _reperer, defauts

    if defauts(x, pts):
        return []
    noms = list(pts)
    dessus = _reperer(np.array([pts[c].xyz for c in x.points], float), np.array([pts[i].xyz for i in noms], float))[1]
    return [i for i, d in zip(noms, dessus, strict=True) if d]


def _panneaux(m: ModeleStructure, pts: dict, materiaux: dict, poids: bool, bloquer, avertir) -> None:
    from .panneaux import _reperer, axes, defauts

    o = m.options
    if m.type_analyse != "espace":
        bloquer("Panneaux : choisissez l'analyse dans l'espace.")
    if o.second_ordre or o.grands_deplacements or o.charge_critique:
        bloquer("Panneaux : le calcul se fait au premier ordre. Décochez le second ordre, les grands déplacements et le multiplicateur critique αcr : la perte de raideur d'un panneau comprimé n'est pas calculée.")
    if m.phases:
        bloquer("Panneaux : ils ne sont pas pris en compte dans les phases de montage. Supprimez les phases.")
    vus: dict[frozenset, str] = {}
    for p in m.panneaux:
        for t in defauts(p, pts):
            bloquer(t)
        if (k := frozenset(p.points)) in vus:
            bloquer(f"Panneaux {vus[k]} et {p.id} : ils sont superposés, leurs raideurs s'ajouteraient.")
        vus[k] = p.id
        if p.materiau not in materiaux:
            bloquer(f"Panneau {p.id} : donnée manquante : matériau.")
            continue
        x = lire_matiere(p.materiau, materiaux[p.materiau])
        if man := [n for n, ok in (("E", x.E > 0), ("G ou nu", 0 <= x.nu < 0.5), ("rho", x.rho > 0 or not poids)) if not ok]:
            bloquer(f"Panneau {p.id} : donnée manquante dans le matériau {p.materiau} : {', '.join(man)}.")
    ids, cas = {p.id for p in m.panneaux}, {c.id for c in m.cas}
    for c in m.charges_panneaux:
        if c.panneau not in ids or c.cas not in cas:
            bloquer(f"Charge sur un panneau ou un cas inexistant ({c.panneau}, {c.cas}).")
    if portees := sorted({c.panneau for c in m.charges_panneaux} & {p.id for p in m.panneaux if p.membrane}):
        bloquer(f"Panneau(x) {', '.join(portees[:6])} : une membrane n'a pas de flexion, elle ne peut pas porter de charge. Chargez une surface, ou retirez le rôle de membrane.")
    biais, percent = [], []
    barres = [b for b in m.barres if b.i in pts and b.j in pts]
    A, B = (np.array([pts[getattr(b, k)].xyz for b in barres], float).reshape(-1, 3) for k in "ij")
    for p in m.panneaux:
        if defauts(p, pts):
            continue
        C = np.array([pts[c].xyz for c in p.points], float)
        z = axes(C)[2]
        (sa, da), (sb, db) = _reperer(C, A), _reperer(C, B)
        d = np.abs(sb - sa)
        biais += [f"{barres[k].id} sur {p.id}" for k in np.nonzero(da & db & (d.min(axis=1) > 1e-6))[0]]
        ha, hb = (A - C[0]) @ z, (B - C[0]) @ z
        k = np.nonzero((np.minimum(ha, hb) < -TOLERANCE) & (np.maximum(ha, hb) > TOLERANCE))[0]
        X = A[k] + (ha[k] / (ha[k] - hb[k]))[:, None] * (B[k] - A[k])
        nuage = np.array([q.xyz for q in pts.values()], float)
        percent += [f"{barres[q].id} et {p.id}" for q, x, ici in zip(k, X, _reperer(C, X)[1] if len(k) else (), strict=True) if ici and np.linalg.norm(nuage - x, axis=1).min() > TOLERANCE]
    liste = lambda x: ", ".join(x[:8]) + ("…" if len(x) > 8 else "")  # noqa: E731
    if biais:
        avertir(f"Barre posée de biais sur un panneau ({liste(biais)}) : elle ne lui est reliée qu'aux nœuds du maillage qu'elle rencontre. Pour la relier partout, faites suivre à un bord du panneau la direction de la barre.")
    if percent:
        avertir(f"Barre qui traverse un panneau sans point commun ({liste(percent)}) : elles ne sont pas reliées. Si elles le sont, créez un point au croisement.")
    avertir("Panneaux : le voilement et leurs attaches ne sont pas vérifiés.")


def _non_lineaire(m: ModeleStructure, bloquer) -> None:
    """Câbles et grands déplacements : ce que ce calcul demande, et ce qu'il ne sait pas faire."""
    o, cables = m.options, {b.id for b in m.barres if b.cable}
    noms = ", ".join(sorted(cables)[:8]) + ("…" if len(cables) > 8 else "")
    if cables and not o.grands_deplacements:
        bloquer(f"Câble ({noms}) : cochez « Grands déplacements et câbles » dans les options d'analyse.")
    if cables and (o.charge_critique or o.modes):
        bloquer("Le multiplicateur critique αcr et les modes propres ne sont pas calculés pour une structure à câbles. Décochez ces deux options.")
    if any(x.barre in cables and x.genre == "moment" for x in m.charges_barres):
        bloquer("Un câble ne peut pas reprendre un moment : retirez cette charge.")
    if not o.grands_deplacements:
        return
    if not m.combinaisons:
        bloquer("Grands déplacements : définissez les combinaisons, chacune est calculée séparément.")
    if o.defaut_arc:
        bloquer("Le défaut en arc n'est pas introduit en grands déplacements : choisissez l'analyse au second ordre, ou décochez-le.")
    if o.excentricites and any(b.cable and (b.decalage_y or b.decalage_z) for b in m.barres):
        bloquer("Un câble va d'un point à l'autre : retirez son décalage.")


def _sur_about_libre(x, b: Barre, pts, lg: float) -> bool:
    """Une force ou un moment posé au droit d'une articulation n'appartient à aucun des deux côtés de façon certaine."""
    libres = b.relache_i if x.a <= TOLERANCE else b.relache_j if x.a >= lg - TOLERANCE else []
    noms = ("N", "Vy", "Vz") if x.genre == "ponctuelle" else ("Mt", "My", "Mz")
    if not set(libres) & set(noms):
        return False
    axe = np.eye(3)["xyz".index(x.direction)]
    v = axe if x.repere == "local" else axes_locaux(pts[b.i].xyz, pts[b.j].xyz, b.angle) @ axe
    return any(n in libres and abs(c) > 1e-9 for n, c in zip(noms, v, strict=True))


def _suivantes(A: np.ndarray, D: np.ndarray):
    """k → rangs croissants des barres après k qui peuvent la toucher : sphères circonscrites sécantes. Un arbre par ordre de longueur, pour qu'une longue barre n'élargisse pas la recherche de toutes."""
    n = len(A)
    if n <= PETIT:
        return lambda k: np.arange(k + 1, n)
    milieu, demi = A + D / 2, np.linalg.norm(D, axis=1) / 2
    classe = np.floor(np.log2(np.maximum(demi, TOLERANCE))).astype(int)
    arbres = [(q, cKDTree(milieu[q]), float(demi[q].max())) for q in (np.nonzero(classe == c)[0] for c in np.unique(classe))]

    def suivantes(k):
        v = np.concatenate([q[arbre.query_ball_point(milieu[k], demi[k] + grand + 2 * TOLERANCE)] for q, arbre, grand in arbres])
        return np.sort(v[v > k]).astype(int)

    return suivantes


def _croisements(barres, pts, avertir):
    """Barres qui se touchent sans point commun : elles ne sont pas reliées dans le calcul."""
    if len(barres) < 2:
        return
    A = np.array([pts[b.i].xyz for b in barres])
    D = np.array([pts[b.j].xyz for b in barres]) - A
    dd = np.einsum("ij,ij->i", D, D)
    trouves, voisines, nuage = [], _suivantes(A, D), _Nuage(pts)
    for k in range(len(barres) - 1):
        v = voisines(k)
        if not len(v):
            continue
        r, d2, e = A[v] - A[k], D[v], dd[v]
        m = d2 @ D[k]
        det = dd[k] * e - m * m
        with np.errstate(divide="ignore", invalid="ignore"):
            f, h = r @ D[k], np.einsum("ij,ij->i", r, d2)
            s, t = (f * e - h * m) / det, (f * m - h * dd[k]) / det
            ecart = np.linalg.norm(A[k] + s[:, None] * D[k] - A[v] - t[:, None] * d2, axis=1)
        ls, lt = math.sqrt(dd[k]), np.sqrt(e)
        ok = (det > 1e-9 * dd[k] * e) & (ecart < TOLERANCE) & (s * ls > TOLERANCE) & ((1 - s) * ls > TOLERANCE) & (t * lt > TOLERANCE) & ((1 - t) * lt > TOLERANCE)
        for j in np.nonzero(ok)[0]:
            c = A[k] + s[j] * D[k]
            if not (np.linalg.norm(nuage.P[nuage.autour(c, 3 * TOLERANCE)] - c, axis=1) < 2 * TOLERANCE).any():
                trouves.append(f"{barres[k].id} et {barres[v[j]].id}")
    if trouves:
        avertir(f"{len(trouves)} croisement(s) de barres non reliées : " + ", ".join(trouves[:8]) + ("…" if len(trouves) > 8 else "") +
                ". Si elles sont assemblées, créez un point au croisement.")


def _continuite(m, barres, pts, bloquer, avertir):
    """Parties séparées et sans appui, points isolés."""
    parent = {p: p for p in pts}

    def racine(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    utiles, nuage, segments = set(), _Nuage(pts), {}
    for b in barres:
        chemin = [p for _, p in nuage.sur(b)]
        for a, z in zip(chemin, chemin[1:], strict=False):
            autre = segments.setdefault(frozenset((a, z)), b)
            if autre is not b and {autre.i, autre.j} != {b.i, b.j}:  # mêmes extrémités : déjà signalé
                bloquer(f"{b.id} et {autre.id} se recouvrent entre {a} et {z} : leurs rigidités s'ajouteraient.", ("barre", b.id))
        utiles.update(chemin)
        for a, z in zip(chemin, chemin[1:], strict=False):
            parent[racine(a)] = racine(z)
    tenus = {a.point for a in m.appuis}
    for x in m.panneaux:
        chemin = _points_du_panneau(x, pts)
        utiles.update(chemin)
        for z in chemin[1:]:
            parent[racine(chemin[0])] = racine(z)
        if x.appuis and chemin:
            tenus.add(chemin[0])
    for p in pts:
        if p not in utiles:
            avertir(f"Le point {p} n'est relié à aucune barre.", ("point", p))
    for a in m.appuis:
        if a.point in pts and a.point not in utiles:
            avertir(f"L'appui en {a.point} ne tient aucune barre.", ("point", a.point))
    tenues = {racine(p) for p in tenus if p in utiles}
    libres: dict[str, list[str]] = {}
    for b in barres:
        r = racine(b.i)
        if r not in tenues:
            libres.setdefault(r, []).append(b.id)
    for x in m.panneaux:
        if (chemin := _points_du_panneau(x, pts)) and (r := racine(chemin[0])) not in tenues and r not in libres:
            bloquer(f"Panneau {x.id} : il n'est relié à aucun appui.")
    for ids in libres.values():
        bloquer("Partie sans aucun appui : " + ", ".join(ids[:8]) + ("…" if len(ids) > 8 else "") + ".", ("barre", ids[0]))


class _Nuage:
    """Points du modèle, préparés une fois pour toutes les barres."""

    def __init__(self, pts: dict):
        self.pts, self.noms = pts, list(pts)
        self.P = np.array([p.xyz for p in pts.values()], float).reshape(-1, 3)
        self._arbre = cKDTree(self.P) if len(self.P) > PETIT else None

    def autour(self, centre: np.ndarray, rayon: float) -> np.ndarray:
        """Rangs croissants des points à moins de `rayon` du centre ; tous, dans un petit modèle où la recherche coûterait plus que le parcours."""
        if self._arbre is None:
            return np.arange(len(self.P))
        return np.array(sorted(self._arbre.query_ball_point(centre, rayon)), int)

    def sur(self, b: Barre) -> list[tuple[float, str]]:
        """Points posés sur la barre, extrémités comprises, triés par abscisse."""
        a = np.array(self.pts[b.i].xyz)
        d = np.array(self.pts[b.j].xyz) - a
        lg = float(np.linalg.norm(d))
        u = d / lg
        ici = self.autour(a + d / 2, lg / 2 + 2 * TOLERANCE)
        r = self.P[ici] - a
        t = r @ u
        k = np.nonzero((t > TOLERANCE) & (t < lg - TOLERANCE))[0]
        k = k[np.linalg.norm(r[k] - t[k, None] * u, axis=1) < TOLERANCE]
        milieu = sorted((float(t[i]), self.noms[ici[i]]) for i in k if self.noms[ici[i]] not in (b.i, b.j))
        return [(0.0, b.i), *milieu, (lg, b.j)]


def construire(m: ModeleStructure, sections: dict[str, dict], materiaux: dict[str, dict], divisions: int = 1) -> Analytique:
    bloquants = [c.texte for c in controler(m, sections, materiaux) if c.gravite == "bloquant"]
    if bloquants:  # une même donnée manquante peut toucher des milliers de barres
        raise DonneesInvalides(bloquants if len(bloquants) <= MONTRES else [*bloquants[:MONTRES], f"… et {len(bloquants) - MONTRES} autre(s) problème(s) du même contrôle. La liste entière est dans l'écran « Structure », bouton de contrôle."])
    pts = {p.id: p for p in m.points}
    noeuds, noms, de_point = [], [], {}

    def noeud_point(p):
        if p not in de_point:
            de_point[p] = len(noeuds)
            noeuds.append(pts[p].xyz)
            noms.append(p)
        return de_point[p]

    maillage, arbre = None, None
    if m.panneaux:
        from .panneaux import mailler

        maillage = mailler(m)
        # les nœuds du maillage viennent d'abord, dans leur ordre : le rang d'un nœud de maille est celui du calcul
        for k, (x, i) in enumerate(zip(maillage.noeuds, maillage.points, strict=True)):
            noeuds.append(pts[i].xyz if i else tuple(x))
            noms.append(i or maillage.noms[k])
            if i:
                de_point[i] = k
        arbre = cKDTree(maillage.noeuds)

    par_barre: dict[str, list] = {}
    for ch in m.charges_effectives:
        par_barre.setdefault(ch.barre, []).append(ch)
    icas = {c.id: k for k, c in enumerate(m.cas)}
    conn, nom_b, debut, lgs, rot, prop, rel, exc, raid = [], [], [], [], [], [], [], [], []
    q_troncons: list[dict[int, np.ndarray]] = []
    chauffes: list[tuple[int, list[int], float]] = []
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
        if arbre is not None:  # une barre posée le long d'un panneau lui est reliée à chaque nœud de son maillage
            a0 = np.array(pts[b.i].xyz)
            u0 = (np.array(pts[b.j].xyz) - a0) / lg
            ici = np.array(arbre.query_ball_point(a0 + u0 * lg / 2, lg / 2 + TOLERANCE), int)
            r0 = maillage.noeuds[ici] - a0
            t0 = r0 @ u0
            for k in np.nonzero((np.linalg.norm(r0 - t0[:, None] * u0, axis=1) < TOLERANCE) & (t0 > TOLERANCE) & (t0 < lg - TOLERANCE))[0]:
                if all(abs(t0[k] - t) > TOLERANCE for t in coupes):
                    coupes[float(t0[k])] = int(ici[k])
        for ch in par_barre.get(b.id, []):
            if ch.genre == "thermique":
                continue
            for x in ([ch.a] if ch.genre != "repartie" else [ch.a, lg if ch.b is None else ch.b]):
                x = min(x, lg)
                if all(abs(x - t) > TOLERANCE for t in coupes):
                    coupes[x] = None
        parts = 1 if b.traction_seule else DIVISIONS_CABLE if b.cable else divisions
        for i in range(1, parts):  # découpage demandé par les analyses au second ordre ; un tirant n'en a pas besoin
            x = lg * i / parts
            if all(abs(x - t) > lg / parts / 4 for t in coupes):
                coupes[x] = None
        abscisses = sorted(coupes)
        a, u = np.array(pts[b.i].xyz), (np.array(pts[b.j].xyz) - np.array(pts[b.i].xyz)) / lg
        R = axes_locaux(pts[b.i].xyz, pts[b.j].xyz, b.angle)
        e = np.zeros(3)
        if m.options.excentricites:
            e = (R[1] * b.decalage_y + R[2] * b.decalage_z) / 1000
            if m.type_analyse == "plan":
                e[1] = 0.0
        ids = {}
        for t in abscisses:
            if isinstance(coupes[t], int):
                ids[t] = coupes[t]
            elif coupes[t] is not None:
                ids[t] = noeud_point(coupes[t])
            else:
                ids[t] = len(noeuds)
                noeuds.append(tuple(a + t * u))
                noms.append(f"{b.id} à {t:.3f} m".replace(".", ","))
        s, mat = lu_s[b.profil], lu_m[b.materiau]
        if m.type_analyse == "plan":  # hors du plan tout est bloqué : ces valeurs n'interviennent pas
            iy, iz = (1.0, s.Iz) if section_droite(b.angle) else (s.Iy, 1.0)
            it, g = 1.0, 1.0
        else:
            iy, iz, it, g = s.Iy, s.Iz, s.It, mat.G
        gavy, gavz = (mat.G * s.Avy, mat.G * s.Avz) if m.options.cisaillement else (math.inf, math.inf)
        premier = len(conn)
        for t0, t1 in zip(abscisses, abscisses[1:], strict=False):
            conn.append((ids[t0], ids[t1]))
            nom_b.append(b.id)
            debut.append(t0)
            lgs.append(t1 - t0)
            rot.append(R)
            exc.append(e)
            prop.append((mat.E * s.A, mat.E * iy, mat.E * iz, g * it, s.A, s.masse, gavy, gavz))
            r = np.zeros(12, bool)
            if t0 == 0.0:
                r[:6] = [x in b.relache_i for x in RELACHEMENTS]
            if t1 == lg:
                r[6:] = [x in b.relache_j for x in RELACHEMENTS]
            rel.append(r)
            k = np.zeros(12)
            if t0 == 0.0:
                k[:6] = [b.raideur_i.get(x, 0.0) for x in RELACHEMENTS]
            if t1 == lg:
                k[6:] = [b.raideur_j.get(x, 0.0) for x in RELACHEMENTS]
            raid.append(k)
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
            if ch.genre == "thermique":
                chauffes.append((icas[ch.cas], troncons[b.id], mat.E * s.A * mat.alpha * ch.q1))
                continue
            axe = "xyz".index(ch.direction)
            v = np.eye(3)[axe] if ch.repere == "local" else R @ np.eye(3)[axe]
            if ch.genre != "repartie":
                t = min(abscisses, key=lambda x, p=min(ch.a, lg): abs(x - p))
                f = np.zeros(6)
                f[(0 if ch.genre == "ponctuelle" else 3):(3 if ch.genre == "ponctuelle" else 6)] = R.T @ v * ch.q1
                f[3:] += np.cross(e, f[:3])  # la force s'applique sur l'axe excentré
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
    if maillage is not None:
        from .panneaux import bloques

        bloque[:len(maillage.noeuds)] |= bloques(m, maillage)
    ressorts, imposes = np.zeros((n, 6)), np.zeros((nc, n, 6))
    for ap in m.appuis:
        if ap.point in de_point:
            ressorts[de_point[ap.point]] = [ap.ressorts.get(d, 0.0) for d in DDL]
    ressorts[bloque] = 0.0
    for x in m.deplacements_imposes:
        imposes[icas[x.cas], de_point[x.point]] += np.array(x.vecteur) / 1000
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
    coques = None
    if maillage is not None:
        from .panneaux import charger

        coques = charger(m, maillage, {k: lire_matiere(k, materiaux[k]) for k in {p.materiau for p in m.panneaux}}, n, icas, f)
    q = np.zeros((nc, t, 3, 2))
    for k, d in enumerate(q_troncons):
        for c, v in d.items():
            q[c, k] = v
    th = np.zeros((nc, t))
    for c, ks, v in chauffes:
        th[c, ks] += v
    return Analytique(np.array(noeuds, float), de_point, noms, np.array(conn, int), nom_b, np.array(debut), np.array(lgs), np.array(rot),
                      np.array(prop, float), np.array(rel), bloque, [c.id for c in m.cas], f, q, th, troncons, np.array(exc, float), np.array(raid, float), ressorts, imposes, coques, maillage.panneau if maillage is not None else [])
