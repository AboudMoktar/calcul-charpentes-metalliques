"""Ensembles soudés, nomenclatures, débit et métrés, tirés des mêmes pièces que la vue 3D."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field

from .pieces import BOULONS, PLATS, PREFIXES, PROFILES, SOUDURES, ModeleDetail, Piece, forme_libre

BARRE_COMMERCIALE = 12000.0


@dataclass
class Ensemble:
    """Profilé et tout ce qui lui est soudé en atelier."""

    repere: str
    principale: Piece
    portees: list[Piece]
    exemplaires: list[str] = field(default_factory=list)  # barres identiques

    @property
    def quantite(self) -> int:
        return len(self.exemplaires)

    @property
    def masse(self) -> float:
        return self.principale.masse + sum(p.masse for p in self.portees)


def relatif(p: Piece, q: Piece) -> Piece:
    """q dans le repère de p."""
    return Piece(q.id, q.genre, q.corps, p.local(q.origine), q.R @ p.R.T, q.materiau, q.designation, q.barre, q.assemblage, q.nature, q.percages, q.dimensions, q.forme, q.repere, q.A, q.masse_m)


def ensembles(d: ModeleDetail) -> list[Ensemble]:
    portees = defaultdict(list)
    for q in d.pieces:
        if q.genre in PLATS:
            portees[q.barre].append(q)
    vus: dict[tuple, Ensemble] = {}
    n: Counter = Counter()
    for p in d.pieces:
        if p.genre not in PROFILES:
            continue
        k = forme_libre(p, portees[p.id])
        if k not in vus:
            pre = "E" + PREFIXES.get(p.nature, "R")
            n[pre] += 1
            vus[k] = Ensemble(f"{pre}{n[pre]}", p, portees[p.id])
        vus[k].exemplaires.append(p.id)
    return list(vus.values())


def par_barre(d: ModeleDetail) -> dict[str, str]:
    return {b: e.repere for e in ensembles(d) for b in e.exemplaires}


def tableaux(d: ModeleDetail) -> dict[str, tuple[list[str], list[list]]]:
    """Nomenclature complète : titre → (colonnes, lignes). Masses en kg, longueurs en mm."""
    r1 = lambda x, k=1: round(float(x), k)  # noqa: E731
    ens = ensembles(d)
    pr, pl = [p for p in d.pieces if p.genre in PROFILES], [p for p in d.pieces if p.genre in PLATS]
    t = {}
    t["Ensembles"] = (["Repère", "Quantité", "Profilé", "Nuance", "Nature", "Longueur (mm)", "Plats soudés", "Masse unitaire (kg)", "Masse totale (kg)", "Barres du modèle"],
                      [[e.repere, e.quantite, e.principale.designation, e.principale.materiau, e.principale.nature, r1(e.principale.longueur), len(e.portees), r1(e.masse), r1(e.masse * e.quantite), ", ".join(e.exemplaires)] for e in ens])
    g = defaultdict(list)
    for p in pr:
        g[p.repere].append(p)
    t["Profilés"] = (["Repère", "Quantité", "Profilé", "Nuance", "Longueur (mm)", "Trous", "Masse unitaire (kg)", "Masse totale (kg)"],
                     [[k, len(v), v[0].designation, v[0].materiau, r1(v[0].longueur), len(v[0].percages), r1(v[0].masse, 2), r1(sum(p.masse for p in v))] for k, v in g.items()])
    g = defaultdict(list)
    for p in pl:
        g[p.repere].append(p)
    t["Plats"] = (["Repère", "Quantité", "Genre", "Dimensions", "Nuance", "Épaisseur (mm)", "Trous", "Masse unitaire (kg)", "Masse totale (kg)"],
                  [[k, len(v), v[0].genre, v[0].designation, v[0].materiau, v[0].dimensions["t"], len(v[0].corps[0].boucles) - 1, r1(v[0].masse, 2), r1(sum(p.masse for p in v))] for k, v in g.items()])
    b = Counter((p.genre, p.designation) for p in d.pieces if p.genre in BOULONS)
    t["Boulonnerie"] = (["Genre", "Désignation", "Quantité"], [[a, x, n] for (a, x), n in sorted(b.items())])
    s: Counter = Counter()
    for p in d.pieces:
        if p.genre in SOUDURES:
            s[p.dimensions["a"]] += p.dimensions["L"]
    t["Soudures"] = (["Gorge a (mm)", "Longueur (m)", "Métal déposé théorique (kg)"], [[a, r1(L / 1000, 2), r1(a * a * L * 7850e-9, 3)] for a, L in sorted(s.items())])
    t["Débit"] = debit(pr)
    m = defaultdict(lambda: [0, 0.0, 0.0])
    for p in pr:
        x = m[(p.designation, p.materiau)]
        x[0] += 1
        x[1] += p.longueur / 1000
        x[2] += p.masse
    lignes = [[a, b_, n, r1(L, 2), r1(k)] for (a, b_), (n, L, k) in sorted(m.items())]
    m2 = defaultdict(lambda: [0, 0.0])
    for p in pl:
        x = m2[(p.dimensions["t"], p.materiau)]
        x[0] += 1
        x[1] += p.masse
    lignes += [[f"Plat {a:g} mm".replace(".", ","), b_, n, None, r1(k)] for (a, b_), (n, k) in sorted(m2.items())]
    lignes.append(["Total", "", sum(x[2] for x in lignes), None, r1(sum(x[4] for x in lignes))])
    t["Métré"] = (["Désignation", "Nuance", "Pièces", "Longueur (m)", "Masse (kg)"], lignes)
    return t


def debit(profiles: list[Piece], barre: float = BARRE_COMMERCIALE, trait: float = 3.0) -> tuple[list[str], list[list]]:
    """Répartition des coupes sur des barres commerciales : plus longues d'abord, dans la première barre où elles tiennent."""
    g = defaultdict(list)
    for p in profiles:
        g[(p.designation, p.materiau)].append((p.longueur, p.repere))
    r = []
    for (des, mat), ps in sorted(g.items()):
        barres: list[list] = []
        for L, rep in sorted(ps, reverse=True):
            for b in barres:
                if b[0] + L + trait <= barre:
                    b[0] += L + trait
                    b[1].append((rep, L))
                    break
            else:
                barres.append([L + trait, [(rep, L)]])
        groupes = Counter(tuple(b[1]) for b in barres)
        for plan, n in groupes.items():
            u = sum(L for _, L in plan)
            lg = barre if u <= barre else u
            r.append([des, mat, n, round(lg / 1000, 3), " + ".join(f"{k} × {rep} ({L:.0f})" if k > 1 else f"{rep} ({L:.0f})" for (rep, L), k in Counter(plan).items()), round((lg - u) / 1000, 3), round(100 * (1 - u / lg), 1),
                      "Plus longue que la barre commerciale : à éclisser ou à commander sur mesure" if u > barre else ""])
    return ["Profilé", "Nuance", "Barres", "Longueur (m)", "Coupes", "Chute (m)", "Chute (%)", "Remarque"], r
