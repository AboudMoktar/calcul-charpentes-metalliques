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
    (_poutre([((100, 0, 0), (0, 0.7, 0.7), 22, 7)]), "perpendiculaire"), (_poutre([((100, 0, 0), (0, 1, 0), 22, 7)], forme="CHS"), "ronde"), (_poutre(debut=(0, 0.2, 0), forme="CHS"), "ronde"),
    (_poutre([((5, 0, 0), (0, 1, 0), 22, 7)]), "déborde")])
def test_ce_qui_n_est_pas_etabli_est_refuse(piece, motif):
    with pytest.raises(DonneesInvalides, match=motif):
        dstv.ecrire(piece)


def test_semelle_percee_d_un_seul_cote():
    """Refusée jusqu'à la 0.14.0. La vue v se lit x vers la droite, z vers le haut : l'avant est du côté y négatif de la pièce, et l'ordonnée d'une semelle se compte depuis l'arrière."""
    r = dstv.lire(dstv.ecrire(_poutre([((100, 40, 150), (0, 0, -1), 22, 10.7), ((300, -40, -150), (0, 0, 1), 18, 10.7)])))
    assert set(r.trous) == {("o", 100, 35, 22), ("u", 300, 115, 18)}


def test_coupe_biaise_dans_le_plan_des_semelles():
    r = dstv.lire(dstv.ecrire(_poutre(debut=(0, 0.2, 0))))
    c = dict(r.contours)
    assert r.nombre(8) == pytest.approx(6015) and c["o"][0] == (30, 0) and c["o"][3] == (0, 150)  # à l'arrière (y = +75) la pièce est plus courte de 30 mm
    assert c["v"][:2] == [(15, 0), (6015, 0)]


def _dans_l_espace(texte):
    """Position des trous relue du seul fichier : (x, hauteur depuis le bas, distance à l'arrière), au milieu de la paroi percée. Écrit à part de dstv.py, d'après la description du format."""
    r = dstv.lire(texte)
    code, h, b, tf, tw = r.entete[7], r.nombre(9), r.nombre(10), r.nombre(11), r.nombre(12)
    ame = {"I": b / 2, "U": tw / 2, "L": tw / 2, "M": b - tw / 2}[code]
    return sorted((x, y, ame if f == "v" else tw / 2) if f in "vh" else (x, h - tf / 2 if f == "o" else tf / 2, y) for f, x, y, _ in r.trous)


def test_chaque_trou_du_fichier_retombe_sur_celui_de_la_maquette():
    """Toutes les pièces d'un petit hall : la position dans l'espace, relue du fichier, est celle du perçage de la maquette, à une rotation près de la pièce, jamais à une image miroir près."""
    d = _hall()
    faits = 0
    for f in dstv.fichiers(d):
        p = next(q for q in d.pieces if q.repere == f.repere and q.genre == "Profilé") if f.texte and not f.repere.startswith("pl") else None
        if p is None or not p.percages:
            continue
        lu = np.array(_dans_l_espace(f.texte))
        vrai = np.array([np.array(h.centre) - np.array(h.axe) * h.t / 2 for h in p.percages])
        # même nuage de points orienté : distances mutuelles et volumes signés de tous les triplets avec le centre de gravité de la section
        g = p.corps[0].points()[0]
        g = (g.min(0) + g.max(0)) / 2
        vrai = vrai - np.array([0, *g])
        r = dstv.lire(f.texte)
        lu = lu - np.array([lu[:, 0].min() - vrai[:, 0].min(), r.nombre(9) / 2, r.nombre(10) / 2])  # x, haut, avant : repère direct
        ok = False
        for q in range(4):  # rotations de la section
            a = q * np.pi / 2
            R = np.array([[1, 0, 0], [0, np.cos(a), -np.sin(a)], [0, np.sin(a), np.cos(a)]])
            w = vrai @ R.T
            w = np.column_stack([w[:, 0], w[:, 2], -w[:, 1]])  # (x, z, -y) est direct comme (x, haut, avant)
            ok |= all(np.abs(lu - v).max(1).min() < 0.6 for v in w)
        assert ok, f.repere
        faits += len(lu)
    assert faits >= 60 and {f.repere[0] for f in dstv.fichiers(d) if f.texte} >= set("PASNCLR")  # poteaux, arbalétriers, sablières, pannes, cornières, lisses, bracons


_H = {}


def _hall():
    if not _H:
        L = bib.lignes()
        P, F = {x["cle"]: x["caracteristiques"] for x in L}, {x["cle"]: x["famille"] for x in L}
        M = {x["designation"].replace(" ", ""): x["caracteristiques"] for x in bib.lignes_aciers()}
        c = atelier.concevoir(Programme(longueur=10, nefs=[8], portiques=3, hauteur=4, vb=24, sk=0.6, origine_site="essai", origine_charges="essai"), P, M, F)
        _H["d"] = modele_detail(c.modele, P)
    return _H["d"]


def test_fichier_altere_detecte():
    p = _plat()
    t = dstv.ecrire(p)
    for a, b in (("50.00u", "51.00u"), ("     200.00\r\n", "     201.00\r\n")):
        assert a in t
        with pytest.raises(DonneesInvalides, match="diff"):
            dstv.controler(p, t.replace(a, b, 1))


def test_batiment_complet(tmp_path):
    fs = [*dstv.fichiers(_hall(), "ESSAI"), dstv.Fichier("Z1", 1, "pièce ronde percée", refus="essai")]
    faits = [f for f in fs if f.texte]
    assert len(faits) > 0.5 * len(fs) and all(f.refus for f in fs if not f.texte)
    assert all(dstv.lire(f.texte).entete[3] == f.repere for f in faits) and len({f.nom for f in faits}) == len(faits)
    n = dstv.enregistrer(fs, tmp_path / "nc")
    assert n == len(faits) == len(list((tmp_path / "nc").glob("*.nc1"))) and "NON ÉCRIT" in (tmp_path / "nc/releve.txt").read_text(encoding="utf-8-sig")
    assert [f.repere for f in fs if f.refus] == ["Z1"]  # jusqu'à la 0.14.0 : les cornières percées et les poteaux d'angle étaient refusés
