"""Chaîne complète : modèle, analyse, élément, moteur métier alimenté par les efforts, historique, rapport, export."""

import openpyxl
import pytest
from conftest import integrer
from test_plans_rapports import _texte
from test_structure import MATERIAUX, SECTIONS

from charpente.domaine.erreurs import DonneesInvalides
from charpente.domaine.statuts import NiveauResultat
from charpente.noyau import Noyau
from charpente.paths import Emplacements
from charpente.structure import generateurs
from charpente.structure.modele import APPUIS_USUELS, CasCharge, ChargeBarre, Combinaison, ModeleStructure
from charpente.structure.resultats import analyser


@pytest.fixture
def ossature(noyau):
    n = noyau
    n.catalogues.enregistrer("profil", "S", SECTIONS["S"], "Fictif", "TEST")
    n.catalogues.enregistrer("materiau", "M", MATERIAUX["M"], "Fictif")
    p = n.projets.creer(reference="ST", designation="Structure d'essai", statique="Hyperstatique")
    m = generateurs.poutre_continue(ModeleStructure(), [6, 6], "S", "M")
    m.cas = [CasCharge(id="G", origine="Fictif")]
    m.charges_barres = [ChargeBarre(cas="G", barre="P1", q1=-10)]
    m.combinaisons = [Combinaison(id="ELU1", facteurs={"G": 1.5}, origine="Fictif"), Combinaison(id="ELS1", type="ELS", facteurs={"G": 1}, origine="Fictif")]
    n.structure.enregistrer(p.id, m)
    return p.id


def _element(n, pid, **k):
    n.structure.synchroniser_elements(pid)
    e = n.projets.obtenir(pid).elements[0]
    n.projets.enregistrer_element(pid, e.id, **k)
    n.projets.valider_element(e.id, "Testeur")
    return e.id


def test_moteur_alimente_par_l_analyse(noyau, ossature, classeurs):
    n, pid = noyau, ossature
    integrer(n, classeurs, "M0001", sources={"x": "analyse.fleche_z", "y": ""})
    eid = _element(n, pid, parametres={"M0001.y": {"valeur": 0.0, "unite": "mm"}, "M0001.mode": {"valeur": "A", "unite": "-"}})
    _, r = n.calculs.calculer(pid, eid, moteurs=["M0001"])
    assert r[0].niveau == NiveauResultat.CALCUL_IMPOSSIBLE and "absente" in r[0].messages[0] and any("yperstatique" in a for a in r[0].avertissements)
    res = n.structure.analyser(pid)
    fleche = abs(res.fleches("P1", ["ELS1"])["fleche_z"].valeur) * 1000
    _, r = n.calculs.calculer(pid, eid, moteurs=["M0001"])
    assert r[0].entrees["x"].valeur == pytest.approx(fleche) and r[0].sorties["R"].valeur == pytest.approx(2 * fleche)
    assert "révision 1, ELS1 à x =" in r[0].entrees["x"].origine and not any("yperstatique" in a for a in r[0].avertissements)
    assert n.calculs.resultats(pid)[0].a_jour is True
    m = n.structure.charger(pid)
    m.charges_barres[0].q1 = -12
    n.structure.enregistrer(pid, m)
    assert n.structure.etat(pid) == "périmée" and n.calculs.resultats(pid)[0].a_jour is False


def test_analyse_perimee_si_le_catalogue_change(noyau, ossature):
    noyau.structure.analyser(ossature)
    assert noyau.structure.etat(ossature) == "à jour"
    noyau.catalogues.enregistrer("profil", "S", {**SECTIONS["S"], "Iy": {"valeur": 5000, "unite": "cm⁴"}}, "Fictif", "TEST")
    assert noyau.structure.etat(ossature) == "périmée"


def test_synchronisation_des_elements(noyau, ossature):
    n, pid = noyau, ossature
    eid = _element(n, pid)
    assert n.projets.obtenir(pid).elements[0].longueur == 12.0
    assert n.structure.synchroniser_elements(pid) == {"crees": [], "modifies": [], "orphelins": [], "conflits": []}
    m = n.structure.charger(pid)
    m.point("N3").x = 13
    n.structure.enregistrer(pid, m)
    assert n.structure.synchroniser_elements(pid)["modifies"] == ["P1"]
    e = n.projets.obtenir(pid).elements[0]
    assert e.id == eid and e.longueur == 13 and not e.valide  # à valider de nouveau
    m.supprimer_barre("P1")
    n.structure.enregistrer(pid, m)
    assert n.structure.synchroniser_elements(pid)["orphelins"] == ["P1"] and len(n.projets.obtenir(pid).elements) == 1


def test_revisions_versions_duplication_export(noyau, ossature, tmp_path):
    n, pid = noyau, ossature
    n.structure.analyser(pid)
    m = n.structure.charger(pid)
    assert n.structure.enregistrer(pid, m) == 1  # rien n'a changé
    v = n.projets.creer_version(pid, "v")
    m.charges_barres = []
    assert n.structure.enregistrer(pid, m) == 2
    n.projets.restaurer_version(pid, v)
    assert n.structure.revision(pid) == 3 and len(n.structure.charger(pid).charges_barres) == 1 and n.structure.etat(pid) == "à jour"
    d = n.projets.dupliquer(pid, "ST2")
    assert len(n.structure.charger(d.id).barres) == 1 and n.structure.etat(d.id) == "absente"
    f = n.projets.exporter(pid, tmp_path / "p.ccproj")
    autre = Noyau(Emplacements(tmp_path / "autre"), sauvegarde_auto=False)
    q = autre.projets.importer(f)
    assert autre.structure.revision(q.id) == 3 and autre.structure.derniere(q.id)[1].grandeur("My_abs", "P1")[0] == pytest.approx(1.5 * 10 * 36 / 8)
    autre.fermer()
    n.projets.mettre_corbeille(pid)
    n.projets.supprimer_definitivement(pid, "ST")
    assert n.structure.derniere(pid) is None


def test_rapport_avec_structure(noyau, ossature):
    n, pid = noyau, ossature
    t = _texte(n.rapports.generer(pid, "pdf"))
    assert "Analyse absente : aucun effort" in t
    n.structure.analyser(pid)
    t = _texte(n.rapports.generer(pid, "pdf"))
    for x in ("Modèle de structure et charges", "effets du second ordre", "ELU1", "-67,5", "Réactions d'appui", "Euler-Bernoulli"):
        assert x in t, x
    wb = openpyxl.load_workbook(n.rapports.generer(pid, "xlsx"))
    assert {"Points", "Barres", "Charges", "Combinaisons", "Efforts", "Réactions", "Analyse"} <= set(wb.sheetnames)
    my = [r for r in wb["Efforts"].iter_rows(values_only=True) if r[:3] == ("P1", "ELU", "My")][0]
    assert my[4] == pytest.approx(-67.5) and my[5] == "ELU1" and my[6] == pytest.approx(6)


@pytest.mark.parametrize("fabrique", [
    lambda: generateurs.portiques(ModeleStructure(), 12, 5, 6, "S", "S", "M"),
    lambda: generateurs.portiques(ModeleStructure(), 12, 5, 5, "S", "S", "M", pied="Encastrement"),
    lambda: generateurs.portiques(ModeleStructure(), 12, 5, 6, "S", "S", "M", pied="Encastrement", nombre=4, entraxe=6, profil_panne="S", pannes_par_versant=4),
    *(lambda g=g, k=k: generateurs.ferme(ModeleStructure(), 18, 1.5, k, g, "S", "S", "M") for g in ("Pratt", "Howe", "Warren") for k in (2, 8))])
def test_generateurs_donnent_une_structure_stable(fabrique):
    m = fabrique()
    m.cas = [CasCharge(id="G", poids_propre=True)]
    r = analyser(m, SECTIONS, MATERIAUX)
    lg = sum(m.longueur(b) for b in m.barres)
    assert r.reactions_noeuds("G")[:, 2].sum() == pytest.approx(lg * 40 * 9.81 / 1000)


def test_repeter_copie_appuis_et_charges():
    m = generateurs.portiques(ModeleStructure(), 10, 4, 5, "S", "S", "M", pied="Encastrement")
    m.cas = [CasCharge(id="G")]
    m.charges_barres = [ChargeBarre(cas="G", barre="AR3", q1=-3)]
    n = generateurs.repeter(m, [b.id for b in m.barres], 0, 5, 0, 2)
    assert len(n.barres) == 12 and len(n.appuis) == 6 and len(n.charges_barres) == 3 and n.type_analyse == "espace"
    assert len({b.id for b in n.barres}) == 12
    with pytest.raises(DonneesInvalides):
        generateurs.repeter(m, ["AR3"], 0, 0, 0, 1)
    assert APPUIS_USUELS["Encastrement"] == n.appuis[-1].bloques


def test_aucun_service_n_importe_qt():
    import ast
    from pathlib import Path

    src = Path(__file__).parent.parent / "src" / "charpente"
    for f in src.rglob("*.py"):
        rel = f.relative_to(src).as_posix()
        noms = {a.name for x in ast.walk(ast.parse(f.read_text("utf-8"))) if isinstance(x, ast.Import) for a in x.names} | {
            ("." * x.level) + (x.module or "") for x in ast.walk(ast.parse(f.read_text("utf-8"))) if isinstance(x, ast.ImportFrom)}
        if not rel.startswith("interface/") and rel not in ("__main__.py", "essai.py"):
            assert not any("PySide6" in i or "interface" in i for i in noms), rel
        if rel in ("structure/modele.py", "structure/analytique.py", "structure/solveur.py", "structure/resultats.py"):
            assert not any(i.startswith(("..donnees", "..moteurs", "..calculs", "sqlalchemy")) for i in noms), rel
