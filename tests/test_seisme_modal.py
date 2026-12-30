"""Analyse sismique modale : ossature irrégulière calculée par OpenSees, oscillateur exact, propriétés de l'enveloppe, chaîne complète."""

import json
import math
from pathlib import Path

import numpy as np
import pytest
from test_seisme import _portique, _spectre, cat  # noqa: F401

from charpente.domaine.erreurs import DonneesInvalides
from charpente.structure import seisme as si
from charpente.structure import seisme_modal as sm
from charpente.structure.analytique import SANS_SISMIQUE, SISMIQUE, construire
from charpente.structure.combinaisons import SEISME, generer
from charpente.structure.modele import Appui, Barre, CasCharge, ChargePoint, Combinaison, ModeleStructure, Point
from charpente.structure.resultats import analyser
from charpente.structure.verification import verifier_modele

ENC = ["dx", "dy", "dz", "rx", "ry", "rz"]
REF = json.loads((Path(__file__).parent / "reference_opensees_seisme.json").read_text("utf-8"))


def _en_l():
    """Même ossature que outils/validation/seisme_modal_opensees.py, décrite ici séparément. Les masses viennent de charges verticales ; les profilés sont sans masse."""
    m = ModeleStructure(type_analyse="espace", gravite=10.0)
    plan = {"A": (0, 0), "B": (6, 0), "C": (11, 0), "D": (0, 5), "E": (6, 5), "F": (0, 9)}
    masses = {1: dict(A=6, B=9, C=4, D=7, E=8, F=3), 2: dict(A=4, B=5, D=4, E=9)}
    for k, z in enumerate((0, 4, 7.5)):
        for p, (x, y) in plan.items():
            if k < 2 or p in "ABDE":
                m.points.append(Point(id=f"{p}{k}", x=x, y=y, z=z))
                if k:
                    m.barres.append(Barre(id=f"P{p}{k}", i=f"{p}{k - 1}", j=f"{p}{k}", profil="HEA200", materiau="S235"))
                    m.charges_points.append(ChargePoint(cas="G", point=f"{p}{k}", fz=-10.0 * masses[k][p]))
                else:
                    m.appuis.append(Appui(point=f"{p}0", bloques=ENC))
    ids = {p.id for p in m.points}
    m.barres += [Barre(id=f"T{a}{b}{k}", i=f"{a}{k}", j=f"{b}{k}", profil="IPE300", materiau="S235") for a, b in ("AB", "BC", "DE", "AD", "DF", "BE") for k in (1, 2) if {f"{a}{k}", f"{b}{k}"} <= ids]
    m.cas = [CasCharge(id="G")]
    return m


@pytest.fixture(scope="module")
def leger(cat):  # noqa: F811
    P, M = cat
    return {k: {**P[k], "masse": {"valeur": 1e-6, "unite": "kg/m"}} for k in ("HEA200", "IPE300")}, M


def _atteints(x, P, M):
    """Par barre, plus forte valeur absolue des douze efforts d'extrémité parmi les répartitions, sans les charges verticales."""
    r = analyser(x.modele, P, M)
    rang = {c: k for k, c in enumerate(r.cas)}
    t = {b: r._t[b] for b in dict.fromkeys(r.barres)}
    tout = np.array([sum(f * r.extremites[rang[c]] for c, f in v.items()) for v in x.modele.seisme["vecteurs"]])
    return {b: np.abs(np.concatenate([tout[:, ts[0], :6], tout[:, ts[-1], 6:]], 1)).max(0) for b, ts in t.items()}


def test_ossature_irreguliere_contre_opensees(leger):
    """Tous les efforts des vingt barres. Couverture de 99,9 % : l'enveloppe exacte, au millième près."""
    P, M = leger
    x = sm.generer(_en_l(), P, M, _spectre(), "essai", excentricite=0.0, couverture=0.999)
    for axe in "XY":
        assert x.Fb[axe] == pytest.approx(REF["effort à la base"][axe], rel=2e-3)
    assert x.T1["X"] in [pytest.approx(T, rel=1e-3) for T in REF["périodes"][:10]]
    v = _atteints(x, P, M)
    A, W = 53.8 * 23.5, 389 * 0.235  # résistances de l'HEA 200, kN et kN.m : seuls les efforts notables sont suivis
    n = 0
    assert v.keys() == REF["efforts"].keys()
    for b, ref in REF["efforts"].items():
        for k, e in enumerate(ref):
            if e > 0.02 * (A if k % 6 < 3 else W):
                n += 1
                assert v[b][k] == pytest.approx(e, rel=4e-3), (b, k)
    assert n > 80  # garde : la comparaison porte bien sur un grand nombre d efforts


def test_couverture_ordinaire_jamais_au_dessous(leger):
    """Réglage du logiciel : chaque effort atteint au moins sa valeur modale combinée, sans la dépasser de plus de la majoration annoncée ; moins de répartitions."""
    P, M = leger
    x, fin = (sm.generer(_en_l(), P, M, _spectre(), "essai", excentricite=0.0, couverture=c) for c in (0.95, 0.999))
    assert len(x.modele.seisme["vecteurs"]) < len(fin.modele.seisme["vecteurs"]) / 1.5
    v = _atteints(x, P, M)
    for b, ref in REF["efforts"].items():
        for k, e in enumerate(ref):
            if e > 0.02 * (1265 if k % 6 < 3 else 91):
                assert 0.996 * e < v[b][k] < 1.06 * e


def test_oscillateur(cat):  # noqa: F811
    """Portique symétrique : un seul mode par direction. Effort à la base = masse × ordonnée du spectre, et 5 % de torsion à part."""
    P, M = cat
    l, x = si.generer(_portique(), P, M, _spectre(), "essai", True), sm.generer(_portique(), P, M, _spectre(), "essai")
    for axe in "XY":
        assert x.T1[axe] == pytest.approx(l.T1[axe], rel=1e-6)
    m = x.modele
    F = {c.id: np.zeros(6) for c in m.cas}
    pts = {p.id: np.array(p.xyz) for p in m.points}
    for c in m.charges_points:
        F[c.cas] += [c.fx, c.fy, c.fz, *np.cross(pts[c.point], [c.fx, c.fy, c.fz])]
    for axe, k, bras in (("X", 0, 1), ("Y", 1, 0)):
        t = F[f"ST{axe}"]
        assert np.abs(t[:3]).max() < 1e-6 * x.Fb[axe]  # aucune résultante
        assert abs(t[5]) == pytest.approx(0.05 * 6 * x.Fb[axe], rel=1e-6)  # moment autour de la verticale : 5 % de la longueur de 6 m
        mode = max((c for c in F if c.startswith("SM")), key=lambda c: abs(F[c][k]))
        masse = F[mode][k] ** 2  # φ normé : Γ = Σ m·φ, masse modale Γ²
        assert x.Fb[axe] == pytest.approx(masse * _spectre().Sd(x.T1[axe]), rel=1e-3)


def test_masse_totale_retrouvee(cat):  # noqa: F811
    """Modes retenus plus cas résiduels : toute la masse libre, dans chaque direction."""
    P, M = cat
    m = _portique()
    m.barres[4].profil = "IPE600"  # dissymétrie : des modes couplés
    m.points.append(Point(id="K", x=3, y=6, z=4))
    m.charges_points.append(ChargePoint(cas="G", point="K", fz=-90))
    v = si.Spectre(1.8, 1.0, 0.05, 0.15, 1.0, 1.5)
    x = sm.generer(m, P, M, _spectre(), "essai", v)
    F = {c.id: np.zeros(3) for c in x.modele.cas}
    for c in x.modele.charges_points:
        F[c.cas] += [c.fx, c.fy, c.fz]
    a = construire(si.retirer(x.modele), P, M, 1)
    from charpente.structure import nonlineaire as nl

    masses = sm.masses_aux_points(a, nl.masses_nodales(a, np.array([1.0, 0.8]), m.gravite, 1.0))
    assert masses.sum() == pytest.approx(x.masse)
    libre = masses[~a.bloque[:, 0]].sum()
    for d, axe in enumerate("XYZ"):
        assert sum(f[d] ** 2 for c, f in F.items() if c.startswith("SM")) + F.get(f"SR{axe}", np.zeros(3))[d] == pytest.approx(libre, rel=2e-3)
    assert any("Vertical" in n for n in x.notes) and "Z" in x.Fb


def test_masse_d_un_noeud_sans_point(cat):  # noqa: F811
    """Charge concentrée au tiers d'une poutre : sa masse passe aux deux points voisins, sans changer ni la somme ni le centre."""
    from charpente.structure import nonlineaire as nl
    from charpente.structure.modele import ChargeBarre

    P, M = cat
    m = _portique()
    m.charges_barres.append(ChargeBarre(cas="G", barre="B0060", genre="ponctuelle", q1=-60, a=2.0))
    a = construire(m, P, M, 1)
    avant = nl.masses_nodales(a, np.array([1.0, 0.0]), m.gravite, 1.0)
    apres = sm.masses_aux_points(a, avant)
    assert len(a.noeuds) == len(m.points) + 1 and apres[-1] == 0 and avant[-1] > 6
    assert apres.sum() == pytest.approx(avant.sum()) and apres @ a.noeuds == pytest.approx(avant @ a.noeuds)


def test_chaine_complete(cat):  # noqa: F811
    P, M = cat
    x = sm.generer(_portique(), P, M, _spectre(), "essai")
    m = x.modele
    m.combinaisons = [Combinaison(id="E", facteurs={"G": 1.35}, origine="essai")]
    assert SANS_SISMIQUE in analyser(m, P, M).avertissements
    m.combinaisons = generer(m)
    sis = [c for c in m.combinaisons if c.id.startswith("SIS")]
    assert len(sis) == 2 * len(m.seisme["vecteurs"]) and all(c.facteurs["G"] == 1 and c.facteurs["Q"] == 0.8 for c in sis)
    assert not any(k.startswith("S") for c in m.combinaisons if c not in sis for k in c.facteurs)
    r = analyser(m, P, M)
    assert SISMIQUE not in r.avertissements and r.enveloppe("C00", r.sources("ELU"))["My"][1].source.startswith("SIS")
    assert all(v.taux for v in verifier_modele(m, r, P, M).values())
    # une structure modifiée ensuite : les forces ne valent plus, et le logiciel le dit
    m.barre("B0060").profil = "IPE400"
    assert SISMIQUE in analyser(m, P, M).avertissements
    # changer de méthode remplace tout ; renommer un cas suit ; supprimer un cas annule les répartitions
    l = si.generer(m, P, M, _spectre(), "essai", True).modele
    assert {c.id for c in l.cas if c.categorie == SEISME} == {"SX", "SY"} and l.seisme["methode"] == "laterale" and not any(c.id.startswith("SIS") for c in l.combinaisons)
    y = sm.generer(l, P, M, _spectre(), "essai").modele
    y.renommer("cas", "SM1", "MODE")
    y.combinaisons = generer(y)
    assert any("MODE" in c.facteurs for c in y.combinaisons)
    y.supprimer_cas("MODE")
    assert y.seisme is None and not any(c.id.startswith("SIS") for c in generer(y))


def test_refus(cat):  # noqa: F811
    P, M = cat
    with pytest.raises(DonneesInvalides, match="origine"):
        sm.generer(_portique(), P, M, _spectre(), "")
    m = _portique()
    m.barres[4].cable = True
    with pytest.raises(DonneesInvalides, match="câbles"):
        sm.generer(m, P, M, _spectre(), "essai")
    assert math.isfinite(sm.generer(_portique(3000), P, M, _spectre(), "essai").Fb["X"])  # période longue : refusée par les forces latérales, admise ici
