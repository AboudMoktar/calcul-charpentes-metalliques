"""Mesure du bâtiment à étages généré, de la création aux plans, par taille.

    python outils/validation/mesure_batiment.py sortie.json 500 5000 10000 [--ordre 1|2] [--limite 3600]

Chaque taille tourne dans un processus neuf. Une étape qui dépasse la limite est notée « non terminée », jamais estimée."""

import argparse
import json
import math
import os
import platform
import subprocess
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

RACINE = Path(__file__).parents[2]
sys.path[:0] = [str(RACINE / "src"), str(Path(__file__).parent)]

ETAPES = ("combinaisons", "controle", "analyse", "descente", "barres", "proposition", "plans", "rapport")


GRAND = {"systeme": "portiques", "plancher": "aucun", "poteau": "HEM300", "poutre": "HEB360", "longeron": "HEB360"}  # avec des palées en façade seulement, un bâtiment de 100 m flambe sous le vent, à juste titre


def cotes(cible: int) -> tuple[int, int, int]:
    """Travées X, travées Y et niveaux dont le bâtiment approche `cible` barres ; 681 barres pour toute cible sous 1 500."""
    nz = 3 if cible < 1500 else 6 if cible < 7500 else 8
    if nz == 3:
        return 8, 5, 3
    t = cible / nz / 4.3
    ny = max(2, round(math.sqrt(t / 1.6)))
    return max(2, round(t / ny)), ny, nz


def une_taille(cible: int, ordre: int, sortie: Path) -> None:
    import batiment_etages as ref
    from performances import memoire_maximale

    from charpente.donnees.catalogues import ApercuImport
    from charpente.noyau import Noyau
    from charpente.paths import Emplacements
    from charpente.sections import bibliotheque as bib
    from charpente.structure import etages
    from charpente.structure.modele import ModeleStructure

    r = {"cible": cible, "ordre": ordre, "secondes": {}, "memoire_mo": {}}

    def mesure(nom, f):
        r["en_cours"] = nom
        sortie.write_text(json.dumps(r, ensure_ascii=False))
        t = time.perf_counter()
        x = f()
        r["secondes"][nom] = round(time.perf_counter() - t, 2)
        r["memoire_mo"][nom] = round(memoire_maximale())
        r.pop("en_cours")
        sortie.write_text(json.dumps(r, ensure_ascii=False))
        return x

    n = Noyau(Emplacements(Path(tempfile.mkdtemp())), sauvegarde_auto=False)
    n.catalogues.importer("profil", ApercuImport(bib.lignes()), bib.SOURCE)
    n.catalogues.importer("materiau", ApercuImport(bib.lignes_aciers()), bib.SOURCE_ACIERS)
    nx, ny, nz = cotes(cible)
    b = ref.batiment(travees_x=[6.0] * nx, travees_y=[5.0] * ny, hauteurs=[3.5] + [3.2] * (nz - 1), **(GRAND if nz > 3 else {"poteau": "HEB300"}), tremies=[], zones=[], maintien="Bac fixé, mesure", fleche=250, origine_fleche="mesure")
    m, _ = mesure("generation", lambda: etages.generer(ModeleStructure(), b))
    m.options.second_ordre = ordre == 2
    mesure("aplombs_et_combinaisons", lambda: etages.preparer(m, *n.structure.catalogues(m)))
    r["composition"] = {"travees_x": nx, "travees_y": ny, "niveaux": nz, "barres": len(m.barres), "par_nature": dict(Counter(x.nature for x in m.barres)), "points": len(m.points), "cas": len(m.cas), "combinaisons": len(m.combinaisons), "surfaces": len(m.surfaces)}
    pid = n.projets.creer(reference="MESURE", designation="Mesure").id
    mesure("enregistrer", lambda: n.structure.enregistrer(pid, m))
    a = n.automatisation
    r["statuts"] = {}
    for e in ETAPES:
        cr = mesure(e, lambda e=e: a.executer(pid, e))
        x = next(y for y in a.etat(pid) if y.etape.code == e)
        r["statuts"][e] = [x.statut, x.resume, cr.arret or ""]
    x = n.structure.charger(pid)
    v = next(y for y in x.verifications if y.fleche_z)
    v.fleche_z = 300
    n.structure.enregistrer(pid, x)
    mesure("recalcul_apres_une_fleche", lambda: a.executer(pid, "barres"))
    sortie.write_text(json.dumps(r, ensure_ascii=False))


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("sortie", type=Path)
    p.add_argument("tailles", type=int, nargs="+")
    p.add_argument("--ordre", type=int, default=2)
    p.add_argument("--limite", type=int, default=3600)
    p.add_argument("--une", action="store_true")
    a = p.parse_args()
    if a.une:
        return une_taille(a.tailles[0], a.ordre, a.sortie)
    tout = {"machine": f"{platform.platform()}, {os.cpu_count()} processeurs logiques, Python {platform.python_version()}", "tailles": []}
    for t in a.tailles:
        f, x = tempfile.mkstemp()
        os.close(f)
        x = Path(x)
        try:
            c = subprocess.run([sys.executable, __file__, str(x), str(t), "--ordre", str(a.ordre), "--une"], timeout=a.limite, capture_output=True, text=True)
            fin = "terminé" if c.returncode == 0 else f"arrêt, code {c.returncode} : {c.stderr.strip().splitlines()[-1] if c.stderr.strip() else 'sans message (mémoire ?)'}"
        except subprocess.TimeoutExpired:
            fin = f"non terminé en {a.limite} s"
        tout["tailles"].append({**json.loads(x.read_text() or "{}"), "fin": fin})
        a.sortie.write_text(json.dumps(tout, ensure_ascii=False, indent=1))
        print(t, fin, flush=True)


if __name__ == "__main__":
    main()
