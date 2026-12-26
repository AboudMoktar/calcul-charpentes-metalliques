"""Place des pièces aux nœuds (D21) : géométrie, goussets qui contournent leurs voisins, contrôles qui en dépendent (D22, D23)."""

import math

import numpy as np
import pytest

from charpente.conception.batiment import generer
from charpente.conception.programme import Programme
from charpente.detail import disposition as dp
from charpente.normes import ec3_assemblages as ea
from charpente.normes import ec3_barres as ec
from charpente.sections import bibliotheque as bib
from charpente.structure.analytique import axes_locaux
from charpente.structure.verification import acier_du_catalogue, section_du_catalogue

P = {x["cle"]: x["caracteristiques"] for x in bib.lignes()}
M = {x["cle"]: x["caracteristiques"] for x in bib.lignes_aciers()}
K = ec.Coefficients(1.0, 1.0, 1.25, "essai")
S235 = acier_du_catalogue("S235", M["S235"], 10)
sec = lambda n: section_du_catalogue(n, P[n])  # noqa: E731


# ---------------------------------------------------------------- géométrie


def test_intersection_de_deux_boites():
    """Cube de 100 coupé par une boîte tournée de 45° : sommets connus ; boîtes disjointes : rien."""
    a = dp.boite(np.zeros(3), np.eye(3), 0, 100, 0, 100, 0, 100)
    c = math.sqrt(0.5)
    b = dp.boite(np.zeros(3), np.array([[c, c, 0], [-c, c, 0], [0, 0, 1]]), 0, 100, -500, 500, 20, 30)
    s = dp.sommets_communs(a, b)
    assert s.min(0) == pytest.approx([0, 0, 20], abs=1e-6) and s.max(0) == pytest.approx([100, 100, 30], abs=1e-6)
    assert (s[:, 0] + s[:, 1]).max() == pytest.approx(100 / c)
    assert len(dp.sommets_communs(a, dp.boite(np.array([200.0, 0, 0]), np.eye(3), 0, 10, 0, 10, 0, 10))) == 0


def test_depart_libre_saute_les_obstacles_voisins_mais_pas_les_lointains():
    iv = [(0, 80), (150, 190), (900, 950)]
    assert dp.depart_libre(iv, 20, 60) == 80 and dp.depart_libre(iv, 20, 100) == 190
    assert dp.depart_libre([], 35, 100) == 35


def test_cordon_centre_quand_c_est_possible_sinon_au_plus_pres():
    tete = np.array([(100.0, -60), (200, -60), (200, 60), (100, 60)])
    libre = dp.contact(tete, np.zeros(2), np.array([0.0, 1]), (-1000, 1000), 120, 40, [])
    assert libre == (-60, 60)
    mur = np.array([(0.0, -200), (90, -200), (90, -20), (0, -20)])  # un voisin occupe le bas : le cordon monte
    a, b = dp.contact(tete, np.zeros(2), np.array([0.0, 1]), (-1000, 1000), 120, 40, [mur])
    assert a >= -20 - 1e-6 and b > a
    assert dp.contact(tete, np.zeros(2), np.array([0.0, 1]), (-1000, 1000), 120, 40, [np.array([(10.0, -900), (60, -900), (60, 900), (10, 900)])]) is None


# ---------------------------------------------------------------- bâtiment généré


@pytest.fixture(scope="module")
def hall():
    p = Programme(longueur=10, nefs=[8], portiques=3, hauteur=4, vb=26, sk=0.5, origine_site="essai", origine_charges="essai",
                  profils={"Poteaux": "HEA160", "Arbalétriers": "IPE180", "Sablières": "HEA120", "Pannes": "IPE140", "Contreventements": "L60X60X4", "Lisses": "IPE200", "Potelets": "IPE180"})
    return generer(p).modele


def test_diagonales_aux_goussets_et_de_part_et_d_autre(hall):
    """Chaque bout de diagonale est sur un porteur, à l'écart du nœud ; les deux cornières d'une croix se tournent le dos, dans le plan du panneau."""
    X = {q.id: np.array(q.xyz) for q in hall.points}
    cv = [b for b in hall.barres if b.groupe == "Contreventements"]
    porteurs = [b for b in hall.barres if b.groupe in ("Poteaux", "Arbalétriers")]
    files = {round(X[b.i][0], 3) for b in hall.barres if b.groupe in ("Pannes", "Sablières")}
    assert len(cv) == 2 * 2 * 2 + 2 * 2 * (len(files) - 1)  # long pans, puis une croix par intervalle de pannes et par travée contreventée
    for b in cv:
        for n in (b.i, b.j):
            sur = [q for q in porteurs if np.linalg.norm(np.cross(X[n] - X[q.i], X[q.j] - X[q.i])) / np.linalg.norm(X[q.j] - X[q.i]) < 1e-3]
            assert len(sur) == 1 and min(np.linalg.norm(X[n] - X[e]) for e in (sur[0].i, sur[0].j)) > 0.12
    for a, b in zip(cv[::2], cv[1::2], strict=True):
        ya, yb = (axes_locaux(X[q.i], X[q.j], q.angle)[1] for q in (a, b))
        N = np.cross(X[a.j] - X[a.i], X[b.j] - X[b.i])
        assert float(ya @ yb) == pytest.approx(-1, abs=1e-3) and abs(float(ya @ N)) / np.linalg.norm(N) == pytest.approx(1, abs=1e-3)


# ---------------------------------------------------------------- contrôles


def _gousset(**k):
    return ea.Gousset(8, 120, 2, 30, 40, 27, ea.Boulon(12, "8.8"), S235, 4, **{"ls": 120, **k})


def test_paroi_du_support_sous_un_gousset_a_la_main():
    """D22. Âme d'IPE 180 (5,3 mm, 146 mm entre congés), 20 kN à 60° : trois quarts des lignes de rupture à bords articulés, et √(1 - n²) pour n = 0,1 (règle de la 0.15.0, calée sur OpenSees)."""
    s = sec("IPE180")
    c = {x.code: x for x in ea.paroi_gousset(_gousset(), s, S235, "ame", K, 20e3, math.sin(math.radians(60)), 0.1)}
    libre = 180 - 2 * (8 + 9)
    b, e = 8 / libre, 120 / libre
    R = 0.75 * 235 * 5.3**2 / (1 - b) * (e + 2 * math.sqrt(2 * (1 - b))) * math.sqrt(1 - 0.1**2)
    assert c["paroi_normale"].taux == pytest.approx(20e3 * math.sin(math.radians(60)) / R, rel=1e-6)
    assert c["paroi_support"].taux == pytest.approx(20e3 * 0.5 / (2 * 120 * 5.3 * 235 / math.sqrt(3)), rel=1e-6)
    assert "paroi_hauteur" not in c


def test_cordon_excentre():
    """D22. À 90 mm du point visé, un cordon de 120 mm est 5,5 fois plus sollicité en son bout qu'en moyenne ; centré, rien ne change."""
    droit, loin = ({x.code: x for x in ea.gousset(_gousset(ex=e), sec("L60X60X4"), S235, K, 20e3)} for e in (0, 90))
    assert "soudure_excentree" not in droit and droit["soudure"].taux == loin["soudure"].taux
    q = ea.soudure_simplifiee(S235, K)
    assert loin["soudure_excentree"].taux == pytest.approx(20e3 * 5.5 / (2 * 4 * 112 * q))
    assert loin["gousset_pied"].taux == pytest.approx(20e3 * 5.5 / (120 * 8 * 235 / math.sqrt(3)))


def test_platine_sous_efforts_hors_du_plan():
    """D23. Sans effort hors du plan, résultats inchangés ; avec, chaque contrôle croît et le moment transversal s'ajoute linéairement."""
    from charpente.structure.assemblages import _platine, normaliser, proposer
    from charpente.structure.modele import Assemblage

    s = sec("IPE180")
    a = Assemblage(id="C", type="continuite", barre="A", support="B", diametre=16, cotes=proposer("continuite", s, None, 16))
    p = _platine(a, normaliser(a), S235)
    f = lambda *h: {x.code: x for x in ea.verifier_encastrement(p, s, S235, None, K, 10e6, 10e3, 0, *([h] if h else []))}  # noqa: E731
    sans, nul, avec = f(), f(0.0, 0.0, 0.0), f(6e3, 0.05e6, 0.4e6)
    assert {k: x.taux for k, x in sans.items()} == {k: x.taux for k, x in nul.items()} and "moment_biaxial" not in sans
    assert avec["boulons_v"].taux > math.hypot(10, 6) / 10 * sans["boulons_v"].taux and avec["soudure_semelle"].taux > sans["soudure_semelle"].taux
    MzR = avec["moment_biaxial"].valeurs["Mz,Rd"][0]
    assert avec["moment_biaxial"].taux == pytest.approx(avec["moment"].taux + 0.4 / MzR) and MzR <= s.c.Welz * 235 / 1e6 + 1e-9
