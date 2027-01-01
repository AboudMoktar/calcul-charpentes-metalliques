"""Variantes : valeurs refaites à la main ou par un calcul séparé, comparaison sans choix automatique, résultats périmés dès qu'une dépendance change."""

import numpy as np
import pytest
from test_automatisation import pret  # noqa: F401
from test_etages import M, P, TUBE, batiment

from charpente.domaine.erreurs import DonneesInvalides
from charpente.structure import etages
from charpente.structure import variantes as va
from charpente.structure.modele import ModeleStructure
from charpente.structure.resultats import analyser
from charpente.structure.verification import verifier_modele


@pytest.fixture(scope="module")
def base():
    m, _ = etages.generer(ModeleStructure(), batiment(travees_x=[6, 6], travees_y=[5], hauteurs=[3.5, 3.2], zones=[], tremies=[], maintien="Essai", contreventement=TUBE))
    etages.preparer(m, P, M)
    m.options.second_ordre = False
    return m


def test_valeurs_refaites_a_part(base):
    x = va.appliquer(base, None, P, M)
    r = va.evaluer(x, P, M)
    v = r["valeurs"]
    kg = {k: P[k]["masse"]["valeur"] for k in {b.profil for b in x.barres}}
    assert v["masse"] == pytest.approx(sum(x.longueur(b) * kg[b.profil] for b in x.barres)) and v["pieces"] == len(x.barres)
    a = analyser(x, P, M)
    b = verifier_modele(x, a, P, M)
    assert v["taux"] == pytest.approx(max(y.taux for y in b.values() if y.taux is not None))
    assert v["appui"] == pytest.approx(max(a.reactions_noeuds(c.id)[:, 2].max() for c in x.combinaisons if c.type == "ELU"))
    u = max(np.hypot(*a.deplacement_noeuds(c.id)[:, :2].T).max() for c in x.combinaisons if c.type == "ELS")
    assert v["tete"] == pytest.approx(1000 * u) and v["tete_h"] == pytest.approx(6.7 / u)
    y = x.model_copy(deep=True)
    y.options.charge_critique = True
    vrai = min(z for z in analyser(y, P, M).complements["alpha_cr"].values() if z)
    assert vrai <= v["alpha_cr"] * (1 + 1e-9) and v["alpha_cr"] <= 1.05 * vrai  # six combinaisons au lieu de toutes
    assert v["lourde"] == pytest.approx(max(x.longueur(b) * kg[b.profil] for b in x.barres)) and "cout" not in v


def test_profils_et_appuis(base):
    g = next(k for k in va.groupes(base) if k.startswith("Poteau"))
    d = va.definition("V1", "Poteaux plus forts", profils={g: "HEB300"}, appuis="Encastrement")
    x = va.appliquer(base, d, P, M)
    assert all(b.profil == "HEB300" for b in x.barres if b.nature == "Poteau") and all(len(a.bloques) == 6 for a in x.appuis)
    assert any(b.profil != "HEB300" for b in base.barres if b.nature == "Poteau")  # le modèle de base n'est pas touché
    assert [c.facteurs for c in x.combinaisons] and x.selection["empreinte"] != base.selection["empreinte"]


def test_implantation_et_stabilite(base):
    """Autres travées, autre contreventement : la charge totale du plancher reste celle de la même surface."""
    d = va.definition("V2", "Trois travées", batiment={"travees_x": [4, 4, 4], "position_palees": "centre"})
    x = va.appliquer(base, d, P, M)
    Q = lambda m: -analyser(m, P, M).reactions[[c.id for c in m.cas].index("Q1"), :, 2].sum()  # noqa: E731
    assert len({b.id for b in x.barres if b.nature == "Poteau"}) == 16 and Q(x) == pytest.approx(Q(base))
    with pytest.raises(DonneesInvalides, match="inconnu"):
        va.appliquer(base, va.definition("V3", "", batiment={"travee": [4]}), P, M)
    with pytest.raises(DonneesInvalides, match="générateur"):
        va.appliquer(base.model_copy(update={"batiment": None}), d, P, M)


@pytest.mark.parametrize("k,mot", [({}, "ne change rien"), ({"profils": {"a": "b"}, "revision": {"projet": "x", "revision": 1}}, "telle quelle")])
def test_definitions_refusees(k, mot):
    with pytest.raises(DonneesInvalides, match=mot):
        va.definition("V1", "x", **k)


def _r(etat="Admissible", **v):
    return {"valeurs": v, "ou": {}, "etat": etat, "dominant": "", "reserves": []}


def test_la_plus_legere_n_est_pas_choisie():
    L = {"A": _r(masse=100.0, taux=0.95, tete=30.0, differentes=20.0), "B": _r(masse=110.0, taux=0.70, tete=12.0, differentes=8.0), "C": _r(masse=120.0, taux=0.97, tete=31.0, differentes=22.0), "D": _r("Non admissible", masse=60.0, taux=1.6, tete=50.0, differentes=5.0)}
    codes = ["masse", "taux", "tete", "differentes"]
    assert va.battues(L, codes) == {"C": "A"}  # ni A ni B ne bat l'autre ; D, refusée, ne bat personne
    n = va.notes(L, {"masse": 1, "tete": 1})
    assert set(n) == {"A", "B", "C"} and n["B"] == pytest.approx(50 * (100 / 110 + 1)) and n["A"] == pytest.approx(50 * (1 + 12 / 30)) and n["B"] > n["A"]
    assert va.notes(L, {}) == {} and va.notes(L, {"N": 1}) == {}
    tete, lignes = va.tableau(L, {"A": "Actuel"})
    assert tete[2] == "Actuel" and not any("Note" in x[0] for x in lignes) and next(x for x in lignes if x[0].startswith("Battue"))[4] == "Actuel"


def test_critere_absent_ni_invente_ni_compte():
    L = {"A": _r(masse=100.0, cout=5.0), "B": _r(masse=90.0)}
    assert set(va.notes(L, {"cout": 1})) == {"A"} and va.battues(L, ["masse", "cout"]) == {"A": "B"}
    x = next(x for x in va.tableau(L, {})[1] if x[0] == "Coût estimé")
    assert x[2:] == [5.0, None]


def test_dans_un_projet(pret, base):  # noqa: F811
    n, creer = pret
    m = base.model_copy(deep=True)
    g = next(k for k in va.groupes(m) if k.startswith("Poteau"))
    m.variantes = [va.definition("V1", "Poteaux HEB300", "Essai", profils={g: "HEB300"})]
    pid = creer(m, "VAR")
    avant = n.structure.charger(pid).empreinte_analyse()
    r = n.structure.evaluer_variantes(pid)
    m = n.structure.charger(pid)
    assert set(r) == {va.BASE, "V1"} and r["V1"]["valeurs"]["masse"] > r[va.BASE]["valeurs"]["masse"] and m.empreinte_analyse() == avant
    etat = lambda: {d["id"]: n.structure.etat_variante(m, d) for d in m.variantes}  # noqa: E731
    assert etat() == {"V1": "à jour", va.BASE: "à jour"}
    rev = n.structure.revision(pid)
    assert n.structure.evaluer_variantes(pid) == r and n.structure.revision(pid) == rev  # rien n'est refait pour rien
    s = m.surfaces[0].charges[0]
    s.q *= 1.2
    assert set(etat().values()) == {"périmée"}
    s.q /= 1.2
    n.structure.enregistrer(pid, m)
    p = n.structure.evaluer_variantes(pid, prix={"kg": 2.0, "devise": "€", "origine": "Essai"})
    assert p["V1"]["valeurs"]["cout"] == pytest.approx(2 * p["V1"]["valeurs"]["masse"])
    n.structure.retenir_variante(pid, "V1")
    m = n.structure.charger(pid)
    assert all(b.profil == "HEB300" for b in m.barres if b.nature == "Poteau") and "V1" not in {d["id"] for d in m.variantes} and not n.structure.etat(pid) == "à jour"


def test_variante_tiree_d_un_autre_projet(pret, base):  # noqa: F811
    n, creer = pret
    autre = creer(base, "AUTRE")
    m = base.model_copy(deep=True)
    m.variantes = [va.definition("V1", "Autre étude", revision={"projet": autre, "revision": 1}), va.definition("V2", "Profilé absent", profils={"rien": "HEB300"})]
    pid = creer(m, "VAR")
    r = n.structure.evaluer_variantes(pid)
    assert r["V1"]["valeurs"] == r[va.BASE]["valeurs"] and r["V2"]["etat"] == "Impossible" and "absent de cette variante" in r["V2"]["reserves"][0]


def test_une_autre_implantation_garde_les_profils_d_aujourd_hui(base):
    """Le générateur ne ramène pas les profilés du premier jour ; ce qu'il ne reprend pas est écrit."""
    g = next(k for k in va.groupes(base) if k.startswith("Poteau"))
    m = va.appliquer(base, va.definition("V1", "", profils={g: "HEB300"}), P, M)
    d = va.definition("V2", "", batiment={"travees_x": [4, 4, 4]})
    x = va.appliquer(m, d, P, M)
    assert {b.profil for b in x.barres if b.nature == "Poteau"} == {"HEB300"} and va.reserves(m, d) == []
    next(b for b in m.barres if b.nature == "Poteau").profil = "HEB320"
    m.surfaces[0].charges[0].q *= 2
    t = va.reserves(m, d)
    assert len(t) == 2 and "poteau" in t[0] and "modifié à la main" in t[1]
