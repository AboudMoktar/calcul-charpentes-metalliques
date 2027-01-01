"""Surfaces de charge et descente de charges : calculs à la main, conservation des forces et des moments, équilibre avec le solveur."""

import numpy as np
import pytest
from test_panneaux import ENC, MATERIAUX, SECTIONS, _boite

from charpente.domaine.erreurs import DonneesInvalides
from charpente.structure import descente, surfaces
from charpente.structure.modele import Appui, Barre, CasCharge, ChargeSurface, Combinaison, ModeleStructure, Point, Surface
from charpente.structure.resultats import analyser


def _cadre(points, barres, **k):
    m = ModeleStructure(type_analyse="espace", points=[Point(id=i, x=x, y=y, z=z) for i, (x, y, z) in points.items()],
                        barres=[Barre(id=i, i=a, j=b, profil="I", materiau="M") for i, a, b in barres], cas=[CasCharge(id="G"), CasCharge(id="Q", nature="Exploitation")])
    m.surfaces = [Surface(id="S", barres=[b[0] for b in barres], charges=[ChargeSurface(cas="Q", q=-5, libelle="exploitation", origine="essai")], **k)]
    return m


def _par_barre(m):
    r = {}
    for c in surfaces.derivees(m):
        r[c.barre] = r.get(c.barre, 0.0) + (c.q1 + (c.q1 if c.q2 is None else c.q2)) / 2 * (c.b - c.a)
    return r


def _resultante(m):
    """Force et moment, par rapport à l'origine, de toutes les charges reportées."""
    P, F, M = {p.id: np.array(p.xyz) for p in m.points}, np.zeros(3), np.zeros(3)
    for c in surfaces.derivees(m):
        b = m.barre(c.barre)
        u = (P[b.j] - P[b.i]) / np.linalg.norm(P[b.j] - P[b.i])
        q2, L, e = c.q1 if c.q2 is None else c.q2, c.b - c.a, np.eye(3)["xyz".index(c.direction)]
        f = (c.q1 + q2) / 2 * L
        g = c.a + (L * (c.q1 + 2 * q2) / 3 / (c.q1 + q2) if c.q1 + q2 else 0)
        F += f * e
        M += np.cross(P[b.i] + g * u, f * e)
    return F, M


GRILLE = {"A": (0, 0, 3), "B": (6, 0, 3), "C": (6, 4, 3), "D": (0, 4, 3), "E": (2, 0, 3), "F": (2, 4, 3), "G": (4, 0, 3), "H": (4, 4, 3)}
CADRE = [("AB", "A", "B"), ("CD", "D", "C"), ("AD", "A", "D"), ("BC", "B", "C")]


def test_solives_paralleles():
    """Trois travées de 2 m : 5 × 1 m sur les rives, 5 × 2 m sur les solives, rien sur les poutres."""
    m = _cadre(GRILLE, [*CADRE, ("EF", "E", "F"), ("GH", "G", "H")])
    assert _par_barre(m) == pytest.approx({"AD": -20, "EF": -40, "GH": -40, "BC": -20})
    cs = surfaces.derivees(m)
    assert len(cs) == 4 and all(c.a == 0 and c.b == pytest.approx(4) and c.q2 is None for c in cs)  # une seule charge uniforme par solive, ses deux côtés réunis
    m.surfaces[0].porteuse = "AB"  # la tôle porte dans l'autre sens : sur les poutres
    assert _par_barre(m) == pytest.approx({"AB": -60, "CD": -60})


def test_dalle_sur_quatre_cotes():
    """6 × 4 m : triangles de 2 m de haut sur les petits côtés, trapèzes sur les grands."""
    m = _cadre({k: GRILLE[k] for k in "ABCD"}, CADRE, report="deux")
    r = _par_barre(m)
    assert r == pytest.approx({"AD": -5 * 4, "BC": -5 * 4, "AB": -5 * (6 + 2) / 2 * 2, "CD": -5 * (6 + 2) / 2 * 2}) and sum(r.values()) == pytest.approx(-120)
    t = [c for c in surfaces.derivees(m) if c.barre == "AB"]
    assert [(c.a, c.b, c.q1, c.q1 if c.q2 is None else c.q2) for c in t] == [pytest.approx((0, 2, 0, -10)), pytest.approx((2, 4, -10, -10)), pytest.approx((4, 6, -10, 0))]


@pytest.mark.parametrize("porteuse", ["", "AB", "AD"])
def test_forme_quelconque_garde_force_et_moment(porteuse):
    """Contour irrégulier avec un angle rentrant, incliné dans l'espace : la charge reportée a la même force et le même moment que la surface."""
    plan = [(0, 0), (7, 0.5), (6, 3), (3.5, 2.6), (3, 5), (-0.5, 4)]
    R = np.linalg.qr(np.array([[1.0, 0.2, 0.1], [0.0, 1.0, 0.3], [0.2, -0.1, 1.0]]))[0].T
    X = np.array([[x, y, 0.0] for x, y in plan]) @ R + [1, 2, 3]
    noms = "ABCDEF"
    m = _cadre({n: tuple(x) for n, x in zip(noms, X, strict=True)}, [(noms[k] + noms[(k + 1) % 6], noms[k], noms[(k + 1) % 6]) for k in range(6)])
    m.surfaces[0].porteuse = porteuse if porteuse == "AB" else "FA" if porteuse else ""
    p = np.array(plan, float)
    x, y, x1, y1 = p[:, 0], p[:, 1], np.roll(p[:, 0], -1), np.roll(p[:, 1], -1)
    d = x * y1 - x1 * y
    aire = d.sum() / 2
    g = np.array([((x + x1) * d).sum(), ((y + y1) * d).sum(), 0]) / 6 / aire @ R + [1, 2, 3]
    F, M = _resultante(m)
    assert F == pytest.approx([0, 0, -5 * aire], abs=2e-5) and M == pytest.approx(np.cross(g, [0, 0, -5 * aire]), abs=1e-4)


def test_tremie_toiture_projetee_et_pression():
    m = _cadre(GRILLE, [*CADRE, ("EF", "E", "F"), ("GH", "G", "H")], ouvertures=[["E", "F", "H"]])
    assert _par_barre(m) == pytest.approx({"AD": -20, "EF": -20, "GH": -20, "BC": -20})
    pente = {k: (x, y, 3 + 0.75 * y) for k, (x, y, _) in GRILLE.items()}
    m = _cadre(pente, [*CADRE, ("EF", "E", "F"), ("GH", "G", "H")])
    m.surfaces[0].charges = [ChargeSurface(cas="Q", q=-1, projete=True)]
    assert _resultante(m)[0] == pytest.approx([0, 0, -24])
    m.surfaces[0].charges = [ChargeSurface(cas="Q", q=2, direction="n")]
    assert _resultante(m)[0] == pytest.approx([0, -2 * 30 * 0.6, 2 * 30 * 0.8])


@pytest.mark.parametrize("change,texte", [
    (lambda m: m.surfaces[0].barres.append("Z"), "inexistante"),
    (lambda m: setattr(m.points[2], "z", 3.5), "même plan"),
    (lambda m: m.barres.append(Barre(id="X", i="A", j="C", profil="I", materiau="M")) or m.barres.append(Barre(id="Y", i="B", j="D", profil="I", materiau="M")) or m.surfaces[0].barres.extend(["X", "Y"]), "se croisent"),
    (lambda m: setattr(m.surfaces[0], "barres", ["AB", "AD", "BC"]), "aucune maille"),
    (lambda m: m.surfaces[0].ouvertures.append(["A", "B", "Q"]), "ne correspond plus"),
])
def test_refus_en_clair(change, texte):
    m = _cadre({k: GRILLE[k] for k in "ABCD"}, CADRE)
    change(m)
    with pytest.raises(DonneesInvalides, match=texte):
        surfaces.derivees(m)


def _batiment():
    """Deux niveaux, solives, plancher et toiture en surfaces."""
    m = ModeleStructure(type_analyse="espace")
    pts = {f"{n}{k}": (x, y, 3.0 * k) for k in range(3) for n, (x, y) in {"A": (0, 0), "B": (6, 0), "C": (6, 4), "D": (0, 4)}.items()}
    pts |= {f"{n}{k}": (x, y, 3.0 * k) for k in (1, 2) for n, (x, y) in {"E": (3, 0), "F": (3, 4)}.items()}
    m.points = [Point(id=i, x=x, y=y, z=z) for i, (x, y, z) in pts.items()]
    b = lambda i, a, z, s, **k: Barre(id=i, i=a, j=z, profil=s, materiau="M", **k)  # noqa: E731
    art = {"relache_i": ["My", "Mz"], "relache_j": ["My", "Mz"]}
    m.barres = [b(f"P{n}{k}", f"{n}{k - 1}", f"{n}{k}", "H", nature="Poteau") for k in (1, 2) for n in "ABCD"]
    for k in (1, 2):
        m.barres += [b(f"X{k}a", f"A{k}", f"B{k}", "I"), b(f"X{k}b", f"D{k}", f"C{k}", "I"), b(f"Y{k}a", f"A{k}", f"D{k}", "I"), b(f"Y{k}b", f"B{k}", f"C{k}", "I"), b(f"S{k}", f"E{k}", f"F{k}", "I", **art)]
    m.appuis = [Appui(point=f"{n}0", bloques=ENC) for n in "ABCD"]
    m.cas = [CasCharge(id="G", poids_propre=True), CasCharge(id="Q", nature="Exploitation", categorie="B : bureaux")]
    for k in (1, 2):
        m.surfaces.append(Surface(id=f"N{k}", barres=surfaces.niveau(m, 3.0 * k), categorie="B : bureaux", charges=[ChargeSurface(cas="G", q=-2.5, libelle="dalle", origine="essai"), ChargeSurface(cas="Q", q=-3, libelle="bureaux", origine="essai")]))
    m.combinaisons = [Combinaison(id="ELU1", facteurs={"G": 1.35, "Q": 1.5}, origine="essai"), Combinaison(id="ELS1", type="ELS", facteurs={"G": 1, "Q": 1}, origine="essai")]
    return m


def test_descente_de_charges_equilibree():
    """24 m² par niveau : la somme des réactions, les pieds de poteaux et les appuis redonnent les charges calculées à la main."""
    m = _batiment()
    r = analyser(m, SECTIONS, MATERIAUX)
    d = descente.etablir(m, r, MATERIAUX)
    q = next(c for c in d.cas if c.cas == "Q")
    assert q.par_origine["Surfaces"][2] == pytest.approx(-144) and q.reactions[2] == pytest.approx(144) and q.ecart < 1e-6 and not d.avis
    assert all(s.attendu == pytest.approx(s.reporte) and s.aire == pytest.approx(24) for s in d.surfaces) and d.surfaces[0].porteuses.keys() == {"Y1a", "Y1b", "S1"}
    n = {p.barre: p for p in d.poteaux}
    assert sum(n[f"P{x}1"].N["Q"] for x in "ABCD") == pytest.approx(144) and sum(n[f"P{x}2"].N["Q"] for x in "ABCD") == pytest.approx(72) and n["PA1"].N["Q"] == pytest.approx(36)  # symétrie
    assert n["PA1"].elu == (pytest.approx(1.35 * 30 + 1.5 * 36, abs=1e-3), "ELU1") and d.extremes["A0"]["ELU"][2] == pytest.approx(n["PA1"].elu[0], abs=1e-6)
    t = descente.tableaux(d)
    assert set(t) == {"Équilibre par cas", "Charges permanentes par origine", "Surfaces", "Poteaux", "Appuis", "Équilibre EQU", "Trajet des surfaces"} and d.equilibre.pire.taux == 0 and all(len(l) == len(c) for c, ls in t.values() for l in ls)


def test_les_charges_suivent_la_geometrie():
    """Une surface n'enregistre aucune charge : déplacer, couper, copier ou renommer une barre suffit pour que tout reste juste."""
    from charpente.structure.generateurs import repeter
    from charpente.structure.transformations import couper

    m = _batiment()
    for p in m.points:
        if p.x == 6:
            p.x = 7
    d = descente.etablir(m, analyser(m, SECTIONS, MATERIAUX), MATERIAUX)
    assert next(c for c in d.cas if c.cas == "Q").reactions[2] == pytest.approx(6 * 28)
    n, neuf = couper(m, "X1a", "E1")
    assert neuf in n.surfaces[0].barres and _resultante(n)[0] == pytest.approx(_resultante(m)[0])
    c = repeter(m, [b.id for b in m.barres], 20, 0, 0, 1)
    assert len(c.surfaces) == 4 and _resultante(c)[0] == pytest.approx(2 * _resultante(m)[0])
    m.renommer("barre", "S1", "SOLIVE"), m.renommer("cas", "Q", "QE")
    assert "SOLIVE" in m.surfaces[0].barres and m.surfaces[0].charges[1].cas == "QE"
    m.supprimer_barre("SOLIVE")
    assert _par_barre(m)["X1a"] == pytest.approx(-(2.5 + 3) * 7 * 2)  # sans solive, le plancher de 7 × 4 m porte dans son sens court, sur les poutres


def test_plage_de_la_norme_et_origine():
    from charpente.structure.analytique import controler

    m = _batiment()
    m.surfaces[0].charges[1].q, m.surfaces[1].charges[0].origine = -1.0, ""
    t = " ".join(c.texte for c in controler(m, SECTIONS, MATERIAUX))
    assert "sort de la plage de l'EN 1991-1-1" in t and "origine non renseignée pour « dalle »" in t


def test_anciens_projets_inchanges():
    m = _boite()
    d = m.model_dump(mode="json")
    d.pop("surfaces")
    a = ModeleStructure.model_validate(d)
    assert a.empreinte() == m.empreinte() and a.empreinte_analyse() == m.empreinte_analyse() and a.empreinte_dynamique() == m.empreinte_dynamique()
    m.surfaces = [Surface(id="S", barres=["P0010", "P0111", "P0001", "P1011"])]
    assert a.empreinte_analyse() != m.empreinte_analyse()


def test_poids_des_panneaux_dans_la_descente():
    m = _boite(maille=1.0)
    m.cas[0].poids_propre = True
    d = descente.etablir(m, analyser(m, SECTIONS, MATERIAUX), MATERIAUX)
    assert max(c.ecart for c in d.cas) < 1e-6 and d.cas[0].total[2] == pytest.approx(-24 * 0.01 * 7.85 * 9.81, rel=1e-6)
