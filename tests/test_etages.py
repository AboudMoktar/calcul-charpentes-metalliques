"""Générateur de bâtiments à étages : ce qu'il pose, comparé à des calculs à la main, et le même bâtiment recalculé par OpenSees."""

import gzip
import importlib.util
import json
from collections import Counter
from pathlib import Path

import numpy as np
import pytest

from charpente.domaine.erreurs import DonneesInvalides
from charpente.normes import ec1_climat as ec1
from charpente.structure import doublons, etages, selection
from charpente.structure.analytique import controler
from charpente.structure.modele import Combinaison, ModeleStructure
from charpente.structure.resultats import analyser

R = Path(__file__).parents[1]


def _outil(nom):
    s = importlib.util.spec_from_file_location(nom, R / "outils" / "validation" / f"{nom}.py")
    m = importlib.util.module_from_spec(s)
    s.loader.exec_module(m)
    return m


ref = _outil("batiment_etages")
P, M, batiment, TUBE = ref.P, ref.M, ref.batiment, ref.TUBE


def _simple(**k):
    """Deux travées de 6 m, une de 5 m, deux niveaux de 3 m, sans climat."""
    d = dict(travees_x=[6, 6], travees_y=[5], hauteurs=[3, 3], tremies=[], zones=[], sk=0, vb=0, q_toiture=0, couches=[("Dalle", 3.0, "x")], couches_toiture=[("Toit", 1.0, "x")], q=2.0)
    return batiment(**{**d, **k})


def _par_cas(m, genre="z"):
    r = Counter()
    for c in m.charges_effectives:
        if c.genre == "repartie" and c.direction == genre:
            L = m.longueur(m.barre(c.barre))
            r[c.cas] += (c.q1 + (c.q1 if c.q2 is None else c.q2)) / 2 * ((L if c.b is None else c.b) - c.a)
    return r


def _bloquants(m):
    return [c.texte for c in controler(m, P, M) if c.gravite == "bloquant"]


@pytest.mark.parametrize("systeme, plancher, palees", [("contrevente", "treillis", "croix"), ("contrevente", "treillis", "diagonale"), ("contrevente", "membrane", "diagonale"), ("contrevente", "membrane", "croix"), ("portiques_x", "treillis", "croix"), ("portiques", "aucun", "croix")])
def test_chaque_systeme_est_un_modele_calculable(systeme, plancher, palees):
    """Le modèle s'analyse, sans mécanisme, sous le poids et sous le vent des quatre côtés ; les réactions équilibrent les charges."""
    m, c = etages.generer(ModeleStructure(), batiment(systeme, plancher=plancher, palees=palees, contreventement=TUBE if palees == "croix" else "CHS219.1X10H", membrane_epaisseur=100, membrane_materiau="S235", membrane_justification="Essai"))
    etages.preparer(m, P, M)
    m.combinaisons = m.combinaisons[::60]
    assert not _bloquants(m) and [n for n, _ in c.axes_x] == ["A", "B", "C", "D"] and c.niveaux == [0, 3.5, 6.7, 9.9]
    r = analyser(m, P, M)
    F = _par_cas(m)
    for cas in ("Q1", "V1"):
        assert r.reactions[r.cas.index(cas)][:, 2].sum() == pytest.approx(-F[cas], rel=1e-6)
    vent = next(x.id for x in m.cas if x.nom.startswith("Vent +X"))
    assert r.reactions[r.cas.index(vent)][:, 0].sum() == pytest.approx(-_par_cas(m, "x")[vent], rel=1e-6)
    s = r.sources("ELU")[0]
    assert np.abs(r.deplacement_noeuds(s)[:, :3]).max() < 0.2


def test_geometrie_et_noms():
    m, c = etages.generer(ModeleStructure(), _simple())
    assert c.barres == {"Poteau": 12, "Poutre": 8 + 6, "Solive": 4, "Contreventement": 8 + 8 + 8} and len(m.appuis) == 6
    assert m.point("B2-1").xyz == (6, 5, 3) and m.barre("PO-A1-2").i == "A1-1" and m.barre("PX-B1-2").j == "C1-2" and m.barre("SO1-1").relache_i == ["My", "Mz"]
    assert {b.groupe for b in m.barres} == {"Niveau_1", "Niveau_2"}
    assert len({p.xyz for p in m.points}) == len(m.points) and etages.Batiment.lire(json.loads(json.dumps(m.batiment))) == etages.Batiment.lire(_simple().en_dict())
    assert etages._lettre(0) == "A" and etages._lettre(25) == "Z" and etages._lettre(26) == "AA"


def test_charges_de_plancher_a_la_main():
    """60 m² par niveau. Permanentes : 3 kN/m² au niveau 1, 1 kN/m² en toiture ; exploitation 2 kN/m² au seul niveau 1. Une poutre porte par ses solives, non par la surface."""
    m, _ = etages.generer(ModeleStructure(), _simple())
    F = _par_cas(m)
    assert F["G"] == pytest.approx(-60 * 3 - 60) and F["Q1"] == pytest.approx(-120)
    portees = {c.barre for c in m.charges_effectives}
    assert all(b.startswith(("SO", "PY")) for b in portees)
    q = {c.barre: c.q1 for c in m.charges_effectives if c.cas == "Q1"}
    assert q["SO1-1"] == pytest.approx(-6) and q["PY-A1-1"] == pytest.approx(-3) and q["PY-B1-1"] == pytest.approx(-6)
    assert not doublons.chercher(m, P, M)


def test_tremie_et_escalier():
    """Vide de 2,5 × 3 m dans une travée de 6 × 5 : 7,5 m² de moins, deux solives de bord, deux chevêtres, et la charge de l'escalier moitié-moitié sur eux."""
    t = etages.Tremie([1], 1, 1, 1.0, 3.5, 1.0, 4.0, 1.0, 3.0)
    m, _ = etages.generer(ModeleStructure(), _simple(tremies=[t]))
    F = _par_cas(m)
    assert F["Q1"] == pytest.approx(-2 * (60 - 7.5) - 3 * 7.5) and F["G"] == pytest.approx(-3 * 52.5 - 60 - 7.5)
    ch = [b for b in m.barres if b.nature == "Chevêtre"]
    assert len(ch) == 2 and all(m.longueur(b) == pytest.approx(2.5) for b in ch)
    e = [c for c in m.charges_barres if c.libelle == "Escalier, exploitation"]
    assert [c.q1 for c in e] == pytest.approx([-3 * 7.5 / 2 / 2.5] * 2) and {c.barre for c in e} == {b.id for b in ch}
    coupees = [b for b in m.barres if b.nature == "Solive" and b.groupe == "Niveau_1" and m.longueur(b) == pytest.approx(1)]
    assert len(coupees) == 2  # la solive du milieu, à 3 m, s'arrête aux deux chevêtres
    x = sorted(round(m.point(b.i).x, 2) for b in m.barres if b.nature == "Solive" and b.groupe == "Niveau_1")
    assert x == [1.0, 3.0, 3.0, 3.5, 9.0]


def test_tremie_au_bord_d_une_poutre():
    """Trémie collée à la file 1 et à la file A : un seul chevêtre, la poutre porte l'autre bord."""
    t = etages.Tremie([1, 2], 1, 1, 0.0, 6.0, 0.0, 2.0, 0.0, 3.0)
    m, _ = etages.generer(ModeleStructure(), _simple(tremies=[t]))
    assert sum(b.nature == "Chevêtre" for b in m.barres) == 2 and not _bloquants(ModeleStructure.model_validate(m.model_dump() | {"barres": [b.model_dump() | {"traction_seule": False} for b in m.barres], "options": {}}))
    e = [c for c in m.charges_barres if c.libelle == "Escalier, exploitation"]
    assert {c.barre for c in e} == {"PX-A1-1", "PX-A1-2", "CH1-1", "CH2-1"} and all(c.q1 == pytest.approx(-3 * 12 / 2 / 6) for c in e)
    assert _par_cas(m)["Q1"] == pytest.approx(-2 * (60 - 12) - 3 * 24)


def test_poutres_au_vent_hors_des_tremies():
    """Les diagonales des planchers prennent une travée libre ; s'il n'y en a pas, le bilan le dit au lieu de les laisser traverser un vide en silence."""
    def croise(m, t):
        x0, y0 = 6 * (t.travee_x - 1), 5 * (t.travee_y - 1)
        return [b.id for b in m.barres if b.id.startswith("PV") if x0 <= (m.point(b.i).x + m.point(b.j).x) / 2 <= x0 + 6 and y0 <= (m.point(b.i).y + m.point(b.j).y) / 2 <= y0 + 5]

    b = ref.batiment()
    m, c = etages.generer(ModeleStructure(), b)
    assert not croise(m, b.tremies[0]) and sum(x.id.startswith("PV") for x in m.barres) and not any("À CORRIGER" in x for x in c.notes)
    b = ref.batiment(tremies=[etages.Tremie([1], i, 1, 1.0, 3.5, 1.0, 4.0) for i in (1, 2, 3)])
    m, c = etages.generer(ModeleStructure(), b)
    assert sum("À CORRIGER" in x for x in c.notes) == 1


def test_zone_d_usage_differente():
    m, _ = etages.generer(ModeleStructure(), _simple(zones=[etages.Zone([1], (2, 2), (1, 1), 7.5, "E : stockage", "Archives", "programme")]))
    F = _par_cas(m)
    assert F["Q1"] == pytest.approx(-7.5 * 30) and F["Q2"] == pytest.approx(-2 * 30)
    assert {c.id: c.categorie for c in m.cas if c.nature == "Exploitation"} == {"Q1": "E : stockage", "Q2": "B : bureaux"}


def test_damier():
    m, c = etages.generer(ModeleStructure(), _simple(damier=True, hauteurs=[3, 3, 3]))
    q = [x.id for x in m.cas if x.nature == "Exploitation"]
    F = _par_cas(m)
    assert len(q) == 2 and all(F[i] == pytest.approx(-120) for i in q) and m.groupes_charges[0].mode == "independants" and any("damier" in t for t in c.notes)


def test_vent_a_la_main():
    """Boîte de 12 × 5 × 6 m, vent +X : (D - E)·qp sur 5 × 6 m, la pression intérieure s'annule ; +Y : sur 12 × 6 m. Toiture : le soulèvement moyen des zones."""
    b = _simple(vb=26, origine_climat="carte")
    m, _ = etages.generer(ModeleStructure(), b)
    qp = ec1.pression(26, b.terrain, 6).qp
    for d, axe, prof, aire in (("+X", "x", 12, 30), ("-X", "x", 12, -30), ("+Y", "y", 5, 72), ("-Y", "y", 5, -72)):
        mu = ec1.murs(6, prof)
        F = _par_cas(m, axe)
        cas = [c.id for c in m.cas if c.nom.startswith(f"Vent {d}")]
        assert len(cas) == 4 and all(F[i] == pytest.approx((mu["D"] - mu["E"]) * qp * aire, rel=1e-4) for i in cas)
        autre = _par_cas(m, "y" if axe == "x" else "x")
        assert all(autre[i] == pytest.approx(0, abs=1e-3) for i in cas)  # succions latérales opposées
    Z = _par_cas(m)
    e = 5.0  # vent X : e = min(b, 2h) = 5 m ; F et G sur 0,5 m, H jusqu'à 2,5 m, I au-delà
    moyen = (2 * 1.25 * 0.5 * -1.8 + 2.5 * 0.5 * -1.2 + 5 * 2 * -0.7 + 5 * (12 - e / 2) * -0.2) - 0.2 * 60
    i = next(c.id for c in m.cas if c.nom == "Vent +X, toiture 1, cpi +0,2")
    assert Z[i] == pytest.approx(-moyen * qp, rel=1e-4)


def test_defaut_d_aplomb_par_etage():
    """À chaque plancher, φ fois la charge que ce plancher apporte : 180 et 60 kN, 120 kN d'exploitation. Les croix prennent une part de la charge verticale : elle est comptée aussi."""
    m, _ = etages.generer(ModeleStructure(), _simple())
    m.cas[0].poids_propre = False
    etages.poser_aplomb(m, P, M)
    phi = 1 / 200 * (2 / 6**0.5) * (0.5 * (1 + 1 / 3)) ** 0.5
    H = Counter()
    for c in m.charges_points:
        H[c.cas, round(m.point(c.point).z)] += c.fx + c.fy
    assert H["G_AX", 6] == pytest.approx(60 * phi, rel=1e-3) and H["G_AX", 3] == pytest.approx(180 * phi, rel=1e-3) and H["Q1_AX", 3] == pytest.approx(120 * phi, rel=1e-3) and ("Q1_AX", 6) not in H
    assert 60 * phi > 0.1 and {c.source for c in m.charges_points} == {"Défaut d'aplomb"}


def test_combinaisons_refaites_apres_une_modification():
    """Le modèle modifié est périmé ; les aplombs par étage et les combinaisons sont refaits par le même chemin que pour les halls."""
    m, _ = etages.generer(ModeleStructure(), _simple())
    etages.preparer(m, P, M)
    assert m.selection["aplomb"] == {"genre": "etages"} and not selection.perimee(m)
    avant = sum(c.fx for c in m.charges_points if c.cas == "Q1_AX")
    m.surfaces[0].charges[1].q *= 2
    assert selection.perimee(m)
    selection.regenerer(m, P, M)
    assert sum(c.fx for c in m.charges_points if c.cas == "Q1_AX") == pytest.approx(2 * avant, rel=1e-4) and not selection.perimee(m)


def test_membrane_raideur_et_absence_de_flexion():
    """La membrane relie les files au vent, sans alléger les solives : même moment de flexion qu'avec la poutre au vent, et des déplacements proches."""
    r = {}
    for p in ("treillis", "membrane"):
        m, _ = etages.generer(ModeleStructure(), _simple(plancher=p, palees="diagonale", travees_y=[5, 5], vb=26, origine_climat="x", membrane_epaisseur=100, membrane_materiau="S235", membrane_justification="Dalle connectée, note 4"))
        m.options.second_ordre = False
        m.combinaisons = []
        x = analyser(m, P, M)
        G, V = x.cas.index("G"), x.cas.index(next(c.id for c in m.cas if c.nom.startswith("Vent +X")))
        tr = x._t["SO1-1"]
        r[p] = (float(np.abs(x.extremites[G, tr][:, [2, 8]]).max()), {q: float(x.deplacements[V, x.points.index(q), 0]) for q in ("A2-2", "C2-2", "A1-2")}, float(x.reactions[G][:, 2].sum()))
    assert r["membrane"][0] == pytest.approx(r["treillis"][0], rel=2e-3) and r["membrane"][2] == pytest.approx(r["treillis"][2], rel=1e-9 + 2e-1)
    u = r["membrane"][1]
    assert abs(u["A2-2"] - u["A1-2"]) < 0.2 * abs(u["A1-2"]) and all(v > 0 for v in u.values())


def test_membrane_ne_porte_pas_de_charge():
    from charpente.structure.modele import ChargePanneau

    m, _ = etages.generer(ModeleStructure(), _simple(plancher="membrane", membrane_epaisseur=100, membrane_materiau="S235", membrane_justification="x" * 5))
    m.charges_panneaux = [ChargePanneau(cas="G", panneau=m.panneaux[0].id, q=-1)]
    assert any("membrane n'a pas de flexion" in t for t in _bloquants(m))


@pytest.mark.parametrize("k, message", [
    (dict(plancher="aucun"), "instable"), (dict(plancher="membrane"), "Membrane"), (dict(travees_x=[]), "travées selon X"), (dict(q=-2), "positives"), (dict(vb=26, origine_climat=""), "vb et sk"), (dict(fleche=250), "limite de flèche"),
    (dict(tremies=[etages.Tremie([1], 1, 1, 0, 9, 0, 2)]), "tenir dans sa travée"), (dict(tremies=[etages.Tremie([5], 1, 1, 0, 2, 0, 2)]), "inexistant"), (dict(zones=[etages.Zone([2], (1, 1), (1, 1), 5, "E : stockage", "Z")]), "toiture"), (dict(contreventement=""), "contreventements")])
def test_donnees_refusees(k, message):
    with pytest.raises(DonneesInvalides, match=message):
        etages.generer(ModeleStructure(), _simple(**k))


def test_structure_existante_protegee():
    m, _ = etages.generer(ModeleStructure(), _simple())
    autre = m.model_copy(deep=True)
    autre.batiment = None
    with pytest.raises(DonneesInvalides, match="déjà une structure"):
        etages.generer(autre, _simple())
    n, _ = etages.generer(m, _simple(hauteurs=[3, 3, 3]))  # le même bâtiment, repris avec un niveau de plus
    assert max(p.z for p in n.points) == 9 and n.empreinte_analyse() != m.empreinte_analyse()
    autre = m.model_copy(deep=True)
    autre.batiment = {**m.batiment, "q": 9}
    assert autre.empreinte_analyse() == m.empreinte_analyse()


@pytest.mark.parametrize("systeme", ["contrevente", "portiques"])
def test_batiment_entier_contre_opensees(systeme, tmp_path):
    """Trois niveaux, 175 et 115 barres, trémies, archives, vent, défauts d'aplomb : OpenSees refait la résolution au second ordre avec ses propres éléments. Écarts constatés : 0,1 % au plus sur les déplacements, 0,04 % sur les moments."""
    d = json.loads((R / "tests" / "opensees" / f"BATIMENT-{systeme}.json").read_text("utf-8"))
    m, _ = etages.generer(ModeleStructure(), batiment(systeme))
    etages.preparer(m, P, M)
    f = tmp_path / "b.modele.json.gz"
    f.write_bytes(gzip.compress(json.dumps({"modele": m.model_dump(mode="json")}).encode()))
    z, vus = _outil("ossature_opensees").exporter(f, None), 0
    for c in (x[:-4] for x in z if x.endswith("_nom") and int(z[f"{x[:-4]}_ordre"]) == 2):
        o = d[str(z[f"{c}_nom"])]
        ecart = lambda a, b: float(np.abs(np.asarray(a) - np.asarray(b)).max() / np.abs(np.asarray(b)).max())  # noqa: E731
        assert ecart(1e3 * z[f"{c}_u"][:, :3], o["u_mm"]) < 2e-3 and ecart((z[f"{c}_r"] * z["bloque"])[o["appuis"], :3], np.array(o["reactions"])[:, :3]) < 1e-3
        e = z[f"{c}_ext"]
        assert ecart(e[:, 6], o["N"]) < 1e-3 and ecart(np.c_[e[:, [4, 10]], e[:, [5, 11]]], np.c_[np.array(o["My"]), np.array(o["Mz"])]) < 1e-3
        vus += 1
    assert vus == 3 and np.abs(z["freq"][:4] / np.array(d["Hz"][:4]) - 1).max() < 1e-3


@pytest.mark.parametrize("systeme", ["contrevente", "portiques"])
def test_batiment_corotationnel_poutres_tenues(systeme, tmp_path):
    """Les six cas d'OpenSees corotationnel, dont trois sans équilibre tant que les poutres peuvent se renverser : tenues, tous ont leur équilibre, et les déplacements du second ordre du logiciel s'y retrouvent jusqu'à 460 mm : le plus grand à 2 % près, chaque composante horizontale à 3,1 % du plus grand.

    L'abaissement des nœuds quand les poteaux s'inclinent (23 mm pour 459 mm de dévers) est un effet de grand déplacement : le second ordre P-Δ ne l'a pas.

    La référence garde les échecs : ce sont eux qui montrent le déversement (rotations propres de 0,9 à 1,4 rad), que le second ordre P-Δ ne voit pas."""
    d = json.loads((R / "tests" / "opensees" / "BATIMENT-corotationnel.json").read_text("utf-8"))["cas"]
    siens = {k.split(" | ")[1]: v for k, v in d.items() if k.startswith(systeme)}
    assert len(siens) == 3 and len([1 for v in d.values() if min(v["libre"]["part"], v["libre, 4"]["part"]) < 1]) >= 3
    m, _ = etages.generer(ModeleStructure(), batiment(systeme))
    etages.preparer(m, P, M)
    f = tmp_path / "b.modele.json.gz"
    f.write_bytes(gzip.compress(json.dumps({"modele": m.model_dump(mode="json")}).encode()))
    z = _outil("ossature_opensees").exporter(f, None)
    for c in (x[:-4] for x in z if x.endswith("_nom") and int(z[f"{x[:-4]}_ordre"]) == 2):
        o = siens[str(z[f"{c}_nom"])]
        assert o["tenu, 1"]["part"] == o["tenu, 4"]["part"] == 1
        u, v = 1e3 * z[f"{c}_u"][:, :3], np.array(o["u_mm"])
        grand = np.abs(v).max()
        assert abs(np.abs(u).max() / grand - 1) < 0.02 and np.abs(u - v)[:, :2].max() < 0.031 * grand and np.abs(u - v)[:, 2].max() < 0.06 * grand, str(z[f"{c}_nom"])


STABILITE = json.loads((R / "tests" / "opensees" / "BATIMENT-stabilite.json").read_text("utf-8"))["cas"]


def test_six_cas_convergence_et_instabilite_separees():
    """Sans aucun blocage ajouté (outils/validation/stabilite_batiments.py). Avec un pas adapté, OpenSees va à 100 % dans les six cas : ses arrêts étaient numériques. Mais dans cinq, la rigidité tangente devient négative bien avant, et les poutres finissent
    renversées de plus de 65° : l'instabilité, elle, est réelle. Atteindre 100 % n'est donc pas tenir."""
    assert len(STABILITE) == 6 and sum(v["pas_fixe"]["part"] < 1 for v in STABILITE.values()) == 5
    for nom, v in STABILITE.items():
        assert v["adaptatif"]["part"] == 1 and v["adaptatif"]["rotation_max_rad"] > 1.1, nom
        assert v["seuil"]["entre"][1] < 0.75, nom
        assert v["rotations"]["part"] == 1 and v["rotations"]["rotation_max_rad"] < 0.15, nom  # rotation propre des poutres bloquée, diagonales laissées telles quelles
    instables = [k for k, v in STABILITE.items() if v["seuil"].get("negatives") or v["negatives"]]
    assert len(instables) == 5 and not any("ELU20," in k for k in instables)


def test_seuil_franchi_detecte_contre_opensees():
    """ELU191 du bâtiment à portiques : la solive se déverse, puis un équilibre stable existe, poutres renversées. Jusqu'à la 0.25.1, ce seuil passait sans un mot. OpenSees le voit entre 56,2 et 56,24 %."""
    from charpente.structure import grands_deplacements as gd
    from charpente.structure.analytique import construire

    v = next(v for k, v in STABILITE.items() if k.startswith("portiques | ELU191,"))
    m, _ = etages.generer(ModeleStructure(), batiment("portiques"))
    etages.preparer(m, P, M)
    a = construire(m, P, M, 4)
    c = next(x for x in m.combinaisons if x.id == "ELU191")
    e = gd.combinaison(a, np.array([c.facteurs.get(x, 0.0) for x in a.cas]), set(), {})
    assert 0.96 * v["seuil"]["entre"][0] < e.stabilite["seuil"] < v["seuil"]["entre"][1]
    assert "SO1-8 à 2,500 m" in e.stabilite["texte"] and "déversement" in e.stabilite["texte"] and "bifurcation" in e.stabilite["texte"]


@pytest.mark.parametrize("systeme, combi, solive", [("contrevente", "ELU265", "SO1-8"), ("portiques", "ELU235", "SO1-8")])
def test_le_logiciel_refuse_au_seuil_et_nomme_la_solive(systeme, combi, solive):
    """Grands déplacements, au maillage d'OpenSees : refus à 4 % au plus sous le seuil où la rigidité tangente d'OpenSees devient négative. Le message nommait des poteaux en 0.25.0 ; il nomme la solive qui se déverse."""
    from charpente.structure import grands_deplacements as gd
    from charpente.structure.analytique import construire

    nom, v = next((k, v) for k, v in STABILITE.items() if k.startswith(f"{systeme} | {combi},"))
    m, _ = etages.generer(ModeleStructure(), batiment(systeme))
    etages.preparer(m, P, M)
    a = construire(m, P, M, 4)
    c = next(x for x in m.combinaisons if x.id == combi)
    f = np.array([c.facteurs.get(x, 0.0) for x in a.cas]) * float(nom.split("charges x ")[1].split(",")[0])
    with pytest.raises(gd.ChargeLimite, match="déversement") as e:
        gd.combinaison(a, f, {b.id for b in m.barres if b.traction_seule}, {})
    assert 0.96 * v["seuil"]["entre"][0] < e.value.part < v["seuil"]["entre"][1]
    assert f"{solive} à 2,500 m" in str(e.value) and "PO-" not in str(e.value)


@pytest.mark.parametrize("nx, ny, nz, tours", [(8, 5, 3, 30), (12, 8, 6, 20)])
def test_grandes_ossatures_a_croix_de_tirants(nx, ny, nz, tours):
    """681 et 2 874 barres sous leur poids. La recherche des tirants détendus changeait une barre par tour, 80 au plus : la première demandait 58 tours, la seconde était refusée alors qu'elle convergeait. L'état rendu est contrôlé barre par barre."""
    from charpente.structure import nonlineaire as nl
    from charpente.structure.analytique import construire

    m, _ = etages.generer(ModeleStructure(), batiment(travees_x=[6.0] * nx, travees_y=[5.0] * ny, hauteurs=[3.5] + [3.2] * (nz - 1), poteau="HEB300", tremies=[], zones=[], q=0, q_toiture=0, sk=0, vb=0))
    etages.poser_aplomb(m, P, M)
    m.combinaisons = [Combinaison(id="ELU1", origine="Essai", facteurs={"G": 1.35, "G_AX": 1.35})]
    a = construire(m, P, M, nl.DIVISIONS)
    s = {b.id for b in m.barres if b.traction_seule}
    f = np.array([1.35 if c in ("G", "G_AX") else 0.0 for c in a.cas])
    e = nl.combinaison(a, f, True, s, depart=nl.premier_ordre(a, {"ELU1": f}, s, depart=True)["ELU1"])
    N = {b: float((e.extremites[t, 6] - e.extremites[t, 0]).mean() / 2) for b, t in a.troncons.items() if b in s}
    grand = max(abs(e.extremites[:, 6]))
    assert e.iterations <= tours and e.equilibre < 1e-9
    assert all(abs(N[b]) < 1e-5 * grand for b in e.inactives) and all(N[b] > -1e-5 * grand for b in s)


def test_analyse_trop_grande_refusee_avant_de_commencer(monkeypatch, tmp_path):
    """Sans place sur le disque ou sans mémoire pour une seule combinaison, le refus vient avant le calcul et dit quoi faire."""
    from types import SimpleNamespace

    from charpente.structure import gros_resultats, resultats

    a = SimpleNamespace(noeuds=np.zeros((17000, 3)), longueur=np.zeros(20500), bloque=np.zeros((17000, 6), bool))
    monkeypatch.setattr(resultats, "memoire_disponible", lambda: 7300.0)
    monkeypatch.setattr(gros_resultats, "place_libre", lambda d: 5e10)
    assert resultats._capacite(a, 480, tmp_path) and not resultats._capacite(a, 20, tmp_path)  # gros : sur le disque ; petit : comme avant
    monkeypatch.setattr(gros_resultats, "place_libre", lambda d: 3e9)
    with pytest.raises(DonneesInvalides, match="occuperaient 2,2 Go sur le disque, et 3,0 Go sont libres"):
        resultats._capacite(a, 480, tmp_path)
    monkeypatch.setattr(gros_resultats, "place_libre", lambda d: 5e10)
    monkeypatch.setattr(resultats, "memoire_disponible", lambda: 900.0)
    with pytest.raises(DonneesInvalides, match="une seule combinaison demande environ 1,3 Go"):
        resultats._capacite(a, 480, tmp_path)
    monkeypatch.setattr(resultats, "memoire_disponible", lambda: None)
    assert resultats._capacite(a, 480, tmp_path)  # mémoire inconnue : on ne refuse pas sans raison



def test_un_plan_par_plancher():
    """La vue en plan superposait tous les planchers. Les planchers identiques partagent un plan ; la trémie des deux premiers niveaux et la toiture ont le leur."""
    pytest.importorskip("OCP")
    from charpente.detail import plans
    from charpente.detail.pieces import modele_detail

    m, _ = etages.generer(ModeleStructure(), batiment(plancher="aucun", systeme="portiques", zones=[]))
    ps = plans.plans_ensemble(modele_detail(m, P), m, plans.Options("A3", "Essai", "E", "", "0", "À vérifier", True))
    titres = [p.titre for p in ps]
    assert titres[:2] == ["Planchers +3,500 ; +6,700", "Plancher +9,900"] and not any("Vue en plan" in t for t in titres) and any("Élévation" in t for t in titres)
    reperes = {t.dxf.text if t.dxftype() == "TEXT" else t.text for t in ps[1].doc.modelspace().query("TEXT MTEXT")}
    assert reperes
