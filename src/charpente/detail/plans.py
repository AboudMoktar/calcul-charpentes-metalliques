"""Plans d'exécution tirés de la maquette : ensemble, élévations, coupes, fabrication, plats, assemblages, ancrages.

Chaque plan est un DXF à l'échelle 1 dans l'espace objet ; textes, cotes et cartouche ont leur taille papier à l'échelle du plan.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date

import numpy as np

from ..cao import metal
from ..cao.document import STYLE_COTE, calque, nouveau
from ..domaine.erreurs import DonneesInvalides
from ..structure.modele import TYPES_ASSEMBLAGE, ModeleStructure
from .nomenclature import Ensemble, ensembles, par_barre, relatif
from .pieces import BOULONS, PLATS, PROFILES, SOUDURES, ModeleDetail, Piece, polygone

X, Y, Z = np.eye(3)


@dataclass
class PlanGenere:
    numero: str
    titre: str
    format: str
    echelle: float
    doc: object
    remarques: list[str] = field(default_factory=list)


@dataclass
class Options:
    format: str = "A3"
    projet: str = ""
    reference: str = ""
    auteur: str = ""
    revision: str = "0"
    etat: str = "À vérifier"
    caches: bool = True


ETAGE = 3.8  # mm sur le papier, entre deux étages de textes de cote


class _Feuille:
    def __init__(self, o: Options, numero: str, titre: str, n: float, format_: str | None = None):
        self.o, self.n, self.format = o, n, format_ or o.format
        self.doc = nouveau(n)
        self.m = self.doc.modelspace()
        self.numero, self.titre = numero, titre
        self.zone = metal.feuille(self.m, self.format, n, {"titre": titre, "projet": o.projet, "reference": o.reference, "numero": numero, "auteur": o.auteur, "date": f"{date.today():%d/%m/%Y}", "revision": o.revision, "etat": o.etat})
        self.remarques: list[str] = []

    def rendre(self) -> PlanGenere:
        return PlanGenere(self.numero, self.titre, self.format, self.n, self.doc, self.remarques)

    def traits(self, traits, ox, oy, calque_="PROFILES", f=None):
        """Pose des traits projetés ; f(x) : abscisse d'une vue interrompue."""
        f = f or (lambda x: x)
        cv, cc = calque(self.doc, calque_), calque(self.doc, "CACHE")
        for t in traits:
            a = {"layer": cc if t.cache else cv}
            if t.genre == "ligne":
                (x0, y0), (x1, y1) = t.points
                self.m.add_line((ox + f(x0), oy + y0), (ox + f(x1), oy + y1), a)
            elif t.genre == "arc":
                c = (ox + f(t.centre[0]), oy + t.centre[1])
                if t.angles == (0.0, 360.0):
                    self.m.add_circle(c, t.rayon, a)
                else:
                    self.m.add_arc(c, t.rayon, *t.angles, dxfattribs=a)
            else:
                self.m.add_lwpolyline([(ox + f(x), oy + y) for x, y in t.points], dxfattribs=a)

    def cote(self, a, b, pos, vertical=False, texte="<>", place=None):
        """place : milieu du texte, s'il ne va pas à sa place ordinaire."""
        if abs(a[1] - b[1] if vertical else a[0] - b[0]) < 0.05:
            return
        d = self.m.add_linear_dim(base=pos, p1=a, p2=b, angle=90 if vertical else 0, dimstyle=STYLE_COTE, text=texte, location=place, dxfattribs={"layer": calque(self.doc, "COTES")})
        d.render()

    def chaine(self, xs, y0, y, f=None, vertical=False) -> int:
        """Suite de cotes ; f : abscisse dessinée d'une vraie abscisse (vue interrompue). y0 : départ des lignes d'attache. Rend le nombre d'étages de textes ajoutés."""
        f = f or (lambda x: x)
        xs = _distincts(xs)
        etages = _etages(xs, f, self.n)
        vers = 1 if y >= y0 else -1  # les textes trop serrés montent, en s'éloignant de la pièce
        for a, b, k in zip(xs, xs[1:], etages, strict=False):
            t = "<>" if abs((f(b) - f(a)) - (b - a)) < 0.05 else nombre(b - a)
            p = ((y0, f(a)), (y0, f(b)), (y, 0)) if vertical else ((f(a), y0), (f(b), y0), (0, y))
            m = (f(a) + f(b)) / 2
            v = y + vers * (2.6 + (k - (vers == (1 if vertical else -1))) * ETAGE) * self.n  # d'abord de l'autre côté de la ligne si le texte ordinaire est du côté de la pièce
            self.cote(*p, vertical, t, ((v, m) if vertical else (m, v)) if k else None)
        return max(etages, default=0)

    def ecrire(self, p, t, h=2.5, **k):
        return metal.ecrire(self.m, p, t, h, self.n, **k)


def nombre(x: float) -> str:
    return f"{x:.1f}".rstrip("0").rstrip(".").replace(".", ",")


def _etages(xs: list[float], f, n: float) -> list[int]:
    """Étage du texte de chaque cote d'une suite : 0 sur la ligne de cote, puis de plus en plus loin tant que deux textes voisins se toucheraient."""
    droites: list[float] = []
    r = []
    for a, b in zip(xs, xs[1:], strict=False):
        m, w = (f(a) + f(b)) / 2, (1.75 * len(nombre(b - a)) + 1.0) * n
        k = next((k for k, x in enumerate(droites) if m - w / 2 > x), len(droites))
        droites[k:k + 1] = [m + w / 2]
        r.append(k)
    return r


def _distincts(xs, tol=0.5) -> list[float]:
    r: list[float] = []
    for x in sorted(map(float, xs)):
        if not r or x - r[-1] > tol:
            r.append(x)
    return r


def _formes(pieces: list[Piece], percer=True):
    from . import solides as so

    cache: dict = {}
    r = []
    for p in pieces:
        k = id(p.corps), len(p.percages)
        if k not in cache:
            cache[k] = so.solide(p, percer)
        r.append(so.dans_le_modele(p, cache[k]))
    return so.compose(r)


def _boite(traits):
    p = np.array([q for t in traits for q in (t.points if t.genre != "arc" else [(t.centre[0] - t.rayon, t.centre[1] - t.rayon), (t.centre[0] + t.rayon, t.centre[1] + t.rayon)] if t.angles == (0.0, 360.0) else t.points)])
    return (*p.min(0), *p.max(0))


# ------------------------------------------------------------------ vues d'ensemble

VUES = {"face": (X, Z), "arriere": (-X, Z), "gauche": (-Y, Z), "droite": (Y, Z), "dessus": (X, Y)}


def files(m: ModeleStructure) -> tuple[dict[float, str], dict[float, str]]:
    """Files des poteaux : lettres selon X, numéros selon Y. Coordonnées en mm."""
    pieds = {(round(p.x * 1000, 1), round(p.y * 1000, 1)) for b in m.barres for p in [min(m.point(b.i), m.point(b.j), key=lambda q: q.z)]
             if math.hypot(m.point(b.i).x - m.point(b.j).x, m.point(b.i).y - m.point(b.j).y) < 0.2 * m.longueur(b)}
    xs, ys = _distincts([p[0] for p in pieds], 20), _distincts([p[1] for p in pieds], 20)
    lettre = lambda i: (chr(64 + i // 26) if i >= 26 else "") + chr(65 + i % 26)  # noqa: E731
    return {x: lettre(i) for i, x in enumerate(xs)}, {y: str(i + 1) for i, y in enumerate(ys)}


def vue_ensemble(d: ModeleDetail, m: ModeleStructure, o: Options, numero: str, titre: str, barres: set[str], droite, haut, reperes=True, plats=True, horizontales=None, verticales=None, niveaux=True) -> PlanGenere:
    """Projection à lignes cachées d'un choix de barres, axes, files, cotes et repères d'ensemble."""
    m = d.modele or m
    from . import solides as so

    droite, haut = np.asarray(droite, float), np.asarray(haut, float)
    ps = [p for p in d.pieces if (p.genre in PROFILES and p.id in barres) or (plats and p.genre in PLATS and p.barre in barres)]
    if not ps:
        raise DonneesInvalides("Aucune barre dans cette vue.")
    tr = so.projeter(_formes(ps, percer=False), droite, haut, caches=False)
    x0, y0, x1, y1 = _boite(tr)
    fl, fh = metal.FORMATS[o.format]
    dl, dh = fl - 2 * metal.MARGE - 70, fh - 2 * metal.MARGE - metal.CARTOUCHE[1] - 55
    n = metal.echelle_pour(x1 - x0, y1 - y0, dl, dh)
    f = _Feuille(o, numero, titre, n)
    zx0, zy0, zx1, zy1 = f.zone
    ox, oy = (zx0 + zx1 - x0 - x1) / 2, (zy0 + zy1 - y0 - y1) / 2 + 6 * n
    f.traits(tr, ox, oy)
    # files et cotes entre files
    fx, fy = files(m)
    marques = []
    for axe, noms in ((X, fx), (Y, fy)):
        k = float(axe @ droite)
        if abs(k) > 0.99:
            marques += [(ox + c * k, t) for c, t in noms.items() if x0 - 500 <= c * k <= x1 + 500]
    horiz = []
    for axe, noms in ((X, fx), (Y, fy)):
        k = float(axe @ haut)
        if abs(k) > 0.99:
            horiz += [(oy + c * k, t) for c, t in noms.items()]
    bas = oy + y0
    for x, t in marques:
        metal.file(f.m, (x, bas - 24 * n), (x, oy + y1 + 5 * n), t, n)
    f.chaine([x for x, _ in marques], bas - 2 * n, bas - 10 * n)
    if len(marques) > 2:
        f.chaine([min(x for x, _ in marques), max(x for x, _ in marques)], bas - 2 * n, bas - 18 * n)
    g = ox + x0
    for y, t in horiz:
        metal.file(f.m, (g - 24 * n, y), (ox + x1 + 5 * n, y), t, n)
    f.chaine([y for y, _ in horiz], g - 2 * n, g - 10 * n, vertical=True)
    if len(horiz) > 2:
        f.chaine([min(y for y, _ in horiz), max(y for y, _ in horiz)], g - 2 * n, g - 18 * n, vertical=True)
    if niveaux and abs(haut[2]) > 0.99:
        zs = _distincts([m.point(i).z * 1000 for b in m.barres if b.id in barres for i in (b.i, b.j)], 100)
        garde: list[float] = []
        for z in zs:
            if not garde or z - garde[-1] > 6 * n:
                garde.append(z)
        for z in garde:
            metal.niveau(f.m, (ox + x1 + 4 * n, oy + z), z, n)
    if reperes:
        _reperer(f, d, ps, ox, oy, droite, haut)
    return f.rendre()


def _reperer(f, d, ps, ox, oy, droite, haut):
    """Repère d'ensemble au milieu de chaque barre vue en vraie longueur ; les étiquettes ne se recouvrent pas."""
    rep, n, prises = par_barre(d), f.n, []
    for p in sorted((p for p in ps if p.genre in PROFILES), key=lambda p: -p.longueur):
        c = p.corps[0]
        a, b = (p.monde((v, 0, 0)) for v in (c.debut[0], c.fin[0]))
        a, b = (np.array([q @ droite, q @ haut]) for q in (a, b))
        u = b - a
        L = float(np.linalg.norm(u))
        t = rep[p.id]
        w = metal.largeur(t, 2.2) * n + 1.6 * n
        if L < w:
            continue
        ang = math.degrees(math.atan2(u[1], u[0]))
        ang = ang - 180 if ang > 90.01 else ang + 180 if ang < -89.99 else ang
        for k in (0.5, 0.38, 0.62, 0.28, 0.72, 0.18, 0.82):
            q = a + u * k
            if all(np.linalg.norm(q - z) > 0.8 * (w + zw) / 2 + 1.5 * n for z, zw in prises):
                break
        else:
            continue
        prises.append((q, w))
        e = (ox + q[0], oy + q[1])
        h = f.m.add_wipeout(_rect(e, w, 3.4 * n, ang), {"layer": calque(f.doc, "TEXTES")})
        h.dxf.layer = "TEXTES"
        f.m.add_lwpolyline(_rect(e, w, 3.4 * n, ang), close=True, dxfattribs={"layer": "TEXTES", "lineweight": 9})
        f.ecrire(e, t, 2.2, al="MIDDLE_CENTER", angle=ang)


def _rect(c, w, h, ang):
    k, s = math.cos(math.radians(ang)), math.sin(math.radians(ang))
    return [(c[0] + x * k - y * s, c[1] + x * s + y * k) for x, y in ((-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2))]


def plans_ensemble(d: ModeleDetail, m: ModeleStructure, o: Options, premier=1) -> list[PlanGenere]:
    """Toiture en plan, ou un plan par plancher pour un bâtiment à étages, puis une élévation par file ; planchers et files identiques regroupés."""
    m = d.modele or m
    r, num = [], premier
    pts = {p.id: np.array(p.xyz) * 1000 for p in m.points}
    dispo = {p.id for p in d.pieces if p.genre in PROFILES}
    bs = [b for b in m.barres if b.id in dispo]
    vert = lambda b: math.hypot(*(pts[b.i] - pts[b.j])[:2]) < 0.2 * np.linalg.norm(pts[b.i] - pts[b.j])  # noqa: E731
    toit = {b.id for b in bs if not vert(b) and min(pts[b.i][2], pts[b.j][2]) > 100}
    plan = len({round(float(p[1])) for p in pts.values()}) == 1
    if m.batiment:
        etages = defaultdict(list)
        for z in _distincts([pts[b.i][2] for b in bs if b.id in toit and abs(pts[b.i][2] - pts[b.j][2]) < 20], 20):
            ids = {b.id for b in bs if b.id in toit and abs(pts[b.i][2] - z) < 20 and abs(pts[b.j][2] - z) < 20}
            etages[tuple(sorted((m.barre(i).profil, *sorted(tuple(np.round(pts[q][:2], 0)) for q in (m.barre(i).i, m.barre(i).j))) for i in ids))].append((z, ids))
        for v in etages.values():
            quoi = " ; ".join(f"{z / 1000:+.3f}".replace(".", ",") for z, _ in v)
            r.append(vue_ensemble(d, m, o, f"{num:03d}", f"Plancher{'s' if len(v) > 1 else ''} {quoi}", v[0][1], X, Y))
            num += 1
    elif toit and not plan:
        r.append(vue_ensemble(d, m, o, f"{num:03d}", "Vue en plan de la charpente", toit, X, Y))
        num += 1
    for axe, dr, noms, nom in ((1, X, files(m)[1], "file"), (0, Y, files(m)[0], "file")):
        groupes = defaultdict(list)
        cs = _distincts([pts[i][axe] for b in bs for i in (b.i, b.j)], 20)
        for c in cs:
            ids = {b.id for b in bs if abs(pts[b.i][axe] - c) < 20 and abs(pts[b.j][axe] - c) < 20}
            if len(ids) < 3 or not any(vert(m.barre(i)) for i in ids):
                continue
            k = tuple(sorted((m.barre(i).profil, *(tuple(np.round(np.delete(pts[q], axe), 0)) for q in sorted((m.barre(i).i, m.barre(i).j), key=lambda q: tuple(np.delete(pts[q], axe))))) for i in ids))
            groupes[k].append((c, ids))
        for v in groupes.values():
            t = [next((n for z, n in noms.items() if abs(z - c) < 20), None) for c, _ in v]
            qui = ", ".join(t) if all(t) else ", ".join(f"{'XY'[axe]} = {c / 1000:.3f}".replace(".", ",") for c, _ in v)
            r.append(vue_ensemble(d, m, o, f"{num:03d}", f"Élévation {nom}{'s' if len(v) > 1 else ''} {qui}", v[0][1], dr if axe == 1 else dr, Z))
            num += 1
    return r


def coupe(d: ModeleDetail, m: ModeleStructure, o: Options, numero: str, axe: str, position: float, profondeur: float, sens: int = 1) -> PlanGenere:
    """Vue des barres rencontrées entre `position` et `position + sens × profondeur` (m), selon x, y ou z."""
    m = d.modele or m
    k = "xyz".index(axe)
    a, b = sorted((position * 1000, (position + sens * profondeur) * 1000))
    ids = set()
    for p in d.pieces:
        if p.genre in PROFILES:
            c = p.corps[0]
            z = sorted(float(p.monde((v, 0, 0))[k]) for v in (c.debut[0], c.fin[0]))
            if z[0] <= b + 1 and z[1] >= a - 1:
                ids.add(p.id)
    dr, ha = {"x": (Y * -sens if sens > 0 else Y, Z), "y": (X if sens > 0 else -X, Z), "z": (X, Y)}[axe]
    return vue_ensemble(d, m, o, numero, f"Coupe {axe.upper()} = {position:g} m, profondeur {profondeur:g} m".replace(".", ","), ids, dr, ha)


def plan_ancrages(d: ModeleDetail, m: ModeleStructure, o: Options, numero: str) -> PlanGenere | None:
    """Implantation : platines de pied et tiges, cotées d'une file à l'autre."""
    pieds = {a.id: a for a in m.assemblages if a.type == "pied"}
    pl = [p for p in d.pieces if p.assemblage in pieds and p.genre == "Platine"]
    if not pl:
        return None
    fx, fy = files(m)
    P = np.array([p.origine[:2] for p in pl])
    marge = max(max(p.dimensions["l"], p.dimensions["h"]) for p in pl)
    fl, fh = metal.FORMATS[o.format]
    n = metal.echelle_pour(np.ptp(P[:, 0]) + marge, np.ptp(P[:, 1]) + marge, fl - 95, fh - 2 * metal.MARGE - metal.CARTOUCHE[1] - 45)
    f = _Feuille(o, numero, "Implantation des ancrages", n)
    zx0, zy0, zx1, zy1 = f.zone
    ox, oy = (zx0 + zx1 - P[:, 0].min() - P[:, 0].max()) / 2, (zy0 + zy1 - P[:, 1].min() - P[:, 1].max()) / 2 + 6 * n
    lignes = {}
    for p in pl:
        c = polygone(p.corps[0].boucles[0]) @ p.R[1:] + p.origine
        f.m.add_lwpolyline([(ox + q[0], oy + q[1]) for q in c], close=True, dxfattribs={"layer": calque(f.doc, "PLATINES")})
        for b in p.corps[0].boucles[1:]:
            q = polygone(b)
            ce = p.origine + (q.min(0) + q.max(0)) / 2 @ p.R[1:]
            f.m.add_circle((ox + ce[0], oy + ce[1]), np.ptp(q[:, 0]) / 2, {"layer": calque(f.doc, "BOULONS")})
        a = pieds[p.assemblage]
        k = (p.repere, p.designation, f"{int(a.cotes.get('tiges', 0))} M{a.diametre} {a.classe}", nombre(a.cotes.get("entraxe", 0)), nombre(a.cotes.get("ecart", 0)), f"{p.origine[2] / 1000:+.3f}".replace(".", ","))
        lignes[k] = lignes.get(k, 0) + 1
        metal.repere(f.m, (ox + p.origine[0], oy + p.origine[1]), (ox + p.origine[0] + 6 * n, oy + p.origine[1] + 6 * n), f"{a.barre} {p.repere}", n)
    bas, g = oy + P[:, 1].min() - marge / 2, ox + P[:, 0].min() - marge / 2
    for x, t in fx.items():
        metal.file(f.m, (ox + x, bas - 24 * n), (ox + x, oy + P[:, 1].max() + marge), t, n)
    for y, t in fy.items():
        metal.file(f.m, (g - 24 * n, oy + y), (ox + P[:, 0].max() + marge, oy + y), t, n)
    f.chaine([ox + x for x in fx], bas - 2 * n, bas - 10 * n)
    f.chaine([oy + y for y in fy], g - 2 * n, g - 10 * n, vertical=True)
    if len(fx) > 2:
        f.chaine([ox + min(fx), ox + max(fx)], bas - 2 * n, bas - 18 * n)
    if len(fy) > 2:
        f.chaine([oy + min(fy), oy + max(fy)], g - 2 * n, g - 18 * n, vertical=True)
    metal.tableau(f.m, ((metal.MARGE + 4) * n, (metal.MARGE + 10 + 5 * (len(lignes) + 1)) * n) if len(lignes) < 6 else ((metal.MARGE + 4) * n, (fh - metal.MARGE - 3) * n),
                  [("Platine", 16), ("Dimensions", 40), ("Tiges", 28), ("Entraxe files", 22), ("Écart", 16), ("Sous-face (m)", 24), ("Nombre", 16)], [[*k[:-1], k[-1], v] for k, v in lignes.items()], n, titre="Platines de pied")
    f.remarques.append("Longueur et ancrage des tiges à fixer par le calcul des fondations.")
    f.ecrire((zx0, zy0 - 3 * n), "Longueur et ancrage des tiges à fixer par le calcul des fondations.", 2.5)
    return f.rendre()


# ------------------------------------------------------------------ fabrication


class _Interruption:
    """Abscisse dessinée d'une vue interrompue : les zones sans détail sont raccourcies."""

    def __init__(self, L0, L1, details, n, dispo):
        marge = 60 + 6 * n
        z = []
        for a, b in sorted([(L0, L0), (L1, L1), *details]):
            a, b = max(L0, a - marge), min(L1, b + marge)
            if z and a <= z[-1][1] + 25 * n:
                z[-1][1] = max(z[-1][1], b)
            else:
                z.append([a, b])
        self.trous = []
        if (L1 - L0) > dispo:  # on ne coupe que si la vue entière ne tient pas
            self.trous = [(a[1], b[0]) for a, b in zip(z, z[1:], strict=False)]
        n_ = len(self.trous)
        reste = dispo - ((L1 - L0) - sum(b - a for a, b in self.trous))
        self.jeu = max(6 * n, min(90 * n, reste / n_ if n_ else 0, *(0.9 * (b - a) for a, b in self.trous)))  # la place libre rend la vue plus lisible

    def __call__(self, x):
        d = 0.0
        for a, b in self.trous:
            if x >= b:
                d += (b - a) - self.jeu
            elif x > a:
                return a - d + self.jeu * (x - a) / (b - a)
        return x - d


def plan_ensemble_soude(e: Ensemble, d: ModeleDetail, o: Options, numero: str) -> PlanGenere:
    """Fiche de fabrication d'un ensemble : trois vues, cotes, perçages, nomenclature, soudures."""
    from . import solides as so

    p = e.principale
    portees = [relatif(p, q) for q in e.portees]
    bar = relatif(p, p)
    forme = _formes([bar, *portees])
    vues = {k: so.projeter(forme, dr, ha, caches=o.caches) for k, (dr, ha) in {"face": (X, Z), "dessus": (X, Y)}.items()}
    c0 = p.corps[0]
    L0, L1 = c0.debut[0], c0.fin[0]
    B = {k: _boite(v) for k, v in vues.items()}
    x0, x1 = min(B["face"][0], B["dessus"][0]), max(B["face"][2], B["dessus"][2])
    H, W = B["face"][3] - B["face"][1], B["dessus"][3] - B["dessus"][1]
    # chaque détail occupe un intervalle le long de la barre
    ty = [(h.centre[0], h.centre[2], h.d) for h in p.percages if abs(h.axe[1]) > 0.9]  # vus de face
    tz = [(h.centre[0], h.centre[1], h.d) for h in p.percages if abs(h.axe[2]) > 0.9]  # vus de dessus
    det = [(x - h_ / 2, x + h_ / 2) for x, _, h_ in ty + tz]
    centres = []
    for q in portees:
        g = np.concatenate([np.concatenate([np.column_stack([np.full(len(b), v), b]) for v in (q.corps[0].debut[0], q.corps[0].fin[0])]) for b in q.corps[0].points()]) @ q.R + q.origine
        det.append((g[:, 0].min(), g[:, 0].max()))
        centres.append((g[:, 0].min(), g[:, 0].max(), q))
    fl, fh = metal.FORMATS[o.format]
    dispo_l, dispo_h = fl - 2 * metal.MARGE - 75, fh - 2 * metal.MARGE - metal.CARTOUCHE[1] - 92
    for n in metal.ECHELLES:
        it = _Interruption(x0, x1, det, n, dispo_l * n - 1.4 * W)
        larg = it(x1) - it(x0)
        if larg + 1.4 * W <= dispo_l * n and H + W <= dispo_h * n and n >= 5:
            break
    f = _Feuille(o, numero, f"Ensemble {e.repere} : {p.designation}, {e.quantite} exemplaire{'s' if e.quantite > 1 else ''}", n)
    zx0, zy0, zx1, zy1 = f.zone
    # chaînes de cotes au-dessus de la vue de face : bout biais, trous, puis plats ; le titre vient après la dernière
    obl = max(abs(v) for c in p.corps for v in (*c.debut[1:], *c.fin[1:])) > 1e-9
    longs = [((a + b) / 2, q) for a, b, q in centres if q.genre != "Gousset" and b - a < 0.4 * H + 60 and a > x0 + 1 and b < x1 - 1]
    cordons_g = defaultdict(list)  # un gousset n'est pas symétrique : on cote le début et la fin de son cordon
    for z in d.pieces:
        if z.genre in SOUDURES and any(z.assemblage == q.assemblage and q.genre == "Gousset" for q in e.portees):
            cordons_g[z.assemblage] += [float(p.local(z.monde((v, 0, 0)))[0]) for v in (0.0, z.dimensions["L"])]
    for v in cordons_g.values():
        longs += [(min(v), None), (max(v), None)]
    etages = int(obl) + bool(ty) + bool(longs)
    monte = [max(_etages(_distincts([L0, *xs, L1]), it, n), default=0) * ETAGE if xs else 0.0 for xs in ([x for x, *_ in ty], [x for x, _ in longs])]  # place des textes décalés, trous puis plats
    titre_y = (7 * max(1, etages) + 10 + sum(monte)) * n
    ox = zx0 + 24 * n - it(x0)
    oy = zy1 - titre_y - 7 * n - B["face"][3]
    oyd = oy + B["face"][1] - 46 * n - B["dessus"][3]
    f.traits(vues["face"], ox, oy, f=it)
    f.traits(vues["dessus"], ox, oyd, f=it)
    for a, b in it.trous:  # traits de rupture
        for o_, (_, v0, _, v1) in ((oy, B["face"]), (oyd, B["dessus"])):
            for x in ((it(a) + it(b)) / 2 - 1.2 * n, (it(a) + it(b)) / 2 + 1.2 * n):
                k, m_ = 1.2 * n, (v0 + v1) / 2
                f.m.add_lwpolyline([(ox + x, o_ + v0 - 2 * n), (ox + x, o_ + m_ - k), (ox + x - k, o_ + m_ - k / 3), (ox + x + k, o_ + m_ + k / 3), (ox + x, o_ + m_ + k), (ox + x, o_ + v1 + 2 * n)], dxfattribs={"layer": calque(f.doc, "COTES")})
    for o_ in (oy, oyd):
        f.m.add_line((ox + it(x0) - 4 * n, o_), (ox + it(x1) + 4 * n, o_), {"layer": calque(f.doc, "AXES")})
    fx = lambda x: ox + it(x)  # noqa: E731
    for trous, o_ in ((ty, oy), (tz, oyd)):
        for x, v, dt in trous:
            for u, w in ((0.9 * dt, 0), (0, 0.9 * dt)):
                f.m.add_line((fx(x) - u, o_ + v - w), (fx(x) + u, o_ + v + w), {"layer": calque(f.doc, "AXES"), "linetype": "CONTINUOUS"})
    # vue en bout, à droite de la vue de face, regardée depuis la gauche
    bout = so.projeter(forme, -Y, Z, caches=False)
    bb = _boite(bout)
    oxb = max(ox + it(x1) + 20 * n - bb[0], zx1 - 8 * n - bb[2] - 10 * n)
    f.traits(bout, oxb, oy)
    f.ecrire((ox + it(x0), oy + B["face"][3] + titre_y), "Vue de face", 3, gras=True)
    f.ecrire((ox + it(x0), oyd + B["dessus"][3] + 13 * n), "Vue de dessus", 3, gras=True)
    f.ecrire((oxb + bb[0], oy + B["face"][3] + titre_y), "Vue de gauche", 3, gras=True)

    chaine = lambda xs, y0, y: f.chaine(xs, y0, y, fx)  # noqa: E731 ; vraies longueurs dans une vue interrompue

    # face : longueur totale dessous, perçages de l'âme et plats dessus
    bas, haut = oy + B["face"][1], oy + B["face"][3]
    sec = c0.points()[0]  # contour réel : une cornière n'est pas centrée sur son axe
    zb = {-1: sec[:, 1].min(), 1: sec[:, 1].max()}
    if obl:
        g = {s: (c0.debut[0] + c0.debut[2] * zb[s], c0.fin[0] + c0.fin[2] * zb[s]) for s in (-1, 1)}
        chaine(g[-1], bas, bas - 9 * n)
        chaine(g[1], haut, haut + 7 * n)
    else:
        chaine([L0, L1], bas, bas - 9 * n)
    if abs((x1 - x0) - (L1 - L0)) > 0.5:
        chaine([x0, x1], bas, bas - 16 * n)
    hy = haut + (14 if obl else 7) * n
    if ty:
        chaine([L0, *(x for x, *_ in ty), L1], haut, hy)
        _verticales(f, ty, fx, oy, n, sec[:, 1])
    if longs:  # milieu de chaque plat, bouts du cordon de chaque gousset, même si l'âme est percée : jusqu'à la 0.14.0, cette chaîne manquait alors
        chaine([L0, *(x for x, _ in longs), L1], haut, hy + (7 + monte[0]) * n * bool(ty))
    basd = oyd + B["dessus"][1]
    if tz:
        chaine([L0, *(x for x, *_ in tz), L1], basd, basd - 9 * n)
        _verticales(f, tz, fx, oyd, n, sec[:, 0])
    # section
    f.cote((oxb + bb[0], oy + bb[1]), (oxb + bb[2], oy + bb[1]), (0, oy + bb[1] - 9 * n))
    f.cote((oxb + bb[2], oy + bb[1]), (oxb + bb[2], oy + bb[3]), (oxb + bb[2] + 9 * n, 0), True)
    # repères des plats, une bulle par plat, sur le premier étage libre
    pris: list[float] = [-1e9] * 4
    for a, b, q in sorted(centres, key=lambda x: x[0] + x[1]):
        g = q.origine
        s = -1 if a < x0 + 0.35 * (x1 - x0) else 1
        xb = fx((a + b) / 2)
        gauche, droite = (xb, xb + 18 * n) if s < 0 else (xb - 18 * n, xb)
        etage = next((k for k in range(4) if pris[k] < gauche and (k < 3 or gauche > ox + it(x0) + 40 * n)), 0)
        pris[etage] = max(pris[etage], droite)
        c = (xb, max(oy + float(np.clip(g[2], B["face"][1], B["face"][3])) - (0.15 + 0.1 * (etage % 3)) * H, bas + 1 * n))
        metal.repere(f.m, c, (c[0] - s * (5 + 2 * (etage % 3)) * n, bas - (21 + 3.8 * etage) * n), q.repere, n)
    # nomenclature, à gauche du cartouche
    lignes = [[p.repere, 1, p.designation, p.materiau, nombre(p.longueur), nombre(p.masse)]]
    comptes = defaultdict(list)
    for q in e.portees:
        comptes[q.repere].append(q)
    lignes += [[k, len(v), v[0].designation, v[0].materiau, None, nombre(sum(z.masse for z in v))] for k, v in comptes.items()]
    lignes.append(["", "", "Masse d'un ensemble (kg)", "", None, nombre(e.masse)])
    cols = [("Rep.", 14), ("Qté", 10), ("Désignation", 58), ("Nuance", 20), ("Long. (mm)", 22), ("Masse (kg)", 24)]
    ht = 5 * (len(lignes) + 1) + 5.5
    metal.tableau(f.m, ((metal.MARGE + 4) * n, (metal.MARGE + 3 + ht) * n), cols, lignes, n, titre=f"Nomenclature de {e.repere}")
    notes = [f"Barres du modèle : {', '.join(e.exemplaires[:14])}{'…' if len(e.exemplaires) > 14 else ''}"]
    ds = sorted({h.d for h in p.percages} | {np.ptp(polygone(b)[:, 0]) for q in e.portees for b in q.corps[0].boucles[1:]})
    if ds:
        notes.append("Trous : " + ", ".join(f"Ø{x:.0f}" for x in ds))
    par_gorge: dict[float, set[str]] = defaultdict(set)
    sans_cordon = set()
    for q in e.portees:
        g = {s.dimensions["a"] for s in d.pieces if s.genre in SOUDURES and s.assemblage == q.assemblage}
        for v in g:
            par_gorge[v].add(q.repere)
        if q.genre == "Raidisseur" or not g:
            sans_cordon.add(q.repere)
    propres = {s.dimensions["a"] for s in d.pieces if s.genre in SOUDURES and s.barre == p.id and s.assemblage not in {q.assemblage for q in e.portees}}
    if par_gorge:
        notes.append("Cordons d'angle : " + " ; ".join(f"{', '.join(sorted(r - sans_cordon, key=lambda k: int(k[2:] or 0)))} a = {nombre(g)} mm" for g, r in sorted(par_gorge.items()) if r - sans_cordon) + ". Voir le détail d'assemblage.")
    if propres:
        notes.append("Soudure de la barre sur son support : a = " + ", ".join(nombre(g) for g in sorted(propres)) + " mm.")
    decales = {}
    for _, _, q in centres:
        zs = np.concatenate([np.column_stack([np.full(len(b), v), b]) for b in q.corps[0].points()[:1] for v in (q.corps[0].debut[0], q.corps[0].fin[0])]) @ q.R[:, 2] + q.origine[2]
        z = (zs.min() + zs.max()) / 2
        if q.genre != "Platine" and abs(z) > 1.0:
            decales[q.repere] = f"{q.repere} à {nombre(abs(z))} mm {'au-dessus' if z > 0 else 'au-dessous'}"
    if centres and any(q.genre != "Platine" for *_, q in centres):
        notes.append("Milieu des plats sur l'axe de la barre" + (", sauf " + ", ".join(decales.values()) if decales else "") + ".")
    if cordons_g:
        notes.append("Goussets : début et fin du cordon cotés.")
    if it.trous:
        notes.append("Vue interrompue : les cotes donnent les longueurs réelles.")
    if sans_cordon:
        notes.append("Raidisseurs : cordons à définir." if all(q.genre == "Raidisseur" for q in e.portees if q.repere in sans_cordon) else "Cordons à définir : " + ", ".join(sorted(sans_cordon)) + ".")
    xn = (metal.MARGE + 4 + sum(w for _, w in cols) + 4) * n
    yn = (metal.MARGE + metal.CARTOUCHE[1] + 3) * n
    place = (fl - metal.MARGE) * n - xn
    for t in reversed(notes):
        f.ecrire((xn, yn), t, min(2.5, 2.5 * place / (metal.largeur(t, 2.5) * n)))
        yn += 4.2 * n
    return f.rendre()


def _verticales(f, trous, fx, oy, n, bords):
    """Entraxes des trous en travers, une chaîne par groupe de même disposition, à côté de sa première apparition."""
    groupes = defaultdict(set)
    for x, z, _ in trous:
        groupes[round(x)].add(round(z, 1))
    deja = set()
    for x, zs in sorted(groupes.items()):
        k = tuple(sorted(zs))
        if k in deja or len(deja) >= 3:
            continue
        deja.add(k)
        xc = fx(x) + 9 * n
        f.chaine([oy + bords.min(), *(oy + z for z in k), oy + bords.max()], fx(x), xc, vertical=True)


# ------------------------------------------------------------------ plats


def plans_plats(d: ModeleDetail, o: Options, premier: int) -> list[PlanGenere]:
    """Tous les plats, à plat, cotés, plusieurs par feuille."""
    g = defaultdict(list)
    for p in d.pieces:
        if p.genre in PLATS:
            g[p.repere].append(p)
    if not g:
        return []
    fl, fh = metal.FORMATS[o.format]
    place_l, place_h = fl - 2 * metal.MARGE - 10, fh - 2 * metal.MARGE - metal.CARTOUCHE[1] - 12
    dims = []
    for k, v in g.items():
        c = polygone(v[0].corps[0].boucles[0])
        dims.append((k, v, np.ptp(c[:, 0]), np.ptp(c[:, 1])))
    n = max(2.0, metal.echelle_pour(max(x[2] for x in dims), max(x[3] for x in dims), place_l * 0.42, place_h - 63))
    n = max(n, 5.0) if len(dims) > 2 else n
    feuilles, f = [], None
    for k, v, l, h in sorted(dims, key=lambda x: (-x[3], x[0])):
        w, ht = l + 48 * n, h + 58 * n
        if f is None or cx + w > x1 and cy - rang - ht < y0:  # noqa: F821 — définis avec la feuille
            f = _Feuille(o, f"{premier + len(feuilles):03d}", "Plats : platines, goussets et raidisseurs", n)
            feuilles.append(f)
            x0, y0, x1, y1 = f.zone
            cx, cy, rang = x0, y1, 0.0
        if cx + w > x1:
            cx, cy, rang = x0, cy - rang, 0.0
        rang = max(rang, ht)
        _plat(f, v[0], len(v), cx + 22 * n, cy - 32 * n, n)
        cx += w
    return [f.rendre() for f in feuilles]


def _plat(f, p, q, x, y, n):
    """Plat dont le coin haut gauche est en (x, y)."""
    c = polygone(p.corps[0].boucles[0], 8)
    mi, ma = c.min(0), c.max(0)
    T = lambda z: (x + z[0] - mi[0], y + z[1] - ma[1])  # noqa: E731
    f.m.add_lwpolyline([T(z) for z in c], close=True, dxfattribs={"layer": calque(f.doc, "PLATINES")})
    trous = []
    for b in p.corps[0].boucles[1:]:
        z = polygone(b, 8)
        ce, r = (z.min(0) + z.max(0)) / 2, np.ptp(z[:, 0]) / 2
        trous.append((*ce, r))
        t = T(ce)
        f.m.add_circle(t, r, {"layer": calque(f.doc, "BOULONS")})
        for s in ((1, 0), (0, 1)):
            f.m.add_line((t[0] - 1.6 * r * s[0], t[1] - 1.6 * r * s[1]), (t[0] + 1.6 * r * s[0], t[1] + 1.6 * r * s[1]), {"layer": calque(f.doc, "AXES")})
    a, b = T(mi), T(ma)
    ecart = 7 * n
    if trous:
        e = f.chaine([a[0], *(T(t)[0] for t in trous), b[0]], a[1], a[1] - 7 * n), f.chaine([a[1], *(T(t)[1] for t in trous), b[1]], a[0], a[0] - 7 * n, vertical=True)
        ecart = [(14 + (3 + ETAGE * (k - v) if k > v else 0)) * n for k, v in zip(e, (0, 1), strict=True)]  # l'encombrement passe après les textes décalés
    ex, ez = ecart if trous else (ecart, ecart)
    f.chaine([a[0], b[0]], a[1], a[1] - ex)
    f.chaine([a[1], b[1]], a[0], a[0] - ez, vertical=True)
    haut = 0.0
    if len(c) > 4:  # tous les coins du contour, dans les deux sens : jusqu'à la 0.14.0, ceux d'un plat percé manquaient
        haut = 6 + ETAGE * f.chaine([T(z)[0] for z in c], b[1], b[1] + 5 * n)
        f.chaine([T(z)[1] for z in c], b[0], b[0] + 7 * n, vertical=True)
    tailles = Counter(round(2 * t[2]) for t in trous)
    f.ecrire((a[0], b[1] + (9 + haut) * n), f"{p.repere}   {q} pièce{'s' if q > 1 else ''}", 3.5, gras=True)
    f.ecrire((a[0], b[1] + (4.5 + haut) * n), f"{p.genre}, ép. {nombre(p.dimensions['t'])} mm, {p.materiau}" + "".join(f", {k} Ø{v}" for v, k in sorted(tailles.items(), reverse=True)), 2.5)


# ------------------------------------------------------------------ assemblages


def plan_assemblage(ids: list[str], d: ModeleDetail, m: ModeleStructure, o: Options, numero: str, etat: str = "") -> PlanGenere:
    """Détail d'un assemblage : vue de côté et vue de face des pièces proches du nœud, liste des cotes."""
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCP.gp import gp_Pnt

    from . import solides as so

    a = next(x for x in m.assemblages if x.id == ids[0])
    propres = [p for p in d.pieces if p.sert(a.id)]
    if not propres:
        raise DonneesInvalides(f"{a.id} n'a pas pu être représenté.")
    b = next(p for p in d.pieces if p.id == a.barre)
    pts = np.concatenate([np.concatenate([np.column_stack([np.full(len(q), v), q]) for q in p.corps[0].points() for v in (p.corps[0].debut[0], p.corps[0].fin[0])]) @ p.R + p.origine for p in ([q for q in propres if q.genre in PLATS] or propres)])
    c, r = (pts.min(0) + pts.max(0)) / 2, float(np.ptp(pts, axis=0).max()) / 2 + 180
    # vue de côté : dans le plan de l'âme de la barre
    haut = Z if abs(b.R[0][2]) < 0.95 else b.R[0] * np.sign(b.R[0][2])
    droite = np.cross(-b.R[1], haut) * -1
    droite -= (droite @ haut) * haut
    droite /= np.linalg.norm(droite)
    seconde, nom2 = np.cross(droite, haut), "Vue de face"
    if a.type in ("gousset", "eclisse"):  # dans l'axe de la barre : les pinces et les pas se lisent en vraie grandeur
        haut, droite = b.R[2], b.R[0]
        seconde, nom2 = np.cross(droite, haut), "Vue en bout"
    axes = [(droite, haut), (seconde, haut)]
    if a.type == "semelle":  # de côté, puis face à la semelle : les boulons s'y lisent en vraie grandeur
        axes, nom2 = [(b.R[0], b.R[2]), (b.R[0], b.R[1])], "Vue sur la semelle"
    if a.type in ("pied", "eclisse"):
        axes[1], nom2 = (droite, np.cross(haut, droite)), "Vue de dessus"
    barres = {p.id for p in d.pieces if p.genre in PROFILES and p.id in {a.barre, a.support, *(q.barre for q in propres)}}
    if a.type in ("continuite", "eclisse"):
        barres |= {q.barre for q in propres if q.barre}
    boite_ = BRepPrimAPI_MakeBox(gp_Pnt(*map(float, c - r)), gp_Pnt(*map(float, c + r))).Shape()
    formes = [BRepAlgoAPI_Common(so.dans_le_modele(p), boite_).Shape() for p in d.pieces if p.id in barres]
    formes += [so.dans_le_modele(p) for p in propres if p.genre not in SOUDURES]
    comp = so.compose(formes)
    vues = [so.projeter(comp, dr, ha, caches=o.caches) for dr, ha in axes]
    B = [_boite(v) for v in vues]
    fl, fh = metal.FORMATS[o.format]
    n = metal.echelle_pour(sum(b_[2] - b_[0] for b_ in B), max(b_[3] - b_[1] for b_ in B), fl - 2 * metal.MARGE - 90, fh - 2 * metal.MARGE - metal.CARTOUCHE[1] - 45)
    f = _Feuille(o, numero, f"{TYPES_ASSEMBLAGE[a.type]} : {', '.join(ids[:8])}{'…' if len(ids) > 8 else ''}", n)
    zx0, zy0, zx1, zy1 = f.zone
    x, haut_p = zx0 + 18 * n, zy1 - 16 * n
    for k, (v, b_, (dr, ha)) in enumerate(zip(vues, B, axes, strict=True)):
        ox, oy = x - b_[0], haut_p - b_[3]
        f.traits(v, ox, oy)
        f.ecrire((x, haut_p + 6 * n), ("Vue de côté", nom2)[k], 3, gras=True)
        # boulons vus en bout : entraxes ; platine : encombrement
        tr = [p for p in propres if p.genre in BOULONS and abs(p.R[0] @ np.cross(dr, ha)) > 0.95]
        if tr:
            q = np.array([(p.origine @ dr, p.origine @ ha) for p in tr])
            pl = [np.column_stack([(polygone(p.corps[0].boucles[0]) @ p.R[1:] + p.origine) @ w for w in (dr, ha)]) for p in propres if p.genre in PLATS and abs(p.R[0] @ np.cross(dr, ha)) > 0.95]
            bo = np.concatenate(pl) if pl else q
            f.chaine([ox + z for z in (bo[:, 0].min(), *q[:, 0], bo[:, 0].max())], oy + b_[1], oy + b_[1] - 8 * n)
            f.chaine([oy + z for z in (bo[:, 1].min(), *q[:, 1], bo[:, 1].max())], ox + b_[2], ox + b_[2] + 8 * n, vertical=True)
        x += b_[2] - b_[0] + 32 * n
    from ..structure.assemblages import COTES

    des = lambda p: f"{p.repere} {p.designation}"  # noqa: E731
    vus = []
    for p in propres:
        if p.genre in PLATS and p.repere not in vus:
            vus.append(p.repere)
            coins = polygone(p.corps[0].boucles[0])
            g = p.monde((p.corps[0].fin[0], *(coins[int(coins.sum(1).argmax())] - 8)))  # près d'un vrai coin, même si le contour n'est pas un rectangle
            cible = (zx0 + 18 * n - B[0][0] + float(g @ droite), haut_p - B[0][3] + float(g @ haut))
            metal.repere(f.m, cible, (cible[0] + 7 * n, cible[1] + (5 + 4 * (len(vus) - 1)) * n), des(p), n)
    lignes = [[COTES[a.type][k][0], nombre(v), COTES[a.type][k][1]] for k, v in a.cotes.items() if k in COTES[a.type] and v and not (k == "a" and any(a.id in p.aussi for p in propres))]
    if any(p.genre in BOULONS for p in propres):
        lignes += [["Boulons", f"{sum(p.genre in BOULONS for p in propres)} M{a.diametre}", a.classe]]
    moitie = math.ceil(len(lignes) / 2)
    for k, bloc in enumerate((lignes[:moitie], lignes[moitie:])):
        if bloc:
            metal.tableau(f.m, ((metal.MARGE + 4 + 92 * k) * n, (metal.MARGE + 3 + 4.2 * (moitie + 1) + 5.5) * n), [("Donnée", 56), ("Valeur", 20), ("Unité", 13)], bloc, n, h=4.2, taille=2.0, titre="Données de l'assemblage" if not k else " ")
    t = f"État du calcul : {etat or 'non vérifié'}. Pièces représentées sans jeu de montage."
    f.ecrire((zx1 - metal.largeur(t, 2.3) * n - 2 * n, zy0 - 2 * n), t, 2.3)
    return f.rendre()


def groupes_assemblages(d: ModeleDetail, m: ModeleStructure) -> list[list[str]]:
    """Assemblages identiques réunis : mêmes données, mêmes profilés, même inclinaison."""
    P = {p.id: p for p in d.pieces if p.genre in PROFILES}
    presents = {p.assemblage for p in d.pieces}
    prolonge = {p.assemblage: p.repere for p in d.pieces if p.aussi}  # deux joints identiques, mais dont l'un porte une panne et l'autre deux, n'ont pas le même détail
    g = defaultdict(list)
    for a in m.assemblages:
        if a.id not in presents:
            continue
        b, s = P[a.barre], P.get(a.support)
        ang = round(float(abs(b.R[0] @ s.R[0])), 2) if s else round(abs(float(b.R[0][2])), 2)
        g[(a.type, b.designation, s.designation if s else "", a.diametre, a.classe, a.acier, tuple(sorted(a.cotes.items())), ang, a.face, prolonge.get(a.id, ""))].append(a.id)
    return list(g.values())


# ------------------------------------------------------------------ dossier complet

CONTENU = {"ensemble": "Vues d'ensemble et élévations", "toiture": "Plan de toiture", "montage": "Plan et phases de montage", "percage": "Listes de perçage", "ancrages": "Implantation des ancrages", "fondations": "Fondations, coffrage et ferraillage", "assemblages": "Détails d'assemblage", "fabrication": "Fiches de fabrication des ensembles", "plats": "Plats"}


def dossier(d: ModeleDetail, m: ModeleStructure, o: Options, contenu=tuple(CONTENU), etats: dict[str, str] | None = None, avance=None) -> list[PlanGenere]:
    """Plans numérotés : 0xx ensemble (040 fondations, 050 toiture, 060 montage, 070 perçage), 1xx assemblages, 2xx fabrication, 9xx plats."""
    m = d.modele or m
    if not any(p.genre in PROFILES for p in d.pieces):
        raise DonneesInvalides("La maquette ne contient aucune barre représentable.")
    r: list[PlanGenere] = []
    ga, en = groupes_assemblages(d, m) if "assemblages" in contenu else [], ensembles(d) if "fabrication" in contenu else []
    total, k = 3 + len(ga) + len(en), 0

    def pas():
        nonlocal k
        k += 1
        if avance:
            avance(k, total)

    if "ensemble" in contenu:
        r += plans_ensemble(d, m, o)
    pas()
    if "ancrages" in contenu and (p := plan_ancrages(d, m, o, f"{len(r) + 1:03d}")):
        r.append(p)
    pas()
    from . import plans_chantier as pc
    from .plans_fondations import plans_fondations

    if "fondations" in contenu:
        r += plans_fondations(m, o)

    for cle, faire in (("toiture", lambda q: [pc.plan_toiture(d, m, o, q)]), ("montage", lambda q: pc.plan_montage(d, m, o, q)), ("percage", lambda q: pc.plan_percage(d, o, q))):
        if cle in contenu:
            try:
                r += faire({"toiture": "050", "montage": "060", "percage": "070"}[cle])
            except DonneesInvalides as e:  # structure qui ne s'y prête pas : les autres plans sont produits quand même
                d.anomalies.append(f"{CONTENU[cle]} : {str(e)[:1].lower() + str(e)[1:]}")
    for i, ids in enumerate(ga, 1):
        e = {(etats or {}).get(x, "non vérifié") for x in ids}
        r.append(plan_assemblage(ids, d, m, o, f"{100 + i}", ", ".join(sorted(e)).lower()))
        pas()
    for i, e in enumerate(en, 1):
        r.append(plan_ensemble_soude(e, d, o, f"{200 + i}"))
        pas()
    if "plats" in contenu:
        r += plans_plats(d, o, 901)
    pas()
    return r


def enregistrer(plans: list[PlanGenere], dossier_, prefixe: str = "") -> list:
    """Un DXF par plan et un PDF de l'ensemble."""
    from pathlib import Path

    from ..cao.trace import en_pdf

    dossier_ = Path(dossier_)
    dossier_.mkdir(parents=True, exist_ok=True)
    r = []
    for p in plans:
        f = dossier_ / f"{prefixe}{p.numero}.dxf"
        p.doc.saveas(f)
        r.append(f)
    pdf = dossier_ / f"{prefixe}plans.pdf"
    en_pdf([(p.doc, *metal.FORMATS[p.format], p.echelle, (0.0, 0.0)) for p in plans], pdf)
    return [pdf, *r]
