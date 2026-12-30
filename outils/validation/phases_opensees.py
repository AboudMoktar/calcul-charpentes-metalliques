"""Montage par phases d'une ossature spatiale, par OpenSees : éléments ajoutés sans contrainte dans la structure déjà déformée, étai et appui provisoire retirés.

Lancement : python phases_opensees.py resultats.json   (OpenSeesPy, hors du logiciel). Rien n'est repris du logiciel : les données sont écrites ci-dessous.

Le module est multiplié par 10 000. Au premier ordre cela ne change aucun effort. Mais OpenSees trace une barre nouvelle entre les positions DÉPLACÉES de ses extrémités (LinearCrdTransf3d),
un effet géométrique que le premier ordre ignore : avec l'acier réel il vaut 0,09 kN sur 56 kN (0,2 %). Des déplacements 10 000 fois plus petits le font disparaître. `SOUPLESSE = 1` le montre.
"""

import json
import sys

import openseespy.opensees as ops

SOUPLESSE = 10000.0
E, G = 210e6 * SOUPLESSE, 80769230.77 * SOUPLESSE
HEA200 = (53.8e-4, 20.98e-8, 3692e-8, 1336e-8)  # A, It, Iy fort, Iz faible (m)
IPE300 = (53.8e-4, 20.12e-8, 8356e-8, 603.8e-8)
TUBE = (15e-4, 100e-8, 60e-8, 60e-8)

XY = {"A": (0, 0), "B": (7, 0), "C": (0, 5), "D": (7, 5)}
NOEUDS = {f"{p}{k}": (x, y, z) for p, (x, y) in XY.items() for k, z in enumerate((0.0, 4.0, 7.0))}
NOEUDS |= {"M": (3.0, 0.0, 4.0), "PIED": (4.0, 0.0, 0.0), "N": (3.5, 5.0, 4.0)}
# nom, i, j, section ; la poutre avant est coupée en M (étai incliné), la poutre arrière en N (appui provisoire vertical)
PHASE1 = [*((f"P{p}1", f"{p}0", f"{p}1", HEA200) for p in XY), ("AM", "A1", "M", IPE300), ("MB", "M", "B1", IPE300), ("CN", "C1", "N", IPE300), ("ND", "N", "D1", IPE300),
          ("AC1", "A1", "C1", IPE300), ("BD1", "B1", "D1", IPE300), ("ETAI", "PIED", "M", TUBE)]
PHASE2 = [*((f"P{p}2", f"{p}1", f"{p}2", HEA200) for p in XY), ("AB2", "A2", "B2", IPE300), ("CD2", "C2", "D2", IPE300), ("AC2", "A2", "C2", IPE300), ("BD2", "B2", "D2", IPE300)]
CHARGES1 = {"AM": -12.0, "MB": -12.0, "CN": -9.0, "ND": -9.0, "AC1": -4.0}  # kN/m, verticales
CHARGES2 = {"AB2": -8.0, "CD2": -15.0, "BD2": -3.0}
NOEUD2 = {"A2": (6.0, -2.0, 0.0), "D1": (0.0, 3.0, -10.0)}  # kN, avec la phase 2
FINALES = {"AM": -5.0, "MB": -5.0, "AB2": -7.0}
# Seconde série : croix de tirants (barres bi-articulées qui ne travaillent qu'en traction), poussées qui changent de sens d'une étape à l'autre
CROIX1 = [("X1", "A0", "B1"), ("X2", "B0", "A1"), ("Y1", "A0", "C1"), ("Y2", "C0", "A1")]
CROIX2 = [("X3", "A1", "B2"), ("X4", "B1", "A2")]
TIRANT = 3e-4
POUSSEE1 = {"A1": (25.0, 8.0, 0.0)}
POUSSEE2 = {"A2": (-40.0, -20.0, 0.0), "D1": (0.0, 3.0, -10.0)}
POUSSEE3 = {"B2": (70.0, 6.0, 0.0)}


def calculer(croix):
    ops.wipe()
    ops.model("basic", "-ndm", 3, "-ndf", 6)
    tn, te = {k: n for n, k in enumerate(NOEUDS, 1)}, {}
    for k, c in NOEUDS.items():
        ops.node(tn[k], *c) if not k.endswith("2") else None
    for p in XY:
        ops.fix(tn[f"{p}0"], 1, 1, 1, 1, 1, 1)
    ops.fix(tn["PIED"], 1, 1, 1, 1, 1, 1)
    ops.fix(tn["N"], 0, 0, 1, 0, 0, 0)

    def poser(liste):
        for nom, i, j, (A, J, Iy, Iz) in liste:
            n = te[nom] = len(te) + 1
            (x1, y1, _), (x2, y2, _) = NOEUDS[i], NOEUDS[j]
            ops.geomTransf("Linear", n, *((0, -1, 0) if (x1, y1) == (x2, y2) else (0, 0, 1)))  # local z : -Y pour un poteau, vertical pour une poutre
            ops.element("elasticBeamColumn", n, tn[i], tn[j], A, E, G, J, Iy, Iz, n)

    def tirants(liste):
        for nom, i, j in liste if croix else ():
            n = te[nom] = len(te) + 1
            ops.uniaxialMaterial("Elastic", n, E, 0.0, E * 1e-10)
            ops.element("Truss", n, tn[i], tn[j], TIRANT, n)

    def charger(numero, barres, noeuds):
        ops.timeSeries("Constant", numero)
        ops.pattern("Plain", numero, numero)
        for b, q in barres.items():
            ops.eleLoad("-ele", te[b], "-type", "-beamUniform", 0.0, q)
        for p, f in noeuds.items():
            ops.load(tn[p], *f, 0.0, 0.0, 0.0)

    def resoudre():
        ops.wipeAnalysis()
        ops.constraints("Transformation")
        ops.numberer("RCM")
        ops.system("BandGeneral")
        ops.test("NormDispIncr", 1e-13 / SOUPLESSE, 20)
        ops.algorithm("Newton")
        ops.integrator("LoadControl", 0.0)
        ops.analysis("Static")
        assert ops.analyze(1) == 0

    def etat():
        ops.reactions()
        en_place = [(b, n) for b, n in te.items() if n in ops.getEleTags()]
        return {"efforts": {b: ops.eleResponse(n, "localForces") for b, n in en_place if b[0] not in "XY"}, "tirants": {b: ops.eleResponse(n, "axialForce")[0] for b, n in en_place if b[0] in "XY"},
                "réactions": {p: ops.nodeReaction(tn[p]) for p in ("A0", "B0", "C0", "D0", "PIED", "N") if tn[p] in ops.getNodeTags()}}

    r = {}
    poser(PHASE1)
    tirants(CROIX1)
    charger(1, CHARGES1, POUSSEE1 if croix else {})
    resoudre()
    r["1"] = etat()
    for k, c in NOEUDS.items():
        if k.endswith("2"):
            ops.node(tn[k], *c)
    poser(PHASE2)
    tirants(CROIX2)
    charger(2, CHARGES2, POUSSEE2 if croix else NOEUD2)
    resoudre()
    r["2"] = etat()
    ops.remove("ele", te["ETAI"])
    ops.remove("sp", tn["N"], 3)
    resoudre()
    r["3"] = etat()
    charger(3, FINALES, POUSSEE3 if croix else {})
    resoudre()
    r["fin"] = etat()
    return r


def main(sortie):
    r = calculer(False)
    r["croix"] = calculer(True)
    with open(sortie, "w", encoding="utf-8") as f:
        json.dump({"source": f"OpenSees {ops.version()}", **r}, f, ensure_ascii=False, indent=0)


if __name__ == "__main__":
    main(sys.argv[1])
