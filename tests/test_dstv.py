"""Export NC1 : relecture, refus, et lecture d'un fichier à la manière d'autres logiciels."""

import numpy as np
import pytest

from charpente.conception import atelier
from charpente.conception.programme import Programme
from charpente.detail import dstv
from charpente.detail.pieces import Corps, Percage, Piece, cercle, modele_detail, poly
from charpente.domaine.erreurs import DonneesInvalides
from charpente.sections import bibliotheque as bib

EXEMPLE = """ST
** plat
  AFF
  1
  1
  PL1
  S235
  15
  B300*20
  B
     320.00
     300.00
      20.00
      20.00
      20.00
       0.00
      47.100
       0.640
       0.000
       0.000
       0.000
       0.000




BO
  v    75.00     75.00     18.00     0.00
  v   245.00o   225.00     18.00     0.00
AK
  v    50.00    300.00      0.00
        0.00    250.00      0.00
        0.00      0.00      0.00
      320.00      0.00      0.00    45.00     0.00
      320.00    300.00      0.00
       50.00    300.00      0.00
SI
  v   100.00o   100.00      0.00     10 PL1
EN
"""


def _plat(trous=((50, 40, 22), (150, 40, 22))):
    c = [poly([(0, 0), (200, 0), (200, 60), (170, 90), (0, 90)]), *(cercle(y, z, d, True) for y, z, d in trous)]
    return Piece("p", "Plat", [Corps(c, (0, 0, 0), (12, 0, 0))], np.zeros(3), np.eye(3), "S235", "PL 12 × 200 × 90", repere="pl1", dimensions={"t": 12.0, "l": 200, "h": 90})


def _poutre(percages=(), debut=(0, 0, 0), fin=(6000, 0, 0), forme="I"):
    d = {"h": 300.0, "b": 150.0, "tw": 7.1, "tf": 10.7, "r": 15.0}
    return Piece("P", "Profilé", [Corps([poly([(-75, -150), (75, -150), (75, 150), (-75, 150)])], debut, fin)], np.zeros(3), np.eye(3), "S235", "IPE 300", repere="P1", dimensions=d, forme=forme, A=5381, masse_m=42.2,
                 percages=[Percage(*t) for t in percages])


def test_lecture_a_la_maniere_des_autres_logiciels():
    r = dstv.lire(EXEMPLE)
    assert len(r.entete) == 24 and r.entete[3] == "PL1" and r.entete[7] == "B" and r.nombre(8) == 320
    assert r.trous == [("v", 75, 75, 18), ("v", 245, 225, 18)] and len(r.contours[0][1]) == 6 and r.contours[0][1][1] == (0, 250) and r.ignores == ["SI"]
    with pytest.raises(DonneesInvalides, match="EN manque"):
        dstv.lire(EXEMPLE.replace("EN\n", ""))
    with pytest.raises(DonneesInvalides, match="ST"):
        dstv.lire("n'importe quoi")


def test_plat_perce():
    r = dstv.lire(dstv.ecrire(_plat(), 8, "AFFAIRE É"))
    assert r.entete[0] == "AFFAIRE E" and r.entete[5] == "8" and [r.nombre(i) for i in range(8, 13)] == [200, 90, 12, 12, 12]
    assert r.trous == [("v", 50, 40, 22), ("v", 150, 40, 22)] and r.contours[0][1] == [(0, 0), (200, 0), (200, 60), (170, 90), (0, 90), (0, 0)]


def test_profile_ame_semelles_et_coupes():
    trous = [((500, 0, 50), (0, 1, 0), 22, 7.1), ((100, 40, 150), (0, 0, -1), 22, 10.7), ((100, -40, 150), (0, 0, -1), 22, 10.7)]
    r = dstv.lire(dstv.ecrire(_poutre(trous)))
    assert set(r.trous) == {("v", 500, 200, 22), ("o", 100, 35, 22), ("o", 100, 115, 22)} and not r.contours and r.nombre(8) == 6000
    # coupe biaise dans le plan de l'âme : longueur hors tout, contour de l'âme et des semelles
    r = dstv.lire(dstv.ecrire(_poutre(debut=(0, 0, 0.1), fin=(5000, 0, 0.1))))
    assert r.nombre(8) == pytest.approx(5030) and [f for f, _ in r.contours] == ["v", "o", "u"]
    assert r.contours[0][1][:4] == [(0, 0), (5000, 0), (5030, 300), (30, 300)] and r.contours[1][1][0] == (30, 0)


@pytest.mark.parametrize("piece,motif", [
    (_poutre([((100, 40, 150), (0, 0, -1), 22, 10.7)]), "dissymétrique"), (_poutre(debut=(0, 0.2, 0)), "hors du plan"), (_poutre([((100, 0, 0), (0, 0.7, 0.7), 22, 7)]), "perpendiculaire"),
    (_poutre([((100, 0, 0), (0, 1, 0), 22, 7)], forme="L"), "autre qu'un I"), (_poutre([((5, 0, 0), (0, 1, 0), 22, 7)]), "déborde")])
def test_ce_qui_n_est_pas_etabli_est_refuse(piece, motif):
    with pytest.raises(DonneesInvalides, match=motif):
        dstv.ecrire(piece)


def test_fichier_altere_detecte():
    p = _plat()
    t = dstv.ecrire(p)
    for a, b in (("50.00u", "51.00u"), ("     200.00\r\n", "     201.00\r\n")):
        assert a in t
        with pytest.raises(DonneesInvalides, match="diff"):
            dstv.controler(p, t.replace(a, b, 1))


def test_batiment_complet(tmp_path):
    L = bib.lignes()
    P, F = {x["cle"]: x["caracteristiques"] for x in L}, {x["cle"]: x["famille"] for x in L}
    M = {x["designation"].replace(" ", ""): x["caracteristiques"] for x in bib.lignes_aciers()}
    c = atelier.concevoir(Programme(longueur=10, nefs=[8], portiques=3, hauteur=4, vb=24, sk=0.6, origine_site="essai", origine_charges="essai"), P, M, F)
    fs = dstv.fichiers(modele_detail(c.modele, P), "ESSAI")
    faits = [f for f in fs if f.texte]
    assert len(faits) > 0.5 * len(fs) and all(f.refus for f in fs if not f.texte)
    assert all(dstv.lire(f.texte).entete[3] == f.repere for f in faits) and len({f.nom for f in faits}) == len(faits)
    n = dstv.enregistrer(fs, tmp_path / "nc")
    assert n == len(faits) == len(list((tmp_path / "nc").glob("*.nc1"))) and "NON ÉCRIT" in (tmp_path / "nc/releve.txt").read_text(encoding="utf-8-sig")
    print([(f.repere, f.designation, f.refus) for f in fs if f.refus])
