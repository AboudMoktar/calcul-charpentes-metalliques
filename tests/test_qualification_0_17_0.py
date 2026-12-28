"""Version 0.17.0 : grandes structures, affichage des résultats réels, rapports complets, cornières comprimées, D23 et D62."""

import gzip
import importlib.util
import math
from pathlib import Path

import numpy as np
import pytest

from charpente.domaine.erreurs import DonneesInvalides
from charpente.normes import ec3_barres as ec
from charpente.sections import bibliotheque as bib
from charpente.structure import analytique, nonlineaire, solveur
from charpente.structure.modele import Appui, Assemblage, Barre, CasCharge, ChargePoint, Combinaison, ModeleStructure, ParametresBarre, Point
from charpente.structure.resultats import analyser
from charpente.structure.verification import boulons_par_aile, section_du_catalogue, verifier_modele

R = Path(__file__).parents[1]
P = {x["cle"]: x["caracteristiques"] for x in bib.lignes()}
M = {x["cle"]: x["caracteristiques"] for x in bib.lignes_aciers()}


def _outil(nom):
    spec = importlib.util.spec_from_file_location(nom, R / "outils" / "validation" / f"{nom}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


@pytest.fixture(scope="module")
def grand():
    """Ossature à plusieurs niveaux de la campagne de performances, environ 1 000 barres."""
    m = _outil("performances").ossature(1000)
    return m, analyser(m, P, M)


# ------------------------------------------------------------------ modèle


def test_recherche_par_identifiant_apres_modification():
    """Le rang gardé d'un point ou d'une barre n'est jamais cru sur parole."""
    m = ModeleStructure(points=[Point(id=f"N{k}", x=k) for k in range(5)], barres=[Barre(id=f"B{k}", i=f"N{k}", j=f"N{k + 1}") for k in range(4)])
    assert m.point("N3").x == 3
    m.points = m.points[1:]  # les rangs glissent
    assert m.point("N3").x == 3
    m.renommer("point", "N3", "A")
    assert m.point("A").x == 3 and m.longueur(m.barre("B2")) == 1
    with pytest.raises(DonneesInvalides, match="introuvable"):
        m.point("N3")
    m.points.insert(0, Point(id="N9", x=9))
    assert m.point("N9").x == 9 and m.point("A").x == 3
    c = m.model_copy(deep=True)
    c.point("A").x = 7
    assert m.point("A").x == 3 and c.point("A").x == 7


def test_croisements_et_raccords_cherches_sans_limite_de_taille(grand):
    """Jusqu'à la 0.16.0, la recherche renonçait au-delà de 3 000 barres. Résultat identique à un parcours complet."""
    m = _outil("performances").ossature(4000)
    z = max(p.z for p in m.points)
    m.points += [Point(id="X1", x=1, y=1, z=z), Point(id="X2", x=1, y=6.5, z=z), Point(id="X3", x=0.2, y=3, z=z), Point(id="X4", x=2, y=3, z=z), Point(id="X5", x=3, y=0.02, z=z)]
    m.barres += [Barre(id="Q1", i="X1", j="X2", profil="IPE240", materiau="S355"), Barre(id="Q2", i="X3", j="X4", profil="IPE240", materiau="S355"), Barre(id="Q3", i="X5", j="X1", profil="IPE240", materiau="S355")]
    assert len(m.barres) > 3000
    t = " ".join(c.texte for c in analytique.controler(m, P, M))
    assert "1 croisement(s) de barres non reliées : Q1 et Q2" in t and "X5 passe à 20 mm de PX0.0." in t and "trop grande" not in t


def test_un_defaut_commun_a_mille_barres_tient_dans_un_message(grand):
    m, _ = grand
    with pytest.raises(DonneesInvalides) as e:
        analytique.construire(m, {}, M)
    assert len(e.value.problemes) == analytique.MONTRES + 1 and f"{len(m.barres) - analytique.MONTRES} autre(s)" in e.value.problemes[-1]


def test_ossature_instable_reconnue_sans_attendre():
    """Une grande ossature qui flambe est refusée, avec les nœuds en cause. En 0.16.0, la recherche de sa forme durait 283 s à 5 000 barres."""
    m = _outil("performances").ossature(1000)
    m.barres = [b for b in m.barres if b.nature != "Contreventement" or b.id.startswith("CX")]
    a = analytique.construire(m, P, M, 4)
    f = np.array([{"G": 4.0, "Q": 4.0}.get(c.id, 0.0) for c in m.cas])
    with pytest.raises(solveur.Instabilite) as e:
        nonlineaire.combinaison(a, f, True, set())
    assert e.value.nature == solveur.Diagnostic.INSTABLE and e.value.noeuds


# ------------------------------------------------------------------ résultats groupés


def test_lecture_groupee_identique_a_la_lecture_barre_par_barre(grand):
    m, r = grand
    barres = list(r._t)[::7]
    els, elu = r.sources("ELS"), r.sources("ELU")
    g = r.fleches_groupees(barres, els)
    for i, b in enumerate(barres):
        f = r.fleches(b, els)
        for k in g:
            assert abs(g[k][i]) == pytest.approx(abs(f[k].valeur), abs=1e-12)
    t, bornes = r._rang(barres)
    bas, haut = r.valeurs_extremes(elu, "My", t, 11)
    env = r.enveloppes(elu, barres)
    for i, b in enumerate(barres):
        q = slice(bornes[i], bornes[i + 1])
        assert haut[q].max() <= env[b]["My"][1].valeur + 1e-9 and bas[q].min() >= env[b]["My"][0].valeur - 1e-9
        assert haut[q].max() == pytest.approx(max(r.efforts(s, b, 11)["My"].max() for s in elu), rel=1e-2, abs=0.5)


def test_contrainte_affichee_calculee_a_la_main():
    """Console IPE 300 de 3 m, 10 kN en bout et 50 kN de traction : σ = N/A + F·L/Wel,y."""
    m = ModeleStructure(points=[Point(id="A", x=0), Point(id="B", x=3)], barres=[Barre(id="P", i="A", j="B", profil="IPE300", materiau="S235")], appuis=[Appui(point="A", bloques=["dx", "dy", "dz", "rx", "ry", "rz"])],
                        cas=[CasCharge(id="Q")], charges_points=[ChargePoint(cas="Q", point="B", fz=-10, fx=50)], combinaisons=[Combinaison(id="ELU1", facteurs={"Q": 1.5}, origine="essai")])
    from charpente.interface.couleurs import par_contrainte

    r = analyser(m, P, M)
    _, _, legende, valeurs = par_contrainte(m, r, P)
    main = 1.5 * (50e3 / 5381 + 10e3 * 3000 / 557.1e3)  # catalogue : A = 53,81 cm², Wel,y = 557,1 cm³
    assert valeurs["P"][0] == pytest.approx(main, rel=2e-3) and valeurs["P"][1] == "ELU1"
    sans = {**P, "IPE300": {k: v for k, v in P["IPE300"].items() if k != "Wely"}}
    couleurs, _, legende, valeurs = par_contrainte(m, r, sans)
    assert not couleurs and not valeurs and legende[-1][1] == "Non calculé : 1"  # jamais colorée comme si elle l'était


# ------------------------------------------------------------------ cornières comprimées, BB.1.2(1)B


def test_corniere_par_une_aile_a_la_main():
    """L 80×80×8 S235 de 2 m, deux boulons à chaque bout. À la main, EN 1993-1-1, BB.1.2(1)B et 6.3.1, courbe b."""
    s, a, k = section_du_catalogue("L80X80X8", P["L80X80X8"]), ec.Acier("S235", 235, 360, 210000, 81000), ec.Coefficients()
    c = ec.corniere_par_une_aile(s, a, k, 2000.0, 60e3, 2, "ELU1", "etabli", "goussets rigides, essai", True)  # 0.17.1 : le maintien des bouts est à déclarer
    assert ec.corniere_par_une_aile(s, a, k, 2000.0, 60e3, 2, "ELU1").taux is None
    l1 = math.pi * math.sqrt(210000 / 235)
    iv, iy = 15.5, 24.3  # mm, catalogue : L 80×80×8, iv = 1,55 cm ; iy = 2,43 cm
    eff = max(0.35 + 0.7 * 2000 / iv / l1, 0.50 + 0.7 * 2000 / iy / l1)
    phi = 0.5 * (1 + 0.34 * (eff - 0.2) + eff**2)
    Nb = 1227 * 235 / (phi + math.sqrt(phi**2 - eff**2))  # A = 12,27 cm²
    assert c.taux == pytest.approx(60e3 / Nb, rel=0.01) and c.source == "ELU1"
    un, zero = (ec.corniere_par_une_aile(s, a, k, 2000.0, 60e3, n) for n in (1, 0))
    assert un.taux is None and "6.2.9" in un.motif and zero.taux is None and "non définies" in zero.motif


def test_corniere_suivie_jusqu_au_modele():
    m = ModeleStructure(points=[Point(id="A", x=0), Point(id="B", x=2)], barres=[Barre(id="D", i="A", j="B", profil="L80X80X8", materiau="S235", relache_i=["My", "Mz"], relache_j=["My", "Mz"])],
                        appuis=[Appui(point="A", bloques=["dx", "dy", "dz", "rx"]), Appui(point="B", bloques=["dy", "dz"])], type_analyse="espace", cas=[CasCharge(id="Q")],
                        charges_points=[ChargePoint(cas="Q", point="B", fx=-40)], combinaisons=[Combinaison(id="ELU1", facteurs={"Q": 1.5}, origine="essai")])
    r = analyser(m, P, M)
    etat = lambda: verifier_modele(m, r, P, M)["D"]  # noqa: E731
    assert etat().etat == "Incomplet"
    cotes = {"tg": 10, "bg": 160, "n": 2, "e1": 40, "p1": 50, "e2": 35, "a": 4, "ls": 150}
    m.assemblages = [Assemblage(id="G1", type="gousset", barre="D", bout="i", cotes=cotes)]
    assert boulons_par_aile(m) == {} and etat().etat == "Incomplet"  # un seul bout défini ne suffit pas
    m.assemblages = [*m.assemblages, Assemblage(id="G2", type="gousset", barre="D", bout="j", cotes={**cotes, "n": 1})]
    assert boulons_par_aile(m) == {"D": 1} and etat().etat == "Incomplet"
    m.assemblages[1].cotes = cotes
    # 0.17.1 : deux boulons ne suffisent plus. Il faut des membrures aux deux bouts, et un maintien déclaré et justifié
    v = etat()
    assert v.etat == "Incomplet" and "n'arrive pas sur une autre barre" in next(c for c in v.controles if c.code == "corniere_excentree").motif
    m.points += [Point(id="A1", x=0, z=-1), Point(id="B1", x=2, z=-1)]
    m.barres += [Barre(id="M1", i="A1", j="A", profil="HEA200", materiau="S235"), Barre(id="M2", i="B1", j="B", profil="HEA200", materiau="S235")]
    m.appuis += [Appui(point="A1", bloques=["dx", "dy", "dz", "rx", "ry", "rz"]), Appui(point="B1", bloques=["dy", "dz", "rx", "ry", "rz"])]
    r = analyser(m, P, M)
    etat = lambda: verifier_modele(m, r, P, M)["D"]  # noqa: E731
    v = etat()
    assert v.etat == "Incomplet" and "rotation des bouts inconnu" in next(c for c in v.controles if c.code == "corniere_excentree").motif
    m.verifications = [ParametresBarre(barre="D", maintien_bouts="etabli", origine_maintien="membrures HEA 200, note N1")]
    v = etat()
    assert v.etat == "Contrôles satisfaits" and next(c for c in v.controles if c.code == "corniere_excentree").taux > 0.3 and any("rotation des bouts" in x and "note N1" in x for x in v.reserves)


def test_defaut_en_arc_non_introduit_jamais_passe_sous_silence():
    """EN 1993-1-1, 5.3.2(6) : poteau encastré, NEd = 0,4·Ncr au second ordre. Il reste « Incomplet » ; à 0,2·Ncr, ou articulé aux deux bouts, la clause ne s'applique pas."""
    from charpente.structure.modele import OptionsAnalyse

    s = section_du_catalogue("HEA200", P["HEA200"])
    Ncr = math.pi**2 * 210000 * s.c.Iz / 6000**2 / 1e3

    def poteau(part, libre=()):
        m = ModeleStructure(points=[Point(id="A", x=0), Point(id="B", x=0, z=6)], barres=[Barre(id="C", i="A", j="B", profil="HEA200", materiau="S355", relache_j=list(libre))], type_analyse="espace",
                            appuis=[Appui(point="A", bloques=["dx", "dy", "dz", "rz"] if libre else ["dx", "dy", "dz", "rx", "ry", "rz"]), Appui(point="B", bloques=["dx", "dy"])], cas=[CasCharge(id="Q")],
                            charges_points=[ChargePoint(cas="Q", point="B", fz=-part * Ncr)], combinaisons=[Combinaison(id="ELU1", facteurs={"Q": 1.0}, origine="essai")], options=OptionsAnalyse(second_ordre=True))
        v = verifier_modele(m, analyser(m, P, M), P, M)["C"]
        return v.etat, next(c for c in v.controles if c.code == "defaut_en_arc")

    etat, c = poteau(0.4)
    assert etat == "Incomplet" and c.etat == "non_traite"
    etat, c = poteau(0.2)
    assert etat == "Contrôles satisfaits" and c.remplie and c.taux is None  # 0.17.1 : la condition est toujours écrite, remplie ou non
    etat, c = poteau(0.4, ("My", "Mz"))
    assert c.etat == "non_applicable"


# ------------------------------------------------------------------ D23


def test_d23_jamais_au_dela_de_l_equilibre():
    """Platine sous deux moments : la formule reste sous la meilleure répartition admissible, trouvée par programmation linéaire."""
    d = _outil("d23_equilibre")
    x = [v[2] for v in d.comparer(40)]
    assert len(x) >= 120 and max(x) <= 1.0


def test_d23_essais_de_laboratoire_publies():
    """Quatre essais menés à la rupture sous My et Mz (Advanced Steel Construction, 2020) : la limite du logiciel, avec les résistances mesurées, reste très en dessous."""
    for essai, _, mz, limite, _ in _outil("d23_equilibre").essais_publies():
        assert limite < mz / 5, essai


# ------------------------------------------------------------------ rapports


def test_note_complete_et_classeur_sans_ligne_perdue(noyau, tmp_path):
    from openpyxl import load_workbook
    import pypdfium2 as pdfium

    from charpente.donnees.catalogues import ApercuImport
    from charpente.rapports import tableurs

    c = noyau.catalogues
    c.importer("profil", ApercuImport([x for x in bib.lignes() if x["cle"] in ("HEB300", "HEB260", "HEB220", "IPE400", "IPE300", "IPE240", "SHS120X120X5H")]), bib.SOURCE)
    c.importer("materiau", ApercuImport(bib.lignes_aciers()), bib.SOURCE_ACIERS)
    pid = noyau.projets.creer(reference="G", designation="Grande").id
    m = _outil("performances").ossature(500)
    noyau.structure.enregistrer(pid, m)
    noyau.structure.analyser(pid)
    texte = lambda f: "\n".join(p.get_textpage().get_text_range() for p in pdfium.PdfDocument(f))  # noqa: E731
    court, long = (noyau.rapports.generer(pid, "pdf", x) for x in (False, True))
    t, u = texte(court), texte(long)
    assert "voir le rapport complet" in t and "Annexes" not in t
    fin = u[u.index("Annexes : tableaux complets"):]
    assert "tableau complet en annexe" in u and all(b.id in fin for b in m.barres) and "Réactions d'appui" in fin
    lignes = [[k, float(k), "=1"] for k in range(25_000)]
    f = tableurs.excel({"Grand": (["a", "b", "c"], lignes), "Petit": (["x"], [["y"]])}, tmp_path / "g.xlsx")
    w = load_workbook(f, read_only=True)
    assert w.sheetnames == ["Grand", "Petit"]
    lus = list(w["Grand"].iter_rows(values_only=True))
    assert len(lus) == 25_001 and lus[-1] == (24_999, 24_999.0, "'=1")


def test_feuille_excel_pleine_continuee(tmp_path, monkeypatch):
    from openpyxl import load_workbook

    from charpente.rapports import tableurs

    monkeypatch.setattr(tableurs, "LIGNES_FEUILLE", 100)
    monkeypatch.setattr(tableurs, "ALLEGE", 50)
    w = load_workbook(tableurs.excel({"Efforts": (["n"], [[k] for k in range(250)])}, tmp_path / "e.xlsx"), read_only=True)
    assert w.sheetnames == ["Efforts", "Efforts (2)", "Efforts (3)"]
    assert [x[0] for n in w.sheetnames for x in list(w[n].iter_rows(values_only=True))[1:]] == list(range(250))


# ------------------------------------------------------------------ bibliothèque de références


def test_sept_structures_modelisees_deux_fois():
    """Géométrie, poids propre, neige projetée, températures, tassements, appuis élastiques, liaisons semi-rigides, bras rigides, second ordre et fréquences : le modèle OpenSees a été écrit à part, sans rien reprendre du logiciel. Ses résultats sont enregistrés."""
    import json

    b = _outil("modeles_independants")
    lignes = b.comparer(b.logiciel(), json.loads((R / "tests" / "opensees" / "independants.json").read_text()))
    assert len(lignes) > 300 and {x[0] for x in lignes} == set(b.DESCRIPTIONS)
    assert not [x for x in lignes if x[4] > x[5]]


def test_d63_tassement_sans_effort():
    """Portique à deux articulations : le tassement vertical d'un pied ne crée aucun effort. L'arrondi de ses réactions, 1e-13 kN, faisait refuser l'analyse."""
    from charpente.structure.modele import DeplacementImpose

    m = ModeleStructure(points=[Point(id="A", x=0), Point(id="B", x=0, z=5), Point(id="C", x=8, z=6.6), Point(id="D", x=16, z=5), Point(id="F", x=16)],
                        barres=[Barre(id=i, i=a, j=b, profil="HEA200", materiau="S355") for i, a, b in (("P", "A", "B"), ("V", "B", "C"), ("W", "C", "D"), ("Q", "F", "D"))],
                        appuis=[Appui(point=p, bloques=["dx", "dy", "dz"]) for p in "AF"], cas=[CasCharge(id="G", poids_propre=True), CasCharge(id="T")], deplacements_imposes=[DeplacementImpose(cas="T", point="F", dz=-12)])
    r = analyser(m, P, M)
    assert np.abs(r.reactions_noeuds("T")).max() < 1e-9 and r.deplacement_noeuds("T")[r.points.index("F"), 2] == pytest.approx(-0.012)
    # hyperstatique : le même tassement met la structure en effort, et l'équilibre reste contrôlé
    m.appuis = [Appui(point=p, bloques=["dx", "dy", "dz", "rx", "ry", "rz"]) for p in "AF"]
    assert np.abs(analyser(m, P, M).reactions_noeuds("T")).max() > 0.5  # 0,75 kN.m aux pieds


def test_analyse_interrompue_sans_resultat_puis_reprise(noyau):
    """L'analyse annonce sa progression, s'arrête entre deux combinaisons, n'enregistre rien, et donne ensuite le même résultat qu'une analyse d'une traite."""
    import json

    from charpente.domaine.erreurs import Interrompu

    m = ModeleStructure.model_validate(json.loads(gzip.decompress((R / "demonstrations" / "0.16.0" / "EXEMPLE-1.modele.json.gz").read_bytes()))["modele"])
    m.combinaisons, m.selection = m.combinaisons[:6], None
    m.options = m.options.model_copy(update={"second_ordre": True, "charge_critique": True})
    n = noyau
    for x in bib.lignes():
        n.catalogues.enregistrer("profil", x["designation"], x["caracteristiques"], "Bibliothèque", x["famille"])
    for x in bib.lignes_aciers():
        n.catalogues.enregistrer("materiau", x["designation"], x["caracteristiques"], "Bibliothèque")
    pid = n.projets.creer(reference="ARRET", designation="Essai").id
    n.structure.enregistrer(pid, m)
    vus = []

    def coupe(i, total):
        vus.append((i, total))
        if i >= 3:
            raise Interrompu("Travail interrompu.")

    with pytest.raises(Interrompu):
        n.structure.analyser(pid, coupe)
    assert vus[-1] == (3, 12) and n.structure.derniere(pid) is None and n.structure.etat(pid) == "absente"
    vus.clear()
    r = n.structure.analyser(pid, lambda i, t: vus.append((i, t)))
    assert [i for i, _ in vus] == [1, 2, 3, 4, 5, 6, 6, 7, 8, 9, 10, 11] and n.structure.etat(pid) == "à jour"
    assert np.array_equal(r.extremites, analyser(m, *n.structure.catalogues(m)).extremites)


def test_memoire_insuffisante_dite_et_calcul_sur_place(noyau, monkeypatch):
    """Sans mémoire pour tous les processus, le calcul se fait dans un seul. Si elle manque encore, l'analyse le dit et n'enregistre rien."""
    from charpente import parallele
    from charpente.structure import resultats, service

    monkeypatch.setattr(parallele, "ouvriers", lambda: 2)
    monkeypatch.setattr(parallele, "memoire_disponible", lambda: 1000.0)
    monkeypatch.setattr(parallele, "ProcessPoolExecutor", lambda *a, **k: pytest.fail("aucun processus ne devait partir"))
    monkeypatch.setattr(parallele, "_bassin", None)
    assert parallele.repartir(len, [1] * 8, memoire=450.0) is None
    assert resultats._memoire_second(511_000) == pytest.approx(4800, rel=0.05)

    def plein(*a, **k):
        raise MemoryError

    monkeypatch.setattr(service, "analyser", plein)
    pid = noyau.projets.creer(reference="MEM", designation="Essai").id
    noyau.structure.enregistrer(pid, ModeleStructure(points=[Point(id="A", x=0)]))
    with pytest.raises(DonneesInvalides, match="Mémoire insuffisante"):
        noyau.structure.analyser(pid)
    assert noyau.structure.derniere(pid) is None


def test_memoire_du_poste_lue():
    from charpente import parallele

    assert 50 < parallele.memoire_disponible() < 1e7


def test_d66_aucun_processus_ne_survit_au_logiciel(tmp_path):
    """Logiciel tué en plein calcul : ses processus de calcul s'arrêtent. Ils restaient, avec leur mémoire, jusqu'à la fin de la session."""
    import os
    import subprocess
    import sys
    import time

    (tmp_path / "battement.py").write_text("""
import os, sys, time
def battre(dossiers):
    for _ in range(600):
        with open(os.path.join(dossiers[0], f"{os.getpid()}.txt"), "a") as f:
            f.write("x")
        time.sleep(0.05)
    return dossiers
if __name__ == "__main__":
    from charpente import parallele
    parallele.repartir(battre, [sys.argv[1]] * 16)
""")
    t = subprocess.Popen([sys.executable, str(tmp_path / "battement.py"), str(tmp_path)], env={**os.environ, "PYTHONPATH": str(R / "src"), "CHARPENTECALC_PROCESSUS": "2"})
    fin = time.monotonic() + 60
    while len(list(tmp_path.glob("*.txt"))) < 2 and time.monotonic() < fin:
        time.sleep(0.1)
    assert len(list(tmp_path.glob("*.txt"))) == 2
    t.kill()
    t.wait()
    time.sleep(3)
    taille = lambda: sum(f.stat().st_size for f in tmp_path.glob("*.txt"))  # noqa: E731
    avant = taille()
    time.sleep(1)
    assert taille() == avant


def test_outil_de_mesure_utilisable_sur_ce_systeme():
    """L'outil employait un module absent de Windows : ses mesures n'auraient pu être refaites sur un PC."""
    assert 20 < _outil("performances").memoire_maximale() < 1e6
