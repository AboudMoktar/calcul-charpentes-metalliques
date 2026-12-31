"""Zones chargées et non chargées d'une surface : la charge d'exploitation est une action libre, à placer là où elle est la plus défavorable (EN 1991-1-1, 6.2.1(1)P).

Une surface est partagée en travées, d'un poteau à l'autre selon X ou Y. La charge choisie devient un cas par travée, réunis dans un groupe « travées alternées » : le générateur de combinaisons charge alors
une travée sur deux, puis deux voisines, au lieu de tout charger à la fois. La somme des zones redonne exactement la charge de départ.
"""

from __future__ import annotations

import numpy as np

from ..domaine.erreurs import DonneesInvalides
from .modele import CasCharge, ChargeSurface, GroupeCharges, ModeleStructure
from .surfaces import mailles

MAXIMUM = 12  # travées d'un groupe : au-delà, la chaîne de calcul deviendrait trop longue


def files(m: ModeleStructure, axe: str) -> list[float]:
    """Abscisses des files de poteaux selon X ou Y."""
    k = "xy".index(axe.lower())
    pts = {p.id: p for p in m.points}
    v = sorted(pts[b.i].xyz[k] for b in m.barres if b.i in pts and b.j in pts and abs(pts[b.i].z - pts[b.j].z) > 0.95 * m.longueur(b))
    return [x for i, x in enumerate(v) if not i or x - v[i - 1] > 0.05]


def travees(m: ModeleStructure, surface: str, axe: str) -> list[tuple[str, list[list[str]]]]:
    """(nom, mailles) de chaque travée de la surface qui a quelque chose à porter."""
    s = next((s for s in m.surfaces if s.id == surface), None)
    if s is None:
        raise DonneesInvalides(f"Surface introuvable : {surface}.")
    f, k = files(m, axe), "xy".index(axe.lower())
    if len(f) < 3:
        raise DonneesInvalides(f"Selon {axe.upper()}, il n'y a pas deux travées entre poteaux : rien à alterner.")
    r: dict[int, list[list[str]]] = {}
    for x in mailles(m, s):
        if x.ouverte:
            continue
        lo, hi = x.contour[:, k].min(), x.contour[:, k].max()
        n = int(np.searchsorted(f, (lo + hi) / 2)) - 1
        n = min(max(n, 0), len(f) - 2)  # un débord suit la travée de rive
        if hi - f[n + 1] > 0.05 and n < len(f) - 2 or f[n] - lo > 0.05 and n:
            raise DonneesInvalides(f"Une maille de la surface {surface} ({', '.join(x.points[:4])}) passe d'une travée à l'autre selon {axe.upper()} : elle ne peut pas être chargée à moitié. Choisissez l'autre direction.")
        r.setdefault(n, []).append(list(x.points))
    if len(r) < 2:
        raise DonneesInvalides(f"La surface {surface} n'occupe qu'une travée selon {axe.upper()}.")
    return [(f"travée {n + 1} selon {axe.upper()}", r[n]) for n in sorted(r)]


def alterner(m: ModeleStructure, surface: str, rang: int, axe: str, mode: str = "alternes") -> list[str]:
    """Remplace la charge `rang` de la surface par un cas par travée. Rend les nouveaux cas. Le cas d'origine garde ses autres charges, ou disparaît s'il n'en a plus."""
    s = next((s for s in m.surfaces if s.id == surface), None)
    if s is None or rang >= len(s.charges):
        raise DonneesInvalides("Choisissez une charge de surface.")
    c = s.charges[rang]
    cas = next(x for x in m.cas if x.id == c.cas)
    if cas.nature not in ("Exploitation", "Autre"):
        raise DonneesInvalides("Seule une charge d'exploitation se déplace d'une travée à l'autre. Les charges permanentes, la neige et le vent ont leurs propres règles.")
    if c.zone:
        raise DonneesInvalides("Cette charge est déjà limitée à une zone.")
    t = travees(m, surface, axe)
    if len(t) > MAXIMUM:
        raise DonneesInvalides(f"{len(t)} travées : au plus {MAXIMUM}. Partagez la surface.")
    nom = f"{surface} {c.libelle or c.cas}"[:40]
    pris = {g.nom for g in m.groupes_charges}
    n = 2
    base = nom
    while nom in pris:
        nom = f"{base[:36]} {n}"
        n += 1
    neufs, ids = [], {x.id for x in m.cas}
    for i, (titre, zone) in enumerate(t, 1):
        ident = f"{c.cas}_{surface}_{i}"
        while ident in ids:
            ident += "b"
        ids.add(ident)
        m.cas.append(CasCharge(id=ident, nom=f"{cas.nom or c.cas}, {surface}, {titre}", nature=cas.nature, categorie=cas.categorie, origine=cas.origine or c.origine, groupe=nom))
        neufs.append(ChargeSurface(**{**c.model_dump(), "cas": ident, "zone": zone}))
    s.charges = [*s.charges[:rang], *neufs, *s.charges[rang + 1:]]
    m.groupes_charges.append(GroupeCharges(nom=nom, mode=mode))
    reste = cas.poids_propre or any(x.cas == cas.id for x in [*m.charges_barres, *m.charges_points, *m.charges_panneaux, *m.deplacements_imposes, *(q for f in m.surfaces for q in f.charges)])
    if not reste:
        m.supprimer_cas(cas.id)
    return [x.cas for x in neufs]
