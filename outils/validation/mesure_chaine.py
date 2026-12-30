"""Mesure de l'enchaînement automatique sur un bâtiment à étages de taille choisie.

Lancement : python mesure_chaine.py 6 4 5   (travées X, travées Y, niveaux). Écrit les durées de chaque étape et la mémoire de pointe."""

import resource
import sys
import tempfile
import time
from pathlib import Path

from charpente.donnees.catalogues import ApercuImport
from charpente.noyau import Noyau
from charpente.paths import Emplacements
from charpente.sections import bibliotheque as bib
from charpente.structure import surfaces
from charpente.structure.modele import Appui, Barre, CasCharge, ChargeSurface, ModeleStructure, ParametresBarre, Point, Surface


def batiment(nx: int, ny: int, nz: int) -> ModeleStructure:
    """Travées de 6 × 5 m, trois solives par travée, étages de 3,5 m, croix de contreventement en façade."""
    m = ModeleStructure(type_analyse="espace")
    p = lambda i, j, k: f"N{i}_{j}_{k}"  # noqa: E731
    m.points = [Point(id=p(i, j, k), x=2.0 * i, y=5.0 * j, z=3.5 * k) for k in range(nz + 1) for j in range(ny + 1) for i in range(3 * nx + 1) if k or i % 3 == 0]
    art = {"relache_i": ["My", "Mz"], "relache_j": ["My", "Mz"]}
    b = lambda i, a, z, s, n, **o: m.barres.append(Barre(id=i, i=a, j=z, profil=s, materiau="S355", nature=n, **o))  # noqa: E731
    for k in range(1, nz + 1):
        for j in range(ny + 1):
            for i in range(nx + 1):
                b(f"P{i}_{j}_{k}", p(3 * i, j, k - 1), p(3 * i, j, k), "HEB260", "Poteau")
            for i in range(nx):
                b(f"X{i}_{j}_{k}", p(3 * i, j, k), p(3 * i + 3, j, k), "IPE400", "Poutre")
        for j in range(ny):
            for i in range(3 * nx + 1):
                b(f"S{i}_{j}_{k}", p(i, j, k), p(i, j + 1, k), "IPE270", "Solive", **art)
    m.appuis = [Appui(point=p(3 * i, j, 0), bloques=["dx", "dy", "dz", "rx", "ry", "rz"]) for i in range(nx + 1) for j in range(ny + 1)]
    for i in (0, nx):
        for k in range(1, nz + 1):
            b(f"CV{i}_{k}", p(3 * i, 0, k - 1), p(3 * i, 1, k), "CHS139.7x5", "Contreventement", **art)
    m.cas = [CasCharge(id="G", poids_propre=True), CasCharge(id="Q", nature="Exploitation", categorie="B : bureaux")]
    for k in range(1, nz + 1):
        m.surfaces.append(Surface(id=f"N{k}", barres=surfaces.niveau(m, 3.5 * k), categorie="B : bureaux", charges=[ChargeSurface(cas="G", q=-3.5, libelle="plancher", origine="mesure"), ChargeSurface(cas="Q", q=-3, libelle="bureaux", origine="mesure")]))
    m.verifications = [ParametresBarre(barre=x.id, deversement="empeche", fleche_z=250, origine_fleche="mesure") for x in m.barres if x.nature in ("Poutre", "Solive")]
    return m


def main():
    nx, ny, nz = (int(x) for x in sys.argv[1:4])
    n = Noyau(Emplacements(Path(tempfile.mkdtemp())), sauvegarde_auto=False)
    n.catalogues.importer("profil", ApercuImport(bib.lignes()), bib.SOURCE)
    n.catalogues.importer("materiau", ApercuImport(bib.lignes_aciers()), bib.SOURCE_ACIERS)
    m = batiment(nx, ny, nz)
    cles = {x["cle"] for x in bib.lignes()}
    tube = next(c for c in sorted(cles) if c.startswith("CHS139.7") or c.startswith("CHS139,7"))
    for b in m.barres:
        b.profil = tube if b.nature == "Contreventement" else b.profil
    pid = n.projets.creer(reference="MESURE", designation="Mesure").id
    t = time.perf_counter()
    d = surfaces.derivees(m)
    print(f"{len(m.barres)} barres, {len(m.points)} points ; {len(d)} charges reportées en {time.perf_counter() - t:.2f} s")
    n.structure.enregistrer(pid, m)
    a = n.automatisation
    jusqu_a = sys.argv[4] if len(sys.argv) > 4 else "rapport"
    t = time.perf_counter()
    cr = a.executer(pid, jusqu_a)
    print(f"Premier passage : {time.perf_counter() - t:.1f} s ; {cr.arret or 'sans arrêt'}")
    print("  " + " ; ".join(f"{c} {s:.1f} s" for c, s in cr.faites))
    t = time.perf_counter()
    a.etat(pid)
    print(f"Lecture de l'état : {time.perf_counter() - t:.2f} s")
    x = n.structure.charger(pid)
    x.verifications[0].fleche_z = 300
    n.structure.enregistrer(pid, x)
    t = time.perf_counter()
    cr = a.executer(pid, jusqu_a)
    print(f"Après un changement de limite de flèche : {time.perf_counter() - t:.1f} s, refait : {[c for c, _ in cr.faites]}")
    t = time.perf_counter()
    cr = a.executer(pid, jusqu_a)
    print(f"Sans changement : {time.perf_counter() - t:.1f} s, refait : {[c for c, _ in cr.faites]}")
    print(next(e.resume for e in a.etat(pid) if e.etape.code == "barres"))
    print(f"Mémoire de pointe : {resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024:.0f} Mo")


if __name__ == "__main__":
    main()
