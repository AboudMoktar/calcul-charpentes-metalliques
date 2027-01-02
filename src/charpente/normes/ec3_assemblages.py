"""Assemblages selon EN 1993-1-8:2005 : boulons, soudures, platines articulées, plats d'âme, goussets, encastrements par platine, pieds de poteau.

Unités : N, mm, N/mm². Chaque contrôle garde son article. Ce qui n'est pas programmé est rendu « non traité ».
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace

from ..domaine.erreurs import DonneesInvalides
from ..domaine.qualification import Controle, Exigence, Methode, Statut, declarer
from . import ancrages_beton as ab
from .ec3_barres import Acier, Coefficients, Section
from .platine_contact import traction_elastique

NORME = "EN 1993-1-8:2005"
NON_TRAITE = ["fatigue et séisme", "incendie", "rigidité en rotation des éclissages et des nœuds de tubes", "robustesse et efforts accidentels", "soudabilité et choix de la nuance",
              "armatures d'ancrage et béton armé de la fondation (EN 1992-1-1)", "gousset comprimé : voilement"]
CLASSES = {"4.6": (240, 400), "4.8": (320, 400), "5.6": (300, 500), "5.8": (400, 500), "6.8": (480, 600), "8.8": (640, 800), "10.9": (900, 1000)}  # tableau 3.1
# d : (section résistante As, surplat de l'écrou) ; ISO 898-1 et ISO 4032
BOULONS = {12: (84.3, 18), 14: (115, 21), 16: (157, 24), 18: (192, 27), 20: (245, 30), 22: (303, 34), 24: (353, 36), 27: (459, 41), 30: (561, 46), 36: (817, 55)}
RAC3 = math.sqrt(3)
RONDELLE = {12: 24.0, 14: 28.0, 16: 30.0, 18: 34.0, 20: 37.0, 22: 39.0, 24: 44.0, 27: 50.0, 30: 56.0, 36: 66.0}  # diamètre extérieur, EN ISO 7089


def surangle(d: int) -> float:
    """Entre deux coins opposés de l'écrou, tiré de son surplat."""
    return 2 * BOULONS[d][1] / RAC3


def diametre_trou(d: float) -> float:
    """Trou rond normal (EN 1090-2, tableau 11)."""
    return d + (1 if d <= 14 else 2 if d <= 24 else 3)


def beta_w(a: Acier) -> float:
    """Tableau 4.1, d'après la résistance du métal de base le plus faible."""
    return 0.8 if a.fu <= 360 else 0.85 if a.fu <= 430 else 0.9 if a.fu <= 510 else 1.0


@dataclass
class Boulon:
    d: int
    classe: str = "8.8"
    filetage_cisaille: bool = True

    def __post_init__(self):
        if self.d not in BOULONS or self.classe not in CLASSES:
            raise DonneesInvalides(f"Boulon inconnu : M{self.d} {self.classe}.")

    @property
    def nom(self) -> str:
        return f"M{self.d} {self.classe}"

    @property
    def As(self) -> float:
        return BOULONS[self.d][0]

    @property
    def d0(self) -> float:
        return diametre_trou(self.d)

    @property
    def fub(self) -> float:
        return CLASSES[self.classe][1]

    @property
    def dm(self) -> float:
        """Diamètre moyen entre surplat et surangle."""
        s = BOULONS[self.d][1]
        return s * (1 + 2 / RAC3) / 2

    def Fv(self, k: Coefficients) -> float:
        """Cisaillement par plan (tableau 3.4)."""
        if not self.filetage_cisaille:
            return 0.6 * self.fub * math.pi * self.d**2 / 4 / k.gamma_m2
        return (0.6 if self.classe in ("4.6", "5.6", "8.8") else 0.5) * self.fub * self.As / k.gamma_m2

    def Ft(self, k: Coefficients) -> float:
        return 0.9 * self.fub * self.As / k.gamma_m2

    def Bp(self, t: float, a: Acier, k: Coefficients) -> float:
        """Poinçonnement."""
        return 0.6 * math.pi * self.dm * t * a.fu / k.gamma_m2

    def Fb(self, t: float, a: Acier, k: Coefficients, e1: float | None, p1: float | None, e2: float | None, p2: float | None) -> float:
        """Pression diamétrale (tableau 3.4). e1, p1 dans la direction de l'effort ; None : sans objet."""
        d0 = self.d0
        ad = min([1e9 if e1 is None else e1 / (3 * d0), 1e9 if p1 is None else p1 / (3 * d0) - 0.25])
        k1 = min([2.5, *(c * x / d0 - 1.7 for c, x in ((2.8, e2), (1.4, p2)) if x is not None)])
        return max(0.0, k1 * min(1.0, ad, self.fub / a.fu) * a.fu * self.d * t / k.gamma_m2)


def soudure_simplifiee(a: Acier, k: Coefficients) -> float:
    """Résistance fvw,d d'un cordon d'angle par mm² de gorge (4.5.3.3)."""
    return a.fu / RAC3 / (beta_w(a) * k.gamma_m2)


def beta_lf(Lj: float, d: float) -> float:
    """Assemblage long : réduction du cisaillement des boulons (3.8, formule (3.5)). Lj : entre axes des boulons extrêmes, dans le sens de l'effort."""
    return min(1.0, max(0.75, 1 - (Lj - 15 * d) / (200 * d))) if Lj > 15 * d else 1.0


def beta_lw(Lj: float, a: float) -> float:
    """Cordon long d'un assemblage à recouvrement : 1,2 - 0,2·Lj/(150·a), au plus 1 (4.11, formule (4.9))."""
    return min(1.0, max(0.0, 1.2 - 0.2 * Lj / (150 * a))) if a > 0 else 0.0


def kwc(sigma: float, fy: float) -> float:
    """Âme de poteau comprimée en travers : effet de sa contrainte longitudinale de compression (6.2.6.2(2)). sigma : à la racine du congé, positive en compression."""
    return 1.0 if sigma <= 0.7 * fy else max(0.0, 1.7 - sigma / fy)


def traction_cisaillement(b: Boulon, k: Coefficients, Ft: float, Fv: float, FvRd: float | None = None) -> Controle:
    """Interaction dans un boulon (tableau 3.4) : Fv,Ed/Fv,Rd + Ft,Ed/(1,4·Ft,Rd) ≤ 1."""
    FvRd = b.Fv(k) if FvRd is None else FvRd
    return Controle("interaction_boulon", "Boulon, traction et cisaillement ensemble", "tableau 3.4", Fv / FvRd + Ft / (1.4 * b.Ft(k)) if FvRd > 0 else math.inf,
                    formule="Fv,Ed/Fv,Rd + Ft,Ed/(1,4·Ft,Rd)", valeurs={"Ft,Ed": (Ft / 1e3, "kN"), "Fv,Ed": (Fv / 1e3, "kN"), "Ft,Rd": (b.Ft(k) / 1e3, "kN"), "Fv,Rd": (FvRd / 1e3, "kN")})


def _pinces(b: Boulon, t: float, e1, p1, e2, p2) -> list[Controle]:
    """Distances minimales et maximales (tableau 3.3). Maximales : pièces exposées aux intempéries, côté sûr."""
    d0, r = b.d0, []
    for nom, v, mini, maxi in (("e1", e1, 1.2 * d0, 4 * t + 40), ("e2", e2, 1.2 * d0, 4 * t + 40), ("p1", p1, 2.2 * d0, min(14 * t, 200)), ("p2", p2, 2.4 * d0, min(14 * t, 200))):
        if v is None:
            continue
        val = {nom: (v, "mm"), "minimum": (mini, "mm"), "maximum": (maxi, "mm")}
        r.append(Controle(f"pince_{nom}", f"Distance {nom} minimale", "tableau 3.3", mini / v if v > 0 else math.inf, formule=f"{nom},min / {nom}", valeurs=val))
        if v > maxi:
            r.append(Controle(f"pince_max_{nom}", f"Distance {nom} maximale", "tableau 3.3", v / maxi, formule=f"{nom} / {nom},max", valeurs=val))
    return r


def _bloc(Ant: float, Anv: float, a: Acier, k: Coefficients, excentre: bool) -> float:
    """Arrachement de bloc (3.10.2)."""
    return (0.5 if excentre else 1.0) * a.fu * max(Ant, 0) / k.gamma_m2 + a.fy * max(Anv, 0) / RAC3 / k.gamma_m0


def _c(code, nom, art, E, R, formule, **val) -> Controle:
    u = E / R if R > 0 else (0.0 if E == 0 else math.inf)
    return Controle(code, nom, art, u, formule=formule, valeurs={"Ed": (E / 1e3, "kN"), "Rd": (R / 1e3, "kN"), **val})


# ------------------------------------------------------------------------------------------ tronçon en T (6.2.4)


def alpha_raidi(m: float, m2: float, e: float) -> float:
    """Coefficient α de la figure 6.11. Équations des courbes : Moore et Wald, « Design of Structural Connections to Eurocode 3 », question 6.2."""
    l1, l2 = m / (m + e), m2 / (m + e)

    def courbe(al):
        s1 = 1.25 / (al - 2.75)
        s2 = al * s1 / 2
        return s1 if l2 >= s2 else s1 + (1 - s1) * ((s2 - l2) / s2) ** (0.185 * al**1.785)

    lo, hi = 4.45, 8.0
    if courbe(lo) <= l1:
        return lo
    if courbe(hi) >= l1:
        return hi
    for _ in range(60):
        x = (lo + hi) / 2
        lo, hi = (x, hi) if courbe(x) > l1 else (lo, x)
    return (lo + hi) / 2


@dataclass
class TronconT:
    l1: float
    l2: float
    m: float
    n: float
    t: float
    Mpl1: float
    Mpl2: float
    F1: float
    F2: float
    F3: float
    n_boulons: int = 2

    @property
    def F(self) -> float:
        return min(self.F1, self.F2, self.F3)

    @property
    def mode(self) -> int:
        return 1 + [self.F1, self.F2, self.F3].index(self.F)


def troncon_t(cp: float, nc: float, m: float, e: float, t: float, a: Acier, b: Boulon, k: Coefficients, boulons: int = 2, levier: bool = True) -> TronconT:
    """Résistance d'un tronçon en T équivalent (tableau 6.2, méthode 1). levier = False : pas d'effet de levier (pied de poteau)."""
    n = min(e, 1.25 * m)
    l1, l2 = min(cp, nc), nc
    M1, M2 = (0.25 * x * t**2 * a.fy / k.gamma_m0 for x in (l1, l2))
    S = boulons * min(b.Ft(k), b.Bp(t, a, k))
    if levier:
        return TronconT(l1, l2, m, n, t, M1, M2, 4 * M1 / m, (2 * M2 + n * S) / (m + n), S, boulons)
    return TronconT(l1, l2, m, n, t, M1, M2, 2 * M1 / m, 2 * M1 / m, S, boulons)


# ------------------------------------------------------------------------------------------ platine articulée


@dataclass
class PlatineArticulee:
    """Platine soudée à l'âme de la poutre, deux files verticales de boulons."""

    hp: float
    bp: float
    tp: float
    n1: int  # rangées
    e1: float
    p1: float
    w: float  # entraxe des deux files
    boulon: Boulon
    a: float  # gorge du cordon, de part et d'autre de l'âme
    acier: Acier


def platine_articulee(p: PlatineArticulee, poutre: Section, ap: Acier, t_support: float, acier_support: Acier, k: Coefficients, V: float, N: float = 0.0) -> list[Controle]:
    V = abs(V)
    b, n = p.boulon, 2 * p.n1
    e2 = (p.bp - p.w) / 2
    tw = poutre.d["tw"]
    pp = p.p1 if p.n1 > 1 else None
    bl = beta_lf((p.n1 - 1) * p.p1, b.d)
    Fv = bl * b.Fv(k)
    r = [_c("boulons", f"Boulons au cisaillement, {n} {b.nom}", "3.6.1, 3.8 et tableau 3.4", V, n * Fv, "VEd / (n·βLf·Fv,Rd)", **{"Fv,Rd": (Fv / 1e3, "kN"), "βLf": (bl, "-")})]
    if V > 0.8 * n * Fv:  # contrôle à part : il reste visible même si une autre combinaison donne un taux plus fort
        r.append(Controle("boulons_p358", "Boulons au cisaillement, part laissée à la traction", "SCI P358, contrôle 8", V / (n * Fv), formule="VEd / (n·βLf·Fv,Rd)",
                          partiel="l'effort dépasse 0,8·n·Fv,Rd, limite du guide SCI P358, qui laisse une part à la traction née de la rotation de la poutre. L'EN 1993-1-8 n'en dit rien et l'exemple du JRC ne l'applique pas"))
    for nom, t, a, ee1, ee2 in (("platine", p.tp, p.acier, p.e1, e2), ("support", t_support, acier_support, None, None)):
        bout, cour = b.Fb(t, a, k, ee1, pp, ee2, p.w), b.Fb(t, a, k, None, pp, ee2, p.w)
        tot = 2 * (min(bout, Fv) + (p.n1 - 1) * min(cour, Fv)) if max(bout, cour) <= Fv else n * min(bout, cour)
        r.append(_c(f"pression_{nom}", f"Pression diamétrale, {nom}", "tableau 3.4 et 3.7", V, tot, "VEd / ΣFb,Rd", **{"Fb,Rd bout": (bout / 1e3, "kN"), "t": (t, "mm")}))
    d0, half = b.d0, V / 2
    r += [_c("platine_brute", "Platine au cisaillement, section brute", "EN 1993-1-1, 6.2.6", half, p.hp * p.tp * p.acier.fy / (1.27 * RAC3 * k.gamma_m0), "(VEd/2) / (hp·tp·fy/(1,27·√3·γM0))"),
          _c("platine_nette", "Platine au cisaillement, section nette", "EN 1993-1-1, 6.2.6", half, p.tp * (p.hp - p.n1 * d0) * p.acier.fu / (RAC3 * k.gamma_m2), "(VEd/2) / (Av,net·fu/(√3·γM2))"),
          _c("platine_bloc", "Platine, arrachement de bloc", "3.10.2(3)", half, _bloc(p.tp * (e2 - d0 / 2), p.tp * (p.hp - p.e1 - (p.n1 - 0.5) * d0), p.acier, k, True), "(VEd/2) / Veff,2,Rd"),
          _c("ame", "Âme de la poutre au droit de la platine", "EN 1993-1-1, 6.2.6", V, p.hp * tw * ap.fy / RAC3 / k.gamma_m0, "VEd / (hp·tw·fy/(√3·γM0))"),
          _c("soudure", "Soudure de la platine sur l'âme", "4.5.3.3", V, 2 * p.a * (p.hp - 2 * p.a) * soudure_simplifiee(_faible(p.acier, ap), k), "VEd / (2·a·leff·fvw,d)", a=(p.a, "mm"))]
    if p.hp < 1.36 * p.w:
        r.append(_c("platine_flexion", "Platine en flexion dans son plan", "EN 1993-1-1, 6.2.5", half, p.tp * p.hp**2 / 6 * p.acier.fy / k.gamma_m0 / max((p.w - tw) / 2, 1e-9), "(VEd/2) / (Wel·fy/(γM0·(w - tw)/2)), si hp < 1,36·w"))
    if abs(N) > 1e-6:
        r.append(Controle("effort_normal", "Effort normal dans la platine articulée", "6.2.4", None, motif=f"NEd = {N / 1e3:.1f} kN : la traction ou la compression n'est pas vérifiée pour ce type".replace(".", ",", 1)))
    if p.hp > poutre.d["h"] - 2 * poutre.d["tf"]:
        r.append(Controle("hauteur", "Hauteur de la platine", "géométrie", p.hp / (poutre.d["h"] - 2 * poutre.d["tf"]), formule="hp / (h - 2·tf)"))
    return r + _pinces(b, min(p.tp, t_support), p.e1, pp, e2, p.w) + [_gorge(p.a, min(p.tp, tw))]


def _faible(a: Acier, b: Acier) -> Acier:
    return a if a.fu <= b.fu else b


def _gorge(a: float, t: float) -> Controle:
    return Controle("gorge", "Gorge minimale", "4.5.2(2)", 3.0 / a if a > 0 else math.inf, formule="3 mm / a", valeurs={"a": (a, "mm")})


# ------------------------------------------------------------------------------------------ plat d'âme (fin plate)


@dataclass
class PlatAme:
    """Plat soudé au support, boulonné à l'âme de la poutre."""

    hp: float
    bp: float
    tp: float
    n1: int
    n2: int
    e1: float
    p1: float
    p2: float
    z: float  # du support au centre de gravité des boulons
    e2: float  # du bord libre du plat à la dernière file
    e2b: float  # du bout de la poutre à la première file
    boulon: Boulon
    a: float
    acier: Acier
    e1b: float | None = None  # du haut de l'âme (ou de l'entaille) au premier boulon


def place_du_plat(sup: Section, face: str) -> float | None:
    """Hauteur plane du support où souder un plat d'âme, en mm : face d'un tube sans ses arrondis (3·t, comme b0 - 3·t0 au 7.1.2), âme d'un I sans ses congés. None : pas de limite."""
    d = sup.d
    if sup.forme == "RHS":
        return (d["h"] if face == "ame" else d["b"]) - 3 * d["t"]
    return d["h"] - 2 * (d["tf"] + (d.get("r") or 0.0)) if face == "ame" and "tf" in d else None


CALAGE_AME = 0.75


def lignes_de_rupture(d: float, t: float, fy: float, long: float, travers: float, bout: float | None = None, encastree: bool = False) -> float:
    """Charge des lignes de rupture d'une âme de hauteur droite d, chargée par un plat rigide couvrant long (le long du support) × travers. mp = fy·t²/4, β = travers/d plafonné à 0,85, η = long/d.

    Bords articulés : 4·mp·(η + 2·√2·√(1 - β))/(1 - β). Bords encastrés : 8·mp·(η + 2·√(1 - β))/(1 - β).
    bout : distance du plat à l'extrémité libre du support. À moins de 0,71·d, le mécanisme ne se développe que d'un côté : on compte la moitié de celui d'un plat double, c'est-à-dire au ras du bord."""
    be, eta, c = min(0.85, travers / d), long / d, 0.5 if bout is not None and bout < 0.71 * d else 1.0
    if encastree:
        return 2 * fy * t**2 * (eta + 2 * c * math.sqrt(1 - be)) / (1 - be)
    return fy * t**2 * (eta + 2 * c * math.sqrt(2 * (1 - be))) / (1 - be)


def resistance_ame(d: float, t: float, fy: float, long: float, travers: float, n: float, bout: float | None = None) -> float:
    """Résistance retenue pour l'âme d'un I tirée ou poussée par un plat. n : compression longitudinale rapportée à fy.

    Les lignes de rupture sont des bornes supérieures : elles sont donc calées sur des calculs indépendants (OpenSees 3.8, coques élasto-plastiques, bords articulés, petits déplacements ; docs/VALIDATION_PAROIS.md).
    0,75·√(1 - n²) fois la solution à bords articulés reste sous chacun de ces calculs. Le coefficient km = 1,3·(1 - n) du tableau 7.13, appliqué aux bords encastrés, plafonne le tout aux fortes compressions.
    Jusqu'à la 0.14.0, min(0,5 ; km) fois la solution à bords encastrés dépassait ces calculs de 6 % à n = 0,6, pour un plat le long du support."""
    n = min(1.0, max(0.0, n))
    return min(CALAGE_AME * math.sqrt(1 - n * n) * lignes_de_rupture(d, t, fy, long, travers, bout), 1.3 * (1 - n) * lignes_de_rupture(d, t, fy, long, travers, bout, True))


PARTIEL_AME = ("l'EN 1993-1-8 ne donne pas de règle pour un plat qui tire ou pousse sur l'âme d'un I ; ce taux n'est pas une vérification normative. Lignes de rupture calées sur les calculs OpenSees de l'auteur, "
               "sans essai de laboratoire ni relecture par un ingénieur indépendant. À justifier par un autre moyen")
PARTIEL_ENVELOPPE = ("le tableau 7.13 porte sur un seul plat ; l'étendre à plusieurs plats proches est un choix du logiciel, non une vérification normative. À justifier par un autre moyen")
PARTIEL_PLATINE = ("l'EN 1993-1-8 ne traite pas une platine de joint prolongée qui reçoit une autre barre ; le partage des efforts entre les cordons est une hypothèse de l'auteur, sans référence publiée. "
                   "Ce taux n'est pas une vérification normative. À justifier par un autre moyen")


def paroi_plat(p: PlatAme, sup: Section | None, asup: Acier | None, face: str, k: Coefficients, V: float, N: float, n: float | None = None, travers: bool | None = None, bout: float | None = None) -> list[Controle]:
    """Paroi du support qui reçoit un plat soudé, sous V le long du plat et N perpendiculaire à la paroi (valeur nette au nœud).

    travers : la hauteur du plat est en travers du support (panne sur l'âme d'un arbalétrier) et non le long de son axe (sablière sur l'âme d'un poteau, gousset).
        None : orientation inconnue, le plus défavorable des deux sens est rendu.
    n : contrainte de compression longitudinale de cette paroi au droit du plat, rapportée à fy ; None : inconnue, et l'effort normal n'est alors pas vérifié.
    bout : distance du plat à l'extrémité libre du support, mm ; None : loin de toute extrémité libre.

    V : cisaillement local de la paroi de part et d'autre du plat, et poinçonnement (paroi plus résistante que le plat en traction).
    N sur un tube : tableau 7.13 rectifié (EN 1993-1-8:2005/AC:2009, p. 13 et 14), lu sur le texte officiel et retrouvé dans Tata Steel, Design of welded joints, 5.3.7 et 5.3.8.
        Plat longitudinal : km·fy0·t0²·(2·h1/b0 + 4·√(1 - t1/b0)), km = 1,3·(1 - n) ≤ 1. Moment dans le plan du plat : 0,5·N1,Rd·h1.
        Plat transversal : kn·fy0·t0²·(2 + 2,8·β)/√(1 - 0,9·β), kn = 1,3 - 0,4·n/β ≤ 1, avec le poinçonnement et la largeur efficace du plat. Moment dans le plan du plat : 0,5·N1,Rd·b1.
    N sur l'âme d'un I : `resistance_ame`, hors EN 1993-1-8. Le guide SCI P358 (contrôle 14) prend 8·mp·(η + 1,5·√(1 - β))/(1 - β), compression du poteau comprise.
    N sur une semelle : âme du support en travers (6.2.6.2 et 6.2.6.3) ; plat en travers de la semelle : largeur efficace en plus (4.10 et 6.2.6.4.3).
    """
    code, nom = "paroi_support", "Paroi du support au droit du plat"
    if sup is None or asup is None:
        return [Controle(code, nom, "6.2.6 et 7.5", None, motif="support non défini")]
    if travers is None:
        a, b = ({c.code: c for c in paroi_plat(p, sup, asup, face, k, V, N, n, sens, bout)} for sens in (True, False))
        rang = lambda c: -1.0 if c is None else math.inf if c.taux is None else c.taux  # noqa: E731
        return [max((a.get(c), b.get(c)), key=rang) for c in {**a, **b}]
    d, V, N, comp = sup.d, abs(V), abs(N), N < 0
    tube = sup.forme == "RHS"
    if not tube and "tw" not in d:
        return [Controle(code, nom, "6.2.6 et 7.5", None, motif="paroi de cette forme de support non programmée")]
    t = d["t"] if tube else d["tw"] if face == "ame" else d["tf"]
    place = place_du_plat(sup, face)
    r = [_c(code, nom + ", cisaillement local", "EN 1993-1-1, 6.2.6", V, 2 * p.hp * t * asup.fy / RAC3 / k.gamma_m0, "VEd / (2·hp·t·fy/(√3·γM0))", t=(t, "mm")),
         Controle("paroi_poinconnement", nom + ", poinçonnement", "tableaux 7.3 et 7.13", (V * p.z / (p.tp * p.hp**2 / 6) + N / (p.hp * p.tp)) * p.tp / (2 * t * asup.fy / RAC3),
                  formule="σEd·tp / (2·t·fy/√3)", valeurs={"t": (t, "mm"), "tp": (p.tp, "mm")})]
    if place is not None and (travers or tube):
        r.append(_c("paroi_hauteur", "Plat sur la partie plane du support", "disposition constructive", p.hp if travers else p.tp, place, "largeur du plat / largeur plane"))
    libre = place if tube else d["h"] - 2 * (d["tf"] + (d.get("r") or 0.0))
    if tube:
        return r + _paroi_de_tube(p, sup, asup, face, k, V, N, n, travers, nom)
    if N <= 1e-6:
        return r
    if face == "ame":
        if n is None:
            return [*r, Controle("paroi_normale", nom + ", effort normal", "hors EN 1993-1-8", None, motif="contrainte longitudinale du support non fournie : sa réduction ne peut pas être établie")]
        long, large = (p.tp, p.hp) if travers else (p.hp, p.tp)
        r.append(_c("paroi_normale", nom + ", effort normal", "hors EN 1993-1-8 : lignes de rupture calées sur OpenSees ; voir SCI P358, contrôle 14", N, resistance_ame(libre, t, asup.fy, long, large, n, bout) / k.gamma_m0,
                    "NEd / (0,75·√(1-n²)·fy·t²·(η + 2·√2·√(1-β))/(1-β))", β=(min(0.85, large / libre), "-"), η=(long / libre, "-"), n=(max(0.0, n), "-"), **({"au bout libre": (bout, "mm")} if bout is not None and bout < 0.71 * libre else {})))
        r[-1].partiel = PARTIEL_AME
        return r
    rc = d.get("r") or 0.0
    beff = (p.tp + 2 * math.sqrt(2) * p.a if travers else p.hp) + 5 * (d["tf"] + rc)
    lam = 0.932 * math.sqrt(beff * libre * asup.fy / (asup.E * d["tw"] ** 2))
    rho = 1.0 if lam <= 0.72 or not comp else (lam - 0.2) / lam**2
    r.append(_c("paroi_normale", nom + ", effort normal dans l'âme", "6.2.6.2 et 6.2.6.3", N, beff * d["tw"] * asup.fy * min(1 / k.gamma_m0, rho / k.gamma_m1 if comp else 1 / k.gamma_m0), "NEd / (ρ·beff·tw·fy/γM)", beff=(beff, "mm")))
    if travers:
        bw = min(p.hp, d["tw"] + 2 * rc + 7 * min(1.0, d["tf"] * asup.fy / (p.tp * p.acier.fy)) * d["tf"])
        r.append(_c("paroi_largeur", "Plat en travers de la semelle, largeur efficace", "4.10 et 6.2.6.4.3", N, bw * p.tp * p.acier.fy / k.gamma_m0, "NEd / (beff·tp·fy/γM0)", beff=(bw, "mm")))
    return r


def _paroi_de_tube(p: PlatAme, sup: Section, asup: Acier, face: str, k: Coefficients, V: float, N: float, n: float | None, travers: bool, nom: str) -> list[Controle]:
    """Tableau 7.13 rectifié : plat longitudinal ou transversal sur la face d'un tube rectangulaire. γM5 = 1,0 recommandé."""
    d, t = sup.d, sup.d["t"]
    b0, h0 = (d["h"], d["b"]) if face == "ame" else (d["b"], d["h"])  # largeur de la face qui reçoit le plat, et l'autre
    art = "tableau 7.13 (AC:2009), plat " + ("transversal" if travers else "longitudinal")
    if N <= 1e-6 and V * p.z <= 1e-6:
        return []
    if n is None:
        return [Controle("paroi_normale", nom + ", effort normal", art, None, motif="contrainte longitudinale du support non fournie : la réduction km ou kn ne peut pas être établie")]
    be, n = (p.hp if travers else p.tp) / b0, max(0.0, n)
    dom = {"b0/t0": b0 / t / 30, "h0/t0": h0 / t / 35} | ({"β minimal": 0.5 / be, "β maximal": be / 0.85} if travers else {})
    pire = max(dom, key=dom.get)
    if dom[pire] > 1 + 1e-9:
        return [Controle("paroi_normale", nom + ", effort normal", art, None, motif=f"hors du domaine des tableaux 7.8 et 7.13 : {pire}")]
    k5 = k.gamma_m0  # γM5 et γM0 : 1,0 recommandés tous deux
    if travers:
        kk = min(1.0, max(0.0, 1.3 - 0.4 * n / be)) if n > 0 else 1.0
        R = kk * asup.fy * t**2 * (2 + 2.8 * be) / math.sqrt(1 - 0.9 * be) / k5
        ep = min(p.hp, 10 / (b0 / t) * p.hp)
        ef = min(p.hp, 10 / (b0 / t) * asup.fy * t / (p.acier.fy * p.tp) * p.hp)
        Rp, Rb = asup.fy * t / RAC3 * (2 * p.tp + 2 * ep) / k5, p.acier.fy * p.tp * ef / k5
        formule, val = "NEd/N1,Rd + V·z/(0,5·N1,Rd·b1), N1,Rd = kn·fy0·t0²·(2 + 2,8·β)/√(1 - 0,9·β)", {"kn": (kk, "-"), "poinçonnement": (Rp / 1e3, "kN"), "largeur efficace": (Rb / 1e3, "kN")}
        R = min(R, Rp, Rb)
    else:
        kk, e = min(1.0, max(0.0, 1.3 * (1 - n))), p.hp / b0
        R = kk * asup.fy * t**2 * (2 * e + 4 * math.sqrt(1 - be)) / k5
        formule, val = "NEd/N1,Rd + V·z/(0,5·N1,Rd·h1), N1,Rd = km·fy0·t0²·(2·h1/b0 + 4·√(1 - t1/b0))", {"km": (kk, "-"), "h1/b0": (e, "-")}
    u = (N + V * p.z / (0.5 * p.hp)) / R if R > 0 else math.inf
    return [Controle("paroi_normale", nom + ", effort normal et moment de l'excentrement", art, u, formule=formule, valeurs={"NEd": (N / 1e3, "kN"), "V·z": (V * p.z / 1e6, "kN.m"), "N1,Rd": (R / 1e3, "kN"), "β": (be, "-"), "n": (n, "-"), **val})]


def paroi_groupe(plats: list[tuple[float, float, float, float]], sup: Section, asup: Acier, k: Coefficients, n: float | None, bout: float | None = None, face: str = "ame") -> Controle:
    """Plats longitudinaux proches sur une même face, tirant ou poussant dans le même sens : (abscisse, longueur, épaisseur, effort perpendiculaire). La paroi peut se rompre d'un seul tenant autour de tous :
    la somme des efforts est comparée à la résistance d'un plat unique allant du début du premier à la fin du dernier. Chaque plat reste vérifié seul par ailleurs."""
    nom = f"Paroi du support, {len(plats)} attaches proches ensemble"
    if n is None:
        return Controle("paroi_groupe", nom, "hors EN 1993-1-8", None, motif="contrainte longitudinale du support non fournie")
    lo, hi = min(x - q / 2 for x, q, _, _ in plats), max(x + q / 2 for x, q, _, _ in plats)
    E, large, d = sum(abs(q[3]) for q in plats), min(q[2] for q in plats), sup.d
    if sup.forme == "RHS":
        b0 = d["h"] if face == "ame" else d["b"]
        R = min(1.0, max(0.0, 1.3 * (1 - max(0.0, n)))) * asup.fy * d["t"] ** 2 * (2 * (hi - lo) / b0 + 4 * math.sqrt(1 - large / b0)) / k.gamma_m0
        art = "tableau 7.13 (AC:2009), étendu à un plat enveloppe"
    else:
        R = resistance_ame(d["h"] - 2 * (d["tf"] + (d.get("r") or 0.0)), d["tw"], asup.fy, hi - lo, large, n, bout) / k.gamma_m0
        art = "hors EN 1993-1-8 : lignes de rupture calées sur OpenSees, plat enveloppe"
    c = _c("paroi_groupe", nom, art, E, R, "ΣNEd / N,Rd(longueur enveloppe)", longueur=(hi - lo, "mm"), n=(max(0.0, n), "-"))
    c.partiel = PARTIEL_ENVELOPPE if sup.forme == "RHS" else PARTIEL_AME
    return c


def plat_ame(p: PlatAme, poutre: Section, ap: Acier, k: Coefficients, V: float, N: float = 0.0, asup: Acier | None = None) -> list[Controle]:
    """N : effort normal dans la poutre, partagé également entre les boulons et cumulé aux effets de V. asup : acier du support, que la soudure relie au plat ; None : celui du plat."""
    V, comp, N = abs(V), N < 0, abs(N)
    b, n, tw = p.boulon, p.n1 * p.n2, poutre.d["tw"]
    pos = [((j - (p.n2 - 1) / 2) * p.p2, (i - (p.n1 - 1) / 2) * p.p1) for i in range(p.n1) for j in range(p.n2)]
    I = sum(x * x + y * y for x, y in pos)  # noqa: E741
    x, y = max(abs(q[0]) for q in pos), max(abs(q[1]) for q in pos)
    ver, hor = V / n + (V * p.z * x / I if I else 0), (V * p.z * y / I if I else 0) + N / n
    if I == 0:
        raise DonneesInvalides("Un plat d'âme a besoin d'au moins deux boulons : un seul ne reprend pas l'excentricité.")
    F = math.hypot(ver, hor)
    bl = beta_lf(max((p.n1 - 1) * p.p1, (p.n2 - 1) * p.p2), b.d)
    r = [_c("boulons", f"Boulon le plus chargé, {n} {b.nom}, excentricité comprise", "3.6.1, 3.8 et 3.12", F, bl * b.Fv(k), "Fv,Ed / (βLf·Fv,Rd)", **{"βLf": (bl, "-"), "Fver": (ver / 1e3, "kN"), "Fhor": (hor / 1e3, "kN")})]
    p1, p2 = (p.p1 if p.n1 > 1 else None), (p.p2 if p.n2 > 1 else None)
    for nom, t, a, e1, e2 in (("plat", p.tp, p.acier, p.e1, p.e2), ("ame", tw, ap, p.e1b, p.e2b)):
        Fbv, Fbh = b.Fb(t, a, k, e1, p1, e2, p2), b.Fb(t, a, k, e2, p2, e1, p1)
        u = math.hypot(ver / Fbv if Fbv else math.inf, hor / Fbh if Fbh else math.inf)
        r.append(Controle(f"pression_{nom}", f"Pression diamétrale, {'plat' if nom == 'plat' else 'âme de la poutre'}", "tableau 3.4", u, formule="√((Fver/Fb,ver)² + (Fhor/Fb,hor)²)",
                          valeurs={"Fb,ver,Rd": (Fbv / 1e3, "kN"), "Fb,hor,Rd": (Fbh / 1e3, "kN")}))
    d0 = b.d0
    r += [_c("plat_brut", "Plat au cisaillement, section brute", "EN 1993-1-1, 6.2.6", V, p.hp * p.tp * p.acier.fy / (1.27 * RAC3 * k.gamma_m0), "VEd / (hp·tp·fy/(1,27·√3·γM0))"),
          _c("plat_net", "Plat au cisaillement, section nette", "EN 1993-1-1, 6.2.6", V, p.tp * (p.hp - p.n1 * d0) * p.acier.fu / (RAC3 * k.gamma_m2), "VEd / (Av,net·fu/(√3·γM2))"),
          _c("plat_bloc", "Plat, arrachement de bloc", "3.10.2(3)", V, _bloc(p.tp * ((p.n2 - 1) * p.p2 + p.e2 - (p.n2 - 0.5) * d0), p.tp * (p.hp - p.e1 - (p.n1 - 0.5) * d0), p.acier, k, True), "VEd / Veff,2,Rd")]
    Ap = p.hp * p.tp
    if N > 1e-6:  # effort normal seul, puis cumulé
        Lp = p.e2 + (p.n2 - 1) * p.p2 - (p.n2 - 0.5) * d0
        for nom, tt, a, L, net in (("plat", p.tp, p.acier, Lp, Ap - p.n1 * d0 * p.tp), ("ame", tw, ap, p.e2b + (p.n2 - 1) * p.p2 - (p.n2 - 0.5) * d0, None)):
            txt = "Plat" if nom == "plat" else "Âme de la poutre"
            if not comp:
                VN, VV = _bloc(tt * (p.n1 - 1) * (p.p1 - d0), 2 * tt * L, a, k, False), _bloc(tt * L, tt * ((p.n1 - 1) * (p.p1 - d0) + max(0.0, p.e1 - d0 / 2)), a, k, True)
                r.append(Controle(f"{nom}_bloc_N", f"{txt}, arrachement de bloc sous N et V", "3.10.2", N / VN + V / VV if VN > 0 and VV > 0 else math.inf, formule="NEd/Veff,1,Rd + VEd/Veff,2,Rd",
                                  valeurs={"NEd": (N / 1e3, "kN"), "Veff,1,Rd": (VN / 1e3, "kN"), "Veff,2,Rd": (VV / 1e3, "kN")}))
                if net:
                    r.append(_c("plat_net_N", "Plat tendu, section nette", "EN 1993-1-1, 6.2.3", N, 0.9 * net * a.fu / k.gamma_m2, "NEd / (0,9·Anet·fu/γM2)"))
        if comp:  # plat encastré sur le support, libre de se déplacer en travers à l'autre bout : longueur 2·z, courbe c
            lb = 2 * p.z / (p.tp / math.sqrt(12)) / (math.pi * math.sqrt(p.acier.E / p.acier.fy))
            ph = 0.5 * (1 + 0.49 * (lb - 0.2) + lb**2)
            chi = min(1.0, 1 / (ph + math.sqrt(max(0.0, ph**2 - lb**2))))
            r.append(_c("plat_flambement", "Plat comprimé, flambement", "EN 1993-1-1, 6.3.1", N, chi * Ap * p.acier.fy / k.gamma_m1, "NEd / (χ·A·fy/γM1)", χ=(chi, "-"), Lcr=(2 * p.z, "mm")))
    W = p.tp * p.hp**2 / 6
    r.append(Controle("plat_flexion", "Plat en flexion", "EN 1993-1-1, 6.2.5", V * p.z / (W * p.acier.fy / k.gamma_m0) + N / (Ap * p.acier.fy / k.gamma_m0), formule="VEd·z / (Wel·fy/γM0) + NEd / (A·fy/γM0)",
                      valeurs={"MEd": (V * p.z / 1e6, "kN.m"), "Mel,Rd": (W * p.acier.fy / k.gamma_m0 / 1e6, "kN.m")}))
    if p.tp < 0.15 * p.z:
        r.append(Controle("plat_deversement", "Plat long : déversement", "EN 1993-1-1, 6.3.2", None, motif="plat élancé (tp < 0,15·z), déversement non programmé"))
    Av = poutre.c.Avz
    r += [_c("ame_brute", "Âme de la poutre, section brute", "EN 1993-1-1, 6.2.6", V, Av * ap.fy / RAC3 / k.gamma_m0, "VEd / Vpl,Rd"),
          _c("ame_nette", "Âme de la poutre, section nette", "EN 1993-1-1, 6.2.6", V, (Av - p.n1 * d0 * tw) * ap.fu / (RAC3 * k.gamma_m2), "VEd / (Av,net·fu/(√3·γM2))")]
    f, Ws = soudure_simplifiee(_faible(p.acier, asup or p.acier), k), 2 * p.a * (p.hp - 2 * p.a) ** 2 / 6  # le cordon relie le plat au support, pas à la poutre, qui est boulonnée
    tau, sig = V / (2 * p.a * (p.hp - 2 * p.a)), V * p.z / Ws + N / (2 * p.a * (p.hp - 2 * p.a))
    r.append(Controle("soudure", "Soudure du plat sur le support", "4.5.3.3", math.hypot(tau, sig) / f, formule="√(τ² + σ²) / fvw,d",
                      valeurs={"τ": (tau, "MPa"), "σ": (sig, "MPa"), "fvw,d": (f, "MPa"), "a": (p.a, "mm")}))
    return r + _pinces(b, min(p.tp, tw), p.e1, p1, min(p.e2, p.e2b), p2) + [_gorge(p.a, p.tp)]


def cordons_de_la_platine(sup: Section, asup: Acier, a_f: float, a_w: float, k: Coefficients, V: float, N: float, bras: float, dans_la_hauteur: bool, joint: float, tp: float, ap: Acier | None = None) -> list[Controle]:
    """Plat taillé dans une platine de joint prolongée : l'effort de la barre entre dans le support par les cordons de cette platine, qui portent déjà le joint.

    Calcul élastique du groupe de cordons (2.5(1) et 4.5.3.3) : N et V répartis sur toute la gorge, torsion V·bras répartie comme la distance au centre. bras : du centre du support au centre des boulons.
    joint : taux des mêmes cordons sous les efforts du joint, ajouté tel quel, bien que les deux maximums ne soient pas au même point : côté sûr. ap : acier de la platine, None : celui du support ; les cordons valent le plus faible des deux."""
    ap = ap or asup
    d, V, N = sup.d, abs(V), abs(N)
    h, b, hw, vide = d["h"] / 2, d["b"] / 2, d["h"] / 2 - d["tf"] - (d.get("r") or 0.0), d["tw"] / 2 + (d.get("r") or 0.0)
    L = [((-b, s * h), (b, s * h), a_f) for s in (1, -1)]
    L += [((t * vide, s * (h - d["tf"])), (t * b, s * (h - d["tf"])), a_f) for s in (1, -1) for t in (1, -1)]
    L += [((t * d["tw"] / 2, -hw), (t * d["tw"] / 2, hw), a_w) for t in (1, -1)]
    A = sum(a * math.dist(p, q) for p, q, a in L)
    J = sum(a * math.dist(p, q) * ((p[0] ** 2 + p[0] * q[0] + q[0] ** 2) + (p[1] ** 2 + p[1] * q[1] + q[1] ** 2)) / 3 for p, q, a in L)
    Fy, Fz = (V, N) if dans_la_hauteur else (N, V)
    w = V * bras / J
    pire = max(math.hypot(Fy / A + w * abs(z), Fz / A + w * abs(y)) for p, q, _ in L for y, z in (p, q))
    f = soudure_simplifiee(_faible(ap, asup), k)
    Wp = tp * (2 * h) ** 2 / 6  # section de la platine au droit de l'âme, sur la seule hauteur du support
    return [Controle("soudure", "Cordons de la platine prolongée : attache et joint ensemble", "4.5.3.3", pire / f + joint, partiel=PARTIEL_PLATINE, formule="τ / fvw,d + taux des cordons du joint", valeurs={"τ": (pire, "MPa"), "fvw,d": (f, "MPa"), "joint": (joint, "-")}),
            Controle("paroi_support", "Platine prolongée, dans son plan", "EN 1993-1-1, 6.2.1(5)", math.sqrt(((V * bras) / Wp + N / (2 * h * tp)) ** 2 + 3 * (V / (2 * h * tp)) ** 2) * k.gamma_m0 / ap.fy if not dans_la_hauteur else
                     math.sqrt((N / (2 * b * tp) + V * bras / (tp * (2 * b) ** 2 / 6)) ** 2 + 3 * (V / (2 * b * tp)) ** 2) * k.gamma_m0 / ap.fy, partiel=PARTIEL_PLATINE, formule="√(σ² + 3·τ²) / (fy/γM0)", valeurs={"tp": (tp, "mm")})]


# ------------------------------------------------------------------------------------------ barre de treillis en tube carré (7.5)


def _noeud_k(b1: float, membrure: Section, fy0: float, sinus: float, n: float, N: float, voisine: tuple[float, float, float, float], t1: float) -> list[Controle]:
    """Nœud en K ou N à espacement : une autre barre, de la même face, tire pendant que celle-ci pousse. voisine : (effort, positif en traction ; sinus ; largeur ; épaisseur).

    Face de la membrure : tableau 7.10, ligne K. Cisaillement de la membrure entre les deux barres : tableau 7.12. Écart calculé pour des axes concourants ; s'il est trop petit, le plus petit que permet le tableau 7.8, que l'exécution obtient en décalant les axes : le décalage demandé est donné, et contrôlé (5.1.5)."""
    N2, s2, b2, t2 = voisine
    b0, t0, h0 = membrure.d["b"], membrure.d["t"], membrure.d["h"]
    cot = lambda s: math.sqrt(max(0.0, 1 - s * s)) / s  # noqa: E731
    be, gamma = (b1 + b2) / (2 * b0), b0 / (2 * t0)
    voulu, mini = h0 / 2 * (cot(sinus) + cot(s2)) - (b1 / sinus + b2 / s2) / 2, max(t1 + t2, 0.5 * (1 - be) * b0)
    g = max(voulu, mini)
    bas = max(0.35, 0.1 + 0.01 * b0 / t0)
    r = [Controle("domaine_k", "Domaine de validité, nœud en K : barres assez larges", "tableau 7.8", bas / (min(b1, b2) / b0), formule="bi/b0 ≥ max(0,35 ; 0,1 + 0,01·b0/t0)", valeurs={"bi/b0": (min(b1, b2) / b0, "-"), "minimum": (bas, "-")})]
    if voulu < mini - 1e-6:
        e = (g + b1 / (2 * sinus) + b2 / (2 * s2)) * sinus * s2 / (sinus * cot(s2) * s2 + s2 * cot(sinus) * sinus) - h0 / 2
        v = {"écart": (g, "mm"), "écart, axes concourants": (voulu, "mm"), "décalage des axes": (e, "mm"), "limite": (0.25 * h0, "mm")}
        loin = e > 0.25 * h0 * (1 + 1e-9)
        r.append(Controle("excentricite", "Écart entre les barres du nœud en K", "tableau 7.8 et 5.1.5", None if loin else e / (0.25 * h0), formule="e ≤ 0,25·h0", valeurs=v,
                          motif=f"axes à décaler de {e:.0f} mm pour laisser {g:.0f} mm entre les barres, plus que 0,25·h0 : le moment dans le nœud n'est pas calculé. Prenez des barres moins larges, une membrure plus haute ou un angle plus faible" if loin else "",
                          partiel=f"axes à décaler de {e:.0f} mm : le moment qui en vient dans la membrure comprimée n'est pas compté" if not loin and n < 0 else ""))
    if g <= 1.5 * (1 - be) * b0:  # au-delà, les deux barres travaillent comme deux nœuds en T
        kn = 1.0 if n >= 0 else min(1.0, max(0.0, 1.3 + 0.4 * n / be))
        r.append(_c("face_k", "Face de la membrure, nœud en K", "tableau 7.10", abs(N), 8.9 * kn * fy0 * t0**2 * math.sqrt(gamma) / sinus * be, "NEd / (8,9·kn·fy0·t0²·√γ/sinθ·(b1+b2)/(2·b0))", kn=(kn, "-"), β=(be, "-"), écart=(g, "mm")))
    al = 1 / math.sqrt(1 + 4 * g**2 / (3 * t0**2))
    Av = (2 * h0 + al * b0) * t0
    V, Vpl = max(abs(N) * sinus, abs(N2) * s2), fy0 * Av / RAC3
    r.append(_c("membrure_cisaillee", "Membrure cisaillée entre les deux barres", "tableau 7.12", V, Vpl, "max(Ni·sinθi) / (fy0·Av/√3)", α=(al, "-"), Av=(Av / 100, "cm²")))
    if V < Vpl:
        A0 = membrure.c.A
        r.append(_c("membrure_ecart", "Membrure, effort normal réduit par le cisaillement", "tableau 7.12", abs(min(n, 0.0)) * A0 * fy0, (A0 - Av) * fy0 + Av * fy0 * math.sqrt(1 - (V / Vpl) ** 2), "N0,Ed / ((A0 - Av)·fy0 + Av·fy0·√(1 - (V/Vpl)²))"))
    return r


def noeud_tube(barre: Section, ab: Acier, membrure: Section, am: Acier, sinus: float, n: float, k: Coefficients, N: float, a: float, voisines: tuple = ()) -> list[Controle]:
    """Barre de treillis carrée soudée sur une membrure carrée, traitée seule comme un nœud en T ou Y (tableau 7.10, première ligne), domaine du tableau 7.8.

    sinus : de l'angle entre les axes. n : taux de contrainte élastique de la membrure, négatif si elle est comprimée. γM5 = 1,0 recommandé.
    voisines : autres barres de la même face au même nœud, (effort, sinus, largeur, épaisseur). Si l'une tire quand celle-ci pousse, les contrôles d'un nœud en K s'ajoutent à ceux du nœud en T, et le plus défavorable l'emporte.
    """
    if barre.forme != "RHS" or membrure.forme != "RHS" or barre.d["h"] != barre.d["b"] or membrure.d["h"] != membrure.d["b"]:
        raise DonneesInvalides("Nœud programmé pour des tubes carrés seulement.")
    b1, t1, b0, t0 = barre.d["b"], barre.d["t"], membrure.d["b"], membrure.d["t"]
    be, E, fy0 = b1 / b0, abs(N), am.fy
    if sinus < 0.5 - 1e-9:
        return [Controle("angle", "Angle entre la barre et la membrure", "tableau 7.8", None, motif="inférieur à 30°")]
    dom = {"β = b1/b0": 0.25 / be, "b1/t1": b1 / t1 / 35, "b0/t0": b0 / t0 / 35, "b0/t0 minimal": 10 / (b0 / t0), "β maximal": be / 0.85}
    pire = max(dom, key=dom.get)
    r = [Controle("domaine", f"Domaine de validité, {pire}", "tableau 7.8", dom[pire], formule="0,25 ≤ β ≤ 0,85 ; b1/t1 ≤ 35 ; 10 ≤ b0/t0 ≤ 35", valeurs={"β": (be, "-"), "b0/t0": (b0 / t0, "-"), "b1/t1": (b1 / t1, "-")})]
    if N < 0 and b1 / t1 > 38 * math.sqrt(235 / ab.fy):
        r.append(Controle("classe", "Barre comprimée de classe 1 ou 2", "tableau 7.8", None, motif="élancement de paroi trop grand"))
    kn = 1.0 if n >= 0 else min(1.0, max(0.0, 1.3 + 0.4 * n / be))
    if be < 0.85:
        R = kn * fy0 * t0**2 / ((1 - be) * sinus) * (2 * be / sinus + 4 * math.sqrt(1 - be))
        r.append(_c("face", "Face de la membrure", "tableau 7.10", E, R, "NEd / (kn·fy0·t0²/((1-β)·sinθ)·(2η/sinθ + 4·√(1-β)))", kn=(kn, "-"), β=(be, "-"), sinθ=(sinus, "-")))
    if b1 <= b0 - 2 * t0:
        bep = min(b1, 10 / (b0 / t0) * b1)
        r.append(_c("poinconnement", "Poinçonnement de la membrure", "tableau 7.11", E, fy0 * t0 / RAC3 / sinus * (2 * b1 / sinus + 2 * bep), "NEd / (fy0·t0/(√3·sinθ)·(2h1/sinθ + 2be,p))"))
    for v in voisines:
        if v[0] * N < 0 and min(abs(v[0]), E) > 1.0:
            for c in _noeud_k(b1, membrure, fy0, sinus, n, N, v, t1):
                r = [x for x in r if x.code != c.code or (x.taux or 0) > (c.taux or 0)]
                if all(x.code != c.code for x in r):
                    r.append(c)
    beff = min(b1, 10 / (b0 / t0) * fy0 * t0 / (ab.fy * t1) * b1)
    r.append(_c("barre", "Barre, largeur efficace", "tableau 7.11", E, ab.fy * t1 * (2 * b1 - 4 * t1 + 2 * beff), "NEd / (fy1·t1·(2h1 - 4t1 + 2beff))"))
    faible = ab if ab.fu <= am.fu else am
    aw = ab.fy * t1 / k.gamma_m0 / (math.sqrt(1.5) * soudure_simplifiee(faible, k))  # résistance de la paroi, effort en travers du cordon : méthode directionnelle
    r.append(Controle("soudure", "Soudure aussi résistante que la paroi de la barre", "7.3.1(4) et 4.5.3.2", aw / a if a > 0 else math.inf, formule="a,min / a", valeurs={"a": (a, "mm"), "a,min": (aw, "mm")}))
    return r + [_gorge(a, t1)]


# ------------------------------------------------------------------------------------------ gousset


@dataclass
class Gousset:
    """Barre boulonnée sur un gousset, une file de boulons dans l'axe de la barre."""

    tg: float
    bg: float  # largeur du gousset à la dernière rangée
    n: int
    e1: float
    p1: float
    e2: float  # du trou au bord de l'aile ou du plat
    boulon: Boulon
    acier: Acier
    a: float  # gorge
    ls: float  # longueur de soudure, chaque côté
    plans: int = 1  # 2 : deux cornières dos à dos
    angle_soudure: float = 0.0  # angle entre l'effort et la soudure, degrés
    ex: float = 0.0  # du milieu du cordon au point où l'axe de la barre atteint le support

    @property
    def majoration(self) -> float:
        """Cordon excentré : contrainte moyenne et flexion ajoutées en élastique, tout l'effort étant compté perpendiculaire au cordon."""
        return 1 + 6 * self.ex / self.ls


def gousset(g: Gousset, barre: Section, ab: Acier, k: Coefficients, N: float, asup: Acier | None = None) -> list[Controle]:
    """asup : acier du support, que la soudure relie au gousset ; None : celui du gousset."""
    soude_a = _faible(g.acier, asup or g.acier)
    b, E, comp = g.boulon, abs(N), N < 0
    if g.plans == 2 and barre.forme != "L":
        raise DonneesInvalides("Deux plans de cisaillement : prévu pour deux cornières dos à dos de part et d'autre du gousset. Une barre seule d'un autre profil n'en a qu'un.")
    t = barre.d.get("t") or barre.d.get("tw") or min(barre.d["h"], barre.d["b"])
    nb = 2 if g.plans == 2 else 1
    p1 = g.p1 if g.n > 1 else None
    bl = beta_lf((g.n - 1) * g.p1, b.d)
    r = [_c("boulons", f"Boulons au cisaillement, {g.n} {b.nom}, {g.plans} plan(s)", "3.8 et tableau 3.4", E, g.n * g.plans * bl * b.Fv(k), "NEd / (n·plans·βLf·Fv,Rd)", βLf=(bl, "-"))]
    for nom, tt, a, e2 in (("barre", t * nb, ab, g.e2), ("gousset", g.tg, g.acier, None)):
        bout, cour = b.Fb(tt, a, k, None if comp else g.e1, p1, e2, None), b.Fb(tt, a, k, None, p1, e2, None)
        lim = g.plans * bl * b.Fv(k)
        tot = bout + (g.n - 1) * cour if max(bout, cour) <= lim else g.n * min(bout, cour)
        r.append(_c(f"pression_{nom}", f"Pression diamétrale, {nom}", "tableau 3.4 et 3.7", E, tot, "NEd / ΣFb,Rd", **{"Fb,Rd bout": (bout / 1e3, "kN"), "Fb,Rd courant": (cour / 1e3, "kN")}))
    d0, A = b.d0, barre.c.A * nb
    if barre.forme in ("U", "UPN") and E > 0:
        r.append(Controle("attache_excentree", "Profilé en U attaché par l'âme : excentricité", "EN 1993-1-1, 6.2.1 et 6.3.3", None, motif="l'effort passe par l'âme et non par le centre de gravité du profilé : le moment qui en résulte dans la barre n'est pas calculé"))
    if not comp:
        if barre.forme == "L":
            x = g.p1 / d0 if g.n > 1 else 0
            tab = (lambda lo, hi: lo if x <= 2.5 else hi if x >= 5 else lo + (hi - lo) * (x - 2.5) / 2.5)
            if g.n == 1:
                Nu, f = 2.0 * (g.e2 - 0.5 * d0) * t * nb * ab.fu / k.gamma_m2, "2·(e2 - 0,5·d0)·t·fu/γM2"
            else:
                be = tab(0.4, 0.7) if g.n == 2 else tab(0.5, 0.7)
                Nu, f = be * (A - d0 * t * nb) * ab.fu / k.gamma_m2, f"β·Anet·fu/γM2, β = {be:.2f}".replace(".", ",")
            r.append(_c("section_nette", "Cornière attachée par une aile, section nette", "3.10.3", E, Nu, "NEd / " + f))
        else:
            r.append(_c("section_nette", "Barre, section nette", "EN 1993-1-1, 6.2.3", E, 0.9 * (A - d0 * t * nb) * ab.fu / k.gamma_m2, "NEd / (0,9·Anet·fu/γM2)"))
        L = g.e1 + (g.n - 1) * g.p1
        r.append(_c("bloc_barre", "Barre, arrachement de bloc", "3.10.2", E, nb * _bloc(t * (g.e2 - d0 / 2), t * (L - (g.n - 0.5) * d0), ab, k, True), "NEd / Veff,2,Rd"))
    larg = min(g.bg, 2 * (g.n - 1) * g.p1 * math.tan(math.radians(30))) if g.n > 1 else min(g.bg, 3 * d0)
    r.append(_c("gousset_brut", "Gousset, largeur diffusée à 30°", "EN 1993-1-1, 6.2.3 ; diffusion usuelle à 30°", E, larg * g.tg * g.acier.fy / k.gamma_m0, "NEd / (bdiff·tg·fy/γM0)", bdiff=(larg, "mm")))
    if not comp:
        r.append(_c("gousset_net", "Gousset, section nette diffusée", "EN 1993-1-1, 6.2.3", E, 0.9 * (larg - d0) * g.tg * g.acier.fu / k.gamma_m2, "NEd / (0,9·Anet·fu/γM2)"))
    elif larg * g.tg:
        r.append(Controle("gousset_voilement", "Gousset comprimé : voilement", "—", None, motif="stabilité du gousset comprimé non programmée"))
    leff = max(0.0, g.ls - 2 * g.a)
    bw = beta_lw(leff, g.a)
    r.append(_c("soudure", "Soudure du gousset, deux cordons", "4.5.3.3 et 4.11", E, 2 * g.a * leff * bw * soudure_simplifiee(soude_a, k), "NEd / (2·a·leff·βLw·fvw,d)", a=(g.a, "mm"), leff=(leff, "mm"), βLw=(bw, "-")))
    r.append(Controle("soudure_longueur", "Longueur minimale de la soudure", "4.5.1(2)", max(30.0, 6 * g.a) / leff if leff else math.inf, formule="max(30 ; 6·a) / leff"))
    if g.ex > 0:
        r.append(_c("soudure_excentree", "Soudure du gousset, cordon excentré", "4.5.3.3, répartition élastique", E * g.majoration, 2 * g.a * leff * soudure_simplifiee(soude_a, k), "NEd·(1 + 6·ex/ls) / (2·a·leff·fvw,d)", ex=(g.ex, "mm"), ls=(g.ls, "mm")))
        r.append(_c("gousset_pied", "Gousset, section le long du support", "EN 1993-1-1, 6.2.1(5)", E * g.majoration, g.ls * g.tg * g.acier.fy / RAC3 / k.gamma_m0, "NEd·(1 + 6·ex/ls) / (ls·tg·fy/(√3·γM0))", ex=(g.ex, "mm")))
    return r + _pinces(b, min(t, g.tg), g.e1, p1, g.e2, None) + [_gorge(g.a, g.tg)]


def paroi_gousset(g: Gousset, sup: Section | None, asup: Acier | None, face: str, k: Coefficients, N: float, sinus: float = 1.0, n: float | None = None, bout: float | None = None) -> list[Controle]:
    """Paroi du support qui reçoit le gousset, soudé le long de son axe. sinus : entre la barre et la paroi. L'effort perpendiculaire est majoré si le cordon est excentré."""
    plat = PlatAme(g.ls, 0, g.tg, 0, 0, 0, 0, 0, 0, 0, 0, g.boulon, g.a, g.acier)
    r = paroi_plat(plat, sup, asup, face, k, N * math.sqrt(max(0.0, 1 - sinus**2)), N * sinus * g.majoration, n, False, bout)
    return [c for c in r if c.code != "paroi_hauteur"]


# ------------------------------------------------------------------------------------------ encastrement par platine d'about (6.2.7)


@dataclass
class PlatineEncastrement:
    """Platine d'about boulonnée. Rangées de deux boulons, de haut en bas ; positions mesurées depuis le dessus de la platine."""

    bp: float
    hp: float
    tp: float
    u_haut: float  # débord de la platine au-dessus de la poutre
    rangees: list[float]
    w: float
    boulon: Boulon
    a_f: float  # gorge sur les semelles
    a_w: float  # gorge sur l'âme
    acier: Acier
    raidisseur_comprime: bool = False
    t_raidisseur: float = 0.0
    libre: tuple[float | None, float | None] = (None, None)  # du bord haut, puis du bord bas de la platine, à l'extrémité libre du poteau ; None : le poteau continue


@dataclass
class Poteau:
    section: Section
    acier: Acier
    beta: float = 1.0  # paramètre de transformation (tableau 5.4) : 1 d'un seul côté, 0 si moments égaux et opposés
    sigma: float | None = None  # plus forte compression longitudinale de l'âme du poteau, à la racine du congé (MPa) ; None : inconnue


@dataclass
class ResultatEncastrement:
    MRd: float  # N.mm
    FRd: list[float]
    z: list[float]
    detail: list[dict]
    composants: dict[str, float]
    dominant: str
    controles: list[Controle] = field(default_factory=list)


def _omega(beta: float, beff: float, twc: float, Avc: float) -> float:
    """Interaction avec le cisaillement du panneau d'âme (tableau 6.3)."""
    w1 = 1 / math.sqrt(1 + 1.3 * (beff * twc / Avc) ** 2)
    w2 = 1 / math.sqrt(1 + 5.2 * (beff * twc / Avc) ** 2)
    if beta <= 0.5:
        return 1.0
    if beta < 1:
        return w1 + 2 * (1 - beta) * (1 - w1)
    return w1 if beta == 1 else max(w2, w1 + (beta - 1) * (w2 - w1))


def encastrement(p: PlatineEncastrement, poutre: Section, ap: Acier, poteau: Poteau | None, k: Coefficients) -> ResultatEncastrement:
    """Moment résistant, semelle supérieure tendue. poteau None : joint de continuité entre deux platines identiques."""
    if poutre.forme not in ("I", "IPN", "PRS") or (poteau and poteau.section.forme not in ("I", "IPN", "PRS")):
        raise DonneesInvalides("Encastrement par platine : la poutre et le poteau doivent être des profilés en I ou H.")
    _egales(poutre, *([poteau.section] if poteau else []))
    b, d = p.boulon, poutre.d
    hb, tfb, twb = d["h"], d["tf"], d["tw"]
    rangs = sorted(p.rangees)
    comp: dict[str, float] = {}
    y_comp = p.u_haut + hb - tfb / 2  # centre de compression, depuis le dessus de la platine
    z = [y_comp - y for y in rangs]
    tendues = [i for i, x in enumerate(z) if x > 0.05 * hb]
    if not tendues:
        raise DonneesInvalides("Aucune rangée de boulons au-dessus du centre de compression.")
    e = (p.bp - p.w) / 2
    u_bas = p.hp - p.u_haut - hb
    if u_bas < -1e-6 or p.u_haut < -1e-6:
        raise DonneesInvalides("La platine est plus courte que la poutre.")
    # -- compression
    Mc = poutre.c.Wply * ap.fy / k.gamma_m0
    comp["Semelle et âme de la poutre comprimées (6.2.6.7)"] = Mc / (hb - tfb)
    if hb > 600:  # l'âme ne compte que pour 20 % de cette résistance
        comp["Semelle et âme de la poutre comprimées (6.2.6.7)"] = min(Mc / (hb - tfb), d["b"] * tfb * ap.fy / k.gamma_m0 / 0.8)
    limite = [comp["Semelle et âme de la poutre comprimées (6.2.6.7)"]]
    m_c = e_c = 0.0
    if poteau:
        s, ac = poteau.section, poteau.acier
        hc, bc, tfc, twc, rc = s.d["h"], s.d["b"], s.d["tf"], s.d["tw"], s.d.get("r") or 0.0
        Avc, dwc, eps = s.c.Avz, hc - 2 * (tfc + rc), math.sqrt(235 / ac.fy)
        if dwc / twc > 69 * eps:
            raise DonneesInvalides(f"Panneau d'âme du poteau trop élancé : dwc/twc = {dwc / twc:.0f}, plus que 69·ε = {69 * eps:.0f}. L'article 6.2.6.1 ne s'applique plus (voilement par cisaillement, EN 1993-1-5, non programmé). Choisissez une âme plus épaisse.")
        if poteau.beta > 0:
            V = 0.9 * ac.fy * Avc / RAC3 / k.gamma_m0
            comp["Panneau d'âme du poteau cisaillé (6.2.6.1)"] = V / poteau.beta
            limite.append(V / poteau.beta)
        sp = p.tp + max(0.0, min(p.tp, u_bas - math.sqrt(2) * p.a_f))
        beff = tfb + 2 * math.sqrt(2) * p.a_f + 5 * (tfc + rc) + sp
        if p.libre[1] is not None:  # semelle comprimée près de l'extrémité du poteau : la diffusion s'arrête au bout
            beff = beff / 2 + min(beff / 2, max(0.0, u_bas + tfb / 2 + p.libre[1]))
        lam = 0.932 * math.sqrt(beff * dwc * ac.fy / (ac.E * twc**2))
        rho = 1.0 if lam <= 0.72 else (lam - 0.2) / lam**2
        kw = kwc(poteau.sigma or 0.0, ac.fy)
        Fc = _omega(poteau.beta, beff, twc, Avc) * kw * beff * twc * ac.fy * min(1 / k.gamma_m0, rho / k.gamma_m1)
        if p.raidisseur_comprime:
            t = p.t_raidisseur
            if t < 0.7 * tfb:
                raise DonneesInvalides("Raidisseur comprimé trop mince : au moins 0,7 fois l'épaisseur de la semelle de la poutre.")
            Fc = _omega(poteau.beta, beff, twc, Avc) * kw * beff * twc * ac.fy / k.gamma_m0 + 2 * t * min((bc - twc) / 2 - rc, 14 * eps * t) * ac.fy / k.gamma_m0
        comp["Âme du poteau comprimée (6.2.6.2)"] = Fc
        limite.append(Fc)
        m_c, e_c = (p.w - twc) / 2 - 0.8 * rc, (bc - p.w) / 2
        if m_c <= 0 or e_c <= 0:
            raise DonneesInvalides("Entraxe des boulons incompatible avec la semelle du poteau.")
    # -- traction : longueurs efficaces de la platine, rangée par rangée
    m = (p.w - twb) / 2 - 0.8 * math.sqrt(2) * p.a_w
    ex_haut = lambda y: y  # noqa: E731 — distance au bord supérieur
    hors = [y < p.u_haut for y in rangs]
    interieures = [i for i in tendues if not hors[i]]
    if m <= 0 or e <= 0:
        raise DonneesInvalides("Entraxe des boulons incompatible avec la platine.")

    def platine_seule(i):
        y = rangs[i]
        if hors[i]:
            ex, mx = ex_haut(y), p.u_haut - y - 0.8 * math.sqrt(2) * p.a_f
            if mx <= 0:
                raise DonneesInvalides("Rangée supérieure trop proche de la semelle.")
            cp = min(2 * math.pi * mx, math.pi * mx + p.w, math.pi * mx + 2 * e)
            nc = min(4 * mx + 1.25 * ex, e + 2 * mx + 0.625 * ex, 0.5 * p.bp, 0.5 * p.w + 2 * mx + 0.625 * ex)
            return troncon_t(cp, nc, mx, ex, p.tp, p.acier, b, k), None
        if i == interieures[0]:
            m2 = y - p.u_haut - tfb - 0.8 * math.sqrt(2) * p.a_f
            if m2 <= 0:
                raise DonneesInvalides("Première rangée intérieure trop proche de la semelle tendue.")
            al = alpha_raidi(m, m2, e)
            return troncon_t(2 * math.pi * m, max(al * m, 4 * m + 1.25 * e), m, _emin(e, e_c), p.tp, p.acier, b, k), al
        return troncon_t(2 * math.pi * m, 4 * m + 1.25 * e, m, _emin(e, e_c), p.tp, p.acier, b, k), None

    def poteau_seul(i):
        s, ac = poteau.section, poteau.acier
        bout = math.inf if p.libre[0] is None else max(0.0, rangs[i] + p.libre[0])  # rangée d'extrémité (tableau 6.4) : e1 compté jusqu'au bout du poteau
        return troncon_t(min(2 * math.pi * m_c, math.pi * m_c + 2 * bout), min(4 * m_c + 1.25 * e_c, 2 * m_c + 0.625 * e_c + bout), m_c, _emin(e_c, e), s.d["tf"], ac, b, k)

    def groupe(ids, cote):
        """Longueurs efficaces d'un groupe de rangées (tableaux 6.4 et 6.6)."""
        mm, ee = (m_c, e_c) if cote == "poteau" else (m, e)
        cp = nc = 0.0
        for q, i in enumerate(ids):
            ph = rangs[ids[q + 1]] - rangs[i] if q + 1 < len(ids) else None
            pb = rangs[i] - rangs[ids[q - 1]] if q else None
            if ph and pb:
                cp, nc = cp + ph + pb, nc + (ph + pb) / 2
            else:
                x = ph or pb
                bout = rangs[i] + p.libre[0] if cote == "poteau" and q == 0 and p.libre[0] is not None else math.inf
                cp += min(math.pi * mm, 2 * max(0.0, bout)) + x
                if cote == "platine" and i == interieures[0]:
                    m2 = rangs[i] - p.u_haut - tfb - 0.8 * math.sqrt(2) * p.a_f
                    nc += 0.5 * x + max(alpha_raidi(mm, m2, ee) * mm, 4 * mm + 1.25 * ee) - (2 * mm + 0.625 * ee)
                else:
                    nc += min(2 * mm + 0.625 * ee, max(0.0, bout)) + 0.5 * x
        if cote == "poteau":
            return troncon_t(cp, nc, mm, _emin(ee, e), poteau.section.d["tf"], poteau.acier, b, k, 2 * len(ids))
        return troncon_t(cp, nc, mm, _emin(ee, e_c), p.tp, p.acier, b, k, 2 * len(ids))

    def ame_poteau(beff):
        s, ac = poteau.section, poteau.acier
        return _omega(poteau.beta, beff, s.d["tw"], s.c.Avz) * beff * s.d["tw"] * ac.fy / k.gamma_m0

    F, detail, deja = [], [], {}
    plafond = min(limite)
    nom_limite = min(comp, key=comp.get)
    dominant = ""
    for i in tendues:
        t, al = platine_seule(i)
        r = {"Platine en flexion (6.2.6.5)": t.F}
        info = {"rangée": len(F) + 1, "z": z[i], "platine": t, "alpha": al}
        if not hors[i]:
            r["Âme de la poutre tendue (6.2.6.8)"] = t.l1 * twb * ap.fy / k.gamma_m0
        if poteau:
            tc = poteau_seul(i)
            info["poteau"] = tc
            r["Semelle du poteau en flexion (6.2.6.4)"] = tc.F
            r["Âme du poteau tendue (6.2.6.3)"] = ame_poteau(tc.l1)
        info["individuels"] = dict(r)
        # groupes se terminant à cette rangée
        for q in range(len(F)):
            ids = tendues[q: len(F) + 1]
            prec = sum(F[q:])
            if poteau:
                g = groupe(ids, "poteau")
                r[f"Semelle du poteau, groupe {q + 1}-{len(F) + 1}"] = g.F - prec
                r[f"Âme du poteau tendue, groupe {q + 1}-{len(F) + 1}"] = ame_poteau(g.l1) - prec
            if not any(hors[j] for j in ids):
                g = groupe(ids, "platine")
                r[f"Platine, groupe {q + 1}-{len(F) + 1}"] = g.F - prec
                r[f"Âme de la poutre tendue, groupe {q + 1}-{len(F) + 1}"] = g.l1 * twb * ap.fy / k.gamma_m0 - prec
        r[nom_limite] = plafond - sum(F)
        # répartition limitée par la rotation si une rangée supérieure dépasse 1,9·Ft,Rd (6.2.7.2(9))
        for q, fq in enumerate(F):
            if fq > 1.9 * b.Ft(k) * 1.0 and z[tendues[q]] > 0:
                r["Répartition linéaire (6.2.7.2(9))"] = min(r.get("Répartition linéaire (6.2.7.2(9))", math.inf), fq * z[i] / z[tendues[q]])
        f = max(0.0, min(r.values()))
        qui = min(r, key=r.get)
        F.append(f)
        info |= {"F": f, "dominant": qui}
        detail.append(info)
        if not dominant or f * z[i] >= deja.get("m", 0):
            dominant, deja["m"] = qui, f * z[i]
    return ResultatEncastrement(sum(f * z[i] for f, i in zip(F, tendues, strict=True)), F, [z[i] for i in tendues], detail, comp, dominant)


def _egales(*ss: Section) -> None:
    for s in ss:
        if s.forme == "PRS" and ((s.d.get("b2") or s.d["b"]) != s.d["b"] or (s.d.get("tf2") or s.d["tf"]) != s.d["tf"]):
            raise DonneesInvalides("Profilé à semelles inégales : cet assemblage n'est pas programmé pour lui.")


def _emin(a: float, b: float) -> float:
    return min(x for x in (a, b) if x > 0)


def _kwc(sigma: float | None, fy: float) -> Controle:
    """Trace du coefficient kwc ; sans la contrainte du poteau, la résistance de son âme comprimée n'est pas établie."""
    if sigma is None:
        return Controle("contrainte_poteau", "Contrainte longitudinale de l'âme du poteau (kwc)", "6.2.6.2(2)", None, motif="contrainte du poteau non fournie : la réduction kwc ne peut pas être établie")
    return Controle("contrainte_poteau", "Contrainte longitudinale de l'âme du poteau (kwc)", "6.2.6.2(2)", max(0.0, sigma) / fy, formule="σcom,Ed / fy ; kwc = 1,7 - σcom,Ed/fy au-delà de 0,7·fy",
                    valeurs={"σcom,Ed": (max(0.0, sigma), "MPa"), "kwc": (kwc(sigma, fy), "-")})


def retourner(p: PlatineEncastrement, poutre: Section, M: float) -> PlatineEncastrement:
    """Platine lue depuis la semelle tendue : elle-même si M > 0, à l'envers sinon. Le raidisseur du poteau est dessiné face à la semelle inférieure : sous un moment inversé, aucun ne fait face à la semelle comprimée."""
    if M >= 0:
        return p
    return PlatineEncastrement(p.bp, p.hp, p.tp, p.hp - p.u_haut - poutre.d["h"], [p.hp - y for y in p.rangees], p.w, p.boulon, p.a_f, p.a_w, p.acier, False, 0.0, p.libre[::-1])


PARTIEL_D23 = ("l'EN 1993-1-8 ne donne pas de règle pour deux moments ; ce taux n'est pas une vérification normative. Méthode non relue par un ingénieur indépendant, rigidité autour de l'axe faible non modélisée. "
               "À justifier par un autre moyen, éléments finis ou essai")
PARTIEL_PIED = ("l'EN 1993-1-8 ne donne pas de règle pour deux moments en pied ; ce taux n'est pas une vérification normative. Équilibre plastique contrôlé par le calcul de l'auteur seul, sans référence publiée. "
                "À justifier par un autre moyen")


def verifier_encastrement(p: PlatineEncastrement, poutre: Section, ap: Acier, poteau: Poteau | None, k: Coefficients, M: float, V: float, N: float, hors_plan: tuple[float, float, float] = (0.0, 0.0, 0.0)) -> list[Controle]:
    """M > 0 : semelle supérieure tendue. Pour M < 0, la platine est lue à l'envers.

    hors_plan : (Vy, Mt, Mz). L'EN 1993-1-8 ne donne pas de règle pour deux moments. Méthode du logiciel, par le théorème statique. My seul est équilibré par la répartition de 6.2.7.2.
    Mz seul l'est par une file verticale de boulons, à FRd/2 par boulon au plus, partagée à parts égales entre les rangées du haut et celles du bas pour ne pas créer de My, et par une compression
    égale, à la distance w au moins, sur les deux semelles. Deux répartitions admissibles prises dans les proportions a et b, avec a + b ≤ 1, s'ajoutent sans dépasser aucune résistance : la somme
    linéaire est une borne inférieure. Elle suppose les deux semelles en contact et, pour redistribuer entre rangées, une platine ou une semelle de poteau assez mince (6.4.2(2)) ; sinon la plus faible des rangées utiles vaut pour toutes. Sans rangée utile en haut et en bas, Mz n'est pas repris. Vy et Mt vont aux boulons et
    aux cordons de semelle.
    Depuis la 0.16.0, trois limites tirées d'une méthode publiée (Neumann et Nuhic, Eurosteel 2011, telle que la décrit le manuel « Steel Connections » de SCIA Engineer 24, 4.9), qui retient la même somme linéaire :
    le bras de levier ne dépasse pas la distance de la file tendue au centre de la demi-semelle comprimée ; sur un poteau, Mz ne dépasse pas ce que reprend la torsion de sa semelle, 0,3·bc·tfc²·fyc/√3 (l'appoint de la flexion
    de l'âme, dont la source lue est illisible, n'est pas compté) ; l'effort normal entre dans la somme au-delà de 5 % de Npl,Rd."""
    Vy, Mt, Mz = (abs(x) for x in hors_plan)
    q = retourner(p, poutre, M)
    r = encastrement(q, poutre, ap, poteau, k)
    M, V, b = abs(M), abs(V), p.boulon
    Npl = poutre.c.A * ap.fy / k.gamma_m0
    cs = [Controle("moment", f"Moment résistant, semelle {'supérieure' if q is p else 'inférieure'} tendue", "6.2.7.2", M / r.MRd if r.MRd else math.inf, formule="Mj,Ed / Mj,Rd",
                   valeurs={"Mj,Ed": (M / 1e6, "kN.m"), "Mj,Rd": (r.MRd / 1e6, "kN.m"), **{f"Ft{i + 1},Rd (z = {z:.0f} mm)": (f / 1e3, "kN") for i, (f, z) in enumerate(zip(r.FRd, r.z, strict=True))}},
                   motif="Composant dominant : " + r.dominant)]
    if poteau:
        cs.append(_kwc(poteau.sigma, poteau.acier.fy))
    part_N = 0.0
    if abs(N) > 0.05 * Npl:  # formule (6.24) ; Nj,Rd : l'assemblage sans moment, composants des deux semelles travaillant ensemble
        if N < 0:
            NR = 2 * min(v for c, v in r.composants.items() if "panneau" not in c.lower())
        else:
            autre = encastrement(PlatineEncastrement(q.bp, q.hp, q.tp, q.hp - q.u_haut - poutre.d["h"], [q.hp - y for y in q.rangees], q.w, q.boulon, q.a_f, q.a_w, q.acier, q.raidisseur_comprime, q.t_raidisseur, q.libre[::-1]), poutre, ap, poteau, k)
            moitie = (poutre.d["h"] - poutre.d["tf"]) / 2
            NR = 2 * min(sum(f for f, z in zip(x.FRd, x.z, strict=True) if z > moitie) for x in (r, autre))
        NR = min(NR, Npl)
        part_N = abs(N) / NR if NR > 0 else math.inf
        cs.append(Controle("moment_normal", "Moment et effort normal supérieur à 5 % de Npl,Rd", "6.2.7.1(3), formule (6.24)", (M / r.MRd if r.MRd else math.inf) + part_N,
                           formule="Mj,Ed/Mj,Rd + Nj,Ed/Nj,Rd", valeurs={"NEd": (N / 1e3, "kN"), "5 % Npl,Rd": (0.05 * Npl / 1e3, "kN"), "Nj,Rd": (NR / 1e3, "kN")}))
    if Mz > 0:
        try:
            bas = sum(encastrement(retourner(q, poutre, -1.0), poutre, ap, poteau, k).FRd)
        except DonneesInvalides:  # aucune rangée près de l'autre semelle
            bas = 0.0
        # redistribution entre rangées : admise si la platine ou la semelle du poteau plastifie avant les boulons (6.4.2(2)) ; sinon chaque boulon d'une file ne compte que pour le plus faible
        mince = 0.36 * b.d * math.sqrt(b.fub / p.acier.fy)
        ductile = p.tp <= mince + 1e-9 or bool(poteau) and poteau.section.d["tf"] <= 0.36 * b.d * math.sqrt(b.fub / poteau.acier.fy) + 1e-9
        haut = sum(r.FRd)
        if not ductile and bas:
            rb = encastrement(retourner(q, poutre, -1.0), poutre, ap, poteau, k).FRd
            hauts, bass = [f for f in r.FRd if f > 0], [f for f in rb if f > 0]  # une rangée contre la semelle comprimée peut n'offrir rien : elle n'est pas comptée
            faible = min(*hauts, *bass) if hauts and bass else 0.0
            haut, bas = len(hauts) * faible, len(bass) * faible
        bras = min(p.w, p.w / 2 + poutre.d["b"] / 4)
        MzR = min(haut / 2 * bras, bas / 2 * bras, poutre.c.Welz * ap.fy / k.gamma_m0)
        torsion = 0.3 * poteau.section.d["b"] * poteau.section.d["tf"] ** 2 * poteau.acier.fy / RAC3 / k.gamma_m0 if poteau else math.inf
        gouverne = "torsion de la semelle du poteau" if torsion < MzR else "platine et boulons"
        MzR = min(MzR, torsion)
        cs.append(Controle("moment_biaxial", "Moments dans les deux plans", "hors EN 1993-1-8 : somme linéaire, théorème statique ; Neumann et Nuhic (2011)", (M / r.MRd if r.MRd else math.inf) + (Mz / MzR if MzR else math.inf) + part_N, formule="My,Ed/My,Rd + Mz,Ed/Mz,Rd" + (" + NEd/Nj,Rd" if part_N else ""),
                           valeurs={"Mz,Ed": (Mz / 1e6, "kN.m"), "Mz,Rd": (MzR / 1e6, "kN.m"), "épaisseur ductile": (mince, "mm")},
                           partiel=PARTIEL_D23,
                           motif=f"Mz,Rd limité par : {gouverne}. Méthode partielle, hors norme ; somme linéaire et limites d'après une méthode publiée, aucun exemple chiffré comparé ; quatre essais publiés, côté sûr, un seul poteau. Rigidité autour de l'axe faible non traitée : " + ("redistribution entre rangées admise (6.4.2(2))" if ductile else "platine épaisse, chaque boulon compté pour le plus faible")))
    ntot = 2 * len(p.rangees)
    nt = ntot if Mz > 0 else 2 * len(r.FRd)  # Mz tend aussi les rangées que My laisse au repos : aucun boulon ne garde tout son cisaillement
    Fv = b.Fv(k)
    ym = sum(p.rangees) / len(p.rangees)
    r2 = [(p.w / 2) ** 2 + (y - ym) ** 2 for y in p.rangees]
    Vn, V = V, math.hypot(V, Vy) + ntot * Mt * math.sqrt(max(r2)) / (2 * sum(r2))  # torsion : l'effort du boulon le plus éloigné, étendu à tous
    cs.append(_c("boulons_v", f"Boulons au cisaillement, {ntot} {b.nom}", "6.2.2(2)", V, Fv * ((ntot - nt) + nt * 0.4 / 1.4), "VEd / (nc·Fv,Rd + nt·Fv,Rd·0,4/1,4)"))
    e = (p.bp - p.w) / 2
    rangs = sorted(p.rangees)
    pas = min((y2 - y1 for y1, y2 in zip(rangs, rangs[1:], strict=False)), default=None)
    ep, asup = (min(p.tp, poteau.section.d["tf"]), poteau.acier) if poteau else (p.tp, p.acier)
    cs.append(_c("pression", "Pression diamétrale", "tableau 3.4", V, ntot * min(b.Fb(p.tp, p.acier, k, rangs[0], pas, e, p.w), b.Fb(ep, asup, k, None, pas, e, p.w)), "VEd / (n·Fb,Rd)"))
    # soudures : semelle tendue par la méthode directionnelle, âme par la méthode simplifiée
    af = _faible(p.acier, ap)
    plein = poutre.d["b"] * poutre.d["tf"] * ap.fy / k.gamma_m0
    Ff = min((sum(r.FRd) * M / r.MRd if r.MRd else 0.0) + max(N, 0.0) / 2, plein)  # traction de la barre : la moitié à chaque semelle
    lg = 2 * poutre.d["b"] - poutre.d["tw"] - 2 * (poutre.d.get("r") or 0)
    Ff += 3 * Mz / poutre.d["b"]  # Mz : la moitié à chaque semelle, contrainte au bout de l'aile étendue à tout le cordon
    s = math.sqrt(2 * Ff**2 + 3 * (Vy + 2 * Mt / poutre.d["h"]) ** 2) / (p.a_f * lg)
    lim = af.fu / (beta_w(af) * k.gamma_m2)
    cs.append(Controle("soudure_semelle", "Soudure de la semelle tendue", "4.5.3.2", s / lim, formule="√(σ⊥² + 3·τ⊥²) / (fu/(βw·γM2))", valeurs={"Ff": (Ff / 1e3, "kN"), "contrainte": (s, "MPa"), "a": (p.a_f, "mm")}))
    # les cordons ne doivent pas limiter le moment résistant du joint : rangées voisines de la semelle tendue pour les siens, chaque rangée intérieure pour ceux de l'âme
    ys = sorted(q.rangees)
    interieures = [i for i, y in enumerate(ys[: len(r.FRd)]) if y >= q.u_haut]

    def longueur(i):  # part du cordon d'âme propre à la rangée : sa longueur efficace, arrêtée à mi-distance des rangées voisines
        demi = r.detail[i]["platine"].l1 / 2
        return min(demi, (ys[i] - ys[i - 1]) / 2) + (min(demi, (ys[i + 1] - ys[i]) / 2) if i + 1 < len(ys) else demi)

    Fs = min(sum(f for i, f in enumerate(r.FRd) if i not in interieures or i == interieures[0]), plein)
    s_ame = max((math.sqrt(2) * r.FRd[i] / (2 * p.a_w * longueur(i)) for i in interieures[1:]), default=0.0)
    s_sem = math.sqrt(2) * Fs / (p.a_f * lg)
    cs.append(Controle("soudure_joint", "Cordons au moins aussi résistants que les autres composants tendus", "6.2.3(4) et 4.5.3.2", max(s_sem, s_ame) / lim, formule="√2·Ft,Rd/(a·l) / (fu/(βw·γM2)), au moment résistant du joint",
                       valeurs={"semelle": (s_sem, "MPa"), "âme": (s_ame, "MPa"), "limite": (lim, "MPa")}))
    hw = poutre.d["h"] - 2 * (poutre.d["tf"] + (poutre.d.get("r") or 0))
    cs.append(_c("soudure_ame", "Soudure de l'âme", "4.5.3.3", Vn, 2 * p.a_w * hw * soudure_simplifiee(af, k), "VEd / (2·a·hw·fvw,d)", a=(p.a_w, "mm")))
    return cs + _pinces(b, p.tp, min(rangs[0], p.hp - rangs[-1]), pas, e, p.w) + [_gorge(min(p.a_f, p.a_w), p.tp)]


# ------------------------------------------------------------------------------------------ barre soudée directement sur son support


def _lignes_soudure(s: Section) -> list[tuple[float, float, float, float]]:
    """Côtés droits du contour soudé : (y0, z0, y1, z1) autour du centre de gravité. Les congés et arrondis courts ne comptent pas, côté sûr."""
    from ..sections.geometrie import contour_exact

    if s.forme in ("CHS", "ROND"):  # tube rond : 24 cordes
        R = s.d["d"] / 2
        return [tuple(R * f(math.pi / 12 * k) for k in (i, i + 1) for f in (math.cos, math.sin)) for i in range(24)]
    # contour extérieur seulement : l'intérieur d'un tube est inaccessible
    return [(*x[1], *x[-1]) for x in contour_exact(s.forme, s.d)[0] if x[0] == "L" and math.dist(x[1], x[-1]) >= 12]


def _tube_sur_semelle(s: Section, ab: Acier, sup: Section, asup: Acier, k: Coefficients, N: float) -> list[Controle]:
    """Tube rectangulaire soudé à angle droit sur la semelle d'un I ou d'un H, dans le plan de son âme : nœud en T, tableau 7.21, domaine du tableau 7.20. γM5 = 1,0 recommandé."""
    h1, b1, t1, d = s.d["h"], s.d["b"], s.d["t"], sup.d
    rc, dw = d.get("r") or 0.0, d["h"] - 2 * (d["tf"] + (d.get("r") or 0.0))
    e0 = math.sqrt(235 / asup.fy)
    limite = min(35.0, 33 * math.sqrt(235 / ab.fy) + 3) if N < 0 else 35.0  # comprimée : classe 1 aussi
    dom = {"h1/t1": h1 / t1 / limite, "b1/t1": b1 / t1 / limite, "h1/b1 minimal": 0.5 * b1 / h1, "h1/b1 maximal": h1 / b1 / 2.0, "dw/tw, âme de classe 1": dw / d["tw"] / (33 * e0), "dw ≤ 400 mm": dw / 400}
    pire = max(dom, key=dom.get)
    if dom[pire] > 1:
        return [Controle("paroi", "Paroi du support sous l'effort de la barre", "tableau 7.20", None, motif=f"hors du domaine du tableau 7.20 : {pire}")]
    bw = min(h1 + 5 * (d["tf"] + rc), 2 * t1 + 10 * (d["tf"] + rc))
    peff = min(d["tw"] + 2 * rc + 7 * d["tf"] * asup.fy / ab.fy, b1 + h1 - 2 * t1)
    return [_c("paroi", "Âme du support plastifiée sous le tube", "tableau 7.21", abs(N), asup.fy * d["tw"] * bw / k.gamma_m0, "NEd / (fy0·tw·bw)", bw=(bw, "mm")),
            _c("tube_efficace", "Tube, périmètre efficace sur la semelle", "tableau 7.21", abs(N), 2 * ab.fy * t1 * peff / k.gamma_m0, "NEd / (2·fy1·t1·peff)", peff=(peff, "mm"))]


def soude(s: Section, ab: Acier, af: float, aw: float, support: Section | None, asup: Acier | None, face: str, k: Coefficients, N: float, V: float, M: float, beta: float = 1.0, sigma: float | None = None) -> list[Controle]:
    """Barre soudée au contour sur la face de son support, par cordons d'angle. Méthode simplifiée (4.5.3.3).

    af : gorge du contour ; aw : gorge le long de l'âme d'un I, d'un H ou d'un U (0 : comme af).
    """
    lg = _lignes_soudure(s)
    if not lg or af <= 0:
        raise DonneesInvalides("Contour non soudable ou gorge nulle.")
    a_ame = "tw" in s.d
    L = [math.hypot(x[2] - x[0], x[3] - x[1]) for x in lg]
    vertical = [abs(x[3] - x[1]) > 0.7 * li and (not a_ame or li > 2 * s.d["tf"]) for li, x in zip(L, lg, strict=True)]  # avec une âme, les tranches des semelles ne comptent pas
    g = [(aw or af) if a_ame and v else af for v in vertical]
    A = sum(a * li for a, li in zip(g, L, strict=True))
    zg = sum(a * li * (x[1] + x[3]) / 2 for a, li, x in zip(g, L, lg, strict=True)) / A
    iy = sum(a * li * (((x[1] + x[3]) / 2 - zg) ** 2 + (x[3] - x[1]) ** 2 / 12) for a, li, x in zip(g, L, lg, strict=True))
    Av = sum(a * li for a, li, v in zip(g, L, vertical, strict=True) if v)  # l'effort tranchant passe par les cordons verticaux
    pire = 0.0
    for x, v in zip(lg, vertical, strict=True):
        for z in (x[1], x[3]):
            pire = max(pire, math.hypot(abs(N) / A + abs(M) * abs(z - zg) / iy, abs(V) / (Av or A) if v or not Av else 0.0))
    faible = ab if asup is None or ab.fu <= asup.fu else asup
    fw = soudure_simplifiee(faible, k)
    r = [Controle("soudure", "Cordon le plus sollicité", "4.5.3.3", pire / fw, formule="√((N/ΣaL + M·z/I)² + (V/ΣaLv)²) / fvw,d",
                  valeurs={"contrainte": (pire, "MPa"), "fvw,d": (fw, "MPa"), "af": (af, "mm"), **({"aw": (aw or af, "mm")} if a_ame else {}), "ΣaL": (A, "mm²")})]
    parois = [("semelle", af, s.d["tf"]), ("âme", aw or af, s.d["tw"])] if a_ame else [("paroi", af, s.d.get("t") or min(s.d.get("h", 1e9), s.d.get("b", 1e9), s.d.get("d", 1e9)))]
    r.append(_gorge(min(af, aw or af), 0))
    for nom, a, t in parois:
        if a > 0.7 * t:
            r.append(Controle(f"gorge_max_{nom}", f"Gorge trop forte pour la {nom} soudée" if nom != "âme" else "Gorge trop forte pour l'âme soudée", "usage : a ≤ 0,7·t", a / (0.7 * t), formule="a / (0,7·t)", valeurs={"t": (t, "mm")}))
    Npl = s.c.A * ab.fy / k.gamma_m0
    F = abs(M) / (s.d["h"] - s.d["tf"]) + abs(N) / 2 if s.forme in ("I", "IPN", "PRS") else abs(N)
    if support is not None and face == "aile" and support.forme in ("I", "IPN", "PRS") and s.forme == "RHS" and abs(M) <= 0.02 * s.c.Wely * ab.fy:
        return r + _tube_sur_semelle(s, ab, support, asup, k, N)
    if support is None or face != "aile" or support.forme not in ("I", "IPN", "PRS") or s.forme not in ("I", "IPN", "PRS"):
        if F > 0.02 * Npl or (support is None and F > 0):
            r.append(Controle("paroi", "Paroi du support sous l'effort de la barre", "6.2.6 ou 7", None, motif="résistance locale de cette paroi non programmée (seules les semelles de poteau en I ou H qui reçoivent une poutre en I ou H le sont)"))
        else:
            r.append(Controle("paroi", "Paroi du support sous l'effort de la barre", "6.2.6 ou 7", None, sans_objet="effort inférieur à 2 % de la résistance plastique de la barre"))
        return r
    if F <= 0.02 * Npl:
        r.append(Controle("paroi", "Paroi du support sous l'effort de la barre", "6.2.6 ou 7", None, sans_objet="effort inférieur à 2 % de la résistance plastique de la barre"))
        return r
    _egales(support, s)
    d, c, tfb = support.d, s.d, s.d["tf"]
    rc, eps = d.get("r") or 0.0, math.sqrt(235 / asup.fy)
    kk = min(1.0, d["tf"] / tfb * asup.fy / ab.fy)
    beff = min(d["tw"] + 2 * rc + 7 * kk * d["tf"], c["b"])
    r.append(_c("semelle_poteau", "Semelle du support, largeur efficace de la semelle soudée", "4.10 et 6.2.6.4.3", F, beff * tfb * ab.fy / k.gamma_m0, "Ff,Ed / (beff·tfb·fy/γM0)", beff=(beff, "mm")))
    r.append(Controle("largeur_efficace", "Raidisseurs évitables si beff suffit", "4.10(3)", ab.fy / ab.fu * c["b"] / beff, formule="(fy/fu)·bp / beff"))
    r.append(Controle("soudure_semelle", "Cordons de semelle développant la semelle entière", "4.10(5) et 4.5.3.2", tfb * ab.fy / k.gamma_m0 / (math.sqrt(2) * af * faible.fu / (beta_w(faible) * k.gamma_m2)),
                      formule="tfb·fy/γM0 / (√2·af·fu/(βw·γM2))", valeurs={"af": (af, "mm"), "tfb": (tfb, "mm")}))
    b_ame = tfb + 2 * math.sqrt(2) * af + 5 * (d["tf"] + rc)
    Avc, dwc = support.c.Avz, d["h"] - 2 * (d["tf"] + rc)
    om = _omega(beta, b_ame, d["tw"], Avc)
    lam = 0.932 * math.sqrt(b_ame * dwc * asup.fy / (asup.E * d["tw"] ** 2))
    rho = 1.0 if lam <= 0.72 else (lam - 0.2) / lam**2
    base = om * b_ame * d["tw"] * asup.fy
    kw = kwc(sigma or 0.0, asup.fy)
    r.append(_kwc(sigma, asup.fy))
    r.append(_c("ame_tendue", "Âme du support tendue", "6.2.6.3", F, base / k.gamma_m0, "Ff,Ed / (ω·beff·twc·fy/γM0)", beff=(b_ame, "mm")))
    r.append(_c("ame_comprimee", "Âme du support comprimée", "6.2.6.2", F, kw * base * min(1 / k.gamma_m0, rho / k.gamma_m1), "Ff,Ed / (ω·kwc·ρ·beff·twc·fy/γM)", **{"ρ": (rho, "-"), "kwc": (kw, "-")}))
    if beta > 0 and abs(M) > 0:
        if dwc / d["tw"] > 69 * eps:
            r.append(Controle("panneau", "Panneau d'âme du support cisaillé", "6.2.6.1", None, motif="âme trop élancée pour la formule (6.7)"))
        else:
            r.append(_c("panneau", "Panneau d'âme du support cisaillé", "6.2.6.1", beta * abs(M) / (c["h"] - tfb), 0.9 * asup.fy * Avc / RAC3 / k.gamma_m0, "β·MEd/z / Vwp,Rd"))
    return r


# ------------------------------------------------------------------------------------------ barre posée et boulonnée sur la semelle de son support


@dataclass
class ChargeLocalisee:
    F: float
    ly: float
    Fcr: float
    lam: float
    chi: float


def ame_sous_charge(s: Section, a: Acier, ss: float, c: float, k: Coefficients) -> ChargeLocalisee:
    """Âme non raidie d'un I ou d'un H sous une réaction d'about, type c) (EN 1993-1-5, 6.1 à 6.5). ss : longueur d'appui raide ; c : de l'appui au bout de la barre."""
    d = s.d
    hw, tw, tf = d["h"] - 2 * d["tf"], d["tw"], d["tf"]
    bf = min(d["b"], tw + 30 * math.sqrt(235 / a.fy) * tf)
    kF = min(6.0, 2 + 6 * (ss + c) / hw)
    Fcr = 0.9 * kF * a.E * tw**3 / hw
    le = min(kF * a.E * tw**2 / (2 * a.fy * hw), ss + c)
    m1 = bf / tw

    def longueur(m2):
        return min(ss + 2 * tf * (1 + math.sqrt(m1 + m2)), le + tf * math.sqrt(m1 / 2 + (le / tf) ** 2 + m2), le + tf * math.sqrt(m1 + m2))

    ly = longueur(0.02 * (hw / tf) ** 2)
    if math.sqrt(ly * tw * a.fy / Fcr) <= 0.5:
        ly = longueur(0.0)
    lam = math.sqrt(ly * tw * a.fy / Fcr)
    chi = min(1.0, 0.5 / lam)
    return ChargeLocalisee(chi * ly * tw * a.fy / k.gamma_m1, ly, Fcr, lam, chi)


@dataclass
class PoseSurSemelle:
    """Barre en I posée semelle contre semelle sur son support, qu'elle croise à angle droit, et boulonnée par deux boulons, un de chaque côté de son âme.

    Le support peut porter deux barres bout à bout : chacune a ses deux boulons, à `eb` du plan de l'âme du support."""

    w: float  # entraxe des deux boulons, en travers de la barre
    eb: float  # de l'axe du support au centre des boulons, le long de la barre
    jeu: float  # de l'axe du support au bout de la barre
    boulon: Boulon


def pose_sur_semelle(p: PoseSurSemelle, barre: Section, ab: Acier, sup: Section, asup: Acier, k: Coefficients, R: float, T: float, W: float,
                     voisine: tuple[float, float, float] = (0.0, 0.0, 0.0), sigma: float | None = None) -> list[Controle]:
    """R : réaction, positive si elle écarte la barre du support. T : effort dans l'axe de la barre. W : effort dans l'axe du support, appliqué à l'axe de la barre.

    voisine : les mêmes, pour la barre qui fait suite. La résultante est ramenée dans le plan de l'âme du support : si les deux barres ne tirent pas autant, l'appui du bord de la semelle
    ajoute son effet de levier aux boulons, et le support n'est pas tordu."""
    if any(x.forme not in ("I", "IPN", "PRS") for x in (barre, sup)):
        raise DonneesInvalides("Pose sur semelle : la barre et le support doivent être des profilés en I ou H.")
    d, c, b = barre.d, sup.d, p.boulon
    rb, rc = d.get("r") or 0.0, c.get("r") or 0.0
    e1b, eb2, ec2 = p.eb - p.jeu, (d["b"] - p.w) / 2, c["b"] / 2 - p.eb  # barre : au bout, au bord ; support : au bord
    mb, mc = (p.w - d["tw"]) / 2 - 0.8 * rb, p.eb - c["tw"] / 2 - 0.8 * rc
    if min(e1b, eb2, ec2, mb, mc) <= 0:
        raise DonneesInvalides("Les boulons ne tiennent pas dans les semelles.")
    r = []
    # -- traction dans les boulons d'une barre
    tire, v = max(R, 0.0), max(voisine[0], 0.0)
    desequilibre = max(0.0, tire - v)
    levier = desequilibre * p.eb / ec2
    renvers = abs(W) * d["h"] / 2 / ((p.w + d["b"]) / 2)  # l'effort passe à mi-hauteur de la barre : un boulon tendu, l'autre bord de la semelle en appui
    Ft = (tire + levier) / 2 + renvers
    Fv = math.hypot(T, W) / 2
    val = {"réaction": (R / 1e3, "kN"), "levier": (levier / 1e3, "kN"), "renversement": (renvers / 1e3, "kN")}
    r.append(_c("boulons_traction", f"Boulon le plus tendu, {b.nom}", "tableau 3.4", Ft, b.Ft(k), "Ft,Ed / Ft,Rd", **val))
    r.append(_c("boulons_v", "Boulons au cisaillement", "tableau 3.4", Fv, b.Fv(k), "√(T² + W²) / 2 / Fv,Rd"))
    r.append(traction_cisaillement(b, k, Ft, Fv))
    # -- semelles en flexion : tronçons en T, rangée d'extrémité pour la barre, groupe de deux rangées pour le support (tableaux 6.2 et 6.4)
    tb = troncon_t(min(2 * math.pi * mb, math.pi * mb + 2 * e1b), min(4 * mb + 1.25 * eb2, 2 * mb + 0.625 * eb2 + e1b), mb, eb2, d["tf"], ab, b, k)
    r.append(_c("semelle_barre", "Semelle de la barre en flexion", "6.2.4 et tableau 6.4", 2 * Ft, tb.F, "2·Ft,Ed / FT,Rd", leff=(tb.l1, "mm"), m=(mb, "mm"), mode=(tb.mode, "-")))
    r.append(_c("ame_barre_tendue", "Âme de la barre tendue", "6.2.6.8", tire + levier, tb.l1 * d["tw"] * ab.fy / k.gamma_m0, "R / (leff·tw·fy/γM0)"))
    seule = troncon_t(2 * math.pi * mc, 4 * mc + 1.25 * ec2, mc, ec2, c["tf"], asup, b, k)
    gr = troncon_t(2 * math.pi * mc + 2 * p.w, 4 * mc + 1.25 * ec2 + p.w, mc, ec2, c["tf"], asup, b, k, 4)
    moitie = min(2 * seule.F, gr.F) / 2  # une barre ne charge qu'un côté de l'âme
    leff = min(2 * seule.l1, gr.l1)
    r.append(_c("support_semelle", "Semelle du support en flexion", "6.2.6.4 et tableau 6.4", 2 * Ft, moitie, "2·Ft,Ed / (FT,Rd / 2)", leff=(leff, "mm"), m=(mc, "mm")))
    r.append(_c("support_ame_tendue", "Âme du support tendue", "6.2.6.3", tire + v, leff * c["tw"] * asup.fy / k.gamma_m0, "ΣR / (beff·twc·fy/γM0)", beff=(leff, "mm")))
    # -- compression : semelle contre semelle
    pousse, v = max(-R, 0.0), max(-voisine[0], 0.0)
    ss = max(0.0, c["tw"] / 2 + rc + c["tf"] - p.jeu)
    q = ame_sous_charge(barre, ab, ss, 0.0, k)
    r.append(_c("ame_barre_comprimee", "Âme de la barre sous la réaction d'appui", "EN 1993-1-5, 6.2", pousse, q.F, "R / (χF·ly·tw·fy/γM1)", ss=(ss, "mm"), ly=(q.ly, "mm"), χF=(q.chi, "-")))
    beff = d["tw"] + 2 * d["tf"] + 5 * (c["tf"] + rc)
    dwc = c["h"] - 2 * (c["tf"] + rc)
    lam = 0.932 * math.sqrt(beff * dwc * asup.fy / (asup.E * c["tw"] ** 2))
    rho, kw = 1.0 if lam <= 0.72 else (lam - 0.2) / lam**2, kwc(sigma or 0.0, asup.fy)
    r.append(_kwc(sigma, asup.fy))
    r.append(_c("support_ame_comprimee", "Âme du support comprimée", "6.2.6.2", pousse + v, kw * beff * c["tw"] * asup.fy * min(1 / k.gamma_m0, rho / k.gamma_m1), "ΣR / (kwc·ρ·beff·twc·fy/γM)", beff=(beff, "mm"), **{"ρ": (rho, "-")}))
    # -- pression diamétrale : T vers le bout de la barre, W vers les bords
    for nom, t, a, Fbt, Fbw in (("barre", d["tf"], ab, b.Fb(d["tf"], ab, k, e1b, None, eb2, p.w), b.Fb(d["tf"], ab, k, eb2, p.w, e1b, None)),
                                ("support", c["tf"], asup, b.Fb(c["tf"], asup, k, ec2, None, None, p.w), b.Fb(c["tf"], asup, k, None, p.w, ec2, None))):
        u = math.hypot(abs(T) / 2 / Fbt if Fbt else math.inf, abs(W) / 2 / Fbw if Fbw else math.inf)
        r.append(Controle(f"pression_{nom}", f"Pression diamétrale, semelle {'de la barre' if nom == 'barre' else 'du support'}", "tableau 3.4", u, formule="√((T/2/Fb,T)² + (W/2/Fb,W)²)",
                          valeurs={"Fb,T": (Fbt / 1e3, "kN"), "Fb,W": (Fbw / 1e3, "kN")}))
    # place de l'écrou hors du congé
    cle = surangle(b.d) / 2
    place = min((p.w - d["tw"]) / 2 - rb, p.eb - c["tw"] / 2 - rc)
    r.append(Controle("place_ecrou", "Tête et écrou hors des congés", "géométrie", cle / place if place > 0 else math.inf, formule="demi-surangle / place", valeurs={"place": (place, "mm")}))
    return r + _pinces(b, min(d["tf"], c["tf"]), e1b, None, min(eb2, ec2), p.w)


# ------------------------------------------------------------------------------------------ éclissage d'un profilé en I


@dataclass
class Eclisse:
    """Couvre-joints boulonnés symétriques : semelles à l'extérieur, âme des deux côtés. Nombres donnés pour un seul côté du joint."""

    bs: float  # semelles : largeur, épaisseur
    ts: float
    ns: int  # boulons par semelle, en deux files
    ps: float
    ws: float  # entraxe des deux files
    e1: float
    ha: float  # âme : hauteur, épaisseur
    ta: float
    na: int  # boulons d'âme en une file
    pa: float
    boulon: Boulon
    acier: Acier
    jeu: float = 10.0  # entre les deux barres


def eclisse(g: Eclisse, s: Section, ab: Acier, k: Coefficients, N: float, V: float, M: float) -> list[Controle]:
    """Répartition en équilibre (2.5) : tout le moment dans les semelles, l'effort normal selon les aires, l'effort tranchant dans l'âme."""
    if s.forme not in ("I", "IPN", "PRS"):
        raise DonneesInvalides("Éclissage prévu pour les profilés en I ou H.")
    _egales(s)
    if g.ns < 2 or g.ns % 2 or g.na < 2:
        raise DonneesInvalides("Il faut un nombre pair de boulons par semelle, et au moins deux boulons d'âme.")
    b, d, A = g.boulon, s.d, s.c.A
    As, h = d["b"] * d["tf"], d["h"] - d["tf"]
    Fs, Na = abs(M) / h + abs(N) * As / A, abs(N) * (1 - 2 * As / A)
    d0, rangs = b.d0, g.ns // 2
    p1 = g.ps if rangs > 1 else None
    e2p, e2s = (g.bs - g.ws) / 2, (d["b"] - g.ws) / 2
    bl, bla = beta_lf((rangs - 1) * g.ps, b.d), beta_lf((g.na - 1) * g.pa, b.d)
    r = [_c("semelle_boulons", f"Semelles, {g.ns} {b.nom} au cisaillement", "3.8 et tableau 3.4", Fs, g.ns * bl * b.Fv(k), "Ff,Ed / (n·βLf·Fv,Rd)", **{"Ff": (Fs / 1e3, "kN"), "βLf": (bl, "-")})]
    for nom, t, a, e2 in (("couvre-joint", g.ts, g.acier, e2p), ("semelle", d["tf"], ab, e2s)):
        bout, cour = b.Fb(t, a, k, g.e1, p1, e2, g.ws), b.Fb(t, a, k, None, p1, e2, g.ws)
        tot = 2 * bout + (g.ns - 2) * cour if max(bout, cour) <= bl * b.Fv(k) else g.ns * min(bout, cour)
        r.append(_c(f"semelle_pression_{nom.split('-')[0]}", f"Semelles, pression diamétrale, {nom}", "tableau 3.4 et 3.7", Fs, tot, "Ff,Ed / ΣFb,Rd"))
    r.append(_c("semelle_brute", "Couvre-joint de semelle, section brute", "EN 1993-1-1, 6.2.3", Fs, g.bs * g.ts * g.acier.fy / k.gamma_m0, "Ff,Ed / (A·fy/γM0)"))
    r.append(_c("semelle_nette", "Couvre-joint de semelle, section nette", "EN 1993-1-1, 6.2.3", Fs, 0.9 * (g.bs - 2 * d0) * g.ts * g.acier.fu / k.gamma_m2, "Ff,Ed / (0,9·Anet·fu/γM2)"))
    r.append(_c("semelle_barre", "Semelle de la barre, section nette", "EN 1993-1-1, 6.2.3", Fs, min(As * ab.fy / k.gamma_m0, 0.9 * (As - 2 * d0 * d["tf"]) * ab.fu / k.gamma_m2), "Ff,Ed / min(A·fy/γM0 ; 0,9·Anet·fu/γM2)"))
    L = g.e1 + (rangs - 1) * g.ps - (rangs - 0.5) * d0  # arrachement de bloc : par les deux bords ou, pour le couvre-joint, entre les deux files (dans la semelle, l'âme s'y oppose)
    for code, nom, t, a, large in (("semelle_bloc_couvre", "Couvre-joint de semelle", g.ts, g.acier, min(g.ws, g.bs - g.ws)), ("semelle_bloc_barre", "Semelle de la barre", d["tf"], ab, d["b"] - g.ws)):
        r.append(_c(code, f"{nom}, arrachement de bloc", "3.10.2(2)", Fs, _bloc((large - d0) * t, 2 * L * t, a, k, False), "Ff,Ed / Veff,1,Rd"))
    if p1:
        r.append(Controle("semelle_flambement", "Couvre-joint comprimé entre boulons", "tableau 3.3, note 2", (g.ps / g.ts) / (9 * math.sqrt(235 / g.acier.fy)), formule="(p1/t) / 9ε", valeurs={"p1": (g.ps, "mm")}))
    # âme : boulons en deux plans, effort tranchant excentré depuis le milieu du joint
    e = g.jeu / 2 + g.e1
    I = g.pa**2 * g.na * (g.na**2 - 1) / 12  # noqa: E741 — Σ z²
    zmax = (g.na - 1) * g.pa / 2
    H, Ve = abs(V) * e * zmax / I + Na / g.na, abs(V) / g.na
    F = math.hypot(H, Ve)
    r.append(_c("ame_boulons", f"Âme, boulon le plus chargé, {g.na} {b.nom}, deux plans", "3.8 et tableau 3.4", F, 2 * bla * b.Fv(k), "FEd / (2·βLf·Fv,Rd)", **{"βLf": (bla, "-"), "Fver": (Ve / 1e3, "kN"), "Fhor": (H / 1e3, "kN"), "e": (e, "mm")}))
    ea = (g.ha - (g.na - 1) * g.pa) / 2
    for nom, t, a in (("couvre-joints", 2 * g.ta, g.acier), ("ame", d["tw"], ab)):
        haut = ea if nom != "ame" else None
        Rv, Rh = b.Fb(t, a, k, haut, g.pa, g.e1, None), b.Fb(t, a, k, g.e1, None, haut, g.pa)
        r.append(Controle(f"ame_pression_{nom.split('-')[0]}", f"Âme, pression diamétrale, {'âme' if nom == 'ame' else nom}", "tableau 3.4", math.hypot(Ve / Rv, H / Rh) if Rv and Rh else math.inf, formule="√((Fver/Fb,ver)² + (Fhor/Fb,hor)²)",
                          valeurs={"Fb,ver": (Rv / 1e3, "kN"), "Fb,hor": (Rh / 1e3, "kN")}))
    Ap, W = 2 * g.ta * g.ha, 2 * g.ta * g.ha**2 / 6
    r.append(_c("ame_cisaillement", "Couvre-joints d'âme, cisaillement brut", "EN 1993-1-1, 6.2.6", abs(V), Ap * g.acier.fy / RAC3 / k.gamma_m0, "VEd / (A·fy/√3/γM0)"))
    r.append(_c("ame_nette", "Couvre-joints d'âme, cisaillement net", "EN 1993-1-1, 6.2.6", abs(V), 2 * g.ta * (g.ha - g.na * d0) * g.acier.fu / RAC3 / k.gamma_m2, "VEd / (Anet·fu/√3/γM2)"))
    r.append(_c("ame_bloc", "Couvre-joints d'âme, arrachement de bloc", "3.10.2", abs(V), _bloc(2 * g.ta * (g.e1 - d0 / 2), 2 * g.ta * (ea + (g.na - 1) * g.pa - (g.na - 0.5) * d0), g.acier, k, True), "VEd / Veff,2,Rd"))
    r.append(Controle("ame_flexion", "Couvre-joints d'âme, flexion et effort normal", "EN 1993-1-1, 6.2.1(7)", (abs(V) * e / W + Na / Ap) / (g.acier.fy / k.gamma_m0), formule="(V·e/W + Na/A) / (fy/γM0)"))
    if g.ha > d["h"] - 2 * (d["tf"] + (d.get("r") or 0)) + 1e-6:
        r.append(Controle("ame_hauteur", "Couvre-joint d'âme entre congés", "géométrie", g.ha / (d["h"] - 2 * (d["tf"] + (d.get("r") or 0))), formule="ha / hauteur droite de l'âme"))
    return r + _pinces(b, min(g.ts, d["tf"]), g.e1, p1, min(e2p, e2s), g.ws) + _pinces(b, min(g.ta, d["tw"]), ea, g.pa, g.e1, None)


# ------------------------------------------------------------------------------------------ pied de poteau (6.2.5 et 6.2.8)


TIGES_PAIRES = "Pied de poteau : {} tiges d'ancrage. Seul un nombre pair est pris en charge, réparti sur deux files égales ou aligné dans l'axe : une tige impaire n'aurait ni place ni effort."


@dataclass
class PiedPoteau:
    hp: float
    bp: float
    tp: float
    acier: Acier
    fck: float
    gamma_c: float = 1.5
    alpha_cc: float = 1.0
    kj: float = 1.0  # concentration √(Ac1/Ac0) ≤ 3 (EN 1992-1-1, 6.7) ; 1,0 si la fondation n'est pas connue
    beta_j: float = 2 / 3
    tiges: int = 0
    d_tige: int = 24
    fub_tige: float = 400.0
    fyb_tige: float = 240.0
    entraxe: float = 0.0  # distance entre les deux files de tiges, dans le plan du moment
    pince: float = 0.0  # de la file au bord de la platine
    ecart: float = 0.0  # entre les deux tiges d'une même file
    a: float = 5.0
    beton: ab.Beton | None = None  # profondeur, tête et bords ; None : l'ancrage ne peut pas être vérifié

    @property
    def fjd(self) -> float:
        return self.beta_j * self.kj * self.alpha_cc * self.fck / self.gamma_c

    def c(self, k: Coefficients) -> float:
        """Largeur d'appui additionnelle (6.5)."""
        return self.tp * math.sqrt(self.acier.fy / (3 * self.fjd * k.gamma_m0))


def aire_appui(p: PiedPoteau, s: Section, k: Coefficients) -> float:
    """Aire comprimée sous un I ou un tube, limitée à la platine."""
    c, d = p.c(k), s.d
    if s.forme in ("I", "IPN", "PRS"):
        h, b, tf, tw = d["h"], d["b"], d["tf"], d["tw"]
        L, B = min(p.hp, h + 2 * c), min(p.bp, b + 2 * c)
        return L * B - 2 * max(0.0, h - 2 * tf - 2 * c) * max(0.0, B / 2 - tw / 2 - c)
    if s.forme == "RHS":
        h, b, t = d["h"], d["b"], d["t"]
        return min(p.hp, h + 2 * c) * min(p.bp, b + 2 * c) - max(0.0, h - 2 * t - 2 * c) * max(0.0, b - 2 * t - 2 * c)
    if s.forme == "CHS":
        D, t = d["d"], d["t"]
        ext = min(D + 2 * c, p.hp, p.bp)
        return math.pi / 4 * (ext**2 - max(0.0, D - 2 * t - 2 * c) ** 2)
    raise DonneesInvalides("Pied de poteau : profilé en I, H ou tube attendu.")


def moment_pied(p: PiedPoteau, s: Section, k: Coefficients, N: float) -> tuple[float, dict]:
    """Moment résistant sous N (compression positive), tiges d'un côté tendues. Hauteur comprimée tirée de l'équilibre, au droit de la semelle.

    Bloc comprimé contre le bord de la zone d'appui, comme l'exemple du Centre commun de recherche (JRC). Le tableau 6.7 place le centre de compression sous le milieu de la semelle (6.2.8.1) : si les tiges sont hors des semelles, il donne jusqu'à 27 % de moins,
    rendu dans `MRd_tableau`. Entre les deux, le contrôle est « Partiel »."""
    if s.forme not in ("I", "IPN", "PRS"):
        raise DonneesInvalides("Pied de poteau encastré : profilé en I ou H attendu.")
    c, h, b, tf = p.c(k), s.d["h"], s.d["b"], s.d["tf"]
    B = min(p.bp, b + 2 * c)
    FT, info = 0.0, {}
    if p.tiges >= 2 and p.entraxe:
        n = p.tiges / 2
        As = BOULONS[p.d_tige][0]
        F3 = n * 0.9 * p.fub_tige * As / k.gamma_m2
        mx = (p.entraxe - h) / 2 - 0.8 * math.sqrt(2) * p.a
        if mx > 0:  # tiges à l'extérieur de la semelle : tronçon en T sans effet de levier
            ex, w, e = p.pince, p.ecart, (p.bp - p.ecart) / 2
            leff = min(4 * mx + 1.25 * ex, 2 * math.pi * mx, 0.5 * p.bp, 0.5 * w + 2 * mx + 0.625 * ex, e + 2 * mx + 0.625 * ex, math.pi * mx + 2 * e, math.pi * mx + w)
            F12 = 2 * 0.25 * leff * p.tp**2 * p.acier.fy / k.gamma_m0 / mx
            FT, info = min(F3, F12), {"FT,3": F3, "FT,1-2": F12, "leff": leff, "m": mx}
        else:
            info = {"FT": 0.0}
    rt = p.entraxe / 2
    x = (N + FT) / (B * p.fjd)
    bord = min(c, (p.hp - h) / 2)
    zc, plafond = (h - tf) / 2, math.inf
    if FT > 0:
        plafond = max(N * zc, min(FT * (rt + zc) + N * zc, B * (tf + bord + min(c, (h - 2 * tf) / 2)) * p.fjd * (rt + zc) - N * rt))  # à N·zc, plus aucune tige n'est tendue
    if x > tf + bord + c or N + FT <= 0:
        # compression trop forte pour la seule semelle : les tiges ne sont plus pleinement tendues
        cap = B * (tf + bord + c) * p.fjd
        FT = max(0.0, cap - N)
        x = min(x, tf + bord + c)
        if N > cap:
            z = h - tf
            return max(0.0, (2 * cap - N) * z / 2), info | {"x": x, "FT": 0.0}
    rc = h / 2 + bord - x / 2
    return FT * rt + (N + FT) * rc, info | {"FT": FT, "x": x, "rc": rc, "MRd_tableau": plafond}


def traction_des_tiges(p: PiedPoteau, s: Section, k: Coefficients, comp: float, M: float) -> float:
    """Traction totale de la file tendue sous compression `comp` (négative : soulèvement) et moment M, en N.

    Équilibre des moments autour de la file tendue, béton comprimé à fjd contre le bord de la zone d'appui. Si des tiges se trouvent hors de la semelle tendue, la valeur
    obtenue avec le centre de compression sous le milieu de la semelle (6.2.8.1 et tableau 6.7) est aussi calculée, et la plus forte des deux est retenue.
    """
    e = p.entraxe
    if comp < 0 and M <= -comp * e / 2:  # soulèvement dominant : les deux files sont tendues
        return -comp / 2 + (M / e if e else 0.0)
    if M <= 0:
        return 0.0
    c, h, tf = p.c(k), s.d.get("h") or s.d["d"], s.d.get("tf") or s.d.get("t") or 0.0
    q = min(p.bp, (s.d.get("b") or s.d["d"]) + 2 * c) * p.fjd
    rt, a = e / 2, h / 2 + min(c, (p.hp - h) / 2)
    delta = (rt + a) ** 2 - 2 * (M + comp * rt) / q
    x = rt + a - math.sqrt(delta) if delta > 0 else rt + a  # au-delà, le moment dépasse la résistance : le contrôle du moment l'indique
    T = max(0.0, q * x - comp)
    if e > h:
        zc = (h - tf) / 2
        T = max(T, (M - comp * zc) / (rt + zc))
    return T


def traction_avant_redistribution(p: PiedPoteau, s: Section, comp: float, M: float) -> float:
    """Traction de la file la plus chargée, platine souple sur un béton qui ne tire pas. Longueur de tige du tableau 6.11 (8 diamètres dans le béton), béton diffusant sur la largeur de la platine."""
    h, t = s.d.get("h") or s.d["d"], s.d.get("tf") or s.d.get("t") or 0.0
    Lb = 8.8 * p.d_tige + p.tp + 30.0
    Ec = 22000 * ((p.fck + 8) / 10) ** 0.3
    prof = min(p.bp, p.beton.h) if p.beton else p.bp
    return traction_elastique(round(comp, 1), round(M, 0), p.hp, p.bp, p.tp, h - t, p.entraxe, p.tiges / 2 * BOULONS[p.d_tige][0], Lb, Ec, prof)[0]


def pied_poteau(p: PiedPoteau, s: Section, ac: Acier, k: Coefficients, N: float, M: float = 0.0, V: float = 0.0, Mz: float = 0.0, Mt: float = 0.0) -> list[Controle]:
    """N > 0 : traction dans le poteau (convention du logiciel).

    Toute traction de tige, qu'elle vienne d'un soulèvement ou d'un moment, appelle les mêmes contrôles : acier, interaction avec l'effort tranchant et béton.
    Sans les données de la fondation, l'ancrage est rendu « non vérifié » : le pied ne peut pas être déclaré satisfaisant.
    Mz : moment dans le plan des semelles, équilibré avec N et M par `pied_biaxial`. Mt : torsion, reprise par les seules tiges, sans l'aide du frottement.
    """
    if p.tiges < 0 or p.tiges % 2:
        raise DonneesInvalides(TIGES_PAIRES.format(p.tiges))
    comp, M, V, Mz, Mt = -N, abs(M), abs(V), abs(Mz), abs(Mt)
    r = []
    val = {"fjd": (p.fjd, "MPa"), "c": (p.c(k), "mm")}
    plein = s.forme in ("I", "IPN", "PRS")
    if comp > 0:
        A = aire_appui(p, s, k)
        r.append(Controle("compression", "Compression sur la fondation", "6.2.5 et 6.2.8.2", comp / (A * p.fjd), formule="NEd / (Aeff·fjd)", valeurs={**val, "Aeff": (A / 100, "cm²"), "NEd": (comp / 1e3, "kN"), "NRd": (A * p.fjd / 1e3, "kN")}))
    flechi = M > 1e3
    if flechi:
        if not plein:
            r.append(Controle("moment", "Moment en pied", "6.2.8.3", None, motif="moment en pied de tube non programmé"))
        else:
            MRd, i = moment_pied(p, s, k, comp)
            r.append(Controle("moment", "Moment en pied sous l'effort normal", "6.2.8.3", M / MRd if MRd > 0 else math.inf, formule="Mj,Ed / Mj,Rd(NEd)",
                              valeurs={**val, "Mj,Ed": (M / 1e6, "kN.m"), "Mj,Rd": (MRd / 1e6, "kN.m"), "FT,Rd": (i.get("FT", 0) / 1e3, "kN")}))
            if i.get("MRd_tableau", math.inf) < M <= MRd:  # contrôle à part : il reste visible même si une autre combinaison donne un taux plus fort
                r.append(Controle("moment_centre", "Moment en pied, selon la place de la compression", "6.2.8.1 et tableau 6.7", M / MRd, formule="Mj,Ed / Mj,Rd", valeurs={"Mj,Rd, tableau 6.7": (i["MRd_tableau"] / 1e6, "kN.m")},
                                  partiel="le moment dépasse la résistance du tableau 6.7, qui place la compression sous le milieu de la semelle. L'exemple du JRC, suivi ici, la place au bord de la zone d'appui. Les deux sources se contredisent : à trancher par un ingénieur, ou à renforcer"))
    biaxial = Mz > 1e3
    if biaxial:
        r.append(_moments_du_pied(p, s, k, comp, M, Mz))
    # -- tiges : traction par file, puis cisaillement net du frottement
    As = BOULONS[p.d_tige][0]
    Ft = 0.9 * p.fub_tige * As / k.gamma_m2
    abc = max(0.0, 0.44 - 0.0003 * p.fyb_tige)
    Fvb = min(abc * p.fub_tige * As / k.gamma_m2, (0.6 if p.fub_tige in (400, 500, 800) else 0.5) * p.fub_tige * As / k.gamma_m2)
    n_file = p.tiges / 2
    T = traction_des_tiges(p, s, k, comp, M if flechi else 0.0)
    Tj = None
    if biaxial and p.tiges and plein:
        try:
            Tj = _tractions_biaxiales(p, s, k, comp, M, Mz)
            T = max(T, n_file * float(Tj.max()))  # la tige la plus tendue gouverne sa file
        except DonneesInvalides as e:
            r.append(Controle("repartition_elastique", "Traction des tiges avant redistribution", "EN 1992-4, 6.1", None, motif=str(e)))
    if T > 1.0:
        if not p.tiges:
            r.append(Controle("arrachement", "Soulèvement, aucune tige d'ancrage", "6.2.6.12", math.inf, formule="aucune tige d'ancrage"))
        else:
            r.append(_c("tige_traction", "Tiges tendues, file la plus chargée", "6.2.6.12 et tableau 3.4", T, n_file * Ft, "TEd / (n·Ft,Rd)", **{"Ft,Ed par tige": (T / n_file / 1e3, "kN")}))
    if N > 0 and p.tiges:
        _, i = moment_pied(p, s, k, 0.0) if plein and p.entraxe else (0, {})
        if "FT,3" in i:
            r.append(_c("arrachement", "Tiges d'ancrage tendues et platine", "6.2.6.11 et 6.2.6.12", T, min(i["FT,3"], i["FT,1-2"]), "TEd / FT,Rd, par file"))
        else:
            r.append(Controle("platine_arrachement", "Platine sous soulèvement, tiges intérieures", "6.2.6.11", None, motif="flexion de la platine non programmée pour des tiges placées entre les semelles"))
    frott = 0.2 * max(comp, 0.0)
    Vt = max(0.0, V - frott)  # part reprise par les tiges
    if Mt > 1e3 and p.tiges:  # torsion : l'effort de la tige la plus éloignée, étendu à toutes
        from .pied_biaxial import positions

        d2 = (positions(p.tiges, p.entraxe, p.ecart) ** 2).sum(1)
        torsion = p.tiges * Mt * math.sqrt(d2.max()) / d2.sum() if d2.sum() > 0 else math.inf
        Vt += torsion
        r.append(_c("torsion", "Torsion du pied : tiges cisaillées, effort tranchant compris", "6.2.2 et 3.12", Vt, p.tiges * Fvb, "(Vt,Ed + n·Mt·r/Σr²) / (n·Fvb,Rd)", torsion=(torsion / 1e3, "kN")))
    elif Mt > 1e3:
        r.append(Controle("torsion", "Torsion du pied", "6.2.2", None, motif="aucune tige pour reprendre la torsion"))
    if V > 0:
        r.append(_c("cisaillement", "Effort tranchant : frottement 0,2 et tiges", "6.2.2(6) à (8)", V, frott + p.tiges * Fvb, "VEd / (0,2·NEd + n·Fvb,Rd)", **{"part des tiges": (Vt / 1e3, "kN")}))
    if p.tiges and T > 1.0 and Vt > 1.0:
        r.append(Controle("interaction_tige", "Tiges, traction et cisaillement ensemble", "tableau 3.4", (Vt / p.tiges) / Fvb + T / n_file / (1.4 * Ft) if Fvb > 0 else math.inf, formule="Fv,Ed/Fvb,Rd + Ft,Ed/(1,4·Ft,Rd)",
                          valeurs={"Ft,Ed": (T / n_file / 1e3, "kN"), "Fv,Ed": (Vt / p.tiges / 1e3, "kN")}))
    elif p.tiges:
        r.append(Controle("interaction_tige", "Tiges, traction et cisaillement ensemble", "tableau 3.4", None, sans_objet="les tiges ne sont pas à la fois tendues et cisaillées"))
    if p.tiges:
        Te = T
        if flechi and p.entraxe:  # rupture fragile du béton : la répartition élastique compte aussi (EN 1992-4, 6.1)
            try:
                Te = max(T, traction_avant_redistribution(p, s, comp, M))
            except DonneesInvalides as e:
                r.append(Controle("repartition_elastique", "Traction des tiges avant redistribution", "EN 1992-4, 6.1", None, motif=str(e)))
        r += _ancrage(p, Te, Vt + min(V, frott) if Vt > 1.0 else 0.0, comp, M if flechi else 0.0, As, Tj)  # béton : tout l'effort tranchant, sans l'aide du frottement, que l'EN 1992-4 ne compte pas
    lg = 2 * (2 * s.d["b"] - s.d["tw"] - 2 * (s.d.get("r") or 0)) + 2 * (s.d["h"] - 2 * s.d["tf"] - 2 * (s.d.get("r") or 0)) if plein else s.c.u * 1000
    lw = 2 * (s.d["h"] - 2 * s.d["tf"] - 2 * (s.d.get("r") or 0)) if plein else 0.35 * lg  # cordons de l'âme, qui reprennent l'effort tranchant
    f = soudure_simplifiee(_faible(p.acier, ac), k)
    Wc = s.c.Wely / max(s.c.A, 1)
    q = max(0.0, N) / lg + (M / (Wc * lg) if M else 0.0) + (Mz / (s.c.Welz / max(s.c.A, 1) * lg) if biaxial else 0.0)
    r.append(Controle("soudure", "Soudure du poteau sur la platine", "4.5.3.3", math.hypot(q, V / lw) / (p.a * f), formule="Fw,Ed / (a·fvw,d), compression transmise par contact",
                      valeurs={"a": (p.a, "mm"), "fvw,d": (f, "MPa")}))
    return r + [_gorge(p.a, p.tp)]


def _dims(p: PiedPoteau, s: Section, k: Coefficients) -> tuple:
    return s.d["h"], s.d["b"], s.d["tf"], s.d["tw"], round(p.c(k), 3), p.hp, p.bp


def _moments_du_pied(p: PiedPoteau, s: Section, k: Coefficients, comp: float, M: float, Mz: float) -> Controle:
    """Pied sous N, My et Mz ensemble : inverse du multiple des deux moments que l'équilibre plastique tient encore."""
    from .pied_biaxial import multiple, positions

    nom, art = "Moments dans les deux plans sous l'effort normal", "hors EN 1993-1-8 : équilibre plastique, théorème statique, avec fjd (6.2.5) et FT,Rd (6.2.6.11)"
    if s.forme not in ("I", "IPN", "PRS"):
        return Controle("moment_biaxial", nom, art, None, motif="moment en pied programmé pour un profilé en I ou en H seulement")
    _, i = moment_pied(p, s, k, max(comp, 0.0))
    F = 2 * min(i["FT,3"], i["FT,1-2"]) / p.tiges if "FT,3" in i else 0.0  # tiges placées entre les semelles : non comptées
    a = lambda x, q: round(x / q) * q  # noqa: E731
    lam = multiple(_dims(p, s, k), tuple(map(tuple, positions(p.tiges, p.entraxe, p.ecart).tolist())), round(p.fjd, 6), round(F, 3), a(comp, 1.0), a(M, 1e2), a(Mz, 1e2))
    return Controle("moment_biaxial", nom, art, 1 / lam if lam > 0 else math.inf, partiel=PARTIEL_PIED, formule="1/λ, avec (N ; λ·My ; λ·Mz) en équilibre",
                    valeurs={"My,Ed": (M / 1e6, "kN.m"), "Mz,Ed": (Mz / 1e6, "kN.m"), "NEd": (comp / 1e3, "kN"), "λ": (lam, "-"), "FT,Rd par tige": (F / 1e3, "kN"), "fjd": (p.fjd, "MPa")})


def _tractions_biaxiales(p: PiedPoteau, s: Section, k: Coefficients, comp: float, M: float, Mz: float):
    from .pied_biaxial import positions, tractions_elastiques

    Ec = 22000 * ((p.fck + 8) / 10) ** 0.3
    return tractions_elastiques(_dims(p, s, k), positions(p.tiges, p.entraxe, p.ecart), comp, M, Mz, BOULONS[p.d_tige][0], 8.8 * p.d_tige + p.tp + 30.0, Ec, min(p.bp, p.beton.h) if p.beton else p.bp)


def _ancrage(p: PiedPoteau, T: float, Vt: float, comp: float, M: float, As: float, Tj=None) -> list[Controle]:
    """Ruptures du béton. T : traction de la file la plus chargée ; Vt : effort tranchant, sans déduire le frottement ; Tj : traction de chaque tige sous deux moments, répartition élastique."""
    tendu, cisaille = T > 1.0, Vt > 1.0
    libre = Controle("ancrage", "Ancrage des tiges dans le béton", ab.NORME, None, sans_objet="aucune tige n'est tendue sous cette combinaison")
    libre_v = Controle("ancrage_V", "Tiges cisaillées, béton", ab.NORME, None, sans_objet="le frottement sous la platine reprend tout l'effort tranchant")
    if not tendu and not cisaille:
        return [libre, libre_v]
    if p.beton is None:
        m = "profondeur d'ancrage, tête ou distances aux bords de la fondation non renseignées"
        return [Controle("ancrage", "Ancrage des tiges dans le béton", ab.NORME, None, motif=m) if tendu else libre, Controle("ancrage_V", "Tiges cisaillées, béton", ab.NORME, None, motif=m) if cisaille else libre_v]
    b, ny = p.beton, max(1, p.tiges // 2)
    toutes = ab.Groupe(2, ny, p.entraxe, p.ecart, b.cx, b.cx)
    deux = comp < 0 and M <= -comp * p.entraxe / 2  # les deux files tendues : elles partagent le cône
    tendus = []
    if tendu:
        g = toutes if deux else ab.Groupe(1, ny, 0.0, p.ecart, b.cx, b.cx + p.entraxe)
        total = -comp if deux else T
        ec = M / total if deux else 0.0
        tendus = ab.groupe_tendu(b, g, As, p.fyb_tige, p.fub_tige, total, ec, T / ny)
        if Tj is not None and Tj.sum() > 1.0:  # deux moments : groupe de toutes les tiges tendues, excentré dans les deux sens ; le plus défavorable des deux calculs est gardé
            from .pied_biaxial import positions

            P = positions(p.tiges, p.entraxe, p.ecart)
            files = {round(float(z), 1) for (_, z), t in zip(P, Tj, strict=True) if t > 1.0}
            g = toutes if len(files) > 1 else ab.Groupe(1, ny, 0.0, p.ecart, b.cx, b.cx + p.entraxe)
            St, z0 = float(Tj.sum()), 0.0 if len(files) > 1 else next(iter(files), 0.0)
            bi = ab.groupe_tendu(b, g, As, p.fyb_tige, p.fub_tige, St, abs(float((Tj * P[:, 1]).sum()) / St - z0), float(Tj.max()), abs(float((Tj * P[:, 0]).sum()) / St))
            tendus = [max((x, y), key=lambda c: -1.0 if c.taux is None else c.taux) for x, y in zip(tendus, bi, strict=True)]
    cis = [libre_v]
    if cisaille:  # la résultante des deux efforts tranchants est comparée aux deux bords, celui du plan du moment et l'autre ; le plus défavorable est gardé
        cis = ab.groupe_cisaille(b, toutes, As, p.fyb_tige, p.fub_tige, Vt)
        autre = ab.groupe_cisaille(replace(b, cx=b.cy, cy=b.cx), ab.Groupe(ny, 2, p.ecart, p.entraxe, b.cy, b.cy), As, p.fyb_tige, p.fub_tige, Vt)
        cis = [max((x, y), key=lambda c: -1.0 if c.taux is None else c.taux) for x, y in zip(cis, autre, strict=True)]
    return [*(tendus or [libre]), *cis, *(ab.interaction(tendus, cis) if tendu and cisaille else [])]


# ------------------------------------------------------------------------------------------ contrôles obligatoires et maturité des méthodes


def _x(*codes, nom, art, si=None) -> Exigence:
    return Exigence(codes, nom, art, si)


_tranche = lambda V, **_: V > 1.0  # noqa: E731
_flechi = lambda M, **_: M > 1e3  # noqa: E731
_tiges = lambda tiges, **_: tiges > 0  # noqa: E731
EXIGENCES: dict[str, tuple[Exigence, ...]] = {
    "pied": (
        _x("compression", nom="Compression sur la fondation", art="6.2.5", si=lambda N, **_: N < -1.0),
        _x("arrachement", "platine_arrachement", nom="Soulèvement", art="6.2.6.11", si=lambda N, **_: N > 1.0),
        _x("moment", nom="Moment en pied", art="6.2.8.3", si=_flechi),
        _x("moment_biaxial", nom="Moments dans les deux plans", art="6.2.8", si=lambda Mz=0.0, **_: abs(Mz) > 1e3),
        _x("torsion", nom="Torsion du pied", art="6.2.2", si=lambda Mt=0.0, **_: abs(Mt) > 1e3),
        _x("cisaillement", nom="Effort tranchant", art="6.2.2", si=_tranche),
        _x("ancrage", "ancrage_cone", nom="Ancrage des tiges dans le béton", art=ab.NORME, si=_tiges),
        _x("ancrage_V", "ancrage_bord", nom="Tiges cisaillées, béton", art=ab.NORME, si=_tiges),
        _x("interaction_tige", nom="Tiges, traction et cisaillement ensemble", art="tableau 3.4", si=_tiges),
        _x("soudure", nom="Soudure du poteau sur la platine", art="4.5.3.3")),
    "encastrement": (
        _x("moment", nom="Moment résistant", art="6.2.7.2"), _x("contrainte_poteau", nom="Contrainte longitudinale de l'âme du poteau (kwc)", art="6.2.6.2(2)"),
        _x("boulons_v", nom="Boulons au cisaillement", art="6.2.2(2)"), _x("pression", nom="Pression diamétrale", art="tableau 3.4"),
        _x("soudure_semelle", nom="Soudure de la semelle tendue", art="4.5.3.2"), _x("soudure_joint", nom="Cordons au moins aussi résistants que les autres composants", art="6.2.3(4)"), _x("soudure_ame", nom="Soudure de l'âme", art="4.5.3.3")),
    "plat_ame": tuple(_x(c, nom=n, art=a) for c, n, a in (
        ("boulons", "Boulon le plus chargé", "3.6.1"), ("pression_plat", "Pression diamétrale, plat", "tableau 3.4"), ("pression_ame", "Pression diamétrale, âme", "tableau 3.4"),
        ("plat_brut", "Plat, section brute", "6.2.6"), ("plat_net", "Plat, section nette", "6.2.6"), ("plat_bloc", "Plat, arrachement de bloc", "3.10.2"), ("plat_flexion", "Plat en flexion", "6.2.5"),
        ("ame_brute", "Âme, section brute", "6.2.6"), ("soudure", "Soudure du plat", "4.5.3.3"), ("paroi_support", "Paroi du support au droit du plat", "6.2.6 et 7.5"))),
    "platine_articulee": tuple(_x(c, nom=n, art=a) for c, n, a in (
        ("boulons", "Boulons au cisaillement", "3.6.1"), ("pression_platine", "Pression diamétrale, platine", "tableau 3.4"), ("pression_support", "Pression diamétrale, support", "tableau 3.4"),
        ("platine_bloc", "Platine, arrachement de bloc", "3.10.2"), ("ame", "Âme de la poutre", "6.2.6"), ("soudure", "Soudure de la platine", "4.5.3.3"))),
    "gousset": (
        _x("boulons", nom="Boulons au cisaillement", art="tableau 3.4"), _x("pression_barre", nom="Pression diamétrale, barre", art="tableau 3.4"),
        _x("section_nette", nom="Section nette de la barre", art="3.10.3", si=lambda N, **_: N > 1.0), _x("gousset_brut", nom="Gousset, section brute", art="6.2.3"),
        _x("gousset_net", "gousset_voilement", nom="Gousset, section nette ou voilement", art="6.2.3", si=lambda N, **_: abs(N) > 1.0), _x("soudure", nom="Soudure du gousset", art="4.5.3.3"),
        _x("paroi_support", nom="Paroi du support au droit du gousset", art="6.2.6 et 7.5", si=lambda N, **_: abs(N) > 1.0)),
    "soude": (_x("soudure", nom="Cordon le plus sollicité", art="4.5.3.3"), _x("paroi", "semelle_poteau", nom="Paroi du support", art="6.2.6 ou 7")),
    "eclisse": tuple(_x(c, nom=n, art=a) for c, n, a in (
        ("semelle_boulons", "Boulons de semelle", "tableau 3.4"), ("semelle_barre", "Semelle de la barre, section nette", "6.2.3"), ("semelle_brute", "Couvre-joint de semelle", "6.2.3"), ("semelle_bloc_couvre", "Couvre-joint de semelle, arrachement de bloc", "3.10.2"), ("semelle_bloc_barre", "Semelle de la barre, arrachement de bloc", "3.10.2"),
        ("ame_boulons", "Boulons d'âme", "tableau 3.4"), ("ame_cisaillement", "Couvre-joints d'âme", "6.2.6"), ("ame_flexion", "Couvre-joints d'âme, flexion", "6.2.1(7)"))),
    "semelle": tuple(_x(c, nom=n, art=a) for c, n, a in (
        ("boulons_traction", "Boulon le plus tendu", "tableau 3.4"), ("interaction_boulon", "Boulon, traction et cisaillement", "tableau 3.4"), ("semelle_barre", "Semelle de la barre en flexion", "6.2.4"),
        ("support_semelle", "Semelle du support en flexion", "6.2.6.4"), ("support_ame_tendue", "Âme du support tendue", "6.2.6.3"), ("ame_barre_comprimee", "Âme de la barre sous la réaction", "EN 1993-1-5, 6.2"),
        ("support_ame_comprimee", "Âme du support comprimée", "6.2.6.2"), ("contrainte_poteau", "Contrainte longitudinale de l'âme du support (kwc)", "6.2.6.2(2)"), ("pression_barre", "Pression diamétrale, barre", "tableau 3.4"),
        ("pression_support", "Pression diamétrale, support", "tableau 3.4"))),
    "noeud_tube": (
        _x("angle", "domaine", nom="Domaine de validité", art="tableau 7.8"), _x("angle", "barre", nom="Barre, largeur efficace", art="tableau 7.11"), _x("angle", "soudure", nom="Soudure", art="7.3.1(4)")),
}
EXIGENCES["continuite"] = tuple(e for e in EXIGENCES["encastrement"] if e.codes != ("contrainte_poteau",))

_SBE, _JRC8 = "Steel Buildings in Europe, partie 5", "JRC EUR 27346, chapitre 2"
declarer(Methode(Statut.CAS_REFERENCE, _SBE + ", exemple 3.4", "Plat soudé, une ou deux files, effort tranchant"), "plat_ame:*")
declarer(Methode(Statut.CAS_REFERENCE, _JRC8, "Effort tranchant seul"), "platine_articulee:*")
declarer(Methode(Statut.CAS_REFERENCE, _JRC8, "Barre tendue, une file"), "gousset:*")
declarer(Methode(Statut.CAS_REFERENCE, "Weynand et Jaspart, IPE 220 / HEB 140 ; Dlubal 001497", "Poutre et poteau en I ou H, sans raidisseur tendu"), "encastrement:*", "continuite:*")
declarer(Methode(Statut.CAS_REFERENCE, _JRC8 + " ; " + _SBE + ", exemple 6.5", "Poteau en I ou H, platine non raidie"), "pied:*")
declarer(Methode(Statut.CAS_REFERENCE, "Notes publiées CivilAxis et SkyCiv", ab.__doc__.splitlines()[2]), "pied:ancrage_acier", "pied:ancrage_cone", "pied:ancrage_extraction", "pied:ancrage_eclatement")
declarer(Methode(Statut.CAS_REFERENCE, "Steel Buildings in Europe, partie 8, exemple de résistance d'âme (IPE 500, réaction d'about)", "Charge localisée de type c)"), "semelle:ame_barre_comprimee")
_NEUFS = {"semelle": ("boulons_traction", "boulons_v", "interaction_boulon", "semelle_barre", "ame_barre_tendue", "support_semelle", "support_ame_tendue", "contrainte_poteau", "support_ame_comprimee", "pression_barre", "pression_support", "place_ecrou",
                      "pince_e1", "pince_e2", "pince_p2", "pince_max_e1", "pince_max_e2", "pince_max_p2"),
          "soude": ("tube_efficace",), "plat_ame": ("paroi_hauteur", "paroi_support", "paroi_poinconnement", "paroi_normale", "paroi_largeur", "paroi_groupe", "plat_bloc_N", "ame_bloc_N", "plat_net_N", "plat_flambement"), "encastrement": ("moment_normal", "contrainte_poteau", "moment_biaxial", "soudure_joint"), "continuite": ("moment_normal", "moment_biaxial", "soudure_joint"), "gousset": ("soudure_excentree", "gousset_pied", "paroi_support", "paroi_poinconnement", "paroi_normale", "paroi_groupe"),
          "pied": ("moment_biaxial", "torsion", "tige_traction", "interaction_tige", "cisaillement", "ancrage_acier_V", "ancrage_levier", "ancrage_bord", "ancrage_interaction_acier", "ancrage_interaction_beton")}
declarer(Methode(Statut.IMPLEMENTE), *(f"{t}:{c}" for t, cs in _NEUFS.items() for c in cs))
