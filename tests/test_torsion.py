"""Torsion et gauchissement des profilés ouverts : solutions exactes, exemples publiés, coques OpenSees ; et ce que le logiciel refuse de déclarer."""

import json
import math
from pathlib import Path

import numpy as np
import pytest

from test_verification import M, P, poutre

from charpente.normes import ec3_barres as ec
from charpente.normes import torsion as to
from charpente.sections import bibliotheque as bib
from charpente.sections.geometrie import calculer
from charpente.structure.modele import ParametresBarre
from charpente.structure.resultats import analyser
from charpente.structure.verification import verifier_modele

PU = P | {x["cle"]: x["caracteristiques"] for x in bib.lignes(["UPN"])}

E, G = 210000.0, 210000 / 2.6
U200 = {"h": 200.0, "b": 75.0, "tw": 8.5, "tf": 11.5, "r": 11.5}
I300 = {"h": 300.0, "b": 150.0, "tw": 7.1, "tf": 10.7, "r": 15.0}


def _saut(L, c, T0, T1, n=11):
    g, d = np.linspace(0, c, n), np.linspace(c, L, n)
    return np.concatenate([g, d]), np.concatenate([np.full(n, T0), np.full(n, T1)])


@pytest.mark.parametrize("L", [800.0, 3000.0, 12000.0, 60000.0])
def test_couple_concentre_au_milieu(L):
    """Couple T au milieu, bouts tenus et libres de gauchir. φ(L/2) = T·a/(2·G·It)·(λ - th λ), B(L/2) = -T·a/2·th λ, λ = L/(2a) : solution classique (Kollbrunner et Hajdin)."""
    c = calculer("I", I300)
    GIt, EIw, T = G * c.It, E * c.Iw, 5e6
    a, lam = math.sqrt(EIw / GIt), L / 2 / math.sqrt(EIw / GIt)
    x, t = _saut(L, L / 2, T / 2, -T / 2)
    r = to.repondre(x, t, GIt, EIw)
    assert r.phi[0, 10] == pytest.approx(T * a / (2 * GIt) * (lam - math.tanh(lam)), rel=1e-9) and abs(r.phi[0, -1]) < 1e-9 * r.phi[0, 10]
    assert r.B[0, 10] == pytest.approx(T * a / 2 * math.tanh(lam), rel=1e-9) and abs(r.B[0, [0, -1]]).max() < 1e-6 * T * a
    # bouts qui ne gauchissent pas : la moitié de la portée travaille comme une console de longueur L/4
    g = to.repondre(x, t, GIt, EIw, (True, True))
    assert g.B[0, 10] == pytest.approx(T * a / 2 * math.tanh(lam / 2), rel=1e-9) and g.B[0, 0] == pytest.approx(-g.B[0, 10], rel=1e-9)
    assert g.phi[0, 10] == pytest.approx(T * a / GIt * (lam / 2 - math.tanh(lam / 2)), rel=1e-8)


def test_couple_reparti_et_console():
    c = calculer("U", U200)
    GIt, EIw, L, m = G * c.It, E * c.Iw, 5000.0, 400.0
    a = math.sqrt(EIw / GIt)
    x = np.linspace(0, L, 11)
    r = to.repondre(x, m * (L / 2 - x), GIt, EIw)
    assert r.B[0, 5] == pytest.approx(m * a * a * (1 - 1 / math.cosh(L / 2 / a)), rel=1e-9)
    assert r.phi[0, 5] == pytest.approx(m / GIt * (L * L / 8 - a * a * (1 - 1 / math.cosh(L / 2 / a))), rel=1e-9)
    # console, couple au bout libre : B à l'encastrement = -T·a·th(L/a)
    r = to.repondre(x, np.full(11, 1e6), GIt, EIw, (True, False))
    assert abs(r.B[0, 0]) == pytest.approx(1e6 * a * math.tanh(L / a), rel=1e-9) and abs(r.B[0, -1]) < 1
    assert r.phi[0, -1] == pytest.approx(1e6 / GIt * (L - a * math.tanh(L / a)), rel=1e-9)


def test_barre_tenue_aux_deux_bouts():
    """Couple hors du milieu : la part de chaque appui vient de la compatibilité, retrouvée ici par éléments finis très fins."""
    c = calculer("I", I300)
    GIt, EIw, L, ou, T = G * c.It, E * c.Iw, 6000.0, 1500.0, 3e6
    for gene in to.CAS:
        x, t = _saut(L, ou, T, 0.0)
        total, r = to.tenir(x, t, GIt, EIw, gene)
        n = 400
        h, K = L / n, np.zeros((2 * n + 2, 2 * n + 2))
        fl = np.array([[12, 6 * h, -12, 6 * h], [6 * h, 4 * h * h, -6 * h, 2 * h * h], [-12, -6 * h, 12, -6 * h], [6 * h, 2 * h * h, -6 * h, 4 * h * h]]) * EIw / h**3
        st = np.array([[36, 3 * h, -36, 3 * h], [3 * h, 4 * h * h, -3 * h, -h * h], [-36, -3 * h, 36, -3 * h], [3 * h, -h * h, -3 * h, 4 * h * h]]) * GIt / 30 / h
        for e in range(n):
            K[2 * e:2 * e + 4, 2 * e:2 * e + 4] += fl + st
        f = np.zeros(2 * n + 2)
        f[2 * int(ou / h)] = T
        fixes = {0, 2 * n} | ({1} if gene[0] else set()) | ({2 * n + 1} if gene[1] else set())
        li = [k for k in range(2 * n + 2) if k not in fixes]
        u = np.zeros(2 * n + 2)
        u[li] = np.linalg.solve(K[np.ix_(li, li)], f[li])
        assert r.phi[0, 10] == pytest.approx(u[2 * int(ou / h)], rel=1e-4) and total[0, 0] - total[0, -1] == pytest.approx(T)
        assert abs(r.phi[0, -1]) < 1e-9


@pytest.mark.parametrize("forme, d", [("I", I300), ("U", U200), ("PRS", {"h": 600.0, "b": 300.0, "tw": 10.0, "tf": 20.0, "b2": 180.0, "tf2": 12.0}), ("L", {"h": 120.0, "b": 80.0, "t": 10.0, "r": 11.0}), ("UPN", {**U200, "r2": 6.0})])
def test_flux_de_cisaillement_redonnent_les_efforts(forme, d):
    """Aucune formule de section reprise : la résultante et le moment des flux calculés doivent être ceux qui ont été demandés, autour du centre de cisaillement trouvé."""
    p = to.parois(forme, d)
    N, W, _ = to._squelette(forme, d)
    n = to._PAR_PAROI
    g = np.array([(N[i] + N[j]) / 2 * t * np.linalg.norm(N[j] - N[i]) for i, j, t in W]).sum(0) / sum(t * np.linalg.norm(N[j] - N[i]) for i, j, t in W)
    poids = np.array([1, 4, 2, 4, 2, 4, 2, 4, 1]) / 24  # Simpson, exact pour un flux parabolique
    D = p.Iy * p.Iz - p.Iyz**2
    for Vy, Vz, Tw in ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1e3 if p.Iw else 0.0)):
        q = -(((Vz * p.Iz - Vy * p.Iyz) * p.Sy + (Vy * p.Iy - Vz * p.Iyz) * p.Sz) / D + (Tw * p.Sw / p.Iw if p.Iw else 0.0))
        R, M = np.zeros(2), 0.0
        for m, (i, j, _) in enumerate(W):
            s = np.linspace(0, 1, n)[:, None]
            pos, df = N[i] + s * (N[j] - N[i]) - g, q[m * n:(m + 1) * n, None] * (N[j] - N[i]) * poids[:, None]
            R += df.sum(0)
            r = pos - np.array(p.centre)
            M += float((r[:, 0] * df[:, 1] - r[:, 1] * df[:, 0]).sum())
        assert R == pytest.approx([Vy, Vz], abs=1e-9) and M == pytest.approx(Tw, abs=1e-6)


def test_centre_de_cisaillement_et_gauchissement_deja_connus():
    """Mêmes valeurs que les formules déjà employées par le logiciel, obtenues ici par une intégration générale."""
    for forme, d in (("I", I300), ("U", U200), ("PRS", {"h": 600.0, "b": 300.0, "tw": 10.0, "tf": 20.0, "b2": 180.0, "tf2": 12.0})):
        c, p = calculer(forme, d), to.parois(forme, d)
        assert p.Iw == pytest.approx(c.Iw, rel=5e-3)
    c, p = calculer("U", U200), to.parois("U", U200)
    N, W, _ = to._squelette("U", U200)
    assert p.centre[0] < 0 and abs(p.centre[0]) == pytest.approx(c.e_cisaillement + c.ys, rel=0.01)
    assert to.parois("L", {"h": 100.0, "b": 100.0, "t": 10.0}).Iw == 0.0


# ------------------------------------------------ référence séparée : coques OpenSees, sans théorie de barre

COQUES = json.loads((Path(__file__).parent / "reference_opensees_torsion.json").read_text("utf-8"))["cas"]


@pytest.mark.parametrize("nom", COQUES)
def test_rotation_et_contraintes_contre_des_coques(nom):
    """Barre fléchie et tordue : rotation au milieu et contrainte longitudinale aux bords des semelles. Le maillage ne connaît ni le centre de cisaillement, ni le bimoment."""
    cas = COQUES[nom]
    forme, h, b, tf, tw, *reste = cas["s"]
    d = {"h": h, "b": b, "tf": tf, "tw": tw, **({"b2": reste[0], "tf2": reste[1]} if reste else {})}
    s = ec.Section.creer("x", "U" if forme == "U" else "PRS", d | ({"r": 0.01} if forme == "U" else {}))
    q, L, n = to.parois(s.forme, s.d), float(cas["L"]), 40
    c = s.c
    yg = c.ys - tw / 2 if forme == "U" else 0.0  # depuis l'axe de l'âme
    zg = c.zs if s.forme == "PRS" and reste else h / 2
    ou = {"haut": (0.0, h - tf / 2), "h+": (b / 2, h - tf / 2)}
    # efforts sur la face x > 0, réduits au centre de cisaillement
    xp = cas["ponctuelle"][0][0] if "ponctuelle" in cas else L / 2
    console = "libre" in cas["bouts"]
    x = np.linspace(0, L, n + 1) if console or "repartie" in cas else np.concatenate([np.linspace(0, xp, n), np.linspace(xp, L, n)])
    V, M, T = {}, {}, None
    fy, fz, (y0, z0) = (cas["repartie"][0][1], cas["repartie"][0][2], ou[cas["repartie"][0][0]]) if "repartie" in cas else (cas["ponctuelle"][0][2], cas["ponctuelle"][0][3], ou[cas["ponctuelle"][0][1]])
    for a, f in (("y", fy), ("z", fz)):
        if "repartie" in cas:
            V[a], M[a] = f * (L / 2 - x), -f * x * (L - x) / 2
        elif console:
            V[a], M[a] = np.full(len(x), f), f * (L - x)
        else:
            V[a] = np.where(np.arange(len(x)) < n, f * (L - xp) / L, -f * xp / L)
            M[a] = np.where(x <= xp, -f * (L - xp) / L * x, -f * xp / L * (L - x))
    ys, zs = yg + q.centre[0], zg + q.centre[1]
    T = (y0 - ys) * V["z"] - (z0 - zs) * V["y"]
    gene = tuple(bt == "encastre" for bt in cas["bouts"])
    GIt, EIw = G * c.It, E * q.Iw
    r = to.repondre(x, T, GIt, EIw, gene) if console else to.tenir(x, T, GIt, EIw, gene)[1]
    lieu = cas.get("releve", 0.5) * L
    i = int(np.abs(x - lieu).argmin())
    assert r.phi[0, -1 if console else i] == pytest.approx(cas["phi"][1 if console else 0], rel=0.06 if console else 0.03)  # console : la section se déforme sous la charge au bout libre, effet local qui s'efface quand la barre s'allonge (5,7 % à 2 m, 3,9 % à 4 m)
    N, _, _ = to._squelette(s.forme, s.d)
    p = to._PAR_PAROI  # bord de semelle : premier ou dernier point de contrôle de sa paroi
    for r_, (j, rang) in ({"h+": (0, 0), "b+": (3, 3 * p - 1)} if forme == "U" else {"h-": (0, 0), "h+": (2, p), "b-": (3, 4 * p - 1), "b+": (5, 5 * p - 1)}).items():
        y, z = N[j][0] - (yg + tw / 2 if forme == "U" else 0.0), N[j][1] - zg
        sig = -M["z"][i] * z / c.Iy - M["y"][i] * y / c.Iz + r.B[0, i] * q.w[rang] / q.Iw
        assert sig == pytest.approx(cas["sigma"][r_], abs=0.04 * max(abs(v) for v in cas["sigma"].values())), r_


# ------------------------------------------------ exemples publiés : SCI P385, Design of steel beams in torsion (2011)


def _verifier(s, fy, L, x, Vz, My, Mt, N=0.0, **kw):
    z = np.zeros(len(x))
    e = ec.Efforts("ELU1", x, np.full(len(x), float(N)), z, Vz, Mt, My, z)
    r = ec.verifier(s, ec.Acier("S275", fy, 410.0), ec.Coefficients(courbes_lt="laminee"), ec.Parametres(L, L, L, **kw), [e])
    return r, {c.code: c for c in r.controles}


def test_sci_p385_exemple_1():
    """254 UKC 73, 4 m, 100 kN à 75 mm de l'axe. Publié : a = 1,59 m, φ = 0,053 rad, moment de gauchissement d'une semelle 21,1 kN.m, χLT = 0,95, kzw = 0,96, kα = 1,11. Taux publié 0,66, avec la résistance plastique des semelles ; 0,75 ici, avec la résistance élastique."""
    s, L, P = ec.Section.creer("UKC", "I", {"h": 254.1, "b": 254.6, "tw": 8.6, "tf": 14.2, "r": 12.7}), 4000.0, 100e3
    x = np.r_[np.linspace(0, 2000, 11), np.linspace(2000, 4000, 11)]
    g = np.where(np.arange(22) < 11, 1.0, -1.0)
    r, c = _verifier(s, 275.0, L, x, g * P / 2 + 1.0 * (L / 2 - x), P / 2 * np.minimum(x, L - x) + x * (L - x) / 2, g * 7.5e6 / 2)
    t, d = c["torsion_gauchissement"], c["deversement_torsion"]
    assert math.radians(t.valeurs["φ"][0]) == pytest.approx(0.053, abs=0.001)
    assert d.valeurs["BEd"][0] * 1e9 / (254.1 - 14.2) / 1e6 == pytest.approx(21.1, rel=0.01)
    assert d.valeurs["χLT"][0] == pytest.approx(0.95, abs=0.01) and d.valeurs["kzw"][0] == pytest.approx(0.96, abs=0.005) and d.valeurs["kα"][0] == pytest.approx(1.11, abs=0.005)
    assert 0.66 < d.taux < 0.80 and r.etat == "Partiel"  # méthode étendue hors de son texte : jamais « satisfait »


def test_sci_p385_exemple_4():
    """300 x 100 UKPFC 46 en linteau, 5 m, couple réparti. Publié : φ = 0,0225 rad, moment de gauchissement 0,48 kN.m au droit de l'âme."""
    s, L = ec.Section.creer("PFC", "U", {"h": 300.0, "b": 100.0, "tw": 9.0, "tf": 16.5, "r": 15.0}), 5000.0
    x = np.linspace(0, L, 11)
    _, c = _verifier(s, 265.0, L, x, 11.9 * (L / 2 - x), 11.9 * x * (L - x) / 2, 1.30e6 * (0.5 - x / L))
    assert math.radians(c["torsion_gauchissement"].valeurs["φ"][0]) == pytest.approx(0.0225, rel=0.02)
    assert c["deversement_torsion"].valeurs["BEd"][0] * 1e9 / (300 - 16.5) / 1e6 == pytest.approx(0.48, rel=0.02)


# ------------------------------------------------ ce que la vérification déclare


@pytest.mark.parametrize("ligne, etat", [("inconnue", "Incomplet"), ("ame", "Partiel"), ("gravite", "Partiel"), ("tenue", "Contrôles satisfaits")])
def test_profil_en_u_dans_le_modele(ligne, etat):
    """Jusqu'à la 0.25.1, une poutre en U était « Contrôles satisfaits » avec une simple réserve, sa torsion n'étant pas calculée."""
    m = poutre("UPN200", 4.0, -6.0, ligne_charge=ligne, origine_ligne="Bac vissé" if ligne == "tenue" else "")
    r = analyser(m, PU, M)
    x = verifier_modele(m, r, PU, M)["P1"]
    c = {k.code: k for k in x.controles}
    assert x.etat == etat
    if ligne == "inconnue":
        assert c["torsion_excentree"].taux is None and "où passent les charges" in c["torsion_excentree"].motif
    elif ligne == "tenue":
        assert "torsion_gauchissement" not in c and any("sur déclaration de l'utilisateur" in t for t in x.reserves)
    else:
        assert c["torsion_gauchissement"].taux > c["flexion_y"].taux and any("Ce couple n'est pas transmis" in t for t in x.reserves)


def test_position_favorable_a_justifier():
    with pytest.raises(ValueError, match="se justifie"):
        ParametresBarre(barre="P1", ligne_charge="tenue")


def test_projet_ancien_inchange():
    """Les deux réglages neufs, laissés vides, ne changent pas l'empreinte d'un projet."""
    m = poutre("IPE300")
    d = m.model_dump(mode="json")
    for v in d["verifications"]:
        v.pop("ligne_charge"), v.pop("origine_ligne")
    assert type(m)(**d).empreinte() == m.empreinte() and "ligne_charge" not in json.dumps(m._sans_neuf(m.model_dump(mode="json")))


def test_torsion_avec_compression_reste_non_verifiee():
    s, L, x = ec.Section.creer("IPE300", "I", I300), 5000.0, np.linspace(0, 5000.0, 11)
    r, c = _verifier(s, 235.0, L, x, 10.0 * (L / 2 - x), 10.0 * x * (L - x) / 2, 2e6 * (1 - 2 * x / L), N=-100e3)
    assert c["deversement_torsion"].taux is None and r.etat in ("Incomplet", "Non satisfait") and c["torsion_gauchissement"].taux > 0
    r, c = _verifier(s, 235.0, L, x, 10.0 * (L / 2 - x), 10.0 * x * (L - x) / 2, np.zeros(11), N=-100e3)
    assert "deversement_torsion" not in c and "torsion_gauchissement" not in c
