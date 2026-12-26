"""Lisses posées sur la semelle des poteaux : contrôles repris à la main ou d'un exemple publié, sens des efforts, maquette, bras de levier dans l'analyse."""

import math

import numpy as np
import pytest

from charpente.conception import batiment, charges
from charpente.conception.programme import Ouverture, Programme
from charpente.detail.pieces import modele_detail
from charpente.domaine.erreurs import DonneesInvalides
from charpente.normes import ec3_assemblages as ea
from charpente.normes import ec3_barres as ec
from charpente.sections import bibliotheque as bib
from charpente.structure.assemblages import action_sur_le_support, pose, proposer, verifier_assemblages
from charpente.structure.modele import Appui, Assemblage, Barre, CasCharge, ChargeBarre, Combinaison, ModeleStructure, Point
from charpente.structure.resultats import analyser
from charpente.structure.verification import acier_du_catalogue, section_du_catalogue

P = {x["cle"]: x["caracteristiques"] for x in bib.lignes()}
M = {x["cle"]: x["caracteristiques"] for x in bib.lignes_aciers()}
K = ec.Coefficients(1.0, 1.0, 1.25, "essai")
S235 = acier_du_catalogue("S235", M["S235"], 10)
sec = lambda n: section_du_catalogue(n, P[n])  # noqa: E731
PROFILS = {"Poteaux": "HEA160", "Arbalétriers": "IPE180", "Sablières": "HEA120", "Pannes": "IPE140", "Contreventements": "L60X60X4", "Lisses": "IPE200", "Potelets": "IPE180", "Jambages et linteaux": "IPE160"}


def test_ame_sous_reaction_d_about_exemple_publie():
    """Steel Buildings in Europe, partie 8, exemple « Web resistance » : IPE 500 en S355, ss = 100 mm, c = 10 mm. Publié : ly = 207 mm, Fcr = 1 461 406 N, FRd = 518 kN avec χF arrondi."""
    q = ea.ame_sous_charge(sec("IPE500"), acier_du_catalogue("S355", M["S355"], 16), 100, 10, K)
    assert q.ly == pytest.approx(207, abs=0.5) and q.Fcr == pytest.approx(1461406, rel=2e-4) and q.lam == pytest.approx(0.72, abs=0.005) and q.F == pytest.approx(518e3, rel=0.012)


def _pose(R, W=0.0, T=0.0, voisine=(0.0, 0.0, 0.0), sigma=10.0):
    return {z.code: z for z in ea.pose_sur_semelle(ea.PoseSurSemelle(56, 40, 5, ea.Boulon(12)), sec("IPE200"), S235, sec("HEA160"), S235, K, R, T, W, voisine, sigma)}


def test_lisse_arrachee_a_la_main():
    """IPE 200 sur HEA 160, 2 M12 8.8, 12 kN d'arrachement d'un seul côté du poteau et 1,5 kN de poids."""
    c = _pose(12e3, 1500.0)
    FtRd = 0.9 * 800 * 84.3 / 1.25
    levier = 12e3 * 40 / (80 - 40)  # la semelle prend appui sur le bord du poteau, 40 mm au-delà des boulons, eux-mêmes à 40 mm de l'axe
    Ft = (12e3 + levier) / 2 + 1500 * 100 / ((56 + 100) / 2)
    assert c["boulons_traction"].taux == pytest.approx(Ft / FtRd, rel=1e-6)
    # semelle de la lisse : m = (56 - 5,6)/2 - 0,8·12 = 15,6 ; e = 22 ; e1 = 35 ; leff = 2m + 0,625e + e1 = 79,95 ; mode 2
    Mpl, n = 0.25 * 79.95 * 8.5**2 * 235, 1.25 * 15.6
    assert c["semelle_barre"].taux == pytest.approx(2 * Ft / ((2 * Mpl + n * 2 * FtRd) / (15.6 + n)), rel=1e-6)
    # semelle du poteau : m = 40 - 3 - 0,8·15 = 25 ; e = 40 ; deux rangées à 56 mm : leff = 4m + 1,25e + 56 = 206 ; mode 2 ; moitié du groupe
    Mpl, n = 0.25 * 206 * 81 * 235, 31.25
    assert c["support_semelle"].taux == pytest.approx(2 * Ft / ((2 * Mpl + n * 4 * FtRd) / (25 + n) / 2), rel=1e-6)
    assert c["support_ame_tendue"].taux == pytest.approx(12e3 / (206 * 6 * 235), rel=1e-6)
    assert c["interaction_boulon"].taux == pytest.approx(750 / (0.6 * 800 * 84.3 / 1.25) + Ft / 1.4 / FtRd, rel=1e-6)


def test_deux_lisses_equilibrees_n_ont_pas_de_levier():
    a, b = _pose(12e3), _pose(12e3, voisine=(12e3, 0, 0))
    assert a["boulons_traction"].valeurs["levier"][0] == pytest.approx(12) and b["boulons_traction"].valeurs["levier"][0] == 0
    assert b["support_ame_tendue"].taux == pytest.approx(2 * a["support_ame_tendue"].taux)  # l'âme du poteau reçoit les deux
    assert _pose(12e3, voisine=(-5e3, 0, 0))["boulons_traction"].taux == pytest.approx(a["boulons_traction"].taux)  # une voisine qui pousse n'aide pas


def test_lisse_poussee_a_la_main():
    """Appui raide : du bout de la lisse au bord de tw/2 + r + tf = 27 mm, soit 22 mm. ly plafonné par le + tf·√(m1 + m2)."""
    c = _pose(-14e3, voisine=(-14e3, 0, 0))
    hw, tw, tf = 183.0, 5.6, 8.5
    kF = 2 + 6 * 22 / hw
    ly = min(22 + tf * math.sqrt(100 / tw), 22 + 2 * tf * (1 + math.sqrt(100 / tw)), 22 + tf * math.sqrt(50 / tw + (22 / tf) ** 2))
    chi = min(1.0, 0.5 / math.sqrt(ly * tw * 235 / (0.9 * kF * 210000 * tw**3 / hw)))
    assert c["ame_barre_comprimee"].taux == pytest.approx(14e3 / (chi * ly * tw * 235), rel=1e-6)
    beff = 5.6 + 2 * 8.5 + 5 * (9 + 15)
    assert c["support_ame_comprimee"].taux == pytest.approx(28e3 / (beff * 6 * 235), rel=1e-6)  # λ̄p = 0,60 : ρ = 1
    assert c["boulons_traction"].taux == 0


def test_sans_contrainte_du_poteau_le_controle_reste_incomplet():
    assert _pose(-14e3, sigma=None)["contrainte_poteau"].taux is None
    with pytest.raises(DonneesInvalides, match="ne tiennent pas"):
        ea.pose_sur_semelle(ea.PoseSurSemelle(56, 82, 5, ea.Boulon(12)), sec("IPE200"), S235, sec("HEA160"), S235, K, 1e3, 0, 0)


@pytest.fixture
def travee():
    """Poteau vertical, deux lisses de 5 m posées sur sa semelle du côté x négatif. Vent : +2 kN/m vers x négatif, donc arrachement. Poids : 0,3 kN/m."""
    p = {"A": (0, 0, 0), "B": (0, 0, 4), "C": (0, 0, 2), "G": (0, -5, 2), "D": (0, 5, 2)}
    lib = ["My", "Mz"]
    m = ModeleStructure(type_analyse="espace", points=[Point(id=k, x=v[0], y=v[1], z=v[2]) for k, v in p.items()], cas=[CasCharge(id="G")], combinaisons=[Combinaison(id="E", facteurs={"G": 1.0}, origine="essai", type="ELU")],
                        appuis=[Appui(point="A", bloques=["dx", "dy", "dz", "rz"]), Appui(point="B", bloques=["dx", "dy"]), Appui(point="G", bloques=["dx", "dy", "dz", "rx", "ry", "rz"]), Appui(point="D", bloques=["dx", "dz", "rx", "ry", "rz"])],
                        barres=[Barre(id="P", i="A", j="B", profil="HEA160", materiau="S235", groupe="Poteaux"),
                                *(Barre(id=n, i=i, j=j, profil="IPE200", materiau="S235", groupe="Lisses", angle=90, relache_i=lib, relache_j=lib, decalage_z=171) for n, i, j in (("L1", "G", "C"), ("L2", "C", "D")))],
                        charges_barres=[ChargeBarre(cas="G", barre=b, direction=d, q1=q) for b in ("L1", "L2") for d, q in (("x", -2.0), ("z", -0.3))])
    from charpente.structure.analytique import axes_locaux

    z = axes_locaux(p["G"], p["C"], 90)[2]
    for b in m.barres[1:]:
        b.decalage_z = 171.0 if z[0] < 0 else -171.0
    m.options.excentricites = True
    s = sec("IPE200")
    m.assemblages = [Assemblage(id="S1", type="semelle", barre="L1", bout="j", support="P", diametre=12, cotes=proposer("semelle", s, sec("HEA160"), 12)),
                     Assemblage(id="S2", type="semelle", barre="L2", bout="i", support="P", diametre=12, cotes=proposer("semelle", s, sec("HEA160"), 12))]
    return m


def test_sens_des_efforts_et_verification(travee):
    r = analyser(travee, P, M)
    for a in travee.assemblages:
        n, u, w = pose(travee, a, (200 + 152) / 2 - 5)
        assert n == pytest.approx([-1, 0, 0], abs=1e-9)
        f = action_sur_le_support(travee, r, a.barre, a.bout, "E")
        assert f == pytest.approx([-5000, 0, -750], abs=1e-6)  # q·L/2, vers l'extérieur et vers le bas
    v = verifier_assemblages(travee, r, P, M)
    assert {x.etat for x in v.values()} == {"Impossible"}  # 171 mm au lieu de (200 + 152)/2 = 176 : la lisse ne touche pas
    for b in travee.barres[1:]:
        b.decalage_z = math.copysign(176, b.decalage_z)
    r = analyser(travee, P, M)
    v = verifier_assemblages(travee, r, P, M)
    assert {x.etat for x in v.values()} == {"Contrôles satisfaits"}
    c = {z.code: z for z in v["S1"].controles}
    assert c["boulons_traction"].valeurs["levier"][0] == 0 and c["support_ame_tendue"].valeurs["Ed"][0] == pytest.approx(10)
    # le poids des lisses, à 176 mm de l'axe, fléchit le poteau : saut de moment 2 × 0,75 × 0,176 au nœud
    e = r.efforts("E", "P")
    t = np.asarray(e["x"])
    saut = max(np.abs(np.diff(np.asarray(e[k])[np.abs(t - 2) < 1e-9])).max() for k in ("My", "Mz"))
    assert saut == pytest.approx(2 * 0.75 * 0.176, rel=1e-3)  # relevé de part et d'autre du nœud, à une distance infime


def test_pose_refuse_ce_qu_elle_ne_sait_pas_faire(travee):
    a = travee.assemblages[0]
    travee.barres[1].angle = 60
    with pytest.raises(DonneesInvalides, match="angle droit"):
        pose(travee, a)


@pytest.fixture(scope="module")
def hall():
    p = Programme(longueur=15, nefs=[10], portiques=4, hauteur=5, pente=10, vb=26, sk=0.5, origine_site="essai", origine_charges="essai", profils=PROFILS, ouvertures=[Ouverture(face="gauche", axe=7.5, largeur=3, hauteur=3)])
    m, _ = charges.charger(batiment.generer(p))
    batiment.poser_lisses(m, {n: sec(n) for n in PROFILS.values()})
    return p, m


def test_lisses_de_long_pan_dehors_et_mailles_sur_les_pannes(hall):
    p, m = hall
    X = {q.id: np.array(q.xyz) for q in m.points}
    pannes = batiment.lignes_de_pannes(p)
    toit = [b for b in m.barres if b.groupe == "Contreventements" and min(X[b.i][2], X[b.j][2]) >= 5 - 1e-6]
    assert len(toit) == 2 * len(p_travees(p)) * (len(pannes) - 1)
    for b in toit:  # aucune file de pannes strictement entre les deux bouts
        a, c = sorted((X[b.i][0], X[b.j][0]))
        assert not [x for x in pannes if a + 1e-6 < x < c - 1e-6]
    from charpente.structure.analytique import axes_locaux

    n = 0
    for b in m.barres:
        if b.groupe not in ("Lisses", "Jambages et linteaux"):
            assert not b.decalage_z
            continue
        long_pan = abs(X[b.i][0] - X[b.j][0]) < 1e-6 and min(abs(X[b.i][0] - x) for x in (0, 10)) < 1e-6
        assert bool(b.decalage_z) == long_pan, b.id
        if long_pan:
            n += 1
            dehors = axes_locaux(X[b.i], X[b.j], b.angle)[2] * b.decalage_z
            assert dehors[0] * (-1 if X[b.i][0] < 1 else 1) == pytest.approx((152 + {"IPE200": 200, "IPE160": 160}[b.profil]) / 2)
    assert n > 10 and m.options.excentricites


def p_travees(p):
    return batiment._travees(p)


def test_maquette_trous_en_face_et_semelles_en_contact(travee):
    for b in travee.barres[1:]:
        b.decalage_z = math.copysign(176, b.decalage_z)
    d = modele_detail(travee, P)
    assert not d.anomalies
    q = {p.id: p for p in d.pieces}
    boulons = [p for p in d.pieces if p.genre == "Boulon"]
    assert len(boulons) == 4 and len(q["P"].percages) == 4 and len(q["L1"].percages) == len(q["L2"].percages) == 2
    trous = lambda p: sorted(tuple(np.round(p.monde(h.centre), 3)) for h in p.percages)  # noqa: E731
    assert trous(q["P"]) == sorted(trous(q["L1"]) + trous(q["L2"]))
    for t in trous(q["P"]):
        assert t[0] == pytest.approx(-76) and abs(t[1]) == pytest.approx(proposer("semelle", sec("IPE200"), sec("HEA160"), 12)["eb"])
    from charpente.detail.solides import interferences

    assert not interferences(d)
