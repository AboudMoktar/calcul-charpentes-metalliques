"""Halle à pont roulant calculée par OpenSees, écrite entièrement à part : géométrie, actions de l'EN 1991-3, groupes de charges et balayage des positions ne viennent pas du logiciel.

Trois travées de 6 m, poteaux HEB300 de 8 m encastrés (inertie faible en travers), poutres de roulement HEB300 articulées, 50 kN permanents en tête de chaque poteau, pont de 10 t de 15 m de portée.
- Premier ordre : charges unités sur chaque nœud des rails, tous les 12,5 cm, puis tous les états à toutes les places par addition.
- Second ordre (transformation PDelta) : chaque état à chaque place, tous les 50 cm et à 2 cm des poteaux, sous 1,35 G + 1,35 pont ; part du pont = différence avec 1,35 G seul, divisée par 1,35.

    python outils/validation/pont_opensees.py tests/opensees/PONT.json        (Python où openseespy est installé)

Rejoué par tests/test_ponts.py."""

import itertools
import json
import math
import sys
from pathlib import Path

import numpy as np
import openseespy.opensees as o

E, G = 210e6, 80.769e6  # kN/m²
A, IY, IZ, IT = 149.1e-4, 25170e-8, 8563e-8, 185.0e-8  # HEB300, catalogue du laminoir
L, TRAVEES, H, PORTEE, TOIT = 6.0, 3, 8.0, 15.0, 50.0
EMPATTEMENT, DEBORD = 2.5, 0.5


def etats() -> list[tuple[str, np.ndarray, np.ndarray, np.ndarray]]:
    """(nom, V, T, L) : (file, galet) en kN. EN 1991-3, 2.5 à 2.7 et tableau 2.2, pour deux galets indépendants et fixes par file (IFF), guidage par boudins."""
    Qpont, Qchariot, Qh, e, mu, moteurs, phi5, alpha = 60.0, 10.0, 100.0, 1.0, 0.2, 2, 1.5, 0.010
    phi1, phi2 = (1.1, 0.9), 1.10 + 0.34 * 0.1  # HC2, 0,1 m/s
    Rc = np.array([Qpont / 2 + Qchariot * (PORTEE - e) / PORTEE, Qpont / 2 + Qchariot * e / PORTEE]) / 2  # par galet : près du chariot, loin
    Rh = np.array([Qh * (PORTEE - e) / PORTEE, Qh * e / PORTEE]) / 2
    S = 2 * (Rc + Rh)
    xi1 = S[0] / S.sum()
    xi2 = 1 - xi1
    K = mu * moteurs * Rc[1]
    M = K * (xi1 - 0.5) * PORTEE
    HT1, HT2, HL = phi5 * xi2 * M / EMPATTEMENT, phi5 * xi1 * M / EMPATTEMENT, phi5 * K / 2
    f = min(0.3, 0.3 * (1 - math.exp(-250 * alpha)))
    lam = 0.5 * np.array([1.0, 0.0])  # h = a pour e1 = 0 : seul le premier essieu frotte
    r = []
    for cote in (0, 1):
        pose = (lambda v: np.array([v, v]).T) if cote == 0 else (lambda v: np.array([v[::-1], v[::-1]]).T)
        C, Q = pose(Rc), pose(Rh)
        for nom, V in [*((f"1 φ1={p}", p * C + phi2 * Q) for p in phi1), ("3", C), ("4", C + Q)]:
            for a, b in itertools.product((1, -1), (1, -1)):
                T = np.outer([HT2, HT1] if cote == 0 else [HT1, HT2], [b, -b])
                r.append((f"groupe {nom} chariot {cote + 1} {a} {b}", V, T, np.full((2, 2), a * HL / 2)))
        for s in (1, -1):
            r.append((f"groupe 6 chariot {cote + 1} {s}", C + Q, np.full((2, 2), s * 0.1 * (Qh + Qchariot) / 4), np.zeros((2, 2))))
        parts = np.array([xi1, xi2] if cote == 0 else [xi2, xi1])
        for s, guide, avant in itertools.product((1, -1), (0, 1), (True, False)):
            T = f * S.sum() * np.outer(parts, lam if avant else lam[::-1])
            T[guide, 0 if avant else 1] -= f * 0.5 * S.sum()
            r.append((f"groupe 5 chariot {cote + 1} {s} guide {guide + 1} {avant}", C + Q, s * T, np.zeros((2, 2))))
    return r


def monter(x: list[float], transf: str, sous: int):
    """x : abscisses des nœuds des rails, poteaux compris. Rend le nœud de chaque place, par file, et les éléments des rails et des poteaux."""
    o.wipe()
    o.model("basic", "-ndm", 3, "-ndf", 6)
    o.timeSeries("Linear", 1)
    o.geomTransf(transf, 1, -1.0, 0.0, 0.0)  # poteaux : z local vers -X, inertie forte pour les efforts en long
    o.geomTransf(transf, 2, 0.0, 0.0, 1.0)
    o.uniaxialMaterial("Elastic", 1, 1e8)
    o.uniaxialMaterial("Elastic", 2, 1e-4)
    n, e, noeud, rails, pieds, tetes = 0, 0, {}, [], [], []
    for f, y in ((0, 0.0), (1, PORTEE)):
        tete = {}
        for k in range(TRAVEES + 1):
            fil = []
            for q in range(sous + 1):
                n += 1
                o.node(n, k * L, y, H * q / sous)
                fil.append(n)
            o.fix(fil[0], 1, 1, 1, 1, 1, 1)
            for a, b in itertools.pairwise(fil):
                e += 1
                o.element("elasticBeamColumn", e, a, b, A, E, G, IT, IY, IZ, 1)
            tete[k] = fil[-1]
            pieds.append(fil[0]), tetes.append(fil[-1])
            noeud[f, round(k * L, 4)] = fil[-1]
        for k in range(TRAVEES):
            dedans = [z for z in x if k * L + 1e-6 < z < (k + 1) * L - 1e-6]
            fil = []
            for z in [k * L, *dedans, (k + 1) * L]:
                n += 1
                o.node(n, z, y, H)
                fil.append(n)
                if z in dedans:
                    noeud[f, round(z, 4)] = n
            for a, b in ((tete[k], fil[0]), (tete[k + 1], fil[-1])):  # articulation : torsion et translations tenues, rotations My et Mz libres
                e += 1
                o.element("zeroLength", e, a, b, "-mat", 1, 1, 1, 1, 2, 2, "-dir", 1, 2, 3, 4, 5, 6)
            els = []
            for a, b in itertools.pairwise(fil):
                e += 1
                o.element("elasticBeamColumn", e, a, b, A, E, G, IT, IY, IZ, 2)
                els.append(e)
            rails.append(els)
    return noeud, rails, pieds, tetes


def calculer(charges: dict[int, np.ndarray], transf: str) -> None:
    for p in o.getPatterns() or []:
        o.remove("loadPattern", p)
    o.reset(), o.wipeAnalysis()
    o.pattern("Plain", 1, 1)
    for n, v in charges.items():
        o.load(n, *map(float, v), 0.0, 0.0, 0.0)
    pas = 1 if transf == "Linear" else 4
    o.constraints("Plain"), o.numberer("RCM"), o.system("UmfPack"), o.test("NormUnbalance", 1e-5, 50)
    o.algorithm("Linear" if pas == 1 else "Newton"), o.integrator("LoadControl", 1.0 / pas), o.analysis("Static")
    if o.analyze(pas) != 0:
        raise SystemExit("OpenSees ne trouve pas d'équilibre.")
    o.reactions()


def lire(rails, pieds) -> np.ndarray:
    """Réactions des pieds (Fz, Mx, My), puis My et Mz aux nœuds des rails."""
    R = np.array([o.nodeReaction(n) for n in pieds])[:, [2, 3, 4]].T.ravel()
    F = [[o.eleResponse(e, "localForce") for e in els] for els in rails]
    return np.concatenate([R, *[[-f[0][4], *(x[10] for x in f)] for f in F], *[[-f[0][5], *(x[11] for x in f)] for f in F]])


def main(sortie: Path) -> None:
    zs, fin = etats(), TRAVEES * L - DEBORD - EMPATTEMENT
    d = {"logiciel": f"OpenSees {o.version()}", "etats": [[n, *(np.round(x, 6).tolist() for x in y)] for n, *y in zs]}
    # premier ordre
    x = np.round(np.arange(0, TRAVEES * L + 1e-9, 0.125), 4).tolist()
    noeud, rails, pieds, _ = monter(x, "Linear", 1)
    dirs = np.array([[0, 0, -1.0], [0, 1.0, 0], [1.0, 0, 0]])
    I = {}
    for (f, z), n in noeud.items():
        for k in range(3):
            calculer({n: dirs[k]}, "Linear")
            I[f, z, k] = lire(rails, pieds)
    haut, bas = None, None
    for _, V, T, Lg in zs:
        for s in np.arange(DEBORD, fin + 1e-9, 0.125):
            r = sum(q * I[f, round(float(s + g * EMPATTEMENT), 4), k] for f, g in itertools.product((0, 1), (0, 1)) for k, q in enumerate((V[f, g], T[f, g], Lg[f, g])) if q)
            haut, bas = (r, r) if haut is None else (np.maximum(haut, r), np.minimum(bas, r))
    d["premier"] = resumer(haut, bas, [len(y) + 1 for y in rails])
    # second ordre
    S = sorted({*np.round(np.arange(DEBORD, fin + 1e-9, 0.5), 4).tolist(), *(round(k * L + e - g * EMPATTEMENT, 4) for k in (1, 2) for g in (0, 1) for e in (0.02, -0.02))})
    noeud, rails, pieds, tetes = monter(sorted({round(s + g * EMPATTEMENT, 4) for s in S for g in (0, 1)}), "PDelta", 4)
    toit = {n: np.array([0, 0, -1.35 * TOIT]) for n in tetes}
    calculer(toit, "PDelta")
    r0 = lire(rails, pieds)
    haut = bas = None
    for _, V, T, Lg in zs:
        for s in S:
            c = {n: v.copy() for n, v in toit.items()}
            for f, g in itertools.product((0, 1), (0, 1)):
                n = noeud[f, round(s + g * EMPATTEMENT, 4)]
                c[n] = c.get(n, 0) + 1.35 * (V[f, g] * dirs[0] + T[f, g] * dirs[1] + Lg[f, g] * dirs[2])
            calculer(c, "PDelta")
            r = (lire(rails, pieds) - r0) / 1.35
            haut, bas = (r, r) if haut is None else (np.maximum(haut, r), np.minimum(bas, r))
    d["second"] = resumer(haut, bas, [len(y) + 1 for y in rails])
    d["calculs"] = {"premier": len(I), "second": len(zs) * len(S)}
    sortie.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")), "utf-8")
    print({k: v for k, v in d.items() if k != "etats"})


def resumer(haut, bas, rails: list[int]) -> dict:
    n = 2 * (TRAVEES + 1)
    r = {k: np.round([bas[i * n:(i + 1) * n], haut[i * n:(i + 1) * n]], 4).tolist() for i, k in enumerate(("pied Rz", "pied Mx", "pied My"))}
    i = 3 * n
    for nom in ("rail My", "rail Mz"):
        r[nom] = []
        for k in rails:
            r[nom].append([round(float(bas[i:i + k].min()), 4), round(float(haut[i:i + k].max()), 4)])
            i += k
    return r


if __name__ == "__main__":
    main(Path(sys.argv[1]))
