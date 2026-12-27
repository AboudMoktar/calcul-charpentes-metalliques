"""Calcul réparti : mêmes résultats, mêmes erreurs, repli sur place."""

import numpy as np
import pytest
from test_solveur_etendu import M, P

from charpente import parallele
from charpente.domaine.erreurs import DonneesInvalides
from charpente.structure import generateurs, resultats, verification
from charpente.structure.modele import CasCharge, ChargeBarre, Combinaison, ModeleStructure


@pytest.fixture
def deux(monkeypatch):
    monkeypatch.setenv("CHARPENTECALC_PROCESSUS", "2")
    monkeypatch.setattr(parallele, "_hors_service", False)
    monkeypatch.setattr(resultats, "SEUIL_PARALLELE", 0)
    monkeypatch.setattr(verification, "SEUIL_PARALLELE", 0)
    yield
    parallele.fermer()


def _modele(facteur=1.0):
    m = generateurs.portiques(ModeleStructure(), 12, 5, 6, "HEA300", "HEA300", "S235", "Encastrement", 4, 5, "HEA100", 4)
    m.cas = [CasCharge(id="G", nom="G", poids_propre=True), CasCharge(id="H", nom="H", nature="Vent")]
    m.charges_barres = [ChargeBarre(cas="G", barre=b.id, q1=-4 * facteur) for b in m.barres if "raverse" in b.nature or "rbal" in b.nature] or [ChargeBarre(cas="G", barre=b.id, q1=-4 * facteur) for b in m.barres]
    m.charges_barres += [ChargeBarre(cas="H", barre=b.id, direction="x", q1=1.0) for b in m.barres if b.nature == "Poteau"]
    m.combinaisons = [Combinaison(id=f"ELU{i}", facteurs={"G": 1 + i / 10, "H": i / 5}, origine="essai") for i in range(12)]
    m.options.second_ordre = True
    return m


def test_reparti_et_sur_place_identiques(deux, monkeypatch):
    m = _modele()
    r2 = resultats.analyser(m, P, M)
    v2 = verification.verifier_modele(m, r2, P, M)
    assert parallele._bassin is not None  # le calcul a bien été réparti
    monkeypatch.setenv("CHARPENTECALC_PROCESSUS", "1")
    r1 = resultats.analyser(m, P, M)
    v1 = verification.verifier_modele(m, r1, P, M)
    assert np.array_equal(r1.extremites, r2.extremites) and np.array_equal(r1.deplacements, r2.deplacements) and r1.cas == r2.cas
    assert list(v1) == list(v2) and all(v1[k].etat == v2[k].etat and v1[k].taux == pytest.approx(v2[k].taux, rel=1e-6) for k in v1)


def test_erreur_d_un_processus_rendue_telle_quelle(deux):
    with pytest.raises(DonneesInvalides, match="Combinaison ELU.*critique"):
        resultats.analyser(_modele(400.0), P, M)


def test_repli_si_les_processus_ne_demarrent_pas(deux, monkeypatch):
    def refuse(*a, **k):
        raise OSError("interdit")

    parallele.fermer()
    monkeypatch.setattr(parallele, "ProcessPoolExecutor", refuse)
    assert parallele.repartir(len, list(range(50))) is None and parallele._hors_service
    assert resultats.analyser(_modele(), P, M).sources("ELU")


def _lu(v):
    """Tout ce qu'une vérification d'assemblage rend, sans arrondi."""
    return [(i, x.etat, x.taux, x.motif, x.reserves, [(c.code, c.etat, c.taux, c.source, c.motif, repr(c.valeurs)) for c in x.controles]) for i, x in v.items()]


@pytest.fixture(scope="module")
def halle():
    from charpente.conception.atelier import concevoir
    from charpente.conception.programme import Programme
    from charpente.sections import bibliotheque as bib

    profils = bib.lignes()
    p = {q["cle"]: q["caracteristiques"] for q in profils}
    c = concevoir(Programme(longueur=10, nefs=[8], portiques=3, hauteur=4, vb=24, sk=0.6, origine_site="essai", origine_charges="essai"), p, M, {q["cle"]: q["famille"] for q in profils})
    return c.modele, p


def test_assemblages_repartis_et_sur_place_identiques(halle, monkeypatch):
    """0.15.1 : la répartition ne change pas un bit des vérifications, goussets voisins compris."""
    from charpente.structure import assemblages

    m, p = halle
    r = resultats.analyser(m, p, M)
    monkeypatch.setenv("CHARPENTECALC_PROCESSUS", "1")
    sur_place = _lu(assemblages.verifier_assemblages(m, r, p, M))
    monkeypatch.setenv("CHARPENTECALC_PROCESSUS", "2")
    monkeypatch.setattr(parallele, "_hors_service", False)
    monkeypatch.setattr(assemblages, "SEUIL_PARALLELE", 0)
    parallele.fermer()
    try:
        repartis = _lu(assemblages.verifier_assemblages(m, resultats.analyser(m, p, M), p, M))
        assert parallele._bassin is not None
    finally:
        parallele.fermer()
    assert repartis == sur_place and len(sur_place) == len(m.assemblages) > 100
    assert any(c[0] == "paroi_groupe" for x in sur_place for c in x[5]) or not [a for a in m.assemblages if a.type == "gousset"]


def test_les_efforts_memorises_sont_oublies_avec_l_analyse(halle):
    """0.15.1 : une grandeur gardée en mémoire ne survit pas au remplacement des résultats, et n'est pas envoyée aux processus."""
    import pickle

    from charpente.structure import assemblages as sa

    m, p = halle
    r = resultats.analyser(m, p, M)
    a, src = m.assemblages[0], r.sources("ELU")[0]
    avant = sa.efforts_du_bout(r, a, src)
    avant["N"] = 1e99  # une copie : la modifier ne touche pas la mémoire
    v = sa.efforts_du_bout(r, a, src)
    assert v["N"] != 1e99 and "_memoires" in r.__dict__ and "_memoires" not in pickle.loads(pickle.dumps(r)).__dict__
    r.extremites = r.extremites * 2
    assert sa.efforts_du_bout(r, a, src) == {k: pytest.approx(2 * x) for k, x in v.items()} and any(v.values())


def test_convexes_refaits_si_la_piece_est_coupee(halle):
    from dataclasses import replace

    from charpente.detail import disposition as dp
    from charpente.detail.pieces import modele_detail

    m, p = halle
    q = next(x for x in modele_detail(m, p).pieces if x.genre == "Profilé")
    un = dp.convexes(q)
    assert dp.convexes(q) is un
    c = q.corps[0]
    q.corps[0] = replace(c, fin=(c.fin[0] - 100.0, *c.fin[1:]))
    neuf = dp.convexes(q)
    assert neuf is not un and max(np.ptp(x.sommets @ q.R[0]) for x in un) - max(np.ptp(x.sommets @ q.R[0]) for x in neuf) == pytest.approx(100.0, abs=1.0)
