"""Classeur exécuté par le tableur du poste. LibreOffice sert d'exécutant réel ; Excel n'est pas disponible ici."""

import json
import os
import shutil
import subprocess
import zipfile

import openpyxl
import pytest
from conftest import ecrire_classeur, recalculer, specs

from charpente.domaine.erreurs import DonneesInvalides
from charpente.moteurs import classeur as cl
from charpente.moteurs import formules as fx
from charpente.moteurs import paquet as pq
from charpente.moteurs import tableur
from charpente.moteurs.concordance import cas_depuis_contenu
from charpente.moteurs.contrat import Metadonnees, SpecEntree, SpecSortie

lo = pytest.mark.skipif(tableur.chercher("libreoffice") is None, reason="LibreOffice absent")


def test_les_entrees_sont_ecrites_sans_toucher_au_reste(tmp_path):
    f = ecrire_classeur(tmp_path / "a.xlsx")
    avant = f.read_bytes()
    tableur.renseigner(f, tmp_path / "b.xlsx", {("Calcul", 3, 2): 7.25, ("Calcul", 5, 2): "=1+1 <&> é"})
    assert f.read_bytes() == avant
    a, b = openpyxl.load_workbook(f), openpyxl.load_workbook(tmp_path / "b.xlsx")
    assert b["Calcul"]["B3"].value == 7.25 and b["Calcul"]["B5"].value == "=1+1 <&> é" and b["Calcul"]["B5"].data_type == "s"  # un texte ne devient jamais une formule
    for ws in a:
        for ligne in ws.iter_rows():
            for c in ligne:
                if (ws.title, c.coordinate) not in (("Calcul", "B3"), ("Calcul", "B5")):
                    assert b[ws.title][c.coordinate].value == c.value
    with zipfile.ZipFile(f) as x, zipfile.ZipFile(tmp_path / "b.xlsx") as y:
        assert x.namelist() == y.namelist()
        assert all(x.read(n) == y.read(n) for n in x.namelist() if "worksheets" not in n)
    with pytest.raises(DonneesInvalides, match="vide"):
        tableur.renseigner(f, tmp_path / "c.xlsx", {("Calcul", 50, 2): 1.0})


@lo
def test_valeurs_enregistrees_recalculees(tmp_path):
    """Les résultats déjà présents dans le fichier ne doivent pas être relus tels quels."""
    f = recalculer(ecrire_classeur(tmp_path / "a.xlsx", 3, 4))
    s = [("Calcul", 9, 2), ("Calcul", 10, 2), ("Calcul", 11, 2)]
    assert tableur.calculer(f, "libreoffice", {}, s) == [22.0, 0.88, "OK"]
    assert tableur.calculer(f, "libreoffice", {("Calcul", 3, 2): 10.0, ("Calcul", 5, 2): "B"}, s) == [46.0, 1.84, "KO"]


@lo
def test_moteur_complet_avec_une_fonction_non_reprise(noyau, tmp_path):
    """PMT n'est pas reprise par le logiciel : le classeur reste utilisable par le tableur, avec la même validation que les autres moteurs."""
    def ecrire(nom, x):
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Calcul"
        ws["B3"], ws["B9"] = x, "=PMT(B3/100,12,-1000)"
        wb.save(tmp_path / nom)
        return recalculer(tmp_path / nom)

    fs = [ecrire(f"c{i}.xlsx", x) for i, x in enumerate((1.0, 2.0, 3.5))]
    ct = cl.lire(fs[0])
    e = [pq.LiaisonEntree(cellule="Calcul!B3", spec=SpecEntree(code="x", libelle="X", unite="-"))]
    s = [pq.LiaisonSortie(cellule="Calcul!B9", spec=SpecSortie(code="r", libelle="R", unite="-"))]
    noyau.registre.creer("Fictif", identifiant="M91")
    meta = Metadonnees(identifiant="M91", nom="Fictif", version="1", non_couvert=["Tout"])
    with pytest.raises(DonneesInvalides, match="PMT"):
        pq.construire(ct, meta, e, s)
    p = pq.construire_tableur(ct, fs[0], "libreoffice", meta, e, s)
    noyau.registre.integrer(p, [cas_depuis_contenu(p, cl.lire(f), f"Cas {i}") for i, f in enumerate(fs)], fs[0])
    r = noyau.registre.controler("M91")
    assert r.concordant and r.suffisant and r.nb_cas_distincts == 3
    noyau.registre.valider("M91", "Moi", "Test")
    copie = next((noyau.emp.moteurs if hasattr(noyau.emp, "moteurs") else noyau.registre.dossier).rglob("module.xlsx"))
    # une copie modifiée après coup est refusée
    copie.write_bytes(copie.read_bytes() + b" ")
    with pytest.raises(Exception, match="modifié"):
        noyau.registre.comparer("M91")
    # un cas tiré d'un classeur dont une formule a changé est refusé
    wb = openpyxl.load_workbook(fs[1])
    wb["Calcul"]["B9"] = "=PMT(B3/100,24,-1000)"
    wb.save(tmp_path / "autre.xlsx")
    with pytest.raises(DonneesInvalides, match="diffère"):
        cas_depuis_contenu(p, cl.lire(recalculer(tmp_path / "autre.xlsx")), "x")


@lo
def test_memes_resultats_que_les_formules_reprises(tmp_path, noyau):
    f = recalculer(ecrire_classeur(tmp_path / "a.xlsx", 3, 4))
    ct, (e, s) = cl.lire(f), specs()
    meta = Metadonnees(identifiant="M92", nom="Fictif", version="1", non_couvert=["Tout"])
    a, b = pq.construire(ct, meta, e, s), pq.construire_tableur(ct, f, "libreoffice", meta, e, s)
    shutil.copyfile(f, tmp_path / "module.xlsx")
    v = {"x": 5.5, "y": 1.25, "mode": "B"}
    x, y = pq.instancier(a)._executer(v), pq.instancier(b, tmp_path)._executer(v)
    assert x["R"] == pytest.approx(y["R"]) and x["verdict"] == y["verdict"]


def test_empreintes_anciennes_inchangees():
    """Les moteurs intégrés par les versions précédentes gardent la même empreinte : ils ne perdent pas leur validation."""
    p = pq.Paquet(metadonnees=Metadonnees(identifiant="M93", nom="x", version="1", non_couvert=["a"]), entrees=[], sorties=[], cree_le="2026-01-01T00:00:00+00:00")
    d = p.model_dump(mode="json", exclude={"cree_le", "integre_par", "module_fichier", "module_empreinte", "hote", "macros", "contenu_empreinte"})
    import hashlib

    assert p.empreinte() == hashlib.sha256(json.dumps(d, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def test_tableur_absent(tmp_path, monkeypatch):
    monkeypatch.setattr(tableur, "chercher", lambda h: None)
    with pytest.raises(DonneesInvalides, match="introuvable"):
        tableur.calculer(tmp_path / "a.xlsx", "excel", {}, [])


def test_echange_avec_excel(tmp_path, monkeypatch):
    """Excel lui-même n'est pas essayé ici : seulement l'échange de données avec le script qui le pilote."""
    d = tableur.demande_excel(tmp_path / "a.xlsx", {("F é", 1, 2): 3.5, ("F é", 2, 2): True, ("F é", 3, 2): "A"}, [("F é", 9, 9)], False)
    assert [x["type"] for x in d["entrees"]] == ["nombre", "booleen", "texte"] and d["macros"] is False
    r = tableur.lire_reponse({"sorties": [{"type": "nombre", "valeur": "1.25E-07"}, {"type": "booleen", "valeur": True}, {"type": "texte", "valeur": "OK"}, {"type": "vide", "valeur": None}, {"type": "erreur", "valeur": -2146826281}]})
    assert r == [1.25e-7, True, "OK", None, fx.ErreurExcel("#DIV/0!")]
    with pytest.raises(DonneesInvalides, match="mot de passe"):
        tableur.lire_reponse({"erreur": "mot de passe"})


@pytest.mark.skipif(os.name != "nt", reason="PowerShell de Windows")
def test_script_excel_lisible_par_powershell(tmp_path):
    f = tmp_path / "x.ps1"
    f.write_text(tableur.SCRIPT_EXCEL, "utf-8-sig")
    c = f"$e=$null;[void][Management.Automation.Language.Parser]::ParseFile('{f}',[ref]$null,[ref]$e);$e.Count"
    r = subprocess.run(["powershell", "-NoProfile", "-Command", c], capture_output=True, text=True, timeout=120)
    assert r.stdout.strip() == "0", r.stdout + r.stderr
