"""Fondations : notes publiées, solutions exactes calculées à part, refus d'inventer une donnée de sol, liaison avec le modèle."""

import math

import numpy as np
import pytest

from charpente.domaine.erreurs import DonneesInvalides
from charpente.normes import ec7_fondations as e7
from charpente.structure import fondations as fo
from charpente.structure import selection as sel
from charpente.structure.modele import Appui, Barre, CasCharge, ChargePoint, Combinaison, Fondation, ModeleStructure, Point, Sol
from charpente.structure.resultats import analyser


def _c(cs, code):
    return next(c for c in cs if c.code == code)


# ------------------------------------------------------------------ portance : Dlubal, exemple 001910


def test_dlubal_001910_portance():
    """Semelle 2,5 × 2,5 × 1,0 m, V permanent 1000 et poids 156,25, V variable 1000, H variable 190 kN à 4 m au-dessus : e = 0,466 m."""
    V, B1 = 1.35 * 1156.25 + 1.5 * 1000, 2.5 - 2 * 0.4655
    assert V == pytest.approx(3060.94, abs=0.01)
    Nq, Nc, Ng = e7.facteurs_portance(32)
    assert (Nq, Nc, Ng) == (pytest.approx(23.18, abs=0.01), pytest.approx(35.49, abs=0.01), pytest.approx(27.72, abs=0.01))
    R, v = e7.portance_drainee(32, 15, 20, 20, B1, 2.5, V, 285, 0)
    for k, x in (("sq", 1.333), ("sc", 1.348), ("sγ", 0.812), ("m", 1.614), ("iq", 0.858), ("ic", 0.852), ("iγ", 0.781)):
        assert v[k][0] == pytest.approx(x, abs=0.0015), k
    assert R == pytest.approx(1416.83, rel=1e-3)
    assert V / (B1 * 2.5) * 1.4 / R == pytest.approx(0.771, abs=0.002)  # approche 2
    phi = math.degrees(math.atan(math.tan(math.radians(32)) / 1.25))
    assert phi == pytest.approx(26.56, abs=0.01)
    R3, _ = e7.portance_drainee(phi, 12, 20, 20, B1, 2.5, V, 285, 0)
    assert V / (B1 * 2.5) / R3 == pytest.approx(1.117, abs=0.003)  # approche 3 : la semelle ne convient pas


@pytest.mark.parametrize("approche, taux", [("2", 0.771), ("3", 1.117)])
def test_dlubal_001910_semelle_entiere(approche, taux):
    s = e7.Semelle(2.5, 2.5, 1.0, 1.0, 0.4, 0.4, 0.4, 0.4, phix=20, sx=150, phiy=20, sy=150)
    t = e7.Terrain(gamma=20, phi=32, c=15)
    c = e7.Charge("ELU", 1.35 * 1000 + 1500, 285, 0, 0, 285 * 4, 1000)
    x = _c(e7.verifier(s, t, approche, [c], []), "portance")
    assert x.taux == pytest.approx(taux, abs=0.004)
    assert x.valeurs["V"][0] in (pytest.approx(3060.94, abs=0.1), pytest.approx(3006.25, abs=0.1))  # le logiciel étudie aussi le poids à 1,0, plus défavorable ici de 0,3 %


def test_dlubal_001910_approche_1():
    """Même exemple : combinaison 1 (A1, M1, R1), 0,551 ; combinaison 2 (A2, M2, R1), V = 2456,25 kN, H = 247 kN, 0,969. La seconde gouverne."""
    s = e7.Semelle(2.5, 2.5, 1.0, 1.0, 0.4, 0.4, 0.4, 0.4, phix=20, sx=150, phiy=20, sy=150)
    t = e7.Terrain(gamma=20, phi=32, c=15)
    un = e7.Charge("ELU", 1.35 * 1000 + 1500, 285, 0, 0, 285 * 4, 1000)
    deux = e7.Charge("GEO", 1000 + 1300, 247, 0, 0, 247 * 4, 1000)
    x = _c(e7.verifier(s, t, "1", [un], [], geo=[deux]), "portance")
    assert x.taux == pytest.approx(0.969, abs=0.002) and x.valeurs["V"][0] == pytest.approx(2456.25) and x.source == "GEO"
    seul = _c(e7._sol(s, t, e7.APPROCHES["1"], un, 156.25, 0.0), "portance")
    assert seul.taux == pytest.approx(0.551, abs=0.003)
    with pytest.raises(DonneesInvalides, match="jeu C"):
        e7.verifier(s, t, "1", [un], [])


def test_skyciv_semelle_carree():
    """1,2 × 1,2 × 0,4 m, D = 1,5 m, C25/30, φ' = 30°, γ = 16 au-dessus de la base et 7,2 au-dessous."""
    Nq, Nc, Ng = e7.facteurs_portance(30)
    assert (Nq, Nc, Ng) == (pytest.approx(18.40, abs=0.01), pytest.approx(30.14, abs=0.01), pytest.approx(20.09, abs=0.01))
    R, v = e7.portance_drainee(30, 0, 7.2, 16 * 1.5, 1.2, 1.2, 500, 0, 0)
    assert R == pytest.approx(723.2, abs=0.5)
    assert R * 1.44 == pytest.approx(1041.4, abs=0.7)
    assert e7.As_minimale(1.2, 0.346, 25, 500) == pytest.approx(554, abs=1)
    assert e7.vRdc(0.346, 0.0019, 25) * 1.2 * 346 == pytest.approx(169.70, abs=0.05)


def test_non_drainee_annexe_d3_a_la_main():
    R, v = e7.portance_non_drainee(50, 18, 2.0, 2.0, 60)
    assert R == pytest.approx((math.pi + 2) * 50 * 1.2 * 0.5 * (1 + math.sqrt(1 - 60 / 200)) + 18)
    assert e7.portance_non_drainee(50, 18, 2, 2, 201)[0] == 0  # la base glisse avant


# ------------------------------------------------------------------ pressions et béton, contre des solutions exactes


def test_pression_triangulaire_exacte():
    p = e7.Pression(2.0, 1.5, 300, 0, 150)  # e = 0,5 m > B/6 : longueur comprimée 3·(B/2 - e) = 1,5 m
    assert p.maxi == pytest.approx(2 * 300 / (1.5 * 1.5), rel=1e-3)
    assert p.part == pytest.approx(0.75, abs=0.01)
    q = lambda x: 800 / 3 * (x + 0.5) / 1.5  # noqa: E731
    F, M = p.debord("x", 1, 0.2)
    assert F == pytest.approx(1.5 * 0.8 * (q(0.2) + q(1)) / 2, rel=1e-3)
    assert M == pytest.approx(1.5 * (q(0.2) * 0.8**2 / 2 + (q(1) - q(0.2)) * 0.8**2 / 3), rel=1e-3)


def test_pression_deviee_en_equilibre():
    p = e7.Pression(2.0, 3.0, 400, -260, 200)
    assert p.p.sum() * p.dA == pytest.approx(400) and (p.p * p.X).sum() * p.dA == pytest.approx(200) and (p.p * p.Y).sum() * p.dA == pytest.approx(260)
    assert p.part < 1
    with pytest.raises(DonneesInvalides):
        e7.Pression(2.0, 2.0, 100, 0, 101)


def _fibres(N, a, b, faces, fck, fyk):
    """MRd par fibres, sans rien reprendre du module : bloc de béton 0,8x à fcd, 2000 bandes, ε ultime 3,5 ‰."""
    y = (np.arange(4000) + 0.5) / 4000 * a
    fcd, fyd = fck / 1.5, fyk / 1.15
    best, lo, hi = 0.0, 1e-4, 20 * a
    for _ in range(100):
        x = (lo + hi) / 2
        comp = y < 0.8 * x
        Fc = fcd * 1e3 * b * a / 4000 * comp
        F, M = Fc.sum(), (Fc * (a / 2 - y)).sum()
        for As, pos in faces:
            sig = np.clip(0.0035 * (x - pos) / x * 200000, -fyd, fyd) - (fcd if pos < 0.8 * x else 0)
            F, M = F + As * sig / 1e3, M + As * sig / 1e3 * (a / 2 - pos)
        lo, hi = (x, hi) if F < N else (lo, x)
        best = M
    return best


@pytest.mark.parametrize("N", [-200, 0, 150, 600, 1500])
def test_moment_du_fut_contre_un_calcul_par_fibres(N):
    M = e7.moment_fut(N, 0.45, 0.40, 603.2, 0.064, 25, 500)
    assert M == pytest.approx(_fibres(N, 0.45, 0.40, [(603.2, 0.064), (603.2, 0.386)], 25, 500), rel=3e-3)


def test_fut_hors_domaine_sans_resistance():
    assert e7.moment_fut(9000, 0.4, 0.4, 600, 0.06, 25, 500) == 0  # écrasé
    assert e7.moment_fut(-900, 0.4, 0.4, 600, 0.06, 25, 500) == 0  # arraché


def test_flexion_sous_charge_centree_a_la_main():
    """Débord a, pression nette V/A : le poids propre ne fléchit pas la semelle."""
    s = e7.Semelle(2.0, 2.0, 0.5, 1.0, 0.4, 0.4, 0.4, 0.4, phix=14, sx=150, phiy=14, sy=150)
    r = e7.verifier(s, e7.Terrain(gamma=18, phi=30, c=0, delta=30), "2", [e7.Charge("ELU", 800)], [])
    x = _c(r, "flexion_inf_x")
    assert x.valeurs["MEd"][0] == pytest.approx(800 / 4 * 2.0 * 0.8**2 / 2, rel=0.03)  # la terre absente au droit du fût fait l'écart
    assert _c(r, "glissement").etat == "non_applicable" and _c(r, "soulevement").etat == "non_applicable"


def test_tassement_elastique():
    assert e7.coefficient_tassement(1.0) == pytest.approx(1.122, abs=1e-3)  # valeurs publiées du centre d'un rectangle souple
    assert e7.coefficient_tassement(2.0) == pytest.approx(1.532, abs=1e-3)
    assert e7.coefficient_tassement(5.0) == pytest.approx(2.105, abs=1e-3)


# ------------------------------------------------------------------ comportement et refus


BON = dict(phix=12, sx=150, phiy=12, sy=150)


def test_soulevement_glissement_renversement_a_la_main():
    s = e7.Semelle(1.5, 1.5, 0.4, 0.8, 0.4, 0.4, 0.4, 0.4, 0.4, **BON)
    t = e7.Terrain(gamma=18, phi=30, c=0, delta=25)
    W = 25 * (1.5 * 1.5 * 0.4 + 0.4 * 0.4 * 0.4) + 18 * (1.5 * 1.5 - 0.16) * 0.4
    r = e7.verifier(s, t, "2", [e7.Charge("V", -20, 5, 0, 0, 0, 10)], [])
    assert _c(r, "soulevement").taux == pytest.approx(21 / (0.9 * W), rel=1e-6)
    assert _c(r, "glissement").taux == pytest.approx(5 / ((W - 20) * math.tan(math.radians(25)) / 1.1), rel=1e-6)
    assert _c(r, "renversement").taux == pytest.approx(5 * 0.8 / (0.9 * W - 21) / 0.75, rel=1e-6)
    trop = e7.verifier(s, t, "2", [e7.Charge("V", -60)], [])
    assert _c(trop, "soulevement").taux > 1 and _c(trop, "renversement").taux == math.inf


def test_aucune_donnee_de_sol_inventee():
    s = e7.Semelle(1.5, 1.5, 0.4, 0.8, 0.4, 0.4, 0.4, 0.4, **BON)
    r = e7.verifier(s, e7.Terrain(), "2", [e7.Charge("ELU", 200, 10)], [e7.Charge("ELS", 150)])
    for code in ("portance", "glissement", "poids_terre", "tassement"):
        assert _c(r, code).etat == "non_traite", code
    r = e7.verifier(s, e7.Terrain(resistance=300), "2", [e7.Charge("ELU", 200)], [])
    assert _c(r, "portance").taux is not None and _c(r, "poids_terre").etat == "non_traite"
    with pytest.raises(DonneesInvalides, match="[Aa]pproche"):
        e7.verifier(s, e7.Terrain(), "1", [], [])


def test_nappe():
    s = e7.Semelle(2, 2, 0.5, 1.5, 0.4, 0.4, 0.4, 0.4, **BON)
    c = [e7.Charge("ELU", 500)]
    sec = _c(e7.verifier(s, e7.Terrain(gamma=18, phi=30, c=0), "2", c, []), "portance").taux
    sans = _c(e7.verifier(s, e7.Terrain(gamma=18, phi=30, c=0, nappe=0.5), "2", c, []), "portance")
    assert sans.etat == "non_traite"  # poids saturé inconnu
    noye = e7.verifier(s, e7.Terrain(gamma=18, gamma_sat=20, phi=30, c=0, nappe=0.5), "2", c, [])
    assert _c(noye, "portance").taux > 1.3 * sec
    assert _c(noye, "soulevement").taux is not None


def test_excentricite_au_dela_du_tiers_reste_non_verifiee():
    s = e7.Semelle(2, 2, 0.5, 0.5, 0.4, 0.4, 0.4, 0.4, **BON)
    x = _c(e7.verifier(s, e7.Terrain(gamma=18, phi=35, c=0, delta=30), "2", [e7.Charge("ELU", 100, 0, 0, 0, 105)], []), "excentricite")
    assert x.etat == "non_traite" and "tiers" in x.motif


def test_massif_non_arme():
    s = e7.Semelle(1.2, 1.2, 0.9, 1.0, 0.5, 0.5, 0.5, 0.5)
    r = e7.verifier(s, e7.Terrain(gamma=18, phi=30, c=5), "2", [e7.Charge("ELU", 300)], [])
    x = _c(r, "massif_x")
    a, sg = 0.35, x.valeurs["σgd"][0]
    assert sg == pytest.approx(300 / 1.44, rel=0.05)
    fctd = 0.8 * 0.7 * 0.3 * 25 ** (2 / 3) / 1.5
    assert x.taux == pytest.approx(math.sqrt(3 * sg / 1000 / fctd) / (0.85 * 0.9 / a), rel=1e-6)


# ------------------------------------------------------------------ modèle


def _modele(catalogue_profils=None):
    m = ModeleStructure(type_analyse="espace", points=[Point(id="A", x=0, z=0), Point(id="B", x=0, z=4)], barres=[Barre(id="P", i="A", j="B", profil="HEA200", materiau="S235", nature="Poteau", groupe="Poteaux")],
                        appuis=[Appui(point="A", bloques=["dx", "dy", "dz", "rx", "ry", "rz"])], cas=[CasCharge(id="G", poids_propre=True), CasCharge(id="W", nature="Vent")],
                        charges_points=[ChargePoint(cas="G", point="B", fz=-100), ChargePoint(cas="W", point="B", fx=10, fz=30)],
                        combinaisons=[Combinaison(id="ELU1", facteurs={"G": 1.35}, origine="essai"), Combinaison(id="ELU2", facteurs={"G": 1.0, "W": 1.5}, origine="essai"), Combinaison(id="ELS1", type="ELS", facteurs={"G": 1.0, "W": 1.0}, origine="essai")],
                        sols=[Sol(id="S1", gamma=18, phi=30, c=0, delta=30, E=20, nu=0.3, origine="essai")])
    m.fondations = [Fondation(id="F1", points=["A"], sol="S1", Bx=1.0, By=1.0, h=0.4, D=1.0, ax=0.5, ay=0.5, hf=0.6, tassement=25)]
    return m


@pytest.fixture(scope="module")
def catalogue():
    from charpente.sections import bibliotheque as bib

    return {p["cle"]: p["caracteristiques"] for p in bib.lignes()}, {(p.get("cle") or p["designation"].replace(" ", "")): p["caracteristiques"] for p in bib.lignes_aciers()}


def test_reactions_ramenees_a_la_base(catalogue):
    P, M = catalogue
    m = _modele()
    r = analyser(m, P, M)
    c = {x.nom: x for x in fo.charges(m, r, "A", "ELU")}
    x = c["A, ELU2"]
    G = 100 + 4 * 42.3 * 9.81 / 1000
    assert x.V == pytest.approx(G - 45, abs=0.05) and x.Vg == pytest.approx(G, abs=0.05)
    assert x.Hx == pytest.approx(15) and x.My == pytest.approx(60)  # poussée selon +X en tête : elle renverse vers +X
    s = fo.semelle(m.fondations[0], (0.19, 0.2))
    V, Mx, My = e7.a_la_base(s, x, 0.0)
    assert My == pytest.approx(60 + 15 * 1.0) and My / V > 0


def test_proposition_verifiee_et_minimale(catalogue):
    P, M = catalogue
    m = _modele()
    m.options.second_ordre = True  # αcr = 2,96 : au premier ordre, les efforts transmis à la semelle ne sont pas connus et elle est « Incomplet »
    r = analyser(m, P, M)
    g = fo.proposer(m, r, P, m.fondations[0])
    m.fondations = [g]
    v = fo.verifier_fondations(m, r, P, M)["F1"]
    assert v.etat == "Contrôles satisfaits", [(c.code, c.taux, c.motif) for c in v.controles]
    assert v.taux <= 1 and v.beton > 0 and v.acier > 0
    m.fondations = [g.model_copy(update={"Bx": round(g.Bx - 0.1, 2), "By": round(g.By - 0.1, 2)})]
    w = fo.verifier_fondations(m, r, P, M)["F1"]
    assert w.etat != "Contrôles satisfaits"


def test_sol_absent_ou_appui_inconnu(catalogue):
    P, M = catalogue
    m = _modele()
    r = analyser(m, P, M)
    m.fondations[0].sol = "X"
    assert "sol" in fo.verifier_fondations(m, r, P, M)["F1"].motif
    m = _modele()
    m.fondations[0].points = ["B"]
    assert "appui" in fo.verifier_fondations(m, r, P, M)["F1"].motif
    m = _modele()
    m.sols[0].phi = None
    with pytest.raises(DonneesInvalides, match="φ'"):
        fo.proposer(m, r, P, m.fondations[0])


def test_combinaisons_refaites_quand_un_appui_est_fonde(catalogue):
    P, M = catalogue
    m = _modele()
    m.fondations = []
    emp = m.empreinte_analyse()
    m = _modele()
    f, m.fondations = m.fondations, []
    m.combinaisons = sel.generer(m, limite=1000)
    sel.tracer(m, "determinantes", len(m.combinaisons))
    assert not sel.perimee(m)
    m.fondations = f
    assert sel.perimee(m) and m.empreinte_analyse() != emp
    m.fondations[0].Bx = 2.0  # ses dimensions, elles, ne changent pas les efforts
    e = m.empreinte_analyse()
    m.fondations[0].Bx = 2.5
    assert m.empreinte_analyse() == e
    etude = sel.etudier(m, P, M, m.combinaisons)
    assert etude.des_appuis()


def test_suppression_et_renommage_suivent(catalogue):
    m = _modele()
    m.renommer("point", "A", "N1")
    assert m.fondations[0].points == ["N1"]
    m.supprimer_point("N1")
    assert m.fondations == []


def test_plans_de_fondation(catalogue, tmp_path):
    import ezdxf

    from charpente.detail.plans import CONTENU, Options, enregistrer
    from charpente.detail.plans_fondations import _barres, plans_fondations

    m = _modele()
    m.fondations = [m.fondations[0].model_copy(update={"Bx": 1.8, "By": 1.6, **BON, "phixs": 10, "sxs": 200.0, "phiys": 10, "sys": 200.0, "fut_n": 8, "fut_phi": 14, "fut_cadre": 8, "fut_esp": 200.0})]
    r = plans_fondations(m, Options())
    assert [p.numero for p in r] == ["040", "041"] and "fondations" in CONTENU
    assert enregistrer(r, tmp_path)[0].stat().st_size > 2000
    doc = ezdxf.readfile(tmp_path / "041.dxf")
    boites = [e for e in doc.modelspace().query("LWPOLYLINE") if e.closed]
    dims = {(round(max(p[0] for p in e) - min(p[0] for p in e)), round(max(p[1] for p in e) - min(p[1] for p in e))) for e in ([list(b.get_points("xy")) for b in boites])}
    assert (1800, 1600) in dims and (500, 500) in dims and (1800, 1000) in dims  # semelle, fût, coupe avec son fût
    assert np.diff(_barres(1800, 50, 150)).max() <= 150
    assert plans_fondations(_modele().model_copy(update={"fondations": []}), Options()) == []


def test_lancrage_du_pied_suit_la_fondation(catalogue):
    from charpente.structure.modele import Assemblage

    P, M = catalogue
    m = _modele()
    m.assemblages = [Assemblage(id="PI", type="pied", barre="P", cotes={"hp": 350, "bp": 300, "tp": 25, "fck": 20, "gamma_c": 1.5, "kj": 1, "tiges": 4, "entraxe": 270, "pince": 0, "ecart": 150, "a": 5})]
    r = analyser(m, P, M)
    assert any(c.code == "ancrage_beton" for c in fo.verifier_fondations(m, r, P, M)["F1"].controles)
    assert fo.reporter_beton(m) == 1
    c = m.assemblages[0].cotes
    assert (c["cx"], c["cy"], c["hb"], c["fck"]) == (115, 175, 1000, 25) and "hef" not in c
    assert fo.reporter_beton(m) == 0
    assert not any(c.code == "ancrage_beton" for c in fo.verifier_fondations(m, r, P, M)["F1"].controles)


def test_fut_elargi_jusqu_a_justifier_l_ancrage(catalogue):
    """Un fût au plus près de la platine laisse trop peu de béton autour des tiges : il s'élargit, ou le logiciel dit qu'il n'y suffit pas."""
    from charpente.structure.assemblages import verifier_assemblages
    from charpente.structure.modele import Assemblage

    P, M = catalogue
    m = _modele()
    cotes = {"hp": 350, "bp": 300, "tp": 25, "fck": 25, "gamma_c": 1.5, "kj": 1, "tiges": 4, "entraxe": 270, "pince": 0, "ecart": 150, "a": 5, "hef": 400, "dh": 45, "cx": 200, "cy": 200, "hb": 1000, "fissure": 1, "fendage": 1}
    m.assemblages = [Assemblage(id="PI", type="pied", barre="P", cotes=cotes, diametre=20)]
    r = analyser(m, P, M)
    f = m.fondations[0]
    ko = lambda g: [c.code for c in verifier_assemblages(_avec(m, g), r, P, M)["PI"].controles if (c.taux or 0) > 1 and c.code.startswith("ancrage_")]  # noqa: E731

    def _avec(m, g):
        n = m.model_copy(deep=True)
        n.fondations = [g]
        fo.reporter_beton(n)
        return n

    assert ko(f)
    g, alerte = fo.elargir_fut(m, r, P, M, f)
    assert not alerte and g.ax > f.ax and not ko(g)
    assert ko(g.model_copy(update={"ax": round(g.ax - 0.1, 3), "ay": round(g.ay - 0.1, 3)}))  # un cran de moins ne suffit pas
    h, alerte = fo.elargir_fut(m, r, P, M, f, maximum=0.6)
    assert h == f and "armature d'ancrage" in alerte
    assert m.assemblages[0].cotes == cotes  # la recherche ne touche pas au modèle
