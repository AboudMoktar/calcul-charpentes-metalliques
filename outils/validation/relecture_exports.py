"""Relit les exports d'un projet avec d'autres lecteurs que celui du logiciel, et mesure les écarts, pièce par pièce. IFC : IfcOpenShell ; STEP : lecteur d'Open CASCADE ; NC1 : lecteur du logiciel seulement.

python outils/validation/relecture_exports.py <projet.ccproj ou .modele.json.gz>
Critère fixé avant l'essai : 0,1 mm sur l'encombrement de chaque pièce. Le volume est relevé aussi : l'encombrement seul ne voit pas deux solides superposés."""

import gzip
import json
import sys
import tempfile
import zipfile
from collections import Counter
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parents[2] / "src"))


def main(f: Path) -> dict:
    import ifcopenshell
    from ifcopenshell import geom
    from OCP.Bnd import Bnd_Box
    from OCP.BRepBndLib import BRepBndLib
    from OCP.STEPControl import STEPControl_Reader
    from OCP.TopAbs import TopAbs_SOLID
    from OCP.TopExp import TopExp_Explorer

    from charpente.detail import dstv, ifc
    from charpente.detail import solides as so
    from charpente.detail.nomenclature import tableaux
    from charpente.detail.pieces import modele_detail
    from charpente.sections import bibliotheque as bib
    from charpente.structure.modele import ModeleStructure

    d = json.loads(gzip.decompress(f.read_bytes()))["modele"] if f.name.endswith(".gz") else json.loads(zipfile.ZipFile(f).read("projet.json"))["structure"]["contenu"]
    m, P = ModeleStructure.model_validate(d), {x["cle"]: x["caracteristiques"] for x in bib.lignes()}
    D = modele_detail(m, P)

    def boite(forme):
        b = Bnd_Box()
        BRepBndLib.AddOptimal_s(forme, b, False, False)
        a, c = b.CornerMin(), b.CornerMax()
        return np.array([a.X(), a.Y(), a.Z(), c.X(), c.Y(), c.Z()])

    r = {"pieces": len(D.pieces), "par genre": dict(Counter(p.genre for p in D.pieces)), "anomalies de la maquette": len(D.anomalies)}
    acier = [p for p in D.pieces if p.genre != "Soudure"]
    exact = {p.id: (lambda s: (boite(s), so.volume(s)))(so.dans_le_modele(p)) for p in acier}
    with tempfile.TemporaryDirectory() as td:
        s = Path(td) / "a.step"
        so.exporter_step(D, s)
        q = STEPControl_Reader()
        q.ReadFile(str(s))
        q.TransferRoots()
        x, lus = TopExp_Explorer(q.OneShape(), TopAbs_SOLID), []
        while x.More():
            lus.append((boite(x.Current()), so.volume(x.Current())))
            x.Next()
        # appariement par l'encombrement le plus proche : chaque pièce attendue doit retrouver un solide, et un seul
        L, reste, ecarts, dv = np.array([b for b, _ in lus]), set(range(len(lus))), {}, []
        for i, (b, v) in exact.items():
            ids = np.array(sorted(reste))
            if not len(ids):
                break
            k = ids[np.abs(L[ids] - b).max(1).argmin()]
            reste.discard(int(k))
            ecarts[i] = float(np.abs(L[k] - b).max())
            dv.append(abs(lus[k][1] / v - 1))
        r["STEP"] = {"solides relus": len(lus), "attendus": len(acier), "ecart d'encombrement max mm": max(ecarts.values()), "au-dela de 0,1 mm": {i: round(v, 3) for i, v in ecarts.items() if v > 0.1}, "ecart de volume max %": 100 * max(dv)}
        g = Path(td) / "a.ifc"
        ifc.exporter(D, m, g, "AUDIT", "Relecture", "", "audit")
        F = ifcopenshell.open(str(g))
        reg = geom.settings()
        reg.set("use-world-coords", True)
        reg.set("mesher-linear-deflection", 0.00005)
        ps, e, vus, absents, vol = {p.id: p for p in D.pieces}, {}, set(), [], {}
        for o in F.by_type("IfcElement"):
            if o.Representation is None or o.Name not in exact:
                continue
            maille = geom.create_shape(reg, o).geometry
            v = np.array(maille.verts).reshape(-1, 3) * 1e3
            t = (v - v.mean(0))[np.array(maille.faces).reshape(-1, 3)]
            vol[o.Name] = abs(float(np.einsum("ij,ij->i", t[:, 0], np.cross(t[:, 1], t[:, 2])).sum()) / 6 / exact[o.Name][1] - 1)  # maillage : les courbes sont des facettes
            e[o.Name] = float(np.abs(np.r_[v.min(0), v.max(0)] - exact[o.Name][0]).max())
            vus.add(o.Name)
        absents = Counter(ps[i].genre for i in exact if i not in vus)
        pire = max(e, key=e.get)
        r["IFC"] = {"elements relus": len(e), "ecart d'encombrement max mm": e[pire], "piece": f"{pire} {ps[pire].designation}", "au-dela de 0,1 mm": sum(x > 0.1 for x in e.values()),
                    "ecart de volume max %": 100 * max(vol.values()), "piece la plus ecartee en volume": max(vol, key=vol.get), "genres non relus un par un": dict(absents)}
    fs = dstv.fichiers(D, "AUDIT")
    r["NC1"] = {"reperes": len(fs), "fichiers": sum(bool(x.texte) for x in fs), "refuses": [(x.repere, x.refus) for x in fs if x.refus]}
    t = tableaux(D)
    r["nomenclatures"] = {k: len(v[1]) for k, v in t.items()}
    kg = {g_: sum(exact[p.id][1] for p in acier if p.genre == g_) * 7.85e-6 for g_ in {p.genre for p in acier}}
    r["masse des solides kg"] = {k: round(v, 1) for k, v in sorted(kg.items())}
    r["masse annoncee kg"] = {k: round(v, 1) for k, v in Counter({g_: sum(p.masse for p in acier if p.genre == g_) for g_ in kg}).items()} if hasattr(acier[0], "masse") else "—"
    return r


if __name__ == "__main__":
    for k, v in main(Path(sys.argv[1])).items():
        print(k, ":", v)
