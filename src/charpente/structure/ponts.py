"""Ponts roulants posés sur deux files de roulement : actions de l'EN 1991-3:2006, et recherche des positions défavorables.

Actions. Réactions verticales des galets d'après les poids et l'approche du crochet, accélération du pont (2.7.2), marche en crabe (2.7.4), freinage du chariot (2.7.5 et 2.11.2), coefficients φ1 à φ5
(tableaux 2.4 à 2.6), réunis par les groupes de charges 1 à 6 du tableau 2.2. Chaque groupe est une seule action caractéristique. Une valeur donnée par le constructeur remplace le calcul.

Positions. Une charge unité est placée sur chaque file, dans les trois directions, à toutes les places qu'un galet peut occuper : ce sont les lignes d'influence de la structure entière, calculées au premier ordre
par le solveur, sans interpolation. L'effet d'un pont s'en déduit par addition, quels que soient sa position, le côté du chariot, le groupe et le sens des efforts. Pour chaque effort suivi, l'état le plus
défavorable est cherché parmi tous, puis le plus petit nombre d'états qui les donne tous, à la tolérance choisie près, devient des cas de charge du modèle. La perte réelle est mesurée et écrite.

Une enveloppe n'est pas une combinaison : les valeurs extrêmes trouvées ici viennent d'états différents, sous le pont seul. Elles ne servent qu'à choisir les états. Chaque état retenu est un vrai chargement, en équilibre,
que les combinaisons de l'EN 1990 reprennent ensuite, un à la fois.

Non traités, et écrits dans le compte rendu : fatigue, pression locale des galets, torsion due à la hauteur du rail, groupe 7 (vent hors service), groupe 8 (épreuve), basculement, ponts suspendus. L'édition 2026 de la norme n'est pas mise en œuvre ici."""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass, field

import numpy as np

from ..domaine.erreurs import DonneesInvalides
from .combinaisons import PONT
from .modele import CasCharge, ChargeBarre, Equipement, GroupeCharges, ModeleStructure, OptionsAnalyse

NORME = "EN 1991-3:2006"
HC = {"HC1": (0.17, 1.05), "HC2": (0.34, 1.10), "HC3": (0.51, 1.15), "HC4": (0.68, 1.20)}  # β2, φ2,min : tableau 2.5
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
        "phi4": Champ("φ4, roulement", mini=1, maxi=2, aide="1,0 si les tolérances de voie de l'EN 1993-6 sont respectées."), "phi5": Champ("φ5, effort d'entraînement", mini=1, maxi=3, aide="Tableau 2.6 : 1,0 à 1,5 si l'effort varie sans à-coup, 1,5 à 2,0 avec à-coups, 3,0 avec un jeu important."),
        "K": Champ("Effort d'entraînement K, donné par le constructeur", "kN", mini=0, aide="Remplace le calcul par le frottement."), "moteurs": Champ("Galets moteurs, à commande individuelle", mini=1, maxi=4, aide="Nombre sur les deux files."), "mu": Champ("Frottement galet sur rail", mini=0, maxi=0.5, aide="0,2 acier sur acier, 0,5 acier sur caoutchouc (2.7.3)."),
        "guidage": Champ("Guidage", genre="choix", choix=(("", "Crabe donné par le constructeur, ou non étudié"), ("boudins", "Boudins, ou guide au droit du premier essieu")), aide="Guide placé ailleurs qu'au droit du premier essieu : donnez S et les efforts des galets."), "systeme": Champ("Système des galets (figure 2.8)", genre="choix", choix=(("", "Non donné"), ("IFF", "IFF"), ("CFF", "CFF"), ("IFM", "IFM"), ("CFM", "CFM"))),
        "file_fixe": Champ("File aux galets fixes latéralement", genre="choix", choix=(("", "Non donnée"), ("1", "Première"), ("2", "Seconde")), aide="Demandée pour les systèmes IFM et CFM : l'autre file ne retient rien en travers."),
        "file_guidee": Champ("File guidée", genre="choix", choix=(("", "Les deux, tour à tour"), ("1", "Première"), ("2", "Seconde"))), "angle": Champ("Angle de crabe α", "mrad", mini=0, maxi=15, aide="Au plus 15 mrad (2.7.4). Somme du jeu, de l'usure et des tolérances, donnée par le constructeur ou calculée par 2.12."),
        "S": Champ("Effort de guidage S donné par le constructeur", "kN", mini=0), "HS": Champ("Efforts de crabe des galets donnés par le constructeur", "kN", genre="texte", aide="File 1, du premier au dernier galet, puis file 2, séparés par des points-virgules. Leur somme vaut S."),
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
    if d["lache"]:
        r["phi3"] = 1 - d["lache"] / 100 * (1 + {"grappin": 0.5, "aimant": 1.0}[d["prehension"]])
    Qr = (Qc + Qh) * n
    r["xi1"], r["xi2"] = Qr / Qr.sum()
    r["Qr"] = float(Qr.sum())
    if d["K"]:
        r["K"], r["K_origine"] = d["K"], "constructeur"
    else:  # 2.7.3 : galets moteurs à commande individuelle, pont non chargé, réaction la plus faible
        r["K"], r["K_origine"] = d["mu"] * d["moteurs"] * float(Qc.min()), f"μ × {d['moteurs']:g} galets × Qr,min"
    r["ls"] = (r["xi1"] - 0.5) * portee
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
    """Tous les états des groupes 1 à 6, chariot d'un côté puis de l'autre, dans tous les sens des efforts horizontaux. L'accélération des groupes 1 à 4 et le crabe du groupe 5 ne se cumulent pas."""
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

    def charges(self, cas: str, file: int, s: float, V: float, T: float, L: float, **quoi) -> list[ChargeBarre]:
        barre, x = self.ou(file, s)
        F = np.array([0.0, 0.0, -V]) + T * self.t + L * self.u
        return [ChargeBarre(cas=cas, barre=barre, genre="ponctuelle", direction=k, q1=float(v), a=round(x, 9), **quoi) for k, v in zip("xyz", F, strict=True) if abs(v) > 1e-9]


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
        for g, d in zip(x, x[1:], strict=False):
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
        for g, f in zip(b, b[1:], strict=False):
            L, milieu = f - g, (g + f) / 2
            s += [g + k * L / pas for k in range(pas + 1)]
            for k in range(len(x)):
                s += [g - x[k], g + 0.02 - x[k], f - 0.02 - x[k], milieu - x[k]]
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


def _influence(m: ModeleStructure, v: Voie, stations: list[float], P: dict, M: dict, progres=None) -> Suivi:
    from .resultats import analyser
    from .verification import section_du_catalogue

    x = m.model_copy(deep=True)
    x.options = OptionsAnalyse(excentricites=m.options.excentricites, cisaillement=m.options.cisaillement)
    for b in x.barres:
        b.traction_seule = False
    if any(b.cable for b in x.barres):
        raise DonneesInvalides("Structure à câbles : les positions d'un pont ne se cherchent pas au premier ordre. Placez vous-même les galets.")
    x.phases, x.combinaisons, x.charges_points, x.charges_panneaux, x.surfaces, x.deplacements_imposes, x.equipements, x.seisme, x.fondations, x.independances, x.groupes_charges, x.incompatibles = [], [], [], [], [], [], [], None, [], [], [], []
    cles = [(s, f, k) for s in range(len(stations)) for f in (0, 1) for k in range(3)]
    x.cas = [CasCharge(id=f"u{n}", nature="Exploitation") for n in range(len(cles))]
    x.charges_barres = [c for n, (s, f, k) in enumerate(cles) for c in v.charges(f"u{n}", f, stations[s], *(1.0 if j == k else 0.0 for j in range(3)))]
    r = analyser(x, P, M)
    forme = (len(stations), 2, 3, -1)
    sec = {k: section_du_catalogue(k, P[k]) for k in {b.profil for b in m.barres}}
    par = {b.id: sec[b.profil] for b in m.barres}
    E = r.extremites  # (cas, tronçons, 12)
    blocs, noms, fam = [], [], []

    def ajouter(tab, n, f):
        blocs.append(tab.reshape(*forme)), noms.extend(n), fam.extend([f] * len(n))

    A, Wy, Wz = (np.array([f(par[b].c) for b in r.barres]) for f in (lambda c: c.A / 1e3, lambda c: c.Wely / 1e6, lambda c: c.Welz / 1e6))  # MPa = kN / (mm²/10³) = kN.m / (mm³/10⁶)
    # une barre qui passe sur plusieurs points du modèle est suivie travée par travée
    lieu, compte, connus = [], {}, {p.id for p in m.points}
    for b, c in zip(r.barres, r.connexion, strict=True):
        compte[b] = compte.get(b, 0) + int(b not in compte or r.points[c[0]] in connus)
        lieu.append((b, compte[b]))
    lieu = [b if compte[b] == 1 else f"{b}, travée {k}" for b, k in lieu]
    for bout, signes in ((0, (-1, 1, 1, -1, 1, -1)), (6, (1, -1, -1, 1, -1, 1))):  # efforts sur le bout → efforts intérieurs (resultats, en-tête)
        X = E[:, :, bout:bout + 6] * np.array(signes, float)
        for k, nom, f in ((0, "N", "kN"), (1, "Vy", "kN"), (2, "Vz", "kN"), (3, "Mt", "kN.m"), (4, "My", "kN.m"), (5, "Mz", "kN.m")):
            ajouter(X[:, :, k], [f"{nom} de {b}" for b in lieu], "effort " + f)
        for a, c in itertools.product((1, -1), (1, -1)):  # les quatre coins : ce que donnent ensemble N, My et Mz
            ajouter(X[:, :, 0] / A + a * X[:, :, 4] / Wy + c * X[:, :, 5] / Wz, [f"contrainte de {b}" for b in lieu], "MPa")
    tenus = [k for k, p in enumerate(r.points) if p in {a.point for a in m.appuis}]
    for k, nom, f in ((0, "Rx", "kN"), (1, "Ry", "kN"), (2, "Rz", "kN"), (3, "Mx", "kN.m"), (4, "My", "kN.m"), (5, "Mz", "kN.m")):
        ajouter(r.reactions[:, tenus, k], [f"{nom} de l'appui {r.points[i]}" for i in tenus], "réaction " + f)
    suivis = sorted({int(n) for b, c in zip(r.barres, r.connexion, strict=True) if b in {*v.files[0], *v.files[1]} for n in c})
    for axe, d in (("vertical", np.array([0, 0, 1.0])), ("transversal", v.t), ("longitudinal", v.u)):
        ajouter(r.deplacements[:, suivis, :3] @ d * 1000, [f"déplacement {axe} du rail"] * len(suivis), "mm " + axe)
    suivi = Suivi(np.concatenate(blocs, axis=3), noms, np.array(fam), {s: k for k, s in enumerate(stations)})
    fort = np.abs(suivi.I).max(axis=(0, 1, 2))
    garde = np.zeros(len(noms), bool)  # ce que le pont ne charge presque pas n'a pas à choisir les positions
    for f in set(fam):
        k = suivi.familles == f
        garde |= k & (fort > NEGLIGE / 4 * fort[k].max(initial=0.0)) & (fort > 1e-9)
    return Suivi(suivi.I[..., garde], [n for n, g in zip(noms, garde, strict=True) if g], suivi.familles[garde], suivi.rang)


@dataclass
class _Pont:
    e: Equipement
    d: dict
    a: dict
    x: np.ndarray
    S: np.ndarray  # positions du premier galet
    etats: list[Etat]
    rang: np.ndarray = None  # (positions, galets) → station

    def effet(self, I: np.ndarray, k: int) -> np.ndarray:
        """(positions, grandeurs) sous l'état k."""
        z = self.etats[k]
        r = np.zeros((len(self.S), I.shape[-1]))
        for g in range(len(self.x)):
            for f in (0, 1):
                for q, v in enumerate((z.V[f, g], z.T[f, g], z.L[f, g])):
                    if v:
                        r += v * I[self.rang[:, g], f, q]
        return r


def _extremes(ponts: list[_Pont], I: np.ndarray, nv: int, nh: int, progres=None) -> tuple[np.ndarray, list[list[tuple]]]:
    """Plus grande valeur de chaque grandeur (I signé : appeler aussi avec -I) et l'état qui la donne : ((pont, position, état), …).

    Les ponts gardent leur ordre sur la voie et leur distance. Programmation dynamique de gauche à droite : le meilleur avec les ponts déjà placés, pour chaque nombre d'efforts verticaux et horizontaux comptés. L'optimum est exact sur les positions étudiées."""
    nq = I.shape[-1]
    # table[(v, h)] = liste triée d'abscisses de fin, meilleure valeur cumulée, et comment
    vide = {(0, 0): (np.array([-np.inf]), np.zeros((1, nq)), np.full((1, nq), -1, int))}
    table, memoire = vide, [()]
    fait, total = 0, sum(len(p.etats) for p in ponts)
    for ip, p in enumerate(ponts):
        meilleur: dict[bool, tuple[np.ndarray, np.ndarray]] = {}
        for k, z in enumerate(p.etats):  # meilleur état du pont à chaque position, avec ou sans effort horizontal
            r, h = p.effet(I, k), z.horizontal
            if h not in meilleur:
                meilleur[h] = (r, np.full(r.shape, k))
            else:
                v, q = meilleur[h]
                m = r > v
                v[m], q[m] = r[m], k
            if h:  # le même pont, ses efforts horizontaux laissés de côté
                z0 = Etat(z.groupe, z.nom + ", sans effort horizontal", z.V, np.zeros_like(z.T), np.zeros_like(z.L))
                p.etats.append(z0) if len(ponts) > 1 and not any(np.array_equal(z0.V, y.V) and not y.horizontal for y in p.etats) else None
            fait += 1
            if progres:
                progres(fait, max(total, fait))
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


def _couvrir(V: np.ndarray, haut: np.ndarray, tol: float) -> list[int]:
    """Plus petit choix d'états (glouton) qui donne chaque extrême à la tolérance près. V : (états, grandeurs)."""
    bon = V >= haut - tol * np.abs(haut) - 1e-9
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
        ponts.append(_Pont(e, d, a, a["x"], _stations(v, d, a["x"], pas), etats(d, v.portee, a)))
    pas_moyen = min(float(np.diff(b).min()) for b in v.joints) / pas
    for passage in (1, 2):  # au second, le pas est trois fois plus fin autour des places trouvées
        stations = sorted({round(float(s + g), 6) for p in ponts for s in p.S for g in p.x})
        suivi = _influence(m, v, stations, P, M, progres)
        for p in ponts:
            p.rang = np.array([[suivi.rang[round(float(s + g), 6)] for g in p.x] for s in p.S])
        haut, qui = _extremes(ponts, suivi.I, nv, nh, progres)
        bas, qui_bas = _extremes(ponts, -suivi.I, nv, nh)
        if passage == 1:
            fortes = _fortes(suivi, haut, bas)
            for ip, p in enumerate(ponts):
                places = {s for c, f in zip([*qui, *qui_bas], fortes, strict=True) if f for i, s, _ in c if i == ip}
                p.S = np.array(sorted({*p.S.tolist(), *(round(min(max(float(p.S[s]) + k * pas_moyen / 3, float(p.S[0])), float(p.S[-1])), 6) for s in places for k in (-1, 1))}))
    etudies = sum(len(p.S) * len(p.etats) for p in ponts)
    H = np.concatenate([haut, bas])
    fam, utile = np.concatenate([suivi.familles, suivi.familles]), _fortes(suivi, haut, bas)
    candidats = sorted({c for c, u in zip([*qui, *qui_bas], utile, strict=True) if u and c})
    V = np.zeros((len(candidats), suivi.I.shape[-1]))
    for n, c in enumerate(candidats):
        for ip, s, k in c:
            p, z = ponts[ip], ponts[ip].etats[k]
            for g in range(len(p.x)):
                for f in (0, 1):
                    V[n] += np.array([z.V[f, g], z.T[f, g], z.L[f, g]]) @ suivi.I[p.rang[s, g], f]
    V = np.concatenate([V, -V], axis=1)[:, utile]
    pris = _couvrir(V, H[utile], tol)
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
            nom = f"{p.e.nom or p.e.id} à {nombre(float(p.S[s] - v.debut))} m, {p.etats[z].nom}"
            textes.append(nom)
            for g in range(len(p.x)):
                for f in (0, 1):
                    q = p.etats[z]
                    r.barres += v.charges(i, f, float(p.S[s] + p.x[g]), q.V[f, g], q.T[f, g], q.L[f, g], libelle=f"{p.e.nom or p.e.id}, galet {g + 1} de la file {f + 1}", origine=p.e.origine, source=source(p.e))
        r.cas.append(CasCharge(id=i, nom=" ; ".join(textes)[:400], nature="Exploitation", categorie=PONT, groupe=groupe[:40], origine=f"{NORME}, tableau 2.2 ; {lot[0].origine}"))
        pour = sorted(np.nonzero(gouverne == n)[0], key=lambda q: -float(H[utile][q] / max(1e-9, H[fam == fam[utile][q]].max())))[:4]
        fiche.append({"cas": i, "etat": " ; ".join(textes), "pour": [f"{noms[q]} : {nombre(float(obtenu[q]))}" for q in pour]})
    _butees(r, ponts, v, lot, NORME)
    pire = int(perte.argmax()) if len(perte) else 0
    r.rapport = {
        "positions": [len(p.S) for p in ponts], "etudies": etudies, "grandeurs": int(utile.sum()), "retenus": len(pris), "tolerance": tol, "perte": round(float(perte.max(initial=0.0)), 5), "perte_sur": noms[pire] if len(perte) else "", "etats": fiche,
        "ponts": [{"id": p.e.id, "Qr_max": [round(float(x), 3) for x in p.a["Qc"] + p.a["Qh"]], "Qr_min": [round(float(x), 3) for x in p.a["Qc"]], **{k: round(float(p.a[k]), 4) for k in ("phi1", "phi2", "phi3", "phi4", "phi5", "xi1", "xi2", "K", "ls", "HL", "HT1", "HT2", "HT3", "S", "f", "h") if k in p.a},
                   **{k: p.a[k] for k in ("phi2_origine", "K_origine", "S_origine") if k in p.a}} for p in ponts],
        "enveloppe": _enveloppe(suivi, haut, bas, v),
        "hypotheses": [
            f"Positions cherchées au premier ordre, {pas} par travée, plus les places particulières de chaque galet, puis un pas trois fois plus fin autour des places trouvées ; barres en traction seule comptées dans les deux sens pour cette recherche. L'analyse reprend ensuite les états retenus avec toutes ses options.",
            f"{len(pris)} états gardés sur {etudies} étudiés, pour {int(utile.sum())} efforts extrêmes. Plus grande perte mesurée : {nombre(100 * float(perte.max(initial=0.0)))} % (tolérance {nombre(100 * tol)} %). Les efforts sous {nombre(100 * NEGLIGE, 0)} % du plus fort de leur nature ne choisissent pas d'état.",
            f"Ponts comptés ensemble sur cette voie : {nv} pour les efforts verticaux, {nh} pour les efforts horizontaux ({NORME}, tableau 2.3, valeurs recommandées). Chaque pont est pris dans le groupe le plus défavorable." if len(lot) > 1 else "Un seul pont sur cette voie.",
            *(["Marche en crabe (groupe 5) non étudiée : ni guidage, ni effort du constructeur."] if any("S" not in p.a for p in ponts) else []), *(["Décrochement de la charge (groupe 2) non étudié : aucune part donnée."] if any("phi3" not in p.a for p in ponts) else []),
            *(["Choc sur les butées non étudié : vitesse et raideur des tampons non données."] if any(not p.d["raideur_tampon"] for p in ponts) else []),
            "Non traités : fatigue et pression locale des galets (EN 1993-6), torsion due à la hauteur du rail et à l'excentrement du galet, vent hors service (groupe 7), épreuve (groupe 8), basculement. Semelle supérieure seule sous Mz : option de la barre, à cocher par vous."],
    }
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
    for n, nom in enumerate(s.noms):
        if nom.split(", travée")[0] in suivies or "appui" in nom:
            x = r.setdefault(nom, [0.0, 0.0])
            x[0], x[1] = min(x[0], -float(bas[n])), max(x[1], float(haut[n]))
    return [[k, round(a, 3), round(b, 3)] for k, (a, b) in r.items()]


__all__ = ["CHAMPS", "actions", "crabe", "etats", "generer", "voie"]
