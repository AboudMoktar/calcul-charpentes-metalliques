"""Pourquoi OpenSees, en transformation corotationnelle, ne trouvait pas d'équilibre dans trois cas sur six des bâtiments à étages de référence.

    python outils/validation/batiment_etages.py contrevente c.modele.json.gz ; python outils/validation/ossature_opensees.py exporter c.modele.json.gz c.npz     (Python du logiciel ; idem avec portiques)
    python outils/validation/corotationnel_batiments.py sortie.json contrevente=c.npz portiques=p.npz                                                       (Python où openseespy est installé)

Chaque combinaison au second ordre est suivie en cent pas, quatre fois :
  libre       le bâtiment tel quel ; rend la part de charge atteinte, et la plus forte rotation au dernier équilibre ;
  libre, 4    le même, chaque tronçon redécoupé en quatre ;
  tenu, 1 et 4  la rotation propre des poutres continues est bloquée à leurs nœuds (le déversement ne peut plus se produire) et les diagonales détendues, qui ne portent rien, gardent leur direction.
Si les cas sans équilibre en retrouvent un une fois les poutres tenues, et qu'il redonne le calcul P-Δ du logiciel, la cause est le déversement des poutres, non la formulation du logiciel."""

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))


def noeuds_tenus(z) -> tuple[np.ndarray, int]:
    """Blocage de la rotation propre d'une poutre à chaque nœud qu'elle traverse sans y être articulée, hors des nœuds de poteau et de palée."""
    b, n, co = z["bloque"].copy(), 0, z["connexion"]
    for k in range(len(z["noeuds"])):
        t = np.nonzero((co == k).any(1))[0]
        axes = [z["rotation"][i, 0] for i in t]
        if any(abs(a[2]) > 1e-6 for a in axes):
            continue
        for d in (0, 1):
            m = [i for i, a in zip(t, axes, strict=True) if abs(a[d]) > 0.999]
            if len(m) == 2 and not any(z["relache"][i, (3, 4, 5) if co[i, 0] == k else (9, 10, 11)].any() for i in m):
                b[k, 3 + d], n = True, n + 1
    return b, n


class _Transformation:
    """OpenSees, sauf que les diagonales détendues gardent une transformation linéaire."""

    def __init__(self, o, lache):
        self._o, self._lache, self._t = o, lache, -1

    def __getattr__(self, nom):
        return getattr(self._o, nom)

    def geomTransf(self, genre, *a):  # noqa: N802
        if genre == "Corotational":  # un appel par tronçon, dans l'ordre
            self._t += 1
            genre = "Linear" if self._lache[self._t] else genre
        self._o.geomTransf(genre, *a)


def suivre(o, z, c: str, sous: int, pas: int = 100) -> dict:
    from ossature_opensees import monter

    q, els = z[f"{c}_q"], monter(o, z, z[f"{c}_lache"], "Corotational", sous)
    o.timeSeries("Linear", 1)
    o.pattern("Plain", 1, 1)
    for i, v in enumerate(z[f"{c}_f"]):
        if np.abs(v).max() > 0:
            o.load(i + 1, *map(float, v))
    for t, es in enumerate(els):
        for k, e in enumerate(es):
            w = q[t, :, 0] + (q[t, :, 1] - q[t, :, 0]) * (k + 0.5) / sous
            if np.abs(w).max() > 0:
                o.eleLoad("-ele", e, "-type", "-beamUniform", float(w[1]), float(w[2]), float(w[0]))
    o.constraints("Plain"), o.numberer("RCM"), o.system("UmfPack"), o.test("NormUnbalance", 1e-5, 50), o.algorithm("Newton"), o.integrator("LoadControl", 1 / pas), o.analysis("Static")
    n, u, k = len(z["noeuds"]), np.zeros((len(z["noeuds"]), 6)), 0
    while k < pas and o.analyze(1) == 0:
        u, k = np.array([o.nodeDisp(i + 1) for i in range(n)]), k + 1
    return {"part": k / pas, "u_max_mm": round(1e3 * float(np.abs(u[:, :3]).max()), 3), "rotation_max_rad": round(float(np.abs(u[:, 3:]).max()), 4), "u": u}


def main() -> None:
    import openseespy.opensees as o

    sortie = {"logiciel": f"OpenSees {o.version()}, transformation corotationnelle, 100 pas", "cas": {}}
    for x in sys.argv[2:]:
        nom, _, f = x.partition("=")
        z = dict(np.load(f))
        tenu, n = noeuds_tenus(z)
        for c in (y[:-4] for y in z if y.endswith("_nom") and int(z[f"{y[:-4]}_ordre"]) == 2):
            r = {"rotations_tenues": n, "P-Delta du logiciel, mm": round(1e3 * float(np.abs(z[f"{c}_u"][:, :3]).max()), 3)}
            for titre, b, sous in (("libre", z["bloque"], 1), ("libre, 4", z["bloque"], 4), ("tenu, 1", tenu, 1), ("tenu, 4", tenu, 4)):
                s = suivre(_Transformation(o, z[f"{c}_lache"]) if b is tenu else o, {**z, "bloque": b}, c, sous)
                u = s.pop("u")
                r[titre] = s
                if titre == "tenu, 4" and s["part"] == 1:
                    r["u_mm"] = np.round(1e3 * u[:, :3], 3).tolist()
            sortie["cas"][f"{nom} | {z[f'{c}_nom']}"] = r
            print(nom, z[f"{c}_nom"], {k: v for k, v in r.items() if k != "u_mm"}, flush=True)
            Path(sys.argv[1]).write_text(json.dumps(sortie, ensure_ascii=False, separators=(",", ":")), "utf-8")


if __name__ == "__main__":
    main()
