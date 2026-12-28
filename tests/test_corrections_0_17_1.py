"""Version 0.17.1 : défaut en arc (D64), cornières attachées par une aile (D56), deux moments (D23), réglage perdu (D69).

Les valeurs attendues viennent du texte des clauses et de calculs faits ici, à part, avec les caractéristiques des tables : jamais de la fonction essayée."""

import math
from types import SimpleNamespace

import numpy as np
import pytest

from charpente.domaine.qualification import PARTIEL, Controle, Statut, etat_global, qualifier, reunir
from charpente.normes import ec3_assemblages as ea
from charpente.normes import ec3_barres as ec
from charpente.sections import bibliotheque as bib
from charpente.structure.imperfections import DefautEnArc
from charpente.structure.modele import Appui, Assemblage, Barre, CasCharge, ChargePoint, Combinaison, ModeleStructure, OptionsAnalyse, ParametresBarre, Point
from charpente.structure.resultats import analyser
from charpente.structure.verification import section_du_catalogue, verifier_modele

P = {x["cle"]: x["caracteristiques"] for x in bib.lignes()}
M = {x["cle"]: x["caracteristiques"] for x in bib.lignes_aciers()}
S355, K = ec.Acier("S355", 355, 510, 210000, 81000), ec.Coefficients()
HEA = section_du_catalogue("HEA200", P["HEA200"])
TOUS = ["dx", "dy", "dz", "rx", "ry", "rz"]
# À la main, HEA 200 des tables : Iy = 3 692 cm⁴, Iz = 1 336 cm⁴, A = 53,83 cm². Barre de 6 m articulée à ses bouts :
# Ncr,z = π² × 210 000 N/mm² × 13 360 000 mm⁴ / (6 000 mm)² = 769,2 kN ; seuil 0,25·Ncr,z = 192,3 kN
# Ncr,y = π² × 210 000 × 36 920 000 / 6 000² = 2 125,6 kN ; seuil 531,4 kN
SEUIL_Z, SEUIL_Y = 192.3, 531.4


def efforts(*N, **par_combinaison):
    """N en kN, compression positive."""
    z = np.zeros(3)
    return [ec.Efforts(q, np.arange(3.0), np.full(3, -n * 1e3), z, z, z, z, z) for q, n in ({f"C{i + 1}": n for i, n in enumerate(N)} | par_combinaison).items()]


def poteau(relache_i=(), relache_j=(), haut=("dx", "dy"), bas=TOUS, type_analyse="espace", profil="HEA200", points=None, barres=None):
    """Poteau vertical de 6 m, seul ; son appui de tête le tient sans l'encastrer."""
    return ModeleStructure(points=points or [Point(id="A", x=0), Point(id="B", x=0, z=6)], type_analyse=type_analyse, cas=[CasCharge(id="Q")],
                           barres=barres or [Barre(id="P", i="A", j="B", profil=profil, materiau="S355", relache_i=list(relache_i), relache_j=list(relache_j))],
                           appuis=[Appui(point="A", bloques=list(bas)), Appui(point="B", bloques=list(haut))])


def controle(m, ef, alphas=None, barre="P", s=HEA, saisies=None, selection=None):
    m.selection = selection
    return DefautEnArc(m, SimpleNamespace(complements={"second_ordre": True, "alpha_cr": alphas or {}})).controler(m.barre(barre), s, S355, ef, saisies)


# ------------------------------------------------------------------ D64 : les deux conditions de 5.3.2(6)


def test_d64_seuil_calcule_a_la_main():
    """Élancement réduit calculé pas à pas, forme (5.8) de la norme, sans passer par le rapport NEd/Ncr qu'emploie le logiciel."""
    A, iz, fy, L = 5383.0, 49.8, 355.0, 6000.0  # mm², mm : tables
    lam1 = 93.9 * math.sqrt(235 / fy)  # 6.3.1.3
    lam = L / iz / lam1
    N = A * fy * (0.5 / lam) ** 2 / 1e3  # λ̄ = 0,5·√(A·fy/NEd)
    assert N == pytest.approx(SEUIL_Z, rel=0.005)
    m = poteau()
    assert controle(m, efforts(0.99 * N)).etat == "satisfait" and controle(m, efforts(1.01 * N)).etat == "non_traite"
    c = controle(m, efforts(N))
    assert c.valeurs["λ̄z"][0] == pytest.approx(lam, rel=0.005) and c.valeurs["Ncr,z"][0] == pytest.approx(769.2, rel=0.005)


def test_d64_charge_critique_par_differences_finies():
    """Ncr de la barre « articulée à ses extrémités », retrouvée par une autre voie : EI·w'' + N·w = 0, w nulle aux deux bouts, en différences finies."""
    n = 200
    h = 6.0 / n
    T = (2 * np.eye(n - 1) - np.eye(n - 1, k=1) - np.eye(n - 1, k=-1)) / h**2
    Ncr = 210e6 * 1336e-8 * np.linalg.eigvalsh(T)[0]
    assert controle(poteau(), efforts(100.0)).valeurs["Ncr,z"][0] == pytest.approx(Ncr, rel=0.003)


@pytest.mark.parametrize("libre_i, libre_j, attendu", [(("My", "Mz"), ("My", "Mz"), "non_applicable"), ((), ("My", "Mz"), "non_traite"), (("My", "Mz"), (), "non_applicable"), ((), (), "non_traite")])
def test_d64_attaches_aux_bouts(libre_i, libre_j, attendu):
    """Première condition : une attache au moins résiste au moment. En tête, l'appui de ce poteau laisse tourner : seul le pied peut résister."""
    c = controle(poteau(libre_i, libre_j), efforts(400.0))
    assert c.etat == attendu and (attendu != "non_applicable" or "première condition" in c.sans_objet)


def test_d64_deux_bouts_resistants():
    m = poteau(haut=["dx", "dy", "rx", "ry", "rz"])
    assert controle(m, efforts(400.0)).etat == "non_traite" and controle(m, efforts(150.0)).etat == "satisfait"
    assert controle(poteau(("My", "Mz"), (), haut=["dx", "dy", "rx", "ry", "rz"]), efforts(400.0)).etat == "non_traite"  # le bout haut suffit


@pytest.mark.parametrize("lcr", [2.0, 3.0, 12.0])
def test_d64_longueur_de_flambement_saisie_jamais_employee(lcr):
    """0.17.0 prenait la plus petite des deux : avec Lcr,z = 3 m, le seuil passait de 192 à 769 kN et une barre à 400 kN n'était pas signalée."""
    m = poteau()
    a, b = controle(m, efforts(400.0)), controle(m, efforts(400.0), saisies={"y": lcr, "z": lcr})
    assert a.etat == b.etat == "non_traite" and a.valeurs == b.valeurs and b.valeurs["L,z"][0] == 6.0
    assert "n'est pas employée" in b.motif and controle(m, efforts(150.0), saisies={"y": lcr, "z": lcr}).etat == "satisfait"


def test_d64_axe_fort_et_axe_faible():
    faible = controle(poteau(), efforts(400.0))
    assert "Ncr,z" in faible.valeurs
    m = poteau(("Mz",), ("Mz",))  # articulée dans le plan faible : seul le plan fort compte
    sous, sur = controle(m, efforts(0.99 * SEUIL_Y)), controle(m, efforts(1.01 * SEUIL_Y))
    assert sous.etat == "satisfait" and sur.etat == "non_traite" and sur.valeurs["Ncr,y"][0] == pytest.approx(2125.6, rel=0.005)
    assert controle(poteau(("My",), ("My",)), efforts(1.01 * SEUIL_Z)).etat == "non_traite"


def test_d64_en_dessous_au_seuil_au_dessus():
    """Le texte exige λ̄ strictement supérieur : à l'égalité, le défaut peut encore être négligé."""
    m = poteau()
    N = 0.25 * math.pi**2 * 210000 * HEA.c.Iz / 6000**2 / 1e3
    assert [controle(m, efforts(q * N)).etat for q in (0.999999, 1.0, 1.000001)] == ["satisfait", "satisfait", "non_traite"]


def test_d64_donnees_limites_et_invalides():
    m = poteau()
    for n in (float("nan"), float("inf")):
        c = controle(m, efforts(n))
        assert c.etat == "non_traite" and "invalides" in c.motif
    plate = SimpleNamespace(c=SimpleNamespace(A=5383.0, Iy=3.692e7, Iz=0.0, Iv=None), forme="I")
    assert "invalides" in controle(m, efforts(100.0), s=plate).motif
    for n in (0.0, -300.0):
        assert "jamais comprimée" in controle(m, efforts(n)).sans_objet


def test_d64_plusieurs_combinaisons():
    """Seules comptent les combinaisons sous lesquelles l'ossature est sensible : la plus comprimée peut ne pas l'être."""
    m, ef = poteau(), efforts(C1=100.0, C2=300.0, C3=500.0)
    c = controle(m, ef)
    assert c.source == "C3" and c.etat == "non_traite"
    c = controle(m, ef, {"C1": 5.0, "C2": 12.0, "C3": 15.0})
    assert c.source == "C1" and c.etat == "satisfait"
    c = controle(m, ef, {"C1": 5.0, "C2": 9.99, "C3": 15.0})
    assert c.source == "C2" and c.etat == "non_traite" and "n'est pas connu" not in c.motif
    c = controle(m, ef, {"C1": 10.0, "C2": 12.0, "C3": None})
    assert "peu sensible" in c.sans_objet
    c = controle(m, ef, {"C1": 20.0, "C2": 12.0})  # C3 : αcr inconnu, donc non écarté
    assert c.source == "C3" and "n'est pas connu" in c.motif
    assert "peu sensible" in controle(m, ef, selection={"alpha_cr": 11.0}).sans_objet and controle(m, ef, selection={"alpha_cr": 4.0}).etat == "non_traite"


def test_d64_piece_coupee_par_la_saisie():
    """Le même poteau saisi en deux barres de 3 m : la pièce garde ses 6 m. Prendre 3 m multiplierait le seuil par quatre."""
    pts = [Point(id="A", x=0), Point(id="N", x=0, z=3), Point(id="B", x=0, z=6)]
    bs = [Barre(id="P", i="A", j="N", profil="HEA200", materiau="S355"), Barre(id="Q", i="N", j="B", profil="HEA200", materiau="S355")]
    m = poteau(points=pts, barres=bs)
    for b in "PQ":
        c = controle(m, efforts(400.0), barre=b)
        assert c.etat == "non_traite" and c.valeurs["L,z"][0] == pytest.approx(6.0)
    m.barres[1].relache_i = ["My", "Mz"]  # articulées entre elles : deux pièces
    assert controle(m, efforts(400.0)).valeurs["L,z"][0] == pytest.approx(3.0)


def test_d64_ce_qui_tient_un_point():
    """Une poutre attachée au milieu tient le poteau dans sa direction, pas dans l'autre. Une console ne tient rien, un tirant non plus."""
    def avec(bout, **k):
        m = poteau()
        m.points += [Point(id="N", x=0, z=3), bout]
        m.barres += [Barre(id="T", i="N", j=bout.id, profil="HEA200", materiau="S355", relache_i=["My", "Mz"], **k)]
        m.appuis += [Appui(point=bout.id, bloques=TOUS)]
        return m

    m = avec(Point(id="X", x=4, z=3))  # selon X : le plan fort du poteau
    d = DefautEnArc(m, SimpleNamespace(complements={}))
    L = lambda m: tuple(DefautEnArc(m, SimpleNamespace(complements={})).troncon(m.barre("P"), q, np.eye(3)[k])[0] for q, k in (("My", 0), ("Mz", 1)))  # noqa: E731
    assert d.troncon(m.barre("P"), "My", np.array([1.0, 0, 0])) == (pytest.approx(3.0), True)
    assert L(m) == (3.0, 6.0) and L(avec(Point(id="Y", x=0, y=4, z=3))) == (6.0, 3.0)
    assert L(avec(Point(id="X", x=4, z=3), traction_seule=True)) == (6.0, 6.0)
    m = avec(Point(id="X", x=4, z=3))
    m.appuis = m.appuis[:-1]
    assert L(m) == (6.0, 6.0)  # console


def test_d64_cornière_inertie_la_plus_faible():
    s = section_du_catalogue("L80X80X8", P["L80X80X8"])
    c = controle(poteau(profil="L80X80X8"), efforts(10.0), s=s)
    assert c.valeurs["Ncr,v"][0] == pytest.approx(math.pi**2 * 210000 * 29.9e4 / 6000**2 / 1e3, rel=0.02)  # Iv = 29,9 cm⁴, tables


def test_d64_analyse_plane():
    """« In-plane » : la clause ne porte que sur le plan de l'analyse. Hors du plan, 6.3 garde la barre."""
    c = controle(poteau(type_analyse="plan"), efforts(400.0))
    assert c.etat == "satisfait" and "Ncr,y" in c.valeurs


def _structure(part, **o):
    N = part * math.pi**2 * 210000 * HEA.c.Iz / 6000**2 / 1e3
    m = poteau()
    m.charges_points, m.combinaisons, m.options = [ChargePoint(cas="Q", point="B", fz=-N)], [Combinaison(id="ELU1", facteurs={"Q": 1.0}, origine="essai")], OptionsAnalyse(**o)
    return m


def test_d64_jamais_satisfait_quand_le_defaut_est_exige():
    """Du modèle à l'état de la barre et au bilan du projet, au premier comme au second ordre."""
    from charpente.structure.bilan import bilan_projet

    for part, o, attendu in ((0.4, {"second_ordre": True}, "Incomplet"), (0.2, {"second_ordre": True}, "Contrôles satisfaits"), (0.4, {}, "Incomplet"), (0.4, {"charge_critique": True}, "Incomplet"), (0.05, {"charge_critique": True}, "Contrôles satisfaits")):
        m = _structure(part, **o)
        r = analyser(m, P, M)
        v = verifier_modele(m, r, P, M)
        assert v["P"].etat == attendu, (part, o)
        c = next(c for c in v["P"].controles if c.code == "defaut_en_arc")
        assert c.taux is None and (v["P"].dominant is None or v["P"].dominant.code != "defaut_en_arc")  # jamais pris pour un taux de résistance
        b = bilan_projet(m, "à jour", r, v, None).qualification
        assert (c.libelle in b.non_verifies) == (attendu == "Incomplet") and b.statut == Statut.NON_VERIFIE
    assert "peu sensible" in c.sans_objet  # dernier cas : αcr calculé, supérieur à 10


# ------------------------------------------------------------------ D56 : domaine de BB.1.2(1)B


L80 = section_du_catalogue("L80X80X8", P["L80X80X8"])
S235 = ec.Acier("S235", 235, 360, 210000, 81000)
BON = {"maintien": "etabli", "origine": "membrures en tube, note 12", "entre_barres": True}


def aile(boulons=2, L=2000.0, s=L80, a=S235, **k):
    return ec.corniere_par_une_aile(s, a, K, L, 60e3, boulons, "ELU1", **(BON | k))


@pytest.mark.parametrize("boulons, etat, mot", [(0, "non_traite", "non définies"), (1, "non_traite", "6.2.9"), (2, "satisfait", "sur déclaration"), (3, "satisfait", "sur déclaration")])
def test_d56_nombre_de_boulons(boulons, etat, mot):
    c = aile(boulons)
    assert c.etat == etat and mot in c.motif and (c.taux is None) == (etat == "non_traite")


def test_d56_trois_boulons_ne_valent_pas_plus_que_deux():
    assert aile(3).taux == aile(2).taux


@pytest.mark.parametrize("k, domaine", [({"maintien": "inconnu"}, "non vérifié"), ({"maintien": "insuffisant"}, "non pris en charge"), ({"origine": "  "}, "non vérifié"), ({"entre_barres": False}, "non vérifié"),
                                        ({"flechie": True}, "non pris en charge"), ({"boulons": 1}, "non pris en charge"), ({"boulons": 0}, "non vérifié")])
def test_d56_hors_du_domaine_aucun_taux(k, domaine):
    """Aucun nombre qui puisse être pris pour un taux, ni χ, ni Nb,Rd."""
    c = aile(**k)
    assert c.taux is None and c.etat == "non_traite" and c.motif.startswith(f"Domaine {domaine} : ") and not {"χ", "Nb,Rd"} & set(c.valeurs)


# (cornière, fy, L en mm, A cm², iy = iz cm, iv cm) : tables ; iv = √(Iv/A), avec Iv = 29,9, 73,0 et 9,44 cm⁴
@pytest.mark.parametrize("cle, fy, L, A, iy, iv", [("L80X80X8", 235, 1000, 12.27, 2.43, 1.56), ("L80X80X8", 235, 2000, 12.27, 2.43, 1.56), ("L80X80X8", 355, 3500, 12.27, 2.43, 1.56),
                                                   ("L100X100X10", 235, 2500, 19.15, 3.04, 1.95), ("L60X60X6", 235, 1500, 6.91, 1.82, 1.17)])
def test_d56_resistance_refaite_a_la_main(cle, fy, L, A, iy, iv):
    """λ̄ avec λ1 = 93,9·ε (6.3.1.3) et les rayons de giration des tables, courbe b, imperfection 0,34 (tableau 6.1)."""
    lam1 = 93.9 * math.sqrt(235 / fy)
    lv, ly = L / (iv * 10) / lam1, L / (iy * 10) / lam1
    eff = max(0.35 + 0.7 * lv, 0.50 + 0.7 * ly)
    phi = 0.5 * (1 + 0.34 * (eff - 0.2) + eff**2)
    Nb = min(1.0, 1 / (phi + math.sqrt(phi**2 - eff**2))) * A * 100 * fy / 1e3
    c = aile(s=section_du_catalogue(cle, P[cle]), a=ec.Acier("x", fy, 510, 210000, 81000), L=float(L))
    assert c.valeurs["Nb,Rd"][0] == pytest.approx(Nb, rel=0.01) and c.taux == pytest.approx(60 / Nb, rel=0.01)
    assert {"λ̄v", "λ̄y", "λ̄z", "λ̄eff,v", "λ̄eff,y", "λ̄eff,z", "α, courbe b", "χ", "Nb,Rd", "γM1", "Boulons par bout", "classe"} <= set(c.valeurs) and BON["origine"] in c.motif


def test_d56_croisement_avec_le_flambement_ordinaire():
    """Propriété du texte, sans formule recopiée : barre trapue, l'excentricité rend la cornière plus faible que centrée ; barre élancée, le maintien des bouts la rend plus forte. L'égalité tombe à λ̄v = 0,35/0,3."""
    def centree(L):
        return ec.chi(L / math.sqrt(L80.c.Iv / L80.c.A) / (math.pi * math.sqrt(210000 / 235)), 0.34) * L80.c.A * 235 / 1e3

    L0 = 0.35 / 0.3 * math.pi * math.sqrt(210000 / 235) * math.sqrt(L80.c.Iv / L80.c.A)
    f = lambda L: aile(L=L).valeurs["Nb,Rd"][0] / centree(L)  # noqa: E731
    assert f(0.4 * L0) < 0.95 and f(L0) == pytest.approx(1.0, abs=0.005) and f(2 * L0) > 1.1


def test_d56_classe_4():
    """L 100×100×6 en S355 : h/t = 16,7 pour une limite de 15·ε = 12,2 (tableau 5.2, feuille 3)."""
    cle = next(k for k in ("L100X100X6", "L120X120X8", "L150X150X10") if k in P and ec.classer(section_du_catalogue(k, P[k]), S355, -1e6, 0.0, 0.0)[0] == 4)
    s = section_du_catalogue(cle, P[cle])
    assert s.d["h"] / s.d["t"] > 15 * math.sqrt(235 / 355) or 2 * s.d["h"] / (2 * s.d["t"]) > 11.5 * math.sqrt(235 / 355)
    c = aile(s=s, a=S355)
    assert c.taux is None and "classe 4" in c.motif and c.motif.startswith("Domaine non pris en charge")
    # L 80×80×8 en S355 : (b+h)/2t = 10 pour une limite de 11,5·ε = 9,4, donc de classe 4 ; mais λ̄p = 10/(28,4·0,814·√0,43) = 0,66 < 0,748 : ρ = 1 (EN 1993-1-5, 4.4), l'aire est entière
    assert ec.classer(L80, S355, -1e6, 0.0, 0.0)[0] == 4 and aile(a=S355).taux


def treillis(n1=2, n2=2, saisie=None, charge=None):
    """Diagonale L 80×80×8 articulée entre deux membrures HEA 200 encastrées en pied."""
    m = ModeleStructure(points=[Point(id="A0", x=0), Point(id="A", x=0, z=1), Point(id="B0", x=2), Point(id="B", x=2, z=1)], type_analyse="espace", cas=[CasCharge(id="Q")],
                        barres=[Barre(id="M1", i="A0", j="A", profil="HEA200", materiau="S235"), Barre(id="M2", i="B0", j="B", profil="HEA200", materiau="S235"),
                                Barre(id="D", i="A", j="B", profil="L80X80X8", materiau="S235", relache_i=["My", "Mz"], relache_j=["My", "Mz"])],
                        appuis=[Appui(point="A0", bloques=TOUS), Appui(point="B0", bloques=TOUS)], charges_points=[ChargePoint(cas="Q", point="A", fx=40), ChargePoint(cas="Q", point="B", fx=-40)],
                        combinaisons=[Combinaison(id="ELU1", facteurs={"Q": 1.5}, origine="essai")])
    cotes = {"tg": 10, "bg": 160, "n": 2, "e1": 40, "p1": 50, "e2": 35, "a": 4, "ls": 150}
    m.assemblages = [Assemblage(id=f"G{b}", type="gousset", barre="D", bout=b, cotes={**cotes, "n": n}) for b, n in (("i", n1), ("j", n2))]
    m.verifications = [ParametresBarre(barre="D", **(saisie or {}))]
    if charge:
        from charpente.structure.modele import ChargeBarre

        m.charges_barres = [ChargeBarre(cas="Q", barre="D", q1=charge)]
    r = analyser(m, P, M)
    v = verifier_modele(m, r, P, M)["D"]
    return v, next(c for c in v.controles if c.code == "corniere_excentree")


def test_d56_du_modele_a_l_etat():
    oui = {"maintien_bouts": "etabli", "origine_maintien": "plan 12, membrures HEA"}
    v, c = treillis(saisie=oui)
    assert c.taux and v.etat == "Contrôles satisfaits" and any(x.startswith("HYPOTHÈSE DE L'UTILISATEUR") and "plan 12" in x for x in v.reserves)
    for n1, n2, boulons in ((2, 3, 2), (3, 2, 2), (2, 1, 1), (1, 3, 1)):  # deux bouts différents : le plus faible compte
        v, c = treillis(n1, n2, oui)
        assert c.valeurs["Boulons par bout"][0] == boulons and (c.taux is not None) == (boulons == 2) and v.etat == ("Contrôles satisfaits" if boulons == 2 else "Incomplet")
    for saisie in ({}, {"maintien_bouts": "insuffisant"}):
        v, c = treillis(saisie=saisie)
        assert c.taux is None and v.etat == "Incomplet"
    v, c = treillis(saisie=oui, charge=-0.4)  # charge en travers : excentricité et flexion non calculées
    assert c.taux is None and "fléchie" in c.motif and v.etat == "Incomplet"


def test_d56_declaration_sans_justification_refusee():
    with pytest.raises(ValueError, match="se justifie"):
        ParametresBarre(barre="D", maintien_bouts="etabli")
    assert ParametresBarre.model_validate({"barre": "D"}).maintien_bouts == "inconnu"  # projet enregistré par une version antérieure


# ------------------------------------------------------------------ D23 : l'état « Partiel »


def _controle(taux, partiel="", code="a"):
    return Controle(code, code, "art", taux, partiel=partiel)


def test_partiel_ne_passe_jamais_pour_satisfait():
    p, ok, ko, nv = _controle(0.3, "hors norme"), _controle(0.9, code="b"), _controle(1.2, code="c"), _controle(None, code="d")
    assert p.etat == "partiel" and p.statut == Statut.PARTIEL and _controle(1.2, "hors norme").etat == "non_satisfait"
    assert [etat_global(x) for x in ([p, ok], [p, ko], [p, nv], [ok])] == [PARTIEL, "Non satisfait", "Incomplet", "Contrôles satisfaits"]
    q = qualifier([p, ok])
    assert q.statut == Statut.PARTIEL and not q.conforme and "autre moyen" in q.texte
    assert reunir([q, qualifier([ok])]).statut == Statut.PARTIEL and reunir([q, qualifier([nv])]).statut == Statut.NON_VERIFIE and reunir([q, qualifier([ko])]).statut == Statut.ECHEC
    assert p.remarque.startswith("PARTIEL, hors norme : ")


def _console(Mz_kNm=0.0, pied=False):
    """Poutre IPE 300 encastrée sur un poteau HEA 240, chargée en bout dans les deux plans."""
    from charpente.structure import assemblages as sa

    m = ModeleStructure(points=[Point(id="A", x=0), Point(id="B", x=0, z=3), Point(id="C", x=2, z=3), Point(id="H", x=0, z=6)], type_analyse="espace", cas=[CasCharge(id="Q")],
                        barres=[Barre(id="P1", i="A", j="B", profil="HEA240", materiau="S235"), Barre(id="P2", i="B", j="H", profil="HEA240", materiau="S235"), Barre(id="T", i="B", j="C", profil="IPE300", materiau="S235")],
                        appuis=[Appui(point="A", bloques=TOUS), Appui(point="H", bloques=["dx", "dy"])], charges_points=[ChargePoint(cas="Q", point="C", fz=-10, fy=Mz_kNm / 2)],
                        combinaisons=[Combinaison(id="ELU1", facteurs={"Q": 1.0}, origine="essai")])
    s = {k: section_du_catalogue(k, P[k]) for k in ("HEA240", "IPE300")}
    m.assemblages = [Assemblage(id="E1", type="encastrement", barre="T", bout="i", support="P1", diametre=20, cotes=sa.proposer("encastrement", s["IPE300"], s["HEA240"], 20))]
    if pied:
        m.assemblages.append(Assemblage(id="PI", type="pied", barre="P1", bout="i", diametre=24, cotes=sa.proposer("pied", s["HEA240"], None, 24)))
    return m


def test_d23_partiel_jusqu_au_bilan_et_aux_rapports(noyau, tmp_path):
    """Assemblage, tableau d'assemblages, bilan du projet, note PDF et classeur : le statut et la mise en garde suivent partout."""
    import pypdfium2 as pdfium
    from openpyxl import load_workbook

    from charpente.interface.pages.assemblages import _Vue
    from charpente.interface.pages.verifications import html_verification
    from charpente.structure.assemblages import bilan as bilan_assemblages

    n = noyau
    for x in bib.lignes():
        n.catalogues.enregistrer("profil", x["designation"], x["caracteristiques"], "Bibliothèque", x["famille"])
    for x in bib.lignes_aciers():
        n.catalogues.enregistrer("materiau", x["designation"], x["caracteristiques"], "Bibliothèque")
    pid = n.projets.creer(reference="D23", designation="Deux moments").id
    m = _console(1.0)
    n.structure.enregistrer(pid, m)
    n.structure.analyser(pid)
    n.structure.verifications(pid)
    v = n.structure.assemblages(pid)["E1"]
    c = next(c for c in v.controles if c.code == "moment_biaxial")
    assert c.taux < 1 and c.etat == "partiel" and v.etat in (PARTIEL, "Incomplet") and v.qualification.statut in (Statut.PARTIEL, Statut.NON_VERIFIE)
    b = n.structure.bilan(pid)
    assert any("méthode hors norme" in x and "E1" in x for x in b.manques) and not b.qualification.conforme
    ecran = html_verification(_Vue(v))
    assert " partiel</b>" in ecran and "PARTIEL, hors norme" in ecran
    if v.etat == PARTIEL:
        assert any("PARTIELLE" in x and "E1" in x for x in bilan_assemblages({"E1": v}, m))
    ws = load_workbook(n.rapports.generer(pid, "xlsx"))["Assemblages"]
    li = next(r for r in ws.iter_rows(values_only=True) if "Moments dans les deux plans" in map(str, r))
    assert any("PARTIEL, hors norme" in str(x) and "axe faible" in str(x) for x in li)
    d = pdfium.PdfDocument(str(n.rapports.generer(pid, "pdf")))
    texte = " ".join(" ".join(p.get_textpage().get_text_bounded() for p in d).split())
    assert "(partiel)" in texte and "PARTIEL, hors norme" in texte and "n'est PAS une vérification normative" in texte
    d.close()


def test_d23_sans_second_moment_rien_ne_change():
    from charpente.structure.assemblages import verifier_assemblages

    m = _console(0.0)
    v = verifier_assemblages(m, analyser(m, P, M), P, M)["E1"]
    assert not any(c.partiel for c in v.controles) and v.etat != PARTIEL


def test_d23_aucun_boulon_ne_garde_tout_son_cisaillement():
    """Rangée de l'autre côté de la semelle comprimée. Mz tend aussi les rangées que My laisse au repos. EN 1993-1-8, 6.2.2(2) : un boulon tendu ne garde que 0,4/1,4 de sa résistance au cisaillement. À la main, 8 M20 8.8 : Fv,Rd = 94,1 kN."""
    s, c = section_du_catalogue("IPE300", P["IPE300"]), section_du_catalogue("HEB200", P["HEB200"])
    p = ea.PlatineEncastrement(150, 430, 20, 65, [30, 115, 315, 400], 90, ea.Boulon(20, "8.8"), 6, 4, S235)
    f = lambda Mz: next(x for x in ea.verifier_encastrement(p, s, S235, ea.Poteau(c, S235, 0.0, 0.0), K, 40e6, 100e3, 0.0, (0.0, 0.0, Mz)) if x.code == "boulons_v").taux  # noqa: E731
    assert f(1e6) == pytest.approx(100 / (8 * 94.1 * 0.4 / 1.4), rel=0.01) and f(0.0) == pytest.approx(100 / (6 * 94.1 * 0.4 / 1.4 + 2 * 94.1), rel=0.01)
