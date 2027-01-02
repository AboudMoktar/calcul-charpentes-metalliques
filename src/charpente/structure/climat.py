"""Neige et vent d'un bâtiment à deux versants (ou toiture-terrasse), appliqués aux barres du modèle.

Pressions de normes.ec1_climat, réparties par largeur portée : poteaux de façade, puis arbalétriers ou pannes au choix. Chaque limite de zone tombe à sa
vraie place sur la barre. Vent sur les pignons : résultante donnée, non appliquée, car le chemin de cet effort dépend du contreventement.
"""

from __future__ import annotations

import itertools
import math
from collections import defaultdict
from dataclasses import dataclass, field

from .. import __version__
from ..domaine.erreurs import DonneesInvalides
from ..normes import ec1_climat as ec1
from .modele import CasCharge, ChargeBarre, ModeleStructure

TOL = 1e-3
VERSANT = ("Arbalétrier", "Traverse")


@dataclass
class Batiment:
    x0: float
    x1: float
    xf: float  # faîtage
    y0: float
    y1: float
    sol: float
    he: float  # hauteur à l'égout, au faîtage, depuis le sol
    hf: float
    pente: float  # degrés
    portiques: dict[float, tuple[float, float]]  # y du portique → bande portée
    poteaux: list[tuple[str, int, float]]  # barre, côté (-1, 1), y
    arbaletriers: list[tuple[str, float]]
    pannes: list[tuple[str, float]]  # barre, x
    sans_vent: list[str] = field(default_factory=list)  # poteaux de long pan hors d'un portique : la façade portée par les portiques ne les charge pas


def batiment(m: ModeleStructure, longueur: float | None = None, entraxe: float | None = None) -> Batiment:
    """Lit la géométrie du bâtiment dans le modèle. Portiques parallèles à X, faîtage selon Y."""
    P = {p.id: p.xyz for p in m.points}
    pot = [(b, P[b.i], P[b.j]) for b in m.barres if b.nature == "Poteau"]
    pot = [(b, i, j) for b, i, j in pot if math.dist(i[:2], j[:2]) < TOL]
    arb = [(b, P[b.i], P[b.j]) for b in m.barres if b.nature in VERSANT and abs(P[b.i][1] - P[b.j][1]) < TOL and abs(P[b.i][0] - P[b.j][0]) > TOL]
    if not pot or not arb:
        raise DonneesInvalides("Il faut des barres de nature « Poteau » verticales, et « Arbalétrier » ou « Traverse » dans des plans parallèles à X.")
    x0, x1 = min(i[0] for _, i, _ in pot), max(i[0] for _, i, _ in pot)
    if x1 - x0 < TOL:
        raise DonneesInvalides("Les poteaux sont tous dans le même plan : le bâtiment n'a pas de largeur.")
    bouts = [p for _, i, j in arb for p in (i, j)]
    sol, zf = min(min(i[2], j[2]) for _, i, j in pot), max(p[2] for p in bouts)
    hauts = [p for p in bouts if p[2] > zf - TOL]
    ze = [p[2] for p in bouts if abs(p[0] - x0) < TOL or abs(p[0] - x1) < TOL]
    if not ze or min(p[0] for p in bouts) < x0 - TOL or max(p[0] for p in bouts) > x1 + TOL:
        raise DonneesInvalides("La toiture doit aller d'une file de poteaux de façade à l'autre, sans débord.")
    if max(ze) - min(ze) > 0.01:
        raise DonneesInvalides("Les deux égouts doivent être à la même hauteur.")
    he, plat = ze[0], zf - ze[0] < 0.01
    xf = (x0 + x1) / 2 if plat else sum(p[0] for p in hauts) / len(hauts)
    if not plat and (abs(xf - (x0 + x1) / 2) > 0.01 or any(abs(p[0] - xf) > 0.01 for p in hauts)):
        raise DonneesInvalides("Toiture à deux versants symétriques attendue.")
    toit = lambda x: he + (zf - he) * (1 - abs(x - xf) / (xf - x0))  # noqa: E731
    if any(abs(p[2] - toit(p[0])) > 0.02 for p in bouts):
        raise DonneesInvalides("Les arbalétriers doivent suivre deux versants plans.")
    ys = sorted({round(i[1], 4) for _, i, _ in arb})
    if len(ys) == 1:
        if not longueur or not entraxe:
            raise DonneesInvalides("Un seul portique : indiquez la longueur du bâtiment et l'entraxe des portiques.")
        if entraxe > longueur:
            raise DonneesInvalides("L'entraxe dépasse la longueur du bâtiment.")
        y0, y1 = ys[0] - longueur / 2, ys[0] + longueur / 2
        bandes = {ys[0]: (ys[0] - entraxe / 2, ys[0] + entraxe / 2)}
    else:
        y0, y1 = ys[0], ys[-1]
        c = [y0, *((a + b) / 2 for a, b in zip(ys, ys[1:], strict=False)), y1]
        bandes = {y: (c[k], c[k + 1]) for k, y in enumerate(ys)}
    facade = [(b.id, -1 if abs(i[0] - x0) < TOL else 1, round(i[1], 4)) for b, i, _ in pot if min(abs(i[0] - x0), abs(i[0] - x1)) < TOL and round(i[1], 4) in bandes]
    hors = [b.id for b, i, _ in pot if min(abs(i[0] - x0), abs(i[0] - x1)) < TOL and round(i[1], 4) not in bandes and len(ys) > 1]
    pa = []
    for b in m.barres:
        i, j = P[b.i], P[b.j]
        if b.nature == "Panne" and abs(i[0] - j[0]) < TOL and abs(i[2] - j[2]) < TOL and abs(i[2] - toit(i[0])) < 0.05:
            pa.append((b.id, round(i[0], 4)))
    return Batiment(x0, x1, xf, y0, y1, sol, he - sol, zf - sol, math.degrees(math.atan2(zf - he, xf - x0)), bandes, facade, [(b.id, round(i[1], 4)) for b, i, _ in arb], pa, hors)


@dataclass
class Reglages:
    vb: float = 0.0
    terrain: str = "II : herbe, obstacles isolés"
    rho: float = 1.25
    c0: float = 1.0
    directions: tuple[str, ...] = ("+X", "-X", "+Y", "-Y")
    cpi: tuple[float, ...] = (0.2, -0.3)
    sk: float = 0.0
    ce: float = 1.0
    ct: float = 1.0
    retenue: bool = False
    altitude_haute: bool = False  # plus de 1000 m
    porteurs: str = "arbaletriers"  # ou « pannes »
    longueur: float | None = None
    entraxe: float | None = None
    origine: str = ""  # carte et annexe nationale d'où viennent vb et sk


@dataclass
class ResultatClimat:
    modele: ModeleStructure
    cas: list[CasCharge]
    notes: list[str] = field(default_factory=list)


def zones_toiture(B: Batiment, direction: str) -> tuple[list[tuple[str, float, float, float, float]], float]:
    """Rectangles (zone, x0, x1, y0, y1) en plan et la dimension e = min(b ; 2h)."""
    d, L, h = B.x1 - B.x0, B.y1 - B.y0, B.hf
    r = []
    if direction in ("+X", "-X"):
        e, plat = min(L, 2 * h), B.pente < 5
        s = 1 if direction == "+X" else -1
        o = B.x0 if s > 0 else B.x1  # rive au vent
        X = lambda a, b: tuple(sorted((o + s * a, o + s * b)))  # noqa: E731
        q = min(e / 4, L / 2)
        lim = d if plat else d / 2
        a = min(e / 10, lim)
        r += [("F", *X(0, a), B.y0, B.y0 + q), ("F", *X(0, a), B.y1 - q, B.y1), ("G", *X(0, a), B.y0 + q, B.y1 - q)]
        if plat:
            c = min(e / 2, d)
            r += [("H", *X(a, c), B.y0, B.y1), ("I", *X(c, d), B.y0, B.y1)]
        else:
            j = min(d / 2 + e / 10, d)
            r += [("H", *X(a, d / 2), B.y0, B.y1), ("J", *X(d / 2, j), B.y0, B.y1), ("I", *X(j, d), B.y0, B.y1)]
    else:
        e = min(d, 2 * h)
        s = 1 if direction == "+Y" else -1
        o = B.y0 if s > 0 else B.y1
        Y = lambda a, b: tuple(sorted((o + s * min(a, L), o + s * min(b, L))))  # noqa: E731
        q = min(e / 4, d / 2)
        r += [("F", B.x0, B.x0 + q, *Y(0, e / 10)), ("F", B.x1 - q, B.x1, *Y(0, e / 10)), ("G", B.x0 + q, B.x1 - q, *Y(0, e / 10)), ("H", B.x0, B.x1, *Y(e / 10, e / 2)), ("I", B.x0, B.x1, *Y(e / 2, L))]
    return [z for z in r if z[2] - z[1] > 1e-9 and z[4] - z[3] > 1e-9], e


def _moyennes(rects, axe, t0, t1, b0, b1) -> list[tuple[float, float, float]]:
    """Coefficient intégré sur la largeur [b0, b1], par tronçons de [t0, t1] le long de l'axe (0 : x, 1 : y). Rend (début, fin, ∫ c)."""
    c = sorted({t0, t1, *(v for z in rects for v in z[1 + 2 * axe: 3 + 2 * axe] if t0 < v < t1)})
    r = []
    for a, b in zip(c, c[1:], strict=False):
        if b - a < 1e-6:
            continue
        m = (a + b) / 2
        s = sum(z[0] * max(0.0, min(b1, z[4 - 2 * axe]) - max(b0, z[3 - 2 * axe])) for z in rects if z[1 + 2 * axe] <= m <= z[2 + 2 * axe])
        if r and abs(r[-1][2] - s) < 1e-9:
            r[-1] = (r[-1][0], b, s)
        else:
            r.append((a, b, s))
    return r


class _Pose:
    def __init__(self, m: ModeleStructure, B: Batiment, porteurs: str):
        self.m, self.B, self.porteurs = m, B, porteurs
        self.P = {p.id: p.xyz for p in m.points}
        self.charges: list[ChargeBarre] = []
        self.notes: list[str] = []
        if porteurs == "pannes":
            if not B.pannes:
                raise DonneesInvalides("Aucune panne sur la toiture : choisissez les arbalétriers.")
            xs = sorted({x for _, x in B.pannes})
            if abs(xs[0] - B.x0) > 0.01 or abs(xs[-1] - B.x1) > 0.01:
                raise DonneesInvalides("Des pannes sont attendues jusqu'aux deux égouts.")
            self.bandes = self._largeurs()
            couvert, entier = sum((t - s) * (d - g) for v in self.bandes.values() for s, t, g, d in v), (B.x1 - B.x0) * (B.y1 - B.y0)
            if abs(couvert - entier) > 1e-3 * entier:
                raise DonneesInvalides(f"Les pannes ne portent que {couvert:.1f} m² des {entier:.1f} m² de la toiture, vus en plan : une partie de la neige et du vent serait perdue. Prolongez les pannes jusqu'aux pignons, ou choisissez les arbalétriers.")
        else:
            self.travees = self._travees()
            y0, y1 = min(v[0] for v in B.portiques.values()), max(v[1] for v in B.portiques.values())
            if len(B.portiques) > 1:  # pannes et poteaux disent aussi jusqu'où va le bâtiment : un pignon dont les arbalétriers manquent ne le raccourcit pas
                Y = [self.P[n][1] for b, *_ in (*B.pannes, *B.poteaux) for n in (m.barre(b).i, m.barre(b).j)]
                y0, y1 = min([y0, *Y]), max([y1, *Y])
            couvert, entier = sum((t - s) * (d - g) for v in self.travees.values() for s, t, g, d in v), (B.x1 - B.x0) * (y1 - y0)
            if abs(couvert - entier) > 1e-3 * entier:
                raise DonneesInvalides(f"Les arbalétriers ne portent que {couvert:.1f} m² des {entier:.1f} m² de la toiture, vus en plan : une partie de la neige et du vent serait perdue. Une bande de toiture n'a aucun arbalétrier.")
        self.facades = self._facades()

    def _bandes_y(self, ys: list[float]) -> dict[float, tuple[float, float]]:
        """Largeur portée le long du bâtiment par chaque portique présent, à mi-distance de ses voisins. Avec un seul portique dans le modèle, l'entraxe donné."""
        B = self.B
        if len(B.portiques) == 1:
            return dict(B.portiques)
        c = [B.y0, *((u + v) / 2 for u, v in zip(ys, ys[1:], strict=False)), B.y1]
        return {y: (c[k], c[k + 1]) for k, y in enumerate(ys)}

    def _travees(self) -> dict[str, list[tuple[float, float, float, float]]]:
        """Bande portée par chaque arbalétrier : (x début, x fin, y gauche, y droite), entre les seuls portiques qui ont un arbalétrier à cet endroit. Un arbalétrier interrompu charge ses voisins."""
        arb = [(b, y, *sorted(self.P[k][0] for k in (self.m.barre(b).i, self.m.barre(b).j))) for b, y in self.B.arbaletriers]
        coupes = sorted({round(x, 6) for _, _, a, z in arb for x in (a, z)})
        r = {b: [] for b, *_ in arb}
        for a, z in zip(coupes, coupes[1:], strict=False):
            ici = [(y, b) for b, y, u, v in arb if u < (a + z) / 2 < v]
            bandes = self._bandes_y(sorted({y for y, _ in ici}))
            for y, b in ici:
                g, d = bandes[y]
                if (n := sum(y == w for w, _ in ici)) > 1:
                    g, d = y + (g - y) / n, y + (d - y) / n
                if r[b] and abs(r[b][-1][1] - a) < 1e-9 and r[b][-1][2:] == (g, d):
                    r[b][-1] = (r[b][-1][0], z, g, d)
                else:
                    r[b].append((a, z, g, d))
        return r

    def _facades(self) -> dict[str, tuple[float, float]]:
        """Largeur de façade portée par chaque poteau, entre les seuls poteaux présents de ce côté. Un poteau supprimé pour un portail charge ses voisins."""
        r: dict[str, tuple[float, float]] = {}
        for cote in (-1, 1):
            siens = [(b, y) for b, c, y in self.B.poteaux if c == cote]
            if self.B.poteaux and not siens:
                raise DonneesInvalides(f"Aucun poteau ne porte la façade de {'gauche' if cote < 0 else 'droite'} : son vent serait perdu.")
            bandes = self._bandes_y(sorted({y for _, y in siens})) if siens else {}
            for y in bandes:
                h = sorted((min(z), max(z)) for b, w in siens if w == y for z in ([self.P[k][2] for k in (self.m.barre(b).i, self.m.barre(b).j)],))
                if any(c[0] > a[1] + 0.01 for a, c in itertools.pairwise(h)) or h[-1][1] < self.B.sol + self.B.he - 0.05:
                    raise DonneesInvalides(f"Façade à y = {y:g} m : les poteaux ne montent pas sans interruption jusqu'à l'égout. Le vent de la partie manquante serait perdu.".replace(".", ",", 1))
                if h[0][0] > self.B.sol + 0.05:
                    self.notes.append(f"Façade à y = {y:g} m : le poteau commence {h[0][0] - self.B.sol:.2f} m au-dessus du sol. Le vent sur la partie du bas est NON APPLIQUÉ.".replace(".", ",", 2))
            r |= {b: bandes[y] for b, y in siens}
        return r

    def _largeurs(self) -> dict[str, list[tuple[float, float, float, float]]]:
        """Bande portée par chaque panne : (y début, y fin, x gauche, x droite), à mi-distance des pannes présentes à cet endroit. Deux travées peuvent avoir des pannes différentes, et une trémie en interrompre."""
        B = self.B
        pa = [(b, x, *sorted(self.P[k][1] for k in (self.m.barre(b).i, self.m.barre(b).j))) for b, x in B.pannes]
        coupes = sorted({round(y, 6) for _, _, a, z in pa for y in (a, z)})
        rang, r = {y: k for k, y in enumerate(coupes)}, {b: [] for b, *_ in pa}
        for k, (a, z) in enumerate(zip(coupes, coupes[1:], strict=False)):
            ici = sorted((x, b) for b, x, u, v in pa if rang[round(u, 6)] <= k < rang[round(v, 6)])
            xs = sorted({x for x, _ in ici})
            c = [B.x0, *((u + v) / 2 for u, v in zip(xs, xs[1:], strict=False)), B.x1]
            for x, b in ici:
                q, n = xs.index(x), sum(x == w for w, _ in ici)  # deux pannes confondues se partagent la bande
                g, d = c[q], c[q + 1]
                g, d = (g, d) if n == 1 else (x + (g - x) / n, x + (d - x) / n)
                if r[b] and abs(r[b][-1][1] - a) < 1e-9 and r[b][-1][2:] == (g, d):
                    r[b][-1] = (r[b][-1][0], z, g, d)
                else:
                    r[b].append((a, z, g, d))
        return r

    def _reparties(self, cas, barre, morceaux, axe, vecteur):
        """morceaux : (t0, t1, intensité) en coordonnée globale `axe` ; vecteur : composantes par unité d'intensité."""
        b = self.m.barre(barre)
        i, j = self.P[b.i], self.P[b.j]
        L, D = math.dist(i, j), j[axe] - i[axe]
        for t0, t1, q in morceaux:
            a, z = sorted(((t0 - i[axe]) / D * L, (t1 - i[axe]) / D * L))
            if abs(q) < 1e-9 or z - a < 1e-6:
                continue
            for d, v in zip("xyz", vecteur, strict=True):
                if abs(v * q) > 1e-9:
                    self.charges.append(ChargeBarre(source="Climat", cas=cas, barre=barre, direction=d, q1=round(v * q, 6), a=round(max(a, 0), 6), b=None if z > L - 1e-6 else round(z, 6)))

    def toiture(self, cas, rects):
        """rects : (pression nette, x0, x1, y0, y1). La pression agit perpendiculairement au versant."""
        B, al = self.B, math.radians(self.B.pente)
        for cote, a0, a1 in ((-1, B.x0, B.xf), (1, B.xf, B.x1)):
            v = (-cote * math.sin(al), 0.0, -math.cos(al))  # vers l'intérieur
            if self.porteurs == "pannes":
                for b, _ in B.pannes:
                    for y0, y1, g, d in self.bandes[b]:
                        b0, b1 = max(g, a0), min(d, a1)
                        if b1 - b0 > 1e-6:
                            self._reparties(cas, b, [(s, t, c / math.cos(al)) for s, t, c in _moyennes(rects, 1, y0, y1, b0, b1)], 1, v)
            else:
                for b, _ in B.arbaletriers:
                    for x0, x1, g, d in self.travees[b]:
                        x = (max(x0, a0), min(x1, a1))
                        if x[1] - x[0] > 1e-6:
                            self._reparties(cas, b, _moyennes(rects, 0, *x, g, d), 0, v)

    def murs(self, cas, pression):
        """pression(côté, y0, y1) : intégrale de la pression nette sur la bande, positive vers l'intérieur."""
        for b, cote, _ in self.B.poteaux:
            q = pression(cote, *self.facades[b])
            i, j = (self.P[k] for k in (self.m.barre(b).i, self.m.barre(b).j))
            self._reparties(cas, b, [(min(i[2], j[2]), max(i[2], j[2]), q)], 2, (-cote, 0.0, 0.0))

    def neige(self, cas, gauche: float, droite: float):
        B = self.B
        for s, a0, a1 in ((gauche, B.x0, B.xf), (droite, B.xf, B.x1)):
            if not s:
                continue
            if self.porteurs == "pannes":
                for b, _ in B.pannes:
                    morceaux = [(y0, y1, min(d, a1) - max(g, a0)) for y0, y1, g, d in self.bandes[b]]
                    if len(morceaux) == 1:
                        if morceaux[0][2] > 1e-6:
                            self.charges.append(ChargeBarre(source="Climat", cas=cas, barre=b, direction="z", q1=round(-s * morceaux[0][2], 6)))
                    else:
                        self._reparties(cas, b, [(y0, y1, s * e) for y0, y1, e in morceaux if e > 1e-6], 1, (0.0, 0.0, -1.0))
            else:
                for b, x0, x1, w in ((b, x0, x1, d - g) for b, _ in B.arbaletriers for x0, x1, g, d in self.travees[b]):
                    i, j = (self.P[k] for k in (self.m.barre(b).i, self.m.barre(b).j))
                    x = (max(x0, a0), min(x1, a1))
                    if x[1] - x[0] > 1e-6:
                        L = math.dist(i, j)
                        a, z = sorted(((x[0] - i[0]) / (j[0] - i[0]) * L, (x[1] - i[0]) / (j[0] - i[0]) * L))
                        self.charges.append(ChargeBarre(source="Climat", cas=cas, barre=b, direction="z", repere="projete", q1=round(-s * w, 6), a=round(max(a, 0), 6), b=None if z > L - 1e-6 else round(z, 6)))


def generer(m: ModeleStructure, r: Reglages, remplacer: bool = True) -> ResultatClimat:
    """Ajoute les cas de neige et de vent au modèle. `remplacer` retire d'abord les cas générés auparavant."""
    if not r.vb and not r.sk:
        raise DonneesInvalides("Indiquez la vitesse de référence du vent, la charge de neige au sol, ou les deux.")
    if not r.origine.strip():
        raise DonneesInvalides("Indiquez d'où viennent vb et sk : carte, annexe nationale, étude.")
    if r.vb and (not r.directions or not r.cpi):
        raise DonneesInvalides("Choisissez au moins une direction de vent et un coefficient de pression intérieure.")
    B = batiment(m, r.longueur, r.entraxe)
    n = m.model_copy(deep=True)
    if remplacer:
        vieux = {c.id for c in n.cas if c.origine.startswith((ec1.NORME_NEIGE, ec1.NORME_VENT))}
        n.cas = [c for c in n.cas if c.id not in vieux]
        n.charges_barres = [c for c in n.charges_barres if c.cas not in vieux]
        n.charges_points = [c for c in n.charges_points if c.cas not in vieux]
        n.options.masses = {k: v for k, v in n.options.masses.items() if k not in vieux}
        n.combinaisons = [c for c in n.combinaisons if not vieux & set(c.facteurs)]
    pose, cas, notes = _Pose(n, B, r.porteurs), [], []
    pris = {c.id for c in n.cas}

    def ajouter(prefixe, nature, nom, origine, categorie):
        k = 1
        while f"{prefixe}{k}" in pris:
            k += 1
        pris.add(f"{prefixe}{k}")
        cas.append(CasCharge(id=f"{prefixe}{k}", nom=nom, nature=nature, origine=origine, categorie=categorie, genere=__version__))
        return cas[-1].id

    fr = lambda x, k=2: f"{x:.{k}f}".replace(".", ",")  # noqa: E731
    notes.append(f"Bâtiment lu : {fr(B.x1 - B.x0)} × {fr(B.y1 - B.y0)} m, égout {fr(B.he)} m, faîtage {fr(B.hf)} m, pente {fr(B.pente, 1)}°.")
    notes += pose.notes
    if r.sk:
        s = ec1.neige(r.sk, B.pente, r.ce, r.ct, r.retenue)
        o = f"{ec1.NORME_NEIGE}, 5.3.3 ; sk = {fr(r.sk)} kN/m² ({r.origine})"
        cat = "Neige, altitude > 1000 m" if r.altitude_haute else "Neige, altitude ≤ 1000 m"
        mu = ec1.mu1(B.pente, r.retenue)
        jeux = [("Neige sans accumulation", 1, 1)] + ([] if B.pente < TOL else [("Neige redistribuée, versant gauche", 1, 0.5), ("Neige redistribuée, versant droit", 0.5, 1)])
        for nom, g, d in jeux:
            pose.neige(ajouter("N", "Neige", nom, o, cat), g * s, d * s)
        notes.append(f"Neige : μ1 = {fr(mu)}, s = {fr(s, 3)} kN/m² horizontal.")
        notes.append("Neige non traitée : accumulation contre un acrotère ou un bâtiment plus haut, neige exceptionnelle, débord (EN 1991-1-3, 5.3.6, 6 et annexe B).")
    if r.vb:
        p = ec1.pression(r.vb, r.terrain, B.hf, r.rho, r.c0)
        d, L = B.x1 - B.x0, B.y1 - B.y0
        o = f"{ec1.NORME_VENT}, 7.2 ; vb = {fr(r.vb, 1)} m/s ({r.origine}), terrain {r.terrain.split(' ')[0]}, qp = {fr(p.qp, 3)} kN/m²"
        notes.append(f"Vent : qp({fr(p.z, 1)} m) = {fr(p.qp, 3)} kN/m², vm = {fr(p.vm, 1)} m/s, Iv = {fr(p.Iv, 3)}.")
        for dr in r.directions:
            enx = dr.endswith("X")
            prof = d if enx else L
            mu = ec1.murs(B.hf, prof)
            zt, e = zones_toiture(B, dr)
            jeux = ec1.versants_0(B.pente) if enx else ec1.versants_90(B.pente)
            for k, jeu in enumerate(jeux, 1):
                for ci in r.cpi:
                    nom = f"Vent {dr}" + (f", toiture {k}" if len(jeux) > 1 else "") + f", cpi {ci:+.1f}".replace(".", ",")
                    i = ajouter("V", "Vent", nom, o, "Vent")
                    pose.toiture(i, [((jeu[z] - ci) * p.qp, *q) for z, *q in zt])
                    if enx:
                        au_vent = -1 if dr == "+X" else 1
                        pose.murs(i, lambda c, a, b, ci=ci, v=au_vent, mu=mu: ((mu["D"] if c == v else mu["E"]) - ci) * p.qp * (b - a))
                    else:
                        s_, o_ = (1, B.y0) if dr == "+Y" else (-1, B.y1)
                        bandes = [("A", 0, e / 5), ("B", e / 5, e), ("C", e, math.inf)]
                        rect = [((mu[z] - ci) * p.qp, 0, 1, *sorted((o_ + s_ * min(a, L), o_ + s_ * min(b, L)))) for z, a, b in bandes if a < L]
                        pose.murs(i, lambda c, a, b, rect=rect: sum(z[0] * max(0.0, min(b, z[4]) - max(a, z[3])) for z in rect))
            detail = " ; ".join(", ".join(f"{z} {v:+.2f}".replace(".", ",") for z, v in j.items()) for j in jeux)
            t = ", ".join(f"{z} {mu[z]:+.2f}".replace(".", ",") for z in ("DE" if enx else "ABC"))
            notes.append(f"Vent {dr} : e = {fr(e)} m ; cpe,10 de toiture {detail} ; murs {t}.")
        if B.sans_vent:
            notes.append(f"Poteaux de façade entre deux portiques, NON CHARGÉS : {', '.join(B.sans_vent[:12])}{'…' if len(B.sans_vent) > 12 else ''}. Les portiques reprennent tout le vent de la façade ; ajoutez à ces poteaux la part de bardage qu'ils portent.")
        if any(x.endswith("Y") for x in r.directions):
            pignon = d * (B.he + B.hf) / 2
            mu = ec1.murs(B.hf, L)
            notes.append(f"Vent sur les pignons NON APPLIQUÉ : {fr((mu['D'] - mu['E']) * p.qp * pignon, 1)} kN au total ({fr(pignon, 1)} m² ; D {fr(mu['D'])}, E {fr(mu['E'])}). À poser sur les poteaux de pignon et le contreventement.")
        if B.hf > L or B.hf > d:
            notes.append("Bâtiment plus haut que large : qp(h) est appliqué sur toute la hauteur des façades, côté sûr (7.2.2(1)).")
        if B.hf >= 15:
            notes.append("Hauteur de 15 m ou plus : le coefficient structural cscd = 1 est à justifier (section 6).")
        notes.append("Vent non traité : ouvertures dominantes, frottement (7.5), débords et acrotères, cpe,1 des petits éléments, défaut de corrélation des façades (non déduit, côté sûr).")
    if r.porteurs != "pannes" and B.pannes:
        notes.append("Charges posées directement sur les arbalétriers : les pannes ne reçoivent rien.")
    if not pose.charges:
        raise DonneesInvalides("Aucune charge produite : contrôlez les données.")
    n.cas, n.charges_barres = [*n.cas, *cas], [*n.charges_barres, *pose.charges]
    return ResultatClimat(n, cas, notes)


def resultante(m: ModeleStructure, cas: str) -> tuple[float, float, float]:
    """Somme des charges réparties d'un cas, pour contrôle (kN)."""
    s = defaultdict(float)
    P = {p.id: p.xyz for p in m.points}
    for c in m.charges_barres:
        if c.cas == cas:
            i, j = (P[k] for k in (m.barre(c.barre).i, m.barre(c.barre).j))
            L = math.dist(i, j)
            lg = (c.b or L) - c.a
            if c.repere == "projete":
                lg *= math.dist(i[:2], j[:2]) / L
            s[c.direction] += c.q1 * lg
    return s["x"], s["y"], s["z"]
