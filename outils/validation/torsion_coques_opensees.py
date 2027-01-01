"""Barres ouvertes fléchies et tordues, calculées par un maillage de coques OpenSees : aucune théorie de barre, donc ni centre de cisaillement, ni bimoment, ni Iw supposés d'avance. Le logiciel n'en dépend pas.

Petits déplacements. Aux bouts, toute la section est tenue dans son plan et libre de gauchir (« fourche ») ; « gauchissement » : elle y garde de plus la même avancée partout (encastrement).
Relevés : rotation au milieu (écart de déplacement en travers entre le haut et le bas de l'âme), et contrainte longitudinale E·du/dx aux bords des semelles, dans la tranche du milieu.

    python outils/validation/torsion_coques_opensees.py tests/reference_opensees_torsion.json        (Python où openseespy est installé)

Rejoué par tests/test_torsion.py."""

import itertools
import json
import sys
from pathlib import Path

import numpy as np
import openseespy.opensees as o

E, NU = 210000.0, 0.3  # N, mm


def section(forme, h, b, tf, tw, b2=0, tf2=0, n=8, m=12):
    """(nœuds y z, parois (i, j, épaisseur), repères). Ligne moyenne ; l'âme est en y = 0, l'axe bas à z = tf2/2. U : semelles vers y > 0, largeur b hors tout."""
    b2, tf2 = b2 or b, tf2 or tf
    zs, zi = h - tf / 2, tf2 / 2
    Y, P = [(0.0, zi + (zs - zi) * k / m) for k in range(m + 1)], [(k, k + 1, tw) for k in range(m)]
    rep = {"haut": m, "bas": 0}
    for nom, z0, bb, t in (("h", m, b, tf), ("b", 0, b2, tf2)):
        for s in (1,) if forme == "U" else (1, -1):
            L, a = (bb - tw / 2 if forme == "U" else bb / 2), z0
            for q in range(1, n + 1):
                Y.append((s * L * q / n, Y[z0][1])), P.append((a, len(Y) - 1, t))
                a = len(Y) - 1
            rep[nom + ("+" if s > 0 else "-")] = a
    return np.array(Y), P, rep


def calculer(c: dict, ne: int = 80) -> dict:
    Y, P, rep = section(*c["s"])
    L, ny = float(c["L"]), len(Y)
    o.wipe(), o.model("basic", "-ndm", 3, "-ndf", 6)
    for k in range(ne + 1):
        for i, (y, z) in enumerate(Y):
            o.node(k * ny + i + 1, L * k / ne, float(y), float(z))
    ts = sorted({t for *_, t in P})
    for k, t in enumerate(ts, 1):
        o.section("ElasticMembranePlateSection", k, E, NU, t, 0.0)
    for e, (k, (i, j, t)) in enumerate(itertools.product(range(ne), P), 1):
        o.element("ASDShellQ4", e, k * ny + i + 1, (k + 1) * ny + i + 1, (k + 1) * ny + j + 1, k * ny + j + 1, ts.index(t) + 1)
    for k, bout in ((0, c["bouts"][0]), (ne, c["bouts"][1])):
        for i in range(ny):
            if bout != "libre":
                o.fix(k * ny + i + 1, int(bout == "encastre"), 1, 1, 0, int(bout == "encastre"), int(bout == "encastre"))
    if "encastre" not in c["bouts"]:
        o.fix(ne // 2 * ny + rep["haut"] // 2 + 1, 1, 0, 0, 0, 0, 0)  # glissement d'ensemble
    o.timeSeries("Linear", 1), o.pattern("Plain", 1, 1)
    for k in range(ne + 1):
        part = L / ne * (0.5 if k in (0, ne) else 1.0)
        for ou, fy, fz in c.get("repartie", ()):  # N/mm sur la ligne d'un nœud
            o.load(k * ny + rep[ou] + 1, 0, fy * part, fz * part, 0, 0, 0)
    for x, ou, fy, fz in c.get("ponctuelle", ()):
        o.load(round(x / L * ne) * ny + rep[ou] + 1, 0, fy, fz, 0, 0, 0)
    o.constraints("Plain"), o.numberer("RCM"), o.system("UmfPack"), o.test("NormDispIncr", 1e-9, 10), o.algorithm("Linear"), o.integrator("LoadControl", 1.0), o.analysis("Static")
    assert o.analyze(1) == 0
    d = lambda k, r, i: o.nodeDisp(k * ny + rep[r] + 1, i)  # noqa: E731
    hm = Y[rep["haut"]][1] - Y[rep["bas"]][1]
    q = round(c.get("releve", 0.5) * ne)
    sig = {r: E * (d(q + 1, r, 1) - d(q - 1, r, 1)) / (2 * L / ne) for r in rep if r not in ("haut", "bas")}
    return {"phi": [-(d(k, "haut", 2) - d(k, "bas", 2)) / hm for k in (q, ne)], "sigma": sig}


U, I, D = ("U", 200, 75, 11, 8), ("I", 300, 150, 12, 8), ("I", 400, 250, 16, 10, 120, 12)
CAS = {
    "U 200x75, 3 m, charge répartie dans le plan de l'âme": dict(s=U, L=3000, bouts=["fourche"] * 2, repartie=[["haut", 0, -8.0]]),
    "U 200x75, 6 m, charge répartie dans le plan de l'âme": dict(s=U, L=6000, bouts=["fourche"] * 2, repartie=[["haut", 0, -3.0]]),
    "U 200x75, 2 m, console, charge au bout dans le plan de l'âme": dict(s=U, L=2000, bouts=["encastre", "libre"], ponctuelle=[[2000, "haut", 0, -4000.0]], releve=0.1),
    "U 200x75, 4 m, console, charge au bout dans le plan de l'âme": dict(s=U, L=4000, bouts=["encastre", "libre"], ponctuelle=[[4000, "haut", 0, -1000.0]], releve=0.1),
    "I 300x150, 5 m, charge répartie au bord de la semelle du haut": dict(s=I, L=5000, bouts=["fourche"] * 2, repartie=[["h+", 0, -6.0]]),
    "I 300x150, 5 m, charge horizontale au tiers, semelle du haut": dict(s=I, L=4800, bouts=["fourche"] * 2, ponctuelle=[[1800, "haut", 9000.0, 0]], releve=0.375),
    "I dissymétrique 400, 6 m, charge horizontale répartie sur la semelle du haut": dict(s=D, L=6000, bouts=["fourche"] * 2, repartie=[["haut", 4.0, 0]]),
}


def main(sortie: Path) -> None:
    d = {"logiciel": f"OpenSees {o.version()}, ASDShellQ4, petits déplacements, 80 tranches, E = 210 000 MPa, ν = 0,3", "cas": {}}
    for nom, c in CAS.items():
        d["cas"][nom] = {**c, **calculer(c)}
        print(nom, d["cas"][nom]["phi"], {k: round(v, 2) for k, v in d["cas"][nom]["sigma"].items()}, flush=True)
    sortie.write_text(json.dumps(d, ensure_ascii=False, indent=1), "utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
