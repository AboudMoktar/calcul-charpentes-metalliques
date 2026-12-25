"""Chaque commande de dessin, pilotée comme par un utilisateur : clics, clavier, Entrée."""

import math

import pytest

from charpente.cao.commandes import OUTILS, Session, coordonnees
from charpente.cao.document import Dessin, courbe
from charpente.domaine.erreurs import DonneesInvalides

IPE = ("I", dict(h=200.0, b=100.0, tw=5.6, tf=8.5, r=12.0))


@pytest.fixture
def s():
    return Session(Dessin(), lambda: {"IPE 200": IPE, "L 70": ("L", dict(h=70.0, b=70.0, t=7.0, r=9.0, r2=4.5))})


def jouer(s, nom, *reponses):
    s.lancer(nom)
    for r in reponses:
        s.ecrire(r) if isinstance(r, str) else s.envoyer(r)


def lg(e):
    return sum(x.longueur for x in courbe(e).elements)


def test_saisie_des_coordonnees():
    assert coordonnees("100;50") == (100, 50) and coordonnees("12,5 -3") == (12.5, -3)
    assert coordonnees("@10;5", (100, 100)) == (110, 105)
    assert coordonnees("@100<90", (0, 0)) == pytest.approx((0, 100))
    assert coordonnees("50", (0, 0), (3, 4)) == pytest.approx((30, 40))
    for t in ("abc", "1;2;3", "50"):
        with pytest.raises(DonneesInvalides):
            coordonnees(t)
    with pytest.raises(DonneesInvalides):
        coordonnees("@1;1")


def test_ligne_au_clavier(s):
    s.ecrire("L")
    for t in ("0;0", "@100;0", "@50<90", ""):
        s.ecrire(t)
    assert [lg(e) for e in s.d.entites()] == [100, 50] and s.demande is None
    s.ecrire("")  # Entrée : répète la dernière commande
    assert s.nom == "Ligne"
    s.abandonner()
    with pytest.raises(DonneesInvalides, match="inconnue"):
        s.ecrire("zzz")


def test_toutes_les_commandes_de_dessin(s):
    jouer(s, "Polyligne", (0, 0), (10, 0), (10, 10), (0, 0))
    jouer(s, "Rectangle", (0, 0), (30, 20))
    jouer(s, "Cercle", (0, 0), "@25;0")
    jouer(s, "Arc", (0, 0), (5, 5), (10, 0))
    jouer(s, "Polygone", "8", (0, 0), (10, 0))
    jouer(s, "Ellipse", (0, 0), (10, 0), (0, 20))
    jouer(s, "Point", (1, 1), None)
    jouer(s, "Texte", (0, 0), "3,5", "Repère P1")
    s.sel = [s.d.entites()[1]]
    jouer(s, "Hachures", "Pleine")
    jouer(s, "Cote horizontale", (0, 0), (30, 0), (0, -10), (50, 0), (0, -10), None)
    jouer(s, "Cote alignée", (0, 0), (30, 40), (0, 10), None)
    jouer(s, "Cote de rayon", (s.d.entites()[2], (25, 1)))
    jouer(s, "Cote de diamètre", (s.d.entites()[2], (25, 1)))
    jouer(s, "Cote d'angle", (0, 0), (10, 0), (0, 10), (5, 5))
    t = [e.dxftype() for e in s.d.entites()]
    assert t.count("DIMENSION") == 6 and set(t) >= {"LWPOLYLINE", "CIRCLE", "ARC", "ELLIPSE", "POINT", "TEXT", "HATCH"}
    assert s.d.entites()[0].closed and s.d.entites()[2].dxf.radius == 25 and s.d.entites()[7].dxf.height == 3.5 * s.d.echelle
    jouer(s, "Mesurer", (0, 0), (30, 40))
    assert "Distance 50 ;" in s.message
    s.sel = s.d.entites()[1:2]
    jouer(s, "Aire")
    assert "Aire 6,00 cm²" in s.message


def test_commandes_de_modification(s):
    d = s.d
    a, b = d.ligne((0, 0), (100, 0)), d.ligne((50, -50), (50, 50))
    s.sel = [a]
    jouer(s, "Copier", (0, 0), "@0;10", "@0;20", None)
    assert len(d.entites()) == 4
    jouer(s, "Ajuster", (a, (75, 0)), None)
    assert min(lg(e) for e in d.entites()) == 50
    jouer(s, "Décaler", "5", (b, (50, 0)), (60, 0), None)
    assert courbe(d.entites()[-1]).elements[0].a[0] == 55
    s.sel = [b]
    jouer(s, "Tourner", (50, 0), "90")
    assert courbe(s.sel[0]).elements[0].point(0) == pytest.approx((100, 0))
    jouer(s, "Déplacer", (0, 0), (0, 5))
    jouer(s, "Mettre à l'échelle", (0, 0), "2")
    assert lg(s.sel[0]) == pytest.approx(200)
    jouer(s, "Symétrie", (0, 0), (0, 1), "Non")
    n = len(d.entites())
    s.sel = [d.entites()[0]]
    jouer(s, "Réseau", "3", "10", "2", "20")
    assert len(d.entites()) == n + 5
    s.sel = [d.entites()[0]]
    jouer(s, "Réseau polaire", (0, 0), "4", "360")
    s.sel = [d.entites()[0]]
    jouer(s, "Effacer")
    r = d.rectangle((1000, 0), (1100, 50))
    jouer(s, "Raccorder", "5", (r, (1050, 0)), (r, (1100, 25)))
    s.sel = [d.entites()[-1]]
    jouer(s, "Décomposer")
    assert len(s.sel) == 5
    jouer(s, "Joindre")
    assert lg(s.sel[0]) == pytest.approx(300 - 10 + 2.5 * math.pi)
    jouer(s, "Créer un bloc", "TOTO", (1000, 0))
    jouer(s, "Insérer un bloc", "TOTO", "1", "0", (2000, 0), None)
    assert d.entites()[-1].dxftype() == "INSERT"
    e, f = d.ligne((3000, 0), (3100, 0)), d.ligne((3000, 0), (3000, 100))
    jouer(s, "Chanfreiner", "10", "10", (e, (3090, 0)), (f, (3000, 90)))
    e = d.ligne((4000, 0), (4100, 0))
    jouer(s, "Couper", (e, (4050, 0)), (4040, 0), (4060, 0))
    assert [lg(x) for x in d.entites()[-2:]] == [40, 40]
    e = d.ligne((5000, 0), (5010, 0))
    d.ligne((5050, -10), (5050, 10))
    jouer(s, "Prolonger", (e, (5009, 0)), None)
    assert lg(d.entites()[-1]) == 50
    r = d.rectangle((6000, 0), (6100, 50))
    jouer(s, "Étirer", (6050, -10), (6110, 60), (0, 0), "@25;0")
    assert lg(d.entites()[-1]) == 350
    while d.annuler():
        pass
    assert d.entites() == []


def test_commandes_de_charpente(s):
    jouer(s, "Section de profilé", "IPE 200", "0", (0, 0), (500, 0), None)
    assert [e.dxf.name for e in s.d.entites()] == ["SECTION_IPE_200"] * 2
    q, n = s.d.accrocher((50, 100), 3)
    assert q == pytest.approx((50, 100)) and n == "extremite"  # coin haut droit de l'aile
    jouer(s, "Élévation de profilé", "IPE 200", "Âme", (0, 1000), "@3000<30")
    jouer(s, "Perçage", "22", "2", "70", "3", "60", (0, 0), None)
    assert sum(e.dxftype() == "CIRCLE" for e in s.d.entites()) == 6
    jouer(s, "Repère", "P1", (0, 0), (100, 100))
    jouer(s, "Cote de niveau", (0, 6000), None)
    assert any(e.dxftype() == "TEXT" and e.dxf.text == "+6,000" for e in s.d.entites())
    jouer(s, "Soudure", "5", (0, 0), (100, 50), "Oui")
    jouer(s, "Axe de file", "A", (0, -100), (0, 1000))
    n = len(s.d.entites())
    jouer(s, "Cadre et cartouche", "A3", "Détail", (0, 0))
    assert len(s.d.entites()) > n + 10
    s.d.annuler()
    assert len(s.d.entites()) == n  # une commande, une annulation
    vide = Session(Dessin())
    with pytest.raises(DonneesInvalides, match="bibliothèque"):
        vide.lancer("Section de profilé")
    assert vide.demande is None


def test_erreurs_sans_degat(s):
    e = s.d.ligne((0, 0), (10, 0))
    n = len(s.d.avant)
    for nom, r in (("Raccorder", ["5", (e, (1, 0)), (e, (2, 0))]), ("Rectangle", [(0, 0), (0, 5)]), ("Cote horizontale", [(0, 0), (0, 5), (1, 1)])):
        with pytest.raises(DonneesInvalides):
            jouer(s, nom, *r)
        assert s.demande is None and s.d.entites() == [e] and len(s.d.avant) == n


def test_raccourcis_uniques():
    vus = [a.casefold() for x in OUTILS.values() for a in x[0].split("/")]
    assert len(vus) == len(set(vus)) and len(OUTILS) >= 40
