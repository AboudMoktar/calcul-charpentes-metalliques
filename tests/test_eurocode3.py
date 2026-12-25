"""Eurocode 3, barres : valeurs intermédiaires et finales comparées à des exemples publiés.

JRC : « Eurocodes: Background & Applications. Design of Steel Buildings », EUR 27346 EN, 2015, chapitre 1, exemples 3, 5, 6 et 7.
SOFiSTiK : Verification Manual, benchmark DCE-EN29 (HEA 200, d'après un exemple de référence cité par ce manuel).
ECCS 119 : « Rules for Member Stability in EN 1993-1-1 », 2006, exemple 5, valeurs reprises par SCIA (benchmark EN 1993 n° 21).
"""

import math

import numpy as np
import pytest

from charpente.normes import ec3_barres as ec
from charpente.normes.deversement import Conditions, Maintien, facteur_critique, mcr_uniforme
from charpente.sections import bibliotheque as bib
from charpente.sections.geometrie import calculer

LIB = {x["designation"]: x for x in bib.lire()}
S235, S275, S355 = (ec.Acier(n, *bib.ACIERS[n][:2]) for n in ("S235", "S275", "S355"))
S355JRC = ec.Acier("S355", 355, 510)


def section(nom):
    x = LIB[nom]
    return ec.Section.creer(nom, x["forme"], x["dims"])


def efforts(L, N=0.0, My=None, Mz=None, Vz=None, n=101):
    x = np.linspace(0, L, n)
    z = np.zeros(n)
    f = lambda v: z if v is None else np.array([v(t) for t in x]) if callable(v) else np.full(n, float(v))  # noqa: E731
    return ec.Efforts("C", x, np.full(n, N), z, f(Vz), z, f(My), f(Mz))


def ctrl(r, code):
    return next(c for c in r.controles if c.code == code)


# ---------------------------------------------------------------- sections


@pytest.mark.parametrize("nom,A,Iy,Iz,Wely,Wply,Wplz", [  # catalogue ArcelorMittal
    ("IPE 200", 28.48, 1943, 142.4, 194.3, 220.6, 44.61), ("IPE 400", 84.46, 23130, 1318, 1156, 1307, 229.0), ("HEA 200", 53.83, 3692, 1336, 388.6, 429.5, 203.8),
    ("HEB 300", 149.1, 25170, 8563, 1678, 1869, 870.1), ("HEM 260", 219.6, 31310, 10450, 2159, 2524, 1192), ("UPE 200", 29.0, 1910, 187, 191, 220, 62.6)])
def test_caracteristiques_calculees(nom, A, Iy, Iz, Wely, Wply, Wplz):
    c = section(nom).c
    assert (c.A / 100, c.Iy / 1e4, c.Iz / 1e4, c.Wely / 1e3, c.Wply / 1e3) == pytest.approx((A, Iy, Iz, Wely, Wply), rel=4e-3)
    assert c.Wplz / 1e3 == pytest.approx(Wplz, rel=0.03)


def test_formes_simples_exactes():
    c = calculer("PLAT", {"h": 200, "b": 10})
    assert (c.A, c.Iy, c.Wply, c.Wplz) == pytest.approx((2000, 10 * 200**3 / 12, 10 * 200**2 / 4, 200 * 10**2 / 4))
    c = calculer("ROND", {"d": 50})
    assert (c.A, c.Iy, c.Wply) == pytest.approx((math.pi * 625, math.pi * 50**4 / 64, 50**3 / 6), rel=2e-3)
    c = calculer("CHS", {"d": 114.3, "t": 5})
    assert (c.A / 100, c.Iy / 1e4) == pytest.approx((17.2, 257), rel=3e-3)
    c = calculer("L", {"h": 100, "b": 100, "t": 10, "r": 12, "r2": 6})
    assert (c.A / 100, c.Iy / 1e4, math.sqrt(c.Iv / c.A) / 10) == pytest.approx((19.2, 177, 1.95), rel=5e-3)
    c = calculer("PRS", {"h": 500, "b": 200, "tf": 15, "tw": 8})
    assert c.Iy == pytest.approx(200 * 500**3 / 12 - 192 * 470**3 / 12)


def test_bibliotheque_entiere_coherente():
    vus = set()
    for x in bib.lire():
        c = calculer(x["forme"], x["dims"])
        assert x["designation"] not in vus and 0 < c.Iz <= c.Iy * 1.0001 and c.Wply >= c.Wely > 0 and c.Wplz >= c.Welz > 0 and c.It > 0, x
        vus.add(x["designation"])
    assert len(vus) > 700


# ---------------------------------------------------------------- déversement


T = (210000 * 1318e4, 210000 * 490e9, 80769 * 51.08e4)


@pytest.mark.parametrize("psi,c1", [(1, 1.0), (0.75, 1.141), (0.5, 1.323), (0.25, 1.563), (0, 1.879), (-0.25, 2.281), (-0.5, 2.704)])
def test_mcr_moments_d_extremite(psi, c1):
    """C1 de l'ENV 1993-1-1, tableau F.1.1 : approximations, d'où la tolérance."""
    x = np.linspace(0, 6000, 101)
    M = 1e6 * (1 + (psi - 1) * x / 6000)
    lam = facteur_critique(6000, *T, x, M, np.full(101, (psi - 1) / 6000 * 1e6))
    assert lam * 1e6 / mcr_uniforme(6000, *T) == pytest.approx(c1, rel=0.065 if psi < 0 else 0.025)


def test_mcr_charge_repartie_et_hauteur():
    L = 6000
    x = np.linspace(0, L, 201)
    M, V = 10 * x * (L - x) / 2, 10 * (L / 2 - x)
    k = math.pi**2 * T[0] / L**2
    for zg in (-200, 0, 200):  # C1 = 1,132 et C2 = 0,459 (ENV 1993-1-1, tableau F.1.2)
        att = 1.132 * k * (math.sqrt(T[1] / T[0] + T[2] / k + (0.459 * zg) ** 2) - 0.459 * zg)
        assert facteur_critique(L, *T, x, M, V, zg) * M.max() == pytest.approx(att, rel=4e-3)


def test_mcr_console_et_maintiens():
    L = 6000
    x = np.linspace(0, L, 201)
    M, V = -1e4 * (L - x), np.full(201, 1e4)
    lam = facteur_critique(L, T[0], T[1] * 1e-10, T[2], x, M, V, 0, Conditions("encastre", "libre"), n=80)
    assert lam * 1e4 * L**2 / math.sqrt(T[0] * T[2]) == pytest.approx(4.013, rel=3e-3)  # solution classique, section sans gauchissement
    M, V = 10 * x * (L - x) / 2, 10 * (L / 2 - x)
    lam = lambda *m: facteur_critique(L, *T, x, M, V, 0, Conditions(maintiens=list(m)))  # noqa: E731
    assert lam(Maintien(3000, 200)) > 3 * lam(Maintien(3000, -200)) > 3 * lam()  # tenir la semelle comprimée est efficace, la tendue presque pas
    assert lam(Maintien(3000, 0, True)) >= lam(Maintien(3000, 0)) * (1 - 1e-9)


# ---------------------------------------------------------------- classification


def test_classes_connues():
    s = section("IPE 300")
    npl = lambda s, a: s.c.A * a.fy  # noqa: E731
    assert ec.classer(s, S235, 0, 1e6, 0)[0] == 1
    assert [ec.classer(s, a, -npl(s, a), 0, 0)[0] for a in (S235, S275, S355)] == [2, 2, 4]  # âme : 35,0 pour 38ε = 35,1 en S275, 42ε = 34,2 en S355
    assert ec.classer(section("HEA 300"), S355, 0, 1e6, 0)[0] == 3 and ec.classer(section("HEA 300"), S235, 0, 1e6, 0)[0] == 1
    assert ec.classer(section("L 100 x 100 x 8"), S235, -1e3, 0, 0)[0] == 4 and ec.classer(section("L 100 x 100 x 10"), S235, -1e3, 0, 0)[0] == 3
    s = section("HEB 340")
    assert ec.classer(s, S355, -3326e3, 0, 0)[0] == 1


def test_aire_efficace_ame_elancee():
    """IPE 500 S355 en compression pure : EN 1993-1-5, 4.4, calcul à la main."""
    s, eps = section("IPE 500"), math.sqrt(235 / 355)
    lp = 426 / 10.2 / (28.4 * eps * 2)
    rho = (lp - 0.22) / lp**2
    assert ec.aire_efficace(s, S355) == pytest.approx(s.c.A - (1 - rho) * 426 * 10.2)


# ---------------------------------------------------------------- exemples publiés


def test_jrc_exemple_3_poteau():
    s = section("HEB 340")
    r = ec.verifier(s, S355JRC, ec.Coefficients(), ec.Parametres(4335, 4335, 4335), [efforts(4335, -3326e3)])
    y, z = ctrl(r, "flambement_y").valeurs, ctrl(r, "flambement_z").valeurs
    assert ctrl(r, "compression").valeurs["Nc,Rd"][0] == pytest.approx(6067.0, rel=2e-3)
    assert (y["λy"][0], y["χy"][0], z["λz"][0], z["χz"][0]) == pytest.approx((0.39, 0.90, 0.75, 0.69), abs=0.035)
    assert z["Nb,Rd"][0] == pytest.approx(4186.2, rel=0.01) and r.classe == 1 and r.etat == "Contrôles satisfaits"


@pytest.mark.parametrize("lam,x", [(1.68, 0.28), (0.51, 0.88), (1.87, 0.24)])  # le guide écrit 0,89 pour 0,51 ; la formule donne 0,880
def test_jrc_exemples_4_et_5_reduction_de_deversement(lam, x):
    assert ec.courbe_lt(section("IPE 400"), "generale") == "b"
    assert ec.chi(lam, 0.34) == pytest.approx(x, abs=0.006)


def test_jrc_exemple_5_poutre():
    s = section("IPE 450")
    assert s.c.Wply / 1e3 == pytest.approx(1702, rel=2e-3) and s.c.Avz / 100 == pytest.approx(50.85, rel=2e-3)
    r = ec.verifier(s, S275, ec.Coefficients(), ec.Parametres(10000, 10000, 10000), [efforts(10000, My=lambda x: 104.2e6, Vz=70e3)])
    assert ctrl(r, "tranchant_z").valeurs["Vpl,Rd"][0] == pytest.approx(807.4, rel=2e-3)
    assert 0.24 * 1702e3 * 275 / 1e6 == pytest.approx(112.3, rel=1e-3)


def test_jrc_exemple_6_poteau_flechi(monkeypatch):
    """IPE 360 S355, NEd = 280 kN, My de 220 kN.m à 0, maintien latéral au milieu, 6.3.2.3 avec f."""
    s = section("IPE 360")
    p = ec.Parametres(6000, 6000, 3000, deversement=Conditions(maintiens=[Maintien(3000, 0, True)]))
    k = ec.Coefficients(courbes_lt="laminee", facteur_f=True)
    r = ec.verifier(s, S355JRC, k, p, [efforts(6000, -280e3, lambda x: 220e6 * (1 - x / 6000), Vz=-220e6 / 6000)])
    v = ctrl(r, "interaction_stabilite").valeurs
    y, z = ctrl(r, "flambement_y").valeurs, ctrl(r, "flambement_z").valeurs
    assert ctrl(r, "flexion_y").valeurs["My,V,Rd"][0] == pytest.approx(361.7, rel=2e-3)
    assert (y["λy"][0], z["λz"][0], z["χz"][0]) == pytest.approx((0.53, 1.04, 0.58), abs=0.01)
    assert y["χy"][0] == pytest.approx(0.90, abs=0.02)  # la courbe a donne 0,915 pour λ = 0,53
    assert (v["Cmy"][0], v["CmLT"][0], v["kyy"][0]) == pytest.approx((0.60, 0.80, 0.624), abs=0.01)
    d = ctrl(r, "deversement").valeurs
    # Le guide isole le tronçon de 3 m (649,9 kN.m) ; la barre entière profite de la continuité avec le tronçon moins chargé.
    seg = facteur_critique(3000, 210000 * s.c.Iz, 210000 * 313.6e9, S355.G * 37.32e4, np.array([0, 3000.0]), np.array([1.0, 0.5]), np.zeros(2))
    assert seg / 1e6 == pytest.approx(649.9, rel=0.01) and d["Mcr"][0] > 649.9
    assert ec.chi(0.75, 0.49, 0.4, 0.75) == pytest.approx(0.79, abs=0.005)
    # Avec le moment critique du guide et son facteur kc = 0,86, les taux publiés sont retrouvés.
    monkeypatch.setattr(ec, "facteur_critique", lambda L, a, b, c, x, *z: 649.9e6 * (0.86**2 if len(x) == 2 else 1))
    v = ctrl(ec.verifier(s, S355JRC, k, p, [efforts(6000, -280e3, lambda x: 220e6 * (1 - x / 6000), Vz=-220e6 / 6000)]), "interaction_stabilite").valeurs
    assert (v["χLT"][0], v["kzy"][0]) == pytest.approx((0.85, 0.966), abs=0.01)
    assert (v["(6.61)"][0], v["(6.62)"][0]) == pytest.approx((0.56, 0.88), abs=0.012)


def test_jrc_exemple_7_moment_reduit():
    s = section("HEB 320")
    r = ec.verifier(s, S355JRC, ec.Coefficients(), ec.Parametres(4335, 4335, 4335), [efforts(4335, -1704e3, lambda x: 24.8e6)])
    v = ctrl(r, "interaction").valeurs
    assert v["n"][0] == pytest.approx(0.30, abs=0.005) and v["MN,y,Rd"][0] == pytest.approx(606.9, rel=0.01)
    y, z = ctrl(r, "flambement_y").valeurs, ctrl(r, "flambement_z").valeurs
    assert (y["λy"][0], y["χy"][0], z["λz"][0], z["χz"][0]) == pytest.approx((0.42, 0.92, 0.75, 0.69), abs=0.01)


def test_sofistik_29_poteau_maintenu():
    """HEA 200 S235, L = 8 m, tenu à mi-longueur, N = 300 kN, q = 4 kN/m sur la semelle supérieure, γM1 = 1,1."""
    s, L = section("HEA 200"), 8000.0
    p = ec.Parametres(L, L, 4000, deversement=Conditions(maintiens=[Maintien(4000, 0, True)]), zg=95)
    k = ec.Coefficients(gamma_m1=1.1, courbes_lt="laminee", facteur_f=False)
    r = ec.verifier(s, S235, k, p, [efforts(L, -300e3, lambda x: 4 * x * (L - x) / 2, Vz=lambda x: 4 * (L / 2 - x))])
    v, y, z = (ctrl(r, c).valeurs for c in ("interaction_stabilite", "flambement_y", "flambement_z"))
    assert (y["λy"][0], z["λz"][0], y["χy"][0], z["χz"][0]) == pytest.approx((1.029, 0.855, 0.58, 0.63), abs=0.006)
    assert z["Ncr,z"][0] == pytest.approx(1736, rel=0.005)
    assert ctrl(r, "deversement").valeurs["My,Ed"][0] == pytest.approx(32.0, rel=1e-3)
    assert v["Cmy"][0] == pytest.approx(0.95) and (v["kyy"][0], v["kzy"][0]) == pytest.approx((1.304, 0.936), rel=0.02)
    assert (v["(6.61)"][0], v["(6.62)"][0]) == pytest.approx((0.96, 0.79), abs=0.03)


def test_eccs_119_exemple_5_interaction_deviee(monkeypatch):
    """IPE 500 S235, L = 3,75 m. My et Mz sont déduits des taux publiés ; les facteurs Cm publiés sont imposés pour isoler les formules."""
    s, L = section("IPE 500"), 3750.0
    cm = iter([0.925, 0.6, 0.925])
    monkeypatch.setattr(ec, "cm_diagramme", lambda x, M: next(cm))
    b = ec._Barre(s, S235, ec.Coefficients(), ec.Parametres(L, L, L))
    c = b.compression(False)
    assert (c["Ncr,y"] / 1e3, c["Ncr,z"] / 1e3, c["λy"], c["λz"], c["χy"], c["χz"]) == pytest.approx((71038, 3157, 0.195, 0.927, 1.0, 0.644), rel=3e-3)
    lam = math.sqrt(s.c.Wply * 235 / 1079e6)
    assert lam == pytest.approx(0.691, abs=0.001) and ec.chi(lam, 0.34) == pytest.approx(0.789, abs=0.002)
    assert ec.chi(0.697, 0.49, 0.4, 0.75) == pytest.approx(0.827, abs=0.002)
    c.pop("χT")
    v = b._interaction(efforts(L), c, 500e3, 0.4467 * 0.826 * s.c.Wply * 235, 0.3176 * s.c.Wplz * 235, s.c.A, s.c.Wply, s.c.Wplz, 0.826, 1, True).valeurs
    assert [v[k][0] for k in ("kyy", "kyz", "kzy", "kzz")] == pytest.approx([0.924, 0.489, 0.961, 0.815], abs=0.002)
    assert (v["(6.61)"][0], v["(6.62)"][0]) == pytest.approx((0.752, 0.974), abs=0.003)


# ---------------------------------------------------------------- facteurs Cm


def test_cm_tableau_b3():
    x = np.linspace(0, 1, 101)
    cm = ec.cm_diagramme
    assert [cm(x, 1 + (p - 1) * x) for p in (1, 0.5, 0, -0.5, -1)] == pytest.approx([1, 0.8, 0.6, 0.4, 0.4])
    assert cm(x, 4 * x * (1 - x)) == pytest.approx(0.95)
    assert cm(x, 1 - 1.5 * 4 * x * (1 - x)) == pytest.approx(0.1 + 0.8 * 0.5, abs=1e-6)  # αs = -0,5, ψ = 1
    assert cm(x, -1 + 3 * 4 * x * (1 - x)) == pytest.approx(0.95 + 0.05 * -0.5)  # αh = -0,5
    assert cm(x, np.sin(2 * np.pi * x)) == 1.0  # forme hors tableau : valeur sûre


# ---------------------------------------------------------------- comportement et prudence


def test_section_seule_effort_tranchant_eleve():
    s = section("IPE 300")
    VRd = s.c.Avz * 235 / math.sqrt(3)
    b = ec._Barre(s, S235, ec.Coefficients(), ec.Parametres(3000, 3000, 3000))
    c = {x.code: x for x in b.section("C", 0, 0, 0, 0.8 * VRd, 0, 50e6, 0)[0]}
    rho = 0.6**2
    MyV = (s.c.Wply - rho * (278.6 * 7.1) ** 2 / (4 * 7.1)) * 235
    assert c["flexion_y"].valeurs["My,V,Rd"][0] * 1e6 == pytest.approx(MyV, rel=1e-3)


def test_non_traite_jamais_satisfait():
    u = section("UPE 200")
    r = ec.verifier(u, S235, ec.Coefficients(), ec.Parametres(3000, 3000, 3000), [efforts(3000, -50e3, lambda x: 10e6)])
    assert r.etat == "Incomplet" and ctrl(r, "interaction_stabilite").taux is None and ctrl(r, "interaction_stabilite").motif
    s = section("IPE 200")
    ef = efforts(3000)
    ef.Mt = np.full(101, 1e6)
    assert ec.verifier(s, S235, ec.Coefficients(), ec.Parametres(3000, 3000, 3000), [ef]).etat in ("Incomplet", "Non satisfait")
    prs = ec.Section.creer("PRS", "PRS", {"h": 1200, "b": 300, "tf": 20, "tw": 8})
    r = ec.verifier(prs, S355, ec.Coefficients(), ec.Parametres(8000, 8000, 2000), [efforts(8000, My=lambda x: 1e8)])
    assert r.etat == "Incomplet" and any(c.code == "voilement" for c in r.controles)


def test_donnees_invalides_refusees():
    from charpente.domaine.erreurs import DonneesInvalides

    s = section("IPE 200")
    for p in (ec.Parametres(3000, 0, 3000), ec.Parametres(3000, 3000, math.nan)):
        with pytest.raises(DonneesInvalides):
            ec.verifier(s, S235, ec.Coefficients(), p, [efforts(3000, -1e3)])
    with pytest.raises(DonneesInvalides, match="ne peut pas exister"):
        calculer("I", {"h": 100, "b": 50, "tw": 5, "tf": 60, "r": 5})


def test_monotonie():
    """Plus d'effort, plus de longueur ou moins d'acier ne peuvent jamais faire baisser le taux."""
    rng = np.random.default_rng(3)
    noms = [n for n in LIB if n.startswith(("IPE", "HEA", "RHS", "SHS", "CHS"))]
    for _ in range(40):
        s = section(noms[rng.integers(len(noms))])
        L, n, m = float(rng.uniform(1500, 9000)), float(rng.uniform(0.02, 0.5)), float(rng.uniform(0.02, 0.5))

        def taux(kn=1.0, km=1.0, kl=1.0, a=S235, s=s, L=L, n=n, m=m):
            r = ec.verifier(s, a, ec.Coefficients(), ec.Parametres(L, L * kl, L * kl), [efforts(L, -kn * n * s.c.A * 235, lambda x: km * m * s.c.Wply * 235 * 4 * x / L * (1 - x / L), n=21)])
            return r.taux
        t = taux()
        if t is None:  # section de classe 4 en flexion : non traitée
            continue
        assert taux(kn=1.1) >= t - 1e-9 and taux(km=1.1) >= t - 1e-9 and taux(kl=1.2) >= t - 1e-9, s.nom


def test_selection_des_stations_equivaut_au_calcul_exhaustif():
    """Le tri qui évite de calculer chaque station ne doit rien changer aux taux, pour toutes les formes de section."""
    import numpy as np

    from charpente.normes import ec3_barres as ec
    from charpente.sections import bibliotheque as bib
    from charpente.structure.verification import acier_du_catalogue, section_du_catalogue

    P = {x["cle"]: x["caracteristiques"] for x in bib.lignes()}
    M = {x["cle"]: x["caracteristiques"] for x in bib.lignes_aciers()}
    rng = np.random.default_rng(5)
    for nom in ("IPE300", "HEA200", "IPE600", "SHS100X100X5H", "RHS200X100X5H", "CHS139.7X5H", "L80X80X8", "UPN160"):
        s = section_du_catalogue(nom, P[nom])
        a = acier_du_catalogue("S355", M["S355"], s.t_max)
        k, c = ec.Coefficients(), s.c
        b = ec._Barre(s, a, k, ec.Parametres(4000, 4000, 4000))
        for essai in range(4):
            F = rng.uniform(-1, 1, (150, 6)) * [0.6 * c.A * a.fy, 0.5 * c.Avy * a.fy / 1.7, 0.7 * c.Avz * a.fy / 1.7, (essai == 2) * 0.05 * a.fy * c.It / s.t_max, 0.6 * c.Wely * a.fy, 0.4 * c.Welz * a.fy]
            F[:, 4:] *= 0.05 if essai == 3 else 1  # effort normal dominant
            F[rng.random(F.shape) < 0.25] = 0
            cl = np.array([ec.classer(s, a, *f)[0] for f in F[:, [0, 4, 5]]])

            def pires(ids, F=F):
                r = {}
                for i in ids:
                    for z in b.section("x", 0.0, *map(float, F[i]))[0]:
                        r[z.code] = max(r.get(z.code, -1), 1e9 if z.taux is None else z.taux)
                return r

            tout, tri = pires(range(len(F))), pires(ec._stations_utiles(b, F, cl))
            assert tout.keys() == tri.keys(), nom
            assert all(tri[x] == pytest.approx(tout[x], rel=1e-9) for x in tout), (nom, tout, tri)
