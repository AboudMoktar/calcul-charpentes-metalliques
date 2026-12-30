"""Modifications géométriques d'ensemble : déplacer, tourner, symétriser, aligner, diviser, raccorder, grouper, poser sur l'appui.

Chaque fonction rend un nouveau modèle. Barres, appuis, charges et assemblages liés aux points suivent toujours.
"""

from __future__ import annotations

import math

import numpy as np

from ..domaine.erreurs import DonneesInvalides
from .analytique import TOLERANCE, axes_locaux
from .modele import Appui, Barre, ModeleStructure, Point


def _points_de(m: ModeleStructure, barres, points) -> list[str]:
    r = dict.fromkeys(points)
    for b in m.barres:
        if b.id in barres:
            r[b.i] = r[b.j] = None
    if not r:
        raise DonneesInvalides("Choisissez des barres ou des points.")
    return list(r)


def _deplacer_vers(m: ModeleStructure, neufs: dict[str, tuple]) -> ModeleStructure:
    """Donne leurs nouvelles coordonnées aux points, sans tolérer qu'une barre devienne nulle."""
    r = m.model_copy(deep=True)
    for i, p in neufs.items():
        q = r.point(i)
        q.x, q.y, q.z = (round(float(v), 9) + 0.0 for v in p)
    for b in r.barres:
        if r.longueur(b) < TOLERANCE:
            raise DonneesInvalides(f"{b.id} n'aurait plus de longueur.")
    if r.type_analyse == "plan" and len({round(p.y, 6) for p in r.points}) > 1:
        r.type_analyse = "espace"
    return r


def deplacer(m, barres=(), points=(), dx=0.0, dy=0.0, dz=0.0) -> ModeleStructure:
    return _deplacer_vers(m, {i: np.array(m.point(i).xyz) + (dx, dy, dz) for i in _points_de(m, barres, points)})


def _matrice(axe: str, degres: float) -> np.ndarray:
    c, s = math.cos(math.radians(degres)), math.sin(math.radians(degres))
    return {"x": np.array([[1, 0, 0], [0, c, -s], [0, s, c]]), "y": np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]]), "z": np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])}[axe]


def tourner(m, barres=(), points=(), axe="z", degres=0.0, centre=(0.0, 0.0, 0.0)) -> ModeleStructure:
    """Rotation des points. Les charges, exprimées dans le repère global, gardent leur direction."""
    R, c = _matrice(axe, degres), np.array(centre, float)
    r = _deplacer_vers(m, {i: R @ (np.array(m.point(i).xyz) - c) + c for i in _points_de(m, barres, points)})
    _garder_orientation(m, r, set(barres) | {b.id for b in m.barres if b.i in points and b.j in points}, lambda v: R @ v)
    return r


def _garder_orientation(avant, apres, barres, f) -> None:
    """Règle l'angle de section pour que l'âme suive le mouvement, et pas la convention de repère."""
    for b in apres.barres:
        if b.id not in barres:
            continue
        a = avant.barre(b.id)
        z = f(axes_locaux(avant.point(a.i).xyz, avant.point(a.j).xyz, a.angle)[2])
        R0 = axes_locaux(apres.point(b.i).xyz, apres.point(b.j).xyz, 0.0)
        ang = math.degrees(math.atan2(-float(z @ R0[1]), float(z @ R0[2])))
        b.angle = round(ang % 360, 6) % 360


def _copier(m, barres, f, reflechi: bool) -> tuple[ModeleStructure, list[str]]:
    """Copie des barres, de leurs appuis, charges et assemblages, points transformés par f. Un point déjà présent est réutilisé."""
    r = m.model_copy(deep=True)
    corr: dict[str, str] = {}
    places = {tuple(np.round(p.xyz, 6)): p.id for p in r.points}
    for i in _points_de(m, barres, ()):
        q = tuple(np.round(f(np.array(m.point(i).xyz)), 6) + 0.0)
        if q not in places:
            places[q] = r.libre("N", "points")
            r.points.append(Point(id=places[q], x=q[0], y=q[1], z=q[2]))
        corr[i] = places[q]
    existantes = {frozenset((b.i, b.j)) for b in m.barres}
    noms: dict[str, str] = {}
    for b in m.barres:
        if b.id in barres and frozenset((corr[b.i], corr[b.j])) not in existantes and corr[b.i] != corr[b.j]:
            pre = b.id.rstrip("0123456789") or "B"
            noms[b.id] = r.libre(pre, "barres")
            maj = {"id": noms[b.id], "i": corr[b.i], "j": corr[b.j]}
            r.barres.append(b.model_copy(update=maj, deep=True))
    if not noms:
        raise DonneesInvalides("La copie retombe sur les barres existantes : rien n'est ajouté.")
    touches = {p for b in m.barres if b.id in noms for p in (b.i, b.j)}
    tenus = {a.point for a in r.appuis}
    for a in m.appuis:
        if a.point in touches and corr[a.point] not in tenus:
            r.appuis.append(a.model_copy(update={"point": corr[a.point]}, deep=True))
    r.charges_barres += [c.model_copy(update={"barre": noms[c.barre]}) for c in m.charges_barres if c.barre in noms]
    r.charges_points += [c.model_copy(update={"point": corr[c.point]}) for c in m.charges_points if c.point in touches and corr[c.point] != c.point]
    r.deplacements_imposes += [c.model_copy(update={"point": corr[c.point]}) for c in m.deplacements_imposes if c.point in touches and corr[c.point] != c.point]
    r.verifications += [v.model_copy(update={"barre": noms[v.barre]}, deep=True) for v in m.verifications if v.barre in noms]
    copier_panneaux(m, r, corr)
    copier_surfaces(m, r, noms, corr)
    for a in m.assemblages:
        if a.barre in noms and (not a.support or a.support in noms):
            r.assemblages.append(a.model_copy(update={"id": r.libre(a.id.rstrip("0123456789") or "A", "assemblages"), "barre": noms[a.barre], "support": noms.get(a.support, "")}, deep=True))
    if r.type_analyse == "plan" and len({round(p.y, 6) for p in r.points}) > 1:
        r.type_analyse = "espace"
    _garder_orientation_copies(m, r, noms, f, reflechi)
    return r, list(noms.values())


def copier_panneaux(m: ModeleStructure, r: ModeleStructure, corr: dict[str, str]) -> None:
    """Ajoute à r la copie des panneaux dont les quatre coins ont été copiés, avec leurs charges."""
    la = {frozenset(p.points) for p in r.panneaux}
    for p in m.panneaux:
        if set(p.points) <= set(corr) and frozenset(neufs := [corr[x] for x in p.points]) not in la:
            nom = r.libre(p.id.rstrip("0123456789") or "V", "panneaux")
            r.panneaux.append(p.model_copy(update={"id": nom, "points": neufs}, deep=True))
            r.charges_panneaux += [c.model_copy(update={"panneau": nom}) for c in m.charges_panneaux if c.panneau == p.id]


def copier_surfaces(m: ModeleStructure, r: ModeleStructure, noms: dict[str, str], corr: dict[str, str]) -> None:
    """Ajoute à r la copie des surfaces dont toutes les barres ont été copiées."""
    for s in m.surfaces:
        if set(s.barres) <= set(noms):
            r.surfaces.append(s.model_copy(update={"id": r.libre(s.id.rstrip("0123456789") or "S", "surfaces"), "barres": [noms[b] for b in s.barres], "porteuse": noms.get(s.porteuse, ""),
                                                   "ouvertures": [[corr.get(p, p) for p in x] for x in s.ouvertures]}, deep=True))


def _garder_orientation_copies(m, r, noms, f, reflechi):
    o = f(np.zeros(3))
    for a, n in noms.items():
        src, b = m.barre(a), r.barre(n)
        R = axes_locaux(m.point(src.i).xyz, m.point(src.j).xyz, src.angle)
        z, y = f(R[2]) - o, f(R[1]) - o
        R0 = axes_locaux(r.point(b.i).xyz, r.point(b.j).xyz, 0.0)
        b.angle = round(math.degrees(math.atan2(-float(z @ R0[1]), float(z @ R0[2]))) % 360, 6) % 360
        if reflechi and b.decalage_y:  # une symétrie retourne l'axe y local
            R1 = axes_locaux(r.point(b.i).xyz, r.point(b.j).xyz, b.angle)
            b.decalage_y *= float(np.sign(y @ R1[1]))


def symetrie(m, barres, axe="x", position=0.0) -> tuple[ModeleStructure, list[str]]:
    """Copie symétrique par rapport au plan perpendiculaire à `axe`, à la cote `position`. Charges copiées sans changer de signe : à contrôler."""
    k = "xyz".index(axe)

    def f(p):
        q = np.array(p, float)
        q[k] = 2 * position - q[k]
        return q

    return _copier(m, set(barres), f, True)


def copie_tournante(m, barres, axe="z", degres=90.0, centre=(0.0, 0.0, 0.0), fois=1) -> tuple[ModeleStructure, list[str]]:
    c, r, tous = np.array(centre, float), m, []
    for n in range(1, fois + 1):
        R = _matrice(axe, degres * n)
        r, ids = _copier(r, set(barres), lambda p, R=R: R @ (np.asarray(p, float) - c) + c, False)
        tous += ids
    return r, tous


def aligner(m, points, axe: str, valeur: float | None = None) -> ModeleStructure:
    """Donne la même coordonnée à tous les points choisis : `valeur`, ou celle du premier."""
    if len(points) < 1:
        raise DonneesInvalides("Choisissez des points.")
    k = "xyz".index(axe)
    v = m.point(points[0]).xyz[k] if valeur is None else valeur
    return _deplacer_vers(m, {i: [v if j == k else x for j, x in enumerate(m.point(i).xyz)] for i in points})


def diviser(m, barre: str, parts: int = 0, distances: list[float] | None = None) -> tuple[ModeleStructure, list[str]]:
    """Pose des points sur une barre, qui reste d'un seul tenant : d'autres barres peuvent alors s'y raccorder."""
    r, b = m.model_copy(deep=True), m.barre(barre)
    a, c = np.array(m.point(b.i).xyz), np.array(m.point(b.j).xyz)
    L = float(np.linalg.norm(c - a))
    ds = distances if distances else [L * i / parts for i in range(1, parts)]
    if not ds or any(not TOLERANCE < d < L - TOLERANCE for d in ds):
        raise DonneesInvalides("Donnez au moins deux parts, ou des distances comprises entre les deux bouts de la barre.")
    ids = []
    for d in ds:
        p = np.round(a + (c - a) * d / L, 9)
        if any(math.dist(p, q.xyz) < TOLERANCE for q in r.points):
            continue
        ids.append(r.libre("N", "points"))
        r.points.append(Point(id=ids[-1], x=p[0], y=p[1], z=p[2]))
    return r, ids


def couper(m, barre: str, point: str) -> tuple[ModeleStructure, str]:
    """Coupe une barre en deux pièces à un point qu'elle traverse. Charges et réglages sont répartis ; la coupe est encastrée."""
    r, b = m.model_copy(deep=True), m.barre(barre)
    a, c, p = (np.array(m.point(i).xyz) for i in (b.i, b.j, point))
    L = float(np.linalg.norm(c - a))
    x = float((p - a) @ (c - a) / L)
    if not TOLERANCE < x < L - TOLERANCE or np.linalg.norm(a + (c - a) * x / L - p) > TOLERANCE:
        raise DonneesInvalides(f"{point} n'est pas sur {barre}, entre ses deux bouts.")
    n = r.libre(b.id.rstrip("0123456789") or "B", "barres")
    u = r.barre(barre)
    r.barres.insert(r.barres.index(u) + 1, u.model_copy(update={"id": n, "i": point, "relache_i": [], "raideur_i": {}}, deep=True))
    u.j, u.relache_j, u.raideur_j = point, [], {}
    charges = []
    for ch in r.charges_barres:
        if ch.barre != barre:
            charges.append(ch)
            continue
        if ch.genre == "thermique":
            charges += [ch, ch.model_copy(update={"barre": n})]
            continue
        if ch.genre != "repartie":
            charges.append(ch if ch.a < x else ch.model_copy(update={"barre": n, "a": ch.a - x}))
            continue
        fin = L if ch.b is None else min(ch.b, L)
        q2 = ch.q1 if ch.q2 is None else ch.q2
        q = lambda s, ch=ch, q2=q2, fin=fin: ch.q1 + (q2 - ch.q1) * (s - ch.a) / (fin - ch.a)  # noqa: E731
        for barre_, d0, d1, o in ((barre, 0.0, x, 0.0), (n, x, L, x)):
            s0, s1 = max(d0, ch.a), min(d1, fin)
            if s1 > s0 + 1e-9:
                charges.append(ch.model_copy(update={"barre": barre_, "a": s0 - o, "b": s1 - o, "q1": q(s0), "q2": None if ch.q2 is None else q(s1)}))
    r.charges_barres = charges
    for s in r.surfaces:
        if barre in s.barres:
            s.barres.insert(s.barres.index(barre) + 1, n)
    for s in r.assemblages:
        if s.barre == barre and s.bout == "j":
            s.barre = n
    for v in [v for v in r.verifications if v.barre == barre]:
        v.maintiens = []  # abscisses à revoir : on ne garde rien de faux
        r.verifications.append(v.model_copy(update={"barre": n}, deep=True))
    r.bracons = [b for b in r.bracons if barre not in (b.barre, b.panne)]
    return r, n


def fusionner_points(m, tolerance: float = 0.005) -> tuple[ModeleStructure, int]:
    """Réunit les points plus proches que `tolerance` : les barres se raccordent."""
    r, garde, n = m.model_copy(deep=True), [], 0
    vers = {}
    for p in r.points:
        q = next((q for q in garde if math.dist(p.xyz, q.xyz) <= tolerance), None)
        if q is None:
            garde.append(p)
        else:
            vers[p.id] = q.id
            n += 1
    r.points = garde
    for b in r.barres:
        b.i, b.j = vers.get(b.i, b.i), vers.get(b.j, b.j)
    for c in [*r.charges_points, *r.deplacements_imposes]:
        c.point = vers.get(c.point, c.point)
    for p in list(r.panneaux):
        p.points = [vers.get(x, x) for x in p.points]
        if len(set(p.points)) < 4:
            r.supprimer_panneau(p.id)
    ap = {}
    for a in r.appuis:
        a.point = vers.get(a.point, a.point)
        if a.point in ap:
            b = {*ap[a.point].bloques, *a.bloques}
            ap[a.point] = Appui(point=a.point, bloques=list(b), ressorts={d: v for d, v in {**a.ressorts, **ap[a.point].ressorts}.items() if d not in b})
        else:
            ap[a.point] = a
    r.appuis = list(ap.values())
    for b in [b for b in r.barres if b.i == b.j]:
        r.supprimer_barre(b.id)
    return r, n


def grouper(m, barres, nom: str) -> ModeleStructure:
    r = m.model_copy(deep=True)
    for b in r.barres:
        if b.id in barres:
            b.groupe = nom.strip()
    return r


def _demi(d: dict, forme: str) -> tuple[float, float]:
    return (d.get("h") or d["d"]) / 2, (d.get("b") or d["d"]) / 2


def poser(m, barres, sections: dict) -> tuple[ModeleStructure, int]:
    """Décale chaque barre choisie pour que sa face inférieure repose sur le dessus de la barre qui la porte (pannes sur arbalétriers).

    `sections` : profilé → section (forme et dimensions). La ligne des points ne bouge pas : seul l'axe réel est décalé.
    """
    r, n = m.model_copy(deep=True), 0
    pts = {p.id: np.array(p.xyz) for p in m.points}
    for i in barres:
        b = r.barre(i)
        if b.profil not in sections:
            continue
        R, besoin = axes_locaux(pts[b.i], pts[b.j], b.angle), None
        for s in m.barres:
            if s.id == i or s.id in barres or s.profil not in sections or s.nature in ("Poteau", "Contreventement"):
                continue
            a, c = pts[s.i], pts[s.j]
            L = np.linalg.norm(c - a)
            touche = [p for p in (pts[b.i], pts[b.j]) if -TOLERANCE < (t := float((p - a) @ (c - a) / L)) < L + TOLERANCE and np.linalg.norm(a + (c - a) * t / L - p) < TOLERANCE]
            Rs = axes_locaux(a, c, s.angle)
            if not touche or abs(R[0] @ Rs[0]) > 0.5:
                continue
            (hs, _), (hb, bb) = _demi(sections[s.profil].d, sections[s.profil].forme), _demi(sections[b.profil].d, sections[b.profil].forme)
            nz = Rs[2] if Rs[2] @ R[2] > 0 else -Rs[2]
            bas = min(float((y * R[1] - hb * R[2]) @ nz) for y in (-bb, bb))
            d = (hs - bas) / float(R[2] @ nz)
            besoin = d if besoin is None else max(besoin, d)
        if besoin is not None:
            b.decalage_z = round(besoin, 1) if round(besoin, 1) >= besoin else round(besoin + 0.05, 1)
            n += 1
    if not n:
        raise DonneesInvalides("Aucune des barres choisies ne repose sur une autre.")
    return r, n


__all__ = ["Barre", "aligner", "copie_tournante", "couper", "deplacer", "diviser", "fusionner_points", "grouper", "poser", "symetrie", "tourner"]
