"""Jeux de montage : un assemblage qui résiste doit aussi pouvoir se monter.

Pour chaque boulon, sur la maquette :
- la rondelle porte à plat, côté tête et côté écrou : ni congé, ni cordon, ni pièce voisine dans son emprise (EN ISO 7089) ;
- une douille passe autour de l'écrou ou, à défaut, autour de la tête ;
- la vis peut être mise en place par l'un des deux côtés.
Pour chaque couple de pièces d'acier sans lien d'assemblage : l'espace entre elles dépasse le jeu voulu, sinon une tolérance de fabrication ou de pose les ferait se toucher.

Encombrements de douille : 1,5 fois le surplat, hauteur de l'écrou et 15 mm, valeur d'usage que l'atelier doit confirmer avec son outillage ; aucune norme n'est invoquée.
Un défaut est un constat géométrique : il n'est pas compté dans la résistance, mais il laisse la conception « incomplète ».
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass

import numpy as np

from ..normes.ec3_assemblages import BOULONS as VIS
from ..normes.ec3_assemblages import RONDELLE
from . import disposition as dp
from .pieces import BOULONS, SOUDURES, ModeleDetail, Piece

JEU_PIECES = 5.0  # mm, entre deux pièces sans lien


@dataclass
class Constat:
    genre: str  # "rondelle", "clé", "mise en place", "pièces proches"
    piece: str
    voisine: str
    valeur: float  # volume commun en mm³, ou distance en mm
    detail: str = ""


def _prisme(o, axe, x0: float, x1: float, r: float, n: int = 16) -> dp.Convexe:
    """Cylindre de rayon r autour de (o, axe), de x0 à x1, en prisme circonscrit."""
    t = np.array([0, 0, 1.0]) if abs(axe[2]) < 0.9 else np.array([1.0, 0, 0])
    y = np.cross(t, axe)
    y /= np.linalg.norm(y)
    z = np.cross(axe, y)
    a = 2 * math.pi * np.arange(n) / n
    N = np.outer(np.cos(a), y) + np.outer(np.sin(a), z)
    A = np.vstack([N, axe, -axe])
    b = np.concatenate([N @ o + r, [axe @ o + x1, -(axe @ o) - x0]])
    b2 = a + math.pi / n
    c = (np.outer(np.cos(b2), y) + np.outer(np.sin(b2), z)) * r / math.cos(math.pi / n)
    s = np.concatenate([o + axe * x + c for x in (x0, x1)])
    return dp.Convexe(A, b, s.min(0), s.max(0), s)


def _cylindre(o, axe, x0: float, x1: float, r: float):
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder
    from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt

    return BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(*map(float, o + axe * x0)), gp_Dir(*map(float, axe))), r, x1 - x0).Shape()


class _Voisinage:
    """Pièces et cordons de la maquette, en polyèdres pour trier, en solides exacts pour trancher."""

    def __init__(self, d: ModeleDetail):
        self.pieces = [p for p in d.pieces if p.genre not in BOULONS]
        self.convexes = [(p, c) for p in self.pieces for c in dp.convexes(p)]
        self.bas = np.array([c.bas for _, c in self.convexes])
        self.haut = np.array([c.haut for _, c in self.convexes])
        self.formes: dict[str, object] = {}

    def gene(self, o, axe, x0, x1, r, sauf=(), seuil: float = 1.0) -> list[tuple[Piece, float]]:
        """Pièces qui entrent dans ce cylindre, avec le volume commun exact."""
        from OCP.BRepAlgoAPI import BRepAlgoAPI_Common

        from .solides import dans_le_modele, volume

        q, vus, r_ = _prisme(o, axe, x0, x1, r), set(), []
        for k in np.nonzero(((self.bas < q.haut) & (self.haut > q.bas)).all(1))[0]:
            p, c = self.convexes[k]
            if p.id in vus or p.id in sauf or not len(dp.sommets_communs(q, c)):
                continue
            vus.add(p.id)
            if p.id not in self.formes:
                self.formes[p.id] = dans_le_modele(p)
            v = volume(BRepAlgoAPI_Common(_cylindre(o, axe, x0, x1, r), self.formes[p.id]).Shape())
            if v > seuil:
                r_.append((p, v))
        return r_


def boulons(d: ModeleDetail, avance=None) -> list[Constat]:
    v, r = _Voisinage(d), []
    bs = [p for p in d.pieces if p.genre == "Boulon"]
    for i, b in enumerate(bs):
        o, axe, dia = b.origine, b.R[0], int(b.dimensions["d"])
        serrage = b.corps[2].debut[0]  # face d'appui de l'écrou
        s = VIS[dia][1]
        rond, cle, hn, ht = RONDELLE[dia] / 2, 0.75 * s, 0.85 * dia, 0.65 * dia
        # sièges : tête (vers -axe) et écrou (vers +axe), 0,2 mm au-dessus de la tôle serrée
        for cote, (x0, x1) in (("tête", (-3.0, -0.2)), ("écrou", (serrage + 0.2, serrage + 3.0))):
            for p, vol in v.gene(o, axe, x0, x1, rond):
                r.append(Constat("rondelle", b.id, p.id, vol, f"M{dia}, côté {cote}"))
        ecrou, tete = v.gene(o, axe, serrage + 0.5, serrage + hn + 15, cle), v.gene(o, axe, -ht - 15, -0.5, cle)
        if ecrou and tete:
            p, vol = max(ecrou, key=lambda x: x[1])
            r.append(Constat("clé", b.id, p.id, vol, f"M{dia}, douille de {2 * cle:.0f} mm, gênée des deux côtés"))
        L = b.dimensions["L"]
        devant, derriere = v.gene(o, axe, -L - ht, -0.5, dia / 2), v.gene(o, axe, serrage + 0.5, serrage + L + ht, dia / 2)
        if devant and derriere:
            r.append(Constat("mise en place", b.id, devant[0][0].id, devant[0][1], f"M{dia} × {L:g}, aucun des deux côtés n'est libre sur la longueur de la vis"))
        if avance:
            avance(i + 1, len(bs))
    return r


def pieces_proches(d: ModeleDetail, jeu: float = JEU_PIECES) -> list[Constat]:
    """Couples sans lien, à moins de `jeu` mm l'un de l'autre. Lien : même assemblage, ou pièce soudée ou boulonnée sur l'autre."""
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape

    from .solides import dans_le_modele

    m = d.modele
    liens: dict[str, set[str]] = defaultdict(set)
    for a in m.assemblages if m else ():
        for q in (a.barre, a.support):
            if q:
                liens[q].add(a.id)
    for b in m.bracons if m else ():
        for q in (b.id, b.barre, b.panne):
            liens[q].add(b.id)
    bouts: dict[str, set[str]] = defaultdict(set)
    for b in m.barres if m else ():
        bouts[b.id] = {b.i, b.j}
    ps = [p for p in d.pieces if p.genre not in BOULONS and p.genre not in SOUDURES]
    # tubes soudés bout à bout sur leur bissectrice (membrures au faîtage) : une seule pièce finie, qui partage les liens de ses deux moitiés
    tubes = [p for p in ps if p.genre == "Profilé" and p.forme == "RHS"]
    paires = [(p.id, q.id) for i, p in enumerate(tubes) for q in tubes[i + 1:] if p.nature == q.nature and p.designation == q.designation and bouts[p.id] & bouts[q.id] and not liens[p.id] & liens[q.id]]
    for p_, q_ in paires:
        liens[p_] = liens[q_] = liens[p_] | liens[q_] | {f"{p_}+{q_}"}
    cle = {p.id: ({p.assemblage} if p.assemblage else set()) | set(p.aussi) | liens[p.id] | ({p.id} if p.genre == "Profilé" else set()) for p in ps}
    # un plat soudé à une barre lui est lié, ainsi qu'à ce que porte le même assemblage
    for p in ps:
        if p.barre and p.genre != "Profilé":
            cle[p.id] |= {p.barre} | {k for k in liens[p.barre] if "+" in k}
    C = [dp.convexes(p) for p in ps]
    lo, hi = np.array([np.min([c.bas for c in q], 0) for q in C]), np.array([np.max([c.haut for c in q], 0) for q in C])
    r, formes = [], {}
    for i in range(len(ps)):
        for j in np.nonzero(((lo[i] < hi + jeu) & (hi[i] > lo - jeu)).all(1))[0]:
            if j <= i or cle[ps[i].id] & cle[ps[j].id]:
                continue
            a, b = ps[i], ps[int(j)]
            if not any(len(dp.sommets_communs(p.gonfle(jeu), q)) for p in C[i] for q in C[int(j)]):
                continue
            for q in (a, b):
                if q.id not in formes:
                    formes[q.id] = dans_le_modele(q)
            e = BRepExtrema_DistShapeShape(formes[a.id], formes[b.id]).Value()
            if e < jeu - 0.05:
                r.append(Constat("pièces proches", a.id, b.id, float(e), "contact" if e < 0.05 else f"{e:.1f} mm".replace(".", ",")))
    return r


def controler(d: ModeleDetail, avance=None) -> list[Constat]:
    """d : maquette construite avec ses soudures."""
    return boulons(d, avance) + pieces_proches(d)
