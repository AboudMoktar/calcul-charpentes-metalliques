"""Semelles isolées et massifs rectangulaires : sol selon l'EN 1997-1:2004, béton armé selon l'EN 1992-1-1:2004.

Domaine : base horizontale, terrain horizontal et homogène sous la base, charge inclinée et excentrée, conditions drainées ou non drainées, actions statiques.
Toutes les caractéristiques du sol viennent de l'utilisateur. Une caractéristique absente rend « non vérifié » chaque contrôle qui en dépend : aucune n'est supposée.
Non traité : sols stratifiés, pentes, bases inclinées, butée du sol (négligée, côté sûr), tassements de consolidation et différentiels, pieux, longrines, séisme, recouvrement des tiges d'ancrage avec les barres du fût.

Repère de la base : x et y horizontaux, z vers le haut. Efforts au centre de la sous-face : V descendant positif ; Mx, My autour des axes. ex = My / V, ey = -Mx / V.
Unités : m, kN, kN.m, kPa ; diamètres, enrobages et aires d'acier en mm.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from ..domaine.erreurs import DonneesInvalides
from ..domaine.qualification import Controle, Methode, Statut, declarer

EC7, EC2 = "EN 1997-1:2004", "EN 1992-1-1:2004"
GAMMA_W = 9.81  # poids volumique de l'eau
GAMMA_C, GAMMA_S = 1.5, 1.15
HA = {8: 50.3, 10: 78.5, 12: 113.1, 14: 153.9, 16: 201.1, 20: 314.2, 25: 490.9, 32: 804.2}


@dataclass(frozen=True)
class Approche:
    """Coefficients partiels de l'annexe A. Les actions viennent des combinaisons ELU de la structure (jeu A1)."""

    nom: str
    phi: float = 1.0
    c: float = 1.0
    cu: float = 1.0
    Rv: float = 1.0
    Rh: float = 1.0
    poids: tuple[float, ...] = (1.0, 1.35)  # coefficients étudiés sur le poids de la fondation, favorable puis défavorable


APPROCHES = {
    "1": Approche("Approche 1 (A1 + M1 + R1, puis A2 + M2 + R1)"),
    "2": Approche("Approche 2 (A1 + M1 + R2)", Rv=1.4, Rh=1.1),
    "3": Approche("Approche 3 (A1 + M2 + R3)", phi=1.25, c=1.25, cu=1.4),
}
A1C2 = Approche("Approche 1, combinaison 2 (A2 + M2 + R1)", phi=1.25, c=1.25, cu=1.4, poids=(1.0,))  # charges du jeu C : combinaisons de type GEO


@dataclass(frozen=True)
class Terrain:
    """Valeurs caractéristiques. None : inconnue."""

    gamma: float | None = None  # au-dessus de la nappe
    gamma_sat: float | None = None
    phi: float | None = None  # φ', degrés
    c: float | None = None  # c', kPa
    cu: float | None = None  # cohésion non drainée, kPa
    delta: float | None = None  # frottement béton-sol, degrés
    nappe: float | None = None  # profondeur sous le terrain ; None : déclarée absente
    resistance: float | None = None  # σRd donnée par le rapport géotechnique, kPa, à l'ELU
    E: float | None = None  # module d'élasticité, MPa
    nu: float | None = None

    def __post_init__(self):
        for nom, v, lo, hi in (("poids volumique", self.gamma, 10, 27), ("poids volumique saturé", self.gamma_sat, 14, 28), ("angle de frottement φ'", self.phi, 0, 50), ("cohésion c'", self.c, 0, 1000), ("cohésion non drainée cu", self.cu, 1, 2000),
                               ("frottement béton-sol δ", self.delta, 0, 45), ("résistance du sol", self.resistance, 10, 20000), ("module E", self.E, 0.5, 100000), ("coefficient de Poisson", self.nu, 0, 0.5)):
            if v is not None and not lo <= v <= hi:
                raise DonneesInvalides(f"Sol : {nom} attendu entre {lo:g} et {hi:g}.")
        if self.nappe is not None and self.nappe < 0:
            raise DonneesInvalides("Sol : la profondeur de la nappe est comptée vers le bas depuis le terrain, positive.")


@dataclass(frozen=True)
class Semelle:
    Bx: float
    By: float
    h: float
    D: float  # de la sous-face au terrain fini
    ax: float  # aire chargée : fût en béton, ou platine posée directement sur la semelle
    ay: float
    nux: float  # nu de la section de flexion : fût, ou profilé en acier sous une platine
    nuy: float
    hf: float = 0.0  # hauteur du fût au-dessus de la semelle ; 0 : sans fût
    dx: float = 0.0  # décalage de l'axe du poteau par rapport au centre de la semelle
    dy: float = 0.0
    fck: float = 25.0
    gamma_b: float = 25.0  # béton armé (EN 1991-1-1, tableau A.1)
    # nappes de barres, diamètre et espacement en mm ; 0 : absente. x : barres parallèles à x
    phix: float = 0.0
    sx: float = 0.0
    phiy: float = 0.0
    sy: float = 0.0
    phixs: float = 0.0  # nappe supérieure
    sxs: float = 0.0
    phiys: float = 0.0
    sys: float = 0.0
    fyk: float = 500.0
    enrobage: float = 50.0
    crochets: bool = False
    fut_n: int = 0  # barres longitudinales du fût, multiple de 4, réparties sur les quatre faces
    fut_phi: float = 0.0
    fut_cadre: float = 0.0
    fut_esp: float = 0.0

    def __post_init__(self):
        if min(self.Bx, self.By, self.h, self.D, self.ax, self.ay, self.nux, self.nuy) <= 0 or self.hf < 0:
            raise DonneesInvalides("Fondation : les dimensions doivent être positives.")
        for B, a, d in ((self.Bx, self.ax, self.dx), (self.By, self.ay, self.dy)):
            if a / 2 + abs(d) > B / 2 + 1e-9:
                raise DonneesInvalides("Fondation : le fût ou la platine déborde de la semelle.")
        if self.nux > self.ax + 1e-9 or self.nuy > self.ay + 1e-9:
            raise DonneesInvalides("Fondation : le profilé est plus grand que sa platine.")
        if self.fut_n and (self.fut_n % 4 or self.fut_n < 4):
            raise DonneesInvalides("Fût : le nombre de barres est un multiple de 4.")
        if not 12 <= self.fck <= 50:
            raise DonneesInvalides("Fondation : fck attendu entre 12 et 50 MPa.")

    @property
    def A(self) -> float:
        return self.Bx * self.By

    def poids_beton(self) -> float:
        return self.gamma_b * (self.A * self.h + self.ax * self.ay * self.hf)

    def poids_terre(self, t: Terrain) -> float | None:
        """Terre au-dessus des débords, eau comprise s'il y en a (la poussée de l'eau est comptée à part)."""
        e = max(0.0, self.D - self.h)
        if not e:
            return 0.0
        if t.gamma is None:
            return None
        noye = 0.0 if t.nappe is None else min(e, max(0.0, e - t.nappe))
        if noye and t.gamma_sat is None:
            return None
        return (self.A - self.ax * self.ay) * (t.gamma * (e - noye) + (t.gamma_sat or 0.0) * noye)

    def poussee_eau(self, t: Terrain) -> float:
        return 0.0 if t.nappe is None else GAMMA_W * self.A * max(0.0, self.D - t.nappe)


@dataclass(frozen=True)
class Charge:
    """Action du poteau en tête de fondation, repère de la base. V descendant positif. Vg : part de V due aux actions permanentes, à coefficient 1,0."""

    nom: str
    V: float
    Hx: float = 0.0
    Hy: float = 0.0
    Mx: float = 0.0
    My: float = 0.0
    Vg: float = 0.0


def a_la_base(s: Semelle, c: Charge, W: float, U: float = 0.0) -> tuple[float, float, float]:
    """(V, Mx, My) au centre de la sous-face, poids W et poussée de l'eau U compris."""
    z = s.h + s.hf
    return c.V + W - U, c.Mx - s.dy * c.V - z * c.Hy, c.My + z * c.Hx + s.dx * c.V


# ------------------------------------------------------------------ sol


def facteurs_portance(phi: float) -> tuple[float, float, float]:
    """Nq, Nc, Nγ (annexe D, D.4), φ' en degrés. Base rugueuse."""
    t = math.tan(math.radians(phi))
    Nq = math.exp(math.pi * t) * math.tan(math.pi / 4 + math.radians(phi) / 2) ** 2
    return Nq, (Nq - 1) / t if t > 1e-9 else math.pi + 2, 2 * (Nq - 1) * t


def portance_drainee(phi: float, c: float, gamma: float, q: float, Bx: float, By: float, V: float, Hx: float, Hy: float) -> tuple[float, dict[str, tuple[float, str]]]:
    """Résistance R/A' en kPa (D.4) pour la surface comprimée Bx × By. φ', c' : valeurs déjà divisées par leurs coefficients."""
    B, L = min(Bx, By), max(Bx, By)
    t, s_ = math.tan(math.radians(phi)), math.sin(math.radians(phi))
    Nq, Nc, Ng = facteurs_portance(phi)
    H = math.hypot(Hx, Hy)
    HB, HL = (abs(Hx), abs(Hy)) if Bx <= By else (abs(Hy), abs(Hx))
    mB, mL = (2 + B / L) / (1 + B / L), (2 + L / B) / (1 + L / B)
    m = mB if H < 1e-9 else mL * (HL / H) ** 2 + mB * (HB / H) ** 2
    sq, sg = 1 + B / L * s_, 1 - 0.3 * B / L
    if t > 1e-9:
        sc = (sq * Nq - 1) / (Nq - 1)
        u = 1 - H / (V + B * L * c / t)
        if u <= 0:
            return 0.0, {"H": (H, "kN"), "V": (V, "kN")}
        iq, ig = u**m, u ** (m + 1)
        ic = iq - (1 - iq) / (Nc * t)
    else:
        raise DonneesInvalides("Portance drainée : φ' doit être positif. Employez la cohésion non drainée pour un sol sans frottement.")
    R = c * Nc * sc * max(ic, 0.0) + q * Nq * sq * iq + 0.5 * gamma * B * Ng * sg * ig
    return R, {"Nq": (Nq, "-"), "Nc": (Nc, "-"), "Nγ": (Ng, "-"), "sq": (sq, "-"), "sc": (sc, "-"), "sγ": (sg, "-"), "m": (m, "-"), "iq": (iq, "-"), "ic": (ic, "-"), "iγ": (ig, "-"), "q'": (q, "kPa")}


def portance_non_drainee(cu: float, q: float, Bx: float, By: float, H: float) -> tuple[float, dict[str, tuple[float, str]]]:
    """Résistance R/A' en kPa (D.3)."""
    A, k = Bx * By, 1 - H / (Bx * By * cu)
    if k < 0:
        return 0.0, {"H": (H, "kN"), "A'·cu": (A * cu, "kN")}
    sc, ic = 1 + 0.2 * min(Bx, By) / max(Bx, By), 0.5 * (1 + math.sqrt(k))
    return (math.pi + 2) * cu * sc * ic + q, {"sc": (sc, "-"), "ic": (ic, "-"), "q": (q, "kPa"), "cu": (cu, "kPa")}


def coefficient_tassement(L_B: float) -> float:
    """Tassement au centre d'un rectangle souple uniformément chargé sur un massif élastique semi-infini : s = q·B·(1 - ν²)/E·I. Intégration de Boussinesq."""
    m = max(L_B, 1.0)
    r = math.hypot(1, m)
    return 2 / math.pi * (m * math.log((1 + r) / m) + math.log(m + r))


def _sol(s: Semelle, t: Terrain, ap: Approche, c: Charge, W0: float, U: float) -> list[Controle]:
    r: list[Controle] = []
    sans = lambda code, nom, art, motif: Controle(code, nom, f"{EC7}, {art}", None, c.nom, motif=motif)  # noqa: E731
    # excentricité et renversement : poids réduit à 0,9, action permanente du poteau de même (EQU, tableau A.1)
    V9, Mx9, My9 = a_la_base(s, Charge(c.nom, c.V - 0.1 * max(c.Vg, 0.0), c.Hx, c.Hy, c.Mx, c.My), 0.9 * W0, U)
    if V9 <= 0:
        r.append(Controle("renversement", "Renversement", f"{EC7}, 2.4.7.2", math.inf, c.nom, formule="la fondation se soulève"))
    else:
        t9 = max(abs(My9) / V9 / (s.Bx / 2), abs(Mx9) / V9 / (s.By / 2))
        r.append(Controle("renversement", "Renversement autour d'une arête", f"{EC7}, 2.4.7.2, tableau A.1 (EQU)", t9, c.nom, formule="e / (B/2), actions permanentes favorables × 0,9", valeurs={"V": (V9, "kN"), "ex": (My9 / V9, "m"), "ey": (-Mx9 / V9, "m")}))
    # soulèvement
    N = c.V - 0.1 * max(c.Vg, 0.0)
    if N >= 0 and U <= 0:
        r.append(Controle("soulevement", "Soulèvement", f"{EC7}, 2.4.7.4", None, c.nom, sans_objet="le poteau reste comprimé et la nappe est sous la base"))
    else:
        r.append(Controle("soulevement", "Soulèvement", f"{EC7}, 2.4.7.4, tableau A.15", (max(-N, 0.0) + U) / (0.9 * W0 + max(N, 0.0)), c.nom, formule="(traction + poussée de l'eau) / (0,9·poids)", valeurs={"Vdst": (max(-N, 0.0) + U, "kN"), "Gstb": (0.9 * W0, "kN")}))
    H = math.hypot(c.Hx, c.Hy)
    # glissement : poids favorable
    V, Mx, My = a_la_base(s, c, W0, U)
    Bx1 = By1 = 0.0
    if V > 0:
        Bx1, By1 = s.Bx - 2 * abs(My / V), s.By - 2 * abs(Mx / V)
    if H < 1e-6:
        r.append(Controle("glissement", "Glissement", f"{EC7}, 6.5.3", None, c.nom, sans_objet="aucun effort horizontal"))
    elif t.delta is None and t.cu is None:
        r.append(sans("glissement", "Glissement", "6.5.3", "frottement béton-sol δ et cohésion non drainée non fournis"))
    elif V <= 0 or min(Bx1, By1) <= 0:
        r.append(Controle("glissement", "Glissement", f"{EC7}, 6.5.3", math.inf, c.nom, formule="la base n'est plus comprimée"))
    else:
        if t.delta is not None:
            R = V * math.tan(math.radians(t.delta)) / ap.phi / ap.Rh
            r.append(Controle("glissement", "Glissement, conditions drainées", f"{EC7}, 6.5.3(8), (6.3a)", H / R if R else math.inf, c.nom, formule="Hd / (V'd·tan δd / γR;h)", valeurs={"Hd": (H, "kN"), "V'd": (V, "kN"), "Rd": (R, "kN")}))
        if t.cu is not None:
            R = min(Bx1 * By1 * t.cu / ap.cu / ap.Rh, 0.4 * V)
            r.append(Controle("glissement_nd", "Glissement, conditions non drainées", f"{EC7}, 6.5.3(11) et (12)", H / R, c.nom, formule="Hd / min(A'·cu;d / γR;h ; 0,4·Vd)", valeurs={"Hd": (H, "kN"), "Rd": (R, "kN")}))
    # portance : poids favorable et défavorable
    pires: dict[str, tuple[Controle, float]] = {}

    def garder(x):
        if x.code not in pires or x.taux > pires[x.code][1]:
            pires[x.code] = (x, x.taux)

    for gG in ap.poids:
        V, Mx, My = a_la_base(s, c, gG * W0, U)
        if V <= 0:
            continue
        ex, ey = My / V, -Mx / V
        base = {"V": (V, "kN"), "ex": (ex, "m"), "ey": (ey, "m")}
        te = max(abs(ex) / (s.Bx / 3), abs(ey) / (s.By / 3))
        x = Controle("excentricite", "Excentricité de la charge", f"{EC7}, 6.5.4(1)", te if te <= 1 else None, c.nom, formule="e / (B/3)", valeurs=base,
                     motif="" if te <= 1 else f"e atteint {te / 3:.2f}·B, plus du tiers : l'EN 1997-1 exige des précautions particulières (tolérances, valeurs de calcul revues)".replace(".", ",", 1))
        if "excentricite" not in pires or te > pires["excentricite"][1]:
            pires["excentricite"] = (x, te)
        Bx1, By1 = s.Bx - 2 * abs(ex), s.By - 2 * abs(ey)
        if min(Bx1, By1) <= 0:
            garder(Controle("portance", "Portance du sol", f"{EC7}, 6.5.2", math.inf, c.nom, formule="la charge sort de la base", valeurs=base))
            continue
        base = {"V": (V, "kN"), "ex": (ex, "m"), "ey": (ey, "m"), "B'x": (Bx1, "m"), "B'y": (By1, "m")}
        p = V / (Bx1 * By1)
        if t.resistance is not None:
            garder(Controle("portance", "Portance du sol, résistance du rapport géotechnique", f"{EC7}, 6.5.2.4", p / t.resistance, c.nom, formule="V / (A'·σRd)", valeurs={**base, "V/A'": (p, "kPa"), "σRd": (t.resistance, "kPa")}))
            continue
        # contrainte du terrain à côté de la semelle : totale, puis effective
        qt = qe = ge = None
        if t.gamma is not None:
            noye = 0.0 if t.nappe is None else max(0.0, s.D - t.nappe)
            if not noye or t.gamma_sat is not None:
                qt = t.gamma * (s.D - noye) + (t.gamma_sat or 0) * noye
                qe = qt - GAMMA_W * noye
            if t.nappe is None or t.nappe >= s.D + min(s.Bx, s.By):
                ge = t.gamma
            elif t.gamma_sat is not None:
                ge = t.gamma_sat - GAMMA_W  # nappe à moins d'une largeur sous la base : sol déjaugé, côté sûr
        if t.phi and t.c is not None and qe is not None and ge is not None:
            R, v = portance_drainee(math.degrees(math.atan(math.tan(math.radians(t.phi)) / ap.phi)), t.c / ap.c, ge, qe, Bx1, By1, V, c.Hx, c.Hy)
            garder(Controle("portance", "Portance du sol, conditions drainées", f"{EC7}, 6.5.2 et annexe D.4", p * ap.Rv / R if R else math.inf, c.nom, formule="V / (A'·Rk / γR;v)", valeurs={**base, "V/A'": (p, "kPa"), "R/A'": (R / ap.Rv, "kPa"), **v}))
        if t.cu is not None and qt is not None:
            R, v = portance_non_drainee(t.cu / ap.cu, qt, Bx1, By1, H)
            garder(Controle("portance_nd", "Portance du sol, conditions non drainées", f"{EC7}, 6.5.2 et annexe D.3", (V + U) / (Bx1 * By1) * ap.Rv / R if R else math.inf, c.nom, formule="V / (A'·Rk / γR;v)", valeurs={**base, "R/A'": (R / ap.Rv, "kPa"), **v}))
    if not {"portance", "portance_nd"} & set(pires):
        if a_la_base(s, c, 1.35 * W0, U)[0] <= 0:
            r.append(Controle("portance", "Portance du sol", f"{EC7}, 6.5.2", None, c.nom, sans_objet="la base n'est pas comprimée sous cette combinaison"))
        else:
            r.append(sans("portance", "Portance du sol", "6.5.2", "il faut φ', c' et le poids volumique du sol, ou cu et ce poids, ou la résistance donnée par le rapport géotechnique"))
    return [*r, *(x for x, _ in pires.values())]


# ------------------------------------------------------------------ pression sous une base rigide


_N = 60
_u = (np.arange(_N) + 0.5) / _N - 0.5


class Pression:
    """Pression linéaire sous une base rigide, sans traction (EN 1997-1, 6.8(2)) : p = max(0, a + b·x + c·y)."""

    def __init__(self, Bx: float, By: float, V: float, Mx: float, My: float):
        self.Bx, self.By = Bx, By
        self.X, self.Y = np.meshgrid(_u * Bx, _u * By, indexing="ij")
        self.dA = Bx * By / _N**2
        but = np.array([V, My, -Mx])
        if V <= 0 or abs(My) >= V * Bx / 2 * 0.995 or abs(Mx) >= V * By / 2 * 0.995:
            raise DonneesInvalides("la charge sort de la base")
        base = np.stack([np.ones_like(self.X), self.X, self.Y])
        k = np.array([V / (Bx * By), 12 * My / (Bx**3 * By), -12 * Mx / (By**3 * Bx)])
        ech = np.array([V, V * Bx, V * By])
        for _ in range(200):
            p = np.tensordot(k, base, 1)
            on = p > 0
            f = np.array([(p * on * b).sum() for b in base]) * self.dA - but
            if (np.abs(f) < 1e-7 * ech).all():
                break
            J = np.einsum("aij,bij,ij->ab", base, base, on) * self.dA
            try:
                d = np.linalg.solve(J, f)
            except np.linalg.LinAlgError:
                raise DonneesInvalides("la zone comprimée sous la base est trop réduite") from None
            pas = 1.0
            e0 = np.abs(f / ech).max()
            while pas > 1e-3:  # recul tant que l'écart ne diminue pas
                q = np.maximum(0, np.tensordot(k - pas * d, base, 1))
                if np.abs((np.array([(q * b).sum() for b in base]) * self.dA - but) / ech).max() < e0:
                    break
                pas /= 2
            k = k - pas * d
        else:
            raise DonneesInvalides("la répartition des pressions sous la base n'a pas été trouvée")
        self.k, self.p = k, np.maximum(0, np.tensordot(k, base, 1))
        self.part = float((self.p > 0).mean())

    @property
    def maxi(self) -> float:
        a, b, c = self.k
        return float(a + abs(b) * self.Bx / 2 + abs(c) * self.By / 2)

    def debord(self, axe: str, sens: int, xf: float) -> tuple[float, float]:
        """(effort, moment à la section xf) des pressions au-delà de xf, sur toute la largeur. La maille coupée compte pour sa part."""
        X, B = (self.X, self.Bx) if axe == "x" else (self.Y, self.By)
        pas = B / _N
        g, d = np.maximum(sens * X - pas / 2, sens * xf), sens * X + pas / 2
        l = np.maximum(0, d - g) / pas  # noqa: E741
        m = np.where(l > 0, (g + d) / 2 - sens * xf, 0.0)
        F = self.p * l * self.dA
        return float(F.sum()), float((F * m).sum())

    def dans(self, x0: float, y0: float, ax: float, ay: float, a: float) -> float:
        """Résultante des pressions dans le contour à la distance a (coins arrondis) d'un rectangle ax × ay centré en (x0, y0). Une maille coupée compte pour sa part."""
        dx, dy = np.maximum(0, np.abs(self.X - x0) - ax / 2), np.maximum(0, np.abs(self.Y - y0) - ay / 2)
        r = np.hypot(dx, dy)
        pas = (dx * self.Bx + dy * self.By) / np.maximum(r, 1e-12) / _N  # largeur de la maille dans la direction du contour
        w = np.where(r > 0, np.clip((a - r) / np.maximum(pas, 1e-12) + 0.5, 0, 1), 1.0)
        return float((self.p * w).sum() * self.dA)


# ------------------------------------------------------------------ béton armé


def fctm(fck: float) -> float:
    return 0.3 * fck ** (2 / 3)


def moment_resistant(As: float, b: float, d: float, fck: float, fyk: float) -> tuple[float, float]:
    """(MRd en kN.m, x/d) d'une section rectangulaire simplement armée, diagramme rectangulaire (3.1.7). As mm², b et d en m."""
    fcd, fyd = fck / GAMMA_C, fyk / GAMMA_S
    x = As * fyd / (0.8 * b * 1e3 * fcd)  # mm
    return As * fyd * (d * 1e3 - 0.4 * x) / 1e6, x / (d * 1e3)


def As_minimale(b: float, d: float, fck: float, fyk: float) -> float:
    return max(0.26 * fctm(fck) / fyk, 0.0013) * b * d * 1e6


def vRdc(d: float, rho: float, fck: float) -> float:
    """Contrainte de cisaillement résistante sans armature d'effort tranchant, MPa (6.2.2 et 6.4.4). d en m."""
    k = min(2.0, 1 + math.sqrt(0.2 / d))
    return max(0.18 / GAMMA_C * k * (100 * min(rho, 0.02) * fck) ** (1 / 3), 0.035 * k**1.5 * math.sqrt(fck))


def _k_moment(r: float) -> float:
    return float(np.interp(r, [0.5, 1.0, 2.0, 3.0], [0.45, 0.60, 0.70, 0.80]))  # tableau 6.1


def _contour_reduit(s: Semelle, a: float) -> float:
    """Longueur du contour situé à la distance a du nu du poteau, limitée à ce qui tombe dans la semelle ; les bords libres ne comptent pas."""
    x, y = s.ax / 2, s.ay / 2
    th = np.linspace(0, np.pi / 2, 61)
    quart = np.concatenate([np.stack([np.full(40, x + a), np.linspace(0, y, 40)], 1), np.stack([x + a * np.cos(th), y + a * np.sin(th)], 1), np.stack([np.linspace(x, 0, 40), np.full(40, y + a)], 1)])
    total = 0.0
    for sx in (1, -1):
        for sy in (1, -1):
            p = quart * [sx, sy] + [s.dx, s.dy]
            m, L = (p[1:] + p[:-1]) / 2, np.linalg.norm(np.diff(p, axis=0), axis=1)
            total += float(L[(np.abs(m[:, 0]) < s.Bx / 2) & (np.abs(m[:, 1]) < s.By / 2)].sum())
    return total


def poinconnement(s: Semelle, pr: Pression, V: float, Mx: float, My: float, dm: float, rho: float) -> tuple[float, dict]:
    """Contours de contrôle jusqu'à 2d du nu (6.4.4(2)). V, Mx, My : action du poteau au niveau du plan moyen de la semelle. Pressions nettes du poids. Rend (taux, valeurs)."""
    v0, net = vRdc(dm, rho, s.fck), 0.0
    pire = (0.0, {})
    brut = pr.p.sum() * pr.dA
    corr = V / brut if brut > 0 else 0.0  # la réaction nette équilibre l'effort du poteau : le poids propre ne poinçonne pas
    # nu du poteau
    u0 = 2 * (s.ax + s.ay)
    vmax = 0.4 * 0.6 * (1 - s.fck / 250) * s.fck / GAMMA_C
    jx, jy = s.Bx / 2 - abs(s.dx) - s.ax / 2, s.By / 2 - abs(s.dy) - s.ay / 2  # du nu du poteau au bord le plus proche
    nu = u0  # poteau de rive ou d'angle, à moins de d d'un bord : 6.4.5(3)
    if jx < dm and jy < dm:
        nu = min(s.ax + s.ay, 3 * dm)
    elif jx < dm:
        nu = min(s.ay + 2 * s.ax, s.ay + 3 * dm)
    elif jy < dm:
        nu = min(s.ax + 2 * s.ay, s.ax + 3 * dm)
    v = V / (nu * dm) / 1e3
    e = 1 + 1.8 * math.hypot(My / V / (s.ay + 4 * dm), Mx / V / (s.ax + 4 * dm)) if V > 0 else 1.0
    pire = (v * e / vmax, {"vEd au nu": (v * e, "MPa"), "vRd,max": (vmax, "MPa")})
    # au-delà, le contour est sorti de la semelle par ses quatre côtés : il ne coupe plus que des coins et n'entoure plus le poteau. Ces coins sont vérifiés en console, à la flexion et à l'effort tranchant
    loin = max(s.Bx / 2 + abs(s.dx) - s.ax / 2, s.By / 2 + abs(s.dy) - s.ay / 2)
    for a in np.linspace(0.25, 2.0, 15) * dm:
        if a >= loin:
            break
        net = corr * pr.dans(s.dx, s.dy, s.ax, s.ay, a)
        Vr = V - net
        if Vr <= 0:
            break
        u = min(u0 + 2 * math.pi * a, _contour_reduit(s, a))  # près d'un bord, le contour s'y arrête (6.4.2(4)) : le plus court des deux
        if u <= 0:
            break
        W = lambda c1, c2: c1**2 / 2 + c1 * c2 + 2 * c2 * a + 4 * a**2 + math.pi * a * c1  # (6.41), au contour a  # noqa: E731, B023
        k = 1 + _k_moment(s.ax / s.ay) * abs(My) / Vr * (u0 + 2 * math.pi * a) / W(s.ax, s.ay) + _k_moment(s.ay / s.ax) * abs(Mx) / Vr * (u0 + 2 * math.pi * a) / W(s.ay, s.ax)
        vE, vR = Vr / (u * dm) * k / 1e3, v0 * 2 * dm / a
        if vE / vR > pire[0]:
            pire = (vE / vR, {"a": (a, "m"), "u": (u, "m"), "VEd,red": (Vr, "kN"), "vEd": (vE, "MPa"), "vRd": (vR, "MPa")})
    return pire


def _beton(s: Semelle, c: Charge, W0: float, U: float, terre: float) -> list[Controle]:
    r: list[Controle] = []
    arme = s.phix > 0 and s.phiy > 0
    phim = max(s.phix, 0.0), max(s.phiy, 0.0)
    dx_, dy_ = s.h - (s.enrobage + phim[0] / 2) / 1e3, s.h - (s.enrobage + phim[0] + phim[1] / 2) / 1e3
    if min(dx_, dy_) <= 0.05:
        raise DonneesInvalides("Fondation : semelle trop mince pour son enrobage et ses barres.")
    fctd = 0.8 * 0.7 * fctm(s.fck) / GAMMA_C  # béton non armé (12.3.1)
    for gG in (1.0, 1.35):
        V, Mx, My = a_la_base(s, c, gG * W0, U)
        poids = gG * (s.gamma_b * s.h + terre / (s.A - s.ax * s.ay)) - U / s.A  # sur un débord, descendante
        try:
            pr = Pression(s.Bx, s.By, V, Mx, My) if V > 0 else None
        except DonneesInvalides as e:
            r.append(Controle("flexion_inf", "Flexion de la semelle", f"{EC2}, 6.1", math.inf, c.nom, formule=f"{e}"))
            continue
        for axe, B, larg, nu, dec, d, ph, esp, phs, esps, nom in (("x", s.Bx, s.By, s.nux, s.dx, dx_, s.phix, s.sx, s.phixs, s.sxs, "selon X"), ("y", s.By, s.Bx, s.nuy, s.dy, dy_, s.phiy, s.sy, s.phiys, s.sys, "selon Y")):
            As = HA.get(int(ph), math.pi / 4 * ph**2) * larg * 1e3 / esp if ph and esp else 0.0
            Ass = HA.get(int(phs), math.pi / 4 * phs**2) * larg * 1e3 / esps if phs and esps else 0.0
            for sens in (1, -1):
                xf = dec + sens * nu / 2
                a = sens * (sens * B / 2 - xf)
                F, M = pr.debord(axe, sens, xf) if pr else (0.0, 0.0)
                Mn = M - poids * larg * a**2 / 2
                val = {"MEd": (Mn, "kN.m"), "débord": (a, "m")}
                if arme:
                    MR, xd = moment_resistant(As, larg, d, s.fck, s.fyk)
                    if xd > 0.45:
                        MR = 0.0
                    r.append(Controle("flexion_inf_" + axe, f"Flexion {nom}, nappe inférieure", f"{EC2}, 6.1", max(Mn, 0.0) / MR if MR else math.inf, c.nom, formule="MEd / MRd, au nu du poteau", valeurs={**val, "MRd": (MR, "kN.m"), "As": (As, "mm²"), "d": (d, "m")}))
                elif Mn > 0:
                    sg = Mn / (larg * a**2 / 2)  # pression uniforme équivalente
                    r.append(Controle("massif_" + axe, f"Massif non armé {nom}", f"{EC2}, 12.9.3", math.sqrt(3 * sg / 1e3 / fctd) / (0.85 * s.h / a), c.nom, formule="√(3·σgd/fctd) / (0,85·hF/a)", valeurs={**val, "σgd": (sg, "kPa"), "fctd": (fctd, "MPa"), "hF/a": (s.h / a, "-")}))
                if Mn < -1e-6:  # la terre et le béton pèsent sur un débord que le sol ne soutient plus
                    if Ass:
                        MR = moment_resistant(Ass, larg, d, s.fck, s.fyk)[0]
                        r.append(Controle("flexion_sup_" + axe, f"Flexion {nom}, nappe supérieure", f"{EC2}, 6.1", -Mn / MR, c.nom, formule="MEd / MRd, au nu du poteau", valeurs={**val, "MRd": (MR, "kN.m"), "As": (Ass, "mm²")}))
                    else:
                        MR = fctd * larg * (s.h - 0.05) ** 2 / 6 * 1e3
                        r.append(Controle("flexion_sup_" + axe, f"Flexion {nom}, face supérieure sans armature", f"{EC2}, 12.6.1", -Mn / MR, c.nom, formule="MEd / (fctd,pl·b·h²/6)", valeurs={**val, "MRd": (MR, "kN.m")}))
                if arme and a > d:
                    F2, _ = pr.debord(axe, sens, xf + sens * d) if pr else (0.0, 0.0)
                    VE = abs(F2 - poids * larg * (a - d))
                    vR = vRdc(d, (As if F2 >= poids * larg * (a - d) else Ass) / (larg * d * 1e6), s.fck)
                    r.append(Controle("tranchant_" + axe, f"Effort tranchant {nom}, à d du nu", f"{EC2}, 6.2.2", VE / (vR * larg * d * 1e3), c.nom, formule="VEd / VRd,c", valeurs={"VEd": (VE, "kN"), "VRd,c": (vR * larg * d * 1e3, "kN")}))
                if arme and pr:
                    r.append(_ancrage_barres(s, pr, axe, sens, xf, a, larg, d, ph, As, nu, c.nom))
        if arme and pr and c.V > 0:
            z = s.hf + s.h / 2
            rho = math.sqrt(HA.get(int(s.phix), 0) / (s.sx * dx_ * 1e3) * HA.get(int(s.phiy), 0) / (s.sy * dy_ * 1e3))
            tx, v = poinconnement(s, pr, c.V, c.Mx - z * c.Hy, c.My + z * c.Hx, (dx_ + dy_) / 2, rho)
            r.append(Controle("poinconnement", "Poinçonnement", f"{EC2}, 6.4.3 à 6.4.5", tx, c.nom, formule="vEd / vRd, contour le plus défavorable jusqu'à 2d", valeurs=v))
    if not any(x.code == "poinconnement" for x in r):
        r.append(Controle("poinconnement", "Poinçonnement", f"{EC2}, 6.4", None, c.nom, sans_objet="le poteau n'est pas comprimé" if arme else "massif non armé : la hauteur relative du débord en tient lieu (12.9.3)"))
    return r


def _ancrage_barres(s, pr, axe, sens, xf, a, larg, d, ph, As, nu, source) -> Controle:
    """Barres inférieures ancrées au-delà de la première fissure, prise à h/2 du bord (9.8.2.2)."""
    x = min(s.h / 2, a)
    R, _ = pr.debord(axe, sens, xf + sens * (a - x))
    ze, zi = a + 0.15 * nu - x / 2, 0.9 * d
    sd = R * 1e3 * ze / zi / As  # MPa
    fbd = 2.25 * min(1.0, (132 - ph) / 100) * 0.7 * fctm(s.fck) / GAMMA_C  # bonnes conditions, barres en partie basse (8.4.2)
    lb = ph / 4 * sd / fbd
    besoin = max((0.7 if s.crochets else 1.0) * lb, 0.3 * lb, 10 * ph, 100.0)
    dispo = x * 1e3 - s.enrobage
    return Controle("ancrage_barres_" + axe, f"Ancrage des barres inférieures selon {axe.upper()}", f"{EC2}, 9.8.2.2 et 8.4", besoin / dispo if dispo > 0 and sd <= s.fyk / GAMMA_S else math.inf, source,
                    formule="lbd / longueur disponible à h/2 du bord" + (", crochets" if s.crochets else ""), valeurs={"Fs": (R * ze / zi, "kN"), "lbd": (besoin, "mm"), "disponible": (dispo, "mm")})


def moment_fut(N: float, a: float, b: float, As: float, c: float, fck: float, fyk: float) -> float:
    """MRd en kN.m d'une section a (dans le plan du moment) × b, As mm² sur chacune des deux faces, à c m du bord, sous N compression positive en kN (6.1).

    Diagramme rectangulaire du béton (0,8·x ; fcd), acier élastique puis parfaitement plastique, déformation ultime du béton de 3,5 ‰."""
    fcd, fyd, d = fck / GAMMA_C, fyk / GAMMA_S, a - c

    def bilan(x: float) -> tuple[float, float]:
        y = min(0.8 * x, a)
        Fc = y * b * fcd * 1e3
        s1 = max(-fyd, min(fyd, 700 * (x - c) / x)) - (fcd if c < y else 0.0)  # acier comprimé, béton déplacé déduit
        s2 = max(-fyd, min(fyd, 700 * (x - d) / x))
        F1, F2 = As * s1 / 1e3, As * s2 / 1e3
        return Fc + F1 + F2, Fc * (a / 2 - y / 2) + F1 * (a / 2 - c) - F2 * (a / 2 - c)

    lo, hi = 1e-6, 50 * a
    if not bilan(lo)[0] <= N <= bilan(hi)[0]:
        return 0.0
    for _ in range(80):
        x = math.sqrt(lo * hi)
        lo, hi = (x, hi) if bilan(x)[0] < N else (lo, x)
    return bilan(hi)[1]


def _fut(s: Semelle, c: Charge) -> list[Controle]:
    """Fût en béton armé : flexion composée déviée, effort tranchant, élancement."""
    art = f"{EC2}, "
    if not (s.fut_n and s.fut_phi and s.fut_cadre and s.fut_esp):
        return [Controle("fut", "Fût en béton armé", art + "6.1, 6.2 et 9.5", None, c.nom, motif="ferraillage du fût non défini")]
    A1 = math.pi / 4 * s.fut_phi**2
    face, cm = (s.fut_n // 4 + 1) * A1, (s.enrobage + s.fut_cadre + s.fut_phi / 2) / 1e3
    if min(s.ax, s.ay) < 3 * cm:
        raise DonneesInvalides("Fût : section trop petite pour son enrobage.")
    N = c.V + s.gamma_b * s.ax * s.ay * s.hf * (1.0 if c.V > 0 else 0.0)
    M = {"x": abs(c.My + s.hf * c.Hx), "y": abs(c.Mx - s.hf * c.Hy)}
    r, somme, val = [], 0.0, {"N": (N, "kN")}
    e0 = {a: max(d / 30, 0.02) for a, d in (("x", s.ax), ("y", s.ay))}  # excentricité minimale (6.1(4))
    for axe, a, b in (("x", s.ax, s.ay), ("y", s.ay, s.ax)):
        MR = moment_fut(N, a, b, face, cm, s.fck, s.fyk)
        ME = max(M[axe], max(N, 0.0) * e0[axe] if M[axe] >= M["y" if axe == "x" else "x"] else 0.0)
        somme += ME / MR if MR > 0 else math.inf
        val |= {f"MEd,{axe}": (ME, "kN.m"), f"MRd,{axe}": (MR, "kN.m")}
        d = a - cm
        H = abs(c.Hx if axe == "x" else c.Hy)
        VRc = max(0.0, vRdc(d, face / (b * d * 1e6), s.fck) + 0.15 * max(min(N / (s.ax * s.ay) / 1e3, 0.2 * s.fck / GAMMA_C), -10.0)) * b * d * 1e3
        VRs = 2 * math.pi / 4 * s.fut_cadre**2 / s.fut_esp * 0.9 * d * s.fyk / GAMMA_S  # cotθ = 1, côté sûr ; mm²/mm × m × MPa = kN
        VRm = b * 0.9 * d * 0.6 * (1 - s.fck / 250) * s.fck / GAMMA_C / 2 * 1e3
        r.append(Controle("fut_tranchant_" + axe, f"Fût, effort tranchant selon {axe.upper()}", art + "6.2.2 et 6.2.3", H / max(VRc, min(VRs, VRm)), c.nom, formule="VEd / max(VRd,c ; VRd,s), θ = 45°", valeurs={"VEd": (H, "kN"), "VRd,c": (VRc, "kN"), "VRd,s": (VRs, "kN")}))
    As = s.fut_n * A1
    r.append(Controle("fut_flexion", "Fût, flexion composée déviée", art + "6.1 et 5.8.9 (5.39)", somme, c.nom, formule="MEd,x/MRd,x + MEd,y/MRd,y (exposant 1, côté sûr)", valeurs=val))
    mini = max(0.10 * max(N, 0.0) * 1e3 / (s.fyk / GAMMA_S), 0.002 * s.ax * s.ay * 1e6)
    r.append(Controle("fut_As_min", "Fût, armature minimale", art + "9.5.2(2)", mini / As, c.nom, formule="As,min / As", valeurs={"As": (As, "mm²"), "As,min": (mini, "mm²")}))
    lam = 2 * s.hf / (min(s.ax, s.ay) / math.sqrt(12))
    n = max(N, 0.0) / (s.ax * s.ay * s.fck / GAMMA_C * 1e3)
    r.append(Controle("fut_elancement", "Fût, effets du second ordre négligeables", art + "5.8.3.1", lam * math.sqrt(n) / (20 * 0.7 * 1.1 * 0.7), c.nom, formule="λ / λlim, longueur de flambement 2·hf", valeurs={"λ": (lam, "-"), "n": (n, "-")}))
    return r


def _dispositions(s: Semelle) -> list[Controle]:
    r = []
    if s.phix and s.phiy:
        for axe, larg, d, ph, esp in (("X", s.By, s.h - (s.enrobage + s.phix / 2) / 1e3, s.phix, s.sx), ("Y", s.Bx, s.h - (s.enrobage + s.phix + s.phiy / 2) / 1e3, s.phiy, s.sy)):
            As, mini = HA.get(int(ph), math.pi / 4 * ph**2) * larg * 1e3 / esp, As_minimale(larg, d, s.fck, s.fyk)
            r += [Controle("As_min_" + axe.lower(), f"Armature minimale selon {axe}", f"{EC2}, 9.2.1.1 et 9.3.1.1", mini / As, formule="As,min / As", valeurs={"As": (As, "mm²"), "As,min": (mini, "mm²")}),
                  Controle("espacement_" + axe.lower(), f"Espacement des barres selon {axe}", f"{EC2}, 9.3.1.1(3)", esp / min(3 * s.h * 1e3, 400), formule="s / min(3h ; 400 mm)")]
        r.append(Controle("diametre", "Diamètre des barres", f"{EC2}, 9.8.2.1(1)", 8 / min(s.phix, s.phiy), formule="8 mm / Ø"))
    if s.hf and s.fut_n:
        e = min(20 * s.fut_phi, min(s.ax, s.ay) * 1e3, 400.0)
        r.append(Controle("fut_cadres", "Fût, cadres", f"{EC2}, 9.5.3", max(s.fut_esp / e if s.fut_esp else math.inf, max(6.0, s.fut_phi / 4) / s.fut_cadre if s.fut_cadre else math.inf), formule="espacement / min(20Ø ; petit côté ; 400 mm), et diamètre"))
    r.append(Controle("enrobage", "Enrobage", f"{EC2}, 4.4.1.3(4)", 40 / s.enrobage, formule="40 mm (béton de propreté) / enrobage ; 75 mm si le béton est coulé contre le sol"))
    return r


def tassement(s: Semelle, t: Terrain, c: Charge, W0: float, U: float, limite: float | None) -> Controle:
    """Tassement immédiat au centre, massif élastique homogène semi-infini (annexe F.2). limite en mm, fixée par l'utilisateur."""
    art = f"{EC7}, 6.6.2 et annexe F.2"
    if t.E is None or t.nu is None or limite is None:
        return Controle("tassement", "Tassement", art, None, c.nom, motif="module E, coefficient de Poisson ou tassement admissible non fournis")
    V, Mx, My = a_la_base(s, c, W0, U)
    if V <= 0:
        return Controle("tassement", "Tassement", art, None, c.nom, sans_objet="la base n'est pas comprimée")
    Bx, By = s.Bx - 2 * abs(My / V), s.By - 2 * abs(Mx / V)
    if min(Bx, By) <= 0:
        return Controle("tassement", "Tassement", art, math.inf, c.nom, formule="la charge sort de la base")
    B, L = min(Bx, By), max(Bx, By)
    p = V / (Bx * By)  # poids des terres enlevées non déduit : côté sûr
    I = coefficient_tassement(L / B)  # noqa: E741
    w = p * B * (1 - t.nu**2) / (t.E * 1e3) * I * 1e3
    return Controle("tassement", "Tassement élastique au centre", art, w / limite, c.nom, formule="p·B'·(1 - ν²)/E·I / limite", valeurs={"s": (w, "mm"), "limite": (limite, "mm"), "p": (p, "kPa"), "I": (I, "-")})


def verifier(s: Semelle, t: Terrain, approche: str, elu: list[Charge], els: list[Charge], limite: float | None = None, geo: list[Charge] | None = None) -> list[Controle]:
    """Chaque contrôle sous sa combinaison la plus défavorable. geo : charges du jeu C, exigées par l'approche 1."""
    from ..domaine.qualification import garder_le_pire, ordonner

    if approche not in APPROCHES:
        raise DonneesInvalides("Approche de calcul attendue : 1, 2 ou 3.")
    if approche == "1" and not geo:
        raise DonneesInvalides("L'approche 1 demande aussi les combinaisons du jeu C (type GEO) : régénérez les combinaisons EN 1990.")
    pires: dict[str, Controle] = {}
    terre = s.poids_terre(t)
    if terre is None:
        garder_le_pire(pires, Controle("poids_terre", "Poids des terres sur la semelle", f"{EC7}, 2.4.2", None, motif="poids volumique du sol non fourni : sa contribution est négligée"))
    W0, U = s.poids_beton() + (terre or 0.0), s.poussee_eau(t)
    ap = APPROCHES[approche]
    for c in elu:
        for x in [*_sol(s, t, ap, c, W0, U), *_beton(s, c, W0, U, terre or 0.0), *(_fut(s, c) if s.hf else [])]:
            garder_le_pire(pires, x)
    for c in geo or () if approche == "1" else ():
        for x in _sol(s, t, A1C2, c, W0, U):
            if x.code in ("glissement", "glissement_nd", "portance", "portance_nd", "excentricite"):  # l'équilibre et le béton relèvent du jeu A1 ou A
                garder_le_pire(pires, x)
    for c in els:
        garder_le_pire(pires, tassement(s, t, c, W0, U, limite))
    if not els:
        garder_le_pire(pires, Controle("tassement", "Tassement", f"{EC7}, 6.6.2", None, motif="aucune combinaison ELS"))
    for x in _dispositions(s):
        garder_le_pire(pires, x)
    return ordonner(pires.values())


_DLUBAL = "Dlubal, exemple 001910 (semelle de 2,5 m, approches 1 à 3)"
_SKY = "SkyCiv, note de semelle isolée EN 1997-1 et EN 1992-1-1"
declarer(Methode(Statut.CAS_REFERENCE, _DLUBAL, "Semelle rectangulaire, conditions drainées, charge excentrée et inclinée selon un côté"), "fondation:portance")
declarer(Methode(Statut.CAS_REFERENCE, _SKY, "Semelle carrée en béton armé, charge centrée"), "fondation:As_min_x", "fondation:As_min_y", "fondation:tranchant_x", "fondation:tranchant_y", "fondation:flexion_inf_x", "fondation:flexion_inf_y")
