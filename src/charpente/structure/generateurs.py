"""Générateurs paramétriques. Ils créent points, barres et appuis ; jamais de charge ni de coefficient."""

from __future__ import annotations

import math

from ..domaine.erreurs import DonneesInvalides
from .modele import APPUIS_USUELS, BANDES, LIAISONS_USUELLES, Appui, Barre, ModeleStructure, Point
from .transformations import copier_panneaux, copier_surfaces

ARTICULEE = LIAISONS_USUELLES["Articulée"]


class _Ajout:
    def __init__(self, m: ModeleStructure, profil: str, materiau: str):
        self.m, self.profil, self.materiau = m, profil, materiau
        self.n = {"N": len(m.points), "B": len(m.barres)}
        self.pris = {p.id for p in m.points} | {b.id for b in m.barres}
        self.index = {tuple(round(v, 4) for v in p.xyz): p.id for p in m.points}
        self.points, self.barres, self.appuis = [], [], []

    def _nom(self, prefixe):
        k = "N" if prefixe == "N" else "B"
        while True:
            self.n[k] += 1
            if f"{prefixe}{self.n[k]}" not in self.pris:
                self.pris.add(f"{prefixe}{self.n[k]}")
                return f"{prefixe}{self.n[k]}"

    def point(self, x, y, z) -> str:
        """Réutilise un point existant au même endroit : les parties ajoutées se raccordent."""
        k = tuple(round(v, 4) for v in (x, y, z))
        if k not in self.index:
            self.index[k] = self._nom("N")
            self.points.append(Point(id=self.index[k], x=x, y=y, z=z))
        return self.index[k]

    def barre(self, i, j, nature, prefixe="B", profil=None, articulee=False, groupe=""):
        self.barres.append(Barre(id=self._nom(prefixe), i=i, j=j, profil=profil or self.profil, materiau=self.materiau, nature=nature, groupe=groupe,
                                 relache_i=ARTICULEE if articulee else [], relache_j=ARTICULEE if articulee else []))

    def appui(self, p, genre):
        if p not in {a.point for a in [*self.m.appuis, *self.appuis]}:
            self.appuis.append(Appui(point=p, bloques=APPUIS_USUELS[genre]))

    def terminer(self) -> ModeleStructure:
        n = self.m.model_copy(deep=True)
        n.points, n.barres, n.appuis = [*n.points, *self.points], [*n.barres, *self.barres], [*n.appuis, *self.appuis]
        if len({round(p.y, 6) for p in n.points}) > 1:
            n.type_analyse = "espace"
        return n


def _positif(**v):
    pb = [f"{k.replace('_', ' ').capitalize()} : une valeur strictement positive est attendue." for k, x in v.items() if not x or x <= 0]
    if pb:
        raise DonneesInvalides(pb)


def poutre_continue(m: ModeleStructure, travees: list[float], profil: str, materiau: str, x0=0.0, y0=0.0, z0=0.0) -> ModeleStructure:
    if not travees:
        raise DonneesInvalides("Indiquez au moins une travée.")
    for t in travees:
        _positif(travee=t)
    a, x = _Ajout(m, profil, materiau), x0
    pts = [a.point(x0, y0, z0)]
    for t in travees:
        x += t
        pts.append(a.point(x, y0, z0))
    a.barre(pts[0], pts[-1], "Poutre", "P")
    for k, p in enumerate(pts):
        a.appui(p, "Articulation" if k == 0 else "Appui glissant selon X")
    return a.terminer()


def portiques(m: ModeleStructure, portee: float, hauteur: float, faitage: float, profil_poteau: str, profil_traverse: str, materiau: str,
              pied: str = "Articulation", nombre: int = 1, entraxe: float = 0.0, profil_panne: str = "", pannes_par_versant: int = 0,
              x0=0.0, y0=0.0) -> ModeleStructure:
    """Portiques à deux versants, éventuellement répétés selon Y et reliés par des pannes articulées."""
    _positif(portee=portee, hauteur=hauteur)
    if faitage < hauteur:
        raise DonneesInvalides("Le faîtage doit être au moins aussi haut que les poteaux.")
    if nombre > 1:
        _positif(entraxe=entraxe)
    if nombre > 1 and (not profil_panne or pannes_par_versant < 2):
        raise DonneesInvalides("Plusieurs portiques doivent être reliés : choisissez un profilé de panne et au moins 2 pannes par versant.")
    a, lignes = _Ajout(m, profil_poteau, materiau), []
    for k in range(nombre):
        y = y0 + k * entraxe
        p1, h1 = a.point(x0, y, 0), a.point(x0, y, hauteur)
        p2, h2 = a.point(x0 + portee, y, 0), a.point(x0 + portee, y, hauteur)
        g = f"Portique{k + 1}"
        a.barre(p1, h1, "Poteau", "PO", groupe=g)
        a.barre(p2, h2, "Poteau", "PO", groupe=g)
        if faitage > hauteur:
            f = a.point(x0 + portee / 2, y, faitage)
            a.barre(h1, f, "Arbalétrier", "AR", profil_traverse, groupe=g)
            a.barre(h2, f, "Arbalétrier", "AR", profil_traverse, groupe=g)
        else:
            a.barre(h1, h2, "Traverse", "TR", profil_traverse, groupe=g)
        for p in (p1, p2):
            a.appui(p, pied)
        if profil_panne and pannes_par_versant >= 2:
            ligne, n = [], pannes_par_versant
            for i in range(2 * n - 1):
                t = i / (2 * n - 2)
                ligne.append(a.point(x0 + t * portee, y, hauteur + (faitage - hauteur) * (1 - abs(2 * t - 1))))
            lignes.append(ligne)
    for l1, l2 in zip(lignes, lignes[1:], strict=False):
        for p, q in zip(l1, l2, strict=True):
            a.barre(p, q, "Panne", "PA", profil_panne, articulee=True)
    return a.terminer()


def ferme(m: ModeleStructure, portee: float, hauteur: float, panneaux: int, genre: str, profil_membrure: str, profil_ame: str, materiau: str,
          x0=0.0, y0=0.0, z0=0.0) -> ModeleStructure:
    """Ferme à membrures parallèles : « Pratt », « Howe » ou « Warren ». Membrures continues, âme articulée."""
    _positif(portee=portee, hauteur=hauteur)
    if panneaux < 2 or panneaux % 2:
        raise DonneesInvalides("Le nombre de panneaux doit être pair, au moins 2.")
    if genre not in ("Pratt", "Howe", "Warren"):
        raise DonneesInvalides("Type de ferme inconnu.")
    a, d = _Ajout(m, profil_membrure, materiau), portee / panneaux
    bas = [a.point(x0 + i * d, y0, z0) for i in range(panneaux + 1)]
    haut = [a.point(x0 + i * d, y0, z0 + hauteur) for i in range(panneaux + 1)]
    a.barre(bas[0], bas[-1], "Membrure inférieure", "MI")
    a.barre(haut[0], haut[-1], "Membrure supérieure", "MS")
    for i in range(panneaux + 1):
        if genre != "Warren" or i % 2 == 0 or i in (0, panneaux):
            a.barre(bas[i], haut[i], "Montant", "MO", profil_ame, articulee=True)
    for i in range(panneaux):
        gauche = i < panneaux / 2
        vers_bas = {"Pratt": gauche, "Howe": not gauche, "Warren": i % 2 == 0}[genre]
        a.barre(*((haut[i], bas[i + 1]) if vers_bas else (bas[i], haut[i + 1])), "Diagonale", "DI", profil_ame, articulee=True)
    a.appui(bas[0], "Articulation")
    a.appui(bas[-1], "Appui glissant selon X")
    return a.terminer()


def repeter(m: ModeleStructure, ids: list[str], dx: float, dy: float, dz: float, fois: int) -> ModeleStructure:
    """Copie des barres, avec leurs appuis et leurs charges."""
    if fois < 1 or math.hypot(dx, dy, dz) < 1e-3:
        raise DonneesInvalides("Indiquez un déplacement non nul et au moins une copie.")
    src = [m.barre(i) for i in ids]
    if not src:
        raise DonneesInvalides("Choisissez au moins une barre.")
    a, appuis = _Ajout(m, "", ""), {x.point: x for x in m.appuis}
    cp, cb, cv, ca, ci, tous = [], [], [], [], [], []
    pris_a = {x.id for x in m.assemblages}
    for k in range(1, fois + 1):
        corr, noms = {}, {}
        for b in src:
            for p in (b.i, b.j):
                if p not in corr:
                    q = m.point(p)
                    corr[p] = a.point(q.x + k * dx, q.y + k * dy, q.z + k * dz)
            nom = a._nom("".join(c for c in b.id if not c.isdigit()) or "B")
            noms[b.id] = nom
            a.barres.append(b.model_copy(update={"id": nom, "i": corr[b.i], "j": corr[b.j]}))
            cb += [c.model_copy(update={"barre": nom}) for c in m.charges_barres if c.barre == b.id]
        tous.append((corr, noms))
        cv += [v.model_copy(update={"barre": noms[v.barre]}, deep=True) for v in m.verifications if v.barre in noms]
        for s in m.assemblages:  # un assemblage suit si son support est copié aussi
            if s.barre in noms and (not s.support or s.support in noms):
                n_ = 1
                while (i := f"{s.id.rstrip('0123456789') or 'A'}{n_}") in pris_a:
                    n_ += 1
                pris_a.add(i)
                ca.append(s.model_copy(update={"id": i, "barre": noms[s.barre], "support": noms.get(s.support, "")}, deep=True))
        for p, q in corr.items():
            if p in appuis and q not in {x.point for x in [*m.appuis, *a.appuis]}:
                a.appuis.append(appuis[p].model_copy(update={"point": q}, deep=True))
            cp += [c.model_copy(update={"point": q}) for c in m.charges_points if c.point == p and q != p]
            ci += [c.model_copy(update={"point": q}) for c in m.deplacements_imposes if c.point == p and q != p]
    n = a.terminer()
    n.deplacements_imposes = [*n.deplacements_imposes, *ci]
    n.verifications, n.assemblages = [*n.verifications, *cv], [*n.assemblages, *ca]
    n.charges_barres, n.charges_points = [*n.charges_barres, *cb], [*n.charges_points, *cp]
    for corr, noms in tous:
        copier_panneaux(m, n, corr)
        copier_surfaces(m, n, noms, corr)
    return n


def charge_surfacique(m: ModeleStructure, ids: list[str], q: float, cas: str, direction: str = "z", repere: str = "global") -> ModeleStructure:
    """Répartit une charge de surface (kN/m²) sur des barres parallèles, chacune portant la moitié de l'écart qui la sépare de ses voisines.

    Repère « projete » : charge rapportée à la surface horizontale (neige). « local » : pression perpendiculaire, selon l'axe z local de chaque barre.
    """
    import numpy as np

    from .modele import ChargeBarre

    if len(ids) < 2:
        raise DonneesInvalides("Choisissez au moins deux barres parallèles.")
    if not q:
        raise DonneesInvalides("Indiquez une charge non nulle.")
    bs = [m.barre(i) for i in ids]
    A = np.array([m.point(b.i).xyz for b in bs])
    D = np.array([m.point(b.j).xyz for b in bs]) - A
    U = D / np.linalg.norm(D, axis=1)[:, None]
    U *= np.sign(U @ U[0])[:, None]
    if np.abs(np.linalg.norm(np.cross(U, U[0]), axis=1)).max() > 1e-3:
        raise DonneesInvalides("Ces barres ne sont pas parallèles entre elles.")
    P = A - (A @ U[0])[:, None] * U[0]  # trace de chaque barre dans le plan perpendiculaire
    if repere == "projete":
        P[:, 2] = 0.0
        if abs(U[0][2]) > 1e-3:
            raise DonneesInvalides("Charge projetée : les barres porteuses doivent être horizontales.")
    lignes: list[list[int]] = []
    for k in range(len(bs)):  # barres d'une même file, bout à bout
        for li in lignes:
            if np.linalg.norm(P[k] - P[li[0]]) < 1e-3:
                li.append(k)
                break
        else:
            lignes.append([k])
    if len(lignes) < 2:
        raise DonneesInvalides("Ces barres sont alignées : la largeur portée ne peut pas être déterminée.")
    T = np.array([P[li[0]] for li in lignes])
    axe = np.linalg.svd(T - T.mean(axis=0))[2][0]
    ordre = np.argsort(T @ axe)
    ecarts = np.linalg.norm(np.diff(T[ordre], axis=0), axis=1)
    n = m.model_copy(deep=True)
    for r, k in enumerate(ordre):
        largeur = (ecarts[r - 1] / 2 if r else 0) + (ecarts[r] / 2 if r < len(ecarts) else 0)
        n.charges_barres += [ChargeBarre(source=BANDES, cas=cas, barre=bs[i].id, q1=round(float(q * largeur), 9), direction=direction, repere=repere) for i in lignes[k]]
    return n
