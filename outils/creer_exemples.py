"""Projets d'exemple, entièrement fictifs, produits par le logiciel lui-même et exportés pour être importés sur un poste (Projets > Importer un projet).

python outils/creer_exemples.py <dossier>. Les fichiers .ccproj ne vont jamais dans le dépôt."""

import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "src"))

NOTE = "Valeurs d'exemple, à remplacer"


def exemples():
    from charpente.conception.programme import Programme

    commun = dict(origine_site=NOTE, origine_charges=NOTE, vb=26, sk=0.5)
    # massifs fictifs : sans leurs cotes, l'ancrage des tiges ne peut pas être vérifié et les pieds restent « incomplets ». EXEMPLE-2 et EXEMPLE-3 n'en avaient pas jusqu'à la 0.14.0
    massif = dict(massif_x=1400, massif_y=1200, massif_h=800, ancrage_hef=400, ancrage_tete=2.2, armature_fendage=True)
    return [
        ("EXEMPLE-1", "Petit hall 8 × 10 m, pieds encastrés", Programme(longueur=10, nefs=[8], portiques=3, hauteur=4, pied="Encastrement", **massif, **commun)),
        ("EXEMPLE-2", "Hall 12 × 15 m, pieds articulés, séisme", Programme(longueur=15, nefs=[12], portiques=4, hauteur=5, **massif, **commun)),
        ("EXEMPLE-3", "Hall à fermes 18 × 24 m", Programme(longueur=24, nefs=[18], portiques=5, hauteur=6, ossature="treillis", **massif, **commun)),
    ]


def main(cible: Path) -> None:
    from charpente.conception.atelier import compte_rendu, concevoir
    from charpente.noyau import Noyau
    from charpente.paths import Emplacements
    from charpente.sections import bibliotheque as bib
    from charpente.structure import seisme as si
    from charpente.structure.modele import Fondation, Sol

    cible.mkdir(parents=True, exist_ok=True)
    L, A = bib.lignes(), bib.lignes_aciers()
    P, F = {p["cle"]: p["caracteristiques"] for p in L}, {p["cle"]: p["famille"] for p in L}
    M = {(p.get("cle") or p["designation"].replace(" ", "")): p["caracteristiques"] for p in A}
    with tempfile.TemporaryDirectory() as td:
        n = Noyau(Emplacements(Path(td)), sauvegarde_auto=False)
        n.definir_parametre("utilisateur", "Exemple")
        for p in L:
            n.catalogues.enregistrer("profil", p["designation"], p["caracteristiques"], "Bibliothèque européenne", p["famille"])
        for p in A:
            n.catalogues.enregistrer("materiau", p["designation"], p["caracteristiques"], "Bibliothèque européenne")
        s = n.structure
        for ref, nom, prog in exemples():
            t = time.time()
            c = concevoir(prog, P, M, F)
            m = c.modele
            m.conception = compte_rendu(c, P)
            if "séisme" in nom:
                m = si.generer(m, P, M, si.Spectre(1.5, *si.SOLS[1]["B"]), NOTE, True).modele
            m.sols = [Sol(id="S1", description="Sable moyen, fictif", gamma=18, phi=32, c=0, delta=30, E=25, nu=0.3, origine=NOTE)]
            pid = n.projets.creer(reference=ref, designation=nom).id
            s.enregistrer(pid, m)
            refus = s.dimensionner_fondations(pid, Fondation(id="F0", points=["-"], sol="S1", Bx=0.5, By=0.5, h=0.3, D=1.0, ax=0.3, ay=0.3, hf=0.5, tassement=25))
            etats = {k: sorted({x.etat for x in v.values()}) for k, v in (("barres", s.verifications(pid)), ("assemblages", s.assemblages(pid)), ("fondations", s.fondations(pid)))}
            n.rapports.generer(pid, "pdf")
            f = n.projets.exporter(pid, cible / f"{ref}.ccproj")
            print(f"{f.name} : {nom}, {c.masse:.0f} kg, {etats}, refus {refus}, {time.time() - t:.0f} s", flush=True)
        n.fermer()


if __name__ == "__main__":
    main(Path(sys.argv[1]))
