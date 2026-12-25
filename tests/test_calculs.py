import pytest
from conftest import SOURCES, integrer

from charpente.domaine.erreurs import CycleDependances, DonneesInvalides
from charpente.domaine.statuts import ModeCalcul, NiveauResultat
from charpente.moteurs import paquet as pq
from charpente.moteurs.contrat import Metadonnees, SpecEntree, SpecSortie
from charpente.repartition.dispatcher import Dispatcher, Regle, correspond


def _python(noyau, ident, source=""):
    """Petit moteur fictif : sortie = 2 × entrée."""
    p = pq.Paquet(genre="python", metadonnees=Metadonnees(identifiant=ident, version=noyau.registre.prochaine_version(ident)),
                  entrees=[pq.LiaisonEntree(spec=SpecEntree(code="a", libelle="A", unite="mm", source=source))],
                  sorties=[pq.LiaisonSortie(spec=SpecSortie(code="b", libelle="B", unite="mm"))],
                  code_python="def calculer(e):\n    return {'b': e['a'] * 2}\n")
    if ident not in noyau.registre.identifiants():
        noyau.registre.creer("Fictif", identifiant=ident)
    noyau.registre.integrer(p, [pq.CasReference(nom=str(i), entrees={"a": float(i)}, sorties={"b": 2.0 * i}) for i in range(3)])
    noyau.registre.controler(ident)
    noyau.registre.valider(ident, "T", "fictif")


def test_calcul_de_bout_en_bout(noyau, projet, classeurs):
    p, eid = projet
    integrer(noyau, classeurs, sources=SOURCES)
    noyau.calculs.enregistrer_regle(Regle("M05", {"nature": ["poutre"], "sollicitation": ["Flexion"]}))
    plan, res = noyau.calculs.calculer(p.id, eid)
    assert plan.executable and len(res) == 1
    r = res[0]
    assert r.sorties["R"].valeur == pytest.approx(22.0)  # 2·3 + (0,4 cm = 4 mm)²
    assert r.entrees["y"].origine.endswith("Test") and "Catalogue fictif" in r.entrees["x"].origine
    e = noyau.calculs.resultats(p.id)[0]
    assert e.a_jour is True and e.niveau_affiche == "Vérification structurelle effectuée"
    noyau.calculs.valider_resultat(e.execution.id, "Ingénieur", "Revue fictive")
    assert noyau.calculs.resultats(p.id)[0].niveau_affiche == "Résultat validé"


def test_historique_conserve_et_resultat_perime(noyau, projet, classeurs):
    p, eid = projet
    integrer(noyau, classeurs, sources=SOURCES)
    noyau.calculs.calculer(p.id, eid, moteurs=["M05"])
    noyau.projets.enregistrer_hypothese(p.id, categorie="Autre", code="Y0", libelle="Y fictif", valeur=0.5, unite="cm", origine="Test")
    ancien = noyau.calculs.resultats(p.id)[0]
    assert ancien.a_jour is False
    with pytest.raises(DonneesInvalides, match="à jour"):
        noyau.calculs.valider_resultat(ancien.execution.id, "x", "y")
    noyau.calculs.calculer(p.id, eid, moteurs=["M05"])
    r = noyau.calculs.resultats(p.id)
    assert [x.resultat.sorties["R"].valeur for x in r] == pytest.approx([31.0, 22.0])
    assert len(noyau.calculs.resultats(p.id, derniers=True)) == 1


def test_moteur_en_attente_ne_calcule_rien(noyau, projet):
    p, eid = projet
    m = noyau.registre.creer("À venir")
    assert m == "M0001"
    noyau.calculs.enregistrer_regle(Regle(m))
    plan, res = noyau.calculs.calculer(p.id, eid)
    assert not plan.executable and "En attente d'intégration" in plan.etapes[0].raison
    assert res[0].niveau == NiveauResultat.CALCUL_IMPOSSIBLE and res[0].sorties == {}


def test_moteur_non_valide_interdit_en_production(noyau, projet, classeurs):
    p, eid = projet
    integrer(noyau, classeurs, sources=SOURCES, valider=False)
    _, res = noyau.calculs.calculer(p.id, eid, moteurs=["M05"])
    assert res[0].niveau == NiveauResultat.CALCUL_IMPOSSIBLE
    _, res = noyau.calculs.calculer(p.id, eid, ModeCalcul.ESSAI, ["M05"])
    assert res[0].sorties["R"].valeur == pytest.approx(22) and "essai" in res[0].avertissements[0]
    x = noyau.calculs.resultats(p.id)[0]
    with pytest.raises(DonneesInvalides, match="non validé"):
        noyau.calculs.valider_resultat(x.execution.id, "a", "b")


def test_element_non_valide_refuse(noyau, projet):
    p, eid = projet
    noyau.projets.enregistrer_element(p.id, eid, longueur=5.0)
    with pytest.raises(DonneesInvalides, match="non validées"):
        noyau.calculs.calculer(p.id, eid, moteurs=["M01"])


def test_dependances_ordonnees_et_transmises(noyau, projet):
    p, eid = projet
    _python(noyau, "M03", "profil.h")
    _python(noyau, "M02", "moteur.M03.sortie.b")
    noyau.calculs.enregistrer_regle(Regle("M02", {"famille": ["TEST"]}))
    plan, res = noyau.calculs.calculer(p.id, eid)
    assert [e.moteur_id for e in plan.etapes] == ["M03", "M02"] and plan.etapes[0].demandee_par_dependance
    assert res[1].sorties["b"].valeur == 12.0 and res[0].niveau == NiveauResultat.CALCUL_NUMERIQUE
    assert "aucune vérification" in res[0].conclusion()
    assert all(x.a_jour for x in noyau.calculs.resultats(p.id))
    noyau.registre.suspendre("M03", "x")
    _, res = noyau.calculs.calculer(p.id, eid)
    assert all(r.niveau == NiveauResultat.CALCUL_IMPOSSIBLE for r in res)


def test_cycle_de_dependances(noyau):
    for i in ("M01", "M02"):
        noyau.registre.creer("Fictif", identifiant=i)
    d = Dispatcher(noyau.registre)
    with pytest.raises(CycleDependances, match="M01"):
        d.planifier({}, [Regle("M01", depend_de=["M02"]), Regle("M02", depend_de=["M01"])], ModeCalcul.PRODUCTION)


def test_routage():
    e = {"nature": "Poteau", "sollicitation": ["Compression", "Flexion"], "famille": "TEST"}
    assert correspond(Regle("M01"), e)
    assert correspond(Regle("M01", {"nature": ["poteau", "Poutre"], "sollicitation": ["flexion"]}), e)
    assert not correspond(Regle("M01", {"nature": ["Poutre"]}), e)
    assert not correspond(Regle("M01", {"configuration": ["X"]}), e)


def test_matrice_vide_et_hyperstatique_signales(noyau, projet):
    p, eid = projet
    noyau.projets.modifier(p.id, statique="Hyperstatique")
    plan = noyau.calculs.planifier(p.id, eid)
    assert any("analyse globale" in a for a in plan.alertes) and any("matrice de routage" in a for a in plan.alertes)
    _python(noyau, "M03", "profil.h")
    _, res = noyau.calculs.calculer(p.id, eid, moteurs=["M03"])
    assert any("hyperstatique" in a.lower() for a in res[0].avertissements)


def test_melange_de_familles_de_normes_refuse(noyau, projet, classeurs):
    p, eid = projet
    noyau.projets.definir_normes(p.id, ["EN 1993-1-1", "NV65"])
    noyau.projets.enregistrer_hypothese(p.id, categorie="Autre", code="Y0", libelle="Y", valeur=0.4, unite="cm", origine="T",
                                        norme_code="NV65")
    integrer(noyau, classeurs, sources=SOURCES, normes=["EN 1993-1-1"])
    _, res = noyau.calculs.calculer(p.id, eid, moteurs=["M05"])
    assert res[0].niveau == NiveauResultat.CALCUL_IMPOSSIBLE and "familles différentes" in res[0].messages[0]


def test_comparaison_de_profiles(noyau, projet, classeurs):
    p, eid = projet
    integrer(noyau, classeurs, sources=SOURCES)
    noyau.calculs.enregistrer_regle(Regle("M05"))
    c = noyau.optimisation.comparer(p.id, eid, [x.id for x in noyau.catalogues.lister("profil")])
    assert [(v.designation, v.etat) for v in c.variantes] == [
        ("TEST 100", "Vérifications satisfaites"), ("TEST 200", "Non satisfait"), ("TEST 300", "Non satisfait")]
    assert c.variantes[0].masse_totale == pytest.approx(120) and c.variantes[0].actuel
    assert c.non_couvert == ["Flambement (fictif)"]
    assert noyau.calculs.resultats(p.id) == []  # une comparaison n'est pas un résultat du projet


def test_calcul_du_projet(noyau, projet):
    p, _ = projet
    noyau.projets.enregistrer_element(p.id, repere="P2")
    r = noyau.calculs.calculer_projet(p.id)
    assert [x[0] for x in r] == ["P1", "P2"] and "non validées" in r[1][2]
