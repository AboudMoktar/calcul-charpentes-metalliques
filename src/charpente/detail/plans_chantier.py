"""Plans de toiture, de montage et de perçage, tirés de la même maquette que les autres."""

from __future__ import annotations

import math
from collections import defaultdict

import numpy as np

from ..cao import metal
from ..domaine.erreurs import DonneesInvalides
from ..structure.modele import ModeleStructure
from .nomenclature import ensembles
from .pieces import PROFILES, ModeleDetail, Piece
from .plans import Options, PlanGenere, X, Y, _Feuille, nombre, vue_ensemble

VERTICAL = 0.2


def _presentes(d: ModeleDetail) -> set[str]:
    return {p.id for p in d.pieces if p.genre in PROFILES}


def barres_de_toiture(m: ModeleStructure) -> set[str]:
    """Barres qui ferment la toiture : à la cote la plus haute atteinte au-dessus de chacun de leurs deux bouts."""
    P = {p.id: np.array(p.xyz) for p in m.points}
    segs = [(P[b.i], P[b.j]) for b in m.barres if math.hypot(*(P[b.j] - P[b.i])[:2]) > VERTICAL * np.linalg.norm(P[b.j] - P[b.i])]
    if not segs:
        return set()
    A, B = np.array([s[0] for s in segs]), np.array([s[1] for s in segs])
    U = B - A
    U2 = (U[:, :2] ** 2).sum(1)

    def haut(q):  # cote la plus haute des barres qui passent à l'aplomb du point
        t = np.clip(((q[:2] - A[:, :2]) * U[:, :2]).sum(1) / U2, 0, 1)
        c = A + U * t[:, None]
        pres = np.hypot(*(c[:, :2] - q[:2]).T) < 0.02
        return c[pres, 2].max() if pres.any() else -math.inf

    r = set()
    for b in m.barres:
        a, c = P[b.i], P[b.j]
        if math.hypot(*(c - a)[:2]) > VERTICAL * np.linalg.norm(c - a) and all(q[2] >= haut(q) - 0.05 for q in (a, c, (a + c) / 2)):
            r.add(b.id)
    return r


def plan_toiture(d: ModeleDetail, m: ModeleStructure, o: Options, numero: str) -> PlanGenere:
    """Arbalétriers, pannes, sablières et poutres au vent, vus de dessus."""
    ids = barres_de_toiture(m) & _presentes(d)
    if len(ids) < 3:
        raise DonneesInvalides("Aucune toiture reconnue dans cette structure.")
    return vue_ensemble(d, m, o, numero, "Plan de toiture", ids, X, Y)


def phases_de_montage(m: ModeleStructure) -> list[tuple[str, list[str]]]:
    """Découpage par travées selon Y : la première travée contreventée d'abord, puis de proche en proche. (titre, barres)."""
    P = {p.id: np.array(p.xyz) for p in m.points}
    pieds = {a.point for a in m.appuis}
    verticales = [b for b in m.barres if math.hypot(*(P[b.j] - P[b.i])[:2]) < 0.05 * np.linalg.norm(P[b.j] - P[b.i])]
    comptes = defaultdict(int)
    for b in verticales:
        if {b.i, b.j} & pieds and "otelet" not in b.nature and "ambage" not in b.nature:
            comptes[round(float(P[b.i][1]), 2)] += 1
    ys = sorted(comptes)
    if len(ys) < 2:
        raise DonneesInvalides("Phases de montage : au moins deux portiques le long de Y sont nécessaires.")
    travee = lambda b: max(0, min(len(ys) - 2, int(np.searchsorted(ys, (P[b.i][1] + P[b.j][1]) / 2 - 1e-6) - 1)))  # noqa: E731
    plan = lambda b: next((k for k, y in enumerate(ys) if abs(P[b.i][1] - y) < 0.02 and abs(P[b.j][1] - y) < 0.02), None)  # noqa: E731
    stables = {travee(b) for b in m.barres if "ontreventement" in b.nature and plan(b) is None}
    depart = min(stables, default=0)
    ordre = [depart, *range(depart + 1, len(ys) - 1), *range(depart - 1, -1, -1)]
    poses: set[int] = set()
    r = []
    for t in ordre:
        neufs = [k for k in (t, t + 1) if k not in poses]
        poses |= set(neufs)
        ids = [b.id for b in m.barres if (plan(b) in neufs) or (plan(b) is None and travee(b) == t)]
        r.append((f"Travée {t + 1}, portique{'s' if len(neufs) > 1 else ''} {' et '.join(str(k + 1) for k in neufs)}" + (", contreventée" if t in stables else ""), ids))
    return [(t, ids) for t, ids in r if ids]


CONSIGNES = ["Ordre proposé, à confirmer par le monteur : méthode, engins, haubans et prises au vent provisoires ne sont pas étudiés.",
             "Ne pas quitter une phase sans que ses contreventements, pannes et sablières soient posés et réglés.",
             "Première phase : haubaner dans les deux directions jusqu'à la pose complète de la travée contreventée."]


def plan_montage(d: ModeleDetail, m: ModeleStructure, o: Options, numero: str) -> list[PlanGenere]:
    """Vue en plan repérée par phase, puis tableau des ensembles de chaque phase avec leur masse."""
    ph = phases_de_montage(m)
    present, ens = _presentes(d), {b: e for e in ensembles(d) for b in e.exemplaires}
    P = {p.id: np.array(p.xyz) * 1000 for p in m.points}
    f0 = vue_ensemble(d, m, o, numero, "Plan de montage", (barres_de_toiture(m) or present) & present, X, Y, reperes=False)
    # le cadrage est celui de la vue : on retrouve le décalage par les axes de files, tracés aux vraies cotes
    f = _Feuille(o, numero, "Plan de montage : phases", f0.echelle)
    tous = np.array([P[i] for b in m.barres if b.id in present for i in (b.i, b.j)])
    x0, y0, x1, y1 = tous[:, 0].min(), tous[:, 1].min(), tous[:, 0].max(), tous[:, 1].max()
    zx0, zy0, zx1, zy1 = f.zone
    ox, oy = (zx0 + zx1 - x0 - x1) / 2, (zy0 + zy1 - y0 - y1) / 2 + 6 * f.n
    from ..cao.document import calque

    traits, cadres = calque(f.doc, "PROFILES"), calque(f.doc, "TEXTES")
    for b in m.barres:
        if b.id in present:
            a, c = P[b.i], P[b.j]
            if math.hypot(*(a - c)[:2]) > 1:
                f.m.add_line((ox + a[0], oy + a[1]), (ox + c[0], oy + c[1]), {"layer": traits})
            else:
                f.m.add_circle((ox + a[0], oy + a[1]), 1.2 * f.n, {"layer": traits})
    for k, (_, ids) in enumerate(ph, 1):
        q = np.array([P[i][:2] for b in ids for i in (m.barre(b).i, m.barre(b).j)])
        a, c = q.min(0) + 0.8 * f.n, q.max(0) - 0.8 * f.n
        f.m.add_lwpolyline([(ox + a[0], oy + a[1]), (ox + c[0], oy + a[1]), (ox + c[0], oy + c[1]), (ox + a[0], oy + c[1])], close=True, dxfattribs={"layer": cadres, "linetype": "DASHED" if "DASHED" in f.doc.linetypes else "CONTINUOUS"})
        e = (ox + x1 + 14 * f.n, oy + (a[1] + c[1]) / 2)
        f.m.add_circle(e, 4 * f.n, {"layer": cadres})
        f.ecrire(e, str(k), 4, al="MIDDLE_CENTER")
    for i, t in enumerate(CONSIGNES):
        f.ecrire((zx0, zy0 - (3 - 4 * (len(CONSIGNES) - 1 - i)) * f.n + 0 * f.n), t, 2.3)
    lignes = []
    for k, (titre, ids) in enumerate(ph, 1):
        g: dict = defaultdict(list)
        for b in ids:
            if b in ens:
                g[ens[b].repere].append(b)
        tot = sum(ens[b].masse for v in g.values() for b in v)
        lignes.append([k, titre, "", "", nombre(round(tot)), ""])
        for r, v in sorted(g.items()):
            e = ens[v[0]]
            lignes.append(["", f"{r}  {e.principale.designation}, L = {nombre(e.principale.longueur)}", e.principale.nature, len(v), nombre(round(e.masse * len(v), 1)), nombre(round(e.masse, 1))])
    cols = [("Phase", 14), ("Ensemble", 92), ("Nature", 42), ("Nombre", 18), ("Masse totale (kg)", 34), ("Masse unitaire (kg)", 36)]
    return [f.rendre(), *_tableaux(o, numero, "Montage : ensembles par phase", cols, lignes)]


def _tableaux(o: Options, numero: str, titre: str, cols, lignes, h: float = 5.0) -> list[PlanGenere]:
    """Tableau réparti sur autant de feuilles qu'il faut."""
    fl, fh = metal.FORMATS[o.format]
    haut = fh - 2 * metal.MARGE - metal.CARTOUCHE[1] - 16
    n_l = max(5, int(haut // h) - 1)
    larg = sum(c[1] for c in cols)
    colonnes = max(1, int((fl - 2 * metal.MARGE - 8) // (larg + 6)))
    r = []
    par = n_l * colonnes
    pages = max(1, math.ceil(len(lignes) / par))
    for p in range(pages):
        f = _Feuille(o, f"{numero}{chr(97 + p) if p < 26 else p}", titre + (f" ({p + 1}/{pages})" if pages > 1 else ""), 1.0)
        for c in range(colonnes):
            bloc = lignes[p * par + c * n_l: p * par + (c + 1) * n_l]
            if bloc:
                metal.tableau(f.m, (metal.MARGE + 4 + c * (larg + 6), fh - metal.MARGE - 9), cols, bloc, 1.0, h=h, taille=2.2, titre=titre if not c else " ")
        r.append(f.rendre())
    return r


def face_du_trou(p: Piece, h) -> str:
    y, z = abs(h.axe[1]), abs(h.axe[2])
    if p.forme == "L":
        return "aile verticale" if y > z else "aile horizontale"
    if y > z:
        return "âme" if p.forme not in ("RHS", "CHS") else "face latérale"
    return "semelle supérieure" if h.centre[2] > 0 else "semelle inférieure"


def percages(d: ModeleDetail) -> list[list]:
    """Une ligne par trou de chaque pièce différente : repère, profilé, longueur, face, abscisse depuis le bout gauche, position en travers depuis l'axe, diamètre, pièces identiques."""
    r, vus = [], {}
    for p in d.pieces:
        if p.genre in PROFILES:
            vus.setdefault(p.repere, [p, 0])[1] += 1
    for rep, (p, n) in sorted(vus.items(), key=lambda x: (x[0].rstrip("0123456789"), len(x[0]), x[0])):
        x0 = min(float(np.array([1, *q]) @ c.debut) for c in p.corps for b in c.points() for q in b)
        for h in sorted(p.percages, key=lambda h: (face_du_trou(p, h), round(h.centre[0], 1), round(h.centre[2] if abs(h.axe[1]) > abs(h.axe[2]) else h.centre[1], 1))):
            t = h.centre[2] if abs(h.axe[1]) > abs(h.axe[2]) else h.centre[1]
            r.append([rep, p.designation, nombre(p.longueur), face_du_trou(p, h), nombre(h.centre[0] - x0), nombre(t), nombre(h.d), n])
    return r


def plan_percage(d: ModeleDetail, o: Options, numero: str) -> list[PlanGenere]:
    lignes = percages(d)
    if not lignes:
        raise DonneesInvalides("Aucun profilé percé.")
    cols = [("Pièce", 14), ("Profilé", 34), ("Longueur", 20), ("Face", 36), ("Abscisse x", 22), ("Position", 20), ("Diamètre", 18), ("Pièces", 14)]
    return _tableaux(o, numero, "Perçages des profilés (mm) : x depuis le bout gauche, position depuis l'axe", cols, lignes, 4.4)
