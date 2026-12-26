"""Effort tranchant (Timoshenko), appuis élastiques, déplacements imposés et liaisons semi-rigides, contre des solutions exactes de résistance des matériaux."""

import math

import numpy as np
import pytest
from pydantic import ValidationError

from charpente.domaine.erreurs import DonneesInvalides
from charpente.sections import bibliotheque as bib
from charpente.structure import nonlineaire as nl
from charpente.structure.analytique import construire
from charpente.structure.modele import Appui, Barre, CasCharge, ChargeBarre, ChargePoint, Combinaison, DeplacementImpose, ModeleStructure, OptionsAnalyse, Point
from charpente.structure.resultats import analyser

P = {x["cle"]: x["caracteristiques"] for x in bib.lignes(["HEA"])}
M = {x["designation"].replace(" ", ""): x["caracteristiques"] for x in bib.lignes_aciers()}
C = P["HEA300"]
E = M["S235"]["E"]["valeur"] * (1e6 if M["S235"]["E"]["unite"] == "GPa" else 1e3)  # kN/m²
G = (M["S235"]["G"]["valeur"] * (1e6 if M["S235"]["G"]["unite"] == "GPa" else 1e3)) if "G" in M["S235"] else E / 2 / (1 + M["S235"]["nu"]["valeur"])
EI, GA = E * C["Iy"]["valeur"] * 1e-8, G * C["Avz"]["valeur"] * 1e-4
TOUT = ["dx", "dy", "dz", "rx", "ry", "rz"]


def poutre(xs, appuis, *, cis=False, q=None, forces=(), barres=1, **k):
    """Barres HEA 300 le long de X, points en xs. appuis : {rang: bloqués ou Appui}."""
    pts = [Point(id=f"N{i}", x=x) for i, x in enumerate(xs)]
    paires = [(0, len(xs) - 1)] if barres == 1 else list(zip(range(len(xs)), range(1, len(xs)), strict=False))
    m = ModeleStructure(points=pts, barres=[Barre(id=f"B{n}", i=f"N{i}", j=f"N{j}", profil="HEA300", materiau="S235", **k) for n, (i, j) in enumerate(paires)],
                        appuis=[a if isinstance(a, Appui) else Appui(point=f"N{i}", bloques=a) for i, a in appuis.items()], cas=[CasCharge(id="Q", nom="Q")],
                        charges_points=[ChargePoint(cas="Q", point=f"N{i}", fz=f) for i, f in forces], options=OptionsAnalyse(cisaillement=cis))
    if q:
        m.charges_barres = [ChargeBarre(cas="Q", barre=b.id, q1=q[0], q2=q[1]) for b in m.barres]
    return m


def test_timoshenko_console_et_poutre_simple():
    L, F = 2.0, -100.0
    r = analyser(poutre([0, L], {0: TOUT}, cis=True, forces=[(1, F)]), P, M)
    assert r.deplacement_noeuds("Q")[1, 2] == pytest.approx(F * L**3 / 3 / EI + F * L / GA, rel=1e-9)
    r = analyser(poutre([0, L], {0: ["dx", "dy", "dz"], 1: ["dz"]}, cis=True, q=(-50, -50)), P, M)
    assert abs(r.fleches("B0", ["Q"])["fleche_z"].valeur) == pytest.approx(5 * 50 * L**4 / 384 / EI + 50 * L**2 / 8 / GA, rel=1e-6)
    sans = analyser(poutre([0, L], {0: ["dx", "dy", "dz"], 1: ["dz"]}, q=(-50, -50)), P, M)
    assert abs(sans.fleches("B0", ["Q"])["fleche_z"].valeur) == pytest.approx(5 * 50 * L**4 / 384 / EI, rel=1e-6)


def test_timoshenko_modifie_les_moments_hyperstatiques():
    """Encastrée-appuyée sous charge uniforme : M = q·L²/8 / (1 + 3·EI/(G·Av·L²))."""
    L = 1.5
    r = analyser(poutre([0, L], {0: TOUT, 1: ["dz"]}, cis=True, q=(-80, -80)), P, M)
    assert abs(r.efforts("Q", "B0")["My"][0]) == pytest.approx(80 * L**2 / 8 / (1 + 3 * EI / (GA * L**2)), rel=1e-9)


@pytest.mark.parametrize("q", [(-60, 0), (0, -60), (-20, -70)])
def test_timoshenko_charge_lineaire_exacte_sans_maillage(q):
    """Une seule barre bi-encastrée sous charge variable, contre la même découpée en 64 : la solution d'une barre est exacte."""
    L, n = 1.8, 64
    un = analyser(poutre([0, L], {0: TOUT, 1: TOUT}, cis=True, q=q), P, M)
    xs = [L * i / n for i in range(n + 1)]
    m = poutre(xs, {0: TOUT, n: TOUT}, cis=True, barres=n)
    v = lambda x: q[0] + (q[1] - q[0]) * x / L  # noqa: E731
    m.charges_barres = [ChargeBarre(cas="Q", barre=f"B{i}", q1=v((xs[i] + xs[i + 1]) / 2)) for i in range(n)]  # charge constante par morceaux
    fin = analyser(m, P, M)
    assert un.efforts("Q", "B0")["My"][0] == pytest.approx(fin.efforts("Q", "B0")["My"][0], rel=2e-4)
    assert un.efforts("Q", "B0")["Vz"][-1] == pytest.approx(fin.efforts("Q", f"B{n - 1}")["Vz"][-1], rel=0.02)
    d = un.deformee("Q", "B0", 65)
    assert d["u"][32, 2] == pytest.approx(fin.deplacement_noeuds("Q")[[p == "N32" for p in fin.points].index(True), 2], rel=1e-3)


def test_appui_elastique_au_milieu():
    """R = δ0 / (L³/48EI + 1/k) ; la réaction du ressort figure parmi les réactions, et l'équilibre est complet."""
    L, k, q = 8.0, 5000.0, 20.0
    m = poutre([0, L / 2, L], {0: ["dx", "dy", "dz"], 1: Appui(point="N1", ressorts={"dz": k}), 2: ["dz"]}, q=(-q, -q))
    r = analyser(m, P, M)
    R = 5 * q * L**4 / 384 / EI / (L**3 / 48 / EI + 1 / k)
    i = r.points.index("N1")
    assert r.reactions_noeuds("Q")[i, 2] == pytest.approx(R, rel=1e-9) and r.deplacement_noeuds("Q")[i, 2] == pytest.approx(-R / k, rel=1e-9)
    assert r.reactions_noeuds("Q")[:, 2].sum() == pytest.approx(q * L, rel=1e-9)


def test_tassement_d_appui():
    """Deux travées, appui central descendu de 10 mm : M = 3·EI·Δ/L², sans aucune charge. Il se combine comme un cas."""
    L, d = 5.0, 0.010
    m = poutre([0, L, 2 * L], {0: ["dx", "dy", "dz"], 1: ["dz"], 2: ["dz"]})
    m.deplacements_imposes = [DeplacementImpose(cas="Q", point="N1", dz=-10)]
    m.combinaisons = [Combinaison(id="ELU1", facteurs={"Q": 1.35}, origine="essai")]
    r = analyser(m, P, M)
    e = r.efforts("Q", "B0", 3)
    assert max(abs(e["My"])) == pytest.approx(3 * EI * d / L**2, rel=1e-9)
    assert r.deplacement_noeuds("ELU1")[r.points.index("N1"), 2] == pytest.approx(-0.0135) and abs(r.reactions_noeuds("Q")[:, 2].sum()) < 1e-6
    m.options.second_ordre = True  # même réponse, sans effort normal
    assert max(abs(analyser(m, P, M).efforts("ELU1", "B0", 3)["My"])) == pytest.approx(1.35 * 3 * EI * d / L**2, rel=1e-6)
    m.deplacements_imposes = [DeplacementImpose(cas="Q", point="N1", dx=5)]
    with pytest.raises(DonneesInvalides, match="mouvement bloqué"):
        analyser(m, P, M)


@pytest.mark.parametrize("S", [500.0, 20000.0, 1e9])
def test_liaisons_semi_rigides(S):
    """Poutre sous charge uniforme, liaisons S aux deux bouts : M = q·L²/12 / (1 + 2·EI/(S·L)). S très grande : encastrement."""
    L, q = 6.0, 30.0
    r = analyser(poutre([0, L], {0: TOUT, 1: TOUT}, q=(-q, -q), raideur_i={"My": S}, raideur_j={"My": S}), P, M)
    e = r.efforts("Q", "B0")
    m = q * L**2 / 12 / (1 + 2 * EI / (S * L))
    assert e["My"][[0, -1]] == pytest.approx([-m, -m], rel=1e-7) and max(e["My"]) == pytest.approx(q * L**2 / 8 - m, rel=1e-7)
    assert abs(r.fleches("B0", ["Q"])["fleche_z"].valeur) == pytest.approx(5 * q * L**4 / 384 / EI - m * L**2 / 8 / EI, rel=1e-6)


def test_liaison_semi_rigide_et_libre_incompatibles():
    with pytest.raises(ValidationError):
        Barre(id="B", i="A", j="C", relache_i=["My"], raideur_i={"My": 100})
    with pytest.raises(ValidationError):
        Appui(point="A", bloques=["dz"], ressorts={"dz": 10})
    with pytest.raises(ValidationError):
        Appui(point="A")


def _poteau(h, bas, haut, **k):
    o = OptionsAnalyse(**{x: k.pop(x) for x in ("cisaillement",) if x in k})
    return ModeleStructure(points=[Point(id="A", x=0), Point(id="B", x=0, z=h)], barres=[Barre(id="P", i="A", j="B", profil="HEA300", materiau="S235", **k)], appuis=[a for a in (bas, haut) if a],
                           cas=[CasCharge(id="G", nom="G")], charges_points=[ChargePoint(cas="G", point="B", fz=-1)], options=o)


def _critique(m, n=12):
    a = construire(m, P, M, n)
    return float(nl.ChargeCritique(a, set())(np.full(len(a.longueur), -1.0))[0][0])


def test_flambement_avec_pied_semi_rigide():
    """Poteau libre en tête, pied de raideur S : β·tan β = S·L/EI, Ncr = β²·EI/L²."""
    h, S = 5.0, 30000.0
    lo, hi = 1e-6, math.pi / 2 - 1e-9
    for _ in range(80):
        b = (lo + hi) / 2
        lo, hi = (b, hi) if b * math.tan(b) < S * h / EI else (lo, b)
    m = _poteau(h, Appui(point="A", bloques=TOUT), None, raideur_i={"My": S})
    assert _critique(m) == pytest.approx(b**2 * EI / h**2, rel=1e-3)
    # la même charge, atteinte par l'analyse au second ordre : juste en dessous elle converge, juste au-dessus elle est refusée
    m.options.second_ordre = True
    m.combinaisons = [Combinaison(id="ELU1", facteurs={"G": 0.98 * b**2 * EI / h**2}, origine="essai")]
    analyser(m, P, M)
    m.combinaisons[0].facteurs = {"G": 1.03 * b**2 * EI / h**2}
    with pytest.raises(DonneesInvalides, match="flambement|critique"):
        analyser(m, P, M)


def test_flambement_avec_appui_elastique_en_tete():
    """Poteau articulé en pied, tenu en tête par un ressort k : la barre bascule d'un bloc sous Ncr = k·L tant que k·L < π²·EI/L²."""
    h, k = 6.0, 100.0
    assert _critique(_poteau(h, Appui(point="A", bloques=["dx", "dy", "dz"]), Appui(point="B", ressorts={"dx": k}))) == pytest.approx(k * h, rel=1e-6)
    raide = _critique(_poteau(h, Appui(point="A", bloques=["dx", "dy", "dz"]), Appui(point="B", ressorts={"dx": 1e7})))
    assert raide == pytest.approx(math.pi**2 * EI / h**2, rel=1e-3)


def test_flambement_avec_effort_tranchant():
    """Engesser : 1/Ncr = 1/NE + 1/(G·Av)."""
    h = 2.5
    ne = math.pi**2 * EI / h**2
    m = _poteau(h, Appui(point="A", bloques=["dx", "dy", "dz"]), Appui(point="B", bloques=["dx"]), cisaillement=True)
    assert _critique(m, 24) == pytest.approx(1 / (1 / ne + 1 / GA), rel=0.01) and _critique(m, 24) < 0.95 * ne


def test_traction_seule_avec_ressort_et_tassement():
    """Barres en traction seule : le chemin des états tendus et celui d'une combinaison isolée donnent le même équilibre."""
    m = ModeleStructure(points=[Point(id="A", x=0), Point(id="B", x=4), Point(id="C", x=0, z=3), Point(id="D", x=4, z=3)], barres=[
        Barre(id="P1", i="A", j="C", profil="HEA300", materiau="S235"), Barre(id="P2", i="B", j="D", profil="HEA300", materiau="S235"),
        Barre(id="T", i="C", j="D", profil="HEA300", materiau="S235", relache_i=["My"], relache_j=["My"]), Barre(id="X1", i="A", j="D", profil="HEA100", materiau="S235", relache_i=["My"], relache_j=["My"], traction_seule=True),
        Barre(id="X2", i="B", j="C", profil="HEA100", materiau="S235", relache_i=["My"], relache_j=["My"], traction_seule=True)],
        appuis=[Appui(point="A", bloques=["dx", "dy", "dz"]), Appui(point="B", bloques=["dy", "dz"], ressorts={"dx": 8000})], cas=[CasCharge(id="H", nom="H")],
        charges_points=[ChargePoint(cas="H", point="C", fx=50)], deplacements_imposes=[DeplacementImpose(cas="H", point="B", dz=-3)], combinaisons=[Combinaison(id="ELU1", facteurs={"H": 1.5}, origine="essai")])
    a = construire(m, P, M, 1)
    seul = nl.combinaison(a, np.array([1.5]), False, {"X1", "X2"})
    tous = nl.premier_ordre(a, {"ELU1": np.array([1.5])}, {"X1", "X2"})["ELU1"]
    assert seul.inactives == tous.inactives and np.allclose(seul.extremites, tous.extremites, atol=1e-5) and np.allclose(seul.reactions, tous.reactions, atol=1e-5)
    assert seul.reactions[:, 0].sum() == pytest.approx(-75, rel=1e-6)


def test_ressorts_tassements_et_raideurs_suivent_les_transformations():
    from charpente.structure import transformations as tr

    m = poutre([0, 5, 10], {0: ["dx", "dy", "dz"], 1: Appui(point="N1", ressorts={"dz": 900}), 2: ["dz"]}, raideur_j={"My": 700})
    m.deplacements_imposes = [DeplacementImpose(cas="Q", point="N2", dz=-4)]
    m.renommer("point", "N2", "Z9")
    assert m.deplacements_imposes[0].point == "Z9"
    c, neuf = tr.couper(m, "B0", "N1")
    assert not c.barre("B0").raideur_j and c.barre(neuf).raideur_j == {"My": 700} and not c.barre(neuf).raideur_i
    m.supprimer_point("Z9")
    assert not m.deplacements_imposes


def test_croix_detendues_ensemble_au_second_ordre():
    """D18 : hall à fermes réel de la conception (αcr = 2,97) que le second ordre déclarait instable. Ses croix, presque sans effort, se détendaient et se retendaient sans fin."""
    import gzip
    import json
    from pathlib import Path

    from charpente.sections import bibliotheque as bib
    from charpente.structure.modele import ModeleStructure
    from charpente.structure.resultats import analyser

    m = ModeleStructure.model_validate(json.loads(gzip.decompress((Path(__file__).parent / "ossature_croix_detendues.json.gz").read_bytes())))
    P = {p["cle"]: p["caracteristiques"] for p in bib.lignes()}
    M = {(p.get("cle") or p["designation"].replace(" ", "")): p["caracteristiques"] for p in bib.lignes_aciers()}
    m.options.second_ordre = True
    r = analyser(m, P, M)
    detendues = set(r.complements["detendues"]["ELU1b"])
    croix = [b for b in m.barres if b.traction_seule]
    pos = {p.id: k for k, p in enumerate(m.points)}
    U = r.deplacement_noeuds("ELU1b")[[r.points.index(p.id) for p in m.points], :3]
    X = np.array([p.xyz for p in m.points])
    assert detendues and detendues < {b.id for b in croix}
    for b in croix:
        i, j = pos[b.i], pos[b.j]
        N = float(r.efforts("ELU1b", b.id, 3)["N"].max())
        if b.id in detendues:  # détendue : elle est plus courte qu'à vide
            assert (X[j] - X[i]) @ (U[j] - U[i]) < 1e-6, b.id
        else:
            assert N > -0.05, b.id
