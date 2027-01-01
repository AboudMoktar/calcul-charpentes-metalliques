"""Descente de charges : ce qui est appliqué, cas par cas et par origine, comment cela descend dans les poteaux, et ce que reçoit chaque appui.

Tout vient de l'analyse à jour : les efforts suivent la raideur et les liaisons du modèle. Aucune répartition forfaitaire n'est faite ici. Le contrôle compare la somme des charges, recalculée depuis
les données saisies, à la somme des réactions, qui vient du solveur.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from .equilibre import Equilibre
from .modele import ModeleStructure
from .resultats import ResultatAnalyse

ORIGINES = ("Poids propre", "Surfaces", "Barres", "Points", "Panneaux")
VERTICAL = 0.98  # cosinus : à partir de là, une barre est lue comme un poteau


@dataclass
class LigneCas:
    cas: str
    nom: str
    par_origine: dict[str, np.ndarray]  # (3,) kN
    total: np.ndarray
    reactions: np.ndarray
    ecart: float  # kN, plus grand des trois


@dataclass
class LigneSurface:
    surface: str
    cas: str
    libelle: str
    q: float
    aire: float
    attendu: float  # q × aire, kN, dans la direction de la charge
    reporte: float  # somme sur les barres
    porteuses: dict[str, float] = field(default_factory=dict)  # barre → kN


@dataclass
class Poteau:
    barre: str
    haut: float  # z, m
    bas: float
    N: dict[str, float]  # cas → effort normal en pied, compression positive, kN
    elu: tuple[float, str]  # plus forte compression, combinaison
    els: tuple[float, str]


@dataclass
class Descente:
    cas: list[LigneCas]
    surfaces: list[LigneSurface]
    poteaux: list[Poteau]
    appuis: dict[str, dict[str, np.ndarray]]  # appui → cas → (6,)
    extremes: dict[str, dict[str, tuple[float, str, float, str]]]  # appui → type → (Rz min, combinaison, Rz max, combinaison)
    avis: list[str]
    equilibre: Equilibre
    permanentes: dict[str, tuple[list[str], float, dict[str, float]]] = field(default_factory=dict)  # origine → (cas, total vertical en kN, détail par désignation)
    appuyees: dict[str, list[str]] = field(default_factory=dict)  # barre → barres et appuis qu'elle touche à ses bouts


def _poids(m: ModeleStructure, r: ResultatAnalyse) -> float:
    return float((np.nan_to_num(r.proprietes[:, 5]) * r.longueur).sum()) * m.gravite / 1000


def _barre(m: ModeleStructure, c, geo) -> np.ndarray:
    A, B, R = geo[c.barre]
    L = float(np.linalg.norm(B - A))
    k = "xyz".index(c.direction)
    v = R[k] if c.repere == "local" else np.eye(3)[k]
    if c.genre == "ponctuelle":
        return v * c.q1
    if c.genre != "repartie":
        return np.zeros(3)
    lg = min(L if c.b is None else c.b, L) - c.a
    if c.repere == "projete":
        lg *= math.sqrt(max(0.0, 1 - ((B - A)[k] / L) ** 2))
    return v * (c.q1 + (c.q1 if c.q2 is None else c.q2)) / 2 * lg


def etablir(m: ModeleStructure, r: ResultatAnalyse, materiaux: dict[str, dict]) -> Descente:
    from .analytique import axes_locaux, lire_matiere
    from .equilibre import controler
    from .panneaux import axes
    from .surfaces import derivees, reports

    pts = {p.id: np.array(p.xyz, float) for p in m.points}
    geo = {b.id: (pts[b.i], pts[b.j], axes_locaux(tuple(pts[b.i]), tuple(pts[b.j]), b.angle)) for b in m.barres}
    par: dict[str, dict[str, np.ndarray]] = {c.id: {o: np.zeros(3) for o in ORIGINES} for c in m.cas}
    for origine, cs in (("Barres", m.charges_barres), ("Surfaces", derivees(m))):
        for c in cs:
            par[c.cas][origine] += _barre(m, c, geo)
    for c in m.charges_points:
        par[c.cas]["Points"] += [c.fx, c.fy, c.fz]
    plans = {}
    for p in m.panneaux:
        C = np.array([pts[x] for x in p.points])
        plans[p.id] = (np.linalg.norm(np.cross(C[2] - C[0], C[3] - C[1])) / 2, axes(C)[2])
    for c in m.charges_panneaux:
        aire, n = plans[c.panneau]
        v = n if c.direction == "n" else np.eye(3)["xyz".index(c.direction)]
        par[c.cas]["Panneaux"] += v * c.q * aire * (abs(float(v @ n)) if c.projete else 1.0)
    rang, avis = {c: k for k, c in enumerate(r.cas)}, []
    lignes = []
    for c in m.cas:
        if c.poids_propre:
            par[c.id]["Poids propre"][2] -= _poids(m, r) + sum(plans[p.id][0] * p.epaisseur / 1000 * lire_matiere(p.materiau, materiaux[p.materiau]).rho / 1000 * m.gravite for p in m.panneaux if not p.membrane)
        total = sum(par[c.id].values())
        R = r.reactions[rang[c.id], :, :3].sum(axis=0)
        e = float(np.abs(total + R).max())
        lignes.append(LigneCas(c.id, c.nom, par[c.id], total, R, e))
        ech = max(1.0, sum(float(np.abs(x).sum()) for x in par[c.id].values()))
        if e > 1e-4 * ech:
            avis.append(f"Cas {c.id} : les réactions s'écartent de {e:.3g} kN des charges appliquées.".replace(".", ",", 1))
    surfaces = []
    for s in m.surfaces:
        toute = reports(m, s)
        for c in s.charges:
            rs, aire, n = reports(m, s, c) if c.zone else toute
            v = n if c.direction == "n" else np.eye(3)["xyz".index(c.direction)]
            f = c.q * (abs(float(v @ n)) if c.projete else 1.0)
            porte: dict[str, float] = {}
            for x in rs:
                porte[x.barre] = porte.get(x.barre, 0.0) + f * (x.l1 + x.l2) / 2 * (x.b - x.a)
            surfaces.append(LigneSurface(s.id, c.cas, c.libelle, c.q, aire, f * aire, sum(porte.values()), porte))
    elu, els = r.sources("ELU"), r.sources("ELS")
    poteaux = []
    for b in m.barres:
        A, B, _ = geo[b.id]
        if abs((B - A)[2]) < VERTICAL * np.linalg.norm(B - A):
            continue
        t = r._t[b.id]
        t, bout, signe = (t[0], 0, 1.0) if A[2] < B[2] else (t[-1], 6, -1.0)
        N = {c.id: signe * float(r.extremites[rang[c.id], t, bout]) for c in m.cas}
        pire = lambda src, t=t, bout=bout, signe=signe: max(((signe * float(r._combiner(s)[1][t, bout]), s) for s in src), default=(0.0, ""))  # noqa: E731
        poteaux.append(Poteau(b.id, float(max(A[2], B[2])), float(min(A[2], B[2])), N, pire(elu), pire(els)))
    poteaux.sort(key=lambda p: (-p.bas, p.barre))
    ou = {p: k for k, p in enumerate(r.points)}
    appuis = {a.point: {c.id: r.reactions[rang[c.id], ou[a.point]] for c in m.cas} for a in m.appuis if a.point in ou}
    extremes: dict[str, dict] = {p: {} for p in appuis}
    for type_, src in (("ELU", elu), ("ELS", els)):
        if src:
            Z = np.array([r.reactions_noeuds(s)[:, 2] for s in src])
            for p in appuis:
                z = Z[:, ou[p]]
                extremes[p][type_] = (float(z.min()), src[int(z.argmin())], float(z.max()), src[int(z.argmax())])
    if souleve := [p for p, x in extremes.items() if "ELU" in x and x["ELU"][0] < -1e-6]:
        avis.append(f"Appui(s) soulevé(s) sous au moins une combinaison ELU : {', '.join(souleve[:8])}{'…' if len(souleve) > 8 else ''}. Vérifiez les ancrages et le poids des massifs.")
    if m.panneaux and any(p.appuis for p in m.panneaux):
        avis.append("Des panneaux ont des côtés tenus : leur part des réactions est dans les totaux, pas dans le tableau des appuis.")
    if m.phases:
        avis.append("Calcul par phases : les totaux par cas valent pour l'ouvrage terminé, une fois les étais retirés.")
    eq = controler(m, dict(zip(r.barres, (np.nan_to_num(r.proprietes[:, 5]) * m.gravite / 1000).tolist(), strict=True)), {p.id: p.epaisseur / 1000 * lire_matiere(p.materiau, materiaux[p.materiau]).rho / 1000 * m.gravite * (not p.membrane) for p in m.panneaux})
    if eq.pire and eq.pire.taux > 1 and not {p for x in eq.aretes for p in (x.de, x.a)} <= set(m.appuis_fondes):  # des fondations définies ont leur propre vérification au renversement
        x = eq.pire
        manque = f"{x.renversant - x.stabilisant:.1f}".replace(".", ",")
        avis.append(f"Équilibre d'ensemble (EQU) : le poids seul ne retient pas la structure autour de {x.de}{f'–{x.a}' if x.a != x.de else ''}. Il manque {manque} kN.m : ancrages et massifs indispensables, à vérifier.")
    elif eq.motif:
        avis.append(f"Équilibre d'ensemble (EQU) : {eq.motif}")
    return Descente(lignes, surfaces, poteaux, appuis, extremes, avis, eq, permanentes=_permanentes(m, lignes, surfaces, pts, geo), appuyees=_soutiens(m, {b for s in surfaces for b in s.porteuses}))


SANS_ORIGINE = "Non classée"


def nombre_z(v: float) -> str:
    return f"{v:.1f} kN".replace(".", ",")


def _permanentes(m: ModeleStructure, lignes: list[LigneCas], surfaces: list[LigneSurface], pts, geo) -> dict[str, tuple[list[str], float, dict[str, float]]]:
    """Poids permanents par origine (CasCharge.famille). Le poids propre calculé par le logiciel est toujours à part : le saisir une seconde fois se verrait ici."""
    r: dict[str, tuple[list[str], float, dict[str, float]]] = {}

    def ajouter(famille, cas, quoi, v):
        if abs(v) > 1e-9:
            c, t, d = r.get(famille, ([], 0.0, {}))
            r[famille] = ([*c, *([cas] if cas not in c else [])], t + v, {**d, quoi: d.get(quoi, 0.0) + v})

    perm = {c.id: c.famille or SANS_ORIGINE for c in m.cas if c.nature == "Permanente"}
    for x in lignes:
        if x.cas in perm:
            ajouter("Poids propre", x.cas, "barres et panneaux", float(x.par_origine["Poids propre"][2]))
            ajouter(perm[x.cas], x.cas, "panneaux", float(x.par_origine["Panneaux"][2]))
    for c in surfaces:
        q = next((k for s in m.surfaces if s.id == c.surface for k in s.charges if k.cas == c.cas and k.libelle == c.libelle), None)
        if c.cas in perm and q is not None and q.direction == "z":
            ajouter(perm[c.cas], c.cas, c.libelle or "sans désignation", c.attendu)
    for c in m.charges_barres:
        if c.cas in perm:
            ajouter(perm[c.cas], c.cas, c.libelle or "sans désignation", float(_barre(m, c, geo)[2]))
    for c in m.charges_points:
        if c.cas in perm:
            ajouter(perm[c.cas], c.cas, c.libelle or "sans désignation", c.fz)
    return r


def _soutiens(m: ModeleStructure, ids: set[str]) -> dict[str, list[str]]:
    """Barres et appuis que chaque barre touche à ses bouts : la suite du trajet de sa charge. Le partage entre eux est celui de l'analyse."""
    from .analytique import _Nuage

    if not ids:
        return {}
    nuage, sur = _Nuage({p.id: p for p in m.points}), {}
    for b in m.barres:
        for _, p in nuage.sur(b):
            sur.setdefault(p, []).append(b.id)
    appuis = {a.point for a in m.appuis}
    return {i: list(dict.fromkeys(x for p in (m.barre(i).i, m.barre(i).j) for x in (*sur.get(p, ()), *([f"appui {p}"] if p in appuis else [])) if x != i)) for i in ids}


def tableaux(d: Descente) -> dict[str, tuple[list[str], list[list]]]:
    """Tableaux prêts pour l'écran, Excel et la note."""
    z = lambda v: round(float(v), 2) + 0.0  # noqa: E731
    cas = [c.cas for c in d.cas]
    vues = [o for o in ORIGINES if any(np.abs(c.par_origine[o]).max() > 1e-9 for c in d.cas)]
    t = {"Équilibre par cas": (["Cas", "Nom", *(f"{o}, Z (kN)" for o in vues), "Total X (kN)", "Total Y (kN)", "Total Z (kN)", "Réactions X", "Réactions Y", "Réactions Z", "Écart (kN)"],
                               [[c.cas, c.nom, *(z(c.par_origine[o][2]) for o in vues), *map(z, c.total), *map(z, c.reactions), round(c.ecart, 4)] for c in d.cas]),
         "Charges permanentes par origine": (["Origine", "Cas", "Total Z (kN)", "Détail"], [[f, ", ".join(c), z(v), " ; ".join(f"{k} {nombre_z(x)}" for k, x in sorted(det.items(), key=lambda t: t[1]))] for f, (c, v, det) in d.permanentes.items()]),
         "Surfaces": (["Surface", "Cas", "Charge", "q (kN/m²)", "Aire (m²)", "q × aire (kN)", "Reporté sur les barres (kN)", "Barres"], [[s.surface, s.cas, s.libelle, s.q, z(s.aire), z(s.attendu), z(s.reporte), len(s.porteuses)] for s in d.surfaces]),
         "Poteaux": (["Poteau", "Tête z (m)", "Pied z (m)", *(f"{c} (kN)" for c in cas), "ELU max (kN)", "Sous", "ELS max (kN)", "Sous (ELS)"],
                     [[p.barre, z(p.haut), z(p.bas), *(z(p.N[c]) for c in cas), z(p.elu[0]), p.elu[1], z(p.els[0]), p.els[1]] for p in d.poteaux]),
         "Appuis": (["Appui", *(f"{c}, Rz (kN)" for c in cas), "ELU min", "Sous (min)", "ELU max", "Sous (max)", "ELS max", "Sous (ELS)"],
                    [[a, *(z(x[c][2]) for c in cas), *((z(e["ELU"][0]), e["ELU"][1], z(e["ELU"][2]), e["ELU"][3]) if "ELU" in (e := d.extremes[a]) else (None, "", None, "")), *((z(e["ELS"][2]), e["ELS"][3]) if "ELS" in e else (None, ""))]
                     for a, x in d.appuis.items()]),
         "Équilibre EQU": (["Bascule autour de", "Moment qui retient (kN.m)", "Moment qui renverse (kN.m)", "Rapport", "Par le poids seul", "Rapport avec les massifs", "Actions"],
                           [[x.de + (f" – {x.a}" if x.a != x.de else ""), z(x.stabilisant), z(x.renversant), z(x.taux) if math.isfinite(x.taux) else None, "Tient" if x.taux <= 1 else "Ancrages nécessaires", z(x.taux_avec_massifs) if x.massifs and math.isfinite(x.taux_avec_massifs) else None, x.detail] for x in d.equilibre.aretes]),
         "Glissement d'ensemble": (["Action dominante", "Effort horizontal (kN)", "Effort vertical restant (kN)", "Frottement qu'il faudrait", "Combinaison"],
                                   [[x.cas, z(x.H), z(x.V), z(x.frottement) if math.isfinite(x.frottement) else "la structure se soulève", x.detail] for x in d.equilibre.glissements]),
         "Trajet des surfaces": (["Surface", "Charge", "Cas", "Barre", "Reçoit (kN)", "Part", "S'appuie sur"],
                                 [[s.surface, s.libelle, s.cas, b, z(v), f"{100 * v / s.reporte:.0f} %" if s.reporte else "", ", ".join(d.appuyees.get(b, []))] for s in d.surfaces for b, v in sorted(s.porteuses.items(), key=lambda t: -abs(t[1]))])}
    return {k: v for k, v in t.items() if v[1]}
