"""Machines, cuves et tuyauteries : réactions contrôlées par la statique, par la règle des trois moments et par le solveur ; intégration au modèle central ; refus des données absentes."""

import json
import math

import numpy as np
import pytest
from test_etages import M, P
from test_ponts import halle

from charpente.domaine.erreurs import DonneesInvalides
from charpente.structure import equipements as eq
from charpente.structure import explication
from charpente.structure.analytique import controler
from charpente.structure.combinaisons import Reglages, generer
from charpente.structure.descente import etablir, tableaux
from charpente.structure.doublons import chercher, registre
from charpente.structure.modele import Appui, Attache, Barre, CasCharge, Equipement, ModeleStructure, Point
from charpente.structure.resultats import analyser


def plateforme():
    """Quatre poteaux, quatre poutres de rive, deux solives à x = 1,5 et 4,5 m."""
    m = ModeleStructure(type_analyse="espace", points=[Point(id=f"{p}{i}", x=x, y=y, z=z) for p, z in (("B", 0.0), ("H", 4.0)) for i, (x, y) in enumerate(((0, 0), (6, 0), (6, 5), (0, 5)))])
    m.points += [Point(id="S1", x=1.5), Point(id="S2", x=1.5, y=5), Point(id="S3", x=4.5), Point(id="S4", x=4.5, y=5)]
    for p in m.points[-4:]:
        p.z = 4.0
    bar = lambda i, a, b, n, pr, **k: Barre(id=i, i=a, j=b, profil=pr, materiau="S235", nature=n, **k)  # noqa: E731
    m.barres = [bar(f"PO{i}", f"B{i}", f"H{i}", "Poteau", "HEB300") for i in range(4)] + [bar(f"PP{i}", f"H{i}", f"H{(i + 1) % 4}", "Poutre", "HEB300") for i in range(4)]
    m.barres += [bar("SO1", "S1", "S2", "Solive", "HEB300", relache_i=["My", "Mz"], relache_j=["My", "Mz"]), bar("SO2", "S3", "S4", "Solive", "HEB300", relache_i=["My", "Mz"], relache_j=["My", "Mz"])]
    m.appuis = [Appui(point=f"B{i}", bloques=["dx", "dy", "dz", "rx", "ry", "rz"]) for i in range(4)]
    m.cas = [CasCharge(id="G", poids_propre=True)]
    return m


QUATRE = [Attache(barre=b, x=x) for b in ("SO1", "SO2") for x in (1.0, 3.0)]


def pose(genre, d, attaches=QUATRE, ident="E1"):
    m = plateforme()
    m.equipements = [Equipement(id=ident, genre=genre, nom="Essai", donnees=d, attaches=[a.model_copy() for a in attaches], origine="Fiche d'essai, indice A")]
    return m


def resultante(m, cas, autour=(0.0, 0.0, 0.0)):
    F, C = np.zeros(3), np.zeros(3)
    for c in m.charges_barres:
        if c.cas == cas:
            f = c.q1 * np.eye(3)["xyz".index(c.direction)]
            F += f
            C += np.cross(eq.position(m, Attache(barre=c.barre, x=c.a)) - np.array(autour), f)
    for c in m.charges_points:
        if c.cas == cas:
            f = np.array([c.fx, c.fy, c.fz])
            F += f
            C += np.cross(np.array(m.point(c.point).xyz) - np.array(autour), f)
    return F, C


# ------------------------------------------------------------------ répartition


@pytest.mark.parametrize("graine", range(6))
def test_reactions_en_equilibre(graine):
    """Appuis quelconques, à des hauteurs différentes, effort quelconque : résultante et moments exacts."""
    h = np.random.default_rng(graine)
    X, F, G = h.uniform(-3, 3, (3 + graine, 3)), h.uniform(-50, 50, 3), h.uniform(-3, 3, 3)
    R = eq.reactions(X, F, G)
    assert R.sum(axis=0) == pytest.approx(F) and np.cross(X, R).sum(axis=0) == pytest.approx(np.cross(G, F))


def test_reactions_comme_un_corps_rigide_sur_ressorts():
    """Comparées au solveur : un plateau très raide sur quatre appuis élastiques égaux."""
    from charpente.structure.modele import ChargePoint

    X = np.array([[0, 0, 0], [2, 0, 0], [2, 1.5, 0], [0, 1.5, 0]], float)
    G, F = np.array([1.3, 0.4, 0]), np.array([0, 0, -40.0])
    m = ModeleStructure(type_analyse="espace", points=[*(Point(id=f"A{i}", x=x, y=y) for i, (x, y, _) in enumerate(X)), Point(id="G", x=1.3, y=0.4)], cas=[CasCharge(id="Q")])
    lourd = {"HEB300": {k: ({**v, "valeur": v["valeur"] * 1e5} if k in ("A", "Iy", "Iz", "It") else v) for k, v in P["HEB300"].items()}}
    m.barres = [Barre(id=f"R{i}", i="G", j=f"A{i}", profil="HEB300", materiau="S235") for i in range(4)]
    m.appuis = [Appui(point=f"A{i}", ressorts={"dz": 1000.0}, bloques=["dx", "dy"] if i == 0 else []) for i in range(4)]
    m.appuis[1].bloques = ["dy"]
    m.charges_points = [ChargePoint(cas="Q", point="G", fz=-40.0)]
    r = analyser(m, lourd, M)
    rang = [r.points.index(f"A{i}") for i in range(4)]
    assert -r.reactions_noeuds("Q")[rang, 2] == pytest.approx(eq.reactions(X, F, G)[:, 2], rel=1e-3)


def test_appuis_alignes_refuses():
    X = np.array([[0, 0, 0], [1, 0, 0], [2, 0, 0]], float)
    assert eq.reactions(X, [0, 0, -30], [1.5, 0, 0])[:, 2] == pytest.approx([-2.5, -10, -17.5])
    with pytest.raises(DonneesInvalides, match="alignés"):
        eq.reactions(X, [0, 0, -30], [1, 0.2, 0])


# ------------------------------------------------------------------ machines et cuves


def test_machine():
    m = pose("machine", {"poids": 40.0, "charge": 8.0, "categorie": "E : stockage", "Fx": 6.0, "Fz": 10.0, "phi": 1.8, "hauteur_G": 1.2, "ex": 0.3})
    r = eq.generer(m, "E1")
    assert r["cas"] == ["E1_G", "E1_Q", "E1_DpX", "E1_DnX"]
    F, C = resultante(m, "E1_G", (3.3, 2.0, 4.0))
    assert F == pytest.approx([0, 0, -40]) and C == pytest.approx([0, 0, 0], abs=1e-5)
    F, C = resultante(m, "E1_DpX", (3.3, 2.0, 5.2))
    assert F == pytest.approx([10.8, 0, -18]) and C == pytest.approx([0, 0, 0], abs=1e-4)
    g = next(c for c in m.cas if c.id == "E1_G")
    assert (g.nature, g.famille, g.source_distincte) == ("Permanente", "Équipements permanents", True)
    a = analyser(m, P, M)
    for c, v in (("E1_G", 40), ("E1_Q", 8), ("E1_DpX", 18)):
        assert a.reactions_noeuds(c)[:, 2].sum() == pytest.approx(v)


def test_coefficient_dynamique_jamais_suppose():
    with pytest.raises(DonneesInvalides, match="Coefficient dynamique.*Catégorie.*Hauteur des efforts"):
        eq.generer(pose("machine", {"poids": 40.0, "Fx": 6.0}), "E1")


def test_parts_du_constructeur():
    m = pose("machine", {"poids": 100.0, "parts": "40;20;25;15"})
    assert [x[2] for x in eq.generer(m, "E1")["reactions"]["E1_G"]] == [-40, -20, -25, -15]
    m.equipements[0].donnees["parts"] = "40;20;25"
    with pytest.raises(DonneesInvalides, match="100 %"):
        eq.generer(m, "E1")


def test_frequence_comparee_sans_conclure():
    m = pose("machine", {"poids": 40.0, "frequence": 25.0})
    eq.generer(m, "E1")
    m.options.modes, m.options.masses = 3, {"G": 1.0, "E1_G": 1.0}
    r = analyser(m, P, M)
    t = eq.frequences(m, r)[0]
    assert "25 Hz" in t and "n'est pas calculée" in t


@pytest.mark.parametrize("d,V", [({"forme": "vertical", "diametre": 2.0, "niveau": 3.0}, math.pi * 3), ({"forme": "rectangle", "longueur_int": 2.0, "largeur_int": 1.5, "niveau": 1.2}, 3.6), ({"volume": 7.5}, 7.5),
                                 ({"forme": "horizontal", "diametre": 2.0, "longueur_int": 4.0, "niveau": 1.0}, 2 * math.pi), ({"forme": "horizontal", "diametre": 2.0, "longueur_int": 4.0, "niveau": 2.0}, 4 * math.pi)])
def test_volume_des_cuves(d, V):
    assert eq.volume({"niveau": None, **d}) == pytest.approx(V)
    if d.get("forme") == "horizontal":  # segment de cercle, intégré à part
        z = np.linspace(-1, 0.3 - 1, 20001)
        L = 2 * np.sqrt(1 - z**2) * 4.0
        assert eq.volume(d, 0.3) == pytest.approx(float(np.sum((L[1:] + L[:-1]) / 2 * np.diff(z))), rel=1e-4)


def test_cuve_pleine_vide_ou_en_epreuve():
    m = pose("cuve", {"poids_vide": 15.0, "forme": "vertical", "diametre": 2.0, "niveau": 3.0, "densite": 8.0, "epreuve": True, "Hx": 4.0, "hauteur_G": 1.5})
    r = eq.generer(m, "E1")
    W = math.pi * 3 * 8
    assert r["contenu"] == pytest.approx(W, abs=1e-3) and resultante(m, "E1_Q")[0][2] == pytest.approx(-W, abs=1e-4) and resultante(m, "E1_E")[0][2] == pytest.approx(-math.pi * 30, abs=1e-4)
    f = [set(c.facteurs) for c in generer(m) if c.type == "ELU"]
    assert not any({"E1_Q", "E1_E"} <= x for x in f) and not any("E1_HpX" in x and "E1_Q" not in x for x in f)  # jamais les deux contenus ; pas de poussée cuve vide
    assert any(x == {"G", "E1_G"} for x in f) and any({"E1_Q", "E1_HnX"} <= x for x in f)
    assert any("EN 1991-4" in h for h in r["hypotheses"])


# ------------------------------------------------------------------ tuyauterie


def _trois_moments(x, q):
    n, L = len(x) - 1, np.diff(x)
    A, b = np.eye(n + 1), np.zeros(n + 1)
    for i in range(1, n):
        A[i, i - 1:i + 2] = L[i - 1], 2 * (L[i - 1] + L[i]), L[i]
        b[i] = -q * (L[i - 1] ** 3 + L[i] ** 3) / 4
    Mo = np.linalg.solve(A, b)
    R = np.zeros(n + 1)
    for i in range(n):
        R[i] += q * L[i] / 2 + (Mo[i + 1] - Mo[i]) / L[i]
        R[i + 1] += q * L[i] / 2 + (Mo[i] - Mo[i + 1]) / L[i]
    return R


def test_tuyau_continu():
    x = [0.0, 3.0, 7.0, 9.0, 14.0]
    assert eq.poutre_continue(x, 2.0) == pytest.approx(_trois_moments(x, 2.0))
    assert eq.poutre_continue([0, 5, 10], 1.0) == pytest.approx([1.875, 6.25, 1.875])
    assert eq.poutre_continue([0, 4], 1.0, (1.0, 0.0), [(3.0, 8.0)]) == pytest.approx([5 * 2.5 / 4 + 2, 5 * 1.5 / 4 + 6])
    assert eq.poutre_continue(x, 2.0, isostatique=True) == pytest.approx([3, 7, 6, 7, 5])
    for iso in (False, True):
        R = eq.poutre_continue(x, 2.0, (0.5, 1.0), [(1.0, 3.0), (14.5, 2.0)], iso)
        assert R.sum() == pytest.approx(2 * 15.5 + 5) and R @ np.array(x) == pytest.approx(2 * 15.5 * 7.25 + 3 + 29)


def test_tuyauterie():
    ap = [Attache(barre="PP0", x=3.0), Attache(barre="SO1", x=2.5), Attache(barre="PP2", x=4.5)]
    m = pose("tuyauterie", {"De": 219.1, "ep": 6.3, "gamma_tube": 77.0, "gamma_fluide": 10.0, "ep_iso": 50.0, "gamma_iso": 1.0, "g_tole": 0.05, "abscisses": "0;2,6;5,2", "pieces": "1,3:0,8", "report": "continu", "mu": 0.3, "fixe": 2}, ap, "TU1")
    r = eq.generer(m, "TU1")
    De, t = 0.2191, 0.0063
    g = math.pi * (De - t) * t * 77 + math.pi * (De + 0.05) * 0.05 * 1.0 + 0.05
    q = math.pi * (De - 2 * t) ** 2 / 4 * 10
    assert (r["G"], r["Q"]) == (pytest.approx(g, abs=1e-4), pytest.approx(q, abs=1e-4))
    assert resultante(m, "TU1_G")[0][2] == pytest.approx(-g * 5.2 - 0.8, abs=1e-5) and resultante(m, "TU1_Q")[0][2] == pytest.approx(-q * 5.2, abs=1e-5)
    H, _ = resultante(m, "TU1_Tp")
    assert H == pytest.approx([0, 0, 0], abs=1e-5)  # le support fixe équilibre les frottements
    assert next(c for c in m.cas if c.id == "TU1_G").famille == "Réseaux"
    m.equipements[0].donnees["mu"] = None
    r = eq.generer(m, "TU1")
    assert "TU1_Tp" not in r["cas"] and not any(c.id == "TU1_Tp" for c in m.cas) and any("aucun effort de dilatation" in h for h in r["hypotheses"])


# ------------------------------------------------------------------ dans le modèle central


def test_regeneration_garde_les_choix_et_ne_double_rien():
    m = pose("machine", {"poids": 40.0, "charge": 8.0, "categorie": "E : stockage"})
    eq.generer(m, "E1")
    n = len(m.charges_barres)
    next(c for c in m.cas if c.id == "E1_G").source_distincte = False
    m.combinaisons = generer(m)
    k = len(m.combinaisons)
    eq.generer(m, "E1")
    assert len(m.charges_barres) == n and len(m.combinaisons) == k and not next(c for c in m.cas if c.id == "E1_G").source_distincte
    x = ModeleStructure.model_validate(json.loads(json.dumps(m.model_dump(mode="json"))))
    assert not eq.perime(x, x.equipements[0]) and x.empreinte() == m.empreinte()
    eq.supprimer(m, "E1")
    assert [c.id for c in m.cas] == ["G"] and not m.charges_barres and not m.groupes_charges


def test_cas_du_meme_nom_jamais_ecrase():
    m = pose("machine", {"poids": 40.0})
    m.cas.append(CasCharge(id="E1_G", nom="Saisi à la main"))
    with pytest.raises(DonneesInvalides, match="ne vient pas de cet équipement"):
        eq.generer(m, "E1")


def test_lu_par_la_descente_le_registre_et_les_doublons():
    m = pose("cuve", {"poids_vide": 15.0, "volume": 6.0, "densite": 10.0})
    eq.generer(m, "E1")
    m.combinaisons = generer(m)
    assert not [d for d in chercher(m, P, M) if d.ouvert]
    assert {(x.cas, x.producteur) for x in registre(m)} >= {("E1_G", "Équipement E1"), ("E1_Q", "Équipement E1")}
    t = tableaux(etablir(m, analyser(m, P, M), M))
    assert any(x[0] == "E1_Q" and x[-1] < 1e-6 for x in t["Équilibre par cas"][1])
    p = {x[0]: x for x in t["Charges permanentes par origine"][1]}
    assert p["Équipements permanents"][2] == pytest.approx(-15.0) and "Poids propre" in p
    textes = [c.texte for c in controler(m, P, M)]
    assert any("n'ont pas été comparées au document" in x for x in textes)


def test_equipement_supprime_a_la_main_laisse_une_trace_bloquante():
    m = pose("machine", {"poids": 40.0})
    eq.generer(m, "E1")
    m.equipements = []
    assert any(c.gravite == "bloquant" and "n'est plus dans le modèle" in c.texte for c in controler(m, P, M))


# ------------------------------------------------------------------ permanentes d'origines distinctes


@pytest.mark.parametrize("expression", ["6.10", "6.10ab"])
def test_permanentes_d_origines_distinctes(expression):
    """EN 1990, tableau A1.2(B), note 3 : une origine distincte prend le coefficient contraire à son tour ; l'explication le retrouve."""
    m = pose("machine", {"poids": 40.0})
    eq.generer(m, "E1")
    r = Reglages(expression=expression, els_caracteristique=False)
    m.combinaisons = generer(m, r)
    f = {(c.facteurs["G"], c.facteurs["E1_G"]) for c in m.combinaisons}
    g = 1.35 if expression == "6.10" else 1.1475
    assert {(1.35, 1.35), (1.0, 1.0), (g, 1.0), (1.0, g)} <= f
    for c in m.combinaisons:
        assert all(t.sur for t in explication.expliquer(m, c, r)), c.nom
    next(c for c in m.cas if c.id == "E1_G").source_distincte = False
    assert all(c.facteurs["G"] == c.facteurs["E1_G"] for c in generer(m, r))


def test_halle_du_pont_seule_permanente():
    """Une seule origine : rien de nouveau dans les combinaisons."""
    m = halle(travees=1)
    assert [c.facteurs for c in generer(m, Reglages(els_caracteristique=False))] == [{"G": 1.35}, {"G": 1.0}]
