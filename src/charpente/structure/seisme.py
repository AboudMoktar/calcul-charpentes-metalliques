"""Action sismique par la méthode des forces latérales, EN 1998-1:2004, 4.3.3.2, contrôlée par la réponse modale.

Domaine : structures en acier conçues selon le concept a), peu dissipatives (classe DCL, 6.1.2) : q de 1 à 2, vérifiées par l'EN 1993-1-1 et l'EN 1993-1-8 seuls. Bâtiments réguliers en élévation.
Les deux directions horizontales sont étudiées et combinées à 100 % et 30 % (4.3.3.5.1). Torsion accidentelle par le facteur δ (4.18).
Non traité : zones dissipatives (6.5 à 6.11), composante verticale, irrégularités, effet P-Δ propre au séisme hors analyse au second ordre, éléments non structuraux, interaction avec le sol.

ag est la valeur de calcul, coefficient d'importance compris. Le logiciel ne propose ni ag, ni classe de sol : ils viennent de la carte et du rapport de sol.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from .. import __version__
from ..domaine.erreurs import DonneesInvalides
from . import nonlineaire as nl
from .analytique import construire
from .combinaisons import SEISME, reglages
from .modele import CasCharge, ChargePoint, ModeleStructure

NORME = "EN 1998-1:2004"
# tableaux 3.2 et 3.3, valeurs recommandées : S, TB, TC, TD
SOLS = {
    1: {"A": (1.0, 0.15, 0.4, 2.0), "B": (1.2, 0.15, 0.5, 2.0), "C": (1.15, 0.20, 0.6, 2.0), "D": (1.35, 0.20, 0.8, 2.0), "E": (1.4, 0.15, 0.5, 2.0)},
    2: {"A": (1.0, 0.05, 0.25, 1.2), "B": (1.35, 0.05, 0.25, 1.2), "C": (1.5, 0.10, 0.25, 1.2), "D": (1.8, 0.10, 0.30, 1.2), "E": (1.6, 0.05, 0.25, 1.2)},
}
CAS = ("SX", "SY")
MODES = 40


@dataclass(frozen=True)
class Spectre:
    ag: float  # m/s²
    S: float
    TB: float
    TC: float
    TD: float
    q: float = 1.5
    beta: float = 0.2

    def __post_init__(self):
        if not 0 < self.ag <= 15:
            raise DonneesInvalides("Séisme : ag attendu en m/s², entre 0 et 15.")
        if not 0 < self.TB < self.TC < self.TD or self.S <= 0:
            raise DonneesInvalides("Séisme : TB < TC < TD et S positif attendus.")
        if not 1 <= self.q <= 2:
            raise DonneesInvalides("Séisme : q entre 1 et 2. Au-delà, l'EN 1998-1 exige des zones dissipatives (6.5 à 6.11) que le logiciel ne vérifie pas.")

    def Sd(self, T: float) -> float:
        """Spectre de calcul horizontal, m/s² ((3.13) à (3.16))."""
        a, p = self.ag * self.S, 2.5 / self.q
        if T < self.TB:
            return a * (2 / 3 + T / self.TB * (p - 2 / 3))
        if T <= self.TC:
            return a * p
        x = a * p * (self.TC / T if T <= self.TD else self.TC * self.TD / T**2)
        return max(x, self.beta * self.ag)


def correlation(periodes: np.ndarray, xi: float = 0.05) -> np.ndarray:
    """Coefficients de corrélation des modes, Der Kiureghian."""
    r = periodes[:, None] / periodes[None, :]
    r = np.minimum(r, 1 / r)
    return 8 * xi**2 * (1 + r) * r**1.5 / ((1 - r**2) ** 2 + 4 * xi**2 * r * (1 + r) ** 2)


def cqc(v: np.ndarray, periodes: np.ndarray, xi: float = 0.05) -> float:
    """Combinaison quadratique complète (4.3.3.3.2(3))."""
    return float(math.sqrt(max(0.0, v @ correlation(periodes, xi) @ v)))


def retirer(m0: ModeleStructure) -> ModeleStructure:
    """Copie du modèle sans aucun cas sismique, quelle que soit la méthode qui l'a créé."""
    m = m0.model_copy(deep=True)
    ids = {c.id for c in m.cas if c.categorie == SEISME} | set(CAS)
    m.cas = [c for c in m.cas if c.categorie != SEISME]
    m.charges_points = [c for c in m.charges_points if c.cas not in ids]
    m.combinaisons = [c for c in m.combinaisons if not set(c.facteurs) & ids]
    m.seisme = None
    return m


def forces_laterales(Fb: float, masses: np.ndarray, s: np.ndarray) -> np.ndarray:
    """Fi = Fb·si·mi / Σ sj·mj (4.10) ; s : déplacements du mode fondamental, ou hauteurs (4.11)."""
    p = masses * s
    return Fb * p / p.sum()


@dataclass
class Seisme:
    modele: ModeleStructure
    notes: list[str] = field(default_factory=list)
    T1: dict[str, float] = field(default_factory=dict)
    Fb: dict[str, float] = field(default_factory=dict)
    Fb_modal: dict[str, float] = field(default_factory=dict)
    masse: float = 0.0


def participations(m: ModeleStructure) -> dict[str, float]:
    """Part de chaque cas comptée comme masse : G entier, ψ2·Q ((3.17), φ = 1, côté sûr).

    Positions d'un pont roulant : une seule masse, partagée également entre elles. Autre groupe dont un seul cas agit à la fois, et neiges : le cas le plus lourd."""
    from .combinaisons import PONT, categorie_probable, nature_de

    r = reglages(m)
    p = {}
    for c in m.cas:
        if c.nature == "Permanente":
            p[c.id] = 1.0
        elif c.nature in ("Exploitation", "Neige", "Autre") and categorie_probable(c) in r.psi and r.psi[categorie_probable(c)][2]:
            p[c.id] = r.psi[categorie_probable(c)][2]
    seuls = {g.nom for g in m.groupes_charges if g.mode == "un_seul"}
    lots: dict[str, list] = {}
    for c in m.cas:
        if c.id in p and c.nature != "Permanente":
            if nature_de(c) == "Neige" and not c.groupe:
                lots.setdefault("\0neige", []).append(c)
            elif c.groupe in seuls:
                lots.setdefault(c.groupe, []).append(c)
            elif categorie_probable(c) == PONT and not c.groupe:
                lots.setdefault("\0pont", []).append(c)
    poids: dict[str, float] = {}
    if any(len(x) > 1 for x in lots.values()):
        poids = _poids_des_cas(m)
    for lot in lots.values():
        if len(lot) < 2:
            continue
        if all(categorie_probable(c) == PONT for c in lot):
            for c in lot:
                p[c.id] /= len(lot)
        else:
            garde = max(lot, key=lambda c: p[c.id] * poids.get(c.id, 0.0))
            for c in lot:
                if c is not garde:
                    del p[c.id]
    return p


def _poids_des_cas(m: ModeleStructure) -> dict[str, float]:
    """Charge verticale vers le bas de chaque cas, kN."""
    r: dict[str, float] = {}
    for c in m.charges_points:
        r[c.cas] = r.get(c.cas, 0.0) - c.fz
    L = {b.id: m.longueur(b) for b in m.barres}
    for c in m.charges_effectives:
        if c.direction != "z":
            continue
        q2 = c.q1 if c.q2 is None else c.q2
        F = c.q1 if c.genre == "ponctuelle" else (c.q1 + q2) / 2 * ((L[c.barre] if c.b is None else c.b) - c.a)
        r[c.cas] = r.get(c.cas, 0.0) - F
    return r


def generer(m0: ModeleStructure, profils: dict, materiaux: dict, sp: Spectre, origine: str, regulier: bool) -> Seisme:
    """Copie du modèle avec les cas SX et SY. Les combinaisons sismiques suivent à la génération des combinaisons (EN 1990, (6.12b))."""
    if not origine.strip():
        raise DonneesInvalides("Indiquez l'origine de ag et de la classe de sol : carte, annexe nationale, étude.")
    if not regulier:
        raise DonneesInvalides("La méthode des forces latérales demande un bâtiment régulier en élévation (4.3.3.2.1). Une structure irrégulière relève de l'analyse modale : choisissez cette méthode.")
    m = retirer(m0)
    a = construire(m, profils, materiaux, 1)
    tendues = {b.id for b in m.barres if b.traction_seule}
    demi = np.array([x in tendues for x in a.barre_du_troncon], bool)
    a.proprietes = a.proprietes.copy()
    a.proprietes[demi, 0] *= 0.5  # croix : une seule diagonale travaille (6.7.2(2)), soit la moitié de la raideur des deux
    parts = participations(m)
    poids = np.array([parts.get(c.id, 0.0) for c in m.cas] if m.cas else [])
    propre = sum(parts.get(c.id, 0.0) for c in m.cas if c.poids_propre)
    masses = nl.masses_nodales(a, poids, m.gravite, propre)
    libres = int((~a.bloque.reshape(-1, 6)[:, :3]).sum())
    if a.coques is not None:  # les vibrations propres d'un plancher souple cacheraient celles du bâtiment
        from .panneaux import masses_aux_coins
        from .seisme_modal import masses_aux_points

        masses = masses_aux_coins(m, a, masses_aux_points(a, masses))
        libres = int((~a.bloque.reshape(-1, 6)[:, :3] & (masses > 0)[:, None]).sum())
    f, phi, part = nl.modes_propres(a, poids, min(MODES, max(1, libres - 2)), m.gravite, propre, masses if a.coques is not None else None)
    bon = np.isfinite(f) & (f > 0)
    f, phi, part = f[bon], phi[bon], part[bon]
    if not len(f):
        raise DonneesInvalides("Séisme : aucun mode de vibration trouvé.")
    T = 1 / f
    x = Seisme(m, masse=float(masses.sum()))
    base = float(a.noeuds[:, 2].min())
    noms = {k: p for p, k in a.noeud_du_point.items()}
    pts = np.array([a.noeuds[a.noeud_du_point[p.id]] for p in m.points])
    v = lambda y, n=2: f"{y:.{n}f}".replace(".", ",")  # noqa: E731
    x.notes.append(f"Masse prise en compte : {v(x.masse, 1)} t (permanentes et ψ2·Q). Spectre : ag = {v(sp.ag)} m/s², S = {v(sp.S)}, TB = {v(sp.TB)} s, TC = {v(sp.TC)} s, TD = {v(sp.TD)} s, q = {v(sp.q)}.")
    for d, (cas, axe) in enumerate(zip(CAS, "XY", strict=True)):
        k = int(part[:, d].argmax())
        T1, dominant = float(T[k]), float(part[k, d])
        if T1 > min(4 * sp.TC, 2.0):
            raise DonneesInvalides(f"Séisme selon {axe} : période fondamentale de {v(T1)} s, au-delà de {v(min(4 * sp.TC, 2.0))} s. La méthode des forces latérales ne s'applique plus (4.3.3.2.1) : choisissez l'analyse modale.")
        Fs = sp.Sd(T1) * x.masse  # λ = 1,0, valeur la plus forte
        modal = cqc(np.array([sp.Sd(t) for t in T]) * part[:, d] * x.masse, T)
        F = max(Fs, modal)
        s = phi[k, :, d] * np.sign((masses * phi[k, :, d]).sum())
        if dominant < 0.6 or (masses * s)[s < 0].sum() < -0.1 * (masses * np.abs(s)).sum():
            s = a.noeuds[:, 2] - base
            forme = f"mode dominant à {100 * dominant:.0f} % de la masse seulement : forces proportionnelles aux hauteurs"
            F = max(F, sp.ag * sp.S * 2.5 / sp.q * x.masse)  # période incertaine : palier du spectre
        else:
            forme = f"forces proportionnelles au mode fondamental ({100 * dominant:.0f} % de la masse)"
            s = np.maximum(s, 0.0)
        Fi = forces_laterales(F, masses, s)
        autre = 1 - d
        Le = float(np.ptp(a.noeuds[:, autre]))
        G = float((masses * a.noeuds[:, autre]).sum() / masses.sum())
        delta = 1 + 0.6 * np.abs(a.noeuds[:, autre] - G) / Le if Le > 0.1 else np.ones(len(masses))
        m.cas.append(CasCharge(id=cas, nom=f"Séisme selon {axe}", nature="Accidentelle", categorie=SEISME, origine=f"{NORME}, 4.3.3.2. {origine.strip()}", genere=__version__))
        for i in np.nonzero(Fi * delta > 1e-4)[0]:
            p = noms.get(int(i)) or m.points[int(np.linalg.norm(pts - a.noeuds[i], axis=1).argmin())].id
            m.charges_points.append(ChargePoint(source="Séisme", cas=cas, point=p, **{f"f{axe.lower()}": round(float(Fi[i] * delta[i]), 5)}))
        x.T1[axe], x.Fb[axe], x.Fb_modal[axe] = T1, F, modal
        x.notes.append(f"Selon {axe} : T1 = {v(T1, 3)} s, Sd(T1) = {v(sp.Sd(T1))} m/s², effort à la base {v(Fs, 1)} kN par les forces latérales (λ = 1,0), {v(modal, 1)} kN par la réponse modale (CQC, {100 * float(part[:, d].sum()):.0f} % de la masse) ; retenu : {v(F, 1)} kN. "
                       + forme.capitalize() + f". Torsion accidentelle : δ jusqu'à {v(float(delta.max()))}.")
    x.notes.append("Limites : structure peu dissipative (DCL), composante verticale et zones dissipatives non traitées. Les déplacements réels valent q fois ceux de l'analyse (4.4.2.2 et 4.4.3 à contrôler).")
    if tendues:
        x.notes.append("Barres en traction seule : période calculée avec une diagonale active sur deux.")
    if m.panneaux:
        x.notes.append("Panneaux : leur masse est reportée à leurs quatre coins, leurs vibrations propres ne sont pas comptées.")
    m.seisme = {"methode": "laterale", "empreinte": m.empreinte_dynamique()}
    return x
