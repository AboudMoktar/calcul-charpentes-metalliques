"""Les cinq ossatures où l'Ncr retenu dépasse la valeur exacte alors que les points sont dits fixes : αcr par OpenSees, puis le risque de conclure à tort.

Sur 957 ossatures tirées au hasard à points dits fixes (outils/validation/points_tenus.py, graines 2, 7, 11, 12, 13, 21, 22, 23), cinq dépassent l'αcr exact de plus de 1 %. Pour chacune :
1. αcr par OpenSees : poutres corotationnelles, six éléments par barre, multiplicateur où la plus petite valeur propre de la rigidité tangente change de signe ;
2. charges multipliées jusqu'à ce que le logiciel refuse une barre : à la dernière étape admise, taux de flambement recalculé avec l'αcr d'OpenSees. Au-dessus de 1, le logiciel accepterait à tort.

    python outils/validation/depassements_points_fixes.py exporter > ossatures.json
    <python avec openseespy> outils/validation/depassements_points_fixes.py opensees ossatures.json     écrit les αcr
    python outils/validation/depassements_points_fixes.py                                compare
"""

import gzip
import json
import sys
from pathlib import Path

import numpy as np

ICI = Path(__file__).parent
CAS = ICI / "depassements_points_fixes.json.gz"  # les cinq modèles, tels que tirés
REF = ICI.parents[1] / "tests" / "reference_opensees_points_fixes.json"


def opensees(z: dict, n: int = 6) -> float:
    """z : noeuds, barres (i, j, EA, EIy, EIz, GIt, z local, relâchements), appuis, charges verticales."""
    import openseespy.opensees as o
    from stabilite_batiments import negatives

    def seuil(lam: float) -> float:
        o.wipe()
        o.model("basic", "-ndm", 3, "-ndf", 6)
        X = np.array(z["noeuds"])
        for k, x in enumerate(X):
            o.node(k + 1, *map(float, x))
        t, e = len(X) + 1, 1
        for i, j, EA, EIy, EIz, GI, v, li, lj, tirant in z["barres"]:
            if tirant:  # croix détendue : demi-raideur de chaque diagonale, soit une seule diagonale tendue quand l'ossature penche
                o.uniaxialMaterial("Elastic", 900000 + e, 1.0)
                o.element("corotTruss", 900000 + e, i + 1, j + 1, EA / 2, 900000 + e)
                e += 1
                continue
            o.geomTransf("Corotational", e, *v)
            tr, d = e, X[j] - X[i]
            x_, y_ = d / np.linalg.norm(d), np.cross(v, d / np.linalg.norm(d))
            bouts = [i + 1]
            for s in range(1, n):
                o.node(t, *map(float, X[i] + d * s / n))
                bouts.append(t)
                t += 1
            bouts.append(j + 1)
            for q, lache in ((0, li), (-1, lj)):
                if lache:  # articulation : nœud double, rotations My et Mz libres
                    a = bouts[q]
                    o.node(t, *o.nodeCoord(a))
                    o.uniaxialMaterial("Elastic", t, 1e9)
                    o.element("zeroLength", 10**6 + t, a, t, "-mat", t, t, t, t, "-dir", 1, 2, 3, 4, "-orient", *map(float, x_), *map(float, y_))
                    bouts[q] = t
                    t += 1
            for a, b in zip(bouts, bouts[1:], strict=False):
                o.element("elasticBeamColumn", 1000 * tr + bouts.index(b), a, b, EA, 1.0, 1.0, GI, EIy, EIz, tr)
            e += 1
        for k, b in z["appuis"]:
            o.fix(k + 1, *b)
        o.timeSeries("Linear", 1)
        o.pattern("Plain", 1, 1)
        for k, F in z["charges"]:
            o.load(k + 1, 0, 0, F * lam, 0, 0, 0)
        o.constraints("Plain"), o.numberer("RCM"), o.system("UmfPack"), o.test("NormDispIncr", 1e-9, 30), o.algorithm("Newton"), o.integrator("LoadControl", 0.1), o.analysis("Static", "-noWarnings")
        if o.analyze(10):
            return -1.0
        return -1.0 if negatives(o) else 1.0

    bas, haut = 0.0, 1.0
    while seuil(haut) > 0:
        bas, haut = haut, haut * 1.5
    while haut - bas > 2e-3 * haut:
        m = (bas + haut) / 2
        bas, haut = (m, haut) if seuil(m) > 0 else (bas, m)
    return (bas + haut) / 2


def _modeles() -> dict:
    return json.loads(gzip.decompress(CAS.read_bytes()))


def exporter() -> dict:
    sys.path[:0] = [str(ICI.parents[1] / d) for d in ("src", "tests")]
    from points_tenus import CAT, M

    from charpente.structure.analytique import construire
    from charpente.structure.modele import ModeleStructure

    r = {}
    for nom, d in _modeles().items():
        m = ModeleStructure.model_validate(d)
        a = construire(m, CAT, M, 1)
        par = {b.id: b for b in m.barres}
        r[nom] = {"noeuds": a.noeuds.tolist(), "appuis": [[k, [int(x) for x in b]] for k, b in enumerate(a.bloque) if b.any()], "charges": [[a.noeud_du_point[c.point], c.fz] for c in m.charges_points],
                  "barres": [[int(i), int(j), *map(float, p[:4]), R[2].tolist(), bool(par[b].relache_i), bool(par[b].relache_j), par[b].traction_seule] for (i, j), p, R, b in zip(a.connexion, a.proprietes, a.rotation, a.barre_du_troncon, strict=True)]}
    return r


def risque(m, acr: float) -> dict:
    """Charges multipliées par pas de 2 % jusqu'au premier refus ; à la dernière étape admise, taux de flambement avec l'αcr d'OpenSees."""
    import math

    from points_tenus import CAT, M

    from charpente.structure.resultats import analyser
    from charpente.structure.verification import verifier_modele

    def etape(k):
        x = m.model_copy(deep=True)
        for c in x.charges_points:
            c.fx, c.fy, c.fz = c.fx * k, c.fy * k, c.fz * k
        r = analyser(x, CAT, M)
        return verifier_modele(x, r, CAT, M)

    def taux(v, k):
        pire = (0.0, 0.0, "")
        for b, x in v.items():
            for c in x.controles:
                if c.code in ("flambement_y", "flambement_z") and c.taux and f"Ncr,{c.code[-1]}" in c.valeurs:
                    q, a = c.valeurs, c.code[-1]
                    N, Ncr, chi, l0 = (float(q[z][0]) for z in ("NEd", f"Ncr,{a}", f"χ{a}", f"λ{a}"))
                    Npl, phi = Ncr * l0**2, (1 / chi + chi * l0**2) / 2  # φ tiré de χ, puis le facteur d'imperfection tiré de φ
                    imp = (2 * phi - 1 - l0**2) / (l0 - 0.2) if l0 > 0.2 else 0.49
                    lam = math.sqrt(Npl / min(acr / k * N, Ncr))
                    phi = (1 + imp * (max(lam, 0.2) - 0.2) + lam**2) / 2
                    vrai = N / (min(1.0, 1 / (phi + math.sqrt(phi**2 - lam**2))) * Npl)
                    pire = max(pire, (vrai, float(c.taux), b))
        return pire

    k, v = 1.0, etape(1.0)
    depart = (taux(v, 1.0), max(float(x.taux or 0) for x in v.values()), {x.etat for x in v.values()})
    while True:
        w = etape(k * 1.02)
        if any(x.etat != "Contrôles satisfaits" for x in w.values()):
            return {"depart": depart, "k": k, "admis": (taux(v, k), max(float(x.taux or 0) for x in v.values())), "ensuite": sorted({x.etat for x in w.values()})}
        k, v = k * 1.02, w


if __name__ == "__main__":
    if sys.argv[1:2] == ["opensees"]:
        z = json.loads(Path(sys.argv[2]).read_text("utf-8"))
        r = {nom: round(opensees(x), 4) for nom, x in z.items()}
        REF.write_text(json.dumps(r, indent=1, ensure_ascii=False) + "\n", "utf-8")
        print(r)
    elif sys.argv[1:] == ["exporter"]:
        sys.argv = sys.argv[:1]
        print(json.dumps(exporter()))
    else:
        sys.argv = sys.argv[:1]
        sys.path[:0] = [str(ICI.parents[1] / d) for d in ("src", "tests")]
        from points_tenus import etude

        from charpente.structure.modele import ModeleStructure

        ref = json.loads(REF.read_text("utf-8"))
        for nom, d in _modeles().items():
            m = ModeleStructure.model_validate(d)
            a, al, _ = etude(m)
            x = risque(ModeleStructure.model_validate(d), ref[nom])
            print(f"{nom} : αcr {a:.3f}, OpenSees {ref[nom]:.3f} ; Ncr/N retenu {al[0][0]:.3f} ({al[0][1]}), rapport {al[0][0] / ref[nom]:.3f}")
            print(f"    aux charges tirées : taux de flambement {x['depart'][0][1]:.3f}, avec l'αcr d'OpenSees {x['depart'][0][0]:.3f} ; taux le plus fort {x['depart'][1]:.3f}, {x['depart'][2]}")
            print(f"    dernières charges admises, × {x['k']:.2f} : taux de flambement {x['admis'][0][1]:.3f} ({x['admis'][0][2]}), avec OpenSees {x['admis'][0][0]:.3f} ; taux le plus fort {x['admis'][1]:.3f} ; ensuite {x['ensuite']}")
