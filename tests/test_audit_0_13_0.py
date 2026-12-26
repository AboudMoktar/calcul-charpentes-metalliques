"""Points relevés par le contrôle technique indépendant de la 0.13.0 : D22, D23, D25, diagonales écartées des nœuds, et ce que ces vérifications ont fait trouver (D27, D28).

Chaque essai dit d'où vient sa référence : publiée, autre méthode, ou calcul à la main de l'auteur du logiciel."""

import math
import sys
from pathlib import Path

import numpy as np
import pytest
from scipy.optimize import linprog, minimize_scalar

from charpente.conception import batiment, charges
from charpente.conception.programme import Programme
from charpente.normes import ec3_assemblages as ea
from charpente.normes import ec3_barres as ec
from charpente.sections import bibliotheque as bib
from charpente.structure.analytique import axes_locaux
from charpente.structure.assemblages import _platine, action_sur_le_support, normaliser, proposer
from charpente.structure.modele import Appui, Assemblage, Barre, CasCharge, ChargePoint, ModeleStructure, Point
from charpente.structure.resultats import analyser
from charpente.structure.verification import acier_du_catalogue, section_du_catalogue

sys.path.insert(0, str(Path(__file__).parents[1] / "outils"))
P = {x["cle"]: x["caracteristiques"] for x in bib.lignes()}
M = {x["cle"]: x["caracteristiques"] for x in bib.lignes_aciers()}
K = ec.Coefficients(1.0, 1.0, 1.25, "essai")
S235 = acier_du_catalogue("S235", M["S235"], 10)
sec = lambda n: section_du_catalogue(n, P[n])  # noqa: E731


def _plat(hp, tp=8):
    return ea.PlatAme(hp, 60, tp, 2, 1, 20, 35, 0, 35, 25, 25, ea.Boulon(12, "8.8"), 4, S235)


# ---------------------------------------------------------------- D22 : paroi du support


def test_d22_lignes_de_rupture_retrouvees_par_le_travail_virtuel():
    """Calcul de l'auteur. Bande de largeur b, plat t × h, mp par mm. Énergie d'un bout du mécanisme à la distance x, minimisée numériquement."""
    b, t, h = 146.0, 8.0, 120.0
    c, be, eta = (b - t) / 2, t / b, h / b
    fixe = minimize_scalar(lambda x: 2 * b / x + 4 * x / c, bounds=(1, 1e4), method="bounded").fun
    libre = minimize_scalar(lambda x: 2 * b / x + 2 * x / c, bounds=(1, 1e4), method="bounded").fun
    encastre = 4 * h / c + 2 * fixe  # le long du plat : deux lignes par côté, puis les deux bouts
    articule = 2 * h / c + 2 * libre
    assert encastre == pytest.approx(8 / (1 - be) * (eta + 2 * math.sqrt(1 - be)), rel=1e-5)
    assert articule == pytest.approx(4 / (1 - be) * (eta + 2 * math.sqrt(2) * math.sqrt(1 - be)), rel=1e-5)
    # la formule du logiciel pour l'âme d'un I, sans contrainte longitudinale : trois quarts du mécanisme à bords articulés depuis la 0.15.0 (la moitié de celui à bords encastrés auparavant, soit 3 % de plus ici)
    s = sec("IPE180")
    R = {x.code: x for x in ea.paroi_plat(_plat(h), s, S235, "ame", K, 0.0, 10e3, 0.0)}["paroi_normale"].valeurs["Rd"][0] * 1e3
    mp = 235 * 5.3**2 / 4
    assert R == pytest.approx(0.75 * articule * mp, rel=1e-5) and R < encastre * mp / 2


def test_d22_guide_sci_p358_controle_14():
    """Référence publiée : SCI P358, platine partielle sur l'âme d'un UKC 305 × 305 × 137 en S275, 405 kN (fu, γMu = 1,1, trous déduits). Notre formule, plus prudente, doit rester en dessous."""
    tw, d2, d0, p3, p, n1, fu, g = 13.8, 246.7, 22, 90, 70, 4, 410, 1.1
    m = fu * tw**2 / 4 / g
    b1, g1, e1 = p3 / d2, d0 / d2, ((n1 - 1) * p - n1 / 2 * d0) / d2
    sci = 8 * m / (1 - b1) * (e1 + 1.5 * math.sqrt(1 - b1) * math.sqrt(1 - g1))
    assert sci == pytest.approx(405e3, rel=2e-3) and (b1, g1, e1) == pytest.approx((0.365, 0.089, 0.673), abs=1e-3)
    sans_trous = lambda k: 8 * m / (1 - b1) * (e1 + k * math.sqrt(1 - b1))  # noqa: E731
    nous = 0.75 * 4 * m / (1 - b1) * (e1 + 2 * math.sqrt(2 * (1 - b1)))
    assert 0.55 * sci < nous < 0.70 * sci
    assert sans_trous(2) / 2 == pytest.approx(nous, rel=0.05)  # règle précédente, voisine ici


def test_d28_paroi_de_tube_formule_rectifiee():
    """Tableau 7.13 avec le rectificatif AC:2009 : plus de (1 - t1/b0) au dénominateur, b0 largeur extérieure, et km = 1,3·(1 - n) ≤ 1. Calcul à la main."""
    s = sec("SHS100X100X6H")
    f = lambda n: {x.code: x for x in ea.paroi_plat(_plat(75, 6), s, S235, "ame", K, 0.0, 20e3, n, False)}["paroi_normale"]  # noqa: E731
    R = 235 * 36 * (2 * 0.75 + 4 * math.sqrt(1 - 0.06))
    assert f(0.0).taux == pytest.approx(20e3 / R) and f(0.2).taux == pytest.approx(20e3 / R) and f(-0.5).taux == pytest.approx(20e3 / R)
    assert f(0.6).taux == pytest.approx(20e3 / (0.52 * R))
    ancien = 235 * 36 / (1 - 6 / 82) * (2 * 75 / 82 + 4 * math.sqrt(1 - 6 / 82))  # 0.13.0
    assert ancien / R == pytest.approx(1.14, abs=0.01)  # écart du côté non sûr, avant même km
    assert f(None).taux is None and f(None).etat == "non_traite"


def test_d28_ame_tres_comprimee():
    """Âme d'un I : √(1 - n²) depuis la 0.15.0, tant que km = 1,3·(1 - n) appliqué aux bords encastrés ne descend pas plus bas. Jusqu'à la 0.14.0 rien n'était réduit avant n = 0,62."""
    s = sec("IPE180")
    f = lambda n: {x.code: x for x in ea.paroi_plat(_plat(120), s, S235, "ame", K, 0.0, 20e3, n, False)}["paroi_normale"].taux  # noqa: E731
    assert f(0.6) == pytest.approx(f(0.0) / 0.8)
    encastre, articule = (ea.lignes_de_rupture(146, 5.3, 235, 120, 8, None, e) for e in (True, False))
    assert f(0.95) == pytest.approx(f(0.0) * 0.75 * articule / (0.065 * encastre))


# ---------------------------------------------------------------- D23 : platine sous deux moments


@pytest.mark.parametrize("profil, d", [("IPE180", 16), ("IPE330", 16), ("HEA200", 20)])
def test_d23_somme_lineaire_sous_la_borne_statique(profil, d):
    """Autre méthode, même auteur : programmation linéaire. Boulons des rangées tendues à FRd/2 au plus, compression libre sur les deux semelles et l'âme de la poutre, équilibre de N, My et Mz.
    La 0.13.0 ne comptait que les rangées du haut. Avec elles seules, une IPE 180 ne tient que 4,77 kN.m pour 5,21 annoncés, faute d'équilibrer My ; avec celles du bas, la borne est de 11,37.
    La résistance du logiciel dans chaque direction du plan (My, Mz) ne doit jamais dépasser celle de la meilleure répartition admissible."""
    s = sec(profil)
    a = Assemblage(id="C", type="continuite", barre="A", support="B", diametre=d, cotes=proposer("continuite", s, None, d))
    p = _platine(a, normaliser(a), S235)
    r, bas = ea.encastrement(p, s, S235, None, K), ea.encastrement(ea.retourner(p, s, -1.0), s, S235, None, K)
    g = s.d
    # repère : y en travers, z depuis le centre de compression (milieu de la semelle inférieure)
    boulons = [(sy * p.w / 2, z, F / 2) for F, z in [*zip(r.FRd, r.z, strict=True), *((F, g["h"] - g["tf"] - z) for F, z in zip(bas.FRd, bas.z, strict=True))] for sy in (-1, 1)]
    semelle = s.c.Wply * S235.fy / (g["h"] - g["tf"]) / 21  # 6.2.6.7 : semelle et âme de la poutre comprimées, réparties sur la largeur de la semelle
    contact = [(y, z, semelle) for z in (0.0, g["h"] - g["tf"]) for y in np.linspace(-g["b"] / 2, g["b"] / 2, 21)]
    MzR = {x.code: x for x in ea.verifier_encastrement(p, s, S235, None, K, 1e6, 1e3, 0, (0, 0, 1e6))}["moment_biaxial"].valeurs["Mz,Rd"][0] * 1e6
    Y = np.array([(q[0], q[1]) for q in boulons + contact])
    signe = np.array([1.0] * len(boulons) + [-1.0] * len(contact))
    marges = []
    for t in np.linspace(0, math.pi / 2, 10):
        u, v = math.cos(t) * r.MRd, math.sin(t) * MzR  # direction, en parts de nos deux résistances
        A = np.vstack([np.append(signe, 0), np.append(signe * Y[:, 1], -u), np.append(signe * Y[:, 0], -v)])
        x = linprog(np.append(np.zeros(len(Y)), -1), A_eq=A, b_eq=np.zeros(3), bounds=[(0, q[2]) for q in boulons + contact] + [(0, None)])
        assert x.success
        nous = 1 / (math.cos(t) + math.sin(t))
        marges.append(-x.fun / nous)
    assert min(marges) >= 1 - 1e-6, marges
    assert max(marges) > 1.2  # entre les deux axes, la somme linéaire garde une vraie marge


def test_d23_efforts_combines():
    """Chaque composante ajoutée augmente le contrôle qu'elle concerne ; N, My, Mz, Vy, Vz et Mt ensemble restent traités, aucun n'est passé sous silence."""
    s = sec("IPE180")
    a = Assemblage(id="C", type="continuite", barre="A", support="B", diametre=16, cotes=proposer("continuite", s, None, 16))
    p = _platine(a, normaliser(a), S235)
    f = lambda N, M_, V, h: {x.code: x.taux for x in ea.verifier_encastrement(p, s, S235, None, K, M_, V, N, h)}  # noqa: E731
    base = f(0, 10e6, 10e3, (0, 0, 0))
    for h, code in (((6e3, 0, 0), "boulons_v"), ((0, 0.05e6, 0), "boulons_v"), ((6e3, 0, 0), "soudure_semelle"), ((0, 0, 0.4e6), "soudure_semelle")):
        assert f(0, 10e6, 10e3, h)[code] > base[code]
    tout = f(-60e3, 10e6, 10e3, (6e3, 0.05e6, 0.4e6))
    assert {"moment", "moment_normal", "moment_biaxial", "boulons_v", "soudure_semelle", "soudure_ame"} <= set(tout) and all(v is not None for v in tout.values())
    assert f(0, -10e6, 10e3, (6e3, 0.05e6, 0.4e6))["moment_biaxial"] > f(0, -10e6, 10e3, (0, 0, 0))["moment"]


# ---------------------------------------------------------------- D25 : même modèle, mêmes attaches


def test_d25_modele_0_12_1_rejoue_sans_rien_changer():
    """EXEMPLE-3 conservé de la 0.12.1. Quatre attaches de panne, 0,968 au plus avec la 0.12.1, dépassaient la limite avec la 0.13.0 et la 0.14.0 : 1,081 et 1,190.
    La 0.15.0 tient compte de l'orientation du plat, dont la hauteur est en travers de l'arbalétrier : la paroi résiste davantage. Les efforts n'ont pas changé, et l'ancienne règle les redonne."""
    import gzip
    import json

    import rejouer_demonstrations as rj

    d = json.loads(gzip.decompress((rj.DOSSIER / "0.12.1" / "EXEMPLE-3.modele.json.gz").read_bytes()))["modele"]
    m = ModeleStructure.model_validate(d)
    from charpente.structure.assemblages import contexte_du_noeud, verifier_assemblages

    r = analyser(m, P, M)
    v = verifier_assemblages(m, r, P, M)
    A = {a.id: a for a in m.assemblages}
    ko, ancien = {}, {}
    sup = sec("IPE240")
    for i, x in v.items():
        c = next((c for c in x.controles if c.code == "paroi_normale"), None)
        if c and c.taux and m.barre(A[i].barre).groupe == "Pannes" and m.barre(A[i].support).profil == "IPE240":
            ko[i], N = c, c.valeurs["Ed"][0] * 1e3
            ancien[i] = N / (min(0.5, 1.3 * (1 - c.valeurs["n"][0])) * ea.lignes_de_rupture(190.4, sup.d["tw"], 235, A[i].cotes["hp"], A[i].cotes["tp"], None, True))
    quatre = [i for i in ko if ancien[i] > 1]
    assert sorted(round(ancien[i], 3) for i in quatre) == [1.081, 1.081, 1.190, 1.190]
    assert all(ko[i].taux < ancien[i] for i in quatre)
    for i in quatre:
        a, c = A[i], ko[i]
        # l'effort retenu est celui des pannes du nœud, sans l'aide des goussets
        n = m.barre(a.barre).i if a.bout == "i" else m.barre(a.barre).j
        axe = axes_locaux(m.point(m.barre(a.barre).i).xyz, m.point(m.barre(a.barre).j).xyz, 0)[0]
        pannes = [(q.id, "i" if q.i == n else "j") for q in m.barres if n in (q.i, q.j) and q.groupe == "Pannes"]
        seules = abs(sum(float(action_sur_le_support(m, r, *q, c.source) @ axe) for q in pannes))
        assert contexte_du_noeud(m, r, a, c.source, sup, S235)["N_net"] == pytest.approx(math.copysign(seules, contexte_du_noeud(m, r, a, c.source, sup, S235)["N_net"]), rel=1e-6)


# ---------------------------------------------------------------- diagonales écartées du nœud


def test_moment_local_d_un_effort_ecarte_du_noeud():
    """À la main : poteau de 4 m articulé aux deux bouts, 100 kN en travers à 0,15, 0,25 ou 0,40 m du pied : M = F·r·(L - r)/L, soit 14,4, 23,4 et 36 kN.m."""
    for r_, attendu in ((0.15, 14.4375), (0.25, 23.4375), (0.40, 36.0)):
        m = ModeleStructure(type_analyse="espace", points=[Point(id="A", x=0), Point(id="B", x=0, z=4), Point(id="C", x=0, z=r_)], barres=[Barre(id="P", i="A", j="B", profil="HEA160", materiau="S235")], cas=[CasCharge(id="G")],
                            appuis=[Appui(point="A", bloques=["dx", "dy", "dz", "rz"]), Appui(point="B", bloques=["dx", "dy"])], charges_points=[ChargePoint(cas="G", point="C", fx=100)])
        e = analyser(m, P, M).efforts("G", "P")
        assert max(np.abs(e["My"]).max(), np.abs(e["Mz"]).max()) == pytest.approx(attendu, rel=1e-6)


def test_effort_des_diagonales_transmis_aux_poteaux_et_arbaletriers():
    """Bâtiment du générateur, diagonales en tubes pour rester linéaire. À chaque bout de diagonale, l'effort de la barre porteuse saute exactement de l'effort de la diagonale, et elle fléchit : rien ne se perd
    entre la diagonale et son support."""
    prof = {"Poteaux": "HEA160", "Arbalétriers": "IPE180", "Sablières": "HEA120", "Pannes": "IPE140", "Contreventements": "CHS60.3X4H", "Lisses": "IPE200", "Potelets": "IPE180"}
    p = Programme(longueur=10, nefs=[8], portiques=3, hauteur=4, vb=26, sk=0.5, origine_site="essai", origine_charges="essai", contreventement="tubes", profils=prof)
    m, _ = charges.charger(batiment.generer(p))
    cas = next(c.id for c in m.cas if c.id.startswith("V") and "+Y" in c.nom)
    r = analyser(m, P, M)
    X = {q.id: np.array(q.xyz) for q in m.points}
    porteurs = [b for b in m.barres if b.groupe in ("Poteaux", "Arbalétriers")]
    n = 0
    for b in (b for b in m.barres if b.groupe == "Contreventements"):
        for bout, q in (("i", b.i), ("j", b.j)):
            s = next(s for s in porteurs if np.linalg.norm(np.cross(X[q] - X[s.i], X[s.j] - X[s.i])) / m.longueur(s) < 1e-5 and -1e-6 < (X[q] - X[s.i]) @ (X[s.j] - X[s.i]) < m.longueur(s) ** 2 + 1e-6)
            R, x = axes_locaux(X[s.i], X[s.j], s.angle), float(np.linalg.norm(X[q] - X[s.i]))
            autres = [(c, "i" if c.i == q else "j") for c in m.barres if q in (c.i, c.j) and c.id != s.id]
            force = sum(action_sur_le_support(m, r, c.id, k, cas) for c, k in autres) / 1e3
            e = r.efforts(cas, s.id, 3)
            t = np.asarray(e["x"])
            ici = np.nonzero(np.abs(t - x) < 1e-6)[0]
            assert len(ici) >= 2, (b.id, s.id, x)
            saut = np.array([e[k][ici[-1]] - e[k][ici[0]] for k in ("N", "Vy", "Vz")])
            assert np.abs(saut + R @ force).max() < 1e-6 * max(1.0, np.abs(force).max()) or np.abs(np.abs(saut) - np.abs(R @ force)).max() < 1e-6 * max(1.0, np.abs(force).max()), (b.id, saut, R @ force)
            n += 1
    assert n == 2 * sum(b.groupe == "Contreventements" for b in m.barres) > 20


# ---------------------------------------------------------------- assemblages jusque-là incomplets


def test_tube_soude_sur_la_semelle_d_un_poteau():
    """Tableau 7.21, nœud en T, à la main : SHS 100 × 10 sur HEA 280 (tw = 8, tf = 13, r = 24). bw = min(100 + 5·37 ; 20 + 370) = 285 ; peff = min(8 + 48 + 91 ; 180) = 147."""
    s, p = sec("SHS100X100X10H"), sec("HEA280")
    f = lambda N, sup=p: {x.code: x for x in ea.soude(s, S235, 5, 0, sup, S235, "aile", K, N, 0.0, 0.0)}  # noqa: E731
    c = f(-300e3)
    assert c["paroi"].taux == pytest.approx(300e3 / (235 * 8 * 285)) and c["tube_efficace"].taux == pytest.approx(300e3 / (2 * 235 * 10 * 147))
    mince = {x.code: x for x in ea.soude(sec("SHS200X200X5H"), S235, 3, 0, p, S235, "aile", K, -50e3, 0.0, 0.0)}
    assert mince["paroi"].taux is None and "7.20" in mince["paroi"].motif  # b/t = 40 : hors de la classe 1


def test_diagonales_de_ferme_a_trente_degres_au_moins():
    from charpente.conception.programme import Programme as Pr

    for nef, portiques in ((18, 5), (24, 5), (12, 4)):
        p = Pr(longueur=20, nefs=[nef], portiques=portiques, hauteur=6, ossature="treillis", vb=26, sk=0.5, origine_site="essai", origine_charges="essai")
        m = batiment.generer(p).modele
        X = {q.id: np.array(q.xyz) for q in m.points}
        for b in m.barres:
            if b.groupe == "Âmes de ferme" and b.nature == "Diagonale":
                v = X[b.j] - X[b.i]
                assert math.degrees(math.atan2(abs(v[2]), abs(v[0]))) > 30.4, (nef, b.id)


# ---------------------------------------------------------------- heurts de boulons, exclus du contrôle jusqu'en 0.13.0


def test_les_deux_tiges_d_un_pied_articule_ne_sont_pas_confondues():
    """D29 : deux tiges sur une file étaient dessinées au même point, au milieu de l'âme. Le calcul, lui, les écartait bien."""
    from charpente.detail.pieces import modele_detail

    m = ModeleStructure(type_analyse="espace", points=[Point(id="A", x=0), Point(id="B", x=0, z=4)], barres=[Barre(id="P", i="A", j="B", profil="IPE180", materiau="S235", groupe="Potelets")],
                        appuis=[Appui(point="A", bloques=["dx", "dy", "dz", "rz"])])
    m.assemblages = [Assemblage(id="PI", type="pied", barre="P", bout="i", diametre=16, cotes={**proposer("pied", sec("IPE180"), None, 16), "tiges": 2, "entraxe": 0, "ecart": 55})]
    d = modele_detail(m, P)
    t = np.array([p.origine for p in d.pieces if p.genre == "Tige"])
    assert len(t) == 2 and np.linalg.norm(t[1] - t[0]) == pytest.approx(55) and t.mean(0)[:2] == pytest.approx([0, 0], abs=1e-9)
    from charpente.detail.solides import interferences

    assert not interferences(d)


def test_le_controle_voit_un_boulon_dans_une_piece():
    """Un boulon dans son trou ne coupe rien ; déplacé de 30 mm, il coupe le profilé qui le porte. Sans l'option, il passait inaperçu."""
    from charpente.detail.pieces import modele_detail
    from charpente.detail.solides import interferences
    from test_attaches_support import croisement

    d = modele_detail(croisement("HEA160", "IPE140"), P)
    assert not [x for x in interferences(d) if ".B" in x.a + x.b or "-B" in x.a + x.b]
    b = next(p for p in d.pieces if p.genre == "Boulon")
    b.origine = b.origine + 30 * d.pieces[1].R[0]
    assert [x for x in interferences(d) if b.id in (x.a, x.b)] and not [x for x in interferences(d, boulons=False) if b.id in (x.a, x.b)]


# ---------------------------------------------------------------- D27 : ce qu'un assemblage non satisfait demande aux profilés


@pytest.mark.parametrize("type_, barre, support, code, taux, attendu", [
    ("noeud_tube", "Âmes de ferme", "Membrures supérieures", "face", 4.0, ("Membrures supérieures", "t", 6 * math.sqrt(0.95 * 4))),  # flexion de paroi : épaisseur × √taux, et non aire × taux
    ("plat_ame", "Pannes", "Arbalétriers", "paroi_normale", 1.44, ("Arbalétriers", "t", 5.3 * math.sqrt(0.95 * 1.44))),
    ("plat_ame", "Pannes", "Membrures supérieures", "plat_flexion", 1.5, ("Membrures supérieures", "plat", 82 * 1.2)),  # le tube limite le plat : grossir la panne n'y ferait rien
    ("plat_ame", "Pannes", "Membrures supérieures", "ame_nette", 1.1, ("Pannes", "Avz", None)),
    ("semelle", "Lisses", "Poteaux", "support_semelle", 1.2, ("Poteaux", "Avz", None)),
])
def test_d27_la_bonne_piece_et_la_bonne_grandeur(type_, barre, support, code, taux, attendu):
    """La 0.13.0 demandait une aire proportionnelle au dépassement : la membrure du hall à fermes passait de SHS 140 × 5 à SHS 200 × 12, travaillant à 24 %."""
    from types import SimpleNamespace as N

    from charpente.conception.atelier import _retour
    from charpente.structure.assemblages import VerificationAssemblage

    prof = {"Âmes de ferme": "SHS60X60X3.2H", "Membrures supérieures": "SHS100X100X6H", "Pannes": "IPE180", "Arbalétriers": "IPE180", "Lisses": "IPE200", "Poteaux": "HEA160"}
    b, q = (Barre(id=i, i="A", j="B", profil=prof[g], materiau="S235", groupe=g) for i, g in (("b", barre), ("s", support)))
    x = Assemblage(id="X", type=type_, barre="b", bout="i", support="s", face="ame" if type_ == "plat_ame" else "aile")
    c = ec.Controle(code, "essai", "", taux)
    v = VerificationAssemblage("X", type_, "Non satisfait", taux, [c])
    r = _retour(N(modele=N(barres=[b, q]), programme=N(profils=prof)), N(modele=N(assemblages=[x]), verification={"X": v}), P)
    assert list(r) == [attendu[0]] and list(r[attendu[0]]) == [attendu[1]]
    if attendu[2]:
        assert r[attendu[0]][attendu[1]] == pytest.approx(attendu[2])
