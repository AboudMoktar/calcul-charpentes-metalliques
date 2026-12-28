"""D23 : jeu de données pour qu'un tiers compare la méthode du logiciel à ses propres modèles aux éléments finis.

    python outils/validation/protocole_d23.py            écrit docs/protocole_d23/

geometries.json     dix assemblages, toutes les cotes et tous les aciers, sans aucun résultat : seul fichier à lire avant de modéliser
chargements.csv     cas de charge de chaque assemblage, et colonnes à remplir par l'évaluateur
logiciel.json       ce que donne le logiciel ; à n'ouvrir qu'après avoir figé ses propres résultats
"""

import csv
import json
import math
import sys
from pathlib import Path

RACINE = Path(__file__).parents[2]
sys.path.insert(0, str(RACINE / "src"))

from charpente.normes import ec3_assemblages as ea  # noqa: E402
from charpente.normes import ec3_barres as ec  # noqa: E402
from charpente.normes import ec3_rigidite as er  # noqa: E402
from charpente.sections import bibliotheque as bib  # noqa: E402
from charpente.structure.verification import acier_du_catalogue, section_du_catalogue  # noqa: E402

# id, poutre, poteau, acier des profilés, acier de la platine, boulon, classe, tp, bp, débord haut, débord bas, rangées depuis le dessus, w, gorge semelle, gorge âme, ce que le cas éprouve
CAS = [
    ("G01", "IPE240", "HEB200", "S235", "S235", 16, "8.8", 10, 160, 60, 60, [27, 98, 262, 333], 90, 6, 4, "platine mince, débords égaux"),
    ("G02", "IPE300", "HEA200", "S235", "S235", 20, "8.8", 15, 180, 70, 70, [32, 115, 325, 408], 100, 7, 4, "semelle de poteau mince (10 mm) : torsion attendue"),
    ("G03", "IPE300", "HEB300", "S235", "S235", 20, "8.8", 25, 180, 70, 70, [32, 115, 325, 408], 100, 7, 4, "platine épaisse, poteau rigide : boulons déterminants"),
    ("G04", "IPE300", "HEB300", "S355", "S355", 20, "10.9", 12, 180, 70, 70, [32, 115, 325, 408], 100, 8, 5, "platine très mince, boulons 10.9 : redistribution complète"),
    ("G05", "IPE360", "HEB260", "S355", "S355", 20, "10.9", 20, 200, 75, 20, [35, 125, 205, 375], 110, 9, 5, "débord d'un seul côté : rangées dissymétriques"),
    ("G06", "IPE400", "HEB300", "S355", "S355", 24, "10.9", 25, 200, 85, 85, [38, 140, 225, 345, 430, 532], 110, 10, 6, "six rangées"),
    ("G07", "IPE450", "HEB340", "S355", "S355", 24, "10.9", 20, 220, 85, 85, [38, 142, 230, 390, 478, 582], 120, 10, 6, "six rangées, platine moyenne"),
    ("G08", "HEA200", "HEA200", "S235", "S235", 20, "8.8", 20, 200, 70, 70, [32, 118, 212, 298], 110, 7, 4, "poutre en H : rapport Iz/Iy élevé"),
    ("G09", "HEA260", "HEB260", "S355", "S355", 24, "10.9", 25, 260, 85, 85, [38, 145, 275, 382], 140, 9, 5, "poutre en H large, grand entraxe"),
    ("G10", "IPE330", "", "S275", "S275", 20, "8.8", 20, 180, 70, 70, [32, 118, 352, 438], 100, 8, 5, "joint de continuité : deux platines identiques, sans poteau"),
]
RAPPORTS = (0.1, 0.3, 1.0)  # Mz/My
NORMAL = (-0.1, 0.1)  # N / Npl,Rd de la poutre
K = ec.Coefficients()


def _acier(nom, t):
    M = {x["cle"]: x["caracteristiques"] for x in bib.lignes_aciers()}
    return acier_du_catalogue(nom, M[nom], t)


def assemblage(c):
    _, poutre, poteau, prof, plat, d, classe, tp, bp, uh, ub, rangs, w, af, aw, _ = c
    P = {x["cle"]: x["caracteristiques"] for x in bib.lignes()}
    s = section_du_catalogue(poutre, P[poutre])
    p = ea.PlatineEncastrement(bp, uh + s.d["h"] + ub, tp, uh, [float(y) for y in rangs], w, ea.Boulon(d, classe), af, aw, _acier(plat, tp))
    sup = section_du_catalogue(poteau, P[poteau]) if poteau else None
    return p, s, _acier(prof, s.t_max), ea.Poteau(sup, _acier(prof, sup.t_max), 1.0, 0.0) if sup else None


def geometrie(c) -> dict:
    p, s, a, sup = assemblage(c)
    dims = lambda x: {k: round(float(v), 2) for k, v in x.d.items() if v}  # noqa: E731
    acier = lambda x: {"nuance": x.nom, "fy": x.fy, "fu": x.fu, "E": x.E}  # noqa: E731
    return {"id": c[0], "objet": c[-1], "unites": "mm, MPa",
            "poutre": {"profil": c[1], **dims(s), "acier": acier(a)},
            "poteau": {"profil": c[2], **dims(sup.section), "acier": acier(sup.acier), "raidisseurs": "aucun", "sollicitation": "assemblage d'un seul côté, aucun effort normal dans le poteau"} if sup else "aucun : platine identique en vis-à-vis",
            "platine": {"largeur": p.bp, "hauteur": round(p.hp, 2), "epaisseur": p.tp, "debord_au_dessus_de_la_poutre": p.u_haut, "acier": acier(p.acier)},
            "boulons": {"diametre": c[5], "classe": c[6], "trou": ea.diametre_trou(c[5]), "rangees_depuis_le_dessus_de_la_platine": p.rangees, "entraxe_horizontal": p.w, "par_rangee": 2, "precontrainte": "aucune, serrage à la main"},
            "soudures": {"gorge_semelles": p.a_f, "gorge_ame": p.a_w, "type": "cordons d'angle de part et d'autre"}}


def cas_de_charge(c) -> list[dict]:
    """Directions de chargement : l'évaluateur augmente les moments dans ces proportions jusqu'à la ruine. L'effort normal est appliqué d'abord, puis gardé constant."""
    _, s, a, _ = assemblage(c)
    Npl = s.c.A * a.fy / 1e3
    r = [("My seul", 1, 0, 0), ("Mz seul", 0, 1, 0), *((f"My + Mz, Mz/My = {q:g}".replace(".", ","), 1, q, 0) for q in RAPPORTS), *((f"My + Mz + N, Mz/My = 0,3, N = {n:+.0%} Npl".replace("%", " %"), 1, 0.3, n) for n in NORMAL)]
    return [{"id": f"{c[0]}-{i}", "cas": nom, "My": my, "Mz": mz, "N_kN": round(n * Npl, 1)} for i, (nom, my, mz, n) in enumerate(r, 1)]


def logiciel(c) -> dict:
    """Résistances et facteur de ruine du logiciel, coefficients partiels à 1,0, sauf γM2 = 1,25."""
    p, s, a, sup = assemblage(c)
    r = ea.encastrement(p, s, a, sup, K)
    g = er.encastrement(p, s, a, sup, K)
    S = getattr(g, "Sini", None) or getattr(getattr(g, "courbe", None), "Sini", None)

    def ruine(my, mz, N):
        """Plus grand multiple de (my, mz) en kN.m dont aucun contrôle de résistance ne dépasse 1 ; pinces et règles de disposition exclues."""
        def taux(q):
            cs = ea.verifier_encastrement(p, s, a, sup, K, my * q * 1e6, 0.0, N * 1e3, (0.0, 0.0, mz * q * 1e6))
            cs = [x for x in cs if x.taux is not None and not x.code.startswith(("pince", "gorge")) and x.code not in ("soudure_joint", "contrainte_poteau")]
            return max(cs, key=lambda x: x.taux)

        bas, haut = 0.0, 5000.0
        for _ in range(60):
            m = (bas + haut) / 2
            bas, haut = (m, haut) if taux(m).taux <= 1 else (bas, m)
        return round(bas, 2), taux(bas).libelle if bas > 1e-6 else "dépassé sans moment"

    essais = []
    for x in cas_de_charge(c):
        q, mode = ruine(x["My"], x["Mz"], x["N_kN"])
        essais.append({"id": x["id"], "My_ruine_kNm": round(q * x["My"], 2), "Mz_ruine_kNm": round(q * x["Mz"], 2), "controle_determinant": mode})
    return {"id": c[0], "MyRd_kNm": round(r.MRd / 1e6, 2), "composant_dominant": r.dominant, "Sj_ini_y_kNm_rad": round(S / 1e6) if S and math.isfinite(S) else None, "Sj_ini_z_kNm_rad": None, "rangees_kN": [round(f / 1e3, 1) for f in r.FRd], "essais": essais}


def main(cible: Path) -> None:
    cible.mkdir(parents=True, exist_ok=True)
    ecrire = lambda nom, x: (cible / nom).write_text(json.dumps(x, ensure_ascii=False, indent=1) + "\n", "utf-8")  # noqa: E731
    ecrire("geometries.json", [geometrie(c) for c in CAS])
    ecrire("logiciel.json", {"avertissement": "À n'ouvrir qu'après avoir figé vos propres résultats. Méthode partielle, hors norme, non validée. Sj,ini autour de z : non calculée par le logiciel.", "assemblages": [logiciel(c) for c in CAS]})
    with open(cible / "chargements.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["Essai", "Assemblage", "Cas", "Direction My", "Direction Mz", "N (kN, + traction)", "My à la ruine (kN.m)", "Mz à la ruine (kN.m)", "Critère de ruine atteint", "Mode de ruine", "Sj,ini,y (kN.m/rad)", "Sj,ini,z (kN.m/rad)",
                    "Traction du boulon le plus chargé (kN)", "Résultante de compression (kN)", "Position de cette résultante y ; z (mm)", "Déformation plastique maximale", "Écart entre les deux derniers maillages (%)", "Remarques"])
        for c in CAS:
            for x in cas_de_charge(c):
                w.writerow([x["id"], c[0], x["cas"], x["My"], str(x["Mz"]).replace(".", ","), str(x["N_kN"]).replace(".", ","), *[""] * 12])


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else RACINE / "docs" / "protocole_d23")
