"""Assemblages du bâtiment généré : type selon le rôle des barres, puis dimensions cherchées parmi des dispositions courantes, vérifiées une à une.

Les assemblages semblables (mêmes profilés, même rôle) reçoivent les mêmes cotes. Ce qui n'a pas de type programmé est listé, jamais passé sous silence.
"""

from __future__ import annotations

import itertools
import math
from collections import defaultdict
from dataclasses import dataclass, field

import numpy as np

from ..domaine.qualification import PARTIEL
from ..domaine.erreurs import ErreurCharpente
from ..normes import ec3_assemblages as ea
from ..normes import ec3_barres as ec
from ..structure.assemblages import AVEC_CONTEXTE, Nuances, _controler, _plaque, action_sur_le_support, barres_par_noeud, contexte_du_noeud, contextes_du_noeud, contexte_fixe, efforts_du_bout, hors_plan, platine_prolongee, pose, proposer, tranchant, verifier_assemblages
from ..structure.modele import TYPES_ASSEMBLAGE, Assemblage, ModeleStructure
from ..structure.verification import acier_du_catalogue, section_du_catalogue

SECONDAIRES = {"Pannes", "Sablières", "Lisses", "Jambages et linteaux", "Butons", "Poutres de plancher", "Solives", "Poutres de roulement", "Potelets"}
PORTEURS = ["Poteaux", "Poteaux intérieurs", "Arbalétriers", "Membrures supérieures", "Membrures inférieures", "Poutres de plancher", "Corbeaux", "Potelets", "Jambages et linteaux", "Solives", "Poteaux de mezzanine"]
CAS_MAX = 14
PREMIERS = ("continuite", "encastrement", "pied", "soude")  # posés d'abord : ils disent où un support s'arrête et ce qui dépasse à son bout


@dataclass
class Attaches:
    modele: ModeleStructure
    verification: dict
    groupes: list[tuple[str, int, float | None, str]]  # (désignation, nombre, taux, état)
    non_definis: dict[str, list[str]] = field(default_factory=dict)  # raison → bouts
    notes: list[str] = field(default_factory=list)


def _choisir_types(m: ModeleStructure, sec: dict) -> tuple[list[tuple], dict[str, list[str]]]:
    """(barre, bout, type, support, face) pour chaque bout, et bouts sans type."""
    P = {p.id: np.array(p.xyz) for p in m.points}
    au_noeud = defaultdict(list)
    for b in m.barres:
        au_noeud[b.i].append(b)
        au_noeud[b.j].append(b)
    # barres continues qui passent par un nœud sans s'y arrêter
    passe = defaultdict(list)
    ids = list(P)
    X = np.array([P[i] for i in ids])
    for b in m.barres:
        a, c = P[b.i], P[b.j]
        L = np.linalg.norm(c - a)
        t = (X - a) @ (c - a) / L
        d = np.linalg.norm(X - a - np.outer(t, (c - a) / L), axis=1)
        for k in np.nonzero((d < 1e-3) & (t > 1e-3) & (t < L - 1e-3))[0]:
            passe[ids[k]].append(b)
    appuis = {a.point for a in m.appuis}
    r, sans = [], defaultdict(list)

    def axe(b):
        v = P[b.j] - P[b.i]
        return v / np.linalg.norm(v)

    def porteur(b, n, roles):
        c = [x for x in [*passe[n], *au_noeud[n]] if x is not b and x.groupe in roles and abs(axe(x) @ axe(b)) < 0.98]
        return min(c, key=lambda x: roles.index(x.groupe), default=None)

    for b in m.barres:
        g, s = b.groupe, sec[b.profil]
        for bout, n in (("i", b.i), ("j", b.j)):
            ici = f"{b.id}{bout}"
            if n in appuis and (g.startswith("Poteaux") or g in ("Potelets", "Jambages et linteaux")):
                r.append((b, bout, "pied", "", "aile"))
            elif g == "Arbalétriers":
                q = next((x for x in au_noeud[n] if x.groupe.startswith("Poteaux")), None)
                if q:
                    r.append((b, bout, "encastrement", q.id, "aile"))
                else:
                    autre = next((x for x in au_noeud[n] if x.groupe == g and x is not b), None)
                    if autre is None:
                        sans["extrémité d'arbalétrier sans appui reconnu"].append(ici)
                    elif not any(t[0] is autre and t[3] == b.id for t in r):
                        r.append((b, bout, "continuite", autre.id, "aile"))
            elif g.startswith("Poteaux"):
                q = porteur(b, n, ["Arbalétriers", "Poutres de plancher"])
                if q and n not in {x for t in m.barres if t is q for x in (t.i, t.j)}:  # poteau sous une poutre continue
                    r.append((b, bout, "encastrement" if g == "Poteaux intérieurs" else "soude", q.id, "aile"))
                # sinon le nœud est porté par l'arbalétrier ou la membrure qui arrive sur le poteau
            elif g == "Corbeaux":
                if bout == "i":
                    q = porteur(b, n, ["Poteaux", "Poteaux intérieurs"])
                    r.append((b, bout, "soude", q.id, "aile"))
            elif g == "Contreventements":
                N = _axes(m, b)[1]  # normale au gousset : il se soude au porteur qui est dans son plan (arbalétrier en toiture, poteau en façade)
                vers = axe(b) * (1 if bout == "i" else -1)
                cote = lambda x: abs(axe(x) @ vers) if x in passe[n] else (axe(x) if x.i == n else -axe(x)) @ vers  # noqa: E731, B023 — du côté où part la barre
                roles = [*PORTEURS, "Âmes de ferme"]  # entre deux fermes, le montant est dans le plan du contreventement
                dans = [x for x in [*passe[n], *au_noeud[n]] if x is not b and x.groupe in roles and abs(axe(x) @ axe(b)) < 0.98 and abs(axe(x) @ N) < 0.3 and cote(x) > 0.05]
                q = min(dans, key=lambda x: (roles.index(x.groupe), -cote(x)), default=None) or porteur(b, n, PORTEURS)
                if s.forme != "L":
                    sans["diagonale en tube : gousset fendu non programmé"].append(ici)
                elif q is None:
                    sans["contreventement sans support reconnu"].append(ici)
                else:
                    r.append((b, bout, "gousset", q.id, "aile"))
            elif g == "Âmes de ferme":
                q = porteur(b, n, ["Membrures supérieures", "Membrures inférieures"])
                r.append((b, bout, "noeud_tube", q.id, "aile")) if q else sans["barre de ferme sans membrure"].append(ici)
            elif g.startswith("Membrures"):
                q = next((x for x in [*au_noeud[n], *passe[n]] if x.groupe.startswith("Poteaux")), None)
                if q:
                    r.append((b, bout, "soude", q.id, "aile"))
                elif bout == "j" or not any(x.groupe == g and x is not b for x in au_noeud[n]):
                    sans["continuité de membrure au faîtage : soudure bout à bout à pleine pénétration à prévoir (4.7.1)"].append(ici)
            elif g in SECONDAIRES:
                q = porteur(b, n, PORTEURS)
                if q is not None and b.decalage_z and not q.decalage_z and q.groupe in ("Poteaux", "Poteaux intérieurs"):  # lisse de long pan, posée sur la semelle extérieure
                    r.append((b, bout, "semelle", q.id, "aile"))
                elif q is None:
                    sans["barre secondaire sans support reconnu"].append(ici)
                else:
                    # l'âme du support reçoit ce qui arrive dans la direction de son axe faible
                    y = np.abs(np.dot(_axes(m, q)[1], axe(b)))
                    r.append((b, bout, "plat_ame", q.id, "ame" if y > 0.7 and sec[q.profil].forme != "CHS" else "aile"))
    return r, dict(sans)


def _axes(m, b):
    from ..structure.analytique import axes_locaux

    return axes_locaux(np.array(m.point(b.i).xyz), np.array(m.point(b.j).xyz), b.angle)


# ------------------------------------------------------------------------------------------ dispositions essayées, des plus simples aux plus lourdes


def _candidats(type_: str, s: ec.Section, sup: ec.Section | None, p, encastre: bool, beta: float, recul: float = 10.0, face: str = "aile", platine: dict | None = None):
    """platine : platine de joint dont le plat est le prolongement (`platine_prolongee`) ; son épaisseur et son bord sont alors donnés."""
    d_, bord = s.d, platine["bord"] if platine else 0.0
    c5 = lambda x: 5.0 * math.ceil(x / 5 - 1e-9)  # noqa: E731
    if type_ == "plat_ame":
        clair = d_["h"] - 2 * (d_["tf"] + (d_.get("r") or 0))
        place = ea.place_du_plat(sup, face) if sup else None
        clair = min(clair, place) if place is not None and not platine else clair
        clair = min(clair, platine["reste"]) if platine else clair
        r = []
        for d, n2, n1 in itertools.product((12, 16, 20, 24), (1, 2), range(2, 7)):
            d0 = ea.diametre_trou(d)
            e, pas = c5(1.5 * d0), c5(2.5 * d0)
            hp = 2 * e + (n1 - 1) * pas
            if hp > clair + 1e-6:
                hp, e = clair // 1, (clair // 1 - (n1 - 1) * pas) / 2
                if e < 1.2 * d0:
                    pas = c5(2.2 * d0)
                    e = (hp - (n1 - 1) * pas) / 2
                    if e < 1.2 * d0:
                        continue
            eb = c5(1.7 * d0)
            z = recul + eb + (n2 - 1) * pas / 2
            for tp in (platine["tp"],) if platine else (6, 8, 10, 12, 15, 20, 25, 30):
                if tp < max(0.3 * d, 0.15 * (z - bord)) or not platine and tp > max(0.75 * d, 8, _plaque(0.15 * z)):
                    continue
                r.append((n1 * n2 * d + 2 * tp, d, {"hp": hp, "bp": recul + 2 * eb + (n2 - 1) * pas, "tp": tp, "n1": n1, "n2": n2, "e1": e, "p1": pas, "p2": pas if n2 > 1 else 0, "z": z,
                                                       "e2": eb, "e2b": eb, "bord": bord, "a": float(max(3, math.ceil(0.55 * tp)))}))
        yield from ((d, c) for _, d, c in sorted(r, key=lambda x: x[0]))
    elif type_ == "semelle":
        for d in (12, 16, 20, 24):
            c = proposer(type_, s, sup, d)
            yield d, c
            large = 5.0 * math.floor((d_["b"] - 2 * 1.2 * ea.diametre_trou(d)) / 5)
            if large > c["w"]:
                yield d, c | {"w": large}
    elif type_ == "gousset":
        b, t = min(d_["h"], d_["b"]), d_["t"]
        for d, n in sorted(itertools.product((12, 16, 20, 24), range(2, 7)), key=lambda x: x[0] * x[1]):
            d0 = ea.diametre_trou(d)
            e2 = float(round(max(1.2 * d0 + 0.5, b * 0.45)))
            if b - e2 < t + ea.BOULONS[d][1] / 2 + 3:  # place de la clé
                e2 = math.ceil(1.2 * d0)
                if b - e2 < t + ea.BOULONS[d][1] / 2 + 3:
                    continue
            for tg in (8.0, 10.0, 12.0, 15.0):
                a = float(max(3, math.ceil(0.4 * tg)))
                p1 = c5(3 * d0)
                for ls in (120.0, 180.0, 250.0):
                    yield d, {"tg": tg, "bg": max(120.0, c5(2 * (n - 1) * p1 * 0.58)), "n": n, "e1": c5(2 * d0), "p1": p1, "e2": e2, "a": a, "ls": ls, "plans": 1}
    elif type_ in ("encastrement", "continuite"):
        r = []
        for d in (16, 20, 24, 27, 30):
            try:
                c = proposer(type_, s, sup, d)
            except ErreurCharpente:
                continue
            c["hp"] = max(c["hp"], c["u"] + d_["h"] + c["u"])  # le moment change de signe : platine symétrique

            r1, r2 = c["r1"], c["r2"]
            sym = [r1, r2, c["hp"] - r2, c["hp"] - r1]
            pas = c5(3.2 * ea.diametre_trou(d))
            plus = [r1, r2, r2 + pas, c["hp"] - r2 - pas, c["hp"] - r2, c["hp"] - r1]
            for rr in ([sym, plus] if c["hp"] - 2 * r2 - 2 * pas > pas else [sym] if c["hp"] - 2 * r2 > pas else []):

                for tp in (10, 12, 15, 20, 25, 30, 35, 40):
                    if not 0.6 * d <= tp <= 1.6 * d:
                        continue
                    base = {**c, "tp": float(tp), **{f"r{i + 1}": (float(rr[i]) if i < len(rr) else 0.0) for i in range(6)}}
                    for tr in ((0.0, _plaque(d_["tf"])) if type_ == "encastrement" else (0.0,)):
                        r.append((len(rr) * d * d + 25 * tp + (150 if tr else 0), d, {**base, **({"beta": beta, "tr": tr} if type_ == "encastrement" else {})}))
        yield from ((d, c) for _, d, c in sorted(r, key=lambda x: x[0]))
    elif type_ == "pied":
        H, B = d_.get("h") or d_.get("d"), d_.get("b") or d_.get("d")
        tt = d_.get("tw") or d_.get("t") or 6
        r = []
        for d, tiges, x, tp in itertools.product((16, 20, 24, 30, 36), (2, 4) if not encastre else (4, 6), (0, 60, 120, 200), (12, 15, 20, 25, 30, 40, 50)):
            d0 = ea.diametre_trou(d)
            if tiges > 2:
                hp, ent = c5(H + 2 * (3 * d0 + 10) + x), c5(H + 3 * d0 + 10 + x * 0.6)
            else:  # deux tiges dans l'axe : pied articulé
                hp, ent = c5(H + 40 + x), 0.0
            ecart = c5(max(B * 0.6, 3 * d0))
            bp = c5(max(B + 40 + x, ecart + 3 * d0))
            for a in (max(4.0, math.ceil(0.5 * tt)), max(5.0, math.ceil(0.5 * (d_.get("tf") or tt)))):
                r.append((hp * bp * tp / 1e5 + tiges * d / 2, d, {"hp": hp, "bp": bp, "tp": float(tp), "fck": p.fck, "gamma_c": p.annexe.v("gamma_c"), "kj": 1.0, "tiges": tiges, "entraxe": ent, "pince": 0.0, "ecart": ecart, "a": float(a), **_massif(p, d, tiges, ent, ecart)}))
        yield from ((d, c) for _, d, c in sorted(r, key=lambda x: x[0]))
    elif type_ == "soude":
        if "tf" in d_:
            for k in (0.4, 0.5, 0.6, 0.7):
                yield 20, {"af": max(3.0, math.floor(2 * k * d_["tf"]) / 2), "aw": max(3.0, math.floor(2 * min(0.7, k) * d_["tw"]) / 2), "beta": beta}
        else:
            t = d_.get("t") or 4
            for a in sorted({3.0, math.floor(1.4 * t) / 2}):
                yield 20, {"af": max(3.0, a), "aw": 0.0, "beta": beta}
    elif type_ == "noeud_tube":
        t = d_["t"]
        for k in (1.0, 1.1, 1.25, 1.5):
            yield 20, {"a": max(3.0, math.ceil(2 * k * t) / 2)}


def _massif(p, d: int, tiges: int, entraxe: float, ecart: float) -> dict[str, float]:
    """Cotes d'ancrage tirées des massifs du programme, poteau centré. Une seule cote inconnue : aucune n'est donnée, et l'ancrage reste non vérifié."""
    if not all((p.massif_x, p.massif_y, p.massif_h, p.ancrage_hef, p.ancrage_tete)):
        return {}
    ny = max(1, tiges // 2) if entraxe else tiges
    return {"hef": p.ancrage_hef, "dh": p.ancrage_tete * d, "cx": (p.massif_x - entraxe) / 2, "cy": (p.massif_y - ecart * (ny - 1)) / 2, "hb": p.massif_h, "fissure": float(p.beton_fissure), "fendage": float(p.armature_fendage)}


def _recul(m, b, q, s: ec.Section, sup: ec.Section, face: str) -> float:
    """Distance de la face du support au bout de la barre : 10 mm, ou au-delà des semelles du support si la barre n'entre pas entre elles."""
    if face != "ame" or "tw" not in sup.d:
        return 10.0
    R, S, d = _axes(m, b), _axes(m, q), sup.d
    clair = d["h"] - 2 * (d["tf"] + (d.get("r") or 0))
    pris = abs(float(R[1] @ S[2])) * (s.d.get("b") or 0) + abs(float(R[2] @ S[2])) * s.d["h"]
    if pris <= clair:
        return 10.0
    if pris <= d["h"] - 2 * d["tf"] - 4:  # elle entre entre les semelles, mais pas dans les congés : on s'arrête avant eux
        return 5.0 * math.ceil(((d.get("r") or 0) + 5) / 5)
    return 5.0 * math.ceil(((d["b"] - d["tw"]) / 2 + 10) / 5)


def _apres_les_boulons(m, b, bout: str, q, s: ec.Section, sup: ec.Section, face: str) -> float:
    """Une barre qui arrive entre les semelles d'un poteau s'arrête avant les boulons de l'encastrement voisin, qui y dépassent : distance de la face du support au bout de la barre, 0 si rien ne gêne."""
    n = b.i if bout == "i" else b.j
    if face != "ame" or "tf" not in sup.d:
        return 0.0
    r = 0.0
    for a in m.assemblages:
        if a.type != "encastrement" or a.support != q.id or getattr(m.barre(a.barre), a.bout) != n:
            continue
        R, S = _axes(m, b), _axes(m, q)
        demi = (abs(float(R[1] @ S[2])) * (s.d.get("b") or 0) + abs(float(R[2] @ S[2])) * s.d["h"]) / 2  # encombrement de la barre dans le sens de la hauteur du poteau
        saillie = 2.0 * a.diametre + 5  # écrou et bout de tige, à l'intérieur du poteau
        if demi > sup.d["h"] / 2 - sup.d["tf"] - saillie:
            r = max(r, a.cotes["w"] / 2 + ea.BOULONS[a.diametre][1] / 2 + 5 - sup.d["tw"] / 2)
    return 5.0 * math.ceil(r / 5)


def _angle(m, b, bout: str, q, sec: dict, types: list[tuple]) -> float:
    """Au même nœud, une lisse sur l'âme du poteau et une autre sur sa semelle (angle du bâtiment) : celle de la semelle recule si leurs hauteurs se rencontrent. 0 sinon."""
    n, x = b.i if bout == "i" else b.j, _axes(m, b)
    S, d = _axes(m, q), sec[q.profil].d
    r = 0.0
    for b2, bout2, t2, sup2, face2 in types:
        if b2 is b or t2 != "plat_ame" or sup2 != q.id or face2 != "ame" or (b2.i if bout2 == "i" else b2.j) != n:
            continue
        y, d1, d2 = _axes(m, b2), sec[b.profil].d, sec[b2.profil].d
        demi = lambda R, v, g: (abs(float(R[1] @ v)) * g["b"] + abs(float(R[2] @ v)) * g["h"]) / 2  # noqa: E731
        debut = d.get("tw", 0) / 2 + _recul(m, b2, q, sec[b2.profil], sec[q.profil], "ame")
        haut = np.cross(x[0], y[0])
        if demi(x, y[0], d1) + 5 > debut and demi(x, haut, d1) + demi(y, haut, d2) > 0:
            r = max(r, demi(y, x[0], d2) + 10 - (abs(float(x[0] @ S[2])) * d["h"] + abs(float(x[0] @ S[1])) * d["b"]) / 2)
    return 5.0 * math.ceil(r / 5) if r > 10 else 0.0


def _extremes(E: np.ndarray, exact: bool = True) -> list[int]:
    """Indices des lignes (N, V, M) qui peuvent gouverner.

    exact : à signes égaux de N et M, celles qu'aucune autre ne dépasse sur toutes les composantes. Sinon (pied, où la compression aide) : extrêmes de sommes signées."""
    if exact:
        A, signe = np.abs(E), (E[:, 0] > 0) * 2 + (E[:, 2] > 0)
        r: list[int] = []
        A = np.where(A < 1e-6 * np.maximum(A.max(0), 1e-9), 0.0, A)
        for s in np.unique(signe):
            ids = np.flatnonzero(signe == s)
            reste = ids[np.argsort(-(A[ids] / np.maximum(A.max(0), 1e-9)).sum(1), kind="stable")]
            while len(reste):
                k, reste = reste[0], reste[1:]
                r.append(int(k))
                reste = reste[(A[reste] > A[k] * (1 + 1e-9)).any(1)]
        return r
    e = E / np.maximum(np.abs(E).max(0), 1e-9)
    r = []
    for w in itertools.product((-1, 0, 1), (0, 1), (-1, 0, 1)):
        if any(w):
            k = int((e @ np.array(w)).argmax())
            if k not in r:
                r.append(k)
    return r[: CAS_MAX * 2]


def _poser_goussets(m: ModeleStructure, profils: dict) -> list[str]:
    """Longueur et excentrement réels des cordons, tirés de la maquette : chaque gousset y contourne les pièces voisines. Rend ceux qui n'ont pas trouvé de place."""
    from ..detail.pieces import modele_detail

    A, vus = {a.id: a for a in m.assemblages if a.type == "gousset"}, set()
    if not A:
        return []
    for q in modele_detail(m, profils, soudures=False).pieces:
        if q.genre == "Gousset" and "ls" in q.dimensions:
            A[q.assemblage].cotes |= {"ls": round(q.dimensions["ls"], 1), "ex": round(q.dimensions["ex"], 1)}
            vus.add(q.assemblage)
    return sorted(set(A) - vus)


def concevoir(m0: ModeleStructure, r, p, profils: dict, materiaux: dict, dire=None) -> Attaches:
    """Définit et dimensionne les assemblages d'un modèle analysé. m0 n'est pas modifié."""
    m = m0.model_copy(deep=True)
    m.assemblages = []
    sec = {b.profil: section_du_catalogue(b.profil, profils[b.profil]) for b in m.barres}
    types, sans = _choisir_types(m, sec)
    B = {b.id: b for b in m.barres}
    k = ec.Coefficients(m.reglages.gamma_m0, m.reglages.gamma_m1, m.reglages.gamma_m2, m.reglages.origine)
    elu = r.sources("ELU")
    groupes: dict[tuple, list] = defaultdict(list)
    n_type = defaultdict(int)
    for b, bout, t, sup, face in sorted(types, key=lambda x: PREMIERS.index(x[2]) if x[2] in PREMIERS else len(PREMIERS)):  # les platines d'abord : pannes, potelets et sablières les contournent
        sp = B[sup].profil if sup else ""
        au_joint = t == "plat_ame" and any(x[2] == "continuite" and (x[0].i if x[1] == "i" else x[0].j) == (b.i if bout == "i" else b.j) for x in types)
        groupes[(t, b.groupe, b.profil, B[sup].groupe if sup else "", sp, face, au_joint)].append((b, bout, sup))
    bilan, au_noeud, nuances = [], barres_par_noeud(m), Nuances(m, profils, materiaux)
    travail = list(groupes.items())  # s'allonge si les platines de joint d'un même groupe diffèrent
    for q, ((t, role, prof, role_sup, sp, face, au_joint), membres) in enumerate(travail, 1):
        if dire:
            dire(q, len(travail), f"Assemblages : {TYPES_ASSEMBLAGE[t].lower()}, {role.lower()}")
        s, sup = sec[prof], sec.get(sp)
        platine = None
        if au_joint:
            par: dict[tuple, list] = defaultdict(list)
            for x in membres:
                o = platine_prolongee(m, Assemblage(id="x", type=t, barre=x[0].id, bout=x[1], support=x[2], face=face), sup)
                par[None if o is None else (round(o["tp"], 2), round(o["bord"], 2), round(o["reste"], 1))].append((x, o))
            if None in par:
                sans.setdefault("barre qui arrive sur un joint de son support hors du plan des platines : disposition non programmée", []).extend(f"{x[0].id}{x[1]}" for x, _ in par.pop(None))
            if not par:
                continue
            (premier, *autres) = par.values()
            membres, platine = [x for x, _ in premier], premier[0][1]
            travail += [((t, role, prof, role_sup, sp, face, au_joint), [x for x, _ in v]) for v in autres]
        b0 = membres[0][0]
        ac = acier_du_catalogue(b0.materiau, materiaux[b0.materiau], s.t_max)
        asup = acier_du_catalogue(B[membres[0][2]].materiau, materiaux[B[membres[0][2]].materiau], sup.t_max) if sup else None
        cas, moments, hors_du_plan, plus, tout = [], defaultdict(list), set(), {}, {}
        voisinage = t in ("plat_ame", "gousset", "encastrement", "soude")  # la résistance dépend aussi des barres voisines et du support : ces grandeurs entrent dans le choix des combinaisons (D45)
        for b, bout, idsup in membres:
            tmp = Assemblage(id="x", type=t, barre=b.id, bout=bout, support=idsup, face=face)
            E, plan2 = [], []
            if t == "semelle":
                reperes = pose(m, tmp)
            for src in elu:
                if t == "semelle":  # réaction, effort dans l'axe du support, effort dans l'axe de la barre
                    f = action_sur_le_support(m, r, b.id, bout, src)
                    E.append((float(f @ reperes[0]), float(f @ reperes[2]), float(f @ reperes[1])))
                    continue
                e = efforts_du_bout(r, tmp, src)
                E.append((max(e["N"], 0.0) if b.traction_seule else e["N"], tranchant(tmp, e, s.forme == "RHS"), -e["My"]))
                plan2.append((abs(e["My"]), abs(e["Mz"]), abs(e["Mt"])))
            E = np.array(E)
            E[np.abs(E) < np.array([1.0, 1.0, 1.0 if t == "semelle" else 1e3])] = 0.0
            if t == "encastrement" and role == "Arbalétriers":
                moments[(idsup, b.j if bout == "j" else b.i)].append(E[:, 2])
            X = E
            if voisinage:
                contexte = contextes_du_noeud(m, r, tmp, sup, asup, au_noeud, nuances)
                for src in elu:
                    y = contexte(src)
                    tout[b.id, idsup, src, bout] = y
                    net = y.get("N_net", 0.0)
                    plus[b.id, idsup, src, bout] = (max(net, 0.0), max(-net, 0.0), y.get("n") or 0.0, max(y.get("sigma") or 0.0, 0.0), y.get("soudure_joint", 0.0))
                X = np.column_stack([E, [plus[b.id, idsup, src, bout] for src in elu]])
            gardes = _extremes(X, t != "pied")
            if t == "pied":  # second moment et torsion : leurs plus fortes valeurs, seules et avec le premier moment
                Q = np.array(plan2)
                u = Q / np.maximum(Q.max(0), 1e3)
                hors_du_plan |= {(*E[int(i)], b.id, idsup, elu[int(i)], bout) for i in (u[:, 1].argmax(), u[:, 2].argmax(), u[:, :2].sum(1).argmax())}
            for i in gardes:
                cas.append((*E[i], b.id, idsup, elu[i], bout))
        beta = 1.0
        for v in moments.values():  # nœud à deux poutres : β = 2 si leurs moments font tourner le poteau dans le même sens (tableau 5.4)
            if len(v) > 1 and (np.sign(v[0]) * np.sign(v[1]) < 0).any():
                beta = 2.0
        cas = [cas[i] for i in _extremes(np.array([(*c[:3], *plus.get(c[3:], ())) for c in cas]), t != "pied")] if t != "noeud_tube" else sorted(cas, key=lambda c: -abs(c[0]))[:60]
        cas += [c for c in sorted(hors_du_plan, key=lambda c: c[3:]) if c not in cas]
        ctx, fixes = {}, {}
        if t in AVEC_CONTEXTE:
            for c in cas:
                x = Assemblage(id="x", type=t, barre=c[3], bout=c[6], support=c[4], face=face)
                if (c[3], c[6]) not in fixes:
                    fixes[c[3], c[6]] = contexte_fixe(m, x, lambda b: sec[b.profil].d.get("h", 0.0), sup)
                ctx[c[3:]] = (tout.get(c[3:]) or contexte_du_noeud(m, r, x, c[5], sup, asup, au_noeud, nuances)) | fixes[c[3], c[6]]
        if t in ("encastrement", "continuite", "pied"):
            for c in cas:
                x = Assemblage(id="x", type=t, barre=c[3], bout=c[6], support=c[4])
                ctx[c[3:]] = ctx.get(c[3:], {}) | hors_plan(x, efforts_du_bout(r, x, c[5]))
        encastre = role.startswith("Poteaux") and p.pied == "Encastrement" and role != "Poteaux de mezzanine"
        meilleur = None
        recul = max(max(_recul(m, b, B[i], s, sup, face), _apres_les_boulons(m, b, bout, B[i], s, sup, face)) for b, bout, i in membres) if t == "plat_ame" else 10.0
        if t == "plat_ame" and face == "aile" and role_sup.startswith("Poteaux"):
            recul = max(recul, *(_angle(m, b, bout, B[i], sec, types) for b, bout, i in membres))
        recul = max(recul, platine["bord"] + 10) if platine else recul
        for d, cotes in _candidats(t, s, sup, p, encastre, beta, recul, face, platine):
            a = Assemblage(id="x", type=t, barre=b0.id, support=membres[0][2], face=face, diametre=d, cotes=cotes)
            try:
                ap = acier_du_catalogue(b0.materiau, materiaux[b0.materiau], max((cotes.get(x, 0) for x in ("tp", "tg")), default=0))
                u, absents = 0.0, set()
                for ic, c in enumerate(cas):
                    avant = u
                    for z in _controler(a, s, ac, sup, asup, ap, k, *c[:3], contexte=ctx.get(c[3:])):
                        if z.etat == "non_traite":
                            if z.code != "effort_normal" or abs(c[0]) > 0.01 * s.c.A * ac.fy:
                                absents.add(z.code)
                        elif z.taux is not None:
                            u = max(u, z.taux)
                    if u > max(1.0, avant) and ic:  # le cas qui élimine passe en tête : il éliminera sans doute aussi le candidat suivant
                        cas.insert(0, cas.pop(ic))
                    if meilleur and u > 1 and (u >= meilleur[1] or meilleur[1] <= 1):
                        break
            except (ErreurCharpente, ZeroDivisionError):
                continue
            nt = len(absents)
            if meilleur is None or (u <= 1, -nt, -u) > (meilleur[1] <= 1, -meilleur[0], -meilleur[1]):
                meilleur = (nt, u, d, cotes)
            if u <= 1 and nt == 0:
                break
        if meilleur is None:
            sans.setdefault(f"aucune disposition constructible : {TYPES_ASSEMBLAGE[t].lower()} {prof} sur {sp or 'béton'}", []).extend(f"{b.id}{x}" for b, x, _ in membres)
            continue
        for b, bout, idsup in membres:
            n_type[t] += 1
            m.assemblages.append(Assemblage(id=f"{ {'pied': 'PI', 'encastrement': 'EN', 'continuite': 'CT', 'plat_ame': 'PL', 'semelle': 'SE', 'gousset': 'GO', 'soude': 'SO', 'noeud_tube': 'NT'}[t]}.{n_type[t]}", type=t, barre=b.id, bout=bout,
                                            support=idsup, face=face, diametre=meilleur[2], cotes={x: float(y) for x, y in meilleur[3].items()}))
        bilan.append(((t, role, prof, role_sup, sp), [a.id for a in m.assemblages[-len(membres):]]))
    genes = _poser_goussets(m, profils)
    v = verifier_assemblages(m, r, profils, materiaux)
    gr = []
    for (t, role, prof, role_sup, sp), ids in bilan:
        pire = max((v[i] for i in ids), key=lambda x: (x.etat not in ("Contrôles satisfaits", PARTIEL), x.etat == PARTIEL, x.taux or 0))
        gr.append((f"{TYPES_ASSEMBLAGE[t]} : {role.lower()} {prof} sur " + (f"{role_sup.lower()} {sp}" if sp else "béton"), len(ids), pire.taux, pire.etat + (f" ({pire.motif})" if pire.motif else "")))
    notes = ["Assemblages dimensionnés avec les efforts des combinaisons gardées. Boulons 8.8, béton de fck = " + f"{p.fck:g} MPa sous les pieds, sans jarret d'encastrement."]
    if genes:
        notes.append(f"Goussets sans place entre les pièces voisines : {len(genes)}, dont {genes[0]}. Disposition à étudier.")
    if sans:
        notes.append("Bouts de barre sans assemblage défini : " + " ; ".join(f"{len(x)} × {r_}" for r_, x in sans.items()) + ".")
    return Attaches(m, v, gr, sans, notes)
