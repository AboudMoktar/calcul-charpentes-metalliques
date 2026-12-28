"""Corrections de la 0.15.0 : un essai au moins par défaut corrigé. « OpenSees » : résultats d'un logiciel indépendant, conservés dans reference_opensees.json ; « à la main » : calcul de l'auteur."""

import json
import math
from pathlib import Path

import numpy as np
import pytest

from charpente.conception import atelier
from charpente.conception.programme import Ouverture, Programme
from charpente.detail import montage
from charpente.detail.nomenclature import tableaux
from charpente.detail.pieces import Corps, Piece, cercle, modele_detail, poly, rectangle
from charpente.normes import ec3_assemblages as ea
from charpente.normes import ec3_barres as ec
from charpente.normes import pied_biaxial as pb
from charpente.sections import bibliotheque as bib
from charpente.structure.verification import acier_du_catalogue, section_du_catalogue

P = {x["cle"]: x["caracteristiques"] for x in bib.lignes()}
F = {x["cle"]: x["famille"] for x in bib.lignes()}
M = {(x.get("cle") or x["designation"].replace(" ", "")): x["caracteristiques"] for x in bib.lignes_aciers()}
K = ec.Coefficients(1.0, 1.0, 1.25, "essai")
S235 = acier_du_catalogue("S235", M["S235"], 10)
sec = lambda n: section_du_catalogue(n, P[n])  # noqa: E731
OPENSEES = json.loads((Path(__file__).parent / "reference_opensees.json").read_text("utf-8"))["calculs"]


def _plat(hp, tp=8.0, z=35.0):
    return ea.PlatAme(hp, 60, tp, 2, 1, 20, 35, 0, z, 25, 25, ea.Boulon(12, "8.8"), 4, S235)


def _un(cs, code):
    return next(c for c in cs if c.code == code)


# ---------------------------------------------------------------- D22 : âme sous un plat, contre OpenSees


@pytest.mark.parametrize("c", [c for c in OPENSEES if len(c["plats"]) == 1], ids=lambda c: c["nom"])
def test_d22_resistance_de_l_ame_sous_les_elements_finis(c):
    """La résistance du logiciel, sans condition sur les bords, reste sous la charge atteinte par OpenSees, bords articulés compris ; sans en être trop loin."""
    x, long, travers, _ = c["plats"][0]
    L = c["L"] or 3.5 * c["b"]
    bout = L / 2 - abs(x) - long / 2
    R = ea.resistance_ame(c["b"], c["t"], 235.0, long, travers, c["n0"], bout if x else None) / 1e3
    assert R <= c["F_kN"], (R, c)
    if c["bords"] == "articule" and c["n0"] <= 0.6 and not x:
        assert R > 0.75 * c["F_kN"]


@pytest.mark.parametrize("c", [c for c in OPENSEES if len(c["plats"]) == 2], ids=lambda c: c["nom"])
def test_d22_deux_plats_proches(c):
    """Deux plats proches : la somme des résistances seules dépasse OpenSees tant que l'espace libre est inférieur à 1,5 largeur de paroi ; le contrôle d'ensemble, non."""
    (x1, long, trav, _), (x2, *_) = c["plats"]
    seuls = 2 * ea.resistance_ame(c["b"], c["t"], 235.0, long, trav, 0.0) / 1e3
    ensemble = ea.resistance_ame(c["b"], c["t"], 235.0, x2 - x1 + long, trav, 0.0) / 1e3
    libre = x2 - x1 - long
    assert ensemble <= c["F_kN"]
    assert (seuls > c["F_kN"]) == (libre < 1.5 * c["b"])


def test_d22_ancienne_regle_non_sure_sous_forte_compression():
    """0.14.0 : min(0,5 ; km) fois les bords encastrés, tout plat étant supposé le long du support. À n = 0,6, OpenSees reste 6 % en dessous pour un plat le long ; pour un plat en travers, l'erreur d'orientation compensait."""
    for nom, long, trav, e in (("longitudinal n=0.6", 120, 8, 1.06), ("transversal n=0.6", 8, 75, 0.95)):
        vrai = next(c for c in OPENSEES if c["nom"] == nom)["F_kN"]
        avant = 0.5 * ea.lignes_de_rupture(146, 5.3, 235, max(long, trav), min(long, trav), None, True) / 1e3
        assert avant / vrai == pytest.approx(e, abs=0.01)
        assert ea.resistance_ame(146, 5.3, 235, long, trav, 0.6) / 1e3 < vrai


def test_d22_controle_de_groupe():
    s = sec("IPE180")
    un = ea.paroi_groupe([(0, 120, 8, 10e3), (150, 120, 8, 10e3)], s, S235, K, 0.0)
    assert un.taux == pytest.approx(20e3 / ea.resistance_ame(146, 5.3, 235, 270, 8, 0.0))
    assert ea.paroi_groupe([(0, 120, 8, 1), (150, 120, 8, 1)], s, S235, K, None).taux is None


# ---------------------------------------------------------------- D31 : orientation du plat


def test_d31_plat_transversal_sur_un_tube():
    """Tableau 7.13 rectifié (AC:2009, p. 13), plat transversal : kn·fy0·t0²·(2 + 2,8·β)/√(1 - 0,9·β), avec kn = 1,3 - 0,4·n/β. À la main. L'ancienne formule, du plat longitudinal, donnait davantage."""
    s, hp = sec("SHS100X100X5H"), 60.0
    f = lambda n, t=True: _un(ea.paroi_plat(_plat(hp, 10.0), s, S235, "ame", K, 0.0, 5e3, n, t), "paroi_normale")  # noqa: E731
    be = hp / 100
    R = 235 * 25 * (2 + 2.8 * be) / math.sqrt(1 - 0.9 * be)
    assert f(0.0).taux == pytest.approx(5e3 / R) and f(0.6).taux == pytest.approx(5e3 / (R * (1.3 - 0.4 * 0.6 / be)))
    assert f(0.0, False).valeurs["N1,Rd"][0] * 1e3 == pytest.approx(235 * 25 * (2 * be + 4 * math.sqrt(1 - 0.1)))
    assert _un(ea.paroi_plat(_plat(40.0, 10.0), s, S235, "ame", K, 0.0, 5e3, 0.0, True), "paroi_normale").etat == "non_traite"  # β < 0,5 : hors du tableau
    faible = _un(ea.paroi_plat(_plat(50.0, 10.0), s, S235, "ame", K, 0.0, 5e3, 0.0, True), "paroi_normale").valeurs["N1,Rd"][0]
    assert faible < _un(ea.paroi_plat(_plat(50.0, 10.0), s, S235, "ame", K, 0.0, 5e3, 0.0, False), "paroi_normale").valeurs["N1,Rd"][0]


def test_d31_moment_de_l_excentrement_sur_un_tube():
    s = sec("SHS100X100X5H")
    sans, avec = (_un(ea.paroi_plat(_plat(75.0), s, S235, "ame", K, V, 5e3, 0.0, False), "paroi_normale") for V in (0.0, 4e3))
    R = sans.valeurs["N1,Rd"][0] * 1e3
    assert avec.taux == pytest.approx(5e3 / R + 4e3 * 35 / (0.5 * R * 75))


def test_d31_orientation_inconnue_le_pire_des_deux():
    s = sec("IPE180")
    r = {t: _un(ea.paroi_plat(_plat(75.0), s, S235, "ame", K, 0.0, 20e3, 0.3, t), "paroi_normale").taux for t in (True, False, None)}
    assert r[None] == max(r[True], r[False]) and r[True] < r[False]


def test_d31_plat_en_travers_d_une_semelle():
    """La semelle seule porte le plat hors de l'âme : longueur tp + 2√2·a + 5·(tf + r) et non hp + 5·(tf + r), et largeur efficace du plat (4.10)."""
    s = sec("IPE180")
    c = ea.paroi_plat(_plat(75.0), s, S235, "aile", K, 0.0, 20e3, 0.0, True)
    assert _un(c, "paroi_normale").valeurs["beff"][0] == pytest.approx(8 + 2 * math.sqrt(2) * 4 + 5 * (8 + 9))
    assert _un(c, "paroi_largeur").valeurs["beff"][0] == pytest.approx(min(75, 5.3 + 18 + 7 * 8))


# ---------------------------------------------------------------- pieds sous deux moments

PIED = ea.PiedPoteau(400, 300, 25, S235, 25, tiges=4, d_tige=24, entraxe=300, pince=50, ecart=150, a=5)


def test_pied_un_seul_moment_retrouve_l_eurocode():
    s = sec("HEA200")
    for N in (-100e3, 0.0, 50e3):
        MR = ea.moment_pied(PIED, s, K, N)[0]
        c = _un(ea.pied_poteau(PIED, s, S235, K, -N, MR, 0.0, 2e3), "moment_biaxial")
        assert c.taux == pytest.approx(1.0, abs=0.01), N


def test_pied_domaine_convexe_et_borne():
    """Domaine des moments tenus : convexe, donc la somme linéaire des deux taux en est une borne inférieure ; et jamais plus que chaque moment seul."""
    s = sec("HEA200")
    f = lambda My, Mz: _un(ea.pied_poteau(PIED, s, S235, K, -50e3, My, 0.0, Mz), "moment_biaxial").taux  # noqa: E731
    y, z = 1 / f(1e6, 1.1e3) * 1e6, 1 / f(0.0, 1e6) * 1e6
    for a in (0.25, 0.5, 0.75):
        t = f(a * y, (1 - a) * z)
        assert max(a, 1 - a) - 1e-3 <= t <= 1.001


def test_pied_repartition_elastique_en_equilibre():
    dims = (190.0, 200.0, 10.0, 6.5, 60.0, 400.0, 300.0)
    Q = pb.positions(4, 300, 150)
    T = pb.tractions_elastiques(dims, Q, 50e3, 40e6, 10e6, 353, 240, 31000, 300)
    assert T.max() > T.sum() / 4 and T.argmax() in (0, 1)  # la file opposée au moment, du côté du second moment
    seul = pb.tractions_elastiques(dims, Q, 50e3, 40e6, 0.0, 353, 240, 31000, 300)
    assert seul[0] == pytest.approx(seul[1], rel=1e-6) and seul[0] == pytest.approx(ea.traction_avant_redistribution(PIED, sec("HEA200"), 50e3, 40e6) / 2, rel=0.02)


def test_pied_rien_n_est_passe_sous_silence():
    """Mz et Mt donnent chacun leur contrôle, renforcent les tiges et l'ancrage ; un tube reste non vérifié."""
    from charpente.normes import ancrages_beton as ab

    s = sec("HEA200")
    p = ea.PiedPoteau(400, 300, 25, S235, 25, tiges=4, d_tige=24, entraxe=300, pince=50, ecart=150, a=5, beton=ab.Beton(25, 400, 52, 24, 550, 525, 800, True, True, 1.5))
    f = lambda Mz, Mt: {c.code: c for c in ea.pied_poteau(p, s, S235, K, -50e3, 30e6, 20e3, Mz, Mt)}  # noqa: E731
    a, b, c = f(0.0, 0.0), f(15e6, 0.0), f(15e6, 1e6)
    assert "moment_biaxial" not in a and "torsion" in c
    for code in ("ancrage_cone", "soudure"):
        assert b[code].taux > a[code].taux
    assert b["tige_traction"].taux >= a["tige_traction"].taux
    assert c["ancrage_acier_V"].taux > b["ancrage_acier_V"].taux
    assert _un(ea.pied_poteau(PIED, sec("SHS100X100X5H"), S235, K, -50e3, 0.0, 0.0, 1e6), "moment_biaxial").etat == "non_traite"
    codes = {e.codes[0] for e in ea.EXIGENCES["pied"] if e.si and e.si(N=0.0, V=0.0, M=0.0, tiges=0, Mz=1e6, Mt=1e6)}
    assert {"moment_biaxial", "torsion"} <= codes  # contrôles obligatoires : absents, le pied serait incomplet


# ---------------------------------------------------------------- géométrie


def _tube(L=1000.0):
    from charpente.sections.geometrie import contour_exact

    s = sec("SHS60X60X4H")
    return Piece("T", "Profilé", [Corps(contour_exact("RHS", s.d)[0] if isinstance(contour_exact("RHS", s.d), tuple) else contour_exact("RHS", s.d), (0, 0, 0), (L, 0, 0))], np.zeros(3), np.eye(3), "S235", "SHS", dimensions=dict(s.d), forme="RHS")


def test_moitie_de_tube():
    from charpente.detail.pieces import _moitie

    p = _tube()
    A = p.volume / 1000
    for k in (0, 1):
        for signe in (1, -1):
            b = _moitie(p.corps[0].boucles, k, signe)
            q = Piece("M", "Profilé", [Corps(b, (0, 0, 0), (1, 0, 0))], np.zeros(3), np.eye(3))
            assert len(b) == 1 and q.volume == pytest.approx(A / 2, rel=2e-3)
            pts = np.vstack(q.corps[0].points())
            assert (signe * pts[:, k] >= -1e-6).all()


@pytest.fixture(scope="module")
def hall():
    """Petit hall avec une porte en long pan : jambages, linteau et lisse haute."""
    p = Programme(longueur=10, nefs=[8], portiques=3, hauteur=4, vb=24, sk=0.6, origine_site="essai", origine_charges="essai", ouvertures=[Ouverture(face="gauche", axe=2.5, largeur=2.4, hauteur=2.6)])
    c = atelier.concevoir(p, P, M, F)
    return c, modele_detail(c.modele, P)


@pytest.fixture(scope="module")
def ferme():
    """Une ferme de hall : montant de faîtage entre deux membrures."""
    p = Programme(longueur=15, nefs=[12], portiques=4, hauteur=5, ossature="treillis", vb=22, sk=0.4, origine_site="essai", origine_charges="essai")
    c = atelier.concevoir(p, P, M, F)
    return c, modele_detail(c.modele, P)


def test_coupe_en_v_du_montant_de_faitage(ferme):
    from charpente.detail import dstv
    from charpente.detail.solides import interferences

    _, d = ferme
    v = [p for p in d.pieces if len(p.corps) == 2 and p.genre == "Profilé"]
    assert v and all(p.nature == "Montant" for p in v)
    assert not [x for x in interferences(d) if {x.a, x.b} & {p.id for p in v}]
    r = dstv.lire(dstv.ecrire(v[0]))
    pointes = [len(c) for f, c in r.contours if f in "vh"] + [len(c) for f, c in r.contours if f in "ou"]
    assert sorted(set(pointes)) == [5, 6]  # deux faces en pointe, deux rectangles
    s = [p for p in d.pieces if p.genre == "Soudure" and p.barre == v[0].id and p.assemblage]
    assert len(s) >= 6 + 4  # chaque côté en travers est soudé en deux moitiés


def test_lisse_haute_de_long_pan(hall):
    """Le haut du bardage est porté par une lisse posée comme les autres sur la semelle extérieure, et non par la sablière, dans l'axe des poteaux."""
    c, d = hall
    m = c.modele
    X = {q.id: q for q in m.points}
    hautes = [b for b in m.barres if b.groupe == "Lisses" and abs(X[b.i].x) < 1e-6 and abs(X[b.j].x) < 1e-6 and abs(X[b.i].z - 3.8) < 1e-6]
    assert len(hautes) == 2 and all(b.decalage_z for b in hautes)
    from charpente.conception import batiment

    for f in batiment.generer(c.programme).facades:
        assert {next(b.groupe for b in batiment.generer(c.programme).modele.barres if b.id == i) for _, _, i in f.niveaux} <= {"Lisses", "Jambages et linteaux"}


def test_pied_du_jambage_a_sa_vraie_place(hall):
    """Articulation au pied de la barre décalée : moment nul au pied du jambage, et l'appui, dans l'axe des poteaux, reçoit N·e."""
    c, d = hall
    m, r = c.modele, c.resultat
    j = next(b for b in m.barres if b.nature == "Jambage" or b.groupe == "Jambages et linteaux" and abs(m.point(b.i).z) < 1e-6)
    assert j.decalage_z and next(a for a in m.appuis if a.point == j.i).bloques == ["dx", "dy", "dz", "rx", "ry", "rz"]
    from charpente.structure.assemblages import efforts_du_bout

    a = next(a for a in m.assemblages if a.barre == j.id and a.type == "pied")
    for src in r.sources("ELU")[:10]:
        e = efforts_du_bout(r, a, src)
        assert abs(e["My"]) < 1.0 and abs(e["Mz"]) < 1.0
    pl = next(p for p in d.pieces if p.assemblage == a.id and p.genre == "Platine")
    axe = np.array(m.point(j.i).xyz) * 1000
    assert abs(abs((pl.origine - axe)[0]) - j.decalage_z) < 1.0


def test_file_de_boulons_sur_l_axe_du_modele(hall):
    c, d = hall
    m = c.modele
    vus = 0
    for b in (b for b in m.barres if b.groupe == "Contreventements"):
        A, B_ = (np.array(m.point(q).xyz) * 1000 for q in (b.i, b.j))
        u = (B_ - A) / np.linalg.norm(B_ - A)
        z = next(p for p in d.pieces if p.id == b.id).R
        for q in (p for p in d.pieces if p.genre == "Boulon" and p.assemblage in {a.id for a in m.assemblages if a.barre == b.id}):
            v = q.origine - A
            v = v - (v @ u) * u
            assert abs(v @ z[2]) < 0.6
            vus += 1
    assert vus > 50


# ---------------------------------------------------------------- bracons


def test_bracons_complets(hall):
    """Chaque bracon a deux pattes soudées et deux boulons, comptés dans la nomenclature et sans interférence ; ils manquaient jusqu'à la 0.14.0."""
    from charpente.detail.solides import interferences

    c, d = hall
    n = len(c.modele.bracons)
    ids = {b.id for b in c.modele.bracons}
    assert n and sum(p.genre == "Patte" for p in d.pieces) == 2 * n
    assert sum(p.genre == "Boulon" and p.assemblage in ids for p in d.pieces) == 2 * n
    assert all(len(p.percages) == 2 for p in d.pieces if p.id in ids)
    assert any(x[2] == "Patte" for x in tableaux(d)["Plats"][1])
    assert not interferences(d)


def test_bracon_cordons_a_la_main():
    """Deux cordons de 80 mm, gorge 4, effort de 10 kN le long du cordon à 50 mm : cisaillement 15,6 MPa, flexion 10·50/(2·4·80²/6) = 58,6 MPa."""
    from charpente.structure.bracons import contrainte_cordons

    t = contrainte_cordons([((0, 0), (80, 0))], 4.0, (40, -50), (10e3, 0.0))
    assert t == pytest.approx(math.hypot(10e3 / 640, 500e3 / (2 * 4 * 80**2 / 6)), rel=1e-6)


def test_bracon_ame_de_la_panne_verifiee(hall):
    c, _ = hall
    codes = {x.code for r in c.verification.values() for x in r.controles}
    assert {"bracon_panne_ame", "bracon_patte", "bracon_soudure"} <= codes


# ---------------------------------------------------------------- jeux de montage


def _boulonne(voisin):
    """Un boulon M16 au travers de deux tôles de 10, et une pièce voisine."""
    t1 = Piece("A", "Plat", [Corps([rectangle(-60, 60, -60, 60), cercle(0, 0, 18, True)], (0, 0, 0), (20, 0, 0))], np.zeros(3), np.eye(3), dimensions={"t": 20.0}, assemblage="1", barre="Z")
    hexa = poly([(24 / math.sqrt(3) * math.cos(math.radians(60 * i)), 24 / math.sqrt(3) * math.sin(math.radians(60 * i))) for i in range(6)])
    b = Piece("B", "Boulon", [Corps([cercle(0, 0, 16)], (0, 0, 0), (45, 0, 0)), Corps([hexa], (-10.4, 0, 0), (0, 0, 0)), Corps([hexa], (20, 0, 0), (33.6, 0, 0))], np.zeros(3), np.eye(3), dimensions={"d": 16, "L": 45}, assemblage="1")
    from charpente.detail.pieces import ModeleDetail

    return ModeleDetail([t1, b, *voisin], [], None)


def _bloc(nom, x0, x1, y0, y1, z=200):
    return Piece(nom, "Plat", [Corps([rectangle(y0, y1, -z, z)], (x0, 0, 0), (x1, 0, 0))], np.zeros(3), np.eye(3), dimensions={"t": x1 - x0})


def test_montage_boulon_degage():
    assert montage.boulons(_boulonne([])) == []


def test_montage_defauts_reconnus():
    genres = lambda v: {(c.genre, c.voisine) for c in montage.boulons(_boulonne(v))}  # noqa: E731
    assert ("rondelle", "C") in genres([_bloc("C", 20, 24, 14.5, 40)])  # un cordon ou un congé sous la rondelle
    assert genres([_bloc("C", 20, 60, 16.5, 40)]) == set()  # l'écrou est gêné, mais la tête reste accessible à la douille
    assert {g for g, _ in genres([_bloc("C", 20, 60, 16.5, 40), _bloc("D", -60, 0, 16.5, 40)])} == {"clé"}
    assert "mise en place" in {g for g, _ in genres([_bloc("C", 50, 60, -50, 50), _bloc("D", -40, -30, -50, 50)])}


def test_montage_pieces_proches():
    a, b, c = _bloc("A", 0, 10, 0, 50), _bloc("B", 13, 20, 0, 50), _bloc("C", 30, 40, 0, 50)
    from charpente.detail.pieces import ModeleDetail

    r = montage.pieces_proches(ModeleDetail([a, b, c], [], None))
    assert [(x.piece, x.voisine) for x in r] == [("A", "B")] and r[0].valeur == pytest.approx(3.0)


def test_montage_du_hall(hall):
    c, d = hall
    assert montage.controler(d) == []


# ---------------------------------------------------------------- fabrication


def test_trous_en_face_et_rien_de_refuse(hall):
    """Chaque boulon traverse un trou dans chaque pièce qu'il serre, et chaque repère a son fichier NC1."""
    from charpente.detail import dstv

    c, d = hall
    trous = []
    for p in d.pieces:
        for h in p.percages:
            trous.append(p.monde(np.array(h.centre)))
        if p.genre in ("Platine", "Plat", "Gousset", "Patte"):
            trous += [p.monde((0, (q := np.array([s[1] for s in b]).mean(0))[0], q[1])) for b in p.corps[0].boucles[1:]]
    trous = np.array(trous)
    for b in (p for p in d.pieces if p.genre == "Boulon"):
        v = trous - b.origine
        s = v @ b.R[0]
        loin = np.linalg.norm(v - np.outer(s, b.R[0]), axis=1)
        assert ((loin < 0.6) & (s > -1) & (s < b.corps[2].debut[0] + 1)).sum() >= 2, b.id
    assert not [f for f in dstv.fichiers(d) if f.refus]


def test_ecrou_a_ses_vraies_dimensions(hall):
    """D33. ISO 4032 : M16, 24 mm sur plats, 27,7 mm sur angles. Le logiciel prenait 24 mm pour le surangle : têtes dessinées à 20,8 mm sur plats, place de l'écrou comptée trop large."""
    assert ea.surangle(16) == pytest.approx(27.71, abs=0.01)
    _, d = hall
    b = next(p for p in d.pieces if p.genre == "Boulon")
    q = b.corps[1].points()[0]
    assert np.linalg.norm(q, axis=1).max() * 2 == pytest.approx(ea.surangle(int(b.dimensions["d"])))


# ---------------------------------------------------------------- D23 : platine sous deux moments


def test_d23_platine_epaisse_sans_redistribution():
    """6.4.2(2) : au-delà de 0,36·d·√(fub/fy), les boulons rompent avant que la platine plastifie. La rangée la plus faible vaut alors pour toutes, et la résistance à Mz baisse à platine plus épaisse."""
    s = sec("IPE240")
    f = lambda tp: _un(ea.verifier_encastrement(ea.PlatineEncastrement(124, 370, tp, 65, [40, 99.8, 270.2, 330], 70, ea.Boulon(16, "8.8"), 5, 4, S235), s, S235, None, K, 1e6, 0.0, 0.0, (0.0, 0.0, 1e6)), "moment_biaxial")  # noqa: E731
    mince = 0.36 * 16 * math.sqrt(800 / S235.fy)
    assert f(10.0).valeurs["épaisseur ductile"][0] == pytest.approx(mince) and "admise" in f(10.0).motif and "plus faible" in f(12.0).motif
    p = ea.PlatineEncastrement(124, 370, 12.0, 65, [40, 99.8, 270.2, 330], 70, ea.Boulon(16, "8.8"), 5, 4, S235)
    r, b = ea.encastrement(p, s, S235, None, K).FRd, ea.encastrement(ea.retourner(p, s, -1.0), s, S235, None, K).FRd
    bras = 70 / 2 + 120 / 4  # 0.16.0 : de la file tendue au centre de la demi-semelle comprimée, 65 mm au lieu des 70 mm de l'entraxe (plus sévère, voir D23 au registre)
    attendu = min(min(len(r), len(b)) * min(*r, *b) / 2 * bras, s.c.Welz * 235) / 1e6
    assert f(12.0).valeurs["Mz,Rd"][0] == pytest.approx(attendu)
    assert attendu < min(sum(r), sum(b)) / 2 * 70 / 1e6


# ---------------------------------------------------------------- plans d'atelier


def test_plan_d_ensemble_place_chaque_plat(hall):
    """Une panne percée à ses bouts porte deux pattes : leur position le long de la barre est cotée. Jusqu'à la 0.14.0, la chaîne des plats disparaissait dès que l'âme était percée, et rien ne situait les goussets."""
    from charpente.detail.nomenclature import ensembles
    from charpente.detail.plans import Options, plan_ensemble_soude

    _, d = hall
    for prefixe, genre in (("EN", "Patte"), ("EP", "Gousset")):
        e = next(e for e in ensembles(d) if e.repere.startswith(prefixe) and any(q.genre == genre for q in e.portees))
        p = plan_ensemble_soude(e, d, Options(), "1")
        lus = [float(t.dxf.text.replace(",", ".")) if t.dxf.text not in ("", "<>") else t.get_measurement() for t in p.doc.modelspace().query("DIMENSION")]
        q = next(q for q in e.portees if q.genre == genre)
        if genre == "Patte":
            x = [float(e.principale.local(z.monde((0, *np.mean([s[1] for s in z.corps[0].boucles[0]], axis=0))))[0]) for z in e.portees if z.genre == genre]
        else:
            s = next(z for z in d.pieces if z.genre == "Soudure" and z.assemblage == q.assemblage)
            assert any(v == pytest.approx(s.dimensions["L"], abs=0.1) for v in lus)
            continue
        attendus = np.diff([e.principale.corps[0].debut[0], *sorted(x), e.principale.corps[0].fin[0]])
        for a in attendus:
            assert any(v == pytest.approx(a, abs=0.2) for v in lus), (a, lus)


def test_trou_dessine_en_entier(hall):
    """Le trou d'une patte vue de face : ses deux demi-cercles, dont un seul restait au dessin."""
    from charpente.detail import solides as so

    _, d = hall
    q = next(p for p in d.pieces if p.genre == "Patte")
    t = [x for x in so.projeter(so.dans_le_modele(q), q.R[1], q.R[2], caches=False) if x.genre != "ligne"]
    pts = np.array([v for x in t for v in x.points]) if t[0].genre == "poly" else None
    if pts is not None:
        assert np.ptp(pts[:, 0]) == pytest.approx(np.ptp(pts[:, 1]), abs=0.2) and len(t) == 2
    else:
        assert t[0].angles == (0.0, 360.0) or len(t) == 2


# ---------------------------------------------------------------- D40 : combinaisons gardées pour les assemblages

def test_l_effort_net_au_noeud_garde_sa_combinaison(monkeypatch):
    """Deux pannes de part et d'autre d'un support. Le plus grand effort de chacune s'équilibre avec l'autre ; la paroi est tirée par la combinaison où une seule tire, un peu moins fort."""
    from charpente.structure import selection as sel
    from charpente.structure.modele import Barre, ModeleStructure, Point

    m = ModeleStructure(points=[Point(id=i, x=x) for i, x in (("A", 0), ("B", 5), ("C", 10))],
                        barres=[Barre(id="G", i="A", j="B", profil="IPE200", materiau="S235"), Barre(id="D", i="B", j="C", profil="IPE200", materiau="S235")])
    #      moment fort et effort équilibré ; effort net ; effort net plus faible
    N = {"C1": (30e3, 30e3), "C2": (25e3, 5e3), "C3": (10e3, 0.0)}
    V = {"C1": 20e3, "C2": 10e3, "C3": 5e3}
    e = np.zeros((3, 2, 12))
    for k, c in enumerate(N):
        for t in (0, 1):
            e[k, t, 0], e[k, t, 6] = -N[c][t], N[c][t]
            e[k, t, 2], e[k, t, 8] = -V[c], V[c]
    monkeypatch.setattr(sel, "_extremites", lambda r, s: (e[[list(N).index(x) for x in s]], None))

    class R:
        _t, barres, points, connexion = {"G": [0], "D": [1]}, ["G", "D"], ["A", "B", "C"], [(0, 1), (1, 2)]

    E = sel.Etude(m, {"G": sec("IPE200"), "D": sec("IPE200")}, {"G": 235.0, "D": 235.0}, {})
    E._bouts(R, ["C1", "C2"])
    E._bouts(R, ["C3"])  # par lots : ce qui a été gardé le reste
    assert set(E.bouts["G", "j"][0]) == {"C1", "C2"}  # C1 couvre C2 barre par barre, mais l'effort net de C2 est de 20 kN contre 0
    assert set(E.bouts["G", "i"][0]) == {"C1"}  # bout sans voisin : rien de plus à garder


def test_regenerer_un_batiment_inchange_ne_change_pas_ses_efforts(hall):
    """D43. Refaire les combinaisons, quand des fondations s'ajoutent par exemple, repartait d'efforts de stabilisation nuls et s'arrêtait sur d'autres valeurs admises : deux attaches d'EXEMPLE-3 passaient de 0,995 à 1,008."""
    from charpente.structure import selection as sel

    m = hall[0].modele.model_copy(deep=True)
    avant = {(c.cas, c.point): (c.fx, c.fy, c.fz) for c in m.charges_points}
    assert any(c == "STAB" for c, _ in avant)
    sel.regenerer(m, P, M)
    assert {(c.cas, c.point): (c.fx, c.fy, c.fz) for c in m.charges_points} == avant
    assert {c.id for c in m.combinaisons} == {c.id for c in hall[0].modele.combinaisons}
    ancien = m.model_copy(deep=True)  # projet d'avant la 0.15.0 : efforts non conservés, retrouvés par l'analyse
    for k in ("poses", "fleche"):
        ancien.selection["aplomb"]["stabilisation"].pop(k)
    sel.regenerer(ancien, P, M)
    assert ancien.selection["aplomb"]["stabilisation"]["poses"] and any(c.cas == "STAB" for c in ancien.charges_points)


def test_aucun_texte_de_cote_n_en_recouvre_un_autre(hall, ferme):
    """D41. Sur les plans de la 0.14.0, 19 couples de cotes se recouvraient dans EXEMPLE-1 et 80 dans EXEMPLE-3 : illisibles à l'atelier."""
    import itertools

    from charpente.detail import plans

    for c, d in (hall, ferme):
        for p in plans.dossier(d, c.modele, plans.Options()):
            n, b = p.echelle, []
            for t in (t for e in p.doc.modelspace().query("DIMENSION") for t in e.virtual_entities() if t.dxftype() == "MTEXT"):
                w, h = (1.6 * len(t.plain_text()) - 0.6) * n, 2.3 * n
                a = t.dxf.text_direction.angle_deg if t.dxf.hasattr("text_direction") else t.dxf.get("rotation", 0.0)
                w, h = (h, w) if abs(a % 180 - 90) < 1 else (w, h)
                b.append((t.dxf.insert.x - w / 2, t.dxf.insert.y - h / 2, t.dxf.insert.x + w / 2, t.dxf.insert.y + h / 2, t.plain_text()))
            assert not [(x[4], y[4]) for x, y in itertools.combinations(b, 2) if min(x[2], y[2]) - max(x[0], y[0]) > 0.2 * n and min(x[3], y[3]) - max(x[1], y[1]) > 0.2 * n], p.numero


# ---------------------------------------------------------------- D44 : panne au droit d'un joint de son support


def test_panne_au_faitage_sur_la_platine_prolongee(hall):
    """D44. Les platines du joint ferment l'âme de l'arbalétrier : le plat de la panne est taillé dans l'une d'elles, sans soudure en l'air, et percé en face de la panne."""
    c, d = hall
    X = [a for a in c.modele.assemblages if a.cotes.get("bord")]
    assert len(X) >= 6
    for a in X:
        p = next(q for q in d.pieces if a.id in q.aussi)
        joint = next(q for q in c.modele.assemblages if q.id == p.assemblage)
        assert joint.type == "continuite" and p.genre == "Platine" and p.dimensions["t"] == a.cotes["tp"] == joint.cotes["tp"]
        assert not [q for q in d.pieces if q.assemblage == a.id and q.genre in ("Plat", "Soudure")]
        v = c.attaches.verification[a.id]
        # 0.17.2 : méthode hors norme, donc « Partiel » ; tous les autres contrôles restent satisfaits, et les taux passent
        assert v.etat == "Partiel" and v.taux <= 1 and {z.code for z in v.controles if z.etat == "partiel"} == {"soudure", "paroi_support"} and all(z.etat in ("partiel", "satisfait", "non_applicable") for z in v.controles)
        assert _un(v.controles, "soudure").valeurs["joint"][0] > 0 and "paroi_normale" not in {z.code for z in v.controles}


def test_plat_rapporte_au_bord_d_une_platine_n_est_pas_satisfait(hall):
    """Disposition des projets passés : un plat plus épais que la platine, posé contre son bord. Rien ne justifie sa liaison : « Incomplet »."""
    from charpente.structure.assemblages import verifier_assemblages
    from charpente.structure.resultats import analyser

    m = hall[0].modele.model_copy(deep=True)
    m.assemblages = [a for a in m.assemblages if a.cotes.get("bord") or a.type == "continuite"]
    a = next(a for a in m.assemblages if a.cotes.get("bord"))
    a.cotes["tp"] += 5
    v = verifier_assemblages(m, analyser(m, P, M), P, M)[a.id]
    assert v.etat == "Incomplet" and _un(v.controles, "liaison_platine").taux is None


def test_cordons_de_la_platine_a_la_main():
    """Groupe de cordons d'un IPE 270 : gorge totale et torsion refaites avec les seules intégrales de lignes ; le taux du joint s'ajoute."""
    s = sec("IPE270")
    f = lambda **k: _un(ea.cordons_de_la_platine(s, S235, 5.0, 4.0, K, **{"V": 10e3, "N": 0.0, "bras": 100.0, "dans_la_hauteur": False, "joint": 0.0, "tp": 10.0, **k}), "soudure")  # noqa: E731
    h, b, tf, tw, r = 270.0, 135.0, 10.2, 6.6, 15.0
    y0, hw = tw / 2 + r, h / 2 - tf - r
    A = 2 * 5 * b + 4 * 5 * (b / 2 - y0) + 2 * 4 * 2 * hw
    J = 2 * 5 * (b * (h / 2) ** 2 + b**3 / 12) + 4 * 5 * ((b / 2 - y0) * (h / 2 - tf) ** 2 + ((b / 2) ** 3 - y0**3) / 3) + 2 * 4 * (2 * hw * (tw / 2) ** 2 + 2 * hw**3 / 3)
    w = 10e3 * 100 / J
    attendu = math.hypot(w * h / 2, 10e3 / A + w * b / 2)
    assert f().valeurs["τ"][0] == pytest.approx(attendu, rel=1e-6)
    assert f(joint=0.3).taux == pytest.approx(f().taux + 0.3) and f(N=20e3).taux > f().taux


def test_plat_a_deux_files_centre_sur_z():
    """D46. z va du support au centre des boulons, dans le calcul ; la maquette plaçait la première file à z, soit un demi-pas trop loin."""
    from charpente.structure.modele import Assemblage, Barre, ModeleStructure, Point

    c = {"hp": 110.0, "bp": 170.0, "tp": 10.0, "n1": 2, "n2": 2, "e1": 35.0, "p1": 40.0, "p2": 50.0, "z": 100.0, "e2": 40.0, "e2b": 35.0, "a": 6.0}
    m = ModeleStructure(points=[Point(id="A", x=0), Point(id="B", x=0, z=4), Point(id="C", x=0, z=2), Point(id="D", x=0, y=4, z=2)],
                        barres=[Barre(id="P", i="A", j="B", profil="HEA200", materiau="S235", angle=90), Barre(id="S", i="C", j="D", profil="IPE270", materiau="S235")],
                        assemblages=[Assemblage(id="X", type="plat_ame", barre="S", support="P", face="aile", diametre=16, cotes=c)])
    d = modele_detail(m, P)
    y = sorted({round(float(p.origine[1]), 1) for p in d.pieces if p.genre == "Boulon"})
    face = 190 / 2 if abs(d.pieces[0].R[2][1]) > 0.7 else 6.5 / 2
    assert np.mean(y) - face == pytest.approx(100.0, abs=0.1) and y[1] - y[0] == pytest.approx(50.0, abs=0.1)


# ---------------------------------------------------------------- D45 : combinaisons vérifiées


def test_aucun_controle_sous_estime_par_le_tri_des_combinaisons(ferme, monkeypatch):
    """La résistance de la paroi dépend de l'effort net du nœud et de la compression du support : le tri par les seuls efforts du bout écartait des combinaisons. Dans EXEMPLE-3, un contrôle passait de 0,128 à 0,204, sans gouverner."""
    from charpente.structure import assemblages as sa
    from charpente.structure.resultats import analyser

    m = ferme[0].modele
    r = analyser(m, P, M)
    ordinaire = sa.verifier_assemblages(m, r, P, M)
    monkeypatch.setenv("CHARPENTECALC_PROCESSUS", "1")  # sur place : un processus fils ne verrait pas le tri désactivé
    monkeypatch.setattr(sa, "_non_dominees", lambda e, t: list(e))
    for i, x in sa.verifier_assemblages(m, r, P, M).items():
        a, b = ({c.code: c.taux or 0.0 for c in y.controles} for y in (ordinaire[i], x))
        assert a.keys() == b.keys() and all(a[k] >= b[k] - 1e-9 for k in b), (i, {k: (a[k], b[k]) for k in b if a[k] < b[k] - 1e-9})


def test_tous_les_coins_d_un_gousset_sont_cotes(hall):
    """D41. Un plat percé n'avait que ses trous et son encombrement : un gousset ne pouvait pas être tracé à l'atelier."""
    from charpente.detail.pieces import polygone
    from charpente.detail.plans import Options, plans_plats

    _, d = hall
    lus = []
    for f in plans_plats(d, Options(), 901):
        lus += [float(t.dxf.text.replace(",", ".")) if t.dxf.text not in ("", "<>") else t.get_measurement() for t in f.doc.modelspace().query("DIMENSION")]
    g = next(p for p in d.pieces if p.genre == "Gousset")
    c = polygone(g.corps[0].boucles[0])
    for k in (0, 1):
        e = np.diff(np.unique(np.round(c[:, k], 1)))
        for v in e[e > 0.6]:
            assert any(x == pytest.approx(v, abs=0.2) for x in lus), (k, v)
