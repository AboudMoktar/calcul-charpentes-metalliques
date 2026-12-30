"""Hangar entier en grands déplacements : le logiciel d'un côté, OpenSees (transformation corotationnelle) de l'autre, même découpage.

Barres décalées, abouts articulés et coulissants, croix détendues compris. Contre-épreuve de la résolution seule : les nœuds, les charges et les propriétés viennent du logiciel.

    python hangar_grands_deplacements.py exporter <EXEMPLE.modele.json.gz> <sortie.npz>      (Python du logiciel)
    python hangar_grands_deplacements.py comparer <sortie.npz>                               (Python où openseespy est installé)
    python hangar_grands_deplacements.py enregistrer <sortie.npz> <reference.json>           (idem : résultats d'OpenSees seuls)"""

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
import ossature_opensees as oo  # noqa: E402

DIVISIONS = 8


def poids_aux_noeuds(a, barres: set[str]) -> None:
    """Pose aux deux bouts des tirants la charge qu'ils portent. L'élément d'OpenSees néglige la tension que leur flèche fait naître (1 kN environ) ; le logiciel la compte. Sans elle, les deux se comparent."""
    for t in [t for b in barres for t in a.troncons[b]]:
        q = np.einsum("ji,cje->cie", a.rotation[t], a.q[:, t]) * a.longueur[t]
        a.f_noeuds[:, a.connexion[t, 0], :3] += (2 * q[..., 0] + q[..., 1]) / 6
        a.f_noeuds[:, a.connexion[t, 1], :3] += (q[..., 0] + 2 * q[..., 1]) / 6
        a.q[:, t] = 0.0


def exporter(modele: Path, sortie: Path) -> None:
    import gzip
    import json
    import time

    sys.path.insert(0, str(Path(__file__).parents[2] / "src"))
    from charpente.sections import bibliotheque as bib
    from charpente.structure import grands_deplacements as gd
    from charpente.structure import nonlineaire as nl
    from charpente.structure.analytique import construire
    from charpente.structure.modele import ModeleStructure

    P = {x["cle"]: x["caracteristiques"] for x in bib.lignes()}
    M = {(x.get("cle") or x["designation"].replace(" ", "")): x["caracteristiques"] for x in bib.lignes_aciers()}
    m = ModeleStructure.model_validate(json.loads(gzip.decompress(modele.read_bytes()))["modele"])
    a = construire(m, P, M, DIVISIONS)
    souples = {b.id for b in m.barres if b.traction_seule}
    poids_aux_noeuds(a, souples)
    F = {c.id: np.array([c.facteurs.get(x, 0.0) for x in a.cas]) for c in m.combinaisons if c.type == "ELU"}
    etats = nl.premier_ordre(a, F, souples)
    comp = {i: float((np.maximum(0, (e.extremites[:, 0] - e.extremites[:, 6]) / 2) * a.longueur).sum()) for i, e in etats.items()}
    vent = {i: float(np.abs(e.reactions[:, :2]).sum()) for i, e in etats.items()}
    d = {}
    for n, i in enumerate(dict.fromkeys([max(comp, key=comp.get), max(vent, key=vent.get), min(comp, key=comp.get)])):
        t = time.time()
        try:
            e = gd.combinaison(a, F[i], souples, {})
        except gd.ChargeLimite as x:
            print(modele.name, i, x)
            continue
        s = nl.combinaison(a, F[i], True, souples)
        r = nl._restreindre(a, F[i])
        print(modele.name, i, f"{time.time() - t:.1f} s, {e.iterations} itérations")
        q = r.q[0]  # charges dans les axes d'origine : OpenSees les fait tourner avec l'élément, d'où une petite différence de second rang
        d |= {f"c{n}_nom": i, f"c{n}_f": r.f_noeuds[0], f"c{n}_q": q, f"c{n}_u": e.deplacements, f"c{n}_r": e.reactions, f"c{n}_ext": e.extremites, f"c{n}_u2": s.deplacements, f"c{n}_ext2": s.extremites,
              f"c{n}_lache": np.array([b in set(e.inactives) for b in a.barre_du_troncon])}
    np.savez_compressed(sortie, noeuds=a.noeuds, connexion=a.connexion, rotation=a.rotation, prop=a.proprietes, relache=a.relache, bloque=a.bloque, excentre=a.excentre, raideur=a.raideur, **d)


def comparer(f: Path) -> None:
    import openseespy.opensees as o

    z = dict(np.load(f))
    g = lambda x: float(np.abs(x).max())  # noqa: E731
    for c in (x[:-4] for x in z if x.endswith("_nom")):
        r = oo.resoudre(o, z, c, "Corotational", 1)
        if r is None:
            print(z[f"{c}_nom"], "| OpenSees ne trouve pas d'équilibre")
            continue
        u, R, fl = r
        Mo = [4, 5, 10, 11]
        dep = lambda k: 100 * g(z[f"{c}_{k}"][:, :3] - u[:, :3]) / g(u[:, :3])  # noqa: E731
        mom = lambda k: 100 * g(z[f"{c}_{k}"][:, Mo] - fl[:, Mo]) / g(fl[:, Mo])  # noqa: E731
        print(z[f"{c}_nom"], f"déplacement {1e3 * g(u[:, :3]):.1f} mm", f"écart grands déplacements {dep('u'):.2f} %", f"second ordre {dep('u2'):.1f} %",
              f"moment {g(fl[:, Mo]):.1f} kN.m", f"grands déplacements {mom('ext'):.2f} %", f"second ordre {mom('ext2'):.1f} %", sep=" | ")


def enregistrer(f: Path, sortie: Path) -> None:
    import json

    import openseespy.opensees as o

    z, d = dict(np.load(f)), {}
    for c in (x[:-4] for x in z if x.endswith("_nom")):
        u, R, _ = oo.resoudre(o, z, c, "Corotational", 1)
        b = np.nonzero(z["bloque"].any(1))[0]
        d[str(z[f"{c}_nom"])] = {"u_mm": np.round(1e3 * u[:, :3], 3).tolist(), "appuis": b.tolist(), "reactions": np.round(R[b], 3).tolist()}
    sortie.write_text(json.dumps({"logiciel": f"OpenSees {o.version()}, transformation corotationnelle", "divisions": DIVISIONS, **d}, separators=(",", ":")), "utf-8")


if __name__ == "__main__":
    if sys.argv[1] == "exporter":
        exporter(Path(sys.argv[2]), Path(sys.argv[3]))
    elif sys.argv[1] == "enregistrer":
        enregistrer(Path(sys.argv[2]), Path(sys.argv[3]))
    else:
        comparer(Path(sys.argv[2]))
