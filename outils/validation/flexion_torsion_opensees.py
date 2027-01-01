"""Couplage de la flexion et de la torsion : deux structures calculées par OpenSees (elasticBeamColumn, transformation corotationnelle), sans aucune fonction du logiciel.

- plat 200 x 10 en console de 3 m, charge verticale P en bout et P/100 de travers : réponse avant et après la charge de déversement élastique ;
- console en L dans l'espace, tube puis plat, chargée en bout : la première branche est tordue par la seconde.
Les mêmes structures sont décrites à part dans tests/test_flexion_torsion.py.

    python outils/validation/flexion_torsion_opensees.py > tests/reference_opensees_flexion_torsion.json      (demande openseespy, absent du logiciel livré)
"""

import json

import numpy as np
import openseespy.opensees as o

E, G = 210e6, 81e6  # kN/m²
B, H, L = 0.01, 0.2, 3.0
IT = H * B**3 / 3 * (1 - 0.63 * B / H)
PLAT = (B * H, IT, H * B**3 / 12, B * H**3 / 12)  # A, J, I autour de l'axe vertical, I autour de l'axe horizontal
PCR = 4.013 * np.sqrt(E * PLAT[2] * G * IT) / L**2  # Timoshenko et Gere


def calculer(points, section, charge, vers, n=64, pas=400):
    """points : ligne brisée, encastrée au premier. vers : par branche, direction de l'axe fort dans l'espace (vecteur xz d'OpenSees)."""
    o.wipe()
    o.model("basic", "-ndm", 3, "-ndf", 6)
    k = 1
    o.node(1, *points[0])
    o.fix(1, *[1] * 6)
    for b, (p, q) in enumerate(zip(points, points[1:], strict=False)):
        o.geomTransf("Corotational", b + 1, *vers[b])
        for i in range(1, n + 1):
            k += 1
            o.node(k, *(np.array(p) + (np.array(q) - np.array(p)) * i / n).tolist())
            a, j, iv, ih = section
            o.element("elasticBeamColumn", k - 1, k - 1, k, a, E, G, j, ih, iv, b + 1)  # Iy local : flexion dans le plan du vecteur vers
    o.timeSeries("Linear", 1)
    o.pattern("Plain", 1, 1)
    o.load(k, *charge)
    o.constraints("Plain")
    o.numberer("RCM")
    o.system("BandGeneral")
    o.test("NormDispIncr", 1e-9, 100)
    o.algorithm("Newton")
    o.integrator("LoadControl", 1 / pas)
    o.analysis("Static")
    if o.analyze(pas) != 0:
        return None
    return [float(x) for x in o.nodeDisp(k)]


if __name__ == "__main__":
    r = {"logiciel": f"OpenSees {o.version()}", "Pcr": float(PCR), "plat": {}, "equerre": {}}
    for x in (0.5, 0.9, 1.0, 1.1, 1.3):
        r["plat"][str(x)] = calculer([(0, 0, 0), (L, 0, 0)], PLAT, (0, x * PCR / 100, -x * PCR, 0, 0, 0), [(0, 0, 1)])
    tube = (30e-4, 1200e-8, 600e-8, 600e-8)
    for nom, s, p in (("tube", tube, 20.0), ("plat", PLAT, 0.4)):
        r["equerre"][nom] = {"charge": p, "u": calculer([(0, 0, 0), (2, 0, 0), (2, 1.5, 0)], s, (0, 0, -p, 0, 0, 0), [(0, 0, 1), (0, 0, 1)])}
    print(json.dumps(r, indent=1))
