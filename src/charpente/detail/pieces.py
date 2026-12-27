"""Du modèle de structure aux pièces solides : profilés coupés à leur longueur, platines, goussets, raidisseurs, boulons et soudures.

Tout est en mm, dans le repère global de la structure. Une pièce est faite de corps : un contour plan extrudé entre deux plans.
Cette description sert à la vue, aux solides exacts, à l'IFC, aux plans et aux métrés : ils restent donc cohérents entre eux.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from ..domaine.erreurs import DonneesInvalides, ErreurCharpente
from ..normes import ec3_assemblages as ea
from ..sections.geometrie import centre, contour, contour_exact
from ..structure.analytique import axes_locaux
from ..structure.assemblages import normaliser, platine_prolongee
from ..structure.modele import TYPES_ASSEMBLAGE, Assemblage, Barre, ModeleStructure
from ..structure.verification import section_du_catalogue
from . import disposition as dp

RHO = 7850.0
PROFILES, PLATS, BOULONS, SOUDURES = ("Profilé",), ("Platine", "Plat", "Gousset", "Raidisseur", "Couvre-joint", "Patte"), ("Boulon", "Tige"), ("Soudure",)


@dataclass
class Corps:
    """Extrusion le long de x local, entre les plans x = a + b·y + c·z."""

    boucles: list[list[tuple]]  # vrais segments et arcs (sections.geometrie.contour_exact), extérieur puis trous
    debut: tuple[float, float, float]
    fin: tuple[float, float, float]
    leger: list[np.ndarray] | None = None  # contour déjà découpé en segments, pour l'affichage

    def points(self, pas: int = 3) -> list[np.ndarray]:
        return self.leger or [polygone(b, pas) for b in self.boucles]


@dataclass
class Percage:
    """Trou rond, dans le repère de la pièce : il part d'une face et traverse l'épaisseur `t` à l'opposé de l'axe."""

    centre: tuple[float, float, float]
    axe: tuple[float, float, float]
    d: float
    t: float


@dataclass
class Piece:
    id: str
    genre: str
    corps: list[Corps]
    origine: np.ndarray
    R: np.ndarray  # lignes : axes x, y, z de la pièce
    materiau: str = ""
    designation: str = ""
    barre: str = ""  # barre qui la porte : celle à laquelle elle est soudée, ou elle-même
    assemblage: str = ""
    nature: str = ""
    percages: list[Percage] = field(default_factory=list)
    dimensions: dict = field(default_factory=dict)
    forme: str = ""
    repere: str = ""
    A: float = 0.0  # mm², section brute
    masse_m: float | None = None  # kg/m du catalogue, pour les profilés
    aussi: list[str] = field(default_factory=list)  # autres assemblages que la pièce sert : platine de joint prolongée jusqu'à une panne

    def sert(self, assemblage: str) -> bool:
        return self.assemblage == assemblage or assemblage in self.aussi

    def monde(self, p) -> np.ndarray:
        return self.origine + np.asarray(p, float) @ self.R

    def local(self, p) -> np.ndarray:
        return (np.asarray(p, float) - self.origine) @ self.R.T

    @property
    def longueur(self) -> float:
        """Longueur hors tout le long de x, pour le débit."""
        a = [(np.array([1, *q]) @ c.debut, np.array([1, *q]) @ c.fin) for c in self.corps for b in c.points() for q in b]
        return float(max(x[1] for x in a) - min(x[0] for x in a))

    @property
    def volume(self) -> float:
        """mm³, coupes et trous déduits."""
        v = 0.0
        for c in self.corps:
            for k, b in enumerate(c.boucles):
                A, y, z = _aire(b)
                lg = (c.fin[0] - c.debut[0]) + (c.fin[1] - c.debut[1]) * y + (c.fin[2] - c.debut[2]) * z
                v += (abs(A) if k == 0 else -abs(A)) * lg
        return v

    @property
    def masse(self) -> float:
        """kg. Pour un profilé : masse linéique du catalogue sur la longueur à l'axe, trous non déduits, comme pour un métré d'acier."""
        if self.masse_m:
            c = self.corps[0]
            return self.masse_m * (c.fin[0] - c.debut[0]) / 1000
        return self.volume * RHO * 1e-9


@dataclass
class ModeleDetail:
    pieces: list[Piece]
    anomalies: list[str]
    modele: object = None  # modèle de structure, bracons compris

    def de(self, barre: str) -> list[Piece]:
        return [p for p in self.pieces if p.barre == barre]


# ------------------------------------------------------------------ contours


def polygone(b: list[tuple], pas: int = 3) -> np.ndarray:
    """Boucle de segments et d'arcs → points. `pas` segments par quart de cercle."""
    r = []
    for s in b:
        r.append(s[1])
        if s[0] == "A":
            cx, cy, ray, a0, da = arc(s)
            n = max(1, math.ceil(abs(da) / (math.pi / 2) * pas))
            r += [(cx + ray * math.cos(a0 + da * i / n), cy + ray * math.sin(a0 + da * i / n)) for i in range(1, n)]
    return np.array(r, float)


def arc(s) -> tuple[float, float, float, float, float]:
    """("A", a, m, b) → centre, rayon, angle de départ, angle parcouru (signé)."""
    (x1, y1), (x2, y2), (x3, y3) = s[1:4]
    d = 2 * (x1 * (y2 - y3) + x2 * (y3 - y1) + x3 * (y1 - y2))
    cx = ((x1**2 + y1**2) * (y2 - y3) + (x2**2 + y2**2) * (y3 - y1) + (x3**2 + y3**2) * (y1 - y2)) / d
    cy = ((x1**2 + y1**2) * (x3 - x2) + (x2**2 + y2**2) * (x1 - x3) + (x3**2 + y3**2) * (x2 - x1)) / d
    a = [math.atan2(y - cy, x - cx) for x, y in s[1:4]]
    sens = 1 if d > 0 else -1
    da = ((a[2] - a[0]) * sens) % (2 * math.pi) * sens
    return cx, cy, math.hypot(x1 - cx, y1 - cy), a[0], da


def _aire(b) -> tuple[float, float, float]:
    """Aire signée et centre de gravité exacts d'une boucle."""
    p = polygone(b, 24)
    x, y = p[:, 0], p[:, 1]
    x1, y1 = np.roll(x, -1), np.roll(y, -1)
    k = x * y1 - x1 * y
    A = k.sum() / 2
    if len(b) == 2 and all(s[0] == "A" for s in b):  # cercle
        cx, cy, r, *_ = arc(b[0])
        return math.copysign(math.pi * r * r, A), cx, cy
    return float(A), float(((x + x1) * k).sum() / 6 / A), float(((y + y1) * k).sum() / 6 / A)


def poly(points) -> list[tuple]:
    p = [tuple(map(float, q)) for q in points]
    if sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(p, p[1:] + p[:1], strict=True)) < 0:
        p.reverse()
    return [("L", a, b) for a, b in zip(p, p[1:] + p[:1], strict=True)]


def rectangle(y0, y1, z0, z1):
    return poly([(y0, z0), (y1, z0), (y1, z1), (y0, z1)])


def cercle(y, z, d, trou=False):
    r = d / 2
    h, b = [("A", (y + r, z), (y, z + r), (y - r, z)), ("A", (y - r, z), (y, z - r), (y + r, z))], [("A", (y + r, z), (y, z - r), (y - r, z)), ("A", (y - r, z), (y, z + r), (y + r, z))]
    return b if trou else h


def _moitie(boucles: list[list[tuple]], k: int, signe: int) -> list[list[tuple]]:
    """Moitié d'un tube : le contour extérieur et le contour intérieur, coupés par la droite y = 0 (k = 0) ou z = 0 (k = 1), réunis en une seule boucle. La droite ne doit couper que des côtés droits."""

    def chaine(b):
        r = []
        for s in b:
            u0, u1 = signe * s[1][k], signe * s[-1][k]
            if min(u0, u1) < -1e-9 < 1e-9 < max(u0, u1):
                if s[0] != "L":
                    raise DonneesInvalides("la coupe en V passerait par un arrondi du tube")
                t = u0 / (u0 - u1)
                m = tuple(a + t * (c - a) for a, c in zip(s[1], s[2], strict=True))
                r += [("L", s[1], m), ("L", m, s[2])]
            else:
                r.append(s)
        dedans = [signe * (s[1][k] + s[-1][k]) > 1e-9 for s in r]
        i = next(i for i in range(len(r)) if dedans[i] and not dedans[i - 1])
        return [s for s, d in zip(r[i:] + r[:i], dedans[i:] + dedans[:i], strict=True) if d]

    ext, trou = chaine(boucles[0]), chaine(boucles[1])
    return [[*ext, ("L", ext[-1][-1], trou[0][1]), *trou, ("L", trou[-1][-1], ext[0][1])]]


def _hexagone(s):
    return poly([(s / math.sqrt(3) * math.cos(math.radians(60 * i)), s / math.sqrt(3) * math.sin(math.radians(60 * i))) for i in range(6)])


# ------------------------------------------------------------------ construction


JEU_MAX = 2.0  # mm, différence d'épaisseur admise dans un même plan d'attache (EN 1090-2, 8.1, boulons non précontraints)


class _Bout:
    """Un bout de barre : point, direction vers la matière, axes de la section."""

    def __init__(self, g, b: Barre, bout: str):
        self.b, self.bout, self.s = b, bout, g.sections[b.profil]
        self.R = g.axes[b.id]
        self.P = g.extremites[b.id][0 if bout == "i" else 1]
        self.dedans = self.R[0] * (1 if bout == "i" else -1)
        self.x, self.y, self.z = self.R

    def percer(self, plan_pt, n):
        """Point où l'axe de la barre traverse un plan."""
        c = float(self.dedans @ n)
        return self.P + self.dedans * (float((plan_pt - self.P) @ n) / c)


class Constructeur:
    def __init__(self, m: ModeleStructure, profils: dict, soudures=True):
        self.m, self.soudures = m, soudures
        self.anomalies: list[str] = []
        self.sections, self.contours, self.pieces, self.axes, self.extremites = {}, {}, {}, {}, {}
        self.autres: list[Piece] = []
        self.adosses: dict[str, tuple[float, float]] = {}  # barre → décalages vers le gousset et dans son plan, mm
        self.places: set[tuple[str, str]] = set()  # bouts déjà posés sur leur gousset
        self.a_goussets: dict[str, set] = {}
        for a in m.assemblages:
            if a.type == "gousset":
                self.a_goussets.setdefault(a.barre, set()).add((a.barre, a.bout))
        for nom in {b.profil for b in m.barres}:
            try:
                self.sections[nom] = s = section_du_catalogue(nom, profils[nom])
                g = centre(s.forme, s.d)
                self.contours[nom] = contour_exact(s.forme, s.d), [c - g for c in contour(s.forme, s.d, 3).boucles]
            except KeyError:
                self.anomalies.append(f"Profilé « {nom or 'à définir'} » : absent du catalogue, ses barres ne sont pas représentées.")
            except ErreurCharpente as e:
                self.anomalies.append(str(e))
        self.masses = {n: (profils[n].get("masse") or {}).get("valeur") for n in self.sections}
        for b in m.barres:
            if b.profil not in self.sections:
                continue
            a, c = (np.array(m.point(p).xyz) * 1000 for p in (b.i, b.j))
            R = axes_locaux(a, c, b.angle)
            dec = R[1] * b.decalage_y + R[2] * b.decalage_z
            self.axes[b.id], self.extremites[b.id] = R, (a + dec, c + dec)
            s, L = self.sections[b.profil], float(np.linalg.norm(c - a))
            self.pieces[b.id] = Piece(b.id, "Profilé", [Corps(self.contours[b.profil][0], (0, 0, 0), (L, 0, 0), self.contours[b.profil][1])], a + dec, R, b.materiau, b.profil, b.id,
                                      nature=b.nature, dimensions=dict(s.d), forme=s.forme, A=s.c.A, masse_m=self.masses.get(b.profil))

    def construire(self) -> ModeleDetail:
        self.prolongees = {}  # attache par plat → ce que lui impose la platine de joint qu'elle prolonge
        for a in self.m.assemblages:
            if a.type == "plat_ame" and a.cotes.get("bord") and a.support in self.pieces and a.barre in self.pieces:
                o = platine_prolongee(self.m, a, self.sections[self.m.barre(a.support).profil])
                if o and abs(o["tp"] - a.cotes["tp"]) < 0.05 and abs(o["bord"] - a.cotes["bord"]) < 0.05 and a.cotes["hp"] <= o["reste"] + 0.05:
                    self.prolongees[a.id] = o
        for a in sorted(self.m.assemblages, key=lambda a: (a.type == "gousset") - (a.type == "continuite")):  # les joints d'abord : une panne peut en prolonger la platine ; les goussets en dernier : ils contournent le reste
            try:
                if a.barre not in self.pieces or (a.support and a.support not in self.pieces):
                    raise DonneesInvalides("profilé non représentable")
                getattr(self, "_" + a.type)(a, normaliser(a), _Bout(self, self.m.barre(a.barre), a.bout))
            except ErreurCharpente as e:
                self.anomalies.append(f"{a.id} ({TYPES_ASSEMBLAGE[a.type]}, {a.barre}) : {str(e)[:1].lower() + str(e)[1:]}")
        for b in self.m.bracons:
            if b.id in self.pieces:
                try:
                    self._bracon(b)
                except ErreurCharpente as e:
                    self.anomalies.append(str(e))
        pieces = [*self.pieces.values(), *self.autres]
        for p in list(self.pieces.values()):
            c = p.corps[0]
            q = np.vstack(c.points())
            if ((c.fin[0] - c.debut[0]) + q @ (np.array(c.fin[1:]) - c.debut[1:])).min() < 1:
                self.anomalies.append(f"{p.id} : ses assemblages ne lui laissent plus de longueur.")
                pieces.remove(p)
        self._onglets()
        reperer(pieces)
        return ModeleDetail(pieces, self.anomalies)

    def _onglets(self):
        """Deux barres de même profilé qui se font face sans assemblage défini (membrures au faîtage) sont coupées sur leur bissectrice, pour une soudure bout à bout."""
        pris = {(a.barre, a.bout) for a in self.m.assemblages}
        bouts: dict[str, list] = {}
        for b in self.m.barres:
            if b.id in self.pieces:
                for bout, n in (("i", b.i), ("j", b.j)):
                    if (b.id, bout) not in pris:
                        bouts.setdefault(n, []).append((b, bout))
        for v in bouts.values():
            if len(v) != 2 or v[0][0].profil != v[1][0].profil:
                continue
            e, f = (_Bout(self, *x) for x in v)
            n = e.dedans - f.dedans
            if float(e.dedans @ f.dedans) < -0.5:
                self._couper(e, e.P, n / np.linalg.norm(n))
                self._couper(f, f.P, -n / np.linalg.norm(n))

    # -- outils

    def _couper(self, e: _Bout, pt, n):
        """Limite la barre au plan (pt, n), n tourné vers sa matière."""
        p = self.pieces[e.b.id]
        q, m = p.local(pt), p.R @ n
        if abs(m[0]) < 0.05:
            raise DonneesInvalides("la barre est presque parallèle au plan de coupe")
        plan = (float(q @ m / m[0]), float(-m[1] / m[0]), float(-m[2] / m[0]))
        for c in p.corps:
            if e.bout == "i":
                c.debut = plan
            else:
                c.fin = plan

    def _couper_en_v(self, e: _Bout, pt1, n1, pt2, n2) -> tuple[int, tuple, tuple]:
        """Tube arrêté par deux plans à la fois, comme un montant sous l'arête de deux membrures : deux moitiés, chacune avec son plan. L'arête des deux plans doit passer par l'axe du tube, le long d'un de ses côtés.

        Rend (axe de la section qui sépare les moitiés : 0 pour y, 1 pour z ; plan de la moitié positive ; plan de la moitié négative)."""
        p, plans = self.pieces[e.b.id], []
        for pt, n in ((pt1, n1), (pt2, n2)):
            q, m = p.local(pt), p.R @ n
            if abs(m[0]) < 0.05:
                raise DonneesInvalides("la barre est presque parallèle au plan de coupe")
            plans.append(np.array([q @ m / m[0], -m[1] / m[0], -m[2] / m[0]]))
        g = plans[0] - plans[1]
        k = int(abs(g[2]) > abs(g[1]))
        if p.forme != "RHS" or len(p.corps) != 1 or abs(g[2 - k]) > 1e-3 or abs(g[0]) > 1.0 * abs(g[1 + k]):
            raise DonneesInvalides("coupe en V programmée pour un tube dont l'arête des deux plans passe par l'axe, le long d'un côté")
        c = p.corps[0]
        # la matière est du côté gardé par les deux plans : le plus proche du corps en chaque point
        sens = 1 if e.bout == "i" else -1
        a, b = (plans[0], plans[1]) if sens * g[1 + k] > 0 else (plans[1], plans[0])
        corps = []
        for signe, plan in ((1, a), (-1, b)):
            moitie = Corps(_moitie(c.boucles, k, signe), c.debut, c.fin)
            t = tuple(float(v) for v in plan)
            if e.bout == "i":
                moitie.debut = t
            else:
                moitie.fin = t
            corps.append(moitie)
        p.corps = corps
        return k, a, b

    def _prolonger(self, a: Assemblage, e: _Bout, bas, haut):
        """Le support qui s'arrête au nœud est prolongé jusqu'au bord de la platine, plus 10 mm."""
        noeud, b = (e.b.i if e.bout == "i" else e.b.j), self.m.barre(a.support)
        p = self.pieces[a.support]
        if noeud not in (b.i, b.j) or abs(e.dedans @ p.R[0]) > 0.9:
            return
        x = [float(p.local(q)[0]) for q in (bas, haut)]
        for c in p.corps:
            if noeud == b.j and not any(c.fin[1:]):
                c.fin = (max(c.fin[0], max(x) + 10), 0, 0)
            elif noeud == b.i and not any(c.debut[1:]):
                c.debut = (min(c.debut[0], min(x) - 10), 0, 0)

    def _face(self, e: _Bout, a: Assemblage, face: str):
        """Face du support qui regarde la barre : un point et la normale vers la barre."""
        if not a.support:
            raise DonneesInvalides("choisissez la barre support")
        s, R, P = self.sections[self.m.barre(a.support).profil], self.axes[a.support], self.extremites[a.support][0]
        d = s.d
        axe = R[2] if face == "aile" else R[1]
        ep = (d.get("h") or d["d"]) / 2 if face == "aile" else (d["tw"] / 2 if "tw" in d and s.forme in ("I", "IPN", "PRS") else (d.get("b") or d["d"]) / 2)
        c = float(axe @ e.dedans)
        if abs(c) < 0.2:
            raise DonneesInvalides(f"la barre n'arrive pas sur {'la semelle' if face == 'aile' else 'l’âme'} de {a.support} : changez la face ou l'angle du support")
        n = axe * math.copysign(1, c)
        return P + n * ep, n

    def _plaque(self, a, suffixe, genre, origine, n, haut, contour_, trous, t, porteur, debut=0.0, **k) -> Piece:
        """Plat extrudé le long de n. Contour et trous dans le plan (haut × n, haut)."""
        z = haut - (haut @ n) * n
        z /= np.linalg.norm(z)
        R = np.array([n, np.cross(z, n), z])
        mat = a.acier or self.m.barre(a.barre).materiau
        boucles = [contour_, *(cercle(y, zz, d, True) for y, zz, d in trous)]
        ys, zs = zip(*(s[1] for s in contour_), strict=True)
        p = Piece(f"{a.id}-{suffixe}", genre, [Corps(boucles, (debut, 0, 0), (debut + t, 0, 0))], np.asarray(origine, float), R, mat,
                  f"PL {t:g} × {max(ys) - min(ys):.0f} × {max(zs) - min(zs):.0f}".replace(".", ","), porteur, a.id, dimensions={"t": t, "l": max(ys) - min(ys), "h": max(zs) - min(zs)}, **k)
        self.autres.append(p)
        return p

    def _boulon(self, a, i, origine, axe, serrage, tige=False, longueur=None):
        """Tête du côté de l'origine, tige le long de l'axe. Cotes de tête et d'écrou : proportions usuelles, pour la représentation."""
        d = a.diametre
        s = ea.BOULONS[d][1]  # surplat (ISO 4032)
        t = np.array([0, 0, 1.0]) if abs(axe[2]) < 0.9 else np.array([1.0, 0, 0])
        y = np.cross(t, axe)
        y /= np.linalg.norm(y)
        R = np.array([axe, y, np.cross(axe, y)])
        k, h = 0.65 * d, 0.85 * d
        L = longueur or 5 * math.ceil((serrage + h + 0.3 * d + 4) / 5)
        ext = [Corps([cercle(0, 0, d)], (0, 0, 0), (L, 0, 0))]
        if tige:
            ext.append(Corps([_hexagone(s), cercle(0, 0, d, True)], (h * 0.2 + 5, 0, 0), (h * 1.2 + 5, 0, 0)))  # écrou percé : la tige qui le traverse ne compte qu'une fois
        else:
            ext += [Corps([_hexagone(s)], (-k, 0, 0), (0, 0, 0)), Corps([_hexagone(s), cercle(0, 0, d, True)], (serrage, 0, 0), (serrage + h, 0, 0))]
        self.autres.append(Piece(f"{a.id}-{'T' if tige else 'B'}{i}", "Tige" if tige else "Boulon", ext, np.asarray(origine, float), R, a.classe, f"M{d} {a.classe}" + ("" if tige else f" L = {L:g}"),
                                 "", a.id, dimensions={"d": d, "L": L}))

    def _percer(self, barre, centre_, axe, d, t):
        p = self.pieces[barre]
        p.percages.append(Percage(tuple(p.local(centre_)), tuple(p.R @ axe), d, t))

    def _cordons(self, a, e: _Bout, plan, n, gorges, moitie: tuple[int, int] | None = None, k: int = 0) -> int:
        """Cordon d'angle le long de chaque côté droit du profilé, sur le plan (plan, n). gorges(dy, dz, longueur) → gorge ou None. moitie : (axe, signe) de la moitié de section à traiter ; k : cordons déjà posés."""
        if not self.soudures:
            return k
        for seg in self.contours[e.b.profil][0][0]:
            (y0, z0), (y1, z1) = seg[1], seg[-1]
            if moitie and seg[0] == "L":  # la part du côté qui est dans cette moitié
                q, u = [np.array(seg[1], float), np.array(seg[-1], float)], moitie
                v = [u[1] * w[u[0]] for w in q]
                if max(v) <= 1e-9:
                    continue
                if min(v) < 0:
                    m = q[0] + (q[1] - q[0]) * v[0] / (v[0] - v[1])
                    q[int(v[1] < 0)] = m
                (y0, z0), (y1, z1) = q
            lg = math.hypot(y1 - y0, z1 - z0)
            g = gorges(abs(y1 - y0) / lg, abs(z1 - z0) / lg, lg)
            if seg[0] != "L" or lg < 12 or not g:
                continue
            dehors = ((z1 - z0) / lg) * e.R[1] - ((y1 - y0) / lg) * e.R[2]
            p = [self._projeter(e, y, z, plan, n) for y, z in ((y0, z0), (y1, z1))]
            x = p[1] - p[0]
            L = np.linalg.norm(x)
            x /= L
            u = dehors - (dehors @ x) * x
            u = u - (u @ n) * n
            u /= np.linalg.norm(u)
            c = g * math.sqrt(2)
            R = np.array([x, u, np.cross(x, u)])
            s = 1 if R[2] @ n > 0 else -1
            k += 1
            self.autres.append(Piece(f"{a.id}-S{k}", "Soudure", [Corps([poly([(0, 0), (c, 0), (0, s * c)])], (0, 0, 0), (L, 0, 0))], p[0], R, "", f"a = {g:g}".replace(".", ","), e.b.id, a.id,
                                     dimensions={"a": g, "L": float(L)}))
        return k

    @staticmethod
    def _projeter(e, y, z, plan, n):
        q = e.P + y * e.y + z * e.z
        return q + e.dedans * (float((plan - q) @ n) / float(e.dedans @ n))

    def _platine_de_bout(self, a, c, e, F, n, haut_fibre, rangs, gorges, centre_=None):
        """Platine soudée au bout de la barre, contre le plan (F, n). haut_fibre : cote de la section (z local) où commence le dessus de la platine, moins le débord.
        centre_ : centre commun aux deux platines d'un joint, pour que leurs trous soient en face."""
        tp, w = c["tp"], c["w"]
        self._couper(e, F + n * tp, n)
        d0 = ea.diametre_trou(a.diametre)
        v = e.z - (e.z @ n) * n
        v /= np.linalg.norm(v)
        C = e.percer(F, n) if centre_ is None else centre_
        haut = haut_fibre[0] / float(v @ e.z) + haut_fibre[1]
        zs = [haut - r for r in rangs]
        trous = [(s * w / 2, z, d0) for z in zs for s in (-1, 1)]
        self._plaque(a, "P", "Platine", C, n, e.z, rectangle(-c["bp"] / 2, c["bp"] / 2, haut - c["hp"], haut), trous, tp, a.barre)
        self._cordons(a, e, F + n * tp, n, gorges)
        lat = np.cross(v, n)
        return C, v, lat, [(C + lat * y + v * z) for y, z, _ in trous], haut

    def _bracon(self, b):
        """Cornière adossée à ses deux pattes, un boulon à chaque bout. Mêmes cotes que la vérification (structure.bracons.pattes)."""
        from types import SimpleNamespace

        from ..structure import bracons as br

        arba, q = self.m.barre(b.barre), self.m.barre(b.panne)
        sa, sp, s = self.sections[arba.profil], self.sections[q.profil], self.sections[b.profil]
        k = br._noeud(self.m, b)
        P, R = np.array(self.m.point(k).xyz) * 1000, self.axes[arba.id]
        w = self.axes[q.id][0] * (1 if q.i == k else -1)
        n = np.cross(w, R[2])  # normale au plan des pattes, le long de l'arbalétrier
        n /= np.linalg.norm(n)
        g = br.geometrie(self.m, b, sa, sp, s.d["h"])
        pt, t, d0 = br.pattes(b, g, sa, sp), b.patte_t, ea.diametre_trou(b.diametre)
        monde = lambda v: P + w * v[0] + R[2] * v[1]  # noqa: E731
        a = SimpleNamespace(id=b.id, acier="", barre=b.id, diametre=b.diametre, classe=b.classe)
        piece, d, c0 = self.pieces[b.id], s.d, centre(s.forme, s.d)
        y = piece.R[1]
        cote = 1.0 if float(y @ n) > 0 else -1.0  # la cornière est du côté de la normale où pointe son axe y
        piece.origine = piece.origine + y * (t / 2 + c0[0]) + piece.R[2] * (c0[1] - d["h"] / 2)  # face de l'aile contre la patte, boulons au milieu de l'aile
        yl = np.cross(R[2], n * cote)
        sy = math.copysign(1.0, float(yl @ w))
        for suf, contour_, boulon, porteur in (("PA", pt.contour_a, pt.boulon_a, arba.id), ("PP", pt.contour_p, pt.boulon_p, q.id)):
            self._plaque(a, suf, "Patte", P - n * cote * t / 2, n * cote, R[2], poly([(sy * v[0], v[1]) for v in contour_]), [(sy * boulon[0], boulon[1], d0)], t, porteur)
            o = monde(boulon)
            self._boulon(a, suf[1], o - n * cote * t / 2, n * cote, t + d["t"])
            self._percer(b.id, o + n * cote * t / 2, -n * cote, d0, d["t"])
        if self.soudures:
            for suf, cs, porteur in (("A", pt.cordons_a, arba.id), ("P", pt.cordons_p, q.id)):
                for i, (v0, v1) in enumerate(cs):
                    for f in (1, -1):
                        self._cordon(a, f"S{suf}{i}{'ab'[f < 0]}", monde(v0) + n * f * t / 2, monde(v1) + n * f * t / 2, n * f, monde(((pt.boulon_a if suf == "A" else pt.boulon_p))), br.gorge(b.patte_t), porteur)

    def _cordon(self, a, suffixe, p0, p1, dehors, vers, g, porteur):
        """Cordon d'angle de p0 à p1 : un côté sur `dehors`, l'autre sur la face du plat, du côté du point `vers`."""
        x = p1 - p0
        L = float(np.linalg.norm(x))
        x = x / L
        v = vers - p0
        v = v - (v @ x) * x - (v @ dehors) * dehors
        v /= np.linalg.norm(v)
        c = g * math.sqrt(2)
        R = np.array([x, dehors, np.cross(x, dehors)])
        s = 1 if float(R[2] @ v) > 0 else -1
        self.autres.append(Piece(f"{a.id}-{suffixe}", "Soudure", [Corps([poly([(0, 0), (c, 0), (0, s * c)])], (0, 0, 0), (L, 0, 0))], p0, R, "", f"a = {g:g}".replace(".", ","), porteur, a.id, dimensions={"a": g, "L": L}))

    # -- types

    def _encastrement(self, a, c, e):
        F, n = self._face(e, a, a.face)
        s = e.s
        rangs = [c[f"r{i}"] for i in range(1, 7) if c[f"r{i}"] > 0]
        C, v, lat, pts, haut = self._platine_de_bout(a, c, e, F, n, (s.d["h"] / 2, c["u"]), rangs, lambda dy, dz, lg: c["af"] if dy > 0.9 else c["aw"] if dz > 0.9 else None)
        self._prolonger(a, e, C + v * (haut - c["hp"]), C + v * haut)
        ss = self.sections[self.m.barre(a.support).profil]
        ep = ss.d["tf"] if a.face == "aile" else ss.d["tw"]
        for i, q in enumerate(pts, 1):
            self._boulon(a, i, q + n * c["tp"], -n, c["tp"] + ep)
            self._percer(a.support, q, n, ea.diametre_trou(a.diametre), ep)
        if c.get("tr", 0) > 0 and a.face == "aile" and "tw" in ss.d:
            d, R = ss.d, self.axes[a.support]
            bas = C + v * (-(s.d["h"] / 2 - s.d["tf"] / 2) / float(v @ e.z)) - n * (d["h"] / 2)
            x = R[0]
            co = d.get("r", 0) + 3
            for k, sg in enumerate((-1, 1), 1):
                y0, y1, z = d["tw"] / 2, d["b"] / 2 - 2, d["h"] / 2 - d["tf"]
                q = [(y0 + co, -z), (y1, -z), (y1, z), (y0 + co, z), (y0, z - co), (y0, -z + co)]
                # repère de la plaque : normale x du support, haut = z du support ; y = haut × normale
                yl = np.cross(R[2], x)
                sy = sg * math.copysign(1, yl @ R[1])
                self._plaque(a, f"R{k}", "Raidisseur", bas - x * c["tr"] / 2, x, R[2], poly([(sy * y, zz) for y, zz in q]), [], c["tr"], a.support)

    def _platine_articulee(self, a, c, e):
        F, n = self._face(e, a, a.face)
        rangs = [c["e1"] + i * c["p1"] for i in range(int(c["n1"]))]
        C, v, _, pts, haut = self._platine_de_bout(a, c, e, F, n, (0, c["hp"] / 2), rangs, lambda dy, dz, lg: c["a"] if dz > 0.9 else None)
        # seule l'âme est soudée : on retire les cordons hors de l'âme
        tw = e.s.d.get("tw", 0)
        self.autres = [p for p in self.autres if not (p.assemblage == a.id and p.genre == "Soudure" and abs(abs(float((p.origine - e.P) @ e.y)) - tw / 2) > 1)]
        self._prolonger(a, e, C + v * (haut - c["hp"]), C + v * haut)
        ss = self.sections[self.m.barre(a.support).profil].d
        ep = ss.get("t") or ss.get("tf" if a.face == "aile" else "tw") or 0
        for i, q in enumerate(pts, 1):
            self._boulon(a, i, q + n * c["tp"], -n, c["tp"] + ep)
            self._percer(a.support, q, n, ea.diametre_trou(a.diametre), ep)

    def _continuite(self, a, c, e):
        noeud = e.b.i if e.bout == "i" else e.b.j
        autre = self.m.barre(a.support) if a.support else next((x for x in self.m.barres if x.id != e.b.id and noeud in (x.i, x.j) and x.profil == e.b.profil), None)
        if autre is None or noeud not in (autre.i, autre.j):
            raise DonneesInvalides("aucune barre du même profilé ne lui fait face")
        f = _Bout(self, autre, "i" if autre.i == noeud else "j")
        n = e.dedans - f.dedans
        if np.linalg.norm(n) < 0.5:
            raise DonneesInvalides("les deux barres se replient l'une sur l'autre")
        n /= np.linalg.norm(n)
        rangs = [c[f"r{i}"] for i in range(1, 7) if c[f"r{i}"] > 0]
        g = lambda dy, dz, lg: c["af"] if dy > 0.9 else c["aw"] if dz > 0.9 else None  # noqa: E731
        # une platine prolongée jusqu'à une panne touche l'âme de cette panne, qui reste dans l'axe du nœud : le plan du joint recule d'une demi-épaisseur d'âme
        ames = [self.sections[self.m.barre(q.barre).profil].d["tw"] for q in self.m.assemblages if self.prolongees.get(q.id, {}).get("joint") == a.id]
        plan = e.P - n * max(ames, default=0.0) / 2
        _, _, _, pts, _ = self._platine_de_bout(a, c, e, plan, n, (e.s.d["h"] / 2, c["u"]), rangs, g, plan)
        jumelle = a.model_copy(update={"id": a.id + "b", "barre": autre.id, "bout": f.bout})
        n_av = len(self.autres)
        self._platine_de_bout(jumelle, c, f, plan, -n, (f.s.d["h"] / 2, c["u"]), rangs, g, plan)
        for p in self.autres[n_av:]:
            p.assemblage = a.id
        for i, q in enumerate(pts, 1):
            self._boulon(a, i, q + n * c["tp"], -n, 2 * c["tp"])

    def _soude(self, a, c, e):
        if a.support and self.sections[self.m.barre(a.support).profil].forme in ("CHS", "ROND"):
            raise DonneesInvalides("la coupe en gueule de loup sur un support rond n'est pas représentée")
        F, n = self._face(e, a, a.face)
        self._couper(e, F, n)
        ha = abs(e.s.d.get("h") or e.s.d["d"]) / 2 / max(0.2, math.sqrt(max(0.0, 1 - float(e.z @ n) ** 2)))
        C, v = e.percer(F, n), e.z - (e.z @ n) * n
        v /= np.linalg.norm(v)
        self._prolonger(a, e, C - v * ha, C + v * ha)
        d = e.s.d
        ame = c["aw"] if "tw" in d and c["aw"] else c["af"]
        self._cordons(a, e, F, n, lambda dy, dz, lg: ame if "tw" in d and dz > 0.7 and lg > 2 * d["tf"] else c["af"])

    def _noeud_tube(self, a, c, e):
        """Barre de treillis soudée au contour sur sa membrure, avec la coupe droite qui convient ; en V sous l'arête de deux membrures (montant de faîtage)."""
        noeud, m = (e.b.i if e.bout == "i" else e.b.j), self.m.barre(a.support)
        autre = next((q for q in self.m.barres if q.id not in (m.id, e.b.id) and q.id in self.pieces and q.groupe == m.groupe and q.profil == m.profil and noeud in (q.i, q.j) and noeud in (m.i, m.j)), None)
        if autre is None or abs(float(self.axes[autre.id][0] @ self.axes[m.id][0])) > 0.99999:
            return self._soude(a, {"af": c["a"], "aw": 0.0}, e)
        F1, n1 = self._face(e, a, a.face)
        F2, n2 = self._face(e, a.model_copy(update={"support": autre.id}), a.face)
        k, plan_plus, _ = self._couper_en_v(e, F1, n1, F2, n2)
        p, i = self.pieces[e.b.id], 0
        for F, n in ((F1, n1), (F2, n2)):
            w = p.R @ n
            signe = 1 if abs(-w[1 + k] / w[0] - plan_plus[1 + k]) < 1e-9 else -1
            i = self._cordons(a, e, F, n, lambda dy, dz, lg: c["a"], (k, signe), i)

    def _eclisse(self, a, c, e):
        noeud = e.b.i if e.bout == "i" else e.b.j
        autre = self.m.barre(a.support) if a.support else None
        if autre is None or noeud not in (autre.i, autre.j) or autre.profil != e.b.profil:
            raise DonneesInvalides("choisissez en support la barre de même profilé qui lui fait face")
        f = _Bout(self, autre, "i" if autre.i == noeud else "j")
        if float(e.dedans @ f.dedans) > -0.9999 or abs(float(e.z @ f.z)) < 0.9999 or np.linalg.norm(e.P - f.P) > 1:
            raise DonneesInvalides("les deux barres éclissées doivent être dans le prolongement l'une de l'autre")
        x, d, j = e.dedans, e.s.d, c["jeu"] / 2
        self._couper(e, e.P + x * j, x)
        self._couper(f, e.P - x * j, -x)
        d0, k = ea.diametre_trou(a.diametre), 0
        rangs = [j + c["e1"] + i * c["ps"] for i in range(int(c["ns"]) // 2)]
        L = rangs[-1] + c["e1"]
        hs = [(i - (int(c["na"]) - 1) / 2) * c["pa"] for i in range(int(c["na"]))]
        for q, sg in enumerate((1, -1), 1):
            n = sg * e.z
            o = e.P + n * d["h"] / 2
            p = self._plaque(a, f"S{q}", "Couvre-joint", o, n, x, rectangle(-c["bs"] / 2, c["bs"] / 2, -L, L), [(sy * c["ws"] / 2, sx * r, d0) for r in rangs for sx in (1, -1) for sy in (1, -1)], c["ts"], "")
            for y, z, _ in [(sy * c["ws"] / 2, sx * r, 0) for r in rangs for sx in (1, -1) for sy in (1, -1)]:
                k += 1
                self._boulon(a, k, p.monde((c["ts"], y, z)), -n, c["ts"] + d["tf"])
                self._percer(e.b.id if z > 0 else autre.id, p.monde((0, y, z)), n, d0, d["tf"])
        r = j + c["e1"]
        trous = [(sx * r, z, d0) for z in hs for sx in (1, -1)]
        for q, sg in enumerate((1, -1), 1):
            n = sg * e.y
            p = self._plaque(a, f"A{q}", "Couvre-joint", e.P + n * d["tw"] / 2, n, e.z, rectangle(-r - c["e1"], r + c["e1"], -c["ha"] / 2, c["ha"] / 2), trous, c["ta"], "")
            if sg == 1:
                for y, z, _ in trous:
                    k += 1
                    m = p.monde((0, y, z))
                    self._boulon(a, k, m + n * c["ta"], -n, 2 * c["ta"] + d["tw"])
                    self._percer(e.b.id if float((m - e.P) @ x) > 0 else autre.id, m, n, d0, d["tw"])

    def _pied(self, a, c, e):
        n = np.array([0, 0, math.copysign(1.0, e.dedans[2])]) if abs(e.dedans[2]) > 0.2 else e.dedans
        self._couper(e, e.P, n)
        k = int(c["tiges"])
        if k % 2:
            raise DonneesInvalides(ea.TIGES_PAIRES.format(k))
        d0, haut = ea.diametre_trou(a.diametre) if k else 0, e.z
        par = max(1, k // 2)
        zs = [(sz * c["entraxe"] / 2, (i - (par - 1) / 2) * c["ecart"]) for sz in ((-1, 1) if k > 1 else (0,)) for i in range(par)] if k else []
        if k > 1 and c["entraxe"] <= 0:  # pied articulé : toutes les tiges sur une seule file, dans l'axe
            zs = [(0.0, (i - (k - 1) / 2) * c["ecart"]) for i in range(k)]
        p = self._plaque(a, "P", "Platine", e.P, -n, haut, rectangle(-c["bp"] / 2, c["bp"] / 2, -c["hp"] / 2, c["hp"] / 2), [(y, z, d0) for z, y in zs], c["tp"], a.barre)
        self._cordons(a, e, e.P, n, lambda dy, dz, lg: c["a"])
        for i, (z, y) in enumerate(zs, 1):
            q = p.monde((0, y, z))
            self._boulon(a, i, q + n * (a.diametre * 1.6 + 5), -n, 0, tige=True, longueur=15 * a.diametre + c["tp"] + a.diametre * 1.6 + 5)

    def _oreille(self, a, c, e, o):
        """Plat taillé dans la platine du joint, du côté du support : son contour est prolongé et percé, sans soudure. La barre se boulonne sur la face du joint."""
        p = next((q for q in self.autres if q.id == o["joint"] + "b-P"), None)
        if p is None:
            raise DonneesInvalides(f"la platine du joint {o['joint']} n'est pas représentée")
        x, h, tw, debut, fin = e.dedans, c["hp"] / 2, e.s.d["tw"], c["z"] - (c["n2"] - 1) * c["p2"] / 2, o["bras"] + c["bp"]
        plan = lambda u, w: p.local(e.P + x * u + e.z * w)[1:]  # noqa: E731
        pts = [np.array(q) for q in polygone(p.corps[0].boucles[0])]
        racine = [plan(o["bras"] + c["bord"], w) for w in (-h, h)]
        for k in range(len(pts)):
            A, B = pts[k], pts[(k + 1) % len(pts)]
            t = B - A
            L = float(np.linalg.norm(t))
            t = t / L if L else t
            s = [float((q - A) @ t) for q in racine]
            if all(abs(float(np.cross((*(q - A), 0.0), (*t, 0.0))[2])) < 0.1 for q in racine) and min(s) > -0.1 and max(s) < L + 0.1:
                break
        else:
            raise DonneesInvalides(f"le plat ne touche pas le bord de la platine du joint {o['joint']}")
        ordre = (-h, h) if s[0] < s[1] else (h, -h)
        ajout = [plan(o["bras"] + c["bord"], ordre[0]), plan(fin, ordre[0]), plan(fin, ordre[1]), plan(o["bras"] + c["bord"], ordre[1])]
        contour_ = [*pts[: k + 1], *ajout, *pts[k + 1:]]
        net = [q for i, q in enumerate(contour_) if np.linalg.norm(q - contour_[i - 1]) > 0.05]
        d0 = ea.diametre_trou(a.diametre)
        trous = [plan(o["bras"] + debut + j * c["p2"], h - c["e1"] - i * c["p1"]) for i in range(int(c["n1"])) for j in range(int(c["n2"]))]
        p.corps[0].boucles[:] = [poly(net), *p.corps[0].boucles[1:], *(cercle(y, z, d0, True) for y, z in trous)]
        b = np.array(net)
        lg, ht = np.ptp(b, axis=0)
        p.designation = f"PL {c['tp']:g} × {lg:.0f} × {ht:.0f}".replace(".", ",")
        p.dimensions.update(l=float(lg), h=float(ht))
        p.aussi.append(a.id)
        self._couper(e, e.P + x * (o["bras"] + debut - c["e2b"]), x)
        joint = p.R[0]  # du plan du joint vers le support
        vide = float((p.origine - e.P) @ joint) - tw / 2  # deux barres d'épaisseurs d'âme différentes sur la même platine : la plus mince en est écartée d'autant, ce que le serrage ferme
        if not -0.05 < vide <= JEU_MAX:
            self.anomalies.append(f"{a.id} : {vide:.1f} mm entre l'âme de {a.barre} et la platine prolongée. Fourrure à prévoir.".replace(".", ",", 1))
        for i, (y, z) in enumerate(trous, 1):
            self._boulon(a, i, p.monde((c["tp"], y, z)), -joint, c["tp"] + tw + vide)
            self._percer(a.barre, p.monde((-vide, y, z)), joint, d0, tw)

    def _plat_ame(self, a, c, e):
        if a.id in self.prolongees:
            return self._oreille(a, c, e, self.prolongees[a.id])
        F, n = self._face(e, a, a.face)
        C, s = e.percer(F, n), e.s.d
        t0 = (s["tw"] / 2) if e.s.forme in ("I", "IPN", "PRS") else (s["tw"] - centre(e.s.forme, s)[0])
        x = e.dedans
        # distance de l'axe au support, à la hauteur z, sur la face du plat qui en est la plus loin : une barre biaise ne le fait pas entrer dans la paroi
        bord = lambda z: c["bord"] + max(float((F - (C + e.z * z + e.y * y)) @ n / (x @ n)) for y in (t0, t0 + c["tp"]))  # noqa: E731
        h, nx, d0 = c["hp"] / 2, int(c["n2"]), ea.diametre_trou(a.diametre)
        debut = c["z"] - (nx - 1) * c["p2"] / 2  # première file ; z va au centre du groupe
        self._couper(e, C + x * (debut - c["e2b"]), x)
        # contour dans le repère (haut × normale, haut) ; normale : y local de la barre
        yl = np.cross(e.z, e.y)
        sx = math.copysign(1, yl @ x)
        q = [(sx * bord(-h), -h), (sx * c["bp"], -h), (sx * c["bp"], h), (sx * bord(h), h)]
        trous = [(sx * (debut + j * c["p2"]), h - c["e1"] - i * c["p1"], d0) for i in range(int(c["n1"])) for j in range(nx)]
        p = self._plaque(a, "P", "Plat", C + e.y * t0, e.y, e.z, poly(q), trous, c["tp"], a.support)
        if self.soudures:  # deux cordons sur la hauteur du plat, un sur chaque face
            for i, (dy, sg) in enumerate(((t0, -1), (t0 + c["tp"], 1)), 1):
                self._cordon(a, f"S{i}", *(C + e.y * dy + x * bord(v) + e.z * v for v in (-h, h)), e.y * sg, C + e.y * dy + x * (bord(0.0) + 20), c["a"], a.support)
        for i, (y, z, _) in enumerate(trous, 1):
            o = p.monde((c["tp"], y, z))
            self._boulon(a, i, o, -e.y, c["tp"] + s["tw"])
            self._percer(a.barre, p.monde((0, y, z)), e.y, d0, s["tw"])
        q, k = self.pieces[a.support], self.sections[self.m.barre(a.support).profil].d
        if a.face == "ame" and "tf" in k:  # la poutre entre-t-elle entre les semelles du support ? Un tube n'en a pas : elle s'arrête devant sa face
            clair = k["h"] - 2 * k["tf"] - (0 if debut - c["e2b"] >= (k.get("r") or 0) else 2 * (k.get("r") or 0))  # sans les congés si la poutre s'arrête avant eux
            pris = abs(float(e.y @ q.R[2])) * (s.get("b") or 0) + abs(float(e.z @ q.R[2])) * s["h"]
            recul = debut - c["e2b"]  # la poutre s'arrête à cette distance de l'âme
            if pris > clair and recul < (k["b"] - k["tw"]) / 2:
                self.anomalies.append(f"{a.id} : {a.barre} n'entre pas entre les semelles de {a.support} ({pris:.0f} mm pour {clair:.0f} mm libres). Grugeage non représenté : à prévoir, ou éloignez les boulons du support.")

    def _semelle(self, a, c, e):
        """Barre posée sur la semelle de son support : deux boulons au travers des deux semelles, un de chaque côté de l'âme de la barre."""
        P, R, ks = self.extremites[a.support][0], self.axes[a.support], self.sections[self.m.barre(a.support).profil].d
        kb = e.s.d
        ecart = float((e.P - P) @ R[2])
        n = R[2] * math.copysign(1, ecart)
        if "tf" not in ks or "tf" not in kb:
            raise DonneesInvalides("la pose sur semelle demande deux profilés en I ou H")
        if abs(abs(ecart) - (ks["h"] + kb["h"]) / 2) > 1:
            raise DonneesInvalides(f"{a.barre} ne touche pas la semelle de {a.support}")
        d0 = ea.diametre_trou(a.diametre)
        self._couper(e, e.P + e.dedans * c["jeu"], e.dedans)
        for i, s in enumerate((-1, 1), 1):
            q = e.P - n * (kb["h"] / 2) + e.dedans * c["eb"] + e.y * (s * c["w"] / 2)  # plan de contact
            self._boulon(a, i, q + n * kb["tf"], -n, kb["tf"] + ks["tf"])
            self._percer(a.barre, q, -n, d0, kb["tf"])
            self._percer(a.support, q, n, d0, ks["tf"])

    def _gousset(self, a, c, e):
        s, d, x = e.s, e.s.d, e.dedans
        g = centre(s.forme, d)
        t = d.get("t") or d.get("tw") or d.get("b") or 0
        if s.forme == "L":
            y0, zb, ep = -g[0], d["h"] - c["e2"] - g[1], t
        elif s.forme in ("U", "UPN"):
            y0, zb, ep = -g[0], 0.0, d["tw"]
        elif s.forme == "PLAT":
            y0, zb, ep = -d["b"] / 2, 0.0, d["b"]
        else:
            raise DonneesInvalides("représentation du gousset prévue pour les cornières, les U et les plats seulement")
        F = n = None
        if a.support:
            r = [z for f in ("aile", "ame") for z in [self._face_ou_rien(e, a, f)] if z]
            if not r:
                raise DonneesInvalides(f"aucune face de {a.support} ne regarde la barre")
            F, n = max(r, key=lambda z: float(z[1] @ x))
        tg, b2 = c["tg"], c["bg"] / 2
        piece = self.pieces[e.b.id]
        if e.b.id not in self.adosses:  # la barre s'adosse au gousset, centré sur le plan des axes : deux cornières en croix passent de part et d'autre
            # la file de boulons est mise sur l'axe du modèle : l'effort va droit du boulon au nœud. Le centre de gravité de la cornière en est écarté dans les deux sens, ce que couvre 3.10.3 pour une cornière
            # tendue attachée par une aile (section nette réduite, calcul comme pour un effort centré)
            self.adosses[e.b.id] = (tg / 2 - y0, -zb)
            piece.origine = piece.origine + e.y * (tg / 2 - y0) - e.z * zb
        y0 += self.adosses[e.b.id][0]
        zb += self.adosses[e.b.id][1]
        dist = lambda z: float((F - (e.P + e.z * z)) @ n / (x @ n)) if F is not None else 0.0  # noqa: E731
        depart = max(dist(z) for z in (-max(d["h"] / 2, b2), max(d["h"] / 2, b2))) + 20
        d0, nb = ea.diametre_trou(a.diametre), int(c["n"])
        tete = 2 * c["e1"] + (nb - 1) * c["p1"]
        # la barre et la largeur utile du gousset partent après les pièces voisines du nœud
        Rx = np.array([x, e.y, np.cross(x, e.y)])
        s_ = 1.0 if Rx[2] @ e.z > 0 else -1.0
        q = piece.corps[0].points()[0]
        dy, dz = self.adosses[e.b.id]
        L = float(np.linalg.norm(self.extremites[e.b.id][1] - self.extremites[e.b.id][0]))
        zones = [dp.boite(e.P, Rx, 0, L / 2, r_[:, 0].min() + dy, r_[:, 0].max() + dy, *sorted((s_ * (r_[:, 1].min() + dz), s_ * (r_[:, 1].max() + dz)))) for r_ in dp.rectangles(s.forme, d, q)]
        voisins = self._voisins(e, a, L)
        porteur = [q.gonfle(dp.JEU) for q in dp.convexes(self.pieces[a.support])] if a.support else []  # la barre évite aussi son propre support, dont les semelles peuvent rencontrer son aile libre
        iv = dp.intervalles(zones, voisins + porteur, e.P, x) + dp.intervalles([dp.boite(e.P, Rx, 0, L / 2, y0 - tg, y0, -b2, b2)], voisins, e.P, x)
        depart0, butee = depart, max(0.3 * L, depart + 1)
        plan = lambda v: np.array([(v - e.P) @ x, (v - e.P) @ e.z])  # noqa: E731
        extra, cordon = {}, None
        if F is not None:
            u = np.cross(e.y, n)
            u /= np.linalg.norm(u)
            p0 = e.P + x * dist(0.0)
            tranche = dp.boite(e.P, Rx, -600, 0.3 * L + 600, y0 - tg, y0, -900, 900).borne(-n, -float(n @ F))  # devant le support seulement
            traces = dp.empreintes([q for q in voisins + dp.convexes(self.pieces[a.support]) if q.devant(n, float(n @ F))], tranche, e.P, x, e.z)
            bornes, du = self._bornes(a.support, p0, u, n), plan(e.P + u) - plan(e.P)
        while True:  # la barre recule tant que le gousset ne peut pas rejoindre son support
            depart = dp.depart_libre(iv, depart, tete + 20)
            if depart > butee:
                depart = min(dp.depart_libre(iv, depart0, tete + 20), butee)
                self.anomalies.append(f"{a.id} : aucun gousset ne rejoint {a.support or 'le nœud'} depuis {e.b.id} sans toucher une pièce voisine. Disposition à étudier.")
                break
            if F is None:
                break
            tete_ = np.array([(depart, -b2), (depart + tete, -b2), (depart + tete, b2), (depart, b2)])
            cordon = dp.contact(tete_, plan(p0), du, bornes, max(c["bg"], c["ls"]), 40.0, traces)
            if cordon:
                break
            depart += 20
        self._couper(e, e.P + x * depart, x)
        self.places.add((e.b.id, e.bout))
        xs = [depart + c["e1"] + i * c["p1"] for i in range(nb)]
        fin = depart + tete
        sx = math.copysign(1, np.cross(e.z, e.y) @ x)
        contour_ = [(depart, -b2), (fin, -b2), (fin, b2), (depart, b2)]
        if cordon:
            contour_ += [plan(p0 + u * v) for v in cordon]
            extra = {"ls": cordon[1] - cordon[0], "ex": abs(cordon[0] + cordon[1]) / 2}
        elif F is not None:
            contour_ += [(dist(-b2), -b2), (dist(b2), b2)]
        contour_ = dp.enveloppe(contour_)
        p = self._plaque(a, "G", "Gousset", e.P + e.y * (y0 - tg), e.y, e.z, poly([(sx * v, w) for v, w in contour_]), [(sx * v, zb, d0) for v in xs], tg, a.support or a.barre)
        p.dimensions.update(extra)
        if self.soudures and cordon:
            for i, (dy, sg) in enumerate(((y0 - tg, -1), (y0, 1)), 1):
                self._cordon(a, f"S{i}", *(p0 + e.y * dy + u * v for v in cordon), e.y * sg, p0 + e.y * dy + n * 20, c["a"], a.support)
        for i, v in enumerate(xs, 1):
            self._boulon(a, i, p.monde((0, sx * v, zb)), e.y, tg + ep)
            self._percer(a.barre, p.monde((tg, sx * v, zb)), -e.y, d0, ep)

    def _voisins(self, e: _Bout, a: Assemblage, L: float) -> list:
        """Pièces d'acier autour du nœud, à éviter. Une barre de contreventement dont le bout n'est pas encore posé au même nœud est ignorée : elle évitera celle-ci à son tour."""
        R = min(1200.0, L / 2)
        r = []
        for p in [*self.pieces.values(), *self.autres]:
            if p.id == e.b.id or p.genre in BOULONS or p.genre in SOUDURES or p.assemblage == a.id:
                continue
            if p.genre == "Profilé" and p.id in self.a_goussets:
                P = self.extremites[p.id]
                k = int(np.linalg.norm(P[1] - e.P) < np.linalg.norm(P[0] - e.P))
                if np.linalg.norm(P[k] - e.P) < 5 and (p.id, "ij"[k]) in self.a_goussets[p.id] and (p.id, "ij"[k]) not in self.places:
                    continue
            r += [q.gonfle(dp.JEU) for q in dp.convexes(p) if (q.bas < e.P + R).all() and (q.haut > e.P - R).all()] if p.id != a.support else []
        return r

    def _bornes(self, support: str, p0, u, n) -> tuple[float, float]:
        """Étendue de la face du support le long de u, depuis p0."""
        p, d = self.pieces[support], self.sections[self.m.barre(support).profil].d
        c, o, w = p.corps[0], p.local(p0), p.R @ u
        aile = abs(float(p.R[2] @ n)) > 0.7
        demi = (d.get("b") or d["d"]) / 2 if aile else d.get("h", d.get("d")) / 2 - (d.get("tf") or 0) - (d.get("r") or 0)
        lo, hi = -1e4, 1e4
        for q, v, a, b in ((o[0], w[0], c.debut[0], c.fin[0]), (o[1] if aile else o[2], w[1] if aile else w[2], -demi, demi)):
            if abs(v) > 1e-6:
                s = sorted(((a - q) / v, (b - q) / v))
                lo, hi = max(lo, s[0]), min(hi, s[1])
        return lo, hi

    def _face_ou_rien(self, e, a, f):
        try:
            return self._face(e, a, f)
        except DonneesInvalides:
            return None


# ------------------------------------------------------------------ repérage

PREFIXES = {"Poteau": "P", "Poutre": "T", "Arbalétrier": "A", "Panne": "N", "Lisse": "L", "Contreventement": "C", "Diagonale": "D", "Montant": "M", "Membrure": "B",
            "Membrure supérieure": "B", "Membrure inférieure": "B", "Sablière": "S", "Potelet": "Q", "Jambage": "J", "Linteau": "J", "Buton": "U", "Poutre de plancher": "T", "Solive": "V", "Poteau de mezzanine": "P",
            "Poutre de roulement": "W", "Corbeau": "K"}


def signature(p: Piece) -> tuple:
    """Deux pièces de même signature sont interchangeables : même contour, mêmes coupes, mêmes trous, à 0,5 mm près."""
    a = lambda *v: tuple(round(float(x) * 2) for x in v)  # noqa: E731
    pente = lambda c: (round(c[1], 4) + 0.0, round(c[2], 4) + 0.0)  # noqa: E731
    base = min((c.debut[0] for c in p.corps), default=0)
    corps = tuple((tuple(a(*q) for b in c.boucles for s in b for q in s[1:]) if p.genre not in PROFILES else (), a(c.debut[0] - base, c.fin[0] - base), pente(c.debut), pente(c.fin)) for c in p.corps)
    trous = tuple(sorted((a(h.centre[0] - base, *h.centre[1:]), tuple(round(abs(x), 2) for x in h.axe), round(h.d, 1)) for h in p.percages))
    return p.genre, p.designation, p.materiau, corps, trous


def _points(p: Piece) -> tuple[np.ndarray, np.ndarray]:
    """Coins du contour et centres des trous d'un plat, dans son plan."""
    b = p.corps[0].boucles
    c = np.array([s[1] for s in b[0]])
    t = [polygone(x) for x in b[1:]]
    return c, np.array([(*((q.min(0) + q.max(0)) / 2), np.ptp(q[:, 0])) for q in t]).reshape(-1, 3)


def rotations(p: Piece) -> list[tuple[int, int, int]]:
    """Demi-tours qui ramènent la section sur elle-même : la pièce retournée est la même pièce."""
    if p.forme in ("I", "IPN", "RHS", "CHS", "PLAT", "ROND"):
        return [(1, 1, 1), (1, -1, -1), (-1, -1, 1), (-1, 1, -1)]
    return [(1, 1, 1), (-1, 1, -1)] if p.forme in ("U", "UPN") else [(1, 1, 1)]


def forme_libre(p: Piece, portees=()) -> tuple:
    """Signature indépendante de la façon dont la pièce est posée : un poteau de gauche retourné devient un poteau de droite.

    `portees` : plats soudés à un profilé, qui doivent coïncider aussi. Seules de vraies rotations sont admises, jamais une image miroir.
    """
    e = lambda v: tuple(int(round(float(x) * 2)) for x in v)  # noqa: E731
    if p.genre in PLATS:
        c, t = _points(p)
        g = c.min(0)
        L = np.ptp(c, axis=0)
        r = []
        for tourne in (False, True):
            for sx in (1, -1):
                for sy in (1, -1):  # un plat percé de part en part se retourne aussi
                    def f(q, sx=sx, sy=sy, tourne=tourne):
                        q = q - g
                        q = np.column_stack([q[:, 0] if sx > 0 else L[0] - q[:, 0], q[:, 1] if sy > 0 else L[1] - q[:, 1]])
                        return q[:, ::-1] if tourne else q
                    r.append((tuple(sorted(e(q) for q in f(c))), tuple(sorted((*e(q), round(float(d), 1)) for q, d in zip(f(t[:, :2]), t[:, 2], strict=True)))))
        return p.genre, p.materiau, round(p.dimensions["t"], 2), min(r)
    c = p.corps[0]
    S = c.debut[0] + c.fin[0]
    objets = []
    for q in portees:
        co, t = _points(q)
        for quoi, pts in (("c", co), ("t", t[:, :2])):
            for x in (q.corps[0].debut[0], q.corps[0].fin[0]):
                if len(pts):
                    objets.append((quoi, q.materiau, (np.column_stack([np.full(len(pts), x), pts]) @ q.R + q.origine - p.origine) @ p.R.T))
    autres = [(q.debut, q.fin) for q in p.corps[1:]]  # deuxième moitié d'une coupe en V
    r = []
    for sx, sy, sz in rotations(p):
        k = np.array([sx, sy, sz])
        o = np.array([0 if sx > 0 else S, 0, 0])
        tour = lambda a, b: [(pl[0] if sx > 0 else S - pl[0], sx * sy * pl[1], sx * sz * pl[2]) for pl in ((a, b) if sx > 0 else (b, a))]  # noqa: E731, B023
        bouts = tour(c.debut, c.fin)
        if autres:  # les deux moitiés, dans un ordre qui ne dépend pas de la pose
            bouts = [x for q in sorted([tour(c.debut, c.fin), *(tour(*q) for q in autres)]) for x in q]
        x0 = bouts[0][0]
        d = np.array([x0, 0, 0])
        r.append((tuple((*e((b[0] - x0,)), round(b[1], 3) + 0.0, round(b[2], 3) + 0.0) for b in bouts),
                  tuple(sorted((*e(np.array(h.centre) * k + o - d), *(int(round(abs(a) * 100)) for a in h.axe), round(h.d, 1)) for h in p.percages)),
                  tuple(sorted((quoi, mat, *e(v)) for quoi, mat, pts in objets for v in pts * k + o - d))))
    return p.genre, p.designation, p.materiau, min(r)


def reperer(pieces: list[Piece]) -> None:
    """Repères de débit (toute pièce) : une lettre selon la nature pour les profilés, « pl » pour les plats. Pièces identiques, repère identique."""
    vus, n = {}, {}
    for p in pieces:
        if p.genre in SOUDURES:
            continue
        if p.genre in BOULONS:
            p.repere = p.designation
            continue
        k = forme_libre(p)
        if k not in vus:
            pre = PREFIXES.get(p.nature, "R") if p.genre in PROFILES else "pl"
            n[pre] = n.get(pre, 0) + 1
            vus[k] = f"{pre}{n[pre]}"
        p.repere = vus[k]


def modele_detail(m: ModeleStructure, profils: dict, soudures=True) -> ModeleDetail:
    """Les bracons du modèle y sont des barres comme les autres. `modele` : le modèle ainsi complété, pour les plans."""
    from ..structure.bracons import en_barres

    try:
        n = en_barres(m, lambda b: (section_du_catalogue(b.profil, profils[b.profil]), None))
    except (ErreurCharpente, KeyError):
        n = m
    d = Constructeur(n, profils, soudures).construire()
    d.modele = n
    return d
