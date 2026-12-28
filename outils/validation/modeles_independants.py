"""Structures modélisées DEUX FOIS, séparément, à partir des mêmes données de projet écrites en clair : une fois dans le logiciel, une fois dans OpenSees 3.8.

À la différence de `ossature_opensees.py`, rien ne passe du logiciel à OpenSees : ni nœud, ni charge, ni propriété. La géométrie, les liaisons, le poids propre, la projection de la neige, les combinaisons, les effets
thermiques et les tassements sont donc contrôlés, en plus de la résolution. Côté OpenSees, les caractéristiques des profilés sont celles des tables publiées, tapées à la main ; chaque barre est découpée en 24.

    python outils/validation/modeles_independants.py logiciel sortie.json        (Python du logiciel)
    python outils/validation/modeles_independants.py opensees reference.json     (Python où openseespy est installé)
    python outils/validation/modeles_independants.py comparer sortie.json reference.json [tableau.md]

Écart admis, fixé avant l'essai : 1 % sur chaque grandeur (déplacements, réactions, moments, efforts normaux), et 2 % au second ordre et sur les fréquences. Il couvre l'arrondi des tables de profilés."""

import json
import math
import sys
from pathlib import Path

E, NU = 210e6, 0.3
G = E / 2 / (1 + NU)
g = 9.81
# Tables publiées (ArcelorMittal, « Profilés et aciers marchands ») : A cm², I fort cm⁴, I faible cm⁴, It cm⁴, masse kg/m
TABLE = {"HEB300": (149.1, 25170, 8563, 185.0, 117.0), "HEA200": (53.83, 3692, 1336, 20.98, 42.3), "HEB200": (78.08, 5696, 2003, 59.28, 61.3), "IPE400": (84.46, 23130, 1318, 51.08, 66.3),
         "IPE300": (53.81, 8356, 603.8, 20.12, 42.2), "IPE240": (39.12, 3892, 283.6, 12.88, 30.7), "IPE200": (28.48, 1943, 142.4, 6.98, 22.4)}

DESCRIPTIONS = {
    "PORTIQUE": "Portique plan à deux nefs, 6 m et 9 m, poteaux HEB 300 de 5 m, traverses IPE 400 continues. Pieds : encastré, articulé, encastré. Poids propre, 8 kN/m permanents, 12 kN/m d'exploitation, vent de 3 kN/m sur le poteau de gauche, 60 kN à 0,30 m du poteau central (console de pont). Combinaison 1,35 G + 1,5 Q + 0,9 V.",
    "PORTIQUE2": "Le même au second ordre, avec 900 kN en tête de chaque poteau et un défaut d'aplomb de 1/200.",
    "VERSANTS": "Portique à deux versants, portée 16 m, 5 m au sablière, 6,60 m au faîtage, HEA 200 et IPE 300, pieds articulés. Neige de 3,2 kN/m en projection, dissymétrique (la moitié à droite) ; échauffement de 30 °C ; tassement de 12 mm d'un pied.",
    "NIVEAUX": "Ossature spatiale à quatre niveaux de 3,6 m, trames 2 × 6 m et 2 × 5 m, poteaux HEB 200 continus sur appuis élastiques verticaux (80 000 kN/m), poutres X semi-rigides (15 000 kN.m/rad), poutres Y articulées, croix remplacées par des diagonales travaillant dans les deux sens. Plancher 5 kN/m² permanents et 3 kN/m² d'exploitation, porté par les poutres X ; vent de 0,9 kN/m² selon Y et X.",
    "FERME": "Ferme Pratt de 24 m, huit panneaux, 2 m de haut, membrures HEA 200 continues, âme IPE 200 articulée. 14 kN/m sur la membrure supérieure et poids propre.",
    "PASSERELLE": "Passerelle de 20 m sur appuis simples : deux poutres IPE 400 écartées de 2 m, entretoises IPE 200 encastrées tous les 2,5 m, contreventement horizontal en IPE 200 articulé, foule de 5 kN/m² excentrée sur une demi-largeur, vent horizontal. Six fréquences propres.",
    "EXCENTRE": "Plateforme d'équipement : quatre poteaux HEA 200 de 4 m, décalés de 150 mm par rapport aux poutres IPE 300, cuve de 200 kN au centre d'une poutre IPE 400 et effort horizontal de 15 kN.",
}


# ================================================================== côté logiciel


def logiciel() -> dict:
    sys.path.insert(0, str(Path(__file__).parents[2] / "src"))
    from charpente.sections import bibliotheque as bib
    from charpente.structure.modele import Appui, Barre, CasCharge, ChargeBarre, ChargePoint, Combinaison, DeplacementImpose, ModeleStructure, OptionsAnalyse, Point
    from charpente.structure.resultats import analyser

    P = {x["cle"]: x["caracteristiques"] for x in bib.lignes()}
    M = {x["cle"]: x["caracteristiques"] for x in bib.lignes_aciers()}
    TOUT, ART, MM = ["dx", "dy", "dz", "rx", "ry", "rz"], ["dx", "dy", "dz"], ["My", "Mz"]
    sortie = {}

    class B:
        def __init__(self, plan=True):
            self.m = ModeleStructure(type_analyse="plan" if plan else "espace")

        def p(self, i, x, y=0.0, z=0.0):
            self.m.points.append(Point(id=i, x=x, y=y, z=z))

        def b(self, i, a, z, prof, **k):
            self.m.barres.append(Barre(id=i, i=a, j=z, profil=prof, materiau="S355", **k))

        def a(self, p, bl, **k):
            self.m.appuis.append(Appui(point=p, bloques=bl, ressorts=k))

        def cas(self, i, nature="Exploitation", pp=False):
            self.m.cas.append(CasCharge(id=i, nature=nature, poids_propre=pp))

        def q(self, cas, barre, q1, **k):
            self.m.charges_barres.append(ChargeBarre(cas=cas, barre=barre, q1=q1, **k))

        def f(self, cas, p, **k):
            self.m.charges_points.append(ChargePoint(cas=cas, point=p, **k))

        def combi(self, **k):
            self.m.combinaisons = [Combinaison(id="ELU1", facteurs=k, origine="bibliothèque de références")]

        def lire(self, noeuds, barres):
            r = analyser(self.m, P, M)
            U, R = r.deplacement_noeuds("ELU1"), r.reactions_noeuds("ELU1")
            s = {}
            for n in noeuds:
                for k, c in enumerate("xyz"):
                    s[f"u{c} {n} (mm)"] = U[r.points.index(n), k] * 1e3
            for ap in self.m.appuis:
                for k, c in enumerate(("Rx", "Ry", "Rz", "Mx", "My", "Mz")):
                    s[f"{c} {ap.point} ({'kN' if k < 3 else 'kN.m'})"] = R[r.points.index(ap.point), k]
            for i in barres:
                e = r.enveloppe(i, ["ELU1"])
                for k in ("N", "My"):
                    s[f"{k} min {i}"], s[f"{k} max {i}"] = e[k][0].valeur, e[k][1].valeur
            return s, r

    for nom in ("PORTIQUE", "PORTIQUE2"):
        x = B()
        for i, xx in enumerate((0, 6, 15)):
            x.p(f"P{i}", xx)
            x.p(f"T{i}", xx, z=5)
            x.b(f"PO{i}", f"P{i}", f"T{i}", "HEB300")
            x.a(f"P{i}", TOUT if i != 1 else ART)
        x.b("TR", "T0", "T2", "IPE400")
        x.cas("G", "Permanente", True), x.cas("Q"), x.cas("V", "Vent")
        x.q("G", "TR", -8), x.q("Q", "TR", -12), x.q("V", "PO0", 3, direction="x")
        x.f("Q", "T1", fz=-60, my=60 * 0.30)
        x.combi(G=1.35, Q=1.5, V=0.9)
        if nom == "PORTIQUE2":
            for i in range(3):
                x.f("G", f"T{i}", fz=-900 / 1.35)
            x.m.options = OptionsAnalyse(second_ordre=True, defaut_aplomb=1 / 200, direction_aplomb="+X", origine_aplomb="essai")
        sortie[nom], _ = x.lire(["T0", "T1", "T2"], ["PO0", "PO1", "PO2", "TR"])

    x = B()
    for i, (a, z) in {"A": (0, 0), "B": (0, 5), "C": (8, 6.6), "D": (16, 5), "F": (16, 0)}.items():
        x.p(i, a, z=z)
    x.b("PG", "A", "B", "HEA200"), x.b("VG", "B", "C", "IPE300"), x.b("VD", "C", "D", "IPE300"), x.b("PD", "F", "D", "HEA200")
    x.a("A", ART), x.a("F", ART)
    x.cas("G", "Permanente", True), x.cas("S", "Neige"), x.cas("T", "Thermique"), x.cas("D", "Autre")
    x.q("S", "VG", -3.2, repere="projete"), x.q("S", "VD", -1.6, repere="projete")
    for i in ("PG", "VG", "VD", "PD"):
        x.q("T", i, 30, genre="thermique")
    x.m.deplacements_imposes = [DeplacementImpose(cas="D", point="F", dz=-12)]
    x.combi(G=1.35, S=1.5, T=0.9, D=1.0)
    sortie["VERSANTS"], _ = x.lire(["B", "C", "D"], ["PG", "VG", "VD", "PD"])

    x, X, Y, H = B(False), (0, 6, 12), (0, 5, 10), 3.6
    for i, a in enumerate(X):
        for j, b in enumerate(Y):
            for k in range(5):
                x.p(f"N{i}{j}{k}", a, b, k * H)
            x.b(f"C{i}{j}", f"N{i}{j}0", f"N{i}{j}4", "HEB200")
            x.a(f"N{i}{j}0", ["dx", "dy", "rx", "ry", "rz"], dz=80000)
    x.cas("G", "Permanente", True), x.cas("Q"), x.cas("V", "Vent")
    for k in range(1, 5):
        for j in range(3):
            larg = 5 if j == 1 else 2.5
            for i in range(2):
                n = f"X{i}{j}{k}"
                x.b(n, f"N{i}{j}{k}", f"N{i + 1}{j}{k}", "IPE300", raideur_i={"My": 15000}, raideur_j={"My": 15000})
                x.q("G", n, -5 * larg), x.q("Q", n, -3 * larg)
        for i in range(3):
            for j in range(2):
                x.b(f"Y{i}{j}{k}", f"N{i}{j}{k}", f"N{i}{j + 1}{k}", "IPE240", relache_i=MM, relache_j=MM)
        for i in (0, 2):
            x.b(f"D{i}{k}", f"N{i}0{k - 1}", f"N{i}1{k}", "IPE200", relache_i=MM, relache_j=MM)
        x.b(f"DM{k}", f"N10{k - 1}", f"N11{k}", "IPE200", relache_i=MM, relache_j=MM)
        aire = H if k < 4 else H / 2
        for i in range(3):
            x.f("V", f"N{i}0{k}", fy=0.9 * aire * (6 if i == 1 else 3))
        for j in range(3):
            x.f("V", f"N0{j}{k}", fx=0.9 * aire * (5 if j == 1 else 2.5))
    x.combi(G=1.35, Q=1.5, V=0.9)
    sortie["NIVEAUX"], _ = x.lire(["N004", "N114", "N224", "N202"], ["C00", "C11", "X011", "X114", "D01", "Y001"])

    x = B()
    for k in range(9):
        x.p(f"I{k}", 3 * k), x.p(f"S{k}", 3 * k, z=2)
    x.b("MI", "I0", "I8", "HEA200"), x.b("MS", "S0", "S8", "HEA200")
    for k in range(9):
        x.b(f"M{k}", f"I{k}", f"S{k}", "IPE200", relache_i=MM, relache_j=MM)
    for k in range(8):
        a, b = (f"S{k}", f"I{k + 1}") if k < 4 else (f"I{k}", f"S{k + 1}")
        x.b(f"D{k}", a, b, "IPE200", relache_i=MM, relache_j=MM)
    x.a("I0", ART), x.a("I8", ["dy", "dz"])
    x.cas("G", "Permanente", True), x.cas("Q")
    x.q("Q", "MS", -14)
    x.combi(G=1.35, Q=1.5)
    sortie["FERME"], _ = x.lire(["I4", "S4", "I8"], ["MI", "MS", "D0", "D3", "M1", "M4"])

    x = B(False)
    for k in range(9):
        x.p(f"A{k}", 2.5 * k), x.p(f"B{k}", 2.5 * k, 2)
        x.b(f"E{k}", f"A{k}", f"B{k}", "IPE200")
    x.b("PA", "A0", "A8", "IPE400"), x.b("PB", "B0", "B8", "IPE400")
    for k in range(8):
        x.b(f"H{k}", f"A{k}", f"B{k + 1}", "IPE200", relache_i=MM, relache_j=MM)
    x.a("A0", ART), x.a("B0", ["dx", "dz"]), x.a("A8", ["dy", "dz"]), x.a("B8", ["dz"])
    x.cas("G", "Permanente", True), x.cas("Q"), x.cas("V", "Vent")
    x.q("Q", "PA", -5 * 1 * 0.75), x.q("Q", "PB", -5 * 1 * 0.25), x.q("V", "PA", 1.2, direction="y")
    x.combi(G=1.35, Q=1.5, V=0.9)
    x.m.options = OptionsAnalyse(modes=6)
    sortie["PASSERELLE"], r = x.lire(["A4", "B4"], ["PA", "PB", "E4", "H0"])
    for k, f in enumerate(r.complements["modes"]):
        sortie["PASSERELLE"][f"Fréquence {k + 1} (Hz)"] = f["frequence"]

    x = B(False)
    for i, (a, b) in enumerate(((0, 0), (5, 0), (0, 4), (5, 4))):
        x.p(f"P{i}", a, b), x.p(f"T{i}", a, b, 4)
        x.b(f"PO{i}", f"P{i}", f"T{i}", "HEA200", decalage_z=150.0 if i % 2 == 0 else -150.0)
        x.a(f"P{i}", TOUT)
    x.p("G1", 2.5, 0, 4), x.p("G2", 2.5, 4, 4), x.p("K", 2.5, 2, 4)
    x.b("PX0", "T0", "T1", "IPE300"), x.b("PX1", "T2", "T3", "IPE300"), x.b("PY0", "T0", "T2", "IPE240"), x.b("PY1", "T1", "T3", "IPE240"), x.b("PM", "G1", "G2", "IPE400", relache_i=MM, relache_j=MM)
    x.cas("G", "Permanente", True), x.cas("Q")
    x.f("Q", "K", fz=-200, fx=15)
    x.combi(G=1.35, Q=1.5)
    x.m.options = OptionsAnalyse(excentricites=True)
    sortie["EXCENTRE"], _ = x.lire(["K", "T0", "T3"], ["PO0", "PO3", "PX0", "PM"])
    return sortie


# ================================================================== côté OpenSees


def opensees() -> dict:  # noqa: C901 — les données de chaque structure sont écrites de nouveau, exprès
    import openseespy.opensees as ops

    N = 24
    sortie = {}

    class O:
        def __init__(self):
            ops.wipe()
            ops.model("basic", "-ndm", 3, "-ndf", 6)
            self.n, self.e, self.t, self.libre, self.bouts, self.axes, self.masse = {}, 0, 0, 0, {}, {}, {}
            self.charges, self.efforts, self.fixes, self.lies = [], {}, {}, {}

        def neuf(self, xyz):
            self.libre += 1
            ops.node(self.libre, *map(float, xyz))
            return self.libre

        def noeud(self, nom, x, y=0.0, z=0.0):
            self.n[nom] = self.neuf((x, y, z))

        def fixer(self, nom, *b):
            ops.fix(self.n[nom], *b)
            self.fixes[nom] = b

        def raideur(self, a, b, valeurs, orient):
            """Ressorts entre deux nœuds confondus : (direction 1 à 6, raideur) dans le repère de la barre."""
            for d, k in valeurs.items():
                self.t += 1
                ops.uniaxialMaterial("Elastic", self.t, k)
                self.e += 1
                ops.element("zeroLength", self.e, a, b, "-mat", self.t, "-dir", d, "-orient", *orient[0], *orient[1])

        def barre(self, nom, i, j, prof, rot_i=None, rot_j=None, excentre=(0.0, 0.0, 0.0), geom="Linear"):
            """rot_i : None encastré ; sinon raideurs des rotations autour des axes fort et faible, kN.m/rad (0 : libre)."""
            A, If, Iz, It, masse = TABLE[prof]
            A, If, Iz, It = A * 1e-4, If * 1e-8, Iz * 1e-8, It * 1e-8
            pi, pj = (list(map(float, ops.nodeCoord(self.n[k]))) for k in (i, j))
            pi, pj = ([a + b for a, b in zip(p, excentre)] for p in (pi, pj))
            L = math.dist(pi, pj)
            u = [(b - a) / L for a, b in zip(pi, pj)]
            haut = (-1.0, 0.0, 0.0) if abs(u[2]) > 0.999 else (0.0, 0.0, 1.0)  # l'âme est dans le plan vertical ; celle d'un poteau, dans le plan XZ, axe z local vers -X : convention écrite dans le guide
            y = [haut[1] * u[2] - haut[2] * u[1], haut[2] * u[0] - haut[0] * u[2], haut[0] * u[1] - haut[1] * u[0]]
            ny = math.sqrt(sum(v * v for v in y))
            y = [v / ny for v in y]
            bouts = []
            for nd, p, rot in ((i, pi, rot_i), (j, pj, rot_j)):
                k = self.n[nd]
                if any(excentre):
                    m = self.neuf(p)
                    ops.rigidLink("beam", k, m)
                    k = m
                if rot is not None:
                    m = self.neuf(p)
                    self.raideur(k, m, {1: 1e9, 2: 1e9, 3: 1e9, 4: 1e9, 5: max(rot[0], 1e-6), 6: max(rot[1], 1e-6)}, (u, y))
                    k = m
                bouts.append(k)
            self.t += 1
            ops.geomTransf(geom, self.t, *haut)
            suite = [bouts[0], *(self.neuf([a + (b - a) * q / N for a, b in zip(pi, pj)]) for q in range(1, N)), bouts[1]]
            els = []
            for a, b in zip(suite, suite[1:]):
                self.e += 1
                ops.element("elasticBeamColumn", self.e, a, b, A, E, G, It, If, Iz, self.t)
                els.append(self.e)
            if any(excentre) and i in self.fixes:
                self.lies[i] = els[0], excentre
            self.bouts[nom] = (els, suite, L / N, u, y, masse / 1000, E * A)

        def poids(self, coef):
            for els, *_, m, _ea in self.bouts.values():
                for el in els:
                    self.charges.append((el, 0.0, 0.0, -coef * m * g))

        def q(self, nom, qx=0.0, qy=0.0, qz=0.0):
            for el in self.bouts[nom][0]:
                self.charges.append((el, qx, qy, qz))

        def chauffer(self, nom, alphaDT):
            """Dilatation empêchée : forces EA·α·ΔT aux bouts de chaque morceau, retirées ensuite de l'effort normal."""
            els, suite, _, u, _, _, ea = self.bouts[nom]
            self.efforts[nom] = ea * alphaDT
            ops.load(suite[0], *(-ea * alphaDT * c for c in u), 0, 0, 0)
            ops.load(suite[-1], *(ea * alphaDT * c for c in u), 0, 0, 0)

        def motif(self):
            ops.timeSeries("Linear", 1)
            ops.pattern("Plain", 1, 1)

        def resoudre(self, second=False):
            axes = {el: (u, y) for els, _, _, u, y, _, _ in self.bouts.values() for el in els}
            total = {}
            for el, a, b, c in self.charges:
                t = total.setdefault(el, [0.0, 0.0, 0.0])
                t[0] += a
                t[1] += b
                t[2] += c
            for el, v in total.items():
                u, y = axes[el]
                z = [u[1] * y[2] - u[2] * y[1], u[2] * y[0] - u[0] * y[2], u[0] * y[1] - u[1] * y[0]]
                ops.eleLoad("-ele", el, "-type", "-beamUniform", sum(p * q for p, q in zip(v, y)), sum(p * q for p, q in zip(v, z)), sum(p * q for p, q in zip(v, u)))
            ops.constraints("Transformation")
            ops.numberer("RCM")
            ops.system("UmfPack")
            ops.test("NormDispIncr", 1e-10, 60)
            ops.algorithm("Newton" if second else "Linear")
            ops.integrator("LoadControl", 0.1 if second else 1.0)
            ops.analysis("Static")
            if ops.analyze(10 if second else 1) != 0:
                raise RuntimeError("OpenSees : pas d'équilibre")
            ops.reactions()

        def lire(self, noeuds, barres):
            s = {}
            for n in noeuds:
                for k, c in enumerate("xyz"):
                    s[f"u{c} {n} (mm)"] = ops.nodeDisp(self.n[n], k + 1) * 1e3
            for n in self.fixes:
                R = [ops.nodeReaction(self.n[n], k + 1) for k in range(6)]
                if n in self.lies:  # nœud lié rigidement : OpenSees ne rend pas sa réaction ; elle est refaite avec l'action de la barre, ramenée au nœud
                    el, (ex, ey, ez) = self.lies[n]
                    F = ops.eleResponse(el, "globalForce")[:6]
                    R = [*F[:3], F[3] + ey * F[2] - ez * F[1], F[4] + ez * F[0] - ex * F[2], F[5] + ex * F[1] - ey * F[0]]
                for k, c in enumerate(("Rx", "Ry", "Rz", "Mx", "My", "Mz")):
                    s[f"{c} {n} ({'kN' if k < 3 else 'kN.m'})"] = R[k]
            for i in barres:
                Nn, My = [], []
                for el in self.bouts[i][0]:
                    f = ops.eleResponse(el, "localForce")
                    Nn += [-f[0] - self.efforts.get(i, 0.0), f[6] - self.efforts.get(i, 0.0)]
                    My += [f[4], -f[10]]
                s[f"N min {i}"], s[f"N max {i}"], s[f"My min {i}"], s[f"My max {i}"] = min(Nn), max(Nn), min(My), max(My)
            return s

    hors_plan = (0, 1, 0, 1, 0, 1)

    def tenir_plan(o):
        """Structure plane : tous les nœuds restent dans le plan XZ."""
        for k in range(1, o.libre + 1):
            if k not in {o.n[x] for x in o.fixes}:
                ops.fix(k, *hors_plan)

    for nom, second in (("PORTIQUE", False), ("PORTIQUE2", True)):
        o = O()
        for i, x in enumerate((0.0, 6.0, 15.0)):
            o.noeud(f"P{i}", x), o.noeud(f"T{i}", x, 0, 5.0)
            o.fixer(f"P{i}", *((1, 1, 1, 1, 1, 1) if i != 1 else (1, 1, 1, 1, 0, 1)))
        geo = "PDelta" if second else "Linear"
        for i in range(3):
            o.barre(f"PO{i}", f"P{i}", f"T{i}", "HEB300", geom=geo)
        o.barre("TR0", "T0", "T1", "IPE400", geom=geo), o.barre("TR1", "T1", "T2", "IPE400", geom=geo)
        tenir_plan(o)
        o.motif()
        o.poids(1.35)
        for t in ("TR0", "TR1"):
            o.q(t, qz=-(1.35 * 8 + 1.5 * 12))
        o.q("PO0", qx=0.9 * 3)
        ops.load(o.n["T1"], 0, 0, -1.5 * 60, 0, 1.5 * 60 * 0.30, 0)
        if second:  # aplomb : 1/200 de chaque charge verticale, là où elle agit
            for i in range(3):
                ops.load(o.n[f"T{i}"], 900 / 200, 0, -900.0, 0, 0, 0)
            ops.load(o.n["T1"], 1.5 * 60 / 200, 0, 0, 0, 0, 0)
            for t in ("TR0", "TR1"):
                o.q(t, qx=(1.35 * (8 + 66.3 * g / 1000) + 18) / 200)
            for i in range(3):
                o.q(f"PO{i}", qx=1.35 * 117.0 * g / 1000 / 200)
        o.resoudre(second)
        s = o.lire(["T0", "T1", "T2"], ["PO0", "PO1", "PO2", "TR0", "TR1"])
        for q in ("N min", "My min"):
            s[f"{q} TR"] = min(s.pop(f"{q} TR0"), s.pop(f"{q} TR1"))
        for q in ("N max", "My max"):
            s[f"{q} TR"] = max(s.pop(f"{q} TR0"), s.pop(f"{q} TR1"))
        sortie[nom] = s

    o = O()
    for n, x, z in (("A", 0, 0), ("B", 0, 5), ("C", 8, 6.6), ("D", 16, 5), ("F", 16, 0)):
        o.noeud(n, x, 0, z)
    o.fixer("A", 1, 1, 1, 1, 0, 1), o.fixer("F", 1, 1, 1, 1, 0, 1)
    o.barre("PG", "A", "B", "HEA200"), o.barre("VG", "B", "C", "IPE300"), o.barre("VD", "C", "D", "IPE300"), o.barre("PD", "F", "D", "HEA200")
    tenir_plan(o)
    o.motif()
    o.poids(1.35)
    cosinus = 8 / math.hypot(8, 1.6)
    o.q("VG", qz=-1.5 * 3.2 * cosinus), o.q("VD", qz=-1.5 * 1.6 * cosinus)
    for b in ("PG", "VG", "VD", "PD"):
        o.chauffer(b, 0.9 * 30 * 12e-6)
    ops.remove("sp", o.n["F"], 3)
    ops.sp(o.n["F"], 3, -0.012)
    o.resoudre()
    sortie["VERSANTS"] = o.lire(["B", "C", "D"], ["PG", "VG", "VD", "PD"])

    o, H = O(), 3.6
    for i, x in enumerate((0, 6, 12)):
        for j, y in enumerate((0, 5, 10)):
            for k in range(5):
                o.noeud(f"N{i}{j}{k}", x, y, k * H)
            sol = o.neuf((x, y, 0.0))
            ops.fix(sol, 1, 1, 1, 1, 1, 1)
            o.t += 1
            ops.uniaxialMaterial("Elastic", o.t, 80000.0)
            o.e += 1
            ops.element("zeroLength", o.e, sol, o.n[f"N{i}{j}0"], "-mat", o.t, "-dir", 3)
            o.fixer(f"N{i}{j}0", 1, 1, 0, 1, 1, 1)
            for k in range(4):
                o.barre(f"C{i}{j}{k}", f"N{i}{j}{k}", f"N{i}{j}{k + 1}", "HEB200")
    for k in range(1, 5):
        for j in range(3):
            for i in range(2):
                o.barre(f"X{i}{j}{k}", f"N{i}{j}{k}", f"N{i + 1}{j}{k}", "IPE300", (15000.0, 1e9), (15000.0, 1e9))
        for i in range(3):
            for j in range(2):
                o.barre(f"Y{i}{j}{k}", f"N{i}{j}{k}", f"N{i}{j + 1}{k}", "IPE240", (0, 0), (0, 0))
        for i, n in ((0, f"D0{k}"), (1, f"DM{k}"), (2, f"D2{k}")):
            o.barre(n, f"N{i}0{k - 1}", f"N{i}1{k}", "IPE200", (0, 0), (0, 0))
    o.motif()
    o.poids(1.35)
    for k in range(1, 5):
        for j in range(3):
            for i in range(2):
                o.q(f"X{i}{j}{k}", qz=-(1.35 * 5 + 1.5 * 3) * (5.0 if j == 1 else 2.5))
        h = H if k < 4 else H / 2
        for i in range(3):
            ops.load(o.n[f"N{i}0{k}"], 0, 0.9 * 0.9 * h * (6 if i == 1 else 3), 0, 0, 0, 0)
        for j in range(3):
            ops.load(o.n[f"N0{j}{k}"], 0.9 * 0.9 * h * (5 if j == 1 else 2.5), 0, 0, 0, 0, 0)
    o.resoudre()
    s = o.lire(["N004", "N114", "N224", "N202"], ["C000", "C001", "C002", "C003", "C110", "C111", "C112", "C113", "X011", "X114", "D01", "Y001"])
    for c in ("C00", "C11"):
        for q, f in (("N min", min), ("N max", max), ("My min", min), ("My max", max)):
            s[f"{q} {c}"] = f(s.pop(f"{q} {c}{k}") for k in range(4))
    for i in range(3):
        for j in range(3):
            s[f"Rz N{i}{j}0 (kN)"] = -80000 * ops.nodeDisp(o.n[f"N{i}{j}0"], 3)
    sortie["NIVEAUX"] = s

    o = O()
    for k in range(9):
        o.noeud(f"I{k}", 3.0 * k), o.noeud(f"S{k}", 3.0 * k, 0, 2.0)
    o.fixer("I0", 1, 1, 1, 1, 0, 1), o.fixer("I8", 0, 1, 1, 1, 0, 1)
    for k in range(8):
        o.barre(f"MI{k}", f"I{k}", f"I{k + 1}", "HEA200"), o.barre(f"MS{k}", f"S{k}", f"S{k + 1}", "HEA200")
        o.barre(f"D{k}", *((f"S{k}", f"I{k + 1}") if k < 4 else (f"I{k}", f"S{k + 1}")), "IPE200", (0, 0), (0, 0))
    for k in range(9):
        o.barre(f"M{k}", f"I{k}", f"S{k}", "IPE200", (0, 0), (0, 0))
    tenir_plan(o)
    o.motif()
    o.poids(1.35)
    for k in range(8):
        o.q(f"MS{k}", qz=-1.5 * 14)
    o.resoudre()
    s = o.lire(["I4", "S4", "I8"], [*(f"MI{k}" for k in range(8)), *(f"MS{k}" for k in range(8)), "D0", "D3", "M1", "M4"])
    for c in ("MI", "MS"):
        for q, f in (("N min", min), ("N max", max), ("My min", min), ("My max", max)):
            s[f"{q} {c}"] = f(s.pop(f"{q} {c}{k}") for k in range(8))
    sortie["FERME"] = s

    o = O()
    for k in range(9):
        o.noeud(f"A{k}", 2.5 * k), o.noeud(f"B{k}", 2.5 * k, 2.0)
    for n, f in (("A0", (1, 1, 1, 0, 0, 0)), ("B0", (1, 0, 1, 0, 0, 0)), ("A8", (0, 1, 1, 0, 0, 0)), ("B8", (0, 0, 1, 0, 0, 0))):
        o.fixer(n, *f)
    for k in range(9):
        o.barre(f"E{k}", f"A{k}", f"B{k}", "IPE200")
    for k in range(8):
        o.barre(f"PA{k}", f"A{k}", f"A{k + 1}", "IPE400"), o.barre(f"PB{k}", f"B{k}", f"B{k + 1}", "IPE400")
        o.barre(f"H{k}", f"A{k}", f"B{k + 1}", "IPE200", (0, 0), (0, 0))
    o.motif()
    o.poids(1.35)
    for k in range(8):
        o.q(f"PA{k}", qz=-1.5 * 5 * 0.75, qy=0.9 * 1.2), o.q(f"PB{k}", qz=-1.5 * 5 * 0.25)
    o.resoudre()
    s = o.lire(["A4", "B4"], [*(f"PA{k}" for k in range(8)), *(f"PB{k}" for k in range(8)), "E4", "H0"])
    for c in ("PA", "PB"):
        for q, f in (("N min", min), ("N max", max), ("My min", min), ("My max", max)):
            s[f"{q} {c}"] = f(s.pop(f"{q} {c}{k}") for k in range(8))
    masses = {}
    for els, suite, l, _, _, m, _ in o.bouts.values():  # noqa: E741
        for k, nd in enumerate(suite):
            masses[nd] = masses.get(nd, 0.0) + m * l * (0.5 if k in (0, len(suite) - 1) else 1.0)
    for nd, m in masses.items():
        ops.mass(nd, m, m, m, 0, 0, 0)
    for k, w in enumerate(ops.eigen(6)):
        s[f"Fréquence {k + 1} (Hz)"] = math.sqrt(w) / 2 / math.pi
    sortie["PASSERELLE"] = s

    o = O()
    for i, (x, y) in enumerate(((0, 0), (5, 0), (0, 4), (5, 4))):
        o.noeud(f"P{i}", x, y), o.noeud(f"T{i}", x, y, 4.0)
        o.fixer(f"P{i}", 1, 1, 1, 1, 1, 1)
    o.noeud("G1", 2.5, 0, 4), o.noeud("G2", 2.5, 4, 4), o.noeud("K", 2.5, 2, 4)
    for i in range(4):
        o.barre(f"PO{i}", f"P{i}", f"T{i}", "HEA200", excentre=(-0.15 if i % 2 == 0 else 0.15, 0, 0))
    for n, a, b, p in (("PX0a", "T0", "G1", "IPE300"), ("PX0b", "G1", "T1", "IPE300"), ("PX1a", "T2", "G2", "IPE300"), ("PX1b", "G2", "T3", "IPE300"), ("PY0", "T0", "T2", "IPE240"), ("PY1", "T1", "T3", "IPE240")):
        o.barre(n, a, b, p)
    o.barre("PMa", "G1", "K", "IPE400", rot_i=(0, 0)), o.barre("PMb", "K", "G2", "IPE400", rot_j=(0, 0))
    o.motif()
    o.poids(1.35)
    ops.load(o.n["K"], 1.5 * 15, 0, -1.5 * 200, 0, 0, 0)
    o.resoudre()
    s = o.lire(["K", "T0", "T3"], ["PO0", "PO3", "PX0a", "PX0b", "PMa", "PMb"])
    for c in ("PX0", "PM"):
        for q, f in (("N min", min), ("N max", max), ("My min", min), ("My max", max)):
            s[f"{q} {c}"] = f(s.pop(f"{q} {c}{k}") for k in "ab")
    sortie["EXCENTRE"] = s
    return sortie


# ================================================================== comparaison


def genre(k: str) -> str:
    return {"u": "déplacement", "R": "réaction", "M": "moment", "N": "effort normal", "F": "fréquence"}[k[0]]


def comparer(a: dict, b: dict) -> list[tuple]:
    """(structure, grandeur, logiciel, référence, écart en % de la plus grande valeur de même genre de la structure, admis)."""
    r = []
    for s in a:
        absents = set(a[s]) ^ set(b[s])
        if absents:
            raise ValueError(f"{s} : grandeurs absentes d'un côté : {sorted(absents)}")
        maxi = {}
        for k, v in b[s].items():
            u = genre(k)
            maxi[u] = max(maxi.get(u, 0.0), abs(v))
        for k, v in b[s].items():
            u = genre(k)
            ref = abs(v) if u == "fréquence" else maxi[u]
            r.append((s, k, a[s][k], v, 100 * abs(a[s][k] - v) / ref if ref else 0.0, 2.0 if s == "PORTIQUE2" or u == "fréquence" else 1.0))
    return r


def tableau(lignes) -> str:
    t = ["| Structure | Genre | Grandeurs | Plus grande valeur, référence | Pire écart | Grandeur du pire écart : logiciel ; référence | Admis | Verdict |", "|---|---|---|---|---|---|---|---|"]
    vus = dict.fromkeys((x[0], genre(x[1])) for x in lignes)
    for s, q in vus:
        x = [z for z in lignes if (z[0], genre(z[1])) == (s, q)]
        p = max(x, key=lambda z: z[4])
        t.append(f"| {s} | {q} | {len(x)} | {max(abs(z[3]) for z in x):.4g} | {p[4]:.3f} % | {p[1]} : {p[2]:.5g} ; {p[3]:.5g} | {p[5]:g} % | {'satisfait' if p[4] <= p[5] else 'ÉCART'} |".replace(".", ","))
    return "\n".join(t)


if __name__ == "__main__":
    o = sys.argv[1]
    if o == "comparer":
        x = comparer(*(json.loads(Path(p).read_text()) for p in sys.argv[2:4]))
        t = tableau(x)
        print(t)
        if len(sys.argv) > 4:
            Path(sys.argv[4]).write_text(t)
    else:
        Path(sys.argv[2]).write_text(json.dumps(logiciel() if o == "logiciel" else opensees(), indent=0, ensure_ascii=False))
