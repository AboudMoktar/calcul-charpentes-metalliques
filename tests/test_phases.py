"""Calcul par phases et par parties : solutions à la main, superposition d'analyses ordinaires, structures entières."""

import gzip
import json
from pathlib import Path

import numpy as np
import pytest
from test_structure import ART, EI, ENC, MATERIAUX, SECTIONS, calc, extremes, modele

from charpente.domaine.erreurs import DonneesInvalides
from charpente.structure import parties
from charpente.structure.modele import Appui, Barre, CasCharge, ChargeBarre, ChargePoint, Combinaison, ModeleStructure, Phase, Point
from charpente.structure.resultats import ResultatAnalyse, analyser
from charpente.structure.solveur import Instabilite

COMBIS = [dict(id="E", facteurs={"G": 1.35, "Q": 1.5}), dict(id="S", type="ELS", facteurs={"G": 1, "Q": 1})]
Q, L = 10.0, 6.0


def _continue(phases):
    m = modele({"A": (0, 0), "B": (L, 0), "C": (2 * L, 0)}, [("1", "A", "B"), ("2", "B", "C")], {"A": ["dx", "dz"], "B": ["dz"], "C": ["dz"]},
               [dict(cas="G", barre="1", q1=-Q), dict(cas="G", barre="2", q1=-Q), dict(cas="Q", barre="1", q1=-Q), dict(cas="Q", barre="2", q1=-Q)], cas=("G", "Q"), combis=COMBIS)
    m.phases = phases
    return m


def test_poutre_posee_travee_par_travee():
    """La première travée porte seule sa charge : q·L²/8, sans moment sur l'appui. La seconde, posée ensuite, charge les deux : moment d'une seule travée chargée, q·L²/16 sur l'appui."""
    r = calc(_continue([Phase(id="P1", barres=["1"], cas=["G"])]))
    assert extremes(r, "1", "P1")["My"] == pytest.approx((0, 1.35 * Q * L**2 / 8), abs=1e-9)
    x = r.efforts("G", "1")
    assert x["My"][-1] == pytest.approx(-Q * L**2 / 16) and x["My"][np.argmin(abs(x["x"] - L / 2))] == pytest.approx(Q * L**2 / 8 - Q * L**2 / 32)
    assert extremes(r, "1", "Q")["My"][0] == pytest.approx(-Q * L**2 / 8)  # exploitation : sur la poutre continue
    assert extremes(r, "1", "E")["My"][0] == pytest.approx(-(1.35 / 16 + 1.5 / 8) * Q * L**2)


def _etayee(phases):
    m = modele({"A": (0, 0), "M": (L / 2, 0), "C": (L, 0)}, [("1", "A", "C")], {"A": ["dx", "dz"], "M": ["dz"], "C": ["dz"]}, [dict(cas="G", barre="1", q1=-Q), dict(cas="Q", barre="1", q1=-Q)], cas=("G", "Q"), combis=COMBIS)
    m.phases = phases
    return m


def test_etai_retire():
    """Poutre étayée au milieu, puis désétayée : la charge permanente retrouve la poutre simple, moment et flèche ; l'exploitation n'a jamais connu l'étai. L'état provisoire est celui de la poutre à trois appuis."""
    r = calc(_etayee([Phase(id="P1", barres=["1"], cas=["G"]), Phase(id="P2", appuis_retires=["M"])]))
    for c in "GQ":
        assert extremes(r, "1", c)["My"][1] == pytest.approx(Q * L**2 / 8)
        assert abs(r.fleches("1", [c])["fleche_z"].valeur) == pytest.approx(5 * Q * L**4 / 384 / EI, rel=1e-6)
    assert extremes(r, "1", "P1")["My"][0] == pytest.approx(-1.35 * Q * (L / 2) ** 2 / 8)
    assert r.reactions_noeuds("P1")[r.points.index("M")][2] == pytest.approx(1.35 * 1.25 * Q * L / 2) and r.reactions_noeuds("G")[r.points.index("M")][2] == 0


def test_etai_en_barre_retiree_comme_un_appui_qui_cede():
    """Portique dont la traverse est tenue par un étai incliné, retiré ensuite. Même résultat que la superposition de deux analyses ordinaires : avec l'étai sous G, puis sans lui sous les efforts qu'il rendait."""
    pts = {"A": (0, 0), "B": (0, 4), "C": (8, 4), "D": (8, 0), "M": (3, 4), "P": (4.5, 0)}
    bs = [("P1", "A", "B"), ("T", "B", "C"), ("P2", "D", "C"), dict(id="E", i="P", j="M", profil="T", relache_i=["My"])]
    ch = [dict(cas="G", barre="T", q1=-20), dict(cas="G", barre="E", q1=-1.5)]
    ap = {"A": ART, "D": ENC, "P": ART}
    combi = [dict(id="E1", facteurs={"G": 1.0})]
    m = modele(pts, bs, ap, ch, combis=combi)
    m.phases = [Phase(id="F1", barres=["P1", "T", "P2", "E"], cas=["G"]), Phase(id="F2", retirees=["E"])]
    r = calc(m)
    avec = calc(modele(pts, bs, ap, ch, combis=combi))
    t = avec._t["E"]
    e = avec.extremites[0, t[-1]]
    f = avec.rotation[t[-1]].T @ e[6:9]
    sans = calc(modele({k: v for k, v in pts.items() if k != "P"}, bs[:3], {"A": ART, "D": ENC}, [], [dict(point="M", fx=f[0], fz=f[2], my=(avec.rotation[t[-1]].T @ e[9:])[1])], combis=combi))
    for b in ("P1", "T", "P2"):
        x, y, z = (q.efforts("G", b, 7) for q in (r, avec, sans))
        for k in ("N", "Vz", "My"):
            assert np.interp(x["x"], y["x"], y[k])[[0, -1]] + np.interp(x["x"], z["x"], z[k])[[0, -1]] == pytest.approx(x[k][[0, -1]], abs=1e-8)
    assert np.abs(r.extremites[0, r._t["E"]]).max() == 0 and np.abs(r.reactions_noeuds("G")[r.points.index("P")]).max() == 0
    assert r.reactions_noeuds("G")[:, 2].sum() == pytest.approx(160)  # le poids de l'étai est parti avec lui
    assert r.deplacement_noeuds("G")[r.points.index("M")] == pytest.approx(avec.deplacement_noeuds("G")[avec.points.index("M")] + sans.deplacement_noeuds("G")[sans.points.index("M")], abs=1e-12)


def test_le_poids_agit_a_la_pose():
    """Deux poteaux superposés : le premier porte son poids, puis celui du second. Une barre posée plus tard n'est pas comprimée par ce qui précède."""
    m = modele({"A": (0, 0), "B": (0, 3), "C": (0, 6)}, [("1", "A", "B"), ("2", "B", "C")], {"A": ENC}, noeuds=[dict(point="B", fz=-50)], combis=[dict(id="E", facteurs={"G": 1.0})])
    m.cas[0].poids_propre = True
    m.phases = [Phase(id="F1", barres=["1"], cas=["G"])]
    r = calc(m)
    p = 40 * 9.81 / 1000
    assert extremes(r, "1", "F1")["N"][0] == pytest.approx(-1.35 * (50 + 3 * p)) and extremes(r, "1", "E")["N"][0] == pytest.approx(-(50 + 6 * p)) and extremes(r, "2", "E")["N"][0] == pytest.approx(-3 * p)
    u = r.deplacement_noeuds("G")[:, 2]
    ea = 210e6 * 50e-4
    B = -(50 * 3 + p * 9 / 2 + 3 * p * 3) / ea
    assert u[r.points.index("B")] == pytest.approx(B) and u[r.points.index("C")] == pytest.approx(-(3 * p * 3 + p * 9 / 2) / ea)  # le sommet ne compte que ce qui suit sa pose


def test_tout_pose_d_un_coup_ne_change_rien():
    a = calc(_continue([]))
    b = calc(_continue([Phase(id="F1", barres=["1", "2"], cas=["G", "Q"])]))
    for c in ("G", "Q", "E", "S"):
        for x in "12":
            assert extremes(b, x, c)["My"] == pytest.approx(extremes(a, x, c)["My"], abs=1e-9)
    assert b.sources("ELU") == ["E", "F1"] and "phases" not in a.complements


def test_charge_critique_de_l_etat_provisoire():
    """Un poteau sans sa tête tenue flambe quatre fois plus tôt que l'ouvrage terminé, et c'est l'état provisoire qui le dit."""
    m = modele({"A": (0, 0), "B": (0, 5), "C": (5, 5)}, [("P", "A", "B"), dict(id="T", i="B", j="C", relache_i=["My"])], {"A": ENC, "C": ["dx", "dz"]}, noeuds=[dict(point="B", fz=-100)], combis=[dict(id="E", facteurs={"G": 1.35})])
    m.phases = [Phase(id="F1", barres=["P"], cas=["G"])]
    m.options.charge_critique = True
    c = calc(m).complements["alpha_cr"]
    assert c["F1"] * 135 == pytest.approx(np.pi**2 * EI / 100, rel=5e-3) and c["E"] > 7.9 * c["F1"]  # (2 / 0,699)² = 8,2


@pytest.mark.parametrize("phases,texte", [
    ([Phase(id="F", barres=["9"])], "n'existe pas"), ([Phase(id="F", barres=["1"]), Phase(id="H", barres=["1"])], "figure déjà"), ([Phase(id="F", cas=["G"])], "ne pose aucune barre"),
    ([Phase(id="E", barres=["1"])], "renommez-la"), ([Phase(id="F", barres=["1"]), Phase(id="H", retirees=["2"])], "sans avoir été posée")])
def test_phases_refusees(phases, texte):
    with pytest.raises(DonneesInvalides, match=texte):
        calc(_continue(phases))


def test_ce_qui_ne_se_calcule_pas_est_dit():
    m = _continue([Phase(id="F", barres=["1"])])
    m.options.second_ordre = True
    with pytest.raises(DonneesInvalides, match="premier ordre"):
        calc(m)
    m = _continue([Phase(id="F", barres=["2"], cas=["G"])])  # la seconde travée seule glisse : aucun appui ne la tient en X
    with pytest.raises(Instabilite, match="Phase F"):
        calc(m)
    m = _continue([Phase(id="F", barres=["1"], cas=["G"])])
    m.charges_points.append(ChargePoint(cas="G", point="C", fz=-1))
    with pytest.raises(DonneesInvalides, match="où aucune barre"):
        calc(m)


def test_le_modele_suit_ses_phases_et_les_anciens_projets_ne_changent_pas():
    m = _continue([Phase(id="F1", barres=["1"], cas=["G"]), Phase(id="F2", appuis_retires=["C"])])
    m.renommer("barre", "1", "X"), m.renommer("cas", "G", "GP"), m.renommer("point", "C", "Z")
    assert m.phases[0].barres == ["X"] and m.phases[0].cas == ["GP"] and m.phases[1].appuis_retires == ["Z"]
    m.supprimer_barre("X")
    assert m.phases[0].barres == []
    n = _continue([])
    d = n.model_dump(mode="json")
    d.pop("phases"), d.pop("seisme")
    assert ModeleStructure.model_validate(d).empreinte() == n.empreinte() and ModeleStructure.model_validate(d).empreinte_analyse() == n.empreinte_analyse() != _continue([Phase(id="F1", barres=["1"])]).empreinte_analyse()


def test_barres_en_place_a_chaque_phase():
    from charpente.structure.phases import absentes

    m = _continue([Phase(id="F1", barres=["1"], cas=["G"]), Phase(id="F2", barres=["2"]), Phase(id="F3", retirees=["1"])])
    assert [absentes(m, f) for f in ("F1", "F2", "F3", "G")] == [{"2"}, set(), {"1"}, set()]


def test_resultat_par_phases_enregistre_et_relu():
    r = calc(_etayee([Phase(id="P1", barres=["1"], cas=["G"]), Phase(id="P2", appuis_retires=["M"])]))
    x = ResultatAnalyse.depuis_json(json.loads(json.dumps(r.en_json())))
    assert np.array_equal(x.extremites, r.extremites) and [p["id"] for p in x.complements["phases"]] == ["P1", "P2", "FIN"] and x.sources("ELU") == ["E", "P1", "P2"]


# ---------------------------------------------------------------- parties


def _hangar():
    from charpente.sections import bibliotheque as bib

    f = Path(__file__).parents[1] / "demonstrations/0.17.2/EXEMPLE-1.modele.json.gz"
    m = ModeleStructure.model_validate(json.loads(gzip.decompress(f.read_bytes()))["modele"])
    return m, {x["cle"]: x["caracteristiques"] for x in bib.lignes()}, {x["cle"]: x["caracteristiques"] for x in bib.lignes_aciers()}


@pytest.mark.parametrize("options", [{}, dict(second_ordre=True), dict(grands_deplacements=True)])
def test_portique_sorti_d_un_hangar(options):
    """Un portique du hangar de démonstration, croix détendues et barres décalées comprises, retrouve ses efforts au premier ordre, au second et en grands déplacements."""
    m, P, M = _hangar()
    m.combinaisons = [c for c in m.combinaisons if c.type == "ELU"][::60][:3]
    for k, v in options.items():
        setattr(m.options, k, v)
    y = sorted({p.y for p in m.points})[len({p.y for p in m.points}) // 2]
    y = min({p.y for p in m.points if any(a.point == p.id for a in m.appuis)}, key=lambda t: abs(t - y))
    ids = [b.id for b in m.barres if all(abs(m.point(p).y - y) < 1e-6 for p in (b.i, b.j))]
    assert 3 < len(ids) < len(m.barres) / 2
    r = analyser(m, P, M)
    x = parties.extraire(m, r, ids)
    s = analyser(x, P, M)
    assert parties.ecart(r, s, [c.id for c in m.combinaisons]) < (1e-4 if options else 1e-6)
    for a in {q.point for q in m.appuis} & {p.id for p in x.points}:
        assert s.reactions_noeuds(m.combinaisons[0].id)[s.points.index(a)] == pytest.approx(r.reactions_noeuds(m.combinaisons[0].id)[r.points.index(a)], abs=2e-3 if options else 1e-5)


def test_parties_refusees():
    m = _continue([])
    r = calc(m)
    for ids, texte in ((["9"], "introuvable"), ([], "au moins une"), (["1", "2"], "Toute la structure")):
        with pytest.raises(DonneesInvalides, match=texte):
            parties.extraire(m, r, ids)
    n = _continue([Phase(id="F", barres=["1"])])
    with pytest.raises(DonneesInvalides, match="phases"):
        parties.extraire(n, calc(n), ["1"])


def test_partie_en_projet_separe(noyau):
    noyau.catalogues.enregistrer("profil", "S", SECTIONS["S"], "Essai", "Essai")
    noyau.catalogues.enregistrer("materiau", "M", MATERIAUX["M"], "Essai")
    pid = noyau.projets.creer(reference="ENT", designation="Entier").id
    noyau.structure.enregistrer(pid, _continue([]))
    with pytest.raises(DonneesInvalides, match="absente"):
        noyau.structure.extraire_partie(pid, ["1"], "ENT-P1")
    noyau.structure.analyser(pid)
    neuf, e = noyau.structure.extraire_partie(pid, ["1"], "ENT-P1")
    x = noyau.structure.charger(neuf)
    assert e < 1e-9 and [b.id for b in x.barres] == ["1"] and {c.id for c in x.cas} == {"G", "Q", "BORD_E", "BORD_S"} and noyau.projets.obtenir(neuf).reference == "ENT-P1"


@pytest.mark.parametrize("croix", [False, True])
def test_ossature_montee_par_phases_contre_opensees(croix):
    """Deux niveaux, un étai incliné et un appui provisoire retirés, exploitation à la fin : tous les efforts d'extrémité et toutes les réactions, à chaque étape.

    Avec `croix` : des tirants qui ne travaillent qu'en traction, posés avec chaque niveau, sous des poussées qui changent de sens."""
    ref = json.loads((Path(__file__).parent / "reference_opensees_phases.json").read_text("utf-8"))
    ref = ref["croix"] if croix else ref
    sect = {n: SECTIONS["S"] | {"A": {"valeur": a, "unite": "cm2"}, "It": {"valeur": t, "unite": "cm4"}, "Iy": {"valeur": iy, "unite": "cm4"}, "Iz": {"valeur": iz, "unite": "cm4"}}
            for n, a, t, iy, iz in (("H", 53.8, 20.98, 3692, 1336), ("I", 53.8, 20.12, 8356, 603.8), ("U", 15, 100, 60, 60), ("X", 3, 1, 1, 1))}
    m = ModeleStructure(type_analyse="espace")
    xy = {"A": (0, 0), "B": (7, 0), "C": (0, 5), "D": (7, 5)}
    m.points = [Point(id=f"{p}{k}", x=x, y=y, z=z) for p, (x, y) in xy.items() for k, z in enumerate((0, 4, 7))] + [Point(id="M", x=3, y=0, z=4), Point(id="PIED", x=4, y=0, z=0), Point(id="N", x=3.5, y=5, z=4)]
    m.appuis = [Appui(point=p, bloques=ENC) for p in ("A0", "B0", "C0", "D0", "PIED")] + [Appui(point="N", bloques=["dz"])]
    un = [(f"P{p}1", f"{p}0", f"{p}1", "H") for p in xy] + [("AM", "A1", "M", "I"), ("MB", "M", "B1", "I"), ("CN", "C1", "N", "I"), ("ND", "N", "D1", "I"), ("AC1", "A1", "C1", "I"), ("BD1", "B1", "D1", "I"), ("ETAI", "PIED", "M", "U")]
    deux = [(f"P{p}2", f"{p}1", f"{p}2", "H") for p in xy] + [("AB2", "A2", "B2", "I"), ("CD2", "C2", "D2", "I"), ("AC2", "A2", "C2", "I"), ("BD2", "B2", "D2", "I")]
    m.barres = [Barre(id=n, i=i, j=j, profil=s, materiau="M", angle=90 if s == "H" else 0) for n, i, j, s in un + deux]
    x1, x2 = ([("X1", "A0", "B1"), ("X2", "B0", "A1"), ("Y1", "A0", "C1"), ("Y2", "C0", "A1")], [("X3", "A1", "B2"), ("X4", "B1", "A2")]) if croix else ([], [])
    m.barres += [Barre(id=n, i=i, j=j, profil="X", materiau="M", relache_i=["My", "Mz"], relache_j=["My", "Mz"], traction_seule=True) for n, i, j in x1 + x2]
    m.cas = [CasCharge(id="G1"), CasCharge(id="G2"), CasCharge(id="Q", nature="Exploitation")]
    for c, d in (("G1", {"AM": -12, "MB": -12, "CN": -9, "ND": -9, "AC1": -4}), ("G2", {"AB2": -8, "CD2": -15, "BD2": -3}), ("Q", {"AM": -5, "MB": -5, "AB2": -7})):
        m.charges_barres += [ChargeBarre(cas=c, barre=b, q1=q) for b, q in d.items()]
    m.charges_points = [ChargePoint(cas="G2", point="A2", fx=6, fy=-2), ChargePoint(cas="G2", point="D1", fy=3, fz=-10)]
    if croix:
        m.charges_points = [ChargePoint(cas="G1", point="A1", fx=25, fy=8), ChargePoint(cas="G2", point="A2", fx=-40, fy=-20), ChargePoint(cas="G2", point="D1", fy=3, fz=-10), ChargePoint(cas="Q", point="B2", fx=70, fy=6)]
    m.combinaisons = [Combinaison(id="E", facteurs={"G1": 1, "G2": 1, "Q": 1}, origine="essai")]
    m.options.cisaillement = False
    m.phases = [Phase(id="F1", barres=[x[0] for x in un + x1], cas=["G1"]), Phase(id="F2", barres=[x[0] for x in deux + x2], cas=["G2"]), Phase(id="F3", retirees=["ETAI"], appuis_retires=["N"])]
    mat = {"M": MATERIAUX["M"] | {"E": {"valeur": 210000, "unite": "MPa"}, "G": {"valeur": 80769.23077, "unite": "MPa"}}}
    r = analyser(m, sect, mat)
    n, etats, tol = 0, [], 2e-3 if croix else 2e-4
    for source, cle, f in (("F1", "1", 1.35), ("F2", "2", 1.35), ("F3", "3", 1.35), ("E", "fin", 1.0)):
        ext = r._combiner(source)[1] / f
        for b, attendu in ref[cle]["efforts"].items():
            t = r._t[b]
            v = np.concatenate([ext[t[0], :6], ext[t[-1], 6:]])
            assert v == pytest.approx(np.array(attendu), abs=tol), (source, b)
            n += 12
        R = r.reactions_noeuds(source) / f
        for p, attendu in ref[cle]["réactions"].items():
            assert R[r.points.index(p)] == pytest.approx(np.array(attendu), abs=tol), (source, p)
        mous = r.complements.get("detendues", {}).get(source, [])
        for b, attendu in ref[cle]["tirants"].items():
            assert ext[r._t[b][0], 6] == pytest.approx(attendu, abs=tol) and (b in mous) == (attendu < 1e-3), (source, b)
        etats.append(tuple(mous))
    assert len(set(etats)) == (3 if croix else 1)  # les tirants qui travaillent changent en cours de montage
    assert n == 12 * (11 + 19 + 18 + 18)


def test_traction_seule_sans_barre_detendue_egale_la_superposition():
    """Les deux écritures du montage, par accroissements et en déplacements totaux, sont indépendantes : elles doivent se rejoindre quand rien ne se détend. Appui élastique et tassement compris."""
    from charpente.structure import phases as ph
    from charpente.structure.analytique import construire

    m = _etayee([Phase(id="P1", barres=["1"], cas=["G"]), Phase(id="P2", appuis_retires=["M"], appuis=["C"])])
    m.points.append(Point(id="Z", x=1.5 * L, y=0, z=0))
    m.barres.append(Barre(id="2", i="C", j="Z", profil="S", materiau="M"))
    m.appuis.append(Appui(point="Z", bloques=["dx"], ressorts={"dz": 900.0}))
    m.phases[0].appuis = []
    m.phases[1].appuis = []
    m.phases[1].barres = ["2"]
    m.phases.append(Phase(id="P3", appuis=["Z"], cas=["Q"]))
    a = construire(m, SECTIONS, MATERIAUX, 1)
    r = ph.calculer(m, a)
    c = np.array([1.35, 1.5])
    for e, x in zip(r.etapes, ph.suivre(r.etapes, c, set()), strict=True):
        assert np.tensordot(c, e.U, 1) == pytest.approx(x.deplacements, abs=1e-12) and np.tensordot(c, e.ext, 1) == pytest.approx(x.extremites, abs=1e-8) and np.tensordot(c, e.R, 1) == pytest.approx(x.reactions, abs=1e-8)


def test_hall_monte_travee_par_travee():
    """Un hall fait par le logiciel, croix en traction seule comprises : les états provisoires et finaux s'équilibrent, la première travée seule est plus légère, et l'essai se répartit sur plusieurs cœurs à l'identique."""
    m, P, M = _hangar()
    m.combinaisons = [c for c in m.combinaisons if c.type == "ELU"][::40][:5]
    ys = sorted({round(m.point(a.point).y, 3) for a in m.appuis})
    m.phases = [Phase(id="T1", barres=[b.id for b in m.barres if all(m.point(p).y <= ys[1] + 1e-3 for p in (b.i, b.j))], cas=["G"])]
    r = analyser(m, P, M)
    assert any(b.traction_seule for b in m.barres) and r.complements["detendues"]
    sans = m.model_copy(deep=True)
    sans.phases = []
    s = analyser(sans, P, M)
    assert r.qualite["equilibre"] <= 1.001 * s.qualite["equilibre"]
    c = m.combinaisons[0].id
    Z = [x.reactions_noeuds(k)[:, 2].sum() for x, k in ((r, c), (s, c), (r, "T1"))]
    assert Z[0] == pytest.approx(Z[1], rel=1e-6) and 0 < Z[2]
    from charpente.structure import resultats as rs

    avant, rs.SEUIL_PARALLELE = rs.SEUIL_PARALLELE, 0
    try:
        assert np.array_equal(analyser(m, P, M).extremites, r.extremites)
    finally:
        rs.SEUIL_PARALLELE = avant
