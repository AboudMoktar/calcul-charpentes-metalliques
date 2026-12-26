"""Paroi rectangulaire (âme de profilé entre congés), tenue sur ses deux grands bords, chargée par un ou plusieurs plats rigides : modèle OpenSees (openseespy 3.8, à installer à part ; le logiciel n'en dépend pas).

A produit tests/reference_opensees.json. Coques MITC4 à 8 couches, acier J2 presque parfaitement plastique, petits déplacements.
    python outils/validation/paroi_opensees.py        : un cas, 146 × 5,3 mm, plat de 120 × 8"""

import numpy as np


def grille(lignes, h):
    x = sorted({round(float(v), 6) for v in lignes})
    p = [x[0]]
    for a, c in zip(x, x[1:], strict=False):
        k = max(1, int(np.ceil((c - a) / h - 1e-9)))
        p += [a + (c - a) * i / k for i in range(1, k + 1)]
    return np.array(p)


def charge(b, t, plats, fy=235.0, L=None, bords="articule", n0=0.0, h=None, uf=None, pas=30, couches=8):
    """plats : [(x, long, travers, part)], x le long du support. n0 : compression longitudinale, part de fy. Rend (flèches mm, charges totales N)."""
    import openseespy.opensees as o

    L, h = L or 3.5 * b, h or b / 12
    X = grille([-L / 2, L / 2] + [x + s * cx / 2 for x, cx, _, _ in plats for s in (-1, 1)], h)
    Y = grille([-b / 2, b / 2] + [s * cy / 2 for _, _, cy, _ in plats for s in (-1, 1)], h)
    o.wipe()
    o.model("basic", "-ndm", 3, "-ndf", 6)
    o.nDMaterial("J2PlateFibre", 1, 210000.0, 0.3, fy, 21.0, 0.0)
    o.section("LayeredShell", 1, couches, *[v for _ in range(couches) for v in (1, t / couches)])
    n = lambda i, j: i * len(Y) + j + 1  # noqa: E731
    for i, x in enumerate(X):
        for j, y in enumerate(Y):
            o.node(n(i, j), float(x), float(y), 0.0)
    e = 0
    for i in range(len(X) - 1):
        for j in range(len(Y) - 1):
            e += 1
            o.element("ShellMITC4", e, n(i, j), n(i + 1, j), n(i + 1, j + 1), n(i, j + 1), 1)
    milieu = len(Y) // 2
    D = n(len(X) - 1, milieu)
    for i in range(len(X)):
        for j in (0, len(Y) - 1):
            o.fix(n(i, j), 1 if i == 0 else 0, 0, 1, 1 if bords == "encastre" else 0, 0, 0)
    for j in range(1, len(Y) - 1):
        o.fix(n(0, j), 1, 1 if j == milieu else 0, 0, 0, 0, 0)
    o.fix(D, 0, 1, 0, 0, 0, 0)
    for j in range(len(Y)):
        if n(len(X) - 1, j) != D:
            o.equalDOF(D, n(len(X) - 1, j), 1)
    maitres = []
    for x, cx, cy, _ in plats:
        ns = [n(i, j) for i, u in enumerate(X) for j, v in enumerate(Y) if abs(u - x) <= cx / 2 + 1e-6 and abs(v) <= cy / 2 + 1e-6]
        maitres.append(ns[0])
        for q in ns[1:]:
            o.equalDOF(ns[0], q, 3)
    o.constraints("Transformation")
    o.numberer("RCM")
    o.system("UmfPack")
    o.test("NormDispIncr", 1e-5, 60)
    o.algorithm("KrylovNewton")
    if n0:
        o.timeSeries("Linear", 1)
        o.pattern("Plain", 1, 1)
        o.load(D, -n0 * fy * t * b, 0.0, 0.0, 0.0, 0.0, 0.0)
        o.integrator("LoadControl", 0.25)
        o.analysis("Static")
        if o.analyze(4):
            raise RuntimeError("compression longitudinale : pas de convergence")
        o.loadConst("-time", 0.0)
    o.timeSeries("Linear", 2)
    o.pattern("Plain", 2, 2)
    for m, (_, _, _, part) in zip(maitres, plats, strict=True):
        o.load(m, 0.0, 0.0, float(part), 0.0, 0.0, 0.0)
    uf = uf or 1.5 * t
    U, F, du, S = [0.0], [0.0], uf / pas, sum(q[3] for q in plats)
    o.integrator("DisplacementControl", maitres[0], 3, du)
    o.analysis("Static")
    while U[-1] < uf - 1e-9:
        if o.analyze(1):
            du /= 4
            if du < uf / pas / 300:
                break
            o.integrator("DisplacementControl", maitres[0], 3, du)
            continue
        U.append(o.nodeDisp(maitres[0], 3))
        F.append(o.getTime() * S)
    return np.array(U), np.array(F)


if __name__ == "__main__":
    u, f = charge(146.0, 5.3, [(0.0, 120.0, 8.0, 1.0)])
    print(f"{f.max() / 1e3:.2f} kN à {u[-1]:.2f} mm")
