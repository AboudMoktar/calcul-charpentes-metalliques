"""αA et αn : valeurs comparées à la formule appliquée à la main sur des aires connues d'avance ; domaine contrôlé ; effet sur la vérification comparé à un calcul refait avec des charges réduites."""

import numpy as np
import pytest
from test_etages import M, P, ref

from charpente.normes.referentiels import Annexe
from charpente.structure import etages, reductions
from charpente.structure.combinaisons import generer
from charpente.structure.modele import Appui, Barre, CasCharge, ChargeBarre, ChargeSurface, GroupeCharges, ModeleStructure, ParametresBarre, Point, Surface
from charpente.structure.resultats import analyser
from charpente.structure.verification import verifier_modele


def immeuble(etages=5, categorie="B : bureaux", cat90="B : bureaux", q=-3.0):
    """Une travée de 8 m × 6 m par étage, solive au milieu : aires portées connues à la main."""
    m = ModeleStructure(type_analyse="espace")
    plan = ((0, 0), (8, 0), (8, 6), (0, 6))
    for k in range(etages + 1):
        m.points += [Point(id=f"N{k}{i}", x=x, y=y, z=3.0 * k) for i, (x, y) in enumerate(plan)]
        if k:
            m.points += [Point(id=f"S{k}a", x=4, y=0, z=3.0 * k), Point(id=f"S{k}b", x=4, y=6, z=3.0 * k)]
            m.barres += [Barre(id=f"P{k}{i}", i=f"N{k - 1}{i}", j=f"N{k}{i}", profil="HEB300", materiau="S235", nature="Poteau") for i in range(4)]
            m.barres += [Barre(id=f"R{k}{i}", i=f"N{k}{i}", j=f"N{k}{(i + 1) % 4}", profil="HEB300", materiau="S235", nature="Poutre", relache_i=["My", "Mz"], relache_j=["My", "Mz"]) for i in range(4)]
            m.barres.append(Barre(id=f"S{k}", i=f"S{k}a", j=f"S{k}b", profil="HEB300", materiau="S235", nature="Solive", relache_i=["My", "Mz"], relache_j=["My", "Mz"]))
            m.surfaces.append(Surface(id=f"F{k}", barres=[*(f"R{k}{i}" for i in range(4)), f"S{k}"], porteuse=f"S{k}", categorie=categorie, charges=[ChargeSurface(cas="G", q=-4.0), ChargeSurface(cas="Q", q=q)]))
    m.appuis = [Appui(point=f"N0{i}", bloques=["dx", "dy", "dz", "rx", "ry", "rz"]) for i in range(4)]
    m.cas = [CasCharge(id="G", poids_propre=True), CasCharge(id="Q", nature="Exploitation", categorie=cat90)]
    m.combinaisons = generer(m)
    return m, analyser(m, P, M)


@pytest.fixture(scope="module")
def cinq():
    return immeuble()


def test_aire_chargee_et_alpha_a(cinq):
    m, r = cinq
    x = reductions.etudier(m, r, "S3", "alpha_A")
    assert x.grandeur == pytest.approx(4 * 6) and x.permise and x.alpha == pytest.approx(0.92)  # 0,5 + 10/24 = 0,9167
    x = reductions.etudier(m, r, "R30", "alpha_A")  # poutre de rive : la moitié de la solive
    assert x.grandeur == pytest.approx(12, rel=1e-6) and not x.permise and "rien à réduire" in x.motif


def test_alpha_n(cinq):
    m, r = cinq
    for k, n in ((1, 5), (2, 4), (3, 3)):
        x = reductions.etudier(m, r, f"P{k}0", "alpha_n")
        assert x.grandeur == n and x.alpha == pytest.approx(np.ceil((2 + (n - 2) * 0.7) / n * 100 - 1e-9) / 100), k
    assert "plus de deux" in reductions.etudier(m, r, "P40", "alpha_n").motif


def test_categories_c_d_et_minimum():
    m, r = immeuble(3, "C3 : circulation libre du public", "C : réunion", -4.0)
    m.annexe = Annexe(nom="Essai", valeurs={"alpha_A_k": 0.5, "alpha_A_0": 1.0})
    x = reductions.etudier(m, r, "S1", "alpha_A")
    assert x.alpha == 0.6 and "valeur minimale" in x.texte


def test_valeurs_nationales(cinq):
    m = cinq[0].model_copy(deep=True)
    m.annexe = Annexe(nom="Essai", valeurs={"alpha_n_a": 0.7, "alpha_n_b": 0.8, "alpha_A_k": 1.1, "alpha_A_0": 3.5})
    assert reductions.etudier(m, cinq[1], "P10", "alpha_n").alpha == pytest.approx(0.86)
    assert reductions.etudier(m, cinq[1], "S1", "alpha_A").alpha == pytest.approx(0.92)  # 0,77 + 3,5/24 = 0,9158


@pytest.mark.parametrize("casse,mot", [
    (lambda m: m.charges_barres.append(ChargeBarre(cas="Q", barre="S1", q1=-1.0)), "charges directes"), (lambda m: setattr(m.surfaces[0], "categorie", "E1 : stockage"), "A à D"), (lambda m: setattr(m.surfaces[0], "categorie", ""), "A à D"),
    (lambda m: setattr(m.surfaces[0], "categorie", "A : habitation, planchers"), "même catégorie"), (lambda m: setattr(m.surfaces[1].charges[1], "q", -2.0), "même valeur")])
def test_hors_du_domaine(casse, mot):
    m, _ = immeuble()
    casse(m)
    x = reductions.etudier(m, analyser(m, P, M), "P10", "alpha_n")
    assert not x.permise and mot in x.motif and x.alpha == 1


def test_mauvaise_barre_et_calcul_non_superposable(cinq):
    m, r = cinq
    assert "poteau" in reductions.etudier(m, r, "S1", "alpha_n").motif and "poutre" in reductions.etudier(m, r, "P10", "alpha_A").motif
    x = m.model_copy(deep=True)
    x.options.second_ordre = True
    x.combinaisons = x.combinaisons[:2]
    assert "calculée à part" in reductions.etudier(x, analyser(x, P, M), "P10", "alpha_n").motif


def test_deux_cas_sur_la_meme_surface_ne_doublent_pas_l_aire():
    m, _ = immeuble(3)
    m.cas.append(CasCharge(id="Q2", nature="Exploitation", categorie="B : bureaux"))
    for s in m.surfaces:
        s.charges.append(ChargeSurface(cas="Q2", q=-0.8, libelle="Cloisons mobiles"))
    assert reductions.etudier(m, analyser(m, P, M), "S1", "alpha_A").grandeur == pytest.approx(24)


def test_travees_en_plusieurs_cas():
    """Une solive sur deux mailles chargées par deux cas distincts porte la somme des deux aires."""
    m, _ = immeuble(3)
    m.cas = [m.cas[0], *(CasCharge(id=f"Q{i}", nature="Exploitation", categorie="B : bureaux", groupe="T") for i in (1, 2))]
    m.groupes_charges = [GroupeCharges(nom="T", mode="alternes")]
    for k, s in enumerate(m.surfaces, 1):
        s.charges = [s.charges[0], ChargeSurface(cas="Q1", q=-3.0, zone=[[f"N{k}0", f"S{k}a", f"S{k}b", f"N{k}3"]]), ChargeSurface(cas="Q2", q=-3.0, zone=[[f"S{k}a", f"N{k}1", f"N{k}2", f"S{k}b"]])]
    m.combinaisons = generer(m)
    x = reductions.etudier(m, analyser(m, P, M), "S1", "alpha_A")
    assert x.grandeur == pytest.approx(24) and sorted(x.cas) == ["Q1", "Q2"]


def test_effet_sur_la_verification(cinq):
    """Poteau vérifié avec αn : même taux qu'un modèle refait où seule la charge dominante est réduite. Les autres barres ne changent pas.

    Le αcr d'ensemble reste celui des charges entières, un peu plus sévère que dans le modèle refait : 0,03 % de plus, du côté sûr."""
    m, r = cinq[0].model_copy(deep=True), cinq[1]
    avant = verifier_modele(m, r, P, M)
    m.verifications = [ParametresBarre(barre="P10", reduction="alpha_n"), ParametresBarre(barre="R10", reduction="alpha_n")]
    apres = verifier_modele(m, r, P, M)
    a = reductions.etudier(m, r, "P10", "alpha_n").alpha
    x = cinq[0].model_copy(deep=True)
    for c in x.combinaisons:
        if c.type == "ELU" and c.facteurs.get("Q") == 1.5:
            c.facteurs["Q"] = 1.5 * a
    refait = verifier_modele(x, analyser(x, P, M), P, M)
    assert refait["P10"].taux * (1 - 1e-9) <= apres["P10"].taux <= 1.001 * refait["P10"].taux and apres["P10"].taux < avant["P10"].taux
    assert apres["P20"].taux == avant["P20"].taux and apres["R10"].taux == avant["R10"].taux
    assert any("réduites" in t and "étages" in t for t in apres["P10"].reserves) and any("charges entières gardées" in t for t in apres["R10"].reserves)


def test_jamais_deux_fois_avec_psi(cinq):
    """3.3.2(2)P : une charge déjà réduite par ψ garde sa valeur ; les ELS aussi."""
    m, r = cinq
    x = reductions.etudier(m, r, "P10", "alpha_n")
    r2 = reductions.vue(m, r, x)
    for i, c in r.combinaisons.items():
        v, w = c["facteurs"].get("Q", 0), r2.combinaisons[i]["facteurs"].get("Q", 0)
        assert w == pytest.approx(v * x.alpha if c["type"] == "ELU" and v == 1.5 else v)
    assert r.combinaisons["ELU1"]["facteurs"] == cinq[0].combinaisons[0].facteurs  # l'analyse n'est pas touchée


def test_option_absente_ne_change_aucune_empreinte(cinq):
    m = cinq[0].model_copy(deep=True)
    m.verifications = [ParametresBarre(barre="P10")]
    assert '"reduction"' not in str(m._sans_neuf(m.model_dump(mode="json"))["verifications"]) and "reduction" not in m._sans_neuf(m.model_dump(mode="json"))["verifications"][0]


# ------------------------------------------------------------------ aires et étages connus à la main (0.25.1)

ART = {"relache_i": ["My", "Mz"], "relache_j": ["My", "Mz"]}


def barre(ident, i, j, nature="Poutre", **k):
    return Barre(id=ident, i=i, j=j, profil="HEB300", materiau="S235", nature=nature, **k)


def plancher(solives=5, portee=6.0, rangs=(0.0, 5.0, 10.0), debord=0.0, report="une", articulee=True):
    """Solives continues tous les 2 m, d'un seul tenant sur toutes les poutres ; poutres sur deux poteaux, aux bouts. Poteaux encastrés."""
    m = ModeleStructure(type_analyse="espace")
    L = 2.0 * (solives - 1)
    ys = [*rangs, *([rangs[-1] + debord] if debord else [])]
    for j, y in enumerate(ys):
        m.points += [Point(id=f"T{i}{j}", x=2.0 * i, y=y, z=3.0) for i in range(solives)]
        if y <= rangs[-1]:
            for i in (0, solives - 1):
                m.points.append(Point(id=f"B{i}{j}", x=2.0 * i, y=y, z=0.0))
                m.barres.append(barre(f"P{i}{j}", f"B{i}{j}", f"T{i}{j}", "Poteau"))
                m.appuis.append(Appui(point=f"B{i}{j}", bloques=["dx", "dy", "dz", "rx", "ry", "rz"]))
            m.barres.append(barre(f"C{j}", f"T0{j}", f"T{solives - 1}{j}", **(ART if articulee else {})))
    n = len(ys) - 1
    m.barres += [barre(f"S{i}", f"T{i}0", f"T{i}{n}", "Solive") for i in range(solives)]
    fermeture = []
    if debord:
        m.barres += [barre(f"E{i}", f"T{i}{n}", f"T{i + 1}{n}", "Lisse", **ART) for i in range(solives - 1)]
        fermeture = [f"E{i}" for i in range(solives - 1)]
    m.cas = [CasCharge(id="G", poids_propre=True), CasCharge(id="Q", nature="Exploitation", categorie="B : bureaux")]
    m.surfaces = [Surface(id="F", barres=[*(b.id for b in m.barres if b.nature in ("Poutre", "Solive")), *fermeture], porteuse="S0", report=report, categorie="B : bureaux", charges=[ChargeSurface(cas="Q", q=-3.0)])]
    m.combinaisons = generer(m)
    return m, L


def aires(m, ident):
    return reductions._Chemin(m, analyser(m, P, M), ["Q"]).travees(ident)


def test_aire_geometrique_sans_l_effet_de_la_continuite():
    """Solive continue sur trois files de poutres raides : la poutre du milieu porte 5 m de plancher, et non près de 1,25 fois plus comme le dit l'analyse. Compter cet effet aurait réduit trop."""
    m, L = plancher()
    for b in m.barres:
        b.profil = "HEM1000" if b.nature == "Poutre" else b.profil
    assert aires(m, "S2") == pytest.approx([10, 10])  # 2 m × 5 m par travée
    assert aires(m, "C1") == pytest.approx([6 * 5])  # solives intérieures : 3 × 2 m × 5 m ; celles des rives vont droit aux poteaux
    assert aires(m, "C0") == pytest.approx([6 * 2.5])
    r = analyser(m, P, M)
    assert reductions._recu(r, "C1", "Q") / 3.0 > 1.1 * 30  # ce que l'ancienne méthode prenait pour l'aire
    x = reductions.etudier(m, r, "C1", "alpha_A")
    assert x.permise and x.alpha == pytest.approx(0.84) and x.grandeur == pytest.approx(30)  # 0,5 + 10/30 = 0,8333
    assert not reductions.etudier(m, r, "S2", "alpha_A").permise  # 10 m² par travée : rien, alors que 20 m² auraient donné 1 aussi


def test_poutre_continue_travee_par_travee():
    """Poutre d'un seul tenant sur quatre poteaux, 6 m × 5 m par travée : 30 m² chacune, 90 m² en tout. αA = 0,84, et non 0,62."""
    m = ModeleStructure(type_analyse="espace")
    for j, y in enumerate((0.0, 10.0)):
        for i in range(4):
            m.points += [Point(id=f"T{i}{j}", x=6.0 * i, y=y, z=3.0), Point(id=f"B{i}{j}", x=6.0 * i, y=y, z=0.0)]
            m.barres.append(barre(f"P{i}{j}", f"B{i}{j}", f"T{i}{j}", "Poteau", relache_j=["My"]))
            m.appuis.append(Appui(point=f"B{i}{j}", bloques=["dx", "dy", "dz", "rx", "ry", "rz"]))
        m.barres.append(barre(f"C{j}", f"T0{j}", f"T3{j}"))
    m.barres += [barre(f"D{i}", f"T{i}0", f"T{i}1", **ART) for i in (0, 3)]
    m.cas = [CasCharge(id="G", poids_propre=True), CasCharge(id="Q", nature="Exploitation", categorie="B : bureaux")]
    m.surfaces = [Surface(id="F", barres=["C0", "C1", "D0", "D3"], porteuse="C0", categorie="B : bureaux", charges=[ChargeSurface(cas="Q", q=-3.0)])]
    m.combinaisons = generer(m)
    r = analyser(m, P, M)
    assert reductions._Chemin(m, r, ["Q"]).travees("C0") == pytest.approx([30, 30, 30])
    x = reductions.etudier(m, r, "C0", "alpha_A")
    assert x.alpha == pytest.approx(0.84) and "la plus petite de ses 3 travées" in x.texte


def test_porte_a_faux_et_dalle_sur_quatre_cotes():
    m, _ = plancher(debord=1.5)
    assert aires(m, "S2") == pytest.approx([10, 10, 3])  # le porte-à-faux, 2 m × 1,5 m, limite toute la solive
    assert aires(m, "C2") == pytest.approx([6 * (2.5 + 1.5)])  # la règle du levier par travée laisse tout le débord à son appui
    m, _ = plancher(solives=2, rangs=(0.0, 6.0), report="deux")
    assert aires(m, "C0") == pytest.approx([1.0]) and aires(m, "S0") == pytest.approx([(6 + 4) / 2 * 1.0])  # triangle et trapèze de la dalle de 2 m × 6 m


def test_tremie_et_zone():
    m, _ = plancher()
    m.surfaces[0].ouvertures = [["T10", "T20", "T21", "T11"]]  # 2 m × 5 m retirés
    assert aires(m, "C0") == pytest.approx([15 - 5]) and aires(m, "S1") == pytest.approx([5, 10])
    m.surfaces[0].ouvertures = []
    m.surfaces[0].charges[0].zone = [["T10", "T20", "T21", "T11"]]  # seule maille chargée
    assert aires(m, "C0") == pytest.approx([5]) and aires(m, "S1")[0] == pytest.approx(5)


def test_une_maille_ne_compte_qu_une_fois():
    """Défaut de la 0.25.0 : la même maille, désignée par quatre points puis par trois, comptait double, et la poutre était réduite à tort."""
    m, _ = plancher()
    m.cas.append(CasCharge(id="Q2", nature="Exploitation", categorie="B : bureaux"))
    m.surfaces[0].charges = [ChargeSurface(cas="Q", q=-3.0, zone=[["T10", "T20", "T21", "T11"]]), ChargeSurface(cas="Q2", q=-0.8, zone=[["T10", "T20", "T21"]])]
    c = reductions._Chemin(m, analyser(m, P, M), ["Q", "Q2"])
    assert c.travees("C0") == pytest.approx([5]) and c.travees("S1")[0] == pytest.approx(5)


def test_poutre_qui_porte_un_poteau():
    """6.2.1 : poutre d'un seul étage. Une poutre de reprise n'est pas réduite par αA."""
    m, _ = plancher(solives=5, rangs=(0.0, 5.0))
    m.points += [Point(id="H", x=4.0, y=0.0, z=6.0), Point(id="H2", x=4.0, y=5.0, z=6.0), Point(id="H3", x=6.0, y=5.0, z=6.0), Point(id="H4", x=6.0, y=0.0, z=6.0)]
    m.barres += [barre("PH", "T20", "H", "Poteau"), barre("PH2", "T21", "H2", "Poteau"), barre("PH3", "T31", "H3", "Poteau"), barre("PH4", "T30", "H4", "Poteau"), barre("X1", "H", "H2"), barre("X2", "H3", "H4"), barre("X3", "H2", "H3"), barre("X4", "H4", "H")]
    m.surfaces.append(Surface(id="F2", barres=["X1", "X2", "X3", "X4"], porteuse="X1", categorie="B : bureaux", charges=[ChargeSurface(cas="Q", q=-3.0)]))
    m.combinaisons = generer(m)
    x = reductions.etudier(m, analyser(m, P, M), "C0", "alpha_A")
    assert not x.permise and "6.2.1" in x.motif


def test_etages_comptes_au_dessus_du_poteau_seulement():
    """Défaut de la 0.25.0 : les poteaux d'une aile de deux étages, accolée à un immeuble de cinq, étaient réduits comme s'ils portaient cinq étages."""
    m, _ = immeuble(5)
    for k in range(3):
        m.points += [Point(id=f"W{k}{i}", x=16.0, y=y, z=3.0 * k) for i, y in enumerate((0, 6))]
        if k:
            m.barres += [barre(f"PW{k}{i}", f"W{k - 1}{i}", f"W{k}{i}", "Poteau") for i in (0, 1)]
            m.barres += [barre(f"W{k}a", f"N{k}1", f"W{k}0", **ART), barre(f"W{k}b", f"W{k}0", f"W{k}1", **ART), barre(f"W{k}c", f"W{k}1", f"N{k}2", **ART)]
            m.surfaces.append(Surface(id=f"A{k}", barres=[f"W{k}a", f"W{k}b", f"W{k}c", f"R{k}1"], porteuse=f"W{k}b", categorie="B : bureaux", charges=[ChargeSurface(cas="Q", q=-3.0)]))
    m.appuis += [Appui(point=f"W0{i}", bloques=["dx", "dy", "dz", "rx", "ry", "rz"]) for i in (0, 1)]
    r = analyser(m, P, M)
    x = reductions.etudier(m, r, "PW10", "alpha_n")
    assert not x.permise and "2 étage(s)" in x.motif
    # poteau commun : deux étages chargés par les deux côtés (12 + 12 m²), trois d'un seul (12 m²) : 84/24 = 3,5 étages égaux au plus chargé, non 5
    x = reductions.etudier(m, r, "P11", "alpha_n")
    assert x.grandeur == pytest.approx((2 * 24 + 3 * 12) / 24, rel=0.01) and "inégaux" in x.texte
    assert x.alpha == pytest.approx(np.ceil((0.7 + 0.6 / 3.5) * 100) / 100) and x.alpha > 0.82


def test_mezzanine_ne_compte_pas_pour_un_etage():
    m, _ = immeuble(3)
    m.surfaces[1].charges[1].zone = [["N20", "S2a", "S2b", "N23"]]  # un étage chargé à moitié
    for s in m.surfaces:
        s.charges = [c for c in s.charges if c.cas == "Q"]
    r = analyser(m, P, M)
    x = reductions.etudier(m, r, "P11", "alpha_n")  # étage plein : 6 m² par la solive et 6 m² par la rive ; étage 2 : 3 m² par la solive seule
    assert x.grandeur == pytest.approx(2 + 3 / 12, rel=1e-6) and x.alpha == pytest.approx(0.97)  # 0,7 + 0,6/2,25 = 0,9667
    m.surfaces[1].charges = []
    assert "plus de deux" in reductions.etudier(m, analyser(m, P, M), "P11", "alpha_n").motif


def test_poteau_d_un_seul_tenant():
    """Poteau saisi d'un seul trait sur cinq étages. Jusqu'à la 0.25.1, l'αn du pied (0,82) valait aussi pour le dernier étage, qui n'en porte qu'un : 0,952 au lieu de 1,057 sur un cas. Refusé depuis, avec sa raison."""
    m, _ = immeuble(5)
    m.barres = [b for b in m.barres if not (b.nature == "Poteau" and b.id.endswith("0"))]
    m.barres.append(barre("HAUT", "N00", "N50", "Poteau"))
    x = reductions.etudier(m, analyser(m, P, M), "HAUT", "alpha_n")
    assert not x.permise and x.alpha == 1 and "une barre par étage" in x.motif


@pytest.mark.parametrize("expression", ["6.10", "6.10ab"])
def test_moment_reduit_contre_la_formule(expression):
    """Solive isostatique de 6 m, bande de 4 m : M = (γG·g + γQ·αA·q)·b·L²/8, écrit à la main pour chaque combinaison. L'action réduite par ψ0 dans (6.10a) garde sa valeur."""
    m, _ = immeuble(3)
    if expression != "6.10":
        m.annexe = Annexe(nom="Essai", expression=expression)
    m.combinaisons = generer(m)
    r = analyser(m, P, M)
    x = reductions.etudier(m, r, "S2", "alpha_A")
    assert x.alpha == pytest.approx(0.92)
    v = reductions.vue(m, r, x)
    milieu = lambda a, c: float(a.efforts(c, "S2", 3)["My"].max())  # noqa: E731
    g = milieu(r, "G")
    assert g == pytest.approx((4 * 4 + 117 * 9.81 / 1000) * 36 / 8, rel=1e-3)  # HEB300 : 117 kg/m
    vus = set()
    for i, c in r.combinaisons.items():
        f = c["facteurs"]
        q = f.get("Q", 0.0) * (0.92 if c["type"] == "ELU" and f.get("Q") == 1.5 else 1.0)
        assert milieu(v, i) == pytest.approx(f.get("G", 0.0) * g + q * 3 * 4 * 36 / 8, rel=1e-6), i
        vus.add((c["type"], round(f.get("Q", 0.0), 3)))
    assert ("ELU", 1.5) in vus and ("ELS", 1.0) in vus and (("ELU", 1.05) in vus) == (expression == "6.10ab")


def test_toiture_gardee_entiere():
    """Un cas à part, d'un usage hors des catégories A à D, n'est ni réduit ni compté comme étage ; il n'empêche pas la réduction des étages. Dans le même cas, tout est refusé (test_hors_du_domaine)."""
    m, _ = immeuble(5)
    m.cas.append(CasCharge(id="H", nature="Exploitation", categorie="H : toits"))
    m.surfaces[-1].categorie = "H : toiture, entretien seul"
    m.surfaces[-1].charges[-1] = ChargeSurface(cas="H", q=-0.6)
    m.combinaisons = generer(m)
    r = analyser(m, P, M)
    x = reductions.etudier(m, r, "P10", "alpha_n")
    assert x.grandeur == 4 and x.cas == ["Q"] and x.alpha == pytest.approx(0.85) and "H, d'un autre usage, gardé entier" in x.texte
    assert all(a["facteurs"].get("H") == b["facteurs"].get("H") for a, b in zip(r.combinaisons.values(), reductions.vue(m, r, x).combinaisons.values(), strict=True))


def test_immeuble_du_generateur():
    """Les planchers produits par le générateur de bâtiments portent leur usage : αn s'y applique, avec les étages comptés au-dessus de chaque poteau."""
    m, _ = etages.generer(ModeleStructure(), ref.batiment("portiques", hauteurs=[3.5] * 6, zones=[], tremies=[]))
    etages.preparer(m, P, M)
    m.options.second_ordre = m.options.charge_critique = m.options.defaut_arc = False
    r = analyser(m, P, M)
    x = [k for k in reductions.possibles(m, r) if k.genre == "alpha_n"]
    vus = {k.grandeur for k in x if k.permise}
    assert vus and 4.95 < max(vus) <= 5 and all(2 < v <= 5 for v in vus)  # cinq planchers presque égaux pour un poteau, et une toiture
    bas = {b.id for b in m.barres if b.nature == "Poteau" and min(m.point(b.i).z, m.point(b.j).z) < 0.01}
    assert all(k.permise and k.alpha <= 0.83 for k in x if k.barre in bas)
