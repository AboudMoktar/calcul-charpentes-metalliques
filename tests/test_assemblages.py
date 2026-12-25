"""Assemblages EN 1993-1-8 comparés à des exemples publiés.

SBE : « Steel Buildings in Europe, Part 5 : Joint Design », ArcelorMittal, Peiner Träger, Corus (exemples 3.4 et 6.5).
WJ : Weynand et Jaspart, atelier Eurocode 3 de Bruxelles, 16-17 octobre 2014, joint IPE 220 / HEB 140.
JRC : EUR 27346 EN, 2015, chapitre 2. DLUBAL : base de connaissances 001497, joint IH 3.1 B 30 24.
"""

import math

import pytest
from test_eurocode3 import S235, S275, section

from charpente.domaine.erreurs import DonneesInvalides
from charpente.normes import ec3_assemblages as ea
from charpente.normes.ec3_barres import Acier, Coefficients, Section

K = Coefficients()


def ctrl(cs, code):
    return next(c for c in cs if c.code == code)


def rd(cs, code):
    return ctrl(cs, code).valeurs["Rd"][0]


# ---------------------------------------------------------------- éléments


def test_boulons():
    b = ea.Boulon(20, "8.8")
    assert (b.Fv(K) / 1e3, b.Ft(K) / 1e3, b.d0) == pytest.approx((94.1, 141.1, 22), abs=0.05)  # SBE : 94 kN
    assert ea.Boulon(16, "4.6").Fv(K) / 1e3 == pytest.approx(30.1, abs=0.05) and ea.Boulon(20, "5.6").Fv(K) / 1e3 == pytest.approx(58.8, abs=0.05)  # JRC 2.2.7 et 2.2.8
    assert ea.Boulon(16, "8.8").Ft(K) / 1e3 == pytest.approx(90.43, abs=0.02) and ea.Boulon(16, "8.8").Fv(K) / 1e3 == pytest.approx(60.3, abs=0.05)  # WJ
    with pytest.raises(DonneesInvalides):
        ea.Boulon(19)


def test_soudure_simplifiee():
    assert ea.soudure_simplifiee(S235, K) == pytest.approx(360 / math.sqrt(3) / 1.0)
    assert 2 * 3 * 130 * ea.soudure_simplifiee(S235, K) / 1e3 == pytest.approx(162.1, rel=1e-3)  # JRC 2.2.7
    assert ea.soudure_simplifiee(Acier("S275", 275, 410), K) == pytest.approx(223, abs=1)  # SBE 6.5


def test_alpha_figure_6_11():
    """Valeurs lues par les auteurs des exemples : 5,5 (WJ, λ1 = 0,53, λ2 = 0,55) et 6,65 (DLUBAL, λ1 = 0,45, λ2 = 0,30)."""
    assert ea.alpha_raidi(33.66, 35.14, 30) == pytest.approx(5.5, rel=0.02)
    assert ea.alpha_raidi(62.6, 40.8, 75) == pytest.approx(6.65, rel=0.03)
    assert ea.alpha_raidi(20, 100, 5) == 4.45 and ea.alpha_raidi(5, 1, 100) == 8.0


# ---------------------------------------------------------------- plat d'âme, SBE 3.4


def test_plat_ame_sbe():
    ipea550 = Section.creer("IPE A 550", "I", {"h": 547, "b": 210, "tw": 9, "tf": 15.7, "r": 24})
    p = ea.PlatAme(360, 160, 10, 5, 2, 40, 70, 60, 80, 50, 40, ea.Boulon(20, "8.8"), 5.7, S275, e1b=None)
    cs = ea.plat_ame(p, ipea550, S275, K, 350e3)
    assert 350 / ctrl(cs, "boulons").taux == pytest.approx(584, rel=5e-3)
    v = ctrl(cs, "pression_plat")
    assert (v.valeurs["Fb,ver,Rd"][0], v.valeurs["Fb,hor,Rd"][0], 350 / v.taux) == pytest.approx((89, 114, 605), rel=0.012)
    v = ctrl(cs, "pression_ame")
    assert (v.valeurs["Fb,hor,Rd"][0], 350 / v.taux) == pytest.approx((94, 624), rel=0.02)
    assert (rd(cs, "plat_brut"), rd(cs, "plat_net"), rd(cs, "plat_bloc")) == pytest.approx((450, 497, 483), rel=3e-3)
    assert (rd(cs, "ame_brute"), rd(cs, "ame_nette")) == pytest.approx((953, 995), rel=0.01)
    with pytest.raises(DonneesInvalides, match="deux boulons"):
        ea.plat_ame(ea.PlatAme(100, 100, 10, 1, 1, 50, 0, 0, 50, 50, 50, ea.Boulon(20), 5, S275), ipea550, S275, K, 1e3)


# ---------------------------------------------------------------- platine articulée, JRC 2.2.7


def test_platine_articulee_jrc():
    p = ea.PlatineArticulee(130, 140, 8, 2, 35, 60, 80, ea.Boulon(16, "4.6"), 3, S235)
    cs = ea.platine_articulee(p, section("IPE 240"), S235, 10.0, S235, K, 48.8e3)
    assert rd(cs, "boulons") == pytest.approx(120.4, rel=2e-3) and rd(cs, "ame") == pytest.approx(109.4, rel=1e-3)
    assert rd(cs, "soudure") == pytest.approx(162.1 * 124 / 130, rel=1e-3)  # le guide ne déduit pas les cratères 2a
    assert all(c.taux <= 1 for c in cs if not c.code.startswith("pince"))


# ---------------------------------------------------------------- tronçon en T, DLUBAL


def test_troncon_t_dlubal():
    b = ea.Boulon(24, "10.9")
    ext = ea.troncon_t(2 * math.pi * 39.8, 150, 39.8, 35, 25, S235, b, K)
    assert (ext.Mpl1 / 1e4, ext.F1 / 1e3, ext.F2 / 1e3, ext.F3 / 1e3) == pytest.approx((550.78, 553.55, 385.12, 508.32), rel=1e-3)
    inte = ea.troncon_t(393.3, 416.3, 62.6, 75, 25, S235, b, K)
    assert (inte.F1 / 1e3, inte.F2 / 1e3, inte.mode) == pytest.approx((922.78, 499.24, 2), rel=1e-3)


# ---------------------------------------------------------------- encastrement complet, WJ


def joint_wj():
    p = ea.PlatineEncastrement(140, 240, 15, 10, [60, 180], 80, ea.Boulon(16, "8.8"), 5, 3, S235)
    return p, section("IPE 220"), ea.Poteau(section("HEB 140"), S235)


def test_encastrement_wj_composant_par_composant():
    p, poutre, poteau = joint_wj()
    r = ea.encastrement(p, poutre, S235, poteau, K)
    c = {k.split(" (")[0]: v / 1e3 for k, v in r.composants.items()}
    assert c["Panneau d'âme du poteau cisaillé"] == pytest.approx(159.7, rel=2e-3)
    assert c["Âme du poteau comprimée"] == pytest.approx(189.1, rel=2e-3)
    assert c["Semelle et âme de la poutre comprimées"] == pytest.approx(318.2, rel=2e-3)
    d = r.detail[0]
    ind = {k.split(" (")[0]: v / 1e3 for k, v in d["individuels"].items()}
    assert d["poteau"].l1 == pytest.approx(145.1, abs=0.1) and (d["poteau"].F1 / 1e3, d["poteau"].F2 / 1e3, d["poteau"].F3 / 1e3) == pytest.approx((182.5, 138.5, 180.9), rel=2e-3)
    assert ind["Âme du poteau tendue"] == pytest.approx(178.7, rel=2e-3)
    assert d["platine"].l2 == pytest.approx(185, rel=0.02) and d["platine"].F2 / 1e3 == pytest.approx(162.1, rel=0.012)
    assert ind["Âme de la poutre tendue"] == pytest.approx(256.5, rel=0.02)
    assert r.FRd[0] / 1e3 == pytest.approx(138.5, rel=2e-3) and r.z[0] == pytest.approx(165.4, abs=0.1)
    # Le guide ne compte que la rangée tendue supérieure : 22,91 kN.m
    assert r.FRd[0] * r.z[0] / 1e6 == pytest.approx(22.91, rel=2e-3)
    assert r.MRd >= r.FRd[0] * r.z[0] and "Semelle du poteau" in r.detail[0]["dominant"]


def test_encastrement_sens_et_limites():
    p, poutre, poteau = joint_wj()
    a, b = (ea.verifier_encastrement(p, poutre, S235, poteau, K, m, 30e3, 0) for m in (15e6, -15e6))
    assert ctrl(a, "moment").taux == pytest.approx(ctrl(b, "moment").taux, rel=1e-9)  # platine symétrique
    assert ctrl(a, "moment").taux < 1 < ctrl(ea.verifier_encastrement(p, poutre, S235, poteau, K, 40e6, 30e3, 0), "moment").taux
    assert ctrl(ea.verifier_encastrement(p, poutre, S235, poteau, K, 15e6, 30e3, -100e3), "moment_normal").taux > ctrl(a, "moment").taux
    sans = ea.encastrement(p, poutre, S235, ea.Poteau(section("HEB 140"), S235, beta=0.0), K)
    assert sans.MRd >= ea.encastrement(p, poutre, S235, poteau, K).MRd
    joint = ea.encastrement(p, poutre, S235, None, K)
    assert joint.MRd > ea.encastrement(p, poutre, S235, poteau, K).MRd  # sans poteau, les composants du poteau disparaissent
    with pytest.raises(DonneesInvalides, match="profilés en I"):
        ea.encastrement(p, section("UPE 220"), S235, poteau, K)


def test_encastrement_debordant_equilibre():
    """Platine débordante : aucune rangée ni aucun groupe ne dépasse les composants, et la compression borne la somme."""
    p = ea.PlatineEncastrement(180, 540, 20, 80, [40, 140, 210, 470], 100, ea.Boulon(20, "10.9"), 8, 5, S235)
    r = ea.encastrement(p, section("IPE 400"), S235, ea.Poteau(section("HEA 300"), S235), K)
    assert sum(r.FRd) <= min(r.composants.values()) + 1e-6 and all(f >= 0 for f in r.FRd) and r.z == sorted(r.z, reverse=True)
    raidi = ea.PlatineEncastrement(**{**p.__dict__, "raidisseur_comprime": True, "t_raidisseur": 15})
    assert ea.encastrement(raidi, section("IPE 400"), S235, ea.Poteau(section("HEA 300"), S235), K).MRd >= r.MRd


# ---------------------------------------------------------------- pieds de poteau


def test_pied_comprime_jrc():
    """HEB 200, platine de 18 mm S235, fjd = 13,4 MPa : c = 43,5 mm, Aeff = 66 516 mm², NRd = 891 kN."""
    p = ea.PiedPoteau(340, 340, 18, S235, fck=12, kj=2.5)
    assert p.fjd == pytest.approx(13.33, abs=0.01)
    p = ea.PiedPoteau(340, 340, 18, S235, fck=12, kj=2.5 * 13.4 / 13.3333)
    assert p.c(K) == pytest.approx(43.5, abs=0.05) and ea.aire_appui(p, section("HEB 200"), K) == pytest.approx(66516, rel=1e-3)
    assert ea.aire_appui(p, section("HEB 200"), K) * p.fjd / 1e3 == pytest.approx(891, rel=2e-3)


def test_pied_encastre_jrc():
    """HEB 200, platine 30 mm, 4 tiges M22 (fub = 470), NEd = 500 kN, fjd = 33,3 MPa : MRd = 110,2 kN.m."""
    p = ea.PiedPoteau(420, 420, 30, S235, fck=25, kj=3.0, tiges=4, d_tige=22, fub_tige=470, entraxe=320, pince=50, ecart=240, a=6)
    assert p.fjd == pytest.approx(33.3, abs=0.05) and p.c(K) == pytest.approx(46.0, abs=0.1)
    M, i = ea.moment_pied(p, section("HEB 200"), K, 500e3)
    assert i["FT,3"] / 1e3 == pytest.approx(205.1, rel=1e-3) and i["FT,1-2"] > i["FT,3"]
    assert M / 1e6 == pytest.approx(110.2, rel=5e-3)


def test_pied_sbe():
    """HD 320 x 127, NEd = 4 300 kN, fjd = 20 MPa : une platine de 45 mm suffit juste, 50 mm convient."""
    s, a = section("HD 320 x 127"), Acier("S275", 255, 410)
    taux = [ctrl(ea.pied_poteau(ea.PiedPoteau(600, 600, t, a, fck=30, kj=1.5), s, Acier("S355", 345, 490), K, -4300e3), "compression").taux for t in (40, 45.2, 50)]
    assert taux[0] > 1 and taux[1] == pytest.approx(1, abs=0.025) and taux[2] < 1  # le guide arrondit l'aire par une formule approchée


def test_pied_souleve():
    s = section("HEA 200")
    assert ctrl(ea.pied_poteau(ea.PiedPoteau(300, 300, 20, S235, 25), s, S235, K, 10e3), "arrachement").taux == math.inf
    p = ea.PiedPoteau(400, 300, 25, S235, 25, tiges=4, entraxe=300, pince=50, ecart=150)
    cs = ea.pied_poteau(p, s, S235, K, 50e3, 0, 10e3)
    assert 0 < ctrl(cs, "arrachement").taux < 1 and ctrl(cs, "ancrage").taux is None


# ---------------------------------------------------------------- goussets


def test_gousset_jrc_double_corniere():
    """2 L 80 x 6 S355, gousset de 8 mm, 5 boulons M20 6.8 : pression 98,9 kN au bout et 132,4 kN en partie courante, total 595,0 kN."""
    s355 = Acier("S355", 355, 510)
    l80 = Section.creer("L 80 x 80 x 6", "L", {"h": 80, "b": 80, "t": 6, "r": 10, "r2": 5})
    b = ea.Boulon(20, "6.8")
    assert b.Fv(K) * 2 / 1e3 == pytest.approx(117.6, abs=0.1)  # le guide écrit 141,1 avec αv = 0,6 ; le tableau 3.4 donne 0,5 pour la classe 6.8
    bout, courant = b.Fb(8, s355, K, 40, 70, None, None) / 1e3, b.Fb(8, s355, K, None, 70, None, None) / 1e3
    assert (bout, courant, 2 * bout + 3 * courant) == pytest.approx((98.9, 132.4, 595.0), rel=2e-3)
    g = ea.Gousset(8, 200, 5, 40, 70, 35, b, s355, 4, 200, plans=2)
    cs = ea.gousset(g, l80, s355, K, 300e3)
    assert ctrl(cs, "boulons").taux == pytest.approx(300 / 588, rel=2e-3) and {"section_nette", "bloc_barre", "gousset_net", "soudure"} <= {c.code for c in cs}
    assert ctrl(ea.gousset(g, l80, s355, K, -300e3), "gousset_voilement").taux is None


# ---------------------------------------------------------------- assemblages du modèle


def _portique():
    from test_verification import M, P

    from charpente.structure import generateurs
    from charpente.structure.modele import CasCharge, ChargeBarre, Combinaison, ModeleStructure
    from charpente.structure.resultats import analyser

    m = generateurs.portiques(ModeleStructure(), 12, 5, 5, "HEA200", "IPE300", "S235")
    m.cas = [CasCharge(id="G")]
    m.charges_barres = [ChargeBarre(cas="G", barre="TR3", q1=-8), ChargeBarre(cas="G", barre="PO1", direction="x", q1=2)]
    m.combinaisons = [Combinaison(id="U", facteurs={"G": 1.35}, origine="Test"), Combinaison(id="V", facteurs={"G": -0.5}, origine="Test")]
    return m, analyser(m, P, M), P, M


def test_efforts_au_bout_des_barres():
    from charpente.structure.assemblages import efforts_du_bout
    from charpente.structure.modele import Assemblage

    m, r, *_ = _portique()
    for b in m.barres:
        e = r.efforts("U", b.id)
        for bout, i in (("i", 0), ("j", -1)):
            x = efforts_du_bout(r, Assemblage(id="A", type="pied", barre=b.id, bout=bout), "U")
            for k, u in (("N", 1e3), ("Vz", 1e3), ("My", 1e6), ("Vy", 1e3), ("Mz", 1e6), ("Mt", 1e6)):
                assert x[k] == pytest.approx(e[k][i] * u, abs=1), (b.id, bout, k)


def test_assemblages_proposes_puis_verifies():
    from charpente.structure.assemblages import bilan, proposer, verifier_assemblages
    from charpente.structure.modele import Assemblage

    m, r, P, M = _portique()
    ipe, hea = section("IPE 300"), section("HEA 200")
    m.assemblages = [Assemblage(id="E1", type="encastrement", barre="TR3", bout="i", support="PO1", cotes=proposer("encastrement", ipe, hea)),
                     Assemblage(id="P1", type="pied", barre="PO1", bout="i", cotes=proposer("pied", hea, None)),
                     Assemblage(id="X", type="platine_articulee", barre="TR3", bout="j", support="PO2", cotes=proposer("platine_articulee", ipe, hea))]
    v = verifier_assemblages(m, r, P, M)
    assert v["E1"].taux and v["P1"].taux and not v["E1"].motif and not v["P1"].motif
    assert any(c.code == "moment_inattendu" for c in v["X"].controles) and v["X"].etat in ("Incomplet", "Non satisfait")  # articulé sur le papier, encastré dans le modèle
    assert "PAS VÉRIFIÉS" in " ".join(bilan(v, m)) and "conforme" not in " ".join(bilan(v, m)).lower()
    m.renommer("barre", "PO1", "POT")
    assert m.assemblages[0].support == "POT" and m.assemblages[1].barre == "POT"
    m.supprimer_barre("POT")
    assert [a.id for a in m.assemblages] == ["X"]


@pytest.mark.parametrize("nom", ["IPE 160", "IPE 300", "IPE 600", "HEA 200", "HEB 400"])
@pytest.mark.parametrize("d", [16, 20, 24])
def test_dimensions_proposees_respectent_les_pinces(nom, d):
    from charpente.structure.assemblages import _controler, proposer
    from charpente.structure.modele import Assemblage

    s, sup = section(nom), section("HEB 300")
    for t in ("platine_articulee", "plat_ame", "encastrement", "continuite", "pied"):
        if t == "platine_articulee" and nom == "IPE 160":
            continue
        a = Assemblage(id="A", type=t, barre="B", diametre=d, cotes=proposer(t, s, sup, d))
        cs = _controler(a, s, S235, sup, S235, S235, K, -1e3 if t == "pied" else 0, 5e3, 2e6)
        assert all(c.taux is None or c.taux <= 1 + 1e-9 for c in cs if c.code.startswith("pince_e") or c.code.startswith("pince_p")), (t, [(c.code, c.taux) for c in cs])


# ---------------------------------------------------------------- barre soudée, éclissage


def test_soude_au_contour():
    from charpente.structure.assemblages import proposer

    s, sup = section("IPE 300"), section("HEB 200")
    # traction seule : force par mm = N / longueur des côtés droits (semelles 150 + 2 × (150 - 7,1 - 30), âme 2 × 248,6)
    L = 2 * (150 + 150 - 7.1 - 30) + 2 * 248.6
    cs = ea.soude(s, S235, 4, 0, sup, S235, "ame", K, 100e3, 0, 0)
    c = ctrl(cs, "soudure")
    assert c.valeurs["ΣaL"][0] == pytest.approx(4 * L, abs=1) and c.valeurs["contrainte"][0] == pytest.approx(100e3 / L / 4, rel=1e-3)
    assert c.valeurs["fvw,d"][0] == pytest.approx(207.846, rel=1e-4)
    assert ctrl(cs, "paroi").taux is None  # l'âme du poteau n'est pas programmée : jamais « satisfait »
    # flexion : I des cordons, calculé à la main
    I = 2 * (150 * 150**2 + (150 - 37.1) * (150 - 10.7) ** 2) + 2 * 248.6**3 / 12  # noqa: E741
    c = ctrl(ea.soude(s, S235, 5, 0, sup, S235, "aile", K, 0, 0, 30e6), "soudure")
    assert c.valeurs["contrainte"][0] == pytest.approx(30e6 * 150 / I / 5, rel=1e-3)
    # l'effort tranchant passe par l'âme seule
    c = ctrl(ea.soude(s, S235, 5, 0, sup, S235, "aile", K, 0, 100e3, 0), "soudure")
    assert c.valeurs["contrainte"][0] == pytest.approx(100e3 / (2 * 248.6) / 5, rel=1e-3)
    # deux gorges : chaque cordon compte pour sa gorge
    c = ctrl(ea.soude(s, S235, 6, 4, sup, S235, "aile", K, 100e3, 0, 0), "soudure")
    assert c.valeurs["ΣaL"][0] == pytest.approx(6 * (L - 497.2) + 4 * 497.2, abs=2)
    # semelle du poteau : beff = tw + 2r + 7·tf limité à b (4.10) ; HEB 200 : 9 + 36 + 105 = 150
    cs = ea.soude(s, S235, 6, 0, sup, S235, "aile", K, 0, 50e3, 60e6)
    assert ctrl(cs, "semelle_poteau").valeurs["beff"][0] == pytest.approx(150)
    Ff = 60e6 / (300 - 10.7)
    assert ctrl(cs, "semelle_poteau").taux == pytest.approx(Ff / (150 * 10.7 * 235), rel=1e-3)
    assert ctrl(cs, "panneau").taux == pytest.approx(Ff / (0.9 * 235 * sup.c.Avz / math.sqrt(3)), rel=1e-3)
    assert ctrl(cs, "soudure_semelle").taux == pytest.approx(10.7 * 235 / (math.sqrt(2) * 6 * 360 / (0.8 * 1.25)), rel=1e-3)
    assert ctrl(ea.soude(s, S235, 3, 0, sup, S235, "aile", K, 0, 50e3, 60e6), "soudure_semelle").taux > 1
    # tube : le module élastique d'un cercle de cordon est π·R²
    t = section("CHS 114.3 x 5 H")
    c = ctrl(ea.soude(t, S235, 4, 0, None, None, "aile", K, 0, 0, 5e6), "soudure")
    assert c.valeurs["contrainte"][0] == pytest.approx(5e6 / (math.pi * 57.15**2) / 4, rel=0.02)
    assert proposer("soude", s, sup) == {"af": 6, "aw": 4, "beta": 1}


def test_eclisse_a_la_main():
    s, b = section("IPE 400"), ea.Boulon(20, "8.8")
    g = ea.Eclisse(180, 16, 6, 70, 100, 40, 280, 8, 3, 100, b, S235, 10)
    N, V, M = 50e3, 120e3, 150e6
    cs = ea.eclisse(g, s, S235, K, N, V, M)
    A, As = s.c.A, 180 * 13.5
    Ff = M / 386.5 + N * As / A
    assert ctrl(cs, "semelle_boulons").taux == pytest.approx(Ff / (6 * 94.08e3), rel=1e-3)
    assert ctrl(cs, "semelle_nette").taux == pytest.approx(Ff / (0.9 * (180 - 44) * 16 * 360 / 1.25), rel=1e-3)
    e, H = 45, V_h(V, 45, 100, 3)
    c = ctrl(cs, "ame_boulons")
    assert c.valeurs["e"][0] == e and c.taux == pytest.approx(math.hypot(H + N * (1 - 2 * As / A) / 3, V / 3) / (2 * 94.08e3), rel=1e-3)
    assert ctrl(cs, "ame_flexion").taux == pytest.approx((V * e / (2 * 8 * 280**2 / 6) + N * (1 - 2 * As / A) / (2 * 8 * 280)) / 235, rel=1e-3)
    assert all(x.taux is not None for x in cs)
    # équilibre : les résistances ne dépendent pas du signe, et un effort nul ne sollicite rien
    assert max(x.taux for x in ea.eclisse(g, s, S235, K, 0, 0, 0) if x.valeurs.get("Ed")) == 0
    with pytest.raises(DonneesInvalides):
        ea.eclisse(ea.Eclisse(180, 16, 3, 70, 100, 40, 280, 8, 3, 100, b, S235), s, S235, K, 0, 0, 0)


def V_h(V, e, p, n):
    """Effort horizontal extrême d'une file de n boulons au pas p, sous V excentré de e."""
    z = [(i - (n - 1) / 2) * p for i in range(n)]
    return V * e * z[-1] / sum(x * x for x in z)


def test_nouveaux_types_dans_le_modele():
    from test_verification import M, P

    from charpente.structure.assemblages import proposer, verifier_assemblages
    from charpente.structure.modele import Appui, Assemblage, Barre, CasCharge, ChargeBarre, Combinaison, ModeleStructure, Point
    from charpente.structure.resultats import analyser

    m = ModeleStructure(points=[Point(id="A", x=0, z=0), Point(id="B", x=0, z=4), Point(id="C", x=2, z=4), Point(id="D", x=5, z=4)])
    m.barres = [Barre(id="P", i="A", j="B", profil="HEB200", materiau="S235", nature="Poteau"), Barre(id="T1", i="B", j="C", profil="IPE300", materiau="S235"), Barre(id="T2", i="C", j="D", profil="IPE300", materiau="S235")]
    m.appuis = [Appui(point="A", bloques=["dx", "dy", "dz", "rx", "ry", "rz"]), Appui(point="D", bloques=["dx", "dy", "dz"])]
    m.cas, m.charges_barres = [CasCharge(id="G")], [ChargeBarre(cas="G", barre=b, q1=-10) for b in ("T1", "T2")]
    m.combinaisons = [Combinaison(id="U", facteurs={"G": 1.35}, origine="Test")]
    ipe = section("IPE 300")
    m.assemblages = [Assemblage(id="S", type="soude", barre="T1", bout="i", support="P", cotes=proposer("soude", ipe, None)),
                     Assemblage(id="E", type="eclisse", barre="T1", bout="j", support="T2", diametre=16, cotes=proposer("eclisse", ipe, None, 16)),
                     Assemblage(id="Z", type="eclisse", barre="T2", bout="i", support="P", diametre=16, cotes=proposer("eclisse", ipe, None, 16))]
    v = verifier_assemblages(m, analyser(m, P, M), P, M)
    assert v["S"].etat == "Contrôles satisfaits" and v["E"].etat == "Contrôles satisfaits", (v["S"], v["E"])
    assert v["Z"].etat == "Impossible" and "même profilé" in v["Z"].motif


@pytest.mark.parametrize("nom,d", [("IPE 240", 12), ("IPE 300", 16), ("IPE 600", 24), ("HEA 200", 20), ("HEB 400", 24)])
def test_eclisse_proposee_respecte_les_pinces(nom, d):
    from charpente.structure.assemblages import _controler, proposer
    from charpente.structure.modele import Assemblage

    s = section(nom)
    a = Assemblage(id="A", type="eclisse", barre="B", support="C", diametre=d, cotes=proposer("eclisse", s, None, d))
    cs = _controler(a, s, S235, s, S235, S235, K, 0, 5e3, 2e6)
    assert all(c.taux <= 1 + 1e-9 for c in cs), [(c.code, c.taux) for c in cs if c.taux > 1]
