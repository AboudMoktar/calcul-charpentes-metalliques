"""Panneaux reliés aux barres : l'élément seul, le maillage, la liaison avec les barres, puis des structures entières calculées aussi par OpenSees."""

import json
from pathlib import Path

import numpy as np
import pytest
import scipy.sparse.linalg as spl

from test_seisme import cat  # noqa: F401

from charpente.domaine.erreurs import DonneesInvalides
from charpente.structure import panneaux as pn
from charpente.structure.modele import Appui, Barre, CasCharge, ChargePanneau, ChargePoint, Combinaison, ModeleStructure, Panneau, Phase, Point
from charpente.structure.resultats import ResultatAnalyse, analyser

E, NU = 210e6, 0.3
ENC = ["dx", "dy", "dz", "rx", "ry", "rz"]


def g(v, u):
    return {"valeur": v, "unite": u}


def _sec(a, it, iy, iz, masse=1e-9):
    return {"A": g(a, "cm²"), "It": g(it, "cm⁴"), "Iy": g(iy, "cm⁴"), "Iz": g(iz, "cm⁴"), "masse": g(masse, "kg/m")}


SECTIONS = {"H": _sec(53.8, 20.98, 3692, 1336), "I": _sec(53.8, 20.12, 8356, 603.8), "X": _sec(3, 1, 1, 1), "0": _sec(0.01, 0.0001, 0.0001, 0.0001)}
MATERIAUX = {"M": {"E": g(210000, "MPa"), "nu": g(0.3, "-"), "rho": g(7850, "kg/m³"), "fy": g(235, "MPa")}}


# ------------------------------------------------------------------ élément


def _grille(C, n1, n2, distord=0.0):
    s, t = np.meshgrid(np.linspace(0, 1, n1 + 1), np.linspace(0, 1, n2 + 1))
    rng, dedans = np.random.default_rng(1), (s > 0) & (s < 1) & (t > 0) & (t < 1)
    s, t = s + dedans * rng.uniform(-1, 1, s.shape) * distord / n1, t + dedans * rng.uniform(-1, 1, s.shape) * distord / n2
    k = np.arange(s.size).reshape(n2 + 1, n1 + 1)
    return pn._position(np.array(C, float), s.ravel(), t.ravel()), np.stack([k[:-1, :-1], k[:-1, 1:], k[1:, 1:], k[1:, :-1]], -1).reshape(-1, 4), k


def _coques(X, M, t, R, e=E, nu=NU):
    return pn.Coques(X, M, np.tile([t, e, nu], (len(M), 1)), np.tile(R, (len(M), 1, 1)))


def _resoudre(c, f, bloque, impose=None):
    K, l = c.matrice(), ~bloque.ravel()
    U = np.zeros(c.n) if impose is None else np.where(l, 0.0, impose.ravel())
    U[l] = spl.spsolve(K[l][:, l].tocsc(), f.ravel()[l] - (K[l][:, ~l] @ U[~l]))
    return U.reshape(-1, 6)


def _tourne():
    R = np.linalg.qr(np.random.default_rng(0).normal(size=(3, 3)))[0]
    return R * np.sign(np.linalg.det(R))


def test_mouvement_de_solide_sans_effort():
    R = _tourne()
    X, M, _ = _grille([[0, 0, 0], [2.4, 0, 0], [3, 1.7, 0], [0.3, 2, 0]], 4, 4, 0.3)
    X = X @ R
    K = _coques(X, M, 0.01, R).matrice()
    for w in np.eye(3):
        assert abs(K @ np.hstack([np.tile(w, (len(X), 1)), 0 * X]).ravel()).max() < 1e-12 * abs(K).max()
        assert abs(K @ np.hstack([np.cross(w, X), np.tile(w, (len(X), 1))]).ravel()).max() < 1e-12 * abs(K).max()


@pytest.mark.parametrize("genre", ["plan", "flexion"])
def test_etats_constants_sur_mailles_deformees(genre):
    """Effort constant dans le plan, puis courbure constante : rendus exactement par des mailles irrégulières, dans une orientation quelconque."""
    R = _tourne()
    X0, M, k = _grille([[0, 0, 0], [2.4, 0, 0], [3, 1.7, 0], [0.3, 2, 0]], 4, 4, 0.3)
    x, y, z = X0[:, 0], X0[:, 1], 0 * X0[:, 0]
    C = E / (1 - NU**2) * np.array([[1, NU, 0], [NU, 1, 0], [0, 0, (1 - NU) / 2]])
    if genre == "plan":
        L, attendu = np.stack([1e-3 * x + 4e-4 * y, 2e-4 * x + 5e-4 * y, z, z, z, z - 1e-4], 1), [*(C @ [1e-3, 5e-4, 6e-4] * 0.01), 0, 0, 0, 0, 0]
    else:
        a, b, c = 1e-3, 3e-4, 2e-4
        L, attendu = np.stack([z, z, -(a * x**2 + b * y**2 + c * x * y) / 2, -(b * y + c * x / 2), a * x + c * y / 2, z], 1), [0, 0, 0, *(C @ [a, b, c] * 0.01**3 / 12), 0, 0]
    exact = np.hstack([L[:, :3] @ R, L[:, 3:] @ R])
    bord = np.zeros((len(x), 6), bool)
    bord[np.unique(np.concatenate([k[0], k[-1], k[:, 0], k[:, -1]]))] = True
    q = _coques(X0 @ R, M, 0.01, R)
    U = _resoudre(q, np.zeros((len(x), 6)), bord, exact)
    assert abs(U - exact).max() < 1e-9 * abs(exact).max() and abs(q.efforts(U) - attendu).max() < 1e-7 * max(map(abs, attendu))


def test_plaque_mince_appuyee_puis_encastree():
    """Timoshenko : 0,00406 et 0,00126·q·a⁴/D au centre."""
    X, M, k = _grille([[0, 0, 0], [2, 0, 0], [2, 2, 0], [0, 2, 0]], 16, 16)
    c, D = _coques(X, M, 0.01, np.eye(3)), E * 0.01**3 / 12 / (1 - NU**2)
    f, bord = c.pression(np.tile([0, 0, -5.0], (len(M), 1))), np.unique(np.concatenate([k[0], k[-1], k[:, 0], k[:, -1]]))
    assert f.sum(0) == pytest.approx([0, 0, -20, 0, 0, 0], abs=1e-9)
    for ddl, coef in ((3, 0.00406235), (6, 0.00126532)):
        b = np.zeros((len(X), 6), bool)
        b[bord, :ddl] = True
        U = _resoudre(c, f, b)
        assert -U[k[8, 8], 2] * D / 5 / 16 == pytest.approx(coef, rel=3e-3)
        if ddl == 3:  # moment au centre : 0,0479·q·a², moyenne des quatre mailles voisines
            m = c.efforts(U).reshape(16, 16, 8)[7:9, 7:9, 3].mean()
            assert m == pytest.approx(-0.0479 * 5 * 4, rel=1.2e-2)  # charge vers le bas : la face inférieure est tendue


def test_voile_en_console_et_membrane_de_cook():
    """Dans son plan : flexion plus cisaillement d'une console 4 × 1, puis l'essai de Cook sur des mailles obliques (23,96)."""
    X, M, k = _grille([[0, 0, 0], [4, 0, 0], [4, 1, 0], [0, 1, 0]], 16, 4)
    c, f = _coques(X, M, 0.02, np.eye(3)), np.zeros((len(X), 6))
    f[k[:, -1], 1] = [12.5, 25, 25, 25, 12.5]
    b = np.zeros((len(X), 6), bool)
    b[k[:, 0]] = True
    U, I = _resoudre(c, f, b), 0.02 / 12
    assert U[k[2, -1], 1] == pytest.approx(100 * 64 / 3 / E / I + 100 * 4 / (E / 2.6 * 0.02 * 5 / 6), rel=1.5e-2)
    assert U[k[2, -1], 5] == pytest.approx(100 * 16 / 2 / E / I, rel=5e-3)  # la rotation autour de la normale est bien celle de la matière
    C = np.array([[0, 0, 0], [48, 44, 0], [48, 60, 0], [0, 44, 0.0]])
    X, M, k = _grille(C, 16, 16)
    c, f = _coques(X, M, 1.0, pn.axes(C), 1.0, 1 / 3), np.zeros((len(X), 6))
    f[k[:, -1], 1] = 1 / 16
    f[k[[0, -1], -1], 1] /= 2
    b = np.zeros((len(X), 6), bool)
    b[k[:, 0]] = True
    assert _resoudre(c, f, b)[k[8, -1], 1] == pytest.approx(23.96, rel=5e-3)


# ------------------------------------------------------------------ maillage


def _boite(**k):
    """Quatre poteaux de 3 m, cadre de poutres 6 × 4 m, plancher D."""
    m = ModeleStructure(type_analyse="espace")
    c = {"00": (0, 0), "10": (6, 0), "01": (0, 4), "11": (6, 4)}
    m.points = [Point(id=f"{p}{q}", x=x, y=y, z=z) for q, (x, y) in c.items() for p, z in (("B", 0), ("T", 3))]
    m.barres = [Barre(id=f"C{q}", i=f"B{q}", j=f"T{q}", profil="H", materiau="M") for q in c]
    m.barres += [Barre(id=f"P{a}{b}", i=f"T{a}", j=f"T{b}", profil="I", materiau="M") for a, b in (("00", "10"), ("01", "11"), ("00", "01"), ("10", "11"))]
    m.panneaux = [Panneau(id="D", points=["T00", "T10", "T11", "T01"], epaisseur=10, materiau="M", **k)]
    m.appuis = [Appui(point=f"B{q}", bloques=ENC) for q in c]
    m.cas = [CasCharge(id="G"), CasCharge(id="Q", nature="Exploitation")]
    m.charges_panneaux = [ChargePanneau(cas="Q", panneau="D", q=-5)]
    return m


def _conforme(m):
    """Aucun nœud de maille n'est posé sur le côté d'une autre maille sans en être un sommet."""
    a = pn.mailler(m)
    X = a.noeuds
    for q in a.mailles:
        for i, j in zip(q, np.roll(q, -1), strict=True):
            d = X[j] - X[i]
            s = (X - X[i]) @ d / (d @ d)
            sur = (np.linalg.norm(X - X[i] - s[:, None] * d, axis=1) < 1e-3) & (s > 1e-6) & (s < 1 - 1e-6)
            assert not sur.any()
    aire = sum(np.linalg.norm(np.cross(X[q[2]] - X[q[0]], X[q[3]] - X[q[1]])) / 2 for q in a.mailles)
    return a, aire


def test_maillages_raccordes():
    """Mailles différentes, point au milieu d'un plancher, voile posé au milieu d'un autre panneau, panneau trapézoïdal."""
    m = _boite(maille=1.0)
    m.points += [Point(id="P", x=2.2, y=1.3, z=3), Point(id="E1", x=9, y=0, z=3), Point(id="E2", x=8, y=4, z=3), Point(id="V1", x=6, y=2, z=3), Point(id="V0", x=0, y=2, z=3), Point(id="W0", x=0, y=2, z=5),
                 Point(id="W1", x=6, y=2, z=5)]
    m.panneaux += [Panneau(id="F", points=["T10", "E1", "E2", "T11"], epaisseur=8, materiau="M", maille=0.3), Panneau(id="V", points=["V0", "V1", "W1", "W0"], epaisseur=6, materiau="M", maille=0.5)]
    a, aire = _conforme(m)
    assert aire == pytest.approx(24 + (3 + 2) / 2 * 4 + 12) and "P" in a.points and {"D", "F", "V"} == set(a.panneau)
    assert len(a.cotes["V", 1]) == len(np.unique(a.cotes["V", 1])) > 12


def test_barre_reliee_a_chaque_noeud():
    m = _boite(maille=0.5)
    r = analyser(m, SECTIONS, MATERIAUX)
    dans = set(r.mailles.ravel().tolist())
    assert len(r._t["P0010"]) == 16 and all(int(n) in dans for t in r._t["P0010"] for n in r.connexion[t])  # 6 m en intervalles de 0,375 m
    assert r.reactions[1, :, 2].sum() == pytest.approx(120) and r.qualite["equilibre"] < 1e-8


def test_charges_et_poids():
    m = _boite(maille=1.0)
    m.points[5].z = m.points[7].z = 3 + 4 * 0.75  # versant : côté y = 4 relevé
    m.cas[0].poids_propre = True
    m.cas += [CasCharge(id="S", nature="Neige"), CasCharge(id="W", nature="Vent"), CasCharge(id="X")]
    m.charges_panneaux = [ChargePanneau(cas="Q", panneau="D", q=-1), ChargePanneau(cas="S", panneau="D", q=-1, projete=True), ChargePanneau(cas="W", panneau="D", q=2, direction="n"), ChargePanneau(cas="X", panneau="D", q=1, direction="x")]
    R = analyser(m, SECTIONS, MATERIAUX).reactions[:, :, :3].sum(1)
    assert R == pytest.approx(np.array([[0, 0, 30 * 0.01 * 7.85 * 9.81], [0, 0, 30], [0, 0, 24], [0, 2 * 30 * 0.6, -2 * 30 * 0.8], [-30, 0, 0]]), abs=1e-6)


# ------------------------------------------------------------------ liaison avec les barres


def test_poutre_mixte():
    """Bande de tôle posée sur une poutre décalée : la flèche est celle de la section composée (Steiner), pas la somme des deux inerties."""
    m = ModeleStructure(type_analyse="espace")
    L, b, t, e = 8.0, 0.4, 0.02, 0.16
    m.points = [Point(id=f"{n}{k}", x=x, y=y) for k, x in enumerate((0, L)) for n, y in (("A", 0), ("M", b / 2), ("Z", b))]
    m.barres = [Barre(id="B", i="M0", j="M1", profil="I", materiau="M", decalage_z=-1000 * e)]
    m.panneaux = [Panneau(id="D", points=["A0", "A1", "Z1", "Z0"], epaisseur=1000 * t, materiau="M", maille=0.25)]
    m.appuis = [Appui(point=p, bloques=["dx", "dy", "dz"] if p == "M0" else ["dy", "dz"] if p[0] == "M" else ["dz"]) for p in ("A0", "M0", "Z0", "A1", "M1", "Z1")]
    m.cas = [CasCharge(id="Q")]
    m.charges_panneaux = [ChargePanneau(cas="Q", panneau="D", q=-10)]
    m.options.excentricites = True
    r = analyser(m, SECTIONS, MATERIAUX)
    f = np.abs(r.deplacements[0, :, 2]).max()
    A1, I1, A2, I2 = 53.8e-4, 8356e-8, b * t, b * t**3 / 12
    I = I1 + I2 + A1 * A2 / (A1 + A2) * e**2
    # les appuis tiennent le plan de la tôle, libre de glisser : la section composée travaille entière
    assert f == pytest.approx(5 * 10 * b * L**4 / 384 / E / I, rel=1.5e-2)
    assert f < 0.75 * 5 * 10 * b * L**4 / 384 / E / (I1 + I2)


def _plancher(voile, maille):
    m, H = ModeleStructure(type_analyse="espace"), 3.5
    c = {"00": (0, 0), "10": (6, 0), "01": (0, 4), "11": (6, 4)}
    m.points = [Point(id=f"{p}{q}", x=x, y=y, z=z) for q, (x, y) in c.items() for p, z in (("B", 0), ("T", H))] + [Point(id="S0", x=3, y=0, z=H), Point(id="S1", x=3, y=4, z=H)]
    m.barres = [Barre(id=i, i=a, j=z, profil="I", materiau="M") for i, a, z in (("PX0", "T00", "T10"), ("PX1", "T01", "T11"), ("SOL", "S0", "S1"), ("PY0", "T00", "T01"), ("PY1", "T10", "T11"))]
    m.barres += [Barre(id=f"C{q}", i=f"B{q}", j=f"T{q}", profil="H", materiau="M", angle=90) for q in c]
    m.panneaux = [Panneau(id="D", points=["T00", "T10", "T11", "T01"], epaisseur=10, materiau="M", maille=maille)]
    if voile:
        m.panneaux.append(Panneau(id="V", points=["B00", "B10", "T10", "T00"], epaisseur=6, materiau="M", maille=maille, appuis={"1": ["dx", "dy", "dz"]}))
    m.appuis = [Appui(point=f"B{q}", bloques=ENC) for q in c]
    m.cas = [CasCharge(id="G"), CasCharge(id="H"), CasCharge(id="Y")]
    m.charges_panneaux = [ChargePanneau(cas="G", panneau="D", q=-5)]
    m.charges_points = [ChargePoint(cas="H", point="T01", fx=60), ChargePoint(cas="Y", point="T11", fy=25)]
    return m


@pytest.mark.parametrize("nom,voile,maille", [("plancher seul", False, 0.4), ("avec voile", True, 0.4), ("avec voile, fin", True, 0.2)])
def test_plancher_et_voile_contre_opensees(nom, voile, maille):
    """Plancher de 10 mm sur poutres et poteaux, avec ou sans voile de 6 mm : déplacements, poteaux, appuis et poutres sous trois cas. Les deux éléments diffèrent (OpenSees : ShellMITC4, sans modes incompatibles)."""
    ref = json.loads((Path(__file__).parent / "reference_opensees_panneaux.json").read_text("utf-8"))[nom]
    r = analyser(_plancher(voile, maille), SECTIONS, MATERIAUX)
    for k, cas in enumerate("GHY"):
        x = ref[cas]
        u = r.deplacements[k, r.points.index("T11"), :3]
        assert u == pytest.approx(np.array(x["u"]["angle"][:3]), abs=2e-4 * max(np.abs(u).max(), 5e-3))
        forts = max(max(map(abs, v)) for b, v in x["barres"].items())
        for b, attendu in x["barres"].items():
            t = r._t[b]
            v = np.concatenate([r.extremites[k, t[0], :6], r.extremites[k, t[-1], 6:]])
            # poteaux libres : identiques. Le long d'un panneau, l'effort de la dernière maille dépend du maillage : 4 % du plus fort effort de l'ossature
            assert v == pytest.approx(np.array(attendu), abs=(0.001 if b in ("C01", "C11") else 0.04) * forts), (cas, b)
        for q, R in x["reactions"].items():
            if not (voile and q[1] == "0"):  # au pied du voile, l'effort se partage entre le poteau et le premier nœud
                assert r.reactions[k, r.points.index(f"B{q}")] == pytest.approx(np.array(R), abs=0.002 * forts)


def test_traction_seule_avec_un_plancher():
    """Croix sous un plancher : la diagonale comprimée se détend, et le reste est celui de la structure où elle n'existe pas."""
    m = _boite(maille=1.0)
    m.barres += [Barre(id=i, i=a, j=b, profil="X", materiau="M", relache_i=["My", "Mz"], relache_j=["My", "Mz"], traction_seule=True) for i, a, b in (("X1", "B00", "T10"), ("X2", "B10", "T00"))]
    m.charges_points = [ChargePoint(cas="Q", point="T00", fx=80)]
    m.combinaisons = [Combinaison(id="E", facteurs={"Q": 1.5}, origine="essai")]
    r = analyser(m, SECTIONS, MATERIAUX)
    assert r.complements["detendues"] == {"E": ["X2"]}
    sans = m.model_copy(deep=True)
    sans.supprimer_barre("X2")
    sans.barre("X1").traction_seule = False
    s = analyser(sans, SECTIONS, MATERIAUX)
    assert r.deplacement_noeuds("E")[r.points.index("T11")] == pytest.approx(s.deplacement_noeuds("E")[s.points.index("T11")], rel=1e-5)
    assert r.von_mises(["E"])[0] == pytest.approx(s.von_mises(["E"])[0], rel=1e-4)


# ------------------------------------------------------------------ usage


def test_enregistre_relu_et_bilan():
    m = _boite(maille=1.0)
    m.combinaisons = [Combinaison(id="E", facteurs={"Q": 1.5}, origine="essai"), Combinaison(id="S", type="ELS", facteurs={"Q": 1}, origine="essai")]
    r = analyser(m, SECTIONS, MATERIAUX)
    x = ResultatAnalyse.depuis_json(json.loads(json.dumps(r.en_json())))
    (b,), (c,) = pn.bilan(r), pn.bilan(x)
    assert b == c and b.source == "E" and b.source_u == "S" and b.deplacement == pytest.approx(np.abs(r.deplacement_noeuds("S")[np.unique(r.mailles), 2]).max(), rel=1e-3)
    assert b.contrainte == pytest.approx(1.5 * r.von_mises(["Q"])[0].max())
    assert any("Panneaux" in h for h in r.hypotheses) and "voilement des panneaux" in r.non_traite


def test_anciens_projets_inchanges_et_modele_suivi():
    m = _boite()
    vide = m.model_copy(deep=True)
    vide.panneaux, vide.charges_panneaux = [], []
    d = vide.model_dump(mode="json")
    d.pop("panneaux"), d.pop("charges_panneaux")
    a = ModeleStructure.model_validate(d)
    assert a.empreinte() == vide.empreinte() and a.empreinte_analyse() == vide.empreinte_analyse() != m.empreinte_analyse() and a.empreinte_dynamique() == vide.empreinte_dynamique() != m.empreinte_dynamique()
    m.renommer("point", "T00", "N"), m.renommer("panneau", "D", "DALLE"), m.renommer("cas", "Q", "QE")
    assert m.panneaux[0].points[0] == "N" and m.charges_panneaux[0].panneau == "DALLE" and m.charges_panneaux[0].cas == "QE"
    from charpente.structure.generateurs import repeter
    from charpente.structure.transformations import fusionner_points

    n = repeter(m, [b.id for b in m.barres], 10, 0, 0, 1)
    assert len(n.panneaux) == 2 and len(n.charges_panneaux) == 2 and set(n.panneaux[1].points) != set(n.panneaux[0].points)
    assert analyser(n, SECTIONS, MATERIAUX).reactions[1, :, 2].sum() == pytest.approx(240)
    assert len(fusionner_points(n)[0].panneaux) == 2
    m.supprimer_point("N")
    assert not m.panneaux and not m.charges_panneaux


@pytest.mark.parametrize("change,texte", [
    (lambda m: setattr(m.panneaux[0], "points", ["T00", "T11", "T10", "T01"]), "en tournant"),
    (lambda m: setattr(m.points[7], "z", 3.2), "même plan"),
    (lambda m: setattr(m.panneaux[0], "materiau", "Z"), "matériau"),
    (lambda m: setattr(m.options, "second_ordre", True), "premier ordre"),
    (lambda m: setattr(m.options, "charge_critique", True), "premier ordre"),
    (lambda m: m.phases.append(Phase(id="F", barres=["C00"])), "phases de montage"),
    (lambda m: setattr(m.panneaux[0], "maille", 0.01), "mailles"),
    (lambda m: m.panneaux.append(m.panneaux[0].model_copy(update={"id": "D2"})), "superposés"),
])
def test_refus_en_clair(change, texte):
    m = _boite()
    m.combinaisons = [Combinaison(id="E", facteurs={"Q": 1.5}, origine="essai")]
    change(m)
    with pytest.raises(DonneesInvalides, match=texte):
        analyser(m, SECTIONS, MATERIAUX)


def test_panneau_sans_appui():
    m = _boite()
    m.points += [Point(id=f"L{k}", x=20 + x, y=y, z=0) for k, (x, y) in enumerate(((0, 0), (1, 0), (1, 1), (0, 1)))]
    m.panneaux.append(Panneau(id="L", points=["L0", "L1", "L2", "L3"], epaisseur=5, materiau="M"))
    with pytest.raises(DonneesInvalides, match="relié à aucun appui"):
        analyser(m, SECTIONS, MATERIAUX)
    m.panneaux[1].appuis = {"1": ["dx", "dy", "dz"], "3": ["dz"]}
    assert analyser(m, SECTIONS, MATERIAUX).qualite["equilibre"] < 1e-8


def test_seisme_avec_un_voile(cat):  # noqa: F811
    """Masse entière retrouvée, effort à la base égal à la masse libre fois l'accélération, voile sollicité, par les deux méthodes ; aucun mode de vibration de tôle."""
    from charpente.structure import seisme as si
    from charpente.structure import seisme_modal as sm

    P, M = cat
    m = _plancher(True, 0.5)
    for b in m.barres:
        b.profil, b.materiau = {"H": "HEA200", "I": "IPE300"}[b.profil], "S235"
    for p in m.panneaux:
        p.materiau = "S235"
    m.panneaux[0].epaisseur = 60
    m.cas = [CasCharge(id="G", poids_propre=True)]
    m.charges_panneaux, m.charges_points = [ChargePanneau(cas="G", panneau="D", q=-4)], []
    sp = si.Spectre(2.0, *si.SOLS[1]["B"])
    x, y = si.generer(m, P, M, sp, "essai", True), sm.generer(m, P, M, sp, "essai")
    acier = (4 * 3.5 * 42.3 + (2 * 6 + 3 * 4) * 42.2) / 1000
    masse = 24 * 4 / 9.81 + 24 * 0.06 * 7.85 + 21 * 0.006 * 7.85 + acier
    assert x.masse == pytest.approx(masse, rel=1e-3) and y.masse == pytest.approx(masse, rel=1e-3)
    assert x.T1["X"] == pytest.approx(y.T1["X"], rel=1e-6) and all(0.9 < x.Fb[a] / y.Fb[a] < 1.25 for a in "XY")
    r = analyser(y.modele, P, M)
    rang = {c: k for k, c in enumerate(r.cas)}
    U = [sum(f * r.deplacements[rang[c]] for c, f in v.items()) for v in y.modele.seisme["vecteurs"]]
    from charpente.structure.panneaux import Coques

    c, l = Coques(r.noeuds, r.mailles, r.mailles_prop, r.mailles_axes), analyser(x.modele, P, M)
    voile = np.array(r.panneaux) == "V"
    modal = max(np.abs(c.efforts(u)[voile, 2]).max() for u in U)  # cisaillement du voile, enveloppe des répartitions
    lateral = np.abs(l.efforts_panneaux("SX")[np.array(l.panneaux) == "V", 2]).max()
    assert modal == pytest.approx(lateral, rel=0.35) and modal > 1


def test_barres_mal_reliees_signalees():
    from charpente.structure.analytique import controler

    m = _boite()
    assert not any("biais" in c.texte or "traverse" in c.texte for c in controler(m, SECTIONS, MATERIAUX))
    m.points += [Point(id="H", x=2, y=2, z=5), Point(id="L", x=2, y=2, z=0)]
    m.barres += [Barre(id="D1", i="T00", j="T11", profil="I", materiau="M"), Barre(id="V1", i="L", j="H", profil="H", materiau="M")]
    t = " ".join(c.texte for c in controler(m, SECTIONS, MATERIAUX))
    assert "biais sur un panneau (D1 sur D)" in t and "sans point commun (V1 et D)" in t


def test_tole_trop_souple_signalee():
    """Au-delà de son épaisseur, la flèche d'une tôle n'est plus celle du calcul linéaire : l'analyse le dit, et se tait pour une tôle raide."""
    m = _boite(maille=0.5)
    assert "D (" in next(a for a in analyser(m, SECTIONS, MATERIAUX).avertissements if "se creusent" in a)
    m.panneaux[0].epaisseur = 80
    assert not any("se creusent" in a for a in analyser(m, SECTIONS, MATERIAUX).avertissements)
