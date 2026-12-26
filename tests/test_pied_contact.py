"""Pied de poteau : répartition sous la platine, contre un programme séparé et une solution directe (docs/ETUDE_D1.md)."""

import sys
from pathlib import Path

import pytest

from charpente.normes import ec3_assemblages as ea
from charpente.normes.ancrages_beton import Beton
from charpente.normes.ec3_barres import Acier, Coefficients
from charpente.normes.platine_contact import traction_elastique
from charpente.sections import bibliotheque as bib
from charpente.structure.verification import section_du_catalogue

sys.path.append(str(Path(__file__).parents[1] / "outils"))
from etude_pied_poteau import calculer  # noqa: E402

K, EC = Coefficients(), 22000 * 3.3**0.3
HEA300 = section_du_catalogue("HEA300", next(x["caracteristiques"] for x in bib.lignes(["HEA"]) if x["cle"] == "HEA300"))


def t(tp, N=200e3, M=60e6):
    return traction_elastique(N, M, 500.0, 400.0, float(tp), 276.0, 400.0, 706.0, 300.0, EC, 400.0)


@pytest.mark.parametrize("tp", [15, 20, 30, 60])
def test_contre_le_programme_separe(tp):
    r = calculer(tp=float(tp), plastique=False, n=250)
    assert t(tp)[0] == pytest.approx(r["T"], rel=0.01) and t(tp)[1] == pytest.approx(r["centre"], abs=1.5)


def test_platine_infiniment_rigide_et_cas_limites():
    assert t(3000)[0] == pytest.approx(58.59e3, rel=1e-3)  # deux équations d'équilibre résolues directement
    T, c = t(30, 200e3, 5e6)
    assert T == 0 and c == pytest.approx(25, abs=0.1)  # toute la platine reste comprimée : excentricité M/N
    T, c = t(30, 0.0, 60e6)
    assert T * (c + 200) == pytest.approx(60e6, rel=1e-3)


def test_le_cas_d1_est_tranche_par_la_mecanique():
    """36 kN supposait une platine portant jusqu'à son bord ; la valeur retenue, 95,9 kN, est à moins de 15 % du calcul de contact."""
    assert 1.0 < 95.9e3 / t(30)[0] < 1.15 and t(3000)[0] > 1.4 * 36e3


def test_d14_platine_mince_et_rupture_du_beton():
    """Platine mince : la traction avant redistribution dépasse celle de l'EN 1993-1-8, et c'est elle qui charge le béton."""
    b = Beton(25, 400, 50, 24, 600, 700, 900, True, True)
    pied = lambda tp: ea.PiedPoteau(500, 400, tp, Acier("S235", 235, 360), 25, tiges=4, d_tige=24, entraxe=400, pince=50, ecart=200, a=8, beton=b)  # noqa: E731
    s235 = Acier("S235", 235, 360)
    c = lambda tp, code: next(x for x in ea.pied_poteau(pied(tp), HEA300, s235, K, -200e3, 60e6, 0.0) if x.code == code)  # noqa: E731
    assert c(15, "ancrage_cone").taux > 1.3 * c(30, "ancrage_cone").taux
    assert c(15, "tige_traction").taux == pytest.approx(c(30, "tige_traction").taux)
