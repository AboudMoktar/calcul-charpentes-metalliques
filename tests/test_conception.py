"""Conception automatique : géométrie, équilibre des charges, dimensionnement réel, assemblages, variantes. Les valeurs attendues sont calculées à la main dans les tests."""

import math

import numpy as np
import pytest

from charpente.conception import atelier, batiment, charges
from charpente.conception.dimensionnement import Dimensionneur, dimensionner
from charpente.conception.programme import Mezzanine, Ouverture, PontRoulant, Programme
from charpente.domaine.erreurs import DonneesInvalides
from charpente.normes import ec1_climat as ec1
from charpente.normes import ec3_assemblages as ea
from charpente.normes import ec3_barres as ec
from charpente.sections import bibliotheque as bib
from charpente.structure import combinaisons
from charpente.structure import nonlineaire as nl
from charpente.structure.analytique import construire, controler
from charpente.structure.modele import APPUIS_USUELS, Appui, Barre, CasCharge, ChargeBarre, ChargePoint, Combinaison, ModeleStructure, Point
from charpente.structure.resultats import analyser
from charpente.structure.verification import acier_du_catalogue, section_du_catalogue, verifier_modele

P = {x["cle"]: x["caracteristiques"] for x in bib.lignes()}
M = {x["cle"]: x["caracteristiques"] for x in bib.lignes_aciers()}
F = {x["cle"]: x["famille"] for x in bib.lignes()}
PROFILS = {"Poteaux": "HEA260", "Poteaux intérieurs": "HEA200", "Arbalétriers": "IPE400", "Pannes": "IPE160", "Sablières": "HEA140", "Lisses": "IPE140", "Potelets": "IPE240", "Contreventements": "L60X60X6",
           "Butons": "HEA100", "Jambages et linteaux": "IPE160", "Membrures supérieures": "SHS120X120X6H", "Membrures inférieures": "SHS100X100X6H", "Âmes de ferme": "SHS60X60X4H", "Poutres de plancher": "IPE400",
           "Solives": "IPE240", "Poteaux de mezzanine": "HEA160", "Poutres de roulement": "HEB300", "Corbeaux": "HEB240"}
BASE = dict(longueur=30, nefs=[20], portiques=7, vb=26, sk=0.45, origine_site="valeurs d'essai", origine_charges="valeurs d'essai")
PETIT = dict(longueur=10, nefs=[8], portiques=3, hauteur=4, vb=24, sk=0.6, entretien=0.4, origine_site="valeurs d'essai", origine_charges="valeurs d'essai")
CAS = {"un hall": {}, "deux nefs": {"nefs": [20, 15]}, "monopente": {"toiture": "monopente"}, "terrasse": {"toiture": "terrasse"}, "fermes": {"ossature": "treillis", "nefs": [24]},
       "deux versants uniques": {"nefs": [12, 12], "toiture": "deux_versants_unique", "contreventement": "tubes"},
       "ouvertures": {"ouvertures": [Ouverture(face="avant", axe=10, largeur=4, hauteur=4.5), Ouverture(face="gauche", axe=12.5, largeur=3, hauteur=3)]},
       "mezzanine": {"mezzanines": [Mezzanine(niveau=3, portique_debut=1, portique_fin=3, permanente=2, exploitation=2.5, origine="essai", poteaux=2)]},
       "pont": {"hauteur": 8, "ponts": [PontRoulant(niveau_rail=6, galet_max=60, galet_min=15, transversal=6, origine="essai")]}}


def ouvrage(nom="un hall", **k):
    return batiment.generer(Programme(**{**BASE, "profils": PROFILS, **CAS[nom], **k}))


@pytest.mark.parametrize("nom", list(CAS))
def test_chaque_configuration_donne_une_structure_stable_en_equilibre(nom):
    o = ouvrage(nom)
    m, _ = charges.charger(o)
    m.combinaisons = combinaisons.generer(m, limite=40000)[::25]
    assert not [c for c in controler(m, P, M) if c.gravite == "bloquant"]
    r = analyser(m, P, M)
    assert r.qualite["equilibre"] < 1e-6
    # poids propre et charges : les réactions verticales reprennent tout
    masse = sum(m.longueur(b) * P[b.profil]["masse"]["valeur"] for b in m.barres)
    assert r.reactions_noeuds("G")[:, 2].sum() == pytest.approx(masse * 9.81 / 1000 - charges.resultante(m, "G")[2], rel=1e-6)


@pytest.mark.parametrize("nom", ["un hall", "deux nefs", "monopente", "terrasse", "deux versants uniques", "ouvertures"])
def test_resultantes_des_charges(nom):
    o = ouvrage(nom)
    p = o.programme
    m, _ = charges.charger(o)
    r = {c.id: charges.resultante(m, c.id) for c in m.cas}
    B, L, mu = p.largeur, p.longueur, 0.8
    assert r["N1"][2] == pytest.approx(-mu * p.sk * B * L)
    toit = L * sum(math.hypot(b - a, d - c) for a, b, c, d in p.versants())
    pignon = sum((b - a) * (c + d) / 2 for a, b, c, d in p.versants())
    trous = sum(q.largeur * q.hauteur for q in p.ouvertures)
    facades = 2 * pignon + L * (p.cote_toit(0) + p.cote_toit(B)) - trous
    assert r["G"][2] == pytest.approx(-0.15 * toit - 0.15 * facades, rel=1e-6)
    # vent selon X sur les façades et la toiture : somme des pressions extérieures, la pression intérieure s'équilibre
    qp = ec1.pression(p.vb, p.terrain, p.faite).qp
    for c in m.cas:
        if c.nom.startswith("Vent +Y"):
            mu_ = ec1.murs(p.faite, L)
            frottement = 0.0 if r[c.id][1] == pytest.approx((mu_["D"] - mu_["E"]) * qp * pignon, rel=1e-3) else None
            assert frottement == 0.0 or p.longueur > min(2 * B, 4 * p.faite)
        if c.nom.startswith("Vent +X") and p.toiture == "terrasse":
            mu_ = ec1.murs(p.faite, B)
            assert r[c.id][0] == pytest.approx((mu_["D"] - mu_["E"]) * qp * L * p.hauteur, rel=1e-6)


def test_neige_dans_la_noue():
    o = ouvrage("deux nefs", nefs=[20, 20])
    m, _ = charges.charger(o)
    m1, m2 = 0.8, 0.8 + 0.8 * o.programme.angle / 30
    # versants extérieurs à μ1 ; versants intérieurs de μ1 au faîtage à μ2 dans la noue
    assert charges.resultante(m, "N2")[2] == pytest.approx(-0.45 * 30 * (20 * m1 + 20 * (m1 + m2) / 2), rel=1e-5)


def test_vent_monopente_et_face_dominante():
    assert ec1.mono_0(5)[0] == {"F": -1.7, "G": -1.2, "H": -0.6}
    assert ec1.mono_180(10)[0]["F"] == pytest.approx(-2.4)
    assert ec1.mono_90(30)[0] == {"Fh": -2.1, "Fb": -1.3, "G": -1.5, "H": -1.0, "I": -0.8}
    assert ec1.cpi_dominante(0.8, 2) == pytest.approx(0.6) and ec1.cpi_dominante(-0.5, 3) == pytest.approx(-0.45) and ec1.cpi_dominante(0.8, 2.5) == pytest.approx(0.66)
    with pytest.raises(DonneesInvalides):
        ec1.cpi_dominante(0.8, 1.5)
    o = ouvrage(face_ouverte="gauche", rapport_ouvertures=3.0)
    m, _ = charges.charger(o)
    D = ec1.murs(o.programme.faite, 20)["D"]
    assert {c.nom.split("cpi ")[1].split(",  ")[0][:5] for c in m.cas if c.nom.startswith("Vent +X")} == {f"{0.9 * D:+.2f}".replace(".", ",")}


def test_combinaisons_pont_entretien_et_aplomb():
    m = ModeleStructure(cas=[CasCharge(id="G"), CasCharge(id="H", nature="Exploitation", categorie=combinaisons.TOITS), CasCharge(id="N", nature="Neige", categorie="Neige, altitude ≤ 1000 m"),
                             CasCharge(id="V", nom="Vent +X, essai", nature="Vent"), CasCharge(id="P1", nature="Exploitation", categorie=combinaisons.PONT), CasCharge(id="P2", nature="Exploitation", categorie=combinaisons.PONT)])
    c = combinaisons.generer(m)
    assert not any("H" in x.facteurs and {"N", "V"} & set(x.facteurs) for x in c) and any("H" in x.facteurs for x in c)
    assert not any({"P1", "P2"} <= set(x.facteurs) for x in c)
    assert {x.facteurs["P1"] for x in c if x.type == "ELU" and "P1" in x.facteurs} == {1.35}  # γ = 1,35 et ψ0 = 1
    m.cas += [CasCharge(id="G_AX", nature="Autre", categorie=combinaisons.APLOMB), CasCharge(id="G_AY", nature="Autre", categorie=combinaisons.APLOMB)]
    d = [x for x in combinaisons.generer(m) if x.type == "ELU"]
    avec = [x for x in d if "V" in x.facteurs]
    assert all(x.facteurs["G_AX"] == x.facteurs["G"] and "G_AY" not in x.facteurs for x in avec)  # dans le sens du vent
    seuls = [x.facteurs for x in d if set(x.facteurs) - {"G_AX", "G_AY"} == {"G"} and x.facteurs["G"] == 1.35]
    assert sorted(tuple(sorted((k, v) for k, v in f.items() if k != "G")) for f in seuls) == [(("G_AX", -1.35),), (("G_AX", 1.35),), (("G_AY", -1.35),), (("G_AY", 1.35),)]
    assert not any("_A" in k for x in combinaisons.generer(m) if x.type == "ELS" for k in x.facteurs)


def test_resolution_groupee_identique_a_la_resolution_une_par_une():
    m, _ = charges.charger(ouvrage())
    m.combinaisons = combinaisons.generer(m)
    a = construire(m, P, M, 1)
    souples = {b.id for b in m.barres if b.traction_seule}
    f = {c.id: np.array([c.facteurs.get(x, 0.0) for x in a.cas]) for c in m.combinaisons[::11]}
    g = nl.premier_ordre(a, f, souples)
    for i, c in f.items():
        e = nl.combinaison(a, c, False, souples)
        assert sorted(e.inactives) == sorted(g[i].inactives)
        assert np.abs(e.extremites - g[i].extremites).max() < 1e-8 * np.abs(e.extremites).max()


def test_barre_detendue_ne_pousse_pas_en_se_dilatant():
    """Un tirant entre deux points fixes, chauffé : il se détend, et ses appuis ne reçoivent plus que son poids (nul ici)."""
    m = ModeleStructure(points=[Point(id="A", x=0), Point(id="B", x=4), Point(id="C", x=4, z=3)], barres=[Barre(id="T", i="A", j="B", profil="L60X60X6", materiau="S235", traction_seule=True), Barre(id="P", i="B", j="C", profil="HEA100", materiau="S235")],
                        appuis=[Appui(point=p, bloques=APPUIS_USUELS["Encastrement"]) for p in "AC"], cas=[CasCharge(id="G"), CasCharge(id="T1", nature="Thermique")],
                        charges_barres=[ChargeBarre(cas="T1", barre="T", genre="thermique", q1=50)], combinaisons=[Combinaison(id="C", origine="essai", facteurs={"T1": 1})])
    r = analyser(m, P, M)
    assert np.abs(r.reactions_noeuds("C")).max() < 1e-3


def test_alpha_critique_par_la_souplesse_laterale():
    """Formule (5.2) contre valeurs propres, sur un portique à étage unique où seul le mode à nœuds déplaçables compte."""
    H, L = 5.0, 8.0
    m = ModeleStructure(type_analyse="plan", points=[Point(id="A", x=0), Point(id="B", x=0, z=H), Point(id="C", x=L, z=H), Point(id="D", x=L)],
                        barres=[Barre(id="p1", i="A", j="B", profil="HEA200", materiau="S235"), Barre(id="t", i="B", j="C", profil="IPE600", materiau="S235"), Barre(id="p2", i="D", j="C", profil="HEA200", materiau="S235")],
                        appuis=[Appui(point=p, bloques=APPUIS_USUELS["Encastrement"]) for p in "AD"], cas=[CasCharge(id="G")], charges_points=[ChargePoint(cas="G", point=p, fz=-300) for p in "BC"],
                        combinaisons=[Combinaison(id="E", origine="essai", facteurs={"G": 1})])
    m.options.charge_critique = True
    exact = analyser(m, P, M).complements["alpha_cr"]["E"]
    a = construire(m, P, M, 1)
    f = np.zeros((1, len(a.noeuds), 3))
    for p in "BC":
        f[0, a.noeud_du_point[p], 0] = 300
    d = np.abs(nl.deplacements_unitaires(a, f)[0, :, 0]).max()
    assert H / d == pytest.approx(exact, rel=0.25) and H / d > 0.8 * exact


@pytest.fixture(scope="module")
def petite():
    return atelier.concevoir(Programme(**PETIT), P, M, F)


def test_dimensionnement_complet(petite):
    c = petite
    assert c.abouti and all(x.satisfait for x in c.criteres)
    assert {z.etat for z in c.verification.values()} == {"Contrôles satisfaits"}
    assert c.masse == pytest.approx(sum(c.modele.longueur(b) * P[b.profil]["masse"]["valeur"] for b in c.modele.barres))
    assert min(6 * 10 / float(x.detail.split("= ")[1].split(" ")[0]) for x in c.criteres if x.code.startswith("alpha")) <= 60
    # contre-épreuve : tous les vents, toutes les combinaisons, sans aucune présélection
    d = Dimensionneur(c.programme, P, M, F)
    d._charger_modele(True)
    m = d.poser(d.m, c.programme.profils)
    d._aplomb(m)
    m.combinaisons = combinaisons.generer(m, limite=40000)
    assert len(m.combinaisons) == c.combinaisons_etudiees
    v = verifier_modele(m, analyser(m, P, M), P, M)
    assert max(z.taux for z in v.values()) == pytest.approx(max(z.taux for z in c.verification.values()), rel=0.01)
    assert all(z.taux <= 1 + 1e-9 for z in v.values())


def test_un_profil_plus_leger_ne_conviendrait_pas(petite):
    """Le poteau et l'arbalétrier retenus sont utiles : descendre d'un cran l'arbalétrier, ou les deux, fait échouer un contrôle, assemblages et rigidités compris."""
    p = petite.programme.model_copy(update={"familles": {}})
    plus_leger = {}
    for r in ("Poteaux", "Arbalétriers"):
        fam = F[p.profils[r]]
        cs = sorted((k for k in P if F[k] == fam), key=lambda k: P[k]["masse"]["valeur"])
        i = cs.index(p.profils[r])
        plus_leger[r] = cs[max(0, i - 1)]
    for essai in (plus_leger, {"Arbalétriers": plus_leger["Arbalétriers"]}):
        q = p.model_copy(update={"profils": {**p.profils, **essai}})
        c = atelier.concevoir(q, P, M, F, imposes=set(q.profils))
        assert not c.abouti, (essai, petite.programme.profils)


def test_tous_les_bouts_ont_un_assemblage(petite):
    a = petite.attaches
    assert not a.non_definis and petite.modele.assemblages
    assert {x.etat for x in a.verification.values()} <= {"Contrôles satisfaits", "Incomplet", "Partiel"}
    for x in a.verification.values():
        # « Partiel » n'est admis que pour les méthodes hors norme connues (0.17.1, D23 : deux moments ; 0.17.2, D22, D32, D44 : âme sous un plat, attaches proches, platine prolongée),
        # tous les autres contrôles étant satisfaits ; et aucune d'elles ne donne jamais « Contrôles satisfaits »
        prolongee = any(z.libelle.startswith("Platine prolongée") for z in x.controles)
        assert (x.etat == "Partiel") <= (set() < {z.code for z in x.controles if z.etat == "partiel"} <= ({"soudure", "paroi_support"} if prolongee else {"moment_biaxial", "paroi_normale", "paroi_groupe"}) and all(z.etat in ("partiel", "satisfait", "non_applicable") for z in x.controles))
        assert not (x.etat == "Contrôles satisfaits" and (prolongee or any((z.code == "moment_biaxial" or z.article.startswith("hors EN 1993-1-8")) and z.taux is not None for z in x.controles)))
        if x.etat == "Incomplet":  # fondations non décrites dans ce programme : seul l'ancrage dans le béton reste à justifier
            assert {z.code for z in x.controles if z.etat == "non_traite"} <= {"ancrage", "ancrage_V"}
    from charpente.detail.pieces import Constructeur

    d = Constructeur(petite.modele, P).construire()
    assert not [x for x in d.anomalies if "longueur" in x]


def test_recul_du_bout_selon_les_semelles_du_support():
    """La barre s'arrête à 10 mm de l'âme, avant les congés, ou hors des semelles, selon la place."""
    from charpente.conception.attaches import _recul

    m = ModeleStructure(points=[Point(id="A", x=0), Point(id="B", x=0, z=6), Point(id="C", x=0, z=3), Point(id="D", x=0, y=5, z=3)], barres=[Barre(id="P", i="A", j="B", profil="HEA280", materiau="S235"),
                        Barre(id="L", i="C", j="D", profil="IPE200", materiau="S235", angle=90)])
    r = {n: _recul(m, m.barre("L"), m.barre("P"), section_du_catalogue(n, P[n]), section_du_catalogue("HEA280", P["HEA280"]), "ame") for n in ("IPE160", "IPE200", "IPE300")}
    assert r == {"IPE160": 10.0, "IPE200": 30.0, "IPE300": 150.0}  # 196 mm entre congés, 244 mm entre semelles


def test_profil_impose_et_programme_impossible():
    c = dimensionner(Programme(**{**PETIT, "profils": {"Pannes": "IPE200"}}), P, M, F, imposes={"Pannes"})
    assert {b.profil for b in c.modele.barres if b.groupe == "Pannes"} == {"IPE200"}
    with pytest.raises(DonneesInvalides, match="origine"):
        batiment.generer(Programme(**{**PETIT, "origine_site": ""}))
    with pytest.raises(DonneesInvalides, match="poteau principal"):
        batiment.generer(Programme(**{**PETIT, "ouvertures": [Ouverture(face="gauche", axe=5, largeur=2, hauteur=2)]}))
    faible = dimensionner(Programme(**{**PETIT, "familles": {"Arbalétriers": ["IPE"]}, "profils": {"Arbalétriers": "IPE80"}}), P, M, F, imposes={"Arbalétriers"})
    assert not faible.abouti and faible.anomalies


def test_variantes_comparees_sans_en_designer_une(petite):
    vs = [atelier.Variante("Base", petite.programme, petite), atelier.Variante("Impossible", petite.programme, erreur="essai")]
    atelier.mesurer(vs[0])
    v = atelier.Variante("Autre", petite.programme, petite)
    atelier.mesurer(v)
    v.mesures = {**v.mesures, "masse": v.mesures["masse"] * 0.8, "assemblages": v.mesures["assemblages"] * 2}
    vs.append(v)
    atelier.commenter(vs)
    assert any(x.startswith("Masse") for x in v.avantages) and any(x.startswith("Assemblages") for x in v.inconvenients)
    assert vs[1].inconvenients and not vs[1].avantages
    assert {x.nom for x in atelier.variantes_proposees(Programme(**BASE))} >= {"Projet de base", "8 portiques", "6 portiques", "Pieds encastrés", "Fermes en treillis"}


# ------------------------------------------------------------------------------------------ nouvelles règles d'assemblage


def _s(nom, acier="S355"):
    s = section_du_catalogue(nom, P[nom])
    return s, acier_du_catalogue(acier, M[acier], s.t_max)


def test_plat_d_ame_avec_effort_normal():
    s, a = _s("IPE300")
    p = ea.PlatAme(170, 80, 10, 3, 1, 35, 50, 0, 50, 35, 35, ea.Boulon(20), 5, a)
    k = ec.Coefficients()
    c = {z.code: z for z in ea.plat_ame(p, s, a, k, 60e3, 40e3)}
    # à la main : I = 2·50² ; Fhor = V·z·y/I + N/3 ; Fver = V/3
    hor, ver = 60e3 * 50 * 50 / 5000 + 40e3 / 3, 20e3
    assert c["boulons"].taux == pytest.approx(math.hypot(hor, ver) / (0.6 * 800 * 245 / 1.25))
    W, A = 10 * 170**2 / 6, 1700
    assert c["plat_flexion"].taux == pytest.approx(60e3 * 50 / (W * 355) + 40e3 / (A * 355))
    veff1 = a.fu * 10 * 2 * (50 - 22) / 1.25 + 355 * 2 * 10 * (35 - 11) / math.sqrt(3)
    veff2 = 0.5 * a.fu * 10 * (35 - 11) / 1.25 + 355 * 10 * (2 * 28 + 35 - 11) / math.sqrt(3)
    assert c["plat_bloc_N"].taux == pytest.approx(40e3 / veff1 + 60e3 / veff2)
    sans = {z.code for z in ea.plat_ame(p, s, a, k, 60e3)}
    assert "plat_bloc_N" not in sans and "plat_flambement" in {z.code for z in ea.plat_ame(p, s, a, k, 60e3, -40e3)}


def test_noeud_de_tubes_carres():
    s1, a = _s("SHS60X60X4H")
    s0, a0 = _s("SHS100X100X6H")
    k = ec.Coefficients()
    sin = math.sin(math.radians(45))
    c = {z.code: z for z in ea.noeud_tube(s1, a, s0, a0, sin, -0.6, k, -80e3, 6)}
    b, kn = 0.6, min(1, 1.3 - 0.4 * 0.6 / 0.6)
    R = kn * 355 * 36 / ((1 - b) * sin) * (2 * b / sin + 4 * math.sqrt(1 - b))
    assert c["face"].taux == pytest.approx(80e3 / R)
    be = min(60, 10 / (100 / 6) * 355 * 6 / (355 * 4) * 60)
    assert c["barre"].taux == pytest.approx(80e3 / (355 * 4 * (2 * 60 - 16 + 2 * be)))
    assert c["domaine"].taux <= 1
    with pytest.raises(DonneesInvalides):
        ea.noeud_tube(*_s("IPE100"), s0, a0, sin, 0, k, 1e3, 4)


def test_encastrement_avec_effort_normal():
    s, a = _s("IPE300", "S235")
    hea, _ = _s("HEA200", "S235")
    from charpente.structure.assemblages import proposer

    q = proposer("encastrement", s, hea, 20)
    p = ea.PlatineEncastrement(q["bp"], q["hp"], q["tp"], q["u"], [q[f"r{i}"] for i in range(1, 7) if q[f"r{i}"]], q["w"], ea.Boulon(20), q["af"], q["aw"], a)
    k, col = ec.Coefficients(), ea.Poteau(hea, a, 1.0)
    N = -0.1 * s.c.A * a.fy
    c = {z.code: z for z in ea.verifier_encastrement(p, s, a, col, k, 30e6, 20e3, N)}
    r = ea.encastrement(p, s, a, col, k)
    NR = 2 * min(v for n, v in r.composants.items() if "anneau" not in n)
    assert c["moment_normal"].taux == pytest.approx(30e6 / r.MRd + abs(N) / min(NR, s.c.A * a.fy))
    assert "moment_normal" not in {z.code for z in ea.verifier_encastrement(p, s, a, col, k, 30e6, 20e3, 0.04 * s.c.A * a.fy)}


# ------------------------------------------------------------------------------------------ annexe nationale et référentiels


def test_annexe_nationale_appliquee_et_signalee():
    from charpente.normes.referentiels import Annexe

    a = Annexe(nom="Annexe d'essai", valeurs={"gamma_m1": 1.1, "gamma_q": 1.6, "ce": 0.8, "phi0": 1 / 300}, psi={"Vent": (0.5, 0.2, 0.0)})
    assert "NON CONFIRMÉE" in a.avertissement() and "NON CONFIRMÉE" in Annexe().avertissement()
    assert "NON" not in Annexe(nom="NA", par="Ingénieur", confirmee=True).avertissement()
    o = ouvrage(annexe=a)
    assert o.modele.reglages.gamma_m1 == 1.1 and "Annexe d'essai" in o.modele.reglages.origine
    m, _ = charges.charger(o)
    assert charges.resultante(m, "N1")[2] == pytest.approx(-0.8 * 0.45 * 0.8 * 600)
    c = combinaisons.generer(m)
    assert {x.facteurs["N1"] for x in c if x.type == "ELU" and "N1" in x.facteurs} == {1.6, 0.8} and "Annexe d'essai" in c[0].origine
    assert {x.facteurs["V1"] for x in c if x.type == "ELU" and "V1" in x.facteurs} == {1.6, 0.8}
    with pytest.raises(ValueError):
        Annexe(valeurs={"gamma_m0": 3})
    with pytest.raises(ValueError):
        Annexe(confirmee=True)


def test_domaines_non_realises_refusent_de_calculer():
    from charpente.normes import referentiels as rf

    for d in rf.DOMAINES.values():
        if d.statut == rf.NON_REALISE:
            assert d.calcul is None
            with pytest.raises(DonneesInvalides, match="aucun calcul"):
                rf.calculer(d.cle)
    assert {"cm66", "nv65", "fatigue", "incendie"} == {d.cle for d in rf.DOMAINES.values() if d.statut == rf.NON_REALISE}  # séisme et ancrages sont programmés, leur statut ne le disait pas
