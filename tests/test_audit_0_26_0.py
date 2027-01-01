"""Version 0.26.0 : défauts trouvés par des audits séparés sur la 0.25.1. Chaque valeur attendue est calculée ici, sans reprendre la formule du logiciel."""

import math

import numpy as np
import pytest
from test_torsion import PU
from test_verification import M, P, poutre, verifier

from charpente.normes import deversement as dv
from charpente.normes import ec3_barres as ec
from charpente.normes import torsion as to
from charpente.sections import bibliotheque as bib
from charpente.structure.modele import (Appui, Barre, CasCharge, ChargeBarre, ChargePoint, Combinaison, ModeleStructure, OptionsAnalyse, ParametresBarre, Point)
from charpente.structure.resultats import analyser
from charpente.structure.verification import section_du_catalogue, verifier_modele

K, S235, S355 = ec.Coefficients(), ec.Acier("S235", 235.0, 360.0), ec.Acier("S355", 355.0, 510.0)
IPE300 = ec.Section.creer("IPE300", "I", {"h": 300, "b": 150, "tw": 7.1, "tf": 10.7, "r": 15})


def barre(s, a, L, N=0.0, Vy=0.0, Vz=0.0, My=0.0, Mz=0.0, k=K, **p):
    """Efforts en N et N.mm : constante ou fonction de x."""
    x = np.linspace(0, L, 21)
    f = lambda v: np.array([v(t) for t in x]) if callable(v) else np.full(21, float(v))  # noqa: E731
    r = ec.verifier(s, a, k, ec.Parametres(L, p.pop("Lcr_y", L), p.pop("Lcr_z", L), **p), [ec.Efforts("ELU1", x, f(N), f(Vy), f(Vz), np.zeros(21), f(My), f(Mz))])
    return r, {c.code: c for c in r.controles}


# ------------------------------------------------ déversement


def test_plat_flechi_sur_chant():
    """Plat 200 x 10, 3 m, moment uniforme : Mcr = π/L·√(EIz·GIt) = 4,5 kN.m, pour Mpl = 23,5. Jusqu'à la 0.25.1 : « Contrôles satisfaits » à 0,80, sans un mot sur le déversement."""
    s = ec.Section.creer("PL", "PLAT", {"h": 200, "b": 10})
    r, c = barre(s, S235, 3000.0, My=18.8e6)
    mcr = math.pi / 3000 * math.sqrt(210000 * 200 * 10**3 / 12 * 210000 / 2.6 * 200 * 10**3 / 3 * (1 - 0.63 * 10 / 200))
    assert c["deversement"].valeurs["Mcr"][0] == pytest.approx(mcr / 1e6, rel=5e-3) and mcr == pytest.approx(4.5e6, rel=0.02)
    assert c["deversement"].taux > 4 and r.etat == "Non satisfait"
    r, c = barre(s, S235, 3000.0, My=18.8e6, deversement=None)
    assert "deversement" not in c and any("supposé empêché" in t for t in r.reserves)


def test_console_hauteur_de_la_charge_au_bout():
    """Charge posée exactement au bout libre : sa hauteur ne comptait pas. Bon repère : la même charge 1 mm avant le bout."""
    L, t = 3000.0, (210000 * IPE300.c.Iz, 210000 * IPE300.c.Iw, 210000 / 2.6 * IPE300.c.It)
    x = np.linspace(0, L, 31)
    for zg in (150.0, 0.0, -150.0):
        fin = dv.facteur_critique(L, *t, x, -(L - x), np.ones(31), zg, dv.Conditions("encastre", "libre"))
        x2 = np.r_[x[:-1], L - 1.0, L - 1.0, L]
        avant = dv.facteur_critique(L, *t, x2, -np.maximum(L - 1 - x2, 0), np.where(np.arange(33) <= 30, 1.0, 0.0), zg, dv.Conditions("encastre", "libre"))
        assert fin == pytest.approx(avant, rel=3e-3)
    f = [dv.facteur_critique(L, *t, x, -(L - x), np.ones(31), zg, dv.Conditions("encastre", "libre")) for zg in (150.0, 0.0, -150.0)]
    g = [dv.facteur_critique(L, *t, L - x[::-1], -(L - x)[::-1], -np.ones(31), zg, dv.Conditions("libre", "encastre")) for zg in (150.0, 0.0, -150.0)]
    assert f[0] < 0.6 * f[1] < f[1] < f[2] and g == pytest.approx(f, rel=1e-9)


def test_longueur_de_torsion_non_saisie():
    """HEA 200, 8 m, tenu tous les 2 m en travers seulement : la torsion garde 8 m. Ncr,T = (GIt + π²·E·Iw/L²)/i0²."""
    s = ec.Section.creer("HEA200", "I", {"h": 190, "b": 200, "tw": 6.5, "tf": 10, "r": 18})
    r, c = barre(s, S355, 8000.0, N=-1480e3, Lcr_z=2000.0, deversement=None)
    i02 = (s.c.Iy + s.c.Iz) / s.c.A
    ncr = (210000 / 2.6 * s.c.It + math.pi**2 * 210000 * s.c.Iw / 8000**2) / i02
    assert c["flambement_T"].valeurs["Ncr,T"][0] == pytest.approx(ncr / 1e3, rel=1e-6) and c["flambement_T"].taux > 1
    assert any("n'empêche pas la rotation" in t for t in r.reserves)
    assert barre(s, S355, 8000.0, N=-1480e3, Lcr_z=2000.0, Lcr_T=2000.0, deversement=None)[1]["flambement_T"].taux < 1


def test_courbes_laminees_reservees_aux_i():
    u = ec.Section.creer("UPE200", "U", {"h": 200, "b": 80, "tw": 6, "tf": 11, "r": 13})
    a, b = (barre(u, S355, 4000.0, My=20e6, k=ec.Coefficients(courbes_lt=m), ligne_charge=0.0)[1]["deversement"] for m in ("laminee", "generale"))
    assert a.taux == pytest.approx(b.taux) and a.article == "6.3.2.2"


@pytest.mark.parametrize("M, kc", [(lambda x: 1.0, 1.0), (lambda x: 1 - x / 4000, 1 / 1.33), (lambda x: 1 - 2 * x / 4000, 1 / 1.66), (lambda x: x * (4000 - x), 0.94), (lambda x: 4000**2 / 12 - x * (4000 - x) / 2, 0.94)])
def test_facteur_kc_du_tableau_6_6(M, kc):
    """Encastrée aux deux bouts sous charge répartie, le tableau donne 0,90 ; 1/√C1 donnait 0,62, côté non sûr. 0,94 couvre toutes ses lignes non linéaires."""
    x = np.linspace(0, 4000.0, 21)
    assert ec.kc_diagramme(x, np.array([M(t) for t in x])) == pytest.approx(kc, abs=1e-9)


def test_section_plus_raide_selon_z():
    s = ec.Section.creer("PL", "PLAT", {"h": 10, "b": 200})
    r, c = barre(s, S235, 3000.0, Mz=10e6)
    assert c["deversement_z"].taux is None and r.etat == "Incomplet"


# ------------------------------------------------ résistance des sections


def _fibres(s, fy, n, v):
    """Moment plastique d'un I sous N et V : âme à fy·(1 - ρ), cherché par découpage en tranches, sans aucune formule de la norme."""
    d = s.d
    rho = (2 * v - 1) ** 2
    z = (np.arange(40000) + 0.5) / 40000 * d["h"] - d["h"] / 2
    aile = np.abs(z) > d["h"] / 2 - d["tf"]
    conge = np.clip(d["h"] / 2 - d["tf"] - np.abs(z), 0, d["r"])
    dans = ~aile & (np.abs(z) > d["h"] / 2 - d["tf"] - d["r"])
    larg = np.where(aile, d["b"], d["tw"] + np.where(dans, 2 * (d["r"] - np.sqrt(np.maximum(d["r"] ** 2 - (d["r"] - conge) ** 2, 0))), 0))
    f = larg * np.where(aile, fy, fy * (1 - rho)) * d["h"] / 40000
    N = n * s.c.A * fy
    cum = np.cumsum(f)
    k = int(np.searchsorted(cum, (cum[-1] - N) / 2))  # au-dessous : traction ; au-dessus : compression
    return float((f[k:] * z[k:]).sum() - (f[:k] * z[:k]).sum())


@pytest.mark.parametrize("n, v", [(0.3, 0.9), (0.5, 0.8), (0.2, 0.95)])
def test_moment_effort_normal_et_tranchant(n, v):
    """6.2.10 : la résistance à l'effort normal baisse aussi avec le cisaillement. 111 kN.m rendus par la 0.25.1 à (0,3 ; 0,9), 73 par les fibres."""
    M = _fibres(IPE300, 235.0, n, v)
    _, c = barre(IPE300, S235, 1000.0, N=n * IPE300.c.A * 235, Vz=v * IPE300.c.Avz * 235 / math.sqrt(3), My=M, deversement=None)
    assert c["interaction"].taux == pytest.approx(1.0, abs=0.08)


def test_effort_normal_et_tranchant_sans_moment():
    """N = 0,95 Npl et V = 0,95 Vpl : rien ne dépassait 0,95."""
    _, c = barre(IPE300, S235, 1000.0, N=0.95 * IPE300.c.A * 235, Vz=0.95 * IPE300.c.Avz * 235 / math.sqrt(3), deversement=None)
    assert c["interaction"].taux > 1.5


def test_semelles_inegales_et_tranchant():
    """(6.30) est réservée aux semelles égales."""
    s = ec.Section.creer("PRS", "PRS", {"h": 400, "b": 250, "tw": 12, "tf": 16, "b2": 150, "tf2": 12})
    V = 0.9 * s.c.Avz * 235 / math.sqrt(3)
    _, c = barre(s, S235, 1000.0, Vz=V, My=50e6, deversement=None)
    f = c["flexion_y"]
    W = s.c.Wply if f.valeurs["classe"][0] <= 2 else s.c.Wely
    assert f.valeurs["My,V,Rd"][0] == pytest.approx(W * 235 * (1 - 0.8**2) / 1e6, rel=1e-6)


# ------------------------------------------------ cornières fléchies


def _corniere(h, b, t, r=10.0):
    return ec.Section.creer("L", "L", {"h": float(h), "b": float(b), "t": float(t), "r": r})


def test_corniere_contrainte_et_cisaillement():
    """Von Mises au point le plus sollicité : la contrainte normale et le cisaillement étaient vérifiés à part, tous deux à 0,95."""
    s = _corniere(100, 100, 10)
    _, c = barre(s, S235, 500.0, Vz=80e3, My=3e6, deversement=None)
    p = to.parois("L", s.d)
    D = s.c.Iy * s.c.Iz - s.c.Iyz**2
    sig = -3e6 * (s.c.Iz * p.z - s.c.Iyz * p.y) / D
    assert abs(sig).max() / 235 < c["elastique"].taux < math.hypot(abs(sig).max(), math.sqrt(3) * 80e3 / (100 * 10) * 1.5) / 235


@pytest.mark.parametrize("h, b, t", [(100, 100, 10), (150, 75, 10)])
def test_corniere_deversement(h, b, t):
    """Mcr contre un calcul séparé : barre sans gauchissement, moment uniforme, charge à une largeur d'aile au-dessus, comptée pour moitié."""
    s, L = _corniere(h, b, t), 6000.0
    r, c = barre(s, S355, L, My=2e6)
    d = c["deversement"]
    mu = d.valeurs["Mcr"][0] * 1e6
    libre = math.pi / L * math.sqrt(210000 * s.c.Iv * 210000 / 2.6 * s.c.It)
    assert 0.5 * libre < mu < libre and d.taux > c["elastique"].taux
    assert "deversement" not in barre(s, S355, L, My=2e6, deversement=None)[1]


def test_corniere_de_classe_4_flechie():
    """L 100 x 100 x 6 S355 : ailes de 100/6 = 16,7 > 15·ε. La contrainte se prend sur des ailes réduites, jamais sur la section entière."""
    s = _corniere(100, 100, 6)
    _, c = barre(s, S355, 2000.0, My=1e6, deversement=None)
    entiere = float(ec._Barre(s, S355, K, ec.Parametres(2000, 2000, 2000))._contraintes_corniere(0, 0, 0, 1e6, 0, 3)[0][0])
    h, b = ec.largeurs_efficaces(s, S355)
    assert h == b < 100 and c["elastique"].valeurs["σx,Ed"][0] > 1.05 * entiere


# ------------------------------------------------ tubes et maturité


def test_fabrication_des_tubes():
    """CHS 139,7 x 5 : courbe a s'il est fini à chaud, c s'il est formé à froid ou si rien ne le dit."""
    cat = {x["cle"]: x["caracteristiques"] for x in bib.lignes(["Tubes ronds laminés à chaud"])}
    nom = next(k for k in cat if k.startswith("CHS139.7X5"))
    froid = {**cat[nom], "fabrication": {"valeur": "forme_a_froid", "unite": "-"}}
    f = [section_du_catalogue(n, c).fabrication for n, c in ((nom, cat[nom]), ("MON TUBE", cat[nom]), ("MON TUBE", froid), ("MON TUBE", {**cat[nom], "fabrication": {"valeur": "lamine", "unite": "-"}}))]
    assert f == ["lamine", "", "forme_a_froid", "lamine"]
    t = [barre(section_du_catalogue("MON TUBE", c), S355, 3600.0, N=-500e3) for c in (cat[nom], {**cat[nom], "fabrication": {"valeur": "lamine", "unite": "-"}})]
    assert t[0][1]["flambement_y"].taux > 1.1 * t[1][1]["flambement_y"].taux and any("non précisée" in x for x in t[0][0].reserves)


def test_maturite_selon_la_section():
    """« Validé sur cas de référence » couvre les I, H et tubes, pas un U."""
    m = poutre("IPE300", deversement="empeche", fleche_z=250, origine_fleche="Exigence")
    u = poutre("UPN200", 3.0, -4.0, deversement="empeche", ligne_charge="tenue", origine_ligne="Bac vissé", fleche_z=250, origine_fleche="Exigence")
    a, b = verifier(m)["P1"], verifier_modele(u, analyser(u, PU, M), PU, M)["P1"]
    assert a.etat == b.etat == "Contrôles satisfaits" and str(a.qualification.statut) == "Validé sur cas de référence" and str(b.qualification.statut) == "Implémenté, non validé"


# ------------------------------------------------ pièces saisies en plusieurs barres


FX = ["dx", "dy", "dz", "rx", "ry", "rz"]
HEA = P | {x["cle"]: x["caracteristiques"] for x in bib.lignes(["HEA"])}


def _structure(points, barres, appuis, noeuds=(), charges=(), second=False, **v):
    m = ModeleStructure(type_analyse="espace", points=[Point(id=i, x=c[0], y=c[1], z=c[2]) for i, c in points.items()], barres=[Barre(id=b[0], i=b[1], j=b[2], profil=b[3], materiau="S235", **(b[4] if len(b) > 4 else {})) for b in barres],
                        appuis=[Appui(point=p, bloques=b) for p, b in appuis.items()], cas=[CasCharge(id="G")], charges_points=[ChargePoint(cas="G", **c) for c in noeuds], charges_barres=[ChargeBarre(cas="G", barre=b, q1=q) for b, q in charges],
                        combinaisons=[Combinaison(id="U", facteurs={"G": 1.0}, origine="Essai"), Combinaison(id="S", type="ELS", facteurs={"G": 1.0}, origine="Essai")], options=OptionsAnalyse(second_ordre=second))
    m.verifications = [ParametresBarre(barre=b[0], **v) for b in barres] if v else []
    return m


def _verif(m):
    return verifier_modele(m, analyser(m, HEA, M), HEA, M)


@pytest.mark.parametrize("second", [False, True])
def test_poteau_en_deux_morceaux(second):
    """HEA 200, 8 m, 420 kN, articulé aux deux bouts. Saisi en deux barres, il flambait sur 4 m : 0,53 au lieu de 1,30."""
    tete, pied = ["dx", "dy", "rz"], ["dx", "dy", "dz"]
    un = _verif(_structure({"A": (0, 0, 0), "B": (0, 0, 8)}, [("P", "A", "B", "HEA200")], {"A": pied, "B": tete}, [dict(point="B", fz=-420)], second=second))["P"]
    for sens in (("M", "B"), ("B", "M")):  # second morceau saisi dans un sens, puis dans l'autre
        d = _verif(_structure({"A": (0, 0, 0), "M": (0, 0, 4), "B": (0, 0, 8)}, [("P1", "A", "M", "HEA200"), ("P2", *sens, "HEA200")], {"A": pied, "B": tete}, [dict(point="B", fz=-420)], second=second))
        for x in d.values():
            assert x.taux == pytest.approx(un.taux, rel=5e-3) and x.taux > 1.2 and x.etat == "Non satisfait" and any("rien ne tient les nœuds intermédiaires" in t for t in x.reserves)


def test_poutre_en_quatre_morceaux():
    """IPE 300, 8 m, chargée : déversement et flèche sur la portée entière, comme saisie d'un seul tenant."""
    f = ["dx", "dy", "dz", "rx"]
    un = _verif(_structure({"A": (0, 0, 0), "E": (8, 0, 0)}, [("P", "A", "E", "IPE300")], {"A": f, "E": f[1:]}, charges=[("P", -5.0)], fleche_z=250, origine_fleche="Essai"))["P"]
    pts = {n: (2.0 * i, 0, 0) for i, n in enumerate("ABCDE")}
    q = _verif(_structure(pts, [(a + b, a, b, "IPE300") for a, b in zip("ABCD", "BCDE", strict=True)], {"A": f, "E": f[1:]}, charges=[(a + b, -5.0) for a, b in zip("ABCD", "BCDE", strict=True)], fleche_z=250, origine_fleche="Essai"))
    a = {c.code: c for c in un.controles}
    for x in q.values():
        c = {z.code: z for z in x.controles}
        assert c["deversement"].taux == pytest.approx(a["deversement"].taux, rel=5e-3) and c["fleche_z"].taux == pytest.approx(a["fleche_z"].taux, rel=5e-3)


def test_noeud_tenu_par_une_autre_barre():
    """Un nœud tenu en travers par une poutre arrête la pièce dans cette direction, pas dans l'autre. Une console ne tient rien."""
    pied, tete = ["dx", "dy", "dz"], ["dx", "dy", "rz"]
    from charpente.structure.pieces_continues import Pieces

    def longueurs(reste, appuis, dernier="C"):
        pts = {"A": (0, 0, 0), "M": (0, 0, 4), "B": (0, 0, 8), "C": (0, 5, 4), "D": (5, 0, 4)}
        m = _structure({k: pts[k] for k in ("A", "M", "B", dernier)}, [("P1", "A", "M", "HEA200"), ("P2", "M", "B", "HEA200"), *reste], {"A": pied, "B": tete, **appuis}, [dict(point="B", fz=-100)])
        r = analyser(m, HEA, M)
        p = Pieces(m, r, HEA).chercher(m.barre("P1"))
        return p.y.L, p.z.L

    # l'axe z local d'un poteau est selon -X, l'axe y selon Y ; l'IPE 100 est bien moins raide que le poteau
    assert longueurs([("T", "M", "C", "IPE100")], {"C": ["dx", "dy", "dz"]}) == pytest.approx((8, 4))
    assert longueurs([("T", "M", "D", "IPE100")], {"D": ["dx", "dy", "dz"]}, "D") == pytest.approx((4, 8))
    assert longueurs([("T", "M", "C", "IPE100")], {}) == pytest.approx((8, 8))


def test_console_reconnue():
    """HEA 200, 5 m, encastré au pied, libre en tête, 250 kN : Lcr = 2·L. La barre était vérifiée comme si sa tête était tenue."""
    x = _verif(_structure({"A": (0, 0, 0), "B": (0, 0, 5)}, [("P", "A", "B", "HEA200")], {"A": FX}, [dict(point="B", fz=-250)]))["P"]
    c = {z.code: z for z in x.controles}
    assert c["flambement_z"].valeurs["Ncr,z"][0] == pytest.approx(math.pi**2 * 210000 * HEA["HEA200"]["Iz"]["valeur"] * 1e4 / 10000**2 / 1e3, rel=5e-3)
    assert any("console de 5,00 m" in t for t in x.reserves)
    h = _verif(_structure({"A": (0, 0, 0), "B": (3, 0, 0)}, [("P", "A", "B", "IPE300")], {"A": FX}, [dict(point="B", fz=-40)]))["P"]
    d = {z.code: z for z in h.controles}["deversement"].valeurs["Mcr"][0]
    i = IPE300.c
    xs = np.linspace(0, 3000, 31)
    att = dv.facteur_critique(3000.0, 210000 * i.Iz, 210000 * i.Iw, 210000 / 2.6 * i.It, xs, -(3000 - xs), np.ones(31), 150.0, dv.Conditions("encastre_gauchi", "libre")) * 3000 / 1e6
    assert d == pytest.approx(att, rel=0.01) and d < 0.9 * dv.facteur_critique(3000.0, 210000 * i.Iz, 210000 * i.Iw, 210000 / 2.6 * i.It, xs, -(3000 - xs), np.ones(31), 150.0, dv.Conditions("encastre", "libre")) * 3000 / 1e6


def test_longueur_saisie_respectee():
    x = _verif(_structure({"A": (0, 0, 0), "M": (0, 0, 4), "B": (0, 0, 8)}, [("P1", "A", "M", "HEA200"), ("P2", "M", "B", "HEA200")], {"A": ["dx", "dy", "dz"], "B": ["dx", "dy", "rz"]}, [dict(point="B", fz=-420)], Lcr_y=4, Lcr_z=4, Lcr_T=4))["P1"]
    assert x.taux < 0.6 and not any("rien ne tient" in t for t in x.reserves)
