"""Efforts de stabilisation des semelles et membrures comprimées (EN 1993-1-1, 5.3.3), et justification des maintiens latéraux.

Un maintien n'est pas acquis parce qu'une panne est dessinée : elle doit porter l'effort de stabilisation, et cet effort doit atteindre un contreventement ou un appui.

Deux usages :
- bâtiments conçus par le logiciel : les efforts équivalents qd = 8·NEd·(e0 + δq)/L² sont posés sur la structure, dans un cas de charge qui accompagne chaque ELU. Pannes, poutre au
  vent et butons les reçoivent donc dans l'analyse, et sont vérifiés avec ;
- modèles saisis à la main : `maintiens` calcule l'effort de chaque maintien déclaré, contrôle la barre qui le matérialise et cherche le chemin jusqu'à un contreventement.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from ..domaine.erreurs import ErreurCharpente
from ..domaine.qualification import Controle
from .combinaisons import STABILISATION
from .modele import CasCharge, ChargePoint, ModeleStructure
from .resultats import ResultatAnalyse

CAS = "STAB"
PART = 0.025  # part de l'effort de la semelle comprimée demandée à un maintien isolé (6.3.5.2(5)B)
ARTICLE = "EN 1993-1-1, 5.3.3"


@dataclass
class Ligne:
    """Pièce comprimée tenue en travers : barres bout à bout, et points tenus d'une extrémité à l'autre.

    flechie : la semelle comprimée d'une barre fléchie, M/h + N/2 ; sinon une membrure, dont tout l'effort normal compte."""

    barres: list[str]
    points: list[str]
    flechie: bool = True


def moments(e: np.ndarray, q: np.ndarray, longueurs: np.ndarray, troncons: list[int]) -> np.ndarray:
    """My au début, au milieu et à la fin de chaque tronçon : (combinaisons, tronçons, 3). Sans le milieu, une travée chargée entre deux nœuds paraîtrait moins fléchie."""
    a, b, L = e[:, troncons, 4], -e[:, troncons, 10], longueurs[troncons]
    return np.stack([a, (a + b) / 2 - (q[:, troncons, 2, 0] + q[:, troncons, 2, 1]) / 16 * L**2, b], -1)


def _efforts(e: np.ndarray, q: np.ndarray, longueurs: np.ndarray, troncons: list[int], h: float) -> np.ndarray:
    """Plus forte compression de semelle (h > 0) ou de barre, par combinaison (kN). e, q : efforts d'extrémité et charges réparties de l'analyse."""
    N = np.maximum(0.0, np.maximum(e[:, troncons, 0], -e[:, troncons, 6]))
    M = np.abs(moments(e, q, longueurs, troncons)).max(-1)
    return (M / h + N / 2 if h else N).max(1)


def _bras(section) -> float:
    """Distance entre centres des semelles (m) ; 0 si la section n'a pas de semelles."""
    h, t = section.d.get("h") or 0.0, section.d.get("tf") or 0.0
    return (h - t) / 1000 if h and t else 0.0


def efforts_des_lignes(r: ResultatAnalyse, lignes: list[Ligne], bras: dict[str, float]) -> list[float]:
    """Plus forte compression de semelle ou de membrure de chaque ligne, toutes combinaisons ELU (kN). bras : barre → distance entre semelles."""
    from .selection import _extremites

    elu = r.sources("ELU")
    if not elu:
        return [0.0] * len(lignes)
    e, q = _extremites(r, elu)
    return [max(float(_efforts(e, q, r.longueur, list(r._t[b]), bras[b] if g.flechie else 0.0).max()) for b in g.barres) for g in lignes]


def fleche_du_systeme(r: ResultatAnalyse, m: ModeleStructure, lignes: list[Ligne]) -> float:
    """δq : plus grand déplacement en travers (Y) d'un point tenu, par rapport à la droite des deux extrémités de sa ligne, sous les ELU (m)."""
    noeud = {n: k for k, n in enumerate(r.points) if n}
    cas = {c: k for k, c in enumerate(r.cas)}
    sources = r.sources("ELU")
    if not sources:
        return 0.0
    U = r.deplacements[[cas["=" + s] for s in sources]] if "=" + sources[0] in cas else np.tensordot(np.array([r.facteurs(s) for s in sources]), r.deplacements, 1)
    pire = 0.0
    for g in lignes:
        s = _abscisses(m, g)
        u = U[:, [noeud[p] for p in g.points], 1]
        droite = u[:, :1] + (u[:, -1:] - u[:, :1]) * s / s[-1]
        pire = max(pire, float(np.abs(u - droite).max()))
    return pire


def _abscisses(m: ModeleStructure, g: Ligne) -> np.ndarray:
    """Positions en plan, selon X : les efforts posés n'ont ainsi ni résultante ni moment en plan."""
    return np.array([m.point(p).x for p in g.points]) - m.point(g.points[0]).x


@dataclass
class Stabilisation:
    """Efforts de stabilisation d'un bâtiment, tenus à jour au fil des analyses. systemes : nombre de poutres au vent qui se partagent les lignes."""

    lignes: list[Ligne]
    systemes: int = 1
    poses: list[float] | None = None
    fleche: float = 0.0
    texte: str = ""

    def relever(self, m: ModeleStructure, r: ResultatAnalyse, bras: dict[str, float]) -> bool:
        """Compare les efforts de l'analyse à ceux qui ont servi à poser le cas STAB. Vrai s'ils suffisent sans excès (30 %) ; sinon les nouveaux sont retenus, avec une marge de 10 %."""
        if not self.lignes:
            return True
        N, d = efforts_des_lignes(r, self.lignes, bras), fleche_du_systeme(r, m, self.lignes)
        juste = lambda a, b, trop: a <= b * (1 + 1e-9) and b <= trop * a + 1e-9  # noqa: E731
        if self.poses and all(a <= b * (1 + 1e-9) for a, b in zip(N, self.poses, strict=True)) and juste(max(N), max(self.poses), 1.3) and juste(d, self.fleche, 1.6):
            return True
        self.poses, self.fleche = [1.1 * x for x in N], 1.15 * d
        return False

    def poser(self, m: ModeleStructure) -> str:
        """Cas STAB : forces horizontales selon Y aux points tenus, équilibrées aux deux extrémités de chaque ligne."""
        m.cas = [c for c in m.cas if c.categorie != STABILISATION]
        m.charges_points = [c for c in m.charges_points if c.cas != CAS]
        self.texte = ""
        if not self.lignes or not any(self.poses or ()):
            return ""
        am = math.sqrt(0.5 * (1 + 1 / max(1.0, len(self.lignes) / self.systemes)))
        m.cas.append(CasCharge(id=CAS, nom="Stabilisation des semelles et membrures comprimées", nature="Autre", categorie=STABILISATION, origine=f"{ARTICLE} : e0 = αm·L/500, αm = {am:.3f}".replace("0.", "0,")))
        qmax = 0.0
        for g, N in zip(self.lignes, self.poses, strict=True):
            s = _abscisses(m, g)
            L = abs(s[-1])
            s = np.abs(s)
            q = 8 * N * (am * L / 500 + self.fleche) / L**2
            qmax = max(qmax, q)
            F = np.zeros(len(s))
            F[1:-1] = q * (s[2:] - s[:-2]) / 2
            F[0] = -float((F[1:-1] * (L - s[1:-1])).sum()) / L
            F[-1] = -float((F[1:-1] * s[1:-1]).sum()) / L
            m.charges_points += [ChargePoint(source="Stabilisation", cas=CAS, point=p, fy=round(float(f), 6)) for p, f in zip(g.points, F, strict=True) if abs(f) > 1e-6]
        v = lambda x, n: f"{x:.{n}f}".replace(".", ",")  # noqa: E731
        self.texte = (f"Stabilisation des semelles et membrures comprimées ({ARTICLE}) : {len(self.lignes)} lignes, αm = {v(am, 2)}, NEd jusqu'à {max(self.poses):.0f} kN, δq = {v(self.fleche * 1000, 1)} mm, "
                      f"qd jusqu'à {v(qmax, 2)} kN/m par ligne. Ces efforts accompagnent chaque ELU : pannes, sablières et poutre au vent sont vérifiées avec eux.")
        return self.texte

    def estimer(self, ailes: dict[str, float], fy: float) -> None:
        """Première valeur, avant toute analyse : semelles à mi-résistance et 5 mm de flèche. Elle est toujours remplacée par celle de l'analyse."""
        self.poses = [max(0.5 * fy * ailes[b] / 1e3 for b in g.barres) for g in self.lignes]
        self.fleche = 0.005

    def en_dict(self) -> dict:
        d = {"lignes": [[g.barres, g.points, g.flechie] for g in self.lignes], "systemes": self.systemes}
        return d | ({"poses": list(self.poses), "fleche": self.fleche} if self.poses else {})

    @classmethod
    def lire(cls, d: dict | None, m: ModeleStructure) -> Stabilisation:
        """Lignes encore présentes dans le modèle : ce qui a été supprimé depuis n'est plus stabilisé, et ses maintiens sont recontrôlés.

        Les efforts posés sont repris comme départ : `relever` les accepte ou les remplace. Repartir de rien donnait, sur la même structure, d'autres efforts admissibles que ceux de la conception."""
        pts, bs = {p.id for p in m.points}, {b.id for b in m.barres}
        s = cls([], (d or {}).get("systemes", 1))
        poses = (d or {}).get("poses") or [None] * len((d or {}).get("lignes", ()))
        gardes = []
        for (b, p, f), N in zip((d or {}).get("lignes", ()), poses, strict=True):
            b, p = [x for x in b if x in bs], [x for x in p if x in pts]
            if b and len(p) > 2 and abs(m.point(p[-1]).x - m.point(p[0]).x) > 0.1:
                s.lignes.append(Ligne(b, p, f))
                gardes.append(N)
        if gardes and None not in gardes:
            s.poses, s.fleche = gardes, d["fleche"]
        return s


# ------------------------------------------------------------------ maintiens déclarés dans un modèle saisi


def maintiens(m: ModeleStructure, r: ResultatAnalyse, sorties: dict, section_de) -> None:
    """Ajoute à chaque barre qui compte sur des maintiens le contrôle de celui qui est le moins justifié. sorties : VerificationBarre par barre, modifiées sur place. section_de(barre) → (section, acier)."""
    from ..domaine.qualification import etat_global, ordonner
    from .selection import _extremites

    P = {p.id: np.array(p.xyz) for p in m.points}
    au_noeud: dict[str, list] = {}
    for b in m.barres:
        au_noeud.setdefault(b.i, []).append(b)
        au_noeud.setdefault(b.j, []).append(b)
    appuis = {a.point for a in m.appuis}
    deja = {c.point for c in m.charges_points if c.cas == CAS}  # points où l'analyse porte déjà l'effort jusqu'aux appuis
    elu = r.sources("ELU")
    e, q = _extremites(r, elu)
    par_id, saisis = {b.id: b for b in m.barres}, m.tous_parametres()
    for i, x in sorties.items():
        v, b = saisis.get(i), par_id[i]
        if v is None or not v.maintiens or x.etat in ("Impossible", "Exclue") or v.deversement == "empeche":
            continue
        a, c = P[b.i], P[b.j]
        L = float(np.linalg.norm(c - a))
        u = (c - a) / L
        F = PART * float(_efforts(e, q, r.longueur, list(r._t[i]), _bras(section_de(b)[0])).max())
        pire = None
        for t in v.maintiens:
            if not 1e-3 < t.x < L - 1e-3:
                continue
            c_ = _un_maintien(m, P, au_noeud, appuis, par_id, b, a + u * t.x, u, t.x, F, sorties, section_de, deja)
            if pire is None or (c_.taux is None, c_.taux or 0.0) > (pire.taux is None, pire.taux or 0.0):
                pire = c_
        if pire:
            x.controles = ordonner([*x.controles, pire])
            x.etat = etat_global(x.controles)
            if pire.taux is not None:
                x.taux = max(x.taux or 0.0, pire.taux)


def _un_maintien(m, P, au_noeud, appuis, par_id, b, X, u, x, F, sorties, section_de, deja) -> Controle:
    from ..normes import ec3_barres as ec

    nom, art = "Maintien latéral : barre qui le porte", "6.3.5.2(5)B et 5.3.3"
    rate = lambda t: Controle("maintien", nom, art, None, x=x * 1e3, motif=t)  # noqa: E731
    n = next((k for k, q in P.items() if np.linalg.norm(q - X) < 1e-3), None)
    abscisse = f"{x:.2f} m".replace(".", ",")
    if n is None:
        return rate(f"aucun point du modèle à {abscisse} : le maintien n'est matérialisé par aucune barre")
    lat = np.cross(u, [0, 0, 1.0]) if abs(u[2]) < 0.999 else np.array([0, 1.0, 0])  # direction du maintien
    lat /= np.linalg.norm(lat)
    axe = lambda q: (P[q.j] - P[q.i]) / np.linalg.norm(P[q.j] - P[q.i])  # noqa: E731
    porteurs = [q for q in au_noeud.get(n, []) if q.id != b.id and abs(float(axe(q) @ lat)) > 0.5]
    if not porteurs:
        return rate(f"aucune barre transversale n'arrive à {abscisse}")
    if n not in deja and n not in appuis and not any(_atteint(P, au_noeud, appuis, n, q, axe) for q in porteurs):
        return rate(f"à {abscisse}, la ligne de maintien n'atteint ni contreventement ni appui")
    taux = []
    for q in porteurs:
        try:
            s, a = section_de(q)
        except (ErreurCharpente, KeyError):
            continue
        L = m.longueur(q) * 1e3
        res = [ec.chi(math.sqrt(s.c.A * a.fy * L**2 / (math.pi**2 * a.E * i_)), ec.IMPERFECTION[k]) for i_, k in zip((s.c.Iy, s.c.Iz), ec.courbes(s, a), strict=True)]
        propre = 0.0 if n in deja else (sorties[q.id].taux or 0.0) if q.id in sorties else 0.0
        taux.append((propre + F * 1e3 / abs(float(axe(q) @ lat)) / (min(res) * s.c.A * a.fy), q.id, propre))
    if not taux:
        return rate(f"la barre qui porte le maintien à {abscisse} n'est pas vérifiable")
    t, qui, propre = min(taux)
    return Controle("maintien", nom + f" ({qui})", art, t, x=x * 1e3, formule="taux propre + 2,5 %·Nf,Ed / Nb,Rd", valeurs={"Fm": (F, "kN"), "taux propre": (propre, "-")})


def _atteint(P, au_noeud, appuis, depart, premiere, axe) -> bool:
    """Suit la file de barres alignées jusqu'à un appui ou un nœud de contreventement."""
    n, q = depart, premiere
    for _ in range(200):
        n = q.j if q.i == n else q.i
        voisins = [v for v in au_noeud[n] if v.id != q.id]
        if n in appuis or any(v.nature == "Contreventement" for v in voisins):
            return True
        suite = [v for v in voisins if abs(float(axe(v) @ axe(q))) > 0.98]
        if not suite:
            return False
        q = suite[0]
    return False
