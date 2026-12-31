"""Enchaînement automatique : tout se fait dans l'ordre, rien n'est refait pour rien, rien de périmé ne passe pour à jour, et ce qui revient à l'ingénieur lui revient."""

import gzip
import json
from pathlib import Path

import pytest
from test_surfaces import _batiment

from charpente.domaine.erreurs import DonneesInvalides
from charpente.donnees.catalogues import ApercuImport
from charpente.sections import bibliotheque as bib
from charpente.structure.modele import CasCharge, ChargePoint, ModeleStructure, ParametresBarre


@pytest.fixture
def pret(noyau):
    noyau.catalogues.importer("profil", ApercuImport(bib.lignes()), bib.SOURCE)
    noyau.catalogues.importer("materiau", ApercuImport(bib.lignes_aciers()), bib.SOURCE_ACIERS)

    def creer(m, ref="AUTO"):
        pid = noyau.projets.creer(reference=ref, designation="Bâtiment").id
        noyau.structure.enregistrer(pid, m)
        return pid

    return noyau, creer


def _petit(poteau="HEA200", poutre="IPE300"):
    m = _batiment()
    for b in m.barres:
        b.profil, b.materiau = poteau if b.nature == "Poteau" else poutre, "S235"
    m.combinaisons = []
    m.verifications = [ParametresBarre(barre=b.id, fleche_z=300, origine_fleche="essai") for b in m.barres if b.nature != "Poteau"]
    m.annexe.nom, m.annexe.par, m.annexe.confirmee = "Essai", "Essai", True
    return m


def _statuts(n, pid):
    return {x.etape.code: x.statut for x in n.automatisation.etat(pid)}


def test_du_modele_a_la_note_de_calcul(pret):
    n, creer = pret
    pid, a = creer(_petit()), n.automatisation
    assert _statuts(n, pid)["analyse"] == "En attente"
    cr = a.executer(pid)
    s = _statuts(n, pid)
    assert not cr.arret and [c for c, _ in cr.faites][:4] == ["combinaisons", "controle", "analyse", "descente"]
    assert {k for k, v in s.items() if v == "À jour"} == {"combinaisons", "controle", "analyse", "descente", "barres", "plans", "rapport"} and s["assemblages"] == s["fondations"] == "Sans objet" and s["hypotheses"] == "À viser" and s["visa"] == "En attente"
    m = n.structure.charger(pid)
    assert m.selection["genre"] == "complete" and len(m.combinaisons) >= 4
    x = {e.etape.code: e for e in a.etat(pid)}
    assert "équilibrés" in x["descente"].resume and all((n.projets.dossier(pid) / f).is_file() for e in x.values() for f in e.fichiers) and len(x["plans"].fichiers) == 2
    # rien n'a changé : rien n'est refait
    cr = a.executer(pid)
    assert not cr.faites and set(cr.gardees) >= {"analyse", "barres", "plans", "rapport"}
    assert len([j for j in n.projets.historique(pid) if j.categorie == "Automatisation"]) == 7  # chaque passage est au journal, une fois


def test_recalcul_selectif(pret):
    n, creer = pret
    pid, a = creer(_petit()), n.automatisation
    a.executer(pid)

    def change(faire):
        m = n.structure.charger(pid)
        faire(m)
        n.structure.enregistrer(pid, m)
        avant = _statuts(n, pid)
        return avant, {c for c, _ in a.executer(pid).faites}

    # une limite de flèche : l'analyse et les plans restent bons
    avant, faites = change(lambda m: setattr(m.verifications[0], "fleche_z", 200))
    assert avant["analyse"] == avant["plans"] == "À jour" and avant["barres"] == "À refaire" and faites == {"barres", "rapport"}
    # une charge : tout le calcul, mais pas les plans
    avant, faites = change(lambda m: setattr(m.surfaces[0].charges[1], "q", -2.5))
    assert avant["barres"] != "À jour" and faites == {"combinaisons", "controle", "analyse", "descente", "barres", "rapport"}
    # un profilé : tout
    _, faites = change(lambda m: setattr(m.barre("S1"), "profil", "IPE330"))
    assert faites == {"combinaisons", "controle", "analyse", "descente", "barres", "plans", "rapport"}
    # un fichier effacé est refait, et lui seul
    f = next(e for e in a.etat(pid) if e.etape.code == "rapport").fichiers[0]
    (n.projets.dossier(pid) / f).unlink()
    assert {c for c, _ in a.executer(pid).faites} == {"rapport"}


def test_catalogue_modifie_perime_les_resultats(pret):
    n, creer = pret
    pid = creer(_petit())
    n.automatisation.executer(pid)
    c = dict(n.catalogues.trouver("materiau", "S235").caracteristiques)
    c["fy"] = {"valeur": 220, "unite": "MPa"}
    n.catalogues.enregistrer("materiau", "S235", c, "essai")
    s = _statuts(n, pid)
    assert "À jour" not in (s["controle"], s["analyse"], s["barres"], s["rapport"])


def test_proposition_de_profiles(pret):
    """Solives trop faibles : une solution est proposée, rien ne change sans accord ; acceptée, elle passe et tout est refait."""
    n, creer = pret
    pid, a = creer(_petit(poutre="IPE160")), n.automatisation
    cr = a.executer(pid)
    x = {e.etape.code: e for e in a.etat(pid)}
    assert not cr.arret and x["barres"].alerte and x["proposition"].statut == "À décider" and x["proposition"].details
    rev = n.structure.revision(pid)
    assert {b.profil for b in n.structure.charger(pid).barres} == {"HEA200", "IPE160"}
    a.decider(pid, True)
    assert n.structure.revision(pid) == rev + 1 and _statuts(n, pid)["analyse"] != "À jour"
    a.executer(pid)
    x = {e.etape.code: e for e in a.etat(pid)}
    assert not x["barres"].details and x["proposition"].statut == "Sans objet" and "satisfont" in x["barres"].resume
    with pytest.raises(DonneesInvalides, match="Aucune proposition"):
        a.decider(pid, True)


def test_proposition_ecartee_n_est_pas_reproposee(pret):
    n, creer = pret
    pid, a = creer(_petit(poutre="IPE160")), n.automatisation
    a.executer(pid)
    a.decider(pid, False)
    assert _statuts(n, pid)["proposition"] == "Écartée" and "proposition" not in {c for c, _ in a.executer(pid).faites}


def test_visas(pret):
    """Un visa demande un nom, des données complètes, des contrôles satisfaits et une réponse aux points laissés ouverts. Il tombe si ce qu'il couvre change."""
    n, creer = pret
    m = _petit()
    m.surfaces[0].charges[0].origine = ""
    pid, a = creer(m), n.automatisation
    a.executer(pid)
    with pytest.raises(DonneesInvalides, match="origine non renseignée"):
        a.viser(pid, "hypotheses")
    m = n.structure.charger(pid)
    m.surfaces[0].charges[0].origine = "Fiche du fabricant"
    n.structure.enregistrer(pid, m)
    a.executer(pid)
    n.definir_parametre("utilisateur", "")
    with pytest.raises(DonneesInvalides, match="Votre nom"):
        a.viser(pid, "hypotheses")
    n.definir_parametre("utilisateur", "Ingénieure")
    a.viser(pid, "hypotheses")
    assert _statuts(n, pid)["hypotheses"] == "Visé" and _statuts(n, pid)["visa"] == "À viser"
    with pytest.raises(DonneesInvalides, match="points à justifier"):
        a.viser(pid, "visa")
    a.viser(pid, "visa", "Assemblages et fondations traités à part, note NC-02.")
    x = next(e for e in a.etat(pid) if e.etape.code == "visa")
    assert x.statut == "Visé" and "Ingénieure" in x.resume and x.auteur == "Ingénieure"
    m = n.structure.charger(pid)
    m.surfaces[0].charges[1].q = -2.9
    n.structure.enregistrer(pid, m)
    s = _statuts(n, pid)
    assert s["hypotheses"] == "À viser" and s["visa"] == "En attente"
    a.executer(pid), a.viser(pid, "hypotheses")
    assert next(e for e in a.etat(pid) if e.etape.code == "visa").resume == "Ce qui était visé a changé depuis."


def test_visa_refuse_si_un_controle_echoue(pret):
    n, creer = pret
    pid, a = creer(_petit(poutre="IPE160")), n.automatisation
    a.executer(pid), a.viser(pid, "hypotheses")
    with pytest.raises(DonneesInvalides, match="ne sont pas satisfaits"):
        a.viser(pid, "visa", "vu")


def test_arret_a_la_premiere_erreur(pret):
    n, creer = pret
    m = _petit()
    m.appuis = []
    pid, a = creer(m), n.automatisation
    cr = a.executer(pid)
    x = {e.etape.code: e for e in a.etat(pid)}
    assert "Contrôle du modèle" in cr.arret and x["controle"].statut == "En erreur" and any("appui" in t for t in x["controle"].details) and x["analyse"].statut == "En attente"
    m = n.structure.charger(pid)
    m.appuis = _batiment().appuis
    n.structure.enregistrer(pid, m)
    assert not a.executer(pid).arret


def test_donnees_manquantes_dites(pret):
    n, creer = pret
    m = _petit()
    m.cas[1].categorie = ""
    pid = creer(m)
    x = {e.etape.code: e for e in n.automatisation.etat(pid)}
    assert x["combinaisons"].statut == "À compléter" and "Q" in x["combinaisons"].manques[0]
    vide = n.projets.creer(reference="VIDE", designation="Vide").id
    assert n.automatisation.etat(vide)[2].manques and not n.automatisation.executer(vide).faites


def test_hall_de_demonstration_complet(pret):
    """Hall fait par la conception automatique, avec assemblages : combinaisons saisies gardées, dix étapes, puis rien à refaire."""
    n, creer = pret
    f = Path(__file__).parents[1] / "demonstrations/0.17.2/EXEMPLE-1.modele.json.gz"
    m = ModeleStructure.model_validate(json.loads(gzip.decompress(f.read_bytes()))["modele"])
    m.selection, m.combinaisons = None, [c for c in m.combinaisons if c.type == "ELU"][::10] + [c for c in m.combinaisons if c.type == "ELS"][:4]
    pid, a = creer(m, "HALL"), n.automatisation
    cr = a.executer(pid)
    s = _statuts(n, pid)
    assert not cr.arret and s["combinaisons"] == "Sans objet" and s["assemblages"] == s["plans"] == s["rapport"] == "À jour"
    assert not a.executer(pid).faites


def test_passages_ineffacables(pret):
    from sqlalchemy import update
    from sqlalchemy.exc import DatabaseError

    from charpente.donnees.base import EtapeFaite

    n, creer = pret
    pid = creer(_petit())
    n.automatisation.executer(pid, "controle")
    assert {c for c, v in _statuts(n, pid).items() if v == "À jour"} == {"combinaisons", "controle"}  # seulement ce qui a été demandé et ce dont il dépend
    with pytest.raises(DatabaseError), n.sessions.begin() as s:
        s.execute(update(EtapeFaite).values(statut="vise"))
    n.projets.corbeille(pid) if hasattr(n.projets, "corbeille") else None


def test_damiers_signales_et_annexe_lue_par_l_equilibre(pret):
    """Deux cas d'exploitation pris ensemble : l'étape le dit. Un coefficient EQU changé dans l'annexe refait la descente de charges, pas l'analyse."""
    n, creer = pret
    m = _petit()
    m.cas.append(CasCharge(id="Q2", nature="Exploitation", categorie="B : bureaux", origine="essai"))
    m.charges_points.append(ChargePoint(cas="Q2", point="A2", fz=-1))
    pid = creer(m)
    n.automatisation.executer(pid, "descente")
    e = {x.etape.code: x for x in n.automatisation.etat(pid)}
    assert "travées alternées" in e["combinaisons"].details[0] and e["analyse"].statut == e["descente"].statut == "À jour"
    m = n.structure.charger(pid)
    m.annexe.valeurs["gamma_g_inf_equ"] = 0.95
    n.structure.enregistrer(pid, m)
    e = {x.etape.code: x.statut for x in n.automatisation.etat(pid)}
    assert e["descente"] != "À jour"


def test_double_comptage_probable_arrete_l_enchainement(pret):
    """Une charge de plancher ressaisie sur sa solive : l'enchaînement s'arrête au contrôle et demande une réponse ; déclarée distincte, il reprend."""
    from charpente.structure import doublons, surfaces
    from charpente.structure.modele import SAISIE, ChargeBarre

    n, creer = pret
    m = _petit()
    c = next(c for c in surfaces.derivees(m) if c.cas == "G" and c.q2 is None)
    m.charges_barres.append(ChargeBarre(cas="G", barre=c.barre, q1=c.q1, a=c.a, b=c.b, source=SAISIE))
    pid = creer(m)
    n.automatisation.executer(pid)
    e = {x.etape.code: x for x in n.automatisation.etat(pid)}
    assert e["controle"].statut == "À compléter" and "Double comptage probable" in e["controle"].manques[0] and e["analyse"].statut == "En attente"
    m = n.structure.charger(pid)
    P, M = n.structure.catalogues(m)
    for d in doublons.chercher(m, P, M):
        doublons.declarer(m, d.cle, "Seconde couche de même poids", "Essai", "", P, M)
    n.structure.enregistrer(pid, m)
    n.automatisation.executer(pid, "analyse")
    e = {x.etape.code: x for x in n.automatisation.etat(pid)}
    assert e["controle"].statut == e["analyse"].statut == "À jour"


def test_batiment_a_etages_de_bout_en_bout(pret):
    """Du programme à la note : le bâtiment généré passe par toutes les étapes ; les barres trop faibles reçoivent une proposition, que l'on accepte, puis tout est refait."""
    import importlib.util

    from charpente.structure import etages

    s = importlib.util.spec_from_file_location("b", Path(__file__).parents[1] / "outils/validation/batiment_etages.py")
    ref = importlib.util.module_from_spec(s)
    s.loader.exec_module(ref)
    n, creer = pret
    m, _ = etages.generer(ModeleStructure(), ref.batiment(travees_x=[6, 6], hauteurs=[3.5, 3.2], zones=[], tremies=[], solive="IPE180", maintien="Bac fixé, essai"))
    etages.preparer(m, *n.structure.catalogues(m))
    pid = creer(m)
    cr = n.automatisation.executer(pid)
    e = {x.etape.code: x for x in n.automatisation.etat(pid)}
    assert not cr.arret and e["analyse"].statut == e["barres"].statut == e["descente"].statut == "À jour" and e["proposition"].statut == "À décider"
    n.automatisation.decider(pid, True)
    assert n.structure.charger(pid).barre("SO1-1").profil != "IPE180"
    cr = n.automatisation.executer(pid)
    e = {x.etape.code: x for x in n.automatisation.etat(pid)}
    assert not cr.arret and e["barres"].statut == e["rapport"].statut == "À jour" and "SO1-1" not in " ".join(e["barres"].details)
