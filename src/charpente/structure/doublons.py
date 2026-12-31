"""Doubles comptages : la même action physique entrée deux fois, par une surface et par une barre, par deux surfaces, par un panneau, par le poids propre, ou par sa réaction reportée à la main.

Deux charges qui se ressemblent peuvent être distinctes : une valeur proche ne prouve rien. Le module cherche donc des indices et les pèse :
- « certain » : poids propre demandé par deux cas qui s'ajoutent, ou même désignation, même place et même valeur. L'analyse est refusée tant que l'utilisateur n'a rien corrigé ni déclaré ;
- « probable » : la valeur directe est exactement ce que la surface apporte déjà à cette barre, ou la même désignation est au même endroit. L'enchaînement automatique s'arrête et demande une réponse ;
- « possible » : même nature au même endroit, sans désignation pour les distinguer. Un avertissement, rien de plus.

Rien n'est jamais supprimé par le logiciel. L'utilisateur retire une charge, la désigne, ou déclare les deux distinctes en disant pourquoi. Cette déclaration tombe dès que l'une des deux change.
"""

from __future__ import annotations

import hashlib
import math
import re
import unicodedata
from dataclasses import dataclass, field

import numpy as np

from ..domaine.erreurs import DonneesInvalides
from .modele import A_LA_MAIN, SAISIE, ChargeBarre, ModeleStructure

CERTAIN, PROBABLE, POSSIBLE = "certain", "probable", "possible"
EGAL = 0.01  # deux valeurs « égales » : à 1 %, l'arrondi d'un calcul à la main
EXCLUSIVES = ("Neige", "Vent", "Thermique")  # un seul cas de ces natures à la fois : deux cas différents ne s'ajoutent jamais
MAILLAGE = 12  # points d'essai par côté, pour le recouvrement de deux surfaces


@dataclass
class Doublon:
    niveau: str
    a: str  # première source, en clair
    b: str
    elements: list[str]
    valeurs: str
    risque: str
    cle: str = ""
    declare: str = ""  # motif de l'utilisateur, s'il a déclaré les deux charges distinctes
    ou: tuple = ()  # (« barre », rang) : la charge directe en cause, pour y conduire l'écran

    @property
    def ouvert(self) -> bool:
        return not self.declare

    @property
    def texte(self) -> str:
        return f"Double comptage {self.niveau} : {self.a} et {self.b} ({', '.join(self.elements[:4])}{'…' if len(self.elements) > 4 else ''}). {self.valeurs}. {self.risque}"


def _mots(t: str) -> frozenset[str]:
    """Désignation ramenée à ses mots utiles : sans accents, sans pluriels, sans mots vides."""
    t = unicodedata.normalize("NFD", t.lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return frozenset(m.rstrip("s") for m in re.findall(r"[a-z0-9]+", t) if m not in ("de", "du", "des", "la", "le", "les", "d", "l", "et", "en", "sur", "sous", "charge", "charges"))


def _nb(v: float) -> str:
    return f"{v:.3g}".replace(".", ",") if abs(v) < 1000 else f"{v:.0f}"


def _nom(c, quoi: str) -> str:
    return f"{quoi}{' « ' + c.libelle.strip() + ' »' if c.libelle.strip() else ', sans désignation'}, cas {c.cas}"


def _cle(*x) -> str:
    return hashlib.sha256(repr(sorted(map(repr, x))).encode()).hexdigest()[:24]


def _identite(c) -> tuple:
    d = c.model_dump()
    return tuple(sorted((k, str(v)) for k, v in d.items() if k not in ("origine", "source")))


def simultanes(m: ModeleStructure):
    """fonction(cas1, cas2) → les deux peuvent agir ensemble."""
    cas = {c.id: c for c in m.cas}
    exclus = {frozenset(x) for x in m.incompatibles}
    seuls = {g.nom for g in m.groupes_charges if g.mode == "un_seul"}

    def f(a: str, b: str) -> bool:
        if a == b:
            return True
        x, y = cas.get(a), cas.get(b)
        if x is None or y is None:
            return False
        if x.nature == y.nature and x.nature in (*EXCLUSIVES, "Accidentelle") and not (x.avec == b or y.avec == a):
            return False
        if x.groupe and x.groupe == y.groupe and x.groupe in seuls:
            return False
        return not any(frozenset((p, q)) in exclus for p in (a, x.groupe) for q in (b, y.groupe) if p and q)

    return f


def _vecteur(m, c: ChargeBarre, b, L: float, u: np.ndarray, A, B) -> tuple[np.ndarray, float, float]:
    """(kN/m au début et à la fin dans le repère global, sous forme moyenne ; début ; fin) d'une charge répartie."""
    from .analytique import axes_locaux

    k = "xyz".index(c.direction)
    v = axes_locaux(tuple(A), tuple(B), b.angle)[k] if c.repere == "local" else np.eye(3)[k]
    f = math.sqrt(max(0.0, 1 - u[k] ** 2)) if c.repere == "projete" else 1.0
    fin = min(L if c.b is None else c.b, L)
    return v * f * (c.q1 + (c.q1 if c.q2 is None else c.q2)) / 2, c.a, fin


class _Portee:
    """Ce qu'une charge de surface apporte à une barre : effort total par axe, étendue, et réactions isostatiques aux deux bouts."""

    def __init__(self, morceaux: list[ChargeBarre], L: float):
        self.F, self.a, self.b, self.R = np.zeros(3), L, 0.0, np.zeros((2, 3))
        for c in morceaux:
            k = "xyz".index(c.direction)
            if c.genre == "ponctuelle":
                f, x, a, b = c.q1, c.a, c.a, c.a
            else:
                a, b = c.a, L if c.b is None else c.b
                q2 = c.q1 if c.q2 is None else c.q2
                f = (c.q1 + q2) / 2 * (b - a)
                x = a + (b - a) * (c.q1 + 2 * q2) / (3 * (c.q1 + q2)) if abs(c.q1 + q2) > 1e-12 else (a + b) / 2
            self.F[k] += f
            self.a, self.b = min(self.a, a), max(self.b, b)
            self.R[0][k] += f * (1 - x / L)
            self.R[1][k] += f * x / L


def _pareil(x: float, y: float) -> bool:
    return abs(x - y) <= EGAL * max(abs(x), abs(y)) and abs(x) > 1e-9


def chercher(m: ModeleStructure, sections: dict | None = None, materiaux: dict | None = None) -> list[Doublon]:
    """Tous les doubles comptages possibles, le plus sûr d'abord. sections, materiaux : catalogues, pour comparer au poids propre."""
    r: list[Doublon] = []
    ens = simultanes(m)
    _poids_deux_fois(m, r)
    _saisies_identiques(m, r)
    if m.surfaces:
        _surfaces_et_barres(m, r, ens)
        _surfaces_entre_elles(m, r, ens)
    if sections:
        _poids_saisi(m, r, ens, sections, materiaux or {})
    declares = {x.cle: x.motif for x in m.independances}
    for d in r:
        d.declare = declares.get(d.cle, "")
    ordre = (CERTAIN, PROBABLE, POSSIBLE)
    return sorted(r, key=lambda d: (bool(d.declare), ordre.index(d.niveau)))


def _poids_deux_fois(m: ModeleStructure, r: list[Doublon]) -> None:
    pp = [c.id for c in m.cas if c.poids_propre and c.nature == "Permanente"]
    if len(pp) > 1:
        r.append(Doublon(CERTAIN, f"poids propre du cas {pp[0]}", f"poids propre du cas {', '.join(pp[1:])}", ["toutes les barres"], f"Poids des barres pris {len(pp)} fois",
                         "Les cas permanents s'ajoutent dans toutes les combinaisons : décochez « Ajouter le poids propre » dans tous sauf un.", _cle("poids", *pp)))


def _saisies_identiques(m: ModeleStructure, r: list[Doublon]) -> None:
    """La même ligne deux fois. Deux charges du même générateur ne sont pas suspectes : il les a voulues."""
    for liste, quoi, ou in ((m.charges_barres, "charge directe", "barre"), (m.charges_points, "charge au point", "point"), (m.charges_panneaux, "charge du panneau", "panneau")):
        vues: dict[tuple, int] = {}
        anciennes: list = []
        for k, c in enumerate(liste):
            x = _identite(c.model_copy(update={"libelle": ""}))
            if x not in vues:
                vues[x] = k
                continue
            p = liste[vues[x]]
            if c.source == p.source and c.source not in A_LA_MAIN:
                continue
            la, lb = _mots(p.libelle), _mots(c.libelle)
            if not c.source and not p.source:  # avant la 0.23.0, une charge ne disait pas d'où elle venait : un générateur a pu les vouloir (panne faîtière chargée par ses deux versants)
                if not m.conception:
                    anciennes.append((getattr(c, ou), k, _identite(c)))
                continue
            if la and lb and la != lb:
                continue  # désignées différemment : l'utilisateur les a voulues toutes les deux
            v = _nb(c.q1) + (" kN/m" if c.genre == "repartie" else " kN") if ou == "barre" else f"{_nb(c.q)} kN/m²" if ou == "panneau" else "/".join(_nb(t) for t in c.vecteur[:3]) + " kN"
            r.append(Doublon(CERTAIN if la and la == lb else PROBABLE, _nom(p, quoi), _nom(c, quoi), [getattr(c, ou)], f"{v} chacune, à la même place",
                             "La même ligne est entrée deux fois : l'effort est doublé.", _cle(_identite(p), _identite(c), "identiques"), ou=(ou, k)))
        if anciennes:
            ids = list(dict.fromkeys(x[0] for x in anciennes))
            r.append(Doublon(POSSIBLE, f"{quoi} d'un ancien projet", "la même ligne une seconde fois", ids, f"{len(anciennes)} ligne(s) identique(s)", "Ce projet date d'une version qui ne notait pas l'origine des charges : vérifiez que ces lignes sont voulues.",
                             _cle("anciennes", ou, *(x[2] for x in anciennes)), ou=(ou, anciennes[0][1])))


def _surfaces_et_barres(m: ModeleStructure, r: list[Doublon], ens) -> None:
    from .surfaces import charges

    pts = {p.id: np.array(p.xyz, float) for p in m.points}
    barres = {b.id: b for b in m.barres}
    # -- ce que chaque charge de surface apporte à chaque barre
    apports: list[tuple] = []  # (surface, rang, charge, {barre: portée})
    for s in m.surfaces:
        for k, c in enumerate(s.charges):
            try:
                par: dict[str, list[ChargeBarre]] = {}
                for x in charges(m, s.model_copy(update={"charges": [c]})):
                    par.setdefault(x.barre, []).append(x)
            except DonneesInvalides:
                continue  # la surface est refusée ailleurs, avec sa raison
            apports.append((s, k, c, {b: _Portee(x, float(np.linalg.norm(pts[barres[b].j] - pts[barres[b].i]))) for b, x in par.items()}))
    if not apports:
        return
    # -- charges directes réparties sur ces barres
    vagues: dict[tuple, list[str]] = {}
    for rang, d in enumerate(m.charges_barres):
        if d.barre not in barres or d.genre != "repartie":
            continue
        b = barres[d.barre]
        A, B = pts[b.i], pts[b.j]
        L = float(np.linalg.norm(B - A))
        if L < 1e-9:
            continue
        q, a0, a1 = _vecteur(m, d, b, L, (B - A) / L, A, B)
        F = q * (a1 - a0)
        axe = int(np.argmax(np.abs(F)))
        ici = [(s, k, c, p[d.barre]) for s, k, c, p in apports if d.barre in p and ens(c.cas, d.cas)]
        ici = [x for x in ici if x[3].F[axe] * F[axe] > 0 and min(a1, x[3].b) - max(a0, x[3].a) > 0.5 * min(a1 - a0, x[3].b - x[3].a)]
        if not ici or abs(F[axe]) < 1e-9:
            continue
        ld = _mots(d.libelle)
        trouve = False
        for s, k, c, p in ici:
            lc = _mots(c.libelle)
            egale = _pareil(F[axe], p.F[axe]) and min(a1, p.b) - max(a0, p.a) > 0.5 * max(a1 - a0, p.b - p.a)  # même effort, sur à peu près la même longueur
            meme = bool(ld) and ld == lc
            if not meme and (not egale or ld and lc or c.cas != d.cas and not _meme_nature(m, c.cas, d.cas)):
                continue  # deux désignations différentes, ou rien de commun
            r.append(Doublon(CERTAIN if meme and egale else PROBABLE, _nom(c, f"surface {s.id}"), _nom(d, "charge directe"), [d.barre],
                             f"La surface apporte déjà {_nb(p.F[axe])} kN à cette barre, la charge directe {_nb(F[axe])} kN",
                             "La charge directe vaut exactement la part de la surface : elle semble l'avoir été calculée à la main." if egale else "Les deux portent la même désignation : si c'est la même action, elle compte deux fois.",
                             _cle(_identite(c), s.id, _identite(d)), ou=("barre", rang)))
            trouve = True
        if not trouve and len(ici) > 1:  # la somme des couches d'un même cas
            for cas in {x[2].cas for x in ici}:
                t = sum(x[3].F[axe] for x in ici if x[2].cas == cas)
                if sum(x[2].cas == cas for x in ici) > 1 and _pareil(F[axe], t) and _meme_nature(m, cas, d.cas):
                    noms = ", ".join(dict.fromkeys(f"surface {x[0].id}" for x in ici if x[2].cas == cas))
                    r.append(Doublon(POSSIBLE if ld else PROBABLE, f"toutes les couches de {noms}, cas {cas}", _nom(d, "charge directe"), [d.barre], f"Ces couches apportent déjà {_nb(t)} kN à cette barre, la charge directe {_nb(F[axe])} kN",
                                     "La charge directe vaut exactement leur somme : elle semble l'avoir été calculée à la main.", _cle("somme", cas, *(_identite(x[2]) for x in ici if x[2].cas == cas), _identite(d)), ou=("barre", rang)))
                    trouve = True
        if not trouve and not ld and d.source in A_LA_MAIN and any(_meme_nature(m, x[2].cas, d.cas) for x in ici):
            s = next(x[0].id for x in ici if _meme_nature(m, x[2].cas, d.cas))
            vagues.setdefault((s, d.cas), []).append(d.barre)
    for (s, cas), ids in vagues.items():
        r.append(Doublon(POSSIBLE, f"surface {s}", f"charges directes sans désignation, cas {cas}", list(dict.fromkeys(ids)), f"{len(set(ids))} barre(s) portent les deux, pour des valeurs différentes",
                         "Désignez ces charges directes (cloison, façade, équipement…) pour montrer qu'elles s'ajoutent bien à la surface.", _cle("vague", s, cas, *sorted(ids))))
    _reactions_reportees(m, r, ens, apports, pts, barres)


def _meme_nature(m: ModeleStructure, a: str, b: str) -> bool:
    n = {c.id: c.nature for c in m.cas}
    return a == b or n.get(a) == n.get(b)


def _reactions_reportees(m, r, ens, apports, pts, barres) -> None:
    """Réaction d'une solive reportée à la main sur sa poutre ou son poteau, alors que la solive est dans le modèle et y mène déjà cette charge."""
    ponctuelles = []  # (texte, cas, position, force, libellé, identité, élément, où)
    for k, c in enumerate(m.charges_points):
        if c.point in pts and any((c.fx, c.fy, c.fz)):
            ponctuelles.append((c, pts[c.point], np.array([c.fx, c.fy, c.fz]), c.point, ("point", k)))
    for k, c in enumerate(m.charges_barres):
        if c.genre == "ponctuelle" and c.repere == "global" and c.barre in barres:
            A, B = pts[barres[c.barre].i], pts[barres[c.barre].j]
            L = float(np.linalg.norm(B - A))
            if L > 0:
                ponctuelles.append((c, A + (B - A) * c.a / L, c.q1 * np.eye(3)["xyz".index(c.direction)], c.barre, ("barre", k)))
    if not ponctuelles:
        return
    cellule = lambda p: tuple(np.round(p / 0.01).astype(int))  # noqa: E731
    bouts: dict[tuple, list] = {}
    for s, _, c, par in apports:
        for b, p in par.items():
            for n, q in ((0, barres[b].i), (1, barres[b].j)):
                bouts.setdefault(cellule(pts[q]), []).append((s, c, b, p.R[n]))
    for c, pos, F, element, ou in ponctuelles:
        axe = int(np.argmax(np.abs(F)))
        ici = [x for x in bouts.get(cellule(pos), []) if ens(x[1].cas, c.cas) and _meme_nature(m, x[1].cas, c.cas) and x[2] != element]
        for s, cs, b, R in ici:
            if not _pareil(F[axe], R[axe]):
                continue
            ld, lc = _mots(c.libelle), _mots(cs.libelle)
            niveau = CERTAIN if ld and ld == lc else POSSIBLE if ld and lc else PROBABLE
            r.append(Doublon(niveau, f"{_nom(cs, f'surface {s.id}')}, menée par {b}", _nom(c, "charge ponctuelle"), [element, b], f"{b} apporte déjà environ {_nb(R[axe])} kN en ce point, la charge ponctuelle {_nb(F[axe])} kN",
                             "Cette charge vaut la réaction de la barre qui s'appuie ici : le modèle la transmet déjà.", _cle(_identite(cs), s.id, b, _identite(c)), ou=ou))
            break


def _dans(P: np.ndarray, poly: np.ndarray) -> np.ndarray:
    """Points (n, 2) à l'intérieur d'un polygone quelconque."""
    x, y = P[:, 0], P[:, 1]
    r = np.zeros(len(P), bool)
    for (x0, y0), (x1, y1) in zip(poly, np.roll(poly, -1, axis=0), strict=True):
        with np.errstate(divide="ignore", invalid="ignore"):
            r ^= ((y0 > y) != (y1 > y)) & (x < (x1 - x0) * (y - y0) / (y1 - y0) + x0)
    return r


def _surfaces_entre_elles(m: ModeleStructure, r: list[Doublon], ens) -> None:
    """Surfaces, et panneaux chargés, qui se recouvrent dans un même plan."""
    from .surfaces import mailles, zone_chargee

    plats = []  # (nom, genre, mailles[(contour 3D, chargées par)], charges)
    for s in m.surfaces:
        try:
            ks = mailles(m, s)
        except DonneesInvalides:
            continue
        for k, c in enumerate(s.charges):
            plats.append((f"surface {s.id}", s.id, c, [x.contour for x in zone_chargee(ks, c)], ks[0].axes, (s.id, k)))
    pts = {p.id: np.array(p.xyz, float) for p in m.points}
    from .panneaux import axes as axes_panneau

    for p in m.panneaux:
        if all(x in pts for x in p.points):
            C = np.array([pts[x] for x in p.points])
            for k, c in enumerate(m.charges_panneaux):
                if c.panneau == p.id:
                    plats.append((f"panneau {p.id}", p.id, c, [C], axes_panneau(C), (p.id, k)))
    boites = [(np.min([c.min(axis=0) for c in x[3]], axis=0), np.max([c.max(axis=0) for c in x[3]], axis=0)) if x[3] else None for x in plats]
    vus: dict[tuple, float] = {}
    for i, x in enumerate(plats):
        for j in range(i):
            y = plats[j]
            if boites[i] is None or boites[j] is None or x[1] == y[1] or not ens(x[2].cas, y[2].cas) or not _meme_nature(m, x[2].cas, y[2].cas) or x[2].q * y[2].q <= 0 or x[2].direction != y[2].direction:
                continue
            if np.any(boites[i][0] > boites[j][1] - 1e-3 * (boites[i][1] > boites[i][0])) or np.any(boites[j][0] > boites[i][1] + 1e-3):
                continue
            lx, ly, egale = _mots(x[2].libelle), _mots(y[2].libelle), _pareil(x[2].q, y[2].q)
            meme = bool(lx) and lx == ly
            if lx and ly and not meme or not meme and not egale:
                continue
            t = (min(x[1], y[1]), max(x[1], y[1]), str(x[2].model_dump().get("zone")), str(y[2].model_dump().get("zone")))
            if t not in vus:
                vus[t] = _commun(x[3], y[3], x[4])
            if vus[t] < 0.05:
                continue
            r.append(Doublon(CERTAIN if meme and egale else PROBABLE, _nom(y[2], y[0]), _nom(x[2], x[0]), [y[1], x[1]], f"{_nb(y[2].q)} et {_nb(x[2].q)} kN/m², sur environ {_nb(vus[t])} m² communs",
                             "Les deux surfaces se recouvrent : chacune porte cette charge aux mêmes barres.", _cle(_identite(x[2]), x[1], _identite(y[2]), y[1])))


def _commun(A: list[np.ndarray], B: list[np.ndarray], axes: np.ndarray) -> float:
    """Aire commune de deux ensembles de polygones d'un même plan, en m², estimée par points."""
    o, n, aire = A[0][0], axes[2], 0.0
    B2 = [(c - o) @ axes[:2].T for c in B if np.abs((c - o) @ n).max() < 0.01]
    for c in A:
        q = (c - o) @ axes[:2].T
        g0, g1 = q.min(axis=0), q.max(axis=0)
        s = (np.arange(MAILLAGE) + 0.5) / MAILLAGE
        P = np.stack(np.meshgrid(g0[0] + s * (g1[0] - g0[0]), g0[1] + s * (g1[1] - g0[1])), -1).reshape(-1, 2)
        dedans = _dans(P, q)
        commun = np.zeros(len(P), bool)
        for b in B2:
            commun |= _dans(P, b)
        aire += float((dedans & commun).mean() * np.prod(g1 - g0))
    return aire


def _poids_saisi(m: ModeleStructure, r: list[Doublon], ens, sections: dict, materiaux: dict) -> None:
    """Poids des barres ou des panneaux entré à la main alors que le poids propre est demandé."""
    from .analytique import lire_matiere, lire_section

    pp = [c.id for c in m.cas if c.poids_propre and c.nature == "Permanente"]
    if not pp:
        return
    perm = {c.id for c in m.cas if c.nature == "Permanente"}
    profils = {b.id: b.profil for b in m.barres}
    masse: dict[str, float] = {}
    trouve: dict[tuple, list[tuple[str, int, float]]] = {}
    for k, c in enumerate(m.charges_barres):
        if c.genre != "repartie" or c.direction != "z" or c.repere == "local" or c.cas not in perm or c.q1 >= 0 or c.q2 not in (None, c.q1) or c.barre not in profils or c.source not in A_LA_MAIN:
            continue
        p = profils[c.barre]
        if p not in masse:
            masse[p] = lire_section(p, sections[p]).masse * m.gravite / 1000 if p in sections else math.nan
        dit = {"poid", "propre"} <= _mots(c.libelle)
        if (abs(-c.q1 - masse[p]) <= 0.03 * masse[p] and not _mots(c.libelle)) or dit:
            trouve.setdefault((c.cas, c.libelle), []).append((c.barre, k, c.q1))
    for (cas, lib), v in trouve.items():
        r.append(Doublon(PROBABLE, f"poids propre du cas {pp[0]}", f"charge directe{' « ' + lib + ' »' if lib else ', sans désignation'}, cas {cas}", [x[0] for x in v], f"{_nb(v[0][2])} kN/m saisis sur {v[0][0]}, que le poids propre compte déjà",
                         "La charge vaut le poids du profilé : le logiciel l'ajoute déjà.", _cle("poids", cas, *(_identite(m.charges_barres[x[1]]) for x in v)), ou=("barre", v[0][1])))
    for p in m.panneaux:
        if p.materiau not in materiaux or p.membrane:
            continue
        g = p.epaisseur / 1000 * lire_matiere(p.materiau, materiaux[p.materiau]).rho / 1000 * m.gravite
        for k, c in enumerate(m.charges_panneaux):
            if c.panneau == p.id and c.cas in perm and c.direction in "zn" and abs(abs(c.q) - g) <= 0.03 * g:
                r.append(Doublon(PROBABLE, f"poids propre du cas {pp[0]}", _nom(c, f"panneau {p.id}"), [p.id], f"{_nb(c.q)} kN/m² saisis, que le poids propre compte déjà", "La charge vaut le poids du panneau : le logiciel l'ajoute déjà.",
                                 _cle("poids", p.id, _identite(c)), ou=("panneau", k)))


def declarer(m: ModeleStructure, cle: str, motif: str, auteur: str = "", date: str = "", sections: dict | None = None, materiaux: dict | None = None) -> None:
    """Note que ces deux charges sont distinctes, avec la raison. Refusé pour un poids propre demandé deux fois : aucune raison ne le justifie."""
    from .modele import Independance

    d = next((d for d in chercher(m, sections, materiaux) if d.cle == cle), None)
    if d is None:
        raise DonneesInvalides("Ce double comptage n'existe plus : le modèle a changé.")
    if d.a.startswith("poids propre") and d.b.startswith("poids propre"):
        raise DonneesInvalides("Le poids des barres ne peut pas être compté deux fois : décochez-le dans l'un des cas.")
    if len(motif.strip()) < 3:
        raise DonneesInvalides("Dites pourquoi ces deux charges sont distinctes.")
    m.independances = [x for x in m.independances if x.cle != cle] + [Independance(cle=cle, motif=motif.strip(), auteur=auteur, date=date)]


# ------------------------------------------------------------------ origine et trajet


@dataclass
class Ligne:
    cas: str
    producteur: str
    designation: str
    ou: str
    valeur: str
    origine: str
    total: float | None = None  # kN, selon sa direction
    vers: list[str] = field(default_factory=list)


def registre(m: ModeleStructure) -> list[Ligne]:
    """Toutes les charges, avec ce qui les a créées et le document dont elles viennent. Une ligne par charge, sauf celles d'un même générateur, réunies par cas et par barre porteuse."""
    from .surfaces import charges, reports

    r = []
    for c in m.cas:
        if c.poids_propre:
            r.append(Ligne(c.id, "Poids propre", "Poids des barres" + (" et des panneaux" if m.panneaux else ""), f"{len(m.barres)} barres", "profilés × masse du catalogue", "Catalogue des profilés"))
    for s in m.surfaces:
        for c in s.charges:
            try:
                L = charges(m, s.model_copy(update={"charges": [c]}))
                par: dict[str, float] = {}
                for x in L:
                    k = x.q1 if x.genre == "ponctuelle" else (x.q1 + (x.q1 if x.q2 is None else x.q2)) / 2 * (x.b - x.a)
                    par[x.barre] = par.get(x.barre, 0.0) + k
                aire = reports(m, s, c)[1]
                vers = [f"{b} {_nb(v)} kN" for b, v in sorted(par.items(), key=lambda t: -abs(t[1]))]
                r.append(Ligne(c.cas, c.source or "Surface", c.libelle, f"{s.id}, {_nb(aire)} m²" + (" (zone)" if c.zone else ""), f"{_nb(c.q)} kN/m²", c.origine, sum(par.values()), vers))
            except DonneesInvalides as e:
                r.append(Ligne(c.cas, "Surface", c.libelle, s.id, f"{_nb(c.q)} kN/m²", str(e)))
    unites = {"repartie": "kN/m", "ponctuelle": "kN", "moment": "kN.m", "thermique": "°C"}
    groupes: dict[tuple, int] = {}
    for c in m.charges_barres:
        if c.source in ("", SAISIE):
            v = _nb(c.q1) + (f" à {_nb(c.q2)}" if c.q2 is not None else "")
            r.append(Ligne(c.cas, c.source or "Non connu (ancien projet)", c.libelle, c.barre, f"{v} {unites[c.genre]}, {c.direction.upper()}", c.origine))
        else:
            groupes[c.cas, c.source, c.libelle, c.origine] = groupes.get((c.cas, c.source, c.libelle, c.origine), 0) + 1
    r += [Ligne(k[0], k[1], k[2], f"{n} charge(s) de barre", "", k[3]) for k, n in groupes.items()]
    groupes = {}
    for c in m.charges_points:
        if c.source in ("", SAISIE):
            r.append(Ligne(c.cas, c.source or "Non connu (ancien projet)", c.libelle, c.point, " ; ".join(f"{k.capitalize()} {_nb(v)}" for k, v in zip(("fx", "fy", "fz", "mx", "my", "mz"), c.vecteur, strict=True) if v), c.origine))
        else:
            groupes[c.cas, c.source, c.libelle, c.origine] = groupes.get((c.cas, c.source, c.libelle, c.origine), 0) + 1
    r += [Ligne(k[0], k[1], k[2], f"{n} charge(s) de point", "", k[3]) for k, n in groupes.items()]
    r += [Ligne(c.cas, c.source or "Panneau", c.libelle, c.panneau, f"{_nb(c.q)} kN/m²", c.origine) for c in m.charges_panneaux]
    return r
