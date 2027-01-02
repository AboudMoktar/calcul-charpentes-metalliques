"""Vérification des barres du modèle selon l'Eurocode 3, à partir de l'analyse à jour. Rien n'est calculé si une donnée manque : c'est dit."""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace

import numpy as np

from ..donnees.catalogues import normaliser
from ..domaine.erreurs import DonneesInvalides, ErreurCharpente
from ..domaine.qualification import Qualification, etat_global, ordonner, qualifier
from ..domaine.unites import convertir
from ..normes import ec3_barres as ec
from ..parallele import repartir
from ..normes.deversement import Conditions, Maintien
from ..sections.bibliotheque import tubes_a_chaud
from ..sections.geometrie import FORMES
from . import reductions
from .analytique import _Nuage
from .combinaisons import PONT
from .imperfections import DefautEnArc
from .modele import ModeleStructure, ParametresBarre, ReglagesEC3
from . import maintiens_reels
from .pieces_continues import Piece, Pieces
from .pieces_continues import fleche as fleche_de_piece
from .resultats import ResultatAnalyse

ETAT_IMPOSSIBLE = "Impossible"


SATISFAIT = "Contrôles satisfaits"
CALCULES = "Contrôles calculés satisfaits, vérification incomplète"
CONVIENT = (SATISFAIT, CALCULES)
AMPLIFIABLE = 3.0  # αcr sous lequel l'amplification 1 / (1 - 1/αcr) n'est plus admise (EN 1993-1-1, 5.2.2(5)B)
HORS_PROGRAMME = {"galets", "torsion_rail", "maintien_lateral"}  # contrôles exigés et non programmés, ou faute de données : ils rendent la barre « Incomplet », et changer de profilé n'y ferait rien


def _galets(m: ModeleStructure) -> dict[str, bool]:
    """Poutres de roulement : celles qui portent les galets d'un pont, posés sur elles ou sur leurs points, et celles qui les prolongent en ligne droite. Vrai si un couple de torsion y est posé."""
    cas = {c.id for c in m.cas if c.categorie == PONT}
    r = {b: False for e in m.equipements if e.genre == "pont" for f in e.voies for b in f}
    for c in m.charges_barres:
        if c.cas in cas and c.genre in ("ponctuelle", "moment"):
            r[c.barre] = r.get(c.barre, False) or c.genre == "moment"
    sans_rail = {b for e in m.equipements if e.genre == "pont" and e.donnees.get("hauteur_rail") in (None, "") for f in e.voies for b in f}  # un des ponts de la voie n'a pas décrit son rail : sa torsion n'est pas posée
    points = {c.point for c in m.charges_points if c.cas in cas and (c.fx or c.fy or c.fz)}
    if not r and not points:
        return r
    P = {p.id: np.array(p.xyz, float) for p in m.points}
    sens = {b.id: (P[b.j] - P[b.i]) / (np.linalg.norm(P[b.j] - P[b.i]) or 1.0) for b in m.barres}
    au_point: dict[str, list[str]] = {}
    for b in m.barres:
        if abs(sens[b.id][2]) < 0.1:  # une poutre de roulement est horizontale
            for p in (b.i, b.j):
                au_point.setdefault(p, []).append(b.id)
    droit = lambda a, b: a != b and abs(float(sens[a] @ sens[b])) > 0.999  # noqa: E731
    for p in points:  # galet sur un nœud : les barres qui s'y prolongent ; à défaut, toutes les barres horizontales qui y arrivent
        ici = au_point.get(p, [])
        for b in [a for a in ici if any(droit(a, b) for b in ici)] or ici:
            r.setdefault(b, False)
    barres, pile = {b.id: b for b in m.barres}, [b for b in r if b in sens]
    while pile:
        a = pile.pop()
        for p in (barres[a].i, barres[a].j):
            for b in au_point.get(p, ()):
                if b not in r and droit(a, b):
                    r[b] = r[a]
                    pile.append(b)
    return {b: v and b not in sans_rail for b, v in r.items()}


@dataclass
class VerificationBarre:
    barre: str
    profil: str
    etat: str  # Contrôles satisfaits | Non satisfait | Incomplet | Impossible | Exclue
    taux: float | None = None
    classe: int = 0
    controles: list[ec.Controle] = field(default_factory=list)
    reserves: list[str] = field(default_factory=list)
    motif: str = ""
    domaine: str = "barre"  # « barre_hors_reference » : section pour laquelle aucun cas publié n'est rejoué

    @property
    def etat_calculable(self) -> str:
        """Sert à choisir un profilé, jamais à conclure : état des seuls contrôles calculés, quand il ne manque que ce qu'aucun profilé ne changerait (HORS_PROGRAMME) ou qu'une méthode n'est pas validée. Il porte alors son propre nom, CALCULES : il peut être montré sans passer pour « Contrôles satisfaits »."""
        if self.etat not in ("Incomplet", "Partiel"):
            return self.etat
        e = etat_global(replace(c, partiel="") for c in self.controles if c.code not in HORS_PROGRAMME)
        return CALCULES if e == SATISFAIT else e

    @property
    def manque(self) -> str:
        """Pourquoi la vérification n'est pas complète, en une ligne. Vide si elle l'est."""
        return " ; ".join(dict.fromkeys(f"{c.libelle} : {c.motif or c.partiel}" for c in self.controles if c.etat in ("non_traite", "partiel")))

    @property
    def qualification(self) -> Qualification:
        return qualifier(self.controles, self.domaine, self.motif if self.etat in (ETAT_IMPOSSIBLE, "Exclue") else "")

    @property
    def dominant(self) -> ec.Controle | None:
        t = [c for c in self.controles if c.taux is not None]
        return max(t, key=lambda c: c.taux) if t else None


def _v(car: dict, code: str, unite: str) -> float | None:
    c = car.get(code)
    return convertir(float(c["valeur"]), c["unite"], unite) if isinstance(c, dict) and c.get("valeur") not in (None, "") else None


def _fabrication(nom: str, forme: str, d: dict, car: dict) -> str | None:
    """Un tube suit la courbe de flambement de sa fabrication. Celle qui est écrite au catalogue ; à défaut, à chaud si c'est un tube de la bibliothèque EN 10210, sinon inconnue."""
    if forme not in ("RHS", "CHS"):
        return None
    f = (car.get("fabrication") or {}).get("valeur")
    if f in ("lamine", "forme_a_froid"):
        return f
    ref = tubes_a_chaud().get(normaliser(nom))
    return "lamine" if ref and all(abs(d.get(k, 0.0) - v) < 1e-6 for k, v in ref.items()) else ""


def section_du_catalogue(nom: str, car: dict) -> ec.Section:
    """Section EC3 d'un profilé du catalogue : sa forme et ses dimensions sont indispensables, et doivent redonner ses caractéristiques."""
    forme = (car.get("forme") or {}).get("valeur")
    if forme not in FORMES:
        raise DonneesInvalides(f"{nom} : forme de section inconnue. Choisissez-la au catalogue (I, U, L, tube…) et complétez les dimensions.")
    d = {k: v for k in ("h", "b", "tw", "tf", "r", "ri", "r2", "t", "d", "b2", "tf2") if (v := _v(car, k, "mm")) is not None}
    s = ec.Section.creer(nom, forme, d, _fabrication(nom, forme, d, car))
    for code, unite, val in (("A", "mm²", s.c.A), ("Iy", "mm⁴", s.c.Iy), ("Iz", "mm⁴", s.c.Iz)):
        x = _v(car, code, unite)
        if x and abs(x / val - 1) > 0.03:
            raise DonneesInvalides(f"{nom} : {code} au catalogue s'écarte de {abs(x / val - 1) * 100:.0f} % de la valeur calculée avec ses dimensions. Corrigez l'un ou l'autre.")
    return s


def acier_du_catalogue(nom: str, car: dict, t: float) -> ec.Acier:
    """Limites selon l'épaisseur (mm) : fy, fu jusqu'à 40 mm, fy_80, fu_80 au-delà si elles sont renseignées."""
    fin = t > 40 and "fy_80" in car
    fy, fu, E, G = _v(car, "fy_80" if fin else "fy", "MPa"), _v(car, "fu_80" if fin else "fu", "MPa"), _v(car, "E", "MPa"), _v(car, "G", "MPa")
    nu, ep = _v(car, "nu", "-"), _v(car, "ep_max", "mm")
    manque = [n for n, v in (("fy", fy), ("fu", fu), ("E", E)) if not v]
    if manque:
        raise DonneesInvalides(f"{nom} : {', '.join(manque)} absent(s) du catalogue.")
    if ep and t > ep:
        raise DonneesInvalides(f"{nom} : valeurs données jusqu'à {ep:g} mm d'épaisseur, la section atteint {t:g} mm.")
    if t > 40 and "fy_80" not in car and not ep:
        raise DonneesInvalides(f"{nom} : épaisseur de {t:g} mm. Indiquez fy pour cette épaisseur, ou l'épaisseur maximale couverte.")
    return ec.Acier(nom, fy, fu, E, G or E / (2 * (1 + (nu or 0.3))))


def _efforts(r: ResultatAnalyse, barre: str, source: str, k_mz: float = 1.0) -> ec.Efforts:
    e = r.efforts(source, barre, 7 if len(r._t[barre]) > 3 else 11)
    o = np.argsort(e["x"], kind="stable")
    net = lambda k: np.where(np.abs(e[k][o]) < 1e-9, 0.0, e[k][o])  # noqa: E731 — bruit numérique
    return ec.Efforts(source, e["x"][o] * 1e3, *(net(k) * u for k, u in (("N", 1e3), ("Vy", 1e3), ("Vz", 1e3), ("Mt", 1e6), ("My", 1e6), ("Mz", 1e6 * k_mz))))


def boulons_par_aile(m: ModeleStructure) -> dict[str, int]:
    """Boulons en file, dans la direction de la barre, de chaque barre attachée par gousset à ses deux bouts : le plus petit des deux nombres. Un seul bout défini : absente."""
    n: dict[str, dict[str, int]] = {}
    for a in m.assemblages:
        if a.type == "gousset":
            n.setdefault(a.barre, {})[a.bout] = int(a.cotes.get("n", 0))
    return {b: min(v.values()) for b, v in n.items() if len(v) == 2}


def bouts_attaches_a_des_barres(m: ModeleStructure, ids: set[str]) -> set[str]:
    """Barres dont chaque bout arrive sur une autre barre : seule disposition d'une barre de treillis entre membrures."""
    n: dict[str, int] = {}
    for b in m.barres:
        for p in (b.i, b.j):
            n[p] = n.get(p, 0) + 1
    if not (choix := [b for b in m.barres if b.id in ids]):
        return set()
    seuls = {p for b in choix for p in (b.i, b.j) if n[p] < 2}
    if seuls:  # un bout seul peut encore se poser au milieu d'une barre
        nuage = _Nuage({p.id: p for p in m.points})
        poses = {q for b in m.barres for _, q in nuage.sur(b)[1:-1]}
        seuls -= poses
    return {b.id for b in choix if b.i not in seuls and b.j not in seuls}


LIGNES = {"ame": "dans le plan de l'âme", "gravite": "à l'aplomb du centre de gravité", "cisaillement": "au centre de cisaillement", "tenue": "sans effet sur la rotation, retenue sur toute la longueur"}
GAMMA_POIDS = 1.35  # le poids propre passe toujours au centre de gravité ; son coefficient le plus fort, quelle que soit la combinaison


def _position_des_charges(v: ParametresBarre, s: ec.Section) -> tuple[float | None, float]:
    """(distance de la ligne d'action au centre de cisaillement, couple réparti du poids propre), mm et N. Seuls les profils en U ont leur centre de cisaillement hors du plan de l'âme."""
    if s.forme not in ("U", "UPN"):
        return 0.0, 0.0
    if v.ligne_charge in ("inconnue", "tenue"):
        return (None if v.ligne_charge == "inconnue" else 0.0), 0.0
    eg = s.c.e_cisaillement + s.c.ys
    return {"ame": s.c.e_cisaillement + s.d["tw"] / 2, "gravite": eg, "cisaillement": 0.0}[v.ligne_charge], 0.0 if v.ligne_charge == "gravite" else GAMMA_POIDS * 78.5e-6 * s.c.A * (eg - (0.0 if v.ligne_charge == "cisaillement" else s.c.e_cisaillement + s.d["tw"] / 2))


def _parametres(v: ParametresBarre, L: float, s: ec.Section, boulons: int = 0, treillis: bool = False, libre: str = "", retourne: bool = False) -> ec.Parametres:
    """retourne : l'axe z de la barre descend ; les mots « supérieure » et « inférieure » désignent toujours la semelle physique du haut et du bas. libre : bout que rien ne tient dans le modèle, quand l'utilisateur n'a rien dit du déversement."""
    h = s.d.get("h") or s.d.get("d") or 0.0
    haut, bas, axe = h / 2, -h / 2, 0.0  # depuis le centre de cisaillement
    if s.forme == "PRS" and not s.bisymetrique:
        zc = s.dissymetrie[0]
        haut, bas, axe = h - zc, -zc, s.c.zs - zc
    milieu = (haut + bas) / 2
    if retourne:
        haut, bas = bas, haut
    tenue = {"superieure": haut, "inferieure": bas, "axe": axe, "section": 0.0}
    dev = None if v.deversement == "empeche" else Conditions(
        debut={"debut_libre": "libre", "fin_libre": "encastre", "encastree": "encastre"}.get(v.deversement, "fourche"),
        fin={"fin_libre": "libre", "debut_libre": "encastre", "encastree": "encastre"}.get(v.deversement, "fourche"),
        maintiens=[] if libre else [Maintien(min(t.x, L) * 1e3, tenue[t.position], t.position == "section") for t in v.maintiens if 1e-3 < t.x < L - 1e-3])
    if dev and libre:  # encastrement où la section reste libre de gauchir, côté sûr
        dev = Conditions("libre", "encastre_gauchi") if libre == "debut" else Conditions("encastre_gauchi", "libre")
    mm = lambda x: (x or L) * 1e3  # noqa: E731
    return ec.Parametres(L * 1e3, mm(v.Lcr_y), mm(v.Lcr_z), v.Lcr_T * 1e3 if v.Lcr_T else None, v.deplacable_y, v.deplacable_z, dev,
                         {"haut": haut, "centre": milieu, "bas": bas}[v.charge], v.aire_nette * 100 if v.aire_nette else None, v.flexion_negligee, boulons, v.maintien_bouts, v.origine_maintien, treillis, *_position_des_charges(v, s))


def _longueurs(v: ParametresBarre, pc: Piece, L: float, saisi: bool, penche: tuple[bool, bool], tenus: set[str], calmes: set[str]) -> tuple[ParametresBarre, float, str, list[str]]:
    """Longueurs laissées vides : celles de la pièce entre points tenus, doublées pour une console. Rend (paramètres complétés, longueur de déversement, bout libre, ce qu'il faut en dire).

    penche : pour les plans y et z, analyse au second ordre avec un défaut d'aplomb dans cette direction ; le balancement est alors dans les efforts (5.2.2(7)b). tenus : plans dont la fixité des points est établie. calmes : plans où l'ossature flambe d'ensemble, sans que cette barre y compte."""
    neuf, dits = {}, []
    nb = lambda x: f"{x:.2f}".replace(".", ",")  # noqa: E731
    for champ, t, plan, sur_deforme in (("Lcr_y", pc.y, "fort", penche[0]), ("Lcr_z", pc.z, "faible", penche[1])):
        if getattr(v, champ) or champ == "Lcr_z" and saisi and not (t.L > L * (1 + 1e-9) or t.libre):
            continue
        neuf[champ] = t.L * (2.0 if t.libre and not sur_deforme else 1.0)
        if t.libre:
            dits.append(f"Bout {t.points[0] if t.libre == 'debut' else t.points[1]} tenu par rien dans le modèle : console de {nb(t.L)} m, {champ.replace('_', ',')} = {nb(neuf[champ])} m. Saisissez la longueur si un ouvrage non représenté la tient.")
        elif t.L > L * (1 + 1e-9):
            dits.append(f"Pièce en {len(t.morceaux)} barres ou plus : rien ne tient les nœuds intermédiaires dans le plan {plan}. {champ.replace('_', ',')} = {nb(t.L)} m, de {t.points[0]} à {t.points[1]}.")
    entre = [k for k, t in (("Lcr_y", pc.y), ("Lcr_z", pc.z)) if k in neuf and not t.libre]
    noms = lambda q: " et ".join(k.replace("_", ",") for k in q)  # noqa: E731
    if sur := [k for k in entre if k[-1] in tenus]:
        dits.append(f"Longueurs de flambement non saisies ({noms(sur)}) : longueur entre points tenus par un appui ou par une autre barre, que l'ossature tient assez (aucun flambement d'ensemble de ces points sous 10 fois les charges ELU, 5.2.1).")
    if peu := [k for k in entre if k[-1] in calmes and k not in sur]:
        dits.append(f"Longueurs de flambement non saisies ({noms(peu)}) : longueur entre points tenus par un appui ou par une autre barre. L'ossature a un flambement d'ensemble sous 10 fois les charges ELU, dont cette barre n'est pas la cause, faute d'un effort normal notable : il est dit sur les barres qui le causent.")
    if non := [k for k in entre if k not in sur and k not in peu]:
        dits.append(f"Longueurs de flambement non saisies ({noms(non)}) : longueur entre points tenus par un appui ou par une autre barre, supposés fixes" + (", y compris hors du plan de l'analyse." if pc.hors_plan else "."))
    LT, libre = (L, "") if saisi else (pc.z.L, pc.z.libre)
    return v.model_copy(update=neuf), LT, libre, dits


def _points_souples(b, v: ParametresBarre, w: ParametresBarre, L: float, s: ec.Section, a: ec.Acier, fixite: maintiens_reels.Fixite, libres: dict[str, str]) -> tuple[dict[str, tuple[float, float, bool, bool]], list[str], list[ec.Controle]]:
    """Longueurs laissées vides, quand l'ossature laisse se déplacer les points supposés tenus (maintiens_reels). Une longueur saisie n'est jamais changée : l'écart est dit.

    Rend les longueurs et les nœuds déplaçables de chaque combinaison concernée (ec3_barres.Parametres.par_combinaison), en mm. libres : plan → bout de console. La longueur double y est exacte sur un pied rigide, et la borne de Dunkerley 3,6 % plus
    longue : seul un pied plus souple l'allonge."""
    par, dits, cs = {}, [], []
    nb = lambda x: f"{x:.2f}".replace(".", ",")  # noqa: E731
    base = [(w.Lcr_y or L) * 1e3, (w.Lcr_z or L) * 1e3, w.deplacable_y, w.deplacable_z]
    for k, (plan, champ, inertie) in enumerate((("y", "Lcr_y", s.c.Iy), ("z", "Lcr_z", s.c.Iz))):
        if (b.id, plan) in fixite.manquent and not getattr(v, champ):
            cs.append(ec.Controle("maintien_lateral", "Fixité des points supposés tenus", "5.2.2", None, motif="la rigidité de l'ossature n'a pas permis de la contrôler. Saisissez les longueurs de flambement"))
        Lcr = base[k] / 1e3
        EI = a.E * inertie / 1e9  # kN.m²
        vus = [(x, Leq) for x in fixite.appels.get((b.id, plan), {}).values() if (Leq := math.pi * math.sqrt(EI / x.Ncr)) > (1.05 if libres.get(plan) else 1.02) * Lcr]
        if not vus:
            continue
        x, Leq = min(vus, key=lambda q: q[0].alpha)
        autres = f", et sous {len(vus) - 1} autre{'s' if len(vus) > 2 else ''} combinaison{'s' if len(vus) > 2 else ''}" if len(vus) > 1 else ""
        nom, debut = champ.replace("_", ","), f"Points {x.points[0]} et {x.points[1]}, plan {'fort' if plan == 'y' else 'faible'} : l'ossature les laisse se déplacer, et l'ensemble flambe vers {nb(x.alpha)} fois les charges ELU sous {x.source}{autres} (moins de 10, 5.2.1)."
        if getattr(v, champ):
            dits.append(f"{debut} La longueur saisie, {nom} = {nb(Lcr)} m, les suppose fixes ; d'après ce mode, elle vaudrait {nb(Leq)} m (5.2.2(8)).")
            continue
        for y, q in vus:
            z = par.setdefault(y.source, list(base))
            z[k], z[k + 2] = q * 1e3, z[k + 2] or not y.ventre
        dits.append(f"{debut} {nom} passe de {nb(Lcr)} à {nb(Leq)} m sous cette combinaison (5.2.2(8)).{' Chaque combinaison a sa longueur.' if autres else ''}")
        if plan == "z" and v.deversement == "fourches" and not v.maintiens and s.forme not in ("RHS", "CHS"):
            cs.append(ec.Controle("maintien_lateral", "Déversement : points latéraux", "6.3.5.2", None, motif=f"les points {x.points[0]} et {x.points[1]} ne sont pas fixes en travers : la longueur de déversement entre eux n'est pas justifiée. Contreventez-les, ou décrivez les maintiens réels"))
    return {c: tuple(z) for c, z in par.items()}, dits, cs


def _amplifies(q: dict[str, float], ef: list[ec.Efforts], verifier) -> ec.Controle | None:
    """Barre qui retient une ossature prête à flamber d'ensemble, analysée au premier ordre (5.2.1). q : combinaison → αcr. Tous ses efforts sont multipliés par 1 / (1 - 1/αcr), ceux de la pesanteur compris : c'est le côté sûr. Au-dessus de 1, le taux
    ne prouve donc pas un défaut : la vérification est incomplète, et non refusée. Rien si la barre n'a aucun effort à amplifier."""
    nb = lambda x: f"{x:.2f}".replace(".", ",")  # noqa: E731
    al, pire = min((x, s) for s, x in q.items())
    nom, debut = "Stabilité d'ensemble : efforts amplifiés", f"l'ossature flambe d'ensemble vers {nb(al)} fois les charges ELU sous {pire}, et cette barre la retient"
    suite = "Écran Structure, options d'analyse : cochez « Second ordre », avec un défaut d'aplomb"
    if al < AMPLIFIABLE:
        return ec.Controle("second_ordre", nom, "5.2.2(5)B", None, source=pire, motif=f"{debut}. Sous αcr = 3, le premier ordre ne donne pas ses efforts. {suite}")
    k = {s: 1 / (1 - 1 / x) for s, x in q.items()}
    c = max((c for c in verifier([replace(e, **{n: getattr(e, n) * k[e.source] for n in ("N", "Vy", "Vz", "Mt", "My", "Mz")}) for e in ef if e.source in k]).controles if c.taux is not None), key=lambda c: c.taux, default=None)
    if c is None:
        return None
    f = k[c.source] if c.source in k else max(k.values())
    if not c.taux <= 1:
        return ec.Controle("second_ordre", nom, "5.2.2(5)B", None, source=c.source, motif=f"{debut}. Ses efforts, multipliés par {nb(f)}, donnent un taux de {nb(c.taux)} ({c.libelle}) : le premier ordre ne permet pas de conclure. {suite}")
    return replace(c, code="second_ordre", libelle=f"{nom} ({c.libelle})", article=f"5.2.2(5)B ; {c.article}", valeurs={**c.valeurs, "αcr": (al, ""), "1/(1 - 1/αcr)": (f, "")})


def _aplombs(m: ModeleStructure) -> tuple[np.ndarray, ...]:
    """Directions horizontales où l'analyse porte un défaut d'aplomb : option du second ordre, ou cas de charge équivalents (« …_AX », « …_AY »)."""
    r = []
    if m.options.defaut_aplomb:
        r.append(m.options.direction_aplomb[-1])
    r += [c.id[-1] for c in m.cas if c.categorie == "Défaut d'aplomb" and c.id[-3:-1] == "_A" and any(c.id in q.facteurs for q in m.combinaisons)]
    return tuple(np.eye(3)["XYZ".index(k)] for k in dict.fromkeys(r) if k in "XY")


def _fleches(m: ModeleStructure, r: ResultatAnalyse, v: ParametresBarre, L: float, piece: Piece | None = None) -> tuple[list[ec.Controle], list[str]]:
    els = r.sources("ELS")
    if not (v.fleche_z or v.fleche_y):
        return [], ["Aucune limite de flèche fixée : flèche non vérifiée."]
    if not els:
        return [], ["Aucune combinaison ELS : flèche non vérifiée."]
    if not v.origine_fleche:
        return [], ["Origine de la limite de flèche non renseignée : flèche non vérifiée."]
    cs, notes = [], []
    console = v.deversement in ("debut_libre", "fin_libre")
    for axe, lim in (("z", v.fleche_z), ("y", v.fleche_y)):
        if not lim:
            continue
        t = None if piece is None or console else piece.y if axe == "z" else piece.z
        if t and (len(t.morceaux) > 1 or t.libre):  # pièce en plusieurs barres, ou bout que rien ne tient : la corde de la barre ne dit rien
            R = r.rotation[r._t[v.barre][0], "yz".index(axe) + 1]
            f, src = max(((fleche_de_piece(r, t, q, R), q) for q in els), key=lambda z: z[0])
            cs.append(ec.Controle(f"fleche_{axe}", f"Flèche {axe}" + (" du bout libre" if t.libre else " entre points tenus"), v.origine_fleche, f / (t.L / lim), src, None,
                                  f"f / (L/{lim:g})", {"f": (f * 1e3, "mm"), "limite": (t.L * 1e3 / lim, "mm"), "L": (t.L, "m")}))
            continue
        if console:  # déplacement du bout libre par rapport au bout tenu
            k = "yz".index(axe) + 1
            t = r._t[v.barre]
            pire = max(((abs(float((r.deplacement_bouts(s, t)[1][-1] - r.deplacement_bouts(s, t)[0][0]) @ r.rotation[t[0], k])), s) for s in els), key=lambda x: x[0])
            f, src, x = pire[0], pire[1], None
        else:
            e = r.fleches(v.barre, els)[f"fleche_{axe}"]
            f, src, x = abs(e.valeur), e.source, e.x * 1e3
        cs.append(ec.Controle(f"fleche_{axe}", f"Flèche {axe}" + (" du bout libre" if console else " par rapport à la corde"), v.origine_fleche, f / (L / lim), src, x,
                              f"f / (L/{lim:g})", {"f": (f * 1e3, "mm"), "limite": (L * 1e3 / lim, "mm")}))
    return cs, notes


CABLE = "Câble : son effort est calculé, mais ni sa résistance ni celle de ses ancrages ne sont vérifiées (EN 1993-1-11 non programmée)."
SEUIL_PARALLELE = 6000  # vérifications d'une barre sous une combinaison au-delà desquelles la répartition fait gagner du temps


def _part(ids: list[str], m, r, profils, materiaux, combinaisons, imperfections, souples) -> list[VerificationBarre]:
    v = verifier_modele(m, r, profils, materiaux, ids, None, combinaisons, True, imperfections, souples)
    return [v[i] for i in ids]


def verifier_modele(m: ModeleStructure, r: ResultatAnalyse, profils: dict[str, dict], materiaux: dict[str, dict], barres: list[str] | None = None,
                    progres=None, combinaisons: list[str] | dict[str, set[str]] | None = None, _sur_place: bool = False, imperfections: bool = True, _souples: maintiens_reels.Fixite | None = None) -> dict[str, VerificationBarre]:
    """combinaisons : ELU à considérer, pour toutes les barres ou barre par barre. Sans elle : toutes. _sur_place : une part du travail, sans les maintiens.

    imperfections : faux pendant une recherche de profilés au premier ordre, quand αcr n'est pas encore établi. La conception ne garde le premier ordre que si αcr suffit : la clause 5.3.2(6) ne s'applique alors pas."""
    elu = r.sources("ELU")
    if not elu:
        raise DonneesInvalides("Aucune combinaison ELU : la vérification Eurocode 3 a besoin de combinaisons.")
    par_barre = combinaisons if isinstance(combinaisons, dict) else {}
    if combinaisons is not None and not isinstance(combinaisons, dict):
        elu = [c for c in elu if c in combinaisons]
    g: ReglagesEC3 = m.reglages
    k = ec.Coefficients(g.gamma_m0, g.gamma_m1, g.gamma_m2, g.origine, g.courbes_lt, facteur_f=g.facteur_f)
    second = bool(r.complements.get("second_ordre"))
    arcs = DefautEnArc(m, r) if imperfections else None
    pieces = Pieces(m, r, profils)
    souples = _souples
    roulent = _galets(m)
    penche = bool(m.options.defaut_aplomb) or any(c.categorie == "Défaut d'aplomb" for c in m.cas)
    penchees = _aplombs(m) if second and penche else ()
    if souples is None:
        souples = maintiens_reels.chercher(m, r, pieces, profils, materiaux, elu, penchees, second)
        souples.versent = maintiens_reels.deversements(m, r, pieces, profils, materiaux, elu)
    cache: dict = {}
    memoires: dict = {}
    sortie = {}

    def section_de(b):
        cle = (b.profil, b.materiau)
        if cle not in cache:
            s = section_du_catalogue(b.profil, profils[b.profil])
            cache[cle] = (s, acier_du_catalogue(b.materiau, materiaux[b.materiau], s.t_max))
        return cache[cle]

    choisies = None if barres is None else set(barres)
    liste = [b for b in m.barres if choisies is None or b.id in choisies]
    saisis, boulons = m.tous_parametres(), boulons_par_aile(m)
    treillis = bouts_attaches_a_des_barres(m, {b.id for b in liste} & set(boulons))
    if not _sur_place:
        travail = sum(len(par_barre[b.id]) for b in liste if b.id in par_barre) + sum(b.id not in par_barre for b in liste) * len(elu)
        faits = repartir(_part, [b.id for b in liste], m, r, profils, materiaux, combinaisons, imperfections, souples, avance=(lambda n: progres(n, len(liste))) if progres else None, memoire=r.memoire_par_copie()) if travail > SEUIL_PARALLELE else None
        if faits is not None:
            sortie, liste = {x.barre: x for x in faits}, []
    for n, b in enumerate(liste, 1):
        v = saisis.get(b.id) or ParametresBarre(barre=b.id)
        x = VerificationBarre(b.id, b.profil, "Exclue", motif="Barre exclue de la vérification par l'utilisateur.")
        sortie[b.id] = x
        if progres:
            progres(n, len(liste))
        if v.exclue:
            continue
        if b.cable:
            x.etat, x.motif = "Incomplet", CABLE
            continue
        x.motif = ""
        L = m.longueur(b)
        try:
            cle = (b.profil, b.materiau)
            s, a = section_de(b)
            x.domaine = "barre" if s.forme in ("I", "IPN", "RHS", "CHS") or s.forme == "PRS" and s.bisymetrique else "barre_hors_reference"
            red = reductions.etudier(m, r, b.id, v.reduction) if v.reduction else None
            vu = reductions.vue(m, r, red) if red and red.permise else r
            pires = {min(souples.appels[b.id, plan].values(), key=lambda q: q.alpha).source for plan in "yz" if (b.id, plan) in souples.appels} | ({min(q, key=q.get)} if (q := souples.retiennent.get(b.id)) else set())  # combinaison où l'ensemble flambe le plus tôt : le tri par barre ne la connaît pas
            elus = [c for c in elu if b.id not in par_barre or c in par_barre[b.id] or c in pires]
            k_mz = 2.0 if v.semelle_seule else 1.0
            bl, tr = boulons.get(b.id, 0) if s.forme == "L" else 0, b.id in treillis
            saisi = v.deversement != "fourches" or v.maintiens or v.Lcr_z  # l'utilisateur a dit comment la barre est tenue en travers
            pc = pieces.chercher(b) if not saisi or not v.Lcr_y or v.fleche_z or v.fleche_y else None
            w, LT, libre, dits = v, L, "", []
            if pc:
                R = pieces._local(b)
                w, LT, libre, dits = _longueurs(v, pc, L, saisi, tuple(any(abs(float(R[k] @ q)) >= maintiens_reels.PENCHEE for q in penchees) for k in (2, 1)), *({p for p in "yz" if (b.id, p) in z} for z in (souples.tenus, souples.calmes)))
            par_combinaison, plus, manquent = _points_souples(b, v, w, L, s, a, souples, {"y": pc.y.libre, "z": pc.z.libre} if pc else {})
            dits = [*dits, *plus]
            if not manquent and not saisi and b.id in souples.versent and s.deversable:
                al, pq, c0 = souples.versent[b.id]
                manquent = [ec.Controle("maintien_lateral", "Déversement : points latéraux", "6.3.5.2", None, source=c0, motif=f"l'ossature laisse {pq[0]} et {pq[1]} se déplacer en travers sous l'effort de la semelle comprimée" + (f" (rapport {al:.1f}, 10 demandé)".replace(".", ",", 1) if al else "") + " : la poutre et ce qui la tient peuvent verser ensemble. Contreventez, ou décrivez les maintiens réels")]
            p = _parametres(w, LT, s, bl, tr, libre, retourne=float(r.rotation[r._t[b.id][0], 2, 2]) < -1e-9)
            p.par_combinaison = par_combinaison
            if LT > L * (1 + 1e-9) and not pieces.homogene(b, pc.z):
                raise DonneesInvalides(f"La pièce se prolonge au-delà du nœud, que rien ne tient, par une barre d'un autre profilé ou d'une autre orientation ({', '.join(z[0] for z in pc.z.morceaux[:6])}). Saisissez Lcr,z et les conditions de déversement de cette barre.")
            lire = lambda i, c: _efforts(vu, i, c, k_mz)  # noqa: E731, B023
            if vu is not r and v.reduction == "alpha_n":  # αn vise la charge des étages : les moments, qui viennent surtout d'un seul plancher, restent entiers

                def lire(i, c, vu=vu, k_mz=k_mz):
                    return replace(_efforts(r, i, c, k_mz), N=_efforts(vu, i, c, k_mz).N)

            if LT > L * (1 + 1e-9):
                ef = [ec.Efforts(c, *pieces.assembler(b, pc.z, lambda i, c=c, lire=lire: lire(i, c))) for c in elus]
                p.L = LT * 1e3
            else:
                ef = [lire(b.id, c) for c in elus]
            verifier = lambda ef, s=s, a=a, p=p, memoire=memoires.setdefault((cle, repr((round(p.L, 3), p.zg, p.deversement))), {}): ec.verifier(s, a, k, p, ef, memoire)  # noqa: E731
            e = verifier(ef)
            if q and imperfections and (sous := [x for x in ef if x.source in q]):
                e.controles += [c for c in [_amplifies(q, sous, verifier)] if c]
        except ErreurCharpente as exc:
            x.etat, x.motif = ETAT_IMPOSSIBLE, str(exc)
            continue
        fl, notes = _fleches(m, r, v, L, pc)
        arc = [arcs.controler(b, s, a, ef, {"y": v.Lcr_y, "z": v.Lcr_z})] if arcs else []
        flechie = any(c.code.startswith(("deversement", "interaction")) and (c.taux or 0) > 0.01 for c in e.controles)
        x.controles, x.classe = [*ordonner([*e.controles, *arc]), *(manquent if flechie else ()), *fl], e.classe
        x.reserves = [*e.reserves, *dits, *notes]
        if red:
            x.reserves.append(("Charges d'exploitation réduites : " if red.permise else "Réduction demandée, charges entières gardées. ") + red.texte + ".")
        if not second:
            x.reserves.append("Analyse au premier ordre : vérifiez que αcr est au moins égal à 10 (5.2.1), ou utilisez l'analyse au second ordre.")
        if v.semelle_seule:
            x.reserves.append("Moment Mz compté deux fois : l'effort horizontal est supposé repris par la semelle supérieure seule.")
        if s.forme == "L":
            x.reserves.append("Cornière : l'analyse néglige le couplage des flexions dû au produit d'inertie.")
        if s.forme in ("U", "UPN") and any(float(np.abs(y.Vz).max(initial=0.0)) > 1.0 for y in ef):
            ou = "Position des charges inconnue : la torsion qu'elles créent n'est ni calculée ni vérifiée." if v.ligne_charge == "inconnue" else f"Charges transversales {LIGNES[v.ligne_charge]}" + (f" ({v.origine_ligne.strip()})" if v.origine_ligne.strip() else "") + (
                ", sur déclaration de l'utilisateur : aucune torsion n'en est tirée." if v.ligne_charge == "tenue" else " : leur torsion est vérifiée ici, la barre étant supposée tenue en torsion à ses bouts ; les déplacements de l'analyse ne la comptent pas.")
            x.reserves.append(f"Profil en U : son centre de cisaillement est à {s.c.e_cisaillement:.0f} mm de la face extérieure de l'âme, hors du profil. {ou}")
        if b.traction_seule and any(b.id in d for d in r.complements.get("detendues", {}).values()):
            x.reserves.append("Barre en traction seule, détendue dans certaines combinaisons.")
        if b.id in roulent:
            x.controles.append(ec.Controle("galets", "Pression locale des galets, et fatigue", "EN 1993-6, 5.7, 6.5 et 9", None, motif="pression du galet sur l'âme et la semelle, voilement local et fatigue ne sont pas calculés. À vérifier à part : ils gouvernent souvent une poutre de roulement"))
            if not roulent[b.id]:
                x.controles.append(ec.Controle("torsion_rail", "Torsion due au rail", "EN 1991-3, 2.5.2.1 ; EN 1993-6", None, motif="hauteur du rail et excentrement du galet non donnés : la torsion qu'ils créent n'est pas posée. Donnez-les dans l'écran Équipements"))
        x.taux = max((c.taux for c in x.controles if c.taux is not None), default=None)
        x.etat = etat_global(x.controles)
        if x.taux is not None and not math.isfinite(x.taux):
            x.taux, x.etat = None, "Non satisfait"
    if not _sur_place and any(saisis[i].maintiens for i in sortie if i in saisis):
        from .stabilisation import maintiens

        maintiens(m, r, sortie, section_de)
    if not _sur_place and (m.bracons or any(saisis[i].maintiens for i in sortie if i in saisis)):
        from .bracons import controler

        controler(m, r, sortie, section_de)
    return sortie


def bilan(v: dict[str, VerificationBarre]) -> list[str]:
    """Phrases factuelles. Jamais « conforme » : ce sont des contrôles de barres, pas la justification de l'ouvrage."""
    n = lambda e: [x.barre for x in v.values() if x.etat == e]  # noqa: E731
    nom = lambda ids: ", ".join(ids[:25]) + ("…" if len(ids) > 25 else "")  # noqa: E731
    r = [f"{len(n('Contrôles satisfaits'))} barre(s) sur {len(v)} satisfont les contrôles réalisés selon {ec.NORME}."]
    for e, t in (("Non satisfait", "Contrôles NON SATISFAITS"), ("Incomplet", "Vérification INCOMPLÈTE, au moins un contrôle non traité"), ("Partiel", "Vérification PARTIELLE, au moins un contrôle par une méthode non validée ou hors norme"), (ETAT_IMPOSSIBLE, "Vérification IMPOSSIBLE"),
                 ("Exclue", "Barres EXCLUES de la vérification")):
        if n(e):
            r.append(f"{t} : {nom(n(e))}.")
    r.append("NON TRAITÉ par ces contrôles : " + ", ".join(ec.NON_TRAITE) + ".")
    return r
