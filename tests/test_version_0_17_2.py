"""Version 0.17.2 : méthodes hors norme des attaches annoncées « Partiel » (D22, D32, D44), réglage visible (D69), défaut en arc introduit dans l'analyse (D64).

Références : solutions fermées de la barre comprimée et fléchie écrites ici, et OpenSees avec des poteaux réellement courbés (outils/validation/defaut_arc_opensees.py)."""

import math

import numpy as np
import pytest

from charpente.domaine.qualification import PARTIEL, etat_global
from charpente.normes import ec3_assemblages as ea
from charpente.normes import ec3_barres as ec
from charpente.normes.referentiels import Annexe
from charpente.sections import bibliotheque as bib
from charpente.structure import nonlineaire as nl
from charpente.structure.analytique import construire
from charpente.structure.imperfections import Introduction
from charpente.structure.modele import Appui, Barre, CasCharge, ChargeBarre, ChargePoint, Combinaison, ModeleStructure, OptionsAnalyse, Point
from charpente.structure.resultats import ResultatAnalyse, analyser
from charpente.structure.verification import section_du_catalogue, verifier_modele

P = {x["cle"]: x["caracteristiques"] for x in bib.lignes()}
M = {x["cle"]: x["caracteristiques"] for x in bib.lignes_aciers()}
S355, K = ec.Acier("S355", 355, 510, 210000, 81000), ec.Coefficients()
TOUS = ["dx", "dy", "dz", "rx", "ry", "rz"]
HEA = section_du_catalogue("HEA200", P["HEA200"])


# ------------------------------------------------------------------ D22, D32, D44 : jamais « Contrôles satisfaits » par une méthode hors norme


def _plat():
    return ea.PlatAme(100, 90, 10, 2, 1, 25, 50, 0, 50, 40, 40, ea.Boulon(16, "8.8"), 5, S355)


@pytest.mark.parametrize("travers", [True, False, None])
def test_d22_ame_d_un_i_est_partielle(travers):
    cs = ea.paroi_plat(_plat(), HEA, S355, "ame", K, 5e3, 3e3, 0.1, travers)
    c = next(x for x in cs if x.code == "paroi_normale")
    assert c.taux < 1 and c.etat == "partiel" and "pas une vérification normative" in c.partiel and etat_global(cs) == PARTIEL
    fort = next(x for x in ea.paroi_plat(_plat(), HEA, S355, "ame", K, 5e3, 3000e3, 0.1, travers) if x.code == "paroi_normale")
    assert fort.taux > 1 and fort.etat == "non_satisfait"  # un échec reste un échec


def test_d22_les_controles_de_la_norme_restent_satisfaits():
    assert "partiel" not in {c.etat for c in ea.paroi_plat(_plat(), HEA, S355, "ame", K, 5e3, 0.0, 0.1, True)}  # sans effort perpendiculaire, la méthode hors norme ne sert pas
    assert "partiel" not in {c.etat for c in ea.paroi_plat(_plat(), HEA, S355, "aile", K, 5e3, 3e3, 0.1, False)}  # semelle : 6.2.6.2 et 6.2.6.3
    tube = section_du_catalogue("t", P[next(k for k in P if k.startswith("SHS") or k.startswith("RHS"))])
    assert "partiel" not in {c.etat for c in ea.paroi_plat(_plat(), tube, S355, "aile", K, 1e3, 1e3, 0.1, False)}  # tube : tableau 7.13


def test_d32_attaches_proches_et_d44_platine_prolongee():
    groupe = [(0.0, 200.0, 10.0, 2e3), (250.0, 200.0, 10.0, 2e3)]
    tube = section_du_catalogue("t", P[next(k for k in P if k.startswith("SHS") or k.startswith("RHS"))])
    for s in (HEA, tube):
        c = ea.paroi_groupe(groupe, s, S355, K, 0.1)
        assert c.taux < 1 and c.etat == "partiel"
    cs = ea.cordons_de_la_platine(HEA, S355, 5, 5, K, 5e3, 2e3, 150, False, 0.2, 15)
    assert len(cs) == 2 and {c.etat for c in cs} == {"partiel"} and all(c.taux < 1 for c in cs)
    assert next(c for c in ea.cordons_de_la_platine(HEA, S355, 5, 5, K, 5e3, 2e3, 150, False, 1.2, 15) if c.code == "soudure").etat == "non_satisfait"


# ------------------------------------------------------------------ D64 : le défaut lui-même


def _colonne(N, haut, arc=True, bas=TOUS, coupes=(), profil="HEA200", **options):
    """Poteau de 6 m, seul, comprimé par N kN ; `coupes` : points intermédiaires, la pièce étant saisie en plusieurs barres."""
    z = [0.0, *coupes, 6.0]
    pts = [Point(id=f"P{i}", x=0, z=v) for i, v in enumerate(z)]
    return ModeleStructure(type_analyse="espace", points=pts, cas=[CasCharge(id="Q")], barres=[Barre(id=f"B{i}", i=f"P{i}", j=f"P{i + 1}", profil=profil, materiau="S355") for i in range(len(z) - 1)],
                           appuis=[Appui(point="P0", bloques=bas), Appui(point=pts[-1].id, bloques=haut)], charges_points=[ChargePoint(cas="Q", point=pts[-1].id, fz=-N)],
                           combinaisons=[Combinaison(id="C1", facteurs={"Q": 1}, origine="essai"), Combinaison(id="S1", type="ELS", facteurs={"Q": 0.7}, origine="essai")],
                           options=OptionsAnalyse(second_ordre=True, defaut_arc=arc, **options))


def _encastre_articule(N, EI, L, e0):
    """Moment à l'encastrement d'une barre comprimée, encastrée à un bout, articulée à l'autre, sous la charge uniforme 8·N·e0/L² (Timoshenko et Gere, chapitre 1)."""
    u = L / 2 * math.sqrt(N / EI)
    khi, psi = 3 * (math.tan(u) - u) / u**3, 3 / (2 * u) * (1 / (2 * u) - 1 / math.tan(2 * u))
    return 8 * N * e0 / L**2 * L**2 / 8 * khi / psi


def _bi_encastre(N, EI, L, e0):
    u = L / 2 * math.sqrt(N / EI)
    return 8 * N * e0 / L**2 * (EI / N) * (1 - u / math.tan(u))


@pytest.mark.parametrize("haut, formule", [(["dx", "dy"], _encastre_articule), (["dx", "dy", "rx", "ry", "rz"], _bi_encastre)])
def test_d64_moment_retrouve_par_les_formules_fermees(haut, formule):
    """HEA 200 : h/b = 0,95, courbe c dans le plan faible, e0 = L/200 ; Iz = 1 336 cm⁴ des tables. N = 400 kN dépasse 0,25·Ncr,z = 192 kN, pas 0,25·Ncr,y = 531 kN."""
    N, L, EI = 400.0, 6.0, 210e6 * 1336e-8
    r = analyser(_colonne(N, haut), P, M)
    assert r.sources("ELU") == ["C1", "C1, arc +, plan faible", "C1, arc −, plan faible"] and r.sources("ELS") == ["S1"]
    assert r.complements["defaut_arc"] == {"C1": {"z": {"B0": [6.0, pytest.approx(0.03)]}}}
    attendu = formule(N, EI, L, L / 200)
    pied = [r._combiner(s)[1][r._t["B0"][0], 5] for s in r.sources("ELU")]
    assert pied[0] == pytest.approx(0, abs=1e-6) and pied[1] == pytest.approx(-pied[2]) and abs(pied[1]) == pytest.approx(attendu, rel=0.005)
    for s in r.sources("ELU"):  # charges en équilibre à elles seules : la réaction verticale reste N, les horizontales se compensent
        R = r.reactions_noeuds(s).sum(axis=0)
        assert R[:3] == pytest.approx([0, 0, N], abs=1e-6 * N)


def test_d64_portique_compare_a_opensees():
    """Poteaux réellement paraboliques, éléments corotationnels. Écart admis : 2 % du plus grand moment."""
    ref = {"C1": (15.305, 2.972, -11.606, 15.277, 2.969, -11.599), "C1, arc +, plan fort": (21.755, -6.564, 1.476, 21.724, -6.559, 1.478), "C1, arc −, plan fort": (9.037, 12.412, -24.653, 8.649, 12.593, -24.711)}
    b = [Barre(id=i, i=x, j=y, profil="HEA200", materiau="S355") for i, x, y in (("G", "A", "B"), ("T", "B", "C"), ("R", "D", "C"))]
    m = ModeleStructure(type_analyse="plan", points=[Point(id="A", x=0), Point(id="B", x=0, z=6), Point(id="C", x=8, z=6), Point(id="D", x=8)], cas=[CasCharge(id="Q")], barres=b,
                        appuis=[Appui(point="A", bloques=TOUS), Appui(point="D", bloques=TOUS)], charges_points=[ChargePoint(cas="Q", point="B", fx=5, fz=-700), ChargePoint(cas="Q", point="C", fz=-700)],
                        combinaisons=[Combinaison(id="C1", facteurs={"Q": 1}, origine="essai")], options=OptionsAnalyse(second_ordre=True, defaut_arc=True))
    r = analyser(m, P, M)
    assert set(r.sources("ELU")) == set(ref)
    for s, attendu in ref.items():
        e = r._combiner(s)[1]
        obtenu = [x for k in "GR" for t in [r._t[k]] for x in (-e[t[0], 4], -e[t[2], 4], e[t[-1], 10])]
        assert obtenu == pytest.approx(attendu, abs=0.02 * 24.7)


def test_d64_barre_qui_l_exige_devient_verifiable():
    for arc in (True, False):
        m = _colonne(400, ["dx", "dy"], arc)
        r = analyser(m, P, M)
        v = verifier_modele(m, r, P, M)["B0"]
        c = next(c for c in v.controles if c.code == "defaut_en_arc")
        assert (c.remplie, v.etat == "Incomplet") == (arc, not arc) and ("e0 = L/200" in c.motif if arc else "Défaut en arc »" in c.motif), c.motif
        if arc:
            avec = v.taux
    assert avec > v.taux  # le moment du défaut s'ajoute : jamais plus favorable


def test_d64_piece_coupee_par_la_saisie():
    """Une barre saisie en trois morceaux reçoit le même défaut, sur sa longueur entière."""
    entier, coupe = (analyser(_colonne(400, ["dx", "dy"], coupes=c), P, M) for c in ((), (2.0, 3.7)))
    d = coupe.complements["defaut_arc"]["C1"]["z"]
    assert set(d) == {"B0", "B1", "B2"} and all(x == [pytest.approx(6.0), pytest.approx(0.03)] for x in d.values())
    pied = lambda r: r._combiner("C1, arc +, plan faible")[1][r._t["B0"][0], 5]  # noqa: E731
    assert pied(coupe) == pytest.approx(pied(entier), rel=1e-3)


def test_d64_ce_qui_n_exige_rien_ne_change_pas():
    for m in (_colonne(150, ["dx", "dy"]), _colonne(-400, ["dx", "dy"]), _colonne(400, ["dx", "dy"], bas=["dx", "dy", "dz", "rz"])):  # peu comprimé, tendu, articulé aux deux bouts
        r = analyser(m, P, M)
        assert r.sources("ELU") == ["C1"] and r.complements["defaut_arc"] == {} and "aucune barre traitée ne l'exige" in r.hypotheses[-1]
        m.options.defaut_arc = False
        s = analyser(m, P, M)
        assert np.array_equal(r.extremites, s.extremites) and "defaut_arc" not in s.complements


def test_d64_cornieres_annoncees_non_traitees():
    nom = next(k for k in P if k.startswith("L") and section_du_catalogue(k, P[k]).c.A > 1500)
    m = _colonne(60, ["dx", "dy"], profil=nom)
    r = analyser(m, P, M)
    c = next(c for c in verifier_modele(m, r, P, M)["B0"].controles if c.code == "defaut_en_arc")
    assert r.complements["defaut_arc"] == {} and c.etat == "non_traite" and "cornière" in c.motif


def test_d64_valeur_de_l_annexe_nationale():
    m = _colonne(400, ["dx", "dy"])
    avant = m.empreinte_analyse()
    m.annexe = Annexe(nom="Essai", valeurs={"e0_c": 1 / 100})
    assert m.empreinte_analyse() != avant and analyser(m, P, M).complements["defaut_arc"]["C1"]["z"]["B0"][1] == pytest.approx(0.06)


def test_d64_option_eteinte_ne_perime_aucun_ancien_projet():
    m = _colonne(400, ["dx", "dy"], False)
    d = m.model_dump(mode="json")
    d["options"].pop("defaut_arc")  # projet d'avant la 0.17.2
    d["options"].pop("grands_deplacements")  # et d'avant la 0.18.0
    assert d.pop("phases") == [] and d.pop("seisme") is None  # et d'avant la 0.19.0
    assert d.pop("panneaux") == d.pop("charges_panneaux") == []  # et d'avant la 0.20.0
    assert d.pop("surfaces") == []  # et d'avant la 0.21.0
    assert d.pop("groupes_charges") == d.pop("incompatibles") == d.pop("independances") == []  # et d'avant la 0.23.0
    assert d["annexe"].pop("expression") == "6.10" and d["annexe"].pop("accident") == "psi1"
    assert [d["cas"][0].pop(k) for k in ("groupe", "avec")] == ["", ""] and [d["charges_points"][0].pop(k) for k in ("libelle", "origine", "source")] == ["", "", ""]
    assert d.pop("batiment") is None  # et d'avant la 0.24.0
    assert d.pop("equipements") == d.pop("variantes") == [] and [d["cas"][0].pop(k) for k in ("famille", "source_distincte")] == ["", False]  # et d'avant la 0.25.0
    assert d["cas"][0].pop("genere") == ""  # et d'avant la 0.26.0
    for b in d["barres"]:
        for k in ("cable", "tension_pose", "surlongueur"):
            b.pop(k)
    import hashlib
    import json

    assert m.empreinte() == hashlib.sha256(json.dumps(d, sort_keys=True).encode()).hexdigest()
    assert m.empreinte() == "2c3dde9ebb0153aa762659c18080d4f12bdad3f03733a669da4b4bb4c6fa3575"  # calculée par la 0.22.0 elle-même
    n = ModeleStructure.model_validate(d)
    assert not n.options.defaut_arc and n.empreinte_analyse() == m.empreinte_analyse()
    m.options.defaut_arc = True
    assert m.empreinte_analyse() != n.empreinte_analyse()


def test_d64_charges_en_equilibre_dans_l_espace_avec_bras_rigides():
    """Barre inclinée, tournée, décalée de ses points : résultante et moment des charges équivalentes nuls, moment N·e0 au milieu."""
    m = _colonne(400, TOUS[:2] + TOUS[3:])
    m.points[1] = Point(id="P1", x=2, y=1.5, z=5)
    m.barres[0] = Barre(id="B0", i="P0", j="P1", profil="HEA200", materiau="S355", angle=25, decalage_y=60, decalage_z=-90)
    m.options.excentricites = True
    a, i = construire(m, P, M, nl.DIVISIONS), Introduction(m, P, M)
    for axe in "yz":
        d, liste, suite = i._troncons(m.barres[0], axe)
        (_, _, _, p0, p1), = liste
        L = math.dist(m.points[0].xyz, m.points[1].xyz)
        f, q, t, _ = i._charges(a, p0, p1, d, L, 400.0, 0.03, suite)
        x = a.noeuds
        milieux = (x[a.connexion[:, 0]] + x[a.connexion[:, 1]]) / 2 + a.excentre
        F = np.einsum("tji,tj->ti", a.rotation, q[:, :, 0]) * a.longueur[:, None]
        assert len(t) == nl.DIVISIONS and F.sum(axis=0) + f[:, :3].sum(axis=0) == pytest.approx(np.zeros(3), abs=1e-9)
        assert np.cross(milieux, F).sum(axis=0) + np.cross(x, f[:, :3]).sum(axis=0) + f[:, 3:].sum(axis=0) == pytest.approx(np.zeros(3), abs=1e-9)
        assert np.linalg.norm(F, axis=1).sum() * L / 8 == pytest.approx(400 * 0.03)


def test_d64_sens_de_la_deformee_et_enregistrement():
    """Deux poteaux que le vent ploie en sens contraires : une variante de plus, où chacun est courbé du côté où il fléchit. Puis aller et retour du fichier de résultats."""
    q = [ChargeBarre(cas="Q", barre=b, direction="x", repere="global", q1=s) for b, s in (("G", 2.0), ("R", -2.0))]
    m = ModeleStructure(type_analyse="espace", points=[Point(id=i, x=x, z=z) for i, x, z in (("A", 0, 0), ("B", 0, 6), ("D", 8, 0), ("C", 8, 6))], cas=[CasCharge(id="Q")],
                        barres=[Barre(id=i, i=x, j=y, profil="HEA200", materiau="S355") for i, x, y in (("G", "A", "B"), ("R", "D", "C"))], charges_barres=q,
                        appuis=[Appui(point=x, bloques=TOUS) for x in "AD"] + [Appui(point=x, bloques=["dx", "dy"]) for x in "BC"], charges_points=[ChargePoint(cas="Q", point=x, fz=-800) for x in "BC"],
                        combinaisons=[Combinaison(id="C1", facteurs={"Q": 1}, origine="essai")], options=OptionsAnalyse(second_ordre=True, defaut_arc=True, charge_critique=True))
    r = analyser(m, P, M)
    fort = [s for s in r.sources("ELU") if s.endswith("plan fort")]
    assert len(fort) == 3
    f = {s: [r.fleches(b, [s])["fleche_z"].valeur for b in "GR"] for s in ["C1", *fort]}
    base, suit = np.abs(f["C1"]), np.abs(f["C1, arc suivant la déformée, plan fort"])
    assert (suit > base).all() and np.allclose(suit[0], suit[1]) and set(r.complements["alpha_cr"]) == {"C1"}
    s = ResultatAnalyse.depuis_json(r.en_json())
    va, vb = (verifier_modele(m, x, P, M) for x in (r, s))
    assert [x.taux for x in va.values()] == pytest.approx([x.taux for x in vb.values()]) and all(next(c for c in x.controles if c.code == "defaut_en_arc").remplie for x in vb.values())
