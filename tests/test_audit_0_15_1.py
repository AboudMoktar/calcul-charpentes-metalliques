"""Audit contradictoire de la 0.15.1 : un essai au moins par défaut confirmé (D48 à D61). Chacun échoue sur la 0.15.1, sauf ceux dits « contre-épreuve ».

« OpenSees » : résultats d'un logiciel indépendant, conservés dans tests/opensees ; « à la main » : calcul de l'auteur, qui n'est pas une validation indépendante."""

import importlib.util
import json
import math
import pickle
from pathlib import Path

import numpy as np
import pytest

from charpente.conception.atelier import concevoir
from charpente.conception.programme import Programme
from charpente.detail.pieces import modele_detail
from charpente.domaine.erreurs import DonneesInvalides
from charpente.domaine.qualification import Controle, etat_global, garder_le_pire
from charpente.noyau import Noyau
from charpente.normes import ec3_assemblages as ea
from charpente.normes import ec3_barres as ec
from charpente.normes import pied_biaxial as pb
from charpente.paths import Emplacements
from charpente.sections import bibliotheque as bib
from charpente.structure import assemblages as sa
from charpente.structure import bracons as br
from charpente.structure import resultats, solveur
from charpente.structure import selection as sel
from charpente.structure import verification as ve
from charpente.structure.modele import Appui, Barre, CasCharge, ChargePoint, Combinaison, ModeleStructure, Point
from charpente.structure.verification import acier_du_catalogue, section_du_catalogue

R = Path(__file__).parents[1]
P = {x["cle"]: x["caracteristiques"] for x in bib.lignes()}
F = {x["cle"]: x["famille"] for x in bib.lignes()}
M = {(x.get("cle") or x["designation"].replace(" ", "")): x["caracteristiques"] for x in bib.lignes_aciers()}
K = ec.Coefficients(1.0, 1.0, 1.25, "essai")
S235, S355 = ec.Acier("S235", 235, 360), ec.Acier("S355", 355, 510)
sec = lambda n: section_du_catalogue(n, P[n])  # noqa: E731
FVW = {"S235": 360 / (math.sqrt(3) * 0.8 * 1.25), "S355": 510 / (math.sqrt(3) * 0.9 * 1.25)}  # 4.5.3.3, à la main


def _un(cs, code):
    return next(c for c in cs if c.code == code)


def _outil(nom):
    s = importlib.util.spec_from_file_location(nom, R / "outils" / "validation" / f"{nom}.py")
    x = importlib.util.module_from_spec(s)
    __import__("sys").modules[nom] = x
    s.loader.exec_module(x)
    return x


@pytest.fixture(scope="module")
def halle():
    c = concevoir(Programme(longueur=10, nefs=[8], portiques=3, hauteur=4, vb=24, sk=0.6, origine_site="essai", origine_charges="essai"), P, M, F)
    return c.modele


@pytest.fixture
def analyse(halle):
    return resultats.analyser(halle, P, M)


# ---------------------------------------------------------------- D48 : acier des cordons


@pytest.mark.parametrize("plat, poutre, support, faible", [(S355, S355, S235, "S235"), (S355, S235, S355, "S355"), (S235, S355, S355, "S235"), (S235, S355, S235, "S235")], ids=lambda x: getattr(x, "nom", x))
def test_d48_cordon_du_plat_avec_l_acier_du_support(plat, poutre, support, faible):
    """Le cordon relie le plat au support : la poutre, boulonnée, n'y entre pas. La 0.15.1 prenait l'acier de la poutre : 26 % de trop si le support est le plus faible."""
    p = ea.PlatAme(210, 110, 10, 3, 1, 45, 60, 0, 60, 45, 45, ea.Boulon(20), 5, plat)
    c = _un(ea.plat_ame(p, sec("IPE300"), poutre, K, 120e3, asup=support), "soudure")
    assert c.valeurs["fvw,d"][0] == pytest.approx(FVW[faible])
    L = 210 - 2 * 5
    assert c.taux == pytest.approx(math.hypot(120e3 / (2 * 5 * L), 120e3 * 60 / (2 * 5 * L**2 / 6)) / FVW[faible])


def test_d48_cordon_du_gousset():
    g = ea.Gousset(10, 200, 2, 45, 70, 30, ea.Boulon(20), S355, 4, 150)
    for sup, f in ((S235, "S235"), (S355, "S355")):
        assert _un(ea.gousset(g, sec("L70X70X7"), S355, K, 100e3, sup), "soudure").taux == pytest.approx(100e3 / (2 * 4 * 142 * FVW[f]))


def test_d48_chemin_complet_support_plus_faible(halle, analyse):
    """Même chose à travers la vérification du modèle : barres attachées en S355, supports en S235."""
    m = halle.model_copy(deep=True)
    portent = {a.support for a in m.assemblages if a.support}
    for b in m.barres:
        b.materiau = "S235" if b.id in portent else "S355"
    v = sa.verifier_assemblages(m, analyse, P, M)
    fv = {a.type: _un(v[a.id].controles, "soudure") for a in m.assemblages if a.type in ("plat_ame", "gousset") and not a.cotes.get("bord") and m.barre(a.barre).materiau == "S355" and v[a.id].etat != "Impossible"}
    f355, f235 = (ea.soudure_simplifiee(acier_du_catalogue(n, M[n], 10), K) for n in ("S355", "S235"))
    assert f355 > 1.15 * f235 and fv["plat_ame"].valeurs["fvw,d"][0] == pytest.approx(f235)
    a = next(a for a in m.assemblages if a.type == "gousset" and _un(v[a.id].controles, "soudure") is fv["gousset"] or a.type == "gousset")
    c = _un(v[a.id].controles, "soudure")
    leff = a.cotes["ls"] - 2 * a.cotes["a"]
    assert c.valeurs["Rd"][0] * 1e3 == pytest.approx(2 * a.cotes["a"] * leff * ea.beta_lw(leff, a.cotes["a"]) * f235)


def test_d48_pattes_de_bracon(halle, analyse):
    """Pattes de l'acier du bracon : le cordon ne vaut pas plus qu'elles. La 0.15.1 mêlait le fu d'un acier et le βw d'un autre."""
    m = halle.model_copy(deep=True)
    if not m.bracons:
        m.bracons = br.generer(m, "L50X50X5")
    assert m.bracons
    for b in m.barres:
        b.materiau = "S355"
    for b in m.bracons:
        b.materiau, b.profil = "S235", b.profil or "L50X50X5"
    v = ve.verifier_modele(m, analyse, P, M, barres=[m.bracons[0].barre])
    c = _un(v[m.bracons[0].barre].controles, "bracon_soudure")
    assert c.valeurs["fvw,d"][0] == pytest.approx(ea.soudure_simplifiee(acier_du_catalogue("S235", M["S235"], 5), K))


# ---------------------------------------------------------------- D44 repris : platine prolongée


def _au_joint(m):
    return next(a for a in m.assemblages if a.cotes.get("bord"))


def test_d44_acier_propre_de_la_platine(halle, analyse):
    """Barres en S355, platine du joint en S235 : cordons et section de la platine prolongée baissent. La 0.15.1 ne lisait pas l'acier de la platine."""
    m = halle.model_copy(deep=True)
    for b in m.barres:
        b.materiau = "S355"
    x, r = _au_joint(m).id, {}
    for nuance in ("", "S235"):
        for q in m.assemblages:
            if q.type == "continuite":
                q.acier = nuance
        r[nuance] = {c.code: c for c in sa.verifier_assemblages(m, analyse, P, M)[x].controles}
    a, b = r[""], r["S235"]
    s = {n: acier_du_catalogue(n, M[n], 10) for n in ("S235", "S355")}
    assert b["soudure"].valeurs["fvw,d"][0] == pytest.approx(ea.soudure_simplifiee(s["S235"], K)) and a["soudure"].valeurs["fvw,d"][0] == pytest.approx(ea.soudure_simplifiee(s["S355"], K))
    assert b["paroi_support"].taux == pytest.approx(a["paroi_support"].taux * s["S355"].fy / s["S235"].fy) and b["soudure"].taux > 1.2 * a["soudure"].taux


@pytest.mark.parametrize("cotes", [{"bord": 0.0, "bp": 60.0, "z": 35.0}, {"bord": 0.0}])
def test_d44_pas_de_repli_silencieux(halle, analyse, cotes):
    """Un plat au droit d'un joint de son support, sans la platine prolongée : les platines ferment l'âme, il n'y a pas où le souder. La 0.15.1 le déclarait satisfait."""
    m = halle.model_copy(deep=True)
    a = _au_joint(m)
    a.cotes.update(cotes)
    v = sa.verifier_assemblages(m, analyse, P, M)[a.id]
    c = _un(v.controles, "liaison_platine")
    assert v.etat == "Incomplet" and c.taux is None and "platines du joint" in c.motif


def test_d44_joint_retire_plat_ordinaire(halle, analyse):
    """Contre-épreuve : sans joint à ce nœud, le même plat est jugé comme les autres."""
    m = halle.model_copy(deep=True)
    a = _au_joint(m)
    a.cotes.update(bord=0.0, bp=60.0, z=35.0)
    m.assemblages = [q for q in m.assemblages if q.type != "continuite"]
    assert "liaison_platine" not in {c.code for c in sa.verifier_assemblages(m, analyse, P, M)[a.id].controles}


# ---------------------------------------------------------------- D47 repris : mémoires


def test_d47_aucune_valeur_perimee(halle):
    """Les six façons de changer une analyse. En place : refusé. Autrement : la nouvelle valeur est lue."""
    r = resultats.analyser(halle, P, M)
    a, src = next(q for q in halle.assemblages if q.type == "gousset"), r.sources("ELU")[0]
    N = lambda: sa.efforts_du_bout(r, a, src)["N"]  # noqa: E731
    lu = lambda: 1e3 * float(r.efforts(src, a.barre)["N"][0 if a.bout == "i" else -1])  # noqa: E731
    n0, l0 = N(), lu()
    assert n0
    with pytest.raises(ValueError, match="read-only"):
        r.extremites *= 2
    for nom in ("deplacements", "q", "reactions"):
        with pytest.raises(ValueError, match="read-only"):
            getattr(r, nom)[0] = 0.0
    assert N() == n0
    r.extremites = r.extremites * 2  # remplacé
    assert N() == pytest.approx(2 * n0) and lu() == pytest.approx(2 * l0)
    r.extremites.flags.writeable = True  # verrou levé de force
    r.extremites *= 2
    assert N() == pytest.approx(4 * n0)
    r.extremites.flags.writeable = False
    N()
    t = r.extremites
    t.flags.writeable = True  # levé puis remis entre deux lectures : la vérification suivante compare les empreintes
    t *= 2
    t.flags.writeable = False
    sa.verifier_assemblages(halle, r, P, M)
    assert N() == pytest.approx(8 * n0)
    for k in r.combinaisons[src]["facteurs"]:  # coefficients changés en place
        r.combinaisons[src]["facteurs"][k] *= 3
    assert N() == pytest.approx(24 * n0) and lu() == pytest.approx(24 * l0, rel=1e-9)


def test_d47_100_puis_200_kn():
    """Le cas demandé : 100 kN, puis 200 kN."""
    m = ModeleStructure(points=[Point(id="A", x=0), Point(id="B", x=3)], barres=[Barre(id="b", i="A", j="B", profil="IPE200", materiau="S235")], appuis=[Appui(point="A", bloques=["dx", "dy", "dz", "rx", "ry", "rz"])],
                        cas=[CasCharge(id="G", nom="G")], charges_points=[ChargePoint(cas="G", point="B", fx=100.0)], combinaisons=[Combinaison(id="ELU1", facteurs={"G": 1.0}, origine="essai")])
    r = resultats.analyser(m, P, M)
    t = lambda: _un(ve.verifier_modele(m, r, P, M)["b"].controles, "traction").taux  # noqa: E731
    u = t()
    assert u == pytest.approx(100e3 / (sec("IPE200").c.A * 235))
    r.extremites = np.where(True, r.extremites * 2, 0)
    assert t() == pytest.approx(2 * u)
    vue = np.array(r.extremites)
    r.extremites = vue[:]  # une vue : l'appelant garde la main sur l'original, le résultat n'en dépend plus
    vue *= 5
    assert t() == pytest.approx(2 * u)


def test_d47_transmission_entre_processus(analyse, halle):
    a, src = halle.assemblages[0], analyse.sources("ELU")[0]
    sa.efforts_du_bout(analyse, a, src)
    q = pickle.loads(pickle.dumps(analyse))
    assert "_memoires" not in q.__dict__ and np.array_equal(q.extremites, analyse.extremites) and sa.efforts_du_bout(q, a, src) == sa.efforts_du_bout(analyse, a, src)
    with pytest.raises(ValueError, match="read-only"):
        q.extremites *= 2


# ---------------------------------------------------------------- D49 : tiges d'ancrage


@pytest.mark.parametrize("n", [1, 3, 5, 7])
def test_d49_nombre_impair_refuse(n):
    """La 0.15.1 posait 2 tiges pour 3 et en comptait 1,5 par file : 50 % de traction en trop."""
    p = ea.PiedPoteau(400, 300, 25, S235, 25, tiges=n, d_tige=20, entraxe=300, pince=50, ecart=120)
    with pytest.raises(DonneesInvalides, match="nombre pair"):
        ea.pied_poteau(p, sec("HEA200"), S235, K, -100e3, 20e6, 10e3)
    with pytest.raises(DonneesInvalides, match="nombre pair"):
        pb.positions(n, 300, 120)


@pytest.mark.parametrize("n", [2, 4, 6])
def test_d49_chaque_tige_existe_et_travaille(n):
    """Une position par tige déclarée, symétriques ; les tractions élastiques équilibrent N, My et Mz avec le béton (équilibre refait ici)."""
    X = pb.positions(n, 300, 120)
    assert len(X) == n and np.allclose(X.sum(0), 0) and len({tuple(x) for x in X}) == n
    dims = (190.0, 200.0, 10.0, 6.5, 40.0, 400.0, 300.0)
    T0 = pb.tractions_elastiques(dims, X, 50e3, 30e6, 0.0, 245, 250, 31000, 300)
    assert len(T0) == n and np.allclose(T0[X[:, 1] < 0], T0[X[:, 1] < 0][0]) and T0.max() > 0  # My seul : la file tendue partage également
    if n > 2:
        T = pb.tractions_elastiques(dims, X, 50e3, 30e6, 8e6, 245, 250, 31000, 300)
        assert T.argmax() == np.lexsort((X[:, 0], X[:, 1]))[0] or T.max() > T0.max()  # Mz charge davantage une tige d'angle
    lam = pb.multiple(dims, tuple(map(tuple, X.tolist())), 16.67, 60e3, 50e3, 10e6, 3e6 if n > 2 else 0.0)
    assert lam > 0


def test_d49_modele_et_maquette(halle, analyse):
    m = halle.model_copy(deep=True)
    a = next(q for q in m.assemblages if q.type == "pied")
    n = lambda: sum(p.assemblage == a.id and p.genre == "Tige" for p in modele_detail(m, P, soudures=False).pieces)  # noqa: E731
    assert n() == a.cotes["tiges"] or not n()
    a.cotes["tiges"] = 3
    v = sa.verifier_assemblages(m, analyse, P, M)[a.id]
    assert v.etat == "Impossible" and "nombre pair" in v.motif
    assert any("nombre pair" in x for x in modele_detail(m, P, soudures=False).anomalies)


@pytest.mark.parametrize("cote, v", [("n", 2.5), ("tg", math.nan)])
def test_d49_cote_non_entiere_ou_indefinie(halle, analyse, cote, v):
    """2,5 boulons devenaient 2 sans un mot."""
    m = halle.model_copy(deep=True)
    a = next(q for q in m.assemblages if q.type == "gousset")
    a.cotes[cote] = v
    x = sa.verifier_assemblages(m, analyse, P, M)[a.id]
    assert x.etat == "Impossible" and ("entier" in x.motif or "non définie" in x.motif)


# ---------------------------------------------------------------- D23 repris : platine sous deux moments

PL = ea.PlatineEncastrement(150, 440, 12, 70, [35, 115, 325, 405], 80, ea.Boulon(16), 6, 4, S235)


def test_d23_torsion_de_la_semelle_du_poteau():
    """Formule publiée (Neumann et Nuhic, par le manuel SCIA) : 0,3·bc·tfc²·fyc/√3. HEB 240 : 2,82 kN.m ; la 0.15.1 en comptait plus de quatre fois autant."""
    s, c = sec("IPE300"), sec("HEB240")
    q = _un(ea.verifier_encastrement(PL, s, S235, ea.Poteau(c, S235, 1.0, 0.0), K, 40e6, 30e3, 0.0, (0, 0, 1e6)), "moment_biaxial")
    attendu = 0.3 * 240 * 17**2 * 235 / math.sqrt(3) / 1e6
    assert q.valeurs["Mz,Rd"][0] == pytest.approx(attendu) == pytest.approx(2.823, abs=1e-3) and "torsion" in q.motif
    seul = _un(ea.verifier_encastrement(PL, s, S235, ea.Poteau(c, S235, 1.0, 0.0), K, 40e6, 30e3, 0.0), "moment").taux
    assert q.taux == pytest.approx(seul + 1 / attendu)


def test_d23_joint_de_continuite_bras_et_effort_normal():
    s = sec("IPE300")
    f = lambda N: {c.code: c for c in ea.verifier_encastrement(PL, s, S235, None, K, 40e6, 30e3, N, (0, 0, 1e6))}  # noqa: E731
    a = f(0.0)["moment_biaxial"]
    r = ea.encastrement(PL, s, S235, None, K)
    assert a.valeurs["Mz,Rd"][0] * 1e6 <= sum(r.FRd) / 2 * (80 / 2 + 150 / 4) * (1 + 1e-9)  # demi-semelle comprimée, centre au quart de la largeur
    n = 0.2 * s.c.A * 235
    b = f(-n)
    part = b["moment_normal"].taux - b["moment"].taux
    assert part > 0.05 and b["moment_biaxial"].taux == pytest.approx(a.taux + part)  # au-delà de 5 % de Npl, l'effort normal entre dans la somme
    assert "aucun exemple chiffré comparé" in a.motif


# ---------------------------------------------------------------- D50 : cordons des platines


def test_d50_cordons_au_moins_aussi_forts_que_le_joint():
    """EN 1993-1-8, 6.2.3(4). Un cordon trop mince passait si le moment de calcul était faible."""
    s, faible = sec("IPE300"), ea.PlatineEncastrement(150, 440, 12, 70, [35, 115, 325, 405], 80, ea.Boulon(16), 3, 3, S235)
    c = {x.code: x for x in ea.verifier_encastrement(faible, s, S235, None, K, 5e6, 5e3, 0.0)}
    assert c["soudure_semelle"].taux < 1 < c["soudure_joint"].taux
    r = ea.encastrement(faible, s, S235, None, K)
    lg = 2 * 150 - 7.1 - 2 * 15
    main = math.sqrt(2) * min(sum(r.FRd[:2]), 150 * 10.7 * 235) / (3 * lg) / (360 / (0.8 * 1.25))
    assert c["soudure_joint"].valeurs["semelle"][0] / c["soudure_joint"].valeurs["limite"][0] == pytest.approx(main)


def test_d50_traction_de_la_barre_dans_le_cordon():
    s = sec("IPE300")
    t = [_un(ea.verifier_encastrement(PL, s, S235, None, K, 10e6, 5e3, N), "soudure_semelle").valeurs["Ff"][0] for N in (0.0, 50e3, -50e3)]
    assert t[1] == pytest.approx(t[0] + 25) and t[2] == t[0]


# ---------------------------------------------------------------- D51 : taux indéfini


def test_d51_un_taux_indefini_n_est_jamais_perdu():
    """max(0,5 ; NaN) dépend de l'ordre : un contrôle indéfini pouvait disparaître derrière un contrôle satisfait."""
    for ordre in ((0.5, math.nan), (math.nan, 0.5)):
        d = {}
        for u in ordre:
            garder_le_pire(d, Controle("x", "x", "-", u))
        assert d["x"].taux is None and d["x"].etat == "non_traite" and etat_global(d.values()) == "Incomplet"


# ---------------------------------------------------------------- D52, D53 : catalogue, export et import


def _projet(n, halle):
    for x in bib.lignes():
        n.catalogues.enregistrer("profil", x["designation"], x["caracteristiques"], "Bibliothèque", x["famille"])
    for x in bib.lignes_aciers():
        n.catalogues.enregistrer("materiau", x["designation"], x["caracteristiques"], "Bibliothèque")
    pid = n.projets.creer(reference="AU", designation="Audit").id
    m = halle.model_copy(deep=True)
    n.catalogues.enregistrer("materiau", "Platine", M["S235"], "Essai")
    for a in m.assemblages:
        a.acier = "PLATINE"
    n.structure.enregistrer(pid, m)
    n.structure.analyser(pid)
    return pid


def test_d52_acier_de_platine_modifie_et_exporte(noyau, tmp_path, halle):
    """L'acier d'une platine n'entre pas dans l'analyse : la 0.15.1 gardait l'ancienne vérification après sa modification, et ne l'emportait pas dans l'export."""
    s, cle = noyau.structure, "PLATINE"
    if noyau.catalogues.trouver("materiau", "Platine"):
        cle = noyau.catalogues.trouver("materiau", "Platine").cle
    pid = _projet(noyau, halle)
    cle = noyau.catalogues.trouver("materiau", "Platine").cle
    m = s.charger(pid)
    for a in m.assemblages:
        a.acier = cle
    s.enregistrer(pid, m)
    if s.etat(pid) != "à jour":
        s.analyser(pid)
    i = next(a.id for a in m.assemblages if a.type == "continuite")
    avant = _un(s.assemblages(pid)[i].controles, "moment").taux
    noyau.catalogues.enregistrer("materiau", "Platine", {**M["S235"], "fy": {"valeur": 120, "unite": "MPa"}, "fu": {"valeur": 200, "unite": "MPa"}}, "Essai")
    assert s.etat(pid) == "à jour" and s.assemblages_connus(pid) is None
    assert _un(s.assemblages(pid)[i].controles, "moment").taux > 1.2 * avant
    f = noyau.projets.exporter(pid, tmp_path / "p.ccproj")
    autre = Noyau(Emplacements(tmp_path / "autre"), sauvegarde_auto=False)
    try:
        q = autre.projets.importer(f)
        autre.structure.analyser(q.id) if autre.structure.etat(q.id) != "à jour" else None
        v = autre.structure.assemblages(q.id)[i]
        assert v.etat != "Impossible" and _un(v.controles, "moment").taux > 1.2 * avant
    finally:
        autre.fermer()


def test_d53_import_tout_ou_rien(noyau, tmp_path, monkeypatch):
    """Disque plein pendant l'écriture des fichiers : la 0.15.1 laissait en base un projet sans ses fichiers, qu'on ne pouvait plus réimporter."""
    p = noyau.projets.creer(reference="IMP", designation="Import")
    d = noyau.projets.dossier(p.id) / "plans"
    d.mkdir(parents=True)
    (d / "a.txt").write_bytes(b"plan")
    f = noyau.projets.exporter(p.id, tmp_path / "i.ccproj")
    autre = Noyau(Emplacements(tmp_path / "vierge"), sauvegarde_auto=False)
    try:
        vrai = Path.write_bytes

        def plein(self, data):
            if self.name == "a.txt":
                raise OSError(28, "No space left on device")
            return vrai(self, data)

        monkeypatch.setattr(Path, "write_bytes", plein)
        with pytest.raises(DonneesInvalides, match="rien n'a été importé"):
            autre.projets.importer(f)
        assert not autre.projets.lister() and not autre.projets.dossier(p.id).exists()
        monkeypatch.setattr(Path, "write_bytes", vrai)
        q = autre.projets.importer(f)
        assert (autre.projets.dossier(q.id) / "plans" / "a.txt").read_bytes() == b"plan" and [x.name for x in autre.projets.dossier(q.id).parent.iterdir()] == [q.id]
    finally:
        autre.fermer()


# ---------------------------------------------------------------- D54 : combinaisons gardées


def test_d54_aucune_combinaison_gouvernante_ecartee():
    """EXEMPLE-1, toutes les combinaisons contre les gardées, contrôle par contrôle. La 0.15.1 perdait 1,7 % sur la flexion déviée de la panne PA5, qui ne gouvernait pas cette barre."""
    import gzip

    from charpente.structure.combinaisons import generer

    m = ModeleStructure.model_validate(json.loads(gzip.decompress((R / "demonstrations/0.15.0/EXEMPLE-1.modele.json.gz").read_bytes()))["modele"])
    toutes = generer(m, None, limite=40000)
    e = sel.etudier(m, P, M, toutes)
    garde = set().union(*e.des_barres("ELU").values(), *e.des_barres("ELS").values(), e.des_assemblages(), e.des_appuis())
    taux = {}
    for nom, cs in (("toutes", toutes), ("gardees", [c for c in toutes if c.id in garde])):
        x = m.model_copy(update={"combinaisons": cs})
        r = resultats.analyser(x, P, M)
        taux[nom] = {(i, c.code): c.taux or 0.0 for i, v in ve.verifier_modele(x, r, P, M).items() for c in v.controles if c.etat != "non_applicable"}
    assert len(garde) < len(toutes)
    perdus = {k: (taux["gardees"].get(k), u) for k, u in taux["toutes"].items() if u > (taux["gardees"].get(k) or 0.0) * 1.01 + 1e-9}
    assert not perdus


# ---------------------------------------------------------------- D55 à D57


def test_d55_diagnostics_distincts():
    """Chaque échec dit sa nature : insuffisamment contraint, instable."""
    m = ModeleStructure(points=[Point(id="A", x=0), Point(id="B", x=0, z=5)], barres=[Barre(id="b", i="A", j="B", profil="IPE200", materiau="S235")], appuis=[Appui(point="A", bloques=["dx", "dy", "dz"])], cas=[CasCharge(id="G", nom="G")],
                        charges_points=[ChargePoint(cas="G", point="B", fz=-5000.0)], combinaisons=[Combinaison(id="ELU1", facteurs={"G": 1.0}, origine="essai")])
    with pytest.raises(solveur.Instabilite) as e:
        resultats.analyser(m, P, M)
    assert e.value.nature == "Modèle insuffisamment contraint"
    m.appuis[0].bloques = ["dx", "dy", "dz", "rx", "ry", "rz"]
    m.options.second_ordre = True
    with pytest.raises(solveur.Instabilite, match="critique") as e:
        resultats.analyser(m, P, M)
    assert e.value.nature == "Modèle instable"


def test_d56_corniere_comprimee_non_declaree_satisfaite():
    """L'excentricité de l'attache par une aile n'est pas comptée : ce n'était qu'une réserve à côté d'un « Contrôles satisfaits »."""
    s = sec("L70X70X7")
    x = np.array([0.0, 1000.0, 2000.0])
    z = np.zeros(3)
    f = lambda N: ec.verifier(s, S235, K, ec.Parametres(2000, 2000, 2000), [ec.Efforts("c", x, z + N, z, z, z, z, z)])  # noqa: E731
    assert f(-20e3).etat == "Incomplet" and f(20e3).etat == "Contrôles satisfaits" and f(-20e3).taux > 0


def test_d57_plat_sur_tube_hors_du_domaine_lu():
    """D28 : seule la limite b0/t0 ≤ 30 a pu être lue ; elle vaut maintenant pour les deux sens de plat."""
    p = ea.PlatAme(100, 60, 6, 2, 1, 20, 35, 0, 35, 25, 25, ea.Boulon(12), 4, S235)
    t = lambda e: ec.Section.creer("T", "RHS", dict(h=160.0, b=160.0, t=e, ro=2 * e, ri=e))  # noqa: E731
    assert _un(ea.paroi_plat(p, t(5.0), S235, "ame", K, 5e3, 5e3, 0.0, False), "paroi_normale").taux is None  # b0/t0 = 32
    assert _un(ea.paroi_plat(p, t(6.0), S235, "ame", K, 5e3, 5e3, 0.0, False), "paroi_normale").taux > 0


# ---------------------------------------------------------------- solveur : solutions connues et logiciel indépendant (contre-épreuves)


def test_campagne_analytique():
    c = _outil("campagne_analytique").campagne()
    assert len(c) >= 27 and not [(x.id, x.ecart) for x in c if x.verdict != "satisfait"]


@pytest.mark.parametrize("n", [1, 2])
def test_ossature_entiere_contre_opensees_au_second_ordre(n):
    """OpenSees : bâtiment entier, charges multipliées pour que les effets du second ordre comptent (3 à 14 % sur les déplacements). Tolérances de la mission : 1 % sur les déplacements, les réactions et les efforts, 2 % sur les fréquences ; écarts constatés inférieurs à 0,07 %."""
    ref = json.loads((R / "tests" / "opensees" / f"EXEMPLE-{n}.json").read_text("utf-8"))
    z = _outil("ossature_opensees").exporter(R / "demonstrations" / "0.15.0" / f"EXEMPLE-{n}.modele.json.gz", None)
    vus = 0
    for c in (x[:-4] for x in z if x.endswith("_nom") and int(z[f"{x[:-4]}_ordre"]) == 2):
        o = ref[str(z[f"{c}_nom"])]
        ecart = lambda a, b: float(np.abs(np.asarray(a) - np.asarray(b)).max() / np.abs(np.asarray(b)).max())  # noqa: E731
        u, u1 = 1e3 * z[f"{c}_u"][:, :3], 1e3 * z[f"{c}_u1"][:, :3]
        assert ecart(u, o["u_mm"]) < 1e-3 < 0.03 < ecart(u1, o["u_mm"])
        assert ecart((z[f"{c}_r"] * z["bloque"])[o["appuis"], :3], np.array(o["reactions"])[:, :3]) < 1e-3
        e = z[f"{c}_ext"]
        assert ecart(e[:, 6], o["N"]) < 1e-3 and ecart(np.c_[e[:, [4, 10]], e[:, [5, 11]]], np.c_[np.array(o["My"]), np.array(o["Mz"])]) < 1e-3
        vus += 1
    assert vus == 3 and np.abs(z["freq"] / np.array(ref["Hz"]) - 1).max() < 1e-3


def test_d58_step_garde_la_longueur_de_chaque_piece(tmp_path):
    """Deux pièces de même repère à 0,3 mm près : l'export STEP les dessinait identiques. Relu par le lecteur d'Open CASCADE."""
    pytest.importorskip("OCP")
    from OCP.STEPControl import STEPControl_Reader
    from OCP.TopAbs import TopAbs_SOLID
    from OCP.TopExp import TopExp_Explorer

    from charpente.detail import solides as so
    from charpente.detail.pieces import signature

    lg = 3.0002  # m : même signature, 0,2 mm de plus
    m = ModeleStructure(points=[Point(id="A", x=0), Point(id="B", x=3), Point(id="C", x=0, y=2), Point(id="D", x=lg, y=2)], barres=[Barre(id=i, i=a, j=b, profil="IPE200", materiau="S235") for i, a, b in (("b1", "A", "B"), ("b2", "C", "D"))])
    d = modele_detail(m, P)
    assert signature(d.pieces[0]) == signature(d.pieces[1])
    so.exporter_step(d, tmp_path / "a.step")
    q = STEPControl_Reader()
    q.ReadFile(str(tmp_path / "a.step"))
    q.TransferRoots()
    x, v = TopExp_Explorer(q.OneShape(), TopAbs_SOLID), []
    while x.More():
        v.append(so.volume(x.Current()))
        x.Next()
    assert max(v) / min(v) == pytest.approx(lg / 3, rel=1e-7)


def _volume_du_maillage(g):
    """Somme des tétraèdres signés, m³ : deux solides superposés comptent deux fois."""
    v, f = np.array(g.verts).reshape(-1, 3), np.array(g.faces).reshape(-1, 3)
    a, b, c = (v[f[:, i]] - v.mean(0) for i in range(3))
    return abs(np.einsum("ij,ij->i", a, np.cross(b, c)).sum()) / 6


def test_d59_ifc_d_une_barre_coupee_en_v(tmp_path):
    """Buton coupé en V sous un faîtage : l'IFC superposait deux tubes entiers au lieu de ses deux moitiés. Relu par IfcOpenShell."""
    pytest.importorskip("ifcopenshell")
    import gzip

    import ifcopenshell
    from ifcopenshell import geom

    from charpente.detail import ifc
    from charpente.detail import solides as so

    m = ModeleStructure.model_validate(json.loads(gzip.decompress((R / "demonstrations" / "0.16.0" / "EXEMPLE-3.modele.json.gz").read_bytes()))["modele"])
    d = modele_detail(m, P)
    d.pieces = [p for p in d.pieces if p.genre == "Profilé" and len(p.corps) > 1]
    assert [p.id for p in d.pieces] == ["AM5", "AM24", "AM43"]
    ifc.exporter(d, m, tmp_path / "a.ifc", "essai", "essai")
    f, reg = ifcopenshell.open(str(tmp_path / "a.ifc")), geom.settings()
    reg.set("use-world-coords", True)
    reg.set("mesher-linear-deflection", 0.00001)
    for p in d.pieces:
        o = next(o for o in f.by_type("IfcElement") if o.Name == p.id)
        g = geom.create_shape(reg, o).geometry
        assert _volume_du_maillage(g) * 1e9 == pytest.approx(so.volume(so.dans_le_modele(p)), rel=2e-3)
        assert (np.array(g.verts).reshape(-1, 3) * 1e3).max(0)[2] == pytest.approx(_haut(so.dans_le_modele(p)), abs=0.1)
    lues, _ = ifc.lire(tmp_path / "a.ifc")
    assert {b.profil for b in lues} == {"SHS60X60X3H"}  # le profilé reste reconnu à l'importation


def _haut(forme):
    from OCP.Bnd import Bnd_Box
    from OCP.BRepBndLib import BRepBndLib

    b = Bnd_Box()
    BRepBndLib.AddOptimal_s(forme, b, False, False)
    return b.CornerMax().Z()


def test_d60_l_ecrou_est_perce(halle):
    """La tige traversait un écrou plein : comptée deux fois dans la masse de la boulonnerie (jusqu'à 16 %) et dans l'IFC. À la main : tige + tête + écrou annulaire."""
    pytest.importorskip("OCP")
    from charpente.detail import solides as so
    from charpente.normes.ec3_assemblages import BOULONS

    vus = [p for p in modele_detail(halle, P).pieces if p.genre in ("Boulon", "Tige")]
    assert {p.genre for p in vus} == {"Boulon", "Tige"}
    for p in vus:
        x, L = p.dimensions["d"], p.dimensions["L"]
        hexa, rond = math.sqrt(3) / 2 * BOULONS[int(x)][1] ** 2, math.pi * x**2 / 4
        v = rond * L + (hexa - rond) * 0.85 * x + (hexa * 0.65 * x if p.genre == "Boulon" else 0)
        assert p.volume == pytest.approx(v, rel=1e-3) and so.volume(so.solide(p)) == pytest.approx(v, rel=1e-3)


def test_d61_le_bilan_nomme_les_liaisons_non_definies():
    """EXEMPLE-3 : les trois soudures de faîtage manquantes n'étaient pas citées par le bilan du projet, parce que ces membrures portent d'autres attaches. EXEMPLE-1 et 2 n'en ont aucune."""
    import gzip

    from charpente.structure.bilan import bilan_projet, sans_assemblage

    lire = lambda n: ModeleStructure.model_validate(json.loads(gzip.decompress((R / "demonstrations" / "0.16.0" / f"EXEMPLE-{n}.modele.json.gz").read_bytes()))["modele"])  # noqa: E731
    m = lire(3)
    assert any(x.startswith("Assemblages : 3 bout(s) de barre sans assemblage défini (MS2, MS4, MS6)") for x in bilan_projet(m, "à jour", None, None, None).manques)
    for n in (1, 2):
        m = lire(n)
        assert sans_assemblage(m) == []
        for x in m.assemblages:  # tout assemblage retiré est réclamé, quel que soit son nœud
            reste = m.model_copy(update={"assemblages": [y for y in m.assemblages if y is not x]})
            r = sans_assemblage(reste)
            assert len(r) == 1 and r[0] in (x.barre, x.support), (x.id, r)  # joint entre deux barres : l'une ou l'autre
