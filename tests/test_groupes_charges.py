"""Groupes de charges, (6.10a) et (6.10b), jeu C, zones et explications : comparés à des calculs à la main, à toutes les dispositions possibles, et à un exemple publié."""

import itertools

import numpy as np
import pytest

from charpente.domaine.erreurs import DonneesInvalides
from charpente.normes.referentiels import Annexe
from charpente.structure import explication, selection, zones
from charpente.structure.combinaisons import PSI, Reglages, alternees, generer, reglages
from charpente.structure.modele import Appui, Barre, CasCharge, ChargeBarre, ChargeSurface, GroupeCharges, ModeleStructure, Point, Surface
from charpente.structure.resultats import analyser

SECT = {"I": {k: {"valeur": v, "unite": u} for k, v, u in (("A", 53.8, "cm²"), ("Iy", 8356, "cm⁴"), ("Iz", 604, "cm⁴"), ("It", 20, "cm⁴"), ("masse", 42.2, "kg/m"))}}
MAT = {"M": {"E": {"valeur": 210000, "unite": "MPa"}, "nu": {"valeur": 0.3, "unite": "-"}, "rho": {"valeur": 7850, "unite": "kg/m³"}}}
B = "B : bureaux"


def _q(i, **k):
    return CasCharge(id=i, nature="Exploitation", categorie=k.pop("categorie", B), **k)


def _facteurs(m, r=None, type_="ELU"):
    return [c.facteurs for c in generer(m, r) if c.type == type_]


def _poutre(portees):
    x = np.concatenate([[0], np.cumsum(portees)])
    m = ModeleStructure(points=[Point(id=f"A{i}", x=float(v)) for i, v in enumerate(x)], barres=[Barre(id="P", i="A0", j=f"A{len(portees)}", profil="I", materiau="M")],
                        appuis=[Appui(point=f"A{i}", bloques=["dx", "dz"] if not i else ["dz"]) for i in range(len(x))])
    m.cas = [CasCharge(id="G"), *(_q(f"Q{i + 1}", groupe="T") for i in range(len(portees)))]
    m.charges_barres = [ChargeBarre(cas="G", barre="P", q1=-5.0)] + [ChargeBarre(cas=f"Q{i + 1}", barre="P", q1=-10.0, a=float(x[i]), b=float(x[i + 1])) for i in range(len(portees))]
    return m, x


@pytest.mark.parametrize("portees", [[6, 6], [6, 6, 6], [5, 8, 6, 7], [6, 4, 7, 5, 6]])
def test_travees_alternees_contre_toutes_les_dispositions(portees):
    """2n + 2 dispositions suffisent : mêmes extrêmes du moment partout, et des réactions, qu'avec les 2ⁿ dispositions de travées chargées ou vides."""
    m, x = _poutre(portees)
    env = {}
    for mode in ("independants", "alternes", "ensemble"):
        m.groupes_charges = [GroupeCharges(nom="T", mode=mode)]
        m.combinaisons = generer(m, Reglages(els_caracteristique=False))
        r = analyser(m, SECT, MAT)
        R = np.array([r.reactions_noeuds(c.id)[:, 2] for c in m.combinaisons])
        env[mode] = (len(m.combinaisons), R.min(axis=0), R.max(axis=0))
    n = len(portees)
    assert env["independants"][0] == 2 * 2**n and env["alternes"][0] <= 2 * (2 * n + 2)
    for k in (1, 2):
        assert env["alternes"][k] == pytest.approx(env["independants"][k], rel=1e-9)
    if n > 1:
        assert env["ensemble"][1].min() > env["independants"][1].min() + 1  # tout charger à la fois cache les réactions les plus faibles
    a, b = _moments(m, x, "alternes"), _moments(m, x, "independants")
    assert a[0] == pytest.approx(b[0], abs=1e-6) and a[1] == pytest.approx(b[1], abs=1e-6)
    c = _moments(m, x, "ensemble")
    assert c[1].max() < b[1].max() * 0.95 or c[0].min() > b[0].min() * 0.95  # et sous-estime au moins un moment


def _moments(m, x, mode):
    """Enveloppe du moment aux appuis et au milieu de chaque travée, par l'équation des trois moments : aucun appel au solveur du logiciel."""
    m.groupes_charges = [GroupeCharges(nom="T", mode=mode)]
    L, n, v = np.diff(x), len(x) - 1, []
    for f in _facteurs(m, Reglages(els_caracteristique=False)):
        q = np.array([5 * f["G"] + 10 * f.get(f"Q{i + 1}", 0) for i in range(n)])
        A, b = np.eye(n + 1), np.zeros(n + 1)
        for i in range(1, n):
            A[i, i - 1:i + 2] = L[i - 1], 2 * (L[i - 1] + L[i]), L[i]
            b[i] = -(q[i - 1] * L[i - 1] ** 3 + q[i] * L[i] ** 3) / 4
        M = np.linalg.solve(A, b)
        v.append([*M, *((M[:-1] + M[1:]) / 2 + q * L**2 / 8)])
    v = np.array(v)
    return v.min(axis=0), v.max(axis=0)


def test_modes_des_groupes():
    m = ModeleStructure(cas=[CasCharge(id="G"), _q("Q1", groupe="X"), _q("Q2", groupe="X"), _q("Q3", groupe="X")], groupes_charges=[GroupeCharges(nom="X", mode="un_seul")])
    d = lambda: {frozenset(k for k in f if k != "G") for f in _facteurs(m)}  # noqa: E731
    assert d() == {frozenset(), frozenset({"Q1"}), frozenset({"Q2"}), frozenset({"Q3"})}
    m.groupes_charges[0].mode = "ensemble"
    assert d() == {frozenset(), frozenset({"Q1", "Q2", "Q3"})}
    m.groupes_charges[0].mode = "independants"
    assert len(d()) == 8
    assert alternees(["a"]) == [(), ("a",)] and set(alternees(["a", "b"])) == {(), ("a", "b"), ("a",), ("b",)}
    m.cas[1].groupe = "Y"
    with pytest.raises(DonneesInvalides, match="non défini"):
        generer(m)


def test_exploitation_des_planchers_action_unique_ou_distincte():
    """Deux groupes de planchers sont une seule action : dominants ensemble. Un groupe déclaré distinct accompagne à ψ0."""
    m = ModeleStructure(cas=[CasCharge(id="G"), _q("Q1", groupe="N1"), _q("Q2", groupe="N2")], groupes_charges=[GroupeCharges(nom="N1"), GroupeCharges(nom="N2")])
    f = _facteurs(m)
    assert {"G": 1.35, "Q1": 1.5, "Q2": 1.5} in f and not any(x.get("Q1") == pytest.approx(1.05) for x in f)
    m.groupes_charges[1].distincte = True
    f = _facteurs(m)
    assert {"G": 1.35, "Q1": 1.5, "Q2": 1.05} in f and {"G": 1.35, "Q1": 1.05, "Q2": 1.5} in f and {"G": 1.35, "Q1": 1.5, "Q2": 1.5} not in f


def test_actions_incompatibles_et_liees():
    """Le freinage n'existe qu'avec le pont, dans un sens ou dans l'autre ; le stockage et le pont ne sont jamais ensemble."""
    m = ModeleStructure(cas=[CasCharge(id="G"), _q("P1", categorie="Pont roulant"), _q("F+", categorie="Pont roulant", avec="P1", groupe="Frein"), _q("F-", categorie="Pont roulant", avec="P1", groupe="Frein"), _q("S", categorie="E : stockage")],
                        groupes_charges=[GroupeCharges(nom="Frein", mode="un_seul")], incompatibles=[["P1", "S"]])
    f = _facteurs(m)
    s = {frozenset(k for k in x if k != "G") for x in f}
    assert s == {frozenset(), frozenset({"P1"}), frozenset({"P1", "F+"}), frozenset({"P1", "F-"}), frozenset({"S"})}
    assert {"G": 1.35, "P1": 1.35, "F+": 1.35} in f
    m.incompatibles = [["Frein", "S"]]
    s = {frozenset(k for k in x if k != "G") for x in _facteurs(m)}
    assert frozenset({"P1", "S"}) in s and not any({"S", "F+"} <= x or {"S", "F-"} <= x for x in s)
    m.supprimer_cas("P1")
    assert m.cas[1].avec == ""
    m.cas[1].avec = "G"
    with pytest.raises(DonneesInvalides, match="n'est pas une action variable"):
        generer(m)


def test_6_10a_et_6_10b():
    """Tableau A1.2(B) : (6.10a) garde γG entier et toutes les variables à ψ0 ; (6.10b) réduit γG par ξ et garde une dominante."""
    m = ModeleStructure(cas=[CasCharge(id="G"), _q("Q"), CasCharge(id="W", nature="Vent")])
    m.annexe = Annexe(expression="6.10ab")
    c = generer(m)
    f = [x.facteurs for x in c if x.type == "ELU"]
    assert {"G": 1.35, "Q": 1.05, "W": 0.9} in f and {"G": 1.1475, "Q": 1.5, "W": 0.9} in f and {"G": 1.1475, "Q": 1.05, "W": 1.5} in f and {"G": 1.35} in f and {"G": 1.0, "Q": 1.5, "W": 0.9} in f
    assert not any(x["G"] == 1.35 and 1.5 in x.values() for x in f) and all("(6.10a) et (6.10b)" in x.origine for x in c)
    m.annexe = Annexe(expression="6.10a permanentes seules")
    f = _facteurs(m)
    assert [x for x in f if x["G"] == 1.35] == [{"G": 1.35}]
    m.annexe = Annexe()
    f = _facteurs(m)
    assert {"G": 1.35, "Q": 1.5, "W": 0.9} in f and not any(x["G"] == 1.1475 for x in f)


def test_exemple_du_centre_commun_de_recherche():
    """Kristensen et Hansen, « Eurocode example: actions on a six storey building », Bruxelles, 2008, tableau 6.2 : réactions de calcul en A et B, kN.

    KFI = 1,1 ; ξ·γG = 1,15 ; (6.10a) à permanentes seules. Les réactions de chaque action sont celles de l'exemple ; seules les combinaisons sont celles du logiciel."""
    A = {"G": 652, "R1": 80, "R2": 200, "R3": -120, "O1": 60, "O2": 150, "O3": -90, "S1": 13, "S2": -2, "S3": 20, **{f"W{i + 1}": v for i, v in enumerate((-217, -244, -174, -201, 261, 285, 195, 219))}}
    Bb = {"G": 2356, "R1": 560, "R2": 200, "R3": 440, "O1": 420, "O2": 150, "O3": 330, "S1": 88, "S2": 77, "S3": 55, **{f"W{i + 1}": v for i, v in enumerate((250, 252, 152, 154, -222, -275, -220, -273))}}
    psi = {**PSI, "Neige, altitude ≤ 1000 m": (0.5, 0.2, 0.0), "Vent": (0.6, 0.2, 0.0)}
    r = Reglages(1.1 * 1.35, 1.0, 1.65, psi=psi, expression="6.10a permanentes seules", xi=1.15 / 1.35, els_caracteristique=False)
    m = ModeleStructure(cas=[CasCharge(id="G"), *(_q(f"R{k}", groupe="Logements") for k in (1, 2, 3)), *(_q(f"O{k}", groupe="Bureaux") for k in (1, 2, 3)),
                             *(CasCharge(id=f"S{k}", nature="Neige", categorie="Neige, altitude ≤ 1000 m") for k in (1, 2, 3)), *(CasCharge(id=f"W{k}", nature="Vent") for k in range(1, 9))],
                        groupes_charges=[GroupeCharges(nom="Logements", mode="un_seul"), GroupeCharges(nom="Bureaux", mode="un_seul")])
    c = generer(m, r, limite=5000)
    val = lambda x, R: sum(k * R[i] for i, k in x.facteurs.items())  # noqa: E731
    mene = lambda x, p: f" {p}" in x.nom and "dominant" in x.nom  # noqa: E731
    vent = [x for x in c if any(mene(x, f"W{k} ") for k in range(1, 9))]
    neige = [x for x in c if any(mene(x, f"S{k} ") for k in (1, 2, 3))]
    assert max(val(x, A) for x in vent) == pytest.approx(1716, abs=1.5)  # 6.10b-2, maximum en A : le dimensionnement de l'exemple
    assert max(val(x, Bb) for x in vent) == pytest.approx(4600, abs=1.5)
    assert max(val(x, A) for x in neige) == pytest.approx(1545, abs=1.5) and max(val(x, Bb) for x in neige) == pytest.approx(4507, abs=1.5)
    seules = [x for x in c if x.facteurs == {"G": 1.485}]
    assert len(seules) == 1 and val(seules[0], A) == pytest.approx(968, abs=0.5) and val(seules[0], Bb) == pytest.approx(3499, abs=0.5)
    exploit = [x for x in c if "R" in x.nom.split("dominant")[0] and "O" in x.nom.split("dominant")[0]]
    assert max(val(x, Bb) for x in exploit) == pytest.approx(4780 + 1.65 * 0.15 * 560, abs=1.5)  # l'exemple réduit les logements dominants par αn = 0,85 (EN 1991-1-1, 6.3.1.2(11)), que les combinaisons n'appliquent pas : elles sont au-dessus
    psi0, n = 0.7, 4
    assert (2 + (n - 2) * psi0) / n == pytest.approx(0.85)  # la formule de structure.reductions, sur les quatre étages de logements de l'exemple, redonne sa valeur
    assert max(val(x, A) for x in c) == pytest.approx(1716, abs=1.5)
    assert min(val(x, A) for x in c) == pytest.approx(6, abs=1.5)  # 6.10b-7


def test_jeu_c_pour_l_approche_1():
    m = ModeleStructure(cas=[CasCharge(id="G"), _q("Q")])
    assert not any(c.type == "GEO" for c in generer(m))
    e = selection.empreinte(m)
    m.approche_sol = "1"
    g = [c for c in generer(m) if c.type == "GEO"]
    assert [c.facteurs for c in g] == [{"G": 1.0}, {"G": 1.0, "Q": 1.3}] and all("jeu C" in c.origine for c in g) and selection.empreinte(m) != e
    assert reglages(m).geo


def test_accident_dominante_a_psi2():
    m = ModeleStructure(cas=[CasCharge(id="G"), _q("Q"), CasCharge(id="CHOC", nature="Accidentelle")], annexe=Annexe(accident="psi2"))
    f = [c.facteurs for c in generer(m) if c.id.startswith("ACC")]
    assert {"G": 1, "CHOC": 1, "Q": 0.3} in f and not any(x.get("Q") == 0.5 for x in f)


def _complet():
    m = ModeleStructure(cas=[CasCharge(id="G"), _q("Q1", groupe="T"), _q("Q2", groupe="T"), _q("E", categorie="E : stockage"), _q("H", categorie="H : toits"), _q("P", categorie="Pont roulant"), _q("PF", categorie="Pont roulant", avec="P"),
                             CasCharge(id="N1", nature="Neige", categorie="Neige, altitude ≤ 1000 m"), CasCharge(id="N2", nature="Neige", categorie="Neige, altitude ≤ 1000 m"), CasCharge(id="W", nature="Vent"), CasCharge(id="CHOC", nature="Accidentelle")],
                        groupes_charges=[GroupeCharges(nom="T", mode="alternes")])
    return m


@pytest.mark.parametrize("expression", ["6.10", "6.10ab", "6.10a permanentes seules"])
def test_chaque_coefficient_est_explique(expression):
    """Le produit écrit pour chaque terme redonne le coefficient de la combinaison, pour toutes les expressions ; et chaque absence a sa raison."""
    m = _complet()
    m.annexe, m.approche_sol = Annexe(expression=expression, valeurs={"gamma_q": 1.6, "xi": 0.9}), "1"
    r = reglages(m)
    r.els_frequente = r.els_quasi_permanente = True
    c = generer(m, r, limite=20000)
    assert {x.type for x in c} == {"ELU", "ELS", "GEO"}
    for x in c:
        for t in explication.expliquer(m, x, r):
            assert t.sur, (x.nom, x.origine, t)
            p = 1.0
            for v in t.decomposition.split(" × "):
                p *= float(v.split()[-1].replace(",", "."))
            assert p == pytest.approx(t.coefficient, rel=1e-3)
        a = explication.absents(m, x, r)
        assert {t.cas for t in a} | set(x.facteurs) == {q.id for q in m.cas} and all(t.sur for t in a)
        dom = [t.cas for t in explication.expliquer(m, x, r) if t.role == "dominante"]
        assert set(dom) <= {"Q1", "Q2", "E"} or len(dom) <= 2


def test_coefficient_change_a_la_main_est_signale():
    m = _complet()
    c = generer(m, limite=20000)[5]
    c.facteurs["G"] = 1.2
    t = next(t for t in explication.expliquer(m, c) if t.cas == "G")
    assert not t.sur and "à la main" in t.decomposition
    del c.facteurs["G"]
    assert any("à tort" in t.raison for t in explication.absents(m, c))
    assert ("Cas liés", "PF avec P", "présent seulement avec l'autre, ou absent") in explication.compatibilites(m)


def _plancher(nx=3):
    """nx travées de 6 m, 5 m de large, deux solives intermédiaires par travée."""
    p, b = [], []
    for i in range(3 * nx + 1):
        for j in (0, 5):
            p.append(Point(id=f"N{i}_{j}", x=2.0 * i, y=j, z=3))
            if i % 3 == 0:
                p.append(Point(id=f"P{i}_{j}", x=2.0 * i, y=j, z=0))
                b.append(Barre(id=f"PO{i}_{j}", i=f"P{i}_{j}", j=f"N{i}_{j}"))
        b.append(Barre(id=f"S{i}", i=f"N{i}_0", j=f"N{i}_5"))
    b += [Barre(id=f"X{j}", i=f"N0_{j}", j=f"N{3 * nx}_{j}") for j in (0, 5)]
    m = ModeleStructure(type_analyse="espace", points=p, barres=b, cas=[CasCharge(id="G"), _q("Q", origine="programme")])
    m.surfaces = [Surface(id="F", barres=["X0", "X5", *(f"S{i}" for i in range(3 * nx + 1))], porteuse="S0", charges=[ChargeSurface(cas="G", q=-3), ChargeSurface(cas="Q", q=-2.5, libelle="Bureaux")])]
    return m


def test_partage_en_travees():
    """Trois cas remplacent la charge ; leur somme redonne exactement la charge de départ, barre par barre."""
    m = _plancher()
    par = lambda m, cas: {b: sum(c.q1 * (c.b - c.a) for c in m.charges_effectives if c.barre == b and c.cas in cas) for b in {c.barre for c in m.charges_effectives if c.cas in cas}}  # noqa: E731
    avant = par(m, {"Q"})
    neufs = zones.alterner(m, "F", 1, "x")
    assert len(neufs) == 3 and "Q" not in {c.id for c in m.cas} and m.groupes_charges[0].mode == "alternes" and [c.cas for c in m.surfaces[0].charges] == ["G", *neufs]
    assert par(m, set(neufs)) == pytest.approx(avant)
    assert par(m, {neufs[1]}) == pytest.approx({"S3": -12.5, "S4": -25, "S5": -25, "S6": -12.5})
    d = {frozenset(f) - {"G"} for f in _facteurs(m)}
    assert d == {frozenset(neufs[k] for k in x) for x in ((), (0, 1, 2), (0, 2), (1,), (0, 1), (1, 2), (0,), (2,))}
    with pytest.raises(DonneesInvalides, match="déjà limitée"):
        zones.alterner(m, "F", 1, "x")


def test_partage_refuse_quand_il_n_a_pas_de_sens():
    m = _plancher()
    with pytest.raises(DonneesInvalides, match="exploitation"):
        zones.alterner(m, "F", 0, "x")
    with pytest.raises(DonneesInvalides, match="rien à alterner"):
        zones.alterner(m, "F", 1, "y")
    m.surfaces[0].barres = ["X0", "X5", "S0", "S9"]  # une seule grande maille sur trois travées
    m.surfaces[0].porteuse = ""
    with pytest.raises(DonneesInvalides, match="passe d'une travée à l'autre"):
        zones.alterner(m, "F", 1, "x")


def test_trop_de_dispositions_refusees_avant_de_calculer():
    m = ModeleStructure(cas=[CasCharge(id="G"), *(_q(f"Q{i}", groupe="T") for i in range(12))], groupes_charges=[GroupeCharges(nom="T", mode="independants")])
    with pytest.raises(DonneesInvalides, match="travées alternées"):
        generer(m)
    m.groupes_charges[0].mode = "alternes"
    assert len([c for c in generer(m) if c.type == "ELU"]) == 2 * 26
    assert len(list(itertools.chain(alternees([str(i) for i in range(12)])))) == 26
