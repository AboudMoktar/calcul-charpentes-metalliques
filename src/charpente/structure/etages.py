"""Bâtiment à étages : axes, niveaux, poteaux, poutres, solives, trémies, planchers, contreventements, appuis, charges et réglages de calcul, à partir de quelques données.

Le résultat est un modèle ordinaire, que l'on analyse et que l'on modifie comme tout autre. Rien n'y est vérifié : les profilés sont ceux que l'utilisateur a choisis, et la proposition de profilés vient ensuite.

Repère : X d'un portique à l'autre poteau (axes A, B, C…), Y le long des solives (axes 1, 2, 3…), niveaux de 0 (sol) à n (toiture). Les solives portent toujours selon Y, sur les poutres dirigées selon X.

Stabilité, au choix :
- « contrevente » : poutres articulées, palées verticales dans les deux directions ;
- « portiques_x » : poutres selon X encastrées sur les poteaux, palées selon Y ;
- « portiques » : poutres encastrées dans les deux directions, sans palée.
Les files intérieures doivent pouvoir s'appuyer sur les palées. C'est le rôle du plancher, et le logiciel ne le suppose jamais : on demande une poutre au vent horizontale dans chaque plancher (« treillis »),
ou une membrane, avec sa matière, son épaisseur et la raison pour laquelle le plancher peut jouer ce rôle.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field

import numpy as np

from .. import __version__
from ..domaine.erreurs import DonneesInvalides
from ..normes import ec1_climat as ec1
from .combinaisons import APLOMB, defaut_aplomb
from .modele import (APPUIS_USUELS, LIAISONS_USUELLES, Appui, Barre, CasCharge, ChargeBarre, ChargePoint, ChargeSurface, GroupeCharges, MaintienLateral, ModeleStructure, Panneau, ParametresBarre, Point, Surface)
from .surfaces import mailles, niveau

SOURCE = "Bâtiment à étages"
SYSTEMES = {"contrevente": "Contreventé dans les deux directions, poutres articulées", "portiques_x": "Portiques selon X, contreventé selon Y", "portiques": "Portiques dans les deux directions"}
PLANCHERS = {"treillis": "Poutre au vent dans chaque plancher", "membrane": "Membrane : dalle ou bac justifié", "aucun": "Aucune raideur : les barres seules"}
PALEES = {"croix": "Croix de tirants, dans les façades et les planchers", "diagonale": "Une diagonale par panneau, tendue ou comprimée"}
ARTICULEE = LIAISONS_USUELLES["Articulée"]
TOL = 1e-3


@dataclass
class Tremie:
    """Vide dans une travée, aux niveaux donnés. Cotes en m depuis le coin (A, 1) de la travée."""

    niveaux: list[int]
    travee_x: int  # 1 : entre A et B
    travee_y: int  # 1 : entre 1 et 2
    x0: float
    x1: float
    y0: float
    y1: float
    g_escalier: float = 0.0  # kN/m² de vide, permanente et exploitation, reportées moitié-moitié sur les deux bords selon X ; 0 : simple vide
    q_escalier: float = 0.0


@dataclass
class Zone:
    """Partie d'un plancher dont l'exploitation diffère : circulation, archives, local technique. Remplace la charge courante, par travées entières."""

    niveaux: list[int]
    travees_x: tuple[int, int]  # de, à, comprises
    travees_y: tuple[int, int]
    q: float
    categorie: str
    libelle: str
    origine: str = ""


@dataclass
class Batiment:
    travees_x: list[float]
    travees_y: list[float]
    hauteurs: list[float]
    materiau: str
    poteau: str
    poutre: str  # selon X
    solive: str
    longeron: str = ""  # barres selon Y dans les files de poteaux ; vide : comme les solives
    contreventement: str = ""
    systeme: str = "contrevente"
    pied: str = "Articulation, torsion bloquée"
    entraxe_solives: float = 3.0  # au plus
    palees: str = "croix"
    position_palees: str = "rives"  # ou « centre »
    plancher: str = "treillis"
    membrane_epaisseur: float = 0.0  # mm
    membrane_materiau: str = ""
    membrane_justification: str = ""
    couches: list[tuple[str, float, str]] = field(default_factory=list)  # (désignation, kN/m² positif, origine)
    couches_toiture: list[tuple[str, float, str]] = field(default_factory=list)
    q: float = 0.0
    categorie: str = "B : bureaux"
    origine_q: str = ""
    q_toiture: float = 0.0
    origine_q_toiture: str = ""
    damier: bool = False
    tremies: list[Tremie] = field(default_factory=list)
    zones: list[Zone] = field(default_factory=list)
    maintien: str = ""  # ce qui tient la semelle supérieure des solives et des poutres articulées ; vide : rien
    fleche: float = 0.0  # L/valeur ; 0 : pas de limite
    origine_fleche: str = ""
    sk: float = 0.0
    altitude_haute: bool = False
    vb: float = 0.0
    terrain: str = "II : herbe, obstacles isolés"
    cpi: tuple[float, ...] = (0.2, -0.3)
    origine_climat: str = ""
    c0: float = 1.0  # coefficient orographique (EN 1991-1-4, 4.3.3) : 1 en terrain plat, plus sur une crête, une falaise ou une colline

    def en_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def lire(cls, d: dict) -> Batiment:
        x = dict(d)
        x["tremies"] = [Tremie(**t) for t in x.get("tremies", [])]
        x["zones"] = [Zone(**{**z, "travees_x": tuple(z["travees_x"]), "travees_y": tuple(z["travees_y"])}) for z in x.get("zones", [])]
        for k in ("couches", "couches_toiture"):
            x[k] = [tuple(c) for c in x.get(k, [])]
        x["cpi"] = tuple(x.get("cpi", (0.2, -0.3)))
        return cls(**x)


@dataclass
class Compte:
    """Ce qui a été fait, et ce que le modèle suppose."""

    axes_x: list[tuple[str, float]]
    axes_y: list[tuple[str, float]]
    niveaux: list[float]
    barres: dict[str, int]
    notes: list[str]


def _lettre(k: int) -> str:
    r = ""
    k += 1
    while k:
        k, x = divmod(k - 1, 26)
        r = chr(65 + x) + r
    return r


def _cumul(v: list[float]) -> list[float]:
    r = [0.0]
    for x in v:
        r.append(round(r[-1] + x, 6))
    return r


def controler_donnees(b: Batiment) -> None:
    pb = []
    for nom, v, lo, hi, n in (("travées selon X", b.travees_x, 1.5, 30, 60), ("travées selon Y", b.travees_y, 1.5, 30, 60), ("hauteurs d'étage", b.hauteurs, 2, 15, 60)):
        if not v:
            pb.append(f"Indiquez au moins une valeur pour les {nom}.")
        elif len(v) > n or any(not lo <= x <= hi for x in v):
            pb.append(f"{nom.capitalize()} : au plus {n} valeurs, entre {lo:g} et {hi:g} m.")
    if b.systeme not in SYSTEMES or b.plancher not in PLANCHERS or b.palees not in PALEES or b.pied not in APPUIS_USUELS:
        pb.append("Système, plancher, palée ou pied de poteau inconnu.")
    if not all((b.materiau, b.poteau, b.poutre, b.solive)):
        pb.append("Choisissez le matériau et les profilés des poteaux, des poutres et des solives.")
    if b.systeme != "portiques" and not b.contreventement:
        pb.append("Choisissez le profilé des contreventements.")
    if b.plancher == "treillis" and not b.contreventement and _treillis_utile(b):
        pb.append("Choisissez le profilé de la poutre au vent des planchers.")
    if b.plancher == "membrane" and (b.membrane_epaisseur <= 0 or not b.membrane_materiau or len(b.membrane_justification.strip()) < 3):
        pb.append("Membrane : indiquez l'épaisseur, la matière, et ce qui permet au plancher de jouer ce rôle (note de calcul, avis technique, fixations).")
    if b.plancher == "aucun" and _treillis_utile(b):
        pb.append("Sans raideur de plancher, les files intérieures ne rejoignent pas les palées : la structure serait instable. Choisissez une poutre au vent, une membrane, ou des portiques dans les deux directions.")
    if not 0.5 <= b.entraxe_solives <= 10:
        pb.append("Entraxe des solives attendu entre 0,5 et 10 m.")
    if b.q < 0 or b.q_toiture < 0 or b.sk < 0 or any(c[1] <= 0 for c in (*b.couches, *b.couches_toiture)):
        pb.append("Les charges se donnent en valeurs positives, vers le bas.")
    n = len(b.hauteurs)
    for t in b.tremies:
        if not t.niveaux or any(not 1 <= k <= n for k in t.niveaux) or not 1 <= t.travee_x <= len(b.travees_x) or not 1 <= t.travee_y <= len(b.travees_y):
            pb.append("Trémie : niveau ou travée inexistant.")
        elif not (0 <= t.x0 < t.x1 <= b.travees_x[t.travee_x - 1] + TOL and 0 <= t.y0 < t.y1 <= b.travees_y[t.travee_y - 1] + TOL) or min(t.x1 - t.x0, t.y1 - t.y0) < 0.3:
            pb.append(f"Trémie de la travée {_lettre(t.travee_x - 1)}–{t.travee_y} : elle doit tenir dans sa travée et mesurer au moins 0,30 m.")
    vues: dict[tuple, int] = {}
    for t in b.tremies:
        for k in t.niveaux:
            c = (k, t.travee_x, t.travee_y)
            if c in vues:
                pb.append(f"Deux trémies dans la même travée au niveau {k} : une seule est prévue.")
            vues[c] = 1
    for z in b.zones:
        if not z.niveaux or any(not 1 <= k < n for k in z.niveaux) or not 1 <= z.travees_x[0] <= z.travees_x[1] <= len(b.travees_x) or not 1 <= z.travees_y[0] <= z.travees_y[1] <= len(b.travees_y):
            pb.append(f"Zone « {z.libelle} » : niveau ou travées inexistants. La toiture n'en reçoit pas.")
    if (b.vb or b.sk) and not b.origine_climat.strip():
        pb.append("Indiquez d'où viennent vb et sk : carte, annexe nationale, étude.")
    if b.c0 <= 0:
        pb.append("Le coefficient orographique c0 est positif : 1 en terrain plat.")
    if b.fleche and not b.origine_fleche.strip():
        pb.append("Indiquez l'origine de la limite de flèche.")
    if pb:
        raise DonneesInvalides(list(dict.fromkeys(pb)))


def _treillis_utile(b: Batiment) -> bool:
    """Des files intérieures ont besoin du plancher pour rejoindre une palée ou un portique."""
    return b.systeme == "contrevente" and (len(b.travees_x) > 1 or len(b.travees_y) > 1) or b.systeme == "portiques_x" and len(b.travees_x) > 1


def generer(base: ModeleStructure, b: Batiment) -> tuple[ModeleStructure, Compte]:
    """Nouveau modèle. Garde de `base` l'annexe nationale, les sols et les réglages ; refuse d'écraser une structure existante qui ne vient pas de ce générateur."""
    controler_donnees(b)
    if base.barres and not base.batiment:
        raise DonneesInvalides("Ce projet contient déjà une structure. Le générateur crée un bâtiment entier : ouvrez un nouveau projet.")
    X, Y, Z = _cumul(b.travees_x), _cumul(b.travees_y), _cumul(b.hauteurs)
    ax, ay = [_lettre(i) for i in range(len(X))], [str(j + 1) for j in range(len(Y))]
    m = ModeleStructure(type_analyse="espace", gravite=base.gravite, annexe=base.annexe, reglages=base.reglages, sols=base.sols, approche_sol=base.approche_sol, batiment=b.en_dict())
    pose = _Pose(m, b, X, Y, Z, ax, ay)
    pose.poteaux()
    for k in range(1, len(Z)):
        pose.plancher(k)
    palees = pose.palees()
    pose.poutres_au_vent()
    m.points, m.barres = list(pose.points.values()), pose.barres
    m.appuis = [Appui(point=pose.noeud(i, j, 0), bloques=APPUIS_USUELS[b.pied]) for i in range(len(X)) for j in range(len(Y))]
    notes = _charger(m, b, pose, X, Y, Z)
    if b.plancher == "membrane":
        _membranes(m, b)
    _reglages(m, b, pose)
    notes = [*_notes(b, palees, pose), *notes]
    n: dict[str, int] = {}
    for x in m.barres:
        n[x.nature] = n.get(x.nature, 0) + 1
    return m, Compte(list(zip(ax, X, strict=True)), list(zip(ay, Y, strict=True)), Z, n, notes)


class _Pose:
    def __init__(self, m, b: Batiment, X, Y, Z, ax, ay):
        self.m, self.b, self.X, self.Y, self.Z, self.ax, self.ay = m, b, X, Y, Z, ax, ay
        self.points: dict[tuple, Point] = {}
        self.barres: list[Barre] = []
        self.n: dict[str, int] = {}
        self.tremies: dict[int, list[list[str]]] = {}  # niveau → coins
        self.genees: list[Tremie] = []  # trémies que les poutres au vent n'ont pas pu éviter
        self.bords: list[tuple[Tremie, int, str, float, float]] = []  # bord selon X d'une trémie : barre, début, fin

    def noeud(self, i, j, k) -> str:
        return self.point(self.X[i], self.Y[j], self.Z[k], f"{self.ax[i]}{self.ay[j]}-{k}")

    def point(self, x, y, z, nom="") -> str:
        c = (round(x, 4), round(y, 4), round(z, 4))
        if c not in self.points:
            if not nom:
                self.n["N"] = self.n.get("N", 0) + 1
                nom = f"N{self.n['N']}"
            self.points[c] = Point(id=nom, x=c[0], y=c[1], z=c[2])
        return self.points[c].id

    def barre(self, nom, i, j, profil, nature, k, articulee=True, **o) -> str:
        a = ARTICULEE if articulee else []
        self.barres.append(Barre(id=nom, i=i, j=j, profil=profil, materiau=self.b.materiau, nature=nature, groupe=f"Niveau_{k}", relache_i=a, relache_j=a, **o))
        return nom

    def suivant(self, prefixe, k) -> str:
        c = f"{prefixe}{k}"
        self.n[c] = self.n.get(c, 0) + 1
        return f"{prefixe}{k}-{self.n[c]}"

    def poteaux(self):
        for k in range(1, len(self.Z)):
            for i in range(len(self.X)):
                for j in range(len(self.Y)):
                    self.barre(f"PO-{self.ax[i]}{self.ay[j]}-{k}", self.noeud(i, j, k - 1), self.noeud(i, j, k), self.b.poteau, "Poteau", k, articulee=False)

    def plancher(self, k):
        b, z = self.b, self.Z[k]
        for j in range(len(self.Y)):
            for i in range(len(b.travees_x)):
                self.barre(f"PX-{self.ax[i]}{self.ay[j]}-{k}", self.noeud(i, j, k), self.noeud(i + 1, j, k), b.poutre, "Poutre", k, articulee=b.systeme == "contrevente")
        for i in range(len(self.X)):
            for j in range(len(b.travees_y)):
                self.barre(f"PY-{self.ax[i]}{self.ay[j]}-{k}", self.noeud(i, j, k), self.noeud(i, j + 1, k), b.longeron or b.solive, "Poutre", k, articulee=b.systeme != "portiques")
        for i, L in enumerate(b.travees_x):
            n = max(1, math.ceil(L / b.entraxe_solives - 1e-9))
            for j, l in enumerate(b.travees_y):  # noqa: E741
                t = next((t for t in b.tremies if k in t.niveaux and (t.travee_x, t.travee_y) == (i + 1, j + 1)), None)
                xs = [L * r / n for r in range(1, n)]
                if t:
                    bords = [x for x in (t.x0, t.x1) if 0.05 < x < L - 0.05]
                    xs = sorted([x for x in xs if min((abs(x - e) for e in bords), default=9) > 0.25] + bords)  # une solive trop près du bord d'une trémie devient ce bord
                xa, xb, ya, yb = (0, 0, 0, 0) if t is None else (0.0 if t.x0 <= 0.05 else t.x0, L if t.x1 >= L - 0.05 else t.x1, 0.0 if t.y0 <= 0.05 else t.y0, l if t.y1 >= l - 0.05 else t.y1)
                x0, y0 = self.X[i], self.Y[j]
                if t:  # chevêtres, sauf là où la trémie touche une poutre
                    for y in (ya, yb):
                        if y in (0.0, l):
                            self.bords.append((t, k, f"PX-{self.ax[i]}{self.ay[j + (y == l)]}-{k}", xa, xb))
                        else:
                            self.bords.append((t, k, self.barre(self.suivant("CH", k), self.point(x0 + xa, y0 + y, z), self.point(x0 + xb, y0 + y, z), b.solive, "Chevêtre", k), 0.0, xb - xa))
                    self.tremies.setdefault(k, []).append([self.point(x0 + x, y0 + y, z) for x in (xa, xb) for y in (ya, yb)])
                for x in xs:
                    morceaux = [(0.0, l)]
                    if t and xa + TOL < x < xb - TOL:
                        morceaux = [q for q in ((0.0, ya), (yb, l)) if q[1] - q[0] > TOL]
                    for a, c in morceaux:
                        self.barre(self.suivant("SO", k), self.point(x0 + x, y0 + a, z), self.point(x0 + x, y0 + c, z), b.solive, "Solive", k)

    def _travees_palees(self, n: int) -> list[int]:
        if self.b.position_palees == "centre":
            return [n // 2]
        return [0] if n < 3 else [0, n - 1]

    def palees(self) -> list[str]:
        """Palées verticales des façades. Rend les travées contreventées."""
        b, r = self.b, []
        if b.systeme == "contrevente":
            for j in {0, len(self.Y) - 1}:
                for i in self._travees_palees(len(b.travees_x)):
                    r.append(f"file {self.ay[j]}, travée {self.ax[i]}–{self.ax[i + 1]}")
                    self._palee((i, j), (i + 1, j))
        if b.systeme in ("contrevente", "portiques_x"):
            for i in {0, len(self.X) - 1}:
                for j in self._travees_palees(len(b.travees_y)):
                    r.append(f"file {self.ax[i]}, travée {self.ay[j]}–{self.ay[j + 1]}")
                    self._palee((i, j), (i, j + 1))
        return sorted(r)

    def _palee(self, p, q):
        for k in range(1, len(self.Z)):
            d = [(self.noeud(*p, k - 1), self.noeud(*q, k))]
            if self.b.palees == "croix":
                d.append((self.noeud(*q, k - 1), self.noeud(*p, k)))
            elif k % 2 == 0:
                d = [(self.noeud(*q, k - 1), self.noeud(*p, k))]
            for i, j in d:
                self.barre(self.suivant("CV", k), i, j, self.b.contreventement, "Contreventement", k, traction_seule=self.b.palees == "croix")

    def poutres_au_vent(self):
        """Dans chaque plancher : une poutre selon Y, qui mène aux palées des files de rive ce que reçoivent les files intérieures selon X, et une selon X pour l'autre direction."""
        b = self.b
        if b.plancher != "treillis" or not _treillis_utile(b):
            return
        nx, ny = len(b.travees_x), len(b.travees_y)
        vides = {(t.travee_x - 1, t.travee_y - 1) for t in b.tremies}
        libre = lambda n, coupe: min(range(n), key=lambda r: (coupe(r), abs(r - n // 2), r))  # noqa: E731  la travée la plus proche du milieu qu'aucune trémie n'occupe
        cases = set()
        if b.systeme == "contrevente" and ny > 1:
            i = libre(nx, lambda r: any((r, j) in vides for j in range(ny)))
            cases |= {(i, j) for j in range(ny)}
        if nx > 1:
            j = libre(ny, lambda r: any((i, r) in vides for i in range(nx)))
            cases |= {(i, j) for i in range(nx)}
        self.genees = [t for t in b.tremies if (t.travee_x - 1, t.travee_y - 1) in cases]
        for k in range(1, len(self.Z)):
            for i, j in sorted(cases):
                d = [((i, j), (i + 1, j + 1)), ((i + 1, j), (i, j + 1))]
                for p, q in d if b.palees == "croix" else d[(i + j) % 2:][:1]:
                    self.barre(self.suivant("PV", k), self.noeud(*p, k), self.noeud(*q, k), b.contreventement, "Contreventement", k, traction_seule=b.palees == "croix")


# ------------------------------------------------------------------ charges


def _charger(m: ModeleStructure, b: Batiment, pose: _Pose, X, Y, Z) -> list[str]:
    notes, n = [], len(Z) - 1
    m.cas = [CasCharge(id="G", nom="Poids propre, planchers, toiture", poids_propre=True, origine="Catalogue des profilés ; couches des planchers")]
    cas_q: dict[str, str] = {}

    def cas(categorie: str, nom: str, origine: str, suffixe="") -> str:
        c = categorie + suffixe
        if c not in cas_q:
            i = f"Q{len(cas_q) + 1}"
            cas_q[c] = i
            m.cas.append(CasCharge(id=i, nom=nom, nature="Exploitation", categorie=categorie, origine=origine, groupe="Damier" if suffixe else ""))
        return cas_q[c]

    for k in range(1, n + 1):
        toit = k == n
        s = Surface(id=f"PL{k}" if not toit else "TOITURE", nom=f"Plancher du niveau {k}" if not toit else "Toiture-terrasse", barres=niveau(m, Z[k]), porteuse=f"PY-A1-{k}", ouvertures=pose.tremies.get(k, []))
        for lib, q, org in (b.couches_toiture if toit else b.couches):
            s.charges.append(ChargeSurface(cas="G", q=-q, libelle=lib, origine=org, source=SOURCE))
        if toit:
            if b.q_toiture:
                s.charges.append(ChargeSurface(cas=cas("H : toits", "Entretien de la toiture", b.origine_q_toiture), q=-b.q_toiture, libelle="Entretien", origine=b.origine_q_toiture, source=SOURCE))
        else:
            _exploitation(m, b, s, k, X, Y, cas)
        usages = {c.categorie for c in m.cas if c.nature == "Exploitation" and any(q.cas == c.id for q in s.charges)}
        s.categorie = usages.pop() if len(usages) == 1 else ""  # un seul usage sur le plancher : connu de la surface, les réductions αA et αn en ont besoin
        m.surfaces.append(s)
    if b.damier and any(c.groupe == "Damier" for c in m.cas):
        m.groupes_charges = [GroupeCharges(nom="Damier", mode="independants")]
        notes.append("Exploitation en damier : une travée X sur deux, décalée d'un niveau à l'autre, ou toutes. Ce n'est pas la recherche de toutes les dispositions ; les combinaisons pires pour deux travées voisines seules n'y sont pas.")
    for t, k, barre, a, z in pose.bords:
        aire = (t.x1 - t.x0) * (t.y1 - t.y0)
        for i, v, lib in (("G", t.g_escalier, "Escalier, permanente"), ("", t.q_escalier, "Escalier, exploitation")):
            if v:
                L = m.longueur(m.barre(barre))
                m.charges_barres.append(ChargeBarre(cas=i or cas(b.categorie, "Exploitation", b.origine_q), barre=barre, q1=round(-v * aire / 2 / (z - a), 6), a=a, b=None if z > L - TOL else z, libelle=lib, origine="Donnée du projet : charge de l'escalier portée moitié-moitié par les deux bords", source=SOURCE))
    if b.sk:
        s = ec1.neige(b.sk, 0.0, m.annexe.v("ce"), m.annexe.v("ct"))
        o = f"{ec1.NORME_NEIGE}, 5.3.2 ; sk = {b.sk:g} kN/m² ({b.origine_climat})"
        m.cas.append(CasCharge(id="N1", nom="Neige sans accumulation", nature="Neige", categorie="Neige, altitude > 1000 m" if b.altitude_haute else "Neige, altitude ≤ 1000 m", origine=o, genere=__version__))
        m.surfaces[-1].charges.append(ChargeSurface(cas="N1", q=-round(s, 6), libelle="Neige", origine=o, source=SOURCE))
        notes.append(f"Neige : s = {s:.2f} kN/m². Accumulations contre un acrotère ou un édicule non traitées.".replace(".", ",", 1))
    if b.vb:
        notes += _vent(m, b, X, Y, Z)
    return notes


def _exploitation(m, b: Batiment, s: Surface, k: int, X, Y, cas) -> None:
    ks = [x for x in mailles(m, s) if not x.ouverte]

    def travee(c, axes):
        return next(r for r in range(len(axes) - 1) if axes[r] - TOL <= c <= axes[r + 1] + TOL)

    place = [(travee((x.contour[:, 0].min() + x.contour[:, 0].max()) / 2, X), travee((x.contour[:, 1].min() + x.contour[:, 1].max()) / 2, Y), list(x.points)) for x in ks]
    reste = place
    for z in b.zones:
        if k not in z.niveaux:
            continue
        ici = [p for p in reste if z.travees_x[0] - 1 <= p[0] <= z.travees_x[1] - 1 and z.travees_y[0] - 1 <= p[1] <= z.travees_y[1] - 1]
        reste = [p for p in reste if p not in ici]
        if ici and z.q:
            s.charges.append(ChargeSurface(cas=cas(z.categorie, z.libelle, z.origine), q=-z.q, libelle=z.libelle, origine=z.origine, source=SOURCE, zone=[p[2] for p in ici]))
    if not b.q or not reste:
        return
    entier = len(reste) == len(place)
    if b.damier and len(X) > 2:
        for r in (0, 1):
            if z_ := [p[2] for p in reste if (p[0] + k) % 2 == r]:
                s.charges.append(ChargeSurface(cas=cas(b.categorie, f"Exploitation, damier {'pair' if not r else 'impair'}", b.origine_q, f" damier {r}"), q=-b.q, libelle="Exploitation", origine=b.origine_q, source=SOURCE, zone=z_))
        return
    s.charges.append(ChargeSurface(cas=cas(b.categorie, "Exploitation", b.origine_q), q=-b.q, libelle="Exploitation", origine=b.origine_q, source=SOURCE, zone=[] if entier else [p[2] for p in reste]))


def _vent(m, b: Batiment, X, Y, Z) -> list[str]:
    """Vent sur les quatre faces et la toiture-terrasse, à qp(h) sur toute la hauteur. Les façades portent d'un poteau à l'autre : chaque poteau reçoit sa largeur."""
    from .climat import Batiment as Vu
    from .climat import _Pose, zones_toiture

    h, Lx, Ly = Z[-1], X[-1], Y[-1]
    p = ec1.pression(b.vb, b.terrain, h, m.annexe.v("rho"), b.c0, m.annexe.v("kl"))
    o = f"{ec1.NORME_VENT}, 7.2 ; vb = {b.vb:g} m/s ({b.origine_climat}), terrain {b.terrain.split(' ')[0]}, qp({h:g} m) = {p.qp:.3f} kN/m²"
    n = len(Z) - 1
    pts = {q.id: q for q in m.points}
    hauts = [(x.id, pts[x.i].x) for x in m.barres if x.groupe == f"Niveau_{n}" and x.nature in ("Solive", "Poutre") and abs(pts[x.i].x - pts[x.j].x) < TOL]
    vu = Vu(0.0, Lx, Lx / 2, 0.0, Ly, 0.0, h, h, 0.0, {}, [], [], hauts)
    pose = _Pose(m, vu, "pannes")
    bx, by = [0.0, *((a + c) / 2 for a, c in zip(X, X[1:], strict=False)), Lx], [0.0, *((a + c) / 2 for a, c in zip(Y, Y[1:], strict=False)), Ly]
    charges, num = [], 0
    for dr in ("+X", "-X", "+Y", "-Y"):
        enx, s = dr[1] == "X", 1 if dr[0] == "+" else -1
        prof, travers = (Lx, Ly) if enx else (Ly, Lx)
        mu, (zt, e) = ec1.murs(h, prof), zones_toiture(vu, dr)
        amont = 0.0 if s > 0 else prof
        cotes = [(((mu[z]), *sorted((amont + s * min(a, prof), amont + s * min(c, prof))))) for z, a, c in (("A", 0, e / 5), ("B", e / 5, e), ("C", e, math.inf)) if a < prof]
        for jeu_n, jeu in enumerate(ec1.versants_0(0.0), 1):
            for ci in b.cpi:
                num += 1
                i = f"V{num}"
                m.cas.append(CasCharge(id=i, nom=f"Vent {dr}, toiture {jeu_n}, cpi {ci:+.1f}".replace(".", ","), nature="Vent", categorie="Vent", origine=o, genere=__version__))
                pose.toiture(i, [((jeu[z] - ci) * p.qp, *q) for z, *q in zt])
                for k in range(1, n + 1):
                    for r, lettre in enumerate(_lettre(x) for x in range(len(X))):
                        for c in range(len(Y)):
                            for face, au_bord in (("x0", r == 0), ("x1", r == len(X) - 1), ("y0", c == 0), ("y1", c == len(Y) - 1)):
                                if not au_bord:
                                    continue
                                sens = 1.0 if face[1] == "0" else -1.0  # vers l'intérieur
                                bande = (by[c], by[c + 1]) if face[0] == "x" else (bx[r], bx[r + 1])
                                if (face[0] == "x") == enx:  # face au vent ou sous le vent
                                    q = (mu["D"] if (face[1] == "0") == (s > 0) else mu["E"]) - ci
                                    q *= bande[1] - bande[0]
                                else:
                                    q = sum((z[0] - ci) * max(0.0, min(bande[1], z[2]) - max(bande[0], z[1])) for z in cotes)
                                if abs(q) > 1e-9:
                                    charges.append(ChargeBarre(cas=i, barre=f"PO-{lettre}{c + 1}-{k}", direction=face[0], q1=round(sens * q * p.qp, 6), libelle="Vent sur façade", origine=o, source=SOURCE))
    m.charges_barres = [*m.charges_barres, *charges, *(c.model_copy(update={"source": SOURCE, "libelle": "Vent sur toiture", "origine": o}) for c in pose.charges)]
    r = [f"Vent : qp = {p.qp:.3f} kN/m² à {h:g} m, pris sur toute la hauteur, côté sûr (EN 1991-1-4, 7.2.2). Les façades portent d'un poteau à l'autre ; lisses et bardage ne sont pas modélisés.".replace(".", ",", 1),
         "Orographie : " + ("c0 = 1, terrain plat. Sur une crête, une falaise ou une colline, saisissez le coefficient de 4.3.3 : 1,15 augmente déjà la pression d'environ un quart." if b.c0 == 1 else f"c0 = {b.c0:g}, donné par l'utilisateur ({b.origine_climat}).".replace(".", ",", 1)),
         "Vent non traité : frottement, acrotères, ouvertures dominantes, défaut de corrélation des façades (non déduit, côté sûr), forme du bâtiment autre que rectangulaire."]
    if h >= 15:
        r.append("Hauteur de 15 m ou plus : le coefficient structural cscd = 1 est à justifier (EN 1991-1-4, section 6).")
    return r


# ------------------------------------------------------------------ planchers et réglages


def _membranes(m: ModeleStructure, b: Batiment) -> None:
    for s in m.surfaces:
        for x in mailles(m, s):
            if x.ouverte:
                continue
            c = x.contour
            lo, hi = c.min(axis=0), c.max(axis=0)
            coins = [next(p for p, v in zip(x.points, c, strict=True) if abs(v[0] - a) < TOL and abs(v[1] - e) < TOL) for a, e in ((lo[0], lo[1]), (hi[0], lo[1]), (hi[0], hi[1]), (lo[0], hi[1]))]
            m.panneaux.append(Panneau(id=m.libre("DI", "panneaux"), points=coins, epaisseur=b.membrane_epaisseur, materiau=b.membrane_materiau, maille=float(max(hi[:2] - lo[:2])), nature="Diaphragme", membrane=b.membrane_justification.strip()))


def _reglages(m: ModeleStructure, b: Batiment, pose: _Pose) -> None:
    from .analytique import _Nuage

    nuage = _Nuage({p.id: p for p in m.points})
    solives = {x.i for x in m.barres if x.nature == "Solive"} | {x.j for x in m.barres if x.nature == "Solive"}
    for x in m.barres:
        if x.nature not in ("Poutre", "Solive", "Chevêtre"):
            continue
        v = ParametresBarre(barre=x.id)
        if b.fleche:
            v.fleche_z, v.origine_fleche = b.fleche, b.origine_fleche
        if x.relache_i and b.maintien:
            v.deversement = "empeche"
        elif b.plancher != "aucun":
            v.maintiens = [MaintienLateral(x=round(t, 6), position="superieure") for t, p in nuage.sur(x) if p in solives and TOL < t < m.longueur(x) - TOL]
        if v != ParametresBarre(barre=x.id):
            m.verifications.append(v)
    if b.plancher == "membrane":
        return  # avec des panneaux, seul le premier ordre est disponible : la stabilité d'ensemble reste à justifier, et le bilan le dit
    m.options.second_ordre = True  # un bâtiment à étages a souvent αcr < 10, même contreventé


def _notes(b: Batiment, palees: list[str], pose: _Pose) -> list[str]:
    r = [f"Stabilité : {SYSTEMES[b.systeme].lower()}." + (f" Palées : {' ; '.join(palees)}." if palees else "")]
    if b.plancher == "treillis" and _treillis_utile(b):
        r.append("Planchers : une poutre au vent par direction et par niveau. Ses diagonales passent sous les solives sans y être attachées : les croisements signalés au contrôle sont voulus. La raideur de la dalle ou du bac n'est pas comptée.")
        portees = " et ".join(f"{sum(t):g} m".replace(".", ",") for t in ([b.travees_x, b.travees_y] if b.systeme == "contrevente" else [b.travees_x]))
        r.append(f"Palées en façade seulement : les poutres au vent des planchers franchissent {portees}. Sur un bâtiment long, ajoutez des palées intérieures ou un joint : l'analyse refuse l'ossature si elle flambe.")
    if b.plancher == "membrane":
        r.append(f"Planchers : membranes de {b.membrane_epaisseur:g} mm, {b.membrane_materiau}, souples dans leur plan selon leur matière, jamais infiniment rigides. Justification donnée : {b.membrane_justification.strip()}. Leurs fixations ne sont pas vérifiées, et l'analyse se limite au premier ordre : αcr n'est pas calculé.")
    r.append(f"Solives et poutres articulées : semelle supérieure tenue sur toute la longueur par « {b.maintien} »." if b.maintien else "Solives : aucun maintien latéral supposé entre leurs appuis. Poutres : semelle supérieure tenue au droit des solives.")
    r.append("Poutres et solives calculées en acier seul : aucune action mixte avec la dalle.")
    if b.systeme != "contrevente":
        r.append("Assemblages poutre-poteau supposés rigides : à concevoir comme tels, et à classer.")
    if b.tremies:
        r.append(f"{sum(len(t.niveaux) for t in b.tremies)} trémie(s), avec leurs chevêtres.")
    for t in pose.genees:
        r.append(f"À CORRIGER : la poutre au vent des planchers {', '.join(map(str, t.niveaux))} passe dans la travée {_lettre(t.travee_x - 1)}{t.travee_y}, qui contient une trémie. Aucune travée libre n'a été trouvée : déplacez ces diagonales, elles traverseraient le vide.")
    return r


# ------------------------------------------------------------------ défaut d'aplomb, étage par étage


def poser_aplomb(m: ModeleStructure, P: dict, M: dict) -> str:
    """Forces horizontales équivalentes à chaque plancher : φ fois la charge verticale que ce plancher apporte à chaque nœud de poteau, diagonales comprises (EN 1993-1-1, 5.3.2(7) et figure 5.4). Cas X_AX et X_AY, comme pour les halls."""
    from .combinaisons import generer as combiner
    from .resultats import analyser

    m.cas = [c for c in m.cas if c.categorie != APLOMB]
    ids = {c.id for c in m.cas}
    m.combinaisons = [c for c in m.combinaisons if set(c.facteurs) <= ids]
    m.charges_points = [c for c in m.charges_points if c.cas in ids]
    poteaux = [x for x in m.barres if x.nature == "Poteau"]
    pts = {p.id: np.array(p.xyz, float) for p in m.points}
    montent = []  # (barre, nœud bas, nœud haut, bout bas, sinus) : poteaux et diagonales, qui portent ensemble la charge verticale
    for x in m.barres:
        d = pts[x.j] - pts[x.i]
        if abs(d[2]) > TOL:
            montent.append((x.id, x.i, x.j, 0, abs(d[2]) / np.linalg.norm(d)) if d[2] > 0 else (x.id, x.j, x.i, 1, abs(d[2]) / np.linalg.norm(d)))
    plan = {(m.point(x.i).x, m.point(x.i).y) for x in poteaux}
    h = max(m.point(x.j).z for x in poteaux) - min(m.point(x.i).z for x in poteaux)
    phi = {"X": defaut_aplomb(h, len({p[0] for p in plan}), m.annexe.v("phi0")), "Y": defaut_aplomb(h, len({p[1] for p in plan}), m.annexe.v("phi0"))}
    x = m.model_copy(deep=True)
    x.combinaisons = m.combinaisons or combiner(m)[:1]
    o = x.options
    o.second_ordre = o.charge_critique = o.grands_deplacements = False
    o.modes = 0
    x.combinaisons = x.combinaisons[:1]
    r = analyser(x, P, M)
    for c in list(m.cas):
        if c.nature not in ("Permanente", "Exploitation", "Neige"):
            continue
        k = r.cas.index(c.id)
        apport: dict[str, float] = {}
        for b, bas, haut, bout, s in montent:
            t = r._t[b]
            v = s * (float(r.extremites[k, t[0], 0]) if bout == 0 else -float(r.extremites[k, t[-1], 6]))  # compression positive, au bout bas
            apport[haut] = apport.get(haut, 0.0) + v
            apport[bas] = apport.get(bas, 0.0) - v
        for axe in "XY":
            m.cas.append(CasCharge(id=f"{c.id}_A{axe}", nom=f"Défaut d'aplomb selon {axe}, sous {c.id}", nature="Autre", origine=phi[axe][1], categorie=APLOMB))
            for b in poteaux:
                v = apport[b.j]  # ce que ce plancher ajoute
                if v > 1e-6:
                    m.charges_points.append(ChargePoint(source="Défaut d'aplomb", cas=f"{c.id}_A{axe}", point=b.j, **{f"f{axe.lower()}": round(phi[axe][0] * v, 6)}))
    return " ; ".join(f"selon {a} : φ = 1/{1 / phi[a][0]:.0f}" for a in "XY")


def preparer(m: ModeleStructure, P: dict, M: dict) -> str:
    """Défauts d'aplomb, combinaisons, puis choix de celles qui peuvent gouverner : le même chemin que lorsqu'on les refait après une modification."""
    from .selection import regenerer, tracer

    m.combinaisons = []
    tracer(m, "complete" if m.panneaux else "determinantes", 0, {"genre": "etages"})
    m.combinaisons = []
    return regenerer(m, P, M) + "."
