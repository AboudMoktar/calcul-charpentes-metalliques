"""Second ordre, charge critique, modes propres, traction seule et température : solutions exactes connues."""

import math

import numpy as np
import pytest
from test_structure import ART, EA, EI, ENC, MATERIAUX, SECTIONS, extremes, modele, poutre

from charpente.domaine.erreurs import DonneesInvalides
from charpente.structure.resultats import ResultatAnalyse, analyser
from charpente.structure.solveur import Instabilite

ELU = [dict(id="E", facteurs={"G": 1.0})]
MAT = {"M": {**MATERIAUX["M"], "alpha": {"valeur": 12e-6, "unite": "1/K"}}}


def calc(m, **o):
    for k, v in o.items():
        setattr(m.options, k, v)
    return analyser(m, SECTIONS, MAT)


# ---------------------------------------------------------------- charge critique


@pytest.mark.parametrize("bas,haut,k", [(ART, ["dx"], 1.0), (ENC, [], 2.0), (ENC, ["dx"], 0.6992), (ENC, ["dx", "ry"], 0.5)])
def test_charges_d_euler(bas, haut, k):
    m = modele({"A": (0, 0), "B": (0, 6)}, [("P", "A", "B")], {"A": bas, **({"B": haut} if haut else {})}, noeuds=[dict(point="B", fz=-100)], combis=ELU)
    a = calc(m, charge_critique=True).complements["alpha_cr"]["E"]
    assert a * 100 == pytest.approx(math.pi**2 * EI / (k * 6) ** 2, rel=8e-3)


def test_portique_deplacable():
    """Portique à pieds articulés, poteaux et traverse de même inertie, h = L : Ncr = 1,82 EI/h² (solution de tan : kh·tan(kh) = 6·EIt·h/(EIp·L))."""
    from scipy.optimize import brentq

    h = 5.0
    kh = brentq(lambda x: x * math.tan(x) - 6, 0.1, 1.5)
    m = modele({"A": (0, 0), "B": (0, h), "C": (h, h), "D": (h, 0)}, [("P1", "A", "B"), ("T", "B", "C"), ("P2", "D", "C")], {"A": ART, "D": ART},
               noeuds=[dict(point="B", fz=-100), dict(point="C", fz=-100)], combis=ELU)
    assert calc(m, charge_critique=True).complements["alpha_cr"]["E"] * 100 == pytest.approx(kh**2 * EI / h**2, rel=5e-3)


def test_charge_critique_infinie_en_traction():
    m = poutre(5, {"A": ART, "B": ["dz"]}, noeuds=[dict(point="B", fx=50)], combis=ELU)
    assert calc(m, charge_critique=True).complements["alpha_cr"]["E"] is None


# ---------------------------------------------------------------- second ordre


@pytest.mark.parametrize("part", [0.1, 0.4, 0.7, 0.9])
def test_poutre_comprimee_flechie(part):
    """Barre bi-articulée, charge répartie et compression P : M = q/k²·(sec(kL/2) - 1)."""
    L, q = 6.0, 10.0
    P = part * math.pi**2 * EI / L**2
    k = math.sqrt(P / EI)
    m = poutre(L, {"A": ART, "B": ["dz"]}, [dict(barre="P", q1=-q)], [dict(point="B", fx=-P)], combis=ELU)
    r = calc(m, second_ordre=True)
    assert extremes(r, s="E")["My"][1] == pytest.approx(q / k**2 * (1 / math.cos(k * L / 2) - 1), rel=0.012 if part > 0.8 else 4e-3)
    assert extremes(r, s="G")["My"][1] == pytest.approx(q * L**2 / 8)  # le cas isolé reste au premier ordre


def test_console_comprimee():
    L, H, P = 5.0, 10.0, 60.0
    k = math.sqrt(P / EI)
    m = modele({"A": (0, 0), "B": (0, L)}, [("P", "A", "B")], {"A": ENC}, noeuds=[dict(point="B", fx=H, fz=-P)], combis=ELU)
    r = calc(m, second_ordre=True)
    assert max(map(abs, extremes(r, s="E")["My"])) == pytest.approx(H * math.tan(k * L) / k, rel=2e-3)
    assert r.deplacement_noeuds("E")[r.points.index("B"), 0] == pytest.approx(H / (k**3 * EI) * (math.tan(k * L) - k * L), rel=2e-3)
    assert r.complements["second_ordre"] and "effets du second ordre" not in r.non_traite


def test_flambement_signale_au_second_ordre():
    m = modele({"A": (0, 0), "B": (0, 5)}, [("P", "A", "B")], {"A": ENC}, noeuds=[dict(point="B", fx=1, fz=-1.2 * math.pi**2 * EI / 100)], combis=ELU)
    with pytest.raises(Instabilite, match="Combinaison E"):
        calc(m, second_ordre=True)


def test_second_ordre_sans_compression_egal_au_premier():
    m = poutre(6, {"A": ART, "B": ["dz"]}, [dict(barre="P", q1=-10)], combis=ELU)
    r = calc(m, second_ordre=True)
    assert extremes(r, s="E")["My"][1] == pytest.approx(45) and r.grandeur("My_max", "P")[0] == pytest.approx(45)


def test_defaut_d_aplomb():
    m = modele({"A": (0, 0), "B": (0, 5)}, [("P", "A", "B")], {"A": ENC}, noeuds=[dict(point="B", fz=-0.01)], combis=ELU)
    r = calc(m, second_ordre=True, defaut_aplomb=1 / 200)
    assert r.reactions_noeuds("E")[0, 0] == pytest.approx(-0.01 / 200, rel=1e-6)


# ---------------------------------------------------------------- traction seule


def test_croix_de_saint_andre():
    """Palée articulée avec croix : seule la diagonale tendue travaille, N = H / cos α ; en changeant le sens, c'est l'autre."""
    pts = {"A": (0, 0), "B": (4, 0), "C": (0, 3), "D": (4, 3)}
    li = dict(relache_i=["My"], relache_j=["My"])
    bs = [("P1", "A", "C"), ("P2", "B", "D"), dict(id="T", i="C", j="D", **li), dict(id="X1", i="A", j="D", traction_seule=True, **li), dict(id="X2", i="B", j="C", traction_seule=True, **li)]
    m = modele(pts, bs, {"A": ART, "B": ART}, noeuds=[dict(point="C", fx=20), dict(point="C", fz=-1, cas="Q")], cas=("G", "Q"),
               combis=[dict(id="DROITE", facteurs={"G": 1}), dict(id="GAUCHE", facteurs={"G": -1})])
    r = calc(m)
    assert r.complements["detendues"] == {"DROITE": ["X2"], "GAUCHE": ["X1"]}
    assert extremes(r, "X1", "DROITE")["N"] == pytest.approx((25, 25), rel=1e-6) and extremes(r, "X2", "GAUCHE")["N"] == pytest.approx((25, 25), rel=1e-6)
    assert extremes(r, "X2", "DROITE")["N"] == pytest.approx((0, 0), abs=1e-5)
    m.combinaisons = []
    with pytest.raises(DonneesInvalides, match="traction seule"):
        calc(m)


def test_croix_detendue_par_le_raccourcissement_des_poteaux():
    """Palée articulée très chargée, sans effort horizontal : au second ordre une diagonale se retend, la palée ne « flambe » pas."""
    pts = {"A": (0, 0), "B": (4, 0), "C": (0, 3), "D": (4, 3)}
    li = dict(relache_i=["My"], relache_j=["My"])
    bs = [dict(id="P1", i="A", j="C", relache_j=["My"]), dict(id="P2", i="B", j="D", relache_j=["My"]), ("T", "C", "D"),
          dict(id="X1", i="A", j="D", traction_seule=True, **li), dict(id="X2", i="B", j="C", traction_seule=True, **li)]
    m = modele(pts, bs, {"A": ART, "B": ART}, noeuds=[dict(point="C", fz=-200), dict(point="D", fz=-200)], combis=[dict(id="E", facteurs={"G": 1})])
    r = calc(m, second_ordre=True)
    assert len(r.complements["detendues"]["E"]) == 1
    tendue = ({"X1", "X2"} - set(r.complements["detendues"]["E"])).pop()
    n = extremes(r, tendue, "E")["N"]
    assert 0 < n[0] < 2 and abs(r.deplacement_noeuds("E")[r.points.index("C"), 0]) < 1e-3
    m.barres = [b for b in m.barres if not b.traction_seule]
    with pytest.raises(Instabilite):
        calc(m)


# ---------------------------------------------------------------- température


def test_dilatation():
    c = [dict(barre="P", genre="thermique", q1=30)]
    r = calc(poutre(10, {"A": ART, "B": ["dz"]}, c))
    assert r.deplacement_noeuds("G")[1, 0] == pytest.approx(12e-6 * 30 * 10) and extremes(r)["N"] == pytest.approx((0, 0), abs=1e-9)
    r = calc(poutre(10, {"A": ART, "B": ART}, c))
    assert extremes(r)["N"] == pytest.approx((-EA * 12e-6 * 30,) * 2)
    with pytest.raises(DonneesInvalides, match="dilatation"):
        analyser(poutre(10, {"A": ART, "B": ART}, c), SECTIONS, MATERIAUX)


# ---------------------------------------------------------------- modes propres


def test_frequences_d_une_poutre():
    """Poutre bi-articulée : f = n²·π/2·√(EI/(µL⁴)). Masses concentrées : précision limitée sur les modes élevés."""
    m = poutre(6, {"A": ART, "B": ["dz"]}, combis=ELU, noeuds=[dict(point="A", fz=-1)])
    r = calc(m, modes=2)
    f1 = math.pi / 2 * math.sqrt(EI / (0.040 * 6**4))
    assert r.complements["modes"][0]["frequence"] == pytest.approx(f1, rel=5e-3)
    assert r.complements["modes"][1]["frequence"] == pytest.approx(4 * f1, rel=0.02)


def test_frequence_masse_en_bout():
    m = modele({"A": (0, 0), "B": (0, 4)}, [("P", "A", "B")], {"A": ENC}, noeuds=[dict(point="B", fz=-981)], combis=ELU)
    r = calc(m, modes=1, masses={"G": 1.0})
    M = 100 + 0.16 * 33 / 140
    assert r.complements["modes"][0]["frequence"] == pytest.approx(math.sqrt(3 * EI / 4**3 / M) / 2 / math.pi, rel=2e-3)
    assert r.complements["modes"][0]["masses"][0] > 0.99


def test_stockage_des_complements():
    m = modele({"A": (0, 0), "B": (0, 4)}, [("P", "A", "B")], {"A": ENC}, noeuds=[dict(point="B", fx=1, fz=-10)], combis=ELU)
    r = calc(m, modes=1, charge_critique=True, second_ordre=True)
    s = ResultatAnalyse.depuis_json(__import__("json").loads(__import__("json").dumps(r.en_json())))
    assert s.complements == r.complements and set(s.formes) == {"Flambement E", "Mode 1"} and np.array_equal(s.formes["Mode 1"], r.formes["Mode 1"])
    assert s.sources() == ["G", "E"]
