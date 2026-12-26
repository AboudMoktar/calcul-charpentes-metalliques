"""Solveur de structure : solutions analytiques connues, invariants physiques, comparaison à un solveur indépendant (PyNite).

Les sections sont fictives : seules les relations de résistance des matériaux sont vérifiées.
"""

import hashlib
import json
import math
from pathlib import Path

import numpy as np
import pytest

from charpente.domaine.erreurs import DonneesInvalides
from charpente.structure.analytique import construire, controler
from charpente.structure.modele import (APPUIS_USUELS, LIAISONS_USUELLES, Appui, Barre, CasCharge, ChargeBarre, ChargePoint, Combinaison,
                                        ModeleStructure, Point)
from charpente.structure.resultats import ResultatAnalyse, analyser
from charpente.structure.solveur import Instabilite

g = lambda v, u: {"valeur": v, "unite": u}  # noqa: E731
SECTIONS = {"S": {"A": g(50, "cm²"), "Iy": g(4000, "cm⁴"), "Iz": g(300, "cm⁴"), "It": g(15, "cm⁴"), "masse": g(40, "kg/m")},
            "T": {"A": g(100, "cm²"), "Iy": g(12000, "cm⁴"), "Iz": g(4000, "cm⁴"), "It": g(60, "cm⁴"), "masse": g(80, "kg/m")}}
MATERIAUX = {"M": {"E": g(210000, "MPa"), "G": g(81000, "MPa")}}
EI, EA = 210e6 * 4000e-8, 210e6 * 50e-4
ENC, ART = APPUIS_USUELS["Encastrement"], APPUIS_USUELS["Articulation"]


def modele(points, barres, appuis, charges=(), noeuds=(), plan=True, cas=("G",), combis=(), **k):
    return ModeleStructure(
        type_analyse="plan" if plan else "espace",
        points=[Point(id=i, x=c[0], y=0 if len(c) == 2 else c[1], z=c[-1]) for i, c in points.items()],
        barres=[Barre(**{"profil": "S", "materiau": "M", **(b if isinstance(b, dict) else dict(zip(("id", "i", "j"), b, strict=True)))}) for b in barres],
        appuis=[Appui(point=p, bloques=b) for p, b in appuis.items()], cas=[c if isinstance(c, CasCharge) else CasCharge(id=c) for c in cas],
        charges_barres=[ChargeBarre(**{"cas": "G", **c}) for c in charges], charges_points=[ChargePoint(**{"cas": "G", **c}) for c in noeuds],
        combinaisons=[Combinaison(origine="Test", **c) for c in combis], **k)


def calc(m):
    return analyser(m, SECTIONS, MATERIAUX)


def poutre(L, appuis, charges=(), noeuds=(), **k):
    return modele({"A": (0, 0), "B": (L, 0)}, [("P", "A", "B")], appuis, charges, noeuds, **k)


def extremes(r, b="P", s="G"):
    return {k: (lo.valeur, hi.valeur) for k, (lo, hi) in r.enveloppe(b, [s]).items()}


# ---------------------------------------------------------------- solutions analytiques


def test_console_charge_en_bout():
    r = calc(poutre(4, {"A": ENC}, noeuds=[dict(point="B", fz=-12)]))
    u = r.deplacement_noeuds("G")[r.points.index("B")]
    assert u[2] == pytest.approx(-12 * 4**3 / (3 * EI), rel=1e-10) and u[4] == pytest.approx(12 * 4**2 / (2 * EI), rel=1e-10)
    assert extremes(r)["My"][0] == pytest.approx(-48) and extremes(r)["Vz"][1] == pytest.approx(12)


def test_biencastree_charge_uniforme():
    q, L = 15.0, 7.0
    r = calc(poutre(L, {"A": ENC, "B": ENC}, [dict(barre="P", q1=-q)]))
    assert extremes(r)["My"] == pytest.approx((-q * L**2 / 12, q * L**2 / 24))
    assert abs(r.fleches("P", ["G"])["fleche_z"].valeur) == pytest.approx(q * L**4 / (384 * EI), rel=1e-6)


def test_encastree_appuyee():
    q, L = 10.0, 5.0
    r = calc(poutre(L, {"A": ENC, "B": ["dz"]}, [dict(barre="P", q1=-q)]))
    assert r.reactions_noeuds("G")[r.points.index("B")][2] == pytest.approx(3 * q * L / 8)
    e = r.enveloppe("P", ["G"])["My"]
    assert e[1].valeur == pytest.approx(9 * q * L**2 / 128, rel=1e-9) and e[1].x == pytest.approx(5 * L / 8, rel=1e-9)
    assert abs(r.fleches("P", ["G"])["fleche_z"].valeur) == pytest.approx(q * L**4 / (184.6 * EI), rel=1e-3)


def test_charge_triangulaire():
    q, L = 20.0, 6.0
    r = calc(poutre(L, {"A": ART, "B": ["dz"]}, [dict(barre="P", q1=0, q2=-q)]))
    e = r.enveloppe("P", ["G"])["My"][1]
    assert e.valeur == pytest.approx(q * L**2 / (9 * math.sqrt(3)), rel=1e-9) and e.x == pytest.approx(L / math.sqrt(3), rel=1e-9)


def test_charge_ponctuelle_et_partielle():
    L, a, P = 8.0, 3.0, 25.0
    r = calc(poutre(L, {"A": ART, "B": ["dz"]}, [dict(barre="P", genre="ponctuelle", q1=-P, a=a)]))
    assert extremes(r)["My"][1] == pytest.approx(P * a * (L - a) / L)
    r = calc(poutre(L, {"A": ART, "B": ["dz"]}, [dict(barre="P", q1=-10, a=2, b=5)]))
    Rb = 30 * 3.5 / L
    assert r.reactions_noeuds("G")[r.points.index("B")][2] == pytest.approx(Rb)
    Ra = 30 - Rb
    assert extremes(r)["My"][1] == pytest.approx(Ra * 2 + Ra**2 / 20)


def test_moment_concentre():
    L, a, C = 6.0, 2.0, 9.0
    r = calc(poutre(L, {"A": ART, "B": ["dz"]}, [dict(barre="P", genre="moment", direction="y", q1=C, a=a)]))
    e = extremes(r)["My"]
    assert abs(e[1]) + abs(e[0]) == pytest.approx(C)  # saut du moment au point d'application
    assert r.reactions_noeuds("G")[:, 2].sum() == pytest.approx(0) and abs(r.reactions_noeuds("G")[0, 2]) == pytest.approx(C / L)


def test_poutre_continue_trois_travees():
    q, L = 12.0, 5.0
    pts = {f"N{i}": (i * L, 0) for i in range(4)}
    m = modele(pts, [("P", "N0", "N3")], {"N0": ART, **{f"N{i}": ["dz"] for i in (1, 2, 3)}}, [dict(barre="P", q1=-q)])
    r = calc(m)
    assert len(r.barres) == 3  # une seule pièce, trois tronçons analytiques
    R = [r.reactions_noeuds("G")[r.points.index(f"N{i}")][2] for i in range(4)]
    assert R == pytest.approx([0.4 * q * L, 1.1 * q * L, 1.1 * q * L, 0.4 * q * L])
    assert extremes(r)["My"] == pytest.approx((-0.1 * q * L**2, 0.08 * q * L**2))


def test_portique_articule_en_pied():
    """Portique à deux articulations, traverse chargée uniformément : H = q L² / (4 h (2k + 3)), k = (I2/I1)(h/L)."""
    q, L, h = 20.0, 10.0, 5.0
    grand = {"S": {**SECTIONS["S"], "A": g(5e6, "cm²")}}  # formule établie sans déformation axiale
    m = modele({"A": (0, 0), "B": (0, h), "C": (L, h), "D": (L, 0)}, [("P1", "A", "B"), ("T", "B", "C"), ("P2", "D", "C")],
               {"A": ART, "D": ART}, [dict(barre="T", q1=-q)])
    r = analyser(m, grand, MATERIAUX)
    H = q * L**2 / (4 * h * (2 * h / L + 3))
    assert abs(r.reactions_noeuds("G")[r.points.index("A")][0]) == pytest.approx(H, rel=1e-5)
    assert extremes(r, "T")["My"] == pytest.approx((-H * h, q * L**2 / 8 - H * h), rel=1e-5)


def test_treillis_articule():
    """Ferme triangulaire simple : efforts par équilibre des nœuds, sans flexion."""
    art = LIAISONS_USUELLES["Articulée"]
    b = [dict(id=i, i=a, j=z, relache_i=art, relache_j=art) for i, a, z in (("AC", "A", "C"), ("BC", "B", "C"), ("AB", "A", "B"))]
    m = modele({"A": (0, 0), "B": (6, 0), "C": (3, 4)}, b, {"A": ART, "B": ["dz"]}, noeuds=[dict(point="C", fz=-40)])
    r = calc(m)
    assert extremes(r, "AC")["N"] == pytest.approx((-25, -25)) and extremes(r, "AB")["N"] == pytest.approx((15, 15))
    assert max(abs(v) for v in extremes(r, "AB")["My"]) < 1e-9
    assert any("sans influence" in a for a in r.avertissements)


def test_torsion_et_flexion_deviee():
    L, T = 3.0, 2.0
    m = modele({"A": (0, 0, 0), "B": (L, 0, 0)}, [("P", "A", "B")], {"A": ENC}, noeuds=[dict(point="B", mx=T, fy=5)], plan=False)
    u = calc(m).deplacement_noeuds("G")[1]
    assert u[3] == pytest.approx(T * L / (81e6 * 15e-8)) and u[1] == pytest.approx(5 * L**3 / (3 * 210e6 * 300e-8))
    m.barres[0].angle = 90  # section tournée : l'inertie forte travaille maintenant dans le plan horizontal
    assert calc(m).deplacement_noeuds("G")[1][1] == pytest.approx(5 * L**3 / (3 * EI))


def test_poids_propre_et_charge_projetee():
    pts = {"A": (0, 0), "B": (4, 3)}
    m = modele(pts, [("P", "A", "B")], {"A": ART, "B": ["dz"]}, cas=(CasCharge(id="G", poids_propre=True),))
    assert calc(m).reactions_noeuds("G")[:, 2].sum() == pytest.approx(40 * 9.81 / 1000 * 5)
    m = modele(pts, [("P", "A", "B")], {"A": ART, "B": ["dz"]}, [dict(barre="P", repere="projete", q1=-2)])
    assert calc(m).reactions_noeuds("G")[:, 2].sum() == pytest.approx(2 * 4)  # neige : longueur horizontale
    m = modele(pts, [("P", "A", "B")], {"A": ART, "B": ["dz"]}, [dict(barre="P", repere="local", q1=-2)])
    R = calc(m).reactions_noeuds("G")
    assert (R[:, 0].sum(), R[:, 2].sum()) == pytest.approx((-2 * 3, 2 * 4))  # pression perpendiculaire à la barre


# ---------------------------------------------------------------- invariants


def _ossature(rng, plan=False):
    """Ossature 3D irrégulière à deux niveaux, liaisons et sections variées."""
    pts, barres = {}, []
    for k in range(3):
        for i in range(3):
            for j in range(2):
                pts[f"N{i}{j}{k}"] = tuple(np.array([i * 5.0, j * 4.0, k * 3.5]) + (rng.uniform(-.4, .4, 3) if k else 0))
    n = 0

    def b(a, z, **x):
        nonlocal n
        n += 1
        barres.append(dict(id=f"B{n}", i=a, j=z, profil=rng.choice(["S", "T"]), angle=float(rng.choice([0, 0, 90, 27])), **x))

    for k in range(2):
        for i in range(3):
            for j in range(2):
                b(f"N{i}{j}{k}", f"N{i}{j}{k + 1}")
        for i in range(2):
            for j in range(2):
                b(f"N{i}{j}{k + 1}", f"N{i + 1}{j}{k + 1}", relache_i=["My", "Mz"] if rng.random() < .3 else [])
        for i in range(3):
            b(f"N{i}0{k + 1}", f"N{i}1{k + 1}", relache_j=["My"] if rng.random() < .4 else [])
    charges = [dict(barre=x["id"], q1=float(rng.uniform(-9, 9)), q2=float(rng.uniform(-9, 9)), direction=str(rng.choice(["x", "y", "z"])),
                    repere=str(rng.choice(["global", "local"]))) for x in barres[::2]]
    charges += [dict(barre=x["id"], genre="ponctuelle", q1=float(rng.uniform(-20, 20)), a=1.3, direction=str(rng.choice(["x", "y", "z"]))) for x in barres[1::3]]
    noeuds = [dict(point=p, **{c: float(rng.uniform(-15, 15)) for c in ("fx", "fy", "fz", "mx", "my", "mz")}) for p in pts if not p.endswith("0")]
    return modele(pts, barres, {p: ENC for p in pts if p.endswith("0")}, charges, noeuds, plan=False)


def test_superposition_et_symetrie_de_maxwell():
    m = _ossature(np.random.default_rng(3))
    m.cas = [CasCharge(id="G"), CasCharge(id="Q")]
    m.charges_barres, m.charges_points = [], [ChargePoint(cas="G", point="N112", fx=1), ChargePoint(cas="Q", point="N201", fz=1)]
    m.combinaisons = [Combinaison(id="C", facteurs={"G": 1.35, "Q": -2}, origine="Test")]
    r = calc(m)
    i, j = r.points.index("N112"), r.points.index("N201")
    assert r.deplacement_noeuds("G")[j][2] == pytest.approx(r.deplacement_noeuds("Q")[i][0], rel=1e-9)
    assert r.deplacement_noeuds("C") == pytest.approx(1.35 * r.deplacement_noeuds("G") - 2 * r.deplacement_noeuds("Q"))


def test_resultat_independant_du_repere_et_du_decoupage():
    m = _ossature(np.random.default_rng(5))
    m.charges_barres = [c for c in m.charges_barres if c.repere == "local"]
    m.charges_points = []
    r = calc(m)
    c, s = math.cos(0.7), math.sin(0.7)
    t = m.model_copy(deep=True)
    for p in t.points:
        p.x, p.y = c * p.x - s * p.y + 100, s * p.x + c * p.y - 40
    rt = calc(t)
    verticales = {b.id for b in m.barres if abs(m.point(b.i).x - m.point(b.j).x) < 1e-9}
    for b in m.barres:
        if b.id not in verticales:
            assert extremes(r, b.id)["N"] == pytest.approx(extremes(rt, b.id)["N"], abs=1e-6)
            assert extremes(r, b.id)["My"] == pytest.approx(extremes(rt, b.id)["My"], abs=1e-6)
    d = m.model_copy(deep=True)  # un point ajouté au milieu d'une barre ne change rien
    x = d.barres[6]
    d.points.append(Point(id="MILIEU", **{k: (getattr(d.point(x.i), k) + getattr(d.point(x.j), k)) / 2 for k in "xyz"}))
    rd = calc(d)
    assert len(rd.barres) == len(r.barres) + 1
    assert rd.enveloppe(x.id, ["G"])["My"][1].valeur == pytest.approx(r.enveloppe(x.id, ["G"])["My"][1].valeur, rel=1e-8)


def test_deformee_continue_aux_noeuds():
    m = _ossature(np.random.default_rng(8))
    r = calc(m)
    u = r.deplacement_noeuds("G")
    for b in m.barres:
        d = r.deformee("G", b.id)
        assert d["u"][0] == pytest.approx(u[r.points.index(b.i)][:3], abs=1e-12) and d["u"][-1] == pytest.approx(u[r.points.index(b.j)][:3], abs=1e-12)


# ---------------------------------------------------------------- solveur indépendant


def ossature_mixte(graine: int) -> ModeleStructure:
    """Graines paires : ossature 3D. Impaires : même tracé, charges partielles et trapézoïdales, neige projetée, moments de barre."""
    rng = np.random.default_rng(graine)
    m = _ossature(rng)
    if graine % 2:
        for b in m.barres:
            lg, tir = m.longueur(b), rng.random()
            if tir < .35:
                x0, x1 = sorted(float(v) for v in rng.uniform(.05, lg - .05, 2))
                if x1 - x0 > .1:
                    m.charges_barres.append(ChargeBarre(cas="G", barre=b.id, q1=float(rng.uniform(-9, 9)), q2=float(rng.uniform(-9, 9)), a=x0, b=x1,
                                                        repere=["global", "local"][rng.integers(2)], direction="xyz"[rng.integers(3)]))
            elif tir < .55 and b.i[-1] == b.j[-1]:
                m.charges_barres.append(ChargeBarre(cas="G", barre=b.id, q1=-4.0, repere="projete"))
            elif tir < .75:
                m.charges_barres.append(ChargeBarre(cas="G", barre=b.id, genre="moment", q1=float(rng.uniform(-9, 9)), a=lg / 3, repere="local", direction="xyz"[rng.integers(3)]))
    return m


def ramener_sur_les_barres(m: ModeleStructure) -> float:
    """Ramène exactement sur sa barre porteuse chaque point posé au dixième de millimètre près. Rend le plus grand déplacement (m).

    PyNite ne rattache un point à une barre qu'à 1e-12 près (PhysMember.descritize) ; en deçà, la barre n'est pas reliée dans son modèle. Les deux solveurs reçoivent le même modèle ajusté."""
    X = {p.id: np.array(p.xyz, float) for p in m.points}
    dep = 0.0
    for b in sorted(m.barres, key=lambda b: -m.longueur(b)):
        if b.groupe in ("Contreventements", "Âmes de ferme"):
            continue
        a, c = X[b.i], X[b.j]
        L = np.linalg.norm(c - a)
        e = (c - a) / L
        for p in m.points:
            s = (X[p.id] - a) @ e
            h = a + s * e
            z = float(np.linalg.norm(h - X[p.id]))
            if 1e-6 < s < L - 1e-6 and 0 < z < 1e-3:
                X[p.id], dep = h, max(dep, z)
                p.x, p.y, p.z = map(float, h)
    return dep


def _pynite(m: ModeleStructure, sections: dict | None = None, module_g: float = 81e6, stabilite: bool = True):
    from Pynite import FEModel3D

    from charpente.structure.analytique import axes_locaux

    f = FEModel3D()
    f.add_material("M", 210e6, module_g, 0.3, 0)
    for n, s in (sections or SECTIONS).items():
        f.add_section(n, s["A"]["valeur"] * 1e-4, s["Iy"]["valeur"] * 1e-8, s["Iz"]["valeur"] * 1e-8, s["It"]["valeur"] * 1e-8)
    for p in m.points:
        f.add_node(p.id, p.x, p.y, p.z)
    for a in m.appuis:
        f.def_support(a.point, *[d in a.bloques for d in ("dx", "dy", "dz", "rx", "ry", "rz")])
    if m.options.excentricites and any(b.decalage_y or b.decalage_z for b in m.barres):  # bras rigides de notre solveur : vraies barres très raides pour PyNite
        f.add_section("BRAS", 1.0, 1e-2, 1e-2, 1e-2)
        for b in m.barres:
            if b.decalage_y or b.decalage_z:
                R = axes_locaux(m.point(b.i).xyz, m.point(b.j).xyz, b.angle)
                for bout, n in (("i", b.i), ("j", b.j)):
                    x = np.array(m.point(n).xyz) + (R[1] * b.decalage_y + R[2] * b.decalage_z) / 1000
                    f.add_node(f"{b.id}.{bout}", *map(float, x))
                    f.add_member(f"{b.id}.b{bout}", n, f"{b.id}.{bout}", "M", "BRAS")
    for b in m.barres:
        dec = m.options.excentricites and (b.decalage_y or b.decalage_z)
        f.add_member(b.id, f"{b.id}.i" if dec else b.i, f"{b.id}.j" if dec else b.j, "M", b.profil)
        # On impose nos axes locaux à PyNite, qui a une autre convention d'orientation.
        ref = axes_locaux(m.point(b.i).xyz, m.point(b.j).xyz, b.angle)
        essai = f.members[b.id].T()[:3, :3]
        cosinus = float(np.asarray(essai[1]) @ ref[1])
        sinus = float(np.asarray(essai[2]) @ ref[1])
        f.members[b.id].rotation = math.degrees(math.atan2(sinus, cosinus))
        T = f.members[b.id].T()[:3, :3]
        assert np.allclose(T, ref, atol=1e-9), (b.id, T, ref)
        r = [x in b.relache_i for x in ("N", "Vy", "Vz", "Mt", "My", "Mz")] + [x in b.relache_j for x in ("N", "Vy", "Vz", "Mt", "My", "Mz")]
        f.def_releases(b.id, *r)
    for c in m.charges_barres:
        b, k = m.barre(c.barre), 1.0
        d = c.direction.upper() if c.repere != "local" else c.direction
        if c.repere == "projete":  # longueur horizontale rapportée à la longueur réelle, calculée ici à part
            p, q = m.point(b.i), m.point(b.j)
            k = math.hypot(q.x - p.x, q.y - p.y) / m.longueur(b)
        if c.genre == "repartie":
            q2 = c.q1 if c.q2 is None else c.q2
            f.add_member_dist_load(c.barre, "F" + d, k * c.q1, k * q2, c.a, m.longueur(b) if c.b is None else c.b)
        else:
            f.add_member_pt_load(c.barre, ("F" if c.genre == "ponctuelle" else "M") + d, c.q1, c.a)
    for c in m.charges_points:
        for d, v in zip(("FX", "FY", "FZ", "MX", "MY", "MZ"), c.vecteur, strict=True):
            f.add_node_load(c.point, d, v)
    f.analyze_linear(check_stability=stabilite, check_statics=False)
    return f


GRAINES = range(20)
REFERENCE = Path(__file__).parent / "reference_pynite.json"


def _cle(m: ModeleStructure) -> str:
    """Identifie le modèle de comparaison sans dépendre des champs ajoutés plus tard, laissés à leur valeur par défaut."""
    return hashlib.sha256(json.dumps(m.model_dump(mode="json", exclude_defaults=True), sort_keys=True).encode()).hexdigest()


def resultats_pynite(graine: int) -> dict:
    m = ossature_mixte(graine)
    f = _pynite(m)
    lire = lambda o, noms: [float(getattr(o, n)["Combo 1"]) for n in noms]  # noqa: E731
    efforts = {}
    for b in m.barres:
        x = f.members[b.id]
        efforts[b.id] = {"N": [float(x.min_axial()), float(x.max_axial())], **{k: [float(x.min_moment(k)), float(x.max_moment(k))] for k in ("My", "Mz")}}
    return {"modele": _cle(m), "deplacements": {p.id: lire(f.nodes[p.id], ("DX", "DY", "DZ", "RX", "RY", "RZ")) for p in m.points},
            "reactions": {a.point: lire(f.nodes[a.point], ("RxnFX", "RxnFY", "RxnFZ", "RxnMX", "RxnMY", "RxnMZ")) for a in m.appuis}, "efforts": efforts}


def _comparer_a(m, x):
    r = calc(m)
    u, R = r.deplacement_noeuds("G"), r.reactions_noeuds("G")
    ref = np.array([x["deplacements"][p.id] for p in m.points])
    nous = np.array([u[r.points.index(p.id)] for p in m.points])
    assert np.abs(nous - ref).max() < 1e-7 * np.abs(ref).max()
    for a in m.appuis:
        assert R[r.points.index(a.point)] == pytest.approx(x["reactions"][a.point], abs=1e-6)
    for b in m.barres:
        e = extremes(r, b.id)
        for effort, v in x["efforts"][b.id].items():  # conventions de signe différentes : on compare les amplitudes ; PyNite échantillonne ses extrêmes
            assert max(map(abs, e[effort])) == pytest.approx(max(map(abs, v)), rel=5e-3, abs=2e-2), (b.id, effort)


@pytest.mark.parametrize("graine", GRAINES)
def test_ossatures_3d_contre_reference_pynite(graine):
    """Résultats de PyNite conservés dans le dépôt : la comparaison se fait partout, avec les bibliothèques exactes de l'installateur."""
    x, m = json.loads(REFERENCE.read_text("utf-8"))["cas"][graine], ossature_mixte(graine)
    assert x["modele"] == _cle(m), "Le modèle tiré au hasard n'est plus celui de la référence : relancez outils/generer_reference_pynite.py"
    _comparer_a(m, x)


@pytest.mark.parametrize("graine", GRAINES)
def test_reference_pynite_reproductible(graine):
    """PyNite recalculé sur place redonne la référence conservée, et la même comparaison."""
    pytest.importorskip("Pynite")
    x, neuf = json.loads(REFERENCE.read_text("utf-8"))["cas"][graine], resultats_pynite(graine)
    for quoi in ("deplacements", "reactions"):
        a, b = (np.array(list(d[quoi].values())) for d in (x, neuf))
        assert np.abs(a - b).max() < 1e-9 * np.abs(a).max()
    _comparer_a(ossature_mixte(graine), neuf)


# ---------------------------------------------------------------- refus


@pytest.mark.parametrize("fabrique,attendu", [
    (lambda: poutre(5, {"A": ["dz"], "B": ["dz"]}, noeuds=[dict(point="B", fx=1)]), "instable"),
    (lambda: modele({"A": (0, 0), "B": (0, 4), "C": (5, 4), "D": (5, 0)},
                    [dict(id="P1", i="A", j="B", relache_j=["My"]), dict(id="T", i="B", j="C", relache_j=["My"]), dict(id="P2", i="D", j="C")],
                    {"A": ART, "D": ART}, noeuds=[dict(point="B", fx=1)]), "instable"),
    (lambda: modele({"A": (0, 0), "M": (2, 0), "B": (4, 0)}, [dict(id="B1", i="A", j="M", relache_j=["My"]), ("B2", "M", "B")],
                    {"A": ART, "B": ART}, noeuds=[dict(point="M", fz=-1)]), "instable"),
    (lambda: modele({"A": (0, 0, 0), "B": (5, 0, 0)}, [dict(id="B1", i="A", j="B", relache_i=["Mt"], relache_j=["Mt"])], {"A": ENC, "B": ENC}, plan=False),
     "librement sur elle-même"),
])
def test_mecanismes_refuses(fabrique, attendu):
    with pytest.raises(Instabilite, match=attendu) as e:
        calc(fabrique())
    assert e.value.noeuds


def test_controles_avant_calcul():
    m = modele({"A": (0, 0), "B": (5, 0), "C": (2.5, 0.02), "D": (9, 9), "E": (20, 0), "F": (25, 0), "A2": (0, 0)},
               [("B1", "A", "B"), ("B2", "B", "A"), dict(id="B3", i="E", j="F", profil="ABSENT")], {"A": ART},
               [dict(barre="B1", q1=-1, a=7)], combis=[dict(id="C1", facteurs={"X": 1.0})], cas=("G", "VIDE"))
    c = controler(m, SECTIONS, MATERIAUX)
    b, a = " ".join(x.texte for x in c if x.gravite == "bloquant"), " ".join(x.texte for x in c if x.gravite == "avertissement")
    for t in ("superposées", "confondus", "profilé", "sans aucun appui", "hors de la barre", "cas inexistants"):
        assert t in b, t
    for t in ("20 mm de B1", "D n'est relié", "VIDE ne contient"):
        assert t in a, t
    with pytest.raises(DonneesInvalides):
        construire(m, SECTIONS, MATERIAUX)


def test_donnees_de_section_manquantes():
    m = poutre(5, {"A": ENC}, [dict(barre="P", q1=-1)])
    assert [x for x in controler(m, {"S": {"A": g(1, "cm²")}}, MATERIAUX) if "Iy de S" in x.texte]
    m.type_analyse = "espace"
    t = " ".join(x.texte for x in controler(m, {"S": {k: v for k, v in SECTIONS["S"].items() if k != "It"}}, MATERIAUX))
    assert "It de S" in t


def test_stockage_exact():
    r = calc(_ossature(np.random.default_rng(1)))
    s = ResultatAnalyse.depuis_json(__import__("json").loads(__import__("json").dumps(r.en_json())))
    assert (s.extremites == r.extremites).all() and s.grandeur("My_abs", "B3") == r.grandeur("My_abs", "B3")


def test_grandeurs_par_type_de_combinaison():
    m = poutre(6, {"A": ART, "B": ["dz"]}, [dict(barre="P", q1=-10)], combis=[dict(id="U", facteurs={"G": 1.5})])
    r = calc(m)
    assert r.grandeur("My_max", "P")[0] == pytest.approx(67.5) and r.grandeur("fleche_z", "P") is None  # aucune combinaison ELS
    m.combinaisons.append(Combinaison(id="S", type="ELS", facteurs={"G": 1.0}, origine="Test"))
    v, unite, e = calc(m).grandeur("fleche_z", "P")
    assert v == pytest.approx(5 * 10 * 6**4 / (384 * EI) * 1000, rel=1e-6) and unite == "mm" and e.source == "S"


def test_renommage_et_suppression_suivent_les_references():
    m = poutre(6, {"A": ART, "B": ["dz"]}, [dict(barre="P", q1=-10)], [dict(point="B", fx=1)], combis=[dict(id="U", facteurs={"G": 1.5})])
    m.renommer("point", "B", "Z9")
    m.renommer("cas", "G", "G1")
    m.renommer("barre", "P", "P9")
    assert calc(m).grandeur("My_max", "P9")[0] == pytest.approx(67.5) and m.charges_points[0].point == "Z9"
    m.supprimer_point("Z9")
    assert not m.barres and not m.charges_barres and not m.charges_points and len(m.appuis) == 1
    m.supprimer_cas("G1")
    assert m.combinaisons == []


def test_enveloppes_groupees_identiques_au_calcul_barre_par_barre():
    m = _ossature(np.random.default_rng(11))
    m.cas = [CasCharge(id="G"), CasCharge(id="Q")]
    m.charges_barres = [c.model_copy(update={"cas": "GQ"[k % 2]}) for k, c in enumerate(m.charges_barres)]
    m.combinaisons = [Combinaison(id=f"C{k}", facteurs={"G": 1.0, "Q": k - 1.5}, origine="Test") for k in range(4)]
    r = calc(m)
    s = r.sources("ELU")
    for b, env in r.enveloppes(s).items():
        for k, (lo, hi) in env.items():
            v = {c: r.efforts(c, b)[k] for c in s}
            assert lo.valeur == pytest.approx(min(x.min() for x in v.values()), abs=1e-12) and hi.valeur == pytest.approx(max(x.max() for x in v.values()), abs=1e-12)
            for e in (lo, hi):  # la provenance annoncée redonne bien la valeur
                f = r.efforts(e.source, b)
                assert np.abs(f[k][np.abs(f["x"] - e.x) < 1e-9] - e.valeur).min() < 1e-9


@pytest.mark.parametrize("regularisation, precision", [(1e-7, 1e-5), (1e-5, 1e-5), (1e-3, 3e-4)])
@pytest.mark.parametrize("nom, cas, options", [("deux nefs, neige", "N2", {"nefs": [20, 15]}), ("un versant, vent", "V1", {"toiture": "monopente"}), ("ouverture et mezzanine, permanentes", "G", {"mezzanine": True})])
def test_batiments_generes_contre_pynite(nom, cas, options, regularisation, precision, monkeypatch):
    """Bâtiments entiers sortis du générateur, contreventés en tubes pour rester linéaires : déplacements et efforts contre un solveur indépendant."""
    pytest.importorskip("Pynite")
    import scipy.sparse as sp
    import scipy.sparse.linalg as spl
    from Pynite import Analysis

    from charpente.conception import batiment, charges
    from charpente.conception.programme import Mezzanine, Ouverture, Programme
    from charpente.sections import bibliotheque as bib
    from charpente.structure.resultats import analyser
    from charpente.structure.verification import section_du_catalogue

    P = {x["cle"]: x["caracteristiques"] for x in bib.lignes()}
    M = {x["cle"]: x["caracteristiques"] for x in bib.lignes_aciers()}
    profils = {"Poteaux": "HEA260", "Poteaux intérieurs": "HEA200", "Arbalétriers": "IPE400", "Pannes": "IPE160", "Sablières": "HEA140", "Lisses": "IPE140", "Potelets": "IPE240", "Contreventements": "CHS88.9X5H", "Butons": "HEA120",
               "Jambages et linteaux": "IPE160", "Poutres de plancher": "IPE400", "Solives": "IPE240", "Poteaux de mezzanine": "HEA160"}
    options = dict(options)
    if options.pop("mezzanine", False):
        options = {"mezzanines": [Mezzanine(niveau=3, portique_debut=1, portique_fin=2, permanente=2, exploitation=2.5, origine="essai", poteaux=1)], "ouvertures": [Ouverture(face="avant", axe=15, largeur=4, hauteur=4.5)]}
    # pannes tous les 2,5 m : leurs nœuds tombent exactement sur les arbalétriers, PyNite ne rattache pas un point arrondi au dixième de millimètre
    p = Programme(**({"nefs": [20]} | options), entraxe_pannes=2.6, longueur=20, portiques=5, vb=26, sk=0.45, origine_site="essai", origine_charges="essai", contreventement="tubes", profils=profils)
    m, _ = charges.charger(batiment.generer(p))
    m.cas = [c.model_copy(update={"id": "G", "poids_propre": False}) for c in m.cas if c.id == cas]
    m.charges_barres = [c.model_copy(update={"cas": "G"}) for c in m.charges_barres if c.cas == cas]
    m.combinaisons = []
    batiment.poser_lisses(m, {b.profil: section_du_catalogue(b.profil, P[b.profil]) for b in m.barres})
    assert any(b.decalage_z for b in m.barres)
    assert ramener_sur_les_barres(m) < 1.5e-4  # seul l'arrondi des coordonnées est repris

    def resoudre(K, rhs, *_a, **_k):  # les nœuds entièrement articulés tournent librement : une raideur infime les fixe. De 10⁻⁷ à 10⁻⁵ kN/m, l'accord ne change pas ; à 10⁻³ elle devient visible, jusqu'à 2·10⁻⁴ en relatif
        K = sp.csc_matrix(K)
        return spl.spsolve(K + regularisation * sp.identity(K.shape[0], format="csc"), np.asarray(rhs, float)).reshape(-1, 1)

    monkeypatch.setattr(Analysis, "_solve_unknown_disp", resoudre)
    f, r = _pynite(m, {b.profil: P[b.profil] for b in m.barres}, 210e6 / 2.6, False), analyser(m, P, M)
    u = r.deplacement_noeuds("G")
    ref = np.array([[float(getattr(f.nodes[q.id], k)["Combo 1"]) for k in ("DX", "DY", "DZ")] for q in m.points])
    nous = np.array([u[r.points.index(q.id)][:3] for q in m.points])
    assert np.abs(ref).max() > 1e-3 and np.abs(nous - ref).max() < precision * np.abs(ref).max()
    forts = {"N": 0.0, "My": 0.0}
    for b in m.barres:
        x, e = f.members[b.id], extremes(r, b.id)
        for k, v in (("N", (x.min_axial(), x.max_axial())), ("My", (x.min_moment("My"), x.max_moment("My")))):
            a = max(abs(float(t)) for t in v)
            forts[k] = max(forts[k], a)
            assert max(map(abs, e[k])) == pytest.approx(a, rel=5e-3, abs=5e-2), (b.id, k)
    assert forts["N"] > 5 and forts["My"] > 20  # la comparaison porte sur de vrais efforts
