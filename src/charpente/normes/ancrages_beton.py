"""Tiges d'ancrage à tête, mises en place avant le bétonnage : ruptures du béton et de l'acier selon l'EN 1992-4:2018.

Domaine : groupe rectangulaire de tiges à tête (écrou et rondelle, ou plaque), béton non armé en vue de l'ancrage, charges statiques.
Non traité, et rendu « non vérifié » : fendage sans armature limitant les fissures, armature d'ancrage, chevilles, scellement par adhérence, fatigue, séisme.
Calculs rejoués par les essais : trois notes publiées (cône, cône en élément étroit, extraction, éclatement latéral, bord en cisaillement).
Unités : N, mm, N/mm².
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from ..domaine.erreurs import DonneesInvalides
from ..domaine.qualification import Controle

NORME = "EN 1992-4:2018"
FENDAGE = "Fendage du béton"


@dataclass(frozen=True)
class Beton:
    fck: float
    hef: float  # profondeur d'ancrage efficace, du béton au-dessus de la tête
    dh: float  # diamètre d'appui de la tête (rondelle, plaque ou écrou)
    d: float  # diamètre de la tige
    cx: float  # de la file extrême au bord de la fondation, dans le plan du moment
    cy: float  # de la tige extrême au bord latéral
    h: float  # épaisseur de la fondation
    fissure: bool = True
    armature_fendage: bool = False  # armature limitant l'ouverture des fissures à 0,3 mm (7.2.1.7(2))
    gamma_mc: float = 1.5  # γc·γinst, avec γinst = 1,0 pour des tiges à tête

    def __post_init__(self):
        if min(self.fck, self.hef, self.dh, self.d, self.cx, self.cy, self.h, self.gamma_mc) <= 0:
            raise DonneesInvalides("Ancrage : fck, profondeur, tête, distances aux bords et épaisseur doivent être positifs.")
        if self.dh <= self.d:
            raise DonneesInvalides("Ancrage : le diamètre de la tête doit dépasser celui de la tige.")
        if self.hef >= self.h:
            raise DonneesInvalides("Ancrage : la fondation est moins épaisse que l'ancrage n'est profond.")
        if not 12 <= self.fck <= 90:
            raise DonneesInvalides("Ancrage : fck attendu entre 12 et 90 MPa (C12/15 à C90/105).")

    @property
    def Ah(self) -> float:
        return math.pi / 4 * (self.dh**2 - self.d**2)


@dataclass(frozen=True)
class Groupe:
    """nx tiges dans le plan du moment, ny en travers ; sx, sy : entraxes. cx1, cx2 : bords de part et d'autre, dans le plan du moment."""

    nx: int
    ny: int
    sx: float
    sy: float
    cx1: float
    cx2: float

    @property
    def n(self) -> int:
        return self.nx * self.ny


def _c(code, nom, art, E, R, formule, **v) -> Controle:
    return Controle(code, nom, f"{NORME}, {art}", E / R if R > 0 else math.inf, formule=formule, valeurs={"Ed": (E / 1e3, "kN"), "Rd": (R / 1e3, "kN"), **v})


def gamma_ms(fyk: float, fuk: float, traction: bool = True) -> float:
    """Tableau 4.1."""
    if traction:
        return max(1.4, 1.2 * fuk / fyk)
    return max(1.25, fuk / fyk) if fuk <= 800 and fyk / fuk <= 0.8 else 1.5


def cone(b: Beton, g: Groupe, excentricite: float = 0.0, travers: float = 0.0) -> tuple[float, dict[str, tuple[float, str]]]:
    """Résistance caractéristique au cône de béton NRk,c (7.2.1.4), élément étroit compris (7.2.1.4(8)). Deux excentricités : un coefficient pour chaque direction, multipliés (7.2.1.4(6))."""
    hef, bords = b.hef, (g.cx1, g.cx2, b.cy, b.cy)
    if all(c < 1.5 * hef for c in bords):  # quatre bords proches : profondeur fictive. Avec trois bords seulement, elle n'est pas employée, côté sûr
        smax = min(3 * hef, max(g.sx if g.nx > 1 else 0.0, g.sy if g.ny > 1 else 0.0))
        hef = min(hef, max(max(bords) / 1.5, smax / 3))
    ccr, scr = 1.5 * hef, 3 * hef
    lx = min(g.cx1, ccr) + (g.nx - 1) * min(g.sx, scr) + min(g.cx2, ccr)
    ly = 2 * min(b.cy, ccr) + (g.ny - 1) * min(g.sy, scr)
    N0 = (8.9 if b.fissure else 12.7) * math.sqrt(b.fck) * hef**1.5
    psi_s = min(1.0, 0.7 + 0.3 * min(bords) / ccr)
    psi_re = min(1.0, 0.5 + hef / 200)  # ferraillage de surface serré : côté sûr, il n'est pas connu
    psi_ec = min(1.0, 1 / (1 + 2 * excentricite / scr)) * min(1.0, 1 / (1 + 2 * travers / scr))
    N = N0 * lx * ly / scr**2 * psi_s * psi_re * psi_ec
    return N, {"N0Rk,c": (N0 / 1e3, "kN"), "Ac,N/A0c,N": (lx * ly / scr**2, "-"), "ψs,N": (psi_s, "-"), "ψre,N": (psi_re, "-"), "ψec,N": (psi_ec, "-"), "hef retenu": (hef, "mm")}


def eclatement(b: Beton, c1: float, c2: float, n: int, s: float) -> float:
    """Éclatement latéral NRk,cb d'une rangée de n tiges parallèle au bord, à la distance c1 (7.2.1.8). c2 : bord perpendiculaire le plus proche."""
    N0 = (8.7 if b.fissure else 12.2) * c1 * math.sqrt(b.Ah) * math.sqrt(b.fck)
    f = b.h - b.hef  # de la tête à l'autre face
    haut = min(2 * c1, b.hef) + min(2 * c1, f)
    large = 2 * min(2 * c1, c2) + (n - 1) * min(s, 4 * c1)
    if n == 1:
        large = min(2 * c1, c2) + 2 * c1
    psi_g = max(1.0, math.sqrt(n) + (1 - math.sqrt(n)) * min(s, 4 * c1) / (4 * c1)) if n > 1 else 1.0
    return N0 * large * haut / (4 * c1) ** 2 * min(1.0, 0.7 + 0.3 * c2 / (2 * c1)) * psi_g


def groupe_tendu(b: Beton, g: Groupe, As: float, fyk: float, fuk: float, N: float, excentricite: float = 0.0, par_tige: float | None = None, travers: float = 0.0) -> list[Controle]:
    """N : traction totale du groupe ; par_tige : celle de la tige la plus chargée, à défaut N partagé également. Chaque mode de rupture en traction est rendu, calculé, sans objet ou non vérifié."""
    un = N / g.n if par_tige is None else par_tige
    gs = gamma_ms(fyk, fuk)
    Nc, v = cone(b, g, excentricite, travers)
    r = [_c("ancrage_acier", "Tige tendue, rupture de l'acier", "7.2.1.3", un, As * fuk / gs, "Ed / (As·fuk/γMs)", γMs=(gs, "-")),
         _c("ancrage_cone", "Cône de béton sous les tiges tendues", "7.2.1.4", N, Nc / b.gamma_mc, "NEd / (N0Rk,c·Ac,N/A0c,N·ψ/γMc)", **v),
         _c("ancrage_extraction", "Extraction, béton sous la tête", "7.2.1.5", un, (7.5 if b.fissure else 10.5) * b.Ah * b.fck / b.gamma_mc, "Ed / (k2·Ah·fck/γMc)", Ah=(b.Ah, "mm²"))]
    c1 = min(g.cx1, g.cx2)
    if min(c1, b.cy) > 0.5 * b.hef:
        r.append(Controle("ancrage_eclatement", "Éclatement latéral du béton", f"{NORME}, 7.2.1.8", None, sans_objet="distances aux bords supérieures à 0,5·hef"))
    else:
        cas = []
        if c1 <= 0.5 * b.hef:
            cas.append((g.ny * un, eclatement(b, c1, b.cy, g.ny, g.sy)))
        if b.cy <= 0.5 * b.hef:
            cas.append((g.nx * un, eclatement(b, b.cy, c1, g.nx, g.sx)))
        E, R = max(cas, key=lambda x: x[0] / x[1])
        r.append(_c("ancrage_eclatement", "Éclatement latéral du béton", "7.2.1.8", E, R / b.gamma_mc, "Ed / (NRk,cb/γMc)"))
    if b.armature_fendage and b.fissure:
        r.append(Controle("ancrage_fendage", FENDAGE, f"{NORME}, 7.2.1.7(2)b", None, sans_objet="béton calculé fissuré, avec une armature déclarée qui limite les fissures à 0,3 mm"))
    else:
        r.append(Controle("ancrage_fendage", FENDAGE, f"{NORME}, 7.2.1.7", None, motif="aucune armature limitant les fissures à 0,3 mm n'est déclarée"))
    return r


CALAGE = 30.0  # mm : mortier de calage sous la platine, celui que la maquette et la souplesse des tiges supposent


def groupe_cisaille(b: Beton, g: Groupe, As: float, fyk: float, fuk: float, V: float) -> list[Controle]:
    """V : effort tranchant repris par toutes les tiges, dans le plan du moment, vers le bord le plus proche. Sans bras de levier, ce que 6.2.2.3 réserve à un mortier mince (d/2 au plus) et résistant ; avec le calage usuel, la valeur avec bras de levier est donnée à côté."""
    gs = gamma_ms(fyk, fuk, False)
    ds = math.sqrt(4 * As / math.pi)
    levier = 2 * 1.2 * math.pi * ds**3 / 32 * fuk / (0.5 * b.d + CALAGE) / gs  # αM = 2 : la platine ne tourne pas ; longueur a3 + e1
    r = [_c("ancrage_acier_V", "Tige cisaillée, rupture de l'acier", "7.2.2.3", V / g.n, (0.6 if fuk <= 500 else 0.5) * As * fuk / gs, "Ed / (k6·As·fuk/γMs)", γMs=(gs, "-"), **{f"VRd,s,M avec {CALAGE:g} mm de mortier": (levier / 1e3, "kN")}),
         _c("ancrage_levier", "Béton, effet de levier", "7.2.2.4", V, (1 if b.hef < 60 else 2) * cone(b, g)[0] / b.gamma_mc, "VEd / (k8·NRk,c/γMc)")]
    if levier < V / g.n <= r[0].valeurs["Rd"][0] * 1e3:  # contrôle à part : il reste visible même si une autre combinaison donne un taux plus fort
        r.append(Controle("ancrage_mortier", "Tige cisaillée dans le mortier de calage", f"{NORME}, 6.2.2.3 et 7.2.2.3.2", r[0].taux, formule="VEd par tige, au-delà de VRd,s,M", valeurs={"VEd": (V / g.n / 1e3, "kN"), "VRd,s,M": (levier / 1e3, "kN")},
                          partiel=f"l'EN 1992-4 compte un bras de levier dès que le mortier dépasse une demi-épaisseur de tige ; avec {CALAGE:g} mm, la tige ne reprend que {levier / 1e3:.0f} kN. L'EN 1993-1-8, 6.2.2(7), suivie ici, n'en compte pas. À trancher par un ingénieur, ou à éviter par une bêche"))
    c1 = min(g.cx1, g.cx2)
    if c1 > max(10 * b.hef, 60 * b.d):
        r.append(Controle("ancrage_bord", "Rupture du bord de béton", f"{NORME}, 7.2.2.5(1)", None, sans_objet="bord au-delà de max(10·hef ; 60·d)"))
        return r
    lf = min(b.hef, 12 * b.d if b.d <= 24 else max(8 * b.d, 300))
    V0 = bord_unitaire(b.fck, b.d, lf, c1, b.fissure)
    large = 2 * min(b.cy, 1.5 * c1) + (g.ny - 1) * min(g.sy, 3 * c1)
    aire = large * min(b.h, 1.5 * c1) / (4.5 * c1**2)
    psi_s, psi_h = min(1.0, 0.7 + 0.3 * b.cy / (1.5 * c1)), max(1.0, math.sqrt(1.5 * c1 / b.h))
    # jeu dans les trous : la file la plus proche du bord reprend tout, côté sûr
    r.append(_c("ancrage_bord", "Rupture du bord de béton", "7.2.2.5", V, V0 * aire * psi_s * psi_h / b.gamma_mc, "VEd / (V0Rk,c·Ac,V/A0c,V·ψ/γMc)",
                **{"V0Rk,c": (V0 / 1e3, "kN"), "c1": (c1, "mm"), "Ac,V/A0c,V": (aire, "-")}))
    return r


def bord_unitaire(fck: float, d: float, lf: float, c1: float, fissure: bool = True) -> float:
    """V0Rk,c (7.41)."""
    return (1.7 if fissure else 2.4) * d ** (0.1 * math.sqrt(lf / c1)) * lf ** (0.1 * (d / c1) ** 0.2) * math.sqrt(fck) * c1**1.5


def interaction(tendus: list[Controle], cisailles: list[Controle]) -> list[Controle]:
    """Tableau 7.3 : acier βN² + βV² ≤ 1 ; béton βN^1,5 + βV^1,5 ≤ 1, avec les plus forts taux de chaque famille."""
    acier = lambda c: c.code in ("ancrage_acier", "ancrage_acier_V")  # noqa: E731
    pire = lambda cs, f: max((c.taux for c in cs if c.taux is not None and f(c)), default=0.0)  # noqa: E731
    r = []
    for code, nom, f, e in (("ancrage_interaction_acier", "Tige, traction et cisaillement ensemble", acier, 2.0), ("ancrage_interaction_beton", "Béton, traction et cisaillement ensemble", lambda c: not acier(c), 1.5)):
        a, b = pire(tendus, f), pire(cisailles, f)
        r.append(Controle(code, nom, f"{NORME}, tableau 7.3", a**e + b**e, formule=f"βN^{e:g} + βV^{e:g}".replace(".", ","), valeurs={"βN": (a, "-"), "βV": (b, "-")}))
    return r
