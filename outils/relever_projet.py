"""Relève les chiffres d'un projet, tous recalculés : charges, combinaisons, barres, assemblages, fondations.

python outils/relever_projet.py <projet.ccproj ou démonstration .modele.json.gz> <sortie.json> [dossier src d'une autre version]"""

import collections
import gzip
import hashlib
import json
import sys
import tempfile
import time
from pathlib import Path


def relever(f: Path) -> dict:
    import numpy as np

    from charpente import __version__
    from charpente.noyau import Noyau
    from charpente.paths import Emplacements
    from charpente.sections import bibliotheque as bib
    from charpente.structure.modele import ModeleStructure

    with tempfile.TemporaryDirectory() as td:
        n = Noyau(Emplacements(Path(td)), sauvegarde_auto=False)
        n.definir_parametre("utilisateur", "Audit")
        for p in bib.lignes():
            n.catalogues.enregistrer(
                "profil",
                p["designation"],
                p["caracteristiques"],
                "Bibliothèque européenne",
                p["famille"],
            )
        for p in bib.lignes_aciers():
            n.catalogues.enregistrer(
                "materiau",
                p["designation"],
                p["caracteristiques"],
                "Bibliothèque européenne",
            )
        s = n.structure
        if f.name.endswith(".modele.json.gz"):  # démonstration conservée dans le dépôt
            d = json.loads(gzip.decompress(f.read_bytes()))
            pid = n.projets.creer(reference=d["reference"], designation=d["designation"]).id
            m = ModeleStructure.model_validate(d["modele"])
            if m.selection:  # comparaison à entrées égales : les combinaisons conservées sont reprises telles quelles, alors que le logiciel referait celles d'une version passée
                m.selection["version"] = __version__
            s.enregistrer(pid, m)
        else:
            pid = n.projets.importer(f).id
        m = s.charger(pid)
        t = time.time()
        s.analyser(pid)
        V = s.verifications(pid)
        A = s.assemblages(pid)
        F = s.fondations(pid)
        dt = time.time() - t
        _, r = s.derniere(pid)
        P, M = s.catalogues(m)
        B = {b.id: b for b in m.barres}
        X = np.array([q.xyz for q in m.points])
        o = {
            "version": __version__,
            "sha": hashlib.sha256(f.read_bytes()).hexdigest(),
            "octets": f.stat().st_size,
            "recalcul_s": round(dt),
            "points": len(m.points),
            "barres": len(B),
            "appuis": len(m.appuis),
            "bracons": len(m.bracons),
            "dim": (X.max(0) - X.min(0)).tolist(),
        }
        o["bloques"] = collections.Counter(",".join(a.bloques) for a in m.appuis)
        o["cas"] = []
        for c in m.cas:
            R = r.reactions_noeuds(c.id) if hasattr(r, "reactions_noeuds") else None
            try:
                q = R[:, :3].sum(0).round(2).tolist()
            except Exception:
                q = None
            o["cas"].append((c.id, c.nom, c.nature, q))
        o["combi"] = collections.Counter(c.type for c in m.combinaisons)
        o["etudiees"] = m.conception["combinaisons"]
        o["qualite"] = {k: float(v) for k, v in r.qualite.items() if isinstance(v, (int, float, np.floating))}
        o["options"] = m.options.model_dump()
        o["conc"] = {
            k: m.conception[k]
            for k in (
                "version",
                "date",
                "abouti",
                "etat",
                "masse",
                "criteres",
                "profils",
                "etapes",
                "notes",
            )
        }
        o["interf"] = m.conception.get("interferences")
        g = collections.defaultdict(list)
        for i, v in V.items():
            g[(B[i].groupe, B[i].profil) if i in B else ("Bracons", v.profil)].append(
                (
                    float(v.taux) if v.taux is not None else None,
                    i,
                    v.dominant.libelle if v.dominant else "",
                    v.dominant.article if v.dominant else "",
                    getattr(v.dominant, "source", "") if v.dominant else "",
                    v.etat,
                )
            )
        o["V"] = [
            [
                *k,
                len(v),
                dict(collections.Counter(x[5] for x in v)),
                *max(v, key=lambda x: x[0] or 0)[:5],
            ]
            for k, v in g.items()
        ]
        o["nV"] = collections.Counter(v.etat for v in V.values())
        g = collections.defaultdict(list)
        T = {a.id: a for a in m.assemblages}
        for i, v in A.items():
            a = T[i]
            b = B[a.barre]
            q = B.get(a.support)
            g[
                (
                    v.type,
                    b.groupe,
                    b.profil,
                    (q.groupe + " " + q.profil) if q else "béton",
                )
            ].append(v)
        o["A"] = []
        for k, v in g.items():
            z = max(v, key=lambda x: x.taux or 0)
            manque = collections.Counter((c.code, c.libelle, c.motif) for x in v for c in x.controles if c.etat == "non_traite")
            a = T[z.id]
            o["A"].append(
                [
                    *k,
                    len(v),
                    dict(collections.Counter(x.etat for x in v)),
                    z.taux and float(z.taux),
                    z.id,
                    z.dominant.libelle if z.dominant else "",
                    [[*x, y] for x, y in manque.items()],
                    a.diametre,
                    {c: a.cotes[c] for c in ("hp", "bp", "tp", "n1", "z") if c in a.cotes},
                ]
            )
        o["nA"] = collections.Counter(v.etat for v in A.values())
        o["nF"] = collections.Counter(v.etat for v in F.values())
        o["F"] = [
            [
                i,
                len(next(f_ for f_ in m.fondations if f_.id == i).points),
                {k: getattr(next(f_ for f_ in m.fondations if f_.id == i), k) for k in ("Bx", "By", "h", "hf", "ax", "ay", "D")},
                v.etat,
                float(v.taux),
                v.dominant.libelle,
                float(v.beton),
                float(v.acier),
                [(c.code, c.taux and round(float(c.taux), 3), c.etat) for c in v.controles],
            ]
            for i, v in F.items()
        ]
        o["sol"] = [x.model_dump() for x in m.sols]
        # déplacements et réactions extrêmes
        els = [c.id for c in m.combinaisons if c.type == "ELS"]
        elu = [c.id for c in m.combinaisons if c.type == "ELU"]
        D = max(
            (
                (
                    float(np.abs(r.deplacement_noeuds(c)[:, j]).max()),
                    c,
                    r.points[int(np.abs(r.deplacement_noeuds(c)[:, j]).argmax())],
                )
                for c in els
                for j in (0,)
            ),
            default=None,
        )
        Dz = max(
            (
                float(-r.deplacement_noeuds(c)[:, 2].min()),
                c,
                r.points[int(r.deplacement_noeuds(c)[:, 2].argmin())],
            )
            for c in els
        )
        Dy = max(
            (
                float(np.abs(r.deplacement_noeuds(c)[:, 1]).max()),
                c,
                r.points[int(np.abs(r.deplacement_noeuds(c)[:, 1]).argmax())],
            )
            for c in els
        )
        o["dep"] = {"x": D, "y": Dy, "z": Dz}
        o["reac"] = {
            "compression": max((float(r.reactions_noeuds(c)[:, 2].max()), c) for c in elu),
            "soulevement": min((float(r.reactions_noeuds(c)[:, 2].min()), c) for c in elu),
        }
        n.fermer()
    return json.loads(json.dumps(o, ensure_ascii=False, default=str))


if __name__ == "__main__":
    sys.path.insert(0, sys.argv[3] if len(sys.argv) > 3 else str(Path(__file__).parents[1] / "src"))
    o = relever(Path(sys.argv[1]))
    Path(sys.argv[2]).write_text(json.dumps(o, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(sys.argv[2], o["version"], o["nV"], o["nA"], o["nF"], f"{o['recalcul_s']} s", o["qualite"])
