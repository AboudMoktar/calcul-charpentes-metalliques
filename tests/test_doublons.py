"""Doubles comptages : ce qui en est un, ce qui n'en est pas un, et ce que le logiciel en fait."""

import pytest

from charpente.domaine.erreurs import DonneesInvalides
from charpente.sections import bibliotheque as bib
from charpente.structure import doublons, surfaces
from charpente.structure.analytique import controler
from charpente.structure.doublons import CERTAIN, POSSIBLE, PROBABLE, chercher, declarer
from charpente.structure.modele import SAISIE, Appui, Barre, CasCharge, ChargeBarre, ChargePanneau, ChargePoint, ChargeSurface, GroupeCharges, ModeleStructure, Panneau, Point, Surface

P, M = {x["cle"]: x["caracteristiques"] for x in bib.lignes()}, {x["cle"]: x["caracteristiques"] for x in bib.lignes_aciers()}


def plancher(**k) -> ModeleStructure:
    """6 × 4 m, trois solives de 4 m espacées de 3 m sur deux poutres, quatre poteaux. La solive S2 porte 3 m de large, les rives 1,5 m."""
    pts = {"A": (0, 0, 3), "B": (3, 0, 3), "C": (6, 0, 3), "D": (0, 4, 3), "E": (3, 4, 3), "F": (6, 4, 3), "a": (0, 0, 0), "c": (6, 0, 0), "d": (0, 4, 0), "f": (6, 4, 0)}
    b = lambda i, x, y, p="IPE200", **o: Barre(id=i, i=x, j=y, profil=p, materiau="S235", **o)  # noqa: E731
    m = ModeleStructure(type_analyse="espace", points=[Point(id=i, x=x, y=y, z=z) for i, (x, y, z) in pts.items()], appuis=[Appui(point=p, bloques=["dx", "dy", "dz", "rx", "ry", "rz"]) for p in "acdf"],
                        barres=[b("X1", "A", "C"), b("X2", "D", "F"), b("S1", "A", "D"), b("S2", "B", "E"), b("S3", "C", "F"), *(b("P" + x, x, x.upper(), "HEA160") for x in "acdf")],
                        cas=[CasCharge(id="G", poids_propre=True), CasCharge(id="G2"), CasCharge(id="Q", nature="Exploitation", categorie="B : bureaux"), CasCharge(id="N1", nature="Neige"), CasCharge(id="N2", nature="Neige")])
    m.surfaces = [Surface(id="F1", barres=["X1", "X2", "S1", "S2", "S3"], porteuse="S2", charges=[ChargeSurface(cas="G", q=-1.0, libelle="Isolation", origine="fiche"), ChargeSurface(cas="Q", q=-2.5, libelle="Bureaux", origine="EN 1991-1-1")])]
    return m


def directe(m, barre="S2", cas="G", q=-3.0, libelle="", **k):
    m.charges_barres.append(ChargeBarre(cas=cas, barre=barre, q1=q, libelle=libelle, source=SAISIE, **k))
    return m


def niveaux(m):
    return [d.niveau for d in chercher(m, P, M) if d.ouvert]


def test_une_surface_seule_n_est_pas_un_doublon():
    assert chercher(plancher(), P, M) == []


def test_part_de_la_surface_ressaisie_sur_la_solive():
    """1 kN/m² sur 3 m de large font 3 kN/m : la même valeur entrée à la main, sans désignation, est presque sûrement la même charge."""
    d, = chercher(directe(plancher()), P, M)
    assert d.niveau == PROBABLE and d.elements == ["S2"] and "F1" in d.a and "Isolation" in d.a and "-12 kN" in d.valeurs and d.ou == ("barre", 0)
    assert niveaux(directe(plancher(), q=-3.02)) == [PROBABLE]  # l'arrondi d'un calcul à la main
    assert niveaux(directe(plancher(), libelle="isolations")) == [CERTAIN]  # même désignation, même place, même valeur
    assert niveaux(directe(plancher(), libelle="Isolation", q=-5)) == [PROBABLE]  # même désignation, autre valeur


@pytest.mark.parametrize("k", [dict(libelle="Cloison lourde"), dict(cas="N1", libelle=""), dict(barre="X1", q=-3.0, libelle="Garde-corps"), dict(q=3.0), dict(direction="x", libelle="")])
def test_charges_semblables_mais_distinctes(k):
    """Autre désignation, autre nature, autre barre, autre sens, autre direction : même valeur ou non, ce ne sont pas des doublons."""
    assert niveaux(directe(plancher(), **k)) == []


def test_meme_nature_sans_designation_est_seulement_possible():
    m = directe(directe(plancher(), q=-1.7), barre="S1", q=-0.8)
    d, = chercher(m, P, M)
    assert d.niveau == POSSIBLE and d.elements == ["S2", "S1"] and "Désignez" in d.risque


def test_deux_cas_permanents_s_ajoutent_deux_neiges_non():
    assert niveaux(directe(plancher(), cas="G2")) == [PROBABLE]
    m = plancher()
    m.surfaces[0].charges = [ChargeSurface(cas="N1", q=-1, libelle="Neige")]
    assert niveaux(directe(m, cas="N2", libelle="Neige")) == []  # jamais ensemble dans une combinaison
    assert niveaux(directe(m, cas="N1", libelle="Neige")) == [CERTAIN]
    m = plancher()
    m.cas.append(CasCharge(id="Q2", nature="Exploitation", categorie="B : bureaux"))
    directe(m, cas="Q2", q=-7.5)
    assert niveaux(m) == [PROBABLE]
    m.incompatibles = [["Q", "Q2"]]
    assert niveaux(m) == []
    m.incompatibles, m.groupes_charges = [], [GroupeCharges(nom="Positions", mode="un_seul")]
    m.cas[2].groupe = m.cas[-1].groupe = "Positions"
    assert niveaux(m) == []


def test_somme_des_couches_ressaisie():
    m = plancher()
    m.surfaces[0].charges.append(ChargeSurface(cas="G", q=-0.6, libelle="Faux plafond"))
    d, = chercher(directe(m, q=-4.8), P, M)
    assert d.niveau == PROBABLE and "toutes les couches" in d.a
    assert niveaux(directe(plancher(), q=-4.8, libelle="Cloison")) == []


def test_charge_trapezoidale_et_etendue_partielle():
    m = plancher()
    assert niveaux(directe(m, q=-2.0, q2=-4.0)) == [PROBABLE]  # même résultante
    assert niveaux(directe(plancher(), q=-30.0, a=0.0, b=0.4)) == [POSSIBLE]  # une charge presque ponctuelle : le même total ne suffit pas


def test_reaction_reportee_a_la_main():
    """La solive S2 mène déjà 6 kN à X1 au point B : les y poser en plus double la charge. Un équipement désigné ne le fait pas."""
    m = plancher()
    m.charges_points.append(ChargePoint(cas="G", point="B", fz=-6, source=SAISIE))
    d, = chercher(m, P, M)
    assert d.niveau == PROBABLE and d.elements == ["B", "S2"] and d.ou == ("point", 0)
    m.charges_points[0].libelle = "Climatiseur"
    assert niveaux(m) == [POSSIBLE]
    m.charges_points[0].fz = -4
    assert niveaux(m) == []
    m = plancher()
    m.charges_barres.append(ChargeBarre(cas="G", barre="X1", genre="ponctuelle", q1=-6, a=3, source=SAISIE))
    assert niveaux(m) == [PROBABLE]


def test_deux_surfaces_qui_se_recouvrent():
    m = plancher()
    m.surfaces.append(Surface(id="F2", barres=["X1", "X2", "S1", "S3"], charges=[ChargeSurface(cas="G", q=-1.0, libelle="Isolation")]))
    d, = chercher(m, P, M)
    assert d.niveau == CERTAIN and d.elements == ["F1", "F2"] and "24 m²" in d.valeurs
    m.surfaces[1].charges[0].libelle = "Chape"
    assert niveaux(m) == []  # deux couches différentes, sur deux surfaces
    m.surfaces[1].charges[0].libelle = ""
    assert niveaux(m) == [PROBABLE]
    # la même couche sur deux zones voisines n'est pas un doublon
    m.surfaces[1].charges = []
    m.surfaces[0].charges = [ChargeSurface(cas="Q", q=-2.5, libelle="Bureaux", zone=[["A", "B", "E"]])]
    m.surfaces[1] = Surface(id="F2", barres=["X1", "X2", "S1", "S2", "S3"], charges=[ChargeSurface(cas="Q", q=-2.5, libelle="Bureaux", zone=[["B", "C", "F"]])])
    assert niveaux(m) == []


def test_surface_et_panneau():
    m = plancher()
    m.panneaux = [Panneau(id="T", points=["A", "C", "F", "D"], epaisseur=8, materiau="S235")]
    m.charges_panneaux = [ChargePanneau(cas="G", panneau="T", q=-1.0, libelle="Isolation", source=SAISIE)]
    assert niveaux(m) == [CERTAIN]
    m.charges_panneaux = [ChargePanneau(cas="G2", panneau="T", q=-0.616, source=SAISIE)]  # 8 mm d'acier : 0,616 kN/m²
    d, = chercher(m, P, M)
    assert d.niveau == PROBABLE and "poids propre" in d.a and d.elements == ["T"]


def test_poids_propre_deux_fois():
    m = plancher()
    m.cas[1].poids_propre = True
    d, = chercher(m, P, M)
    assert d.niveau == CERTAIN and [x.gravite for x in controler(m, P, M) if "poids propre" in x.texte] == ["bloquant"]
    with pytest.raises(DonneesInvalides, match="ne peut pas être compté deux fois"):
        declarer(m, d.cle, "je le veux")
    g = 22.4 * 9.81 / 1000  # IPE 200
    m = directe(plancher(), barre="X1", cas="G2", q=-round(g, 2))
    assert niveaux(m) == [PROBABLE]
    m = directe(plancher(), barre="X1", cas="G2", q=-round(g, 2), libelle="Chemin de câbles")
    assert niveaux(m) == []


def test_lignes_identiques_selon_leur_origine():
    m = directe(directe(plancher(), barre="X1", libelle="", q=-0.7), barre="X1", libelle="", q=-0.7)
    assert PROBABLE in niveaux(m)
    for c, t in zip(m.charges_barres, ("Rayonnage A", "Rayonnage B"), strict=True):
        c.libelle = t
    assert niveaux(m) == []
    for c in m.charges_barres:
        c.libelle, c.source = "", "Climat"
    assert niveaux(m) == []  # panne faîtière chargée par ses deux versants : le générateur les a voulues
    for c in m.charges_barres:
        c.source = ""
    assert POSSIBLE in niveaux(m) and PROBABLE not in niveaux(m)


def test_declaration_d_independance_tombe_quand_une_charge_change():
    m = directe(plancher())
    cle = chercher(m, P, M)[0].cle
    with pytest.raises(DonneesInvalides, match="pourquoi"):
        declarer(m, cle, " ")
    declarer(m, cle, "Seconde couche posée sous la solive", "M. A.", "31/12/2026")
    d, = chercher(m, P, M)
    assert not d.ouvert and d.declare.startswith("Seconde") and niveaux(m) == []
    assert not [x for x in controler(m, P, M) if "Double comptage" in x.texte]
    m2 = m.model_copy(deep=True)
    m2.surfaces[0].charges[0].q = -1.005
    assert niveaux(m2) == [PROBABLE]
    m2 = m.model_copy(deep=True)
    m2.charges_barres[0].libelle = "Isolation"
    assert niveaux(m2) == [CERTAIN]
    with pytest.raises(DonneesInvalides, match="n'existe plus"):
        declarer(m, "inconnue", "raison")


def test_rien_n_est_supprime_et_l_analyse_est_refusee():
    m = directe(plancher(), libelle="Isolation")
    avant = m.model_dump()
    c = controler(m, P, M)
    assert [x.gravite for x in c if "Double comptage" in x.texte] == ["bloquant"] and m.model_dump() == avant
    m.charges_barres[0].libelle = ""
    assert [x.gravite for x in controler(m, P, M) if "Double comptage" in x.texte] == ["avertissement"]


def test_etiquettes_sans_effet_sur_l_analyse():
    """Nommer une charge ne change pas les efforts : l'analyse et les vérifications restent à jour. Un modèle sans étiquette garde l'empreinte qu'il avait."""
    from charpente.structure import dependances, selection

    m = directe(plancher())
    e = [m.empreinte_analyse(), selection.empreinte(m), *(dependances.cle(m, k) for k in dependances.EXCLUS)]
    m.charges_barres[0].libelle, m.charges_barres[0].origine = "Isolation", "plan 12"
    m.surfaces[0].charges[0].origine = "autre fiche"
    declarer(m, chercher(m, P, M)[0].cle, "distinctes")
    assert e == [m.empreinte_analyse(), selection.empreinte(m), *(dependances.cle(m, k) for k in dependances.EXCLUS)]
    d = ModeleStructure._sans_neuf(plancher().model_dump(mode="json"))
    assert not {"groupes_charges", "incompatibles", "independances"} & set(d) and "groupe" not in d["cas"][0] and "expression" not in d["annexe"] and "zone" not in d["surfaces"][0]["charges"][0]


def test_registre_des_charges():
    m = directe(plancher(), libelle="Cloison", origine="plan A3")
    m.charges_barres.append(ChargeBarre(cas="N1", barre="X1", q1=-1, source="Climat"))
    m.charges_barres.append(ChargeBarre(cas="N1", barre="X2", q1=-1, source="Climat"))
    r = doublons.registre(m)
    s = next(x for x in r if x.designation == "Isolation")
    assert s.total == pytest.approx(-24) and s.vers[0] == "S2 -12 kN" and len(s.vers) == 3 and s.origine == "fiche"
    assert next(x for x in r if x.designation == "Cloison").origine == "plan A3" and next(x for x in r if x.producteur == "Climat").ou == "2 charge(s) de barre" and r[0].producteur == "Poids propre"


def test_zone_d_une_charge():
    """Une travée chargée sur deux : la surface ne charge que la zone, et la zone perdue est signalée."""
    m = plancher()
    m.surfaces[0].charges = [ChargeSurface(cas="Q", q=-2, zone=[["A", "B", "E"]])]
    d = {c.barre: c.q1 * (c.b - c.a) for c in surfaces.derivees(m)}
    assert d == pytest.approx({"S1": -12, "S2": -12})
    m.surfaces[0].charges[0].zone = [["A", "C", "F"]]
    pb, _ = surfaces.defauts(m)
    assert "n'existe plus" in pb[0]
