"""Flexion, torsion et stabilité : ce que voit chacun des trois moyens du logiciel, phénomène par phénomène.

1. Second ordre (P-Δ et P-δ) : effet des efforts normaux seulement.
2. Grands déplacements : élément corotationnel à six degrés de liberté par nœud.
3. EN 1993-1-1, 6.3 : vérification barre par barre, avec gauchissement, défauts et plasticité.

Les valeurs attendues viennent de formules publiées, écrites ici, ou d'OpenSees (outils/validation/flexion_torsion_opensees.py)."""

import json
from pathlib import Path

import numpy as np
import pytest
from test_etages import M, P

from charpente.normes import deversement
from charpente.normes import ec3_barres as ec
from charpente.sections import bibliotheque as bib
from charpente.structure.grands_deplacements import ChargeLimite
from charpente.structure.modele import Appui, Barre, CasCharge, ChargeBarre, ChargePoint, Combinaison, ModeleStructure, OptionsAnalyse, Point
from charpente.structure.resultats import analyser
from charpente.structure.verification import verifier_modele

E, G = 210e6, 81e6  # kN/m²
v = lambda a, u: {"valeur": a, "unite": u}  # noqa: E731
MAT = {"M": {"E": v(210000, "MPa"), "G": v(81000, "MPa")}}
B, H, L = 0.01, 0.2, 3.0
IZ, IY, IT = H * B**3 / 12, B * H**3 / 12, H * B**3 / 3 * (1 - 0.63 * B / H)
S = np.sqrt(E * IZ * G * IT)  # √(EIz·GIt) du plat 200 x 10 : ni gauchissement, ni effet sensible de la courbure avant déversement (Iz/Iy = 1/400)
TOUT, FOURCHE, GLISSE = ["dx", "dy", "dz", "rx", "ry", "rz"], ["dx", "dy", "dz", "rx"], ["dy", "dz", "rx"]


def section(A, Iy, Iz, It):
    return {"A": v(A * 1e4, "cm²"), "Iy": v(Iy * 1e8, "cm⁴"), "Iz": v(Iz * 1e8, "cm⁴"), "It": v(It * 1e8, "cm⁴"), "masse": v(0, "kg/m")}


SEC = {"PLAT": section(B * H, IY, IZ, IT), "TUBE": section(30e-4, 600e-8, 600e-8, 1200e-8)}


def structure(points, barres, appuis, noeuds=(), charges=(), profil="PLAT", option="grands_deplacements"):
    return ModeleStructure(type_analyse="espace", points=[Point(id=i, x=c[0], y=c[1], z=0) for i, c in points.items()], barres=[Barre(id=f"{i}{j}", i=i, j=j, profil=profil, materiau="M") for i, j in barres],
                           appuis=[Appui(point=p, bloques=b) for p, b in appuis.items()], cas=[CasCharge(id="G", nature="Permanente")], charges_points=[ChargePoint(cas="G", **c) for c in noeuds],
                           charges_barres=[ChargeBarre(cas="G", barre=b, q1=q, q2=q) for b, q in charges], combinaisons=[Combinaison(id="E", facteurs={"G": 1}, origine="Essai")], options=OptionsAnalyse(**{option: True}))


def poutre(appuis, noeuds=(), charges=(), l=L, **k):
    return structure({"A": (0, 0), "C": (l / 2, 0), "B": (l, 0)}, ["AC", "CB"], appuis, noeuds, charges, **k)


def bout(m, sec=SEC, mat=MAT, p="B"):
    r = analyser(m, sec, mat)
    return np.array(r.deplacement_noeuds("E")[r.points.index(p)])


# ------------------------------------------------ ce que voient les grands déplacements


@pytest.mark.parametrize("theta", [0.1, 1.0, 2.5])
def test_torsion_uniforme(theta):
    """θ = T·L/GIt, jusqu'à 143° : bout guidé, qui tourne seulement sur l'axe."""
    d = bout(poutre({"A": TOUT, "B": ["dy", "dz", "ry", "rz"]}, [dict(point="B", mx=G * 1200e-8 * theta / L)], profil="TUBE"))
    assert d[3] == pytest.approx(theta, rel=1e-8) and abs(d[0]) < 1e-12


DEVERSEMENT = {  # charges critiques de Timoshenko et Gere, Theory of Elastic Stability, chapitre 6, section sans gauchissement
    "moment uniforme": (np.pi * S / L, lambda P: poutre({"A": FOURCHE, "B": GLISSE}, [dict(point="A", my=P), dict(point="B", my=-P)])),
    "charge répartie": (28.3 * S / L**2, lambda P: poutre({"A": FOURCHE, "B": GLISSE}, charges=[("AC", -P / L), ("CB", -P / L)])),
    "charge au milieu": (16.94 * S / L**2, lambda P: poutre({"A": FOURCHE, "B": GLISSE}, [dict(point="C", fz=-P)])),
    "console": (4.013 * S / L**2, lambda P: poutre({"A": TOUT}, [dict(point="B", fz=-P)])),
}


@pytest.mark.parametrize("cas", DEVERSEMENT)
def test_deversement_elastique(cas):
    """Barre parfaitement droite : l'équilibre est rendu à 98 % de la charge critique, refusé au-delà, et la part supportée est la charge critique. Le refus nomme le déversement."""
    critique, faire = DEVERSEMENT[cas]
    assert np.isfinite(bout(faire(0.98 * critique))).all()
    with pytest.raises(ChargeLimite, match="déversement") as e:
        bout(faire(1.3 * critique))
    assert 1.3 * e.value.part == pytest.approx(1, abs=0.006)


def test_flambement_d_euler_n_est_pas_dit_deversement():
    with pytest.raises(ChargeLimite, match="stabilité") as e:
        bout(poutre({"A": FOURCHE, "B": GLISSE}, [dict(point="B", fx=-1.3 * np.pi**2 * E * IZ / L**2)]))
    assert "déversement" not in str(e.value) and 1.3 * e.value.part == pytest.approx(1, abs=0.01)


REFERENCE = json.loads((Path(__file__).parent / "reference_opensees_flexion_torsion.json").read_text("utf-8"))


@pytest.mark.parametrize("part, ecart", [("0.5", 0.001), ("0.9", 0.005)])
def test_console_avant_deversement_contre_opensees(part, ecart):
    """Charge verticale, et un centième de travers : 31 mm de côté à mi-charge, 175 mm à 90 %."""
    P = float(part) * REFERENCE["Pcr"]
    d, ref = bout(poutre({"A": TOUT}, [dict(point="B", fz=-P, fy=P / 100)])), np.array(REFERENCE["plat"][part])
    assert np.abs(d - ref).max() < ecart * np.abs(ref).max()


def test_apres_deversement_aucun_resultat():
    """OpenSees suit la barre renversée : 1,3 m de côté à 1,3 fois la charge critique. Le logiciel s'arrête avant : il refuse, sans rendre cet état."""
    P = 1.3 * REFERENCE["Pcr"]
    assert REFERENCE["plat"]["1.3"][1] > 1.3
    with pytest.raises(ChargeLimite, match="équilibre stable"):
        bout(poutre({"A": TOUT}, [dict(point="B", fz=-P, fy=P / 100)]))


@pytest.mark.parametrize("profil", ["tube", "plat"])
def test_console_en_l_contre_opensees(profil):
    """La branche encastrée est tordue par l'autre. Les grands déplacements retrouvent OpenSees ; le second ordre P-Δ, sans couplage, ne voit aucun déplacement horizontal."""
    x = REFERENCE["equerre"][profil]
    faire = lambda o: bout(structure({"A": (0, 0), "C": (2, 0), "B": (2, 1.5)}, ["AC", "CB"], {"A": TOUT}, [dict(point="B", fz=-x["charge"])], profil=profil.upper(), option=o))  # noqa: E731
    ref = np.array(x["u"])
    d, pd = faire("grands_deplacements"), faire("second_ordre")
    assert np.abs(d[:3] - ref[:3]).max() < 2e-4 * np.abs(ref[:3]).max()
    assert np.abs(pd[:2]).max() < 1e-12 and np.abs(pd[:3] - ref[:3]).max() > 0.03 * np.abs(ref[:3]).max()


@pytest.mark.parametrize("P, attendu", [(300.0, (58.84, 22.33, 40.08)), (600.0, (47.23, 15.79, 53.37))])
def test_coude_de_45_degres(P, attendu):
    """Flexion, torsion et traction couplées (Bathe et Bolourchi, 1979). Position du bout publiée par Simo et Vu-Quoc, 1986. Huit cordes droites remplacent l'arc : 1 % de la longueur."""
    n, R = 8, 100.0
    pts = {f"P{i}": (R * np.sin(np.pi / 4 * i / n), R * (1 - np.cos(np.pi / 4 * i / n))) for i in range(n + 1)}
    m = structure(pts, [], {"P0": TOUT}, [dict(point=f"P{n}", fz=P)])
    m.barres = [Barre(id=f"b{i}", i=f"P{i}", j=f"P{i + 1}", profil="C", materiau="M") for i in range(n)]
    d = bout(m, {"C": section(1, 1 / 12, 1 / 12, 0.1406)}, {"M": {"E": v(1e4, "MPa"), "G": v(5e3, "MPa")}}, f"P{n}")
    assert np.abs(np.array([*pts[f"P{n}"], 0]) + d[:3] - attendu).max() < 0.005 * R * np.pi / 4


# ------------------------------------------------ ce qu'ils ne voient pas


def test_limite_flambement_par_torsion():
    """Croix de 200 x 8 comprimée : elle flambe par torsion à N = GIt/i0² = 829 kN. Le calcul la dit encore stable à 2,7 fois cette charge. Cet essai garde la limite visible : s'il échoue, c'est qu'elle est levée."""
    a, t = 0.1, 0.008
    I, It = 2 * t * (2 * a) ** 3 / 12, 4 * a * t**3 / 3
    torsion, euler = G * It / (2 * I / (4 * a * t)), np.pi**2 * E * I / L**2
    assert 0.9 * euler > 2.5 * torsion
    m = poutre({"A": FOURCHE, "B": GLISSE}, [dict(point="B", fx=-0.9 * euler)], profil="CROIX")
    r = analyser(m, {"CROIX": section(4 * a * t, I, I, It)}, MAT)
    assert "Sans flambement par torsion sous effort normal" in r.hypotheses[0]


def test_limite_du_second_ordre():
    """Au second ordre P-Δ, la console renversée garde 64 mm de côté, pour 1,3 m : le déversement y est invisible, et c'est écrit."""
    P = 1.3 * REFERENCE["Pcr"]
    r = analyser(poutre({"A": TOUT}, [dict(point="B", fz=-P, fy=P / 100)], option="second_ordre"), SEC, MAT)
    assert abs(r.deplacement_noeuds("E")[r.points.index("B")][1]) < 0.07 and "sans couplage de la flexion avec la torsion" in r.hypotheses[0]


# ------------------------------------------------ distinction avec l'Eurocode 3


def test_deux_calculs_de_la_charge_critique():
    """Le moment critique de la vérification (énergie de Vlassov, normes.deversement) et le refus des grands déplacements sont deux programmes sans rien de commun. Sans gauchissement, ils donnent la même charge."""
    critique, faire = DEVERSEMENT["charge répartie"]
    x = np.linspace(0, L, 201)
    My, Vz = critique / L * x * (L - x) / 2, critique / L * (L / 2 - x)
    lam = deversement.facteur_critique(L * 1e3, E * IZ * 1e9, 0.0, G * IT * 1e9, x * 1e3, My * 1e6, Vz * 1e3)
    with pytest.raises(ChargeLimite) as e:
        bout(faire(1.3 * critique))
    assert lam == pytest.approx(1, abs=0.005) and lam == pytest.approx(1.3 * e.value.part, abs=0.006)


@pytest.mark.parametrize("profil, l, gain", [("IPE400", 6.0, 1.26), ("IPE270", 5.0, 1.16), ("HEB220", 4.0, 1.02)])
def test_le_gauchissement_manque_aux_grands_deplacements(profil, l, gain):
    """Moment uniforme sur un vrai profilé. Les grands déplacements cèdent à π/L·√(EIz·GIt), courbure avant déversement comprise ; l'EN 1993-1-1 compte en plus la raideur de gauchissement, donc un moment critique plus grand.
    Aucun des deux n'est la résistance : χLT ajoute les défauts et la plasticité, et seul 6.3.2 se compare à fy."""
    p = next(x["caracteristiques"] for x in bib.lignes() if x["cle"] == profil)
    c = {k: float(p[k]["valeur"]) * f for k, f in (("Iy", 1e-8), ("Iz", 1e-8), ("It", 1e-8), ("Iw", 1e-12))}
    nu = np.pi / l * np.sqrt(E * c["Iz"] * G * c["It"])
    attendu = nu / np.sqrt((1 - c["Iz"] / c["Iy"]) * (1 - G * c["It"] / (E * c["Iy"])))
    with pytest.raises(ChargeLimite) as e:
        bout(poutre({"A": FOURCHE, "B": GLISSE}, [dict(point="A", my=1.3 * attendu), dict(point="B", my=-1.3 * attendu)], l=l, profil=profil), {profil: p})
    assert 1.3 * e.value.part == pytest.approx(1, abs=0.01)
    assert deversement.mcr_uniforme(l, E * c["Iz"], E * c["Iw"], G * c["It"]) / attendu == pytest.approx(gain, abs=0.01)


def test_barre_renversee_signalee():
    """Un équilibre peut exister une fois la barre renversée, si ses bouts la retiennent : le résultat est alors annoncé inexploitable."""
    from charpente.structure.resultats import INEXPLOITABLE, _renversees

    r = analyser(poutre({"A": TOUT, "B": ["dy", "dz", "ry", "rz"]}, [dict(point="B", mx=G * 1200e-8 * 1.0 / L)], profil="TUBE"), SEC, MAT)
    assert any(x.startswith(INEXPLOITABLE) and "CB tourne de 57°" in x and "déversée" in x for x in r.avertissements)
    r = analyser(poutre({"A": TOUT, "B": ["dy", "dz", "ry", "rz"]}, [dict(point="B", mx=G * 1200e-8 * 0.4 / L)], profil="TUBE"), SEC, MAT)
    assert not _renversees(r, ["E"]) and not r.avertissements


# ------------------------------------------------ conditions d'appui, maintiens, défauts


def fourche_tenue(M, bouts=(), milieu=()):
    return poutre({"A": [*FOURCHE, *bouts], "B": [*GLISSE, *bouts], **({"C": list(milieu)} if milieu else {})}, [dict(point="A", my=M), dict(point="B", my=-M)])


@pytest.mark.parametrize("bouts, milieu", [(["rz"], []), ([], ["dy", "rx"]), ([], ["dy"]), ([], ["rx"])])
def test_appuis_et_maintiens_au_deversement(bouts, milieu):
    """Moment uniforme, section sans gauchissement. Bouts empêchés de tourner en travers : φ'' + k²φ = constante, avec φ et v' nuls aux deux bouts, donne kL = 2π, soit deux fois la charge des bouts à fourche.
    Milieu tenu, en translation ou en rotation : deux ondes, deux fois aussi, puisque l'une entraîne l'autre (GIt·φ'' = M·v'')."""
    M = 2 * np.pi * S / L
    assert np.isfinite(bout(fourche_tenue(0.98 * M, bouts, milieu))).all()
    with pytest.raises(ChargeLimite, match="stabilité") as e:
        bout(fourche_tenue(1.3 * M, bouts, milieu))
    assert 1.3 * e.value.part == pytest.approx(1, abs=0.006)


@pytest.mark.parametrize("part", [0.3, 0.5, 0.8, 0.9])
def test_defaut_en_arc_amplifie_par_le_deversement(part):
    """Arc initial v0 en travers, moment uniforme : v = v0/(1 - m²) et φ = M·v/GIt, m = M/Mcr. Solution exacte du problème linéarisé (Timoshenko et Gere, 6.2, avec un défaut sinusoïdal)."""
    n, v0, M = 12, L / 1e4, part * np.pi * S / L
    pts = {f"P{i}": (L * i / n, v0 * np.sin(np.pi * i / n)) for i in range(n + 1)}
    d = bout(structure(pts, [(f"P{i}", f"P{i + 1}") for i in range(n)], {"P0": FOURCHE, f"P{n}": GLISSE}, [dict(point="P0", my=M), dict(point=f"P{n}", my=-M)]), p=f"P{n // 2}")
    v = v0 / (1 - part**2)
    assert d[1] + v0 == pytest.approx(v, rel=0.01) and abs(d[3]) == pytest.approx(M * v / (G * IT), rel=0.01)


# ------------------------------------------------ vérification EN 1993-1-1 contre des coques


COQUES = json.loads((Path(__file__).parent / "reference_opensees_coques.json").read_text("utf-8"))["cas"]


@pytest.mark.parametrize("nom", COQUES)
def test_charges_critiques_contre_des_coques(nom):
    """Mcr, Ncr,T et Ncr,TF comparés à un maillage de coques (outils/validation/coques_flambement_opensees.py), qui ne suppose ni gauchissement, ni terme de Wagner, ni centre de cisaillement. Jamais plus de 2 % au-dessus.
    En flexion, les coques comptent aussi la courbure prise avant le déversement, que la formule néglige : 2 à 7 % de plus."""
    c = COQUES[nom]
    forme, h, b, tf, tw, *reste = c["s"]
    g = 210000 / 2.6
    if forme == "X":  # hors de la bibliothèque : formule seule
        i, it = 2 * tf * b**3 / 12, 2 * b * tf**3 / 3
        assert g * it / (i / (2 * b * tf)) == pytest.approx(c["critique"], rel=0.03)
        return
    if forme == "L":
        s, l = ec.Section.creer("x", "L", {"h": h, "b": b, "t": tf, "r": 0.01}), float(c["L"])  # noqa: E741
        v = ec._Barre(s, ec.Acier("S235", 235.0, 360.0), ec.Coefficients(), ec.Parametres(l, l, l)).compression(False)
        if h == b and v["Ncr,T"] == pytest.approx(v["Ncr,z"]):  # ailes égales, barre longue : le premier mode est une flexion pure selon l'axe faible, que la sonde par couple ne voit pas ; elle voit le suivant
            e2, i02 = 2 * (s.c.ys - tf / 2) ** 2, (s.c.Iy + s.c.Iz) / s.c.A + 2 * (s.c.ys - tf / 2) ** 2
            nu, nt, k = v["Ncr,y"], g * s.c.It / i02, 1 - e2 / i02
            assert ((nu + nt) - np.sqrt((nu + nt) ** 2 - 4 * k * nu * nt)) / (2 * k) == pytest.approx(c["critique"], rel=0.03)
            return
        assert v["Ncr,T"] == pytest.approx(c["critique"], rel=0.02) and v["Ncr,T"] < v["Ncr,z"]
        return
    s = ec.Section.creer("x", *(("U", {"h": h, "b": b, "tf": tf, "tw": tw, "r": 0.01}) if forme == "U" else ("PRS", {"h": h, "b": b, "tf": tf, "tw": tw, **({"b2": reste[0], "tf2": reste[1]} if reste else {})})))
    a, l = ec.Acier("S235", 235.0, 360.0), float(c["L"])  # noqa: E741
    zc, zj = s.dissymetrie if reste else (h / 2, 0.0)
    if c["charge"] == "compression":
        v = ec._Barre(s, a, ec.Coefficients(), ec.Parametres(l, l, l)).compression(False)
        assert min(v["Ncr,T"], v["Ncr,z"]) == pytest.approx(c["critique"], rel=0.02) and v["Ncr,T"] < v["Ncr,z"]
        return
    x = np.linspace(0, l, 201)
    uniforme = c["charge"] == "moment"
    My, Vz = (np.ones(201), np.zeros(201)) if uniforme else (x * (l - x) / 2, l / 2 - x)
    haut, bas = h - tf / 2 - zc, tf / 2 - zc
    z = {"haut": haut, "bas": bas}
    cond = deversement.Conditions(*(("encastre",) * 2 if "bouts" in c else ("fourche",) * 2), maintiens=[deversement.Maintien(l / 2, z[c["tenus"]])] if "tenus" in c else [])
    lam = deversement.facteur_critique(l, a.E * s.c.Iz, a.E * s.c.Iw, g * s.c.It, x, My, Vz, z.get(c.get("zq"), 0.0), cond, zj=zj)
    assert 0.92 * c["critique"] < lam < 1.02 * c["critique"]


def test_dissymetrie_formule_et_verification():
    """Défaut de la 0.25.0 : pour un profilé reconstitué à semelles inégales, Mcr ignorait la dissymétrie. Petite semelle comprimée : 105 kN.m au lieu de 65, côté non sûr. ENV 1993-1-1, F.1 : Mcr = k·(zj + √(zj² + Iw/Iz + GIt/k)), k = π²EIz/L², moment uniforme."""
    l = 6000.0  # noqa: E741
    d = {"h": 300, "b": 100, "tf": 12, "tw": 8, "b2": 200, "tf2": 12}
    a = ec.Acier("S235", 235.0, 360.0)
    mcr = {}
    for nom, dims in (("petite en haut", d), ("grande en haut", {**d, "b": 200, "b2": 100})):
        s = ec.Section.creer("x", "PRS", dims)
        zc, zj = s.dissymetrie
        assert abs(zj) == pytest.approx(101.9, abs=0.1) and (zj > 0) == (nom == "grande en haut")
        k = np.pi**2 * a.E * s.c.Iz / l**2
        for signe in (1, -1):
            x = np.linspace(0, l, 11)
            e = ec.Efforts("ELU1", x, *(np.zeros(11) for _ in range(4)), np.full(11, signe * 40e6), np.zeros(11))
            b = ec._Barre(s, a, ec.Coefficients(), ec.Parametres(l, l, l, deversement=deversement.Conditions()))
            mcr[nom, signe] = b.deversement(e, s.c.Wely)["Mcr"]
            assert mcr[nom, signe] == pytest.approx(k * (signe * zj + np.sqrt(zj**2 + s.c.Iw / s.c.Iz + a.G * s.c.It / k)), rel=1e-3)
    assert mcr["petite en haut", 1] == pytest.approx(mcr["grande en haut", -1], rel=1e-9) and mcr["grande en haut", 1] > 2.5 * mcr["petite en haut", 1]


# ------------------------------------------------ centre de cisaillement


def test_limite_centre_de_cisaillement():
    """Console en U chargée sur son axe : l'analyse ne la fait pas tourner, alors que l'effort passe à côté du centre de cisaillement et la tord. Aucune des trois analyses ne compte ce décalage ; la vérification le dit."""
    m = structure({"A": (0, 0), "B": (L, 0)}, ["AB"], {"A": TOUT}, [dict(point="B", fz=-5.0)], profil="UPN200", option="grands_deplacements")
    m.barres[0].materiau = "S235"
    r = analyser(m, P, M)
    assert abs(r.deplacement_noeuds("E")[r.points.index("B"), 3]) < 1e-9
    x = verifier_modele(m, r, P, M)["AB"]
    assert any("centre de cisaillement est à" in t and "ni calculée ni vérifiée" in t for t in x.reserves)
