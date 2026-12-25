"""Neige et vent selon EN 1991-1-3:2003 et EN 1991-1-4:2005, valeurs RECOMMANDÉES des normes européennes.

La charge de neige au sol sk et la vitesse de référence vb viennent des cartes nationales : elles sont toujours saisies, jamais proposées. Une annexe
nationale peut remplacer toutes les valeurs de ce module. Pressions en kN/m² ; positives vers la surface.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from ..domaine.erreurs import DonneesInvalides

NORME_NEIGE, NORME_VENT = "EN 1991-1-3:2003", "EN 1991-1-4:2005"
TERRAINS = {  # tableau 4.1 : z0, zmin (m)
    "0 : mer ou côte exposée": (0.003, 1.0), "I : lac, zone plate sans obstacle": (0.01, 1.0), "II : herbe, obstacles isolés": (0.05, 2.0),
    "III : banlieue, village, forêt": (0.3, 5.0), "IV : ville, bâtiments de plus de 15 m": (1.0, 10.0),
}
# tableau 7.1, murs : h/d → cpe,10 des zones A à E
MURS = {0.25: (-1.2, -0.8, -0.5, 0.7, -0.3), 1.0: (-1.2, -0.8, -0.5, 0.8, -0.5), 5.0: (-1.2, -0.8, -0.5, 0.8, -0.7)}
# tableau 7.4a, deux versants, vent perpendiculaire au faîtage : pente → (jeu négatif, jeu positif) des zones F G H I J, cpe,10
VERSANTS_0 = {5: ((-1.7, -1.2, -0.6, -0.6, -0.6), (0.0, 0.0, 0.0, -0.6, 0.2)), 15: ((-0.9, -0.8, -0.3, -0.4, -1.0), (0.2, 0.2, 0.2, 0.0, 0.0)),
              30: ((-0.5, -0.5, -0.2, -0.4, -0.5), (0.7, 0.7, 0.4, 0.0, 0.0)), 45: ((0.0, 0.0, 0.0, -0.2, -0.3), (0.7, 0.7, 0.6, 0.0, 0.0))}
# tableau 7.4b, vent parallèle au faîtage : F G H I
VERSANTS_90 = {5: (-1.6, -1.3, -0.7, -0.6), 15: (-1.3, -1.3, -0.6, -0.5), 30: (-1.1, -1.4, -0.8, -0.5), 45: (-1.1, -1.4, -0.9, -0.5)}
# tableau 7.3a, un versant : pente → F G H, vent sur l'égout bas (jeu négatif, jeu positif), puis sur l'égout haut
MONO_0 = {5: ((-1.7, -1.2, -0.6), (0.0, 0.0, 0.0)), 15: ((-0.9, -0.8, -0.3), (0.2, 0.2, 0.2)), 30: ((-0.5, -0.5, -0.2), (0.7, 0.7, 0.4)), 45: ((0.0, 0.0, 0.0), (0.7, 0.7, 0.6))}
MONO_180 = {5: (-2.3, -1.3, -0.8), 15: (-2.5, -1.3, -0.9), 30: (-1.1, -0.8, -0.8), 45: (-0.6, -0.5, -0.7)}
# tableau 7.3b, vent parallèle à l'égout : F haut, F bas, G, H, I
MONO_90 = {5: (-2.1, -2.1, -1.8, -0.6, -0.5), 15: (-2.4, -1.6, -1.9, -0.8, -0.7), 30: (-2.1, -1.3, -1.5, -1.0, -0.8), 45: (-1.5, -1.3, -1.4, -1.0, -0.9)}
TERRASSE = ((-1.8, -1.2, -0.7, -0.2), (-1.8, -1.2, -0.7, 0.2))  # tableau 7.2, arêtes vives


@dataclass(frozen=True)
class PressionVent:
    qp: float  # kN/m²
    qb: float
    vm: float
    Iv: float
    cr: float
    z: float


def pression(vb: float, terrain: str, z: float, rho: float = 1.25, c0: float = 1.0, kl: float = 1.0) -> PressionVent:
    """Pression dynamique de pointe qp(z), (4.3) à (4.8)."""
    if terrain not in TERRAINS:
        raise DonneesInvalides("Catégorie de terrain inconnue.")
    if not vb or not 5 <= vb <= 80:
        raise DonneesInvalides("Vitesse de référence du vent attendue entre 5 et 80 m/s.")
    if not 0 < z <= 200:
        raise DonneesInvalides("La hauteur doit être comprise entre 0 et 200 m.")
    if min(rho, c0, kl) <= 0:
        raise DonneesInvalides("ρ, c0 et kl doivent être positifs.")
    z0, zmin = TERRAINS[terrain]
    x = math.log(max(z, zmin) / z0)
    cr = 0.19 * (z0 / 0.05) ** 0.07 * x
    vm, Iv = cr * c0 * vb, kl / (c0 * x)
    return PressionVent((1 + 7 * Iv) * 0.5 * rho * vm**2 / 1000, 0.5 * rho * vb**2 / 1000, vm, Iv, cr, max(z, zmin))


def _entre(t: dict, x: float, f=lambda v: v):
    """Interpolation linéaire, bornée aux extrémités du tableau."""
    k = sorted(t)
    if x <= k[0]:
        return tuple(f(t[k[0]]))
    if x >= k[-1]:
        return tuple(f(t[k[-1]]))
    a, b = next((p, q) for p, q in zip(k, k[1:], strict=False) if p <= x <= q)
    u = (x - a) / (b - a)
    return tuple(round(p + (q - p) * u, 9) for p, q in zip(f(t[a]), f(t[b]), strict=True))


def murs(h: float, d: float) -> dict[str, float]:
    if h / d > 5:
        raise DonneesInvalides("Bâtiment trop élancé (h/d > 5) pour le tableau 7.1.")
    return dict(zip("ABCDE", _entre(MURS, h / d), strict=True))


def versants_0(pente: float) -> list[dict[str, float]]:
    """Jeux de cpe,10 à étudier, vent perpendiculaire au faîtage. Versant au vent et versant sous le vent se combinent : aucun mélange de signes sur une même face (note 1)."""
    if not 0 <= pente <= 45:
        raise DonneesInvalides("Toiture prévue pour des pentes de 0 à 45 degrés.")
    if pente < 5:
        return [dict(zip("FGHI", j, strict=True)) for j in TERRASSE]
    n, p = (_entre(VERSANTS_0, pente, lambda v, k=k: v[k]) for k in (0, 1))
    r = []
    for av in (n, p):
        for so in (n, p):
            x = dict(zip("FGHIJ", (*av[:3], *so[3:]), strict=True))
            if x not in r:
                r.append(x)
    return r


def versants_90(pente: float) -> list[dict[str, float]]:
    if pente < 5:
        return versants_0(pente)
    return [dict(zip("FGHI", _entre(VERSANTS_90, pente), strict=True))]


def mono_0(pente: float) -> list[dict[str, float]]:
    """Un versant, vent sur l'égout bas."""
    r = []
    for k in (0, 1):
        x = dict(zip("FGH", _entre(MONO_0, pente, lambda v, k=k: v[k]), strict=True))
        if x not in r:
            r.append(x)
    return r


def mono_180(pente: float) -> list[dict[str, float]]:
    return [dict(zip("FGH", _entre(MONO_180, pente), strict=True))]


def mono_90(pente: float) -> list[dict[str, float]]:
    return [dict(zip(("Fh", "Fb", "G", "H", "I"), _entre(MONO_90, pente), strict=True))]


def cpi_dominante(cpe: float, rapport: float) -> float:
    """Pression intérieure quand une face porte l'essentiel des ouvertures (7.2.9(5)). rapport : aire de ses ouvertures sur celle des autres faces."""
    if rapport < 2:
        raise DonneesInvalides("Une face est dominante si l'aire de ses ouvertures vaut au moins deux fois celle des autres faces (7.2.9(4)).")
    return (0.75 + 0.15 * min(1.0, rapport - 2)) * cpe


def mu2(pente: float) -> float:
    """Tableau 5.2 : noue entre deux versants, pente moyenne."""
    if not 0 <= pente < 90:
        raise DonneesInvalides("Pente de toiture impossible.")
    return 0.8 + 0.8 * pente / 30 if pente <= 30 else 1.6


def mu1(pente: float, retenue: bool = False) -> float:
    """Tableau 5.2. `retenue` : barres à neige ou acrotère qui empêchent le glissement, μ1 ≥ 0,8 (5.3.3(2))."""
    if not 0 <= pente < 90:
        raise DonneesInvalides("Pente de toiture impossible.")
    return 0.8 if pente <= 30 or retenue else max(0.0, 0.8 * (60 - pente) / 30)


def neige(sk: float, pente: float, ce: float = 1.0, ct: float = 1.0, retenue: bool = False) -> float:
    """Charge de neige sur la toiture, par m² horizontal (5.1)."""
    if not sk or sk <= 0 or ce <= 0 or ct <= 0:
        raise DonneesInvalides("sk, Ce et Ct doivent être positifs.")
    return mu1(pente, retenue) * ce * ct * sk
