"""Plancher en tôle sur poutres et poteaux, voile entre poteaux, par OpenSees : ShellMITC4 et elasticBeamColumn, maillages raccordés nœud à nœud.

Lancement : python panneaux_opensees.py resultats.json   (OpenSeesPy, hors du logiciel). Rien n'est repris du logiciel : les données et le maillage sont écrits ci-dessous.
"""

import json
import sys

import openseespy.opensees as ops

E, NU, G = 210e6, 0.3, 210e6 / 2.6
HEA200 = (53.8e-4, 20.98e-8, 3692e-8, 1336e-8)  # A, It, Iy fort, Iz faible (m)
IPE300 = (53.8e-4, 20.12e-8, 8356e-8, 603.8e-8)
LX, LY, H = 6.0, 4.0, 3.5


def calculer(n, t_plancher, t_voile):
    """n mailles par mètre environ. Plancher LX × LY à z = H, posé sur quatre poutres et une solive au milieu ; voile vertical entre les poteaux de la face y = 0."""
    ops.wipe()
    ops.model("basic", "-ndm", 3, "-ndf", 6)
    nx, ny, nz = int(LX * n), int(LY * n), int(round(H * n / 2)) * 2
    rang = {}

    def noeud(x, y, z):
        k = (round(x, 6), round(y, 6), round(z, 6))
        if k not in rang:
            rang[k] = len(rang) + 1
            ops.node(rang[k], *k)
        return rang[k]

    ops.section("ElasticMembranePlateSection", 1, E, NU, t_plancher, 0.0)
    ops.section("ElasticMembranePlateSection", 2, E, NU, t_voile, 0.0)
    e = 0
    plancher = [[noeud(LX * i / nx, LY * j / ny, H) for i in range(nx + 1)] for j in range(ny + 1)]
    voile = [[noeud(LX * i / nx, 0.0, H * k / nz) for i in range(nx + 1)] for k in range(nz + 1)] if t_voile else []
    aires = []
    for grille, sec in ((plancher, 1), (voile, 2)) if t_voile else ((plancher, 1),):
        for a, b in zip(grille, grille[1:]):
            for i in range(nx):
                e += 1
                ops.element("ShellMITC4", e, a[i], a[i + 1], b[i + 1], b[i], sec)
                if sec == 1:
                    aires.append((a[i], a[i + 1], b[i + 1], b[i]))
    ops.geomTransf("Linear", 1, 0, 0, 1)  # poutres : âme verticale
    ops.geomTransf("Linear", 2, 0, -1, 0)  # poteaux : axe fort dans le plan x-z... local z selon -Y
    premier = e + 1

    def barre(noeuds, s, tr):
        nonlocal e
        debut = e + 1
        for i, j in zip(noeuds, noeuds[1:]):
            e += 1
            ops.element("elasticBeamColumn", e, i, j, s[0], E, G, s[1], s[2], s[3], tr)
        return debut, e

    b = {"PX0": barre(plancher[0], IPE300, 1), "PX1": barre(plancher[-1], IPE300, 1), "SOL": barre([r[nx // 2] for r in plancher], IPE300, 1),
         "PY0": barre([r[0] for r in plancher], IPE300, 1), "PY1": barre([r[-1] for r in plancher], IPE300, 1)}
    for nom, x, y in (("C00", 0, 0), ("C10", LX, 0), ("C01", 0, LY), ("C11", LX, LY)):
        b[nom] = barre([noeud(x, y, H * k / nz) for k in range(nz + 1)] if y == 0 else [noeud(x, y, 0.0), noeud(x, y, H)], HEA200, 2)
    pieds = [noeud(x, y, 0.0) for x in (0, LX) for y in (0, LY)]
    for p in pieds:
        ops.fix(p, *[1] * 6)
    if t_voile:
        for p in voile[0]:
            if p not in pieds:
                ops.fix(p, 1, 1, 1, 0, 0, 0)
    r = {}
    for cas in ("G", "H", "Y"):
        ops.wipeAnalysis()
        ops.timeSeries("Constant", len(r) + 1)
        ops.pattern("Plain", len(r) + 1, len(r) + 1)
        if cas == "G":  # 5 kN/m² vers le bas ; répartition d'un élément à quatre nœuds rectangulaire
            for q in aires:
                for p in q:
                    ops.load(p, 0, 0, -5.0 * (LX / nx) * (LY / ny) / 4, 0, 0, 0)
        elif cas == "H":  # poussées dans les deux sens, en tête des poteaux arrière
            ops.load(noeud(0, LY, H), 60.0, 0, 0, 0, 0, 0)
        else:
            ops.load(noeud(LX, LY, H), 0, 25.0, 0, 0, 0, 0)
        ops.constraints("Transformation")
        ops.numberer("RCM")
        ops.system("UmfPack")
        ops.test("NormDispIncr", 1e-10, 10)
        ops.algorithm("Linear")
        ops.integrator("LoadControl", 1.0)
        ops.analysis("Static")
        assert ops.analyze(1) == 0
        ops.reactions()
        r[cas] = {"barres": {k: [*ops.eleResponse(i, "localForces")[:6], *ops.eleResponse(j, "localForces")[6:]] for k, (i, j) in b.items()},
                  "u": {k: ops.nodeDisp(noeud(*c)) for k, c in (("angle", (LX, LY, H)), ("quart", (LX / 4, LY / 2, H)), ("solive", (LX / 2, LY / 2, H)))},
                  "reactions": {f"{x}{y}": ops.nodeReaction(noeud(x * LX, y * LY, 0.0)) for x in (0, 1) for y in (0, 1)}}
        ops.remove("loadPattern", len(r))
        ops.reset()
    return r


if __name__ == "__main__":
    with open(sys.argv[1], "w", encoding="utf-8") as f:
        json.dump({"source": f"OpenSees {ops.version()}", "plancher seul": calculer(4, 0.010, 0.0), "avec voile": calculer(4, 0.010, 0.006), "avec voile, fin": calculer(8, 0.010, 0.006)}, f, ensure_ascii=False, indent=0)
