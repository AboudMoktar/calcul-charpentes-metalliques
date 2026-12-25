"""Jeux de données SYNTHÉTIQUES : ils testent la mécanique du logiciel, jamais un calcul de charpente."""

import os
import shutil
import subprocess
from pathlib import Path

import openpyxl
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from charpente.moteurs import classeur as cl  # noqa: E402
from charpente.moteurs import paquet as pq  # noqa: E402
from charpente.moteurs.contrat import Metadonnees, SpecEntree, SpecSortie  # noqa: E402
from charpente.noyau import Noyau  # noqa: E402
from charpente.paths import Emplacements  # noqa: E402

SYNTHETIQUE = "DONNÉES DE TEST SYNTHÉTIQUES — sans signification métier"


@pytest.fixture
def noyau(tmp_path):
    n = Noyau(Emplacements(tmp_path / "données é"), sauvegarde_auto=False)
    n.definir_parametre("utilisateur", "Testeur")
    yield n
    n.fermer()


def recalculer(chemin: Path) -> Path:
    """Fait calculer le classeur par LibreOffice : une référence indépendante de notre interpréteur."""
    soffice = os.environ.get("SOFFICE") or shutil.which("soffice")
    if not soffice:
        pytest.skip("LibreOffice absent : référence de calcul indépendante indisponible")
    sortie = chemin.parent / "calcule"
    sortie.mkdir(exist_ok=True)
    subprocess.run([soffice, "--headless", f"-env:UserInstallation={(chemin.parent / 'lo').as_uri()}", "--convert-to", "xlsx",
                    "--outdir", str(sortie), str(chemin)], check=True, capture_output=True, timeout=180)
    return sortie / chemin.name


def ecrire_classeur(chemin: Path, x=3.0, y=4.0, mode="A", coef=2.0, forcer=None) -> Path:
    """Classeur fictif : R = coef·x + y², un taux fictif, un texte OK/KO. Valeurs mises en cache à la main
    par une seconde écriture (openpyxl ne calcule pas) via LibreOffice, voir `recalculer`."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Calcul"
    ws["A1"] = SYNTHETIQUE
    for i, (lib, v, u) in enumerate([("Grandeur X", x, "mm"), ("Grandeur Y", y, "mm"), ("Mode", mode, None),
                                     ("Coefficient", coef, "-")], 3):
        ws.cell(i, 1, lib)
        ws.cell(i, 2, v)
        ws.cell(i, 3, u)
    dv = openpyxl.worksheet.datavalidation.DataValidation(type="list", formula1='"A,B"')
    dv.add("B5")
    ws.add_data_validation(dv)
    ws["A8"], ws["B8"] = "Intermédiaire", "=B6*B3+VLOOKUP(B5,Table!A2:B3,2,FALSE)"
    ws["A9"], ws["B9"], ws["C9"] = "Résultat R", forcer or "=B8+B4^2", "mm"
    ws["A10"], ws["B10"] = "Taux fictif", "=B9/25"
    ws["A11"], ws["B11"] = "Verdict", '=IF(B10<=1,"OK","KO")'
    t = wb.create_sheet("Table")
    for li in (["Mode", "Ajout"], ["A", 0], ["B", 10]):
        t.append(li)
    wb.save(chemin)
    return chemin


ENTREES = [("x", "Grandeur X", "Calcul!B3", "mm", "nombre"), ("y", "Grandeur Y", "Calcul!B4", "mm", "nombre"),
           ("mode", "Mode", "Calcul!B5", "-", "texte")]


def specs(sources=None, bornes=None):
    sources, bornes = sources or {}, bornes or {}
    e = [pq.LiaisonEntree(cellule=c, spec=SpecEntree(code=k, libelle=lib, unite=u, type=t, source=sources.get(k, ""),
                                                      choix=["A", "B"] if k == "mode" else [], **bornes.get(k, {})))
         for k, lib, c, u, t in ENTREES]
    s = [pq.LiaisonSortie(cellule="Calcul!B9", spec=SpecSortie(code="R", libelle="Résultat R", unite="mm")),
         pq.LiaisonSortie(cellule="Calcul!B10", spec=SpecSortie(code="taux", libelle="Taux fictif", nature="taux_travail", seuil=1.0)),
         pq.LiaisonSortie(cellule="Calcul!B11", spec=SpecSortie(code="verdict", libelle="Verdict", nature="verification",
                                                               valeurs_ok=["OK"], valeurs_nok=["KO"]))]
    return e, s


@pytest.fixture(scope="session")
def classeurs(tmp_path_factory):
    """Trois variantes du classeur fictif, calculées par LibreOffice."""
    d = tmp_path_factory.mktemp("classeurs")
    r = []
    for i, (x, y, m) in enumerate([(3.0, 4.0, "A"), (1.5, 2.0, "B"), (12.25, 0.0, "A")]):
        r.append(recalculer(ecrire_classeur(d / f"cas{i}.xlsx", x, y, m)))
    return r


def integrer(noyau, classeurs, ident="M05", sources=None, bornes=None, valider=True, normes=()):
    if ident not in noyau.registre.identifiants():
        noyau.registre.creer("Moteur fictif de test", identifiant=ident)
    ct = cl.lire(classeurs[0])
    e, s = specs(sources, bornes)
    meta = Metadonnees(identifiant=ident, nom="Moteur fictif de test", version=noyau.registre.prochaine_version(ident),
                       non_couvert=["Flambement (fictif)"], normes=list(normes))
    p = pq.construire(ct, meta, e, s, "Testeur")
    from charpente.moteurs.concordance import cas_depuis_contenu

    cas = [cas_depuis_contenu(p, cl.lire(f), f"Cas {i}") for i, f in enumerate(classeurs)]
    noyau.registre.integrer(p, cas)
    if valider:
        noyau.registre.controler(ident)
        noyau.registre.valider(ident, "Testeur", "Test synthétique")
    return p


@pytest.fixture
def projet(noyau):
    """Projet complet avec un élément validé, catalogue fictif."""
    n = noyau
    prof = n.catalogues.enregistrer("profil", "TEST 100", {"h": {"valeur": 3.0, "unite": "mm"}, "masse": {"valeur": 10, "unite": "kg/m"}},
                                    "Catalogue fictif", "TEST")
    n.catalogues.enregistrer("profil", "TEST 200", {"h": {"valeur": 30.0, "unite": "mm"}, "masse": {"valeur": 5, "unite": "kg/m"}},
                             "Catalogue fictif", "TEST")
    n.catalogues.enregistrer("profil", "TEST 300", {"h": {"valeur": 0.5, "unite": "cm"}, "masse": {"valeur": 8, "unite": "kg/m"}},
                             "Catalogue fictif", "TEST")
    mat = n.catalogues.enregistrer("materiau", "ACIER-TEST", {"fy": {"valeur": 1, "unite": "MPa"}}, "Fictif")
    p = n.projets.creer(reference="T-001", designation="Projet d'essai", client="Client é", statique="Isostatique")
    n.projets.enregistrer_hypothese(p.id, categorie="Autre", code="Y0", libelle="Y fictif", valeur=0.4, unite="cm", origine="Test")
    eid = n.projets.enregistrer_element(p.id, repere="P1", nature="Poutre", fonction="Panne", longueur=6.0, profil_id=prof,
                                        materiau_id=mat, sollicitations=["Flexion"], quantite=2,
                                        parametres={"M05.mode": {"valeur": "A", "unite": "-"}})
    n.projets.valider_element(eid, "Testeur")
    return n.projets.obtenir(p.id), eid


SOURCES = {"x": "profil.h", "y": "hypothese.Y0"}
