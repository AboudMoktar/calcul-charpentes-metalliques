import sqlite3
import zipfile

import pytest
from conftest import SOURCES, integrer
from sqlalchemy import text
from sqlalchemy.exc import DatabaseError

from charpente.domaine.erreurs import DonneesInvalides, ErreurUnite, IntegriteCompromise
from charpente.domaine.unites import convertir
from charpente.donnees import sauvegardes
from charpente.donnees.catalogues import ecrire_modele, lire_catalogue, normaliser
from charpente.noyau import Noyau
from charpente.paths import Emplacements


def test_unites():
    assert convertir(1, "kN.m", "daN.m") == pytest.approx(100)
    assert convertir(22.4, "kg/ml", "kg/m") == pytest.approx(22.4)  # « ml » = mètre linéaire
    assert convertir(24, "daN/mm²", "MPa") == pytest.approx(240)
    assert convertir(1943, "cm⁴", "mm4") == pytest.approx(1943e4)
    for a, b in [("kN", "m"), ("cm³", "cm⁴"), ("°", "-"), ("kg", "daN"), ("n'importe quoi", "m")]:
        with pytest.raises(ErreurUnite):
            convertir(1, a, b)


def test_projet_cycle(noyau, projet):
    p, _ = projet
    s = noyau.projets
    with pytest.raises(DonneesInvalides, match="existe déjà"):
        s.creer(reference="t-001", designation="x")
    with pytest.raises(DonneesInvalides):
        s.creer(reference="", designation="")
    s.modifier(p.id, client="Nouveau")
    assert any("client" in h.detail.get("changements", {}) for h in s.historique(p.id))
    s.archiver(p.id)
    assert s.lister() == [] and len(s.lister(archives=True)) == 1
    s.archiver(p.id, False)
    with pytest.raises(DonneesInvalides):
        s.supprimer_definitivement(p.id, "T-001")
    s.mettre_corbeille(p.id)
    assert s.lister(archives=True) == [] and len(s.lister(corbeille=True)) == 1
    with pytest.raises(DonneesInvalides):
        s.supprimer_definitivement(p.id, "autre")
    s.supprimer_definitivement(p.id, "T-001")
    assert s.lister(corbeille=True) == []


def test_versions_et_duplication(noyau, projet):
    p, eid = projet
    s = noyau.projets
    n = s.creer_version(p.id, "Initiale")
    s.enregistrer_element(p.id, eid, longueur=9.0)
    s.supprimer_hypothese(p.id, "Y0")
    s.restaurer_version(p.id, n)
    q = s.obtenir(p.id)
    assert q.elements[0].longueur == 6.0 and q.elements[0].valide and q.hypotheses[0].code == "Y0"
    assert [v.numero for v in s.versions(p.id)] == [2, 1]
    d = s.dupliquer(p.id, "T-002")
    assert d.elements[0].repere == "P1" and d.elements[0].id != eid and noyau.calculs.resultats(d.id) == []


def test_modifier_un_element_annule_sa_validation(noyau, projet):
    p, eid = projet
    noyau.projets.enregistrer_element(p.id, eid, longueur=6.0)
    assert noyau.projets.obtenir(p.id).elements[0].valide  # aucune modification réelle
    noyau.projets.enregistrer_element(p.id, eid, longueur=7.0)
    assert not noyau.projets.obtenir(p.id).elements[0].valide


def test_hypothese_sans_origine_refusee(noyau, projet):
    p, _ = projet
    base = dict(categorie="Vent", code="V1", libelle="Vent", valeur=50.0, unite="daN/m²")
    with pytest.raises(DonneesInvalides, match="origine"):
        noyau.projets.enregistrer_hypothese(p.id, **base)
    with pytest.raises(DonneesInvalides, match="pas retenue"):
        noyau.projets.enregistrer_hypothese(p.id, **base, origine="x", norme_code="NV65")


def test_melange_de_normes_signale(noyau, projet):
    p, _ = projet
    assert any("mélange" in a for a in noyau.projets.definir_normes(p.id, ["EN 1993-1-1", "NV65"]))


def test_resultats_historiques_inalterables(noyau, projet, classeurs):
    p, eid = projet
    integrer(noyau, classeurs, sources=SOURCES)
    noyau.calculs.calculer(p.id, eid, moteurs=["M05"])
    for sql in ("UPDATE executions SET niveau='Résultat validé'", "DELETE FROM executions", "UPDATE journal SET action='x'"):
        with pytest.raises(DatabaseError), noyau.sessions.begin() as s:
            s.execute(text(sql))


def test_sauvegarde_restauration(noyau, projet):
    p, _ = projet
    (noyau.projets.dossier(p.id) / "plans").mkdir(parents=True)
    f = noyau.projets.dossier(p.id) / "plans" / "a.txt"
    f.write_text("plan")
    c = noyau.sauvegarder()
    noyau.projets.creer(reference="APRES", designation="x")
    f.write_text("abîmé")
    noyau.restaurer(c)
    assert [x.reference for x in noyau.projets.lister()] == ["T-001"] and f.read_text() == "plan"
    assert any(s.genre == "avant-restauration" for s in sauvegardes.lister(noyau.emp))
    assert noyau.verifier_integrite()


def test_sauvegarde_alteree_refusee(noyau, tmp_path):
    c = noyau.sauvegarder()
    b = tmp_path / "x.zip"
    with zipfile.ZipFile(c) as a, zipfile.ZipFile(b, "w") as z:
        for n in a.namelist():
            z.writestr(n, a.read(n) + (b"x" if n.endswith(".db") else b""))
    with pytest.raises(IntegriteCompromise):
        noyau.restaurer(b)
    assert noyau.projets.lister() == []  # la base en place reste utilisable


def test_sauvegardes_automatiques_limitees(noyau):
    for _ in range(sauvegardes.CONSERVEES_AUTO + 3):
        sauvegardes.creer(noyau.emp, "automatique")
    assert sum(s.genre == "automatique" for s in sauvegardes.lister(noyau.emp)) == sauvegardes.CONSERVEES_AUTO
    assert sauvegardes.automatique_si_necessaire(noyau.emp) is None


def test_base_endommagee_ou_trop_recente(tmp_path):
    e = Emplacements(tmp_path / "d").creer()
    e.base.write_bytes(b"SQLite format 3\x00" + b"\xff" * 5000)
    with pytest.raises(IntegriteCompromise):
        Noyau(e, sauvegarde_auto=False)
    e.base.unlink()
    Noyau(e, sauvegarde_auto=False).fermer()
    cx = sqlite3.connect(e.base)
    cx.execute("PRAGMA user_version=999")
    cx.close()
    with pytest.raises(IntegriteCompromise, match="plus récente"):
        Noyau(e, sauvegarde_auto=False)


def test_export_import_projet(noyau, projet, classeurs, tmp_path):
    p, eid = projet
    integrer(noyau, classeurs, sources=SOURCES)
    noyau.calculs.calculer(p.id, eid, moteurs=["M05"])
    noyau.projets.creer_version(p.id, "v")
    f = noyau.projets.exporter(p.id, tmp_path / "p.ccproj")
    contenu = zipfile.ZipFile(f).read("projet.json").decode()
    assert "VLOOKUP" not in contenu and "B6*B3" not in contenu
    autre = Noyau(Emplacements(tmp_path / "autre"), sauvegarde_auto=False)
    q = autre.projets.importer(f)
    assert q.reference == "T-001" and q.elements[0].profil.designation == "TEST 100"
    r = autre.calculs.resultats(q.id)
    assert len(r) == 1 and r[0].resultat.sorties["R"].valeur == pytest.approx(22) and r[0].a_jour is False
    with pytest.raises(DonneesInvalides, match="déjà présent"):
        autre.projets.importer(f)
    autre.fermer()


def test_catalogue(noyau, tmp_path):
    assert normaliser("IPE 200") == normaliser("ipe-200") and normaliser("HE 200 A") == normaliser("HEA200")
    f = tmp_path / "c.csv"
    f.write_text("famille;designation;h [mm];Iy [cm4];Iy [kN];zz [mm]\nT;TEST 1;10,5;100;1;1\nT;test1;1;1;1;1\nT;TEST 2;abc;-5;1;1\n",
                 "utf-8")
    a = lire_catalogue(f, "profil")
    assert len(a.lignes) == 2 and len(a.doublons) == 1 and len(a.erreurs) == 4
    assert a.lignes[0]["caracteristiques"]["h"] == {"valeur": 10.5, "unite": "mm"}
    assert a.lignes[1]["caracteristiques"] == {}
    with pytest.raises(DonneesInvalides, match="source"):
        noyau.catalogues.importer("profil", a, "")
    assert noyau.catalogues.importer("profil", a, "Fictif") == (2, 0)
    assert noyau.catalogues.importer("profil", a, "Fictif") == (0, 2)
    assert noyau.catalogues.trouver("profil", "test 1").caracteristiques["Iy"]["valeur"] == 100
    with pytest.raises(DonneesInvalides):
        lire_catalogue(ecrire_modele(tmp_path / "m.csv", "profil"), "profil")


def test_catalogue_vide_a_l_installation(noyau):
    assert noyau.catalogues.lister("profil") == [] and noyau.catalogues.lister("materiau") == []


def test_version_portable(tmp_path, monkeypatch):
    """Un fichier portable.txt à côté de l'exécutable : les données restent dans son dossier."""
    import sys

    from charpente.paths import emplacements_par_defaut

    monkeypatch.delenv("CHARPENTECALC_HOME", raising=False)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "CalculCharpentes.exe"))
    assert tmp_path not in emplacements_par_defaut().racine.parents
    (tmp_path / "portable.txt").write_text("")
    assert emplacements_par_defaut().racine == tmp_path / "donnees"
