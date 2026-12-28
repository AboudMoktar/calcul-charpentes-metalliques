"""Défaut en arc (D64) : portique calculé par OpenSees avec des poteaux RÉELLEMENT courbés, sans charge équivalente ni aucune fonction du logiciel.

Portique plan de 8 m sur 6 m, pieds encastrés, poteaux et traverse HEA 200 flexion forte, 700 kN en tête de chaque poteau et 5 kN horizontaux.
Poteaux paraboliques de flèche e0 = L/250 (courbe b dans ce plan), éléments élastiques corotationnels, 40 par poteau.

    python defaut_arc_opensees.py > resultats.json      (demande openseespy, absent du logiciel livré)
"""

import json

import openseespy.opensees as ops

E, A, I = 210e6, 53.83e-4, 3692e-8  # kN/m², m², m⁴ : tables du profilé
H, B, P, F, N = 6.0, 8.0, 700.0, 5.0, 40


def portique(g: float, d: float) -> dict[str, float]:
    """g, d : flèche initiale des poteaux gauche et droit, m, positive vers +X. Moments en kN.m, positifs quand ils tendent la fibre côté -X."""
    ops.wipe()
    ops.model("basic", "-ndm", 2, "-ndf", 3)
    for p, (x, e) in enumerate(((0.0, g), (B, d))):
        for k in range(N + 1):
            t = k / N
            ops.node(1000 * p + k + 1, x + 4 * e * t * (1 - t), H * t)
        ops.fix(1000 * p + 1, 1, 1, 1)
    ops.geomTransf("Corotational", 1)
    for p in range(2):
        for k in range(N):
            ops.element("elasticBeamColumn", 1000 * p + k + 1, 1000 * p + k + 1, 1000 * p + k + 2, A, E, I, 1)
    for k in range(1, N):
        ops.node(5000 + k, B * k / N, H)
    t = [N + 1, *(5000 + k for k in range(1, N)), 1000 + N + 1]
    for k in range(N):
        ops.element("elasticBeamColumn", 5000 + k, t[k], t[k + 1], A, E, I, 1)
    ops.timeSeries("Linear", 1)
    ops.pattern("Plain", 1, 1)
    ops.load(N + 1, F, -P, 0.0)
    ops.load(1000 + N + 1, 0.0, -P, 0.0)
    ops.system("BandGeneral")
    ops.numberer("RCM")
    ops.constraints("Plain")
    ops.test("NormDispIncr", 1e-10, 50)
    ops.algorithm("Newton")
    ops.integrator("LoadControl", 0.05)
    ops.analysis("Static")
    if ops.analyze(20):
        raise SystemExit("OpenSees n'a pas convergé")
    r = {}
    for nom, p in (("gauche", 0), ("droit", 1)):
        m = [ops.eleForce(1000 * p + k + 1)[2] for k in range(N)] + [-ops.eleForce(1000 * p + N)[5]]
        r |= {f"{nom}, pied": m[0], f"{nom}, milieu": m[N // 2], f"{nom}, tête": m[-1]}
    return r | {"déplacement de tête, mm": ops.nodeDisp(N + 1, 1) * 1e3}


e = H / 250
print(json.dumps({"sans défaut": portique(0, 0), "vers +X": portique(e, e), "vers -X": portique(-e, -e)}, ensure_ascii=False, indent=1))
