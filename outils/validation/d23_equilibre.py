"""D23, platine d'encastrement sous My et Mz : deux contre-épreuves indépendantes de la formule du logiciel.

1. Équilibre, par programmation linéaire (scipy.optimize.linprog). Inconnues : l'effort de chaque boulon et la pression sur chaque bande des deux semelles. Contraintes : N = 0, rapport My/Mz imposé, aucune
   résistance de composant dépassée. Le maximum trouvé est la meilleure répartition statiquement admissible ; le logiciel, borne inférieure, doit rester en dessous. La limite de torsion de la semelle du
   poteau n'intervient pas ici : elle ne fait que réduire davantage.
2. Essais de laboratoire publiés : « Experimental behaviour of end-plate connections » en flexion déviée, Advanced Steel Construction, vol. 16, n° 1, article 9 (2020), série EP10 et EP20BP.

    python outils/validation/d23_equilibre.py"""

import sys
from pathlib import Path

import numpy as np
from scipy.optimize import linprog

sys.path.insert(0, str(Path(__file__).parents[2] / "src"))

from charpente.normes import ec3_assemblages as ea  # noqa: E402
from charpente.normes import ec3_barres as ec  # noqa: E402

BANDES = 24  # par semelle
# Moments à la rupture (kN.m) et limite d'élasticité mesurée du poteau 310UC96.8 (MPa), relevés dans l'article. Dimensions du profilé : catalogue AS/NZS 3679.1.
ESSAIS = {"EP10_BS": (259.0, 50.0), "EP10_BL": (209.0, 93.0), "EP20BP_BS": (278.0, 54.0), "EP20BP_BL": (259.0, 115.0)}
POTEAU_UC = {"h": 308.0, "b": 305.0, "tf": 15.4, "tw": 9.9, "r": 16.5}
FY_POTEAU = 382.0


def limites(p, poutre, ap, poteau, k):
    """Résistance de chaque rangée (N), la plus grande des deux lectures, car la première rangée lue n'est pas réduite par l'effet de groupe ; total des rangées, effet de groupe compris ; résistance de chaque semelle comprimée."""
    haut, bas = ea.encastrement(p, poutre, ap, poteau, k), ea.encastrement(ea.retourner(p, poutre, -1.0), poutre, ap, poteau, k)
    ys = sorted(p.rangees)
    f = [[] for _ in ys]
    for i, x in enumerate(haut.FRd):
        f[i].append(x)
    for i, x in enumerate(bas.FRd):
        f[len(ys) - 1 - i].append(x)
    comp = min(v for r in (haut, bas) for c, v in r.composants.items() if "comprim" in c.lower())
    return ys, [max(x) if x else 0.0 for x in f], max(sum(haut.FRd), sum(bas.FRd)), comp


def optimum(p, poutre, ap, poteau, k, mz_sur_my: float) -> float:
    """Plus grand My (N.mm) équilibrable avec Mz = mz_sur_my·My."""
    ys, FR, groupe, Fc = limites(p, poutre, ap, poteau, k)
    h, b, tf = poutre.d["h"], poutre.d["b"], poutre.d["tf"]
    zc = [h / 2 + p.u_haut - y for y in ys]  # hauteur de chaque rangée au-dessus de l'axe de la poutre
    xs = (np.arange(BANDES) + 0.5) / BANDES * b - b / 2
    col, haut = [], []
    for z, f in zip(zc, FR, strict=True):
        for x in (-p.w / 2, p.w / 2):
            col.append((1.0, z, x))
            haut.append(f / 2)
    for z in ((h - tf) / 2, -(h - tf) / 2):
        for x in xs:
            col.append((-1.0, -z, -x))
            haut.append(Fc / BANDES)
    A = np.array(col).T  # N, My, Mz
    n = A.shape[1]
    c = np.zeros(n + 1)
    c[-1] = -1.0
    Aeq = np.zeros((3, n + 1))
    Aeq[:, :n] = A / np.array([1.0, 100.0, 100.0])[:, None]
    Aeq[1, -1], Aeq[2, -1] = -1 / 100 * 1e6, -mz_sur_my / 100 * 1e6
    tendus = np.zeros((1, n + 1))
    tendus[0, :2 * len(ys)] = 1.0
    r = linprog(c, A_ub=tendus, b_ub=[groupe], A_eq=Aeq, b_eq=np.zeros(3), bounds=[*((0, x) for x in haut), (0, None)], method="highs")
    if not r.success:
        raise RuntimeError(r.message)
    return r.x[-1] * 1e6


def geometries(n: int, graine: int = 0):
    from charpente.sections import bibliotheque as bib
    from charpente.structure.verification import section_du_catalogue

    P = {x["cle"]: x["caracteristiques"] for x in bib.lignes()}
    a = np.random.default_rng(graine)
    faits = 0
    while faits < n:
        nom, sup = a.choice(["IPE240", "IPE300", "IPE360", "IPE450", "HEA200", "HEA260"]), a.choice(["HEA200", "HEB240", "HEA300", "HEB300", ""])
        s = section_du_catalogue(nom, P[nom])
        d, tp, w = int(a.choice([16, 20, 24])), float(a.choice([10, 12, 15, 20, 25])), float(a.choice([80, 100, 120, 140]))
        fy, fu = [(235.0, 360.0), (355.0, 490.0)][a.integers(2)]
        A = ec.Acier(f"S{fy:.0f}", fy, fu, 210000.0, 81000.0)
        bp, u = max(s.d["b"], w + 3 * d + 10), 15.0
        r1 = u + s.d["tf"] + 1.6 * d + 12
        hp = s.d["h"] + 2 * u
        ys = [r1, hp - r1] + ([r1 + 3.2 * d, hp - r1 - 3.2 * d] if hp - 2 * r1 > 10 * d and a.random() < 0.6 else [])
        p = ea.PlatineEncastrement(bp, hp, tp, u, sorted(ys), w, ea.Boulon(d, "8.8"), 6, 4, A)
        t = ea.Poteau(section_du_catalogue(sup, P[sup]), A) if sup else None
        try:
            ea.encastrement(p, s, A, t, ec.Coefficients())
        except Exception:  # noqa: BLE001 — géométrie impossible : hors de l'étude
            continue
        faits += 1
        yield nom, sup, p, s, A, t


def comparer(n: int = 200) -> list[tuple]:
    """(description, Mz/My, part de l'optimum qu'utilise le logiciel) ; plus de 1 : le logiciel dépasserait ce que l'équilibre permet."""
    k, r = ec.Coefficients(), []
    for nom, sup, p, s, A, t in geometries(n):
        for q in (0.05, 0.2, 1.0, 5.0):
            M = 1e6
            sans_torsion = t and ea.Poteau(t.section, t.acier)
            cs = {c.code: c for c in ea.verifier_encastrement(p, s, A, sans_torsion, k, M, 0.0, 0.0, (0.0, 0.0, q * M))}
            taux = cs["moment_biaxial"].taux
            if not np.isfinite(taux):
                continue
            if not (best := optimum(p, s, A, t, k, q)):
                continue
            r.append((f"{nom} sur {sup or 'rien'}, M{p.boulon.d}, tp {p.tp:g}", q, M / taux / best))
    return r


def essais_publies() -> list[tuple]:
    """(essai, My, Mz à la rupture, Mz,Rd du logiciel avec la limite d'élasticité mesurée et γM0 = 1, rapport)."""
    d = POTEAU_UC
    MzR = 0.3 * d["b"] * d["tf"] ** 2 * FY_POTEAU / 3**0.5 / 1e6
    return [(e, my, mz, MzR, mz / MzR) for e, (my, mz) in ESSAIS.items()]


if __name__ == "__main__":
    r = comparer()
    x = np.array([v[2] for v in r])
    print(f"Équilibre : {len(x)} cas ; logiciel / optimum : max {x.max():.3f}, moyenne {x.mean():.3f}, min {x.min():.3f}")
    for v in sorted(r, key=lambda z: -z[2])[:5]:
        print("  ", v)
    for e in essais_publies():
        print("Essai {} : My {:g} et Mz {:g} kN.m à la rupture ; Mz,Rd au plus {:.2f} kN.m, soit {:.0f} fois moins".format(*e))
