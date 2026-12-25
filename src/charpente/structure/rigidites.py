"""Rigidité des assemblages dans l'analyse : calcul, classement, puis reprise comme liaisons semi-rigides.

L'analyse et les assemblages dépendent l'un de l'autre : la rigidité dépend du moment, et le moment de la rigidité. `reprendre` enchaîne les deux jusqu'à ce que rien ne change.
Pour une analyse élastique, une seule raideur par assemblage sert à toutes les combinaisons (EN 1993-1-8, 5.1.2) : Sj,ini si le plus fort moment reste sous 2/3 de Mj,Rd, sinon Sj,ini/η.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass

from ..domaine.erreurs import DonneesInvalides, ErreurCharpente
from ..normes import ec3_assemblages as ea
from ..normes import ec3_barres as ec
from ..normes import ec3_rigidite as ri
from .modele import ModeleStructure
from .resultats import ResultatAnalyse

TYPES = ("encastrement", "continuite", "soude", "pied")
ECART = 0.05  # variation de raideur en dessous de laquelle les itérations s'arrêtent
TOURS = 8


@dataclass
class RigiditeNoeud:
    assemblage: str
    barre: str
    bout: str
    courbe: ri.Rigidite
    classe: str  # rigide | semi-rigide | articulé
    M: float  # plus fort moment ELU, N.mm
    source: str
    Sj: float  # raideur pour l'analyse élastique, N.mm/rad

    @property
    def kN_m(self) -> float:
        """Sj en kN.m/rad, unité du modèle."""
        return self.Sj / 1e6


def _portee(m: ModeleStructure, barre: str) -> float:
    """Longueur de la poutre entre poteaux (mm) : les pièces reliées bout à bout par un joint de continuité comptent ensemble."""
    joints = [a for a in m.assemblages if a.type in ("continuite", "eclisse")]
    voisins: dict[str, set[str]] = {}
    for a in joints:
        b = m.barre(a.barre)
        p = b.i if a.bout == "i" else b.j
        for q in m.barres:
            if q.id != b.id and p in (q.i, q.j) and q.groupe == b.groupe and q.profil == b.profil:
                voisins.setdefault(b.id, set()).add(q.id)
                voisins.setdefault(q.id, set()).add(b.id)
    vus, pile = set(), [barre]
    while pile:
        x = pile.pop()
        if x not in vus:
            vus.add(x)
            pile += voisins.get(x, ())
    return sum(m.longueur(m.barre(x)) for x in vus) * 1e3


def calculer(m: ModeleStructure, r: ResultatAnalyse, profils: dict, materiaux: dict, kb: float = 25.0) -> tuple[dict[str, RigiditeNoeud], dict[str, str]]:
    """(rigidités par assemblage, raisons des refus). Les liaisons articulées dans le modèle ne sont pas étudiées."""
    from .assemblages import _pied, _platine, efforts_du_bout, normaliser
    from .verification import acier_du_catalogue, section_du_catalogue

    g, elu = m.reglages, r.sources("ELU")
    k = ec.Coefficients(g.gamma_m0, g.gamma_m1, g.gamma_m2, g.origine)
    faits, refus = {}, {}
    for a in m.assemblages:
        b = m.barre(a.barre)
        if a.type not in TYPES or "My" in (b.relache_i if a.bout == "i" else b.relache_j):
            continue
        if a.type == "pied" and not a.cotes.get("entraxe"):
            continue
        e = {s: efforts_du_bout(r, a, s) for s in elu}
        src = max(e, key=lambda s: abs(e[s]["My"]))
        M, N = -e[src]["My"], e[src]["N"]
        if abs(M) < 1e3:
            continue
        try:
            s = section_du_catalogue(b.profil, profils[b.profil])
            ac = acier_du_catalogue(b.materiau, materiaux[b.materiau], s.t_max)
            ap = acier_du_catalogue(a.acier or b.materiau, materiaux[a.acier or b.materiau], max(a.cotes.get("tp", 0.0), 1.0))
            c = normaliser(a)
            po = None
            if a.type in ("encastrement", "soude"):
                bs = m.barre(a.support)
                sup = section_du_catalogue(bs.profil, profils[bs.profil])
                po = ea.Poteau(sup, acier_du_catalogue(bs.materiau, materiaux[bs.materiau], sup.t_max), c["beta"])
                if a.face != "aile":
                    raise DonneesInvalides("assemblage sur l'âme du poteau")
            if a.type == "pied":
                p = _pied(a, c, ap)
                x = ri.pied(p, s, k, -N, abs(M))
                classe = x.classe_pied(s.c.Iy, m.longueur(b) * 1e3)
            else:
                if abs(N) > 0.05 * s.c.A * ac.fy / k.gamma_m0 and a.type != "soude":
                    refus[a.id] = "effort normal supérieur à 5 % de Npl,Rd : hors du domaine de 6.3.1(1), rigidité donnée à titre indicatif"
                x = ri.soude(s, c["af"], po, s.c.Wply * ac.fy / k.gamma_m0) if a.type == "soude" else ri.encastrement(ea.retourner(_platine(a, c, ap), s, M), s, ac, po, k)
                classe = x.classe(s.c.Iy, _portee(m, b.id), kb)
        except (ErreurCharpente, KeyError, ZeroDivisionError) as z:
            refus[a.id] = str(z)
            continue
        faits[a.id] = RigiditeNoeud(a.id, a.barre, a.bout, x, classe, M, src, x.Sini if abs(M) <= 2 / 3 * x.MRd else x.Sini / x.eta)
    return faits, refus


def poser(m: ModeleStructure, rig: dict[str, RigiditeNoeud]) -> float:
    """Inscrit les raideurs dans le modèle ; un assemblage classé rigide reste rigide. Rend la plus forte variation relative."""
    pire = 0.0
    for x in rig.values():
        b = m.barre(x.barre)
        d = dict(b.raideur_i if x.bout == "i" else b.raideur_j)
        avant = d.get("My", math.inf)
        apres = math.inf if x.classe == "rigide" else x.kN_m
        if math.isinf(avant) != math.isinf(apres):
            pire = max(pire, 1.0)
        elif not math.isinf(apres):
            pire = max(pire, abs(apres / avant - 1))
        d.pop("My", None)
        if not math.isinf(apres):
            d["My"] = float(f"{apres:.4g}")
        setattr(b, f"raideur_{x.bout}", d)
    return pire


def reprendre(m: ModeleStructure, profils: dict, materiaux: dict, analyser: Callable[[ModeleStructure], ResultatAnalyse], kb: float = 25.0) -> tuple[ResultatAnalyse, dict[str, RigiditeNoeud], dict[str, str]]:
    """Alterne analyse et calcul des rigidités jusqu'à concordance. m est modifié : ses barres portent les raideurs retenues.

    Près d'une limite (2/3 de Mj,Rd, ou limite de classe), le calcul pourrait basculer sans fin d'une valeur à l'autre : un assemblage qui a pris la raideur réduite Sj,ini/η la garde, et après trois
    tours un assemblage une fois semi-rigide le reste. Les deux choix sont permis par la norme ; le plus souple est gardé."""
    r = analyser(m)
    fige: set[str] = set()
    reduits: set[str] = set()
    for tour in range(TOURS):
        rig, refus = calculer(m, r, profils, materiaux, kb)
        for i, x in rig.items():
            if tour >= 3 and i in fige and x.classe == "rigide":
                x.classe = "semi-rigide"
            if x.classe != "rigide":
                fige.add(i)
                if abs(x.M) > 2 / 3 * x.courbe.MRd:
                    reduits.add(i)
            if i in reduits:
                x.Sj = x.courbe.Sini / x.courbe.eta
        if poser(m, rig) <= ECART:
            return r, rig, refus
        r = analyser(m)
    raise DonneesInvalides("Les rigidités des assemblages et l'analyse ne s'accordent pas après plusieurs reprises : un assemblage est trop souple ou trop proche de sa résistance.")


def negligees(m: ModeleStructure, rig: dict[str, RigiditeNoeud]) -> list[str]:
    """Assemblages semi-rigides ou articulés que l'analyse traite comme parfaitement rigides."""
    return [i for i, x in rig.items() if x.classe != "rigide" and "My" not in (m.barre(x.barre).raideur_i if x.bout == "i" else m.barre(x.barre).raideur_j)]
