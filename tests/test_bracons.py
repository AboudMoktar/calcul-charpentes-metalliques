"""Bracons : efforts et résistances refaits à la main, critère de rigidité contre une valeur propre, maintien non matérialisé jamais accepté."""

import math

import numpy as np
import pytest
import scipy.linalg as sl

from charpente.structure import bracons as br
from charpente.structure.modele import Appui, Barre, CasCharge, ChargeBarre, Combinaison, MaintienLateral, ModeleStructure, ParametresBarre, Point
from charpente.structure.resultats import analyser
from charpente.structure.verification import acier_du_catalogue, section_du_catalogue, verifier_modele


@pytest.fixture(scope="module")
def cat():
    from charpente.sections import bibliotheque as bib

    return {p["cle"]: p["caracteristiques"] for p in bib.lignes()}, {(p.get("cle") or p["designation"].replace(" ", "")): p["caracteristiques"] for p in bib.lignes_aciers()}


def _portique(charge=10.0):
    """Poutre de 9 m, soulevée : semelle inférieure comprimée, tenue au tiers par des pannes de 5 m elles-mêmes appuyées."""
    pts = [Point(id="A", x=0, y=0), Point(id="B", x=9, y=0)]
    m = ModeleStructure(type_analyse="espace", points=pts, barres=[Barre(id="AR", i="A", j="B", profil="IPE330", materiau="S235", nature="Poutre")])
    for k, x in enumerate((3, 6), 1):
        m.points += [Point(id=f"M{k}", x=x, y=0), Point(id=f"N{k}", x=x, y=5)]
        m.barres.append(Barre(id=f"PA{k}", i=f"M{k}", j=f"N{k}", profil="IPE160", materiau="S235", relache_i=["My", "Mz"], relache_j=["My", "Mz"], nature="Panne"))
        m.appuis.append(Appui(point=f"N{k}", bloques=["dx", "dy", "dz", "rx", "ry", "rz"]))
    m.appuis += [Appui(point="A", bloques=["dx", "dy", "dz", "rx"]), Appui(point="B", bloques=["dy", "dz", "rx"])]
    m.cas = [CasCharge(id="V", nature="Vent")]
    m.charges_barres = [ChargeBarre(cas="V", barre="AR", q1=charge)]
    m.combinaisons = [Combinaison(id="ELU1", facteurs={"V": 1.5}, origine="essai")]
    m.verifications = [ParametresBarre(barre="AR", Lcr_z=3, Lcr_T=3, maintiens=[MaintienLateral(x=3, position="section"), MaintienLateral(x=6, position="section")])]
    return m


def _section_de(P, M):
    def f(b):
        s = section_du_catalogue(b.profil, P[b.profil])
        return s, acier_du_catalogue(b.materiau, M[b.materiau], s.t_max)
    return f


def test_maintien_sans_bracon_jamais_accepte(cat):
    P, M = cat
    m = _portique()
    r = analyser(m, P, M)
    v = verifier_modele(m, r, P, M)["AR"]
    c = next(c for c in v.controles if c.code == "bracon")
    assert c.taux is None and "3,00 m" in c.motif and v.etat == "Incomplet"


def test_efforts_et_resistances_a_la_main(cat):
    P, M = cat
    m = _portique()
    m.bracons = br.generer(m, "L50X50X5")
    assert [(b.barre, b.panne, b.x) for b in m.bracons] == [("AR", "PA1", 3), ("AR", "PA2", 6)]
    r = analyser(m, P, M)
    h, tf = 0.330, 0.0115
    s, a = _section_de(P, M)(m.barres[0])
    Nf = br.compression_inferieure(r, "AR", h - tf)
    e = r.efforts("ELU1", "AR", 5)
    assert Nf == pytest.approx(max(abs(x) for x in e["My"]) / (h - tf), rel=0.02) and Nf > 100
    v = verifier_modele(m, r, P, M)
    c = {x.code: x for x in v["AR"].controles if x.code.startswith("bracon")}
    F = 0.025 * Nf
    # bracon entre le bord de la semelle inférieure (160 / 2 + 10 + 0,6·50 = 120 mm) et le dessous de la panne (80 + 0,75·50 + 3 = 120,5 mm), arrivée à 350 mm
    a, dy, dz = (0.330 - 0.0115) / 2, 0.350 - 0.120, 0.330 / 2 - 1.5 * 0.018 - 0.1205  # 0.15.0 : axe à 27 mm au-dessus du dessous de l'arbalétrier, pour que la patte n'en dépasse pas
    assert c["bracon_flambement"].valeurs["Fm"][0] == pytest.approx(F) and c["bracon_flambement"].valeurs["N"][0] == pytest.approx(F * math.hypot(dy, dz) / dy, rel=1e-3)
    d0, d = 18, 16
    Fv, Fb = 0.6 * 800 * 157 / 1.25 / 1e3, min(2.8 * 25 / d0 - 1.7, 2.5) * min(2 / 3, 1) * 360 * d * 5 / 1.25 / 1e3
    assert c["bracon_boulon"].valeurs["Fv,Rd"][0] == pytest.approx(Fv) and c["bracon_boulon"].valeurs["Fb,Rd"][0] == pytest.approx(min(Fb, 1.5 * 360 * d * 5 / 1.25 / 1e3))
    assert c["bracon_net"].valeurs["Nu,Rd"][0] == pytest.approx(2 * (25 - 9) * 5 * 360 / 1.25 / 1e3)
    p = {x.code: x for x in v["PA1"].controles}
    assert p["bracon_panne"].valeurs["M"][0] == pytest.approx(F * a, rel=1e-3)  # couple qui tient la semelle, à l'axe de la panne
    assert p["bracon_raideur"].taux < 1 and "maintien" not in {x.code for x in v["AR"].controles if x.etat == "non_traite"}
    assert not any(x.etat == "non_traite" for x in v["AR"].controles if x.code.startswith("bracon"))


def test_poutre_sous_charge_ponctuelle_contre_le_solveur(cat):
    """La raideur 3·E·I·L/(a²·b²) et le moment V·a·b/L sont ceux que rend l'analyse d'une poutre simplement appuyée.

    Essai de la 0.12.1, retiré par erreur en 0.13.0 et rétabli tel quel. Le contrôle du bracon n'emploie plus cette formule (l'effort se transmet au bord de la semelle), mais le solveur doit toujours la rendre."""
    P, M = cat
    from charpente.structure.modele import ChargePoint

    m = ModeleStructure(points=[Point(id="A", x=0), Point(id="C", x=0.3), Point(id="B", x=5)], barres=[Barre(id="1", i="A", j="C", profil="IPE160", materiau="S235"), Barre(id="2", i="C", j="B", profil="IPE160", materiau="S235")],
                        appuis=[Appui(point="A", bloques=["dx", "dz"]), Appui(point="B", bloques=["dz"])], cas=[CasCharge(id="F")], charges_points=[ChargePoint(cas="F", point="C", fz=-10)])
    r = analyser(m, P, M)
    I, E = section_du_catalogue("IPE160", P["IPE160"]).c.Iy, 210000  # noqa: E741
    u = -r.deplacement_noeuds("F")[r.points.index("C"), 2] * 1e3
    assert 10e3 / u == pytest.approx(3 * E * I * 5000 / (300**2 * 4700**2), rel=2e-3)
    assert max(abs(x) for x in r.efforts("F", "2", 3)["My"]) == pytest.approx(10 * 0.3 * 4.7 / 5, rel=1e-6)


def test_flexion_de_la_panne_contre_le_solveur(cat):
    """La rotation M·L/(3·E·I) sous un couple d'extrémité est celle que rend l'analyse d'une poutre simplement appuyée ; le moment de la panne n'y dépasse jamais ce couple."""
    P, M = cat
    from charpente.structure.modele import ChargePoint

    m = ModeleStructure(points=[Point(id="A", x=0), Point(id="B", x=5)], barres=[Barre(id="2", i="A", j="B", profil="IPE160", materiau="S235")],
                        appuis=[Appui(point="A", bloques=["dx", "dz"]), Appui(point="B", bloques=["dz"])], cas=[CasCharge(id="F")], charges_points=[ChargePoint(cas="F", point="A", my=10)])
    r = analyser(m, P, M)
    I, E = section_du_catalogue("IPE160", P["IPE160"]).c.Iy, 210000  # noqa: E741
    u = abs(r.deplacement_noeuds("F")[r.points.index("A"), 4])
    assert u == pytest.approx(10e6 * 5000 / (3 * E * I), rel=5e-3)  # cisaillement compté par le solveur
    assert max(abs(x) for x in r.efforts("F", "2", 3)["My"]) == pytest.approx(10, rel=1e-6)


@pytest.mark.parametrize("travees", [2, 3, 6])
def test_critere_de_rigidite_par_valeurs_propres(travees):
    """Membrure sur appuis intermédiaires élastiques : avec C = 4·NE/a, elle flambe entre ses appuis (N = NE), comme sur des appuis rigides ; avec le quart, non."""
    n, a, EI = 12, 1.0, 1.0
    ne = n * travees
    h = a / n
    K, G = np.zeros((2 * ne + 2,) * 2), np.zeros((2 * ne + 2,) * 2)
    k = EI / h**3 * np.array([[12, 6 * h, -12, 6 * h], [6 * h, 4 * h * h, -6 * h, 2 * h * h], [-12, -6 * h, 12, -6 * h], [6 * h, 2 * h * h, -6 * h, 4 * h * h]])
    g = 1 / (30 * h) * np.array([[36, 3 * h, -36, 3 * h], [3 * h, 4 * h * h, -3 * h, -h * h], [-36, -3 * h, 36, -3 * h], [3 * h, -h * h, -3 * h, 4 * h * h]])
    for i in range(ne):
        d = np.ix_(range(2 * i, 2 * i + 4), range(2 * i, 2 * i + 4))
        K[d] += k
        G[d] += g
    NE = math.pi**2 * EI / a**2
    libres = [i for i in range(2 * ne + 2) if i not in (0, 2 * ne)]

    def critique(C):
        Q = K.copy()
        for t in range(1, travees):
            Q[2 * n * t, 2 * n * t] += C
        return sl.eigh(Q[np.ix_(libres, libres)], G[np.ix_(libres, libres)], eigvals_only=True)[0]

    assert critique(4 * NE / a) == pytest.approx(NE, rel=2e-3)
    assert critique(NE / a) < 0.8 * NE


def test_dimensionnement_et_maquette(cat):
    P, M = cat
    from charpente.detail.nomenclature import tableaux
    from charpente.detail.pieces import modele_detail

    m = _portique(25)
    m.bracons = br.generer(m)
    r = analyser(m, P, M)
    t = br.dimensionner(m, r, _section_de(P, M), P)
    assert "2 bracons" in t and m.bracons[0].profil in br.CORNIERES
    v = verifier_modele(m, r, P, M)["AR"]
    assert all(c.taux <= 1 for c in v.controles if c.code.startswith("bracon"))
    emp = m.empreinte_analyse()
    d = modele_detail(m, P)
    b = next(p for p in d.pieces if p.id == "BR1")
    assert b.nature == "Bracon" and any("L" == str(x[0])[0] for x in tableaux(d)["Métré"][1])
    assert len(m.barres) == 3 and m.empreinte_analyse() == emp  # l'analyse n'en sait rien, le modèle n'est pas modifié
    bas = np.array(next(p for p in d.modele.points if p.id == "BR1.a").xyz)
    aile = section_du_catalogue(m.bracons[0].profil, P[m.bracons[0].profil]).d["h"]
    assert bas == pytest.approx([3, (80 + 10 + 0.6 * aile) / 1e3, -(0.330 / 2 - 0.020)], abs=1e-4)  # 0.15.0 : patte au ras de la semelle, pour laisser passer un potelet
    from charpente.detail.solides import interferences

    assert not [x for x in interferences(d) if "BR1" in (x.a, x.b)]  # il ne traverse ni la semelle, ni la panne
    m.supprimer_barre("PA1")
    assert [x.panne for x in m.bracons] == ["PA2"]


def test_creation_par_le_service(noyau, cat):
    P, M = cat
    from charpente.domaine.erreurs import DonneesInvalides
    from charpente.sections import bibliotheque as bib

    for p in bib.lignes():
        if p["cle"] in ("IPE330", "IPE160", *br.CORNIERES):
            noyau.catalogues.enregistrer("profil", p["designation"], p["caracteristiques"], "b", p["famille"])
    a = next(x for x in bib.lignes_aciers() if x["designation"].replace(" ", "") == "S235")
    noyau.catalogues.enregistrer("materiau", a["designation"], a["caracteristiques"], "b")
    pid = noyau.projets.creer(reference="B", designation="Bracons").id
    s = noyau.structure
    s.enregistrer(pid, _portique())
    with pytest.raises(DonneesInvalides):
        s.creer_bracons(pid)  # sans analyse
    s.analyser(pid)
    assert any("supposés" in x for x in s.bilan(pid).manques)
    assert "2 bracons" in s.creer_bracons(pid)
    assert s.etat(pid) == "à jour"  # les efforts n'ont pas changé
    assert not any("supposés" in x for x in s.bilan(pid).manques)
    assert not any(c.etat == "non_traite" and c.code.startswith("bracon") for c in s.verifications(pid)["AR"].controles)
