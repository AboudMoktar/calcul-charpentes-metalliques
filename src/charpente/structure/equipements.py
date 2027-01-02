"""Équipements industriels : machines, cuves et réservoirs, lignes de tuyauterie, ponts roulants (structure.ponts).

Un équipement appartient au modèle central. Ses données, prises dans le document du constructeur, produisent des cas, des groupes et des charges ordinaires : l'analyse, les combinaisons,
la descente de charges et les vérifications les lisent comme les autres. Rien ne s'additionne à côté.

Une donnée absente arrête la génération et elle est nommée : aucune valeur n'est proposée à sa place. Si l'équipement, ses appuis ou ses charges changent ensuite, l'analyse est bloquée jusqu'à une nouvelle génération.

Répartition sur les appuis : équipement rigide sur des appuis de même raideur. Les réactions suivent alors un plan, comme dans un groupe de boulons ; l'hypothèse est écrite dans le compte rendu.
Le constructeur peut donner d'autres parts : elles passent avant."""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass, field

import numpy as np

from ..domaine.erreurs import DonneesInvalides
from .combinaisons import PSI
from .modele import Attache, CasCharge, ChargeBarre, ChargePoint, Equipement, GroupeCharges, ModeleStructure

GENRES = {"pont": "Pont roulant", "machine": "Machine", "cuve": "Cuve ou réservoir", "tuyauterie": "Ligne de tuyauterie"}
PREFIXES = {"pont": "PR", "machine": "MA", "cuve": "CU", "tuyauterie": "TU"}


@dataclass(frozen=True)
class Champ:
    nom: str
    unite: str = ""
    requis: bool = False
    mini: float | None = None
    maxi: float | None = None
    choix: tuple = ()  # (valeur, texte)
    aide: str = ""
    genre: str = "nombre"  # nombre, choix, texte, oui


_CATEGORIES = tuple((k, k) for k in PSI if k[:2] in ("A ", "B ", "C ", "D ", "E "))
_DIM = {"longueur": Champ("Longueur hors tout", "m", mini=0), "largeur": Champ("Largeur hors tout", "m", mini=0), "hauteur": Champ("Hauteur hors tout", "m", mini=0)}
_PARTS = Champ("Parts des appuis données par le constructeur", "%", genre="texte", aide="Une par appui, dans l'ordre, séparées par des points-virgules. Vide : équipement rigide sur des appuis de même raideur.")

CHAMPS: dict[str, dict[str, Champ]] = {
    "machine": {
        "poids": Champ("Poids à vide", "kN", True, 0), "charge": Champ("Charge de service verticale (matière, outillage)", "kN", mini=0),
        "categorie": Champ("Catégorie EN 1990 des actions variables", genre="choix", choix=_CATEGORIES, aide="Demandée si la machine a une charge de service ou un effort de fonctionnement."),
        "Fz": Champ("Effort vertical de fonctionnement, vers le bas", "kN", mini=0), "Fx": Champ("Effort horizontal de fonctionnement selon X", "kN", mini=0), "Fy": Champ("Effort horizontal de fonctionnement selon Y", "kN", mini=0),
        "phi": Champ("Coefficient dynamique des efforts de fonctionnement", mini=1, maxi=10, aide="Donné par le constructeur. Obligatoire avec un effort de fonctionnement : 1 si ses valeurs comprennent déjà l'effet dynamique."),
        "hauteur_G": Champ("Hauteur des efforts horizontaux au-dessus des appuis", "m"), "ex": Champ("Décalage du centre de gravité selon X", "m"), "ey": Champ("Décalage du centre de gravité selon Y", "m"),
        "frequence": Champ("Fréquence d'excitation", "Hz", mini=0, aide="Comparée aux modes propres de la structure. L'amplitude des vibrations n'est pas calculée."), "parts": _PARTS, **_DIM},
    "cuve": {
        "poids_vide": Champ("Poids à vide, équipements compris", "kN", True, 0), "forme": Champ("Forme", genre="choix", choix=(("", "Volume donné"), ("vertical", "Cylindre vertical"), ("horizontal", "Cylindre horizontal"), ("rectangle", "Parallélépipède"))),
        "volume": Champ("Volume du contenu au niveau maximal", "m³", mini=0, aide="Demandé si la forme n'est pas décrite."), "diametre": Champ("Diamètre intérieur", "m", mini=0), "longueur_int": Champ("Longueur intérieure", "m", mini=0), "largeur_int": Champ("Largeur intérieure", "m", mini=0),
        "niveau": Champ("Hauteur maximale du contenu", "m", mini=0), "densite": Champ("Poids volumique du contenu", "kN/m³", True, 0, 120), "epreuve": Champ("Épreuve à l'eau", genre="oui", aide="Ajoute un cas exclusif du produit, à 10 kN/m³ (EN 1991-1-1, tableau A.10)."),
        "charge": Champ("Exploitation des passerelles portées par la cuve", "kN", mini=0), "categorie": Champ("Catégorie EN 1990 de cette exploitation", genre="choix", choix=_CATEGORIES),
        "Hx": Champ("Effort horizontal selon X, cuve pleine", "kN", mini=0, aide="Vent, mélangeur, raccordement… donné par le constructeur. Aucune poussée n'est calculée ici."), "Hy": Champ("Effort horizontal selon Y, cuve pleine", "kN", mini=0),
        "hauteur_G": Champ("Hauteur des efforts horizontaux au-dessus des appuis", "m"), "ex": Champ("Décalage du centre de gravité selon X", "m"), "ey": Champ("Décalage du centre de gravité selon Y", "m"), "parts": _PARTS, **_DIM},
    "tuyauterie": {
        "De": Champ("Diamètre extérieur", "mm", mini=0), "ep": Champ("Épaisseur", "mm", mini=0), "gamma_tube": Champ("Poids volumique du tube", "kN/m³", mini=0, maxi=120), "g_tube": Champ("Poids du tube, s'il est donné par mètre", "kN/m", mini=0),
        "gamma_fluide": Champ("Poids volumique du fluide", "kN/m³", mini=0, maxi=120), "ep_iso": Champ("Épaisseur de l'isolation", "mm", mini=0), "gamma_iso": Champ("Poids volumique de l'isolation", "kN/m³", mini=0, maxi=40), "g_tole": Champ("Tôle de protection et accessoires", "kN/m", mini=0),
        "abscisses": Champ("Position des supports le long du tuyau", "m", genre="texte", aide="Une par support, dans l'ordre, séparées par des points-virgules. Vide : distances entre les points d'appui du modèle."),
        "debord_i": Champ("Porte-à-faux avant le premier support", "m", mini=0), "debord_j": Champ("Porte-à-faux après le dernier support", "m", mini=0),
        "pieces": Champ("Vannes et pièces lourdes", "m : kN", genre="texte", aide="Position depuis le premier support, puis poids : 2,5 : 1,2 ; 7 : 0,8"),
        "report": Champ("Report sur les supports", genre="choix", choix=(("continu", "Tuyau continu sur appuis"), ("isostatique", "Travées indépendantes"))), "epreuve": Champ("Épreuve à l'eau", genre="oui", aide="Ajoute un cas exclusif du fluide, à 10 kN/m³."),
        "mu": Champ("Coefficient de frottement des supports glissants", mini=0, maxi=1, aide="Donné par le fabricant des supports. Vide : aucun effort de dilatation n'est appliqué, et c'est écrit."),
        "fixe": Champ("Rang du support fixe", mini=1, aide="1 pour le premier. Les frottements des autres supports s'y équilibrent, dans le tuyau."), "F_fixe": Champ("Effort sur le support fixe, donné par l'étude de flexibilité", "kN", mini=0)},
}


@dataclass
class Resultat:
    """Ce qu'un équipement ajoute au modèle."""

    cas: list[CasCharge] = field(default_factory=list)
    groupes: list[GroupeCharges] = field(default_factory=list)
    points: list[ChargePoint] = field(default_factory=list)
    barres: list[ChargeBarre] = field(default_factory=list)
    rapport: dict = field(default_factory=dict)


def source(e: Equipement) -> str:
    return f"Équipement {e.id}"


def nombre(v: float, n: int = 2) -> str:
    return f"{v:.{n}f}".rstrip("0").rstrip(".").replace(".", ",") or "0"


def suite(texte, quoi: str) -> list[float]:
    """« 0 ; 2,5 ; 5 » → nombres."""
    try:
        return [float(x.replace(",", ".")) for x in str(texte).split(";") if x.strip()]
    except ValueError:
        raise DonneesInvalides(f"{quoi} : des nombres séparés par des points-virgules sont attendus.") from None


# ------------------------------------------------------------------ données


def champs(genre: str) -> dict[str, Champ]:
    if genre == "pont":
        from .ponts import CHAMPS as P

        return P
    return CHAMPS[genre]


def defauts(genre: str, donnees: dict) -> list[str]:
    """Ce qui manque ou ne tient pas dans les données d'un équipement. Aucune valeur n'est proposée."""
    C, pb = champs(genre), []
    for k, v in donnees.items():
        if k not in C:
            pb.append(f"donnée inconnue : {k}")
            continue
        c = C[k]
        if v is None or v == "":
            continue
        if c.genre == "nombre":
            if isinstance(v, (str, bool)):
                pb.append(f"{c.nom} : un nombre est attendu")
            elif c.mini is not None and v < c.mini or c.maxi is not None and v > c.maxi:
                bornes = " et ".join(x for x in (f"au moins {nombre(c.mini)}" if c.mini is not None else "", f"au plus {nombre(c.maxi)}" if c.maxi is not None else "") if x)
                pb.append(f"{c.nom} : {bornes} {c.unite}".strip())
        elif c.genre == "choix" and v not in {x for x, _ in c.choix}:
            pb.append(f"{c.nom} : choix inconnu")
    val = lambda k: donnees.get(k) not in (None, "", False, 0)  # noqa: E731
    exige = lambda oui, *ks: pb.extend(f"{C[k].nom} ({C[k].unite})" if C[k].unite else C[k].nom for k in ks if oui and donnees.get(k) in (None, ""))  # noqa: E731
    exige(True, *(k for k, c in C.items() if c.requis))
    if genre == "machine":
        marche = val("Fx") or val("Fy") or val("Fz")
        exige(marche, "phi")
        exige(marche or val("charge"), "categorie")
        exige(val("Fx") or val("Fy"), "hauteur_G")
    elif genre == "cuve":
        f = donnees.get("forme") or ""
        exige(not f, "volume")
        exige(bool(f), "niveau")
        exige(f in ("vertical", "horizontal"), "diametre")
        exige(f in ("horizontal", "rectangle"), "longueur_int")
        exige(f == "rectangle", "largeur_int")
        exige(val("charge"), "categorie")
        exige(val("Hx") or val("Hy"), "hauteur_G")
    elif genre == "tuyauterie":
        if not val("g_tube"):
            exige(True, "De", "ep", "gamma_tube")
        exige(val("gamma_fluide") or donnees.get("epreuve") or val("ep_iso"), "De", "ep")
        exige(val("ep_iso"), "gamma_iso")
        exige(True, "report")
        exige(val("F_fixe"), "fixe")
    elif genre == "pont":
        from .ponts import defauts as du_pont

        pb += du_pont(donnees, exige)
    return list(dict.fromkeys(pb))


def lire(e: Equipement) -> dict:
    """Données complètes, ou erreur qui nomme ce qui manque."""
    pb = defauts(e.genre, e.donnees)
    if not e.origine.strip():
        pb.append("document d'origine")
    if pb:
        raise DonneesInvalides(f"{e.id} : données manquantes ou refusées : " + " ; ".join(pb) + ".")
    return {k: e.donnees.get(k) for k in champs(e.genre)}


# ------------------------------------------------------------------ appuis et réactions


def position(m: ModeleStructure, a: Attache) -> np.ndarray:
    if a.point:
        return np.array(m.point(a.point).xyz, float)
    b = m.barre(a.barre)
    A, B = np.array(m.point(b.i).xyz, float), np.array(m.point(b.j).xyz, float)
    L = float(np.linalg.norm(B - A))
    if a.x > L + 1e-3:
        raise DonneesInvalides(f"Appui hors de la barre {a.barre}, longue de {nombre(L, 3)} m.")
    return A + (B - A) * min(a.x, L) / L


def reactions(P: np.ndarray, F, G, parts: list[float] | None = None) -> np.ndarray:
    """(appuis, 3) efforts transmis à chaque appui par un équipement rigide. P : positions (n, 3). F : effort (kN), appliqué en G.

    Vertical : plan a + b·x + c·y, seul à équilibrer l'effort et ses deux moments avec des appuis de même raideur. Horizontal : parts égales, et couple de torsion proportionnel à la distance au centre.
    parts : fractions données par le constructeur, pour l'effort centré ; les moments restent équilibrés par le plan."""
    n, F, G = len(P), np.asarray(F, float), np.asarray(G, float)
    w = np.full(n, 1 / n) if parts is None else np.asarray(parts, float)
    c, d, petit = P.mean(axis=0), P - P.mean(axis=0), 1e-9 * max(1.0, np.abs(F).max())
    R = np.outer(w, F)
    reste = lambda: np.cross(G - c, F) - np.cross(d, R).sum(axis=0)  # moment encore à équilibrer, hauteur réelle de chaque appui comprise  # noqa: E731
    if abs(Mz := reste()[2]) > petit:
        r2 = float((d[:, :2] ** 2).sum())
        if r2 < 1e-9:
            raise DonneesInvalides("Un seul appui ne peut pas équilibrer un effort horizontal décalé.")
        R[:, 0] -= Mz * d[:, 1] / r2
        R[:, 1] += Mz * d[:, 0] / r2
    M = reste()
    besoin = np.array([-M[1], M[0]])  # Σ x·Rz = -My, Σ y·Rz = Mx
    if np.abs(besoin).max() > petit:
        val, vec = np.linalg.eigh(d[:, :2].T @ d[:, :2])
        k, plat = vec.T @ besoin, val < 1e-6 * max(1e-9, val.max())
        if val.max() < 1e-9 or np.abs(k[plat]).max(initial=0.0) > 1e-6 * max(1.0, np.abs(F).max()):
            raise DonneesInvalides("Les appuis de l'équipement sont alignés ou confondus : ils ne peuvent pas équilibrer un effort décalé ou en hauteur. Ajoutez un appui en dehors de la ligne.")
        R[:, 2] += d[:, :2] @ (vec @ np.where(plat, 0.0, k / np.where(plat, 1.0, val)))
    return R


def _parts(d: dict, n: int) -> list[float] | None:
    if not d.get("parts"):
        return None
    x = suite(d["parts"], "Parts des appuis")
    if len(x) != n or abs(sum(x) - 100) > 0.5 or min(x) < 0:
        raise DonneesInvalides(f"Parts des appuis : {n} valeurs positives dont la somme fait 100 % sont attendues.")
    return [v / sum(x) for v in x]


def _poser(r: Resultat, e: Equipement, cas: str, R: np.ndarray, libelle: str) -> None:
    for a, f in zip(e.attaches, R, strict=True):
        f = [round(float(v), 6) + 0.0 for v in f]
        if not any(f):
            continue
        if a.point:
            r.points.append(ChargePoint(cas=cas, point=a.point, fx=f[0], fy=f[1], fz=f[2], libelle=libelle, origine=e.origine, source=source(e)))
        else:
            r.barres += [ChargeBarre(cas=cas, barre=a.barre, genre="ponctuelle", direction=k, q1=v, a=a.x, libelle=libelle, origine=e.origine, source=source(e)) for k, v in zip("xyz", f, strict=True) if v]


class _Pose:
    """Équipement posé sur ses appuis : chaque cas est une résultante appliquée au même endroit."""

    def __init__(self, m: ModeleStructure, e: Equipement, d: dict):
        if not e.attaches:
            raise DonneesInvalides(f"{e.id} : indiquez ses appuis.")
        self.e, self.r = e, Resultat()
        self.P = np.array([position(m, a) for a in e.attaches])
        self.parts = _parts(d, len(self.P))
        c = self.P.mean(axis=0) if self.parts is None else np.array(self.parts) @ self.P
        self.G = c + [d.get("ex") or 0.0, d.get("ey") or 0.0, 0.0]
        self.r.rapport = {"reactions": {}, "hypotheses": [f"{len(self.P)} appuis. " + ("Parts données par le constructeur." if self.parts else "Équipement rigide, appuis de même raideur : la raideur réelle des poutres peut changer la répartition.")]}

    def cas(self, suffixe: str, nom: str, nature: str, F, h: float = 0.0, **k) -> str:
        i = f"{self.e.id}_{suffixe}"
        self.r.cas.append(CasCharge(id=i, nom=f"{self.e.nom or self.e.id}, {nom}", nature=nature, origine=self.e.origine, **k))
        R = reactions(self.P, F, self.G + [0, 0, h], self.parts)
        _poser(self.r, self.e, i, R, f"{self.e.nom or self.e.id} : {nom}")
        self.r.rapport["reactions"][i] = [[round(float(v), 3) for v in x] for x in R]
        return i

    def permanent(self, poids: float, nom: str = "poids à vide") -> None:
        if poids:
            self.cas("G", nom, "Permanente", [0, 0, -poids], famille="Équipements permanents", source_distincte=True)

    def groupe(self, suffixe: str, mode: str) -> str:
        nom = f"{self.e.id} {suffixe}".strip()
        self.r.groupes.append(GroupeCharges(nom=nom, mode=mode, distincte=True))
        return nom


def _machine(m: ModeleStructure, e: Equipement, d: dict) -> Resultat:
    p = _Pose(m, e, d)
    p.permanent(d["poids"])
    if d["charge"]:
        p.cas("Q", "charge de service", "Exploitation", [0, 0, -d["charge"]], categorie=d["categorie"], groupe=p.groupe("service", "ensemble"))
    Fx, Fy, Fz = (d[k] or 0.0 for k in ("Fx", "Fy", "Fz"))
    if Fx or Fy or Fz:
        phi, h = d["phi"], d["hauteur_G"] or 0.0
        sens = [(s, x * phi, y * phi) for s, x, y in (("+X", Fx, 0), ("-X", -Fx, 0), ("+Y", 0, Fy), ("-Y", 0, -Fy)) if x or y] or [("", 0.0, 0.0)]
        g = p.groupe("marche", "un_seul")
        for s, x, y in sens:
            p.cas("D" + s.replace("+", "p").replace("-", "n"), "en marche" + (f", {s}" if s else ""), "Exploitation", [x, y, -Fz * phi], h, categorie=d["categorie"], groupe=g)
        p.r.rapport["hypotheses"].append(f"Efforts de fonctionnement multipliés par φ = {nombre(phi, 3)}, un sens horizontal à la fois.")
    else:
        p.r.rapport["hypotheses"].append("Aucun effort de fonctionnement donné : aucun n'est appliqué.")
    p.r.rapport["hypotheses"].append("Vibrations : " + (f"excitation à {nombre(d['frequence'])} Hz, à comparer aux modes propres (Options, modes). L'amplitude n'est pas calculée." if d["frequence"] else "non étudiées, aucune fréquence donnée."))
    return p.r


def volume(d: dict, niveau: float | None = None) -> float:
    """m³ sous le niveau donné."""
    f, h = d.get("forme") or "", d.get("niveau") if niveau is None else niveau
    if not f:
        return d["volume"] * (1.0 if niveau is None or not d.get("niveau") else niveau / d["niveau"])
    if f == "vertical":
        return math.pi * d["diametre"] ** 2 / 4 * h
    if f == "rectangle":
        return d["longueur_int"] * d["largeur_int"] * h
    R = d["diametre"] / 2
    if h > 2 * R + 1e-9:
        raise DonneesInvalides("Le niveau dépasse le diamètre du cylindre horizontal.")
    h = min(h, 2 * R)
    return d["longueur_int"] * (R * R * math.acos(1 - h / R) - (R - h) * math.sqrt(max(0.0, 2 * R * h - h * h)))


def _cuve(m: ModeleStructure, e: Equipement, d: dict) -> Resultat:
    p = _Pose(m, e, d)
    V, h = volume(d), d["hauteur_G"] or 0.0
    p.permanent(d["poids_vide"])
    W = V * d["densite"]
    g = p.groupe("contenu", "un_seul")
    plein = p.cas("Q", "pleine", "Exploitation", [0, 0, -W], categorie="E : stockage", groupe=g)
    if d["epreuve"]:
        p.cas("E", "épreuve à l'eau", "Exploitation", [0, 0, -10.0 * V], categorie="E : stockage", groupe=g)
    if d["charge"]:
        p.cas("P", "passerelles", "Exploitation", [0, 0, -d["charge"]], categorie=d["categorie"], groupe=p.groupe("passerelles", "ensemble"))
    sens = [(s, x, y) for s, x, y in (("pX", d["Hx"], 0), ("nX", -(d["Hx"] or 0), 0), ("pY", 0, d["Hy"]), ("nY", 0, -(d["Hy"] or 0))) if x or y]
    if sens:
        g = p.groupe("poussée", "un_seul")
        for s, x, y in sens:
            p.cas(f"H{s}", f"effort horizontal {'+' if s[0] == 'p' else '-'}{s[1]}", "Exploitation", [x, y, 0], h, categorie="E : stockage", groupe=g, avec=plein)
    p.r.rapport |= {"volume": round(V, 4), "contenu": round(W, 3)}
    p.r.rapport["hypotheses"] += [f"Contenu : {nombre(V, 3)} m³ × {nombre(d['densite'])} kN/m³ = {nombre(W)} kN. Cuve vide, pleine" + (" ou en épreuve" if d["epreuve"] else "") + " : les combinaisons prennent le plus défavorable. Un remplissage partiel centré donne des réactions comprises entre les deux.",
                                  "Aucun effort horizontal donné : aucun n'est appliqué. Ballottement et séisme du liquide non calculés." if not sens else "Efforts horizontaux donnés par le constructeur, cuve pleine. Ballottement et séisme du liquide non calculés.",
                                  "γQ et ψ : ceux de l'annexe nationale, catégorie E. Les coefficients réduits propres aux réservoirs (EN 1991-4, annexe B) ne sont pas appliqués."]
    return p.r


def poutre_continue(x: list[float], q: float, debords: tuple[float, float] = (0.0, 0.0), pieces=(), isostatique: bool = False) -> np.ndarray:
    """Réactions (positives vers le haut) d'un tuyau de raideur constante sur appuis simples aux abscisses x, sous q (kN/m) et des poids isolés (abscisse, kN)."""
    x0, x1 = x[0] - debords[0], x[-1] + debords[1]
    if any(not x0 - 1e-9 <= a <= x1 + 1e-9 for a, _ in pieces):
        raise DonneesInvalides("Une pièce lourde est placée hors du tuyau.")
    if isostatique or len(x) < 3:
        if len(x) == 1:
            return np.array([q * (x1 - x0) + sum(p for _, p in pieces)])
        R = np.zeros(len(x))
        bornes = [x0, *x[1:-1], x1]
        for k in range(len(x) - 1):
            a, b, L = bornes[k], bornes[k + 1], x[k + 1] - x[k]
            forces = [((a + b) / 2, q * (b - a)), *((c, p) for c, p in pieces if a <= c < b or k == len(x) - 2 and c >= b - 1e-9)]
            for c, p in forces:
                R[k] += p * (x[k + 1] - c) / L
                R[k + 1] += p * (c - x[k]) / L
        return R
    n = sorted({round(v, 9) for v in (x0, x1, *x, *(a for a, _ in pieces))})
    K, F = np.zeros((2 * len(n), 2 * len(n))), np.zeros(2 * len(n))
    for k in range(len(n) - 1):
        L = n[k + 1] - n[k]
        i = slice(2 * k, 2 * k + 4)
        K[i, i] += np.array([[12, 6 * L, -12, 6 * L], [6 * L, 4 * L * L, -6 * L, 2 * L * L], [-12, -6 * L, 12, -6 * L], [6 * L, 2 * L * L, -6 * L, 4 * L * L]]) / L**3
        F[i] -= q * np.array([L / 2, L * L / 12, L / 2, -L * L / 12])
    for a, p in pieces:
        F[2 * n.index(round(a, 9))] -= p
    tenus = [2 * n.index(round(v, 9)) for v in x]
    libres = [k for k in range(len(F)) if k not in tenus]
    u = np.zeros(len(F))
    u[libres] = np.linalg.solve(K[np.ix_(libres, libres)], F[libres])
    return (K @ u - F)[tenus]


def _pieces(texte) -> list[tuple[float, float]]:
    r = []
    for x in str(texte or "").split(";"):
        if x.strip():
            try:
                a, p = (float(v.replace(",", ".")) for v in x.split(":"))
            except ValueError:
                raise DonneesInvalides("Pièces lourdes : écrivez position : poids, séparées par des points-virgules. Exemple : 2,5 : 1,2 ; 7 : 0,8") from None
            r.append((a, p))
    return r


def _tuyauterie(m: ModeleStructure, e: Equipement, d: dict) -> Resultat:
    if len(e.attaches) < 2:
        raise DonneesInvalides(f"{e.id} : une ligne de tuyauterie a deux supports au moins.")
    P = np.array([position(m, a) for a in e.attaches])
    pas = np.linalg.norm(np.diff(P, axis=0), axis=1)
    x = suite(d["abscisses"], "Position des supports") if d["abscisses"] else [0.0, *np.cumsum(pas).tolist()]
    if len(x) != len(P) or any(b - a < 0.01 for a, b in zip(x, x[1:], strict=False)):
        raise DonneesInvalides(f"{e.id} : une abscisse croissante par support est attendue, {len(P)} ici.")
    x = [v - x[0] for v in x]
    De, ep, g_iso = (d["De"] or 0) / 1000, (d["ep"] or 0) / 1000, 0.0
    if De and 2 * ep >= De:
        raise DonneesInvalides(f"{e.id} : l'épaisseur dépasse le rayon du tube.")
    tube = d["g_tube"] or math.pi * (De - ep) * ep * d["gamma_tube"]
    if d["ep_iso"]:
        i = d["ep_iso"] / 1000
        g_iso = math.pi * (De + i) * i * d["gamma_iso"]
    creux = math.pi * (De - 2 * ep) ** 2 / 4
    G, Q, E = tube + g_iso + (d["g_tole"] or 0), creux * (d["gamma_fluide"] or 0), creux * 10.0 if d["epreuve"] else 0.0
    iso = d["report"] == "isostatique"
    f = lambda q, pieces=(): poutre_continue(x, q, (d["debord_i"] or 0, d["debord_j"] or 0), pieces, iso)  # noqa: E731
    r, nom = Resultat(rapport={"reactions": {}}), e.nom or e.id

    def cas(suffixe, quoi, nature, R, **k):
        i = f"{e.id}_{suffixe}"
        r.cas.append(CasCharge(id=i, nom=f"{nom}, {quoi}", nature=nature, origine=e.origine, **k))
        _poser(r, e, i, R, f"{nom} : {quoi}")
        r.rapport["reactions"][i] = [[round(float(v), 3) for v in y] for y in R]
        return i

    bas = lambda R: np.outer(R, [0, 0, -1.0])  # noqa: E731
    RG = f(G, _pieces(d["pieces"]))
    cas("G", "tuyau, isolation et pièces", "Permanente", bas(RG), famille="Réseaux", source_distincte=True)
    if Q or E:
        r.groupes.append(GroupeCharges(nom=f"{e.id} contenu", mode="un_seul", distincte=True))
    if Q:
        cas("Q", "fluide", "Exploitation", bas(f(Q)), categorie="E : stockage", groupe=f"{e.id} contenu")
    if E:
        cas("E", "épreuve à l'eau", "Exploitation", bas(f(E)), categorie="E : stockage", groupe=f"{e.id} contenu")
    u = (P[-1] - P[0]) / np.linalg.norm(P[-1] - P[0])
    dila = "aucun effort de dilatation : le coefficient de frottement n'est pas donné."
    fixe = int(d["fixe"]) - 1 if d["fixe"] else None
    if fixe is not None and fixe >= len(P):
        raise DonneesInvalides(f"{e.id} : le support fixe porte le rang {fixe + 1}, et il y a {len(P)} supports.")
    if d["mu"] or d["F_fixe"]:
        T = (d["mu"] or 0) * np.abs(RG + (f(Q) if Q else 0))  # frottement au plus fort : tuyau plein
        sens = np.array([0.0 if k == fixe else 1.0 if fixe is None or k > fixe else -1.0 for k in range(len(P))])  # le tuyau s'allonge à partir du support fixe
        H = T * sens
        if fixe is not None:
            H[fixe] = d["F_fixe"] if d["F_fixe"] else -H.sum()
        r.groupes.append(GroupeCharges(nom=f"{e.id} dilatation", mode="un_seul", distincte=True))
        for s, k in (("Tp", 1.0), ("Tn", -1.0)):
            cas(s, "dilatation" if k > 0 else "retrait", "Thermique", np.outer(k * H, u), categorie="Température (hors incendie)", groupe=f"{e.id} dilatation")
        dila = (f"frottement μ = {nombre(d['mu'] or 0, 3)} sur les supports, tuyau plein, dans les deux sens ; " + ("support fixe chargé de l'effort donné." if d["F_fixe"] else "support fixe en équilibre avec les autres." if fixe is not None else "aucun support fixe indiqué : tous les frottements dans le même sens, ce qui majore."))
    r.rapport |= {"G": round(G, 4), "Q": round(Q, 4), "E": round(E, 4), "hypotheses": [
        f"Poids par mètre : tube {nombre(tube, 3)}, isolation {nombre(g_iso, 3)}, tôle {nombre(d['g_tole'] or 0, 3)}, fluide {nombre(Q, 3)} kN/m.",
        "Tuyau continu de raideur constante sur appuis de niveau." if not iso else "Travées indépendantes.", f"Dilatation : {dila}", "Coups de bélier, poussée des coudes et vibrations du fluide : non calculés, à donner en charges ponctuelles."]}
    return r


# ------------------------------------------------------------------ génération, mise à jour


def _ferme(m: ModeleStructure, e: Equipement) -> str:
    """Empreinte des données, des appuis et des charges en place : tout ce qui doit rester en accord."""
    barres = {b.id: b for b in m.barres}
    lieux = []
    for i in dict.fromkeys([*(a.barre for a in e.attaches if a.barre), *(b for v in e.voies for b in v)]):
        b = barres.get(i)
        lieux.append([i, *([m.point(p).xyz for p in (b.i, b.j)] if b else ["absente"])])
    pts = {p.id: p.xyz for p in m.points}
    lieux += [[a.point, pts.get(a.point, "absent")] for a in e.attaches if a.point]
    s = sources(m, e)
    etiquettes = {"libelle", "origine", "source"}
    charges = sorted(json.dumps(c.model_dump(mode="json", exclude=etiquettes), sort_keys=True) for c in [*m.charges_points, *m.charges_barres] if c.source in s)
    liens = [x.model_dump(mode="json", include={"id", "genre", "donnees", "attaches", "voies"}) for x in compagnons(m, e)]
    return hashlib.sha256(json.dumps([liens, lieux, charges], sort_keys=True).encode()).hexdigest()


def ossature(m: ModeleStructure) -> dict[str, str]:
    """Empreintes de ce qui a servi à choisir les positions d'un pont : « liaisons » (points, barres, appuis, abouts) et « profils » (sections, nuances, charges permanentes)."""
    h = lambda x: hashlib.sha256(json.dumps(x, sort_keys=True).encode()).hexdigest()  # noqa: E731
    perm = {c.id for c in m.cas if c.nature == "Permanente"}
    return {"liaisons": h([sorted([p.id, *map(float, p.xyz)] for p in m.points), sorted([b.id, b.i, b.j, b.angle, b.relache_i, b.relache_j, b.raideur_i, b.raideur_j, b.traction_seule, b.cable] for b in m.barres), sorted([a.point, a.bloques, a.ressorts] for a in m.appuis)]),
            "profils": h([sorted([b.id, b.profil, b.materiau] for b in m.barres), sorted(json.dumps(c.model_dump(mode="json", exclude={"libelle", "origine", "source"}), sort_keys=True) for c in [*m.charges_points, *m.charges_barres] if c.cas in perm)])}


def compagnons(m: ModeleStructure, e: Equipement) -> list[Equipement]:
    """Ponts de la même voie : leurs positions sont cherchées ensemble."""
    return [x for x in m.equipements if x.genre == "pont" and {*map(tuple, x.voies)} == {*map(tuple, e.voies)}] if e.genre == "pont" else [e]


def sources(m: ModeleStructure, e: Equipement) -> set[str]:
    return {source(x) for x in compagnons(m, e)}


def perime(m: ModeleStructure, e: Equipement) -> bool:
    try:
        o = e.rapport.get("ossature")
        return not e.empreinte or e.empreinte != _ferme(m, e) or bool(o) and o["liaisons"] != ossature(m)["liaisons"] or any([b, m.barre(b).profil, m.barre(b).angle] != [b, p, a] for b, p, a in e.rapport.get("torsion", ()))  # le bras de levier du rail dépend de la hauteur du profil
    except DonneesInvalides:
        return True


FIGE = "le couple que le rail donne à la poutre dépend de la hauteur du profilé. Choisissez-en un vous-même, générez de nouveau les charges du pont, puis relancez l'analyse"


def rails_tordus(m: ModeleStructure) -> set[str]:
    """Poutres de roulement dont les couples posés dépendent de leur profilé : en changer périme les charges du pont."""
    return {b for e in m.equipements for b, *_ in e.rapport.get("torsion", ())}


def perimes(m: ModeleStructure) -> list[str]:
    """Équipements dont les charges posées ne sont plus celles de leurs données."""
    return [e.id for e in m.equipements if perime(m, e)]


def constats(m: ModeleStructure) -> list[tuple[str, str]]:
    """(niveau, texte) pour le contrôle avant analyse."""
    r = []
    for e in m.equipements:
        if perime(m, e):
            r.append(("bloquant", f"Équipement {e.id} : " + ("ses charges ne sont pas encore générées." if not e.empreinte else "ses données, ses charges, les barres ou les appuis de la structure ont changé depuis leur génération." if e.genre == "pont" else "ses données, ses appuis ou ses charges ont changé depuis leur génération.") + " Générez-les dans l'écran Équipements."))
            continue
        if e.genre == "pont" and (o := e.rapport.get("ossature", {})).get("profils") != ossature(m)["profils"]:
            r.append(("avertissement", f"Équipement {e.id} : " + ("les profilés ou les charges permanentes ont changé depuis que les positions du pont ont été choisies." if o else "les positions du pont viennent d'une version antérieure, qui n'enregistrait pas la structure employée.") + " Dans une ossature hyperstatique, un effort plus fort peut manquer. Générez de nouveau ses charges une fois les profilés arrêtés."))
        if e.genre == "pont" and not e.rapport.get("second_ordre", {}).get("etudie") and (m.options.second_ordre or m.options.grands_deplacements or any(b.traction_seule for b in m.barres)):
            pourquoi = e.rapport.get("second_ordre", {}).get("pourquoi")
            r.append(("avertissement", f"Équipement {e.id} : les positions du pont ont été choisies au premier ordre, sans les options d'analyse actuelles (second ordre, barres en traction seule). Un effort plus fort peut manquer. " + (f"Motif : {pourquoi}." if pourquoi else "Générez de nouveau ses charges dans l'écran Équipements.")))
        if not e.verifie:
            r.append(("avertissement", f"Équipement {e.id} : ses données n'ont pas été comparées au document du constructeur par une personne désignée."))
    perdues = {c.source for c in [*m.charges_points, *m.charges_barres] if c.source.startswith("Équipement ")} - {source(e) for e in m.equipements}
    r += [("bloquant", f"Des charges viennent de l'« {s} », qui n'est plus dans le modèle.") for s in sorted(perdues)]
    return r


def retirer_charges(m: ModeleStructure, e: Equipement, garder: frozenset | set = frozenset()) -> None:
    """Retire les charges et les cas produits par cet équipement (et par les ponts de la même voie)."""
    s, prefixes = sources(m, e), tuple(f"{x.id}_" for x in compagnons(m, e))
    siens = {c.cas for c in [*m.charges_points, *m.charges_barres] if c.source in s} | {c for x in compagnons(m, e) for c in x.rapport.get("cas", ())}
    m.charges_points = [c for c in m.charges_points if c.source not in s]
    m.charges_barres = [c for c in m.charges_barres if c.source not in s]
    for c in siens - set(garder):
        if c.startswith(prefixes):
            m.supprimer_cas(c)
    noms = {g for x in compagnons(m, e) for g in x.rapport.get("groupes", ())}
    vivants = {c.groupe for c in m.cas}
    m.groupes_charges = [g for g in m.groupes_charges if g.nom not in noms or g.nom in vivants]


def generer(m: ModeleStructure, ident: str, sections: dict | None = None, materiaux: dict | None = None, progres=None) -> dict:
    """Remplace les cas et les charges d'un équipement par ceux de ses données actuelles. sections, materiaux : catalogues, pour chercher les positions d'un pont. Rend le compte rendu."""
    e = next((x for x in m.equipements if x.id == ident), None)
    if e is None:
        raise DonneesInvalides(f"Équipement introuvable : {ident}.")
    d = lire(e)
    if e.genre == "pont":
        from .ponts import generer as du_pont

        r = du_pont(m, compagnons(m, e), sections or {}, materiaux or {}, progres)
    else:
        r = {"machine": _machine, "cuve": _cuve, "tuyauterie": _tuyauterie}[e.genre](m, e, d)
    pris = {c.id for c in m.cas} - {c for x in compagnons(m, e) for c in x.rapport.get("cas", ())}
    if double := sorted(pris & {c.id for c in r.cas}):
        raise DonneesInvalides(f"Le modèle a déjà un cas nommé {double[0]}, qui ne vient pas de cet équipement. Renommez-le.")
    anciens = {c.id: c for c in m.cas}
    retirer_charges(m, e, {c.id for c in r.cas})
    rang = {c.id: k for k, c in enumerate(m.cas)}
    for c in r.cas:
        if c.id in rang:
            vieux = anciens[c.id]
            m.cas[rang[c.id]] = c.model_copy(update={"source_distincte": vieux.source_distincte, **({"groupe": vieux.groupe} if vieux.groupe and vieux.groupe not in {g.nom for g in r.groupes} and vieux.groupe in {g.nom for g in m.groupes_charges} else {})})  # réglages choisis par l'utilisateur
        else:
            m.cas.append(c)
    connus = {g.nom: g for g in m.groupes_charges}
    utiles = {c.groupe for c in m.cas}
    m.groupes_charges = [*m.groupes_charges, *(g for g in r.groupes if g.nom not in connus and g.nom in utiles)]
    m.charges_points = [*m.charges_points, *r.points]
    m.charges_barres = [*m.charges_barres, *r.barres]
    r.rapport |= {"cas": [c.id for c in r.cas], "groupes": [g.nom for g in r.groupes], **({"ossature": ossature(m)} if e.genre == "pont" else {})}
    for x in compagnons(m, e):
        x.rapport = r.rapport
        x.empreinte = ""
    for x in compagnons(m, e):
        x.empreinte = _ferme(m, x)
    return r.rapport


def supprimer(m: ModeleStructure, ident: str) -> None:
    e = next(x for x in m.equipements if x.id == ident)
    retirer_charges(m, e)
    m.equipements = [x for x in m.equipements if x.id != ident]
    for x in compagnons(m, e):  # l'autre pont de la voie est à regénérer seul
        x.empreinte, x.rapport = "", {}


def frequences(m: ModeleStructure, r) -> list[str]:
    """Compare la fréquence d'excitation des machines aux modes propres de l'analyse. Rien n'est dit de l'amplitude."""
    modes = (getattr(r, "modes", None) or r.complements.get("modes") or []) if r is not None else []
    sortie = []
    for e in m.equipements:
        f = e.donnees.get("frequence") if e.genre == "machine" else None
        if not f:
            continue
        vals = [x["frequence"] if isinstance(x, dict) else float(x) for x in modes]
        if not vals:
            sortie.append(f"{e.id} : excitation à {nombre(f)} Hz, modes propres non calculés (Options, nombre de modes).")
            continue
        p = min(vals, key=lambda v: abs(v - f))
        sortie.append(f"{e.id} : excitation à {nombre(f)} Hz ; mode propre le plus proche {nombre(p)} Hz, soit {nombre(100 * (p / f - 1), 0)} %. {len(vals)} modes calculés, le dernier à {nombre(max(vals))} Hz. L'amplitude des vibrations n'est pas calculée.")
    return sortie


# ------------------------------------------------------------------ bibliothèque


BIBLIOTHEQUE = "bibliotheque_equipements"  # paramètre du logiciel, dans la base : sauvegardé avec elle, vide à l'installation


def statut(verifie: str) -> str:
    return f"Vérifié par {verifie}" if verifie else "À vérifier"


def empreinte_donnees(genre: str, donnees: dict, origine: str) -> str:
    utiles = {k: v for k, v in donnees.items() if v not in (None, "", False)}
    return hashlib.sha256(json.dumps([genre, utiles, origine.strip()], sort_keys=True).encode()).hexdigest()[:16]


def ranger(biblio: dict, e: Equipement, code: str, auteur: str, date: str) -> dict:
    """Bibliothèque avec la fiche de cet équipement. Une fiche changée garde ses indices précédents : rien n'est écrasé."""
    code = code.strip()
    if not code:
        raise DonneesInvalides("Donnez un nom à la fiche.")
    lire(e)
    f = {"genre": e.genre, "nom": e.nom, "donnees": {k: v for k, v in e.donnees.items() if v not in (None, "", False)}, "origine": e.origine, "verifie": e.verifie, "auteur": auteur, "date": date, "empreinte": empreinte_donnees(e.genre, e.donnees, e.origine)}
    vieilles = biblio.get(code, [])
    if vieilles and vieilles[-1]["genre"] != e.genre:
        raise DonneesInvalides(f"« {code} » est déjà une fiche de genre {GENRES[vieilles[-1]['genre']].lower()}.")
    if vieilles and vieilles[-1]["empreinte"] == f["empreinte"] and vieilles[-1]["verifie"] == f["verifie"]:
        raise DonneesInvalides(f"La fiche « {code} » contient déjà ces données.")
    return {**biblio, code: [*vieilles, f]}


def depuis_fiche(biblio: dict, code: str, ident: str) -> Equipement:
    """Équipement neuf, sans appuis ni charges. Les parts et les supports propres à un autre projet ne sont pas repris."""
    f = biblio[code][-1]
    d = {k: v for k, v in f["donnees"].items() if k not in ("parts", "abscisses")}
    return Equipement(id=ident, genre=f["genre"], nom=f["nom"], donnees=d, origine=f["origine"], verifie=f["verifie"], fiche=f"{code}, indice {len(biblio[code])}")


def ecart_fiche(biblio: dict, e: Equipement) -> str:
    """Ce qui sépare un équipement du dernier indice de sa fiche. Vide : rien, ou pas de fiche."""
    code, _, indice = e.fiche.rpartition(", indice ")
    if not code:
        return ""
    if code not in biblio:
        return f"fiche « {code} » absente de ce poste"
    f, t = biblio[code][-1], []
    if str(len(biblio[code])) != indice:
        t.append(f"la fiche est maintenant à l'indice {len(biblio[code])}")
    C = champs(e.genre)
    utile = lambda d: {k: v for k, v in d.items() if v not in (None, "", False) and k not in ("parts", "abscisses")}  # noqa: E731
    a, b = utile(e.donnees), utile(f["donnees"])
    if x := [C[k].nom for k in C if a.get(k) != b.get(k)]:
        t.append("données différentes : " + ", ".join(x))
    return " ; ".join(t)
