"""Calcul par parties : quelques barres sorties d'une structure déjà calculée, dans un modèle à elles.

Aux points de coupure, là où d'autres barres de la structure s'attachaient, la partie est tenue et reçoit les six déplacements que la structure complète y avait, combinaison par combinaison. Avec ses propres
charges, elle retrouve alors exactement les efforts, les réactions et la déformée qu'elle avait dans l'ensemble : c'est vérifié à l'extraction.

Cela sert à étudier un détail, à mailler plus fin, à changer une charge locale ou un assemblage. Limite, écrite dans le modèle : ces déplacements ne changent plus. Si l'on modifie la raideur ou les charges de la
partie, l'influence sur le reste, et du reste sur elle, n'est pas reprise : il faut revenir à la structure complète.
"""

from __future__ import annotations

import numpy as np

from ..domaine.erreurs import DonneesInvalides
from .modele import DDL, Appui, CasCharge, DeplacementImpose, ModeleStructure
from .resultats import ResultatAnalyse

PREFIXE = "BORD_"
MAX = 60  # combinaisons reprises sans choix de l'utilisateur
TOLERANCE = 1e-3  # écart admis avec la structure complète


def extraire(m: ModeleStructure, r: ResultatAnalyse, barres: list[str], combinaisons: list[str] | None = None) -> ModeleStructure:
    """r : analyse à jour de m. combinaisons : celles à reprendre ; toutes si elles ne sont pas trop nombreuses."""
    garde = set(barres)
    if inconnues := garde - {b.id for b in m.barres}:
        raise DonneesInvalides("Barre introuvable : " + ", ".join(sorted(inconnues)) + ".")
    if not garde:
        raise DonneesInvalides("Choisissez au moins une barre.")
    if len(garde) == len(m.barres):
        raise DonneesInvalides("Toute la structure est choisie : il n'y a rien à extraire.")
    if m.panneaux:
        raise DonneesInvalides("Une partie ne peut pas être extraite d'une structure à panneaux.")
    if m.phases:
        raise DonneesInvalides("Une partie ne peut pas être extraite d'un calcul par phases : ses efforts dépendent de l'ordre du montage.")
    if m.options.defaut_arc:
        raise DonneesInvalides("Une partie ne peut pas être extraite d'une analyse avec défauts en arc : chaque combinaison y a plusieurs résultats. Décochez cette option.")
    if not m.combinaisons:
        raise DonneesInvalides("Définissez d'abord les combinaisons : les déplacements de bord sont repris pour chacune.")
    choix = [c for c in m.combinaisons if combinaisons is None or c.id in set(combinaisons)]
    if not choix or len(choix) > MAX and combinaisons is None:
        raise DonneesInvalides(f"Choisissez les combinaisons à reprendre : il y en a {len(m.combinaisons)}, {MAX} au plus sans choix.")
    dedans = np.array([b in garde for b in r.barres])
    noeuds = set(r.connexion[dedans].ravel().tolist())
    coupe = sorted(noeuds & set(r.connexion[~dedans].ravel().tolist()))
    x = m.model_copy(deep=True)
    pris = {r.points[k] for k in noeuds}
    x.points = [p for p in x.points if p.id in pris]
    x.barres = [b for b in x.barres if b.id in garde]
    ids = {p.id for p in x.points}
    bords = [r.points[k] for k in coupe]
    bloques = [d for d in DDL if m.type_analyse != "plan" or d in ("dx", "dz", "ry")]
    x.appuis = [a for a in x.appuis if a.point in ids and a.point not in bords] + [Appui(point=p, bloques=bloques) for p in bords]
    x.charges_points = [c for c in x.charges_points if c.point in ids]
    x.charges_barres = [c for c in m.charges_effectives if c.barre in garde]  # celles des surfaces deviennent des charges de barres
    x.surfaces = []
    x.deplacements_imposes = [c for c in x.deplacements_imposes if c.point in ids and c.point not in bords]
    x.verifications = [v for v in x.verifications if v.barre in garde]
    x.assemblages = [a for a in x.assemblages if a.barre in garde and (not a.support or a.support in garde)]
    x.bracons = [b for b in x.bracons if b.barre in garde and b.panne in garde]
    x.fondations = [f for f in x.fondations if set(f.points) <= ids - set(bords)]
    x.selection = x.programme = x.conception = x.seisme = None
    x.options.charge_critique, x.options.modes, x.options.masses = False, 0, {}
    x.combinaisons = []
    for c in choix if bords else []:
        nom = PREFIXE + c.id
        if len(nom) > 40 or any(k.id == nom for k in m.cas):
            raise DonneesInvalides(f"Le nom de la combinaison {c.id} ne permet pas de nommer son cas de bord : renommez-la.")
        x.cas.append(CasCharge(id=nom, nom=f"Déplacements de bord sous {c.id}", nature="Autre", origine="Repris de la structure complète ; à refaire si la partie ou la structure change"))
        u = r.deplacement_noeuds(c.id)
        for k, p in zip(coupe, bords, strict=True):
            v = np.where([d in bloques for d in DDL], u[k] * 1000, 0.0)
            if np.any(v):
                x.deplacements_imposes.append(DeplacementImpose(cas=nom, point=p, **{d: float(y) for d, y in zip(DDL, v, strict=True)}))
        x.combinaisons.append(c.model_copy(update={"facteurs": {**c.facteurs, nom: 1.0}}))
    if not bords:  # partie indépendante : rien ne la liait au reste
        x.combinaisons = [c.model_copy(deep=True) for c in choix]
    return x


def ecart(r: ResultatAnalyse, partie: ResultatAnalyse, combinaisons: list[str]) -> float:
    """Plus grand écart entre les efforts des barres dans la partie et dans la structure, aux deux bouts, rapporté au plus grand effort de la partie (kN et kN.m)."""
    pire = fort = 0.0
    for c in combinaisons:
        for b in dict.fromkeys(partie.barres):
            u, v = r.efforts(c, b, 3), partie.efforts(c, b, 3)
            for k in ("N", "Vy", "Vz", "Mt", "My", "Mz"):
                for bout in (0, -1):
                    pire, fort = max(pire, abs(float(u[k][bout] - v[k][bout]))), max(fort, abs(float(u[k][bout])))
    return pire / max(fort, 1e-9)
