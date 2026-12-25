import json

import pytest
from conftest import SOURCES, ecrire_classeur, integrer, recalculer, specs

from charpente.domaine.erreurs import ClasseurIllisible, DonneesInvalides
from charpente.domaine.statuts import ModeCalcul, NiveauResultat, StatutMoteur
from charpente.moteurs import classeur as cl
from charpente.moteurs import paquet as pq
from charpente.moteurs.concordance import CAS_MINIMUM, comparer_valeurs
from charpente.moteurs.contrat import (DemandeCalcul, Grandeur, Metadonnees, SpecEntree, SpecSortie, formater)


def test_bibliotheque_vide_puis_sans_limite(noyau):
    r = noyau.registre
    assert r.tous() == []  # aucun nombre de moteurs n'est présupposé
    ids = [r.creer(f"Moteur {k}") for k in range(120)]
    assert ids[0] == "M0001" and ids[-1] == "M0120" and [m.identifiant for m in r.tous()] == ids
    for m in r.tous()[:3]:
        assert m.statut.value == "En attente d'intégration" and m.entrees == [] and m.sorties == []
        x = m.calculer(DemandeCalcul(projet_id="p", moteur_id=m.identifiant))
        assert x.niveau == NiveauResultat.CALCUL_IMPOSSIBLE and x.sorties == {}
        assert "En attente d'intégration" in x.messages[0]
    r.creer("Grand", identifiant="M9999")
    assert r.creer("Suivant") == "M10000"


def test_numero_jamais_reutilise(noyau, classeurs):
    r = noyau.registre
    integrer(noyau, classeurs, "M0004", valider=False)
    with pytest.raises(DonneesInvalides, match="déjà servi"):
        r.supprimer("M0004")
    assert r.creer("Vide") == "M0005"
    r.supprimer("M0005")
    assert r.identifiants() == ["M0004"]
    with pytest.raises(DonneesInvalides):
        r.creer("")


def test_moteur_obsolete(noyau, classeurs):
    integrer(noyau, classeurs)
    noyau.registre.declarer_obsolete("M05", "Remplacé par M0006")
    assert noyau.registre.moteur("M05").statut == StatutMoteur.OBSOLETE
    assert StatutMoteur("En cours de validation") == StatutMoteur.EN_VALIDATION  # libellé de la version 0.1.0


@pytest.fixture(scope="module")
def bibliotheque_c(tmp_path_factory):
    import shutil
    import subprocess
    import sys

    cc = shutil.which("gcc") or shutil.which("cc")
    if not cc:
        pytest.skip("aucun compilateur C")
    d = tmp_path_factory.mktemp("c")
    (d / "m.c").write_text("""#include <string.h>
#ifdef _WIN32
__declspec(dllexport)
#endif
int calculer(const double *e, int n, double *s, int m, char *msg, int t) {
  if (e[0] < 0) { strncpy(msg, "valeur negative", t - 1); return 3; }
  s[0] = 2 * e[0] + e[1]; return 0; }""")
    f = d / ("module.dll" if sys.platform == "win32" else "module.so")
    subprocess.run([cc, "-shared", "-fPIC", "-o", str(f), str(d / "m.c")], check=True)
    return f


def _module(genre, fichier, version="1"):
    return pq.Paquet(genre=genre, metadonnees=Metadonnees(identifiant="M0001", version=version, nom="Fictif"), module_fichier=fichier.name,
                     module_empreinte=cl.empreinte_fichier(fichier), entrees=[pq.LiaisonEntree(spec=SpecEntree(code=c, libelle=c)) for c in "ab"],
                     sorties=[pq.LiaisonSortie(spec=SpecSortie(code="r", libelle="R"))])


CAS_MODULE = [pq.CasReference(nom=str(i), entrees={"a": float(i), "b": 1.0}, sorties={"r": 2.0 * i + 1}) for i in range(3)]


def test_moteur_cpp(noyau, bibliotheque_c):
    r = noyau.registre
    r.creer("Fictif")
    r.integrer(_module("cpp", bibliotheque_c), CAS_MODULE, bibliotheque_c)
    assert r.controler("M0001").suffisant
    m = r.moteur("M0001")
    x = m.calculer(DemandeCalcul(projet_id="p", moteur_id="M0001", entrees={"a": Grandeur(valeur=-1.0), "b": Grandeur(valeur=0.0)}))
    assert x.niveau == NiveauResultat.CALCUL_IMPOSSIBLE and "valeur negative" in x.messages[0]
    f = noyau.emp.moteurs / "M0001" / "1" / bibliotheque_c.name
    contenu = f.read_bytes()
    if __import__("sys").platform == "win32":  # Windows verrouille une bibliothèque chargée : elle ne peut pas être altérée
        with pytest.raises(PermissionError):
            f.unlink()
        return
    f.unlink()
    f.write_bytes(contenu + b" ")
    r.recharger()
    assert r.moteur("M0001").statut == StatutMoteur.ERREUR


@pytest.mark.skipif(__import__("sys").platform == "win32", reason="script de test Unix")
def test_programme_externe(noyau, tmp_path):
    f = tmp_path / "module.bin"
    f.write_text("#!/usr/bin/env python3\nimport json,sys\ne=json.load(sys.stdin)['entrees']\nprint(json.dumps({'sorties':{'r':2*e['a']+e['b']}}))\n")
    noyau.registre.creer("Fictif")
    noyau.registre.integrer(_module("externe", f), CAS_MODULE, f)
    assert noyau.registre.controler("M0001").suffisant


def test_analyse_locale(classeurs):
    avant = cl.empreinte_fichier(classeurs[0])
    a = cl.analyser(cl.lire(classeurs[0]))
    assert cl.empreinte_fichier(classeurs[0]) == avant
    assert a.integrable and a.bloquants == []
    e = {c.adresse: c for c in a.entrees}
    assert {"Calcul!B3", "Calcul!B4", "Calcul!B5", "Calcul!B6"} <= set(e)
    assert (e["Calcul!B3"].libelle, e["Calcul!B3"].unite, e["Calcul!B3"].valeur) == ("Grandeur X", "mm", 3.0)
    assert e["Calcul!B5"].choix == ["A", "B"]
    assert [c.adresse for c in a.sorties] == ["Calcul!B11"]
    assert {c.adresse for c in a.intermediaires} == {"Calcul!B8", "Calcul!B9", "Calcul!B10"}


def test_cycle_complet_de_validation(noyau, classeurs):
    r = noyau.registre
    integrer(noyau, classeurs, valider=False)
    assert r.moteur("M05").statut == StatutMoteur.INTEGRE
    with pytest.raises(DonneesInvalides):
        r.valider("M05", "Testeur", "trop tôt")
    c = r.controler("M05")
    assert c.concordant and c.suffisant and c.nb_cas == CAS_MINIMUM and c.ecart_max < 1e-9
    assert any(e.intermediaire for e in c.ecarts)
    assert r.moteur("M05").statut == StatutMoteur.EN_VALIDATION
    with pytest.raises(DonneesInvalides):
        r.valider("M05", "", "x")
    r.valider("M05", "Testeur", "Synthétique")
    e = r.etat("M05")
    assert (e.statut, e.valide_par) == ("Validé", "Testeur") and e.valide_le
    r.suspendre("M05", "essai")
    r.reprendre("M05")
    assert r.moteur("M05").statut == StatutMoteur.EN_VALIDATION
    r.retirer("M05")
    assert r.moteur("M05").statut == StatutMoteur.EN_ATTENTE


def test_validation_refusee_sans_assez_de_cas(noyau, classeurs):
    integrer(noyau, [classeurs[0], classeurs[0], classeurs[0]], valider=False)
    c = noyau.registre.controler("M05")
    assert c.concordant and not c.suffisant and c.nb_cas_distincts == 1
    with pytest.raises(DonneesInvalides, match="cas distinct"):
        noyau.registre.valider("M05", "Testeur", "x")


def test_ecart_detecte_et_validation_retiree(noyau, classeurs):
    integrer(noyau, classeurs)
    cas = noyau.registre.cas("M05")
    cas[1].sorties["R"] *= 1.0002  # 0,02 % : au-dessus de la tolérance de 0,01 %
    pq.enregistrer_cas(noyau.emp.moteurs, "M05", "1", cas)
    c = noyau.registre.controler("M05")
    assert len(c.refus) == 1 and c.refus[0].libelle == "Résultat R"
    assert noyau.registre.moteur("M05").statut == StatutMoteur.EN_VALIDATION


def test_definition_modifiee_sur_disque(noyau, classeurs):
    noyau.registre.creer("Autre", identifiant="M01")
    integrer(noyau, classeurs)
    f = noyau.emp.moteurs / "M05" / "1" / "moteur.json"
    d = json.loads(f.read_text("utf-8"))
    d["cellules"]["Calcul!B6"] = 3.0
    f.write_text(json.dumps(d), "utf-8")
    noyau.registre.recharger()
    assert noyau.registre.moteur("M05").statut == StatutMoteur.ERREUR
    assert noyau.registre.incidents
    assert noyau.registre.moteur("M01").statut == StatutMoteur.EN_ATTENTE


def test_nouvelle_version_repart_a_integre(noyau, classeurs):
    integrer(noyau, classeurs)
    integrer(noyau, classeurs, valider=False)
    assert noyau.registre.etat("M05").version == "2"
    assert noyau.registre.moteur("M05").statut == StatutMoteur.INTEGRE
    noyau.registre.activer_version("M05", "1")
    assert noyau.registre.moteur("M05").statut == StatutMoteur.INTEGRE


def test_copie_de_classeur_aux_formules_differentes_refusee(noyau, classeurs, tmp_path):
    p = integrer(noyau, classeurs, valider=False)
    from charpente.moteurs.concordance import cas_depuis_contenu

    autre = recalculer(ecrire_classeur(tmp_path / "x.xlsx", forcer="=B8+B4^3"))
    with pytest.raises(DonneesInvalides, match="diffère"):
        cas_depuis_contenu(p, cl.lire(autre), "x")
    autre = recalculer(ecrire_classeur(tmp_path / "y.xlsx", coef=5))  # constante non déclarée comme entrée
    with pytest.raises(DonneesInvalides, match="oubliée"):
        cas_depuis_contenu(p, cl.lire(autre), "y")


def test_paquet_ne_garde_que_le_necessaire(noyau, classeurs):
    p = integrer(noyau, classeurs, valider=False)
    assert "Calcul!A1" not in p.cellules and "Calcul!B3" not in p.cellules
    assert set(p.cellules) >= {"Calcul!B6", "Calcul!B8", "Calcul!B9", "Table!A2"}


def test_liaisons_incoherentes(classeurs):
    ct = cl.lire(classeurs[0])
    e, s = specs()
    e.append(pq.LiaisonEntree(cellule="Calcul!B8", spec=SpecEntree(code="faux", libelle="Calculée")))
    with pytest.raises(DonneesInvalides, match="cellule calculée"):
        pq.construire(ct, Metadonnees(identifiant="M01"), e, s)
    with pytest.raises(ValueError):
        SpecSortie(code="t", libelle="Taux", nature="taux_travail")  # seuil jamais supposé
    with pytest.raises(ValueError):
        SpecSortie(code="v", libelle="V", nature="verification", valeurs_ok=["OK"], portee="reglementaire")


def test_moteur_unites_domaine_et_manques(noyau, classeurs):
    integrer(noyau, classeurs, bornes={"x": {"minimum": 0, "maximum": 100}})
    m = noyau.registre.moteur("M05")

    def calc(**k):
        return m.calculer(DemandeCalcul(projet_id="p", moteur_id="M05", entrees=k))

    r = calc(x=Grandeur(valeur=0.3, unite="cm"), y=Grandeur(valeur=0.004, unite="m"), mode=Grandeur(valeur="A"))
    assert r.sorties["R"].valeur == pytest.approx(22.0) and r.sorties["R"].unite == "mm"
    assert r.niveau == NiveauResultat.VERIFICATION_STRUCTURELLE and r.taux_max == pytest.approx(0.88)
    assert "Flambement (fictif)" in r.conclusion() and "onforme" not in r.conclusion()
    ok = dict(y=Grandeur(valeur=4.0, unite="mm"), mode=Grandeur(valeur="A"))
    r = calc(x=Grandeur(valeur=3.0, unite="kN"), **ok)
    assert r.niveau == NiveauResultat.CALCUL_IMPOSSIBLE and not r.sorties
    r = calc(**ok)
    assert "obligatoire manquante : Grandeur X" in r.messages[0]
    r = calc(x=Grandeur(valeur=101.0, unite="mm"), **ok)
    assert r.niveau == NiveauResultat.NON_CONCLUANT and not r.sorties
    r = calc(x=Grandeur(valeur=50.0, unite="mm"), **ok)
    assert {c.etat for c in r.controles} == {"non_satisfait"} and "NON SATISFAITE" in r.conclusion()
    r = calc(x=Grandeur(valeur=3.0, unite="mm"), y=ok["y"], mode=Grandeur(valeur="Z"))
    assert r.niveau == NiveauResultat.CALCUL_IMPOSSIBLE


def test_erreur_excel_n_est_jamais_un_resultat(noyau, tmp_path):
    ct = cl.lire(ecrire_classeur(tmp_path / "e.xlsx", forcer="=B8/(B4-4)"))
    e, s = specs()
    m = pq.instancier(pq.construire(ct, Metadonnees(identifiant="M02"), e, s))
    m.statut = StatutMoteur.VALIDE
    r = m.calculer(DemandeCalcul(projet_id="p", moteur_id="M02", entrees={
        "x": Grandeur(valeur=1.0, unite="mm"), "y": Grandeur(valeur=4.0, unite="mm"), "mode": Grandeur(valeur="A")}))
    assert r.niveau == NiveauResultat.NON_CONCLUANT and "R" not in r.sorties
    assert not r.toutes_verifications_satisfaites


def test_arrondi_ne_masque_pas_un_depassement():
    assert formater(1.0000004, 1.0) != "1" and float(formater(1.0000004, 1.0)) > 1
    assert formater(0.88, 1.0) == "0.88" and formater(1.0, 1.0) == "1"


def test_moteur_python_local(noyau):
    p = pq.Paquet(genre="python", metadonnees=Metadonnees(identifiant="M09", version="1", nom="Fictif"),
                  entrees=[pq.LiaisonEntree(spec=SpecEntree(code="a", libelle="A"))],
                  sorties=[pq.LiaisonSortie(spec=SpecSortie(code="b", libelle="B"))],
                  code_python="def calculer(e):\n    return {'b': e['a'] * 2}\n")
    noyau.registre.creer("Fictif", identifiant="M09")
    noyau.registre.integrer(p, [pq.CasReference(nom=str(i), entrees={"a": float(i)}, sorties={"b": 2.0 * i}) for i in range(3)])
    assert noyau.registre.controler("M09").suffisant


def test_formats_refuses(tmp_path):
    (tmp_path / "a.xls").write_bytes(b"x")
    (tmp_path / "b.xlsx").write_bytes(b"pas un classeur")
    for n in ("a.xls", "b.xlsx", "absent.xlsx"):
        with pytest.raises(ClasseurIllisible):
            cl.lire(tmp_path / n)


def test_fonctions_bloquantes_signalees(tmp_path):
    a = cl.analyser(cl.lire(ecrire_classeur(tmp_path / "v.xlsx", forcer="=TODAY()+MAMACRO(B8)")))
    assert not a.integrable and len(a.bloquants) == 2


def test_tolerances():
    assert comparer_valeurs(100.0, 100.009)[0] and not comparer_valeurs(100.0, 100.011)[0]
    assert comparer_valeurs(0.0, 1e-12)[0] and not comparer_valeurs(0.0, 1e-3)[0]
    assert not comparer_valeurs("OK", "KO")[0] and not comparer_valeurs(1.0, True)[0]


def test_sauvegarde_confidentielle_separee(noyau, classeurs, tmp_path):
    integrer(noyau, classeurs)
    f = noyau.registre.exporter_confidentiel(tmp_path / "m.zip")
    noyau.registre.retirer("M05")
    assert noyau.registre.importer_confidentiel(f) == ["M05"]
    assert noyau.registre.moteur("M05").statut == StatutMoteur.INTEGRE  # à revalider sur ce poste
    assert noyau.registre.controler("M05").suffisant
    assert SOURCES and ModeCalcul


@pytest.mark.skipif(__import__("sys").platform == "win32", reason="script de test Unix")
def test_programme_importe_jamais_lance_sans_accord(noyau, tmp_path, monkeypatch):
    """Une sauvegarde de moteurs venue d'ailleurs ne fait rien exécuter tant que l'utilisateur ne l'a pas autorisée ; le programme ne reçoit pas l'environnement du logiciel."""
    from charpente.moteurs.registre import CodeNonAutorise

    f, trace = tmp_path / "module.bin", tmp_path / "trace"
    f.write_text(f"#!/usr/bin/env python3\nimport json,sys,os\nopen({str(trace)!r},'a').write(os.getcwd()+'|'+os.environ.get('SECRET_ESSAI','absent')+'\\n')\n"
                 "e=json.load(sys.stdin)['entrees']\nprint(json.dumps({'sorties':{'r':2*e['a']+e['b']}}))\n")
    monkeypatch.setenv("SECRET_ESSAI", "visible")
    r = noyau.registre
    r.creer("Fictif")
    r.integrer(_module("externe", f), CAS_MODULE, f)
    r.controler("M0001")
    lignes = trace.read_text().splitlines()
    assert lignes and all(x.endswith("|absent") and str(noyau.emp.racine) not in x for x in lignes)
    trace.unlink()
    z = r.exporter_confidentiel(tmp_path / "m.zip")
    r.retirer("M0001")
    with pytest.raises(CodeNonAutorise) as e:
        r.importer_confidentiel(z)
    assert "exécutable" in e.value.programmes[0] and not trace.exists() and r.etat("M0001").statut != StatutMoteur.INTEGRE.value
    assert r.importer_confidentiel(z, code_autorise=True) == ["M0001"] and r.controler("M0001").suffisant
    # le fichier est recontrôlé à chaque lancement, même moteur déjà chargé
    m = r.moteur("M0001")
    m.fichier.chmod(0o755)
    m.fichier.write_text("#!/bin/sh\necho pirate\n")
    x = m.calculer(DemandeCalcul(projet_id="p", moteur_id="M0001", entrees={"a": Grandeur(valeur=1.0), "b": Grandeur(valeur=0.0)}))
    assert x.niveau == NiveauResultat.CALCUL_IMPOSSIBLE and "modifié" in x.messages[0]
