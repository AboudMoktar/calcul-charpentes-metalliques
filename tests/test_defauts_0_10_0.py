"""Non-régression des défauts D1 à D10 relevés dans la version 0.10.0. Suivi : docs/REGISTRE_CORRECTIONS.md."""

import copy
import math
import re
from pathlib import Path

import numpy as np
import pytest

from charpente.conception import atelier, batiment
from charpente.conception.dimensionnement import Dimensionneur
from charpente.conception.programme import Programme
from charpente.domaine.qualification import Controle, Methode, Statut, completer, etat_global, qualifier, reunir
from charpente.normes import ec3_assemblages as ea
from charpente.normes.ec3_barres import Coefficients
from charpente.sections import bibliotheque as bib
from charpente.structure import nonlineaire as nl
from charpente.structure import selection, stabilisation
from charpente.structure.analytique import construire
from charpente.structure.assemblages import verifier_assemblages
from charpente.structure.bilan import bilan_projet
from charpente.structure.combinaisons import generer
from charpente.structure.modele import Appui, Barre, CasCharge, ChargeBarre, ChargePoint, MaintienLateral, ModeleStructure, ParametresBarre, Point
from charpente.structure.resultats import analyser
from charpente.structure.verification import acier_du_catalogue, section_du_catalogue, verifier_modele

K = Coefficients()
_L = bib.lignes()
P, F = {x["cle"]: x["caracteristiques"] for x in _L}, {x["cle"]: x["famille"] for x in _L}
M = {x["designation"].replace(" ", ""): x["caracteristiques"] for x in bib.lignes_aciers()}
S235 = acier_du_catalogue("S235", M["S235"], 10)
section = lambda n: section_du_catalogue(n, P[n])  # noqa: E731
SATISFAIT = "Contrôles satisfaits"


def _pied(**k):
    return ea.PiedPoteau(**{**dict(hp=500, bp=400, tp=30, acier=S235, fck=25, tiges=4, d_tige=24, entraxe=400, pince=50, ecart=200, a=8), **k})


def _c(cs, code):
    return next(c for c in cs if c.code == code)


# ------------------------------------------------------------------------------------------ D1


@pytest.mark.parametrize("N,M_", [(-200, 60), (-200, 20), (-200, 100), (-50, 60), (0, 40), (50, 20), (-600, 40)])
def test_d1_pied_comprime_et_flechi_jamais_satisfait_sans_ancrage(N, M_):
    """HEA 300, platine 500 × 400 × 30, 4 M24. La version 0.10.0 rendait « Contrôles satisfaits » sans avoir étudié les tiges tendues."""
    s = section("HEA300")
    cs = ea.pied_poteau(_pied(), s, S235, K, N * 1e3, M_ * 1e6, 20e3)
    # référence écrite à part : compression sous la semelle, traction dans la file de tiges (figure 6.18 c), équilibre des moments autour du centre de compression
    zc, zt = (s.d["h"] - s.d["tf"]) / 2e3, 0.200
    T = max(0.0, (M_ + N * zc) / (zc + zt)) if N <= 0 else (M_ + N * zc) / (zc + zt)
    if T > 0:
        t = _c(cs, "tige_traction")
        assert 2 * t.valeurs["Ft,Ed par tige"][0] == pytest.approx(T, rel=0.01)
        assert _c(cs, "ancrage").etat == "non_traite" and etat_global(cs) in ("Incomplet", "Non satisfait")
    else:
        assert _c(cs, "ancrage").etat == "non_applicable" and "tendue" in _c(cs, "ancrage").sans_objet


def test_d1_traction_encadree_par_un_bloc_de_contraintes():
    """Méthode indépendante : bloc rectangulaire de béton plastifié en bord de platine, calcul classique des pieds encastrés. Son bras de levier plus long donne une traction plus faible."""
    s, N, M_ = section("HEA300"), 200.0, 60.0
    fjd, b, zt = 2 / 3 * 25 / 1.5 * 1e3, 0.4, 0.2  # kN/m², m
    f = lambda y: fjd * b * y * (0.25 - y / 2 + zt) - N * zt - M_  # noqa: E731  moments autour de la file tendue
    y = min(x for x in np.roots([-fjd * b / 2, fjd * b * (0.25 + zt), -N * zt - M_]) if x > 0)
    assert abs(f(y)) < 1e-9
    bloc = fjd * b * y - N
    t = _c(ea.pied_poteau(_pied(), s, S235, K, -N * 1e3, M_ * 1e6, 0.0), "tige_traction")
    lue = 2 * t.valeurs["Ft,Ed par tige"][0]
    ec3 = (M_ - N * (s.d["h"] - s.d["tf"]) / 2e3) / ((s.d["h"] - s.d["tf"]) / 2e3 + zt)
    assert 0 < bloc < ec3 and lue == pytest.approx(ec3, rel=0.01)


def test_d1_ancrage_renseigne_peut_etre_verifie():
    from charpente.normes.ancrages_beton import Beton

    b = Beton(25, 400, 50, 24, 600, 700, 900, True, True)
    cs = ea.pied_poteau(_pied(beton=b), section("HEA300"), S235, K, -200e3, 60e6, 10e3)
    assert etat_global(cs) == SATISFAIT and {"ancrage_cone", "interaction_tige"} <= {c.code for c in cs}
    court = ea.pied_poteau(_pied(beton=Beton(25, 100, 50, 24, 120, 120, 300, True, True)), section("HEA300"), S235, K, -200e3, 60e6, 10e3)
    assert etat_global(court) == "Non satisfait"


# ------------------------------------------------------------------------------------------ D2


def test_d2_tiges_tendues_et_cisaillees():
    """Fv,Ed/Fvb,Rd + Ft,Ed/(1,4·Ft,Rd) : l'interaction croît avec V, et élimine un pied que chaque effort seul laisserait passer."""
    taux = [_c(ea.pied_poteau(_pied(), section("HEA300"), S235, K, 0.0, 60e6, V * 1e3), "interaction_tige").taux or 0.0 for V in (0, 40, 80, 120, 160)]
    assert all(a <= b for a, b in zip(taux, taux[1:], strict=False)) and taux[-1] > taux[0]
    cs = ea.pied_poteau(_pied(), section("HEA300"), S235, K, 0.0, 60e6, 160e3)
    assert _c(cs, "interaction_tige").taux > max(_c(cs, "tige_traction").taux / 1.4, 0)


def test_d2_boulons_d_encastrement_regle_6_2_2():
    """6.2.2(2) : un boulon tendu à Ft,Rd garde 0,4/1,4 de son cisaillement ; c'est la frontière exacte du tableau 3.4."""
    b = ea.Boulon(20)
    assert ea.traction_cisaillement(b, K, b.Ft(K), 0.4 / 1.4 * b.Fv(K)).taux == pytest.approx(1.0)


# ------------------------------------------------------------------------------------------ D3 et D4


def test_d3_kwc():
    assert ea.kwc(0.7 * 235, 235) == 1.0 and ea.kwc(235, 235) == pytest.approx(0.7) and ea.kwc(0.85 * 235, 235) == pytest.approx(0.85)  # 1,7 - σ/fy, équation (6.14)


def test_d4_joints_longs():
    assert ea.beta_lf(15 * 20, 20) == 1.0 and ea.beta_lf(25 * 20, 20) == pytest.approx(0.95) and ea.beta_lf(200 * 20, 20) == 0.75  # (3.5)
    assert ea.beta_lw(150 * 5, 5) == 1.0 and ea.beta_lw(300 * 5, 5) == pytest.approx(0.8)  # (4.9)


# ------------------------------------------------------------------------------------------ bâtiment de référence


BATIMENT = dict(longueur=10, nefs=[8], portiques=3, hauteur=4, vb=26, sk=0.5, pied="Encastrement", origine_site="essai", origine_charges="essai")


@pytest.fixture(scope="module")
def bati():
    return atelier.concevoir(Programme(**BATIMENT), P, M, F)


def test_d5_formule_ecartee_hors_de_son_domaine():
    """Pente de 35° : la formule (5.2) n'est pas applicable. αcr vient des valeurs propres, et le second ordre est employé s'il est inférieur à 10."""
    d = Dimensionneur(Programme(**{**BATIMENT, "pente": 70, "pied": "Articulation"}), P, M, F)
    assert "26,6" in d._hors_domaine(None)


def test_toiture_a_deux_versants_de_moins_de_5_degres():
    """Relevé pendant la correction de D5 : la génération échouait (zone J inconnue). Moins de 5° est une toiture-terrasse (EN 1991-1-4, 7.2.3), zones F, G, H, I depuis la rive au vent."""
    from charpente.conception.charges import _Charges, _zones_x

    d = Dimensionneur(Programme(**{**BATIMENT, "nefs": [20], "pente": 5}), P, M, F)
    c = _Charges.__new__(_Charges)
    c.p, c.versants = d.p, d.p.versants()
    for sens in (1, -1):
        z = _zones_x(c, sens, 8.0)
        assert {x[3] for x in z} == {"FG", "H", "I"} and sum(x[2] - x[1] for x in z) == pytest.approx(20)
        fg = next(x for x in z if x[3] == "FG")
        assert (fg[1], fg[2]) == pytest.approx((0, 0.8) if sens > 0 else (19.2, 20))


def test_d5_valeur_propre_contre_euler():
    """Poteau bi-articulé : αcr de l'analyse par valeurs propres contre π²·E·I/L²."""
    m = ModeleStructure(type_analyse="espace", points=[Point(id="A", x=0), Point(id="B", x=0, z=6)], barres=[Barre(id="P", i="A", j="B", profil="HEA200", materiau="S235")],
                        appuis=[Appui(point="A", bloques=["dx", "dy", "dz", "rz"]), Appui(point="B", bloques=["dx", "dy"])], cas=[CasCharge(id="G", nom="G")], charges_points=[ChargePoint(cas="G", point="B", fz=-1)])
    a = construire(m, P, M, 8)
    lam = float(nl.ChargeCritique(a, set())(np.full(len(a.longueur), -100.0))[0][0])
    assert lam == pytest.approx(math.pi**2 * 210000 * P["HEA200"]["Iz"]["valeur"] * 1e4 / 6000**2 / 1e5, rel=0.01)


def test_d6_aucune_combinaison_ecartee_ne_gouverne_un_assemblage(bati):
    """Contre-épreuve complète : chaque assemblage vérifié sous toutes les combinaisons, et sous celles que la conception a gardées."""
    m = copy.deepcopy(bati.modele)
    toutes = generer(m, limite=selection.LIMITE)
    assert len(toutes) > 1.3 * len(m.combinaisons)  # il faut qu'il y ait des écartées pour que l'essai prouve quelque chose ; 1,5 jusqu'à la 0.25.1, le tri en garde davantage depuis qu'il regarde la torsion
    m.options.second_ordre = False
    garde = verifier_assemblages(m, analyser(m, P, M), P, M)
    m.combinaisons = toutes
    tout = verifier_assemblages(m, analyser(m, P, M), P, M)
    for i, x in tout.items():
        assert (garde[i].taux or 0) >= (x.taux or 0) - 0.02, (i, garde[i].taux, x.taux)
        assert garde[i].etat == x.etat, i


@pytest.mark.parametrize("quoi", ["profil", "géométrie", "charge", "annexe"])
def test_d7_modele_change_combinaisons_refaites(bati, quoi):
    m = copy.deepcopy(bati.modele)
    assert not selection.perimee(m)
    if quoi == "profil":
        for b in m.barres:
            if b.groupe == "Poteaux":
                b.profil = "HEA260"
    elif quoi == "géométrie":
        next(p for p in m.points if p.z > 4).z += 0.05
    elif quoi == "charge":
        m.charges_barres[0].q1 *= 1.5
    else:
        m.annexe.valeurs["gamma_q"] = 1.6
    assert selection.perimee(m)
    if quoi == "annexe":
        selection.regenerer(m, P, M)
        assert not selection.perimee(m) and max(v for c in m.combinaisons if c.type == "ELU" for v in c.facteurs.values()) == 1.6


def test_d7_service_ne_rend_que_des_resultats_du_modele_actuel(noyau):
    n = noyau
    n.catalogues.enregistrer("profil", "IPE300", P["IPE300"], "Catalogue", "IPE")
    n.catalogues.enregistrer("materiau", "S235", M["S235"], "Catalogue")
    pid = n.projets.creer(designation="Bâtiment", reference="B1").id
    m = ModeleStructure(points=[Point(id="A", x=0), Point(id="B", x=6)], barres=[Barre(id="P1", i="A", j="B", profil="IPE300", materiau="S235")],
                        appuis=[Appui(point="A", bloques=["dx", "dy", "dz", "rx"]), Appui(point="B", bloques=["dy", "dz"])], cas=[CasCharge(id="G", nom="G", poids_propre=True), CasCharge(id="Q", nom="Q", nature="Exploitation", categorie="E : stockage")],
                        charges_barres=[ChargeBarre(cas="Q", barre="P1", direction="z", q1=-5)])
    m.combinaisons = generer(m)
    selection.tracer(m, "complete", len(m.combinaisons))
    n.structure.enregistrer(pid, m, "essai")
    n.structure.analyser(pid)
    avant = n.structure.verifications(pid)["P1"].taux
    m = n.structure.charger(pid)
    m.cas.append(CasCharge(id="Q2", nom="Q2", nature="Exploitation", categorie="E : stockage"))
    m.charges_barres.append(ChargeBarre(cas="Q2", barre="P1", direction="z", q1=-5))
    n.structure.enregistrer(pid, m, "charge ajoutée")
    assert n.structure.verifications_connues(pid) is None and "périmée" in " ".join(n.structure.bilan(pid).manques)
    with pytest.raises(Exception, match="périmée"):
        n.structure.verifications(pid)
    n.structure.analyser(pid)
    assert any("Q2" in c.facteurs for c in n.structure.charger(pid).combinaisons)  # refaites avec le nouveau cas, sans intervention
    assert n.structure.verifications(pid)["P1"].taux > 1.4 * avant


# ------------------------------------------------------------------------------------------ D8


def _portique_tenu(jusquau_bout: bool, panne: bool = True):
    """Poutre de 8 m tenue au milieu par une panne, qui rejoint ou non un point fixe."""
    pts = [Point(id="A", x=0), Point(id="C", x=4), Point(id="B", x=8), Point(id="D", x=4, y=5)]
    bs = [Barre(id="P1", i="A", j="B", profil="IPE300", materiau="S235")]
    if panne:
        bs.append(Barre(id="PA", i="C", j="D", profil="IPE140", materiau="S235", relache_i=["My", "Mz"] if jusquau_bout else []))
    ap = [Appui(point="A", bloques=["dx", "dy", "dz", "rx"]), Appui(point="B", bloques=["dy", "dz"])] + ([Appui(point="D", bloques=["dx", "dy", "dz", "ry"])] if jusquau_bout and panne else [])
    m = ModeleStructure(type_analyse="espace", points=pts if panne else pts[:3], barres=bs, appuis=ap, cas=[CasCharge(id="G", nom="G"), CasCharge(id="Q", nom="Q", nature="Exploitation", categorie="E : stockage")],
                        charges_barres=[ChargeBarre(cas="G", barre="P1", direction="z", q1=-1.2), ChargeBarre(cas="Q", barre="P1", direction="z", q1=-1.8)],
                        verifications=[ParametresBarre(barre="P1", maintiens=[MaintienLateral(x=4)])])
    m.combinaisons = generer(m)
    return m


@pytest.mark.parametrize("bout,panne,motif", [(True, True, ""), (False, True, "contreventement"), (False, False, "transversale")])
def test_d8_un_maintien_se_justifie(bout, panne, motif):
    m = _portique_tenu(bout, panne)
    x = verifier_modele(m, analyser(m, P, M), P, M)["P1"]
    c = _c(x.controles, "maintien")
    if not motif:
        h = 0.300 - 0.0107
        lu = 1.35 * 1.2 + 1.5 * 1.8
        assert c.taux is not None and c.valeurs["Fm"][0] == pytest.approx(0.025 * lu * 64 / 8 / h, rel=0.02)
    else:
        assert c.taux is None and motif in c.motif and x.etat == "Incomplet"


def test_d8_efforts_de_stabilisation_du_batiment(bati):
    """qd = 8·NEd·(e0 + δq)/L² : relu dans le modèle rendu, et comparé à un calcul écrit à part avec les efforts de l'analyse."""
    m, r = bati.modele, bati.resultat
    F_ = [c for c in m.charges_points if c.cas == stabilisation.CAS]
    assert F_ and abs(sum(c.fy for c in F_)) < 1e-4  # équilibrés : rien n'est ajouté aux fondations
    assert abs(sum(c.fy * m.point(c.point).x for c in F_)) < 1e-3
    assert all(stabilisation.CAS in c.facteurs for c in m.combinaisons if c.type == "ELU") and not any(stabilisation.CAS in c.facteurs for c in m.combinaisons if c.type == "ELS")
    y = {m.point(c.point).y for c in F_}
    assert len(y) == 3  # un par portique
    y0 = sorted(y)[1]
    ligne = sorted(((m.point(c.point).x, c.fy) for c in F_ if m.point(c.point).y == y0))
    q = sum(f for _, f in ligne[1:-1]) / (8.0 - (ligne[1][0] - ligne[0][0]) / 2 - (ligne[-1][0] - ligne[-2][0]) / 2)
    d = bati.stabilisation
    assert q == pytest.approx(8 * d["poses"][1] * (math.sqrt(0.5 * (1 + 1 / 1.5)) * 8 / 500 + d["fleche"]) / 64, rel=1e-3)
    nf = 0.0
    s = P[bati.programme.profils["Arbalétriers"]]
    h = (s["h"]["valeur"] - s["tf"]["valeur"]) / 1e3
    for b in m.barres:
        if b.groupe == "Arbalétriers" and m.point(b.i).y == y0:
            for c in r.sources("ELU"):
                e = r.efforts(c, b.id, 9)
                nf = max(nf, float((np.abs(e["My"][[0, -1]]) / h + np.maximum(-e["N"][[0, -1]], 0) / 2).max()))
    assert nf <= d["poses"][1] * 1.01


def test_d8_bracons_modelises_ou_annonces(bati):
    """Depuis la 0.12.0 la conception modélise ses bracons ; un seul retiré, et le bilan comme l'arbalétrier le disent."""
    bilan = lambda m, v: bilan_projet(m, "à jour", bati.resultat, v, bati.attaches.verification)  # noqa: E731
    b = bilan(bati.modele, bati.verification)
    assert bati.modele.bracons and not any("Bracons" in x for x in b.manques) and any("Fondations" in x for x in b.manques)
    m = bati.modele.model_copy(update={"bracons": [x for x in bati.modele.bracons if (x.barre, x.x) != (bati.modele.bracons[0].barre, bati.modele.bracons[0].x)]})
    assert any("Bracons" in x for x in bilan(m, bati.verification).manques)


# ------------------------------------------------------------------------------------------ D9


def test_d9_paroi_du_support_et_effort_normal():
    """Le plat soudé sur une âme ou un tube sollicite la paroi : cisaillement, poinçonnement, effort normal. La réserve de 0.10.0 cherchait « N » au lieu de « NEd » et ne sortait jamais."""
    p = ea.PlatAme(170, 80, 10, 3, 1, 35, 50, 0, 50, 35, 35, ea.Boulon(20), 5, S235)
    s = section("HEA200")
    codes = {c.code: c for c in ea.paroi_plat(p, s, S235, "ame", K, 60e3, 40e3)}
    assert codes["paroi_support"].taux > 0 and "paroi_normale" in codes
    assert codes["paroi_support"].taux < _c(ea.paroi_plat(p, s, S235, "ame", K, 120e3, 40e3), "paroi_support").taux
    sans = ea.paroi_plat(p, None, None, "", K, 60e3, 0.0)
    assert not sans or all(c.taux is None for c in sans)


# ------------------------------------------------------------------------------------------ règle unique de qualification


def test_un_controle_obligatoire_absent_rend_incomplet():
    ok = Controle("a", "A", "", 0.2)
    assert etat_global([ok]) == SATISFAIT and etat_global([]) == "Incomplet" and etat_global([ok, Controle("b", "B", "", None)]) == "Incomplet"
    assert etat_global([ok, Controle("b", "B", "", None, sans_objet="pas de traction")]) == SATISFAIT
    assert etat_global([Controle("b", "B", "", None), Controle("c", "C", "", 1.2)]) == "Non satisfait"
    from charpente.domaine.qualification import Exigence

    assert etat_global(completer([ok], [Exigence(("a",), "A", ""), Exigence(("z",), "Z", "")])) == "Incomplet"
    q = qualifier([ok], "inconnu")
    assert q.statut == Statut.IMPLEMENTE and not q.conforme and reunir([q], ["fondations"]).statut == Statut.NON_VERIFIE
    with pytest.raises(ValueError):
        Methode(Statut.VALIDE_PERIMETRE, "exemple")
    with pytest.raises(ValueError):
        Controle("a", "A", "", 0.5, sans_objet="non")


# ------------------------------------------------------------------------------------------ D10


def test_d10_documentation_et_code_disent_la_meme_chose():
    from charpente import __version__
    from charpente.structure import solveur

    racine = Path(__file__).parents[1]
    technique = (racine / "docs/TECHNIQUE.md").read_text(encoding="utf-8")
    assert [float(x) for x in re.findall(r"conditionnement réciproque < (1e-\d+)", technique)] == [solveur.RCOND_SINGULIER]
    assert "équilibre global dépasse 1e-6" in technique and solveur.EQUILIBRE_MAX == 1e-6
    assert "DWG (convertisseur externe)" not in technique  # le DWG est lu directement
    assert __version__ in (racine / "docs/ETAT.md").read_text(encoding="utf-8")
    assert "régénérez les combinaisons" not in (racine / "docs/GUIDE_UTILISATEUR.md").read_text(encoding="utf-8").lower()


def test_troncon_de_batiment_sans_stabilisation_sur_demande():
    p = Programme(**{**BATIMENT, "contreventement_interieur": True, "nefs": [8, 8]})
    d = Dimensionneur(p, P, M, F)
    assert len(d.stab.lignes) == 2 * 3 and batiment._travees(p) and all(len(g.points) > 2 for g in d.stab.lignes)


def test_d13_moment_nul_aux_bouts_et_au_milieu():
    """Relevé sous Windows : moment antisymétrique, nul aux deux bouts et au milieu. Division par zéro, ou Cm tiré d'un bruit numérique ; Cm vaut 1."""
    from charpente.normes.ec3_barres import cm_diagramme

    x = np.linspace(0, 1, 21)
    assert cm_diagramme(x, np.where(abs(x - 0.5) < 1e-9, 0.0, np.where((x == 0) | (x == 1), 0.0, np.sin(2 * math.pi * x)))) == 1.0
    assert cm_diagramme(x, np.sin(2 * math.pi * x) + 1e-12) == 1.0
    assert cm_diagramme(x, 1 - x) == pytest.approx(0.6) and cm_diagramme(x, np.sin(math.pi * x)) == pytest.approx(0.95, abs=0.06)
