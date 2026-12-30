"""Câbles et grands déplacements : quatre structures calculées par OpenSees, sans aucune fonction du logiciel.

Éléments élastiques corotationnels, poutres découpées comme dans le logiciel (mât : deux fois et demie plus fin), câbles quatre fois plus finement. Câbles : bielles corotationnelles sans compression, contrainte de pose.
Les mêmes structures sont décrites séparément dans tests/test_grands_deplacements.py, à partir des données ci-dessous.

    python grands_deplacements_opensees.py > tests/reference_opensees_grands.json      (demande openseespy, absent du logiciel livré)
"""

import json
import math

import openseespy.opensees as ops

E, G = 210e6, 81e6  # kN/m²
TUBE = dict(A=30e-4, Iy=600e-8, Iz=600e-8, J=1200e-8)  # m², m⁴
PROFIL = dict(A=28.5e-4, Iy=1943e-8, Iz=142e-8, J=6.98e-8)  # IPE 200
MAT = dict(A=60e-4, Iy=3000e-8, Iz=3000e-8, J=6000e-8)
CABLE = 3e-4  # m²


def debut():
    ops.wipe()
    ops.model("basic", "-ndm", 3, "-ndf", 6)
    ops.timeSeries("Linear", 1)
    ops.pattern("Plain", 1, 1)
    for t, v in ((1, (0, 0, 1)), (2, (-1, 0, 0))):
        ops.geomTransf("Corotational", t, *v)


class Maillage:
    def __init__(self):
        self.n, self.e, self.pts = 0, 0, {}

    def noeud(self, p, nom=None):
        if nom in self.pts:
            return self.pts[nom]
        self.n += 1
        ops.node(self.n, *p)
        if nom:
            self.pts[nom] = self.n
        return self.n

    def poutre(self, a, pa, b, pb, s, div=16, q=(0, 0, 0)):
        """Rend les éléments. q : charge répartie, kN/m, posée aux nœuds."""
        ids = [self.noeud([x + (y - x) * k / div for x, y in zip(pa, pb, strict=True)], a if k == 0 else b if k == div else None) for k in range(div + 1)]
        L = math.dist(pa, pb) / div
        r = []
        for i, j in zip(ids, ids[1:], strict=False):
            self.e += 1
            ops.element("elasticBeamColumn", self.e, i, j, s["A"], E, G, s["J"], s["Iy"], s["Iz"], 2 if math.hypot(pb[0] - pa[0], pb[1] - pa[1]) < 1e-9 else 1)
            r.append(self.e)
            for k in (i, j):
                if any(q):
                    ops.load(k, *(x * L / 2 for x in q), 0, 0, 0)
        return r

    def cable(self, a, pa, b, pb, pose, w, div=96):
        """pose : tension de pose, kN. w : poids, kN/m."""
        self.e += 1
        m = self.e
        ops.uniaxialMaterial("ElasticMultiLinear", 1000 + m, "-strain", -1.0, 0.0, 1.0, "-stress", -1e-7 * E, 0.0, E)
        ops.uniaxialMaterial("InitStrainMaterial", 2000 + m, 1000 + m, pose / (E * CABLE))
        ids = [self.noeud([x + (y - x) * k / div for x, y in zip(pa, pb, strict=True)], a if k == 0 else b if k == div else None) for k in range(div + 1)]
        L = math.dist(pa, pb) / div
        r = []
        for i, j in zip(ids, ids[1:], strict=False):
            self.e += 1
            ops.element("corotTruss", self.e, i, j, CABLE, 2000 + m)
            r.append(self.e)
            for k in (i, j):
                ops.load(k, 0, 0, -w * L / 2, 0, 0, 0)
        for k in ids[1:-1]:
            ops.fix(k, 0, 0, 0, 1, 1, 1)
        return r


def calculer(pas=40, depart=False):
    ops.system("UmfPack")
    ops.numberer("RCM")
    ops.constraints("Plain")
    ops.test("NormUnbalance", 1e-8, 200)
    ops.algorithm("KrylovNewton" if depart else "Newton")
    if depart:  # pose des câbles, sans charge
        ops.integrator("LoadControl", 0.0)
        ops.analysis("Static")
        if ops.analyze(1):
            raise SystemExit("OpenSees : la pose n'a pas convergé")
        ops.algorithm("Newton")
    ops.integrator("LoadControl", 1.0 / pas)
    ops.analysis("Static")
    if ops.analyze(pas):
        raise SystemExit("OpenSees n'a pas convergé")
    ops.reactions()


def rendre(m, noeuds, appuis):
    return {"déplacements": {k: [ops.nodeDisp(m.pts[k], i + 1) for i in range(3)] for k in noeuds}, "réactions": {k: [ops.nodeReaction(m.pts[k], i + 1) for i in range(6)] for k in appuis}}


def ossature():
    """Quatre poteaux IPE 200 de 6 m encastrés, 6 m × 5 m, poutres encastrées. Têtes : 25 kN vers le bas, 12 kN selon X et 4 kN selon Y sur A et B, 3 kN/m sur les poutres."""
    debut()
    m, P = Maillage(), {"A": (0, 0), "B": (6, 0), "C": (6, 5), "D": (0, 5)}
    for k, (x, y) in P.items():
        m.poutre(k + "0", (x, y, 0), k, (x, y, 6), PROFIL)
        ops.fix(m.pts[k + "0"], *[1] * 6)
    for a, b in ("AB", "BC", "DC", "AD"):
        m.poutre(a, (*P[a], 6), b, (*P[b], 6), PROFIL, q=(0, 0, -3))
    for k in "ABCD":
        ops.load(m.pts[k], 12 if k in "AB" else 0, 4 if k in "AB" else 0, -25, 0, 0, 0)
    calculer()
    return rendre(m, "ABCD", ["A0", "B0", "C0", "D0"])


def mat():
    """Mât tubulaire de 20 m (60 cm², 3 000 cm⁴) articulé en pied, quatre haubans de 3 cm² posés à 15 kN, ancrés à 12 m. En tête : 20 kN vers le bas, 8 kN selon X, 3 kN selon Y ; 0,3 kN/m selon X sur le mât."""
    debut()
    m = Maillage()
    m.poutre("P", (0, 0, 0), "T", (0, 0, 20), MAT, 40, q=(0.3, 0, 0))
    ops.fix(m.pts["P"], 1, 1, 1, 0, 0, 1)
    h = {}
    for k, x in {"H1": (12, 0), "H2": (0, 12), "H3": (-12, 0), "H4": (0, -12)}.items():
        h[k] = m.cable(k, (*x, 0), "T", (0, 0, 20), 15.0, 0.025)
        ops.fix(m.pts[k], *[1] * 6)
    ops.load(m.pts["T"], 8, 3, -20, 0, 0, 0)
    calculer(40, True)
    r = rendre(m, "T", ["P", *h])
    r["tension en tête"] = {k: ops.basicForce(v[-1])[0] for k, v in h.items()}
    return r


def porteur():
    """Câble porteur de 40 m entre deux appuis de niveaux différents (3 m), posé à 5 kN, 0,025 kN/m ; charges de 10 kN au quart et 4 kN aux trois quarts."""
    debut()
    m = Maillage()
    e = m.cable("G", (0, 0, 0), "D", (40, 0, 3), 5.0, 0.025, 192)
    for k in "GD":
        ops.fix(m.pts[k], *[1] * 6)
    q, t = m.pts["G"] + 48, m.pts["G"] + 144  # les nœuds du câble sont numérotés dans l'ordre, à partir de « G »
    ops.load(q, 0, 0, -10, 0, 0, 0)
    ops.load(t, 0, 0, -4, 0, 0, 0)
    m.pts |= {"Q": q, "R": t}
    calculer(100, True)
    r = rendre(m, "QR", "GD")
    r["tension"] = {"origine": ops.basicForce(e[0])[0], "extrémité": ops.basicForce(e[-1])[0]}
    return r


def console():
    """Console en équerre dans l'espace : 4 m selon X puis 3 m selon Y, tube, 12 kN vers le bas et 5 kN selon X au bout."""
    debut()
    m = Maillage()
    m.poutre("O", (0, 0, 0), "K", (4, 0, 0), TUBE)
    m.poutre("K", (4, 0, 0), "S", (4, 3, 0), TUBE)
    ops.fix(m.pts["O"], *[1] * 6)
    ops.load(m.pts["S"], 5, 0, -12, 0, 0, 0)
    calculer()
    return rendre(m, "KS", ["O"])


print(json.dumps({"logiciel": f"OpenSees {ops.version()}", "ossature": ossature(), "mât haubané": mat(), "câble porteur": porteur(), "console en équerre": console()}, ensure_ascii=False, indent=1))
