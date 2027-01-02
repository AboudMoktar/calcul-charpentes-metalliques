"""Vérification des barres en acier selon EN 1993-1-1:2005 (chapitres 5.5, 6.2, 6.3 et annexe B).

Unités internes : N, mm, N/mm². N > 0 en traction. Chaque contrôle garde son article, sa formule et ses valeurs.
Tout ce qui sort du domaine programmé est rendu « non traité », jamais « satisfait ».
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass, field, replace

import numpy as np

from ..domaine.erreurs import DonneesInvalides
from ..domaine.qualification import Controle, Exigence, Methode, Statut, completer, declarer, etat_global, garder_le_pire, ordonner
from ..sections.geometrie import FORMES, Caracteristiques, calculer
from . import torsion as to
from .deversement import Conditions, facteur_critique

NORME = "EN 1993-1-1:2005"
NON_TRAITE = ["effets du second ordre et imperfections (5.2 et 5.3), sauf analyse dédiée", "assemblages", "fatigue", "incendie", "rupture fragile et choix de la nuance",
              "charges concentrées sur l'âme"]
IMPERFECTION = {"a0": 0.13, "a": 0.21, "b": 0.34, "c": 0.49, "d": 0.76}  # tableau 6.1
IMPERFECTION_LT = {"a": 0.21, "b": 0.34, "c": 0.49, "d": 0.76}  # tableau 6.3


# Contrôles qu'une barre sollicitée doit avoir reçus. Seuils : 0,2 % de la résistance élastique, en dessous le calcul néglige l'effort.
_CLASSE4 = "classe4"
EXIGENCES = (
    Exigence(("traction", _CLASSE4), "Traction", "6.2.3", lambda N_max, Npl, **_: N_max > 2e-3 * Npl),
    Exigence(("compression", _CLASSE4), "Compression", "6.2.4", lambda N_min, Npl, **_: N_min < -2e-3 * Npl),
    Exigence(("flambement_z", "flambement", _CLASSE4), "Flambement", "6.3.1", lambda N_min, Npl, **_: N_min < -2e-3 * Npl),
    Exigence(("flexion_y", "elastique", _CLASSE4), "Flexion My", "6.2.5", lambda My, Wy, **_: My > 2e-3 * Wy),
    Exigence(("flexion_z", "elastique", _CLASSE4), "Flexion Mz", "6.2.5", lambda Mz, Wz, **_: Mz > 2e-3 * Wz),
    Exigence(("tranchant_z",), "Effort tranchant Vz", "6.2.6", lambda Vz, Npl, **_: Vz > 2e-3 * Npl),
    Exigence(("deversement", "deversement_z", _CLASSE4), "Déversement", "6.3.2", lambda deverse, **_: deverse),
    Exigence(("torsion_gauchissement", _CLASSE4), "Torsion d'une section ouverte", "6.2.7", lambda Mt, Mt_ouverte, **_: Mt > SEUIL_TORSION * Mt_ouverte),
)

FLEXION_PARASITE = 0.01  # part du moment élastique en deçà de laquelle la flexion d'une cornière, ou le déversement, est négligé
SEUIL_TORSION = 0.02  # part de la résistance en deçà de laquelle la torsion d'une section ouverte est négligée, cisaillement uniforme et contrainte de gauchissement chacun

TORSION_FAIBLE = 0.05  # bimoment rapporté à sa résistance élastique

_JRC = "JRC, exemples 3 à 7 ; SOFiSTiK, cas 29 ; ECCS n° 119, exemple 5 ; ENV 1993-1-1, annexe F"
declarer(Methode(Statut.CAS_REFERENCE, _JRC, "Sections en I, H et tubes de classes 1 à 3, barres à section constante"), "barre:*")
declarer(Methode(Statut.CAS_REFERENCE, "Flèches des solutions analytiques de poutres"), "barre:fleche_y", "barre:fleche_z", "barre_hors_reference:fleche_y", "barre_hors_reference:fleche_z")
declarer(Methode(Statut.IMPLEMENTE), "barre:torsion", "barre:elastique", "barre:torsion_gauchissement", "barre:deversement_torsion", "barre:maintien", "barre:traction_nette")


@dataclass
class Acier:
    nom: str
    fy: float
    fu: float
    E: float = 210000.0
    G: float = 210000.0 / 2.6


@dataclass
class Coefficients:
    """Coefficients partiels et options relevant de l'annexe nationale. Valeurs recommandées de l'EN 1993-1-1, à confirmer dans le projet."""

    gamma_m0: float = 1.0
    gamma_m1: float = 1.0
    gamma_m2: float = 1.25
    origine: str = "Valeurs recommandées de l'EN 1993-1-1, 6.1(1). À confirmer avec l'annexe nationale applicable."
    courbes_lt: str = "generale"  # generale (6.3.2.2) | laminee (6.3.2.3)
    lambda_lt0: float = 0.4
    beta: float = 0.75
    facteur_f: bool = False  # 6.3.2.3(2), avec kc = 1/√C1


@dataclass
class Section:
    nom: str
    forme: str
    d: dict[str, float]
    c: Caracteristiques
    fabrication: str = "lamine"  # lamine | soude | forme_a_froid | "" (tube de fabrication inconnue : courbe des tubes formés à froid)

    @classmethod
    def creer(cls, nom: str, forme: str, d: dict[str, float], fabrication: str | None = None) -> Section:
        return cls(nom, forme, d, calculer(forme, d), ("soude" if forme == "PRS" else "lamine") if fabrication is None else fabrication)

    @property
    def t_max(self) -> float:
        return max(self.d.get(k) or 0 for k in ("tf", "tw", "t", "tf2")) or min(self.d.get("h", 1e9), self.d.get("b", 1e9), self.d.get("d", 1e9))

    @property
    def ouverte(self) -> bool:
        return self.forme in ("I", "IPN", "U", "UPN", "PRS", "L")

    @property
    def deversable(self) -> bool:
        """Sensible au déversement (6.3.2.1) : sections ouvertes, et pleines plus hautes que larges. Les tubes n'y sont pas sensibles."""
        return self.ouverte or self.forme == "PLAT"

    @property
    def bisymetrique(self) -> bool:
        return self.forme in ("I", "IPN", "RHS", "CHS", "ROND", "PLAT") or (
            self.forme == "PRS" and (self.d.get("b2") or self.d["b"]) == self.d["b"] and (self.d.get("tf2") or self.d["tf"]) == self.d["tf"])

    @property
    def dissymetrie(self) -> tuple[float, float]:
        """(hauteur du centre de cisaillement depuis le bas, zj), mm, pour un profilé reconstitué à semelles inégales. zj = zs - ½ ∫ (y² + z²)·z dA / Iy, compté depuis le centre de gravité (ENV 1993-1-1, F.1.1) : positif si la semelle du haut est la plus grande."""
        d = self.d
        h, b1, t1, b2, t2 = d["h"], d["b"], d["tf"], d.get("b2") or d["b"], d.get("tf2") or d["tf"]
        i1, i2 = t1 * b1**3 / 12, t2 * b2**3 / 12
        zc = t2 / 2 + (h - (t1 + t2) / 2) * i1 / (i1 + i2)
        zg = self.c.zs
        cube = sum(b * (hi**4 - lo**4) / 4 + b**3 / 12 * (hi**2 - lo**2) / 2 for b, lo, hi in ((b1, h - t1 - zg, h - zg), (d["tw"], t2 - zg, h - t1 - zg), (b2, -zg, t2 - zg)))
        return zc, zc - zg - cube / (2 * self.c.Iy)


@dataclass
class Efforts:
    """Efforts simultanés le long de la barre, pour une combinaison. x en mm, efforts en N et N.mm."""

    source: str
    x: np.ndarray
    N: np.ndarray
    Vy: np.ndarray
    Vz: np.ndarray
    Mt: np.ndarray
    My: np.ndarray
    Mz: np.ndarray


@dataclass
class Parametres:
    """Données de stabilité de la barre. Longueurs en mm."""

    L: float
    Lcr_y: float
    Lcr_z: float
    Lcr_T: float | None = None
    deplacable_y: bool = False  # nœuds déplaçables dans le plan de flexion y (mode à nœuds déplaçables : Cmy = 0,9)
    deplacable_z: bool = False
    deversement: Conditions | None = field(default_factory=Conditions)  # None : déversement empêché sur toute la longueur
    zg: float = 0.0  # hauteur d'application des charges au-dessus du centre de cisaillement
    aire_nette: float | None = None  # mm², au droit des trous les plus défavorables
    flexion_negligee: str = ""  # justification, pour une barre de treillis
    boulons_aile: int = 0  # cornière attachée par une aile : boulons en file à chacun de ses deux bouts, le plus petit des deux nombres ; 0 : non défini
    maintien: str = "inconnu"  # cornière : rotation des bouts empêchée par les pièces d'appui et les attaches ; « inconnu », « etabli » ou « insuffisant »
    origine_maintien: str = ""
    entre_barres: bool = False  # les deux bouts arrivent sur d'autres barres, comme une barre de treillis entre ses membrures
    ligne_charge: float | None = 0.0  # mm : distance horizontale du centre de cisaillement à la ligne d'action des charges transversales. None : inconnue, et la torsion qu'elles créent reste non vérifiée
    poids_torsion: float = 0.0  # N.mm/mm : couple du poids propre, appliqué au centre de gravité, autour du centre de cisaillement
    par_combinaison: dict[str, tuple[float, float, bool, bool]] = field(default_factory=dict)  # combinaison → Lcr,y, Lcr,z, nœuds déplaçables y et z, quand le mode d'ensemble de l'ossature les donne ; les autres gardent les valeurs ci-dessus


@dataclass
class Resultat:
    controles: list[Controle]
    classe: int
    reserves: list[str]

    @property
    def taux(self) -> float | None:
        t = [c.taux for c in self.controles if c.taux is not None]
        return max(t) if t else None

    @property
    def dominant(self) -> Controle | None:
        t = [c for c in self.controles if c.taux is not None]
        return max(t, key=lambda c: c.taux) if t else None

    @property
    def etat(self) -> str:
        return etat_global(self.controles)


# ------------------------------------------------------------------------------------------ classification (tableau 5.2)


def _paroi_interne(ct: float, eps: float, alpha: float, psi: float) -> int:
    """Paroi interne comprimée ou fléchie. alpha : part comprimée (plastique) ; psi : rapport des contraintes élastiques."""
    if alpha <= 0:
        return 1
    l1, l2 = (396 * eps / (13 * alpha - 1), 456 * eps / (13 * alpha - 1)) if alpha > 0.5 else (36 * eps / alpha, 41.5 * eps / alpha)
    l3 = 42 * eps / (0.67 + 0.33 * psi) if psi > -1 else 62 * eps * (1 - psi) * math.sqrt(-psi)
    return 1 if ct <= l1 else 2 if ct <= l2 else 3 if ct <= l3 else 4


def _console(ct: float, eps: float) -> int:
    return 1 if ct <= 9 * eps else 2 if ct <= 10 * eps else 3 if ct <= 14 * eps else 4


def classer(s: Section, a: Acier, N: float, My: float, Mz: float) -> tuple[int, dict[str, int]]:
    """Classe de la section sous efforts simultanés (N < 0 : compression), et classe de chaque paroi."""
    eps, d, c = math.sqrt(235 / a.fy), s.d, s.c
    comp = -N / (c.A * a.fy)  # part de la compression dans la limite élastique
    fy_, fz_ = abs(My) / (c.Wely * a.fy), abs(Mz) / (c.Welz * a.fy)
    if comp <= 1e-3 and fy_ < 1e-6 and fz_ < 1e-6:
        return 1, {"traction": 1}
    r: dict[str, int] = {}
    if s.forme in ("I", "IPN", "U", "UPN", "PRS"):
        h, b, tw, tf, ry = d["h"], d["b"], d["tw"], d["tf"], d.get("r") or 0.0
        cf = (b - tw - 2 * ry) / 2 if s.forme in ("I", "IPN", "PRS") else b - tw - ry
        r["aile"] = _console(cf / tf, eps)
        cw = h - 2 * (tf + ry)
        if s.forme == "PRS":
            tf2, b2 = d.get("tf2") or tf, d.get("b2") or b
            cw = h - tf - tf2
            r["aile inférieure"] = _console((b2 - tw) / 2 / tf2, eps)
        if fy_ < 1e-3 and comp < 1e-3 and not (s.forme in ("U", "UPN") and fz_ > 1e-3):
            r["âme"] = 1  # flexion selon z seule : l'âme est sur l'axe neutre ; celle d'un U est tout entière d'un côté, comprimée
        else:
            alpha = 1.0 if fy_ < 1e-3 or s.forme in ("U", "UPN") and fz_ > 1e-3 else min(1.0, max(0.0, 0.5 * (1 - N / (cw * tw * a.fy))))
            psi = 1.0 if fy_ < 1e-3 or s.forme in ("U", "UPN") and fz_ > 1e-3 else max(-3.0, min(1.0, 2 * comp - 1))
            if s.forme == "PRS" and not s.bisymetrique:
                alpha, psi = 1.0, 1.0  # axe neutre décalé : on suppose l'âme entièrement comprimée, côté sûr
            r["âme"] = _paroi_interne(cw / tw, eps, alpha, psi)
    elif s.forme == "RHS":
        t = d["t"]
        for nom, c_, fl in (("parois de hauteur h", d["h"] - 3 * t, fy_), ("parois de largeur b", d["b"] - 3 * t, fz_)):
            autre = fz_ if nom.endswith("h") else fy_
            if autre > 1e-3 or fl < 1e-3:  # comprimée uniformément par l'autre flexion, ou par N seul
                alpha, psi = (1.0, 1.0) if autre > 1e-3 or comp > 1e-3 else (0.0, 1.0)
            else:
                aw = 2 * c_ * t
                alpha, psi = min(1.0, max(0.0, 0.5 * (1 - N / (aw * a.fy)))), max(-3.0, min(1.0, 2 * comp - 1))
            r[nom] = _paroi_interne(c_ / t, eps, alpha, psi)
    elif s.forme == "CHS":
        x = d["d"] / d["t"]
        r["tube"] = 1 if x <= 50 * eps**2 else 2 if x <= 70 * eps**2 else 3 if x <= 90 * eps**2 else 4
    elif s.forme == "L":
        h, b, t = max(d["h"], d["b"]), min(d["h"], d["b"]), d["t"]
        r["ailes"] = 3 if h / t <= 15 * eps and (b + h) / (2 * t) <= 11.5 * eps else 4
    else:  # section pleine
        r["pleine"] = 1
    return max(r.values()), r


def aire_efficace(s: Section, a: Acier) -> float | None:
    """Aire efficace en compression pure d'une section de classe 4 (EN 1993-1-5:2006, 4.4). None : non traité."""
    eps, d, c = math.sqrt(235 / a.fy), s.d, s.c

    def interne(b_, t):  # kσ = 4
        lp = b_ / t / (28.4 * eps * 2)
        return 1.0 if lp <= 0.673 else min(1.0, (lp - 0.22) / lp**2)

    def console(b_, t):  # kσ = 0,43
        lp = b_ / t / (28.4 * eps * math.sqrt(0.43))
        return 1.0 if lp <= 0.748 else min(1.0, (lp - 0.188) / lp**2)

    if s.forme in ("I", "IPN") or (s.forme == "PRS" and s.bisymetrique):
        ry = d.get("r") or 0.0
        cf, cw = (d["b"] - d["tw"] - 2 * ry) / 2, d["h"] - 2 * (d["tf"] + ry)
        return c.A - 4 * (1 - console(cf, d["tf"])) * cf * d["tf"] - (1 - interne(cw, d["tw"])) * cw * d["tw"]
    if s.forme == "RHS":
        t = d["t"]
        return c.A - sum(2 * (1 - interne(x, t)) * x * t for x in (d["h"] - 3 * t, d["b"] - 3 * t))
    if s.forme == "L":
        t = d["t"]
        return c.A - sum((1 - console(max(d["h"], d["b"]) if d["h"] == d["b"] else x, t)) * (x - t) * t for x in (d["h"], d["b"]))
    return None


def largeurs_efficaces(s: Section, a: Acier) -> tuple[float, float]:
    """(h, b) efficaces d'une cornière de classe 4."""
    eps, t = math.sqrt(235 / a.fy), s.d["t"]
    r = []
    for x in (s.d["h"], s.d["b"]):
        lp = x / t / (28.4 * eps * math.sqrt(0.43))
        r.append(t + (1.0 if lp <= 0.748 else min(1.0, (lp - 0.188) / lp**2)) * (x - t))
    return r[0], r[1]


# ------------------------------------------------------------------------------------------ courbes de flambement


def courbes(s: Section, a: Acier) -> tuple[str, str]:
    """Courbes de flambement selon y et z (tableau 6.2)."""
    haute = a.fy >= 460
    if s.forme in ("I", "IPN"):
        h, b, tf = s.d["h"], s.d["b"], s.d["tf"]
        if h / b > 1.2:
            return ("a0", "a0") if haute and tf <= 40 else ("a", "b") if tf <= 40 else ("a", "a") if haute and tf <= 100 else ("b", "c") if tf <= 100 else ("d", "d")
        return (("a", "a") if haute else ("b", "c")) if tf <= 100 else (("c", "c") if haute else ("d", "d"))
    if s.forme == "PRS":
        return ("b", "c") if max(s.d["tf"], s.d.get("tf2") or 0) <= 40 else ("c", "d")
    if s.forme in ("RHS", "CHS"):
        return ("c", "c") if s.fabrication in ("forme_a_froid", "") else ("a0", "a0") if haute else ("a", "a")
    if s.forme == "L":
        return "b", "b"
    return "c", "c"


def eu_max(d: dict, c: Caracteristiques, e: np.ndarray) -> float:
    """Distance de la fibre extrême d'une cornière à l'axe principal perpendiculaire à e."""
    return max(abs((y - c.ys) * e[0] + (z - c.zs) * e[1]) for y, z in ((0, 0), (d["b"], 0), (d["b"], d["t"]), (0, d["h"]), (d["t"], d["h"])))


def ncr_corniere(s: Section, a: Acier, Ncru: float, Ncrv: float) -> float:
    """Effort critique d'une cornière par flexion et torsion : plus petite racine de
    (Ncr,1 - N)·(Ncr,2 - N)·(Ncr,T - N) - N²·(Ncr,2 - N)·c2²/i0² - N²·(Ncr,1 - N)·c1²/i0² = 0      (Timoshenko et Gere, Theory of Elastic Stability, 5.6)
    1, 2 : directions principales du déplacement ; c1, c2 : centre de cisaillement, à la rencontre des ailes, dans ces directions. Gauchissement négligé, côté sûr : Ncr,T = G·It/i0²."""
    c, t = s.c, s.d["t"]
    val, vec = np.linalg.eigh(np.array([[c.Iz, c.Iyz], [c.Iyz, c.Iy]]))  # inertie de déplacement dans chaque direction principale, croissante
    c1, c2 = vec.T @ np.array([t / 2 - c.ys, t / 2 - c.zs])
    i02 = (c.Iy + c.Iz) / c.A + c1**2 + c2**2
    N1, N2, NT = Ncrv, Ncru, a.G * c.It / i02
    u = np.poly1d([-1.0, 0.0])
    f = (u + N1) * (u + N2) * (u + NT) - np.poly1d([c2**2 / i02, 0, 0]) * (u + N2) - np.poly1d([c1**2 / i02, 0, 0]) * (u + N1)
    x = f.roots
    return float(min(v.real for v in x if abs(v.imag) < 1e-6 * abs(v) and v.real > 0))


def chi(lam: float, alpha: float, l0: float = 0.2, beta: float = 1.0) -> float:
    """Coefficient de réduction (6.49) et (6.57)."""
    if lam <= l0:
        return 1.0
    phi = 0.5 * (1 + alpha * (lam - l0) + beta * lam**2)
    r = 1 / (phi + math.sqrt(phi**2 - beta * lam**2))
    return min(1.0, r, 1 / lam**2)


def courbe_lt(s: Section, methode: str) -> str:
    if s.forme in ("I", "IPN", "PRS"):
        elance = s.d["h"] / min(s.d["b"], s.d.get("b2") or s.d["b"]) > 2  # semelles inégales : la plus étroite, lecture prudente d'un tableau qui ne les prévoit pas
        if methode == "laminee":  # tableau 6.5
            return ("d" if elance else "c") if s.forme == "PRS" else ("c" if elance else "b")
        return ("d" if elance else "c") if s.forme == "PRS" else ("b" if elance else "a")  # tableau 6.4
    return "d"


def cm_diagramme(x: np.ndarray, M: np.ndarray) -> float:
    """Facteur Cm du tableau B.3 à partir du diagramme. Entre charge répartie et charge concentrée, la plus grande valeur est retenue."""
    m = float(np.abs(M).max(initial=0.0))
    if m == 0:
        return 1.0
    a, b = float(M[0]), float(M[-1])
    lin = a + (b - a) * (x - x[0]) / (x[-1] - x[0])
    Mh, psi = (a, b / a if a else 0.0) if abs(a) >= abs(b) else (b, a / b)
    if np.abs(M - lin).max() <= 0.02 * m:
        return max(0.4, 0.6 + 0.4 * psi)
    Ms = float(np.interp((x[0] + x[-1]) / 2, x, M))
    if max(abs(Ms), abs(Mh)) < 0.5 * m:  # moment antisymétrique, presque nul aux bouts et au milieu : le tableau ne décrit pas ce diagramme
        return 1.0
    if abs(Ms) < abs(Mh) and abs(np.abs(M).max() - abs(Mh)) > 0.05 * m:  # maximum ailleurs qu'aux bouts et qu'au milieu
        return 1.0
    if abs(Ms) <= abs(Mh):
        al = Ms / Mh
        if al >= 0:
            v = (0.2 + 0.8 * al,) * 2
        elif psi >= 0:
            v = (0.1 - 0.8 * al, -0.8 * al)
        else:
            v = (0.1 * (1 - psi) - 0.8 * al, 0.2 * (-psi) - 0.8 * al)
        return min(1.0, max(0.4, *v))
    al = Mh / Ms
    if al >= 0 or psi >= 0:
        v = (0.95 + 0.05 * al, 0.90 + 0.10 * al)
    else:
        v = (0.95 + 0.05 * al * (1 + 2 * psi), 0.90 + 0.10 * al * (1 + 2 * psi))
    return min(1.0, max(v))


def kc_diagramme(x: np.ndarray, M: np.ndarray) -> float:
    """Facteur kc du tableau 6.6. Diagramme linéaire : 1/(1,33 - 0,33·ψ). Tout autre diagramme : 0,94, la plus grande valeur que le tableau donne à une barre chargée entre ses bouts."""
    m = float(np.abs(M).max(initial=0.0))
    if m == 0:
        return 1.0
    a, b = float(M[0]), float(M[-1])
    if np.abs(M - (a + (b - a) * (x - x[0]) / (x[-1] - x[0]))).max() > 0.02 * m:
        return 0.94
    return min(1.0, 1 / (1.33 - 0.33 * (b / a if abs(a) >= abs(b) else a / b)))


# ------------------------------------------------------------------------------------------ résistance des sections (6.2)


class _Barre:
    def __init__(self, s: Section, a: Acier, k: Coefficients, p: Parametres):
        if s.forme not in FORMES:
            raise DonneesInvalides(f"Forme de section non prise en charge : {s.forme}.")
        for nom, v in (("Longueur", p.L), ("Longueur de flambement y", p.Lcr_y), ("Longueur de flambement z", p.Lcr_z), ("fy", a.fy), ("fu", a.fu), ("γM0", k.gamma_m0),
                       ("γM1", k.gamma_m1), ("γM2", k.gamma_m2)):
            if not v > 0 or not math.isfinite(v):
                raise DonneesInvalides(f"{nom} : une valeur strictement positive est attendue.")
        self.s, self.a, self.k, self.p, self.c = s, a, k, p, s.c
        self.eps = math.sqrt(235 / a.fy)
        self.Aeff = aire_efficace(s, a)
        self.pures = tuple(classer(s, a, *e)[0] for e in ((-s.c.A * a.fy, 0, 0), (0, s.c.Wely * a.fy, 0), (0, 0, s.c.Welz * a.fy)))
        self._mcr: dict = {}
        self._comp: dict[int, dict] = {}
        self._sous: dict[tuple, _Barre] = {}

    # -- modules selon la classe

    def modules(self, classe: int) -> tuple[float, float, float] | None:
        """(A, Wy, Wz) à utiliser. None : section efficace en flexion non traitée."""
        c = self.c
        if self.s.forme == "L":
            return (c.A if classe <= 3 else self.Aeff, c.Wely, c.Welz)
        if classe <= 2:
            return c.A, c.Wply, c.Wplz
        if classe == 3:
            return c.A, c.Wely, c.Welz
        if self.Aeff is None or self.pures[1] == 4 or self.pures[2] == 4:
            return None
        return self.Aeff, c.Wely, c.Welz

    def Aw(self) -> float:
        d = self.s.d
        return (d["h"] - d["tf"] - (d.get("tf2") or d["tf"])) * d["tw"] if "tw" in d else 0.0

    def section(self, src, x, N, Vy, Vz, Mt, My, Mz) -> tuple[list[Controle], int]:
        """Contrôles de 6.2 en une abscisse."""
        s, c, a, g0 = self.s, self.c, self.a, self.k.gamma_m0
        classe, _ = classer(s, a, N, My, Mz)
        r: list[Controle] = []
        ct = lambda *z, **k: r.append(Controle(*z, source=src, x=x, **k))  # noqa: E731
        fyd, tau = a.fy / g0, a.fy / math.sqrt(3) / g0
        mod = self.modules(classe)
        if mod is None:
            ct("classe4", "Section de classe 4 en flexion", "6.2.2.5", None, motif="la section efficace en flexion n'est pas programmée")
            return r, classe
        A, Wy, Wz = mod
        # traction, compression
        if N > 0:
            NplRd = c.A * fyd
            ct("traction", "Traction", "6.2.3", N / NplRd, formule="NEd / (A·fy/γM0)", valeurs={"NEd": (N / 1e3, "kN"), "Npl,Rd": (NplRd / 1e3, "kN")})
            if self.p.aire_nette:
                Nu = 0.9 * self.p.aire_nette * a.fu / self.k.gamma_m2
                ct("traction_nette", "Traction, section nette", "6.2.3(2)b", N / Nu, formule="NEd / (0,9·Anet·fu/γM2)", valeurs={"NEd": (N / 1e3, "kN"), "Nu,Rd": (Nu / 1e3, "kN")})
        elif N < 0:
            NcRd = A * fyd
            ct("compression", "Compression", "6.2.4", -N / NcRd, formule="NEd / (A·fy/γM0)" if classe < 4 else "NEd / (Aeff·fy/γM0)",
               valeurs={"NEd": (-N / 1e3, "kN"), "Nc,Rd": (NcRd / 1e3, "kN"), "A": (A / 100, "cm²")})
        # torsion de Saint-Venant
        tt, red_y, red_z = 0.0, 1.0, 1.0
        if abs(Mt) > 0 and c.It:
            d = s.d
            if s.forme == "RHS":
                tt = abs(Mt) / (2 * (d["h"] - d["t"]) * (d["b"] - d["t"]) * d["t"])
            elif s.forme in ("CHS", "ROND"):
                tt = abs(Mt) * d["d"] / 2 / c.It
            else:
                tt = abs(Mt) * s.t_max / c.It
            if tt > 0.02 * tau:
                ct("torsion", "Torsion", "6.2.7", tt / tau, formule="τt,Ed / (fy/√3/γM0)", valeurs={"τt,Ed": (tt, "MPa"), "TEd": (Mt / 1e6, "kN.m")})
                red_y = red_z = math.sqrt(max(0.0, 1 - tt / (1.25 * tau))) if s.ouverte else max(0.0, 1 - tt / tau)
        # effort tranchant
        rho = {}
        for axe, V, Av, red in (("z", abs(Vz), c.Avz, red_z), ("y", abs(Vy), c.Avy, red_y)):
            VRd = Av * tau * red
            u = V / VRd if VRd > 0 else (math.inf if V else 0.0)
            rho[axe] = max(0.0, min(1.0, (2 * u - 1) ** 2)) if u > 0.5 else 0.0
            if V > 0:
                ct(f"tranchant_{axe}", f"Effort tranchant V{axe}", "6.2.6", u, formule=f"V{axe},Ed / (Av·fy/√3/γM0)",
                   valeurs={f"V{axe},Ed": (V / 1e3, "kN"), "Vpl,Rd": (VRd / 1e3, "kN"), "Av": (Av / 100, "cm²")})
        # flexion et interactions
        if s.forme == "L":
            if My or Mz:
                sig, tv = (float(v[0]) for v in self._contraintes_corniere(N, Vy, Vz, My, Mz, classe))
                ct("elastique", "Contraintes normales et de cisaillement", "6.2.1(5)", math.sqrt(sig**2 + 3 * tv**2) / fyd, formule="√(σx² + 3·τ²) / (fy/γM0)", valeurs={"σx,Ed": (sig, "MPa"), "τEd": (tv, "MPa"), "classe": (classe, "-")})
            return r, classe
        My0, Mz0 = Wy * fyd, Wz * fyd
        MyV = My0
        if rho["z"]:
            MyV = min(My0, (Wy - rho["z"] * self.Aw() ** 2 / (4 * s.d["tw"])) * fyd) if s.forme in ("I", "IPN", "PRS") and s.bisymetrique and classe <= 2 else (1 - rho["z"]) * My0  # (6.30) : semelles égales
        MzV = (1 - rho["y"]) * Mz0
        MyV, MzV = max(MyV, 1e-9), max(MzV, 1e-9)
        note = {"ρz": (rho["z"], "-")} if rho["z"] else {}
        if My:
            ct("flexion_y", "Flexion My", "6.2.5" + (" et 6.2.8" if rho["z"] else ""), abs(My) / MyV, formule="My,Ed / My,V,Rd",
               valeurs={"My,Ed": (My / 1e6, "kN.m"), "My,V,Rd": (MyV / 1e6, "kN.m"), "classe": (classe, "-"), **note})
        if Mz:
            ct("flexion_z", "Flexion Mz", "6.2.5" + (" et 6.2.8" if rho["y"] else ""), abs(Mz) / MzV, formule="Mz,Ed / Mz,V,Rd",
               valeurs={"Mz,Ed": (Mz / 1e6, "kN.m"), "Mz,V,Rd": (MzV / 1e6, "kN.m"), "classe": (classe, "-")})
        perdue = rho["z"] * c.Avz + rho["y"] * c.Avy  # 6.2.10(3) : limite d'élasticité réduite sur les aires de cisaillement
        if (bool(N) + bool(My) + bool(Mz)) >= 2 or N and perdue:
            AV = max(A - perdue, 1e-3 * A)
            n = abs(N) / (AV * fyd)
            v = {"n": (n, "-"), "My,Ed": (My / 1e6, "kN.m"), "Mz,Ed": (Mz / 1e6, "kN.m")}
            if classe >= 3 or s.forme in ("U", "UPN", "PLAT", "ROND") or (s.forme == "PRS" and not s.bisymetrique):
                t = n + abs(My) / MyV + abs(Mz) / MzV
                ct("interaction", "Flexion et effort normal", "6.2.1(7)" if classe < 3 else "6.2.9.2" if classe == 3 else "6.2.9.3", t, formule="n + My/My,Rd + Mz/Mz,Rd", valeurs=v)
            elif n >= 1:
                ct("interaction", "Flexion et effort normal", "6.2.9.1", n + abs(My) / MyV + abs(Mz) / MzV, formule="n + My/My,Rd + Mz/Mz,Rd", valeurs=v)
            else:
                MNy, MNz, al, be = self._plastique_n(n, MyV, MzV, AV)
                t = math.hypot(My / MNy, Mz / MNz) if s.forme == "CHS" else (abs(My) / MNy) ** al + (abs(Mz) / MNz) ** be if My and Mz else abs(My) / MNy + abs(Mz) / MNz
                ct("interaction", "Flexion et effort normal", "6.2.9.1", max(t, n), formule="(My/MN,y,Rd)^α + (Mz/MN,z,Rd)^β",
                   valeurs={**v, "MN,y,Rd": (MNy / 1e6, "kN.m"), "MN,z,Rd": (MNz / 1e6, "kN.m"), "α": (al, "-"), "β": (be, "-")})
        return r, classe

    def _plastique_n(self, n, My0, Mz0, A):
        """Moments plastiques réduits par l'effort normal (6.2.9.1) et exposants de flexion déviée (6.41)."""
        s, d = self.s, self.s.d
        if s.forme == "CHS":
            r = 1 - n**1.7
            return My0 * r, Mz0 * r, 2.0, 2.0
        if s.forme == "RHS":
            aw, af = (min(0.5, max(0.0, (A - 2 * x * d["t"]) / A)) for x in (d["b"], d["h"]))
            e = min(6.0, 1.66 / (1 - 1.13 * n**2)) if 1.13 * n**2 < 1 else 6.0
            return min(My0, My0 * (1 - n) / (1 - 0.5 * aw)), min(Mz0, Mz0 * (1 - n) / (1 - 0.5 * af)), e, e
        x = min(0.5, max(0.0, (A - 2 * d["b"] * d["tf"]) / A))
        MNz = Mz0 if n <= x else Mz0 * (1 - ((n - x) / (1 - x)) ** 2)
        return min(My0, My0 * (1 - n) / (1 - 0.5 * x)), MNz, 2.0, max(1.0, 5 * n)

    def _contraintes_corniere(self, N, Vy, Vz, My, Mz, classe) -> tuple[np.ndarray, np.ndarray]:
        """(σ, τ) de chaque station, au point le plus sollicité, flexion déviée comprise (Iyz) : aux cinq sommets de la section pour σ, et le long de la ligne moyenne pour σ et τ ensemble. Classe 4 : ailes réduites à leur largeur efficace (EN 1993-1-5, 4.4, kσ = 0,43), et moment dû au déplacement du centre de gravité."""
        d, c = self.s.d, self.c
        N, Vy, Vz, My, Mz = (np.atleast_1d(np.asarray(v, float)) for v in (N, Vy, Vz, My, Mz))
        e = np.zeros(len(N))
        if classe == 4:
            x = largeurs_efficaces(self.s, self.a)
            d = d | {"h": x[0], "b": x[1], "r": min(d.get("r") or 0.0, min(x) - d["t"] - 1e-6)}
            c0, c = c, calculer("L", d)
            e = math.hypot(c0.ys - c.ys, c0.zs - c.zs) * np.maximum(0.0, -N)
        p, n = to.parois("L", d), np.size(N)
        # sommets réels, comptés du centre de gravité exact ; au talon, le cisaillement de la ligne moyenne s'ajoute
        S = np.array([(0, 0), (d["b"], 0), (d["b"], d["t"]), (d["t"], d["h"]), (0, d["h"])], float) - (c.ys, c.zs)
        D, talon = c.Iy * c.Iz - c.Iyz**2, np.array([1.0, 0, 0, 0, 0])
        pire = np.zeros(n), np.zeros(n), np.full(n, -1.0)
        for sy, sz in ((0, 0),) if classe < 4 else ((e, 0), (-e, 0), (0, e), (0, -e)):
            sig, t = to.contraintes(p, c, N, -Vy, -Vz, My + sy, Mz + sz, 0.0, 0.0, 0.0)
            My_, Mz_ = My + sy, Mz + sz
            sommets = (N / c.A)[:, None] - ((My_ * c.Iz - Mz_ * c.Iyz)[:, None] * S[:, 1] + (Mz_ * c.Iy - My_ * c.Iyz)[:, None] * S[:, 0]) / D
            sig, t = np.concatenate([sig, sommets], 1), np.concatenate([t, t.max(1)[:, None] * talon], 1)
            u = sig**2 + 3 * t**2
            k = (np.arange(n), u.argmax(1))
            mieux = u[k] > pire[2]
            pire = np.where(mieux, np.abs(sig[k]), pire[0]), np.where(mieux, t[k], pire[1]), np.where(mieux, u[k], pire[2])
        return pire[:2]

    # -- stabilité (6.3)

    def compression(self, efficace: bool) -> dict:
        """Élancements et coefficients de réduction, avec l'aire entière ou l'aire efficace (classe 4)."""
        s, c, a, p = self.s, self.c, self.a, self.p
        A = self.Aeff if efficace else c.A
        r = {"A": A}
        if A is None:
            return r
        cy, cz = courbes(s, a)
        Iy, Iz = (c.Iy, c.Iz) if s.forme != "L" else (c.Iu, c.Iv)
        Ncry, Ncrz = (math.pi**2 * a.E * i / lo**2 for i, lo in ((Iy, p.Lcr_y), (Iz, p.Lcr_z)))
        r |= {"Ncr,y": Ncry, "Ncr,z": Ncrz}
        ly, lz = (math.sqrt(A * a.fy / x) for x in (Ncry, Ncrz))
        r |= {"λy": ly, "λz": lz, "courbe y": cy, "courbe z": cz, "χy": chi(ly, IMPERFECTION[cy]), "χz": chi(lz, IMPERFECTION[cz])}
        if s.forme in ("I", "IPN", "PRS", "U", "UPN"):
            LT = p.Lcr_T or max(p.Lcr_z, p.L)  # un maintien latéral raccourcit Lcr,z sans empêcher la rotation
            y0 = (c.ys + c.e_cisaillement) if s.forme in ("U", "UPN") else 0.0
            z0 = 0.0
            if s.forme == "PRS" and not s.bisymetrique:
                z0 = s.dissymetrie[0] - c.zs
            i02 = (c.Iy + c.Iz) / c.A + y0**2 + z0**2
            NcrT = (a.G * c.It + math.pi**2 * a.E * c.Iw / LT**2) / i02
            Ncr = NcrT
            for e0, Nf in ((y0, Ncry), (z0, Ncrz)):  # flambement par flexion et torsion, une seule excentricité
                if e0:
                    b_ = 1 - e0**2 / i02
                    Ncr = ((Nf + NcrT) - math.sqrt((Nf + NcrT) ** 2 - 4 * b_ * Nf * NcrT)) / (2 * b_)
            lt = math.sqrt(A * a.fy / Ncr)
            r |= {"Ncr,T": Ncr, "λT": lt, "χT": chi(lt, IMPERFECTION[cz])}
        if s.forme == "L":
            Ncr = ncr_corniere(s, a, Ncry, Ncrz)
            lt = math.sqrt(A * a.fy / Ncr)
            r |= {"Ncr,T": Ncr, "λT": lt, "χT": chi(lt, IMPERFECTION[cz])}
        return r

    def deversement(self, ef: Efforts, Wy: float) -> dict | None:
        """χLT de la combinaison. None : aucun déversement possible."""
        s, c, a, k, p = self.s, self.c, self.a, self.k, self.p
        M = float(np.abs(ef.My).max(initial=0.0))
        if M == 0 or p.deversement is None or not s.deversable or s.forme == "L" or c.Iz >= c.Iy:
            return None
        cle = (np.round(ef.My / M, 6).tobytes(), np.round(ef.Vz * p.L / M, 4).tobytes() if p.zg else b"", len(ef.x))
        if cle not in self._mcr:
            t = a.E * c.Iz, a.E * c.Iw, a.G * c.It
            zg = p.zg
            dis = {"zj": s.dissymetrie[1]} if s.forme == "PRS" and not s.bisymetrique else {}  # terme de Wagner : sans lui, Mcr est surestimé quand la petite semelle est comprimée
            lam = facteur_critique(p.L, *t, ef.x, ef.My / M, ef.Vz / M, zg, p.deversement, **dis)
            self._mcr[cle] = lam
        Mcr = self._mcr[cle]
        if not math.isfinite(Mcr):
            return None
        if Mcr <= 0:
            return {"Mcr": 0.0, "λLT": math.inf, "χLT": 0.0}
        lam = math.sqrt(Wy * a.fy / Mcr)
        laminee = k.courbes_lt == "laminee" and s.forme in ("I", "IPN", "PRS") and s.bisymetrique  # 6.3.2.3 et tableau 6.5 : profilés en I laminés, ou soudés équivalents
        cb = courbe_lt(s, "laminee" if laminee else "generale")
        r = {"Mcr": Mcr, "λLT": lam, "courbe LT": cb, "article": "6.3.2.3" if laminee else "6.3.2.2"}
        if laminee:
            x = chi(lam, IMPERFECTION_LT[cb], k.lambda_lt0, k.beta)
            if k.facteur_f and lam > k.lambda_lt0:
                bornes = [0.0, *sorted(t.x for t in p.deversement.maintiens), p.L]  # entre maintiens, le tronçon le moins favorable
                kc = max(kc_diagramme(np.array([u, *ef.x[(ef.x > u) & (ef.x < v)], v]), np.interp([u, *ef.x[(ef.x > u) & (ef.x < v)], v], ef.x, ef.My)) for u, v in zip(bornes, bornes[1:], strict=False) if v - u > 1e-6 * p.L)
                f = min(1.0, 1 - 0.5 * (1 - kc) * (1 - 2 * (lam - 0.8) ** 2))
                x = min(1.0, 1 / lam**2, x / f)
                r |= {"kc": kc, "f": f}
        else:
            x = 1.0 if lam <= 0.2 else chi(lam, IMPERFECTION_LT[cb])
        return r | {"χLT": x}

    # -- torsion des sections ouvertes (6.2.7)

    def torsion(self, efforts: list[Efforts]) -> tuple[list[Controle], dict]:
        """Torsion totale autour du centre de cisaillement, gauchissement compris : contraintes, puis déversement avec torsion. Rend les contrôles et ce qu'il faut en dire : couple aux bouts, charges mal situées."""
        s, c, a, p = self.s, self.c, self.a, self.p
        r, dit = [], {}
        if not s.ouverte:
            return r, dit
        q = to.parois(s.forme, s.d)
        tau, fyd = a.fy / math.sqrt(3) / self.k.gamma_m0, a.fy / self.k.gamma_m0
        GIt, EIw = a.G * c.It, a.E * q.Iw
        lim_t = c.It / s.t_max * tau  # couple qui épuise le cisaillement uniforme
        lim_b = q.Iw / np.abs(q.w).max() * fyd if q.Iw else math.inf
        bras = min(2 * math.sqrt(EIw / GIt), p.L) if q.Iw else 0.0  # majore |B| / |T|, quels que soient les bouts
        faible = lambda t: t <= SEUIL_TORSION * min(lim_t, lim_b / bras if bras else math.inf)  # noqa: E731
        zs = q.centre[1] if s.forme == "PRS" else 0.0  # efforts de l'analyse, réduits au centre de gravité : Vy y passe, et non au centre de cisaillement
        console = p.deversement is not None and "libre" in (p.deversement.debut, p.deversement.fin)
        e = p.ligne_charge
        dit["lim_t"] = lim_t
        if e is None:
            pire = max((float(np.abs(f.Vz).max(initial=0.0)) for f in efforts), default=0.0)
            if not faible(2 * pire * abs(q.centre[0])):
                r.append(Controle("torsion_excentree", "Torsion due à la position des charges", "6.2.7", None,
                                  motif=f"profil en U : le centre de cisaillement est à {c.e_cisaillement:.0f} mm de la face extérieure de l'âme, hors du profil. Indiquez dans les paramètres de la barre où passent les charges, ou ce qui empêche la barre de tourner"))
            e = 0.0
        dit["Mt"] = max((float(np.abs(f.Mt - zs * f.Vy).max(initial=0.0)) for f in efforts), default=0.0)
        for f in efforts:
            Ta = f.Mt - zs * f.Vy  # Vy et Vz de l'analyse sont opposés aux efforts sur la face tournée vers x > 0
            Te = -e * f.Vz
            if p.poids_torsion:
                poids = p.poids_torsion * (p.L / 2 - f.x if not console else p.L - f.x if p.deversement.fin == "libre" else -f.x)
                Te = Te + math.copysign(1.0, float(Te @ poids) or 1.0) * poids
            if faible(float(np.abs(Ta).max(initial=0.0) + 2 * np.abs(Te).max(initial=0.0))):
                continue
            r += self._torsion(f, q, Ta, Te, GIt, EIw, console, fyd, tau, dit)
        return r, dit

    def _torsion(self, f, q, Ta, Te, GIt, EIw, console, fyd, tau, dit) -> list[Controle]:
        s, c, a, p, g1 = self.s, self.c, self.a, self.p, self.k.gamma_m1
        pire = None
        # L'analyse, qui ne connaît que G·It, partage un couple entre les appuis comme si rien ne gênait le gauchissement. Un bout gêné en attire davantage : le partage qui garde la même rotation entre les bouts est aussi étudié
        tourne = float(np.trapezoid(Ta, f.x)) / GIt
        partages = (False, True) if EIw and not console and float(np.ptp(Ta)) > 1e-6 * float(np.abs(Ta).max(initial=0.0)) else (False,)
        for gene, repartage in itertools.product(to.CAS if EIw else to.CAS[:1], partages):
            if repartage:
                T1, A = to.tenir(f.x, Ta, GIt, EIw, gene, tourne)
                T1 = np.ravel(T1)
            else:
                T1, A = Ta, to.repondre(f.x, Ta, GIt, EIw, gene)
            if Te.any():
                T2, X = (Te, to.repondre(f.x, Te, GIt, EIw, gene)) if console else to.tenir(f.x, Te, GIt, EIw, gene)
                T, th, B, phi = T1 + np.ravel(T2), (A.theta + X.theta)[0], (A.B + X.B)[0], (A.phi + X.phi)[0]
            else:
                T, th, B, phi = T1, A.theta[0], A.B[0], A.phi[0]
            if console and p.deversement.debut == "libre":
                phi = phi - phi[-1]
            Tt = GIt * th
            for sens in (1, -1):  # la rotation fait travailler la barre en flexion selon z, dans l'un ou l'autre sens avec Mz
                sig, t = to.contraintes(q, c, f.N, -f.Vy, -f.Vz, f.My, f.Mz + sens * np.abs(phi * f.My), Tt, T - Tt, B)
                u = np.sqrt(sig**2 + 3 * t**2) / fyd
                i, j = np.unravel_index(int(u.argmax()), u.shape)
                if pire is None or u[i, j] > pire[0]:
                    pire = float(u[i, j]), i, float(sig[i, j]), float(t[i, j]), float(T[i]), float(Tt[i]), float(B[i]), float(np.abs(phi).max()), gene, float(np.abs(B).max()), float(np.abs([T[0], T[-1]]).max())
        u, i, sig, t, T, Tt, B, phi, gene, Bmax, Tb = pire
        dit["couple"] = max(dit.get("couple", 0.0), Tb)
        dit["phi"] = max(dit.get("phi", 0.0), phi)
        bouts = "sans objet : la ligne moyenne ne gauchit pas" if not EIw else {(False, False): "libre aux deux bouts", (True, True): "empêché aux deux bouts", (True, False): "empêché au début", (False, True): "empêché à la fin"}[gene]
        r = [Controle("torsion_gauchissement", "Flexion, torsion et gauchissement, contraintes", "6.2.7(4) et (5), 6.2.1(5)", u, source=f.source, x=float(f.x[i]), formule="√(σx² + 3·τ²) / (fy/γM0)",
                      valeurs={"σx,Ed": (abs(sig), "MPa"), "τEd": (t, "MPa"), "TEd": (abs(T) / 1e6, "kN.m"), "Tt,Ed": (abs(Tt) / 1e6, "kN.m"), "BEd": (abs(B) / 1e9, "kN.m²"), "φ": (math.degrees(phi), "°")},
                      motif=f"Le plus défavorable des quatre cas de bouts : gauchissement {bouts}." + (" Le couple posé est partagé entre les deux bouts selon ces cas, et non comme l'analyse, qui ignore le gauchissement." if len(partages) > 1 else ""))]
        # stabilité
        if p.deversement is None or s.forme == "L":
            return r
        N, My, Mz = max(0.0, -float(f.N.min())), float(np.abs(f.My).max()), float(np.abs(f.Mz).max())
        nom, art = "Déversement avec torsion", "EN 1993-6, annexe A"
        Brk = float(q.Iw / np.abs(q.w).max() * a.fy)
        b = Bmax / (Brk / g1)
        if b <= TORSION_FAIBLE:  # torsion secondaire : sa part s'ajoute, amplifiée, au contrôle de stabilité le plus sévère, sans la réduction que l'annexe A permet
            cs, _ = self.stabilite(f)
            base = max((x for x in cs if x.taux is not None), key=lambda x: x.taux, default=None)
            if base is not None and not any(x.etat == "non_traite" for x in cs):
                Mcr = base.valeurs.get("Mcr", (math.inf,))[0] if base.code == "deversement" else next((x.valeurs["Mcr"][0] for x in cs if x.code == "deversement" and "Mcr" in x.valeurs), math.inf)
                proche = My / 1e6 / Mcr + N / min(v for z, v in self.sous(f.source).compression(False).items() if z.startswith("Ncr"))
                ajout = b / (1 - proche) if proche < 1 else math.inf
                r.append(Controle("deversement_torsion", "Stabilité avec une torsion faible", base.article, base.taux + ajout, source=f.source, formule="taux de stabilité + BEd / ((1 - My/Mcr - N/Ncr)·BRk/γM1)",
                                  valeurs={"taux de stabilité": (base.taux, "-"), "BEd": (Bmax / 1e9, "kN.m²"), "BRk": (Brk / 1e9, "kN.m²")}, motif="Bimoment inférieur à 5 % de la résistance : sa part est ajoutée entière, règle prudente du logiciel."))
            return r
        if N >= 1e-3 * c.A * a.fy:
            r.append(Controle("deversement_torsion", nom, art, None, source=f.source, motif="aucun article programmé ne couvre ensemble la compression, la flexion et la torsion d'une barre qui peut déverser"))
            return r
        classe = classer(s, a, float(f.N[i]), float(f.My[i]), float(f.Mz[i]))[0]
        mod = self.modules(classe)
        lt = self.deversement(f, mod[1]) if mod and My else None
        if mod is None or (My and lt and lt["Mcr"] <= My):
            return r  # classe 4, ou moment critique dépassé : déjà dit par les autres contrôles
        xlt, Mcr = (lt["χLT"], lt["Mcr"]) if lt else (1.0, math.inf)
        Mzt = Mz + phi * My
        mz = Mzt / (mod[2] * a.fy / g1)
        kw, kzw, ka, cmz = 0.7 - 0.2 * min(b, 1.0), max(0.0, 1 - mz), 1 / (1 - My / Mcr), cm_diagramme(f.x, f.Mz) if Mz > phi * My else 1.0
        u = My / (xlt * mod[1] * a.fy / g1) + cmz * mz + kw * max(kzw, 0.0) * ka * b
        r.append(Controle("deversement_torsion", nom, art, u, source=f.source, formule="My/(χLT·My,Rk/γM1) + CMz·Mz/(Mz,Rk/γM1) + kw·kzw·kα·BEd/(BRk/γM1)",
                          valeurs={"My,Ed": (My / 1e6, "kN.m"), "Mz,Ed + φ·My": (Mzt / 1e6, "kN.m"), "BEd": (Bmax / 1e9, "kN.m²"), "BRk": (Brk / 1e9, "kN.m²"), "χLT": (xlt, "-"), "kw": (kw, "-"), "kzw": (kzw, "-"), "kα": (ka, "-"), "CMz": (cmz, "-")},
                          partiel="l'annexe A de l'EN 1993-6 est écrite pour les poutres de roulement sur deux appuis ; le guide SCI P385 l'étend aux poutres simples. Le texte de la norme n'a pas été lu directement"))
        return r

    def _deversement_corniere(self, ef: Efforts) -> tuple[float | None, dict]:
        """Cornière fléchie, axes principaux. Mcr : théorie de Vlassov sans gauchissement, moment uniforme (C1 = 1) et charge à une largeur d'aile au-dessus du centre de cisaillement (C2 = 0,5) ; courbe d (tableau 6.4, « autres sections »)."""
        c, d, a, g1 = self.c, self.s.d, self.a, self.k.gamma_m1
        _, vec = np.linalg.eigh(np.array([[c.Iz, c.Iyz], [c.Iyz, c.Iy]]))
        ev, eu = vec.T  # directions de la plus petite, puis de la plus grande inertie de déplacement
        Mu, Mv = (np.abs(ef.My * w[1] + ef.Mz * w[0]) for w in (eu, ev))
        if max(float(Mu.max()) * eu_max(d, c, eu) / c.Iu, float(Mv.max()) * eu_max(d, c, ev) / c.Iv) < FLEXION_PARASITE * a.fy:
            return None, {}
        Wu, Wv = c.Iu / eu_max(d, c, eu), c.Iv / eu_max(d, c, ev)
        N_, W_, _ = to._squelette("L", d)
        q = np.array([c.ys, c.zs])
        cube = 0.0  # ∫ (u² + v²)·v dA, v dans la direction eu, par Simpson sur chaque aile
        for i, j, t in W_:
            P = [N_[i] - q, (N_[i] + N_[j]) / 2 - q, N_[j] - q]
            cube += t * float(np.linalg.norm(N_[j] - N_[i])) * sum(k * float(r @ r) * float(r @ eu) for k, r in zip((1 / 6, 4 / 6, 1 / 6), P, strict=True))
        zj = abs(float((N_[1] - q) @ eu) - cube / (2 * c.Iu)) + 0.5 * max(d["h"], d["b"])
        k = math.pi**2 * a.E * c.Iv / self.p.L**2
        Mcr = k * (math.sqrt(zj**2 + a.G * c.It / k) - zj)
        lam = math.sqrt(Wu * a.fy / Mcr)
        x = 1.0 if lam <= 0.2 else chi(lam, IMPERFECTION_LT["d"])
        u = (Mu / (x * Wu) + Mv / Wv).max() / (a.fy / g1)
        return float(u), {"Mu,Ed": (float(Mu.max()) / 1e6, "kN.m"), "Mv,Ed": (float(Mv.max()) / 1e6, "kN.m"), "Mcr": (Mcr / 1e6, "kN.m"), "λLT": (lam, "-"), "χLT": (x, "-")}

    def section_determinante(self, ef: Efforts) -> int:
        """Abscisse la plus sollicitée : c'est elle qui fixe la classe pour la stabilité. La section reste vérifiée partout, avec sa propre classe."""
        c = self.c
        u = np.maximum(-ef.N, 0) / c.A + np.abs(ef.My) / c.Wply + np.abs(ef.Mz) / c.Wplz
        return int(np.argmax(u))

    def sous(self, source: str) -> _Barre:
        """La même barre, avec les longueurs de flambement propres à cette combinaison."""
        x = self.p.par_combinaison.get(source)
        if x is None:
            return self
        if x not in self._sous:
            b = self._sous[x] = _Barre(self.s, self.a, self.k, replace(self.p, Lcr_y=x[0], Lcr_z=x[1], deplacable_y=x[2], deplacable_z=x[3], par_combinaison={}))
            b._mcr = self._mcr
        return self._sous[x]

    def stabilite(self, ef: Efforts) -> tuple[list[Controle], int]:
        if ef.source in self.p.par_combinaison:
            return self.sous(ef.source).stabilite(ef)
        s, a, k, p = self.s, self.a, self.k, self.p
        r: list[Controle] = []
        ct = lambda *z, **kw: r.append(Controle(*z, source=ef.source, **kw))  # noqa: E731
        N = max(0.0, -float(ef.N.min()))
        if N < 1e-3 * self.c.A * self.a.fy:  # moins de 0,1 % de la résistance plastique : sans effet mesurable sur la stabilité
            N = 0.0
        My, Mz = float(np.abs(ef.My).max(initial=0.0)), float(np.abs(ef.Mz).max(initial=0.0))
        i = self.section_determinante(ef)
        classe = classer(s, a, float(ef.N[i]), float(ef.My[i]), float(ef.Mz[i]))[0]
        if classe not in self._comp:
            self._comp[classe] = self.compression(classe == 4)
        comp = self._comp[classe]
        neg = p.flexion_negligee and (My or Mz)
        if neg:
            My = Mz = 0.0
        if N == 0 and My == 0 and Mz == 0:
            return r, classe
        mod = self.modules(classe)
        if mod is None:
            ct("classe4", "Section de classe 4 en flexion", "6.2.2.5", None, motif="la section efficace en flexion n'est pas programmée")
            return r, classe
        A, Wy, Wz = mod
        g1 = k.gamma_m1
        if N > 0:
            if comp.get("A") is None:
                ct("flambement", "Flambement", "6.3.1", None, motif="la section efficace de classe 4 de cette forme n'est pas programmée")
                return r, classe
            modes = [("y", "χy", "λy", "Ncr,y"), ("z", "χz", "λz", "Ncr,z")] + ([("T", "χT", "λT", "Ncr,T")] if "χT" in comp else [])
            for m, x, lam, ncr in modes:
                Nb = comp[x] * comp["A"] * a.fy / g1
                nom = {"y": "Flambement selon y" if s.forme != "L" else "Flambement, axe fort u", "z": "Flambement selon z" if s.forme != "L" else "Flambement, axe faible v",
                       "T": "Flambement par torsion" + (" et flexion" if s.forme in ("U", "UPN", "L") else "")}[m]
                ct(f"flambement_{m}", nom, "6.3.1" if m != "T" else "6.3.1.4", N / Nb, formule="NEd / (χ·A·fy/γM1)",
                   valeurs={"NEd": (N / 1e3, "kN"), "Nb,Rd": (Nb / 1e3, "kN"), x: (comp[x], "-"), lam: (comp[lam], "-"), ncr: (comp[ncr] / 1e3, "kN")})
        lt = self.deversement(ef, Wy) if My else None
        xlt = lt["χLT"] if lt else 1.0
        if lt:
            Mb = xlt * Wy * a.fy / g1
            ct("deversement", "Déversement", lt["article"], My / Mb if Mb else math.inf, formule="My,Ed / (χLT·Wy·fy/γM1)",
               valeurs={"My,Ed": (My / 1e6, "kN.m"), "Mb,Rd": (Mb / 1e6, "kN.m"), "Mcr": (lt["Mcr"] / 1e6, "kN.m"), "λLT": (lt["λLT"], "-"), "χLT": (xlt, "-"),
                        **({"f": (lt["f"], "-")} if "f" in lt else {})})
        elif My and p.deversement is not None and s.deversable and s.forme != "L" and s.c.Iz < s.c.Iy:
            ct("deversement", "Déversement", "6.3.2", None, sans_objet="aucun moment de cette combinaison ne fait déverser la barre, avec les maintiens déclarés")
        if Mz and p.deversement is not None and s.deversable and s.forme != "L" and s.c.Iz > s.c.Iy * (1 + 1e-6):
            ct("deversement_z", "Déversement sous le moment Mz", "6.3.2", None, motif="la section est plus raide selon z que selon y : le déversement sous Mz n'est pas programmé. Tournez la section de 90°, ou déclarez le déversement empêché")
        if s.forme == "L" and p.deversement is not None and (My or Mz):
            u, v = self._deversement_corniere(ef)
            if u is not None:
                ct("deversement", "Déversement d'une cornière", "6.3.2.2", u, formule="Mu/(χLT·Wu·fy/γM1) + Mv/(Wv·fy/γM1), axes principaux", valeurs=v)
        if N > 0 and (My or Mz):
            if not s.bisymetrique:
                if My / (Wy * a.fy) > 0.01 or Mz / (Wz * a.fy) > 0.01:
                    ct("interaction_stabilite", "Flambement avec flexion", "6.3.3", None, motif="l'article 6.3.3 ne couvre que les sections à deux axes de symétrie")
                return r, classe
            r.append(self._interaction(ef, comp, N, My, Mz, A, Wy, Wz, xlt, classe, sensible=lt is not None))
        elif N == 0 and My and Mz and lt:
            t = My / (xlt * Wy * a.fy / g1) + Mz / (Wz * a.fy / g1)
            ct("deversement_deviee", "Déversement avec flexion Mz", "6.3.3, NEd = 0", t, formule="My/(χLT·My,Rk/γM1) + Mz/(Mz,Rk/γM1)",
               valeurs={"My,Ed": (My / 1e6, "kN.m"), "Mz,Ed": (Mz / 1e6, "kN.m"), "χLT": (xlt, "-")})
        return r, classe

    def _interaction(self, ef, comp, N, My, Mz, A, Wy, Wz, xlt, classe, sensible) -> Controle:
        """(6.61) et (6.62) avec les facteurs de l'annexe B (méthode 2)."""
        a, g1, p = self.a, self.k.gamma_m1, self.p
        NRk = A * a.fy
        xz = min(comp["χz"], comp.get("χT", 1.0))
        ny, nz = N / (comp["χy"] * NRk / g1), N / (xz * NRk / g1)
        ly, lz = comp["λy"], comp["λz"]
        Cmy = 0.9 if p.deplacable_y else cm_diagramme(ef.x, ef.My)
        Cmz = 0.9 if p.deplacable_z else cm_diagramme(ef.x, ef.Mz)
        CmLT = cm_diagramme(ef.x, ef.My) if not (p.deversement and p.deversement.maintiens) else self._cm_troncons(ef)
        if classe <= 2:
            kyy = Cmy * (1 + min(max(ly - 0.2, 0), 0.8) * ny)
            kzz = Cmz * (1 + min(max(lz - 0.2, 0), 0.8) * nz) if self.s.forme in ("RHS", "CHS") else Cmz * (1 + min(max(2 * lz - 0.6, 0), 1.4) * nz)
            kyz, kzy = 0.6 * kzz, 0.6 * kyy
            if sensible:
                den = max(CmLT - 0.25, 1e-9)
                kzy = min(0.6 + lz, 1 - 0.1 * lz * nz / den) if lz < 0.4 else 1 - 0.1 * min(lz, 1.0) * nz / den
        else:
            kyy = Cmy * (1 + 0.6 * min(ly, 1.0) * ny)
            kzz = Cmz * (1 + 0.6 * min(lz, 1.0) * nz)
            kyz, kzy = kzz, 0.8 * kyy
            if sensible:
                kzy = 1 - 0.05 * min(lz, 1.0) * nz / max(CmLT - 0.25, 1e-9)
        kzy = max(kzy, 0.0)
        my, mz = My / (xlt * Wy * a.fy / g1) if xlt else math.inf, Mz / (Wz * a.fy / g1)
        t1, t2 = ny + kyy * my + kyz * mz, nz + kzy * my + kzz * mz
        return Controle("interaction_stabilite", "Flambement avec flexion", "6.3.3 (6.61)" if t1 >= t2 else "6.3.3 (6.62)", max(t1, t2), source=ef.source,
                        formule="N/(χ·NRk/γM1) + ky·My/(χLT·My,Rk/γM1) + kz·Mz/(Mz,Rk/γM1), annexe B",
                        valeurs={"(6.61)": (t1, "-"), "(6.62)": (t2, "-"), "kyy": (kyy, "-"), "kyz": (kyz, "-"), "kzy": (kzy, "-"), "kzz": (kzz, "-"),
                                 "Cmy": (Cmy, "-"), "Cmz": (Cmz, "-"), "CmLT": (CmLT, "-"), "χLT": (xlt, "-")})

    def _cm_troncons(self, ef) -> float:
        """CmLT entre maintiens latéraux : la valeur du tronçon le plus défavorable."""
        b = [0.0, *sorted(t.x for t in self.p.deversement.maintiens), self.p.L]
        r = []
        for x0, x1 in zip(b, b[1:], strict=False):
            if x1 - x0 > 1e-6 * self.p.L:
                x = np.concatenate([[x0], ef.x[(ef.x > x0) & (ef.x < x1)], [x1]])
                r.append(cm_diagramme(x, np.interp(x, ef.x, ef.My)))
        return max(r)


def _stations_utiles(b: _Barre, F: np.ndarray, cl: np.ndarray) -> np.ndarray:
    """Stations qui peuvent gouverner un des contrôles de `section`.

    I, H et tubes rectangulaires de classe 1 ou 2, cornières : chaque taux est calculé sur toutes les stations à la fois et la pire est gardée pour chacun.
    Autres sections : une station est écartée si une autre, de même classe, la dépasse sur toutes les composantes.
    """
    s = b.s
    if len(F) < 12:
        return np.unique(np.round(F, 9), axis=0, return_index=True)[1]
    garde = []
    signe = np.where(F[:, 0] > 0, 1, 0)
    A = np.abs(F)
    for c in np.unique(cl):
        ids = np.flatnonzero(cl == c)
        if s.forme == "L":
            sig, t = b._contraintes_corniere(*F[ids][:, [0, 1, 2, 4, 5]].T, int(c))
            flechi = (F[ids][:, 4:] != 0).any(1)
            tau = b.a.fy / math.sqrt(3) / b.k.gamma_m0
            red = np.sqrt(np.maximum(1e-12, 1 - A[ids, 3] * s.t_max / b.c.It / (1.25 * tau))) if b.c.It else 1.0
            for v in (np.where(flechi, sig**2 + 3 * t**2, 0.0), np.maximum(F[ids, 0], 0), np.maximum(-F[ids, 0], 0), A[ids, 3], A[ids, 1] / red, A[ids, 2] / red):
                if v.max() > 0:
                    garde.append(ids[int(np.argmax(v))])
            garde.append(ids[0])
            continue
        if (s.forme in ("I", "IPN", "RHS") or (s.forme == "PRS" and s.bisymetrique)) and c <= 2:
            T = _interaction_plastique(b, A[ids], int(c))
            for t in [np.maximum(F[ids, 0], 0), np.maximum(-F[ids, 0], 0), *(A[ids, j] for j in (1, 2, 3)), *T]:
                if t.max() > 0:
                    garde.append(ids[int(np.argmax(t))])
            garde.append(ids[0])
            continue
        for sg in (0, 1):
            ids = np.flatnonzero((cl == c) & (signe == sg))
            if not len(ids):
                continue
            r = A[ids] / np.maximum(A[ids].max(0), 1e-300)
            reste = ids[np.argsort(-r.sum(1), kind="stable")]
            while len(reste):
                k = reste[0]
                garde.append(k)
                reste = reste[1:]
                reste = reste[(A[reste] > A[k]).any(1)]
    return np.unique(garde)


def _interaction_plastique(b: _Barre, A: np.ndarray, classe: int) -> list[np.ndarray]:
    """Taux de chaque ligne (N, Vy, Vz, Mt, My, Mz en valeur absolue) : interaction (6.41), flexions et efforts tranchants réduits. Formules identiques à `section`."""
    s, c, d, a, g0 = b.s, b.c, b.s.d, b.a, b.k.gamma_m0
    N, Vy, Vz, Mt, My, Mz = A.T
    fyd, tau = a.fy / g0, a.fy / math.sqrt(3) / g0
    if not c.It:
        tt = np.zeros(len(A))
    elif s.forme == "RHS":
        tt = Mt / (2 * (d["h"] - d["t"]) * (d["b"] - d["t"]) * d["t"])
    else:
        tt = Mt * s.t_max / c.It
    red = np.sqrt(np.maximum(0, 1 - tt / (1.25 * tau))) if s.ouverte else np.maximum(0, 1 - tt / tau)
    rho, us = [], []
    with np.errstate(divide="ignore", invalid="ignore"):
        for V, Av in ((Vz, c.Avz), (Vy, c.Avy)):
            u = np.where(V > 0, V / (Av * tau * red), 0)
            us.append(np.nan_to_num(u, nan=0.0, posinf=1e30))
            rho.append(np.where(u > 0.5, np.clip((2 * np.minimum(u, 1e6) - 1) ** 2, 0, 1), 0))
        W0 = c.Wply * fyd
        MyV = np.minimum(W0, (c.Wply - rho[0] * b.Aw() ** 2 / (4 * d["tw"])) * fyd) if "tw" in d else (1 - rho[0]) * W0
        MyV, MzV = np.maximum(MyV, 1e-9), np.maximum((1 - rho[1]) * c.Wplz * fyd, 1e-9)
        perdue = rho[0] * c.Avz + rho[1] * c.Avy
        AV = np.maximum(c.A - perdue, 1e-3 * c.A)
        n = N / (AV * fyd)
        if s.forme == "RHS":
            aw, af = (np.clip((AV - 2 * x * d["t"]) / AV, 0, 0.5) for x in (d["b"], d["h"]))
            al = be = np.where(1.13 * n**2 < 1, np.minimum(6.0, 1.66 / np.maximum(1 - 1.13 * n**2, 1e-12)), 6.0)
            My_, Mz_ = np.minimum(MyV, MyV * (1 - n) / (1 - 0.5 * aw)), np.minimum(MzV, MzV * (1 - n) / (1 - 0.5 * af))
        else:
            x = np.clip((AV - 2 * d["b"] * d["tf"]) / AV, 0, 0.5)
            al, be = 2.0, np.maximum(1.0, 5 * n)
            My_, Mz_ = np.minimum(MyV, MyV * (1 - n) / (1 - 0.5 * x)), np.where(n <= x, MzV, MzV * (1 - ((n - x) / (1 - x)) ** 2))
        t = np.where((My > 0) & (Mz > 0), (My / My_) ** al + (Mz / Mz_) ** be, My / My_ + Mz / Mz_)
    fort = n >= 1
    t = np.where(fort, 1e6 + n + My / MyV + Mz / MzV, np.maximum(n, np.nan_to_num(t, nan=1e30)))
    t = np.where(((N > 0).astype(int) + (My > 0) + (Mz > 0) >= 2) | ((N > 0) & (perdue > 0)), t, 0.0)  # l'interaction n'existe qu'à partir de deux efforts
    return [t, My / MyV, Mz / MzV, *us]




def domaine_corniere(reduite: bool, boulons: int, maintien: str, origine: str, entre_barres: bool, flechie: bool) -> tuple[str, str]:
    """Domaine d'emploi de BB.1.2(1)B : (« vérifié », « non vérifié » ou « non pris en charge », motif). Rien n'est supposé favorable à la place de l'utilisateur.

    Texte, lu dans l'adoption nationale bilingue ДСТУ-Н Б EN 1993-1-1:2010 (identique à l'EN 1993-1-1:2005 et AC:2009) : la règle vise les cornières employées comme barres de treillis. Les excentricités ne peuvent être
    négligées qu'à DEUX conditions : les membrures fournissent un maintien approprié aux bouts, ET les attaches une rigidité appropriée, soudées ou à deux boulons au moins. Avec un seul boulon, (2) : excentricité par 6.2.9, et Lcr = L."""
    if reduite:
        return "non pris en charge", "section de classe 4, partiellement efficace : le déplacement du centre de gravité de la section efficace ajoute une excentricité qui n'est pas calculée"
    if boulons == 1:
        return "non pris en charge", "un seul boulon à un bout au moins : l'excentricité est à prendre en compte par 6.2.9, avec Lcr = L (BB.1.2(2)), non programmé"
    if flechie:
        return "non pris en charge", "cornière aussi fléchie : flexion composée des cornières non programmée"
    if boulons < 1:
        return "non vérifié", "attaches des deux bouts non définies : définissez les goussets et leurs boulons"
    if not entre_barres:
        return "non vérifié", "un bout au moins n'arrive pas sur une autre barre : la règle vise les barres de treillis, tenues par leurs membrures"
    if maintien == "insuffisant":
        return "non pris en charge", "maintien en rotation des bouts déclaré insuffisant : BB.1.2(1)B ne s'applique pas"
    if maintien != "etabli" or not origine.strip():
        return "non vérifié", "maintien en rotation des bouts inconnu : deux boulons ne suffisent pas, les pièces d'appui doivent aussi s'opposer à la rotation. Renseignez-le, avec sa justification, dans les paramètres de la barre"
    return "vérifié", ""


def corniere_par_une_aile(s: Section, a: Acier, k: Coefficients, L: float, N: float, boulons: int, source: str = "", maintien: str = "inconnu", origine: str = "", entre_barres: bool = False, flechie: bool = False) -> Controle:
    """Cornière comprimée attachée par une aile, élancements efficaces de l'annexe BB.1.2(1)B : λeff,v = 0,35 + 0,7·λv ; λeff,y et λeff,z = 0,50 + 0,7·λ, axes parallèles aux ailes, puis 6.3.1 avec la courbe b (tableau 6.2). N en N, longueur d'épure L en mm.

    Hors du domaine vérifié, aucun taux n'est rendu."""
    nom, art = "Cornière comprimée attachée par une aile", "annexe BB.1.2"
    classe = classer(s, a, -s.c.A * a.fy, 0.0, 0.0)[0]
    reduite = classe > 3 and not (aire_efficace(s, a) or 0.0) >= s.c.A * (1 - 1e-9)  # de classe 4 mais entièrement efficace (EN 1993-1-5, 4.4) : ni perte d'aire, ni déplacement du centre de gravité
    domaine, motif = domaine_corniere(reduite, boulons, maintien, origine, entre_barres, flechie)
    l1 = math.pi * math.sqrt(a.E / a.fy)
    lam = {x: L / math.sqrt(i / s.c.A) / l1 for x, i in (("v", s.c.Iv), ("y", s.c.Iy), ("z", s.c.Iz))}
    donnees = {"NEd": (N / 1e3, "kN"), "L": (L / 1e3, "m"), "Boulons par bout": (boulons, "-"), "classe": (classe, "-"), **{f"λ̄{q}": (v, "-") for q, v in lam.items()}}
    if domaine != "vérifié":
        return Controle("corniere_excentree", nom, art, None, source=source, valeurs=donnees, motif=f"Domaine {domaine} : {motif}")
    eff = {x: (0.35 if x == "v" else 0.50) + 0.7 * v for x, v in lam.items()}
    axe = max(eff, key=eff.get)
    x = chi(eff[axe], 0.34)
    Nb = x * s.c.A * a.fy / k.gamma_m1
    return Controle("corniere_excentree", nom, art + "(1)B, 6.3.1", N / Nb, source=source, formule="NEd / (χ(λ̄eff)·A·fy/γM1), le plus grand des trois élancements efficaces",
                    valeurs={**donnees, **{f"λ̄eff,{q}": (v, "-") for q, v in eff.items()}, "α, courbe b": (0.34, "-"), "χ": (x, "-"), "Nb,Rd": (Nb / 1e3, "kN"), "γM1": (k.gamma_m1, "-")},
                    motif=f"Domaine vérifié sur déclaration : maintien en rotation des bouts établi par l'utilisateur ({origine.strip()}). Axe déterminant : {axe}.")


def verifier(s: Section, a: Acier, k: Coefficients, p: Parametres, efforts: list[Efforts], memoire: dict | None = None) -> Resultat:
    """Tous les contrôles, toutes combinaisons et abscisses. Un seul contrôle par genre est gardé : le plus défavorable.

    `memoire` : moments critiques déjà calculés pour cette section, cette longueur et ces conditions, partagés entre barres identiques.
    """
    b = _Barre(s, a, k, p)
    if memoire is not None:
        b._mcr = memoire
    pires: dict[str, Controle] = {}
    classe_max = 1

    def garder(c: Controle):
        garder_le_pire(pires, c)

    if efforts:
        F = np.concatenate([np.stack([ef.N, ef.Vy, ef.Vz, ef.Mt, ef.My, ef.Mz], 1) for ef in efforts])
        X = np.concatenate([ef.x for ef in efforts])
        qui = np.repeat(np.arange(len(efforts)), [len(ef.x) for ef in efforts])
        if not np.isfinite(F).all():
            raise DonneesInvalides("Efforts non finis : analyse inexploitable.")
        if s.forme in ("I", "IPN", "RHS", "CHS") and classer(s, a, -s.c.A * a.fy, 0.0, 0.0)[0] == 1:
            cl = np.ones(len(F), int)  # de classe 1 même entièrement comprimée
        else:
            cl = np.array([classer(s, a, *map(float, f))[0] for f in F[:, [0, 4, 5]]])
        classe_max = int(cl.max())
        for i in _stations_utiles(b, F, cl):
            for c in b.section(efforts[qui[i]].source, float(X[i]), *map(float, F[i]))[0]:
                garder(c)
    tordu, dit = b.torsion(efforts)
    for c in tordu:
        garder(c)
    for ef in efforts:
        cs, cl = b.stabilite(ef)
        classe_max = max(classe_max, cl)
        for c in cs:
            garder(c)
    if "tw" in s.d:  # voilement par cisaillement : EN 1993-1-1, 6.2.6(6)
        hw, tw = b.Aw() / s.d["tw"], s.d["tw"]
        if hw / tw > 72 * b.eps:
            garder(Controle("voilement", "Voilement de l'âme par cisaillement", "6.2.6(6)", None, motif="hw/tw dépasse 72·ε : l'EN 1993-1-5 s'applique, non programmée"))
    if s.t_max > 80:
        garder(Controle("epaisseur", "Épaisseur supérieure à 80 mm", "tableau 3.1", None, motif="limite d'élasticité non définie au tableau 3.1"))
    res = [f"Longueurs de flambement utilisées : Lcr,y = {p.Lcr_y / 1000:.2f} m, Lcr,z = {p.Lcr_z / 1000:.2f} m.".replace(".", ",", 2)]
    if p.par_combinaison:
        y, z = (max(x[i] for x in p.par_combinaison.values()) / 1000 for i in (0, 1))
        res[0] = res[0][:-1] + f" ; plus longues, jusqu'à {y:.2f} m et {z:.2f} m, sous {len(p.par_combinaison)} combinaison{'s' if len(p.par_combinaison) > 1 else ''} où l'ossature se déplace.".replace(".", ",", 2)
    if p.deversement is None:
        res.append("Déversement supposé empêché sur toute la longueur.")
    elif "libre" in (p.deversement.debut, p.deversement.fin) and s.deversable:
        res.append("Console : rotation et déplacement en travers supposés empêchés à l'encastrement, gauchissement libre." if "encastre_gauchi" in (p.deversement.debut, p.deversement.fin) else
                   "Console : rotation, déplacement en travers et gauchissement supposés empêchés à l'encastrement par l'assemblage et son support. Un gauchissement libre peut réduire Mcr de 40 %.")
    if p.Lcr_T is None and p.Lcr_z < p.L * (1 - 1e-6) and s.forme in ("I", "IPN", "PRS", "U", "UPN"):
        res.append("Longueur de flambement par torsion non saisie : toute la longueur de la barre, car un maintien latéral n'empêche pas la rotation.")
    if p.aire_nette is None and any(e.N.max(initial=0) > 2e-3 * s.c.A * a.fy for e in efforts):
        res.append("Aucune aire nette saisie : la résistance des sections percées (6.2.3(2)b) n'est pas vérifiée ici.")
    if p.flexion_negligee:
        res.append("Flexion négligée dans les contrôles de stabilité : " + p.flexion_negligee)
    if s.forme == "L" and any(e.N.min(initial=0) < -2e-3 * s.c.A * a.fy for e in efforts):
        pire = min(efforts, key=lambda e: e.N.min(initial=0))
        flechie = not p.flexion_negligee and any(max(np.abs(e.My).max(initial=0) / (s.c.Wely * a.fy), np.abs(e.Mz).max(initial=0) / (s.c.Welz * a.fy)) > FLEXION_PARASITE for e in efforts)
        c = corniere_par_une_aile(s, a, k, p.L, -float(pire.N.min()), p.boulons_aile, pire.source, p.maintien, p.origine_maintien, p.entre_barres, flechie)
        garder(c)
        if c.taux is not None:
            res.append(f"HYPOTHÈSE DE L'UTILISATEUR, cornière attachée par une aile : les pièces d'appui et les attaches s'opposent à la rotation des bouts (EN 1993-1-1, BB.1.2(1)B). Origine déclarée : {p.origine_maintien}. Le logiciel ne la contrôle pas.")
    if dit.get("couple"):
        res.append(f"Torsion : les attaches des bouts reprennent jusqu'à {dit['couple'] / 1e6:.2f} kN.m autour de l'axe de la barre. Ce couple n'est pas transmis au calcul des assemblages.".replace(".", ",", 1))
    if s.forme in ("RHS", "CHS"):
        res.append({"forme_a_froid": "Tube formé à froid : courbe de flambement c.", "": "Fabrication du tube non précisée au catalogue : courbe de flambement c, celle des tubes formés à froid."}.get(s.fabrication, "Tube fini à chaud : courbe de flambement a ou a0."))
    extremes = {}
    if efforts:
        extremes = {"N_min": float(F[:, 0].min()), "N_max": float(F[:, 0].max()), "My": float(np.abs(F[:, 4]).max()), "Mz": float(np.abs(F[:, 5]).max()), "Vz": float(np.abs(F[:, 2]).max()),
                    "Npl": s.c.A * a.fy, "Mt": dit.get("Mt", 0.0), "Mt_ouverte": dit.get("lim_t", math.inf), "Wy": s.c.Wely * a.fy, "Wz": s.c.Welz * a.fy,
                    "deverse": p.deversement is not None and s.deversable and not p.flexion_negligee and max(float(np.abs(F[:, 4]).max()) / (s.c.Wely * a.fy) if s.forme == "L" or s.c.Iz < s.c.Iy else 0.0, float(np.abs(F[:, 5]).max()) / (s.c.Welz * a.fy) if s.forme == "L" or s.c.Iz > s.c.Iy * (1 + 1e-6) else 0.0) > FLEXION_PARASITE}
    return Resultat(ordonner(completer(list(pires.values()), EXIGENCES, **extremes) if extremes else pires.values()), classe_max, res)
