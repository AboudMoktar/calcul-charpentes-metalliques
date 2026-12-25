"""Assemblages selon EN 1993-1-8:2005 : boulons, soudures, platines articulées, plats d'âme, goussets, encastrements par platine, pieds de poteau.

Unités : N, mm, N/mm². Chaque contrôle garde son article. Ce qui n'est pas programmé est rendu « non traité ».
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from ..domaine.erreurs import DonneesInvalides
from .ec3_barres import Acier, Coefficients, Controle, Section

NORME = "EN 1993-1-8:2005"
NON_TRAITE = ["fatigue et séisme", "incendie", "rigidité en rotation des assemblages", "robustesse et efforts accidentels", "soudabilité et choix de la nuance",
              "ancrage des tiges et résistance du béton armé (EN 1992)", "gousset comprimé : voilement"]
CLASSES = {"4.6": (240, 400), "4.8": (320, 400), "5.6": (300, 500), "5.8": (400, 500), "6.8": (480, 600), "8.8": (640, 800), "10.9": (900, 1000)}  # tableau 3.1
# d : (section résistante As, surplat de l'écrou) ; ISO 898-1 et ISO 4032
BOULONS = {12: (84.3, 18), 14: (115, 21), 16: (157, 24), 18: (192, 27), 20: (245, 30), 22: (303, 34), 24: (353, 36), 27: (459, 41), 30: (561, 46), 36: (817, 55)}
RAC3 = math.sqrt(3)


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
    Fv = b.Fv(k)
    r = [_c("boulons", f"Boulons au cisaillement, {n} {b.nom}", "3.6.1, tableau 3.4", V, n * Fv, "VEd / (n·Fv,Rd)", **{"Fv,Rd": (Fv / 1e3, "kN")})]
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


def plat_ame(p: PlatAme, poutre: Section, ap: Acier, k: Coefficients, V: float, N: float = 0.0) -> list[Controle]:
    """N : effort normal dans la poutre, partagé également entre les boulons et cumulé aux effets de V."""
    V, comp, N = abs(V), N < 0, abs(N)
    b, n, tw = p.boulon, p.n1 * p.n2, poutre.d["tw"]
    pos = [((j - (p.n2 - 1) / 2) * p.p2, (i - (p.n1 - 1) / 2) * p.p1) for i in range(p.n1) for j in range(p.n2)]
    I = sum(x * x + y * y for x, y in pos)  # noqa: E741
    x, y = max(abs(q[0]) for q in pos), max(abs(q[1]) for q in pos)
    ver, hor = V / n + (V * p.z * x / I if I else 0), (V * p.z * y / I if I else 0) + N / n
    if I == 0:
        raise DonneesInvalides("Un plat d'âme a besoin d'au moins deux boulons : un seul ne reprend pas l'excentricité.")
    F = math.hypot(ver, hor)
    r = [_c("boulons", f"Boulon le plus chargé, {n} {b.nom}, excentricité comprise", "3.6.1 et 3.12", F, b.Fv(k), "Fv,Ed / Fv,Rd", **{"Fver": (ver / 1e3, "kN"), "Fhor": (hor / 1e3, "kN")})]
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
    f, Ws = soudure_simplifiee(_faible(p.acier, ap), k), 2 * p.a * (p.hp - 2 * p.a) ** 2 / 6
    tau, sig = V / (2 * p.a * (p.hp - 2 * p.a)), V * p.z / Ws + N / (2 * p.a * (p.hp - 2 * p.a))
    r.append(Controle("soudure", "Soudure du plat sur le support", "4.5.3.3", math.hypot(tau, sig) / f, formule="√(τ² + σ²) / fvw,d",
                      valeurs={"τ": (tau, "MPa"), "σ": (sig, "MPa"), "fvw,d": (f, "MPa"), "a": (p.a, "mm")}))
    return r + _pinces(b, min(p.tp, tw), p.e1, p1, min(p.e2, p.e2b), p2) + [_gorge(p.a, p.tp)]


# ------------------------------------------------------------------------------------------ barre de treillis en tube carré (7.5)


def noeud_tube(barre: Section, ab: Acier, membrure: Section, am: Acier, sinus: float, n: float, k: Coefficients, N: float, a: float) -> list[Controle]:
    """Barre de treillis carrée soudée sur une membrure carrée, traitée seule comme un nœud en T ou Y (tableau 7.10, première ligne), domaine du tableau 7.8.

    sinus : de l'angle entre les axes. n : taux de contrainte élastique de la membrure, négatif si elle est comprimée. γM5 = 1,0 recommandé.
    Pour un nœud en K ou N à espacement, chaque barre est alors jugée sans l'aide de l'autre.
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


def gousset(g: Gousset, barre: Section, ab: Acier, k: Coefficients, N: float) -> list[Controle]:
    b, E, comp = g.boulon, abs(N), N < 0
    t = barre.d.get("t") or barre.d.get("tw") or min(barre.d["h"], barre.d["b"])
    nb = 2 if g.plans == 2 else 1
    p1 = g.p1 if g.n > 1 else None
    r = [_c("boulons", f"Boulons au cisaillement, {g.n} {b.nom}, {g.plans} plan(s)", "tableau 3.4", E, g.n * g.plans * b.Fv(k), "NEd / (n·plans·Fv,Rd)")]
    for nom, tt, a, e2 in (("barre", t * nb, ab, g.e2), ("gousset", g.tg, g.acier, None)):
        bout, cour = b.Fb(tt, a, k, None if comp else g.e1, p1, e2, None), b.Fb(tt, a, k, None, p1, e2, None)
        lim = g.plans * b.Fv(k)
        tot = bout + (g.n - 1) * cour if max(bout, cour) <= lim else g.n * min(bout, cour)
        r.append(_c(f"pression_{nom}", f"Pression diamétrale, {nom}", "tableau 3.4 et 3.7", E, tot, "NEd / ΣFb,Rd", **{"Fb,Rd bout": (bout / 1e3, "kN"), "Fb,Rd courant": (cour / 1e3, "kN")}))
    d0, A = b.d0, barre.c.A * nb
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
    r.append(_c("soudure", "Soudure du gousset, deux cordons", "4.5.3.3", E, 2 * g.a * leff * soudure_simplifiee(g.acier, k), "NEd / (2·a·leff·fvw,d)", a=(g.a, "mm"), leff=(leff, "mm")))
    r.append(Controle("soudure_longueur", "Longueur minimale de la soudure", "4.5.1(2)", max(30.0, 6 * g.a) / leff if leff else math.inf, formule="max(30 ; 6·a) / leff"))
    return r + _pinces(b, min(t, g.tg), g.e1, p1, g.e2, None) + [_gorge(g.a, g.tg)]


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


@dataclass
class Poteau:
    section: Section
    acier: Acier
    beta: float = 1.0  # paramètre de transformation (tableau 5.4) : 1 d'un seul côté, 0 si moments égaux et opposés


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
    limite = [comp["Semelle et âme de la poutre comprimées (6.2.6.7)"]]
    m_c = e_c = 0.0
    if poteau:
        s, ac = poteau.section, poteau.acier
        hc, bc, tfc, twc, rc = s.d["h"], s.d["b"], s.d["tf"], s.d["tw"], s.d.get("r") or 0.0
        Avc, dwc, eps = s.c.Avz, hc - 2 * (tfc + rc), math.sqrt(235 / ac.fy)
        if dwc / twc > 69 * eps:
            comp["Panneau d'âme élancé"] = 0.0
        if poteau.beta > 0:
            V = 0.9 * ac.fy * Avc / RAC3 / k.gamma_m0
            comp["Panneau d'âme du poteau cisaillé (6.2.6.1)"] = V / poteau.beta
            limite.append(V / poteau.beta)
        sp = p.tp + max(0.0, min(p.tp, u_bas - math.sqrt(2) * p.a_f))
        beff = tfb + 2 * math.sqrt(2) * p.a_f + 5 * (tfc + rc) + sp
        lam = 0.932 * math.sqrt(beff * dwc * ac.fy / (ac.E * twc**2))
        rho = 1.0 if lam <= 0.72 else (lam - 0.2) / lam**2
        Fc = _omega(poteau.beta, beff, twc, Avc) * beff * twc * ac.fy * min(1 / k.gamma_m0, rho / k.gamma_m1)
        if p.raidisseur_comprime:
            t = p.t_raidisseur
            if t < 0.7 * tfb:
                raise DonneesInvalides("Raidisseur comprimé trop mince : au moins 0,7 fois l'épaisseur de la semelle de la poutre.")
            Fc = _omega(poteau.beta, beff, twc, Avc) * beff * twc * ac.fy / k.gamma_m0 + 2 * t * min((bc - twc) / 2 - rc, 14 * eps * t) * ac.fy / k.gamma_m0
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

    def poteau_seul():
        s, ac = poteau.section, poteau.acier
        return troncon_t(2 * math.pi * m_c, 4 * m_c + 1.25 * e_c, m_c, _emin(e_c, e), s.d["tf"], ac, b, k)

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
                cp += math.pi * mm + x
                if cote == "platine" and i == interieures[0]:
                    m2 = rangs[i] - p.u_haut - tfb - 0.8 * math.sqrt(2) * p.a_f
                    nc += 0.5 * x + max(alpha_raidi(mm, m2, ee) * mm, 4 * mm + 1.25 * ee) - (2 * mm + 0.625 * ee)
                else:
                    nc += 2 * mm + 0.625 * ee + 0.5 * x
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
            tc = poteau_seul()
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


def verifier_encastrement(p: PlatineEncastrement, poutre: Section, ap: Acier, poteau: Poteau | None, k: Coefficients, M: float, V: float, N: float) -> list[Controle]:
    """M > 0 : semelle supérieure tendue. Pour M < 0, la platine est lue à l'envers."""
    q = p
    if M < 0:
        q = PlatineEncastrement(p.bp, p.hp, p.tp, p.hp - p.u_haut - poutre.d["h"], [p.hp - y for y in p.rangees], p.w, p.boulon, p.a_f, p.a_w, p.acier, p.raidisseur_comprime, p.t_raidisseur)
    r = encastrement(q, poutre, ap, poteau, k)
    M, V, b = abs(M), abs(V), p.boulon
    Npl = poutre.c.A * ap.fy / k.gamma_m0
    cs = [Controle("moment", f"Moment résistant, semelle {'supérieure' if q is p else 'inférieure'} tendue", "6.2.7.2", M / r.MRd if r.MRd else math.inf, formule="Mj,Ed / Mj,Rd",
                   valeurs={"Mj,Ed": (M / 1e6, "kN.m"), "Mj,Rd": (r.MRd / 1e6, "kN.m"), **{f"Ft{i + 1},Rd (z = {z:.0f} mm)": (f / 1e3, "kN") for i, (f, z) in enumerate(zip(r.FRd, r.z, strict=True))}},
                   motif="Composant dominant : " + r.dominant)]
    if abs(N) > 0.05 * Npl:  # formule (6.24) ; Nj,Rd : l'assemblage sans moment, composants des deux semelles travaillant ensemble
        if N < 0:
            NR = 2 * min(v for c, v in r.composants.items() if "panneau" not in c.lower())
        else:
            autre = encastrement(PlatineEncastrement(q.bp, q.hp, q.tp, q.hp - q.u_haut - poutre.d["h"], [q.hp - y for y in q.rangees], q.w, q.boulon, q.a_f, q.a_w, q.acier, q.raidisseur_comprime, q.t_raidisseur), poutre, ap, poteau, k)
            moitie = (poutre.d["h"] - poutre.d["tf"]) / 2
            NR = 2 * min(sum(f for f, z in zip(x.FRd, x.z, strict=True) if z > moitie) for x in (r, autre))
        NR = min(NR, Npl)
        cs.append(Controle("moment_normal", "Moment et effort normal supérieur à 5 % de Npl,Rd", "6.2.7.1(3), formule (6.24)", (M / r.MRd if r.MRd else math.inf) + (abs(N) / NR if NR > 0 else math.inf),
                           formule="Mj,Ed/Mj,Rd + Nj,Ed/Nj,Rd", valeurs={"NEd": (N / 1e3, "kN"), "5 % Npl,Rd": (0.05 * Npl / 1e3, "kN"), "Nj,Rd": (NR / 1e3, "kN")}))
    nt = 2 * len(r.FRd)
    ntot = 2 * len(p.rangees)
    Fv = b.Fv(k)
    cs.append(_c("boulons_v", f"Boulons au cisaillement, {ntot} {b.nom}", "6.2.2(2)", V, Fv * ((ntot - nt) + nt * 0.4 / 1.4), "VEd / (nc·Fv,Rd + nt·Fv,Rd·0,4/1,4)"))
    e = (p.bp - p.w) / 2
    rangs = sorted(p.rangees)
    pas = min((y2 - y1 for y1, y2 in zip(rangs, rangs[1:], strict=False)), default=None)
    ep, asup = (min(p.tp, poteau.section.d["tf"]), poteau.acier) if poteau else (p.tp, p.acier)
    cs.append(_c("pression", "Pression diamétrale", "tableau 3.4", V, ntot * min(b.Fb(p.tp, p.acier, k, rangs[0], pas, e, p.w), b.Fb(ep, asup, k, None, pas, e, p.w)), "VEd / (n·Fb,Rd)"))
    # soudures : semelle tendue par la méthode directionnelle, âme par la méthode simplifiée
    af = _faible(p.acier, ap)
    Ff = min(sum(r.FRd) * M / r.MRd if r.MRd else 0.0, poutre.d["b"] * poutre.d["tf"] * ap.fy / k.gamma_m0)
    lg = 2 * poutre.d["b"] - poutre.d["tw"] - 2 * (poutre.d.get("r") or 0)
    s = math.sqrt(2) * Ff / (p.a_f * lg)
    lim = af.fu / (beta_w(af) * k.gamma_m2)
    cs.append(Controle("soudure_semelle", "Soudure de la semelle tendue", "4.5.3.2", s / lim, formule="√(σ⊥² + 3·τ⊥²) / (fu/(βw·γM2))", valeurs={"Ff": (Ff / 1e3, "kN"), "contrainte": (s, "MPa"), "a": (p.a_f, "mm")}))
    hw = poutre.d["h"] - 2 * (poutre.d["tf"] + (poutre.d.get("r") or 0))
    cs.append(_c("soudure_ame", "Soudure de l'âme", "4.5.3.3", V, 2 * p.a_w * hw * soudure_simplifiee(af, k), "VEd / (2·a·hw·fvw,d)", a=(p.a_w, "mm")))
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


def soude(s: Section, ab: Acier, af: float, aw: float, support: Section | None, asup: Acier | None, face: str, k: Coefficients, N: float, V: float, M: float, beta: float = 1.0) -> list[Controle]:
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
    if support is None or face != "aile" or support.forme not in ("I", "IPN", "PRS") or s.forme not in ("I", "IPN", "PRS"):
        if F > 0.02 * Npl or (support is None and F > 0):
            r.append(Controle("paroi", "Paroi du support sous l'effort de la barre", "6.2.6 ou 7", None, motif="résistance locale de cette paroi non programmée (seules les semelles de poteau en I ou H qui reçoivent une poutre en I ou H le sont)"))
        return r
    if F <= 0.02 * Npl:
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
    r.append(_c("ame_tendue", "Âme du support tendue", "6.2.6.3", F, base / k.gamma_m0, "Ff,Ed / (ω·beff·twc·fy/γM0)", beff=(b_ame, "mm")))
    r.append(_c("ame_comprimee", "Âme du support comprimée", "6.2.6.2", F, base * min(1 / k.gamma_m0, rho / k.gamma_m1), "Ff,Ed / (ω·ρ·beff·twc·fy/γM)", **{"ρ": (rho, "-")}))
    if beta > 0 and abs(M) > 0:
        if dwc / d["tw"] > 69 * eps:
            r.append(Controle("panneau", "Panneau d'âme du support cisaillé", "6.2.6.1", None, motif="âme trop élancée pour la formule (6.7)"))
        else:
            r.append(_c("panneau", "Panneau d'âme du support cisaillé", "6.2.6.1", beta * abs(M) / (c["h"] - tfb), 0.9 * asup.fy * Avc / RAC3 / k.gamma_m0, "β·MEd/z / Vwp,Rd"))
    return r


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
    r = [_c("semelle_boulons", f"Semelles, {g.ns} {b.nom} au cisaillement", "tableau 3.4", Fs, g.ns * b.Fv(k), "Ff,Ed / (n·Fv,Rd)", **{"Ff": (Fs / 1e3, "kN")})]
    for nom, t, a, e2 in (("couvre-joint", g.ts, g.acier, e2p), ("semelle", d["tf"], ab, e2s)):
        bout, cour = b.Fb(t, a, k, g.e1, p1, e2, g.ws), b.Fb(t, a, k, None, p1, e2, g.ws)
        tot = 2 * bout + (g.ns - 2) * cour if max(bout, cour) <= b.Fv(k) else g.ns * min(bout, cour)
        r.append(_c(f"semelle_pression_{nom.split('-')[0]}", f"Semelles, pression diamétrale, {nom}", "tableau 3.4 et 3.7", Fs, tot, "Ff,Ed / ΣFb,Rd"))
    r.append(_c("semelle_brute", "Couvre-joint de semelle, section brute", "EN 1993-1-1, 6.2.3", Fs, g.bs * g.ts * g.acier.fy / k.gamma_m0, "Ff,Ed / (A·fy/γM0)"))
    r.append(_c("semelle_nette", "Couvre-joint de semelle, section nette", "EN 1993-1-1, 6.2.3", Fs, 0.9 * (g.bs - 2 * d0) * g.ts * g.acier.fu / k.gamma_m2, "Ff,Ed / (0,9·Anet·fu/γM2)"))
    r.append(_c("semelle_barre", "Semelle de la barre, section nette", "EN 1993-1-1, 6.2.3", Fs, min(As * ab.fy / k.gamma_m0, 0.9 * (As - 2 * d0 * d["tf"]) * ab.fu / k.gamma_m2), "Ff,Ed / min(A·fy/γM0 ; 0,9·Anet·fu/γM2)"))
    if p1:
        r.append(Controle("semelle_flambement", "Couvre-joint comprimé entre boulons", "tableau 3.3, note 2", (g.ps / g.ts) / (9 * math.sqrt(235 / g.acier.fy)), formule="(p1/t) / 9ε", valeurs={"p1": (g.ps, "mm")}))
    # âme : boulons en deux plans, effort tranchant excentré depuis le milieu du joint
    e = g.jeu / 2 + g.e1
    I = g.pa**2 * g.na * (g.na**2 - 1) / 12  # noqa: E741 — Σ z²
    zmax = (g.na - 1) * g.pa / 2
    H, Ve = abs(V) * e * zmax / I + Na / g.na, abs(V) / g.na
    F = math.hypot(H, Ve)
    r.append(_c("ame_boulons", f"Âme, boulon le plus chargé, {g.na} {b.nom}, deux plans", "tableau 3.4", F, 2 * b.Fv(k), "FEd / (2·Fv,Rd)", **{"Fver": (Ve / 1e3, "kN"), "Fhor": (H / 1e3, "kN"), "e": (e, "mm")}))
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
    """Moment résistant sous N (compression positive), tiges d'un côté tendues. Hauteur comprimée tirée de l'équilibre, au droit de la semelle."""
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
    if x > tf + bord + c or N + FT <= 0:
        # compression trop forte pour la seule semelle : les tiges ne sont plus pleinement tendues
        cap = B * (tf + bord + c) * p.fjd
        FT = max(0.0, cap - N)
        x = min(x, tf + bord + c)
        if N > cap:
            z = h - tf
            return max(0.0, (2 * cap - N) * z / 2), info | {"x": x, "FT": 0.0}
    rc = h / 2 + bord - x / 2
    return FT * rt + (N + FT) * rc, info | {"FT": FT, "x": x, "rc": rc}


def pied_poteau(p: PiedPoteau, s: Section, ac: Acier, k: Coefficients, N: float, M: float = 0.0, V: float = 0.0) -> list[Controle]:
    """N > 0 : traction dans le poteau (convention du logiciel)."""
    comp, M, V = -N, abs(M), abs(V)
    r = []
    val = {"fjd": (p.fjd, "MPa"), "c": (p.c(k), "mm")}
    if comp > 0:
        A = aire_appui(p, s, k)
        r.append(Controle("compression", "Compression sur la fondation", "6.2.5 et 6.2.8.2", comp / (A * p.fjd), formule="NEd / (Aeff·fjd)", valeurs={**val, "Aeff": (A / 100, "cm²"), "NEd": (comp / 1e3, "kN"), "NRd": (A * p.fjd / 1e3, "kN")}))
    if M > 1e3:
        if s.forme not in ("I", "IPN", "PRS"):
            r.append(Controle("moment", "Moment en pied", "6.2.8.3", None, motif="moment en pied de tube non programmé"))
        else:
            MRd, i = moment_pied(p, s, k, comp)
            r.append(Controle("moment", "Moment en pied sous l'effort normal", "6.2.8.3", M / MRd if MRd > 0 else math.inf, formule="Mj,Ed / Mj,Rd(NEd)",
                              valeurs={**val, "Mj,Ed": (M / 1e6, "kN.m"), "Mj,Rd": (MRd / 1e6, "kN.m"), "FT,Rd": (i.get("FT", 0) / 1e3, "kN")}))
    if N > 0:
        As = BOULONS[p.d_tige][0]
        if not p.tiges:
            r.append(Controle("arrachement", "Soulèvement", "6.2.6.12", math.inf, formule="aucune tige d'ancrage"))
        else:
            _, i = moment_pied(p, s, k, 0.0) if s.forme in ("I", "IPN", "PRS") and p.entraxe else (0, {})
            T = 2 * min(i.get("FT,3", math.inf), i.get("FT,1-2", math.inf)) if "FT,3" in i else None
            r.append(_c("arrachement", "Tiges d'ancrage tendues et platine", "6.2.6.11 et 6.2.6.12", N, T, "NEd / ΣFT,Rd") if T is not None else
                     Controle("arrachement", "Soulèvement, tiges entre les semelles", "6.2.6.11", N / (p.tiges * 0.9 * p.fub_tige * As / k.gamma_m2), formule="NEd / (n·Ft,Rd)",
                              motif="flexion de la platine non vérifiée pour des tiges placées entre les semelles"))
            if T is None:
                r.append(Controle("platine_arrachement", "Platine sous soulèvement, tiges intérieures", "6.2.6.11", None, motif="non programmé"))
        r.append(Controle("ancrage", "Ancrage des tiges dans le béton", "EN 1992", None, motif="à justifier par ailleurs"))
    if V > 0:
        As = BOULONS[p.d_tige][0]
        ab = max(0.0, 0.44 - 0.0003 * p.fyb_tige)
        F1 = (0.6 if p.fub_tige in (400, 500, 800) else 0.5) * p.fub_tige * As / k.gamma_m2
        Fv = 0.2 * max(comp, 0) + p.tiges * min(ab * p.fub_tige * As / k.gamma_m2, F1)
        r.append(_c("cisaillement", "Effort tranchant : frottement 0,2 et tiges", "6.2.2(6) à (8)", V, Fv, "VEd / (0,2·NEd + n·Fvb,Rd)"))
    lg = 2 * (2 * s.d["b"] - s.d["tw"] - 2 * (s.d.get("r") or 0)) + 2 * (s.d["h"] - 2 * s.d["tf"] - 2 * (s.d.get("r") or 0)) if s.forme in ("I", "IPN", "PRS") else s.c.u * 1000
    f = soudure_simplifiee(_faible(p.acier, ac), k)
    Wc = s.c.Wely / max(s.c.A, 1)
    q = max(0.0, N) / lg + M / (Wc * lg) if M else max(0.0, N) / lg
    r.append(Controle("soudure", "Soudure du poteau sur la platine", "4.5.3.3", math.hypot(q, V / (0.35 * lg)) / (p.a * f), formule="Fw,Ed / (a·fvw,d), compression transmise par contact",
                      valeurs={"a": (p.a, "mm"), "fvw,d": (f, "MPa")}))
    return r + [_gorge(p.a, p.tp)]
