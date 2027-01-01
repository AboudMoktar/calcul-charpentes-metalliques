"""Surfaces de charge : planchers, toitures et façades dont les charges au m² sont reportées sur les barres qui les portent.

L'utilisateur désigne les barres (contour et porteurs) et les charges de la surface. Le logiciel trouve les mailles que ces barres ferment, puis reporte chaque charge :
- « une direction » : la surface (bac, plancher, bardage) porte par bandes posées sur les deux barres qu'elles rencontrent, moitié sur chacune. Forces et moments sont conservés exactement ;
- « deux directions » : chaque point de la surface charge la barre la plus proche (dalle appuyée sur ses quatre côtés, découpage par bissectrices). Les forces sont conservées, la répartition est une règle d'usage.

Rien n'est enregistré : les charges des barres sont refaites à chaque analyse à partir de la géométrie du moment. Une surface ne peut donc pas porter des charges périmées.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from ..domaine.erreurs import DonneesInvalides
from .modele import ChargeBarre, ChargeSurface, ModeleStructure, Surface

TOL = 1e-3  # m
# EN 1991-1-1:2002, tableaux 6.2, 6.4 et 6.10 : plage laissée au choix de l'annexe nationale pour qk (kN/m²)
PLAGES = {"A : habitation, planchers": (1.5, 2.0), "A : habitation, escaliers": (2.0, 4.0), "A : habitation, balcons": (2.5, 4.0), "B : bureaux": (2.0, 3.0),
          "C1 : tables (écoles, restaurants)": (2.0, 3.0), "C2 : sièges fixes": (3.0, 4.0), "C3 : circulation libre du public": (3.0, 5.0), "C4 : activités physiques": (4.5, 5.0), "C5 : foules": (5.0, 7.5),
          "D1 : commerces de détail": (4.0, 5.0), "D2 : grands magasins": (4.0, 5.0), "E1 : stockage": (7.5, math.inf), "H : toiture, entretien seul": (0.0, 1.0)}


@dataclass
class Cote:
    barre: str
    a: float  # abscisses sur la barre aux deux bouts du côté, m
    b: float


@dataclass
class Maille:
    points: list[str]
    contour: np.ndarray  # (n, 3)
    cotes: list[Cote]  # côté k : du sommet k au sommet k + 1
    ouverte: bool = False  # trémie : ne porte rien
    aire: float = 0.0
    axes: np.ndarray = field(default_factory=lambda: np.eye(3))  # x, y dans le plan, z normale


def _plan(P: np.ndarray, nom: str) -> tuple[np.ndarray, np.ndarray]:
    o = P.mean(axis=0)
    _, s, V = np.linalg.svd(P - o, full_matrices=False)
    if len(P) < 3 or s[1] < TOL:
        raise DonneesInvalides(f"Surface {nom} : ses barres sont alignées, elles ne ferment aucune surface.")
    n = V[2] / np.linalg.norm(V[2])
    n = n * (np.sign(n[2]) if abs(n[2]) > 1e-9 else np.sign(n[np.argmax(np.abs(n))]))  # vers le haut ; pour une façade, vers les coordonnées croissantes
    if (h := float(np.abs((P - o) @ n).max())) > 2 * TOL:
        raise DonneesInvalides(f"Surface {nom} : ses barres ne sont pas dans un même plan (écart de {h * 1000:.0f} mm).")
    x = np.cross([0.0, 1.0, 0.0] if abs(n[1]) < 0.9 else [0.0, 0.0, 1.0], n)
    x /= np.linalg.norm(x)
    return o, np.array([x, np.cross(n, x), n])


def mailles(m: ModeleStructure, s: Surface) -> list[Maille]:
    """Mailles fermées par les barres de la surface."""
    from .analytique import _Nuage

    par_id, pts = {b.id: b for b in m.barres}, {p.id: p for p in m.points}
    if manque := [i for i in s.barres if i not in par_id]:
        raise DonneesInvalides(f"Surface {s.id} : barre inexistante : {', '.join(manque[:6])}.")
    barres = [par_id[i] for i in dict.fromkeys(s.barres)]
    if len(barres) < 3:
        raise DonneesInvalides(f"Surface {s.id} : il faut au moins trois barres pour fermer une surface.")
    noms = list(dict.fromkeys(p for b in barres for p in (b.i, b.j)))
    P = {i: np.array(pts[i].xyz, float) for i in noms}
    o, R = _plan(np.array(list(P.values())), s.id)
    xy = {i: ((p - o) @ R.T)[:2] for i, p in P.items()}

    def decouper(ids: list[str]) -> dict[tuple[str, str], Cote]:
        nuage, r = _Nuage({i: pts[i] for i in ids}), {}
        for b in barres:
            chemin = nuage.sur(b)
            for (a0, p), (a1, q) in zip(chemin, chemin[1:], strict=False):
                r[p, q], r[q, p] = Cote(b.id, a0, a1), Cote(b.id, a1, a0)
        return r

    segments = decouper(noms)
    if _croisement(segments, xy):  # deux barres d'un seul tenant : le point où elles se croisent n'est le bout d'aucune barre de la surface
        tout, vus = _Nuage(pts), {}
        for b in barres:
            for _, p in tout.sur(b):
                vus[p] = vus.get(p, 0) + 1
        for p in (p for p, n in vus.items() if n > 1 and p not in P):
            P[p] = np.array(pts[p].xyz, float)
            xy[p] = ((P[p] - o) @ R.T)[:2]
        segments = decouper(list(P))
        if k := _croisement(segments, xy):
            raise DonneesInvalides(f"Surface {s.id} : {k[0]} et {k[1]} se croisent sans point commun. Créez un point au croisement, ou retirez l'une des deux.")
    voisins: dict[str, list[str]] = {}
    for p, q in segments:
        voisins.setdefault(p, []).append(q)
    bouts = [p for p, v in voisins.items() if len(v) == 1]
    while bouts:  # une barre en attente au bord ou au milieu d'une maille ne la ferme pas
        p = bouts.pop()
        if voisins[p]:
            q = voisins[p].pop()
            voisins[q].remove(p)
            segments.pop((p, q)), segments.pop((q, p))
            if len(voisins[q]) == 1:
                bouts.append(q)
    tour = {p: sorted(v, key=lambda q, p=p: math.atan2(*(xy[q] - xy[p])[::-1])) for p, v in voisins.items() if v}
    vus, r = set(), []
    ouvertes = [frozenset(x) for x in s.ouvertures]
    exterieurs = 0
    for depart in segments:
        if depart in vus:
            continue
        cycle, e = [], depart
        while e not in vus:
            vus.add(e)
            cycle.append(e)
            autour = tour[e[1]]
            e = (e[1], autour[autour.index(e[0]) - 1])  # le côté suivant en tournant au plus serré
        ids = [p for p, _ in cycle]
        c = np.array([xy[p] for p in ids])
        aire = float(np.sum(c[:, 0] * np.roll(c[:, 1], -1) - np.roll(c[:, 0], -1) * c[:, 1]) / 2)
        if aire <= 0:
            exterieurs += 1
        else:
            r.append(Maille(ids, np.array([P[p] for p in ids]), [segments[x] for x in cycle], any(x <= set(ids) for x in ouvertes), aire, R))
    if not r:
        raise DonneesInvalides(f"Surface {s.id} : ses barres ne ferment aucune maille. Vérifiez qu'elles se touchent en des points communs.")
    if exterieurs > 1:
        raise DonneesInvalides(f"Surface {s.id} : ses barres forment plusieurs ensembles séparés. Faites une surface pour chacun.")
    if perdues := [x for x in s.ouvertures if not any(set(x) <= set(k.points) for k in r)]:
        raise DonneesInvalides(f"Surface {s.id} : l'ouverture entre {', '.join(perdues[0])} ne correspond plus à une maille.")
    return r


def _croisement(segments: dict, xy: dict) -> tuple[str, str] | None:
    """Deux barres qui se croisent ailleurs qu'en un point connu."""
    uns = [(p, q) for p, q in segments if p < q]
    A = np.array([xy[p] for p, _ in uns])
    D = np.array([xy[q] for _, q in uns]) - A
    for k in range(len(uns) - 1):
        r, d = A[k + 1:] - A[k], D[k + 1:]
        det = D[k, 0] * d[:, 1] - D[k, 1] * d[:, 0]
        with np.errstate(divide="ignore", invalid="ignore"):
            t, u = (r[:, 0] * d[:, 1] - r[:, 1] * d[:, 0]) / det, (r[:, 0] * D[k, 1] - r[:, 1] * D[k, 0]) / det
        lk, l = np.linalg.norm(D[k]), np.linalg.norm(d, axis=1)
        e = TOL
        x = np.nonzero((np.abs(det) > 1e-9 * lk * l) & (t * lk > e) & ((1 - t) * lk > e) & (u * l > e) & ((1 - u) * l > e))[0]
        if len(x):
            return segments[uns[k]].barre, segments[uns[k + 1 + int(x[0])]].barre
    return None


def _sens(m: ModeleStructure, s: Surface, k: Maille) -> np.ndarray:
    """Direction (dans le plan) des barres porteuses : celle de la barre désignée, sinon le plus long côté de la maille (la surface porte alors dans le sens le plus court)."""
    if s.porteuse:
        b = m.barre(s.porteuse)
        d = (np.array(m.point(b.j).xyz) - np.array(m.point(b.i).xyz)) @ k.axes[:2].T
    else:
        c = (k.contour - k.contour[0]) @ k.axes[:2].T
        # rectangle le plus étroit posé sur un côté : plusieurs côtés alignés comptent comme un seul
        d, etroit = None, math.inf
        for v in np.roll(c, -1, axis=0) - c:
            u = v / np.linalg.norm(v)
            large = float(np.ptp(c @ np.array([-u[1], u[0]])))
            if large < etroit - TOL:
                d, etroit = u, large
    if np.linalg.norm(d) < 1e-9:
        raise DonneesInvalides(f"Surface {s.id} : la barre porteuse {s.porteuse} est perpendiculaire à la surface.")
    return d / np.linalg.norm(d)


@dataclass
class Report:
    """Largeur de surface portée par une barre, linéaire entre deux abscisses."""

    barre: str
    a: float
    b: float
    l1: float  # m² par m de barre
    l2: float


def _bandes(m, s: Surface, k: Maille) -> list[Report]:
    """Une direction : bandes perpendiculaires aux porteuses, posées sur les deux côtés qu'elles rencontrent. Une maille en L ou en U donne plusieurs bandes bout à bout."""
    u = _sens(m, s, k)
    v = np.array([-u[1], u[0]])
    c = (k.contour - k.contour[0]) @ k.axes[:2].T
    U, V, n = c @ u, c @ v, len(c)
    coupes = np.unique(np.round(U, 9))
    r = []
    for x0, x1 in zip(coupes, coupes[1:], strict=False):
        if x1 - x0 < 1e-7:
            continue
        xm, traverses = (x0 + x1) / 2, []
        for i in range(n):
            j = (i + 1) % n
            if min(U[i], U[j]) < xm < max(U[i], U[j]):
                f = lambda x, i=i, j=j: V[i] + (V[j] - V[i]) * (x - U[i]) / (U[j] - U[i])  # noqa: E731
                traverses.append((f(xm), i, j, f))
        traverses.sort(key=lambda t: t[0])
        for bas, haut in zip(traverses[::2], traverses[1::2], strict=True):
            l0, l1 = haut[3](x0) - bas[3](x0), haut[3](x1) - bas[3](x1)
            for _, i, j, _ in (bas, haut):
                cote = k.cotes[i]
                pente = abs(U[j] - U[i]) / np.linalg.norm(c[j] - c[i])  # largeur de bande par mètre de barre
                s0, s1 = (cote.a + (cote.b - cote.a) * (x - U[i]) / (U[j] - U[i]) for x in (x0, x1))
                w0, w1 = max(0.0, l0) / 2 * pente, max(0.0, l1) / 2 * pente
                r.append(Report(cote.barre, s0, s1, w0, w1) if s0 < s1 else Report(cote.barre, s1, s0, w1, w0))
    return r


def _bissectrices(s: Surface, k: Maille) -> list[Report]:
    """Deux directions : chaque côté reçoit ce qui est plus près de lui que des autres."""
    c = (k.contour - k.contour[0]) @ k.axes[:2].T
    d = np.roll(c, -1, axis=0) - c
    L = np.linalg.norm(d, axis=1)
    t = d / L[:, None]
    n = np.stack([-t[:, 1], t[:, 0]], 1)  # vers l'intérieur : contour dans le sens direct
    if min(t[i][0] * t[(i + 1) % len(t)][1] - t[i][1] * t[(i + 1) % len(t)][0] for i in range(len(t))) < -1e-6:
        raise DonneesInvalides(f"Surface {s.id} : la maille {', '.join(k.points[:6])} a un angle rentrant. Le report dans deux directions n'y est pas défini : choisissez « une direction ».")
    r = []
    for i in range(len(c)):
        droites = []  # profondeur jusqu'à la droite j : h = p + q·x
        for j in range(len(c)):
            f = 1 - n[i] @ n[j]
            if f > 1e-9:
                droites.append(((c[i] - c[j]) @ n[j] / f, t[i] @ n[j] / f))
        x = {0.0, float(L[i])}
        for a in range(len(droites)):
            for b in range(a):
                (p, q), (p2, q2) = droites[a], droites[b]
                if abs(q - q2) > 1e-12 and 0 < (z := (p2 - p) / (q - q2)) < L[i]:
                    x.add(float(z))
        x = sorted(x)
        h = [max(0.0, min(p + q * z for p, q in droites)) for z in x]
        for x0, x1, h0, h1 in zip(x, x[1:], h, h[1:], strict=False):
            if x1 - x0 > 1e-7 and max(h0, h1) > 1e-9:
                g = k.cotes[i]
                s0, s1 = (g.a + (g.b - g.a) * z / L[i] for z in (x0, x1))
                r.append(Report(g.barre, s0, s1, h0, h1) if s0 < s1 else Report(g.barre, s1, s0, h1, h0))
    return r


def zone_chargee(ks: list[Maille], c: ChargeSurface | None) -> list[Maille]:
    """Mailles qui reçoivent cette charge : toutes, trémies exceptées, ou celles de sa zone."""
    if c is None or not c.zone:
        return [k for k in ks if not k.ouverte]
    zone = [frozenset(z) for z in c.zone]
    if perdues := [z for z in zone if not any(z <= set(k.points) for k in ks)]:
        raise DonneesInvalides(f"Charge « {c.libelle or c.cas} » : la maille {', '.join(sorted(perdues[0]))} de sa zone n'existe plus. Refaites la zone.")
    return [k for k in ks if not k.ouverte and any(z <= set(k.points) for z in zone)]


def reports(m: ModeleStructure, s: Surface, c: ChargeSurface | None = None) -> tuple[list[Report], float, np.ndarray]:
    """(largeurs portées par les barres, aire chargée en m², normale), pour toute la surface ou pour la zone d'une charge."""
    ks = zone_chargee(mailles(m, s), c)
    r = [x for k in ks for x in (_bandes(m, s, k) if s.report == "une" else _bissectrices(s, k))]
    return _reunir(r), sum(k.aire for k in ks), ks[0].axes[2] if ks else np.array([0.0, 0.0, 1.0])


def _reunir(r: list[Report]) -> list[Report]:
    """Additionne ce que les deux côtés d'une barre lui apportent, et recolle les morceaux qui se prolongent."""
    par: dict[str, list[Report]] = {}
    for x in r:
        par.setdefault(x.barre, []).append(x)
    sortie = []
    for b, xs in par.items():
        bornes = sorted({round(v, 6) for x in xs for v in (x.a, x.b)})
        suite: list[Report] = []
        for a0, a1 in zip(bornes, bornes[1:], strict=False):
            if a1 - a0 < 1e-6:
                continue
            mid, v = (a0 + a1) / 2, [0.0, 0.0]
            for x in xs:
                if x.a < mid < x.b:
                    p = (x.l2 - x.l1) / (x.b - x.a)
                    v[0] += x.l1 + p * (a0 - x.a)
                    v[1] += x.l1 + p * (a1 - x.a)
            if max(map(abs, v)) < 1e-9:
                continue
            d = suite[-1] if suite else None
            if d and abs(d.b - a0) < 1e-6 and abs(d.l2 - v[0]) < 1e-7 and abs((d.l2 - d.l1) / (d.b - d.a) - (v[1] - v[0]) / (a1 - a0)) < 1e-6:
                d.b, d.l2 = a1, v[1]
            else:
                suite.append(Report(b, a0, a1, *v))
        sortie += suite
    return sortie


def charges(m: ModeleStructure, s: Surface) -> list[ChargeBarre]:
    """Charges linéaires des barres sous une surface."""
    if not s.charges:
        return []
    toute = reports(m, s)
    sortie = []
    for c in s.charges:
        rs, _, n = reports(m, s, c) if c.zone else toute
        v = n if c.direction == "n" else np.eye(3)["xyz".index(c.direction)]
        if c.projete:
            v = v * abs(float(v @ n))
        de = {"cas": c.cas, "libelle": c.libelle, "source": f"Surface {s.id}"}
        for axe, x in zip("xyz", v, strict=True):
            if abs(x * c.q) > 1e-12:
                for r in rs:
                    if r.b - r.a <= 2.5 * TOL:  # morceau trop court pour une charge répartie : sa résultante
                        sortie.append(ChargeBarre(**de, barre=r.barre, direction=axe, genre="ponctuelle", q1=float(c.q * x * (r.l1 + r.l2) / 2 * (r.b - r.a)), a=(r.a + r.b) / 2))
                    else:
                        sortie.append(ChargeBarre(**de, barre=r.barre, direction=axe, q1=round(float(c.q * x * r.l1), 9), q2=None if abs(r.l1 - r.l2) < 1e-9 else round(float(c.q * x * r.l2), 9), a=r.a, b=r.b))
    return sortie


def derivees(m: ModeleStructure) -> list[ChargeBarre]:
    return [c for s in m.surfaces for c in charges(m, s)]


def defauts(m: ModeleStructure) -> tuple[list[str], list[str]]:
    """(ce qui empêche le calcul, ce qui mérite d'être relu)."""
    pb, avis, cas = [], [], {c.id for c in m.cas}
    if len({s.id for s in m.surfaces}) != len(m.surfaces):
        pb.append("Deux surfaces portent le même nom.")
    for s in m.surfaces:
        if s.porteuse and s.porteuse not in {b.id for b in m.barres}:
            pb.append(f"Surface {s.id} : la barre porteuse {s.porteuse} n'existe plus.")
            continue
        pb += [f"Surface {s.id} : le cas {c.cas} n'existe pas." for c in s.charges if c.cas not in cas]
        try:
            rs, _, _ = reports(m, s)
            for c in s.charges:
                if c.zone:
                    reports(m, s, c)
        except DonneesInvalides as e:
            pb.append(str(e))
            continue
        if not s.charges:
            avis.append(f"Surface {s.id} : aucune charge.")
        if tir := sorted({r.barre for r in rs} & {b.id for b in m.barres if b.traction_seule or b.cable}):
            pb.append(f"Surface {s.id} : un tirant ou un câble ne peut pas la porter ({', '.join(tir[:6])}). Retirez-le de ses barres.")
        avis += [f"Surface {s.id} : origine non renseignée pour « {c.libelle or c.cas} »." for c in s.charges if not c.origine.strip()]
        if s.categorie in PLAGES:
            lo, hi = PLAGES[s.categorie]
            nat = {c.id: c.nature for c in m.cas}
            for c in s.charges:
                if nat.get(c.cas) == "Exploitation" and not lo - 1e-9 <= abs(c.q) <= hi + 1e-9:
                    avis.append(f"Surface {s.id} : {abs(c.q):g} kN/m² sort de la plage de l'EN 1991-1-1 pour « {s.categorie} » ({lo:g} à {hi:g}). À justifier par votre annexe nationale.")
    return pb, avis


def niveau(m: ModeleStructure, z: float) -> list[str]:
    """Barres horizontales posées à cette altitude : contour et porteurs d'un plancher."""
    pts = {p.id: p for p in m.points}
    return [b.id for b in m.barres if abs(pts[b.i].z - z) < TOL and abs(pts[b.j].z - z) < TOL and not (b.traction_seule or b.cable) and b.nature != "Contreventement"]
