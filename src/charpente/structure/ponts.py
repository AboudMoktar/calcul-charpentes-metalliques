"""Ponts roulants posés sur deux files de roulement : actions de l'EN 1991-3:2006, et recherche des positions défavorables.

Actions. Réactions verticales des galets d'après les poids et l'approche du crochet, accélération du pont (2.7.2), marche en crabe (2.7.4), freinage du chariot (2.7.5 et 2.11.2), coefficients φ1 à φ5
(tableaux 2.4 à 2.6), réunis par les groupes de charges 1 à 6 du tableau 2.2. Chaque groupe est une seule action caractéristique. Une valeur donnée par le constructeur remplace le calcul.

Positions. Les lignes d'influence de la structure entière viennent du solveur, au premier ordre : une charge unité à cinq places de chaque travée, sur chaque file, dans les trois directions. Ces lignes sont des polynômes du
troisième degré, connus dès lors partout (voir _lignes). L'effet d'un pont s'en déduit par addition, quels que soient sa position, le côté du chariot, le groupe et le sens des efforts. Pour chaque effort suivi, l'état le plus
défavorable est cherché parmi tous, puis le plus petit nombre d'états qui les donne tous, à la tolérance choisie près, devient des cas de charge du modèle. La perte réelle est mesurée et écrite.

Second ordre. Deux états de même effort au premier ordre peuvent différer beaucoup au second : celui qui comprime le plus l'emporte. Quand le modèle est analysé au second ordre, ou a des barres en traction seule, un second choix
d'états, plus comprimés, est calculé par l'analyse elle-même avec les options du modèle, et les états gardés couvrent aussi les extrêmes trouvés là (voir _vivier, _second).

Une enveloppe n'est pas une combinaison : les valeurs extrêmes trouvées ici viennent d'états différents, sous le pont seul. Elles ne servent qu'à choisir les états. Chaque état retenu est un vrai chargement, en équilibre,
que les combinaisons de l'EN 1990 reprennent ensuite, un à la fois.

Vent, épreuves et torsion des rails. Le texte de la norme n'a pas pu être lu sur ces points : aucun coefficient n'en est repris. Le logiciel ne fait que la statique de valeurs que vous donnez : vent en service Fw* (groupes 1 à 5 et 8),
vent hors service sur le pont à vide (groupe 7), charges d'épreuve et φ6 (groupe 8), hauteur du rail et excentrement du galet (couples posés sur les rails). Un galet qui se soulève arrête tout : le pont basculerait.

Non traités, et écrits dans le compte rendu : fatigue, pression locale des galets, choc d'un pont à charge guidée (force de basculement HTA), ponts suspendus. Une poutre de roulement n'est donc jamais dite satisfaisante (structure.verification). L'édition 2026 de la norme n'est pas mise en œuvre ici."""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass, field, replace

import numpy as np

from ..domaine.erreurs import DonneesInvalides
from .combinaisons import PONT
from .modele import (
    CasCharge,
    ChargeBarre,
    Equipement,
    GroupeCharges,
    ModeleStructure,
    OptionsAnalyse,
)
from .solveur import Instabilite

NORME = "EN 1991-3:2006"
HC = {"HC1": (0.17, 1.05), "HC2": (0.34, 1.10), "HC3": (0.51, 1.15), "HC4": (0.68, 1.20)}  # β2, φ2,min : tableau 2.5
EQU = (0.9, 1.5)  # poids favorable et vent défavorable, équilibre statique (EN 1990, tableau A1.2(A), valeurs recommandées)
VENT_HS = 1.5 / 1.35  # vent hors service posé dans un cas de pont, qui reçoit 1,35 : il retrouve le 1,5 du vent
PRES, LIMITE = 0.02, 1e-5  # m : galet tout près d'un appui, tel qu'il est posé dans le modèle ; et au plus près, pour l'effort tranchant extrême
BLOC = 1000  # grandeurs cherchées ensemble
PARTS = (0.02, 0.2, 0.6)  # poids donné à la compression quand on cherche ce que le second ordre peut aggraver
TOLERANCE, NEGLIGE = 0.03, 0.02  # perte admise sur un effort extrême ; part du plus fort effort de même nature sous laquelle une barre n'est pas suivie


def _champs():
    from .equipements import _DIM, Champ

    return {
        "levage": Champ("Charge levée Qh, organes de préhension compris", "kN", True, 0), "pont": Champ("Poids du pont sans le chariot", "kN", True, 0), "chariot": Champ("Poids du chariot", "kN", True, 0),
        "portee": Champ("Portée entre rails", "m", mini=0, aide="Vide : distance mesurée entre les deux files du modèle."), "approche": Champ("Approche minimale du crochet", "m", True, 0),
        "galets": Champ("Galets par file", requis=True, mini=2, maxi=4), "empattement": Champ("Empattement, du premier au dernier galet", "m", True, 0.1),
        "entraxes": Champ("Entraxes successifs des galets, à partir de trois", "m", genre="texte", aide="Séparés par des points-virgules ; leur somme est l'empattement. Vide : galets équidistants."),
        "debord": Champ("Débord au-delà des galets extrêmes, tampon compris", "m", True, 0, aide="Limite les positions aux butées et l'approche de deux ponts."),
        "classe": Champ("Classe de levage", genre="choix", choix=(("", "Non donnée"), *((k, k) for k in HC))), "vitesse": Champ("Vitesse de levage", "m/s", mini=0, maxi=10),
        "phi1": Champ("φ1, poids propre levé du sol", mini=1, maxi=1.1, aide="Entre 1,0 et 1,1 (tableau 2.4). La valeur basse 2 − φ1 est étudiée aussi."), "phi2": Champ("φ2, donné par le constructeur", mini=1, maxi=3, aide="Remplace la classe et la vitesse de levage."),
        "lache": Champ("Part de la charge qui peut se décrocher d'un coup", "%", mini=0, maxi=100, aide="Grappin ou aimant : donne φ3 (groupe 2). Vide : groupe 2 non étudié."), "prehension": Champ("Organe de préhension", genre="choix", choix=(("", "Crochet"), ("grappin", "Grappin"), ("aimant", "Aimant"))),
        "phi3": Champ("φ3, donné par le constructeur", maxi=1, mini=-1, aide="Charge qui se décroche (groupe 2). Remplace la part décrochée et l'organe de préhension."),
        "phi4": Champ("φ4, roulement", mini=1, maxi=2, aide="1,0 si les tolérances de voie de l'EN 1993-6 sont respectées."), "phi5": Champ("φ5, effort d'entraînement", mini=1, maxi=3, aide="Tableau 2.6 : 1,0 à 1,5 si l'effort varie sans à-coup, 1,5 à 2,0 avec à-coups, 3,0 avec un jeu important."),
        "K": Champ("Effort d'entraînement K, donné par le constructeur", "kN", mini=0, aide="Remplace le calcul par le frottement."), "moteurs": Champ("Galets moteurs, à commande individuelle", mini=1, maxi=4, aide="Nombre sur les deux files."), "mu": Champ("Frottement galet sur rail", mini=0, maxi=0.5, aide="0,2 acier sur acier, 0,5 acier sur caoutchouc (2.7.3)."),
        "guidage": Champ("Guidage", genre="choix", choix=(("", "Crabe donné par le constructeur, ou non étudié"), ("boudins", "Boudins, ou guide au droit du premier essieu")), aide="Guide placé ailleurs qu'au droit du premier essieu : donnez S et les efforts des galets."), "systeme": Champ("Système des galets (figure 2.8)", genre="choix", choix=(("", "Non donné"), ("IFF", "IFF"), ("CFF", "CFF"), ("IFM", "IFM"), ("CFM", "CFM"))),
        "file_fixe": Champ("File aux galets fixes latéralement", genre="choix", choix=(("", "Non donnée"), ("1", "Première"), ("2", "Seconde")), aide="Demandée pour les systèmes IFM et CFM : l'autre file ne retient rien en travers."),
        "file_guidee": Champ("File guidée", genre="choix", choix=(("", "Les deux, tour à tour"), ("1", "Première"), ("2", "Seconde"))), "angle": Champ("Angle de crabe α", "mrad", mini=0, maxi=15, aide="Au plus 15 mrad (2.7.4). Somme du jeu, de l'usure et des tolérances, donnée par le constructeur ou calculée par 2.12."),
        "S": Champ("Effort de guidage S donné par le constructeur", "kN", mini=0), "HS": Champ("Efforts de crabe des galets donnés par le constructeur", "kN", genre="texte", aide="File 1, du premier au dernier galet, puis file 2, séparés par des points-virgules. Leur somme vaut S."),
        "hauteur_rail": Champ("Hauteur du rail au-dessus de la semelle", "mm", mini=0, maxi=500, aide="Avec l'excentrement du galet, donne la torsion des poutres de roulement. Vide : torsion non étudiée."),
        "excentrement": Champ("Excentrement du galet sur le rail", "mm", mini=0, maxi=100, aide="Une fraction de la largeur du champignon du rail : EN 1991-3, 2.5.2.1(2), paramètre national. Lisez-la dans votre édition ; aucune valeur n'est proposée."),
        "vent_t": Champ("Vent en service, effort en travers de la voie", "kN", mini=0, aide="Fw*, pont et charge ensemble (tableau 2.2, groupes 1 à 5 et 8). Donné par le constructeur ou votre note. Vide : non étudié."),
        "vent_l": Champ("Vent en service, effort le long de la voie", "kN", mini=0), "vent_hs_t": Champ("Vent hors service, effort en travers de la voie", "kN", mini=0, aide="Sur le pont à vide, à l'arrêt (groupe 7)."),
        "vent_hs_l": Champ("Vent hors service, effort le long de la voie", "kN", mini=0), "vent_h": Champ("Hauteur de la résultante du vent au-dessus du rail", "m", mini=-20, maxi=20, aide="Le vent charge une file, ou un essieu, et soulage l'autre."),
        "essai_dyn": Champ("Charge d'épreuve dynamique", "kN", mini=0, aide="EN 1991-3, 2.10, et épreuves prévues par le constructeur (groupe 8)."), "phi6": Champ("φ6, épreuve dynamique", mini=1, maxi=3, aide="EN 1991-3, 2.10."), "essai_stat": Champ("Charge d'épreuve statique", "kN", mini=0, aide="Sans effort d'entraînement ni coefficient dynamique."),
        "vitesse_tampon": Champ("Vitesse de translation du pont", "m/s", mini=0, maxi=10, aide="Choc sur les butées (2.11.1) : demandé avec la raideur des tampons."), "raideur_tampon": Champ("Raideur des tampons", "kN/m", mini=0), "xi_tampon": Champ("ξb, forme du tampon", mini=0, maxi=1),
        "ponts_verticaux": Champ("Ponts à compter ensemble, efforts verticaux", mini=1, maxi=4, aide="Tableau 2.3 : 3 au plus sur une même voie."), "ponts_horizontaux": Champ("Ponts à compter ensemble, efforts horizontaux", mini=1, maxi=4, aide="Tableau 2.3 : 2 au plus."),
        "pas": Champ("Positions étudiées par travée", mini=4, maxi=40, aide="16 si rien n'est donné."), "tolerance": Champ("Perte admise sur un effort extrême", "%", mini=0, maxi=10, aide="3 si rien n'est donné. 0 : tous les états extrêmes sont gardés."), **_DIM}


CHAMPS = _champs()


def defauts(d: dict, exige) -> list[str]:
    pb, val = [], lambda k: d.get(k) not in (None, "", 0)
    exige(True, "phi1", "phi4")
    if not val("phi2"):
        exige(True, "classe", "vitesse")
    exige(True, "phi5")
    if not val("K"):
        exige(True, "moteurs", "mu")
    if d.get("prehension") and not val("lache"):
        exige(True, "lache")
    if val("lache") and not d.get("prehension"):
        pb.append("Organe de préhension : grappin ou aimant, pour une charge qui se décroche")
    if val("S") != bool(d.get("HS")):
        pb.append("Efforts de crabe : S et les efforts des galets vont ensemble")
    if d.get("guidage") and not val("S"):
        exige(True, "systeme", "angle")
        if str(d.get("systeme") or "").endswith("M"):
            exige(True, "file_fixe")
    if d.get("phi3") is not None and val("lache"):
        pb.append("φ3 : donné par le constructeur, ou calculé d'après la part décrochée, pas les deux")
    if d.get("hauteur_rail") is not None or d.get("excentrement") is not None:
        exige(True, "hauteur_rail", "excentrement")
    if any(val(k) for k in ("vent_t", "vent_l", "vent_hs_t", "vent_hs_l")):
        exige(True, "vent_h")
    if val("essai_dyn") or d.get("phi6") is not None:
        exige(True, "essai_dyn", "phi6")
    if val("vitesse_tampon") or val("raideur_tampon"):
        exige(True, "vitesse_tampon", "raideur_tampon", "xi_tampon")
    return pb


# ------------------------------------------------------------------ actions d'un pont (EN 1991-3)


@dataclass
class Etat:
    """Une façon de charger les galets, pour une position quelconque. V, T, L : (2 files, n galets), kN. V vers le bas ; T dans le sens file 1 vers file 2 ; L dans le sens de la marche."""

    groupe: int
    nom: str
    V: np.ndarray
    T: np.ndarray
    L: np.ndarray
    cote: int = 0  # côté du rail décalé, 1 ou -1 ; 0 : celui de l'effort en travers

    @property
    def horizontal(self) -> bool:
        return bool(np.abs(self.T).max() > 1e-9 or np.abs(self.L).max() > 1e-9)


def positions_galets(d: dict) -> np.ndarray:
    from .equipements import suite

    n, a = int(d["galets"]), d["empattement"]
    if d.get("entraxes"):
        e = suite(d["entraxes"], "Entraxes des galets")
        if len(e) != n - 1 or min(e) <= 0 or abs(sum(e) - a) > 1e-3:
            raise DonneesInvalides(f"Entraxes des galets : {n - 1} valeurs positives dont la somme fait l'empattement.")
        return np.array([0.0, *np.cumsum(e)])
    return np.linspace(0.0, a, n)


def actions(d: dict, portee: float) -> dict:
    """Toutes les grandeurs intermédiaires, avec leurs noms dans la norme. Chaque réaction verticale est donnée par galet, file du chariot d'abord."""
    n, e = int(d["galets"]), d["approche"]
    if not 0 <= e < portee / 2:
        raise DonneesInvalides("L'approche du crochet dépasse la demi-portée.")
    x = positions_galets(d)
    pres, loin = (portee - e) / portee, e / portee
    Qc = np.array([d["pont"] / 2 + d["chariot"] * pres, d["pont"] / 2 + d["chariot"] * loin]) / n
    Qh = np.array([d["levage"] * pres, d["levage"] * loin]) / n
    r = {"n": n, "x": x, "Qc": Qc, "Qh": Qh, "phi1": d["phi1"], "phi4": d["phi4"], "phi5": d["phi5"]}
    if d["phi2"]:
        r["phi2"], r["phi2_origine"] = d["phi2"], "constructeur"
    else:
        b2, mini = HC[d["classe"]]
        r["phi2"], r["phi2_origine"] = mini + b2 * d["vitesse"], f"tableau 2.5, {d['classe']}"
    if d["phi3"] is not None:
        r["phi3"], r["phi3_origine"] = d["phi3"], "constructeur"
    elif d["lache"]:
        r["phi3_origine"] = "1 − (Δm/m)·(1 + β3)"
        r["phi3"] = 1 - d["lache"] / 100 * (1 + {"grappin": 0.5, "aimant": 1.0}[d["prehension"]])
    Qr = (Qc + Qh) * n
    r["xi1"], r["xi2"] = Qr / Qr.sum()
    r["Qr"] = float(Qr.sum())
    if d["K"]:
        r["K"], r["K_origine"] = d["K"], "constructeur"
    else:  # 2.7.3 : galets moteurs à commande individuelle, pont non chargé, réaction la plus faible
        r["K"], r["K_origine"] = d["mu"] * d["moteurs"] * float(Qc.min()), f"μ × {d['moteurs']:g} galets × Qr,min"
    r["ls"] = (r["xi1"] - 0.5) * portee
    r["essai"] = np.array([pres, loin]) / n  # part de la charge d'épreuve sur chaque galet, file du chariot d'abord
    a = x[-1]
    M = r["K"] * r["ls"]
    r["HL"], r["HT1"], r["HT2"] = d["phi5"] * r["K"] / 2, d["phi5"] * r["xi2"] * M / a, d["phi5"] * r["xi1"] * M / a  # (2.2) à (2.4). Le rail 1 de la norme est le moins chargé, à ξ1·ℓ du centre de gravité ; le rail 2, côté chariot, reçoit la plus grande part
    r["HT3"] = 0.1 * (d["levage"] + d["chariot"])  # 2.7.5 et 2.11.2, charge libre de se balancer
    if d["S"]:
        from .equipements import suite

        H = suite(d["HS"], "Efforts de crabe")
        if len(H) != 2 * n or abs(sum(H) - d["S"]) > 0.02 * d["S"]:
            raise DonneesInvalides(f"Efforts de crabe : {2 * n} valeurs, dont la somme vaut S.")
        r["S"], r["HS_T"], r["HS_L"], r["S_origine"] = d["S"], np.array(H).reshape(2, n), np.zeros((2, n)), "constructeur"
    elif d["guidage"]:
        r |= crabe(d["systeme"], x, portee, (r["xi1"], r["xi2"]), r["Qr"], d["angle"] / 1000, 0)
        r["S_origine"] = f"2.7.4, système {d['systeme']}"
    return r


def crabe(systeme: str, x: np.ndarray, portee: float, parts: tuple[float, float], Qr: float, alpha: float, fixe: int = 0) -> dict:
    """Marche en crabe (2.7.4), guide au droit du premier essieu. Galets fixes ou mobiles latéralement sur la seconde file (F, M), couplés ou indépendants (C, I). parts : part du poids total sur chaque file.

    Le frottement d'un galet suit sa charge : chaque file reçoit en travers sa part du poids. C'est ce que disent les λ du tableau 2.9, écrits avec ξ2 pour le rail le moins chargé et ξ1 pour l'autre. fixe : file qui retient en travers, pour les systèmes M."""
    n, w = len(x), np.array(parts, float)
    f = min(0.3, 0.3 * (1 - math.exp(-250 * alpha)))
    m = n if systeme[0] == "C" else 0  # paires de galets couplés
    tenu = np.ones(2) if systeme[2] == "F" else np.eye(2)[fixe]
    h = (m * w[0] * w[1] / float(w @ tenu) * portee**2 + float((x**2).sum())) / float(x.sum())  # tableau 2.8
    T = np.outer(w * tenu, (1 - x / h) / n)
    L = np.array([np.full(n, 1.0), np.full(n, -1.0)]) * (w[0] * w[1] * portee / (n * h) if m else 0.0)
    return {"f": f, "h": h, "alpha": alpha, "S": f * float(T.sum()) * Qr, "HS_T": f * T * Qr, "HS_L": f * L * Qr}


def etats(d: dict, portee: float, r: dict | None = None) -> list[Etat]:
    """Tous les états des groupes 1 à 6, chariot d'un côté puis de l'autre, dans tous les sens des efforts horizontaux. L'accélération des groupes 1 à 4 et le crabe du groupe 5 ne se cumulent pas.

    Puis, si leurs valeurs sont données : épreuves (groupe 8), vent en service ajouté à chaque état des groupes 1 à 5 et 8 dynamique, vent hors service sur le pont à vide (groupe 7). Chaque état reste aussi sans vent, qui peut soulager."""
    from .equipements import nombre as fr

    r = r or actions(d, portee)
    n = r["n"]
    Z, un = np.zeros((2, n)), np.ones(n)
    sortie: list[Etat] = []
    T1 = np.zeros(n)
    T1[0], T1[-1] = 1.0, -1.0  # couple aux galets extrêmes
    for cote in (0, 1):
        tourne = (lambda A: A) if cote == 0 else (lambda A: A[::-1])
        c, h = tourne(np.outer(r["Qc"], un)), tourne(np.outer(r["Qh"], un))
        ou = f"chariot côté file {cote + 1}"
        marche = tourne(np.array([r["HT2"] * T1, r["HT1"] * T1]))  # file du chariot d'abord
        poids = [(1, f"φ1 = {fr(r['phi1'])}", r["phi1"] * c + r["phi2"] * h), *([(1, f"φ1 = {fr(2 - r['phi1'])}", (2 - r["phi1"]) * c + r["phi2"] * h)] if r["phi1"] != 1 else []),
                 *([(2, "charge décrochée", r["phi1"] * c + r["phi3"] * h)] if "phi3" in r else []), (3, "à vide", c), (4, "en roulage", r["phi4"] * (c + h))]
        if d["essai_dyn"]:
            poids.append((8, "épreuve dynamique", r["phi1"] * c + d["phi6"] * d["essai_dyn"] * tourne(np.outer(r["essai"], un))))
        for g, t, V in poids:
            for sl, st in itertools.product((1, -1), (1, -1)):
                sortie.append(Etat(g, f"groupe {g}, {t}, {ou}, marche {'+' if sl > 0 else '-'}, couple {'+' if st > 0 else '-'}", V, st * marche, np.full((2, n), sl * r["HL"] / n)))
        if r["HT3"]:
            sortie += [Etat(6, f"groupe 6, freinage du chariot {'+' if s > 0 else '-'}, {ou}", r["phi4"] * (c + h), np.full((2, n), s * r["HT3"] / (2 * n)), Z) for s in (1, -1)]
        if "S" in r:
            k = r if d["S"] else crabe(d["systeme"], r["x"], portee, (r["xi1"], r["xi2"]) if cote == 0 else (r["xi2"], r["xi1"]), r["Qr"], d["angle"] / 1000, int(d.get("file_fixe") or 1) - 1)
            for file in (0, 1) if not d.get("file_guidee") else (int(d["file_guidee"]) - 1,):
                for s, avant in itertools.product((1, -1), (True, False)):
                    T, L = (tourne(k["HS_T"]).copy(), tourne(k["HS_L"]).copy()) if d["S"] else (k["HS_T"].copy(), k["HS_L"].copy())
                    if not avant:
                        T, L = T[:, ::-1].copy(), -L[:, ::-1]
                    T = s * T
                    T[file, 0 if avant else -1] -= s * k["S"]  # le guide, au droit du premier essieu, équilibre les galets
                    sortie.append(Etat(5, f"groupe 5, crabe {'+' if s > 0 else '-'} guidé par la file {file + 1}, marche {'avant' if avant else 'arrière'}, {ou}", r["phi4"] * (c + h), T, s * L))
        if d["essai_stat"]:
            sortie.append(Etat(8, f"groupe 8, épreuve statique, {ou}", c + tourne(np.outer(r["essai"], un)) * d["essai_stat"], Z, Z))
        for V, T, L, t in _vents(d, r, portee, "vent_hs"):
            sortie.append(Etat(7, f"groupe 7, à vide, {t}, {ou}", c + VENT_HS * V, VENT_HS * T, VENT_HS * L))
    for z in [z for z in sortie if z.groupe in (1, 2, 3, 4, 5, 8) and "statique" not in z.nom]:
        for V, T, L, t in _vents(d, r, portee, "vent"):
            sortie.append(Etat(z.groupe, f"{z.nom}, {t}", z.V + V, z.T + T, z.L + L))
        for cle in ("vent", "vent_hs"):
            for V, _, _, t in _vents(d, r, portee, cle):
                if (bas := float((EQU[0] * c + EQU[1] * V).min())) < 0:
                    raise DonneesInvalides(f"Le pont basculerait : sous {fr(EQU[0])} fois son poids à vide et {fr(EQU[1])} fois le vent (équilibre statique, EN 1990, tableau A1.2(A)), un galet se soulève de {fr(-bas)} kN, {t}, {ou}. "
                                           "Un rail ne retient pas un galet. Corrigez les données du vent, ou prévoyez l'ancrage du pont, que le logiciel ne calcule pas.")
    if leve := next((z for z in sortie if z.V.min() < -1e-9), None):
        raise DonneesInvalides(f"Le pont basculerait : un galet se soulève de {fr(-float(leve.V.min()))} kN, {leve.nom}. Un rail ne retient pas un galet. Corrigez les données du vent, ou prévoyez l'ancrage du pont, que le logiciel ne calcule pas.")
    if d.get("hauteur_rail") is not None and d.get("excentrement"):  # un rail décalé l'est du même côté pour tous les galets d'une file : quand ils poussent en sens contraires, aucun côté n'aggrave partout, et les deux sont étudiés
        sortie = [y for z in sortie for y in ([replace(z, cote=s, nom=f"{z.nom}, rail décalé {'+' if s > 0 else '-'}") for s in (1, -1)] if any(x.max() > 1e-9 and x.min() < -1e-9 for x in z.T) else [z])]
    return sortie


def _vents(d: dict, r: dict, portee: float, cle: str) -> list[tuple[np.ndarray, np.ndarray, np.ndarray, str]]:
    """Efforts du vent sur les galets : (V, T, L, nom), dans les deux sens, en travers puis le long de la voie.

    Effort horizontal partagé également entre les galets ; en travers, entre ceux de la file fixe seulement si l'autre ne retient rien. Hauteur de la résultante au-dessus du rail : couple repris par les deux files, ou par les essieux comme par un solide rigide."""
    n, x = r["n"], r["x"]
    sortie, tenu = [], np.ones(2)
    if str(d.get("systeme") or "").endswith("M"):
        tenu = np.eye(2)[int(d.get("file_fixe") or 1) - 1]
    quand = "hors service" if cle == "vent_hs" else "en service"
    for s in (1, -1):
        if F := d[f"{cle}_t"]:
            sortie.append((np.outer([-s, s], np.ones(n)) * F * d["vent_h"] / portee / n, s * F * np.outer(tenu / tenu.sum(), np.ones(n)) / n, np.zeros((2, n)), f"vent {quand} en travers {'+' if s > 0 else '-'}"))
        if F := d[f"{cle}_l"]:
            b = x - x.mean()
            sortie.append((np.tile(s * F * d["vent_h"] * b / float(b @ b) / 2, (2, 1)), np.zeros((2, n)), np.full((2, n), s * F / (2 * n)), f"vent {quand} le long de la voie {'+' if s > 0 else '-'}"))
    return sortie


# ------------------------------------------------------------------ voie


@dataclass
class Voie:
    """Deux files de roulement parallèles, et l'abscisse commune qui les mesure."""

    files: list[list[str]]
    bornes: list[list[float]]  # par file : abscisse de chaque joint, n + 1
    inverse: list[list[bool]]  # barre parcourue à l'envers
    u: np.ndarray  # sens de la marche
    t: np.ndarray  # de la file 1 vers la file 2, horizontal
    portee: float
    debut: float
    fin: float
    joints: list[list[float]]  # par file : abscisses des points du modèle qu'elle traverse, appuis d'une poutre continue compris

    def ou(self, file: int, s: float) -> tuple[str, float]:
        b = self.bornes[file]
        k = min(max(int(np.searchsorted(b, s + 1e-9, side="right")) - 1, 0), len(b) - 2)
        x = min(max(s - b[k], 0.0), b[k + 1] - b[k])
        return self.files[file][k], b[k + 1] - b[k] - x if self.inverse[file][k] else x

    def charges(self, cas: str, file: int, s: float, V: float, T: float, L: float, bras: tuple[float, float] | None = None, cote: int = 0, **quoi) -> list[ChargeBarre]:
        """bras : du champignon du rail à l'axe de la poutre, m, et excentrement du galet, m. Donne le couple autour de l'axe de la poutre : effort en travers × hauteur, plus effort vertical × excentrement. cote : côté du décalage ; 0, celui de l'effort en travers, qui aggrave."""
        barre, x = self.ou(file, s)
        F = np.array([0.0, 0.0, -V]) + T * self.t + L * self.u
        r = [ChargeBarre(cas=cas, barre=barre, genre="ponctuelle", direction=k, q1=float(v), a=round(x, 9), **quoi) for k, v in zip("xyz", F, strict=True) if abs(v) > 1e-9]
        if bras is not None:
            C = (T * bras[0] + math.copysign(V * bras[1], cote or (T if abs(T) > 1e-9 else 1.0))) * np.cross([0.0, 0.0, 1.0], self.t)
            r += [ChargeBarre(cas=cas, barre=barre, genre="moment", direction=k, q1=float(v), a=round(x, 9), **quoi) for k, v in zip("xyz", C, strict=True) if abs(v) > 1e-9]
        return r


def voie(m: ModeleStructure, files: list[list[str]], portee: float | None = None) -> Voie:
    if len(files) != 2 or not all(files):
        raise DonneesInvalides("Un pont roulant roule sur deux files : choisissez les barres de chacune.")
    ids = {b.id for b in m.barres}
    if perdues := [b for f in files for b in f if b not in ids]:
        raise DonneesInvalides(f"Barre de roulement absente du modèle : {perdues[0]}.")
    if set(files[0]) & set(files[1]):
        raise DonneesInvalides("Une même barre est dans les deux files.")
    bouts = [[(np.array(m.point(m.barre(b).i).xyz, float), np.array(m.point(m.barre(b).j).xyz, float)) for b in f] for f in files]
    A, B = bouts[0][0]
    u = (B - A) / np.linalg.norm(B - A)
    if abs(u[2]) > 1e-3:
        raise DonneesInvalides("Une file de roulement est horizontale.")
    if u[np.argmax(np.abs(u))] < 0:
        u = -u
    O, ordre, bornes, inverse, joints = A, [], [], [], []
    nuage = np.array([p.xyz for p in m.points], float)
    for f, paires in zip(files, bouts, strict=True):
        x = sorted((*sorted((float((p - O) @ u), float((q - O) @ u))), b, float((q - p) @ u) < 0) for b, (p, q) in zip(f, paires, strict=True))
        axe = paires[0][0]
        for b, (p, q) in zip(f, paires, strict=True):
            if any(np.linalg.norm((v - axe) - ((v - axe) @ u) * u) > 2e-3 for v in (p, q)):
                raise DonneesInvalides(f"{b} n'est pas dans l'alignement de sa file de roulement.")
        for g, d in itertools.pairwise(x):
            if abs(d[0] - g[1]) > 2e-3:
                raise DonneesInvalides(f"La file de roulement est interrompue entre {g[2]} et {d[2]}.")
        le_long = (nuage - axe) @ u
        sur = np.linalg.norm(nuage - axe - le_long[:, None] * u, axis=1) < 2e-3
        joints.append(sorted({round(float(z), 6) for z in (nuage[sur] - O) @ u if x[0][0] - 1e-3 <= z <= x[-1][1] + 1e-3}))
        ordre.append([y[2] for y in x]), bornes.append([x[0][0], *(y[1] for y in x)]), inverse.append([y[3] for y in x])
    t = bouts[1][0][0] - A
    t = t - (t @ u) * u
    dz = t[2]
    t[2] = 0.0
    ecart = float(np.linalg.norm(t))
    if ecart < 0.5 or abs(dz) > 0.05:
        raise DonneesInvalides("Les deux files de roulement sont confondues, ou ne sont pas au même niveau.")
    if portee and abs(portee - ecart) > 0.05:
        raise DonneesInvalides(f"La portée donnée, {portee:g} m, n'est pas celle des files du modèle, {ecart:.3f} m.".replace(".", ","))
    return Voie(ordre, bornes, inverse, u, t / ecart, ecart, max(b[0] for b in bornes), min(b[-1] for b in bornes), joints)


def _stations(v: Voie, d: dict, x: np.ndarray, pas: int) -> np.ndarray:
    """Abscisses du premier galet : réparties dans chaque travée, puis chaque galet au droit des appuis et tout près d'eux, au milieu de la travée, et à la place du moment maximal d'une travée isostatique."""
    bas, haut = v.debut + d["debord"], v.fin - d["debord"] - x[-1]
    if haut < bas - 1e-9:
        raise DonneesInvalides("Le pont est plus long que sa voie.")
    s: list[float] = [bas, haut]
    for b in v.joints:
        for g, f in itertools.pairwise(b):
            L, milieu = f - g, (g + f) / 2
            s += [g + k * L / pas for k in range(pas + 1)]
            for k in range(len(x)):
                s += [g - x[k], g + PRES - x[k], f - PRES - x[k], g + LIMITE - x[k], f - LIMITE - x[k], milieu - x[k]]
            for i, j in itertools.combinations(range(len(x)), 2):  # galets i à j seuls sur la travée : la résultante et un galet sont symétriques par rapport au milieu
                c = float(x[i:j + 1].mean())
                s += [milieu - (x[k] + c) / 2 for k in range(i, j + 1)]
    return np.array(sorted({round(min(max(y, bas), haut), 6) for y in s if bas - 1e-9 <= y <= haut + 1e-9}))


# ------------------------------------------------------------------ recherche


@dataclass
class Suivi:
    """Grandeurs suivies : lignes d'influence (stations, 2 files, 3 directions, grandeurs)."""

    I: np.ndarray
    noms: list[str]
    familles: np.ndarray
    rang: dict[float, int] = field(default_factory=dict)
    sections: list[float] = field(default_factory=list)  # abscisses où les efforts des rails sont lus
    garde: np.ndarray | None = None


EFFORTS = (("N", "kN"), ("Vy", "kN"), ("Vz", "kN"), ("Mt", "kN.m"), ("My", "kN.m"), ("Mz", "kN.m"))
REACTIONS = (("Rx", "kN"), ("Ry", "kN"), ("Rz", "kN"), ("Mx", "kN.m"), ("My", "kN.m"), ("Mz", "kN.m"))


def _lieux(m: ModeleStructure, r) -> list[str]:
    """Nom de chaque tronçon d'analyse. Une barre qui passe sur plusieurs points du modèle est suivie travée par travée."""
    lieu, compte, connus = [], {}, {p.id for p in m.points}
    for b, c in zip(r.barres, r.connexion, strict=True):
        compte[b] = compte.get(b, 0) + int(b not in compte or r.points[c[0]] in connus)
        lieu.append((b, compte[b]))
    return [b if compte[b] == 1 else f"{b}, travée {k}" for b, k in lieu]


def _coins(X: np.ndarray, W: np.ndarray) -> list[np.ndarray]:
    """Contrainte aux quatre coins de la section, MPa : ce que donnent ensemble N, My et Mz. X : (…, 6) ; W : (…, 3)."""
    return [X[..., 0] / W[..., 0] + a * X[..., 4] / W[..., 1] + c * X[..., 5] / W[..., 2] for a, c in itertools.product((1, -1), (1, -1))]


def _module(b) -> np.ndarray:
    return np.array([b.A / 1e3, b.Wely / 1e6, b.Welz / 1e6])  # MPa = kN / (mm²/10³) = kN.m / (mm³/10⁶)


def _troncs(v: Voie, r) -> list[dict]:
    """Chaque tronçon de rail entre deux points du modèle : sa barre, son abscisse de départ sur la barre, ses tronçons d'analyse. Un intervalle de moins de 5 mm n'est pas roulé : il est pris avec le reste de la structure."""
    sortie = []
    for f, (joints, bornes) in enumerate(zip(v.joints, v.bornes, strict=True)):
        for g, h in itertools.pairwise(joints):
            if h - g < 5e-3:
                continue
            k = int(np.searchsorted(bornes, (g + h) / 2)) - 1
            barre, envers = v.files[f][k], v.inverse[f][k]
            zero = bornes[k + 1] - h if envers else g - bornes[k]
            t = {"file": f, "g": g, "h": h, "barre": barre, "envers": envers, "zero": zero, "L": h - g}
            if r is not None:
                n = [i for i, (b, x, lg) in enumerate(zip(r.barres, r.debut, r.longueur, strict=True)) if b == barre and zero - 2e-3 < x + lg / 2 < zero + h - g + 2e-3]
                t["n"] = sorted(n, key=lambda i: r.debut[i])
            sortie.append(t)
    return sortie


def _dans(troncs: list[dict], file: int, s: float) -> tuple[int, float]:
    """Tronçon de rail où tombe l'abscisse s d'une file, et la place du galet comptée depuis le début du tronçon, dans le sens de la barre."""
    ici = [j for j, t in enumerate(troncs) if t["file"] == file]
    j = next((j for j in reversed(ici) if s >= troncs[j]["g"] - 1e-7), ici[0])
    t = troncs[j]
    x = min(max(s - t["g"], 0.0), t["L"])
    return j, t["L"] - x if t["envers"] else x


def _lignes(m: ModeleStructure, v: Voie, P: dict, M: dict):
    """Lignes d'influence de la structure entière, exactes à la précision du solveur, à n'importe quelle abscisse.

    Entre deux points du modèle, l'effet d'un galet sur tout effort pris hors de ce tronçon est un polynôme du troisième degré de sa place : c'est la déformée d'une barre non chargée (théorème de Betti). Quatre places le fixent,
    une cinquième le contrôle. Dans le tronçon chargé, les efforts d'une section se déduisent de ceux du départ par la statique. Aucune barre n'est donc coupée en morceaux très courts, qui ruineraient la précision du solveur."""
    from .resultats import analyser
    from .verification import section_du_catalogue

    x = m.model_copy(deep=True)
    x.options = OptionsAnalyse(excentricites=m.options.excentricites, cisaillement=m.options.cisaillement)
    for b in x.barres:
        b.traction_seule = False
    if any(b.cable for b in x.barres):
        raise DonneesInvalides("Structure à câbles : les positions d'un pont ne se cherchent pas au premier ordre. Placez vous-même les galets.")
    x.phases, x.combinaisons, x.charges_points, x.charges_panneaux, x.surfaces, x.deplacements_imposes, x.equipements, x.seisme, x.fondations, x.independances, x.groupes_charges, x.incompatibles = [], [], [], [], [], [], [], None, [], [], [], []
    troncs = _troncs(v, None)
    lieux = np.array([0.08, 0.3, 0.5, 0.7, 0.92])
    cles = [(j, q, k) for j in range(len(troncs)) for q in range(5) for k in range(3)]
    x.cas = [CasCharge(id=f"u{n}", nature="Exploitation") for n in range(len(cles))]
    x.charges_barres = [c for n, (j, q, k) in enumerate(cles) for c in v.charges(f"u{n}", troncs[j]["file"], troncs[j]["g"] + lieux[q] * troncs[j]["L"], *(1.0 if i == k else 0.0 for i in range(3)))]
    r = analyser(x, P, M)
    troncs = _troncs(v, r)
    nj, forme = len(troncs), (len(troncs), 5, 3, -1)
    sec = {k: section_du_catalogue(k, P[k]).c for k in {b.profil for b in m.barres}}
    par = {b.id: sec[b.profil] for b in m.barres}
    E = r.extremites  # (cas, tronçons, 12)
    lieu = _lieux(m, r)
    BOUTS = {0: np.array((-1, 1, 1, -1, 1, -1.0)), 6: np.array((1, -1, -1, 1, -1, 1.0))}  # efforts sur le bout → efforts intérieurs (resultats, en-tête)

    # -- effets hors du tronçon chargé
    roules = {n for t in troncs for n in t["n"]}
    reste = [n for n in range(len(r.barres)) if n not in roules]
    blocs, noms, fam = [], [], []

    def ajouter(tab, n, f):
        blocs.append(tab.reshape(*forme)), noms.extend(n), fam.extend([f] * len(n))

    W = np.array([_module(par[r.barres[n]]) for n in reste]).reshape(-1, 3)
    for bout, signes in BOUTS.items():
        X = E[:, reste, bout:bout + 6] * signes
        for k, (nom, u) in enumerate(EFFORTS):
            ajouter(X[:, :, k], [f"{nom} de {lieu[n]}" for n in reste], "effort " + u)
        for c in _coins(X, W):
            ajouter(c, [f"contrainte de {lieu[n]}" for n in reste], "MPa")
    tenus = [k for k, p in enumerate(r.points) if p in {a.point for a in m.appuis}]
    for k, (nom, u) in enumerate(REACTIONS):
        ajouter(r.reactions[:, tenus, k], [f"{nom} de l'appui {r.points[i]}" for i in tenus], "réaction " + u)
    suivis = sorted({int(n) for t in troncs for i in t["n"] for n in r.connexion[i]})
    for axe, d in (("vertical", np.array([0, 0, 1.0])), ("transversal", v.t), ("longitudinal", v.u)):
        ajouter(r.deplacements[:, suivis, :3] @ d * 1000, [f"déplacement {axe} du rail"] * len(suivis), "mm " + axe)
    libres = len(noms)  # au-delà : efforts au départ de chaque tronçon de rail, d'où se déduisent ceux de ses sections
    departs = [t["n"][0] for t in troncs]
    blocs.append((E[:, departs, :6] * BOUTS[0]).reshape(*forme))
    Y = np.concatenate(blocs, axis=3)
    dirs = np.array([[0, 0, -1.0], v.t, v.u])  # un galet de 1 kN : vers le bas, de la file 1 vers la file 2, dans le sens de la marche
    place = np.array([[(1 - z if t["envers"] else z) * t["L"] for z in lieux] for t in troncs])
    rang, axes = {int(k): i for i, k in enumerate(suivis)}, np.array([[0, 0, 1.0], v.t, v.u])

    def propre(j: int, xi: np.ndarray) -> np.ndarray:
        """Déplacement des points du tronçon chargé : la part due au galet lui-même, qui n'est pas un polynôme de sa place. (places, directions, axes × points), mm."""
        t, q = troncs[j], np.zeros((len(xi), 3, 3, len(suivis)))
        R, e = r.rotation[t["n"][0]], r.proprietes[t["n"][0]]
        f = dirs @ R.T  # en repère local
        for i in t["n"]:
            d = np.maximum(float(r.debut[i] + r.longueur[i] - t["zero"]) - xi, 0.0)[:, None]
            u = np.stack([-d * f[:, 0] / e[0], d**3 / 6 * f[:, 1] / e[2] - d * f[:, 1] / e[6], d**3 / 6 * f[:, 2] / e[1] - d * f[:, 2] / e[7]], axis=-1)
            o = np.stack([0 * u[..., 0], -(d**2) / 2 * f[:, 2] / e[1], d**2 / 2 * f[:, 1] / e[2]], axis=-1)
            q[..., rang[int(r.connexion[i][1])]] = (u @ R - np.cross(o @ R, r.excentre[i])) @ axes.T * 1000
        return q.reshape(len(xi), 3, -1)

    mm = slice(libres - 3 * len(suivis), libres)
    for j in range(nj):
        Y[j][..., mm] -= propre(j, place[j])
    V = np.vander(lieux, 4, increasing=True)
    C = np.einsum("cq,jqkn->jckn", np.linalg.pinv(V), Y)  # (tronçons de rail, 4, directions, grandeurs)
    ecart = np.abs(np.einsum("qc,jckn->jqkn", V, C) - Y).max(axis=(0, 1, 2))
    familles = np.array([*fam, *("effort kN" if k < 3 else "effort kN.m" for _ in troncs for k in range(6))])
    for f in set(familles):
        k = familles == f
        if ecart[k].max() > 1e-5 * max(np.abs(Y[..., k]).max(), 1e-9):
            raise DonneesInvalides(f"Lignes d'influence de la voie : la cinquième place ne confirme pas les quatre autres ({f}, écart {ecart[k].max():.1e}). Aucune position n'est choisie.")

    def suivre(stations: list[float], comme: Suivi | None = None, sections: list[float] | None = None) -> Suivi:
        """Effets aux abscisses demandées. Efforts des rails lus aux sections données, ou à ces mêmes abscisses, ou aux sections et pour les grandeurs d'un suivi déjà fait."""
        sections = comme.sections if comme else sections or stations
        ou = [[_dans(troncs, f, s) for s in stations] for f in (0, 1)]
        ns = len(stations)
        I0 = np.zeros((ns, 2, 3, C.shape[-1]))
        for f in (0, 1):
            J = np.array([j for j, _ in ou[f]])
            z = np.array([(1 - y / troncs[j]["L"] if troncs[j]["envers"] else y / troncs[j]["L"]) for j, y in ou[f]])
            I0[:, f] = np.einsum("sc,sckn->skn", np.vander(z, 4, increasing=True), C[J])
        for f in (0, 1):
            for j in {j for j, _ in ou[f]}:
                ici = [k for k in range(ns) if ou[f][k][0] == j]
                I0[np.ix_(ici, [f], range(3), range(mm.start, mm.stop))] += propre(j, np.array([ou[f][k][1] for k in ici]))[:, None]
        sortie = [I0[..., :libres]]
        familles_s, noms_s = list(fam), list(noms)
        for j, t in enumerate(troncs):
            f, S0 = t["file"], I0[..., libres + 6 * j:libres + 6 * j + 6]  # (abscisses, files, directions, 6)
            ici = np.array([k for k in range(ns) if ou[f][k][0] == j], int)
            xi = np.array([ou[f][k][1] for k in ici])
            zs = [(0.0, 0), (t["L"], 1), *((z, c) for z in sorted({round(y, 6) for k, y in (_dans(troncs, f, s) for s in sections) if k == j and 2e-6 < y < t["L"] - 2e-6}) for c in (0, 1))]
            z = np.array([a for a, _ in zs])
            cote = np.array([c for _, c in zs])  # à gauche ou à droite du galet
            X = np.repeat(S0[:, :, :, None, :], len(zs), axis=3)
            X[..., 4] += z * S0[..., 2, None]
            X[..., 5] += z * S0[..., 1, None]
            if len(ici):
                passe = np.where(cote == 1, xi[:, None] <= z + 1e-6, xi[:, None] < z - 1e-6)  # le galet est avant la section
                passe[:, 0], passe[:, 1] = xi <= 1e-6, xi < t["L"] - 1e-6  # aux deux bouts : un galet posé juste sur le point ne charge pas le tronçon
                bras = passe * (z - xi[:, None])
                p = dirs @ r.rotation[t["n"][0]].T
                for e, q, s in ((0, 0, -1.0), (1, 1, 1.0), (2, 2, 1.0)):
                    X[ici, f, :, :, e] += s * np.einsum("sn,k->skn", passe, p[:, q])
                X[ici, f, :, :, 4] += np.einsum("sn,k->skn", bras, p[:, 2])
                X[ici, f, :, :, 5] += np.einsum("sn,k->skn", bras, p[:, 1])
            nom = lieu[t["n"][0]]
            W = _module(par[t["barre"]])
            unique = np.array([k for k, (_, c) in enumerate(zs) if c == 0 or k == 1])  # un moment ne saute pas sous le galet
            for k, (e, u) in enumerate(EFFORTS):
                q = X[..., k] if k < 3 else X[..., unique, k]
                sortie.append(q), noms_s.extend([f"{e} de {nom}"] * q.shape[-1]), familles_s.extend(["effort " + u] * q.shape[-1])
            for c in _coins(X[..., unique, :], W):
                sortie.append(c), noms_s.extend([f"contrainte de {nom}"] * len(unique)), familles_s.extend(["MPa"] * len(unique))
        I = np.concatenate(sortie, axis=3)
        classe = np.array(familles_s)
        if comme is not None:
            garde = comme.garde
        else:
            fort = np.abs(I).max(axis=(0, 1, 2))
            garde = np.zeros(len(noms_s), bool)  # ce que le pont ne charge presque pas n'a pas à choisir les positions
            for f in set(familles_s):
                k = classe == f
                garde |= k & (fort > NEGLIGE / 4 * fort[k].max(initial=0.0)) & (fort > 1e-9)
        return Suivi(I[..., garde], [n for n, g in zip(noms_s, garde, strict=True) if g], classe[garde], {s: k for k, s in enumerate(stations)}, sections, garde)

    return suivre


def _influence(m: ModeleStructure, v: Voie, stations: list[float], P: dict, M: dict) -> Suivi:
    return _lignes(m, v, P, M)(stations)


@dataclass
class _Pont:
    e: Equipement
    d: dict
    a: dict
    x: np.ndarray
    S: np.ndarray  # positions du premier galet
    etats: list[Etat]
    rang: np.ndarray = None  # (positions, galets) → station
    bas: float = 0.0  # course du premier galet
    haut: float = 0.0
    limites: np.ndarray = None  # positions dont un galet est à moins de PRES d'un appui sans être dessus : étudiées, jamais posées dans le modèle

    def placer(self, v: Voie, suivi: Suivi) -> None:
        g = self.S[:, None] + self.x
        self.rang = np.array([[suivi.rang[round(float(z), 6)] for z in y] for y in g])
        ecart = np.abs(g[:, :, None] - np.array([z for b in v.joints for z in b]))
        self.limites = ((ecart > 1e-6) & (ecart < PRES - 1e-6)).any(axis=(1, 2))
        if self.limites.all():
            self.limites[:] = False

    def effets(self, I: np.ndarray):
        """k → (positions, grandeurs) sous l'état k."""
        A = np.stack([I[self.rang[:, g], f, q] for g in range(len(self.x)) for f in (0, 1) for q in range(3)])
        forme = A.shape[1:]
        A = A.reshape(len(A), -1)
        return lambda k: (np.stack([self.etats[k].V, self.etats[k].T, self.etats[k].L], axis=-1).transpose(1, 0, 2).ravel() @ A).reshape(forme)


def _extremes(ponts: list[_Pont], I: np.ndarray, nv: int, nh: int, progres=None, vues=((1, True),)) -> list[tuple[np.ndarray, list[list[tuple]]]]:
    """Par vue (signe, limites) : la plus grande valeur de chaque grandeur (signe -1 : de son opposée) et l'état qui la donne, ((pont, position, état), …). limites : compter aussi les galets posés au plus près d'un appui.

    Les ponts gardent leur ordre sur la voie et leur distance. Programmation dynamique de gauche à droite : le meilleur avec les ponts déjà placés, pour chaque nombre d'efforts verticaux et horizontaux comptés. L'optimum est exact sur les positions étudiées."""
    nq, sorties = I.shape[-1], []
    for p in ponts:
        if len(ponts) > 1:  # le même pont, ses efforts horizontaux laissés de côté
            for z in [z for z in p.etats if z.horizontal]:
                if not any(np.array_equal(z.V, y.V) and not y.horizontal for y in p.etats):
                    p.etats.append(Etat(z.groupe, z.nom + ", sans effort horizontal", z.V, np.zeros_like(z.T), np.zeros_like(z.L)))
    fait, total = 0, sum(len(p.etats) for p in ponts) * max(1, math.ceil(nq / BLOC))
    for debut in range(0, max(nq, 1), BLOC):  # chaque grandeur a son optimum : elles se cherchent par paquets
        J = I[..., debut:debut + BLOC]
        meilleurs: list[list[dict]] = [[] for _ in vues]
        for p in ponts:
            effets = p.effets(J)
            ici: list[dict[bool, tuple[np.ndarray, np.ndarray]]] = [{} for _ in vues]
            for k, z in enumerate(p.etats):  # meilleur état du pont à chaque position, avec ou sans effort horizontal
                effet, h = effets(k), z.horizontal
                for (signe, limites), meilleur in zip(vues, ici, strict=True):
                    x = signe * effet
                    if not limites and p.limites is not None:
                        x[p.limites] = -np.inf
                    if h not in meilleur:
                        meilleur[h] = (x, np.full(x.shape, k, np.int32))
                    else:
                        v, q = meilleur[h]
                        m = x > v
                        v[m], q[m] = x[m], k
                fait += 1
                if progres:
                    progres(fait, total)
            for m, x in zip(meilleurs, ici, strict=True):
                m.append(x)
        sorties.append([_enchainer(ponts, x, nv, nh, J.shape[-1]) for x in meilleurs])
    return [(np.concatenate([x[n][0] for x in sorties]), [c for x in sorties for c in x[n][1]]) for n in range(len(vues))]


def _enchainer(ponts: list[_Pont], meilleurs: list[dict], nv: int, nh: int, nq: int) -> tuple[np.ndarray, list[list[tuple]]]:
    # table[(v, h)] = liste triée d'abscisses de fin, meilleure valeur cumulée, et comment
    vide = {(0, 0): (np.array([-np.inf]), np.zeros((1, nq)), np.full((1, nq), -1, int))}
    table, memoire = vide, [()]
    for ip, (p, meilleur) in enumerate(zip(ponts, meilleurs, strict=True)):
        debut, fin = p.S - p.d["debord"], p.S + p.x[-1] + p.d["debord"]
        neuf = dict(table)
        for (nv0, nh0), (bouts, val, com) in table.items():
            if nv0 == nv:
                continue
            cum = np.maximum.accumulate(val, axis=0)
            qui = np.zeros(val.shape, int)
            for j in range(1, len(val)):
                mieux = val[j] > cum[j - 1]
                qui[j] = np.where(mieux, j, qui[j - 1])
            avant = np.searchsorted(bouts, debut + 1e-9, side="right") - 1
            for h, (v, q) in meilleur.items():
                cle = (nv0 + 1, nh0 + int(h))
                if cle[1] > nh:
                    continue
                bon = np.nonzero(avant >= 0)[0]
                if not len(bon):
                    continue
                r = v[bon] + cum[avant[bon]]
                base = len(memoire)
                memoire.append((ip, bon, q[bon], com, qui[avant[bon]], [(nv0, nh0)]))
                t = (fin[bon], r, base * 10**6 + np.broadcast_to(np.arange(len(bon))[:, None], r.shape))
                if cle in neuf:
                    o = neuf[cle]
                    b = np.concatenate([o[0], t[0]])
                    tri = np.argsort(b, kind="stable")
                    neuf[cle] = (b[tri], np.concatenate([o[1], t[1]])[tri], np.concatenate([o[2], t[2]])[tri])
                else:
                    neuf[cle] = t
        table = neuf
    haut, choix = np.full(nq, -np.inf), [None] * nq
    for _, val, com in (x for k, x in table.items() if k[0]):
        i = val.argmax(axis=0)
        v = val[i, np.arange(nq)]
        for q in np.nonzero(v > haut)[0]:
            haut[q], choix[q] = v[q], int(com[i[q], q])

    def remonter(code: int, q: int) -> tuple:
        r = []
        while code >= 0:
            ip, bon, etat, com, prec, _ = memoire[code // 10**6]
            k = code % 10**6
            r.append((ip, int(bon[k]), int(etat[k, q])))
            code = int(com[prec[k, q], q])
        return tuple(reversed(r))

    return haut, [remonter(c, q) for q, c in enumerate(choix)]


def _fortes(s: Suivi, haut: np.ndarray, bas: np.ndarray) -> np.ndarray:
    """Extrêmes (maximums, puis minimums) qui comptent : au moins NEGLIGE fois le plus fort de la même nature, et le plus fort seul sur chaque travée, non à chaque abscisse. La vérification d'une barre le prend ainsi."""
    H, fam = np.concatenate([haut, bas]), np.concatenate([s.familles, s.familles])
    r = np.zeros(len(H), bool)
    for f in set(s.familles):
        k = fam == f
        r |= k & (H > NEGLIGE * max(0.0, H[k].max()))
    chef: dict[tuple, int] = {}
    for n, nom in enumerate([*s.noms, *s.noms]):
        cle = (n < len(s.noms), fam[n], nom)
        if r[n] and (cle not in chef or H[n] > H[chef[cle]]):
            chef[cle] = n
    return np.isin(np.arange(len(H)), list(chef.values()))


def _valeurs(ponts: list[_Pont], I: np.ndarray, candidats: list[tuple], places: dict, rang: dict) -> np.ndarray:
    """(candidats, grandeurs), pour des ponts posés à places[(pont, position)]."""
    V = np.zeros((len(candidats), I.shape[-1]))
    for n, c in enumerate(candidats):
        for ip, s, k in c:
            p, z = ponts[ip], ponts[ip].etats[k]
            for g, x in enumerate(p.x):
                j = rang[round(float(places[n, ip] + x), 6)]
                for f in (0, 1):
                    V[n] += np.array([z.V[f, g], z.T[f, g], z.L[f, g]]) @ I[j, f]
    return V


def _vivier(ponts: list[_Pont], suivi: Suivi, H: np.ndarray, utile: np.ndarray, nv: int, nh: int) -> list[tuple]:
    """Des états un peu moins sévères au premier ordre, mais qui compriment davantage : ils peuvent le devenir plus au second.

    Pour chaque effort extrême, l'état qui rend la plus grande la somme : effort au premier ordre + μ × compression, chacun rapporté à son maximum. Compression : charge verticale de la file 1, de la file 2 (une file qui s'incline ensemble), puis effort normal de la même barre."""
    nq = len(suivi.noms)
    ou = {}
    for q, nom in enumerate(suivi.noms):
        e, _, lieu = nom.partition(" de ")
        if e in ("N", "Rz"):
            ou.setdefault(lieu, []).append((q, 1.0 if e == "Rz" else -1.0))
    total = sum(max(z.V.sum() for z in p.etats) for p in ponts)
    files = []
    for f in (0, 1):
        files.append(np.zeros((*suivi.I.shape[:3], 1)))
        files[f][:, f, 0] = 1.0 / total
    signes, qs = np.repeat([1.0, -1.0], nq)[utile], np.tile(np.arange(nq), 2)[utile]
    sortie: set[tuple] = set()
    for debut in range(0, len(qs), 200):
        lot = slice(debut, debut + 200)
        J = suivi.I[..., qs[lot]] * (signes[lot] / H[utile][lot])
        colonnes = [J + mu * poids for mu in PARTS for poids in files]
        propres = [(i, *ou[lieu][0]) for i, q in enumerate(qs[lot]) if (lieu := suivi.noms[q].partition(" de ")[2]) in ou]
        if propres:
            i, k, sg = (np.array(x) for x in zip(*propres, strict=True))
            comp = H[k + np.where(sg > 0, 0, nq)]
            ok = comp > 1e-9
            i, k, sg, comp = i[ok], k[ok], sg[ok], comp[ok]
            colonnes += [J[..., i] + mu * suivi.I[..., k] * (sg / comp) for mu in PARTS] if len(i) else []
        ((_, qui),) = _extremes(ponts, np.concatenate(colonnes, axis=3), nv, nh, vues=((1, False),))
        sortie |= {c for c in qui if c}
    return sorted(sortie)


def _espacer(ponts: list[_Pont], v: Voie, candidats: list[tuple]) -> dict[tuple[int, int], float]:
    """Place de chaque pont de chaque état, (candidat, pont) → abscisse du premier galet. Les ponts d'un état sont décalés ensemble, de quelques centimètres au plus, quand un galet tomberait à moins de PRES d'un autre galet ou d'un appui sans se confondre avec lui. Un tronçon trop court ruinerait la précision de l'analyse."""
    points = np.array(sorted({z for b in v.joints for z in b}))
    pris, connues, sortie = points.copy(), {}, {}
    galets = lambda c, d=0.0: np.concatenate([round(float(ponts[ip].S[s]) + d, 6) + ponts[ip].x for ip, s, _ in c])  # noqa: E731

    def libre(g: np.ndarray) -> bool:
        d = np.abs(g[:, None] - pris)
        return bool(((d < 1e-6) | (d >= PRES - 1e-6)).all())

    cles = [tuple((ip, s) for ip, s, _ in c) for c in candidats]
    premiers = dict(reversed(list(zip(cles, candidats, strict=True))))
    for cle in sorted(dict.fromkeys(cles), key=lambda k: np.abs(galets(premiers[k])[:, None] - points).min() >= PRES + 1e-6):  # les galets posés près d'un appui d'abord : leur place compte le plus
        c = premiers[cle]
        g = galets(c)
        connues[cle] = 0.0
        for d in sorted((k * 0.005 for k in range(-12, 13)), key=abs):
            h = galets(c, d)
            memes = d == 0 or ((np.searchsorted(points, g) == np.searchsorted(points, h)).all() and np.abs(g[:, None] - points).min() > 1e-6)
            if memes and all(ponts[ip].S[0] - 1e-9 <= ponts[ip].S[s] + d <= ponts[ip].S[-1] + 1e-9 for ip, s in cle) and libre(h):
                connues[cle] = d
                break
        pris = np.unique(np.concatenate([pris, galets(c, connues[cle])]).round(6))
    for n, (c, cle) in enumerate(zip(candidats, cles, strict=True)):
        for ip, s, _ in c:
            sortie[n, ip] = round(float(ponts[ip].S[s]) + connues[cle], 6)
    return sortie


def _contacts(ponts: list[_Pont], neuves: dict[int, set[float]]) -> None:
    """Ajoute, pour chaque position donnée d'un pont, celle des autres ponts tampon contre tampon avec lui, avant et après."""
    for (i, p), (j, q) in itertools.permutations(enumerate(ponts), 2):
        for s in neuves.get(i, ()):
            for t in (s + p.x[-1] + p.d["debord"] + q.d["debord"], s - q.x[-1] - p.d["debord"] - q.d["debord"]):
                if q.bas - 1e-9 <= t <= q.haut + 1e-9:
                    q.S = np.append(q.S, round(float(t), 6))
    for p in ponts:
        p.S = np.unique(p.S.round(6))


def _second(m: ModeleStructure, v: Voie, lot: list[Equipement], ponts: list[_Pont], candidats: list[tuple], places: dict, P: dict, M: dict, progres=None) -> tuple[np.ndarray, Suivi]:
    """Part du pont dans chaque effort, par l'analyse du logiciel avec les options du modèle (second ordre P-Δ, barres en traction seule, défauts) : 1,35 G + 1,35 pont, moins 1,35 G, divisé par 1,35. (candidats, maximums puis opposés des minimums)."""
    from .equipements import retirer_charges
    from .modele import Combinaison
    from .resultats import analyser
    from .verification import section_du_catalogue

    x = m.model_copy(deep=True)
    for e in x.equipements:
        if e.id in {y.id for y in lot}:
            retirer_charges(x, e)
    garder = {c.id for c in x.cas if c.nature == "Permanente"}
    x.cas = [c.model_copy(update={"groupe": "", "source_distincte": False}) for c in x.cas if c.id in garder]
    for nom in ("charges_points", "charges_barres", "charges_panneaux", "deplacements_imposes"):
        setattr(x, nom, [c.model_copy(update={"source": ""}) if hasattr(c, "source") else c for c in getattr(x, nom) if c.cas in garder])
    x.surfaces = [s.model_copy(update={"charges": [c for c in s.charges if c.cas in garder]}) for s in x.surfaces]
    x.phases, x.equipements, x.seisme, x.fondations, x.independances, x.groupes_charges, x.incompatibles = [], [], None, [], [], [], []
    o = m.options
    x.options = o.model_copy(update={"second_ordre": o.second_ordre or o.grands_deplacements, "grands_deplacements": False, "charge_critique": False, "modes": 0})
    permanentes = dict.fromkeys(sorted(garder), 1.35)
    x.combinaisons = [Combinaison(id="sans", type="ELU", facteurs=permanentes or {"vide": 1.0}, origine="Recherche des positions")]
    if not garder:
        x.cas.append(CasCharge(id="vide", nature="Permanente"))
    for n, c in enumerate(candidats):
        x.cas.append(CasCharge(id=f"u{n}", nature="Exploitation"))
        x.combinaisons.append(Combinaison(id=f"c{n}", type="ELU", facteurs={**permanentes, f"u{n}": 1.35}, origine="Recherche des positions"))
        for ip, _, k in c:
            p, z = ponts[ip], ponts[ip].etats[k]
            for g, f in itertools.product(range(len(p.x)), (0, 1)):
                s = float(places[n, ip] + p.x[g])
                x.charges_barres += v.charges(f"u{n}", f, s, z.V[f, g], z.T[f, g], z.L[f, g], _bras(m, v, p.d, P, f, s), z.cote)
    r = analyser(x, P, M, progres)
    lieu = _lieux(m, r)
    ordre = {b: k for k, b in enumerate(dict.fromkeys(lieu))}
    groupe, tous = np.array([ordre[b] for b in lieu]), np.arange(len(lieu))
    sec = {k: _module(section_du_catalogue(k, P[k]).c) for k in {b.profil for b in m.barres}}
    par = {b.id: sec[b.profil] for b in m.barres}
    W = np.array([par[b] for b in r.barres])[:, None]
    tenus = [k for k, p in enumerate(r.points) if p in {a.point for a in m.appuis}]
    rails = {*v.files[0], *v.files[1]}
    suivis = sorted({int(n) for b, c in zip(r.barres, r.connexion, strict=True) if b in rails for n in c if r.points[n] in {p.id for p in m.points}})
    axes = np.array([[0, 0, 1.0], v.t, v.u])

    def lire(source: str) -> tuple[np.ndarray, np.ndarray]:
        E = np.stack([r.valeurs(source, e, tous, 2) for e, _ in EFFORTS], axis=-1)
        return E, np.concatenate([r.reactions_noeuds(source)[tenus].T.ravel(), (r.deplacement_noeuds(source)[suivis, :3] @ axes.T * 1000).T.ravel()])

    def reduire(E: np.ndarray, reste: np.ndarray) -> np.ndarray:
        X = np.stack([*np.moveaxis(E, -1, 0), *_coins(E, W)])  # (grandeurs, tronçons, 2 bouts)
        haut, bas = (np.full((len(X), len(ordre)), -np.inf) for _ in range(2))
        for q, y in enumerate(X):
            np.maximum.at(haut[q], groupe, y.max(axis=1)), np.maximum.at(bas[q], groupe, -y.min(axis=1))
        return np.concatenate([haut.ravel(), reste, bas.ravel(), -reste])

    E0, R0 = lire("sans")
    V = np.array([reduire((E - E0) / 1.35, (R - R0) / 1.35) for E, R in (lire(f"c{n}") for n in range(len(candidats)))])
    noms = [*(f"{e} de {b}" for e, _ in (*EFFORTS, *[("contrainte", "")] * 4) for b in ordre), *(f"{e} de l'appui {r.points[i]}" for e, _ in REACTIONS for i in tenus), *(f"déplacement {a} du rail" for a in ("vertical", "transversal", "longitudinal") for _ in suivis)]
    fam = [*("effort " + u for _, u in EFFORTS for _ in ordre), *["MPa"] * 4 * len(ordre), *("réaction " + u for _, u in REACTIONS for _ in tenus), *("mm " + a for a in ("vertical", "transversal", "longitudinal") for _ in suivis)]
    return V, Suivi(np.zeros((0, 2, 3, len(noms))), noms, np.array(fam))


def _couvrir(V: np.ndarray, seuil: np.ndarray) -> list[int]:
    """Plus petit choix d'états (glouton) qui porte chaque grandeur à son seuil. V : (états, grandeurs)."""
    bon = V >= seuil - 1e-9
    reste, pris = np.ones(V.shape[1], bool), []
    while reste.any():
        k = int((bon & reste).sum(axis=1).argmax())
        if not (bon[k] & reste).any():
            break
        pris.append(k)
        reste &= ~bon[k]
    return pris


def generer(m: ModeleStructure, lot: list[Equipement], P: dict, M: dict, progres=None):
    """Cas de charge des ponts d'une même voie."""
    from .equipements import Resultat, lire, nombre, source

    if m.type_analyse != "espace":
        raise DonneesInvalides("Un pont roulant demande une analyse dans l'espace.")
    donnees = [lire(e) for e in lot]
    v = voie(m, lot[0].voies, donnees[0]["portee"])
    pas, tol = int(max(d["pas"] or 16 for d in donnees)), min(TOLERANCE if d["tolerance"] is None else d["tolerance"] / 100 for d in donnees)
    nv = min(len(lot), int(min((d["ponts_verticaux"] or 3) for d in donnees)))
    nh = min(len(lot), int(min((d["ponts_horizontaux"] or 2) for d in donnees)))
    ponts = []
    for e, d in zip(lot, donnees, strict=True):
        a = actions(d, v.portee)
        ponts.append(p := _Pont(e, d, a, a["x"], _stations(v, d, a["x"], pas), etats(d, v.portee, a)))
        p.bas, p.haut = float(p.S[0]), float(p.S[-1])
    lues = {round(float(s + g), 6) for p in ponts for s in p.S for g in p.x}  # sections des rails : les places des galets, sans celles des ponts tampon contre tampon
    if nv > 1:
        _contacts(ponts, {i: set(p.S.tolist()) for i, p in enumerate(ponts)})
    pas_moyen = min(float(np.diff(b).min()) for b in v.joints) / pas
    lignes = _lignes(m, v, P, M)
    for passage in (1, 2):  # au second, le pas est trois fois plus fin autour des places trouvées
        suivi = lignes(sorted({round(float(s + g), 6) for p in ponts for s in p.S for g in p.x}), sections=sorted(lues))
        for p in ponts:
            p.placer(v, suivi)
        # la plus grande valeur, galet au plus près d'un appui compris ; puis ce que donnent les positions qu'on peut poser dans le modèle
        (haut, _), (bas, _), (_, qui), (_, qui_bas) = _extremes(ponts, suivi.I, nv, nh, progres, ((1, True), (-1, True), (1, False), (-1, False)))
        if passage == 1:
            fortes, neuves = _fortes(suivi, haut, bas), {}
            for ip, p in enumerate(ponts):
                places = {s for c, f in zip([*qui, *qui_bas], fortes, strict=True) if f for i, s, _ in c if i == ip}
                neuves[ip] = {round(min(max(float(p.S[s]) + k * pas_moyen / 3, p.bas), p.haut), 6) for s in places for k in (-1, 1)}
            for ip, p in enumerate(ponts):
                p.S = np.array(sorted({*p.S.tolist(), *neuves[ip]}))
                lues |= {round(float(s + g), 6) for s in neuves[ip] for g in p.x}
            if nv > 1:
                _contacts(ponts, neuves)
    etudies = sum(len(p.S) * len(p.etats) for p in ponts)
    H = np.concatenate([haut, bas])
    fam, utile = np.concatenate([suivi.familles, suivi.familles]), _fortes(suivi, haut, bas)
    importance = H / np.array([max(1e-9, H[fam == f].max()) for f in fam])
    candidats = list(dict.fromkeys(c for _, _, c in sorted((-importance[q], q, c) for q, c in enumerate([*qui, *qui_bas]) if utile[q] and c)))
    o = m.options
    non_lineaire = [t for t, k in (("second ordre", o.second_ordre or o.grands_deplacements), ("barres en traction seule", any(b.traction_seule for b in m.barres))) if k]
    if non_lineaire:
        candidats = list(dict.fromkeys([*candidats, *_vivier(ponts, suivi, H, utile, nv, nh)]))
    bouts = _bouts_tordus(m, v, ponts, P)
    candidats = list(dict.fromkeys([*candidats, *bouts.extremes()]))
    places = _espacer(ponts, v, candidats)
    W = bouts.couples(candidats, places)
    suivi = lignes(sorted({round(float(places[n, ip] + x), 6) for n, c in enumerate(candidats) for ip, _, _ in c for x in ponts[ip].x}), suivi)
    V = _valeurs(ponts, suivi.I, candidats, places, suivi.rang)
    V = np.concatenate([V, -V], axis=1)[:, utile]
    seuil = np.minimum(V.max(axis=0), H[utile] * (1 - tol))
    second = {"etudie": False, "pourquoi": ""}
    if non_lineaire:
        try:
            V2, s2 = _second(m, v, lot, ponts, candidats, places, P, M, progres)
            h2 = V2.max(axis=0)
            u2 = _fortes(s2, h2[:len(s2.noms)], h2[len(s2.noms):])
            V2, h2, n2 = V2[:, u2], h2[u2], [f"{t} {n}" for t in ("le plus fort", "le plus faible") for n in s2.noms]
            n2 = [n for n, u in zip(n2, u2, strict=True) if u]
            premier = _couvrir(np.concatenate([V, W], axis=1), np.concatenate([seuil, W.max(axis=0) * (1 - tol)]))
            oubli = 1 - V2[premier].max(axis=0) / h2
            second = {"etudie": True, "pourquoi": ", ".join(non_lineaire), "candidats": len(candidats), "grandeurs": int(u2.sum()), "sans_cette_etape": round(float(oubli.max(initial=0.0)), 5), "sur": n2[int(oubli.argmax())] if len(n2) else ""}
        except Instabilite as e:
            second = {"etudie": False, "pourquoi": f"{', '.join(non_lineaire)} : l'analyse n'aboutit pas sous 1,35 G + 1,35 pont ({str(e)[:200]})"}
    if second["etudie"]:
        pris = _couvrir(np.concatenate([V, V2, W], axis=1), np.concatenate([seuil, h2 * (1 - tol), W.max(axis=0) * (1 - tol)]))
        second["perte"] = round(float(np.maximum(0.0, 1 - V2[pris].max(axis=0) / h2).max(initial=0.0)), 5)
    else:
        pris = _couvrir(np.concatenate([V, W], axis=1), np.concatenate([seuil, W.max(axis=0) * (1 - tol)]))
    obtenu = V[pris].max(axis=0)
    perte = np.maximum(0.0, 1 - obtenu / H[utile])
    noms = [f"{t} {n}" for t, k in (("le plus fort", suivi.noms), ("le plus faible", suivi.noms)) for n in k]
    noms = [n for n, u in zip(noms, utile, strict=True) if u]
    tete, r = lot[0].id, Resultat()
    groupe = f"Ponts {'+'.join(e.id for e in lot)}"
    r.groupes.append(GroupeCharges(nom=groupe[:40], mode="un_seul", distincte=True))
    fiche = []
    gouverne = V[pris].argmax(axis=0)
    for n, k in enumerate(pris):
        c = candidats[k]
        i = f"{tete}_{n + 1:02d}"
        textes = []
        for ip, s, z in c:
            p = ponts[ip]
            ici = places[k, ip]
            nom = f"{p.e.nom or p.e.id} à {nombre(float(ici - v.debut))} m, {p.etats[z].nom}"
            textes.append(nom)
            for g in range(len(p.x)):
                for f in (0, 1):
                    q = p.etats[z]
                    r.barres += v.charges(i, f, float(ici + p.x[g]), q.V[f, g], q.T[f, g], q.L[f, g], _bras(m, v, p.d, P, f, float(ici + p.x[g])), q.cote, libelle=f"{p.e.nom or p.e.id}, galet {g + 1} de la file {f + 1}", origine=p.e.origine, source=source(p.e))
        r.cas.append(CasCharge(id=i, nom=" ; ".join(textes)[:400], nature="Exploitation", categorie=PONT, groupe=groupe[:40], origine=f"{NORME}, tableau 2.2 ; {lot[0].origine}"))
        pour = sorted(np.nonzero(gouverne == n)[0], key=lambda q: -float(H[utile][q] / max(1e-9, H[fam == fam[utile][q]].max())))[:4]
        fiche.append({"cas": i, "etat": " ; ".join(textes), "pour": [f"{noms[q]} : {nombre(float(obtenu[q]))}" for q in pour]})
    _butees(r, ponts, v, lot, NORME)
    pire = int(perte.argmax()) if len(perte) else 0
    r.rapport = {
        "positions": [len(p.S) for p in ponts], "etudies": etudies, "grandeurs": int(utile.sum()), "retenus": len(pris), "tolerance": tol, "perte": round(float(perte.max(initial=0.0)), 5), "perte_sur": noms[pire] if len(perte) else "", "second_ordre": second, "etats": fiche,
        "ponts": [{"id": p.e.id, "Qr_max": [round(float(x), 3) for x in p.a["Qc"] + p.a["Qh"]], "Qr_min": [round(float(x), 3) for x in p.a["Qc"]], **{k: round(float(p.a[k]), 4) for k in ("phi1", "phi2", "phi3", "phi4", "phi5", "xi1", "xi2", "K", "ls", "HL", "HT1", "HT2", "HT3", "S", "f", "h") if k in p.a},
                   **{k: p.a[k] for k in ("phi2_origine", "K_origine", "S_origine") if k in p.a}} for p in ponts],
        "enveloppe": _enveloppe(suivi, haut, bas, v),
        "hypotheses": [
            f"Positions cherchées au premier ordre, {pas} par travée, plus les places particulières de chaque galet, puis un pas trois fois plus fin autour des places trouvées ; barres en traction seule comptées dans les deux sens pour cette recherche. L'analyse reprend ensuite les états retenus avec toutes ses options.",
            *([f"Jugées aussi avec les options du modèle ({second['pourquoi']}), par l'analyse elle-même, sous 1,35 G + 1,35 pont : {second['candidats']} états choisis pour leur effort et pour la compression qui l'accompagne. Sans cette étape, un effort aurait été manqué de {nombre(100 * second['sans_cette_etape'])} % ({second['sur']}) ; perte restante parmi ces états : {nombre(100 * second['perte'])} %. La neige, le vent et les autres charges n'y sont pas."] if second["etudie"] else [f"Positions non jugées avec les options du modèle. {second['pourquoi']}."] if second["pourquoi"] else []),
            f"{len(pris)} états gardés sur {etudies} étudiés, pour {int(utile.sum())} efforts extrêmes. Plus grande perte mesurée : {nombre(100 * float(perte.max(initial=0.0)))} % (tolérance {nombre(100 * tol)} %). Les efforts sous {nombre(100 * NEGLIGE, 0)} % du plus fort de leur nature ne choisissent pas d'état.",
            f"Ponts comptés ensemble sur cette voie : {nv} pour les efforts verticaux, {nh} pour les efforts horizontaux ({NORME}, tableau 2.3, valeurs recommandées). Chaque pont est pris dans le groupe le plus défavorable. Ordre sur la voie, du début vers la fin : {', '.join(p.e.nom or p.e.id for p in ponts)}, celui de la saisie ; deux ponts ne se croisent pas, et l'ordre inverse donnerait d'autres efforts." if len(lot) > 1 else "Un seul pont sur cette voie.",
            *(["Marche en crabe (groupe 5) non étudiée : ni guidage, ni effort du constructeur."] if any("S" not in p.a for p in ponts) else []), *(["Décrochement de la charge (groupe 2) non étudié : aucune part donnée."] if any("phi3" not in p.a for p in ponts) else []),
            *(["Choc sur les butées non étudié : vitesse et raideur des tampons non données."] if any(not p.d["raideur_tampon"] for p in ponts) else []),
            *_dire_options(ponts),
            "Non traités : fatigue et pression locale des galets (EN 1993-6), force de basculement d'un pont à charge guidée. Les poutres de roulement restent « Incomplet » pour cette raison. Semelle supérieure seule sous Mz : option de la barre, à cocher par vous."],
        **({"torsion": [[b, m.barre(b).profil, m.barre(b).angle] for f in v.files for b in f]} if any(p.d["hauteur_rail"] is not None for p in ponts) else {}),
    }
    return r


def _bras(m: ModeleStructure, v: Voie, d: dict, P: dict, file: int, s: float) -> tuple[float, float] | None:
    """Hauteur du champignon du rail au-dessus de l'axe de la poutre, et excentrement du galet, en m. None si le rail n'est pas décrit."""
    from .verification import section_du_catalogue

    if d["hauteur_rail"] is None:
        return None
    b = m.barre(v.ou(file, s)[0])
    c = section_du_catalogue(b.profil, P[b.profil])
    if c.forme not in ("I", "PRS") or min(abs(b.angle % 360 - k) for k in (0, 180, 360)) > 0.1:
        raise DonneesInvalides(f"{b.id} : la torsion due au rail n'est posée que sur un profil en I ou reconstitué, âme verticale.")
    bas = c.c.zs if c.forme == "PRS" else c.d["h"] / 2
    haut = c.d["h"] - bas if min(b.angle % 360, 360 - b.angle % 360) < 90 else bas
    return (haut + d["hauteur_rail"]) / 1000, d["excentrement"] / 1000


@dataclass
class _Tordus:
    """Plus fort couple de torsion aux deux bouts de chaque travée de rail, tenue en torsion à ses bouts : ce que la recherche sur les efforts et les contraintes de flexion ne regarde pas."""

    ponts: list[_Pont]
    travees: list[tuple[int, float, float, list]]  # file, début, fin, bras de levier par pont

    def _couple(self, ip: int, k: int, x: np.ndarray, travee) -> np.ndarray:
        """Couples aux deux bouts, galets aux abscisses x (…, n)."""
        f, g, h, bras = travee
        if bras[ip] is None:
            return np.zeros((2, *x.shape[:-1]))
        z = self.ponts[ip].etats[k]
        T = z.T[f]
        C = np.where((x >= g - 1e-7) & (x <= h + 1e-7), T * bras[ip][0] + (z.cote or np.where(np.abs(T) > 1e-9, np.sign(T), 1.0)) * z.V[f] * bras[ip][1], 0.0)
        return np.abs(np.stack([(C * (h - x)).sum(-1), (C * (x - g)).sum(-1)])) / (h - g)

    def extremes(self) -> list[tuple]:
        r = []
        for t in self.travees:
            for bout in (0, 1):
                pire = (1e-9, None)
                for ip, p in enumerate(self.ponts):
                    x = p.S[:, None] + p.x
                    for k in range(len(p.etats)):
                        c = np.where(p.limites, 0.0, self._couple(ip, k, x, t)[bout])
                        if c.max() > pire[0] * (1 + 1e-9):
                            pire = (float(c.max()), ((ip, int(c.argmax()), k),))
                if pire[1]:
                    r.append(pire[1])
        return r

    def couples(self, candidats: list[tuple], places: dict) -> np.ndarray:
        """(candidats, 2 × travées)."""
        W = np.zeros((len(candidats), 2 * len(self.travees)))
        for n, c in enumerate(candidats):
            for j, t in enumerate(self.travees):
                W[n, 2 * j:2 * j + 2] = sum(self._couple(ip, k, places[n, ip] + self.ponts[ip].x, t) for ip, _, k in c)
        return W[:, W.max(axis=0, initial=0.0) > 1e-9]


def _bouts_tordus(m: ModeleStructure, v: Voie, ponts: list[_Pont], P: dict) -> _Tordus:
    if all(p.d["hauteur_rail"] is None for p in ponts):
        return _Tordus(ponts, [])
    return _Tordus(ponts, [(t["file"], t["g"], t["h"], [_bras(m, v, p.d, P, t["file"], (t["g"] + t["h"]) / 2) for p in ponts]) for t in _troncs(v, None)])


def _dire_options(ponts: list[_Pont]) -> list[str]:
    """Ce qui est étudié, et ce qui ne l'est pas, faute de données."""
    from .equipements import nombre

    d = [p.d for p in ponts]
    tous = lambda *k: all(any(x[i] not in (None, "", 0) for i in k) for x in d)  # noqa: E731
    r = []
    if any("phi3" in p.a and p.a["phi3_origine"] != "constructeur" for p in ponts):
        r.append("φ3 : formule retrouvée dans l'EN 13001-2 et dans des publications qui citent l'EN 1991-3. Le texte de l'EN 1991-3 n'a pas été lu sur ce point : demandez φ3 au constructeur pour une valeur sûre.")
    r.append("Vent en service Fw* : ajouté aux groupes 1 à 5 et à l'épreuve dynamique, tel que vous l'avez donné, dans un sens à la fois." if tous("vent_t", "vent_l") else "Vent en service Fw* (tableau 2.2, groupes 1 à 5) : non donné pour tous les ponts, donc non ajouté à leurs groupes. Un pont extérieur le demande.")
    r.append("Vent hors service (groupe 7) : pont à vide, à l'arrêt, à toute position de la voie. L'effort du vent y est majoré de 1,5/1,35 : les cas d'un pont portent γQ = 1,35, et l'annexe A de l'EN 1991-3, qui fixe le coefficient de ce groupe, n'a pas été lue. Aux ELS, il est donc trop fort de 11 %." if tous("vent_hs_t", "vent_hs_l") else "Vent hors service (groupe 7) : non donné pour tous les ponts, donc non étudié. Un pont extérieur le demande.")
    r.append("Épreuves (groupe 8) : avec les charges que vous avez données, sous le coefficient 1,35 des autres groupes, faute d'avoir lu celui que la norme donne aux épreuves." if tous("essai_dyn", "essai_stat") else "Épreuves (groupe 8) : charges non données pour tous les ponts, donc non étudiées.")
    r.append("Le vent du projet se combine en plus au pont par l'EN 1990, comme une autre action variable, sans limite de vitesse en service.")
    r += [f"{p.e.nom or p.e.id} : couple de torsion de chaque galet posé sur la poutre, rail de {nombre(p.d['hauteur_rail'])} mm, excentrement de {nombre(p.d['excentrement'])} mm, du côté qui aggrave, le même pour tous les galets d'une file. Positions du plus fort couple aux bouts de chaque travée ajoutées, pont seul." if p.d["hauteur_rail"] is not None
          else f"{p.e.nom or p.e.id} : torsion des poutres de roulement non étudiée, hauteur du rail et excentrement du galet non donnés." for p in ponts]
    return r


def _butees(r, ponts: list[_Pont], v: Voie, lot, norme: str) -> None:
    """Choc du pont sur ses butées (2.11.1), cas accidentels : HB,1 = φ7·v1·√(mc·SB), v1 = 70 % de la vitesse, réparti comme les charges verticales."""
    from .equipements import source

    for p in ponts:
        d = p.d
        if not d["raideur_tampon"]:
            continue
        phi7 = 1.25 + 0.7 * max(0.0, d["xi_tampon"] - 0.5)
        mc = (d["pont"] + d["chariot"] + d["levage"]) / 9.81  # t
        H = phi7 * 0.7 * d["vitesse_tampon"] * math.sqrt(mc * d["raideur_tampon"])
        for bout, s, sens in (("D", float(p.S[0]), -1.0), ("F", float(p.S[-1]), 1.0)):
            i = f"{p.e.id}_B{bout}"
            r.cas.append(CasCharge(id=i, nom=f"{p.e.nom or p.e.id}, choc sur la butée {'du début' if bout == 'D' else 'de fin'} de voie", nature="Accidentelle", origine=f"{norme}, 2.11.1 ; {p.e.origine}"))
            V = p.a["Qc"] + p.a["Qh"]
            for f in (0, 1):
                for x in p.x:
                    r.barres += v.charges(i, f, s + float(x), float(V[f]), 0.0, sens * H * (p.a["xi1"], p.a["xi2"])[f] / len(p.x), libelle=f"Choc sur butée, file {f + 1}", origine=p.e.origine, source=source(p.e))


def _enveloppe(s: Suivi, haut: np.ndarray, bas: np.ndarray, v: Voie) -> list[list]:
    """Extrêmes des barres de roulement et des appuis, pont seul, valeurs caractéristiques : [grandeur, minimum, maximum]."""
    suivies = {f"{e} de {b}" for f in v.files for b in f for e in ("N", "Vz", "Vy", "My", "Mz")}
    r: dict[str, list[float]] = {}
    for appui in (False, True):
        for n, nom in enumerate(s.noms):
            if ("appui" in nom) == appui and (appui or nom.split(", travée")[0] in suivies):
                x = r.setdefault(nom, [0.0, 0.0])
                x[0], x[1] = min(x[0], -float(bas[n])), max(x[1], float(haut[n]))
    return [[k, round(a, 3), round(b, 3)] for k, (a, b) in r.items()]


__all__ = ["CHAMPS", "actions", "crabe", "etats", "generer", "voie"]
