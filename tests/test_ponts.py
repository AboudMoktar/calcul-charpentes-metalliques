"""Ponts roulants : actions contrôlées par la statique et à la main ; positions défavorables comparées à des solutions exactes et à un balayage dix fois plus fin, écrits hors du logiciel."""

import itertools
import json
import math
from pathlib import Path

import numpy as np
import pytest
from test_etages import M, P

from charpente.domaine.erreurs import DonneesInvalides
from charpente.structure import equipements as eq
from charpente.structure import explication, ponts
from charpente.structure.analytique import controler
from charpente.structure.combinaisons import PONT, generer
from charpente.structure.modele import Appui, Barre, CasCharge, ChargePoint, Combinaison, Equipement, ModeleStructure, Point
from charpente.structure.resultats import analyser

PONT10 = {"levage": 100.0, "pont": 60.0, "chariot": 10.0, "approche": 1.0, "galets": 2, "empattement": 2.5, "debord": 0.4, "classe": "HC2", "vitesse": 0.1, "phi1": 1.1, "phi4": 1.0, "phi5": 1.5,
          "moteurs": 2, "mu": 0.2, "guidage": "boudins", "systeme": "IFF", "angle": 10.0}


def halle(travees=3, L=6.0, portee=15.0, continue_=False):
    """Deux files de roulement sur poteaux bas encastrés ; poutres isostatiques ou d'un seul tenant."""
    m = ModeleStructure(type_analyse="espace")
    for f, y in ((1, 0.0), (2, portee)):
        for k in range(travees + 1):
            m.points += [Point(id=f"B{f}{k}", x=k * L, y=y, z=0.0), Point(id=f"H{f}{k}", x=k * L, y=y, z=5.0)]
            m.appuis.append(Appui(point=f"B{f}{k}", bloques=["dx", "dy", "dz", "rx", "ry", "rz"]))
            m.barres.append(Barre(id=f"PO{f}{k}", i=f"B{f}{k}", j=f"H{f}{k}", profil="HEB300", materiau="S235", nature="Poteau"))
        if continue_:
            m.barres.append(Barre(id=f"R{f}", i=f"H{f}0", j=f"H{f}{travees}", profil="HEB300", materiau="S235", nature="Poutre"))
        else:
            m.barres += [Barre(id=f"R{f}{k}", i=f"H{f}{k}", j=f"H{f}{k + 1}", profil="HEB300", materiau="S235", nature="Poutre", relache_i=["My", "Mz"], relache_j=["My", "Mz"]) for k in range(travees)]
    m.cas = [CasCharge(id="G", poids_propre=True)]
    return m


def voies(m):
    return [[b.id for b in m.barres if b.id.startswith(f"R{f}")] for f in (1, 2)]


def avec_pont(m, ident="PR1", **d):
    m.equipements.append(Equipement(id=ident, genre="pont", nom=f"Pont {ident}", donnees={**PONT10, **d}, voies=voies(m), origine="Fiche d'essai"))
    return m


# ------------------------------------------------------------------ actions


def test_reactions_des_galets_a_la_main():
    a = ponts.actions(eq.lire(avec_pont(halle()).equipements[0]), 15.0)
    assert a["Qc"] == pytest.approx([(30 + 10 * 14 / 15) / 2, (30 + 10 / 15) / 2]) and a["Qh"] == pytest.approx([100 * 14 / 15 / 2, 100 / 15 / 2])
    assert a["phi2"] == pytest.approx(1.10 + 0.34 * 0.1)
    assert a["K"] == pytest.approx(0.2 * 2 * (30 + 10 / 15) / 2)
    xi1 = (30 + 110 * 14 / 15) / 170
    assert a["xi1"] == pytest.approx(xi1) and a["ls"] == pytest.approx((xi1 - 0.5) * 15)
    assert a["HL"] == pytest.approx(1.5 * a["K"] / 2)


def test_acceleration_en_equilibre():
    """Les couples aux galets équilibrent le moment de l'effort d'entraînement, appliqué au milieu, autour du centre de gravité."""
    a = ponts.actions(eq.lire(avec_pont(halle()).equipements[0]), 15.0)
    assert (a["HT1"] + a["HT2"]) * 2.5 == pytest.approx(1.5 * a["K"] * a["ls"])
    assert a["HT1"] / a["HT2"] == pytest.approx(a["xi2"] / a["xi1"])


@pytest.mark.parametrize("systeme", ["IFF", "CFF", "IFM", "CFM"])
@pytest.mark.parametrize("x", [[0.0, 2.5], [0.0, 1.0, 3.0, 4.2]])
def test_crabe_en_equilibre(systeme, x):
    """Le guide et le frottement des galets forment un système en équilibre : efforts, et moments autour du guide. C'est ce qui fixe h et les λ des tableaux 2.8 et 2.9."""
    x = np.array(x)
    c = ponts.crabe(systeme, x, 15.0, (0.78, 0.22), 170.0, 0.010)
    assert c["f"] == pytest.approx(0.3 * (1 - math.exp(-2.5)))
    assert c["HS_T"].sum() == pytest.approx(c["S"]) and c["HS_L"].sum() == pytest.approx(0, abs=1e-9)
    assert (c["HS_T"] * x).sum() == pytest.approx(abs(c["HS_L"][0].sum()) * 15.0, abs=1e-9)  # autour du guide : les efforts en long des galets couplés équilibrent les efforts en travers
    # tableaux 2.8 et 2.9, recopiés : ξ1 = 0,78 est la part du rail 2, le plus chargé
    n, xi1, xi2, e, e2 = len(x), 0.78, 0.22, x.sum(), (x**2).sum()
    h = {"CFF": (n * xi1 * xi2 * 225 + e2) / e, "IFF": e2 / e}.get(systeme) or ((n * xi1 * xi2 / 0.78 * 225 if systeme[0] == "C" else 0) + e2) / e
    assert c["h"] == pytest.approx(h)
    if systeme[2] == "F":
        assert c["HS_T"] == pytest.approx(c["f"] * 170 * np.array([xi1 / n * (1 - x / h), xi2 / n * (1 - x / h)])) and c["S"] == pytest.approx(c["f"] * 170 * (1 - e / (n * h)))
    else:
        assert not c["HS_T"][1].any()
        assert ponts.crabe(systeme, x, 15.0, (0.78, 0.22), 170.0, 0.010, 1)["HS_T"][0].any() == False  # noqa: E712


def test_la_file_la_plus_chargee_recoit_le_plus_en_travers():
    """Le rail 1 de la norme est le moins chargé. Une première écriture l'avait pris pour celui du chariot : la poutre la plus chargée recevait alors la plus petite part. Ordre confirmé par la fiche de pont de 10 t publiée par Dlubal (article 001566) : 10,50 kN côté chargé, 3,10 kN de l'autre, et S = 12,80 kN, leur somme avec l'autre essieu."""
    assert 10.50 + 3.10 - 0.60 - 0.20 == pytest.approx(12.80)
    d = eq.lire(avec_pont(halle()).equipements[0])
    a = ponts.actions(d, 15.0)
    for z in ponts.etats(d, 15.0, a):
        lourd = 0 if z.V[0, 0] > z.V[1, 0] else 1
        if z.groupe in (1, 2, 3, 4):
            T = np.abs(z.T).max(axis=1)
            assert T[lourd] == pytest.approx(a["HT2"]) and T[1 - lourd] == pytest.approx(a["HT1"]) and a["HT2"] > a["HT1"]
        elif z.groupe == 5:  # deux essieux, guide au premier : son galet reçoit f fois sa part du poids, l'autre la même force en retour
            libre = 1 if "guidé par la file 1" in z.nom else 0
            part = a["xi1"] if libre == lourd else a["xi2"]
            assert np.abs(z.T[libre]).max() == pytest.approx(a["f"] * part * 170 / 2) and np.abs(z.T[1 - libre]).max() == pytest.approx(a["f"] * part * 170 / 2)


def test_systeme_a_galets_mobiles():
    """IFM : la file mobile ne reçoit aucun effort en travers, quel que soit le côté du chariot."""
    d = eq.lire(avec_pont(halle(), systeme="IFM", file_fixe="2", file_guidee="2", galets=3).equipements[0])
    for z in ponts.etats(d, 15.0):
        if z.groupe == 5:
            assert not z.T[0].any() and z.T[1].any() and abs(z.T.sum()) < 1e-9
    with pytest.raises(DonneesInvalides, match="File aux galets fixes"):
        eq.lire(avec_pont(halle(), systeme="CFM").equipements[0])

def test_chaque_etat_porte_tout_le_pont():
    d = eq.lire(avec_pont(halle(), lache=50.0, prehension="grappin").equipements[0])
    a = ponts.actions(d, 15.0)
    assert a["phi3"] == pytest.approx(1 - 0.5 * 1.5)
    vus = set()
    for z in ponts.etats(d, 15.0, a):
        vus.add(z.groupe)
        attendu = {1: {round(f * 70 + 1.134 * 100, 6) for f in (1.1, 0.9)}, 2: {round(77 + 25, 6)}, 3: {70.0}, 4: {170.0}, 5: {170.0}, 6: {170.0}}[z.groupe]
        assert round(float(z.V.sum()), 6) in attendu
        if z.groupe == 6:
            assert abs(z.T.sum()) == pytest.approx(11.0)
        elif z.groupe == 5:
            assert z.T.sum() == pytest.approx(0, abs=1e-9)  # guide compris
        else:
            assert z.T.sum() == pytest.approx(0, abs=1e-9) and abs(z.L.sum()) == pytest.approx(2 * a["HL"])
    assert vus == {1, 2, 3, 4, 5, 6}


def test_valeurs_du_constructeur_avant_le_calcul():
    d = eq.lire(avec_pont(halle(), K=8.0, phi2=1.25, S=12.0, HS="1;0,5;9;1,5").equipements[0])
    a = ponts.actions(d, 15.0)
    assert (a["K"], a["phi2"], a["S"]) == (8.0, 1.25, 12.0) and a["HS_T"].tolist() == [[1, 0.5], [9, 1.5]]
    with pytest.raises(DonneesInvalides, match="somme vaut S"):
        ponts.actions({**d, "HS": "1;1;1;1"}, 15.0)


def test_rien_n_est_invente():
    m = halle()
    m.equipements = [Equipement(id="PR1", genre="pont", donnees={"levage": 100.0}, voies=voies(m))]
    with pytest.raises(DonneesInvalides) as e:
        eq.generer(m, "PR1", P, M)
    for mot in ("Poids du pont", "Empattement", "φ5", "Classe de levage", "Frottement", "document d'origine"):
        assert mot in str(e.value)
    assert [c.id for c in m.cas] == ["G"] and not m.charges_barres
    assert "crabe" not in str(e.value).lower()  # facultatif : annoncé dans le compte rendu, non exigé


# ------------------------------------------------------------------ positions


def test_moment_et_reaction_d_une_travee_isostatique():
    """Deux galets sur une travée : Mmax = P(L - a/2)²/(2L), et le plus fort effort tranchant avec un galet au droit de l'appui. Exact."""
    m = avec_pont(halle(travees=1, L=8.0), tolerance=0.0)
    r = eq.generer(m, "PR1", P, M)
    Pg = (1.1 * (30 + 10 * 14 / 15) + 1.134 * 100 * 14 / 15) / 2
    env = {k: (a, b) for k, a, b in r["enveloppe"]}
    assert env["My de R10"][1] == pytest.approx(Pg * (8 - 1.25) ** 2 / 16, abs=1e-3)
    assert env["Vz de R10"][1] == pytest.approx(Pg * ((8 - 0.4) + (8 - 2.9)) / 8, abs=1e-3)  # la butée arrête le premier galet à 0,4 m
    assert r["perte"] < 1e-9


@pytest.mark.parametrize("continue_", [False, True])
def test_contre_un_balayage_fin_ecrit_a_part(continue_):
    """Tous les états, avec d'autres places, appliqués comme de vraies charges : aucun effort ne dépasse l'extrême trouvé de plus de 0,5 %."""
    m = avec_pont(halle(travees=2, continue_=continue_))
    r = eq.generer(m, "PR1", P, M)
    env = {k: (a, b) for k, a, b in r["enveloppe"]}
    d = eq.lire(m.equipements[0])
    v = ponts.voie(m, voies(m))
    tous = ponts.etats(d, 15.0)
    x = halle(travees=2, continue_=continue_)
    x.cas = []
    zs = [z for z in tous if "chariot côté file 1" in z.nom and "marche +, couple +" in z.nom or z.groupe in (5, 6)][:14]
    S = np.linspace(0.4, 12 - 0.4 - 2.5, 37)
    for (i, z), (j, s) in itertools.product(enumerate(zs), enumerate(S)):
        c = f"c{i}_{j}"
        x.cas.append(CasCharge(id=c, nature="Exploitation"))
        for f, g in itertools.product((0, 1), (0, 1)):
            x.charges_barres += v.charges(c, f, float(s) + g * 2.5, z.V[f, g], z.T[f, g], z.L[f, g])
    b = analyser(x, P, M)
    for nom, (bas, haut) in env.items():
        if " de R" in nom:
            e, barre = nom.split(" de ")
            barre, tr = (barre.split(", travée ") + [""])[:2]
            if tr:  # barre d'un seul tenant : comparée en entier
                bas, haut = (f(x[k] for n, x in env.items() if n.startswith(f"{e} de {barre}, ")) for k, f in ((0, min), (1, max)))
            V = np.array([b.efforts(c, barre, 3)[e] for c in b.cas[::3]])
            ech = max(abs(bas), abs(haut))
            assert V.max() <= haut + 0.005 * ech + 1e-6 and V.min() >= bas - 0.005 * ech - 1e-6, nom


def test_les_cas_generes_redonnent_les_extremes():
    """Les cas écrits dans le modèle, calculés par l'analyse ordinaire, atteignent les efforts annoncés, à la perte déclarée près."""
    m = avec_pont(halle(travees=3, continue_=True))
    r = eq.generer(m, "PR1", P, M)
    assert 2 <= r["retenus"] <= 100 < 1000 < r["etudies"] and r["perte"] <= 0.03
    x = m.model_copy(deep=True)
    a = analyser(x, P, M)
    env = {k: (p, q) for k, p, q in r["enveloppe"]}
    cas = [c.id for c in m.cas if c.categorie == PONT]
    fort = {e: max(max(abs(p), abs(q)) for k, (p, q) in env.items() if k.startswith(e + " de R")) for e in ("My", "Vz")}
    for nom, (bas, haut) in env.items():
        e, barre = nom.split(" de ")
        if e in fort and barre.startswith("R"):
            barre, tr = barre.split(", travée ")
            ici = lambda z: z[e][(z["x"] >= 6 * int(tr) - 6 + 1e-6) & (z["x"] <= 6 * int(tr) - 1e-6)]  # noqa: B023, E731
            V = np.array([[f(ici(a.efforts(c, barre, 41))) for f in (np.min, np.max)] for c in cas])
            if haut > 0.02 * fort[e]:
                assert V[:, 1].max() >= 0.97 * haut - 1e-6, nom
            if -bas > 0.02 * fort[e]:
                assert V[:, 0].min() <= 0.97 * bas + 1e-6, nom
    for c in cas:  # et chaque cas est un vrai chargement : la somme des réactions est le poids du pont et de ses effets
        assert 69.9 <= a.reactions_noeuds(c)[:, 2].sum() <= 191


def test_deux_ponts_contre_toutes_les_paires():
    """Programmation dynamique contre énumération de toutes les paires permises : même extrême pour chaque grandeur."""
    m = halle(travees=2, continue_=True)
    avec_pont(m, "PR1"), avec_pont(m, "PR2", levage=50.0, empattement=2.0, galets=2)
    v = ponts.voie(m, voies(m))
    lot = []
    for e in m.equipements:
        d = eq.lire(e)
        a = ponts.actions(d, v.portee)
        S = np.linspace(d["debord"], 12 - d["debord"] - a["x"][-1], 9).round(6)
        lot.append(ponts._Pont(e, d, a, a["x"], S, ponts.etats(d, v.portee, a)[::9]))
    st = sorted({round(float(s + g), 6) for p in lot for s in p.S for g in p.x})
    suivi = ponts._influence(m, v, st, P, M)
    for p in lot:
        p.rang = np.array([[suivi.rang[round(float(s + g), 6)] for g in p.x] for s in p.S])
    for nv, nh in ((2, 2), (2, 1), (1, 1)):
        ((haut, _),) = ponts._extremes(lot, suivi.I, nv, nh)
        ef = [np.array([p.effets(suivi.I)(k) for k in range(len(p.etats))]) for p in lot]
        h = [np.array([z.horizontal for z in p.etats]) for p in lot]
        brut = np.maximum(ef[0].max(axis=(0, 1)), ef[1].max(axis=(0, 1)))
        if nv == 2:
            for (i, s), (j, t) in itertools.product(enumerate(lot[0].S), enumerate(lot[1].S)):
                if s + 2.5 + 0.8 <= t + 1e-9:
                    for ha, hb in itertools.product((False, True), repeat=2):
                        if ha + hb <= nh and (h[0] == ha).any() and (h[1] == hb).any():
                            brut = np.maximum(brut, ef[0][h[0] == ha, i].max(axis=0) + ef[1][h[1] == hb, j].max(axis=0))
        assert haut == pytest.approx(brut, rel=1e-9, abs=1e-9), (nv, nh)


def test_deux_ponts_dans_le_modele():
    m = halle(travees=3, continue_=True)
    avec_pont(m, "PR1"), avec_pont(m, "PR2", levage=50.0)
    r = eq.generer(m, "PR2", P, M)
    assert any(" ; " in x["etat"] for x in r["etats"]) and all(not eq.perime(m, e) for e in m.equipements)
    for x in r["etats"]:  # jamais l'un dans l'autre
        g = sorted((c.a, c.source) for c in m.charges_barres if c.cas == x["cas"] and c.direction == "z" and c.barre == "R1")
        s = {k: [a for a, q in g if q == k] for _, k in g}
        if len(s) == 2:
            a, b = (s[f"Équipement {k}"] for k in ("PR1", "PR2"))
            assert min(b) - max(a) >= 0.8 - 1e-6
    eq.supprimer(m, "PR2")
    assert eq.perime(m, m.equipements[0]) and [c.id for c in m.cas] == ["G"]


# ------------------------------------------------------------------ dans le modèle


def test_une_position_a_la_fois_et_expliquee():
    m = avec_pont(halle())
    eq.generer(m, "PR1", P, M)
    m.combinaisons = generer(m)
    siens = {c.id for c in m.cas if c.categorie == PONT}
    assert all(len(siens & set(c.facteurs)) <= 1 for c in m.combinaisons) and {k for c in m.combinaisons for k in c.facteurs} >= siens
    c = next(c for c in m.combinaisons if siens & set(c.facteurs) and c.type == "ELU")
    t = next(t for t in explication.expliquer(m, c) if t.cas in siens)
    assert t.sur and t.coefficient == 1.35 and "un seul à la fois" in t.raison
    assert any("Un" in t.raison and "à la fois" in t.raison for t in explication.absents(m, c) if t.cas in siens)


def test_donnees_changees_analyse_bloquee():
    m = avec_pont(halle())
    bloque = lambda: [c.texte for c in controler(m, P, M) if c.gravite == "bloquant" and "Équipement" in c.texte]  # noqa: E731
    assert "pas encore générées" in bloque()[0]
    eq.generer(m, "PR1", P, M)
    assert not bloque()
    m.equipements[0].donnees["levage"] = 120.0
    assert "ont changé" in bloque()[0]
    eq.generer(m, "PR1", P, M)
    k = next(c for c in m.charges_barres if c.source)
    k.q1 *= 0.5  # charge produite, retouchée à la main
    assert bloque()
    eq.generer(m, "PR1", P, M)
    m.point("H13").x = 18.5
    assert bloque()
    m.point("H13").x = 18.0
    assert not bloque()
    m.renommer("barre", "R10", "RAIL")
    assert m.equipements[0].voies[0][0] == "RAIL"


def test_butees():
    m = avec_pont(halle(), vitesse_tampon=1.0, raideur_tampon=500.0, xi_tampon=0.5)
    eq.generer(m, "PR1", P, M)
    acc = [c for c in m.cas if c.nature == "Accidentelle"]
    assert len(acc) == 2
    H = sum(c.q1 for c in m.charges_barres if c.cas == acc[1].id and c.direction == "x")
    assert H == pytest.approx(1.25 * 0.7 * math.sqrt(170 / 9.81 * 500))


@pytest.mark.parametrize("casse,texte", [(lambda m: m.equipements[0].voies[0].pop(1), "interrompue"), (lambda m: setattr(m.point("H21"), "y", 15.1), "alignement"), (lambda m: m.equipements[0].donnees.update(portee=12.0), "portée"),
                                         (lambda m: m.equipements[0].donnees.update(empattement=30.0), "plus long que sa voie"), (lambda m: m.equipements[0].donnees.update(approche=8.0), "demi-portée")])
def test_voies_et_donnees_refusees(casse, texte):
    m = avec_pont(halle())
    casse(m)
    with pytest.raises(DonneesInvalides, match=texte):
        eq.generer(m, "PR1", P, M)


def test_charge_mobile_sur_poutre_continue_contre_les_trois_moments():
    """Référence écrite à part, sans le solveur : lignes d'influence d'une poutre à deux travées inégales par l'équation des trois moments, balayées au centimètre. Poteaux articulés en tête et rendus indéformables, pour que les appuis soient ceux de la théorie."""
    m = halle(travees=2, continue_=True)
    for f in "12":
        m.point(f"H{f}1").x = m.point(f"B{f}1").x = 5.0
        m.point(f"H{f}2").x = m.point(f"B{f}2").x = 12.0
    for b in m.barres:
        if b.nature == "Poteau":
            b.relache_j, b.profil = ["My"], "HEB320"
    raide = {**P, "HEB320": {k: ({**v, "valeur": v["valeur"] * 1e5} if k == "A" else v) for k, v in P["HEB320"].items()}}
    avec_pont(m, guidage="", systeme="", angle=None, tolerance=0.0)
    from charpente.structure import verification

    vrai = verification.section_du_catalogue
    verification.section_du_catalogue = lambda n, c: vrai(n, P[n])  # l'aire gonflée n'est pas celle du profil : la section reste celle du catalogue
    try:
        r = eq.generer(m, "PR1", raide, M)
    finally:
        verification.section_du_catalogue = vrai
    L1, L2, a, Pg = 5.0, 7.0, 2.5, (1.1 * (30 + 10 * 14 / 15) + 1.134 * 100 * 14 / 15) / 2

    def appui(x):  # moment sur l'appui du milieu sous une force unité en x
        return -(x * (L1**2 - x**2) / L1 if x <= L1 else (y := 12 - x) * (L2**2 - y**2) / L2) / (2 * (L1 + L2))

    def moment(z, x):  # moment en z sous une force unité en x
        mb = appui(x)
        if z <= L1:
            return mb * z / L1 + (min(z, x) * (L1 - max(z, x)) / L1 if x <= L1 else 0)
        y, w = 12 - z, 12 - x
        return mb * y / L2 + (min(y, w) * (L2 - max(y, w)) / L2 if x > L1 else 0)

    S = np.arange(0.4, 12 - 0.4 - a + 1e-9, 0.01)
    mini = min(Pg * (appui(s) + appui(s + a)) for s in S)
    maxi = [max(Pg * (moment(z, s) + moment(z, s + a)) for s in S for z in (s, s + a) if lo <= z <= hi) for lo, hi in ((0, L1), (L1, 12))]
    env = {k: (p, q) for k, p, q in r["enveloppe"]}
    assert env["My de R1, travée 1"][0] == pytest.approx(mini, rel=0.005)
    for k, v in enumerate(maxi, 1):
        assert env[f"My de R1, travée {k}"][1] == pytest.approx(v, rel=0.005)
        assert env[f"My de R1, travée {k}"][1] <= v * 1.001  # jamais plus que le vrai maximum


def test_pont_vent_et_neige_sans_explosion():
    """Plus de mille dispositions : toutes étudiées, les plus sévères gardées, et les mêmes taux qu'avec toutes."""
    from charpente.structure import selection
    from charpente.structure.combinaisons import Reglages
    from charpente.structure.modele import ChargePoint
    from charpente.structure.verification import verifier_modele

    m = avec_pont(halle(travees=2))
    eq.generer(m, "PR1", P, M)
    m.cas += [*(CasCharge(id=f"W{i}", nature="Vent") for i in (1, 2, 3, 4)), CasCharge(id="S", nature="Neige", categorie="Neige, altitude ≤ 1000 m")]
    tetes = [p.id for p in m.points if p.id[0] == "H"]
    m.charges_points += [ChargePoint(cas=f"W{i}", point=p, fx=x, fy=y) for i, (x, y) in enumerate(((3, 0), (-3, 0), (0, 3), (0, -3)), 1) for p in tetes] + [ChargePoint(cas="S", point=p, fz=-20) for p in tetes]
    with pytest.raises(DonneesInvalides, match="Plus de 1500"):
        generer(m)
    t = selection.creer(m, P, M, Reglages())
    assert m.selection["genre"] == "determinantes" and m.selection["etudiees"] > 1000 > 2 * len(m.combinaisons) and "gardées" in t
    x = m.model_copy(deep=True)
    x.combinaisons = generer(x, Reglages(), limite=20000)
    a, b = (verifier_modele(y, analyser(y, P, M), P, M) for y in (m, x))
    for k in b:
        assert a[k].taux == pytest.approx(b[k].taux, rel=1e-9), k


# ------------------------------------------------------------------ références indépendantes


def test_exemple_publie_d_aix_la_chapelle():
    """Sedlacek, Schneider, Schäfer, « Design example for Eurocode 3 – Part 6 », Aachen 2003 : pont de 10 t sur 15 m, poutre de 7 m. Valeurs publiées, arrondies par les auteurs ; ils prennent ls = 4,95 m au lieu de 4,85 m, d'où 2 à 4 % sur HT1 et HT2."""
    m = halle(travees=1, L=7.0)
    m.equipements = [Equipement(id="PR1", genre="pont", voies=voies(m), origine="Exemple publié", donnees={
        "levage": 100.0, "pont": 60.0, "chariot": 10.0, "approche": 0.0, "galets": 2, "empattement": 2.5, "debord": 0.0, "classe": "HC3", "vitesse": 0.1, "phi1": 1.1, "phi4": 1.0, "phi5": 1.5,
        "moteurs": 2, "mu": 0.2, "guidage": "boudins", "systeme": "IFF", "angle": 7.0})]
    d = eq.lire(m.equipements[0])
    a = ponts.actions(d, 15.0)
    publie = {"phi2": 1.20, "K": 6.0, "xi1": 0.82, "xi2": 0.18, "HL": 4.5, "HT3": 11.0, "f": 0.248, "h": 2.50, "S": 21.1, "Qr": 170.0}
    for k, v in publie.items():
        assert a[k] == pytest.approx(v, rel=0.006, abs=0.005), k
    assert a["HT1"] == pytest.approx(3.2, rel=0.04) and a["HT2"] == pytest.approx(14.6, rel=0.02) and a["ls"] == pytest.approx(0.3235 * 15, rel=1e-3)
    assert a["HT1"] * 4.95 / a["ls"] == pytest.approx(3.2, abs=0.06) and a["HT2"] * 4.95 / a["ls"] == pytest.approx(14.6, abs=0.1)  # avec leur bras de levier
    z = {n: next(e for e in ponts.etats(d, 15.0) if e.nom.startswith(f"groupe {n}") and "chariot côté file 1" in e.nom) for n in (1, 3, 4)}
    assert z[1].V[:, 0] == pytest.approx([82.0, 16.5], abs=0.06) and z[4].V[:, 0] == pytest.approx([70.0, 15.0]) and z[3].V[:, 0] == pytest.approx([20.0, 15.0])
    crabe = [e.T for e in ponts.etats(d, 15.0) if e.groupe == 5]
    assert max(np.abs(T).max() for T in crabe) == pytest.approx(17.3, abs=0.06)  # S - HS sur la file guidée, HS sur l'autre
    env = {k: (p, q) for k, p, q in eq.generer(m, "PR1", P, M)["enveloppe"]}
    assert env["My de R10"][1] == pytest.approx(193.7, rel=0.001)
    assert env["Vz de R10"][1] == pytest.approx(134.7, rel=0.001)  # un galet au droit de l'appui : la valeur limite, et non celle d'un galet à 2 cm


TABLEAU_2_2 = {  # colonnes 1 à 6 ; relu dans l'extrait de l'éditeur SIST (standards.iteh.ai) : Qc, Qh, HL et HT, HS, HT3
    1: ("phi1", "phi2", "phi5", None, None), 2: ("phi1", "phi3", "phi5", None, None), 3: ("un", None, "phi5", None, None),
    4: ("phi4", "phi4", "phi5", None, None), 5: ("phi4", "phi4", None, "un", None), 6: ("phi4", "phi4", None, None, "un")}


def test_groupes_du_tableau_2_2():
    """Chaque état du logiciel, comparé colonne par colonne au tableau. Coefficients volontairement tous différents."""
    d = eq.lire(avec_pont(halle(), phi1=1.07, phi2=1.23, phi4=1.11, phi5=1.7, lache=40.0, prehension="grappin").equipements[0])
    a = ponts.actions(d, 15.0) | {"un": 1.0}
    assert a["phi3"] == pytest.approx(1 - 0.4 * 1.5)  # φ3 = 1 - (Δm/m)(1 + β3), β3 = 0,5 pour un grappin
    assert ponts.actions(d | {"prehension": "aimant"}, 15.0)["phi3"] == pytest.approx(1 - 0.4 * 2.0)
    nu = ponts.actions(d | {"phi5": 1.0}, 15.0)
    vus = set()
    for e in ponts.etats(d, 15.0):
        c, h, hlt, hs, ht3 = TABLEAU_2_2[e.groupe]
        cote = 1 if "chariot côté file 2" in e.nom else 0
        ordre = [1, 0] if cote else [0, 1]
        for f in (0, 1):
            k = ordre[f]
            vrais = [x * a["Qc"][k] + (a[h] * a["Qh"][k] if h else 0) for x in ([a["phi1"], 2 - a["phi1"]] if c == "phi1" else [a[c]])]
            assert any(e.V[f] == pytest.approx(v) for v in vrais), e.nom
            if hlt:
                assert np.abs(e.T[f]) == pytest.approx(1.7 * (nu["HT2"] if k == 0 else nu["HT1"])) and np.abs(e.L[f]).sum() == pytest.approx(1.7 * nu["K"] / 2)
        if ht3:
            assert e.T.sum() == pytest.approx(math.copysign(0.1 * 110, e.T.sum())) and not e.L.any()
        if hs:
            assert e.T.sum() == pytest.approx(0, abs=1e-9) and np.abs(e.T).max() > 1
        vus.add(e.groupe)
    assert vus == set(TABLEAU_2_2)


def halle_opensees(tolerance):
    m = halle(travees=3)
    for p in m.points:
        p.z = 8.0 if p.id[0] == "H" else 0.0
    m.cas = [CasCharge(id="G")]
    m.charges_points = [ChargePoint(cas="G", point=p.id, fz=-50.0) for p in m.points if p.id[0] == "H"]
    m.options.second_ordre = True
    return avec_pont(m, debord=0.5, tolerance=tolerance)


@pytest.fixture(scope="module")
def opensees():
    return json.loads((Path(__file__).parent / "opensees" / "PONT.json").read_text("utf-8"))


def test_actions_ecrites_deux_fois(opensees):
    """outils/validation/pont_opensees.py recalcule les groupes de charges sans le logiciel : mêmes états, à l'ordre près."""
    d = eq.lire(halle_opensees(3.0).equipements[0])
    les = lambda s: {tuple(np.round(np.concatenate([np.ravel(x) for x in e]), 3) + 0.0) for e in s}  # noqa: E731
    siens, notres = les([e[1:] for e in opensees["etats"]]), les([(e.V, e.T, e.L) for e in ponts.etats(d, 15.0)])
    assert siens == notres and len(siens) >= 50


@pytest.mark.parametrize("tolerance", [3.0, 0.0])
def test_halle_contre_opensees(opensees, tolerance):
    """Balayage complet par OpenSees, écrit à part. Au premier ordre, les extrêmes annoncés ; au second, ce que donnent les états gardés."""
    m = halle_opensees(tolerance)
    r = eq.generer(m, "PR1", P, M)
    env = {k: (p, q) for k, p, q in r["enveloppe"]}
    pieds = [a.point for a in m.appuis]
    for k in ("Rz", "Mx", "My"):
        for i, p in enumerate(pieds):
            assert env[f"{k} de l'appui {p}"] == pytest.approx((opensees["premier"][f"pied {k}"][0][i], opensees["premier"][f"pied {k}"][1][i]), rel=2e-4, abs=2e-3), (k, p)
    for k, s in (("My", -1), ("Mz", 1)):
        for i, (bas, haut) in enumerate(opensees["premier"][f"rail {k}"]):
            assert env[f"{k} de R{i // 3 + 1}{i % 3}"] == pytest.approx(sorted((s * bas, s * haut)), rel=2e-4, abs=2e-3)
    cas = [c.id for c in m.cas if c.categorie == PONT]
    m.combinaisons = [Combinaison(id="sans", facteurs={"G": 1.35}, origine="essai"), *(Combinaison(id=f"E{c}", facteurs={"G": 1.35, c: 1.35}, origine="essai") for c in cas)]
    a = analyser(m, P, M)
    k = [a.points.index(p) for p in pieds]
    R = np.array([(a.reactions_noeuds(f"E{c}")[k] - a.reactions_noeuds("sans")[k]) / 1.35 for c in cas])
    assert opensees["second"]["pied Mx"][1][1] > 1.3 * opensees["premier"]["pied Mx"][1][1]  # le second ordre compte vraiment ici
    for q, nom in ((2, "Rz"), (3, "Mx"), (4, "My")):
        bas, haut = (np.array(x) for x in opensees["second"][f"pied {nom}"])
        for vu, vrai in ((R[:, :, q].max(axis=0), haut), *([((-R[:, :, q]).max(axis=0), -bas)] if nom != "Rz" else [])):
            assert (vu >= (1 - tolerance / 100 - 0.002) * vrai).all() and (vu <= 1.002 * vrai).all(), (nom, vu / vrai)


def test_au_second_ordre_l_etat_le_plus_comprime_n_est_plus_oublie():
    """Défaut de la 0.25.0 : à effort égal au premier ordre, chariot près ou loin, l'état gardé pouvait être le moins chargé. 20 % du cisaillement d'un poteau manquait au second ordre, côté non sûr."""
    m = halle_opensees(3.0)
    r = eq.generer(m, "PR1", P, M)["second_ordre"]
    assert r["etudie"] and r["sans_cette_etape"] > 0.15 and r["perte"] <= 0.03
    m.options.second_ordre = False
    r = eq.generer(m, "PR1", P, M)["second_ordre"]
    assert not r["etudie"]
    dits = lambda: [c.texte for c in controler(m, P, M) if "choisies au premier ordre" in c.texte]  # noqa: E731
    assert not dits()
    m.options.second_ordre = True  # option changée après coup : dit, sans bloquer
    assert dits() and not [c for c in controler(m, P, M) if c.gravite == "bloquant" and "Équipement" in c.texte]


def test_second_ordre_sans_equilibre_dit():
    m = halle_opensees(3.0)
    for c in m.charges_points:
        c.fz = -3000.0
    r = eq.generer(m, "PR1", P, M)
    assert not r["second_ordre"]["etudie"] and "n'aboutit pas" in r["second_ordre"]["pourquoi"]
    assert any("Positions non jugées" in h for h in r["hypotheses"])
    assert any("n'aboutit pas" in c.texte for c in controler(m, P, M))


@pytest.mark.parametrize("cisaillement,excentre", [(False, False), (True, True)])
def test_lignes_d_influence_contre_des_charges_posees(cisaillement, excentre, monkeypatch):
    """Cinq places par travée suffisent : comparées à des charges réellement posées ailleurs, barre parcourue à l'envers et barres décalées comprises."""
    monkeypatch.setattr(ponts, "NEGLIGE", 0.0)  # toutes les sections, même les moins sollicitées
    m = halle(travees=2, continue_=True)
    m.options.cisaillement, m.options.excentricites = cisaillement, excentre
    if excentre:
        for b in m.barres:
            if b.nature == "Poutre":
                b.decalage_z, b.decalage_y = -200.0, 30.0
    b = m.barre("R2")
    b.i, b.j = b.j, b.i
    v = ponts.voie(m, voies(m))
    S = [0.0, 0.02, 1.37, 3.0, 5.98, 6.0, 6.41, 9.9, 12.0]
    s = ponts._influence(m, v, S, P, M)
    x = m.model_copy(deep=True)
    x.cas = [CasCharge(id=f"c{i}_{f}{k}", nature="Exploitation") for i in range(len(S)) for f in (0, 1) for k in range(3)]
    x.charges_barres = [c for i, z in enumerate(S) for f in (0, 1) for k in range(3) for c in v.charges(f"c{i}_{f}{k}", f, z, *(1.0 if j == k else 0.0 for j in range(3)))]
    a = analyser(x, P, M)
    vus = 0
    for q, nom in enumerate(s.noms):
        e, _, lieu = nom.partition(" de ")
        if lieu.startswith("l'appui"):
            j, c = a.points.index(lieu.split()[-1]), ("Rx", "Ry", "Rz", "Mx", "My", "Mz").index(e)
            vrai = a.reactions[:, j, c].reshape(len(S), 2, 3)
            assert s.I[..., q] == pytest.approx(vrai, abs=1e-6), nom
            vus += 1
    for barre, tr in itertools.product(("R1", "R2"), (1, 2)):
        for e in ("N", "Vy", "Vz", "Mt", "My", "Mz"):
            ici = [q for q, n in enumerate(s.noms) if n == f"{e} de {barre}, travée {tr}"]
            if ici:
                t = [k for k, b in enumerate(a.barres) if b == barre and (a.noeuds[list(a.connexion[k]), 0].mean() < 6) == (tr == (1 if barre == "R1" else 2))]
                V = np.array([a.valeurs(c, e, np.array(t), 2) for c in a.cas]).reshape(len(S), 2, 3, -1)
                assert s.I[..., ici].max(axis=3) == pytest.approx(V.max(axis=3), abs=1e-6) and s.I[..., ici].min(axis=3) == pytest.approx(V.min(axis=3), abs=1e-6), (e, barre, tr)
                vus += 1
    assert vus > 20


@pytest.mark.parametrize("L,empattement,galets,rail,poteau", [(6.1, 2.53, 2, "HEB300", "HEB300"), (6.0, 4.07, 4, "HEB300", "HEB300"), (12.0, 2.5, 2, "HEM1000", "HEA100")])
def test_aucun_troncon_trop_court(L, empattement, galets, rail, poteau):
    """Défaut de la 0.25.0 : des galets à 5 mm l'un de l'autre, ou à 2 cm d'un appui sur une poutre très raide, faisaient perdre au solveur la précision qu'il exige, et l'analyse était refusée."""
    m = halle(travees=3, L=L)
    for b in m.barres:
        b.profil = poteau if b.nature == "Poteau" else rail
    avec_pont(m, empattement=empattement, galets=galets)
    eq.generer(m, "PR1", P, M)
    a = analyser(m, P, M)
    assert a.longueur.min() > 0.0199 and a.qualite["equilibre"] < 2e-7 and a.qualite["residu"] < 5e-7


def test_deux_ponts_tampon_contre_tampon():
    """Référence écrite à part : deux ponts sur une travée isostatique de 12 m, balayés au centimètre, leur écart compris. Le plus grand moment vient des ponts en contact, place que la 0.25.0 n'étudiait pas exactement."""
    m = halle(travees=1, L=12.0)
    avec_pont(m, "PR1"), avec_pont(m, "PR2", levage=50.0)
    env = {k: (p, q) for k, p, q in eq.generer(m, "PR1", P, M)["enveloppe"]}
    Pg = [(1.1 * (30 + 10 * 14 / 15) + 1.134 * q * 14 / 15) / 2 for q in (100, 50)]
    a = np.arange(0.4, 12 - 0.4 - 2.5 - 3.3 + 1e-9, 0.01)
    vrai = 0.0
    for p, q in (Pg, Pg[::-1]):
        for ecart in (0.0, 0.01, 0.3, 1.0, 2.0):
            b = a + 2.5 + 0.8 + ecart
            X, F = np.stack([a, a + 2.5, b, b + 2.5]), np.array([p, p, q, q])
            X = X[:, X[-1] <= 11.6 + 1e-9]
            Ra = (F[:, None] * (12 - X)).sum(axis=0) / 12
            vrai = max(vrai, *((Ra * X[k] - (F[:, None] * np.maximum(X[k] - X, 0)).sum(axis=0)).max() for k in range(4)))
    assert env["My de R10"][1] == pytest.approx(vrai, rel=0.003) and env["My de R10"][1] <= vrai * 1.0005


# ------------------------------------------------------------------ vent, épreuves, torsion des rails (0.26.0)

DEHORS = {"vent_t": 12.0, "vent_l": 20.0, "vent_h": 1.5, "vent_hs_t": 20.0, "vent_hs_l": 30.0, "essai_dyn": 110.0, "phi6": 1.07, "essai_stat": 125.0}


def _solide(z, x, portee):
    """Résultante et moments d'un état, comptés par rapport au niveau du rail, au milieu du pont."""
    V = z.V
    y = np.array([-portee / 2, portee / 2])[:, None]
    return V.sum(), z.T.sum(), z.L.sum(), float((V * y).sum()), float((V * (x - x.mean())).sum())


def test_vent_et_epreuves_par_la_statique():
    """Chaque état avec vent, moins le même sans vent, redonne exactement l'effort du vent et son moment au niveau du rail."""
    d = eq.lire(avec_pont(halle(), **DEHORS).equipements[0])
    a = ponts.actions(d, 15.0)
    E = {z.nom: z for z in ponts.etats(d, 15.0, a)}
    vus = 0
    for nom, z in E.items():
        if ", vent en service " not in nom:
            continue
        sans = E[nom.split(", vent en service ")[0]]
        dif = ponts.Etat(0, "", z.V - sans.V, z.T - sans.T, z.L - sans.L)
        V, T, L, My, Mx = _solide(dif, a["x"], 15.0)
        s = 1 if nom.endswith("+") else -1
        attendu = (0, s * 12, 0, s * 12 * 1.5, 0) if "travers" in nom else (0, 0, s * 20, 0, s * 20 * 1.5)
        assert (V, T, L, My, Mx) == pytest.approx(attendu, abs=1e-9), nom
        assert z.groupe in (1, 2, 3, 4, 5, 8) and "statique" not in nom
        vus += 1
    assert vus == 4 * sum(z.groupe in (1, 2, 3, 4, 5, 8) and "vent" not in k and "statique" not in k for k, z in E.items())
    hors = [z for z in E.values() if z.groupe == 7]
    assert len(hors) == 8 and all(z.V.sum() == pytest.approx(70.0) for z in hors) and {round(abs(float(z.T.sum() + z.L.sum())), 6) for z in hors} == {round(20 * 1.5 / 1.35, 6), round(30 * 1.5 / 1.35, 6)}  # majoré pour retrouver γQ = 1,5 sous le 1,35 des ponts
    stat = [z for z in E.values() if "statique" in z.nom]
    assert len(stat) == 2 and all(z.V.sum() == pytest.approx(195.0) and not z.horizontal for z in stat)
    dyn = [z for k, z in E.items() if "épreuve dynamique" in k and "vent" not in k]
    assert len(dyn) == 8 and all(z.V.sum() == pytest.approx(1.1 * 70 + 1.07 * 110) for z in dyn)


def test_un_galet_qui_se_souleve_arrete_tout():
    """Vent hors service de 45 kN à 8 m sur un pont de 70 kN : 360 kN.m pour un empattement de 2,5 m et 35 kN par essieu. Le pont basculerait."""
    d = eq.lire(avec_pont(halle(), **{**DEHORS, "vent_t": None, "vent_l": None, "vent_hs_l": 45.0, "vent_h": 8.0}).equipements[0])
    with pytest.raises(DonneesInvalides, match="basculerait.*hors service"):
        ponts.etats(d, 15.0)


def test_basculement_avec_les_coefficients_de_l_equilibre():
    """Pont de 70 kN, vent hors service de 45 kN à 1,70 m, empattement de 2,5 m. En valeurs caractéristiques, le galet le moins chargé garde 15,33 - 45·1,7/2,5/2 = 0,03 kN : accepté sans un mot. Sous 0,9 fois le poids et 1,5 fois le vent, il se soulève de 9,15 kN."""
    d = eq.lire(avec_pont(halle(), **{**DEHORS, "vent_t": None, "vent_l": None, "vent_hs_t": None, "vent_hs_l": 45.0, "vent_h": 1.7}).equipements[0])
    with pytest.raises(DonneesInvalides, match="se soulève de 9,15 kN"):
        ponts.etats(d, 15.0)


def test_rail_decale_du_meme_cote_pour_toute_la_file():
    """Sous le couple d'accélération, les deux galets d'une file poussent en sens contraires. L'excentrement suivait chacun d'eux : 2,00 kN.m au bout de la poutre, au lieu de 2,36 quand le rail est décalé d'un seul côté."""
    m = avec_pont(halle(1), hauteur_rail=50.0, excentrement=12.5)
    d, v = eq.lire(m.equipements[0]), ponts.voie(m, m.equipements[0].voies)
    E = [z for z in ponts.etats(d, 15.0) if z.groupe == 1]
    assert {z.cote for z in E} == {1, -1}
    axe = np.cross([0, 0, 1.0], v.t)
    for z in E:
        for f in (0, 1):
            assert z.T[f].max() > 0 > z.T[f].min()
            for V, T in zip(z.V[f], z.T[f], strict=True):
                C = [c for c in v.charges("P", f, 2.0, float(V), float(T), 0.0, (0.2, 0.0125), z.cote) if c.genre == "moment"]
                assert sum(c.q1 * axe["xyz".index(c.direction)] for c in C) == pytest.approx(T * 0.2 + z.cote * V * 0.0125)


@pytest.mark.parametrize("donnees,manque", [({"vent_t": 5.0}, "Hauteur de la résultante"), ({"essai_dyn": 110.0}, "φ6"), ({"hauteur_rail": 50.0}, "Excentrement"), ({"phi3": 0.5, "lache": 50.0, "prehension": "grappin"}, "pas les deux")])
def test_valeurs_manquantes_demandees_et_jamais_proposees(donnees, manque):
    with pytest.raises(DonneesInvalides, match=manque):
        eq.lire(avec_pont(halle(), **donnees).equipements[0])


def test_phi3_du_constructeur():
    a = ponts.actions(eq.lire(avec_pont(halle(), phi3=0.25).equipements[0]), 15.0)
    assert a["phi3"] == 0.25 and a["phi3_origine"] == "constructeur"


@pytest.mark.parametrize("sens", [1, -1])
def test_torsion_d_un_rail_a_la_main(sens):
    """Galet de 50 kN à 2 m d'un appui, 5 kN en travers, rail de 60 mm sur un HEB300, excentrement de 15 mm : couple de 5·(0,15 + 0,06) + 50·0,015 = 1,8 kN.m. Poutre de 6 m tenue en torsion à ses bouts : 1,2 et 0,6 kN.m, à 3 % près parce que les têtes de poteau tournent un peu."""
    m = avec_pont(halle(1), hauteur_rail=60.0, excentrement=15.0)
    v = ponts.voie(m, m.equipements[0].voies)
    d = eq.lire(m.equipements[0])
    m.charges_barres = v.charges("Q", 0, 2.0, 50.0, sens * 5.0, 0.0, ponts._bras(m, v, d, P, 0, 2.0))
    m.cas.append(CasCharge(id="Q", nature="Exploitation", categorie=PONT))
    m.equipements = []
    r = analyser(m, P, M)
    T = r.valeurs("Q", "Mt", np.array(r._t["R10"]), 2)
    assert float(T.max() - T.min()) == pytest.approx(1.8, rel=1e-6)  # le saut du couple au droit du galet
    assert sorted(np.abs([T.max(), T.min()])) == pytest.approx([0.6, 1.2], abs=0.04)
    # même sens que le renversement par l'effort en travers : les deux s'ajoutent
    seul = v.charges("Q", 0, 2.0, 0.0, sens * 5.0, 0.0, (0.21, 0.015))
    signe = lambda cs: next(c.q1 for c in cs if c.genre == "moment")  # noqa: E731
    assert abs(signe(seul)) == pytest.approx(5 * 0.21) and signe(seul) * signe(m.charges_barres) > 0


def test_une_poutre_de_roulement_n_est_jamais_dite_satisfaisante():
    """Jusqu'à la 0.25.1, une poutre de roulement pouvait être « Contrôles satisfaits », la pression des galets, la fatigue et la torsion n'étant citées que dans une réserve."""
    from charpente.structure.verification import verifier_modele

    couple = []
    for donnees, codes in (({}, {"galets", "torsion_rail"}), ({"hauteur_rail": 50.0, "excentrement": 12.5}, {"galets"})):
        m = avec_pont(halle(), **donnees)
        eq.generer(m, "PR1", P, M)
        m.combinaisons = generer(m)
        v = verifier_modele(m, analyser(m, P, M), P, M)
        rails = [x for i, x in v.items() if i.startswith("R")]
        assert rails and all(x.etat != "Contrôles satisfaits" for x in rails)
        assert all({c.code for c in x.controles if c.code in ("galets", "torsion_rail")} == codes for x in rails)
        assert all("galets" not in {c.code for c in x.controles} for i, x in v.items() if i.startswith("PO"))
        couple.append(max(c.taux for x in rails for c in x.controles if c.code == "torsion_gauchissement"))
    assert couple[1] > 1.1 * couple[0]


def test_profil_change_torsion_a_refaire():
    """Le bras de levier du rail dépend de la hauteur du profil."""
    m = avec_pont(halle(), hauteur_rail=50.0, excentrement=12.5)
    eq.generer(m, "PR1", P, M)
    assert not eq.perime(m, m.equipements[0])
    m.barre("R11").profil = "HEB340"
    assert eq.perime(m, m.equipements[0])
    m = avec_pont(halle())
    eq.generer(m, "PR1", P, M)
    m.barre("R11").profil = "HEB340"
    assert not eq.perime(m, m.equipements[0]) and any("profilés" in t for _, t in eq.constats(m))


def test_positions_du_plus_fort_couple():
    """Poutre isostatique de 6 m : plus fort couple à chaque bout d'après un balayage au centimètre de tous les états, écrit ici. Les états retenus l'atteignent à la tolérance près ; sans cette recherche, il en manquait 20 %."""
    m = avec_pont(halle(1), hauteur_rail=50.0, excentrement=12.5)
    eq.generer(m, "PR1", P, M)
    d = eq.lire(m.equipements[0])
    v = ponts.voie(m, m.equipements[0].voies)
    E, h = ponts.etats(d, 15.0), 0.15 + 0.05
    for f in (0, 1):
        S = np.arange(0.4, 6.0 - 0.4 - 2.5 + 1e-9, 0.01)[:, None] + np.array([0.0, 2.5])
        C = np.array([[t * h + math.copysign(q * 0.0125, t if t else 1.0) for t, q in zip(z.T[f], z.V[f], strict=True)] for z in E])
        pire = np.abs(np.einsum("zg,sg->zs", C, 1 - S / 6)).max()
        garde = {}
        for c in m.charges_barres:
            if c.genre == "moment" and c.barre == f"R{f + 1}0":
                garde[c.cas] = garde.get(c.cas, 0.0) + c.q1 * (1 - c.a / 6)
        assert 0.97 * pire - 1e-9 <= max(map(abs, garde.values())) <= pire + 1e-3
