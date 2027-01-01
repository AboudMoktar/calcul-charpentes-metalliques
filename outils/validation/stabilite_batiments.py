"""Les six cas de bâtiments où OpenSees corotationnel s'arrêtait : échec de convergence, ou instabilité réelle ?

    python outils/validation/stabilite_batiments.py sortie.json contrevente=c.npz portiques=p.npz        (Python où openseespy est installé ; c.npz et p.npz : voir corotationnel_batiments.py)

Pour chaque combinaison au second ordre, le bâtiment reste tel quel, sans aucun blocage ajouté :
  pas_fixe    cent pas égaux, Newton : la part de charge atteinte ;
  adaptatif   mêmes équations, pas réduit à chaque échec, recherche linéaire puis Krylov si Newton échoue : ce qui arrête le calcul à pas fixe et non ici est numérique ;
  seuil       sur le chemin d'origine, poutres encore droites : part de charge à laquelle la rigidité tangente d'OpenSees prend une valeur propre négative, ou à laquelle une poutre a tourné de plus de 0,15 rad. C'est une instabilité de la structure ;
  negatives   valeurs propres négatives de la rigidité tangente à la pleine charge : s'il y en a, l'équilibre trouvé n'est pas stable, la structure ne peut pas s'y tenir.
Puis les deux modifications de corotationnel_batiments.py, séparées, pour attribuer la cause : « rotations » (rotation propre des poutres continues bloquée) et « diagonales » (diagonales détendues gardées droites).
Ces blocages sont un diagnostic. Ils ne représentent aucun élément du bâtiment et ne corrigent rien."""

import json
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))


def monter(o, z, c: str, sous: int, diagonales: bool) -> None:
    import ossature_opensees
    from corotationnel_batiments import _Transformation

    q, els = z[f"{c}_q"], ossature_opensees.monter(_Transformation(o, z[f"{c}_lache"]) if diagonales else o, z, z[f"{c}_lache"], "Corotational", sous)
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


def regler(o, pas: float, algorithme: str = "Newton") -> None:
    o.wipeAnalysis()
    o.constraints("Plain"), o.numberer("RCM"), o.system("UmfPack"), o.test("NormUnbalance", 1e-5, 50), o.algorithm(algorithme), o.integrator("LoadControl", pas), o.analysis("Static")


def rotation(o, z) -> float:
    return max(abs(o.nodeDisp(i + 1)[j]) for i in range(len(z["noeuds"])) for j in (3, 4, 5))


def negatives(o) -> int:
    """Valeurs propres négatives de la rigidité tangente à l'état présent (loi d'inertie de Sylvester : la mise à l'échelle ne change pas leur nombre)."""
    o.wipeAnalysis()
    o.constraints("Plain"), o.numberer("RCM"), o.system("FullGeneral"), o.test("NormUnbalance", 1e9, 1), o.algorithm("Newton"), o.integrator("LoadControl", 0.0), o.analysis("Static")
    o.analyze(1)
    K = np.array(o.printA("-ret"))
    n = int(round(len(K) ** 0.5))
    K = K.reshape(n, n)
    d = 1 / np.sqrt(np.maximum(np.abs(np.diag(K)), 1e-12))
    return int((np.linalg.eigvalsh((K + K.T) / 2 * d[:, None] * d) < -1e-12).sum())


def pas_fixe(o, z, c, sous=1, diagonales=False, n=100) -> dict:
    monter(o, z, c, sous, diagonales)
    regler(o, 1 / n)
    k = 0
    while k < n and o.analyze(1) == 0:
        k += 1
    return {"part": k / n, "rotation_max_rad": round(rotation(o, z), 4)}


def adaptatif(o, z, c, sous=1, limite=400.0) -> dict:
    monter(o, z, c, sous, False)
    part, h, echecs, t, droit = 0.0, 0.01, 0, time.time(), 0.0
    while part < 1 - 1e-12 and time.time() - t < limite and h > 1e-7:
        h = min(h, 1 - part)
        for a in ("Newton", "NewtonLineSearch", "KrylovNewton"):
            regler(o, h, a)
            if o.analyze(1) == 0:
                part, h = part + h, min(0.01, 1.6 * h)
                if rotation(o, z) < 0.15:
                    droit = part
                break
        else:
            echecs, h = echecs + 1, h / 3
    return {"part": round(part, 4), "rotation_max_rad": round(rotation(o, z), 4), "u_max_mm": round(1e3 * max(abs(o.nodeDisp(i + 1)[j]) for i in range(len(z["noeuds"])) for j in (0, 1, 2)), 1), "pas_repris": echecs, "droit_jusqu_a": round(droit, 4)}


def seuil(o, z, c, bas: float, haut: float, largeur=0.0025) -> dict:
    """Encadrement de la première charge où le chemin d'origine cesse d'être stable, et l'état juste après : valeurs propres négatives, plus forte rotation. Chaque essai repart de zéro."""
    apres = {}
    while haut - bas > largeur + 1e-9:
        m = (bas + haut) / 2
        monter(o, z, c, 1, False)
        n = int(np.ceil(m / 0.01))
        for _ in range(n):
            for a in ("Newton", "NewtonLineSearch", "KrylovNewton"):
                regler(o, m / n, a)
                if o.analyze(1) == 0:
                    break
            else:
                break
        t, n = rotation(o, z), negatives(o)
        if t > 0.15 or n:
            haut, apres = m, {"negatives": n, "rotation_rad": round(t, 4)}
        else:
            bas = m
    return {"entre": [round(bas, 4), round(haut, 4)], **apres}


def main() -> None:
    import openseespy.opensees as o
    from corotationnel_batiments import noeuds_tenus

    sortie = {"logiciel": f"OpenSees {o.version()}, transformation corotationnelle", "cas": {}}
    for x in sys.argv[2:]:
        nom, _, f = x.partition("=")
        z = dict(np.load(f))
        tenu = {**z, "bloque": noeuds_tenus(z)[0]}
        for c in (y[:-4] for y in z if y.endswith("_nom") and int(z[f"{y[:-4]}_ordre"]) == 2):
            r = {"pas_fixe": pas_fixe(o, z, c), "adaptatif": adaptatif(o, z, c)}
            r["negatives"] = negatives(o) if r["adaptatif"]["part"] == 1 else None
            fin = r["adaptatif"]["droit_jusqu_a"]
            r["seuil"] = seuil(o, z, c, 0.0, min(1.0, fin + 0.02))
            r["rotations"], r["diagonales"] = pas_fixe(o, tenu, c), pas_fixe(o, z, c, diagonales=True) if z[f"{c}_lache"].any() else None
            r["quatre elements"], r["quatre elements, diagonales"] = pas_fixe(o, z, c, 4), pas_fixe(o, z, c, 4, True) if z[f"{c}_lache"].any() else None
            sortie["cas"][f"{nom} | {z[f'{c}_nom']}"] = r
            print(nom, z[f"{c}_nom"], r, flush=True)
            Path(sys.argv[1]).write_text(json.dumps(sortie, ensure_ascii=False, indent=1), "utf-8")


if __name__ == "__main__":
    main()
