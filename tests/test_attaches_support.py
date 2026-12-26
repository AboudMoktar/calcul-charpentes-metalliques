"""D19 à D21 : place réelle d'un plat d'âme sur son support (tube ou âme d'un I), et interférences comptées dans une solution adoptée."""

import pytest

from charpente.conception import atelier, attaches
from charpente.detail import solides as so
from charpente.detail.pieces import ModeleDetail, modele_detail
from charpente.normes import ec3_assemblages as ea
from charpente.normes import ec3_barres as ec
from charpente.sections import bibliotheque as bib
from charpente.structure.assemblages import proposer
from charpente.structure.modele import Assemblage, Barre, ModeleStructure, Point
from charpente.structure.verification import acier_du_catalogue, section_du_catalogue

P = {x["cle"]: x["caracteristiques"] for x in bib.lignes()}
M = {x["cle"]: x["caracteristiques"] for x in bib.lignes_aciers()}
K = ec.Coefficients(1.0, 1.0, 1.25, "essai")
sec = lambda n: section_du_catalogue(n, P[n])  # noqa: E731
S235 = acier_du_catalogue("S235", M["S235"], 10)


def croisement(support, poutre="IPE200", **cotes):
    """Une poutre attachée par un plat d'âme au milieu d'un support horizontal, perpendiculairement."""
    m = ModeleStructure(points=[Point(id="A", x=-2, y=0, z=3), Point(id="B", x=2, y=0, z=3), Point(id="N", x=0, y=0, z=3), Point(id="C", x=0, y=4, z=3)])
    m.barres = [Barre(id="S", i="A", j="B", profil=support, materiau="S235", nature="Poutre"), Barre(id="PA", i="N", j="C", profil=poutre, materiau="S235", nature="Panne")]
    m.assemblages = [Assemblage(id="PL", type="plat_ame", barre="PA", bout="i", support="S", face="ame", diametre=12, cotes={**proposer("plat_ame", sec(poutre), None, 12), "hp": 75, "p1": 35, "e1": 20, **cotes})]
    return m


def heurts(m):
    d = modele_detail(m, P)
    return [{x.a, x.b} for x in so.interferences(ModeleDetail([p for p in d.pieces if p.id in ("S", "PA")], []))], d.anomalies


def test_une_panne_plus_haute_que_le_tube_qui_la_porte_ne_le_touche_pas():
    """D19 : 200 mm sur un tube de 140 mm. Le tube n'a pas de semelles : la panne s'arrête devant sa face. L'alerte doit dire la même chose que les solides exacts."""
    pytest.importorskip("OCP")
    h, anomalies = heurts(croisement("SHS140X140X6.3H"))
    assert h == [] and anomalies == []


def test_l_alerte_reste_quand_la_panne_heurte_les_semelles_d_un_i():
    pytest.importorskip("OCP")
    h, anomalies = heurts(croisement("IPE180", z=35, e2b=25))
    assert h == [{"S", "PA"}] and len(anomalies) == 1 and "semelles" in anomalies[0]


@pytest.mark.parametrize("support, face, place", [("SHS140X140X6.3H", "ame", 140 - 3 * 6.3), ("SHS70X70X3.6H", "ame", 70 - 3 * 3.6), ("HEA120", "ame", 114 - 2 * (8 + 12))])
def test_plat_plus_haut_que_la_partie_plane_du_support(support, face, place):
    """D20 : le plat se soude sur la partie plane du support, entre les arrondis d'un tube ou les congés d'un I."""
    plat = lambda hp: ea.PlatAme(hp, 60, 6, 2, 1, 20, 35, 0, 35, 25, 25, ea.Boulon(12, "8.8"), 4, S235)  # noqa: E731
    for hp in (place - 1, place + 1):
        c = {x.code: x for x in ea.paroi_plat(plat(hp), sec(support), S235, face, K, 10e3, 0.0)}["paroi_hauteur"]
        assert c.taux == pytest.approx(hp / place) and (c.etat == "satisfait") == (hp < place)


def test_les_plats_proposes_tiennent_sur_leur_support():
    """La recherche ne propose que des plats qui tiennent à la fois dans l'âme de la barre et sur le support."""
    for support, place in (("HEA120", 74.0), ("HEA160", 104.0), ("SHS140X140X6.3H", 121.1)):
        c = list(attaches._candidats("plat_ame", sec("IPE200"), sec(support), None, False, 1.0, 10.0, "ame"))
        assert c and max(x["hp"] for _, x in c) <= place + 1e-6
    assert max(x["hp"] for _, x in attaches._candidats("plat_ame", sec("IPE200"), sec("HEA120"), None, False, 1.0, 10.0, "aile")) > 74  # sur la semelle, le plat est libre en hauteur


def test_interferences_comptees_et_annoncees():
    """D21 : une solution dont les pièces s'interpénètrent ne peut pas être annoncée satisfaite."""
    pytest.importorskip("OCP")
    r = atelier.bilan_interferences(croisement("IPE180", z=35, e2b=25), P)
    assert r["nombre"] == 1 and r["groupes"][0][1] == 1 and r["groupes"][0][2] > 0
    assert "s'interpénètrent" in atelier.note_interferences(r)
    propre = atelier.bilan_interferences(croisement("SHS140X140X6.3H"), P)
    assert propre["nombre"] == 0 and "aucune" in atelier.note_interferences(propre).lower()
    assert "non contrôlées" in atelier.note_interferences(None)
