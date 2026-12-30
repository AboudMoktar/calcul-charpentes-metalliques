"""Analyse sismique modale : ossature irrégulière calculée par OpenSees, sans aucune fonction du logiciel.

Deux niveaux en L, dissymétriques en plan et en élévation, masses inégales. OpenSees donne les modes et les efforts de chaque mode sous le spectre (commande responseSpectrumAnalysis) ; la combinaison quadratique
complète et la racine de la somme des carrés des deux directions sont écrites ici. Tous les modes sont pris.

    python seisme_modal_opensees.py > tests/reference_opensees_seisme.json      (demande openseespy, absent du logiciel livré)
"""

import json

import numpy as np
import openseespy.opensees as ops

E, G = 210e6, 80769230.76923077  # kN/m²
HEA200 = (53.83e-4, 3692e-8, 1336e-8, 20.98e-8)
IPE300 = (53.81e-4, 8356e-8, 603.8e-8, 20.12e-8)
H = (0.0, 4.0, 7.5)
PLAN = {"A": (0, 0), "B": (6, 0), "C": (11, 0), "D": (0, 5), "E": (6, 5), "F": (0, 9)}
POUTRES = ("AB", "BC", "DE", "AD", "DF", "BE")
NIVEAU2 = "ABDE"  # le second niveau ne couvre qu'une partie
MASSES = {1: dict(A=6, B=9, C=4, D=7, E=8, F=3), 2: dict(A=4, B=5, D=4, E=9)}  # t, concentrées aux nœuds
AG, S, TB, TC, TD, Q, BETA = 2.0, 1.2, 0.15, 0.5, 2.0, 1.5, 0.2  # EN 1998-1, type 1, sol B
XI = 0.05


def spectre(T):
    a, p = AG * S, 2.5 / Q
    if T < TB:
        return a * (2 / 3 + T / TB * (p - 2 / 3))
    if T <= TC:
        return a * p
    return max(a * p * (TC / T if T <= TD else TC * TD / T**2), BETA * AG)


ops.wipe()
ops.model("basic", "-ndm", 3, "-ndf", 6)
n = {}
for k, z in enumerate(H):
    for p, (x, y) in PLAN.items():
        if k < 2 or p in NIVEAU2:
            n[p, k] = len(n) + 1
            ops.node(n[p, k], x, y, z)
            if k == 0:
                ops.fix(n[p, k], *[1] * 6)
            else:
                ops.mass(n[p, k], *[float(MASSES[k][p])] * 3, 0.0, 0.0, 0.0)
ops.geomTransf("Linear", 1, -1, 0, 0)  # poteaux : axe z local vers -X
ops.geomTransf("Linear", 2, 0, 0, 1)
barres = {}
for p in PLAN:
    for k in (1, 2):
        if (p, k) in n:
            barres[f"P{p}{k}"] = (n[p, k - 1], n[p, k], HEA200, 1)
for ab in POUTRES:
    for k in (1, 2):
        if all((p, k) in n for p in ab):
            barres[f"T{ab}{k}"] = (n[ab[0], k], n[ab[1], k], IPE300, 2)
for i, (a, b, (A, Iy, Iz, J), t) in enumerate(barres.values(), 1):
    ops.element("elasticBeamColumn", i, a, b, A, E, G, J, Iy, Iz, t)
nm = 3 * sum(len(x) for x in MASSES.values())
w2 = np.array(ops.eigen("-fullGenLapack", nm))
T = 2 * np.pi / np.sqrt(w2)
ops.modalProperties("-unorm")
ts = np.unique(np.concatenate([np.linspace(0, 4, 4001), T]))
ops.timeSeries("Path", 1, "-time", *ts, "-values", *(spectre(t) for t in ts))
r = T[:, None] / T[None]
r = np.minimum(r, 1 / r)
rho = 8 * XI**2 * (1 + r) * r**1.5 / ((1 - r**2) ** 2 + 4 * XI**2 * r * (1 + r) ** 2)
total = {b: np.zeros(12) for b in barres}
base = {}
for d in (1, 2):
    modes = {b: np.zeros((nm, 12)) for b in barres}
    reac = np.zeros(nm)
    for k in range(nm):
        ops.responseSpectrumAnalysis(d, "-Tn", *ts, "-Sa", *(spectre(t) for t in ts), "-mode", k + 1)
        for i, b in enumerate(barres, 1):
            modes[b][k] = ops.eleResponse(i, "localForces")
        reac[k] = sum(ops.eleResponse(i, "forces")[d - 1] for i, b in enumerate(barres, 1) if b.endswith("1") and b.startswith("P"))
    base["XY"[d - 1]] = float(np.sqrt(reac @ rho @ reac))
    for b, m in modes.items():
        total[b] += np.einsum("ki,kl,li->i", m, rho, m)
print(json.dumps({"logiciel": f"OpenSees {ops.version()}", "périodes": T.tolist(), "effort à la base": base, "efforts": {b: np.sqrt(np.maximum(v, 0)).tolist() for b, v in total.items()}}, ensure_ascii=False, indent=1))
