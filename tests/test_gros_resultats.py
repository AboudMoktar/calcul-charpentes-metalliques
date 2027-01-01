"""États des combinaisons gardés sur le disque : les nombres de la mémoire, au bit près, et jamais lus s'ils manquent ou ont changé."""

import gc
import json
import pickle
from pathlib import Path

import numpy as np
import pytest
from test_automatisation import pret  # noqa: F401
from test_etages import M, P, batiment

from charpente import parallele
from charpente.domaine.erreurs import DonneesInvalides, IntegriteCompromise
from charpente.structure import etages, gros_resultats, resultats
from charpente.structure.modele import ModeleStructure
from charpente.structure.resultats import ResultatAnalyse, analyser
from charpente.structure.verification import verifier_modele

GRANDEURS = gros_resultats.GRANDEURS


@pytest.fixture(scope="module")
def petit():
    """Bâtiment à croix de tirants, second ordre, 25 combinaisons ELU et ELS."""
    m, _ = etages.generer(ModeleStructure(), batiment(travees_x=[6, 6], travees_y=[5], hauteurs=[3.5, 3.2], zones=[], tremies=[], maintien="Essai"))
    etages.preparer(m, P, M)
    m.combinaisons = m.combinaisons[::max(1, len(m.combinaisons) // 25)]
    return m, analyser(m, P, M)


@pytest.fixture
def disque(monkeypatch):
    monkeypatch.setattr(gros_resultats, "SEUIL", 0)


def _memes(r, ref, tol=0.0):
    assert r.cas == ref.cas and r.combinaisons == ref.combinaisons
    for g in GRANDEURS:
        a, b = getattr(r, g), getattr(ref, g)
        assert a.shape == b.shape and np.abs(a - b).max() <= tol * np.abs(b).max(), g


def test_memes_nombres_au_bit_pres(petit, disque, monkeypatch, tmp_path):
    m, ref = petit
    monkeypatch.setattr(resultats, "LOT", 10**6)  # même découpage qu'en mémoire : seul le rangement change
    monkeypatch.setenv("CHARPENTECALC_PROCESSUS", "1")
    r = analyser(m, P, M, dossier=tmp_path / "x")
    assert ref.fichiers is None and set(r.fichiers) == set(GRANDEURS) and not r.extremites.flags.writeable
    _memes(r, ref)
    s = r.sources("ELU")
    assert r.enveloppes(s) == ref.enveloppes(s)
    a, b = verifier_modele(m, r, P, M), verifier_modele(m, ref, P, M)
    assert {k: (x.etat, x.taux) for k, x in a.items()} == {k: (x.etat, x.taux) for k, x in b.items()}


def test_par_lots_et_reparti(petit, disque, monkeypatch, tmp_path):
    """Par lots de huit, sur place puis sur deux processus : l'ordre et les états sont les mêmes, à la précision de convergence du second ordre."""
    m, ref = petit
    monkeypatch.setenv("CHARPENTECALC_PROCESSUS", "1")
    faits = []
    r = analyser(m, P, M, progres=lambda k, n: faits.append((k, n)), dossier=tmp_path / "a")
    _memes(r, ref, 1e-8)
    assert faits[-1] == (len(m.combinaisons),) * 2 and [k for k, _ in faits] == sorted(k for k, _ in faits)
    monkeypatch.setenv("CHARPENTECALC_PROCESSUS", "2")
    monkeypatch.setattr(resultats, "SEUIL_PARALLELE", 0)
    _memes(analyser(m, P, M, dossier=tmp_path / "b"), r)


def test_transmis_sans_copie(petit, disque, tmp_path):
    """Un autre processus reçoit l'adresse du fichier, non son contenu."""
    r = analyser(petit[0], P, M, dossier=tmp_path / "x")
    octets = pickle.dumps(r)
    assert len(octets) < sum(getattr(r, g).nbytes for g in GRANDEURS) / 3
    _memes(pickle.loads(octets), r)


def test_enregistre_relu_altere_absent(petit, disque, tmp_path):
    m, _ = petit
    r = analyser(m, P, M, dossier=tmp_path / "x")
    d = json.loads(json.dumps(r.en_json()))
    assert not set(GRANDEURS) & set(d["tableaux"]) and all(len(x["empreinte"]) == 64 for x in d["fichiers"].values())
    _memes(ResultatAnalyse.depuis_json(d, tmp_path / "x"), r)
    with pytest.raises(IntegriteCompromise, match="relancez"):
        ResultatAnalyse.depuis_json(d)
    f = tmp_path / "x/extremites.f8"
    copie = bytearray(f.read_bytes())
    copie[len(copie) // 2] ^= 1
    (tmp_path / "y").mkdir()
    for g in GRANDEURS:
        (tmp_path / f"y/{g}.f8").write_bytes(copie if g == "extremites" else (tmp_path / f"x/{g}.f8").read_bytes())
    with pytest.raises(IntegriteCompromise, match="altérés"):
        ResultatAnalyse.depuis_json(d, tmp_path / "y")
    with pytest.raises(IntegriteCompromise, match="plus sur ce poste"):
        ResultatAnalyse.depuis_json(d, tmp_path / "z")


def test_le_second_calcul_donne_la_meme_empreinte(petit, disque, tmp_path):
    a, b = (analyser(petit[0], P, M, dossier=tmp_path / n) for n in "ab")
    assert a.fichiers == b.fichiers


def test_echec_ou_interruption_ne_laisse_rien(petit, disque, monkeypatch, tmp_path):
    m = petit[0].model_copy(deep=True)
    monkeypatch.setenv("CHARPENTECALC_PROCESSUS", "1")

    def stop(k, n):
        raise DonneesInvalides("Arrêt demandé")

    with pytest.raises(DonneesInvalides, match="Arrêt"):
        analyser(m, P, M, progres=stop, dossier=tmp_path / "x")
    for c in m.combinaisons:
        c.facteurs = {k: 60 * v for k, v in c.facteurs.items()}
    with pytest.raises(DonneesInvalides, match="Combinaison"):
        analyser(m, P, M, dossier=tmp_path / "x")
    assert not (tmp_path / "x").exists()


def test_dossier_temporaire_efface_avec_le_resultat(petit, disque):
    r = analyser(petit[0], P, M)
    d = Path(r._dossier)
    assert d.is_dir()
    del r
    gc.collect()
    gros_resultats.effacer(d)  # Windows n'efface un fichier qu'une fois fermé : le second passage, fait d'office à l'analyse suivante et à la fermeture, y suffit
    assert not d.exists() and d not in gros_resultats._a_effacer


def test_dossier_temporaire_repris_s_il_resiste(petit, disque, monkeypatch, tmp_path):
    """Un fichier encore ouvert garde son dossier : il est noté, puis effacé dès que possible. Rien ne s'accumule."""
    import shutil

    d = tmp_path / "ouvert"
    d.mkdir()
    vrai = shutil.rmtree
    monkeypatch.setattr(shutil, "rmtree", lambda *a, **k: None)
    gros_resultats.effacer(d)
    assert d in gros_resultats._a_effacer
    monkeypatch.setattr(shutil, "rmtree", vrai)
    analyser(petit[0], P, M, dossier=tmp_path / "autre")
    assert not d.exists() and d not in gros_resultats._a_effacer


def test_processus_perdu_tout_est_refait(petit, disque, monkeypatch, tmp_path):
    """Un processus de calcul disparaît après deux lots reçus : le calcul reprend sur place, sans état en double."""
    m, ref = petit

    def casse(fonction, elements, *contexte, lot=None, recevoir=None, **k):
        recevoir(0, fonction(elements[:lot], *contexte))
        recevoir(lot, fonction(elements[lot:2 * lot], *contexte))
        return None

    monkeypatch.setattr(resultats, "SEUIL_PARALLELE", 0)
    monkeypatch.setattr(resultats, "repartir", casse)
    _memes(analyser(m, P, M, dossier=tmp_path / "x"), ref, 1e-8)


def _double(x, k):
    return [k * i for i in x]


def test_repartir_remet_les_tranches_dans_l_ordre(monkeypatch):
    monkeypatch.setenv("CHARPENTECALC_PROCESSUS", "2")
    recu, faits = [], []
    assert parallele.repartir(_double, list(range(23)), 3, lot=4, recevoir=lambda i, x: recu.append((i, x)), avance=faits.append) == []
    assert [i for i, _ in recu] == [0, 4, 8, 12, 16, 20] and sum((x for _, x in recu), []) == [3 * i for i in range(23)] and faits[-1] == 23


def test_dans_un_projet(pret, petit, disque):  # noqa: F811
    """Un seul dossier par projet : la nouvelle analyse remplace la précédente, dont la base garde l'empreinte. Fichiers perdus : l'analyse est à relancer, jamais lue à moitié. Projet supprimé : rien ne reste."""
    n, creer = pret
    pid = creer(petit[0])
    base = n.projets.emp.resultats / pid
    n.structure.analyser(pid)
    assert len(list(base.iterdir())) == 1 and n.structure.etat(pid) == "à jour"
    premier = next(base.iterdir()).name
    n.structure._cache = None
    _memes(n.structure.derniere(pid)[1], petit[1], 1e-8)
    n.structure.analyser(pid)
    assert [x.name for x in base.iterdir()] != [premier] and len(list(base.iterdir())) == 1
    n.structure._cache, n.structure._etat_connu = None, (None, "absente")
    gc.collect()  # sous Windows, un fichier ouvert ne s'efface pas
    next(base.iterdir()).joinpath("q.f8").unlink()
    assert n.structure.derniere(pid) is None and n.structure.etat(pid) == "absente"
    n.structure.analyser(pid)
    assert n.structure.etat(pid) == "à jour"
    garde = next(base.iterdir())
    (base / "ancienne").mkdir()
    (base.parent / "projet_disparu" / "x").mkdir(parents=True)
    n.structure.purger()  # à l'ouverture du logiciel
    assert list(base.iterdir()) == [garde] and list(base.parent.iterdir()) == [base] and n.structure.etat(pid) == "à jour"
    n.structure._cache = None
    gc.collect()
    n.projets.mettre_corbeille(pid)
    n.projets.supprimer_definitivement(pid, n.projets.obtenir(pid).reference)
    assert not base.exists()
