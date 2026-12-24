"""Lecture DXF : géométrie 2D pour l'affichage, barres candidates, textes, incohérences."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path

import ezdxf
from ezdxf import path as ezpath

from ..domaine.erreurs import DonneesInvalides
from ..domaine.unites import convertir
from .reconnaissance import designations

UNITES_DXF = {1: "inch", 2: "ft", 4: "mm", 5: "cm", 6: "m"}


@dataclass
class Trace:
    calque: str
    points: list[tuple[float, float]]
    ferme: bool = False


@dataclass
class TextePlan:
    texte: str
    x: float
    y: float
    hauteur: float
    calque: str


@dataclass
class Barre:
    """Segment candidat. `profil_lu` est une lecture du plan, à confirmer par une personne."""

    index: int
    calque: str
    a: tuple[float, float]
    b: tuple[float, float]
    longueur: float
    profil_lu: str = ""
    distance_texte: float | None = None


@dataclass
class Dessin:
    traces: list[Trace] = field(default_factory=list)
    textes: list[TextePlan] = field(default_factory=list)
    barres: list[Barre] = field(default_factory=list)
    calques: list[str] = field(default_factory=list)
    unite: str = ""  # vide : non déclarée dans le fichier
    anomalies: list[str] = field(default_factory=list)
    ignorees: dict[str, int] = field(default_factory=dict)


def _dist_segment(px, py, a, b) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = dx * dx + dy * dy
    t = 0 if n == 0 else max(0.0, min(1.0, ((px - a[0]) * dx + (py - a[1]) * dy) / n))
    return math.hypot(px - a[0] - t * dx, py - a[1] - t * dy)


def _aplatir(entites, profondeur=0):
    for e in entites:
        if e.dxftype() == "INSERT" and profondeur < 6:
            try:
                yield from _aplatir(e.virtual_entities(), profondeur + 1)
            except Exception:  # noqa: BLE001 — bloc exotique : ignoré et compté plus bas
                yield e
        else:
            yield e


def lire(chemin: Path) -> Dessin:
    try:
        doc = ezdxf.readfile(chemin)
    except (OSError, ezdxf.DXFError, UnicodeDecodeError) as e:
        try:
            from ezdxf import recover

            doc, _ = recover.readfile(chemin)
        except Exception:
            raise DonneesInvalides("Fichier DXF illisible ou endommagé.") from e
    d = Dessin(unite=UNITES_DXF.get(doc.header.get("$INSUNITS", 0), ""))
    hors_plan = 0
    for e in _aplatir(doc.modelspace()):
        t, calque = e.dxftype(), e.dxf.get("layer", "0")
        try:
            if t == "LINE":
                a, b = e.dxf.start, e.dxf.end
                hors_plan += abs(a.z - b.z) > 1e-6
                d.traces.append(Trace(calque, [(a.x, a.y), (b.x, b.y)]))
                d.barres.append(Barre(len(d.barres), calque, (a.x, a.y), (b.x, b.y), (b - a).magnitude))
            elif t in ("LWPOLYLINE", "POLYLINE", "ARC", "CIRCLE", "ELLIPSE", "SPLINE"):
                pts = [(v.x, v.y) for v in ezpath.make_path(e).flattening(0.5 if d.unite != "m" else 0.0005)]
                ferme = bool(getattr(e, "closed", False) or getattr(e, "is_closed", False)) or t == "CIRCLE"
                if len(pts) > 1:
                    d.traces.append(Trace(calque, pts, ferme))
                droite = t == "LWPOLYLINE" and not ferme and not any(p[4] for p in e.get_points())
                if droite:
                    for a, b in zip(pts, pts[1:]):
                        d.barres.append(Barre(len(d.barres), calque, a, b, math.dist(a, b)))
            elif t in ("TEXT", "MTEXT", "ATTRIB"):
                txt = e.plain_text() if t != "ATTRIB" else e.dxf.text
                p = e.dxf.insert
                h = e.dxf.get("char_height" if t == "MTEXT" else "height", 1.0)
                if txt.strip():
                    d.textes.append(TextePlan(txt.strip(), p.x, p.y, h, calque))
            else:
                d.ignorees[t] = d.ignorees.get(t, 0) + 1
        except Exception:  # noqa: BLE001
            d.ignorees[t] = d.ignorees.get(t, 0) + 1
    d.calques = sorted({t.calque for t in d.traces} | {t.calque for t in d.textes})
    _associer(d)
    _anomalies(d, hors_plan)
    return d


def _associer(d: Dessin) -> None:
    """Associe à chaque barre le profilé écrit le plus près d'elle ; au-delà de 3 hauteurs de texte, rien."""
    etiquettes = [(t, designations(t.texte)) for t in d.textes]
    etiquettes = [(t, ds[0]) for t, ds in etiquettes if len(ds) == 1]
    for t, des in etiquettes:
        proches = sorted((_dist_segment(t.x, t.y, b.a, b.b), b.index) for b in d.barres if b.longueur > 0)
        if proches and proches[0][0] <= 3 * max(t.hauteur, 1e-9):
            dist, i = proches[0]
            b = d.barres[i]
            if b.distance_texte is None or dist < b.distance_texte:
                b.profil_lu, b.distance_texte = des, dist


def _anomalies(d: Dessin, hors_plan: int) -> None:
    if not d.unite:
        d.anomalies.append("Unité du dessin non déclarée : choisissez-la avant toute extraction.")
    nulles = sum(b.longueur < 1e-9 for b in d.barres)
    if nulles:
        d.anomalies.append(f"{nulles} segment(s) de longueur nulle.")
    vus, doubles = set(), 0
    for b in d.barres:
        k = tuple(sorted([(round(b.a[0], 4), round(b.a[1], 4)), (round(b.b[0], 4), round(b.b[1], 4))]))
        doubles += k in vus
        vus.add(k)
    if doubles:
        d.anomalies.append(f"{doubles} segment(s) superposé(s) en double.")
    if hors_plan:
        d.anomalies.append(f"{hors_plan} segment(s) incliné(s) hors du plan XY : la vue 2D les raccourcit, "
                           "la longueur indiquée est la longueur réelle 3D.")
    if d.ignorees:
        d.anomalies.append("Objets non interprétés : " + ", ".join(f"{k} ({n})" for k, n in sorted(d.ignorees.items())) + ".")
    if not d.barres:
        d.anomalies.append("Aucun segment droit exploitable.")


def longueur_en(barre: Barre, unite_dessin: str, vers: str = "m") -> float:
    if not unite_dessin:
        raise DonneesInvalides("Unité du dessin non définie.")
    return convertir(barre.longueur, unite_dessin, vers)
