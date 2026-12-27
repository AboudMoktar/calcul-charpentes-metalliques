"""Ossature entière calculée par OpenSees (openseespy 3.8, à installer à part ; le logiciel n'en dépend pas), au premier ordre, au second ordre, et modes propres.

Le logiciel exporte ses nœuds, barres, liaisons, charges et propriétés ; OpenSees refait la résolution avec ses propres éléments (elasticBeamColumn). Au second ordre, deux transformations :
- PDelta, chaque tronçon redécoupé en 4 : mêmes phénomènes que le logiciel, c'est-à-dire l'effet des efforts normaux sur la structure et sur chaque barre ;
- Corotational : grands déplacements, et couplage de la flexion avec la torsion, que le logiciel ne traite pas (le déversement y est vérifié à part, par l'EN 1993-1-1, 6.3.2). L'écart mesure cette limite.
Ce n'est donc une contre-épreuve que de la résolution, pas de la modélisation, des charges ni des normes.

    python outils/validation/ossature_opensees.py exporter <EXEMPLE.modele.json.gz> <sortie.npz>      (Python du logiciel)
    python outils/validation/ossature_opensees.py comparer <sortie.npz>                               (Python où openseespy est installé)
    python outils/validation/ossature_opensees.py enregistrer <sortie.npz> <reference.json>           (idem : résultats d'OpenSees seuls, rejoués par tests/test_audit_0_15_1.py)"""

import sys
from pathlib import Path

import numpy as np

AMPLI = 3.0  # αcr visé au second ordre, par un multiplicateur commun des charges : les effets y valent environ 50 %, bien plus que dans le projet
RAIDE = 1e8  # kN/m et kN.m/rad, liaisons rigides ; le logiciel a des bras exactement rigides
MOU = 1e-5  # kN.m/rad, liaisons libres ; le logiciel les a exactement libres


def exporter(modele: Path, sortie: Path | None) -> dict:
    import gzip
    import json

    sys.path.insert(0, str(Path(__file__).parents[2] / "src"))
    from charpente.sections import bibliotheque as bib
    from charpente.structure import nonlineaire as nl
    from charpente.structure.analytique import construire
    from charpente.structure.modele import ModeleStructure

    P = {x["cle"]: x["caracteristiques"] for x in bib.lignes()}
    M = {(x.get("cle") or x["designation"].replace(" ", "")): x["caracteristiques"] for x in bib.lignes_aciers()}
    m = ModeleStructure.model_validate(json.loads(gzip.decompress(modele.read_bytes()))["modele"])
    a = construire(m, P, M, nl.DIVISIONS)
    souples = {b.id for b in m.barres if b.traction_seule}
    F = {c.id: np.array([c.facteurs.get(x, 0.0) for x in a.cas]) for c in m.combinaisons if c.type == "ELU"}
    etats = nl.premier_ordre(a, F, souples)
    critique = nl.ChargeCritique(a, souples)
    comp = {i: float((np.maximum(0, (e.extremites[:, 0] - e.extremites[:, 6]) / 2) * a.longueur).sum()) for i, e in etats.items()}
    vent = {i: float(np.abs(e.reactions[:, :2]).sum()) for i, e in etats.items()}
    choix = list(dict.fromkeys([max(comp, key=comp.get), max(vent, key=vent.get), min(comp, key=comp.get)]))
    d = {}
    for n, i in enumerate(choix):
        N = (etats[i].extremites[:, 6] - etats[i].extremites[:, 0]) / 2
        alpha = float(critique(N)[0][0])
        for ordre in (1, 2):
            k = 1.0 if ordre == 1 else max(1.0, alpha / AMPLI) if np.isfinite(alpha) else 1.0
            e = etats[i] if ordre == 1 else nl.combinaison(a, F[i] * k, True, souples)
            un = nl.premier_ordre(a, {i: F[i] * k}, souples)[i]
            c = f"c{len([x for x in d if x.endswith('_nom')])}"
            r = nl._restreindre(a, F[i] * k)
            d |= {f"{c}_nom": f"{i}, ordre {ordre}, charges x {k:.2f}, alpha_cr {alpha:.2f}", f"{c}_ordre": ordre, f"{c}_f": r.f_noeuds[0], f"{c}_q": e.q, f"{c}_u": e.deplacements, f"{c}_r": e.reactions, f"{c}_ext": e.extremites,
                  f"{c}_u1": un.deplacements, f"{c}_ext1": un.extremites, f"{c}_lache": np.array([b in set(e.inactives) for b in a.barre_du_troncon])}
    masses = np.array([1.0 if x == "G" else 0.0 for x in a.cas])
    propre = sum(1.0 for c in m.cas if c.poids_propre and c.id == "G")
    freq, _, part = nl.modes_propres(a, masses, 6, m.gravite, propre)
    z = dict(noeuds=a.noeuds, connexion=a.connexion, rotation=a.rotation, prop=a.proprietes, relache=a.relache, bloque=a.bloque, excentre=a.excentre, raideur=a.raideur if a.raideur is not None else np.zeros(a.relache.shape),
                        ressorts=a.ressorts if a.ressorts is not None else np.zeros(a.bloque.shape), masse=nl.masses_nodales(a, masses, m.gravite, propre), freq=freq, part=part, **d)
    if sortie is None:
        return z
    np.savez_compressed(sortie, **z)
    print(modele.name, len(a.noeuds), "noeuds", len(a.longueur), "troncons", *(d[x] for x in d if x.endswith("_nom")), sep=" | ")
    return z


def monter(o, z, lache, transf: str, sous: int = 1):
    """Barre entre deux nœuds ; liaison libre, semi-rigide ou décalée : nœud intermédiaire, élément de longueur nulle, bras très raide. sous : éléments par tronçon. Rend, par tronçon, ses éléments."""
    o.wipe()
    o.model("basic", "-ndm", 3, "-ndf", 6)
    X = z["noeuds"]
    for i, x in enumerate(X):
        o.node(i + 1, *map(float, x))
        o.fix(i + 1, *(int(b) for b in z["bloque"][i]))
    suite, et, mat = len(X), [0], {}

    def materiau(k):
        if k not in mat:
            mat[k] = len(mat) + 1
            o.uniaxialMaterial("Elastic", mat[k], float(k))
        return mat[k]

    def element(*a):
        et[0] += 1
        o.element(a[0], et[0], *a[1:])
        return et[0]

    tr, elements = 0, []
    for t, (i, j) in enumerate(z["connexion"]):
        R, p = z["rotation"][t], z["prop"][t]
        bouts = []
        for cote, n in ((0, i), (1, j)):
            s, rel, ex = z["raideur"][t, 6 * cote: 6 * cote + 6], z["relache"][t, 6 * cote: 6 * cote + 6], z["excentre"][t]
            k = int(n) + 1
            x = X[n] + ex
            if np.abs(ex).max() > 1e-9:
                suite += 1
                o.node(suite, *map(float, x))
                tr2 = tr = tr + 1
                u = ex / np.linalg.norm(ex)
                v = np.eye(3)[int(np.argmin(np.abs(u)))]
                o.geomTransf("Linear", tr2, *map(float, v))
                element("elasticBeamColumn", k, suite, 1.0, RAIDE, RAIDE, 1.0, 1.0, 1.0, tr2)
                k = suite
            if rel.any() or (s > 0).any():
                suite += 1
                o.node(suite, *map(float, x))
                element("zeroLength", k, suite, "-mat", *(materiau(MOU if rel[q] else s[q] if s[q] > 0 else RAIDE) for q in range(6)), "-dir", 1, 2, 3, 4, 5, 6, "-orient", *map(float, R[0]), *map(float, R[1]))
                k = suite
            bouts.append(k)
        tb = tr = tr + 1
        o.geomTransf(transf, tb, *map(float, R[2]))
        ea = p[0] * (1e-7 if lache is not None and lache[t] else 1.0)
        fil = [bouts[0]]
        for k in range(1, sous):
            suite += 1
            o.node(suite, *map(float, X[i] + z["excentre"][t] + (X[j] - X[i]) * k / sous))
            fil.append(suite)
        fil.append(bouts[1])
        elements.append([element("elasticBeamColumn", g, h, 1.0, float(ea), float(p[3]), 1.0, float(p[1] / ea), float(p[2] / ea), tb) for g, h in zip(fil, fil[1:], strict=False)])
    return elements


def resoudre(o, z, c: str, transf: str, sous: int):
    """(déplacements, réactions, efforts aux bouts des tronçons), ou None si OpenSees ne trouve pas d'équilibre."""
    n, els, q = len(z["noeuds"]), monter(o, z, z[f"{c}_lache"], transf, sous), z[f"{c}_q"]
    o.timeSeries("Linear", 1)
    o.pattern("Plain", 1, 1)
    for i, v in enumerate(z[f"{c}_f"]):
        if np.abs(v).max() > 0:
            o.load(i + 1, *map(float, v))
    for t, es in enumerate(els):
        for k, e in enumerate(es):  # charge linéaire : sa moyenne sur chaque élément
            w = q[t, :, 0] + (q[t, :, 1] - q[t, :, 0]) * (k + 0.5) / sous
            if np.abs(w).max() > 0:
                o.eleLoad("-ele", e, "-type", "-beamUniform", float(w[1]), float(w[2]), float(w[0]))
    pas = 1 if transf == "Linear" else 10
    o.constraints("Plain")
    o.numberer("RCM")
    o.system("UmfPack")
    o.test("NormUnbalance", 1e-5, 50)
    o.algorithm("Linear" if pas == 1 else "Newton")
    o.integrator("LoadControl", 1.0 / pas)
    o.analysis("Static")
    if o.analyze(pas) != 0:
        return None
    o.reactions()
    bouts = [(o.eleResponse(es[0], "localForce"), o.eleResponse(es[-1], "localForce")) for es in els]
    return np.array([o.nodeDisp(i + 1) for i in range(n)]), np.array([o.nodeReaction(i + 1) for i in range(n)]) * z["bloque"], np.array([[*x[:6], *y[6:]] for x, y in bouts])


def comparer(f: Path) -> list[dict]:
    import openseespy.opensees as o

    z, sorties = dict(np.load(f)), []
    ref = lambda x: float(np.abs(x).max())  # noqa: E731
    N, Mo = [0, 6], [4, 5, 10, 11]
    for c in (x[:-4] for x in z if x.endswith("_nom")):
        for transf, sous in ((("Linear", 4),) if int(z[f"{c}_ordre"]) == 1 else (("PDelta", 4), ("Corotational", 1))):
            s = {"cas": str(z[f"{c}_nom"]), "OpenSees": transf}
            sorties.append(s)
            r = resoudre(o, z, c, transf, sous)
            if r is None:
                s["resultat"] = "OpenSees ne trouve pas d'équilibre"
                continue
            u, R, fl = r
            b, ext, U = z["bloque"].any(1), z[f"{c}_ext"], z[f"{c}_u"]
            s |= {"deplacement max mm": 1e3 * ref(u[:, :3]), "ecart deplacement %": 100 * ref(U[:, :3] - u[:, :3]) / ref(u[:, :3]), "reaction max kN": ref(R[b, :3]), "ecart reaction %": 100 * ref((z[f"{c}_r"] * z["bloque"] - R)[b, :3]) / ref(R[b, :3]),
                  "N max kN": ref(fl[:, N]), "ecart N %": 100 * ref(ext[:, N] - fl[:, N]) / ref(fl[:, N]), "M max kN.m": ref(fl[:, Mo]), "ecart M %": 100 * ref(ext[:, Mo] - fl[:, Mo]) / ref(fl[:, Mo])}
            if transf != "Linear":  # ce que donnerait le premier ordre seul : la comparaison n'a de sens que si cet écart est bien plus grand
                s |= {"premier ordre seul, ecart deplacement %": 100 * ref(z[f"{c}_u1"][:, :3] - u[:, :3]) / ref(u[:, :3]), "premier ordre seul, ecart M %": 100 * ref(z[f"{c}_ext1"][:, Mo] - fl[:, Mo]) / ref(fl[:, Mo])}
    monter(o, z, None, "Linear")
    for i, x in enumerate(z["masse"]):
        o.mass(i + 1, *[float(x)] * 3, 0.0, 0.0, 0.0)
    w = np.array(o.eigen("-genBandArpack", 6))
    fr = np.sqrt(w) / 2 / np.pi
    sorties.append({"cas": "modes propres, masses du poids permanent", "Hz logiciel": np.round(z["freq"], 4).tolist(), "Hz OpenSees": np.round(fr, 4).tolist(), "ecart max %": float(100 * np.abs(z["freq"] / fr - 1).max())})
    return sorties


def enregistrer(f: Path, sortie: Path) -> None:
    """Déplacements (mm), réactions (kN, kN.m) et N, My, Mz extrêmes des tronçons, tels qu'OpenSees les rend au second ordre (PDelta), et ses fréquences."""
    import json

    import openseespy.opensees as o

    z, d = dict(np.load(f)), {}
    for c in (x[:-4] for x in z if x.endswith("_nom") and int(z[f"{x[:-4]}_ordre"]) == 2):
        u, R, fl = resoudre(o, z, c, "PDelta", 4)
        b = np.nonzero(z["bloque"].any(1))[0]
        d[str(z[f"{c}_nom"])] = {"u_mm": np.round(1e3 * u[:, :3], 4).tolist(), "appuis": b.tolist(), "reactions": np.round(R[b], 4).tolist(), "N": np.round(fl[:, 6], 4).tolist(), "My": np.round(fl[:, [4, 10]], 4).tolist(), "Mz": np.round(fl[:, [5, 11]], 4).tolist()}
    monter(o, z, None, "Linear")
    for i, x in enumerate(z["masse"]):
        o.mass(i + 1, *[float(x)] * 3, 0.0, 0.0, 0.0)
    d["Hz"] = np.round(np.sqrt(np.array(o.eigen("-genBandArpack", 6))) / 2 / np.pi, 5).tolist()
    sortie.write_text(json.dumps({"logiciel": f"OpenSees {o.version()}, transformation PDelta, 4 éléments par tronçon", **d}, separators=(",", ":")), "utf-8")


if __name__ == "__main__":
    if sys.argv[1] == "exporter":
        exporter(Path(sys.argv[2]), Path(sys.argv[3]))
    elif sys.argv[1] == "enregistrer":
        enregistrer(Path(sys.argv[2]), Path(sys.argv[3]))
    else:
        for s in comparer(Path(sys.argv[2])):
            print({k: float(f"{v:.4g}") if isinstance(v, float) else v for k, v in s.items()})
