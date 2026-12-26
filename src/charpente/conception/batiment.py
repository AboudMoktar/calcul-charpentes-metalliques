"""Géométrie : du programme au modèle de structure, barre par barre. Déterministe : le même programme redonne le même modèle.

Repère : portiques dans des plans parallèles à X, bâtiment le long de Y, sol à Z = 0. Les noms de barres sont stables d'une génération à l'autre.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from ..domaine.erreurs import DonneesInvalides
from ..structure.analytique import axes_locaux
from ..structure.modele import APPUIS_USUELS, LIAISONS_USUELLES, Appui, Barre, MaintienLateral, ModeleStructure, ParametresBarre, Point, ReglagesEC3
from .programme import ROLES, Ouverture, Programme

ARTICULEE = LIAISONS_USUELLES["Articulée"]
COULISSANTE = ["N", *ARTICULEE]
# du nœud à l'attache d'une diagonale, m : place des plats de panne, des platines d'about, des semelles de poteau et des platines de pied
LISSE_HAUTE = 0.45  # m sous l'axe de l'arbalétrier, pour laisser la tête du potelet s'attacher sous les platines du faîtage
LISSE_HAUTE_LONG_PAN = 0.20  # m sous la tête du poteau : elle porte le haut du bardage sur la semelle extérieure, à la place de la sablière qui est dans l'axe du poteau
RETRAIT, RETRAIT_RIVE, RETRAIT_TETE, RETRAIT_PIED = 0.15, 0.40, 0.25, 0.30

ANGLE_MINI = 30.5  # degrés, diagonale de ferme sur sa membrure
ECART_NOEUD, ECART_POTEAU = 0.05, 0.25  # m, du nœud de ferme au bout d'une diagonale de treillis : place des cordons, et du poteau


@dataclass
class LigneToit:
    """Panne ou sablière d'une travée : porte la toiture sur la moitié des intervalles voisins."""

    barre: str
    x: float
    y0: float
    y1: float


@dataclass
class Panneau:
    """Bande verticale de façade entre deux montants (s0, s1), garnie de lisses aux niveaux donnés."""

    face: str
    s0: float
    s1: float
    niveaux: list[tuple[float, float, str]]  # (z en s0, z en s1, barre), du bas vers le haut
    ouverture: Ouverture | None = None
    jambages: tuple[str, str] | None = None


@dataclass
class Ouvrage:
    programme: Programme
    modele: ModeleStructure
    toit: list[LigneToit] = field(default_factory=list)
    facades: list[Panneau] = field(default_factory=list)
    travees_cv: dict[str, list[int]] = field(default_factory=dict)
    solives: list[tuple[str, float, float, float, int]] = field(default_factory=list)  # (barre, y0, y1, largeur portée, mezzanine)
    roulement: dict[tuple[int, int, int], str] = field(default_factory=dict)  # (pont, côté 0/1, travée) → poutre
    notes: list[str] = field(default_factory=list)

    @property
    def roles(self) -> dict[str, list[str]]:
        r: dict[str, list[str]] = {}
        for b in self.modele.barres:
            r.setdefault(b.groupe, []).append(b.id)
        return r


class _Chantier:
    def __init__(self, p: Programme):
        self.p, self.m = p, ModeleStructure(type_analyse="espace")
        self.index: dict[tuple, str] = {}
        self.rang: dict[str, int] = {}
        self.param: dict[str, ParametresBarre] = {}
        self.vues: dict[frozenset, str] = {}
        self.occupes = {m.niveau for m in p.mezzanines} | {q.niveau_rail for q in p.ponts}

    def pt(self, x, y, z) -> str:
        k = tuple(round(float(v), 6) + 0.0 for v in (x, y, z))  # au micromètre : un point posé à côté de sa barre inclinée fausse l'équilibre des moments
        if k not in self.index:
            self.index[k] = f"N{len(self.index) + 1}"
            self.m.points.append(Point(id=self.index[k], x=k[0], y=k[1], z=k[2]))
        return self.index[k]

    def barre(self, role, i, j, li=(), lj=(), nature="", normale=None, **k) -> str:
        """normale : direction voulue pour l'axe local z (âme perpendiculaire à la toiture, au bardage…)."""
        nat, pre, _ = ROLES[role]
        cle = frozenset((i, j))
        if cle in self.vues:
            return self.vues[cle]
        self.rang[pre] = self.rang.get(pre, 0) + 1
        nom, angle = f"{pre}{self.rang[pre]}", 0.0
        if normale is not None:
            A, B = (np.array(self.m.point(q).xyz) for q in (i, j))
            R = axes_locaux(A, B, 0.0)
            n = np.array(normale, float)
            angle = math.degrees(math.atan2(-float(n @ R[1]), float(n @ R[2])))
            if np.linalg.norm(axes_locaux(A, B, angle)[2] - n / np.linalg.norm(n)) > np.linalg.norm(axes_locaux(A, B, -angle)[2] - n / np.linalg.norm(n)):
                angle = -angle
            angle = round(angle, 4) + 0.0
        sec = self.p.acier_secondaire if role not in ("Poteaux", "Poteaux intérieurs", "Arbalétriers", "Membrures supérieures", "Membrures inférieures", "Âmes de ferme") else ""
        self.m.barres.append(Barre(id=nom, i=i, j=j, profil=self.p.profils.get(role, ""), materiau=sec or self.p.acier, nature=nature or nat, groupe=role,
                                   angle=angle, relache_i=list(li), relache_j=list(lj), **k))
        self.vues[cle] = nom
        return nom

    def verif(self, barre, **k):
        self.param[barre] = ParametresBarre(barre=barre, **k)

    def appui(self, i, genre):
        if i not in {a.point for a in self.m.appuis}:
            self.m.appuis.append(Appui(point=i, bloques=APPUIS_USUELS[genre]))


def lignes_de_pannes(p: Programme) -> list[float]:
    """Abscisses X des files de pannes, faîtages, égouts, noues et files de poteaux compris."""
    x = {0.0, p.largeur, *p.files, *p.faitages()}
    c = sorted(x)
    k = 1 / math.cos(math.radians(p.angle))
    r = {round(c[0], 4)}
    for a, b in zip(c, c[1:], strict=False):
        n = max(1, math.ceil((b - a) * k / p.entraxe_pannes - 1e-6))
        r |= {round(a + (b - a) * i / n, 4) for i in range(1, n + 1)}
    return sorted(r)


def lignes_de_potelets(p: Programme, pannes: list[float]) -> list[float]:
    """Potelets de pignon et nœuds de la poutre au vent : sur des files de pannes, régulièrement répartis entre files de poteaux et faîtages."""
    c = sorted({*p.files, *p.faitages()})
    r = set(c)
    for a, b in zip(c, c[1:], strict=False):
        n = max(1, math.ceil((b - a) / p.entraxe_potelets - 0.15))
        for i in range(1, n):
            r.add(min((x for x in pannes if a < x < b), key=lambda x: abs(x - (a + (b - a) * i / n)), default=a))
    return sorted(r)


def _travees(p: Programme) -> list[int]:
    n = p.portiques - 1
    if p.travees_contreventees:
        return sorted(set(p.travees_contreventees))
    r = {1, n}
    if p.longueur > 50:
        r.add((n + 1) // 2)
    return sorted(r)


def _niveaux(p: Programme, haut: float, occupes: set[float]) -> list[float]:
    """Hauteurs des lisses courantes, sous le haut de façade, à l'écart des planchers, rails et butons."""
    n = max(2, math.ceil(p.hauteur / p.entraxe_lisses - 1e-6))
    pas = p.hauteur / n
    r, z = [], pas
    while z < haut - 0.35:
        v = z
        while any(abs(v - o) < 0.25 for o in occupes):
            v += 0.1
        if v < haut - 0.25 and (not r or v > r[-1] + 0.2):
            r.append(round(v, 4))
        z += pas
    return r


def poser_lisses(m: ModeleStructure, sections: dict) -> None:
    """Lisses, linteaux et jambages de long pan posés contre la semelle extérieure des poteaux, hors du plan du contreventement. L'analyse compte le bras de levier.

    `sections` : profilé → section. À refaire quand un profilé change. Toutes les barres d'une façade ont le même décalage : lisses et jambages gardent leurs axes dans un même plan."""
    P = {q.id: q for q in m.points}
    faces = {min(P[b.i].x for b in m.barres if b.groupe == "Poteaux"), max(P[b.i].x for b in m.barres if b.groupe == "Poteaux")}
    poteau = next(b for b in m.barres if b.groupe == "Poteaux")
    for x in faces:
        bs = [b for b in m.barres if b.groupe in ("Lisses", "Jambages et linteaux") and abs(P[b.i].x - x) < 1e-6 and abs(P[b.j].x - x) < 1e-6]
        for b in bs:
            b.decalage_z = round((sections[poteau.profil].d["h"] + sections[b.profil].d["h"]) / 2, 3)
    m.options.excentricites = True


def generer(p: Programme) -> Ouvrage:
    """Modèle complet, sans charge ni combinaison. Les profilés sont ceux du programme, ou vides."""
    notes = p.controler()
    c, o = _Chantier(p), Ouvrage(p, ModeleStructure(), notes=notes)
    X, Y, Z = p.files, p.portees, p.cote_toit
    pannes, noeuds_vent = lignes_de_pannes(p), lignes_de_potelets(p, lignes_de_pannes(p))
    bay = _travees(p)
    fl = p.origine_fleches
    ecart = max(b - a for a, b in zip(pannes, pannes[1:], strict=False)) / math.cos(math.radians(p.angle))

    # -- portiques
    fermes = p.ossature == "treillis"
    bas = {k: round(min(Z(X[k]), Z(X[k + 1])) - p.h_ferme(k), 4) for k in range(len(p.nefs))}
    butees = {}  # nef → abscisses des lignes de butons de membrure inférieure
    for iy, y in enumerate(Y):
        ferme = fermes and 0 < iy < len(Y) - 1  # pignon : portique en profilés, porté par ses potelets
        for n, x in enumerate(X):
            b = c.barre("Poteaux" if n in (0, len(X) - 1) else "Poteaux intérieurs", c.pt(x, y, 0), c.pt(x, y, Z(x)))
            c.appui(c.pt(x, y, 0), p.pied if p.pied == "Encastrement" else "Articulation, torsion bloquée")
        if not ferme:
            for a, b_, za, zb in p.versants():
                bas_, haut = ((a, za), (b_, zb)) if zb >= za else ((b_, zb), (a, za))  # de l'égout vers le faîtage
                b = c.barre("Arbalétriers", c.pt(bas_[0], y, bas_[1]), c.pt(haut[0], y, haut[1]))
                L = math.hypot(b_ - a, zb - za)
                s = [abs(x - bas_[0]) / (b_ - a) * L for x in pannes if a < x < b_]
                if haut[0] < bas_[0]:
                    s = s[::-1]
                interieurs = sorted({0.0, L, *(abs(x - bas_[0]) / (b_ - a) * L for x in X if a < x < b_)})
                c.verif(b, Lcr_y=max(v - u for u, v in zip(interieurs, interieurs[1:], strict=False)), Lcr_z=ecart, Lcr_T=min(L, 2 * ecart) if p.bracons else L, fleche_z=p.fleche_toiture, origine_fleche=fl,
                        maintiens=[MaintienLateral(x=round(v, 4), position="section" if p.bracons and k % 2 else "superieure") for k, v in enumerate(s)])
        else:
            for k in range(len(p.nefs)):
                _ferme(c, p, k, y, pannes, bas[k], butees)
    # -- pannes et sablières
    for x in pannes:
        sabliere = any(abs(x - f) < 1e-6 for f in X)
        role = "Sablières" if sabliere else "Pannes"
        g, d = Z(max(0, x - 0.01)), Z(min(p.largeur, x + 0.01))
        faite = any(abs(x - f) < 1e-6 for f in p.faitages())
        if sabliere or faite or x in (0, p.largeur):
            normale = (0, 0, 1)
        else:
            t = (d - g) / 0.02
            normale = (-t, 0, 1)
        for k, (a, b) in enumerate(zip(Y, Y[1:], strict=False)):
            i = c.barre(role, c.pt(x, a, Z(x)), c.pt(x, b, Z(x)), ARTICULEE, ARTICULEE, normale=normale)
            c.verif(i, fleche_z=p.fleche_toiture, origine_fleche=fl)
            o.toit.append(LigneToit(i, x, a, b))
    # -- poutre au vent
    croix = p.contreventement == "croix"

    def panneau(q00, q01, q10, q11, sens, r0, r1):
        """Contreventement d'un panneau : q00-q11 et q01-q10. Les montants du panneau sont q00-q01 et q10-q11.

        Chaque diagonale aboutit sur son montant à r0 ou r1 m du nœud, là où son gousset trouve la place de se souder : l'excentrement est ainsi dans l'analyse."""
        X_ = {q: np.array(c.m.point(q).xyz) for q in (q00, q01, q10, q11)}

        def retrait(q, vers, r):
            v = X_[vers] - X_[q]
            return c.pt(*(X_[q] + v * min(r, 0.3 * np.linalg.norm(v)) / np.linalg.norm(v)))

        ds = [(retrait(q00, q01, r0), retrait(q11, q10, r1)), (retrait(q01, q00, r1), retrait(q10, q11, r0))]
        A, B, D = (np.array(c.m.point(q).xyz) for q in (q00, q01, q10))
        N = np.cross(B - A, D - A)
        for k, (u, v) in enumerate(ds if croix else [ds[sens % 2]]):
            # ailes boulonnées dans le plan du panneau, une de chaque côté : les deux diagonales d'une croix passent sans se toucher
            normale = np.cross(np.array(c.m.point(v).xyz) - np.array(c.m.point(u).xyz), N if k == 0 else -N)
            i = c.barre("Contreventements", u, v, ARTICULEE, ARTICULEE, normale=normale, traction_seule=croix)
            c.verif(i, deversement="empeche", flexion_negligee="croix de contreventement, fléchie par son seul poids propre." if croix else "")

    for t in bay:
        ya, yb = Y[t - 1], Y[t]
        for s, (a, b) in enumerate(zip(pannes, pannes[1:], strict=False)):  # une maille par intervalle de pannes : aucune diagonale ne croise une panne
            panneau(c.pt(a, ya, Z(a)), c.pt(b, ya, Z(b)), c.pt(a, yb, Z(a)), c.pt(b, yb, Z(b)), s, *(RETRAIT_RIVE if any(abs(v - f) < 1e-6 for f in X) else RETRAIT for v in (a, b)))
    # -- façades de long pan : contreventement, lisses, ouvertures
    occupe = {f: {k + 1 for k in range(len(Y) - 1) for q in p.ouvertures if q.face == f and q.bords[0] < Y[k + 1] and q.bords[1] > Y[k]} for f in ("gauche", "droite")}
    files = [("gauche", 0.0), ("droite", X[-1])] + ([("intérieure", x) for x in X[1:-1]] if p.contreventement_interieur else [])
    for f, x in files:
        libres = [t for t in range(1, len(Y)) if t not in occupe.get(f, set())]
        if not libres:
            raise DonneesInvalides("Une façade n'a aucune travée libre pour son contreventement : déplacez une ouverture.")
        choix = sorted({min(libres, key=lambda u, t=t: (abs(u - t), u)) for t in bay})
        if choix != bay:
            o.notes.append(f"Façade {f} : contreventement déplacé en travée(s) {', '.join(map(str, choix))} à cause des ouvertures.")
        o.travees_cv[f"{f} {x:g}" if f == "intérieure" else f] = choix
        h = Z(x)
        niv = max(1, math.ceil(h / (1.25 * p.entraxe) - 1e-6))
        for t in choix:
            for q in range(niv):
                z0, z1 = h * q / niv, h * (q + 1) / niv
                panneau(c.pt(x, Y[t - 1], z0), c.pt(x, Y[t - 1], z1), c.pt(x, Y[t], z0), c.pt(x, Y[t], z1), q + t, RETRAIT if q else RETRAIT_PIED, RETRAIT_TETE if q == niv - 1 else RETRAIT)
                if q:
                    c.occupes.add(z0)
                    c.barre("Butons", c.pt(x, Y[t - 1], z0), c.pt(x, Y[t], z0), ARTICULEE, ARTICULEE)
    for f, x in files[:2]:
        s = -1 if f == "gauche" else 1
        for k, (a, b) in enumerate(zip(Y, Y[1:], strict=False)):
            q = next((q for q in p.ouvertures if q.face == f and a < q.axe < b), None)
            _facade(c, o, p, f, a, b, q, lambda v, z, x=x: c.pt(x, v, z), Z(x), Z(x), (s, 0, 0), sommet=o.toit)
    # -- pignons
    for f, y, s in (("avant", 0.0, -1), ("arriere", Y[-1], 1)):
        ouv = sorted((q for q in p.ouvertures if q.face == f), key=lambda q: q.axe)
        lignes = [x for x in noeuds_vent if x in X or not any(q.bords[0] - 0.25 < x < q.bords[1] + 0.25 for q in ouv)]
        for x in lignes:
            if x not in X:
                pied = c.pt(x, y, 0)
                b = c.barre("Potelets", pied, c.pt(x, y, Z(x)), [], ARTICULEE if fermes else COULISSANTE, normale=(0, s, 0))
                c.appui(pied, "Articulation, torsion bloquée")
                c.verif(b, fleche_z=p.fleche_lisses, origine_fleche=fl)
        for a, b in zip(lignes, lignes[1:], strict=False):
            dedans = [q for q in ouv if a < q.axe < b]
            if len(dedans) > 1:
                raise DonneesInvalides("Deux ouvertures de pignon entre les mêmes potelets : écartez-les ou réunissez-les.")
            _facade(c, o, p, f, a, b, dedans[0] if dedans else None, lambda v, z, y=y: c.pt(v, y, z), Z(a), Z(b), (0, s, 0))
    # -- fermes : lignes de butons de la membrure inférieure, stabilisées dans les travées contreventées
    for k, xs in butees.items():
        for x in xs:
            stables = {min(max(t, 2), len(Y) - 2) for t in bay}  # entre deux fermes
            for t, (a, b) in enumerate(zip(Y[1:-1], Y[2:-1], strict=False), 2):
                c.barre("Butons", c.pt(x, a, bas[k]), c.pt(x, b, bas[k]), ARTICULEE, ARTICULEE)
                if t in stables:
                    panneau(c.pt(x, a, bas[k]), c.pt(x, a, Z(x)), c.pt(x, b, bas[k]), c.pt(x, b, Z(x)), t, RETRAIT_TETE, RETRAIT_TETE)
    if fermes:
        o.notes.append("Pignons : portiques en profilés portés par les potelets ; les fermes commencent au deuxième portique.")
    for k, mz in enumerate(p.mezzanines):
        _mezzanine(c, o, p, k, mz)
    for k, q in enumerate(p.ponts):
        _pont(c, o, p, k, q)
    c.m.verifications = list(c.param.values())
    if p.bracons:  # les pignons d'un hall à fermes sont des portiques : leurs arbalétriers en ont aussi
        from ..structure.bracons import generer as bracons_

        c.m.bracons = bracons_(c.m)
    c.m.programme = p.model_dump(mode="json")
    c.m.annexe = p.annexe
    a = p.annexe
    c.m.reglages = ReglagesEC3(gamma_m0=a.v("gamma_m0"), gamma_m1=a.v("gamma_m1"), gamma_m2=a.v("gamma_m2"), origine=a.origine("EN 1993-1-1, 6.1(1)"))
    o.modele = c.m
    return o


def _ferme(c: _Chantier, p: Programme, k: int, y: float, pannes: list[float], zb: float, butees: dict) -> None:
    """Ferme de la nef k : membrures continues, montants et diagonales articulés. Les diagonales descendent vers le milieu, tendues sous les charges descendantes."""
    xg, xd = p.files[k], p.files[k + 1]
    xs = [x for x in pannes if xg - 1e-6 <= x <= xd + 1e-6]
    Z = p.cote_toit
    coupes = sorted({xg, xd, *(f for f in p.faitages() if xg < f < xd)})
    n = len(xs) - 1
    lignes = max(1, math.ceil((xd - xg) / 6) - 1)
    choisies = sorted({min(xs[1:-1], key=lambda x: abs(x - (xg + (xd - xg) * i / (lignes + 1)))) for i in range(1, lignes + 1)}) if n > 1 else []
    butees[k] = choisies
    pas = max(b - a for a, b in zip(xs, xs[1:], strict=False)) / math.cos(math.radians(p.angle))
    for a, b in zip(coupes, coupes[1:], strict=False):
        i = c.barre("Membrures supérieures", c.pt(a, y, Z(a)), c.pt(b, y, Z(b)), ARTICULEE if a == xg else [], ARTICULEE if b == xd else [])
        c.verif(i, Lcr_y=pas, Lcr_z=pas, deversement="empeche")
    i = c.barre("Membrures inférieures", c.pt(xg, y, zb), c.pt(xd, y, zb), ARTICULEE, ARTICULEE)
    b = [xg, *choisies, xd]
    c.verif(i, Lcr_y=pas, Lcr_z=max(v - u for u, v in zip(b, b[1:], strict=False)), deversement="empeche", fleche_z=p.fleche_toiture, origine_fleche=p.origine_fleches)
    for q in range(1, n):
        c.barre("Âmes de ferme", c.pt(xs[q], y, zb), c.pt(xs[q], y, Z(xs[q])), ARTICULEE, ARTICULEE, nature="Montant")
    milieu = (xg + xd) / 2
    for q in range(n):
        a, b = xs[q], xs[q + 1]
        u, v = (a, b) if (a + b) / 2 < milieu else (b, a)
        s_, L = math.copysign(1, v - u), abs(v - u)
        # pied et tête écartés du montant voisin, ou de la semelle du poteau : l'excentrement est dans l'analyse et fléchit les membrures
        tete = min(ECART_POTEAU if u in (xg, xd) else ECART_NOEUD, 0.3 * L)
        pied = min(ECART_POTEAU if v in (xg, xd) else ECART_NOEUD, 0.3 * L)
        haut = Z(u + s_ * tete) - zb
        if haut < (L - tete - pied) * math.tan(math.radians(ANGLE_MINI)):  # le nœud de tubes n'est couvert par l'EN 1993-1-8 qu'à partir de 30° (tableau 7.8)
            pied = min(L - tete - haut / math.tan(math.radians(ANGLE_MINI)), 0.3 * L)
        c.barre("Âmes de ferme", c.pt(u + s_ * tete, y, Z(u + s_ * tete)), c.pt(v - s_ * pied, y, zb), ARTICULEE, ARTICULEE, nature="Diagonale")


def _facade(c: _Chantier, o: Ouvrage, p: Programme, face, a, b, q: Ouverture | None, pt, za, zb, normale, sommet=None) -> None:
    """Lisses entre deux montants, avec linteau et jambages autour d'une ouverture."""
    pignon = sommet is None
    retrait = LISSE_HAUTE if pignon else LISSE_HAUTE_LONG_PAN
    niveaux = _niveaux(p, min(za, zb) - (retrait + 0.3), c.occupes)
    fl = {"fleche_z": p.fleche_lisses, "origine_fleche": p.origine_fleches}

    def lisse(u, v, z, role="Lisses"):
        i = c.barre(role, pt(u, z), pt(v, z), ARTICULEE, COULISSANTE if role == "Lisses" else ARTICULEE, normale=normale, nature="Linteau" if role != "Lisses" else "")
        c.verif(i, **fl)
        return i

    # lisse haute, parallèle à la rive : en pignon elle évite de charger l'arbalétrier de travers ; en long pan elle garde le bardage dans le plan des lisses, contre la semelle extérieure des poteaux
    i = c.barre("Lisses", pt(a, za - retrait), pt(b, zb - retrait), ARTICULEE, COULISSANTE, normale=normale)
    c.verif(i, **fl)
    haut = [(za - retrait, zb - retrait, i)]
    if q is None:
        o.facades.append(Panneau(face, a, b, [*((z, z, lisse(a, b, z)) for z in niveaux), *haut]))
        return
    g, d = q.bords
    h = q.hauteur
    dessus = [z for z in niveaux if z > h + 0.4]
    dessous = [z for z in niveaux if z < h - 0.4]
    lin = lisse(a, b, h, "Jambages et linteaux")
    jam = []
    for x in (g, d):
        pied = pt(x, 0)
        if pignon:
            c.appui(pied, "Articulation, torsion bloquée")
            i = c.barre("Jambages et linteaux", pied, pt(x, h), [], COULISSANTE, normale=normale)
        else:  # long pan : le jambage est décalé avec les lisses. L'articulation est à son vrai pied, au bout du bras de levier ; l'appui, dans l'axe des poteaux, reprend l'effort et le moment de ce bras
            c.appui(pied, "Encastrement")
            i = c.barre("Jambages et linteaux", pied, pt(x, h), ARTICULEE, COULISSANTE, normale=normale)
        c.verif(i, **fl)
        jam.append(i)
    sur = [(z, z, lisse(a, b, z)) for z in dessus]
    o.facades.append(Panneau(face, a, g, [*((z, z, lisse(a, g, z)) for z in dessous), (h, h, lin), *sur, *haut]))
    o.facades.append(Panneau(face, g, d, [(h, h, lin), *sur, *haut], q, tuple(jam)))
    o.facades.append(Panneau(face, d, b, [*((z, z, lisse(d, b, z)) for z in dessous), (h, h, lin), *sur, *haut]))


def _mezzanine(c: _Chantier, o: Ouvrage, p: Programme, k: int, mz) -> None:
    xg, xd = p.files[mz.nef - 1], p.files[mz.nef]
    Y = p.portees[mz.portique_debut - 1: mz.portique_fin]
    n = max(1, math.ceil((xd - xg) / mz.entraxe_solives - 1e-6))
    xs = {round(xg + (xd - xg) * i / n, 4) for i in range(n + 1)}
    sup = [round(xg + (xd - xg) * i / (mz.poteaux + 1), 4) for i in range(1, mz.poteaux + 1)]
    xs = sorted(xs | set(sup))
    z = mz.niveau
    fl = {"fleche_z": p.fleche_plancher, "origine_fleche": p.origine_fleches}
    pignons = {0.0, p.portees[-1]} & set(Y)
    if pignons and any(b.groupe == "Potelets" for b in c.m.barres):
        o.notes.append("Mezzanine contre un pignon : sa poutre croise les potelets sans s'y attacher dans le modèle. Décalez-la vers l'intérieur à l'exécution, ou reliez-la.")
    potelets = {(round(c.m.point(b.i).x, 3), c.m.point(b.i).y) for b in c.m.barres if b.groupe in ("Potelets", "Jambages et linteaux")}
    base = sup
    for y in Y:
        sup = [next(v for v in (x, x + 0.4, x - 0.4, x + 0.8) if not any(abs(v - q) < 0.3 and abs(y - t) < 1e-6 for q, t in potelets)) for x in base]  # à côté d'un potelet, jamais dessus
        i = c.barre("Poutres de plancher", c.pt(xg, y, z), c.pt(xd, y, z), ARTICULEE, ARTICULEE)
        c.verif(i, Lcr_y=max(v - u for u, v in zip([xg, *sup, xd], [*sup, xd], strict=False)), Lcr_z=max(v - u for u, v in zip(xs, xs[1:], strict=False)),
                maintiens=[MaintienLateral(x=round(x - xg, 4)) for x in xs[1:-1]], **fl)
        for x in sup:
            c.barre("Poteaux de mezzanine", c.pt(x, y, 0), c.pt(x, y, z), [], ARTICULEE)
            c.appui(c.pt(x, y, 0), "Articulation, torsion bloquée")
    for q, x in enumerate(xs):
        w = ((x - xs[q - 1]) / 2 if q else 0) + ((xs[q + 1] - x) / 2 if q + 1 < len(xs) else 0)
        for a, b in zip(Y, Y[1:], strict=False):
            i = c.barre("Solives", c.pt(x, a, z), c.pt(x, b, z), ARTICULEE, ARTICULEE)
            c.verif(i, **fl)
            o.solives.append((i, a, b, w, k))
    o.notes.append("Mezzanine : le plancher n'est pas compté comme diaphragme et ne maintient pas les solives.")


def _pont(c: _Chantier, o: Ouvrage, p: Programme, k: int, q) -> None:
    Y = p.portees
    for cote, (x, s) in enumerate(((p.files[q.nef - 1], 1), (p.files[q.nef], -1))):
        r = x + s * q.excentrement
        for y in Y:
            i = c.barre("Corbeaux", c.pt(x, y, q.niveau_rail), c.pt(r, y, q.niveau_rail))
            c.verif(i, deversement="fin_libre")
        for t, (a, b) in enumerate(zip(Y, Y[1:], strict=False), 1):
            i = c.barre("Poutres de roulement", c.pt(r, a, q.niveau_rail), c.pt(r, b, q.niveau_rail), ARTICULEE, ARTICULEE)
            c.verif(i, fleche_z=p.fleche_roulement, fleche_y=p.fleche_roulement, origine_fleche=p.origine_fleches, semelle_seule=True)
            o.roulement[(k, cote, t)] = i
    o.notes.append("Pont roulant : fatigue, pression des galets sur l'âme et torsion de la poutre de roulement non traitées.")
