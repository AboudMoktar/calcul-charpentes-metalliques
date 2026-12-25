"""Mesure le solveur sur des halls à portiques de taille croissante. Usage : python outils/mesurer_performances.py"""

import platform
import sys
import time
from pathlib import Path

sys.path[:0] = [str(Path(__file__).parent.parent / "src"), str(Path(__file__).parent.parent / "tests")]
from test_structure import MATERIAUX, SECTIONS  # noqa: E402

from charpente.structure import generateurs as g  # noqa: E402
from charpente.structure.analytique import construire  # noqa: E402
from charpente.structure.modele import CasCharge, ChargeBarre, Combinaison, ModeleStructure  # noqa: E402
from charpente.structure.resultats import analyser  # noqa: E402
from charpente.structure.solveur import resoudre  # noqa: E402

print(f"{platform.platform()}, Python {platform.python_version()}")
print(f"{'portiques':>9} {'barres':>7} {'nœuds':>7} {'ddl':>7} {'contrôle+modèle':>16} {'résolution':>11} {'enveloppes':>11}")
for n in (5, 20, 60, 150):
    m = g.portiques(ModeleStructure(), 30, 8, 10, "T", "T", "M", "Encastrement", n, 6, "S", 11)
    m.cas = [CasCharge(id="G", poids_propre=True), CasCharge(id="S", nature="Neige"), CasCharge(id="W", nature="Vent")]
    m.charges_barres = [ChargeBarre(cas=c, barre=b.id, q1=-1, repere=r) for b in m.barres if b.nature == "Panne" for c, r in (("S", "projete"), ("W", "local"))]
    m.combinaisons = [Combinaison(id=f"C{k}", facteurs={"G": 1, "S": k / 5, "W": 1 - k / 5}, origine="mesure") for k in range(10)]
    t0 = time.perf_counter()
    a = construire(m, SECTIONS, MATERIAUX)
    t1 = time.perf_counter()
    resoudre(a)
    t2 = time.perf_counter()
    r = analyser(m, SECTIONS, MATERIAUX)
    t3 = time.perf_counter()
    r.enveloppes(r.sources("ELU"))
    t4 = time.perf_counter()
    print(f"{n:>9} {len(m.barres):>7} {len(a.noeuds):>7} {6 * len(a.noeuds):>7} {t1 - t0:>14.2f} s {t2 - t1:>9.2f} s {t4 - t3:>9.2f} s", flush=True)

# chaîne complète, avec de vrais profilés : vent, neige, Eurocode 3, maquette et plans
from charpente.detail.maillage import maillage  # noqa: E402
from charpente.detail.pieces import modele_detail  # noqa: E402
from charpente.detail.plans import Options, plans_ensemble  # noqa: E402
from charpente.sections import bibliotheque as bib  # noqa: E402
from charpente.structure import climat, combinaisons  # noqa: E402
from charpente.structure.verification import verifier_modele  # noqa: E402

P = {p["cle"]: p["caracteristiques"] for p in bib.lignes() if p["cle"] in ("IPE400", "HEA300", "IPE160")}
M = {p["cle"]: p["caracteristiques"] for p in bib.lignes_aciers()}
print(f"\n{'portiques':>9} {'barres':>7} {'combinaisons':>13} {'analyse':>9} {'vérif. EC3':>11} {'maquette':>9} {'maillage':>9} {'plans ens.':>11}")
for n in (5, 20, 60):
    m = g.portiques(ModeleStructure(), 20, 6, 8, "HEA300", "IPE400", "S235", "Encastrement", n, 5, "IPE160", 7)
    m.cas = [CasCharge(id="G", poids_propre=True)]
    m = climat.generer(m, climat.Reglages(vb=24, sk=0.5, origine="mesure", directions=("+X", "+Y"), cpi=(0.2,))).modele
    m.combinaisons = combinaisons.generer(m)
    t = [time.perf_counter()]
    r = analyser(m, P, M)
    t.append(time.perf_counter())
    verifier_modele(m, r, P, M)
    t.append(time.perf_counter())
    d = modele_detail(m, P)
    t.append(time.perf_counter())
    for p in d.pieces:
        maillage(p)
    t.append(time.perf_counter())
    plans_ensemble(d, m, Options())
    t.append(time.perf_counter())
    e = [b - a for a, b in zip(t, t[1:], strict=False)]
    print(f"{n:>9} {len(m.barres):>7} {len(m.combinaisons):>13} {e[0]:>7.1f} s {e[1]:>9.1f} s {e[2]:>7.1f} s {e[3]:>7.1f} s {e[4]:>9.1f} s", flush=True)
