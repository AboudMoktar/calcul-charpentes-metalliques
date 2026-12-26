"""Compare un projet exporté (.ccproj) au solveur indépendant PyNite, sous une combinaison.

pip install -r tests/requirements-pynite.txt, puis python outils/comparer_projet_pynite.py <projet.ccproj> <combinaison>.
Hypothèses communes aux deux : premier ordre, croix toutes actives, liaisons semi-rigides prises rigides. La comparaison porte sur les déplacements et les réactions, pas sur les charges ni les normes."""

import json
import sys
import zipfile
from pathlib import Path

R = Path(__file__).parents[1]
sys.path[:0] = [str(R / "src"), str(R / "tests")]
import numpy as np, test_structure as t
from charpente.structure.modele import CasCharge, ModeleStructure
from charpente.structure.resultats import analyser
from charpente.sections import bibliotheque as bib

P = {p["cle"]: p["caracteristiques"] for p in bib.lignes()}
M = {p["cle"]: p["caracteristiques"] for p in bib.lignes_aciers()}
f, elu = sys.argv[1:3]
m = ModeleStructure.model_validate(
    json.loads(zipfile.ZipFile(f).read("projet.json"))["structure"]["contenu"]
)
from charpente.structure.modele import ChargeBarre, ChargePoint

C = next(c for c in m.combinaisons if c.id == elu)
pp = {c.id for c in m.cas if c.poids_propre}
for b in m.barres:
    b.traction_seule = False
    b.raideur_i = {}
    b.raideur_j = {}
cb = []
g = sum(C.facteurs.get(i, 0) for i in pp)
for c in m.charges_barres:
    k = C.facteurs.get(c.cas)
    if k:
        cb.append(
            c.model_copy(
                update={
                    "cas": "X",
                    "q1": c.q1 * k,
                    "q2": None if c.q2 is None else c.q2 * k,
                }
            )
        )
for b in m.barres:
    cb.append(
        ChargeBarre(
            cas="X",
            barre=b.id,
            genre="repartie",
            repere="global",
            direction="z",
            q1=-g * P[b.profil]["masse"]["valeur"] * 9.81 / 1000,
        )
    )
cp = [
    ChargePoint(
        cas="X",
        point=c.point,
        **{
            x: getattr(c, x) * C.facteurs[c.cas]
            for x in ("fx", "fy", "fz", "mx", "my", "mz")
        },
    )
    for c in m.charges_points
    if C.facteurs.get(c.cas)
]
q = ModeleStructure(
    type_analyse="espace",
    points=m.points,
    barres=m.barres,
    appuis=m.appuis,
    cas=[CasCharge(id="X", nom="X", nature="Autre")],
    charges_barres=cb,
    charges_points=cp,
)
X = {p.id: np.array(p.xyz) for p in q.points}
dep = 0
for b in sorted(
    q.barres, key=lambda b: -q.longueur(b)
):  # points posés au 1/10 mm : ramenés exactement sur la barre qui les porte, pour les deux solveurs
    if b.groupe not in (
        "Arbalétriers",
        "Potelets",
        "Poteaux",
        "Membrures supérieures",
        "Membrures inférieures",
    ):
        continue
    a, c = X[b.i], X[b.j]
    L = np.linalg.norm(c - a)
    e = (c - a) / L
    for p in q.points:
        s_ = (X[p.id] - a) @ e
        h = a + s_ * e
        z = np.linalg.norm(h - X[p.id])
        if 1e-6 < s_ < L - 1e-6 and 0 < z < 1e-3:
            X[p.id] = h
            dep = max(dep, z)
            p.x, p.y, p.z = map(float, h)
print("points deplaces au plus de mm", dep * 1000)
r = analyser(q, P, M)
U = r.deplacement_noeuds("X")
F = t._pynite(
    q,
    {k: P[k] for k in {b.profil for b in m.barres}},
    M["S235"]["G"]["valeur"] * 1e3,
    stabilite=False,
)
d = np.array(
    [
        [float(getattr(F.nodes[p.id], n)["Combo 1"]) for n in ("DX", "DY", "DZ")]
        for p in m.points
    ]
)
u = np.array([U[r.points.index(p.id)][:3] for p in m.points])
reac = np.array(
    [
        [
            float(getattr(F.nodes[a.point], n)["Combo 1"])
            for n in ("RxnFX", "RxnFY", "RxnFZ", "RxnMX", "RxnMY")
        ]
        for a in m.appuis
    ]
)
rr = r.reactions_noeuds("X")
idx = [r.points.index(a.point) for a in m.appuis]
rr = rr[idx][:, :5] if len(rr) > len(m.appuis) else rr[:, :5]
print(
    Path(f).name,
    elu,
    "charge verticale",
    round(float(rr[:, 2].sum()), 2),
    "| deplacements max",
    np.abs(u).max(0) * 1000,
    "PyNite",
    np.abs(d).max(0) * 1000,
    "ecart max mm",
    np.abs(u - d).max() * 1000,
    "| reactions ecart max kN",
    np.abs(rr - reac).max(),
    "sur",
    np.abs(reac).max(),
)
