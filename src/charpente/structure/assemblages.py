"""Assemblages du modèle : cotes de chaque type, dimensions de départ, efforts repris de l'analyse, vérification EN 1993-1-8."""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import lru_cache

import numpy as np

from ..domaine.erreurs import DonneesInvalides, ErreurCharpente
from ..domaine.qualification import PARTIEL, Qualification, completer, garder_le_pire, ordonner, qualifier
from ..normes import ancrages_beton as ab
from ..normes import ec3_assemblages as ea
from ..normes import ec3_barres as ec
from ..parallele import repartir
from .analytique import axes_locaux
from .maintiens_reels import controle_second_ordre, premier_ordre_insuffisant
from .modele import TYPES_ASSEMBLAGE, Assemblage, ModeleStructure
from .resultats import ResultatAnalyse
from .verification import acier_du_catalogue, section_du_catalogue

# code : (libellé, unité). Les cotes facultatives finissent par « ? » dans leur libellé.
COTES: dict[str, dict[str, tuple[str, str]]] = {
    "platine_articulee": {"hp": ("Hauteur de la platine", "mm"), "bp": ("Largeur de la platine", "mm"), "tp": ("Épaisseur de la platine", "mm"), "n1": ("Rangées de boulons", ""),
                          "e1": ("Pince haute e1", "mm"), "p1": ("Pas vertical p1", "mm"), "w": ("Entraxe des deux files", "mm"), "a": ("Gorge de la soudure", "mm")},
    "plat_ame": {"hp": ("Hauteur du plat", "mm"), "bp": ("Largeur du plat", "mm"), "tp": ("Épaisseur du plat", "mm"), "n1": ("Rangées", ""), "n2": ("Files (1 ou 2)", ""),
                 "e1": ("Pince haute e1", "mm"), "p1": ("Pas vertical p1", "mm"), "p2": ("Pas horizontal p2", "mm"), "z": ("Support au centre des boulons", "mm"),
                 "e2": ("Pince au bord libre du plat", "mm"), "e2b": ("Pince au bout de la poutre", "mm"), "bord": ("Support au bord de la platine prolongée", "mm"), "a": ("Gorge de la soudure", "mm")},
    "semelle": {"w": ("Entraxe des boulons, en travers de la barre", "mm"), "eb": ("Axe du support au centre des boulons", "mm"), "jeu": ("Axe du support au bout de la barre", "mm")},
    "gousset": {"tg": ("Épaisseur du gousset", "mm"), "bg": ("Largeur du gousset", "mm"), "n": ("Nombre de boulons", ""), "e1": ("Pince en bout e1", "mm"), "p1": ("Pas p1", "mm"),
                "e2": ("Pince latérale e2", "mm"), "a": ("Gorge de la soudure", "mm"), "ls": ("Longueur de soudure par côté", "mm"), "ex": ("Excentrement du cordon par rapport à la barre", "mm"), "plans": ("Plans de cisaillement (2 : deux cornières dos à dos)", "")},
    "encastrement": {"hp": ("Hauteur de la platine", "mm"), "bp": ("Largeur de la platine", "mm"), "tp": ("Épaisseur de la platine", "mm"), "u": ("Débord au-dessus de la poutre", "mm"),
                     "r1": ("Rangée 1, depuis le haut", "mm"), "r2": ("Rangée 2", "mm"), "r3": ("Rangée 3 (0 : aucune)", "mm"), "r4": ("Rangée 4 (0 : aucune)", "mm"),
                     "r5": ("Rangée 5 (0 : aucune)", "mm"), "r6": ("Rangée 6 (0 : aucune)", "mm"), "w": ("Entraxe des deux files", "mm"), "af": ("Gorge sur les semelles", "mm"),
                     "aw": ("Gorge sur l'âme", "mm"), "beta": ("Paramètre β (tableau 5.4)", ""), "tr": ("Raidisseur comprimé, épaisseur (0 : aucun)", "mm")},
    "soude": {"af": ("Gorge sur les semelles, ou sur tout le contour", "mm"), "aw": ("Gorge sur l'âme (0 : la même)", "mm"), "beta": ("Paramètre β du panneau d'âme (tableau 5.4)", "")},
    "noeud_tube": {"a": ("Gorge de la soudure, sur tout le contour", "mm")},
    "eclisse": {"bs": ("Couvre-joint de semelle, largeur", "mm"), "ts": ("Couvre-joint de semelle, épaisseur", "mm"), "ns": ("Boulons par semelle et par côté", ""), "ps": ("Pas des boulons de semelle", "mm"),
                "ws": ("Entraxe des files de semelle", "mm"), "ha": ("Couvre-joint d'âme, hauteur", "mm"), "ta": ("Couvre-joint d'âme, épaisseur", "mm"), "na": ("Boulons d'âme par côté", ""),
                "pa": ("Pas des boulons d'âme", "mm"), "e1": ("Pince en bout e1", "mm"), "jeu": ("Jeu entre les barres", "mm")},
    "pied": {"hp": ("Longueur de la platine", "mm"), "bp": ("Largeur de la platine", "mm"), "tp": ("Épaisseur de la platine", "mm"), "fck": ("Béton fck", "MPa"),
             "gamma_c": ("Coefficient γc", ""), "kj": ("Concentration √(Ac1/Ac0), 1 à 3", ""), "tiges": ("Nombre de tiges", ""), "entraxe": ("Entraxe des files de tiges", "mm"),
             "pince": ("Pince des tiges", "mm"), "ecart": ("Écart des tiges d'une file", "mm"), "a": ("Gorge de la soudure", "mm"),
             "hef": ("Ancrage : profondeur efficace hef (0 : inconnue)", "mm"), "dh": ("Ancrage : diamètre d'appui de la tête", "mm"), "cx": ("Ancrage : file de tiges au bord du béton, plan du moment", "mm"),
             "cy": ("Ancrage : tige au bord latéral du béton", "mm"), "hb": ("Ancrage : épaisseur de la fondation", "mm"), "fissure": ("Ancrage : béton fissuré (1 oui, 0 non)", ""),
             "fendage": ("Ancrage : armature limitant les fissures à 0,3 mm (1 oui, 0 non)", "")},
}
COTES["continuite"] = {k: v for k, v in COTES["encastrement"].items() if k not in ("beta", "tr")}
NULLES = {"r3", "r4", "r5", "r6", "tr", "tiges", "entraxe", "pince", "ecart", "u", "p2", "p1", "jeu", "ex", "bord", "beta", "hef", "dh", "cx", "cy", "hb", "fissure", "fendage"}
BETON = ("hef", "dh", "cx", "cy", "hb")
ENTIERES = ("n", "n1", "n2", "ns", "na", "tiges", "plans")


@dataclass
class VerificationAssemblage:
    id: str
    type: str
    etat: str
    taux: float | None = None
    controles: list[ec.Controle] = field(default_factory=list)
    reserves: list[str] = field(default_factory=list)
    motif: str = ""
    genre: str = ""  # code du type, pour retrouver la maturité des méthodes
    rigidite: object = None  # structure.rigidites.RigiditeNoeud, si elle est calculable

    @property
    def qualification(self) -> Qualification:
        return qualifier(self.controles, self.genre, self.motif if self.etat == "Impossible" else "")

    @property
    def dominant(self) -> ec.Controle | None:
        t = [c for c in self.controles if c.taux is not None]
        return max(t, key=lambda c: c.taux) if t else None


def _arrondi(x: float, pas: float = 5) -> float:
    return float(max(pas, round(x / pas) * pas))


def _plaque(t: float) -> float:
    """Épaisseur courante immédiatement supérieure."""
    return float(next((x for x in (6, 8, 10, 12, 15, 20, 25, 30, 35, 40, 50, 60) if x >= t - 1e-9), 60))


def proposer(type_: str, s: ec.Section, support: ec.Section | None, d: int = 20) -> dict[str, float]:
    """Dimensions de départ, tirées des pinces du tableau 3.3 et de la géométrie. Un point de départ à vérifier, pas un dimensionnement."""
    g = s.d
    d0 = ea.diametre_trou(d)
    e, p = _arrondi(math.ceil(2 * d0 / 5) * 5), _arrondi(math.ceil(3.2 * d0 / 5) * 5)
    h, b, tw, tf, r = (g.get(k) or 0.0 for k in ("h", "b", "tw", "tf", "r"))
    if type_ in ("platine_articulee", "plat_ame"):
        if "tw" not in g:
            raise DonneesInvalides("Cet assemblage demande une poutre en I, H ou U.")
        clair = h - 2 * (tf + r)
        n = max(2, min(6, int((clair - 2 * e) // p) + 1))
        n = max(2, min(n, max(2, round(0.6 * clair / p))))
        hp = 2 * e + (n - 1) * p
        if type_ == "platine_articulee":
            w = _arrondi(max(tw + 2 * ea.BOULONS[d][1] + 10, 2.4 * d0 + 10), 10)
            return {"hp": hp, "bp": w + 2 * e, "tp": _plaque(d / 2), "n1": n, "e1": e, "p1": p, "w": w, "a": max(3.0, math.ceil(0.46 * tw))}
        return {"hp": hp, "bp": 2 * e + 10, "tp": _plaque(max(tw, d / 2)), "n1": n, "n2": 1, "e1": e, "p1": p, "p2": 0, "z": e + 10, "e2": e, "e2b": e, "a": max(3.0, math.ceil(0.5 * tw))}
    if type_ == "semelle":
        if support is None or any(x.forme not in ("I", "IPN", "PRS") for x in (s, support)):
            raise DonneesInvalides("La pose sur semelle demande une barre et un support en I ou H.")
        cle, q = ea.RONDELLE[d] / 2, support.d  # la rondelle porte à plat, hors des congés
        cinq = lambda x: 5.0 * math.ceil(x / 5 - 1e-9)  # noqa: E731
        return {"w": cinq(max(tw + 2 * (r + cle), 2.4 * d0)), "eb": cinq(max(q["tw"] / 2 + (q.get("r") or 0) + cle, 5 + 1.2 * d0)), "jeu": 5.0}
    if type_ == "gousset":
        t = g.get("t") or tw or min(h, b)
        aile = max(g.get("b") or 0, g.get("h") or 0)
        return {"tg": _plaque(max(t, d / 2)), "bg": 200, "n": 2, "e1": e, "p1": p, "e2": _arrondi(max(1.2 * d0, min(aile * 0.45, 2 * d0)), 1), "a": 4, "ls": 200, "plans": 1}
    if type_ in ("encastrement", "continuite"):
        if s.forme not in ("I", "IPN", "PRS"):
            raise DonneesInvalides("Un encastrement par platine demande une poutre en I ou H.")
        af, aw = max(3.0, math.ceil(0.5 * tf)), max(3.0, math.ceil(0.5 * tw))
        ecrou = ea.BOULONS[d][1]
        cle = 5.0 * math.ceil((0.75 * ecrou + 1.42 * af + 3) / 5)  # une douille de 1,5 fois le surplat passe devant le cordon de la semelle
        u = _arrondi(e + cle)
        bas = 15.0 if type_ == "encastrement" else u
        r1 = u - cle
        r2 = u + tf + cle
        dernier = u + h - tf - cle
        rr = [r1, r2] + ([r2 + p] if dernier - r2 > 3 * p else []) + [dernier]
        w = _arrondi(max(tw + 2 * ecrou + 10, (support.d.get("tw", 0) + 2 * (support.d.get("r") or 0) + ecrou + 8) if support else 0, 2.4 * d0), 10)
        c = {"hp": u + h + bas, "bp": max(b, w + 2 * math.ceil(1.5 * d0)), "tp": _plaque(d), "u": u, "w": w, "af": af, "aw": aw}
        c |= {f"r{i}": (rr[i - 1] if i <= len(rr) else 0.0) for i in range(1, 7)}
        return c | ({"beta": 1.0, "tr": 0.0} if type_ == "encastrement" else {})
    if type_ == "soude":
        if tf:
            return {"af": max(3.0, math.ceil(0.5 * tf)), "aw": max(3.0, math.ceil(0.5 * tw)), "beta": 1.0}
        return {"af": max(3.0, math.floor(min(0.7 * (g.get("t") or min(h or 1e9, b or 1e9, g.get("d") or 1e9)), 10))), "aw": 0.0, "beta": 1.0}
    if type_ == "noeud_tube":
        return {"a": math.ceil(2.4 * (g.get("t") or 4)) / 2}
    if type_ == "eclisse":
        if s.forme not in ("I", "IPN", "PRS"):
            raise DonneesInvalides("Un éclissage demande une barre en I ou H.")
        clair = h - 2 * (tf + r)
        ws = _arrondi(max(tw + 2 * r + ea.BOULONS[d][1] + 6, 2.4 * d0), 2)
        if (b - ws) / 2 < 1.2 * d0 - 1e-9:
            raise DonneesInvalides(f"Semelle trop étroite pour deux files de M{d}.")
        pa = max(p, _arrondi(math.ceil(2.2 * d0 / 5) * 5))
        na = max(2, min(6, int((clair - 2 * 1.5 * d0) // pa) + 1))
        ha = math.floor(min(clair, 2 * e + (na - 1) * pa))
        if (ha - (na - 1) * pa) / 2 < 1.2 * d0:
            raise DonneesInvalides(f"Âme trop basse pour deux boulons M{d}.")
        return {"bs": b, "ts": _plaque(1.2 * tf), "ns": 4, "ps": p, "ws": ws, "ha": ha, "ta": _plaque(0.6 * tw), "na": na, "pa": pa, "e1": e, "jeu": 10}
    H, B = g.get("h") or g.get("d"), g.get("b") or g.get("d")
    return {"hp": _arrondi(H + 2 * (3 * d0 + 10), 10), "bp": _arrondi(B + 60, 10), "tp": _plaque(d), "fck": 25, "gamma_c": 1.5, "kj": 1.0, "tiges": 4, "entraxe": _arrondi(H + 3 * d0 + 10, 10),
            "pince": 0.0, "ecart": _arrondi(max(B * 0.6, 3 * d0), 10), "a": max(4.0, math.ceil(0.5 * (tw or g.get("t") or 6))), **dict.fromkeys(BETON, 0.0), "fissure": 1.0, "fendage": 0.0}


def normaliser(a: Assemblage) -> dict[str, float]:
    c = {k: float(a.cotes.get(k, 0.0)) for k in COTES[a.type]}
    if any(not math.isfinite(v) for v in c.values()):
        raise DonneesInvalides("Cote non définie : " + ", ".join(COTES[a.type][k][0] for k, v in c.items() if not math.isfinite(v)) + ".")
    if casse := [f"{COTES[a.type][k][0]} = {c[k]:g}" for k in ENTIERES if k in c and abs(c[k] - round(c[k])) > 1e-9]:
        raise DonneesInvalides("Nombre entier attendu : " + ", ".join(casse) + ".")
    if a.type == "pied" and (c["tiges"] < 0 or c["tiges"] % 2):
        raise DonneesInvalides(ea.TIGES_PAIRES.format(int(c["tiges"])))
    if a.type == "pied" and c["tiges"]:
        c["pince"] = (c["hp"] - c["entraxe"]) / 2
    manque = [COTES[a.type][k][0] for k, v in c.items() if v <= 0 and k not in NULLES and (a.type, k) != ("soude", "aw")]
    if manque:
        raise DonneesInvalides("Cote manquante ou nulle : " + ", ".join(manque) + ".")
    return c


def _platine(a: Assemblage, c: dict[str, float], ap: ec.Acier, libre: tuple = (None, None)) -> ea.PlatineEncastrement:
    return ea.PlatineEncastrement(c["bp"], c["hp"], c["tp"], c["u"], [c[f"r{i}"] for i in range(1, 7) if c[f"r{i}"] > 0], c["w"], ea.Boulon(a.diametre, a.classe), c["af"], c["aw"], ap,
                                  c.get("tr", 0) > 0, c.get("tr", 0), libre)


def _pied(a: Assemblage, c: dict[str, float], ap: ec.Acier) -> ea.PiedPoteau:
    cl = ea.CLASSES[a.classe]
    beton = None
    if all(c[q] > 0 for q in BETON):
        beton = ab.Beton(c["fck"], c["hef"], c["dh"], a.diametre, c["cx"], c["cy"], c["hb"], c["fissure"] > 0, c["fendage"] > 0, c["gamma_c"])
    return ea.PiedPoteau(c["hp"], c["bp"], c["tp"], ap, c["fck"], c["gamma_c"], 1.0, min(3.0, max(1.0, c["kj"])), 2 / 3, int(c["tiges"]), a.diametre, cl[1], cl[0], c["entraxe"], c["pince"], c["ecart"], c["a"], beton)


def _controler(a: Assemblage, s: ec.Section, ac: ec.Acier, sup: ec.Section | None, asup: ec.Acier | None, ap: ec.Acier, k: ec.Coefficients, N, V, M, contexte: dict | None = None) -> list[ec.Controle]:
    c, x = normaliser(a), contexte or {}
    bout = None if x.get("axe_bout") is None else x["axe_bout"] - (c["ls"] / 2 + c["ex"] if a.type == "gousset" else c["tp" if x.get("travers") else "hp"] / 2)
    bo = ea.Boulon(a.diametre, a.classe)
    if a.type in ("platine_articulee", "plat_ame"):
        if "tw" not in s.d:
            raise DonneesInvalides("Cet assemblage demande une poutre en I, H ou U.")
        if a.type == "platine_articulee":
            if sup is None:
                raise DonneesInvalides("Choisissez la barre qui reçoit la platine.")
            t = (sup.d.get("tw") if a.face == "ame" else sup.d.get("tf")) or sup.d.get("t")
            return ea.platine_articulee(ea.PlatineArticulee(c["hp"], c["bp"], c["tp"], int(c["n1"]), c["e1"], c["p1"], c["w"], bo, c["a"], ap), s, ac, t, asup, k, V, N)
        plat = ea.PlatAme(c["hp"], c["bp"], c["tp"], int(c["n1"]), int(c["n2"]), c["e1"], c["p1"], c["p2"], c["z"], c["e2"], c["e2b"], bo, c["a"], ap)
        o = x.get("platine")
        if c["bord"] > 0:
            if o is None or abs(o["tp"] - c["tp"]) > 0.05 or abs(o["bord"] - c["bord"]) > 0.05 or c["hp"] > o["reste"] + 0.05 or "cordons" not in x:  # projets d'avant la 0.15.0 : plat rapporté au bord des platines
                return ea.plat_ame(plat, s, ac, k, V, N, asup) + ea.paroi_plat(plat, sup, asup, a.face, k, V, x.get("N_net", N), x.get("n"), x.get("travers"), bout) + [
                    ec.Controle("liaison_platine", "Liaison du plat au bord d'une platine de joint", "—", None, motif="plat qui ne touche pas l'âme du support, fermée par les platines du joint : sa liaison n'est pas vérifiée. Redimensionnez l'assemblage : la platine sera prolongée d'un seul tenant")]
            plat.z -= c["bord"]
            plat.acier = x["acier_platine"]  # c'est la platine du joint, prolongée : son acier, non celui de la barre attachée
            return [z for z in ea.plat_ame(plat, s, ac, k, V, N) if z.code not in ("soudure", "gorge")] + ea.cordons_de_la_platine(sup, asup, *x["cordons"], k, V, N, o["bras"] + c["z"], bool(o["haut"]), x["soudure_joint"], c["tp"], plat.acier)
        ferme = [ec.Controle("liaison_platine", "Liaison du plat au droit d'un joint du support", "—", None, motif=f"les platines du joint {x['joint']} ferment le support à cet endroit : un plat soudé au support n'y a pas sa place, et sa liaison n'est pas vérifiée. "
                             "Redimensionnez l'assemblage, ou déplacez la barre")] if x.get("joint") else []
        return ferme + ea.plat_ame(plat, s, ac, k, V, N, asup) + ea.paroi_plat(plat, sup, asup, a.face, k, V, x.get("N_net", N), x.get("n"), x.get("travers"), bout)
    if a.type == "semelle":
        if sup is None or "R" not in x:
            raise DonneesInvalides("Choisissez la barre qui porte celle-ci.")
        return ea.pose_sur_semelle(ea.PoseSurSemelle(c["w"], c["eb"], c["jeu"], bo), s, ac, sup, asup, k, x["R"], x["T"], x["W"], x["voisine"], x["sigma"])
    if a.type == "gousset":
        g = ea.Gousset(c["tg"], c["bg"], int(c["n"]), c["e1"], c["p1"], c["e2"], bo, ap, c["a"], c["ls"], int(c["plans"]), ex=c["ex"])
        return ea.gousset(g, s, ac, k, N, asup) + (ea.paroi_gousset(g, sup, asup, x["face"], k, N, x["sinus"], x.get("n"), bout) if sup and "face" in x else [])
    if a.type in ("encastrement", "continuite"):
        b_, h_ = x.get("bouts", (None, None)), s.d["h"]
        p = _platine(a, c, ap, (None if b_[0] is None else max(0.0, b_[0] - h_ / 2 - c["u"]), None if b_[1] is None else max(0.0, b_[1] - (c["hp"] - c["u"] - h_ / 2))))
        if a.type == "encastrement" and sup is None:
            raise DonneesInvalides("Choisissez le poteau qui reçoit la platine.")
        if a.type == "encastrement" and a.face == "ame":
            raise DonneesInvalides("Un encastrement sur l'âme du poteau n'est pas programmé.")
        return ea.verifier_encastrement(p, s, ac, ea.Poteau(sup, asup, max(c["beta"], x.get("beta", 0.0)), x.get("sigma")) if a.type == "encastrement" else None, k, M, V, N, x.get("hors_plan", (0.0, 0.0, 0.0)))
    if a.type == "noeud_tube":
        if sup is None:
            raise DonneesInvalides("Choisissez la membrure qui reçoit la barre.")
        return ea.noeud_tube(s, ac, sup, asup, x["sinus"], x["n"], k, N, c["a"], x.get("voisines", ()))
    if a.type == "soude":
        if sup is None:
            raise DonneesInvalides("Choisissez la barre qui reçoit la soudure.")
        return ea.soude(s, ac, c["af"], c["aw"], sup, asup, a.face, k, N, V, M, max(c["beta"], x.get("beta", 0.0)), x.get("sigma"))
    if a.type == "eclisse":
        if sup is None:
            raise DonneesInvalides("Choisissez la barre qui fait face, de l'autre côté du joint.")
        if (sup.forme, sup.d) != (s.forme, s.d):
            raise DonneesInvalides("Les deux barres éclissées doivent avoir le même profilé.")
        return ea.eclisse(ea.Eclisse(c["bs"], c["ts"], int(c["ns"]), c["ps"], c["ws"], c["e1"], c["ha"], c["ta"], int(c["na"]), c["pa"], bo, ap, c["jeu"]), s, ac, k, N, V, M)
    _, Mt, Mz = x.get("hors_plan", (0.0, 0.0, 0.0))
    return ea.pied_poteau(_pied(a, c, ap), s, ac, k, N, M, V, Mz, Mt)


def _memoire(r: ResultatAnalyse, nom: str) -> dict:
    """Grandeurs déjà tirées de cette analyse. `ResultatAnalyse` les oublie dès qu'un de ses tableaux est remplacé, et refuse qu'un tableau soit modifié en place : elles ne peuvent pas être périmées."""
    return r.memoire(nom)


def _efforts(r: ResultatAnalyse, barre: str, bout: str, source: str) -> dict[str, float]:
    """`efforts_du_bout`, lu une seule fois par bout, combinaison et analyse. À ne pas modifier : le résultat est partagé."""
    memo = _memoire(r, "efforts_des_bouts")
    cle = (barre, bout, source, r.signature(source))
    v = memo.get(cle)
    if v is None:
        t = r._t[barre]
        e = r._combiner(source)[1]
        if bout == "i":
            x = e[t[0]]
            N, Vy, Vz, Mt, My, Mz = -x[0], x[1], x[2], -x[3], x[4], -x[5]
        else:
            x = e[t[-1]]
            N, Vy, Vz, Mt, My, Mz = x[6], -x[7], -x[8], x[9], -x[10], x[11]
        v = memo[cle] = {"N": N * 1e3, "Vy": Vy * 1e3, "Vz": Vz * 1e3, "Mt": Mt * 1e6, "My": My * 1e6, "Mz": Mz * 1e6}
    return v


def efforts_du_bout(r: ResultatAnalyse, a: Assemblage, source: str) -> dict[str, float]:
    """N, V en N ; M en N.mm. M > 0 : semelle supérieure (z local positif) tendue."""
    return dict(_efforts(r, a.barre, a.bout, source))


def tranchant(a: Assemblage, e: dict[str, float], tube: bool = False) -> float:
    """Effort tranchant à vérifier : résultante des deux directions pour un pied, où tiges et frottement n'ont pas de sens privilégié, et pour un tube soudé sur son contour ; Vz ailleurs."""
    return math.hypot(e["Vy"], e["Vz"]) if a.type == "pied" or (a.type == "soude" and tube) else abs(e["Vz"])


def hors_plan(a: Assemblage, e: dict[str, float]) -> dict:
    """Vy, Mt, Mz d'un joint à platine ou d'un pied, pour `_controler`."""
    return {"hors_plan": (e["Vy"], e["Mt"], e["Mz"])} if a.type in ("encastrement", "continuite", "pied") else {}


def _non_dominees(efforts: dict[str, dict[str, float]], traction_seule: bool) -> list[str]:
    """Écarte les combinaisons qu'une autre, de mêmes signes de N et de My, dépasse sur toutes les composantes.

    Les contrôles de ces assemblages croissent tous avec la valeur absolue de chaque effort : aucune combinaison écartée ne peut être plus défavorable.
    Font exception, et gardent toutes les leurs : le pied de poteau, où la compression aide, et les types d'`AVEC_CONTEXTE`, dont la résistance dépend aussi des barres voisines et du support."""
    noms = list(efforts)
    E = np.array([[e["N"], e["My"], e["Vz"], e["Vy"], e["Mz"], e["Mt"]] for e in efforts.values()])
    if traction_seule:
        E[:, 0] = np.maximum(E[:, 0], 0.0)
    signe = (E[:, 0] > 0) * 2 + (E[:, 1] > 0)
    A = np.abs(E)
    A = np.where(A < 1e-6 * np.maximum(A.max(0), 1e-9), 0.0, A)
    r = []
    for s in np.unique(signe):
        ids = np.flatnonzero(signe == s)
        reste = ids[np.argsort(-(A[ids] / np.maximum(A.max(0), 1e-9)).sum(1), kind="stable")]
        while len(reste):
            k = reste[0]
            r.append(noms[k])
            reste = reste[1:]
            reste = reste[(A[reste] > A[k]).any(1)]
    return r


AVEC_CONTEXTE = ("noeud_tube", "encastrement", "soude", "plat_ame", "gousset", "semelle")


def action_sur_le_support(m: ModeleStructure, r: ResultatAnalyse, barre: str, bout: str, source: str) -> np.ndarray:
    """Force que le bout de la barre exerce sur son nœud, N, repère global."""
    b, e = m.barre(barre), _efforts(r, barre, bout, source)
    x, y, z = _axes_memorises(tuple(m.point(b.i).xyz), tuple(m.point(b.j).xyz), b.angle)
    return (1 if bout == "i" else -1) * (e["N"] * x - e["Vy"] * y - e["Vz"] * z)


def pose(m: ModeleStructure, a: Assemblage, contact: float | None = None) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Barre posée sur la semelle de son support : normale sortante, axe de la barre, axe du support. Refuse une barre qui ne croise pas la semelle à angle droit, ou dont l'axe n'est pas à `contact` mm de celui du support."""
    b, q = m.barre(a.barre), m.barre(a.support)
    Rb, Rs = (_axes_memorises(tuple(m.point(t.i).xyz), tuple(m.point(t.j).xyz), t.angle) for t in (b, q))
    dec = (Rb[1] * b.decalage_y + Rb[2] * b.decalage_z) - (Rs[1] * q.decalage_y + Rs[2] * q.decalage_z)
    e = float(dec @ Rs[2])
    n = Rs[2] * math.copysign(1, e)
    if abs(Rb[0] @ Rs[0]) > 0.02 or abs(Rb[2] @ n) < 0.999:
        raise DonneesInvalides(f"{b.id} ne croise pas la semelle de {q.id} à angle droit et à plat : la pose sur semelle n'est pas programmée dans ce cas.")
    if contact is not None and abs(abs(e) - contact) > 1.0:
        raise DonneesInvalides(f"{b.id} ne repose pas sur la semelle de {q.id} : {abs(e):.0f} mm entre les axes, {contact:.0f} mm attendus. Reprenez le décalage de la barre.")
    return n, Rb[0], Rs[0]


@lru_cache(maxsize=20000)
def _axes_memorises(p: tuple, q: tuple, angle: float) -> np.ndarray:
    r = axes_locaux(np.array(p), np.array(q), angle)
    r.flags.writeable = False
    return r


def face_du_gousset(m: ModeleStructure, a: Assemblage) -> tuple[str, float]:
    """Face du support qui reçoit le gousset, celle que la barre regarde le plus, et sinus de l'angle entre la barre et cette face. Même règle que la maquette."""
    b, s = m.barre(a.barre), m.barre(a.support)
    x, R = (_axes_memorises(tuple(m.point(q.i).xyz), tuple(m.point(q.j).xyz), q.angle) for q in (b, s))
    c = {"aile": abs(float(R[2] @ x[0])), "ame": abs(float(R[1] @ x[0]))}
    f = max(c, key=c.get)
    return f, c[f]


def compression_du_support(r: ResultatAnalyse, support: str, source: str, x: float, sup: ec.Section, asup: ec.Acier) -> float:
    """`_compression`, calculée une seule fois par point de support, combinaison et analyse : plusieurs attaches partagent le même."""
    memo = _memoire(r, "compressions")
    cle = (support, source, r.signature(source), round(x, 6), sup.forme, tuple(sup.d.items()), asup.fy)
    if cle not in memo:
        memo[cle] = _compression(r, support, source, x, sup, asup)
    return memo[cle]


EFFORTS_GARDES = 20000  # barres × combinaisons ; au-delà, on repart de zéro plutôt que d'occuper la mémoire


def _efforts_du_support(r: ResultatAnalyse, source: str, support: str) -> dict[str, np.ndarray]:
    """Efforts le long du support, lus une seule fois par combinaison et analyse. À ne pas modifier."""
    memo = _memoire(r, "efforts_des_supports")
    cle = (source, r.signature(source), support)
    v = memo.get(cle)
    if v is None:
        if len(memo) >= EFFORTS_GARDES:
            memo.clear()
        v = memo[cle] = r.efforts(source, support, 3)
    return v


def _compression(r: ResultatAnalyse, support: str, source: str, x: float, sup: ec.Section, asup: ec.Acier) -> float:
    """Contrainte longitudinale de compression la plus forte au point x (m) du support, rapportée à fy. Tube : fibre extrême, effort normal et deux moments. I : N/A et My jusqu'au congé, dans l'âme."""
    e, d = _efforts_du_support(r, source, support), sup.d
    ecart = np.abs(e["x"] - x)
    ici = ecart <= ecart.min() + 1e-6
    if "tf" in d:
        s = np.abs(e["My"][ici]) * 1e6 * (d["h"] / 2 - d["tf"] - (d.get("r") or 0.0)) / sup.c.Iy
    else:
        s = np.abs(e["My"][ici]) * 1e6 / sup.c.Wely + np.abs(e["Mz"][ici]) * 1e6 / sup.c.Welz
    return max(0.0, float((s - e["N"][ici] * 1e3 / sup.c.A).max())) / asup.fy


def bout_libre(m: ModeleStructure, a: Assemblage, hauteur=None) -> float | None:
    """Distance, en mm, de l'axe d'une attache à l'extrémité libre la plus proche de son support. None : aucune extrémité libre.

    Un bout tenu par une platine, une soudure ou un pied ne laisse pas l'âme libre. La tête d'un poteau qui reçoit la traverse sur sa semelle, si : aucune platine ne ferme son âme.
    hauteur(barre) : hauteur du profilé, en mm. Le support est prolongé jusqu'à 10 mm au-delà de la pièce soudée ou boulonnée sur sa semelle, comme dans la maquette ; sans elle, on s'en tient au nœud."""
    b, s = m.barre(a.barre), m.barre(a.support)
    X = np.array(m.point(b.i if a.bout == "i" else b.j).xyz)
    return min((d for bout in "ij" if (d := _bout_seul(m, s, bout, X, hauteur)) is not None), default=None)


def _bout_seul(m: ModeleStructure, s, bout: str, X: np.ndarray, hauteur) -> float | None:
    """Distance de X à ce bout du support, en mm, prolongement compris. None si ce bout est tenu."""
    n = s.i if bout == "i" else s.j
    if any(q.barre == s.id and q.bout == bout or q.support == s.id and q.type in ("continuite", "eclisse") and n in (m.barre(q.barre).i, m.barre(q.barre).j) for q in m.assemblages):
        return None
    plus = 0.0
    for q in m.assemblages if hauteur else ():
        w = m.barre(q.barre)
        if q.support == s.id and q.type in ("encastrement", "soude", "platine_articulee") and (w.i if q.bout == "i" else w.j) == n:
            plus = max(plus, 10 + (q.cotes.get("hp", 0.0) / 2 if q.type == "platine_articulee" else hauteur(w) / 2 + q.cotes.get("u", 0.0)))
    return float(np.linalg.norm(np.array(m.point(n).xyz) - X)) * 1e3 + plus


def bouts_du_support(m: ModeleStructure, a: Assemblage, hauteur=None) -> tuple[float | None, float | None]:
    """Extrémités libres du poteau d'un encastrement, mesurées en mm le long de son axe depuis celui de la barre : du côté de sa semelle supérieure, puis inférieure. None : le poteau continue, ou son bout est tenu."""
    b, s = m.barre(a.barre), m.barre(a.support)
    z = axes_locaux(np.array(m.point(b.i).xyz), np.array(m.point(b.j).xyz), b.angle)[2]
    P = {k: np.array(m.point(n).xyz) for k, n in (("i", s.i), ("j", s.j))}
    X = np.array(m.point(b.i if a.bout == "i" else b.j).xyz)
    r: list[float | None] = [None, None]
    for bout, autre in (("i", "j"), ("j", "i")):
        d = _bout_seul(m, s, bout, X, hauteur)
        if d is None or any(q.id != s.id and np.linalg.norm(np.cross((P[bout] - P[autre]) / np.linalg.norm(P[bout] - P[autre]), np.array(m.point(q.j).xyz) - np.array(m.point(q.i).xyz))) < 1e-3 * m.longueur(q)
                             for q in m.barres if (s.i if bout == "i" else s.j) in (q.i, q.j)):  # le poteau se prolonge par une autre barre
            continue
        cote = 0 if float((P[bout] - P[autre]) @ z) > 0 else 1
        r[cote] = d if r[cote] is None else min(r[cote], d)
    return r[0], r[1]


def plat_en_travers(m: ModeleStructure, a: Assemblage) -> bool:
    """La hauteur du plat d'âme (axe z de la barre) est-elle en travers de l'axe du support, plutôt que le long ?"""
    b, s = m.barre(a.barre), m.barre(a.support)
    z, x = (axes_locaux(np.array(m.point(q.i).xyz), np.array(m.point(q.j).xyz), q.angle)[k] for q, k in ((b, 2), (s, 0)))
    return abs(float(z @ x)) < 0.71


def joint_du_support(m: ModeleStructure, noeud: str, support: str) -> Assemblage | None:
    """Joint de continuité du support à ce nœud."""
    return next((q for q in m.assemblages if q.type == "continuite" and support in (q.barre, q.support) and q.support and noeud == (m.barre(q.barre).i if q.bout == "i" else m.barre(q.barre).j)), None)


def platine_prolongee(m: ModeleStructure, a: Assemblage, sup: ec.Section) -> dict | None:
    """Barre attachée au droit d'un joint de continuité de son support. L'âme du support y est fermée par les platines : le plat ne peut pas y être soudé. Il est taillé dans la platine du support du joint, prolongée d'un seul tenant.

    Rend ce que cette platine impose : tp ; bord : de la face du support au bord de la platine, le long de la barre ; bras : du centre du support à sa face, le long de la barre ; haut : 1 si la barre arrive dans la hauteur
    du support, 0 si elle arrive de côté ; reste : largeur de bord disponible. None s'il n'y a pas de joint, ou si la barre n'est pas dans le plan des platines : la disposition n'est alors pas programmée."""
    b, n = m.barre(a.barre), None
    n = b.i if a.bout == "i" else b.j
    j = joint_du_support(m, n, a.support)
    if j is None or "tw" not in sup.d:
        return None
    axes = lambda q: axes_locaux(np.array(m.point(q.i).xyz), np.array(m.point(q.j).xyz), q.angle)  # noqa: E731
    dedans = lambda q: axes(q)[0] * (1 if q.i == n else -1)  # noqa: E731
    B, S = m.barre(j.barre), m.barre(j.support)
    nj = dedans(B) - dedans(S)
    nj /= np.linalg.norm(nj)
    x, z = dedans(b), axes(S)[2]
    v = z - (z @ nj) * nj
    v /= np.linalg.norm(v)
    cy, cz = float(x @ np.cross(v, nj)), float(x @ v)
    if abs(float(axes(b)[1] @ nj)) < 0.9998 or max(abs(cy), abs(cz)) < 0.9998:
        return None
    c = {k: j.cotes[k] for k in ("tp", "bp", "hp", "u")}
    dessus = sup.d["h"] / 2 / float(v @ z) + c["u"]
    normale = axes(m.barre(a.support))[1 if a.face == "ame" else 2]
    bras = (sup.d["tw"] if a.face == "ame" else sup.d["h"]) / 2 / abs(float(x @ normale))
    if abs(cy) > abs(cz):
        bord, reste = c["bp"] / 2, 2 * min(dessus, c["hp"] - dessus)
    else:
        bord, reste = dessus if cz > 0 else c["hp"] - dessus, c["bp"]
    return {"joint": j.id, "tp": c["tp"], "bord": bord - bras, "bras": bras, "haut": int(abs(cz) > abs(cy)), "reste": reste}


def contexte_fixe(m: ModeleStructure, a: Assemblage, hauteur=None, sup: ec.Section | None = None) -> dict:
    """Ce que la géométrie seule dit d'un plat ou d'un gousset, le même sous toutes les combinaisons : son sens, l'extrémité libre de son support, et la platine de joint dont il est le prolongement."""
    if a.type == "encastrement" and a.support:
        return {"bouts": bouts_du_support(m, a, hauteur)}
    if a.type not in ("plat_ame", "gousset") or not a.support:
        return {}
    r = {"axe_bout": bout_libre(m, a, hauteur)}
    if a.type == "plat_ame":
        b = m.barre(a.barre)
        j = joint_du_support(m, b.i if a.bout == "i" else b.j, a.support)
        r["joint"] = j.id if j else None
        r["travers"] = plat_en_travers(m, a)
        if sup is not None:
            r["platine"] = platine_prolongee(m, a, sup)
    return r


class Nuances:
    """Section et acier de chaque barre, acier de chaque platine : lus au catalogue une seule fois, pour ne jamais prendre l'un pour l'autre."""

    def __init__(self, m: ModeleStructure, profils: dict, materiaux: dict):
        self.m, self.profils, self.materiaux, self._barres = m, profils, materiaux, {}

    def barre(self, i: str) -> tuple[ec.Section, ec.Acier]:
        b = self.m.barre(i)
        cle = b.profil, b.materiau
        if cle not in self._barres:
            s = section_du_catalogue(b.profil, self.profils[b.profil])
            self._barres[cle] = s, acier_du_catalogue(b.materiau, self.materiaux[b.materiau], s.t_max)
        return self._barres[cle]

    def platine(self, a: Assemblage) -> ec.Acier:
        nom = a.acier or self.m.barre(a.barre).materiau
        if nom not in self.materiaux:
            raise DonneesInvalides(f"Acier des platines absent du catalogue : {nom}.")
        return acier_du_catalogue(nom, self.materiaux[nom], max((a.cotes.get(c, 0.0) for c in ("tp", "tg", "ts", "ta")), default=0.0))


def _soudure_du_joint(m: ModeleStructure, r: ResultatAnalyse, j: Assemblage, source: str, nuances: Nuances) -> float:
    """Taux des cordons des platines d'un joint de continuité, au plus sollicité de ses deux bouts. Calculé une seule fois : plusieurs pannes partagent le joint."""
    g, ap = m.reglages, nuances.platine(j)
    memo = _memoire(r, "soudures_des_joints")
    pieces = tuple((s.forme, tuple(s.d.items()), a.fy, a.fu) for s, a in map(nuances.barre, (j.barre, j.support)))
    cle = (j.barre, j.bout, j.support, source, r.signature(source), j.diametre, j.classe, ap.fy, ap.fu, tuple(sorted(j.cotes.items())), pieces, g.gamma_m0, g.gamma_m1, g.gamma_m2)
    if cle not in memo:
        memo[cle] = _taux_soudure_du_joint(m, r, j, source, nuances)
    return memo[cle]


def _taux_soudure_du_joint(m: ModeleStructure, r: ResultatAnalyse, j: Assemblage, source: str, nuances: Nuances) -> float:
    """Chaque barre avec sa propre section et son propre acier, la platine avec le sien."""
    k = ec.Coefficients(m.reglages.gamma_m0, m.reglages.gamma_m1, m.reglages.gamma_m2, m.reglages.origine)
    n = m.barre(j.barre).i if j.bout == "i" else m.barre(j.barre).j
    u, ap = 0.0, nuances.platine(j)
    for i, bout in ((j.barre, j.bout), (j.support, "i" if m.barre(j.support).i == n else "j")):
        e = _efforts(r, i, bout, source)
        cs = _controler(j, *nuances.barre(i), None, None, ap, k, e["N"], abs(e["Vz"]), -e["My"], hors_plan(j, e))
        u = max(u, *(c.taux or 0.0 for c in cs if c.code in ("soudure_semelle", "soudure_ame")))
    return u


def barres_par_noeud(m: ModeleStructure) -> dict[str, list]:
    r: dict[str, list] = {}
    for b in m.barres:
        r.setdefault(b.i, []).append(b)
        r.setdefault(b.j, []).append(b)
    return r


def contexte_du_noeud(m: ModeleStructure, r: ResultatAnalyse, a: Assemblage, source: str, sup: ec.Section, asup: ec.Acier, au_noeud: dict[str, list] | None = None, nuances: Nuances | None = None) -> dict[str, float]:
    """Ce qu'un assemblage demande de savoir sur son voisinage, sous une combinaison. Voir `contextes_du_noeud`, à préférer pour plusieurs combinaisons."""
    return contextes_du_noeud(m, r, a, sup, asup, au_noeud, nuances)(source)


def contextes_du_noeud(m: ModeleStructure, r: ResultatAnalyse, a: Assemblage, sup: ec.Section, asup: ec.Acier, au_noeud: dict[str, list] | None = None, nuances: Nuances | None = None) -> Callable[[str], dict[str, float]]:
    """Fonction qui rend, pour une combinaison, ce qu'un assemblage demande de savoir sur son voisinage. La géométrie n'est lue qu'une fois ; la fonction ne vaut plus si le modèle change.

    noeud_tube : angle avec la membrure, et contrainte de la membrure la plus comprimée. encastrement, soude : plus forte compression longitudinale de l'âme du
    support au nœud, à la racine du congé (MPa). plat_ame : effort normal que reçoit la paroi du support, résultante des barres qui arrivent au même nœud. plat_ame, gousset : compression
    longitudinale du support, rapportée à fy. nuances : aciers et sections du modèle ; sans elles, une attache au droit d'un joint reste non vérifiée. au_noeud : `barres_par_noeud`, pour ne pas la refaire à chaque appel."""
    xyz = lambda i: np.array(m.point(i).xyz)  # noqa: E731
    axe = lambda b: _axes_memorises(tuple(m.point(b.i).xyz), tuple(m.point(b.j).xyz), b.angle)[0]  # noqa: E731

    b, bs = m.barre(a.barre), m.barre(a.support)
    noeud = b.i if a.bout == "i" else b.j
    x = float(np.linalg.norm(xyz(noeud) - xyz(bs.i)))
    if a.type == "gousset":
        f, sinus = face_du_gousset(m, a)
        return lambda source: {"face": f, "sinus": sinus, "n": compression_du_support(r, a.support, source, x, sup, asup)}
    if a.type == "noeud_tube":
        c = abs(float(axe(b) @ axe(bs)))
        sinus = math.sqrt(max(0.0, 1 - c * c))
        travers = lambda q, bout: (v := axe(q) * (1 if bout == "i" else -1)) - (v @ axe(bs)) * axe(bs)  # noqa: E731
        ici, autres = travers(b, a.bout), []
        for q in (au_noeud or barres_par_noeud(m)).get(noeud, ()):
            bout = "i" if q.i == noeud else "j"
            w = travers(q, bout)
            s2 = float(np.linalg.norm(w))
            if q.id not in (a.barre, a.support) and s2 > 0.3 and float(w @ ici) > 0.9 * s2 * sinus and nuances is not None:  # même face de la membrure
                d2 = nuances.barre(q.id)[0].d
                autres.append((q.id, bout, s2, float(d2.get("b") or d2.get("d") or 0.0), float(d2.get("t") or d2.get("tw") or 0.0)))

        def tube(source):
            e = _efforts_du_support(r, source, a.support)
            s = np.abs(e["My"]) * 1e6 / sup.c.Wely + np.abs(e["Mz"]) * 1e6 / sup.c.Welz
            return {"sinus": sinus, "n": float((e["N"] * 1e3 / sup.c.A - s).min() / asup.fy), "voisines": tuple((_efforts(r, i, bout, source)["N"], s2, b2, t2) for i, bout, s2, b2, t2 in autres)}

        return tube
    if a.type in ("encastrement", "soude", "semelle"):
        if a.type == "semelle":
            n, u, w = pose(m, a)
            autre = next(((q.id, "i" if q.i == noeud else "j") for q in m.barres if noeud in (q.i, q.j) and q.id not in (a.barre, a.support) and q.groupe == b.groupe and abs(float(axe(q) @ u)) > 0.999
                          and (q.decalage_y, q.decalage_z) != (0.0, 0.0)), None)
        opposees = []  # poutres qui arrivent sur l'autre face du poteau : leurs moments chargent le même panneau d'âme
        if a.type in ("encastrement", "soude"):
            vers, haut = axe(b) * (1 if a.bout == "i" else -1), _axes_memorises(tuple(xyz(b.i)), tuple(xyz(b.j)), b.angle)[2]
            for q in (au_noeud or barres_par_noeud(m)).get(noeud, ()):
                bout = "i" if q.i == noeud else "j"
                if q.id not in (a.barre, a.support) and float(axe(q) @ vers) * (1 if bout == "i" else -1) < -0.7:
                    opposees.append((q.id, bout, math.copysign(1.0, float(_axes_memorises(tuple(xyz(q.i)), tuple(xyz(q.j)), q.angle)[2] @ haut))))
        d = sup.d
        z = d["h"] / 2 - d["tf"] - (d.get("r") or 0.0) if "tf" in d else (d.get("h") or d.get("d") or 0.0) / 2

        def ame(source):
            plus = {}
            if a.type == "semelle":
                ici_ = lambda q, bout: tuple(float(action_sur_le_support(m, r, q, bout, source) @ v) for v in (n, u, w))  # noqa: E731
                plus = dict(zip("RTW", ici_(a.barre, a.bout), strict=True)) | {"voisine": ici_(*autre) if autre else (0.0, 0.0, 0.0)}
            if opposees:  # β = |1 - M2/M1| ≤ 2 (5.3(8) et (9)), sur les moments du modèle
                M1, M2 = _efforts(r, a.barre, a.bout, source)["My"], sum(s_ * _efforts(r, q, bout, source)["My"] for q, bout, s_ in opposees)
                plus["beta"] = min(2.0, abs(1 - M2 / M1)) if abs(M1) > 1e3 else 2.0
            e = _efforts_du_support(r, source, a.support)
            ici = np.abs(e["x"] - x) < 1e-3
            if not ici.any():
                ici = np.abs(e["x"] - x) == np.abs(e["x"] - x).min()
            return plus | {"sigma": float((-e["N"][ici] * 1e3 / sup.c.A + np.abs(e["My"][ici]) * 1e6 * z / sup.c.Iy).max())}

        return ame
    # Les goussets s'attachent à 0,15 à 0,40 m du nœud. Selon l'étendue des lignes de rupture, chacun charge ou non la même zone de paroi que le plat : on prend la pire des combinaisons,
    # les barres du nœud avec tous les goussets d'un même sens, ou sans aucun.
    en_gousset = {(x.barre, x.bout) for x in m.assemblages if x.type == "gousset"}
    u, voisines = axe(b) * (1 if a.bout == "i" else -1), []
    for q in (au_noeud or barres_par_noeud(m)).get(noeud, ()):
        if q.id == a.support or abs(float(axe(q) @ axe(bs))) > 0.98:
            continue
        bout = "i" if q.i == noeud else "j"
        voisines.append((q.id, bout, q.traction_seule, float(axe(q) @ u), 1 if bout == "i" else -1, (q.id, bout) in en_gousset))
    j = joint_du_support(m, noeud, a.support) if a.type == "plat_ame" else None

    def paroi(source):
        net, goussets = 0.0, [0.0, 0.0]
        for barre, bout, traction_seule, cosinus, sens, gousset in voisines:
            f = _efforts(r, barre, bout, source)["N"]
            v = (max(f, 0.0) if traction_seule else f) * cosinus * sens
            if gousset:
                goussets[int(v > 0)] += v
            else:
                net += v
        return {"N_net": max((net + goussets[0], net + goussets[1], net), key=abs), "n": compression_du_support(r, a.support, source, x, sup, asup)} | (
            {"soudure_joint": _soudure_du_joint(m, r, j, source, nuances), "cordons": (j.cotes["af"], j.cotes["aw"]), "acier_platine": nuances.platine(j)} if j and nuances else {})

    return paroi


def _parois_groupees(m: ModeleStructure, r: ResultatAnalyse, elu: list[str], sortie: dict, efforts: dict, section_de, k: ec.Coefficients) -> None:
    """Goussets voisins sur une même face : si l'espace libre entre deux cordons est inférieur à une fois et demie la largeur plane de la paroi, leurs mécanismes se rejoignent et la paroi est aussi vérifiée d'un seul tenant."""
    faces: dict[tuple, list] = {}
    for a in m.assemblages:
        if a.type != "gousset" or not a.support or a.id not in efforts:
            continue
        b, s = m.barre(a.barre), m.barre(a.support)
        P, Q = (np.array(m.point(q).xyz) for q in (s.i, b.i if a.bout == "i" else b.j))
        R = axes_locaux(P, np.array(m.point(s.j).xyz), s.angle)
        f, sinus = face_du_gousset(m, a)
        vers = axes_locaux(np.array(m.point(b.i).xyz), np.array(m.point(b.j).xyz), b.angle)[0] * (1 if a.bout == "i" else -1)
        cote = 1 if float(R[2 if f == "aile" else 1] @ vers) > 0 else -1
        ls, ex = a.cotes.get("ls", 0.0), a.cotes.get("ex", 0.0)
        faces.setdefault((s.id, f, cote), []).append((float((Q - P) @ R[0]) * 1e3, ls + 2 * ex, a.cotes.get("tg", 0.0), sinus * (1 + 6 * ex / ls if ls else 1.0), a))
    for (sid, f, _), v in faces.items():
        s = m.barre(sid)
        sup, asup = section_de(s)
        if sup.forme != "RHS" and ("tw" not in sup.d or f == "aile"):
            continue
        large = ea.place_du_plat(sup, f) if sup.forme == "RHS" else sup.d["h"] - 2 * (sup.d["tf"] + (sup.d.get("r") or 0.0))
        v.sort(key=lambda x: x[0])
        paquets, cours = [], [v[0]]
        for x in v[1:]:
            if x[0] - x[1] / 2 - max(q[0] + q[1] / 2 for q in cours) < 1.5 * large:
                cours.append(x)
            else:
                paquets.append(cours)
                cours = [x]
        for paquet in (q for q in (*paquets, cours) if len(q) > 1):
            pire, bouts = None, [None if (q := bout_libre(m, x[4], lambda b: section_de(b)[0].d.get("h", 0.0))) is None else q - x[1] / 2 for x in paquet]
            for src in elu:
                N = [efforts[x[4].id][src] * x[3] for x in paquet]
                for signe in (1, -1):
                    actifs = [(x[0], x[1], x[2], e) for x, e in zip(paquet, N, strict=True) if e * signe > 1.0]
                    if len(actifs) < 2:
                        continue
                    n = max(compression_du_support(r, sid, src, x[0] / 1e3, sup, asup) for x in paquet)
                    c = ea.paroi_groupe(actifs, sup, asup, k, n, min((q for q in bouts if q is not None), default=None), f)
                    c.source = src
                    if pire is None or c.taux is None or (pire.taux is not None and c.taux > pire.taux):
                        pire = c
            if pire:
                for x in paquet:
                    y = sortie[x[4].id]
                    y.controles = ordonner([*y.controles, pire])
                    t = [z.taux for z in y.controles if z.taux is not None]
                    y.taux, y.etat = max(t) if t else None, ec.Resultat(y.controles, 0, []).etat


SEUIL_PARALLELE = 4000  # assemblages × combinaisons : en dessous, démarrer des processus coûte plus que le calcul


def _part(ids: list[str], m, r, profils, materiaux) -> list[tuple[VerificationAssemblage, dict | None]]:
    v, tires = _verifier_un_par_un(m, r, profils, materiaux, set(ids))
    return [(v[i], tires.get(i)) for i in ids]


def verifier_assemblages(m: ModeleStructure, r: ResultatAnalyse, profils: dict, materiaux: dict) -> dict[str, VerificationAssemblage]:
    """Chaque assemblage sous toutes les combinaisons ELU, réparti sur les processeurs quand le travail le justifie, puis ce qui demande de les avoir tous : parois communes et rigidités."""
    r.controler_memoires()
    elu = r.sources("ELU")
    ids = [a.id for a in m.assemblages]
    faits = repartir(_part, ids, m, r, profils, materiaux, memoire=r.memoire_par_copie()) if len(ids) * len(elu) > SEUIL_PARALLELE and len(set(ids)) == len(ids) else None
    if faits is None:
        sortie, tires = _verifier_un_par_un(m, r, profils, materiaux)
    else:
        sortie, tires = {i: x for i, (x, _) in zip(ids, faits, strict=True)}, {i: t for i, (_, t) in zip(ids, faits, strict=True) if t is not None}
    g = m.reglages

    def section_de(b):
        s = section_du_catalogue(b.profil, profils[b.profil])
        return s, acier_du_catalogue(b.materiau, materiaux[b.materiau], s.t_max)

    _parois_groupees(m, r, elu, sortie, tires, section_de, ec.Coefficients(g.gamma_m0, g.gamma_m1, g.gamma_m2, g.origine))
    _rigidites(m, r, profils, materiaux, sortie)
    souples = premier_ordre_insuffisant(m, r, profils, materiaux)
    for a in m.assemblages:
        vus, x = [souples[b] for b in (a.barre, a.support) if b in souples], sortie[a.id]
        if vus and x.controles:
            x.controles = ordonner([*x.controles, controle_second_ordre(*min(vus))])
            x.etat = ec.Resultat(x.controles, 0, []).etat
    return sortie


def _verifier_un_par_un(m: ModeleStructure, r: ResultatAnalyse, profils: dict, materiaux: dict, seuls: set[str] | None = None) -> tuple[dict[str, VerificationAssemblage], dict[str, dict[str, float]]]:
    """Vérifications des assemblages demandés, et effort normal des goussets sous chaque combinaison."""
    elu = r.sources("ELU")
    if not elu:
        raise DonneesInvalides("Aucune combinaison ELU : la vérification des assemblages a besoin de combinaisons.")
    g = m.reglages
    k = ec.Coefficients(g.gamma_m0, g.gamma_m1, g.gamma_m2, g.origine)
    barres, sortie = {b.id: b for b in m.barres}, {}
    tires: dict[str, dict[str, float]] = {}
    au_noeud, nuances = barres_par_noeud(m), Nuances(m, profils, materiaux)
    for a in m.assemblages:
        if seuls is not None and a.id not in seuls:
            continue
        x = sortie[a.id] = VerificationAssemblage(a.id, TYPES_ASSEMBLAGE[a.type], "Impossible", genre=a.type)
        try:
            b = barres[a.barre]
            s = section_du_catalogue(b.profil, profils[b.profil])
            ac = acier_du_catalogue(b.materiau, materiaux[b.materiau], s.t_max)
            sup = asup = None
            if a.support:
                bs = barres[a.support]
                sup = section_du_catalogue(bs.profil, profils[bs.profil])
                asup = acier_du_catalogue(bs.materiau, materiaux[bs.materiau], sup.t_max)
            ap = nuances.platine(a)
            if a.type == "semelle" and sup:
                pose(m, a, (s.d["h"] + sup.d["h"]) / 2)
            pires: dict[str, ec.Controle] = {}
            fixe = contexte_fixe(m, a, lambda b: section_du_catalogue(b.profil, profils[b.profil]).d.get("h", 0.0), sup)
            efforts = {src: efforts_du_bout(r, a, src) for src in elu}
            if a.type == "gousset":
                tires[a.id] = {src: max(e["N"], 0.0) if b.traction_seule else e["N"] for src, e in efforts.items()}
            # le tri par les seuls efforts du bout ne vaut que si rien d'autre ne change d'une combinaison à l'autre : ni effort net du nœud, ni compression du support (D45)
            retenues = elu if a.type == "pied" or a.type in AVEC_CONTEXTE else _non_dominees(efforts, b.traction_seule)
            contexte = contextes_du_noeud(m, r, a, sup, asup, au_noeud, nuances) if a.type in AVEC_CONTEXTE and sup else lambda src: {}
            betas, efface = [], 0.0
            for src in retenues:
                e = efforts[src]
                bruit = lambda v, ref: 0.0 if abs(v) < ref else v  # noqa: E731
                N, V, M = bruit(e["N"], 1.0), bruit(tranchant(a, e, s.forme == "RHS"), 1.0), bruit(-e["My"], 1e3)
                if b.traction_seule:  # détendue, elle ne garde que la part axiale de son poids
                    N = max(N, 0.0)
                ctx = contexte(src)
                if "beta" in ctx and abs(M) > 0.02 * s.c.Wely * ac.fy:
                    betas.append(ctx["beta"])
                cs = _controler(a, s, ac, sup, asup, ap, k, N, V, M, ctx | fixe | hors_plan(a, {q: bruit(e[q], 1.0 if q == "Vy" else 1e3) for q in ("Vy", "Mt", "Mz")}))
                cs = completer(cs, ea.EXIGENCES[a.type], N=N, V=V, M=abs(M), tiges=int(a.cotes.get("tiges", 0)), Mz=bruit(e["Mz"], 1e3), Mt=bruit(e["Mt"], 1e3))
                negl = {"N": 0.01 * s.c.A * ac.fy, "Vy": 0.02 * s.c.Avy * ac.fy / math.sqrt(3), "Mz": 0.02 * s.c.Welz * ac.fy, "Mt": 0.02 * ac.fy * s.c.It / s.t_max}
                if a.type in ("platine_articulee", "plat_ame", "semelle") and abs(M) > 0.02 * s.c.Wely * ac.fy:
                    cs.append(ec.Controle("moment_inattendu", "Moment dans un assemblage articulé", "5.1", None,
                                          motif="la barre transmet un moment à ce bout dans le modèle : articulez-la, ou choisissez un encastrement"))
                if a.type == "gousset" and V > 0.1 * abs(N) and V > 1e3:
                    cs.append(ec.Controle("tranchant", "Effort tranchant dans le gousset", "—", None, motif="seul l'effort normal est vérifié"))
                for q, n_ in (("Vy", "Effort tranchant Vy"), ("Mz", "Moment Mz"), ("Mt", "Torsion")):
                    if abs(e[q]) > negl[q] and a.type not in ("encastrement", "continuite") and a.type != "pied" and not (q == "Vy" and (a.type == "semelle" or a.type == "soude" and s.forme == "RHS")):
                        cs.append(ec.Controle(f"hors_plan_{q}", f"{n_} dans l'assemblage", "—", None, motif="effort hors du plan de l'assemblage, non vérifié"))
                if a.type == "soude" and a.face == "ame" and abs(M) > 0.02 * s.c.Wely * ac.fy:
                    cs.append(ec.Controle("moment_ame", "Moment transmis à l'âme du support", "—", None, motif="flexion de l'âme du support non programmée"))
                if a.type in ("platine_articulee", "plat_ame") and 0 < abs(N) < negl["N"]:
                    cs = [z for z in cs if z.code != "effort_normal"]
                    efface = max(efface, abs(N))
                for z in cs:
                    z.source = src
                    z.taux = None if z.taux is None else float(z.taux)
                    garder_le_pire(pires, z)
            x.controles = ordonner(pires.values())
            t = [z.taux for z in x.controles if z.taux is not None]
            x.taux = max(t) if t else None
            x.etat = ec.Resultat(x.controles, 0, []).etat
            x.reserves = ["Assemblage supposé perpendiculaire à l'axe de la barre."]
            if betas and max(betas) > a.cotes.get("beta", 0.0) + 0.02:
                x.reserves.append(f"Panneau d'âme : β saisi {a.cotes.get('beta', 0.0):g}, mais les moments des deux poutres du modèle donnent jusqu'à {max(betas):.2f} ; c'est cette valeur qui est employée, combinaison par combinaison (5.3(8)).".replace(".", ",", 2))
            if efface > 1e3:
                x.reserves.append(f"Effort normal de {efface / 1e3:.1f} kN au plus, inférieur à 1 % de la résistance de la barre : non vérifié dans l'assemblage.".replace(".", ",", 1))
            if a.type == "gousset" and a.cotes.get("plans") == 2:
                x.reserves.append("Deux plans de cisaillement : deux cornières dos à dos sont supposées. Le modèle, la vérification de la barre, la maquette et la nomenclature n'en portent qu'une.")
            if a.type == "eclisse":
                x.reserves.append("Moment repris par les semelles, effort tranchant par l'âme (2.5). Boulons non précontraints : glissement possible dans les trous. La section nette de la barre au droit du joint reste à couvrir par la vérification de la barre.")
            if a.type == "semelle":
                x.reserves.append("Résultante des barres posées ramenée dans le plan de l'âme du support, par l'appui de leurs semelles : le support n'est pas compté tordu.")
                if not m.options.excentricites:
                    x.reserves.append("L'analyse ignore le décalage de la barre : son effort dans l'axe du support y passe sans bras de levier. Activez les excentricités dans Options.")
            if a.type == "plat_ame":
                x.reserves.append("Paroi du support : les barres attachées par plat au même nœud s'y équilibrent ; les goussets voisins ne sont comptés que s'ils aggravent l'effort.")
            if a.type == "noeud_tube":
                x.reserves.append("Nœud sans recouvrement : écart entre barres voisines au moins égal à la somme de leurs épaisseurs. L'excentricité qui en résulte doit rester entre -0,55·h0 et 0,25·h0 (7.1.5).")
            if a.type == "pied":
                if any(z.code == "ancrage_acier_V" and z.taux for z in x.controles):
                    x.reserves.append("Tiges cisaillées : résistance sans bras de levier (EN 1993-1-8, 6.2.2(7)). Au-delà de ce que l'EN 1992-4 admet avec un mortier de calage de 30 mm, le contrôle est « Partiel ».")
                x.reserves.append("Répartition des efforts dans les tiges par équilibre plastique (6.2.8). Fondation (portance, poinçonnement, ferraillage) à justifier par ailleurs.")
        except KeyError as e:
            x.motif = f"Donnée absente : {e.args[0]}."
        except ErreurCharpente as e:
            x.motif = str(e)
        except ZeroDivisionError:
            x.motif = "Cotes incompatibles entre elles."
    return sortie, tires


def _rigidites(m, r, profils, materiaux, sortie) -> None:
    from . import rigidites as rg

    faits, refus = rg.calculer(m, r, profils, materiaux)
    oublies = set(rg.negligees(m, faits))
    n = lambda v: f"{v:,.0f}".replace(",", " ")  # noqa: E731
    for i, x in faits.items():
        sortie[i].rigidite = x
        sortie[i].reserves.append(f"Rigidité en rotation (6.3) : Sj,ini = {n(x.courbe.Sini / 1e6)} kN.m/rad, assemblage {x.classe} (5.2.2). "
                                  + ("L'analyse le suppose parfaitement rigide : reprenez les rigidités calculées dans l'analyse." if i in oublies else
                                     "L'analyse le prend rigide." if x.classe == "rigide" else f"L'analyse emploie la raideur inscrite dans la barre ; {n(x.kN_m)} kN.m/rad d'après ce calcul."))
    for i, t in refus.items():
        sortie[i].reserves.append(f"Rigidité en rotation : {t[:1].lower() + t[1:]}.")


def bilan(v: dict[str, VerificationAssemblage], m: ModeleStructure) -> list[str]:
    n = lambda e: [x.id for x in v.values() if x.etat == e]  # noqa: E731
    r = [f"{len(n('Contrôles satisfaits'))} assemblage(s) sur {len(v)} satisfont les contrôles réalisés selon {ea.NORME}."] if v else []
    for e, t in (("Non satisfait", "Assemblages NON SATISFAITS"), ("Incomplet", "Assemblages à vérification INCOMPLÈTE"), (PARTIEL, "Assemblages à vérification PARTIELLE, méthode hors norme non validée, à justifier par un autre moyen"), ("Impossible", "Assemblages : vérification IMPOSSIBLE")):
        if n(e):
            r.append(f"{t} : {', '.join(n(e)[:25])}.")
    faits = {(a.barre, a.bout) for a in m.assemblages}
    manque = 2 * len(m.barres) - len(faits)
    if manque:
        r.append(f"{manque} bout(s) de barre sur {2 * len(m.barres)} n'ont aucun assemblage défini : ils ne sont PAS VÉRIFIÉS.")
    r.append("NON TRAITÉ par ces contrôles : " + ", ".join(ea.NON_TRAITE) + ".")
    return r
