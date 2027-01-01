"""Charges critiques de barres à parois minces, par un maillage de coques OpenSees : aucune théorie de barre, donc ni Iw, ni terme de Wagner, ni centre de cisaillement supposés d'avance. Le logiciel n'en dépend pas.

Âme et semelles en coques ASDShellQ4 corotationnelles, tracées sur leur ligne moyenne. Un petit effort de travers (ou un petit couple) est maintenu pendant que la charge monte : le déplacement qu'il donne, u(P), tend vers l'infini
à la charge critique. Elle est lue là où u(0)/u(P), prolongé par un polynôme, s'annule ; si la sonde excite peu le premier mode, ce rapport change brusquement à son passage, et la charge critique est alors encadrée à 0,2 % près. Seuls des équilibres sont donc utilisés, jamais une rigidité tangente. (ShellNLDKGQ, essayé aussi, est trop raide de 30 % sur ce problème : les semelles y flambent dans leur plan. Écarté.)
Aux bouts « fourche », toute la section est tenue dans son plan et libre de gauchir. « gauchissement » : chaque semelle y garde de plus la même avancée sur toute sa largeur.

    python outils/validation/coques_flambement_opensees.py tests/reference_opensees_coques.json        (Python où openseespy est installé)

Rejoué par tests/test_flexion_torsion.py."""

import itertools
import json
import sys
from pathlib import Path

import numpy as np
import openseespy.opensees as o

E, NU = 210000.0, 0.3  # N, mm


def section(forme: str, h: float, b: float, tf: float, tw: float, b2: float = 0, tf2: float = 0, n: int = 4, m: int = 6):
    """(nœuds y z, parois (i, j, épaisseur)). h : hauteur totale ; lignes moyennes. I : semelle du haut b, du bas b2. X : croix. L : cornière. U : âme en y = 0, semelles vers y > 0, largeur b hors tout."""
    b2, tf2 = b2 or b, tf2 or tf
    if forme == "X":  # croix : deux plats de même épaisseur
        Y, P = [(0.0, 0.0)], []
        for dy, dz, L in ((1, 0, b / 2), (-1, 0, b / 2), (0, 1, h / 2), (0, -1, h / 2)):
            a = 0
            for q in range(1, n + 1):
                Y.append((dy * L * q / n, dz * L * q / n)), P.append((a, len(Y) - 1, tf))
                a = len(Y) - 1
        return np.array(Y), P
    if forme == "L":  # ailes h (verticale, en y = 0) et b (horizontale, en z = 0), épaisseur tf ; cotes hors tout
        Y, P = [(0.0, 0.0)], []
        for dy, dz, L in ((0, 1, h - tf / 2), (1, 0, b - tf / 2)):
            a = 0
            for q in range(1, 2 * n + 1):
                Y.append((dy * L * q / (2 * n), dz * L * q / (2 * n))), P.append((a, len(Y) - 1, tf))
                a = len(Y) - 1
        return np.array(Y), P
    zs, zi = h - tf / 2, tf2 / 2
    Y, P = [(0.0, zi + (zs - zi) * k / m) for k in range(m + 1)], [(k, k + 1, tw) for k in range(m)]
    for z0, bb, t in ((m, b, tf), (0, b2, tf2)):
        for s in (1,) if forme == "U" else (1, -1):
            L, a = (bb - tw / 2 if forme == "U" else bb / 2), z0
            k = n if forme == "I" else 2 * n
            for q in range(1, k + 1):
                Y.append((s * L * q / k, Y[z0][1])), P.append((a, len(Y) - 1, t))
                a = len(Y) - 1
    return np.array(Y), P


def critique(Y, P, L: float, ne: int, charge: str, guide: float, bouts: str = "fourche", zq: float | None = None, tenus=(), couple: bool = False, element: str = "ASDShellQ4") -> float:
    """Charge critique : N (« compression »), N.mm (« moment »), ou N/mm (« repartie », à la hauteur zq). guide : ordre de grandeur, qui règle seulement le pas. tenus : (abscisse, hauteur) des points empêchés de se déplacer en travers. couple : sonder par un couple autour de l'axe."""
    ny, A = len(Y), sum(np.linalg.norm(Y[j] - Y[i]) * t for i, j, t in P)
    aires = np.zeros(ny)
    for i, j, t in P:
        aires[[i, j]] += np.linalg.norm(Y[j] - Y[i]) * t / 2
    yg, zg = (float(aires @ Y[:, k]) / A for k in (0, 1))
    W = np.zeros(ny)  # contrainte linéaire en z : forces aux nœuds dont la résultante est nulle et le moment vaut 1
    for i, j, t in P:
        lg, (a, b) = np.linalg.norm(Y[j] - Y[i]), (Y[i][1] - zg, Y[j][1] - zg)
        W[i] += lg * t * (2 * a + b) / 6
        W[j] += lg * t * (a + 2 * b) / 6
    W /= float(W @ (Y[:, 1] - zg))
    pres = lambda y, z: int(np.argmin(np.abs(Y[:, 1] - z) + np.abs(Y[:, 0] - y)))  # noqa: E731
    o.wipe()
    o.model("basic", "-ndm", 3, "-ndf", 6)
    for k in range(ne + 1):
        for i, (y, z) in enumerate(Y):
            o.node(k * ny + i + 1, L * k / ne, float(y), float(z))
    ts = sorted({t for *_, t in P})
    for k, t in enumerate(ts, 1):
        o.section("ElasticMembranePlateSection", k, E, NU, t, 0.0)
    for e, (k, (i, j, t)) in enumerate(itertools.product(range(ne), P), 1):
        o.element(element, e, k * ny + i + 1, (k + 1) * ny + i + 1, (k + 1) * ny + j + 1, k * ny + j + 1, ts.index(t) + 1, *(["-corotational"] if element == "ASDShellQ4" else []))
    for k in (0, ne):
        for i in range(ny):
            o.fix(k * ny + i + 1, 0, 1, 1, 0, 0, int(bouts == "gauchissement"))
        if bouts == "gauchissement":
            for z in sorted({round(float(z), 6) for z in Y[:, 1]}):
                ici = [k * ny + i + 1 for i in range(ny) if abs(Y[i][1] - z) < 1e-6]
                for a in ici[1:]:
                    o.equalDOF(ici[0], a, 1)
    milieu = ne // 2 * ny + 1
    o.fix(milieu + pres(yg, zg), 1, 0, 0, 0, 0, 0)  # glissement d'ensemble
    for x, z in tenus:
        o.fix(round(x / L * ne) * ny + pres(0, z) + 1, 0, 1, 0, 0, 0, 0)
    haut, bas = pres(0, Y[:, 1].max()), pres(0, Y[:, 1].min())
    o.timeSeries("Linear", 1), o.timeSeries("Constant", 2)
    o.pattern("Plain", 2, 2)
    q = 1e-4 * E * A * (A / L**2)  # minuscule devant la résistance de la barre
    ou = milieu - (ne // 4 * ny if tenus else 0)  # au quart si le milieu est tenu : le mode a alors deux ondes
    o.load(ou + haut, 0, q, 0, 0, 0, 0)
    if couple:
        o.load(ou + bas, 0, -q, 0, 0, 0, 0)
    o.pattern("Plain", 1, 1)
    if charge in ("compression", "moment"):
        F = aires / A if charge == "compression" else W  # comprime le haut, tend le bas
        for i in range(ny):
            o.load(i + 1, F[i], 0, 0, 0, 0, 0)
            o.load(ne * ny + i + 1, -F[i], 0, 0, 0, 0, 0)
    else:
        for k in range(ne + 1):
            o.load(k * ny + pres(0, zq) + 1, 0, 0, -L / ne * (0.5 if k in (0, ne) else 1.0), 0, 0, 0)
    o.constraints("Transformation"), o.numberer("RCM"), o.system("UmfPack"), o.test("NormDispIncr", 1e-9 * L, 200), o.algorithm("KrylovNewton")
    lire = lambda: o.nodeDisp(ou + haut, 2) - (o.nodeDisp(ou + bas, 2) if couple else 0.0)  # noqa: E731
    o.integrator("LoadControl", 0.0), o.analysis("Static")
    assert o.analyze(1) == 0
    u0, x, f = lire(), [0.0], [1.0]
    pas = 0.05 * guide
    while f[-1] > 0.12 and len(x) < 90:
        o.integrator("LoadControl", pas)
        if o.analyze(1) != 0:
            break
        g = u0 / lire()
        if not 0 < g < f[-1]:  # un mode que la sonde excite peu vient d'être franchi : revenir, puis avancer plus finement
            o.integrator("LoadControl", -pas)
            if o.analyze(1) != 0 or pas < 2e-3 * guide:
                return x[-1] + pas / 2
            pas /= 4
            continue
        x.append(x[-1] + pas), f.append(g)
    x, f = np.array(x), np.array(f)
    n = max(5, len(x) // 2)
    c = np.polyfit(x[-n:] / guide, f[-n:], 3)
    r = [float(z.real) for z in np.roots(c) if abs(z.imag) < 1e-9 and z.real * guide > x[-1]]
    if f[-1] > 0.35 or not r:
        raise SystemExit(f"Charge critique non approchée : {np.round(x / guide, 3).tolist()}, u(0)/u(P) = {np.round(f, 3).tolist()}")
    return min(r) * guide


CAS = {
    "I 300x150, 6 m, moment uniforme": dict(s=("I", 300, 150, 12, 8), L=6000, charge="moment", guide=9e+07),
    "I 300x150, 3 m, moment uniforme": dict(s=("I", 300, 150, 12, 8), L=3000, charge="moment", guide=2.5e+08),
    "I 300x150, 6 m, charge répartie sur la semelle du haut": dict(s=("I", 300, 150, 12, 8), L=6000, charge="repartie", zq="haut", guide=19),
    "I 300x150, 6 m, charge répartie sur la semelle du bas": dict(s=("I", 300, 150, 12, 8), L=6000, charge="repartie", zq="bas", guide=32),
    "I 300x150, 6 m, bouts encastrés en travers et au gauchissement, moment uniforme": dict(s=("I", 300, 150, 12, 8), L=6000, charge="moment", bouts="gauchissement", guide=2.7e+08),
    "I 300x150, 6 m, semelle du haut tenue au milieu, moment uniforme": dict(s=("I", 300, 150, 12, 8), L=6000, charge="moment", tenus="haut", guide=2.7e+08),
    "I 300x150, 6 m, semelle du bas tenue au milieu, moment uniforme": dict(s=("I", 300, 150, 12, 8), L=6000, charge="moment", tenus="bas", guide=1.1e+08),
    "I dissymétrique, grande semelle comprimée, 6 m, moment uniforme": dict(s=("I", 300, 200, 12, 8, 100, 12), L=6000, charge="moment", guide=1.5e+08),
    "I dissymétrique, petite semelle comprimée, 6 m, moment uniforme": dict(s=("I", 300, 100, 12, 8, 200, 12), L=6000, charge="moment", guide=7e+07),
    "Croix 200x200x10, 2 m, compression": dict(s=("X", 200, 200, 10, 10), L=2000, charge="compression", couple=True, guide=3e6),
    "U 150x100x8, 2 m, compression": dict(s=("U", 150, 100, 8, 8), L=2000, charge="compression", couple=True, guide=9e5),
    "U 160x120x10, 2 m, compression": dict(s=("U", 160, 120, 10, 10), L=2000, charge="compression", couple=True, guide=1.5e6),
    "L 100x100x8, 1 m, compression": dict(s=("L", 100, 100, 8, 8), L=1000, charge="compression", couple=True, guide=7e5),
    "L 150x150x12, 2 m, compression": dict(s=("L", 150, 150, 12, 12), L=2000, charge="compression", couple=True, guide=1.5e6),
    "L 120x80x8, 1,2 m, compression": dict(s=("L", 120, 80, 8, 8), L=1200, charge="compression", couple=True, guide=6e5),
    "I dissymétrique 300x200/100, 3 m, compression": dict(s=("I", 300, 200, 12, 8, 100, 12), L=3000, charge="compression", couple=True, guide=1.1e6),
}


def main(sortie: Path) -> None:
    d = {"logiciel": f"OpenSees {o.version()}, ASDShellQ4 corotationnel, 24 tranches, E = 210 000 MPa, ν = 0,3", "cas": {}}
    for nom, c in CAS.items():
        Y, P = section(*c["s"])
        haut, bas = float(Y[:, 1].max()), float(Y[:, 1].min())
        b = c.get("bouts", "fourche")
        z = {"haut": haut, "bas": bas}
        v = critique(Y, P, c["L"], 24, c["charge"], c["guide"], b, z.get(c.get("zq")), [(c["L"] / 2, z[c["tenus"]])] if "tenus" in c else (), c.get("couple", False))
        d["cas"][nom] = {**c, "critique": v}
        print(nom, v, flush=True)
        sortie.write_text(json.dumps(d, ensure_ascii=False, indent=1), "utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
