"""Défauts trouvés par la revue de la 0.2.0. Chacun a d'abord été reproduit sur l'ancien code, puis corrigé."""

import json
import os
import sqlite3
import zipfile
from pathlib import Path

import pytest
from test_structure import ART, ENC, MATERIAUX, SECTIONS, calc, controler, extremes, g, modele, poutre

from charpente.domaine.erreurs import DonneesInvalides, IntegriteCompromise
from charpente.donnees import base as B
from charpente.donnees import sauvegardes
from charpente.noyau import Noyau
from charpente.paths import Emplacements
from charpente.structure import generateurs
from charpente.structure.modele import CasCharge, ChargeBarre, Combinaison, ModeleStructure
from charpente.structure.solveur import Instabilite

SIMPLE = {"A": ART, "B": ["dz"]}
textes = lambda m, gravite, s=SECTIONS: " ".join(c.texte for c in controler(m, s, MATERIAUX) if c.gravite == gravite)  # noqa: E731


# ---------------------------------------------------------------- solveur et contrôles


@pytest.mark.parametrize("angle", [0.1, 0.4, 89.6, 90.4, 179.7])
def test_section_presque_droite_refusee_en_analyse_plane(angle):
    m = poutre(6, SIMPLE, [dict(barre="P", q1=-10)])
    m.barres[0].angle = angle  # 0,4° divisait la flèche par deux
    with pytest.raises(DonneesInvalides, match="inclinée"):
        calc(m)


@pytest.mark.parametrize("angle,inertie", [(0, 4000), (180, 4000), (-180, 4000), (90, 300), (270, 300), (-90, 300)])
def test_section_droite_ou_a_plat(angle, inertie):
    m = poutre(6, SIMPLE, [dict(barre="P", q1=-10)])
    m.barres[0].angle = angle
    assert abs(calc(m).fleches("P", ["G"])["fleche_z"].valeur if angle % 180 == 0 else calc(m).fleches("P", ["G"])["fleche_y"].valeur) == \
        pytest.approx(5 * 10 * 6**4 / (384 * 210e6 * inertie * 1e-8), rel=1e-6)


@pytest.mark.parametrize("charge", [dict(a=5.0), dict(a=2.0, b=2.0008), dict(a=4.9995)])
def test_charge_sur_longueur_nulle_refusee(charge):
    with pytest.raises(DonneesInvalides, match="serait ignorée"):  # elle disparaissait sans un mot
        calc(poutre(5, SIMPLE, [dict(barre="P", q1=-10, **charge)]))


def test_charge_courte_conservee():
    assert calc(poutre(5, SIMPLE, [dict(barre="P", q1=-1000, a=2, b=2.01)])).reactions_noeuds("G")[:, 2].sum() == pytest.approx(10)


def test_cas_et_combinaison_de_meme_nom():
    with pytest.raises(DonneesInvalides, match="à la fois"):
        calc(poutre(6, SIMPLE, [dict(barre="P", q1=-10)], combis=[dict(id="G", facteurs={"G": 2.0})]))


@pytest.mark.parametrize("facteurs", [{}, {"G": 0.0}])
def test_combinaison_sans_effet_refusee(facteurs):
    with pytest.raises(DonneesInvalides, match="aucun coefficient"):
        calc(poutre(6, SIMPLE, [dict(barre="P", q1=-10)], combis=[dict(id="E", facteurs=facteurs)]))


def test_cas_oublie_des_combinaisons_signale():
    m = poutre(6, SIMPLE, [dict(barre="P", q1=-10), dict(barre="P", q1=-50, cas="Q")], cas=("G", "Q"), combis=[dict(id="E", facteurs={"G": 1.35})])
    assert "absent de toutes les combinaisons : Q" in textes(m, "avertissement")


def test_recouvrement_partiel_refuse():
    m = modele({"A": (0, 0), "B": (3, 0), "C": (6, 0)}, [("P", "A", "C"), ("Q", "A", "B")], {"A": ART, "C": ["dz"]}, [dict(barre="P", q1=-10)])
    with pytest.raises(DonneesInvalides, match="se recouvrent entre A et B"):
        calc(m)


def test_croisement_sans_point_commun_signale():
    m = modele({"A": (0, 0), "B": (4, 4), "C": (0, 4), "D": (4, 0)}, [("P", "A", "B"), ("Q", "C", "D"), ("R", "A", "C"), ("S", "B", "D")], {"A": ENC, "D": ENC})
    assert "1 croisement(s) de barres non reliées : P et Q" in textes(m, "avertissement")
    m = modele({"A": (0, 0), "B": (4, 4), "C": (0, 4), "D": (4, 0), "X": (2, 2)}, [("P", "A", "B"), ("Q", "C", "D")], {"A": ENC, "D": ENC})
    assert "croisement" not in textes(m, "avertissement")


def test_charge_au_droit_d_une_articulation():
    def m(a, **k):
        return modele({"A": (0, 0), "B": (4, 0), "C": (8, 0)}, [("P", "A", "B"), dict(id="Q", i="B", j="C", relache_i=["My"])],
                      {"A": ENC, "B": ["dz"], "C": ["dz"]}, [dict(barre="Q", a=a, **k)])
    with pytest.raises(DonneesInvalides, match="about dont la liaison est libre"):  # le moment partait dans l'autre barre
        calc(m(0, genre="moment", direction="y", q1=10))
    r = calc(m(0.01, genre="moment", direction="y", q1=10))
    assert extremes(r, "P")["My"] == pytest.approx((0, 0), abs=1e-9) and max(map(abs, extremes(r, "Q")["My"])) == pytest.approx(10, rel=3e-3)
    assert calc(m(0, genre="ponctuelle", q1=-5)).reactions_noeuds("G")[:, 2].sum() == pytest.approx(5)  # sans ambiguïté : acceptée


def test_poteau_mal_aplombe_garde_son_orientation():
    f = []
    for dy in (0, 1e-4, 1e-3, 4.9e-3):
        m = modele({"A": (0, 0, 0), "B": (0, dy, 5)}, [("P", "A", "B")], {"A": ENC}, noeuds=[dict(point="B", fx=1)], plan=False)
        f.append(calc(m).deplacement_noeuds("G")[1][0])
    assert f == pytest.approx([f[0]] * 4, rel=1e-4)  # à 1 mm près, le poteau pivotait de 90° et fléchissait 13 fois plus
    m.points[1].y = 0.05
    assert "presque vertical" in textes(m, "avertissement")


@pytest.mark.parametrize("h", [1e-3, 1e-2])
def test_structure_presque_instable_inexploitable(h):
    m = modele({"A": (0, 0), "B": (5, h), "C": (10, 0)}, [dict(id="P", i="A", j="B", relache_j=["My"]), ("Q", "B", "C")], {"A": ART, "C": ART},
               noeuds=[dict(point="B", fz=-10)])
    try:
        a = calc(m).avertissements
    except Instabilite:
        return
    assert a and a[0].startswith("Résultat inexploitable : B se déplace")


def test_unites_invraisemblables_signalees():
    m = poutre(6, SIMPLE, [dict(barre="P", q1=-10)])
    assert "rayon de giration" in textes(m, "avertissement", {"S": {**SECTIONS["S"], "Iy": g(4000, "mm⁴")}})
    assert "rayon de giration" not in textes(m, "avertissement")
    assert "nulle" in textes(modele({"A": (0, 0), "B": (0, 5)}, [("P", "A", "B")], {"A": ENC}, [dict(barre="P", q1=-10, repere="projete")]), "avertissement")


def test_instabilite_conforme_au_rang_de_la_matrice():
    """Décision du solveur comparée au rang exact (SVD dense), sur des ossatures aléatoires dont on retire barres, appuis et liaisons."""
    from rang import comparer

    bilan, desaccords = comparer(range(400))
    assert desaccords == []
    assert bilan["stable"] > 40 and bilan["instable"] > 200


# ---------------------------------------------------------------- données


def _projet(n, sections=SECTIONS):
    n.catalogues.enregistrer("profil", "S", sections["S"], "Fictif", "F")
    n.catalogues.enregistrer("profil", "T", sections["T"], "Fictif", "F")
    n.catalogues.enregistrer("materiau", "M", MATERIAUX["M"], "Fictif")
    p = n.projets.creer(reference="REVUE", designation="Fictif")
    m = generateurs.poutre_continue(ModeleStructure(), [6, 6], "S", "M")
    m.cas, m.charges_barres = [CasCharge(id="G")], [ChargeBarre(cas="G", barre="P1", q1=-10)]
    m.combinaisons = [Combinaison(id="E", facteurs={"G": 1.5}, origine="Fictif")]
    n.structure.enregistrer(p.id, m)
    return p.id


@pytest.fixture
def autre(tmp_path):
    n = Noyau(Emplacements(tmp_path / "autre poste"), sauvegarde_auto=False)
    yield n
    n.fermer()


def _base_010(chemin):
    chemin.parent.mkdir(parents=True, exist_ok=True)
    cx = sqlite3.connect(chemin)
    cx.executescript((Path(__file__).parent / "donnees_0_1_0" / "base.sql").read_text("utf-8"))
    cx.execute("PRAGMA user_version=1")
    cx.commit()
    cx.close()


def test_migration_interrompue_puis_reprise(tmp_path, monkeypatch):
    f = tmp_path / "base" / "charpente.db"
    _base_010(f)
    bonnes = B.MIGRATIONS[2]
    monkeypatch.setitem(B.MIGRATIONS, 2, [*bonnes[:4], "INSTRUCTION FAUSSE"])
    with pytest.raises(Exception, match="FAUSSE"):
        B.ouvrir(f)
    monkeypatch.setitem(B.MIGRATIONS, 2, bonnes)
    moteur, _ = B.ouvrir(f)  # échouait : « duplicate column name »
    moteur.dispose()
    cx = sqlite3.connect(f)
    assert cx.execute("PRAGMA user_version").fetchone()[0] == B.VERSION_SCHEMA
    cx.close()


def test_sauvegarde_avant_migration_garde_son_schema(tmp_path):
    e = Emplacements(tmp_path).creer()
    _base_010(e.base)
    s = sauvegardes.creer(e, "avant-migration")
    assert json.loads(zipfile.ZipFile(s).read("manifeste.json"))["schema"] == 1  # donc restaurable avec la 0.1.0


@pytest.mark.parametrize("fautif", ["projets.ancien", "projets", "charpente.ancienne", "charpente.db"])
def test_restauration_tout_ou_rien(noyau, monkeypatch, fautif):
    n = noyau
    _projet(n)
    c = n.sauvegarder()
    n.projets.creer(reference="APRES", designation="x")
    (n.emp.projets / "nouveau.txt").write_text("x")
    vrai, fait = os.replace, []

    def panne(a, b):
        if Path(b).name == fautif and not fait:
            fait.append(1)
            raise PermissionError("ouvert dans un autre programme")
        return vrai(a, b)

    monkeypatch.setattr(os, "replace", panne)
    with pytest.raises(DonneesInvalides, match="Rien n'a été modifié"):
        n.restaurer(c)
    monkeypatch.undo()
    assert fait and {p.reference for p in n.projets.lister()} == {"REVUE", "APRES"} and (n.emp.projets / "nouveau.txt").exists()
    n.restaurer(c)
    assert [p.reference for p in n.projets.lister()] == ["REVUE"] and not (n.emp.projets / "nouveau.txt").exists()


def _alterer(source, cible, fn, fichiers=()):
    with zipfile.ZipFile(source) as z, zipfile.ZipFile(cible, "w") as o:
        o.writestr("projet.json", fn(z.read("projet.json").decode()))
        for n, t in fichiers:
            o.writestr(n, t)
    return cible


def test_import_ne_sort_pas_de_son_dossier(noyau, autre, tmp_path):
    pid = _projet(noyau)
    z = noyau.projets.exporter(pid, tmp_path / "p.zip")
    m = _alterer(z, tmp_path / "m.zip", lambda t: t.replace(pid, "../../evasion"), [("fichiers/x.txt", "dehors")])
    with pytest.raises(IntegriteCompromise, match="anormal"):
        autre.projets.importer(m)
    assert not list(tmp_path.rglob("x.txt")) and autre.projets.lister() == []
    for t in ("{}", '{"projet": {}}', "[]", '{"projet": 3}'):
        with pytest.raises(IntegriteCompromise, match="rien n'a été importé"):
            autre.projets.importer(_alterer(z, tmp_path / "i.zip", lambda _, t=t: t))
    assert autre.projets.lister() == []


def test_import_garde_les_profils_du_modele(noyau, autre, tmp_path):
    n, pid = noyau, _projet(noyau)
    avant = n.structure.analyser(pid).fleches("P1", ["G"])["fleche_z"].valeur
    z = n.projets.exporter(pid, tmp_path / "p.zip")
    autre.catalogues.enregistrer("profil", "S", {**SECTIONS["S"], "Iy": g(40, "cm⁴")}, "Autre source", "F")
    q = autre.projets.importer(z)
    assert autre.structure.charger(q.id).barres[0].profil.startswith("S#")  # le « S » local, différent, n'est ni utilisé ni remplacé
    assert autre.structure.analyser(q.id).fleches("P1", ["G"])["fleche_z"].valeur == pytest.approx(avant, rel=1e-12)


def test_import_sur_poste_sans_catalogue(noyau, autre, tmp_path):
    pid = _projet(noyau)
    noyau.structure.analyser(pid)
    q = autre.projets.importer(noyau.projets.exporter(pid, tmp_path / "p.zip"))
    # jusqu'à la 0.25.1, l'analyse importée passait pour « à jour » : des résultats modifiés dans le fichier étaient acceptés. Elle est à refaire, avec les profilés reçus
    assert autre.structure.etat(q.id) == "périmée"
    assert autre.structure.analyser(q.id).fleches("P1", ["G"])["fleche_z"].valeur == pytest.approx(noyau.structure.derniere(pid)[1].fleches("P1", ["G"])["fleche_z"].valeur, rel=1e-12)
    assert autre.structure.etat(q.id) == "à jour"


def test_retour_a_une_version_sans_structure(noyau):
    p = noyau.projets.creer(reference="V", designation="x")
    v = noyau.projets.creer_version(p.id, "avant la structure")
    noyau.structure.enregistrer(p.id, generateurs.poutre_continue(ModeleStructure(), [6], "S", "M"))
    noyau.projets.restaurer_version(p.id, v)
    assert noyau.structure.charger(p.id).barres == [] and len(noyau.structure.charger(p.id, 1).barres) == 1


def test_element_different_du_modele_bloque_le_calcul(noyau):
    n, pid = noyau, _projet(noyau)
    n.structure.analyser(pid)
    n.structure.synchroniser_elements(pid)
    e = n.projets.obtenir(pid).elements[0]
    n.projets.valider_element(e.id, "Testeur")
    m = n.structure.charger(pid)
    m.barres[0].profil = "T"
    n.structure.enregistrer(pid, m)
    n.structure.analyser(pid)  # efforts de T, élément encore en S : le calcul passait
    with pytest.raises(DonneesInvalides, match="profilé différent"):
        n.calculs.calculer(pid, e.id)
    n.structure.synchroniser_elements(pid)
    n.projets.valider_element(e.id, "Testeur")
    n.calculs.calculer(pid, e.id)


def test_analyse_inexploitable_n_alimente_rien(noyau):
    n, pid = noyau, _projet(noyau)
    m = n.structure.charger(pid)
    m.charges_barres[0].q1 = -1e7
    n.structure.enregistrer(pid, m)
    n.structure.analyser(pid)
    assert n.structure.etat(pid) == "inexploitable"
    with pytest.raises(DonneesInvalides, match="inexploitable"):
        n.structure.verifier_pret(pid)


def test_analyse_d_un_ancien_solveur_perimee(noyau, monkeypatch):
    pid = _projet(noyau)
    noyau.structure.analyser(pid)
    monkeypatch.setattr("charpente.structure.service.SIGNATURE", "99")
    noyau.structure._etat_connu = (None, "")
    assert noyau.structure.etat(pid) == "périmée"


# ---------------------------------------------------------------- moteurs et réseau


def test_bibliotheque_sans_limite(noyau):
    r = noyau.registre
    noms = [r.creer(f"Moteur {i}") for i in range(300)]
    assert noms[-1] == "M0300" and len(r.tous()) == 300
    r.creer("Grand numéro", identifiant="M9999")
    assert r.creer("Suivant") == "M10000" and r.identifiants()[-2:] == ["M9999", "M10000"]
    r.supprimer("M10000")
    assert r.creer("Encore") == "M10001"  # un numéro supprimé n'est jamais redonné


def test_verrou_reseau_complet():
    import _socket
    import socket

    from charpente.securite.reseau import ConnexionInterdite, verrouiller

    verrouiller()
    for f in ("gethostbyname_ex", "gethostbyaddr", "getnameinfo", "getaddrinfo", "create_connection"):
        with pytest.raises(ConnexionInterdite):
            getattr(socket, f)("exemple.invalid")
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        assert hasattr(s, "sendmsg") == hasattr(_socket.socket, "sendmsg")  # en inventer un empêchait asyncio, donc le logiciel, de démarrer sous Windows
        for f in ("connect", "sendto", "bind", "listen", *(["sendmsg"] if hasattr(s, "sendmsg") else [])):
            with pytest.raises(ConnexionInterdite):
                getattr(s, f)()


def test_aucun_nombre_de_moteurs_fige_dans_le_code():
    import re

    for f in (Path(__file__).parents[1] / "src").rglob("*.py"):
        t = f.read_text("utf-8")
        assert not re.search(r"range\((1, )?1[78]\)|== 17|IDENTIFIANTS\b", t), f


