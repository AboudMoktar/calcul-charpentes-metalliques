"""Câbles et grands déplacements : solutions exactes connues, structures calculées par OpenSees, garde-fous.

Les solutions exactes sont écrites ici à partir de la théorie (intégrales elliptiques, chaînette élastique), sans reprendre aucune formule du logiciel."""

import json
import math
from pathlib import Path

import numpy as np
import pytest
from scipy.optimize import brentq, fsolve
from scipy.spatial.transform import Rotation
from scipy.special import ellipe, ellipeinc, ellipk, ellipkinc
from test_structure import ART, EA, EI, ENC, MATERIAUX, SECTIONS, modele, poutre

from charpente import __version__
from charpente.domaine.erreurs import DonneesInvalides
from charpente.structure import grands_deplacements as gd
from charpente.structure.analytique import axes_locaux
from charpente.structure.modele import Barre, ModeleStructure
from charpente.structure.resultats import INEXPLOITABLE, ResultatAnalyse, analyser
from charpente.structure.selection import empreinte, perimee
from charpente.structure.solveur import Diagnostic
from charpente.structure.verification import verifier_modele

ELU = [dict(id="E", facteurs={"G": 1.0})]
v = lambda a, u: {"valeur": a, "unite": u}  # noqa: E731
SEC = {"TUBE": {"A": v(30, "cm²"), "Iy": v(600, "cm⁴"), "Iz": v(600, "cm⁴"), "It": v(1200, "cm⁴"), "masse": v(0, "kg/m")},
       "MAT": {"A": v(60, "cm²"), "Iy": v(3000, "cm⁴"), "Iz": v(3000, "cm⁴"), "It": v(6000, "cm⁴"), "masse": v(0, "kg/m")},
       "IPE": {"A": v(28.5, "cm²"), "Iy": v(1943, "cm⁴"), "Iz": v(142, "cm⁴"), "It": v(6.98, "cm⁴"), "masse": v(0, "kg/m")},
       "CAB": {"A": v(3, "cm²"), "Iy": v(0.72, "cm⁴"), "Iz": v(0.72, "cm⁴"), "It": v(1.44, "cm⁴"), "masse": v(0, "kg/m")}}


def calc(m, s=SECTIONS, **o):
    m.options.grands_deplacements = True
    for k, x in o.items():
        setattr(m.options, k, x)
    return analyser(m, s, MATERIAUX)


def u(r, p, s="E"):
    return r.deplacement_noeuds(s)[r.points.index(p)]


# ---------------------------------------------------------------- rotations et élément


def test_rotations_finies():
    a = np.random.default_rng(0).normal(0, 1, (50, 3))
    a *= np.minimum(1, 3 / np.linalg.norm(a, axis=1))[:, None]
    assert np.allclose(gd.log(gd.exp(a)), a, atol=1e-12)
    assert np.allclose(gd.log(gd.exp(1e-9 * a)), 1e-9 * a, rtol=1e-6, atol=0)
    h = 1e-6 * np.array([0.3, -0.5, 0.8])  # une petite rotation ajoutée dans l'espace fait varier le vecteur de T⁻¹·h
    assert np.allclose(gd.log(gd.exp(h) @ gd.exp(a[:9])) - a[:9], (gd._inverse_tangente(a[:9]) @ h), atol=1e-11)


def _element(q=(0, 0, 0)):
    R = axes_locaux((0, 0, 0), (1.3, 0.4, 0.7), 20).T[None]
    X = np.array([[1.3, 0.4, 0.7]])
    L = np.linalg.norm(X, axis=1)
    f = lambda ei: (4 * ei / L, 2 * ei / L)  # noqa: E731
    return gd._Poutres(np.array([0]), X, L, R, np.array([500.0]), np.array([20.0]), {1: f(30.0), 2: f(11.0)}, np.zeros((1, 2)), np.array(q, float)[None, :, None] * np.ones((1, 3, 2)), np.zeros(1), np.array([False]))


def test_un_mouvement_de_solide_ne_cree_aucun_effort():
    p, R = _element(), gd.exp(np.array([[1.1, -0.7, 1.4]]))
    d = np.array([[2.0, -3.0, 5.0]])
    f = p(d, d + (R @ p.X[..., None])[..., 0] - p.X, R, R, 0.0)
    assert np.abs(f).max() < 1e-11


def test_les_efforts_derivent_de_l_energie():
    """L'énergie élastique est écrite ici directement ; ses dérivées par rapport à douze petits mouvements sont les efforts de l'élément."""
    p, rng = _element(), np.random.default_rng(1)

    def energie(u1, u2, R1, R2):
        c = p.X + u2 - u1
        lc = np.linalg.norm(c)
        T1, T2 = (R1 @ p.R0)[0], (R2 @ p.R0)[0]
        e1 = c[0] / lc
        e3 = np.cross(e1, T1[:, 1] + T2[:, 1])
        e3 /= np.linalg.norm(e3)
        F = np.array([e1, np.cross(e3, e1), e3])
        a, b = gd.log(F @ T1), gd.log(F @ T2)
        L = p.L[0]
        eps = lc / L - 1 + sum(2 * a[i] ** 2 - a[i] * b[i] + 2 * b[i] ** 2 for i in (1, 2)) / 30
        return 500 * L * eps**2 / 2 + 20 / L * (b[0] - a[0]) ** 2 / 2 + sum(2 * ei / L * (a[i] ** 2 + a[i] * b[i] + b[i] ** 2) for i, ei in ((1, 30.0), (2, 11.0)))

    x = [rng.normal(0, 0.2, (1, 3)), gd.exp(rng.normal(0, 0.5, (1, 3))), rng.normal(0, 0.2, (1, 3)), gd.exp(rng.normal(0, 0.5, (1, 3)))]
    f = p(x[0], x[2], x[1], x[3], 0.0)[0]
    for j in range(12):
        e = []
        for h in (1e-5, -1e-5):
            y, d = list(x), h * np.eye(3)[j % 3]
            y[j // 3] = gd.exp(d) @ y[j // 3] if j // 3 % 2 else y[j // 3] + d
            e.append(energie(y[0], y[2], y[1], y[3]))
        assert (e[0] - e[1]) / 2e-5 == pytest.approx(f[j], abs=1e-7 * np.abs(f).max())


# ---------------------------------------------------------------- solutions exactes


def _elastica(beta):
    """Console inextensible, force transversale P en bout, β = P·L²/EI (Bisshopp et Drucker, 1945) : positions x/L et flèche/L."""
    t = brentq(lambda t: (lambda k: ellipk(k) - ellipkinc(math.asin(1 / math.sqrt(2 * k)), k))((1 + math.sin(t)) / 2) - math.sqrt(beta), 1e-6, math.pi / 2 - 1e-9)
    k = (1 + math.sin(t)) / 2
    return math.sqrt(2 * math.sin(t) / beta), 1 - 2 / math.sqrt(beta) * (ellipe(k) - ellipeinc(math.asin(1 / math.sqrt(2 * k)), k))


@pytest.mark.parametrize("beta", [0.5, 2, 6, 10])
def test_console_en_grande_flexion(beta):
    L = 40.0  # l'allongement est alors négligeable : EI/(EA·L²) = 5e-6
    r = calc(poutre(L, {"A": ENC}, noeuds=[dict(point="B", fz=-beta * EI / L**2)], combis=ELU))
    x, f = _elastica(beta)
    assert 1 + u(r, "B")[0] / L == pytest.approx(x, rel=2e-4) and -u(r, "B")[2] / L == pytest.approx(f, rel=2e-4)
    assert r.enveloppe("P", ["E"])["My"][0].valeur == pytest.approx(-beta * EI / L * x, rel=2e-4)  # moment d'encastrement : force × bras réel
    assert not any(a.startswith(INEXPLOITABLE) for a in r.avertissements)


def test_enroulement_en_cercle():
    """Un moment 2π·EI/L au bout d'une console l'enroule en cercle complet."""
    L = 40.0
    r = calc(poutre(L, {"A": ENC}, noeuds=[dict(point="B", my=-2 * math.pi * EI / L)], combis=ELU))
    assert np.abs(u(r, "B")[[0, 2]] + [L, 0]).max() < 1e-3 * L
    m = u(r, "P à 20,000 m")
    assert m[2] == pytest.approx(L / math.pi, rel=2e-3)  # diamètre du cercle


@pytest.mark.parametrize("part,tient", [(0.9, True), (0.99, True), (1.01, False), (1.6, False)])
def test_charge_d_euler(part, tient):
    L = 6.0
    P = math.pi**2 * EI / L**2 / (1 + math.pi**2 * EI / L**2 / EA)
    m = poutre(L, {"A": ART, "B": ["dz"]}, noeuds=[dict(point="B", fx=-part * P)], combis=ELU)
    if tient:
        assert u(calc(m), "B")[0] < 0
    else:
        with pytest.raises(gd.ChargeLimite, match="perd sa stabilité") as e:
            calc(m)
        assert e.value.part == pytest.approx(1 / part, abs=0.01)


def _bielles(w, h=0.5, b=5.0):
    """Deux bielles en V renversé (treillis de von Mises) : force qui abaisse le sommet de w."""
    l0, l = math.hypot(h, b), math.hypot(h - w, b)
    return 2 * EA * (l0 - l) / l0 * (h - w) / l


def _v_renverse(P):
    li = dict(relache_i=["My"], relache_j=["My"])
    return modele({"A": (-5, 0), "S": (0, 0.5), "B": (5, 0)}, [dict(id="1", i="A", j="S", profil="R", **li), dict(id="2", i="S", j="B", profil="R", **li)], {"A": ART, "B": ART}, noeuds=[dict(point="S", fz=-P)], combis=ELU)


def test_claquage():
    """Bielles très raides en flexion : la ruine est un claquage. Avant la charge limite, le déplacement exact ; au-delà, un refus chiffré."""
    raide = {"R": {**SECTIONS["S"], "Iy": v(4e6, "cm⁴")}}
    w = np.linspace(0, 0.5, 100001)
    F = np.array([_bielles(x) for x in w])
    k = int(F.argmax())
    r = calc(_v_renverse(0.95 * F[k]), raide)
    assert -u(r, "S")[2] == pytest.approx(brentq(lambda x: _bielles(x) - 0.95 * F[k], 0, w[k]), rel=1e-5)
    with pytest.raises(gd.ChargeLimite) as e:
        calc(_v_renverse(1.25 * F[k]), raide)
    assert e.value.part == pytest.approx(0.8, abs=0.01)


def _chainette(L, h, vide, ea, poids):
    """Tension horizontale et réaction haute d'un câble élastique pesant (Irvine, 1981). poids : poids total."""
    w = poids / vide

    def ecart(y):
        H, V = y
        return [H * vide / ea + H / w * (math.asinh(V / H) - math.asinh((V - poids) / H)) - L,
                poids * vide / ea * (V / poids - 0.5) + H / w * (math.sqrt(1 + (V / H) ** 2) - math.sqrt(1 + ((V - poids) / H) ** 2)) - h]

    return min((s for s in (fsolve(ecart, [poids * f, poids / 2 + poids * f * h / L], xtol=1e-13, full_output=True) for f in (0.2, 0.5, 1, 3, 10, 40)) if s[2] == 1), key=lambda s: abs(s[1]["fvec"]).max())[0]


@pytest.mark.parametrize("L,h,pose", [(30, 0, {}), (30, 0, dict(tension_pose=40)), (30, 0, dict(surlongueur=3)), (30, 6, dict(surlongueur=1)), (20, 0, dict(surlongueur=25))])
def test_cable_pesant(L, h, pose):
    corde, ea, q = math.hypot(L, h), 210e6 * 3e-4, 0.5
    m = modele({"A": (0, 0, 0), "B": (L, 0, h)}, [dict(id="C", i="A", j="B", profil="CAB", cable=True, **pose)], {"A": ENC, "B": ENC}, [dict(barre="C", q1=-q)], plan=False, combis=ELU)
    r = calc(m, SEC)
    vide = corde / (1 + pose.get("tension_pose", 0) / ea) * (1 + pose.get("surlongueur", 0) / 100)
    H, V = _chainette(L, h, vide, ea, q * corde)
    R = r.reactions_noeuds("E")[r.points.index("B")]
    assert R[0] == pytest.approx(H, rel=2e-3) and R[2] == pytest.approx(V, rel=2e-3)
    assert r.enveloppe("C", ["E"])["N"][1].valeur == pytest.approx(math.hypot(H, V), rel=5e-3)
    assert r.enveloppe("C", ["E"])["My"][1].valeur == 0


@pytest.mark.parametrize("part,ecart", [(1.0, 1e-2), (0.05, 6e-4)])
def test_petits_deplacements_comme_au_second_ordre(part, ecart):
    """Portique à croix détendue et liaisons articulées : l'analyse au second ordre, écrite autrement, donne la même chose, d'autant mieux que la charge est petite.

    À pleine charge, la tête se déplace de 58 mm pour 5 m : l'écart de 0,6 % vient des rotations, que le second ordre suppose petites."""
    charge = [dict(id="E", facteurs={"G": part})]
    li = dict(relache_i=["My"], relache_j=["My"])

    def m():
        return modele({"A": (0, 0), "B": (8, 0), "C": (0, 5), "D": (8, 5)}, [("P1", "A", "C"), ("P2", "B", "D"), dict(id="T", i="C", j="D"), dict(id="X1", i="A", j="D", traction_seule=True, **li),
                      dict(id="X2", i="B", j="C", traction_seule=True, **li)], {"A": ART, "B": ART}, [dict(barre="T", q1=-20)], [dict(point="C", fx=30, fz=-100), dict(point="D", fz=-100)], combis=charge)

    a, b = analyser(_avec(m(), second_ordre=True), SECTIONS, MATERIAUX), calc(m())
    assert b.complements["detendues"] == a.complements["detendues"] == {"E": ["X2"]}
    for x in ("P1", "P2", "T", "X1"):
        for k in ("N", "My"):
            for i in (0, 1):
                assert b.enveloppe(x, ["E"])[k][i].valeur == pytest.approx(a.enveloppe(x, ["E"])[k][i].valeur, abs=ecart * part * 200)


def _avec(m, **o):
    for k, x in o.items():
        setattr(m.options, k, x)
    return m


def test_liaisons_semi_rigides_et_tassement():
    """Mêmes données qu'au premier ordre, charge infime : les abouts articulés, semi-rigides, les ressorts et les tassements y sont décrits autrement."""
    from charpente.structure.modele import Appui, DeplacementImpose

    def m():
        x = modele({"A": (0, 0), "B": (4, 0), "C": (9, 0)}, [dict(id="1", i="A", j="B", raideur_j={"My": 900.0}), dict(id="2", i="B", j="C", relache_j=["My"])], {"A": ENC, "C": ["dz"]},
                   [dict(barre="1", q1=-0.01, q2=-0.03), dict(barre="2", q1=-0.02)], combis=ELU)
        x.appuis.append(Appui(point="B", ressorts={"dz": 800.0}))
        x.deplacements_imposes = [DeplacementImpose(cas="G", point="C", dz=-0.01)]
        return x

    a, b = analyser(m(), SECTIONS, MATERIAUX), calc(m())
    assert np.abs(u(b, "B") - u(a, "B")).max() < 1e-5 * np.abs(u(a, "B")).max()
    for x in "12":
        for i in (0, 1):
            assert b.enveloppe(x, ["E"])["My"][i].valeur == pytest.approx(a.enveloppe(x, ["E"])["My"][i].valeur, rel=1e-4, abs=1e-5)


def _lisse(q):
    """Lisse décalée de 150 mm, tenue à un bout et coulissante à l'autre, entre deux poteaux inégaux."""
    return modele({"A": (0, 0, 0), "B": (0, 0, 4), "C": (5, 0, 0), "D": (5, 0, 4), "E": (0, 0, 2), "F": (5, 0, 2)},
                  [dict(id="P1", i="A", j="B"), dict(id="P2", i="C", j="D", profil="T"), dict(id="L", i="E", j="F", decalage_y=150, relache_i=["My", "Mz"], relache_j=["N", "My", "Mz"])], {"A": ENC, "C": ENC},
                  [dict(barre="L", direction="y", q1=q), dict(barre="L", q1=-q / 3)], [dict(point="B", fx=q, fz=-5 * q)], plan=False, combis=ELU, options=dict(excentricites=True))


def test_barre_decalee_et_about_coulissant():
    """Sous une charge infime, mêmes déplacements et mêmes moments qu'au premier ordre ; sous la vraie, l'about coulisse sans effort normal et l'équilibre reste exact."""
    a, b = analyser(_lisse(0.02), SECTIONS, MATERIAUX), calc(_lisse(0.02))
    for p in "BDEF":
        assert np.abs(u(b, p) - u(a, p)).max() < 2e-3 * np.abs(u(a, "B")).max()  # second ordre : N/Ncr = 0,1 %
    for x in ("P1", "P2", "L"):
        for k in ("My", "Mz"):
            for i in (0, 1):
                assert b.enveloppe(x, ["E"])[k][i].valeur == pytest.approx(a.enveloppe(x, ["E"])[k][i].valeur, abs=2e-4)
    r = calc(_lisse(6.0))
    t = [k for k, x in enumerate(r.barres) if x == "L"][-1]
    assert abs(b.extremites[-1, t, 6]) < 1e-3 * abs(b.extremites[-1, t, 7])  # l'about coulisse selon l'axe que lui donne son nœud
    assert np.abs(r.extremites[-1, t, 10:]).max() < 0.02  # kN.m, pour 18,75 en travée : la torsion transmise n'est plus tout à fait dans l'axe d'un about qui a tourné
    R, X = r.reactions_noeuds("E"), r.noeuds + r.deplacement_noeuds("E")[:, :3]
    assert np.abs(R[:, :3].sum(axis=0) + [6.0, 30.0, -10.0 - 30.0]).max() < 1e-6
    ks = [r.points.index(p) for p in "AC"]  # moments par rapport à l'origine, sur la structure déformée : la charge de tête, puis celle de la lisse, tronçon par tronçon
    ts = [k for k, x in enumerate(r.barres) if x == "L"]
    f = np.array([0, 6.0, -2.0])
    M = sum(R[k, 3:] + np.cross(X[k], R[k, :3]) for k in ks) + np.cross(X[r.points.index("B")], [6.0, 0, -30.0])
    W = r.deplacement_noeuds("E")[:, 3:]
    milieux = [np.mean([X[n] + Rotation.from_rotvec(W[n]).apply(r.excentre[k]) for n in r.connexion[k]], axis=0) for k in ts]
    M = M + sum(np.cross(x, f * r.longueur[k]) for k, x in zip(ts, milieux, strict=True))
    assert np.abs(M).max() < 0.05  # kN.m, pour 60 : à l'about qui coulisse, la lisse n'est plus tout à fait au bout de son bras


def test_hangar_entier_contre_opensees():
    """Hangar de démonstration, barres décalées, lisses coulissantes et croix détendues. Le poids des tirants est posé à leurs bouts, des deux côtés. OpenSees néglige le bras créé par le glissement des lisses :
    il reste 2,3 % d'écart sur un déplacement. L'analyse au second ordre, qui ignore le couplage de la flexion et de la torsion, s'en écarte de 15 % et plus."""
    import gzip

    from test_verification import M, P

    from charpente.sections import bibliotheque as bib
    from charpente.structure import nonlineaire as nl
    from charpente.structure.analytique import construire

    ici = Path(__file__).parent
    ref = json.loads((ici / "reference_opensees_hangar.json").read_text("utf-8"))
    m = ModeleStructure.model_validate(json.loads(gzip.decompress((ici.parent / "demonstrations/0.17.2/EXEMPLE-1.modele.json.gz").read_bytes()))["modele"])
    a = construire(m, {**P, **{x["cle"]: x["caracteristiques"] for x in bib.lignes()}}, M, ref["divisions"])
    souples = {b.id for b in m.barres if b.traction_seule}
    for t in [t for b in souples for t in a.troncons[b]]:
        q = np.einsum("ji,cje->cie", a.rotation[t], a.q[:, t]) * a.longueur[t]
        for e in (0, 1):
            a.f_noeuds[:, a.connexion[t, e], :3] += (2 * q[..., e] + q[..., 1 - e]) / 6
        a.q[:, t] = 0.0
    for c in [c for c in m.combinaisons if c.id in ref]:
        f, x = np.array([c.facteurs.get(k, 0.0) for k in a.cas]), ref[c.id]
        v = np.array(x["u_mm"])
        ecart = lambda e, v=v: 1e3 * np.abs(e.deplacements[:, :3] - v / 1e3).max() / np.abs(v).max()  # noqa: E731
        g = gd.combinaison(a, f, souples, {})
        assert ecart(g) < 0.025 and ecart(nl.combinaison(a, f, True, souples)) > 0.12
        assert np.abs(g.reactions[x["appuis"]] - x["reactions"]).max() < 0.08  # kN et kN.m, pour 16


# ---------------------------------------------------------------- OpenSees, structures décrites deux fois

REF = json.loads((Path(__file__).parent / "reference_opensees_grands.json").read_text(encoding="utf-8"))


def _ossature():
    P = {"A": (0, 0), "B": (6, 0), "C": (6, 5), "D": (0, 5)}
    T = ("AB", "BC", "DC", "AD")
    return modele({**{k + "0": (*p, 0) for k, p in P.items()}, **{k: (*p, 6) for k, p in P.items()}},
                  [dict(id="P" + k, i=k + "0", j=k, profil="IPE") for k in P] + [dict(id="T" + a + b, i=a, j=b, profil="IPE") for a, b in T], {k + "0": ENC for k in P},
                  [dict(barre="T" + k, q1=-3) for k in T], [dict(point=k, fx=12 if k in "AB" else 0, fy=4 if k in "AB" else 0, fz=-25) for k in P], plan=False, combis=ELU)


HAUBANS = {"H1": (12, 0, 0), "H2": (0, 12, 0), "H3": (-12, 0, 0), "H4": (0, -12, 0)}


def _mat(profil="MAT"):
    return modele({"P": (0, 0, 0), "T": (0, 0, 20), **HAUBANS}, [dict(id="M", i="P", j="T", profil=profil), *(dict(id="c" + k, i=k, j="T", profil="CAB", cable=True, tension_pose=15) for k in HAUBANS)],
                  {"P": ["dx", "dy", "dz", "rz"], **{k: ENC for k in HAUBANS}}, [dict(barre="M", direction="x", q1=0.3), *(dict(barre="c" + k, q1=-0.025) for k in HAUBANS)], [dict(point="T", fx=8, fy=3, fz=-20)],
                  plan=False, combis=ELU)


def _porteur():
    return modele({"G": (0, 0, 0), "Q": (10, 0, 0.75), "R": (30, 0, 2.25), "D": (40, 0, 3)}, [dict(id="c", i="G", j="D", profil="CAB", cable=True, tension_pose=5)], {"G": ENC, "D": ENC},
                  [dict(barre="c", q1=-0.025)], [dict(point="Q", fz=-10), dict(point="R", fz=-4)], plan=False, combis=ELU)


def _equerre():
    return modele({"O": (0, 0, 0), "K": (4, 0, 0), "S": (4, 3, 0)}, [dict(id="1", i="O", j="K", profil="TUBE"), dict(id="2", i="K", j="S", profil="TUBE")], {"O": ENC}, noeuds=[dict(point="S", fx=5, fz=-12)],
                  plan=False, combis=ELU)


@pytest.mark.parametrize("nom,faire,ecart", [("ossature", _ossature, 5e-3), ("mât haubané", _mat, 2e-3), ("câble porteur", _porteur, 1e-3), ("console en équerre", _equerre, 1e-3)])
def test_structures_calculees_par_opensees(nom, faire, ecart):
    r, ref = calc(faire(), SEC), REF[nom]
    grand = max(abs(x) for d in ref["déplacements"].values() for x in d)
    for p, d in ref["déplacements"].items():
        assert np.abs(u(r, p)[:3] - d).max() < ecart * grand
    R = r.reactions_noeuds("E")
    fort = np.abs(np.array(list(ref["réactions"].values()))).reshape(-1, 2, 3).max(axis=(0, 2))
    for p, f in ref["réactions"].items():
        e = np.abs(R[r.points.index(p)] - f)
        assert e[:3].max() < ecart * fort[0] and e[3:].max() < ecart * fort[1] + 1e-6
    for k, n in ref.get("tension en tête", {}).items():
        assert r.enveloppe("c" + k, ["E"])["N"][1].valeur == pytest.approx(n, abs=0.05)


def test_mat_trop_fin_pour_ses_haubans():
    """La tension de pose comprime le mât de 51 kN, sa charge d'Euler est de 31 kN. OpenSees ne trouve pas non plus d'équilibre."""
    with pytest.raises(gd.ChargeLimite, match="tension de pose"):
        calc(_mat("TUBE"), SEC)


# ---------------------------------------------------------------- garde-fous


def test_un_cable_demande_les_grands_deplacements():
    m = _porteur()
    with pytest.raises(DonneesInvalides, match="Grands déplacements et câbles"):
        analyser(m, SEC, MATERIAUX)


@pytest.mark.parametrize("option,texte", [(dict(charge_critique=True), "αcr"), (dict(modes=3), "modes propres"), (dict(defaut_arc=True), "défaut en arc")])
def test_options_non_traitees(option, texte):
    with pytest.raises(DonneesInvalides, match=texte):
        calc(_porteur(), SEC, **option)


def test_donnees_refusees():
    with pytest.raises(DonneesInvalides, match="définissez les combinaisons"):
        calc(poutre(4, {"A": ENC}, noeuds=[dict(point="B", fz=-1)]))
    with pytest.raises(ValueError, match="pas les deux"):
        Barre(id="C", i="A", j="B", cable=True, tension_pose=5, surlongueur=1)


def test_un_cable_n_est_jamais_presente_comme_verifie():
    """Un câble très loin de sa limite reste « Incomplet », sans taux ; le poteau qu'il tient est vérifié."""
    from test_verification import M, P

    tube = next(k for k in P if k.startswith(("CHS", "TRON", "Tube")) or " x " in k.lower())
    m = modele({"A": (0, 0, 0), "T": (0, 0, 6), "H": (5, 0, 0)}, [dict(id="P", i="A", j="T", profil="HEA200", materiau="S235"), dict(id="C", i="H", j="T", profil=tube, materiau="S235", cable=True, tension_pose=2)],
               {"A": ENC, "H": ENC}, noeuds=[dict(point="T", fx=-4)], plan=False, combis=[*ELU, dict(id="S", type="ELS", facteurs={"G": 0.7})])
    m.options.grands_deplacements = True
    x = verifier_modele(m, analyser(m, P, M), P, M)
    assert x["C"].etat == "Incomplet" and x["C"].taux is None and "1993-1-11" in x["C"].motif
    assert x["P"].taux and not any("premier ordre" in t for t in x["P"].reserves)


def test_ancien_projet_meme_empreinte():
    m = _equerre()
    d = m.model_dump(mode="json")
    for b in d["barres"]:
        for k in ("cable", "tension_pose", "surlongueur"):
            b.pop(k)
    d["options"].pop("grands_deplacements")
    ancien = ModeleStructure.model_validate(d)
    assert ancien.empreinte() == m.empreinte() and ancien.empreinte_analyse() == m.empreinte_analyse()
    avant = m.empreinte_analyse(), empreinte(m)
    m.options.grands_deplacements = True
    assert m.empreinte_analyse() != avant[0] and empreinte(m) != avant[1]


def test_combinaisons_triees_d_un_ancien_projet_gardees():
    """Les options nouvelles, éteintes, ne changent pas l'empreinte d'un projet conçu par une version passée. Ses combinaisons sont pourtant refaites depuis la 0.26.0 : leurs règles et leur tri ont changé, et un tri qui ignorait la torsion ne peut plus servir."""
    import gzip

    for v_ in ("0.15.0", "0.16.0", "0.17.1", "0.17.2"):
        f = Path(__file__).parents[1] / f"demonstrations/{v_}/EXEMPLE-1.modele.json.gz"
        m = ModeleStructure.model_validate(json.loads(gzip.decompress(f.read_bytes()))["modele"])
        assert m.selection and m.selection["empreinte"] == empreinte(m) and perimee(m), v_
        m.selection["version"] = __version__
        assert not perimee(m), v_


def test_resultat_enregistre_et_relu():
    r = calc(_mat(), SEC)
    x = ResultatAnalyse.depuis_json(json.loads(json.dumps(r.en_json())))
    assert np.array_equal(x.extremites, r.extremites) and x.complements["grands_deplacements"]
    assert any("Câbles sans flexion" in h for h in x.hypotheses) and "résistance des câbles et de leurs ancrages" in x.non_traite


# ---------------------------------------------------------------- seuils d'instabilité


def _euler(part, e=0.0, L=6.0):
    """Barre bi-articulée, N = part·Pcr, avec ses deux moments d'about N·e (excentricité)."""
    P = math.pi**2 * EI / L**2
    return poutre(L, {"A": ART, "B": ["dz"]}, noeuds=[dict(point="B", fx=-part * P, my=part * P * e * L), *([dict(point="A", my=-part * P * e * L)] if e else [])], combis=ELU)


@pytest.mark.parametrize("part", [0.3, 0.6, 0.9])
def test_rigidite_restante_exacte(part):
    """Barre parfaite : la part de rigidité laissée par l'effort normal est 1 - P/Pcr, et le seuil annoncé est Pcr."""
    x = calc(_euler(part)).complements["stabilite"]["E"]
    assert x["reste"] == pytest.approx(1 - part, abs=4e-3) and x["seuil"] == pytest.approx(1 / part, rel=4e-3) and "texte" not in x


@pytest.mark.parametrize("e,ecart", [(1e-3, 0.01), (1e-2, 0.02), (3e-2, 0.06)])
def test_seuil_franchi_d_une_barre_imparfaite(e, ecart):
    """Jusqu'à la 0.25.1, une barre un peu courbe passait sa charge d'Euler sans un mot : l'équilibre suivant est stable, la barre pliée. Barre parfaite : 1/1,6 = 62,5 % de la charge.

    Plus la barre est imparfaite, plus le passage est progressif, et plus le seuil annoncé est au-dessus de celui de la barre parfaite : 8 % pour une excentricité de L/33."""
    r = calc(_euler(1.6, e))
    x = r.complements["stabilite"]["E"]
    assert x["seuil"] == pytest.approx(0.625, abs=ecart) and "bifurcation" in x["texte"]
    assert r.avertissements[0].startswith(INEXPLOITABLE) and "seuil d'instabilité franchi" in r.avertissements[0]


@pytest.mark.parametrize("e", [1e-3, 1e-2])
def test_seuil_proche_dit_sans_blocage(e):
    r = calc(_euler(0.9, e))
    assert r.complements["stabilite"]["E"]["seuil"] == pytest.approx(1 / 0.9, rel=0.03)
    assert not any(a.startswith(INEXPLOITABLE) for a in r.avertissements) and any("Seuil d'instabilité élastique estimé à 1,1" in a for a in r.avertissements)


@pytest.mark.parametrize("beta", [2, 6, 10])
def test_grande_flexion_sans_seuil(beta):
    """Une console très souple se plie sans jamais perdre sa stabilité : aucun seuil ne doit être inventé."""
    r = calc(poutre(40.0, {"A": ENC}, noeuds=[dict(point="B", fz=-beta * EI / 1600)], combis=ELU))
    x = r.complements["stabilite"]["E"]
    assert "texte" not in x and x["reste"] > 0.99 and not any("euil d'instabilité" in a or a.startswith(INEXPLOITABLE) for a in r.avertissements)
    assert len(r.avertissements) == 1 and "se déplace de" in r.avertissements[0]  # 27 à 133 m pour une console de 40 m : dit, depuis la 0.26.0, sans être bloqué


@pytest.mark.parametrize("m_", [1.1, 1.5, 2.1, 2.3, 4.0])
def test_claquage_arrete_quelle_que_soit_la_charge(m_):
    """Poutre de 30 m cintrée de 2,3 fois son rayon de giration, entre articulations fixes, forces aux nœuds en demi-sinus. OpenSees, piloté en déplacement : limite à 0,2159 kN/m. À 0,4632 kN/m, 2,1 fois la limite théorique, le premier pas tombait juste après elle, et la forme retournée était rendue sans un mot."""
    r_ = math.sqrt(4000 / 50) / 100
    L, n, f0 = 30.0, 8, 2.3 * r_
    q = m_ * 0.2205483658112523
    x = [L * k / n for k in range(n + 1)]
    m = modele({f"N{k}": (x[k], f0 * math.sin(math.pi * x[k] / L)) for k in range(n + 1)}, [(f"B{k}", f"N{k}", f"N{k + 1}") for k in range(n)], {"N0": ART, f"N{n}": ART},
               noeuds=[dict(point=f"N{k}", fz=-q * L / n * math.sin(math.pi * x[k] / L)) for k in range(1, n)], combis=ELU)
    with pytest.raises(gd.ChargeLimite) as e:
        calc(m)
    assert e.value.part * q == pytest.approx(0.2159, rel=0.02)


def test_deux_structures_voisines_ont_chacune_leur_seuil():
    """Barre excentrée à 1,15 fois sa charge critique, et barre droite, sans lien avec elle, à 0,93 fois la sienne. La rigidité de la seconde, qui baisse encore, cachait le seuil franchi par la première : « 1,02 fois » au lieu de 87 %."""
    a, b = _euler(1.15, 1e-2), _euler(0.93, 1e-5)
    for p in b.points:
        p.x += 50.0
    nom = {x.id: f"{x.id}b" for x in [*b.points, *b.barres]}
    for x in b.points:
        x.id = nom[x.id]
    for x in b.barres:
        x.id, x.i, x.j = nom[x.id], nom[x.i], nom[x.j]
    for x in b.appuis:
        x.point = nom[x.point]
    for x in b.charges_points:
        x.point = nom[x.point]
    a.points, a.barres, a.appuis, a.charges_points = [*a.points, *b.points], [*a.barres, *b.barres], [*a.appuis, *b.appuis], [*a.charges_points, *b.charges_points]
    x = calc(a).complements["stabilite"]["E"]
    assert "franchi" in x["texte"] and x["seuil"] == pytest.approx(1 / 1.15, abs=0.04)


def test_bifurcation_et_point_limite_distingues():
    """Une barre droite trop chargée flambe : elle a une autre forme d'équilibre. Deux bielles en V qui se retournent n'ont plus d'équilibre voisin."""
    with pytest.raises(gd.ChargeLimite, match="par bifurcation") as x:
        calc(_euler(2.0))
    assert x.value.part == pytest.approx(0.5, abs=0.01) and x.value.nature is Diagnostic.INSTABLE
    raide = {"R": {**SECTIONS["S"], "Iy": v(4e6, "cm⁴")}}
    F = max(_bielles(w) for w in np.linspace(0, 0.5, 5001))
    with pytest.raises(gd.ChargeLimite, match="par point limite") as x:
        calc(_v_renverse(1.25 * F), raide)
    assert x.value.part == pytest.approx(0.8, abs=0.01) and x.value.nature is Diagnostic.INSTABLE


def test_rotation_au_dela_d_un_demi_tour():
    """Le contrôle des sauts comparait des vecteurs de rotation, repliés à un demi-tour : un petit pas qui passait π était pris pour un saut."""
    from charpente.structure.analytique import construire

    a = gd.nl._restreindre(construire(poutre(40.0, {"A": ENC}, noeuds=[dict(point="B", my=-2 * math.pi * EI / 40)], combis=ELU), SECTIONS, MATERIAUX, 16), np.ones(1))
    s = gd.Systeme(a, set(), {})
    u0, R0 = s.depart()
    tourne = lambda t: (u0, gd.exp(np.array([0.0, t, 0.0])) @ R0)  # noqa: E731
    w = s.mouvements(tourne(math.pi + 0.01), tourne(math.pi - 0.01)).reshape(-1, 6)[0]
    assert w[3:] == pytest.approx([0, 0.02, 0], abs=1e-9)


def test_seuil_cherche_au_dela_de_trois_modes_voisins():
    """Une barre excentrée à 1,15 fois sa charge critique parmi quatre autres à 0,99 : trois modes suivis ne la voyaient plus.

    Le seuil est annoncé de 0,82 à 0,88 au lieu de 0,87 selon l'arrondi, et parfois au nom d'une barre voisine : les quatre modes presque égaux se mélangent. Trop tôt est admis, trop tard non. Défaut ouvert au registre."""
    L, P = 6.0, math.pi**2 * EI / 36
    parts, e = [1.15, 0.99, 0.99, 0.99, 0.99], [1e-2, 1e-4, 1e-4, 1e-4, 1e-4]
    m = modele({f"{c}{k}": (x, 3.0 * k) for k in range(5) for c, x in (("A", 0.0), ("B", L))}, [(f"P{k}", f"A{k}", f"B{k}") for k in range(5)], {f"A{k}": ART for k in range(5)} | {f"B{k}": ["dz"] for k in range(5)},
               noeuds=[c for k, (p, x) in enumerate(zip(parts, e, strict=True)) for c in (dict(point=f"B{k}", fx=-p * P, my=p * P * x * L), dict(point=f"A{k}", my=-p * P * x * L))], combis=ELU)
    x = calc(m).complements["stabilite"]["E"]
    assert "franchi" in x["texte"] and 1 / 1.15 - 0.06 < x["seuil"] < 1 / 1.15 + 0.03
