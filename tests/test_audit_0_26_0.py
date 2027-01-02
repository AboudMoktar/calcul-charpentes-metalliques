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


# ------------------------------------------------ neige et vent


def _halle(pas, Ly=6.0, larg=12.0, he=5.0, pente=0.1):
    """Un pas de panne par travée."""
    m = ModeleStructure(type_analyse="espace", cas=[CasCharge(id="G")])
    for k in range(len(pas) + 1):
        for i, x, z in (("A", 0, 0), ("B", 0, he), ("F", larg / 2, he + pente * larg / 2), ("C", larg, he), ("D", larg, 0)):
            m.points.append(Point(id=f"{i}{k}", x=x, y=k * Ly, z=z))
        for a, b, nat in (("A", "B", "Poteau"), ("B", "F", "Arbalétrier"), ("F", "C", "Arbalétrier"), ("D", "C", "Poteau")):
            m.barres.append(Barre(id=f"{a}{b}{k}", i=f"{a}{k}", j=f"{b}{k}", profil="IPE300", materiau="S235", nature=nat))
    for t, p in enumerate(pas):
        for r in range(round(larg / p) + 1):
            x, ids = r * p, []
            z = he + pente * min(x, larg - x)
            for y in (t * Ly, (t + 1) * Ly):
                e = next((q.id for q in m.points if abs(q.x - x) + abs(q.y - y) + abs(q.z - z) < 1e-6), None) or f"N{len(m.points)}"
                if all(q.id != e for q in m.points):
                    m.points.append(Point(id=e, x=x, y=y, z=z))
                ids.append(e)
            m.barres.append(Barre(id=f"PA{t}_{r}", i=ids[0], j=ids[1], profil="IPE140", materiau="S235", nature="Panne"))
    return m


def test_pannes_irregulieres_gardent_toute_la_charge():
    """Pannes tous les 1,5 m en rive, 3 m ailleurs : 115 kN de neige au lieu de 172,8, et rien ne le disait."""
    from charpente.structure import climat

    regl = lambda p: climat.Reglages(vb=26, sk=1.0, porteurs=p, origine="Essai")  # noqa: E731
    a, b = (climat.generer(_halle(p), regl("pannes")) for p in ([1.5, 3, 3], [3, 3, 3]))
    for c in a.cas:
        assert climat.resultante(a.modele, c.id) == pytest.approx(climat.resultante(b.modele, c.id), abs=2e-3), c.nom
    assert climat.resultante(a.modele, "N1")[2] == pytest.approx(-0.8 * 12 * 18)
    q = {c.barre: c.q1 for c in a.modele.charges_barres if c.cas == "N1"}
    assert q["PA1_1"] == pytest.approx(-2.4) and q["PA0_2"] == pytest.approx(-1.2)
    m = _halle([3, 3, 3])
    m.barres = [x for x in m.barres if not x.id.startswith("PA1_")]  # aucune panne dans la travée du milieu
    with pytest.raises(ec.DonneesInvalides, match="une partie de la neige et du vent serait perdue"):
        climat.generer(m, regl("pannes"))


def test_tremie_en_toiture_et_orographie():
    """Une trémie de 4 m² ôtait 24 % du soulèvement, 66 % sur une solive d'une autre travée. L'orographie n'était ni demandée, ni signalée."""
    from test_etages import _simple

    from charpente.structure import climat, etages

    def cas(tremies=(), c0=1.0):
        m, compte = etages.generer(ModeleStructure(), _simple(travees_x=[6, 6], travees_y=[5, 5, 5], vb=26, sk=0, origine_climat="Essai", tremies=list(tremies), c0=c0))
        return m, {c.id: climat.resultante(m, c.id) for c in m.cas if c.nature == "Vent"}, compte

    _, sans, notes = cas()
    _, avec, _ = cas([etages.Tremie([2], 1, 1, 1.5, 3.5, 1.0, 3.0)])
    assert all(avec[i] == pytest.approx(v, abs=2e-2) for i, v in sans.items())
    _, crete, _ = cas(c0=1.15)
    assert crete["V1"][2] / sans["V1"][2] == pytest.approx(1.23, abs=0.02)  # qp = (1 + 7·Iv)·½ρ·vm², vm × 1,15 et Iv / 1,15
    assert any("Orographie" in n for n in notes.notes)


def test_poteau_de_facade_hors_portique_signale():
    from charpente.structure import climat

    m = _halle([3, 3])
    m.points += [Point(id="X0", x=0, y=3, z=0), Point(id="X1", x=0, y=3, z=5)]
    m.barres.append(Barre(id="POT", i="X0", j="X1", profil="IPE140", materiau="S235", nature="Poteau"))
    r = climat.generer(m, climat.Reglages(vb=26, origine="Essai"))
    assert any("NON CHARGÉS : POT" in n for n in r.notes)


# ------------------------------------------------ combinaisons


def _cas(*cs, groupes=(), **k):
    return ModeleStructure(cas=[CasCharge(id="G", nature="Permanente"), *(CasCharge(**c) for c in cs)], groupes_charges=list(groupes), **k)


PSI_PONT = "Ponts roulants"


def test_ponts_de_deux_nefs_ensemble():
    """192,6 kN au lieu de 306,9 dans le poteau commun : les ponts de deux nefs passaient pour deux positions d'un seul."""
    from test_conception import ouvrage

    from charpente.conception import charges
    from charpente.conception.programme import PontRoulant
    from charpente.structure import combinaisons as cb

    k = dict(niveau_rail=6, galet_max=60, galet_min=15, transversal=6, origine="Essai")
    m, _ = charges.charger(ouvrage("deux nefs", nefs=[20, 20], hauteur=8, vb=0, sk=0, ponts=[PontRoulant(nef=1, **k), PontRoulant(nef=2, **k)]))
    un, deux = ({c.id for c in m.cas if c.groupe == f"Ponts de la nef {n}"} for n in (1, 2))
    combis = cb.generer(m)
    assert un and deux and any(un & set(c.facteurs) and deux & set(c.facteurs) for c in combis if c.type == "ELU")
    assert all(len(un & set(c.facteurs)) <= 1 and len(deux & set(c.facteurs)) <= 1 for c in combis)
    b = next(c for c in combis if c.type == "ELU" and un & set(c.facteurs) and deux & set(c.facteurs))
    assert {b.facteurs[i] for i in (un | deux) & set(b.facteurs)} == {1.35}  # γQ = 1,35 et ψ0 = 1 (EN 1991-3, annexe A)


def _psi2(cat):
    from charpente.structure.combinaisons import Reglages

    return Reglages().psi[cat][2]


def test_seisme_reprend_chaque_position_et_chaque_voie():
    from charpente.structure import combinaisons as cb
    from charpente.structure.modele import GroupeCharges

    pont = lambda i, g: dict(id=i, nature="Exploitation", categorie=cb.PONT, groupe=g)  # noqa: E731
    m = _cas(pont("A1", "A"), pont("A2", "A"), pont("B1", "B"), pont("B2", "B"), dict(id="SX", nature="Accidentelle", categorie=cb.SEISME), dict(id="SY", nature="Accidentelle", categorie=cb.SEISME),
             groupes=[GroupeCharges(nom=g, mode="un_seul", distincte=True) for g in "AB"])
    sis = [set(c.facteurs) - {"G", "SX", "SY"} for c in cb.generer(m) if c.id.startswith("SIS")]
    assert {frozenset(s) for s in sis} == {frozenset(x) for x in (("A1", "B1"), ("A1", "B2"), ("A2", "B1"), ("A2", "B2"))} and len(sis) == 4 * 8


def test_seisme_cuve_en_service_ou_en_epreuve():
    """Les deux entraient ensemble, à 0,8 chacune. Et un cas lié (poussée du contenu) était omis."""
    from charpente.structure import combinaisons as cb
    from charpente.structure import seisme
    from charpente.structure.modele import GroupeCharges

    st = next(k for k in cb.Reglages().psi if k.startswith("E"))
    m = _cas(dict(id="Q", nature="Exploitation", categorie=st, groupe="Cuve"), dict(id="E", nature="Exploitation", categorie=st, groupe="Cuve"), dict(id="H", nature="Exploitation", categorie=st, avec="Q"),
             dict(id="SX", nature="Accidentelle", categorie=cb.SEISME), dict(id="SY", nature="Accidentelle", categorie=cb.SEISME), groupes=[GroupeCharges(nom="Cuve", mode="un_seul")])
    m.points = [Point(id="P", x=0)]
    m.charges_points = [ChargePoint(cas="Q", point="P", fz=-150), ChargePoint(cas="E", point="P", fz=-180)]
    sis = {frozenset(set(c.facteurs) - {"G", "SX", "SY"}) for c in cb.generer(m) if c.id.startswith("SIS")}
    assert sis == {frozenset("QH"), frozenset("E")}
    p = seisme.participations(m)
    assert "Q" not in p and p["E"] == pytest.approx(_psi2(st))  # une seule masse : la plus lourde


def test_masse_d_un_pont_comptee_une_fois():
    """Huit positions donnaient huit ponts : 172 t au lieu de 76."""
    from charpente.structure import combinaisons as cb
    from charpente.structure import seisme

    m = _cas(*(dict(id=f"P{k}", nature="Exploitation", categorie=cb.PONT) for k in range(8)))
    assert sum(v for k, v in seisme.participations(m).items() if k != "G") == pytest.approx(_psi2(cb.PONT))


def test_cas_lies_en_chaine():
    from charpente.structure import combinaisons as cb

    c = next(k for k in cb.Reglages().psi if k.startswith("E"))
    m = _cas(dict(id="P", nature="Exploitation", categorie=c), dict(id="F", nature="Exploitation", categorie=c, avec="P"), dict(id="K", nature="Exploitation", categorie=c, avec="F"))
    f = [set(x.facteurs) for x in cb.generer(m)]
    assert any({"P", "F", "K"} <= x for x in f) and not any("K" in x and "F" not in x or "F" in x and "P" not in x for x in f)
    m.cas[1].avec = "K"
    with pytest.raises(ec.DonneesInvalides):
        cb.generer(m)


def test_deux_vents_de_nature_autre_ne_se_cumulent_pas():
    from charpente.structure import combinaisons as cb

    m = _cas(dict(id="W1", nature="Autre", categorie="Vent"), dict(id="W2", nature="Autre", categorie="Vent"), dict(id="W3", nature="Vent"))
    assert all(len({"W1", "W2", "W3"} & set(c.facteurs)) <= 1 for c in cb.generer(m))


def test_6_10a_avec_g_favorable():
    """Bureaux (ψ0 = 0,7) contre stockage (ψ0 = 1) : l'effet le plus fort vient de (6.10a) avec G à son coefficient favorable. Énumération écrite à part."""
    from charpente.structure import combinaisons as cb
    from charpente.structure.modele import GroupeCharges

    cats = [next(k for k in cb.Reglages().psi if k.startswith(x)) for x in ("B", "E")]
    m = _cas(dict(id="A", nature="Exploitation", categorie=cats[0], groupe="a"), dict(id="S", nature="Exploitation", categorie=cats[1], groupe="s"), groupes=[GroupeCharges(nom="a", distincte=True), GroupeCharges(nom="s", distincte=True)])
    r = cb.Reglages(expression="6.10ab")
    effets = [c.facteurs for c in cb.generer(m, r) if c.type == "ELU"]
    voulue = lambda fs: any(f.get("G") == pytest.approx(r.gamma_g_inf) and f.get("A") == pytest.approx(1.5 * 0.7) and f.get("S") == pytest.approx(1.5 * 1.0) for f in fs)  # noqa: E731
    assert voulue(effets)
    m = _cas(*(dict(id=i, nature="Exploitation", categorie=c) for i, c in zip("AS", cats, strict=True)))  # sans groupe : une seule action, et (6.10b) ne la donne jamais
    assert voulue(c.facteurs for c in cb.generer(m, r) if c.type == "ELU")


def test_equilibre_avec_les_ponts_de_deux_voies():
    from charpente.structure import combinaisons as cb
    from charpente.structure import equilibre
    from charpente.structure.modele import GroupeCharges

    pts = [Point(id=f"{a}{z}", x=x, y=y, z=z * 5) for a, x, y in (("A", 0, 0), ("B", 6, 0), ("C", 6, 6), ("D", 0, 6)) for z in (0, 1)] + [Point(id="P", x=-3, y=0, z=5), Point(id="Q", x=-3, y=6, z=5)]
    m = ModeleStructure(type_analyse="espace", points=pts, barres=[Barre(id=a, i=a + "0", j=a + "1", profil="IPE300", materiau="S235") for a in "ABCD"] + [Barre(id="c1", i="A1", j="P", profil="IPE300", materiau="S235"), Barre(id="c2", i="D1", j="Q", profil="IPE300", materiau="S235")],
                        appuis=[Appui(point=a + "0", bloques=["dx", "dy", "dz"]) for a in "ABCD"], cas=[CasCharge(id="G"), *(CasCharge(id=i, nature="Exploitation", categorie=cb.PONT, groupe=i[0]) for i in ("1a", "1b", "2a"))],
                        groupes_charges=[GroupeCharges(nom=g, mode="un_seul", distincte=True) for g in "12"],
                        charges_points=[ChargePoint(cas="1a", point="P", fz=-50), ChargePoint(cas="1b", point="P", fz=-30), ChargePoint(cas="2a", point="Q", fz=-50)])
    e = equilibre.controler(m, {b.id: 0.5 for b in m.barres})
    pire = max(e.aretes, key=lambda a: a.renversant)
    assert "1a" in pire.detail and "2a" in pire.detail and "1b" not in pire.detail


# ------------------------------------------------ réductions αA et αn


def test_etages_trop_proches_reunis(monkeypatch):
    """5 cm d'écart entre les planchers des deux côtés d'un poteau doublaient le nombre d'étages. Deux planchers à moins de 2 m l'un de l'autre sont les deux parts d'un même étage : leurs charges s'ajoutent, leur nombre n'augmente pas."""
    from test_reductions import immeuble

    from charpente.structure import reductions

    assert 0.5 < reductions.ETAGE_MIN <= 2.2
    m, r = immeuble(5)
    un = reductions._etages(m, r, "P10", ["Q"])
    monkeypatch.setattr(reductions, "ETAGE_MIN", 4.5)  # les étages de 3 m se réunissent alors deux par deux
    deux = reductions._etages(m, r, "P10", ["Q"])
    assert len(un) == 5 and len(deux) == 3 and sum(deux) == pytest.approx(sum(un))


def test_reduction_selon_les_charges_presentes():
    """Un cas par étage : la combinaison où deux étages seulement sont chargés n'a pas droit à αn, et celle où trois le sont n'a pas celui de cinq."""
    from test_reductions import immeuble

    from charpente.structure import reductions
    from charpente.structure.combinaisons import generer
    from charpente.structure.modele import GroupeCharges

    m, _ = immeuble(5)
    m.cas = [c for c in m.cas if c.id != "Q"] + [CasCharge(id=f"Q{k}", nature="Exploitation", categorie="B : bureaux", groupe="Étages") for k in range(1, 6)]
    m.groupes_charges = [GroupeCharges(nom="Étages", mode="independants")]
    for k, f in enumerate(m.surfaces, 1):
        f.charges[1].cas = f"Q{k}"
    m.combinaisons = generer(m)
    r = analyser(m, P | {"HEB300": next(x["caracteristiques"] for x in bib.lignes(["HEB"]) if x["cle"] == "HEB300")}, M)
    x = reductions.etudier(m, r, "P10", "alpha_n")
    assert x.alpha == pytest.approx(0.82)
    v = reductions.vue(m, r, x)
    vus = set()
    for i, c in r.combinaisons.items():
        if c["type"] == "ELU":
            pris = [k for k, f in c["facteurs"].items() if k.startswith("Q") and f == 1.5]
            for k in pris:
                vus.add((len(pris), round(v.combinaisons[i]["facteurs"][k] / 1.5, 6)))
    assert vus == {(1, 1.0), (2, 1.0), (3, 0.9), (4, 0.85), (5, 0.82)}


def test_refus_sans_laisser_de_trace():
    """La réponse pour une poutre ne dépend pas des barres étudiées avant elle : l'étude refusée d'une solive laissait une aire vide derrière elle."""
    from test_reductions import immeuble

    from charpente.structure import reductions

    m, r = immeuble(3)
    c = reductions._chemin(m, r, ["Q"])
    c._charges = lambda barre: (_ for _ in ()).throw(reductions._Indetermine("essai"))
    with pytest.raises(reductions._Indetermine):
        c.charges("S1")
    assert c._en_cours == [] and "S1" not in c._faits


# ------------------------------------------------ profil retourné, semelles inégales


def test_semelle_superieure_est_celle_du_haut():
    """Poutre tournée de 180° : la charge posée « sur la semelle supérieure » était comptée sous la barre. Mcr 88,7 au lieu de 58,0 kN.m."""
    f = ["dx", "dy", "dz", "rx"]
    t = []
    for angle, charge in ((0, "haut"), (180, "haut"), (0, "bas"), (180, "bas")):
        m = _structure({"A": (0, 0, 0), "B": (8, 0, 0)}, [("P", "A", "B", "IPE300", {"angle": angle})], {"A": f, "B": f[1:]}, charges=[("P", -6.0)], charge=charge, maintiens=[])
        t.append({z.code: z for z in _verif(m)["P"].controles}["deversement"].valeurs["Mcr"][0])
    assert t[0] == pytest.approx(t[1], rel=1e-6) and t[2] == pytest.approx(t[3], rel=1e-6) and t[0] < 0.8 * t[2]


def test_courbe_de_deversement_des_semelles_inegales():
    a, b = (ec.courbe_lt(ec.Section.creer("x", "PRS", {"h": 300, "b": x, "tf": 12, "tw": 8, "b2": y, "tf2": 12}), "generale") for x, y in ((200, 100), (100, 200)))
    assert a == b == "d"


def test_pont_perime_quand_la_structure_change():
    """Des poutres de roulement rendues continues après la génération : 27 % de l'effort tranchant manquait, sans message."""
    from test_ponts import P as PP
    from test_ponts import avec_pont, halle

    from charpente.structure import equipements as eq

    m = halle(2)
    avec_pont(m)
    eq.generer(m, "PR1", PP, M)
    e = m.equipements[0]
    assert not eq.perime(m, e) and not any("profilés" in t for _, t in eq.constats(m))
    vieux = [list(b.relache_i) for b in m.barres]
    b = next(b for b in m.barres if b.relache_i)
    b.relache_i = []
    assert eq.perime(m, e)
    for b, v in zip(m.barres, vieux, strict=True):
        b.relache_i = v
    m.barres[0].profil = "HEB240" if m.barres[0].profil != "HEB240" else "HEB300"
    assert not eq.perime(m, e) and any("profilés ou les charges permanentes ont changé" in t for _, t in eq.constats(m))


# ------------------------------------------------ assemblages et fondations


from charpente.normes import ec3_assemblages as ea  # noqa: E402


def _platine_about(s, tr=0.0):
    h = s.d["h"]
    return ea.PlatineEncastrement(200.0, h + 105.0, 20.0, 90.0, [45.0, 135.0, 90.0 + h - 50.0], 110.0, ea.Boulon(20, "8.8"), 7.0, 4.0, S235, tr > 0, tr)


def test_raidisseur_du_cote_dessine_seulement():
    """Le raidisseur fait face à la semelle inférieure. Sous un moment inversé, il était compté en face de la semelle supérieure, où il n'y en a pas : 0,93 au lieu de 1,18."""
    ipe, hea = ec.Section.creer("p", "I", {"h": 450, "b": 190, "tw": 9.4, "tf": 14.6, "r": 21}), ec.Section.creer("c", "I", {"h": 250, "b": 300, "tw": 6.5, "tf": 16, "r": 18})
    po = ea.Poteau(hea, S235, 0.0, 0.0)  # β = 0 : l'âme comprimée gouverne, et non le panneau d'âme, que le raidisseur ne change pas
    m = lambda M, tr: next(c.taux for c in ea.verifier_encastrement(_platine_about(ipe, tr), ipe, S235, po, K, M, 50e3, 0.0) if c.code == "moment")  # noqa: E731
    assert m(100e6, 15) < 0.7 * m(100e6, 0) and m(-100e6, 15) == m(-100e6, 0)


def test_panneau_d_ame_elance_refuse():
    s = ec.Section.creer("c", "PRS", {"h": 800, "b": 300, "tw": 6, "tf": 20})
    with pytest.raises(ec.DonneesInvalides, match="trop élancé"):
        ea.encastrement(_platine_about(IPE300), IPE300, S355, ea.Poteau(s, S355, 1.0, 0.0), K)


def test_poutre_de_plus_de_600_mm():
    """6.2.6.7 : au-delà de 600 mm, l'âme ne compte que pour 20 % de la résistance comprimée. HEA 1000 : 2 732 kN au lieu de 3 143."""
    s = ec.Section.creer("p", "I", {"h": 990, "b": 300, "tw": 16.5, "tf": 31, "r": 30})
    r = ea.encastrement(ea.PlatineEncastrement(300.0, 1095.0, 25.0, 90.0, [45.0, 165.0, 1030.0], 120.0, ea.Boulon(24, "10.9"), 12.0, 8.0, S235), s, S235, None, K)
    assert r.composants["Semelle et âme de la poutre comprimées (6.2.6.7)"] == pytest.approx(300 * 31 * 235 / 0.8, rel=1e-9)


def test_gousset_deux_plans_reserve_aux_cornieres():
    u = ec.Section.creer("u", "UPN", {"h": 100, "b": 50, "tw": 6, "tf": 8.5, "r": 8.5, "r2": 4.5})
    g = ea.Gousset(10.0, 200.0, 2, 40.0, 60.0, 30.0, ea.Boulon(16, "8.8"), S235, 4.0, 200.0, 2)
    with pytest.raises(ec.DonneesInvalides, match="deux cornières"):
        ea.gousset(g, u, S235, K, 200e3)


def test_noeud_en_k():
    """SHS 100 x 8 sur SHS 120 x 10 S235, 55° : 631 kN comme nœud en T. Cisaillement de la membrure entre les deux barres : 492 kN, face en K : 521 kN, calculés à part par l'auditeur."""
    barre_, mem = (ec.Section.creer("t", "RHS", {"h": h, "b": h, "t": t, "r": 1.5 * t}) for h, t in ((100.0, 8.0), (120.0, 10.0)))
    si = math.sin(math.radians(55))
    f = lambda v: {c.code: c for c in ea.noeud_tube(barre_, S235, mem, S235, si, 0.0, K, 400e3, 8.0, v)}  # noqa: E731
    t, k = f(()), f(((-400e3, si, 100.0, 8.0),))
    assert "membrure_cisaillee" not in t and "membrure_cisaillee" not in f(((400e3, si, 100.0, 8.0),))
    assert k["face_k"].valeurs["Rd"][0] == pytest.approx(521.2, rel=2e-3)
    c = k["membrure_cisaillee"]
    assert 400 * si / c.valeurs["Ed"][0] == pytest.approx(1, abs=1e-6) and c.valeurs["Rd"][0] / si == pytest.approx(492.1, rel=3e-3)
    assert {z: x.taux for z, x in t.items()}.items() <= {z: x.taux for z, x in k.items()}.items()


def test_platine_articulee_etroite():
    """Moins haute que 1,36·w, la platine fléchit dans son plan."""
    f = lambda hp, w: {c.code: c for c in ea.platine_articulee(ea.PlatineArticulee(hp, 160.0, 10.0, 2, 35.0, hp - 70.0, w, ea.Boulon(20, "8.8"), 4.0, S235), IPE300, S235, 10.0, S235, K, 100e3)}  # noqa: E731
    c = f(120.0, 100.0)["platine_flexion"]
    assert c.taux == pytest.approx(50e3 * (100 - 7.1) / 2 / (10 * 120**2 / 6 * 235)) and "platine_flexion" not in f(200.0, 100.0)


def test_beta_du_panneau_tire_des_moments():
    """Poteau entre deux poutres sous charge horizontale : les moments s'ajoutent dans le panneau d'âme, β ≈ 2. β = 1, valeur proposée, donnait 0,92 au lieu de 1,49."""
    from charpente.structure import assemblages as sa
    from charpente.structure.modele import Assemblage

    pts = {"A": (0, 0, 0), "B": (0, 0, 4), "C": (0, 0, 8), "G": (-6, 0, 4), "D": (6, 0, 4), "G0": (-6, 0, 0), "D0": (6, 0, 0)}
    prof = HEA | {x["cle"]: x["caracteristiques"] for x in bib.lignes(["IPE"])}
    m = _structure(pts, [("P1", "A", "B", "HEA240"), ("PG", "G0", "G", "HEA240"), ("PD", "D0", "D", "HEA240"), ("TG", "G", "B", "IPE360"), ("TD", "B", "D", "IPE360")], {"A": FX, "G0": FX, "D0": FX}, [dict(point="B", fx=60)])
    m.points = [p for p in m.points if p.id != "C"]
    r = analyser(m, prof, M)
    c = sa.proposer("encastrement", section_du_catalogue("IPE360", prof["IPE360"]), section_du_catalogue("HEA240", prof["HEA240"]), 20)
    assert c["beta"] == 1.0
    m.assemblages = [Assemblage(id="E", type="encastrement", barre="TD", bout="i", support="P1", diametre=20, classe="8.8", cotes=c)]
    x = sa.verifier_assemblages(m, r, prof, M)["E"]
    assert x.etat != "Impossible", x.motif
    assert any("β saisi 1" in t and "jusqu'à 2,00" in t for t in x.reserves)
    m.assemblages[0].cotes["beta"] = 2.0
    y = sa.verifier_assemblages(m, r, prof, M)["E"]
    assert x.taux == pytest.approx(y.taux, rel=1e-6)


def test_kj_recoupe_avec_la_fondation():
    """kj = 3 saisi pour un fût qui permet 0,45/0,34 = 1,32 : pied et fondation « Contrôles satisfaits » à 0,58, au lieu de 1,03."""
    from charpente.structure import fondations as fo
    from charpente.structure.modele import Assemblage, Fondation, Sol

    m = _structure({"A": (0, 0, 0), "B": (0, 0, 3)}, [("P", "A", "B", "HEA240")], {"A": FX}, [dict(point="B", fz=-1150)])
    m.sols = [Sol(id="S1", gamma=18, phi=36, c=0, delta=30, E=150, nu=0.3, origine="Essai")]
    m.assemblages = [Assemblage(id="X", type="pied", barre="P", bout="i", diametre=20, classe="4.6", cotes=dict(hp=340, bp=340, tp=30, fck=25, gamma_c=1.5, kj=3.0, tiges=4, entraxe=280, pince=30, ecart=160, a=6, hef=400, dh=60, fissure=1, fendage=1))]
    m.fondations = [Fondation(id="F1", points=["A"], sol="S1", Bx=2.2, By=2.2, h=0.6, D=1.2, ax=0.45, ay=0.45, hf=0.6, tassement=40, phix=16, sx=100, phiy=16, sy=100, phixs=12, sxs=150, phiys=12, sys=150, crochets=True, fut_n=12, fut_phi=20, fut_cadre=10, fut_esp=150)]
    fo.reporter_beton(m)
    r = analyser(m, HEA, M)
    for kj, bon in ((3.0, False), (0.45 / 0.34, True)):
        m.assemblages[0].cotes["kj"] = kj
        c = {z.code: z for z in fo.verifier_fondations(m, r, HEA, M)["F1"].controles}
        assert ("diffusion" not in c) == bon and (bon or "n'en permet que 1,32" in c["diffusion"].motif)


def test_poinconnement_pres_d_un_bord():
    """Contour limité à ce qui tombe dans la semelle, contre une intégrale écrite à part. Poteau au centre : inchangé."""
    from charpente.normes import ec7_fondations as e7

    s = e7.Semelle(2.0, 2.0, 0.5, 0.5, 0.3, 0.3, 0.3, 0.3, 0.0, 0.75, 0.0, 25.0)  # nu à 10 cm du bord x
    a = 0.4
    th = np.arccos(0.1 / a)  # le bord coupe les deux quarts de cercle à cet angle
    att = 2 * (0.3 + a * (math.pi / 2 - th) + 0.0) + 0.3 + 2 * a * math.pi / 2
    assert e7._contour_reduit(s, a) == pytest.approx(att, rel=0.02)
    c = e7.Semelle(2.0, 2.0, 0.5, 0.5, 0.3, 0.3, 0.3, 0.3, 0.0, 0.0, 0.0, 25.0)
    assert e7._contour_reduit(c, a) == pytest.approx(1.2 + 2 * math.pi * a, rel=1e-3)


# ------------------------------------------------ données, mises à jour, restauration


@pytest.fixture
def poste(tmp_path):
    from charpente.noyau import Noyau
    from charpente.paths import Emplacements

    n = Noyau(Emplacements(tmp_path / "donnees"), sauvegarde_auto=False)
    _catalogue(n)
    yield n
    n.fermer()


def _catalogue(n):
    for x in bib.lignes(["IPE", "HEA"]):
        if x["cle"] in ("IPE300", "IPE330", "HEA200"):
            n.catalogues.enregistrer("profil", x["designation"], x["caracteristiques"], "Essai")
    for x in bib.lignes_aciers():
        n.catalogues.enregistrer("materiau", x["designation"], x["caracteristiques"], "Essai")


def _projet(n, ref="P1"):
    pid = n.projets.creer(reference=ref, designation="Essai").id
    n.structure.enregistrer(pid, poutre("IPE300", deversement="empeche"))
    n.structure.analyser(pid)
    return pid


def test_mise_a_jour_du_logiciel_perime_tout(poste, monkeypatch):
    """Une poutre vérifiée à 0,96 par la 0.25.0 restait « À jour » et « Visé » en 0.25.1, qui la trouvait à 1,235."""
    from charpente.automatisation import chaine
    from charpente.structure import selection, service, solveur

    pid = _projet(poste)
    assert poste.structure.etat(pid) == "à jour"
    poste.automatisation.executer(pid, "barres")
    faits = {x.etape.code: x.statut for x in poste.automatisation.etat(pid)}
    assert faits["barres"] == chaine.A_JOUR
    for mod in (chaine, service, selection):
        monkeypatch.setattr(mod, "__version__", "99.0.0")
    monkeypatch.setattr(service, "SIGNATURE", solveur.SIGNATURE.replace("logiciel", "logiciel 99"))
    poste.structure._etat_connu = (None, "")
    assert poste.structure.etat(pid) == "périmée"
    neuf = {x.etape.code: x for x in poste.automatisation.etat(pid)}
    assert neuf["barres"].statut != chaine.A_JOUR and "version" in neuf["controle"].resume


def test_derniere_analyse_sans_l_horloge(poste, monkeypatch):
    """Horloge reculée d'une heure : toute nouvelle analyse restait « périmée » jusqu'à cette heure."""
    from datetime import timedelta

    from sqlalchemy import select

    from charpente.donnees.base import AnalyseEnregistree

    pid = _projet(poste)
    with poste.sessions.begin() as s:  # analyse venue d'un poste en avance de six heures
        x = s.scalar(select(AnalyseEnregistree))
        s.add(AnalyseEnregistree(projet_id=pid, revision=x.revision, empreinte=x.empreinte, solveur=x.solveur, resultat=x.resultat, date=x.date + timedelta(hours=6)))
    m = poste.structure.charger(pid)
    m.charges_barres[0].q1 = -21.0
    poste.structure.enregistrer(pid, m)
    poste.structure.analyser(pid)
    assert poste.structure.etat(pid) == "à jour"


def _modifier(source, cible, f):
    import json
    import zipfile

    with zipfile.ZipFile(source) as z, zipfile.ZipFile(cible, "w", zipfile.ZIP_DEFLATED) as y:
        for i in z.namelist():
            d = z.read(i)
            if i == "projet.json":
                d = json.dumps(f(json.loads(d))).encode()
            y.writestr(i, d)
    return cible


def _second_poste(tmp_path):
    from charpente.noyau import Noyau
    from charpente.paths import Emplacements

    n = Noyau(Emplacements(tmp_path / "second"), sauvegarde_auto=False)
    _catalogue(n)
    return n


def test_import_ne_touche_pas_un_autre_projet(poste, tmp_path):
    """Un fichier de projet piégé remplaçait le modèle d'un autre projet, sans trace."""
    from charpente.domaine.erreurs import IntegriteCompromise

    f = poste.projets.exporter(_projet(poste, "B"), tmp_path / "b.ccproj")
    n = _second_poste(tmp_path)
    a = _projet(n, "A")
    avant = n.structure.charger(a).empreinte()

    def pieger(d):
        for x in d["modeles"]:
            x["projet_id"], x["revision"] = a, 99
        return d

    with pytest.raises(IntegriteCompromise, match="un autre projet"):
        n.projets.importer(_modifier(f, tmp_path / "piege.ccproj", pieger))
    assert n.structure.charger(a).empreinte() == avant and len(n.projets.lister()) == 1
    n.projets.importer(f)  # le même fichier, sain
    n.fermer()


@pytest.mark.parametrize("quoi", ["nan", "format", "modele", "version"])
def test_import_controle(poste, tmp_path, quoi):
    from charpente.domaine.erreurs import IntegriteCompromise

    b = _projet(poste, "B")
    poste.projets.creer_version(b, "Une version")
    f = poste.projets.exporter(b, tmp_path / "b.ccproj")

    def casser(d):
        if quoi == "nan":
            d["modeles"][0]["contenu"]["points"][0]["x"] = float("nan")
        elif quoi == "format":
            d["format"] = 7
        else:
            (d["modeles"][0]["contenu"] if quoi == "modele" else d["versions"][0]["instantane"]["structure"]["contenu"])["barres"][0]["i"] = {"non": "prévu"}
        return d

    n = _second_poste(tmp_path)
    with pytest.raises(IntegriteCompromise):
        n.projets.importer(_modifier(f, tmp_path / "x.ccproj", casser))
    assert not n.projets.lister()
    n.projets.importer(f)  # le même fichier, sain
    n.fermer()


def test_analyse_importee_toujours_a_refaire(poste, tmp_path):
    """Coefficients divisés par dix dans les résultats enregistrés d'un fichier de projet : importés « à jour », ils rendaient toutes les barres satisfaisantes."""
    b = _projet(poste, "B")
    f = poste.projets.exporter(b, tmp_path / "b.ccproj")
    n = _second_poste(tmp_path)
    n.projets.importer(f)
    assert n.structure.etat(b) == "périmée"
    with pytest.raises(ec.DonneesInvalides):
        n.structure.verifications(b)
    n.structure.analyser(b)
    assert n.structure.etat(b) == "à jour"
    n.fermer()


def test_import_trop_gros(poste, tmp_path, monkeypatch):
    from charpente.domaine.erreurs import IntegriteCompromise
    from charpente.donnees import projets

    f = poste.projets.exporter(_projet(poste, "B"), tmp_path / "b.ccproj")
    monkeypatch.setattr(projets, "MAX_IMPORT", 1000)
    with pytest.raises(IntegriteCompromise, match="décompressé"):
        poste.projets.importer(f)


@pytest.mark.parametrize("coupure", [1, 2, 3, 4])
def test_restauration_coupee_reprise_au_demarrage(tmp_path, monkeypatch, coupure):
    """Poste arrêté après le n-ième remplacement : au démarrage suivant, la base était vide ou dépareillée, sans message."""
    import os as vrai_os

    from charpente.donnees import sauvegardes
    from charpente.noyau import Noyau
    from charpente.paths import Emplacements

    emp = Emplacements(tmp_path / "donnees")
    n = Noyau(emp, sauvegarde_auto=False)
    _catalogue(n)
    a = _projet(n, "AVANT")
    copie = n.sauvegarder()
    _projet(n, "APRES")
    n.fermer()

    class Coupure(BaseException):
        pass

    vus = []

    class FauxOs:
        def __getattr__(self, k):
            return getattr(vrai_os, k)

        @staticmethod
        def replace(x, y):
            en_cours = (emp.racine / sauvegardes.MARQUE).exists()
            vrai_os.replace(x, y)
            if en_cours:
                vus.append(y)
                if len(vus) == coupure:
                    raise Coupure

    monkeypatch.setattr(sauvegardes, "os", FauxOs())
    with pytest.raises(Coupure):
        sauvegardes.restaurer(emp, copie)
    monkeypatch.undo()
    n = Noyau(emp, sauvegarde_auto=False)
    assert [p.reference for p in n.projets.lister()] == ["AVANT"] and n.structure.charger(a).barres
    assert any("interrompue" in t for t in n.messages_demarrage) and not (emp.racine / sauvegardes.MARQUE).exists()
    n.fermer()


def test_catalogue_corrige_sous_le_meme_nom(poste):
    """αcr, choix des combinaisons et forces d'aplomb venaient de l'ancienne section."""
    from charpente.structure import combinaisons as cb
    from charpente.structure import selection

    m = poutre("IPE300")
    m.combinaisons = []
    p, t = {"IPE300": P["IPE300"]}, M
    selection.creer(m, p, t, cb.reglages(m))
    assert not selection.perimee(m, p, t) and not selection.perimee(m)
    autre = {"IPE300": {**P["IPE300"], "Iy": {"valeur": 5000, "unite": "cm⁴"}}}
    assert selection.perimee(m, autre, t) and not selection.perimee(m)
    m.selection["version"] = "0.25.1"
    assert selection.perimee(m)


def test_fichiers_exportes_disent_leur_revision(poste, tmp_path):
    """Rien ne distinguait un fichier de fabrication tiré d'une révision passée."""
    from charpente import __version__
    from charpente.detail import dstv, ifc
    from charpente.detail.pieces import modele_detail

    pid = _projet(poste)
    m = poste.structure.charger(pid)
    marque = poste.structure.marque_export(pid, m)
    assert marque == f"révision {poste.structure.revision(pid)} du modèle, empreinte {m.empreinte()[:10]}, logiciel {__version__}"
    d = modele_detail(m, {"IPE300": P["IPE300"]})
    fs = dstv.fichiers(d, "Essai", marque=marque)
    assert fs and all(f"empreinte {m.empreinte()[:10]}" in f.texte for f in fs if f.texte)
    assert dstv.lire(fs[0].texte).entete == dstv.lire(dstv.fichiers(d, "Essai")[0].texte).entete
    ifc.exporter(d, m, tmp_path / "a.ifc", "Essai", "Essai", marque=marque)
    assert m.empreinte()[:10] in (tmp_path / "a.ifc").read_text("utf-8")
    m.charges_barres[0].q1 = -3.0
    assert "non enregistré" in poste.structure.marque_export(pid, m)


# ------------------------------------------------ assemblages : extrémité du poteau, arrachement de bloc


def _sec(nom):
    from charpente.structure.verification import section_du_catalogue

    return section_du_catalogue(nom, P.get(nom) or next(x["caracteristiques"] for x in bib.lignes() if x["cle"] == nom))


def test_rangee_d_extremite_du_poteau():
    """HEB260, platine d'IPE450, M20 10.9, S235, poteau arrêté 10 mm au-dessus de la platine : e1 = 65 mm. Tableau 6.4, rangée d'extrémité, à la main : leff = min(2πm ; πm + 2e1) et min(4m + 1,25e ; 2m + 0,625e + e1)."""
    from charpente.normes import ec3_assemblages as ea
    from charpente.normes.ec3_barres import Acier, Coefficients

    pot, pou, ac, b = _sec("HEB260"), _sec("IPE450"), Acier("S235", 235, 360), ea.Boulon(20, "10.9")
    k = Coefficients()
    p = lambda libre: ea.PlatineEncastrement(200, 560, 40, 90, [55, 155, 480], 100, b, 10, 6, ac, libre=libre)  # noqa: E731
    vu = {n: ea.encastrement(p(x), pou, ac, ea.Poteau(pot, ac, 1.0, 0.0), k).detail[0]["poteau"].F for n, x in (("continu", (None, None)), ("tête", (10.0, None)))}
    d = pot.d
    m, e, e1 = (100 - d["tw"]) / 2 - 0.8 * d["r"], (d["b"] - 100) / 2, 65.0
    n, FtRd = min(e, 50, 1.25 * m), 2 * min(b.Ft(k), b.Bp(d["tf"], ac, k))

    def te(cp, nc):
        M1, M2 = (0.25 * x * d["tf"] ** 2 * 235 for x in (min(cp, nc), nc))
        return min(4 * M1 / m, (2 * M2 + n * FtRd) / (m + n), FtRd)

    assert vu["continu"] == pytest.approx(te(2 * math.pi * m, 4 * m + 1.25 * e), rel=1e-6)
    assert vu["tête"] == pytest.approx(te(min(2 * math.pi * m, math.pi * m + 2 * e1), min(4 * m + 1.25 * e, 2 * m + 0.625 * e + e1)), rel=1e-6)
    assert vu["tête"] < 0.97 * vu["continu"]


def test_ame_comprimee_au_bout_du_poteau():
    """Moment inversé en tête : la semelle comprimée est près du bout, la diffusion s'y arrête. Composant réduit en proportion, jamais augmenté."""
    from charpente.normes import ec3_assemblages as ea
    from charpente.normes.ec3_barres import Acier, Coefficients

    pot, pou, ac = _sec("HEB300"), _sec("IPE400"), Acier("S235", 235, 360)
    p = lambda libre: ea.PlatineEncastrement(200, 540, 20, 100, [50, 160, 440], 100, ea.Boulon(20, "10.9"), 8, 5, ac, libre=libre)  # noqa: E731
    F = [next(v for c, v in ea.encastrement(p(x), pou, ac, ea.Poteau(pot, ac, 1.0, 0.0), Coefficients()).composants.items() if "comprimée (6.2.6.2)" in c) for x in ((None, None), (None, 0.0), (None, 500.0))]
    assert F[1] < 0.95 * F[0] and F[2] == F[0]
    assert ea.retourner(p((10.0, None)), pou, -1.0).libre == (None, 10.0)


def test_bouts_du_support_dans_un_portique():
    """Tête de portique : le poteau s'arrête au-dessus de la traverse. Étage courant : il continue."""
    from charpente.structure.assemblages import bouts_du_support

    m = ModeleStructure(points=[Point(id="A", x=0, z=0), Point(id="B", x=0, z=4), Point(id="C", x=0, z=8), Point(id="D", x=6, z=4), Point(id="E", x=6, z=8)],
                        barres=[Barre(id="P1", i="A", j="B", profil="HEB260", materiau="S235"), Barre(id="P2", i="B", j="C", profil="HEB260", materiau="S235"), Barre(id="T1", i="B", j="D", profil="IPE450", materiau="S235"), Barre(id="T2", i="C", j="E", profil="IPE450", materiau="S235")])
    from charpente.structure.modele import Assemblage

    m.assemblages = [Assemblage(id="A1", type="encastrement", barre="T1", bout="i", support="P1", face="aile", cotes={"u": 60.0}), Assemblage(id="A2", type="encastrement", barre="T2", bout="i", support="P2", face="aile", cotes={"u": 60.0}), Assemblage(id="A3", type="pied", barre="P1", bout="i")]
    h = lambda b: 450.0  # noqa: E731
    assert bouts_du_support(m, m.assemblages[0], h) == (None, None)
    haut, bas = bouts_du_support(m, m.assemblages[1], h)
    assert haut == pytest.approx(225 + 60 + 10) and bas is None


@pytest.mark.parametrize("ws,attendu", [(92.0, "couvre"), (150.0, "couvre")])
def test_eclisse_arrachement_de_bloc(ws, attendu):
    """3.10.2(2) à la main : Veff,1 = fu·Ant/γM2 + fy·Anv/√3, sur les deux lignes de cisaillement des deux files."""
    from charpente.normes import ec3_assemblages as ea
    from charpente.normes.ec3_barres import Acier, Coefficients

    s, ac, b = _sec("HEA240"), Acier("S235", 235, 360), ea.Boulon(24, "10.9")
    g = ea.Eclisse(240, 15, 4, 85, ws, 55, 150, 8, 2, 70, b, ac, 10)
    r = {c.code: c for c in ea.eclisse(g, s, ac, Coefficients(), 0, 0, 100e6)}
    F, L = 100e6 / (s.d["h"] - s.d["tf"]), 55 + 85 - 1.5 * 26
    R = 360 * (min(ws, 240 - ws) - 26) * 15 / 1.25 + 235 * 2 * L * 15 / math.sqrt(3)
    Rb = 360 * (240 - ws - 26) * s.d["tf"] / 1.25 + 235 * 2 * L * s.d["tf"] / math.sqrt(3)
    assert r["semelle_bloc_couvre"].taux == pytest.approx(F / R, rel=1e-6) and r["semelle_bloc_barre"].taux == pytest.approx(F / Rb, rel=1e-6)


def test_pied_entre_deux_lectures_de_la_norme():
    """HEB200, platine 420 x 420 x 30, M22 8.8, N = 0. Compression sous le milieu de la semelle (tableau 6.7), à la main : z = 160 + 92,5 mm. Au-dessus, jusqu'à la valeur du bloc au bord de la zone d'appui (exemple du JRC), l'état est « Partiel »."""
    from charpente.normes import ec3_assemblages as ea
    from charpente.normes.ec3_barres import Acier, Coefficients

    k, s, ac = Coefficients(), _sec("HEB200"), Acier("S235", 235, 360)
    p = ea.PiedPoteau(420, 420, 30, ac, 25, tiges=4, d_tige=22, fub_tige=800, fyb_tige=640, entraxe=320, pince=50, ecart=240, a=8)
    MRd, i = ea.moment_pied(p, s, k, 0.0)
    assert i["MRd_tableau"] == pytest.approx(i["FT"] * (160 + (200 - 15) / 2), rel=1e-6) and 1.1 * i["MRd_tableau"] < MRd
    codes = lambda M: {c.code: c.etat for c in ea.pied_poteau(p, s, ac, k, 0.0, M)}  # noqa: E731
    assert codes(0.98 * i["MRd_tableau"])["moment"] == "satisfait" and "moment_centre" not in codes(0.98 * i["MRd_tableau"])
    assert codes(1.05 * i["MRd_tableau"])["moment_centre"] == "partiel" and codes(1.01 * MRd)["moment"] == "non_satisfait"


def test_tige_dans_le_mortier_de_calage():
    """M24 4.6, mortier de 30 mm : VRd,s,M = 2·1,2·W·fuk/(12 + 30)/γMs, à la main. Au-delà, l'EN 1992-4 et l'EN 1993-1-8 se contredisent : « Partiel »."""
    from charpente.normes import ancrages_beton as ab

    b, g = ab.Beton(25, 500, 70, 24, 600, 600, 1000, True, True), ab.Groupe(2, 2, 350, 180, 600, 600)
    ds = math.sqrt(4 * 353 / math.pi)
    levier = 2.4 * math.pi * ds**3 / 32 * 400 / 42 / max(1.25, 400 / 240)
    r = lambda V: {c.code: c for c in ab.groupe_cisaille(b, g, 353, 240, 400, 4 * V)}  # noqa: E731
    assert "ancrage_mortier" not in r(0.99 * levier) and r(1.01 * levier)["ancrage_mortier"].etat == "partiel"
    assert r(1.01 * levier)["ancrage_acier_V"].etat == "satisfait"


@pytest.mark.parametrize("nom", ["L60X60X6", "L100X100X10", "L120X80X10"])
def test_corniere_flechie_au_sommet(nom):
    """Trouvé par une relecture séparée avant livraison : la contrainte était prise sur la ligne moyenne, 12 à 16 % trop faible au pire. Ici aux cinq sommets, par les axes principaux, pour 24 directions du moment."""
    from charpente.normes import ec3_barres as ec

    s = _sec(nom)
    c, d = s.c, s.d
    b = ec._Barre(s, ec.Acier("S235", 235, 360), ec.Coefficients(), ec.Parametres(L=1000.0, Lcr_y=1000.0, Lcr_z=1000.0, Lcr_T=1000.0))
    w, v = np.linalg.eigh(np.array([[c.Iz, c.Iyz], [c.Iyz, c.Iy]]))  # tenseur ∫(y,z)⊗(y,z) dA
    S = np.array([(0, 0), (d["b"], 0), (d["b"], d["t"]), (d["t"], d["h"]), (0, d["h"])], float) - (c.ys, c.zs)
    for k in range(24):
        t = math.radians(15 * k)
        My, Mz = 1e6 * math.cos(t), 1e6 * math.sin(t)
        # σ = g·r, avec ∫σ·z = -My et ∫σ·y = -Mz (conventions de l'analyse)
        g = v @ ((v.T @ np.array([-Mz, -My])) / w)
        exact = np.abs(S @ g).max()
        # jamais moins ; jusqu'à 2,3 % de plus, car la ligne moyenne est comptée du centre de gravité des ailes sans leur congé
        assert exact * (1 - 1e-6) <= float(b._contraintes_corniere(0.0, 0.0, 0.0, My, Mz, 3)[0][0]) <= 1.025 * exact


# ------------------------------------------------ défauts trouvés par la relecture séparée de la 0.26.0, avant livraison


@pytest.mark.parametrize("porteurs", ["pannes", "arbaletriers"])
@pytest.mark.parametrize("ote", [("AB1", "DC1"), ("FC1",)])
def test_barres_manquantes_sans_perdre_de_charge(porteurs, ote):
    """Poteaux supprimés pour un portail : 46,6 kN de vent au lieu de 72,3. Arbalétrier interrompu : 124,8 kN de neige au lieu de 153,6. Rien ne le disait."""
    from charpente.structure import climat

    regl = climat.Reglages(vb=26, sk=1.0, porteurs=porteurs, origine="Essai")
    m = _halle([3, 3, 3])
    entier = climat.generer(m, regl)
    m.barres = [b for b in m.barres if b.id not in ote]
    r = climat.generer(m, regl)
    for c in r.cas:
        assert climat.resultante(r.modele, c.id) == pytest.approx(climat.resultante(entier.modele, c.id), abs=5e-3), c.nom


def test_facade_sans_poteau_refusee():
    from charpente.structure import climat

    m = _halle([3, 3])
    m.barres = [b for b in m.barres if not b.id.startswith("DC")]
    with pytest.raises(ec.DonneesInvalides, match="pas de largeur"):
        climat.generer(m, climat.Reglages(vb=26, origine="Essai"))


def test_charges_d_une_version_anterieure_signalees():
    """Les combinaisons et l'analyse se refont après une mise à jour. Une neige mal répartie par la version d'avant restait, sans un mot."""
    from charpente.automatisation.chaine import ServiceAutomatisation
    from charpente.structure import climat, generees
    from charpente.structure.bilan import bilan_projet

    m = climat.generer(_halle([1.5, 3, 3]), climat.Reglages(vb=26, sk=1.0, porteurs="pannes", origine="Essai")).modele
    assert generees.anciennes(m) == [] and all(c.genere for c in m.cas if c.nature in ("Neige", "Vent"))
    e = m.empreinte()
    for c in m.cas:
        c.genere = ""
    assert m.empreinte() == e  # la marque ne change pas le calcul
    dit = generees.anciennes(m)
    assert len(dit) == 1 and "N1" in dit[0] and "version antérieure" in dit[0]
    assert dit[0] in bilan_projet(m, "absente", None, None, None).manques and dit[0] in ServiceAutomatisation._manques(m)
    m.cas.append(CasCharge(id="W", nature="Vent", origine="Note de calcul du client"))  # saisi à la main : ne le concerne pas
    assert generees.anciennes(m) == dit


def _petite(*cas):
    m = poutre("IPE300", deversement="empeche")
    m.cas, m.combinaisons, m.selection = [CasCharge(id="G", nature="Permanente", poids_propre=True, origine="x"), *cas], [], None
    m.charges_barres = [ChargeBarre(cas=c.id, barre=m.barres[0].id, direction="z", q1=-3.0) for c in cas]
    return m


@pytest.mark.parametrize("avant_0_26", [False, True])
def test_combinaisons_de_l_utilisateur_gardees(avant_0_26):
    """Un coefficient porté à 2,0 par l'utilisateur redevenait 1,5 à la première analyse après une mise à jour ; une combinaison ajoutée disparaissait quand son numéro était repris."""
    from charpente.structure import combinaisons as cb
    from charpente.structure import selection

    A = next(k for k in cb.PSI if k.startswith("A"))
    m = _petite(CasCharge(id="Q", nature="Exploitation", categorie=A, origine="x"))
    selection.creer(m, P, M, cb.reglages(m))
    i = next(k for k, c in enumerate(m.combinaisons) if c.facteurs == {"G": 1.35, "Q": 1.5})
    m.combinaisons[i] = m.combinaisons[i].model_copy(update={"facteurs": {"G": 1.35, "Q": 2.0}})
    m.combinaisons.append(Combinaison(id=m.libre("ELU", "combinaisons"), nom="La mienne", facteurs={"G": 1.0, "Q": 3.0}, origine="Note du client"))
    if avant_0_26:
        m.selection = {k: v for k, v in m.selection.items() if k not in ("marques", "catalogue")} | {"version": "0.25.1"}
        assert selection.perimee(m, P, M)
    m.cas.append(CasCharge(id="S", nature="Neige", categorie=next(k for k in cb.PSI if k.startswith("Neige")), origine="x"))
    m.charges_barres.append(ChargeBarre(cas="S", barre=m.barres[0].id, direction="z", q1=-1.0))
    dit = selection.regenerer(m, P, M)
    f = [c.facteurs for c in m.combinaisons]
    assert all(x in f for x in ({"G": 1.35, "Q": 2.0}, {"G": 1.0, "Q": 3.0}, {"G": 1.35, "Q": 1.5})) and len({c.id for c in m.combinaisons}) == len(m.combinaisons)
    assert "2 saisie(s) ou modifiée(s) par vous" in dit and "devient" in dit
    n = len(m.combinaisons)
    selection.regenerer(m, P, M)
    assert len(m.combinaisons) == n  # une seconde fois : ni doublon, ni perte


def test_seisme_croise_toutes_les_positions():
    """Deux nefs, huit positions chacune : huit situations gardées sur soixante-quatre, 153 kN au lieu de 210 dans le poteau commun."""
    from charpente.structure import combinaisons as cb
    from charpente.structure.modele import GroupeCharges

    def modele(n):
        return _cas(*(dict(id=f"{g}{k}", nature="Exploitation", categorie=cb.PONT, groupe=g) for g in "AB" for k in range(n)), *(dict(id=i, nature="Accidentelle", categorie=cb.SEISME) for i in ("SX", "SY")),
                    groupes=[GroupeCharges(nom=g, mode="un_seul", distincte=True) for g in "AB"])

    sis = {frozenset(set(c.facteurs) - {"G", "SX", "SY"}) for c in cb.generer(modele(8), limite=40000) if c.id.startswith("SIS")}
    assert sis == {frozenset((f"A{i}", f"B{j}")) for i in range(8) for j in range(8)}
    with pytest.raises(ec.DonneesInvalides):  # au-delà de ce qui peut être étudié : refusé, jamais tronqué
        cb.generer(modele(80), limite=40000)


@pytest.mark.parametrize("pose", ["point", "barre"])
def test_poutre_de_roulement_reconnue_partout(pose):
    """Galets posés sur un point : « Contrôles satisfaits ». Poutre saisie en deux morceaux : seul celui qui portait le galet était reconnu."""
    from charpente.structure.verification import _galets

    m = ModeleStructure(type_analyse="espace", points=[Point(id="A", x=0), Point(id="M", x=3), Point(id="B", x=6), Point(id="H", x=3, z=-4), Point(id="C", x=3, y=5)],
                        barres=[Barre(id=i, i=a, j=b, profil="HEB300", materiau="S235") for i, a, b in (("R1", "A", "M"), ("R2", "M", "B"), ("PO", "H", "M"), ("TR", "M", "C"))],
                        cas=[CasCharge(id="G"), CasCharge(id="P", nature="Exploitation", categorie="Pont roulant")])
    from charpente.structure.combinaisons import PONT

    m.cas[1].categorie = PONT
    if pose == "point":
        m.charges_points = [ChargePoint(cas="P", point="M", fz=-80)]
    else:
        m.charges_barres = [ChargeBarre(cas="P", barre="R1", genre="ponctuelle", direction="z", q1=-80, a=2.9)]
    assert set(_galets(m)) == {"R1", "R2"}


def test_equipement_modifie_perime_le_dossier(poste):
    """Machine portée de 40 à 400 kN sans régénérer ses charges : analyse « à jour », note « À jour », visa « Visé »."""
    from charpente.structure import equipements as eq
    from charpente.structure.modele import Attache, Equipement

    pid = poste.projets.creer(reference="EQ", designation="Essai").id
    m = poutre("IPE300", deversement="empeche")
    m.equipements = [Equipement(id="E1", genre="machine", nom="Presse", origine="Fiche", attaches=[Attache(point=m.points[0].id)], donnees={"poids": 10.0})]
    try:
        eq.generer(m, "E1", *poste.structure.catalogues(m))
    except ec.DonneesInvalides as e:
        pytest.fail(str(e))
    poste.structure.enregistrer(pid, m)
    poste.structure.analyser(pid)
    assert poste.structure.etat(pid) == "à jour"
    avant = poste.automatisation._cles(pid, poste.structure.charger(pid))
    m = poste.structure.charger(pid)
    m.equipements[0].donnees["poids"] = 100.0
    poste.structure.enregistrer(pid, m)
    apres = poste.automatisation._cles(pid, poste.structure.charger(pid))
    assert poste.structure.etat(pid) == "périmée" and all(avant[k] != apres[k] for k in ("controle", "hypotheses", "rapport", "visa"))
    with pytest.raises(ec.DonneesInvalides, match="E1"):
        poste.structure.verifications(pid)


def test_visa_tombe_avec_ce_que_la_note_imprime(poste):
    """Une hypothèse changée de 0,4 à 0,9, ou le nom de la société, laissaient la note et les visas en place."""
    pid = _projet(poste)
    cles = lambda: poste.automatisation._cles(pid, poste.structure.charger(pid))  # noqa: E731
    a = cles()
    poste.projets.enregistrer_hypothese(pid, categorie="Autre", code="Y0", libelle="Flèche", valeur=0.4, unite="cm", origine="Essai")
    b = cles()
    poste.projets.enregistrer_hypothese(pid, categorie="Autre", code="Y0", libelle="Flèche", valeur=0.9, unite="cm", origine="Essai")
    c = cles()
    poste.definir_parametre("societe", "Autre société")
    d = cles()
    for x, y, tombes in ((a, b, {"hypotheses", "rapport", "visa"}), (b, c, {"hypotheses", "rapport", "visa"}), (c, d, {"rapport", "visa"})):
        assert {k for k in x if x[k] != y[k]} == tombes


def test_glissement_avec_toutes_les_poussees():
    """Vent 40 kN, pont 20 kN, stockage 10 kN dans le même sens : H = 60 au lieu de 1,5·40 + 1,35·20 + 1,5·10 = 102 kN."""
    from charpente.structure import combinaisons as cb
    from charpente.structure import equilibre

    coins = {"A": (0, 0), "B": (6, 0), "C": (6, 6), "D": (0, 6)}
    m = ModeleStructure(type_analyse="espace", points=[Point(id=f"{k}{z}", x=x, y=y, z=5 * z) for k, (x, y) in coins.items() for z in (0, 1)],
                        barres=[Barre(id=k, i=k + "0", j=k + "1", profil="IPE300", materiau="S235") for k in coins], appuis=[Appui(point=k + "0", bloques=["dx", "dy", "dz"]) for k in coins],
                        cas=[CasCharge(id="G"), CasCharge(id="W", nature="Vent"), CasCharge(id="P", nature="Exploitation", categorie=cb.PONT), CasCharge(id="Q", nature="Exploitation", categorie=next(k for k in cb.PSI if k.startswith("E")))],
                        charges_points=[ChargePoint(cas="G", point="A1", fz=-100), ChargePoint(cas="W", point="A1", fx=40), ChargePoint(cas="P", point="B1", fx=20), ChargePoint(cas="Q", point="C1", fx=10)])
    g = {x.cas: x for x in equilibre.controler(m, dict.fromkeys("ABCD", 0.0)).glissements}
    assert (g["W"].H, g["W"].V) == pytest.approx((102.0, 90.0))


def _k(b0, t0, b1, t1, deg, n=0.0, N=50e3):
    barre_, mem = (ec.Section.creer("t", "RHS", {"h": float(h), "b": float(h), "t": float(t), "r": 1.5 * t}) for h, t in ((b1, t1), (b0, t0)))
    si = math.sin(math.radians(deg))
    return {c.code: c for c in ea.noeud_tube(barre_, S235, mem, S235, si, n, K, N, 8.0, ((-N, si, float(b1), float(t1)),))}


def test_domaine_du_noeud_en_k():
    """Tableau 7.8 : écart d'au moins 0,5·(1 - β)·b0, et barres d'au moins 0,35·b0. Écart de 17 mm accepté pour 45 exigés."""
    r = _k(150, 6, 60, 4, 60)
    assert r["face_k"].valeurs["écart"][0] == pytest.approx(45.0)
    x = r["excentricite"]
    # à la main : e = (45 + 60/sin60)·sin²60/sin120 - 75
    e = (45 + 60 / math.sin(math.pi / 3)) * math.sin(math.pi / 3) ** 2 / math.sin(2 * math.pi / 3) - 75
    assert x.valeurs["décalage des axes"][0] == pytest.approx(e) and x.taux == pytest.approx(e / 37.5)
    assert _k(200, 8, 60, 4, 40)["domaine_k"].taux == pytest.approx(0.35 / 0.3)
    assert _k(120, 10, 100, 8, 55)["excentricite"].taux is None  # décalage de plus de 0,25·h0 : le moment n'est pas calculé, le nœud reste incomplet
    assert _k(150, 6, 60, 4, 60, n=-0.3)["excentricite"].partiel and "excentricite" not in _k(150, 6, 60, 4, 35)


def test_semelle_trapue_avec_un_petit_moment():
    """1,4 × 1,4 × 0,5 m, 500 kN et 50 kN.m : 1,67 au lieu de 0,29, sur un contour de 16 cm réduit aux coins."""
    from charpente.normes import ec7_fondations as e7

    s = e7.Semelle(1.4, 1.4, 0.5, 0.7, 0.3, 0.3, 0.3, 0.3, 0.0, 0, 0, 25.0)
    assert e7.poinconnement(s, e7.Pression(1.4, 1.4, 500.0, 0.0, 50.0), 500.0, 0.0, 50.0, 0.434, 0.0025)[0] == pytest.approx(0.29, abs=0.02)


def test_poteau_au_ras_du_bord():
    """6.4.5(3) : un poteau de rive n'écrase plus le béton que sur trois côtés, un poteau d'angle sur deux. Le contour entier était compté au nu."""
    from charpente.normes import ec7_fondations as e7

    def nu(dx, dy):
        s = e7.Semelle(3.0, 3.0, 0.5, 0.7, 0.3, 0.4, 0.3, 0.4, 0.0, dx, dy, 25.0)
        V = 800.0
        return e7.poinconnement(s, e7.Pression(3.0, 3.0, V, -V * dy / 4, V * dx / 4), V, 0.0, 0.0, 0.43, 0.02)

    for (dx, dy), u0 in {(0, 0): 1.4, (1.34, 0): 1.0, (0, 1.29): 1.1, (1.34, 1.29): 0.7}.items():
        taux, v = nu(dx, dy)
        vmax = 0.24 * 0.9 * 25 / 1.5
        attendu = 0.8 / (u0 * 0.43) / vmax
        assert taux >= attendu * 0.999 and ("vEd au nu" not in v or taux == pytest.approx(attendu))


def test_pression_dans_un_contour():
    """Maille coupée comptée pour sa part : pression uniforme, aire d'un rectangle à coins arrondis."""
    from charpente.normes import ec7_fondations as e7

    pr = e7.Pression(5.0, 0.8, 400.0, 0.0, 0.0)
    for a in (0.11, 0.2, 0.24):
        assert pr.dans(0, 0, 0.3, 0.3, a) == pytest.approx(100 * (0.09 + 4 * 0.3 * a + math.pi * a * a), rel=4e-3)


@pytest.mark.parametrize("reste", ["vide", "tronquee", "fichier"])
def test_restauration_coupee_avant_l_ecriture_sur_le_disque(tmp_path, monkeypatch, reste):
    """Base décompressée mais pas encore sur le disque : au redémarrage, le logiciel s'ouvrait vide, ou ne s'ouvrait plus, et l'ancienne base était effacée."""
    import os as vrai_os

    from charpente.donnees import sauvegardes
    from charpente.noyau import Noyau
    from charpente.paths import Emplacements

    emp = Emplacements(tmp_path / "donnees")
    n = Noyau(emp, sauvegarde_auto=False)
    _catalogue(n)
    a = _projet(n, "AVANT")
    (n.projets.dossier(a) / "plans").mkdir(parents=True, exist_ok=True)
    (n.projets.dossier(a) / "plans" / "f.txt").write_text("plan")
    copie = n.sauvegarder()
    _projet(n, "APRES")
    n.fermer()

    class Coupure(BaseException):
        pass

    vrai = vrai_os.replace

    def coupe(x, y):
        if "projets.ancien" in str(y):
            raise Coupure
        vrai(x, y)

    monkeypatch.setattr(vrai_os, "replace", coupe)
    with pytest.raises(Coupure):
        sauvegardes.restaurer(emp, copie)
    monkeypatch.undo()
    f = emp.racine / "restauration.tmp" / "base" / "charpente.db" if reste != "fichier" else next((emp.racine / "restauration.tmp" / "projets").rglob("f.txt"))
    b = f.read_bytes()
    f.write_bytes(b[: len(b) // 2] if reste == "tronquee" else b"")
    n = Noyau(emp, sauvegarde_auto=False)
    assert sorted(p.reference for p in n.projets.lister()) == ["APRES", "AVANT"] and any("remises en place" in t for t in n.messages_demarrage)
    n.fermer()
    n = Noyau(emp, sauvegarde_auto=False)
    assert not n.messages_demarrage
    n.fermer()


def test_restauration_et_retour_refuses(tmp_path, monkeypatch):
    """Sous Windows, un fichier ouvert peut refuser la restauration, puis le retour en arrière. Le travail fait ensuite était effacé au démarrage suivant, sans sauvegarde."""
    import os as vrai_os

    from sqlalchemy.exc import UnboundExecutionError

    from charpente.donnees import sauvegardes
    from charpente.noyau import Noyau
    from charpente.paths import Emplacements

    emp = Emplacements(tmp_path / "donnees")
    n = Noyau(emp, sauvegarde_auto=False)
    _catalogue(n)
    _projet(n, "AVANT")
    copie = n.sauvegarder()
    _projet(n, "RECENT")
    vrai, refus = vrai_os.replace, []

    def refuse(x, y):
        if str(y).endswith("charpente.db") and "restauration.tmp" in str(x) or refus and "restauration.tmp" in str(y):
            refus.append(y)
            raise PermissionError(13, "fichier ouvert", str(y))
        vrai(x, y)

    monkeypatch.setattr(vrai_os, "replace", refuse)
    with pytest.raises(sauvegardes.RestaurationInachevee, match="relancez-le"):
        n.restaurer(copie)
    monkeypatch.undo()
    with pytest.raises(UnboundExecutionError):  # plus rien ne s'écrit dans des données à moitié remplacées
        n.projets.creer(reference="ENSUITE", designation="x")
    n.fermer()
    n = Noyau(emp, sauvegarde_auto=False)
    assert sorted(p.reference for p in n.projets.lister()) == ["AVANT", "RECENT"] and any("remises en place" in t for t in n.messages_demarrage)
    assert not (emp.racine / sauvegardes.MARQUE).exists()
    n.fermer()


# ------------------------------------------------ points crus tenus (relecture séparée de la stabilité)

_B3, _HAUT = ["dx", "dy", "dz"], ["dx", "dy", "rz"]
_ART = dict(relache_i=["My", "Mz"], relache_j=["My", "Mz"])
IZ_HEA200 = section_du_catalogue("HEA200", HEA["HEA200"]).c.Iz


def _euler_z(L):
    """HEA200, axe faible, longueur de flambement L en m : kN."""
    return math.pi**2 * 210000 * IZ_HEA200 / (L * 1000) ** 2 / 1e3


def _ncr(x, plan="z"):
    return next(c.valeurs[f"Ncr,{plan}"][0] for c in x.controles if c.code == f"flambement_{plan}")


def test_poteaux_lies_entre_eux_flambent_ensemble():
    """Deux poteaux HEA200 de 8 m, en deux barres, 420 kN chacun, liés à mi-hauteur par une entretoise que rien d'autre ne tient : ils flambent ensemble sur 8 m, à 432,6 kN (Euler), et non sur 4 m. 0,573 et « Contrôles satisfaits » au lieu de 1,30."""
    m = _structure({"A": (0, 0, 0), "M": (0, 0, 4), "B": (0, 0, 8), "C": (0, 3, 0), "N": (0, 3, 4), "D": (0, 3, 8)},
                   [("P1", "A", "M", "HEA200"), ("P2", "M", "B", "HEA200"), ("Q1", "C", "N", "HEA200"), ("Q2", "N", "D", "HEA200"), ("E", "M", "N", "HEA160", _ART)],
                   {"A": _B3, "C": _B3, "B": _HAUT, "D": _HAUT}, [dict(point="B", fz=-420), dict(point="D", fz=-420)])
    x = _verif(m)["P1"]
    assert x.etat == "Non satisfait" and 0.9 * _euler_z(8) < _ncr(x) <= 1.001 * _euler_z(8) and any("flambe vers" in t for t in x.reserves)


@pytest.mark.parametrize("quoi", ["fixe", "coulisse", "glissant", "ressort mou", "ressort raide"])
def test_entretoise_qui_tient_ou_non(quoi):
    """Ni le relâchement N, ni la direction que bloque l'appui d'en face, ni la raideur d'un ressort n'étaient lus : 0,573 au lieu de 1,30."""
    pts, barres, appuis = {"A": (0, 0, 0), "M": (0, 0, 4), "B": (0, 0, 8)}, [("P1", "A", "M", "HEA200"), ("P2", "M", "B", "HEA200")], {"A": _B3, "B": _HAUT}
    if "ressort" not in quoi:
        pts["N"] = (0, 3, 4)
        barres.append(("E", "M", "N", "HEA160", _ART | (dict(relache_i=["N", "My", "Mz"]) if quoi == "coulisse" else {})))
        appuis["N"] = ["dx", "dz", "ry"] if quoi == "glissant" else [*_B3, "ry"]
    m = _structure(pts, barres, appuis, [dict(point="B", fz=-420)])
    if "ressort" in quoi:
        m.appuis.append(Appui(point="M", ressorts={"dy": 1.0 if "mou" in quoi else 1e5}))
    x = _verif(m)["P1"]
    if quoi in ("fixe", "ressort raide"):
        assert x.taux < 0.7 and _ncr(x) == pytest.approx(_euler_z(4), rel=0.1)
    else:
        assert x.etat == "Non satisfait" and 0.9 * _euler_z(8) < _ncr(x) <= 1.002 * _euler_z(8)


@pytest.mark.parametrize("tete", ["rien", "bras", "appui selon x"])
def test_poteau_encastre_dont_la_tete_n_est_pas_tenue(tete):
    """HEA200 de 5 m, encastré au pied, 250 kN. Un bras sans charge en tête, ou un appui dans l'autre direction, le faisaient passer pour tenu : 0,394 au lieu de 1,131."""
    pts, barres, appuis = {"A": (0, 0, 0), "B": (0, 0, 5)}, [("P", "A", "B", "HEA200")], {"A": FX}
    if tete == "bras":
        pts["C"] = (0.5, 0, 5)
        barres.append(("K", "B", "C", "HEA200"))
    elif tete == "appui selon x":
        appuis["B"] = ["dx"]
    x = _verif(_structure(pts, barres, appuis, [dict(point="B", fz=-250)]))["P"]
    assert x.taux == pytest.approx(1.131, abs=2e-3) and _ncr(x) == pytest.approx(_euler_z(10), rel=1e-3)


@pytest.mark.parametrize("monte", [0.0, 0.05, 0.25])
def test_poutre_a_peine_brisee(monte):
    """Deux moitiés de poutre à 0,6° l'une de l'autre se « tenaient » entre elles : moment critique triplé, 0,781 au lieu de 1,86."""
    m = _structure({"A": (0, 0, 0), "M": (5, 0, monte), "B": (10, 0, 0)}, [("R1", "A", "M", "IPE300"), ("R2", "M", "B", "IPE300")], {"A": [*_B3, "rx"], "B": ["dy", "dz", "rx"]}, charges=[("R1", -6.0), ("R2", -6.0)])
    assert _verif(m)["R1"].taux == pytest.approx(1.862, rel=0.01)


def test_arc_sans_maintien_lateral():
    """Arc de 20 m en huit barres, tenu aux naissances seulement : chaque barre tenait sa voisine, et un taux de 0,31 cachait un αcr de 0,18."""
    n, f = 8, 4.0
    R = (100 + f * f) / (2 * f)
    pts = {f"N{k}": (R * math.sin(t), 0, R * math.cos(t) - (R - f)) for k in range(n + 1) for t in [math.asin(10 / R) * (2 * k / n - 1)]}
    m = _structure(pts, [(f"S{k}", f"N{k}", f"N{k + 1}", "HEA200") for k in range(n)], {"N0": [*_B3, "rx", "rz"], f"N{n}": [*_B3, "rx", "rz"]}, [dict(point=f"N{k}", fz=-60) for k in range(1, n)])
    m.options.charge_critique = True
    r = analyser(m, HEA, M)
    a = r.complements["alpha_cr"]["U"]
    v = verifier_modele(m, r, HEA, M)
    assert a < 1 and all(x.etat == "Non satisfait" and x.taux >= 0.9 / a for x in v.values())


def test_flambement_d_ensemble_jamais_au_dessus_de_l_exact():
    """Charge critique d'une barre d'après les points qui bougent, contre αcr·N de l'ossature entière (K + λ·Kg, autre module, quatre tronçons par barre), sur des cadres tirés au hasard : jamais au-dessus sur ces tirages. En dessous, jusqu'à 45 % : un poteau encastré y est compté comme articulé entre ses points."""
    rng, vus = np.random.default_rng(3), 0
    for _ in range(12):
        H, L, N1, N2 = rng.uniform(3, 7), rng.uniform(3, 9), rng.uniform(50, 400), rng.uniform(50, 400)
        m = _structure({"A": (0, 0, 0), "B": (0, 0, H), "C": (L, 0, H), "D": (L, 0, 0)}, [("P", "A", "B", "HEA200"), ("T", "B", "C", str(rng.choice(["HEA160", "HEA200"]))), ("Q", "D", "C", "HEA200")],
                       {"A": ["dx", "dz", "ry"] if rng.random() < 0.5 else ["dx", "dz"], "D": ["dx", "dz", "ry"]}, [dict(point="B", fz=-N1), dict(point="C", fz=-N2)])
        m.type_analyse = "plan"  # le flambement hors du plan, propre à chaque poteau, ne doit pas gouverner αcr
        m.options.charge_critique = True
        r = analyser(m, HEA, M)
        a, v = r.complements["alpha_cr"]["U"], verifier_modele(m, r, HEA, M)
        for b, n_ in (("P", N1), ("Q", N2)):
            if any("flambe vers" in t and "plan fort" in t for t in v[b].reserves):
                vus += 1
                assert _ncr(v[b], "z") == pytest.approx(_euler_z(H))  # hors du plan, un appui et un nœud sont supposés tenus
                assert 0.55 * a * n_ <= _ncr(v[b], "y") <= 1.001 * a * n_, (H, L, N1, N2)
    assert vus >= 8


def test_second_ordre_ne_compte_pas_le_balancement_deux_fois():
    """Au second ordre avec défaut d'aplomb, le balancement est dans les efforts (5.2.2(7)b) : la longueur reste celle de l'étage. Le flambement de deux pièces liées, lui, n'y est pas."""
    cadre = _structure({"A": (0, 0, 0), "B": (0, 0, 5), "C": (6, 0, 5), "D": (6, 0, 0)}, [("P", "A", "B", "HEA200"), ("T", "B", "C", "HEA200"), ("Q", "D", "C", "HEA200")],
                       {"A": [*_B3, "rz"], "D": [*_B3, "rz"], "B": ["dy"], "C": ["dy"]}, [dict(point="B", fz=-150), dict(point="C", fz=-150)])
    un = _verif(cadre)["P"]
    cadre.options.second_ordre, cadre.options.defaut_aplomb = True, 0.005
    deux = _verif(cadre)["P"]
    assert _ncr(un, "y") < 0.4 * _ncr(deux, "y") and not any("flambe vers" in t for t in deux.reserves)


def test_couple_partage_selon_le_gauchissement():
    """IPE300 de 8 m entre fourches, 3 kN.m au quart, gauchissement empêché du côté du couple : taux de 0,904 par solve_bvp. L'analyse, qui ignore le gauchissement, partageait le couple autrement : 0,761."""
    m = _structure({"A": (0, 0, 0), "B": (8, 0, 0)}, [("P1", "A", "B", "IPE300")], {"A": [*_B3, "rx"], "B": ["dy", "dz", "rx"]}, deversement="empeche")
    m.charges_barres = [ChargeBarre(cas="G", barre="P1", genre="moment", direction="x", q1=3.0, a=2.0)]
    c = {z.code: z for z in _verif(m)["P1"].controles}["torsion_gauchissement"]
    assert c.taux == pytest.approx(0.904, abs=4e-3)


def test_incomplet_montre_partout_ou_un_profile_est_choisi():
    """Une poutre de roulement allégée par l'optimiseur était dite « Contrôles satisfaits », et une barre « Partiel » manquait à la conclusion de la note."""
    from charpente.domaine.qualification import Controle
    from charpente.structure.verification import CALCULES, VerificationBarre, bilan

    c = lambda **k: Controle("x", "X", "1", **k)  # noqa: E731
    x = VerificationBarre("R", "HEB300", "Incomplet", 0.9, controles=[c(taux=0.9), Controle("galets", "Galets", "2", None, motif="non programmé")])
    assert x.etat_calculable == CALCULES != "Contrôles satisfaits" and "Galets : non programmé" in x.manque
    y = VerificationBarre("S", "HEB300", "Partiel", 0.9, controles=[c(taux=0.9, partiel="méthode non validée")])
    assert y.etat_calculable == CALCULES and any("PARTIELLE" in t and "S" in t for t in bilan({"S": y}))
    z = VerificationBarre("T", "HEB300", "Incomplet", 0.9, controles=[c(taux=None, motif="donnée absente")])
    assert z.etat_calculable == "Incomplet"


def test_deux_ponts_dont_un_seul_rail_decrit():
    """Le second pont n'a pas décrit son rail : sa torsion n'est pas posée, et la barre ne doit pas passer pour contrôlée à ce titre."""
    from test_ponts import avec_pont, halle

    from charpente.structure import equipements as eq
    from charpente.structure.verification import _galets

    m = avec_pont(avec_pont(halle(1), hauteur_rail=50.0, excentrement=12.5), "PR2")
    from test_ponts import P as PP

    eq.generer(m, "PR1", PP, M)
    assert set(_galets(m).values()) == {False}
    m.equipements[1].donnees |= {"hauteur_rail": 50.0, "excentrement": 12.5}
    assert set(_galets(m).values()) == {True}


def test_ferme_bien_tenue_sans_fausse_alerte():
    """Hall à fermes de démonstration : les âmes poussent le pied de ferme de côté, mais la membrure tendue le retient. Sans compter les barres tendues, le mode d'ensemble tombait à 1,5 fois les charges."""
    import gzip
    import json
    from pathlib import Path

    from charpente.structure import maintiens_reels
    from charpente.structure.pieces_continues import Pieces

    cat = {x["cle"]: x["caracteristiques"] for x in bib.lignes()}
    m = ModeleStructure.model_validate(json.loads(gzip.decompress((Path(__file__).parents[1] / "demonstrations/0.17.2/EXEMPLE-3.modele.json.gz").read_bytes()))["modele"])
    m.combinaisons = [c for c in m.combinaisons if c.type == "ELU"][::20]
    r = analyser(m, cat, M)
    assert maintiens_reels.chercher(m, r, Pieces(m, r, cat), cat, M, r.sources("ELU")).appels == {}


# ------------------------------------------------ troisième relecture : les corrections elles-mêmes


def test_balancement_ne_cache_pas_le_flambement_de_deux_poteaux_lies():
    """Second ordre avec défaut d'aplomb : le premier mode, un balancement déjà dans les efforts, masquait le second, où les deux poteaux flambent ensemble. 0,451 au lieu de 1,08."""
    pts = {"A": (0, 0, 0), "M": (0, 0, 4), "B": (0, 0, 8), "C": (0, 3, 0), "N": (0, 3, 4), "D": (0, 3, 8)}
    b = [("P1", "A", "M", "HEA200"), ("P2", "M", "B", "HEA200"), ("Q1", "C", "N", "HEA200"), ("Q2", "N", "D", "HEA200"), ("E", "M", "N", "HEA160", _ART), ("T", "B", "D", "HEA160", _ART)]
    m = _structure(pts, b, {"A": _B3, "C": _B3, "B": ["dx", "rz"], "D": ["dx", "rz"]}, [dict(point="B", fz=-330), dict(point="D", fz=-330)], second=True)
    m.appuis[2].ressorts = {"dy": 115.0}  # balance à 1,39 fois les charges ; les deux poteaux ensemble, à 1,31
    m.options.defaut_aplomb, m.options.direction_aplomb = 0.005, "+Y"
    x = _verif(m)["P1"]
    assert x.etat == "Non satisfait" and _ncr(x) <= 1.001 * _euler_z(8)


@pytest.mark.parametrize("sens, allonge", [("+X", "z"), ("+Y", "y")])
def test_defaut_d_aplomb_dans_une_direction_ne_couvre_pas_l_autre(sens, allonge):
    """Cadre de 6 x 6 x 4 m qui balance dans les deux directions. Penché selon X, il était dit tenu selon Y : 0,457 au lieu de 1,1."""
    pts = {f"{k}{n}": (x, y, 4.0 * (k == "B")) for n, (x, y) in enumerate(((0, 0), (6, 0), (6, 6), (0, 6)), 1) for k in "AB"}
    m = _structure(pts, [*((f"P{n}", f"A{n}", f"B{n}", "HEA200") for n in range(1, 5)), *((f"T{n}", f"B{n}", f"B{n % 4 + 1}", "HEA200") for n in range(1, 5))], {f"A{n}": [*_B3, "rz"] for n in range(1, 5)}, [dict(point=f"B{n}", fz=-150) for n in range(1, 5)], second=True)
    m.options.defaut_aplomb, m.options.direction_aplomb = 0.005, sens
    x = _verif(m)["P1"]
    dit = [t for t in x.reserves if "se déplacer" in t]
    assert len(dit) == 1 and f"Lcr,{allonge}" in dit[0] and not any("tient assez" in t for t in x.reserves)


@pytest.mark.parametrize("k", [500.0, 1000.0, 2000.0])
def test_console_au_pied_souple(k):
    """Lcr = 2·L suppose un encastrement parfait. HEA200 de 5 m, 150 kN, pied à ressort de rotation : 0,678 et « Contrôles satisfaits » pour un αcr de 0,81."""
    m = _structure({"A": (0, 0, 0), "B": (0, 0, 5)}, [("P", "A", "B", "HEA200")], {}, [dict(point="B", fz=-150)])
    m.appuis = [Appui(point="A", bloques=[*_B3, "rz"], ressorts={"rx": k, "ry": k})]
    m.options.charge_critique = True
    r = analyser(m, HEA, M)
    x = verifier_modele(m, r, HEA, M)["P"]
    assert _ncr(x) <= 1.001 * 150 * r.complements["alpha_cr"]["U"]


@pytest.mark.parametrize("a, b, N", [(5.0, 2.5, 350.0), (4.0, 1.5, 400.0), (4.0, 4.0, 140.0)])
def test_poteau_qui_depasse_son_dernier_point_tenu(a, b, N):
    """La partie libre était comptée encastrée au point tenu, alors qu'elle y tourne avec la travée du dessous, elle-même comprimée."""
    m = _structure({"A": (0, 0, 0), "M": (0, 0, a), "B": (0, 0, a + b)}, [("P1", "A", "M", "HEA200"), ("P2", "M", "B", "HEA200")], {"A": [*_B3, "rz"], "M": ["dx", "dy"]}, [dict(point="B", fz=-N)])
    m.options.charge_critique = True
    r = analyser(m, HEA, M)
    x = verifier_modele(m, r, HEA, M)["P2"]
    assert 0.8 * N * r.complements["alpha_cr"]["U"] <= _ncr(x) <= 1.001 * N * r.complements["alpha_cr"]["U"]


def test_pignon_sans_arbaletrier_refuse():
    """Arbalétriers du dernier portique absents, pannes et poteaux encore là : la dernière travée disparaissait, 172,8 kN de neige au lieu de 230,4."""
    from charpente.structure import climat

    m = _halle([3, 3, 3])
    m.barres = [b for b in m.barres if b.id not in ("BF3", "FC3")]
    with pytest.raises(ec.DonneesInvalides, match="arbalétriers ne portent que"):
        climat.generer(m, climat.Reglages(sk=1.0, porteurs="arbaletriers", origine="Essai"))


def test_glissement_toutes_les_compositions():
    """La recherche ajoutait les actions une à une et s'arrêtait avant la pire composition : H/V = 0,826 au lieu de 0,946, trouvé ici en les essayant toutes."""
    import itertools

    from charpente.structure import combinaisons as cb
    from charpente.structure import equilibre

    cat = lambda p: next(k for k in cb.PSI if k.startswith(p))  # noqa: E731
    F = {"V": ("Vent", cat("Vent"), (13.9, -5.67, -35.73)), "N": ("Neige", "Neige, altitude > 1000 m", (2.44, 24.73, -46.06)), "P1": ("Exploitation", cb.PONT, (27.49, -3.1, -4.34)), "P2": ("Exploitation", cb.PONT, (8.54, 31.72, 3.2)),
         "B": ("Exploitation", cat("B"), (-3.31, -31.92, 14.52)), "H": ("Exploitation", cat("H"), (31.18, 4.03, -7.16))}
    coins = {"A": (0, 0), "B": (6, 0), "C": (6, 6), "D": (0, 6)}
    m = ModeleStructure(type_analyse="espace", points=[Point(id=f"{k}{z}", x=x, y=y, z=5 * z) for k, (x, y) in coins.items() for z in (0, 1)], barres=[Barre(id=k, i=k + "0", j=k + "1", profil="IPE300", materiau="S235") for k in coins],
                        appuis=[Appui(point=k + "0", bloques=["dx", "dy", "dz"]) for k in coins], cas=[CasCharge(id="G"), *(CasCharge(id=k, nature=n, categorie=c) for k, (n, c, _) in F.items())],
                        charges_points=[ChargePoint(cas="G", point="A1", fz=-100), *(ChargePoint(cas=k, point="B1", fx=f[0], fy=f[1], fz=f[2]) for k, (*_, f) in F.items())])
    r, pire = cb.reglages(m), 0.0
    for lot in itertools.product((None, "V"), (None, "N"), (None, "P1", "P2"), (None, "B"), (None, "H")):  # un seul pont à la fois ; toiture jamais avec la neige ni le vent (EN 1991-1-1, 3.3.2)
        ici = [k for k in lot if k]
        if "H" in ici and {"V", "N"} & set(ici):
            continue
        for d in ici:
            T = np.array([0, 0, -90.0]) + sum((r.gamma_pont if F[k][1] == cb.PONT else r.gamma_q) * (1 if k == d else r.psi[F[k][1]][0]) * np.array(F[k][2]) for k in ici)
            pire = max(pire, math.hypot(*T[:2]) / -T[2])
    assert pire == pytest.approx(0.946, abs=1e-3)
    assert max(g.frottement for g in equilibre.controler(m, dict.fromkeys("ABCD", 0.0)).glissements) == pytest.approx(pire, rel=1e-6)


@pytest.mark.parametrize("N", [8.0, 30.0])
def test_ferme_courante_non_refusee(N):
    """Ferme de 18 m, membrure haute tenue à chaque panne, membrure basse tendue et libre en travers. Sans l'effet de la traction, les montants étaient refusés à 3,3 et 12,5 au lieu de 0,21 et 0,79. Les diagonales et les montants restent entre leurs nœuds."""
    n, h, L = 6, 1.8, 3.0
    pts = {f"S{i}": (i * L, 0, h) for i in range(n + 1)} | {f"I{i}": (i * L, 0, 0) for i in range(n + 1)}
    b = [(f"M{c}{i}", f"{c}{i}", f"{c}{i + 1}", "HEA120") for c in "SI" for i in range(n)] + [(f"V{i}", f"S{i}", f"I{i}", "CHS60.3X3.2H", _ART) for i in range(n + 1)]
    b += [(f"D{i}", *((f"S{i}", f"I{i + 1}") if i < n / 2 else (f"I{i}", f"S{i + 1}")), "CHS60.3X3.2H", _ART) for i in range(n)]
    a = {"S0": [*_B3, "rx", "rz"], f"S{n}": ["dy", "dz", "rx"], "I0": ["dy"], f"I{n}": ["dy"]} | {f"S{i}": ["dy"] for i in range(1, n)}
    cat = HEA | P
    m = _structure(pts, b, a, [dict(point=f"S{i}", fz=-N) for i in range(1, n)])
    v = verifier_modele(m, analyser(m, cat, M), cat, M)
    assert all(_ncr(v[f"V{i}"]) == pytest.approx(math.pi**2 * 210e6 * 23.47e-8 / h**2, rel=0.03) for i in range(1, n)), {k: (x.etat, x.taux) for k, x in v.items()}
    assert N > 8 or all(x.etat == "Contrôles satisfaits" for x in v.values())


def _portique(*combinaisons):
    """Portique articulé en pied, 5 m sur 6, tenu hors de son plan. Une combinaison : charge en tête de chaque poteau, poussée."""
    m = _structure({"A": (0, 0, 0), "B": (0, 0, 5), "C": (6, 0, 5), "D": (6, 0, 0)}, [("P1", "A", "B", "HEA200"), ("T", "B", "C", "IPE300"), ("P2", "D", "C", "HEA200")], {"A": [*_B3, "rx", "rz"], "D": [*_B3, "rx", "rz"], "B": ["dy"], "C": ["dy"]})
    m.cas = [CasCharge(id=f"K{i}") for i in range(len(combinaisons))]
    m.charges_points = [ChargePoint(cas=f"K{i}", point=p, fz=-v, fx=f) for i, (a, b, h) in enumerate(combinaisons) for p, v, f in (("B", a, h), ("C", b, 0.0))]
    m.combinaisons = [Combinaison(id=f"U{i}", facteurs={f"K{i}": 1.0}, origine="Essai") for i in range(len(combinaisons))]
    return m


def test_une_combinaison_de_plus_ne_baisse_jamais_un_taux():
    """Ncr était le αcr de la combinaison la plus sévère, fois l'effort normal de la plus chargée : 0,834 devenait 0,687 en ajoutant deux combinaisons, et un refus à 1,05 devenait une acceptation."""
    seule, avec = (_verif(_portique(*q)) for q in ([(200, 200, 12)], [(200, 200, 12), (330, 5, 0), (5, 330, 0)]))
    for b in ("P1", "P2"):
        x, y = ({c.code: c for c in v[b].controles} for v in (seule, avec))
        assert y["interaction_stabilite"].source == "U0" and y["interaction_stabilite"].taux == pytest.approx(x["interaction_stabilite"].taux, rel=1e-9)
        assert all(y[c].taux >= x[c].taux * (1 - 1e-9) for c in ("flambement_y", "flambement_z", "interaction_stabilite"))


def test_noeuds_fixes_au_sens_de_5_2_1_sans_fausse_alerte():
    """Le seuil de 10 était comparé à un αcr où entrait déjà le flambement propre du poteau : avec un appui douze fois plus raide qu'il ne faut, le poteau était dit déplaçable, et 28 poteaux d'un immeuble contreventé « Incomplet »."""
    m = _structure({"A": (0, 0, 0), "M": (0, 0, 4), "B": (0, 0, 8)}, [("P1", "A", "M", "HEA200"), ("P2", "M", "B", "HEA200")], {"A": [*_B3, "rz"], "B": ["dx", "dy"]}, [dict(point="B", fz=-400)])
    m.appuis.append(Appui(point="M", bloques=["dx"], ressorts={"dy": 12 * 2 * 400 / 4}))  # bielles de 4 m : α = k·a / (2·N) = 12, sans compter la raideur du poteau
    m.options.charge_critique = True
    r = analyser(m, HEA, M)
    x = verifier_modele(m, r, HEA, M)["P1"]
    assert x.etat == "Contrôles satisfaits" and _ncr(x) == pytest.approx(_euler_z(4)) and any("tient assez" in t for t in x.reserves)
    assert r.complements["alpha_cr"]["U"] * 400 == pytest.approx(_euler_z(4), rel=0.01)  # l'ossature entière le confirme


def test_defaut_d_aplomb_de_biais_ne_couvre_aucun_plan():
    """Poteaux tournés de 45° : penché selon X, le cadre ne l'est que de 70 % dans chacun des deux plans de la barre. Les deux étaient dits couverts."""
    pts = {f"{k}{n}": (x, y, 4.0 * (k == "B")) for n, (x, y) in enumerate(((0, 0), (6, 0), (6, 6), (0, 6)), 1) for k in "AB"}
    m = _structure(pts, [*((f"P{n}", f"A{n}", f"B{n}", "HEA200", dict(angle=45.0)) for n in range(1, 5)), *((f"T{n}", f"B{n}", f"B{n % 4 + 1}", "HEA200") for n in range(1, 5))], {f"A{n}": [*_B3, "rz"] for n in range(1, 5)},
                   [dict(point=f"B{n}", fz=-150) for n in range(1, 5)], second=True)
    m.options.defaut_aplomb, m.options.direction_aplomb = 0.005, "+X"
    x = _verif(m)["P1"]
    assert sum("se déplacer" in t for t in x.reserves) == 2


def test_poteau_peu_charge_ne_dit_pas_que_l_ossature_tient():
    """Cadre qui balance à 1,9 fois ses charges : du poteau presque sans charge, on lisait que « leur flambement d'ensemble dépasse 10 fois les charges »."""
    x = _verif(_portique((400, 4, 0)))
    dits = [t for t in x["P2"].reserves if "non saisies" in t]
    assert any("flambe vers" in t for t in x["P1"].reserves) and not any("plan fort" in t or "Lcr,y" in t and "tient assez" in t for t in x["P2"].reserves) and any("n'est pas la cause" in t for t in dits)


def test_compte_des_modes_par_l_inertie():
    """Modes d'ensemble au-dessus d'un seuil : compte par les pivots, puis recherche par itérations, contre toutes les valeurs propres de la matrice pleine."""
    import scipy.linalg as la

    from charpente.structure import maintiens_reels as mr
    from charpente.structure.pieces_continues import Pieces

    pts = {f"N{i}{j}{k}": (6.0 * i, 6.0 * j, 4.0 * k) for i in range(3) for j in range(2) for k in range(3)}
    b = [(f"P{i}{j}{k}", f"N{i}{j}{k}", f"N{i}{j}{k + 1}", "HEA200") for i in range(3) for j in range(2) for k in range(2)]
    b += [(f"X{i}{j}{k}", f"N{i}{j}{k}", f"N{i + 1}{j}{k}", "IPE300") for i in range(2) for j in range(2) for k in (1, 2)] + [(f"Y{i}{k}", f"N{i}0{k}", f"N{i}1{k}", "HEA160") for i in range(3) for k in (1, 2)]
    m = _structure(pts, b, {f"N{i}{j}0": [*_B3, "rz"] for i in range(3) for j in range(2)}, [dict(point=f"N{i}{j}2", fz=-100.0 - 30 * i) for i in range(3) for j in range(2)])
    r, vus = analyser(m, HEA, M), []
    brut = mr._Ossature.modes
    with pytest.MonkeyPatch.context() as q:
        q.setattr(mr._Ossature, "modes", lambda o, n, s: vus.append((o, n)) or brut(o, n, s))
        mr.chercher(m, r, Pieces(m, r, HEA), HEA, M, ["U"])
    o, n = vus[0]
    exacts = np.sort(la.eigh((o.B.toarray() * n) @ o.B.toarray().T, o.K.toarray(), eigvals_only=True))[::-1]
    for s in (0.5 * (exacts[0] + exacts[1]), 0.5 * (exacts[2] + exacts[3]), 0.5 * (exacts[6] + exacts[7]), 2 * exacts[0]):
        trouves = [x[0] for x in o.modes(n, s)]
        assert o.plein and trouves == pytest.approx(list(exacts[exacts > s]), rel=1e-4)


def _poteau_et_bielles(N, second=False, H=40.0, n=5, N0=20.0):
    """Un poteau encastré, peu chargé, tient seul n poteaux articulés qui portent chacun N. Chaque bielle le pousse de N·Δ/h : αcr exact (poteau de raideur K en tête, effort négligé) = K·h / (n·N)."""
    pts = {f"{k}{i}": (6.0 * i, 0, 5.0 * (k == "B")) for i in range(n + 1) for k in "AB"}
    b = [("P0", "A0", "B0", "HEB240"), *((f"P{i}", f"A{i}", f"B{i}", "HEB200", _ART) for i in range(1, n + 1)), *((f"T{i}", f"B{i - 1}", f"B{i}", "HEA160", _ART) for i in range(1, n + 1))]
    a = {"A0": FX, **{f"A{i}": [*_B3, "rz"] for i in range(1, n + 1)}, **{f"B{i}": ["dy"] for i in range(n + 1)}}
    return _structure(pts, b, a, [dict(point="B0", fz=-N0, fx=H), *(dict(point=f"B{i}", fz=-N) for i in range(1, n + 1))], second=second)


def test_poteau_peu_charge_qui_retient_l_ossature():
    """Son effort normal est faible : il gardait ses moments du premier ordre, sans amplification. αcr = 1,29 : 0,874 « Contrôles satisfaits » au premier ordre, 3,78 au second."""
    x, y = (_verif(_poteau_et_bielles(430.0, second=s))["P0"] for s in (False, True))
    c = next(c for c in x.controles if c.code == "second_ordre")
    assert x.etat == "Incomplet" and c.taux is None and "Second ordre" in c.motif and y.etat == "Non satisfait" and y.taux > 3
    assert all(c.code != "second_ordre" for c in y.controles)


@pytest.mark.parametrize("N, H", [(100.0, 25.0), (150.0, 20.0)])
def test_efforts_amplifies_contre_le_second_ordre(N, H):
    """1 / (1 - 1/αcr) sur le poteau qui retient l'ossature, contre l'analyse au second ordre du même modèle. αcr contre K·h / ΣN, avec K = 3·E·Iy / h³."""
    x, y = (_verif(_poteau_et_bielles(N, second=s, H=H, N0=0.04 * N))["P0"] for s in (False, True))
    c = next(c for c in x.controles if c.code == "second_ordre")
    acr = 3 * 210e6 * HEA["HEB240"]["Iy"]["valeur"] * 1e-8 / 25 / (5.04 * N)
    assert x.etat == "Contrôles satisfaits" and c.valeurs["αcr"][0] == pytest.approx(acr, rel=0.05) and c.valeurs["αcr"][0] < acr
    assert y.taux <= c.taux <= 1.06 * y.taux, (c.taux, y.taux)


def test_barre_sans_effort_dans_une_ossature_souple():
    """Traverse sans aucun effort d'un cadre dont αcr est entre 3 et 10 : rien à amplifier. La vérification de tout le modèle s'arrêtait sur une erreur."""
    m = _portique((100, 100, 0))
    v = _verif(m)
    assert set(v) == {"P1", "T", "P2"} and all(c.code != "second_ordre" for c in v["T"].controles) and any("flambe vers" in t for t in v["P1"].reserves)


def _deux_poutres(contreventees: bool):
    """Deux IPE 300 de 12 m sur fourches, liées par trois pannes articulées ; avec ou sans diagonales entre elles."""
    pts = {f"{c}{k}": (3.0 * k, 4.0 * (c == "B"), 0) for c in "AB" for k in range(5)}
    b = [(f"{c}P{k}", f"{c}{k}", f"{c}{k + 1}", "IPE300") for c in "AB" for k in range(4)] + [(f"L{k}", f"A{k}", f"B{k}", "HEA160", _ART) for k in range(1, 4)]
    if contreventees:
        b += [(f"X{k}", i, j, "HEA160", _ART) for k, (i, j) in enumerate((("A0", "B1"), ("B1", "A2"), ("A2", "B3"), ("B3", "A4")))]
    a = {f"{c}{k}": [*_B3, "rx"] if k == 0 else ["dy", "dz", "rx"] for c in "AB" for k in (0, 4)}
    return _structure(pts, b, a, [dict(point=f"{c}{k}", fz=-20) for c in "AB" for k in (1, 2, 3)])


def test_poutres_liees_entre_elles_versent_ensemble():
    """Longueur de déversement prise entre les pannes, que rien ne tient en travers : « Contrôles satisfaits » à 0,97 pour un moment presque trois fois supérieur au moment critique de l'ensemble."""
    from charpente.structure import maintiens_reels as mr
    from charpente.structure.pieces_continues import Pieces

    m = _deux_poutres(False)
    r = analyser(m, HEA, M)
    alpha = mr.deversements(m, r, Pieces(m, r, HEA), HEA, M, ["U"])["AP1"][0]
    c = HEA["IPE300"]
    M0 = math.pi / 12 * math.sqrt(210e6 * c["Iz"]["valeur"] * 1e-8 * 210e6 / 2.6 * c["It"]["valeur"] * 1e-8)  # 12 m, moment uniforme, gauchissement libre
    assert alpha * 120 == pytest.approx(1.15 * M0, rel=0.05)  # C1 : 1,13 pour une charge répartie, 1,35 au milieu ; Mmax = 30·6 - 20·3 = 120 kN.m
    x = verifier_modele(m, r, HEA, M)["AP1"]
    assert x.etat == "Incomplet" and any(z.code == "maintien_lateral" and "verser ensemble" in z.motif for z in x.controles)
    assert _verif(_deux_poutres(True))["AP1"].etat == "Contrôles satisfaits"


def test_assemblage_et_semelle_sous_premier_ordre_insuffisant():
    """αcr entre 3 et 10 : les efforts transmis grandissent au second ordre. L'assemblage et la semelle étaient contrôlés avec ceux du premier, sans un mot."""
    from charpente.structure import maintiens_reels as mr

    m = _portique((200, 200, 12))
    r = analyser(m, HEA, M)
    q = mr.premier_ordre_insuffisant(m, r, HEA, M)
    assert set(q) == {"P1", "P2", "T"} and all(1 < a < 10 for a, _ in q.values())
    c = mr.controle_second_ordre(*q["P1"])
    assert c.taux is None and "Second ordre" in c.motif
    m.options.second_ordre = True
    assert mr.premier_ordre_insuffisant(m, analyser(m, HEA, M), HEA, M) == {}


def test_attaches_ou_les_sources_se_contredisent():
    """Platine articulée au-delà de 0,8·n·Fv,Rd (SCI P358, contre l'exemple du JRC) : partielle. Profilé en U attaché par l'âme : l'excentricité n'est pas calculée, jamais satisfaisant."""
    from charpente.sections import bibliotheque as bib
    from charpente.structure.verification import acier_du_catalogue

    S235, K, b = acier_du_catalogue("S235", M["S235"], 10), ec.Coefficients(1.0, 1.0, 1.25, "x"), ea.Boulon(16, "4.6")
    poutre = section_du_catalogue("IPE300", HEA["IPE300"])
    p = ea.PlatineArticulee(130, 140, 8, 2, 35, 60, 80, b, 3, S235)
    codes = lambda V: {c.code: c for c in ea.platine_articulee(p, poutre, S235, 10.0, S235, K, V)}  # noqa: E731
    assert "boulons_p358" not in codes(95e3) and codes(100e3)["boulons_p358"].etat == "partiel" and codes(100e3)["boulons"].taux < 1
    upe = section_du_catalogue("UPE120", next(x["caracteristiques"] for x in bib.lignes() if x["cle"] == "UPE120"))
    for N in (-20e3, 20e3):
        c = next(c for c in ea.gousset(ea.Gousset(10.0, 200.0, 2, 40.0, 60.0, 30.0, b, S235, 4.0, 200.0), upe, S235, K, N) if c.code == "attache_excentree")
        assert c.taux is None and "centre de gravité" in c.motif


def test_beton_sous_tout_l_effort_tranchant():
    """Pied comprimé à 100 kN, 60 kN de tranchant : les tiges n'en reprennent que 40 après frottement (EN 1993-1-8, 6.2.2), mais le béton se contrôle avec 60, l'EN 1992-4 ne comptant pas le frottement."""
    from charpente.normes import ancrages_beton as ab
    from charpente.normes.ec3_barres import Acier, Coefficients

    k, s, ac = Coefficients(), _sec("HEB200"), Acier("S235", 235, 360)
    p = ea.PiedPoteau(420, 420, 30, ac, 25, tiges=4, d_tige=22, fub_tige=800, fyb_tige=640, entraxe=320, pince=50, ecart=240, a=8, beton=ab.Beton(25, 500, 70, 22, 300, 300, 1000, True, True))
    vus = []
    with pytest.MonkeyPatch.context() as q:
        brut = ab.groupe_cisaille
        q.setattr(ab, "groupe_cisaille", lambda b, g, As, fy, fu, V, *a: vus.append(V) or brut(b, g, As, fy, fu, V, *a))
        cs = {c.code: c for c in ea.pied_poteau(p, s, ac, k, -100e3, V=60e3)}
    assert set(vus) == {60e3} and cs["cisaillement"].valeurs["part des tiges"][0] == pytest.approx(40)
