"""Document de dessin : entités, calques, blocs, cotes et commandes d'édition, avec annulation illimitée.

Toute modification remplace des entités par des copies modifiées : annuler, c'est remettre les anciennes à leur place.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import ezdxf
from ezdxf import bbox, units
from ezdxf.enums import TextEntityAlignment
from ezdxf.math import Matrix44, Vec2, Vec3, bulge_to_arc

from ..domaine.erreurs import DonneesInvalides
from . import geometrie as g
from .geometrie import Arc, Courbe, Seg

CALQUES = {  # nom : (couleur ACI, type de ligne, épaisseur en 1/100 mm)
    "AXES": (14, "AXES", 13), "PROFILES": (7, "CONTINUOUS", 35), "PLATINES": (34, "CONTINUOUS", 35), "BOULONS": (174, "CONTINUOUS", 18), "CACHE": (8, "CACHE", 18),
    "SOUDURES": (214, "CONTINUOUS", 25), "COTES": (96, "CONTINUOUS", 13), "TEXTES": (7, "CONTINUOUS", 18), "HACHURES": (8, "CONTINUOUS", 9), "CARTOUCHE": (7, "CONTINUOUS", 35)}
TYPES_LIGNE = {"AXES": ("Axes ____ _ ____ _", [36.0, 24.0, -5.0, 2.0, -5.0]), "CACHE": ("Cache __ __ __", [9.0, 6.0, -3.0]), "POINTILLE": ("Pointillé . . .", [3.0, 0.5, -2.5]),
               "MIXTE2": ("Deux tirets _ .. _", [40.0, 24.0, -4.0, 2.0, -4.0, 2.0, -4.0])}
STYLE_COTE, STYLE_TEXTE = "CHARPENTE", "CHARPENTE"
EPAISSEURS = (-3, 9, 13, 18, 25, 35, 50, 70, 100)
HACHURES = {"Acier 45°": ("ANSI31", 0), "Croisées": ("ANSI37", 0), "Béton": ("AR-CONC", 0), "Pleine": ("SOLID", 0)}


def nouveau(echelle: float = 10.0, calques=False) -> ezdxf.document.Drawing:
    """Dessin en mm, à l'échelle 1 dans l'espace objet. `echelle` règle la taille papier des textes, cotes et tirets."""
    doc = ezdxf.new("R2010", units=units.MM)
    doc.header["$MEASUREMENT"] = 1
    equiper(doc, echelle)
    for k in CALQUES if calques else ():
        calque(doc, k)
    return doc


def equiper(doc, echelle: float = 10.0, etranger=False) -> None:
    """Ajoute ce qui manque à un dessin, sans toucher à ce qu'il contient."""
    for n, (d, m) in TYPES_LIGNE.items():
        if n not in doc.linetypes:
            doc.linetypes.add(n, m, description=d)
    if STYLE_TEXTE not in doc.styles:
        doc.styles.add(STYLE_TEXTE, font="arial.ttf")
    if STYLE_COTE not in doc.dimstyles:
        s = doc.dimstyles.duplicate_entry("Standard", STYLE_COTE)
        s.dxf.dimtxt, s.dxf.dimasz, s.dxf.dimexe, s.dxf.dimexo, s.dxf.dimgap, s.dxf.dimtad, s.dxf.dimtih, s.dxf.dimtoh = 2.5, 2.0, 1.25, 1.0, 0.8, 1, 0, 0
        s.dxf.dimdec, s.dxf.dimzin, s.dxf.dimdsep, s.dxf.dimlfac, s.dxf.dimtsz, s.dxf.dimtix, s.dxf.dimadec = 1, 8, ord(","), 1.0, 0.0, 0, 1
        s.dxf.dimtxsty = STYLE_TEXTE
        s.dxf.dimclrd = s.dxf.dimclre = s.dxf.dimclrt = 256  # couleur du calque
        s.set_arrows(blk="ARCHTICK", blk1="ARCHTICK", blk2="ARCHTICK")
    for s in doc.dimstyles:  # ezdxf lit « arrondi 0 » comme un arrondi à l'unité ; dans le format, 0 veut dire sans arrondi
        if s.dxf.hasattr("dimrnd") and not s.dxf.dimrnd:
            s.dxf.discard("dimrnd")
    if etranger:
        doc.dimstyles.get(STYLE_COTE).dxf.dimscale = echelle
    else:
        regler_echelle(doc, echelle)


def regler_echelle(doc, echelle: float) -> None:
    if echelle <= 0:
        raise DonneesInvalides("L'échelle doit être positive.")
    doc.header["$LTSCALE"] = echelle
    doc.header["$DIMSCALE"] = echelle
    if STYLE_COTE in doc.dimstyles:
        doc.dimstyles.get(STYLE_COTE).dxf.dimscale = echelle


def calque(doc, nom: str) -> str:
    if nom not in doc.layers:
        c, t, e = CALQUES.get(nom, (7, "CONTINUOUS", 25))
        doc.layers.add(nom, color=c, linetype=t if t in doc.linetypes else "CONTINUOUS", lineweight=e)
    return nom


def ouvrir(chemin: Path):
    try:
        return ezdxf.readfile(chemin)
    except (OSError, ezdxf.DXFError, UnicodeDecodeError) as e:
        try:
            from ezdxf import recover

            return recover.readfile(chemin)[0]
        except Exception:
            raise DonneesInvalides("Fichier DXF illisible ou endommagé.") from e


# ------------------------------------------------------------------ lecture géométrique


def courbe(e) -> Courbe | None:
    """Segments et arcs d'une entité découpable. None : ellipse, spline, texte, bloc…"""
    t = e.dxftype()
    if t == "LINE":
        a, b = e.dxf.start, e.dxf.end
        return Courbe([Seg((a.x, a.y), (b.x, b.y))])
    if t == "CIRCLE":
        c = e.ocs().to_wcs(e.dxf.center)
        return Courbe([Arc((c.x, c.y), e.dxf.radius, 0.0, g.TAU)], True)
    if t == "ARC":
        if e.dxf.extrusion.z < 0:
            c = e.ocs().to_wcs(e.dxf.center)
            a0 = math.radians(180 - e.dxf.end_angle)
            return Courbe([Arc((c.x, c.y), e.dxf.radius, a0, (math.radians(180 - e.dxf.start_angle) - a0) % g.TAU or g.TAU)])
        a0 = math.radians(e.dxf.start_angle)
        return Courbe([Arc((e.dxf.center.x, e.dxf.center.y), e.dxf.radius, a0, (math.radians(e.dxf.end_angle) - a0) % g.TAU or g.TAU)])
    if t == "LWPOLYLINE" and e.dxf.extrusion.z > 0:
        p = [(q[0], q[1], q[4]) for q in e.get_points()]
        r = []
        for q, s in zip(p, p[1:] + (p[:1] if e.closed else []), strict=False):
            if math.dist(q[:2], s[:2]) < g.EPS:
                continue
            r.append(_arc_courbure(q[:2], s[:2], q[2]) if abs(q[2]) > 1e-9 else Seg(q[:2], s[:2]))
        return Courbe(r, bool(e.closed)) if r else None
    return None


def _arc_courbure(a, b, k) -> Arc:
    c, a0, a1, r = bulge_to_arc(a, b, k)
    da = 4 * math.atan(k)
    return Arc((c.x, c.y), r, math.atan2(a[1] - c.y, a[0] - c.x), da)


def elements(e, profondeur=0) -> list:
    """Tous les segments et arcs d'une entité, blocs et cotes compris : sert aux accrochages et aux intersections."""
    c = courbe(e)
    if c:
        return c.elements
    t = e.dxftype()
    if t in ("INSERT", "DIMENSION", "LEADER", "MULTILEADER", "POLYLINE", "LWPOLYLINE") and profondeur < 5 and hasattr(e, "virtual_entities"):
        try:
            return [x for v in e.virtual_entities() for x in elements(v, profondeur + 1)]
        except Exception:  # noqa: BLE001 — entité exotique : sans accrochage
            return []
    if t in ("ELLIPSE", "SPLINE"):
        try:
            p = [(v.x, v.y) for v in e.flattening(max(1e-3, 0.001 * (e.dxf.major_axis.magnitude if t == "ELLIPSE" else 100)))]
            return [Seg(a, b) for a, b in zip(p, p[1:], strict=False)]
        except Exception:  # noqa: BLE001
            return []
    if t in ("SOLID", "TRACE"):
        p = [(e.dxf.get(k).x, e.dxf.get(k).y) for k in ("vtx0", "vtx1", "vtx3", "vtx2")]
        return [Seg(a, b) for a, b in zip(p, p[1:] + p[:1], strict=True) if a != b]
    return []


def boite(e) -> tuple[float, float, float, float] | None:
    c = courbe(e)
    if c:
        p = []
        for x in c.elements:
            p += [x.point(0), x.point(1)]
            if isinstance(x, Arc):
                p += [(x.c[0] + x.r * u, x.c[1] + x.r * v) for u, v in ((1, 0), (0, 1), (-1, 0), (0, -1)) if x.param((x.c[0] + u, x.c[1] + v)) <= 1]
        return min(q[0] for q in p), min(q[1] for q in p), max(q[0] for q in p), max(q[1] for q in p)
    try:
        b = bbox.extents([e], fast=True)
    except Exception:  # noqa: BLE001
        return None
    return (b.extmin.x, b.extmin.y, b.extmax.x, b.extmax.y) if b.has_data else None


# ------------------------------------------------------------------ document


@dataclass
class Operation:
    nom: str
    retires: list
    ajoutes: list
    defaire: Callable | None = None  # pour les calques, blocs et réglages
    refaire: Callable | None = None


class Dessin:
    def __init__(self, doc=None, chemin: Path | None = None):
        self.doc = doc or nouveau()
        self.chemin = chemin
        self.avant: list[Operation] = []
        self.apres: list[Operation] = []
        self.calque = "PROFILES" if "PROFILES" in self.doc.layers else "0" if doc else calque(self.doc, "PROFILES")
        self.couleur, self.type_ligne, self.epaisseur = 256, "BYLAYER", -1
        self.change: list[Callable] = []  # appelés avec (retirés, ajoutés) après chaque opération ; (None, None) : tout a pu changer
        self.modifie = False

    @classmethod
    def ouvrir(cls, chemin: Path) -> Dessin:
        doc = ouvrir(chemin)
        doc.filename = str(chemin)
        ech = float(doc.header.get("$DIMSCALE", 1.0) or 1.0)
        equiper(doc, ech if ech > 0 else 1.0, etranger=True)
        return cls(doc, Path(chemin))

    def enregistrer(self, chemin: Path | None = None) -> None:
        self.chemin = Path(chemin or self.chemin)
        provisoire = self.chemin.with_suffix(".tmp")
        self.doc.saveas(provisoire, fmt="asc")
        provisoire.replace(self.chemin)
        self.modifie = False

    def exporter(self, cible: Path) -> None:
        """Copie ailleurs, avec ses images de fond. Le dessin ouvert reste rattaché à son propre fichier."""
        import shutil

        cible, origine = Path(cible), self.doc.filename
        try:
            self.doc.saveas(cible)
        finally:
            self.doc.filename = origine
        for n in {e.image_def.dxf.filename for e in self.msp.query("IMAGE") if e.image_def}:
            f = self.chemin.parent / n if self.chemin and n == Path(n).name else None
            if f and f.is_file() and f.parent != cible.parent:
                shutil.copyfile(f, cible.parent / n)

    @property
    def msp(self):
        return self.doc.modelspace()

    @property
    def echelle(self) -> float:
        return float(self.doc.header.get("$DIMSCALE", 1.0)) or 1.0

    def entites(self) -> list:
        return list(self.msp)

    def visibles(self) -> list:
        c = {k.dxf.name.lower(): k for k in self.doc.layers}
        r = []
        for e in self.msp:
            k = c.get(e.dxf.layer.lower())
            if k is None or not (k.is_off() or k.is_frozen()):
                r.append(e)
        return r

    def modifiable(self, e) -> bool:
        k = self.doc.layers.get(e.dxf.layer) if e.dxf.layer in self.doc.layers else None
        return k is None or not (k.is_locked() or k.is_off() or k.is_frozen())

    # -- historique

    def _poser(self, retires, ajoutes):
        for e in retires:
            self.msp.unlink_entity(e)
        for e in ajoutes:
            self.msp.add_entity(e)

    def _noter(self, nom, retires, ajoutes, defaire=None, refaire=None):
        """Les entités ajoutées sont déjà dans l'espace objet, les retirées y sont encore."""
        for e in retires:
            self.msp.unlink_entity(e)
        self.avant.append(Operation(nom, list(retires), list(ajoutes), defaire, refaire))
        self.apres.clear()
        self.modifie = True
        self._prevenir(retires, ajoutes, defaire is not None)

    def _prevenir(self, r, a, tout=False):
        for f in self.change:
            f(None, None) if tout else f(r, a)

    def annuler(self) -> str | None:
        if not self.avant:
            return None
        o = self.avant.pop()
        if o.defaire:
            o.defaire()
        self._poser(o.ajoutes, o.retires)
        self.apres.append(o)
        self.modifie = True
        self._prevenir(o.ajoutes, o.retires, o.defaire is not None)
        return o.nom

    def retablir(self) -> str | None:
        if not self.apres:
            return None
        o = self.apres.pop()
        if o.refaire:
            o.refaire()
        self._poser(o.retires, o.ajoutes)
        self.avant.append(o)
        self.modifie = True
        self._prevenir(o.retires, o.ajoutes, o.refaire is not None)
        return o.nom

    # -- création

    def attributs(self, **k) -> dict:
        r = {"layer": self.calque}
        if self.couleur != 256:
            r["color"] = self.couleur
        if self.type_ligne != "BYLAYER":
            r["linetype"] = self.type_ligne
        if self.epaisseur != -1:
            r["lineweight"] = self.epaisseur
        return r | k

    def _creer(self, nom, *entites):
        self._noter(nom, [], entites)
        return entites[0] if len(entites) == 1 else list(entites)

    def ligne(self, a, b, **k):
        if math.dist(a, b) < g.EPS:
            raise DonneesInvalides("Les deux points sont confondus.")
        return self._creer("Ligne", self.msp.add_line(a, b, self.attributs(**k)))

    def polyligne(self, points, fermee=False, **k):
        """points : (x, y) ou (x, y, courbure)."""
        p = [q for i, q in enumerate(points) if i == 0 or math.dist(q[:2], points[i - 1][:2]) > g.EPS]
        if len(p) < 2:
            raise DonneesInvalides("Une polyligne demande au moins deux points différents.")
        return self._creer("Polyligne", self.msp.add_lwpolyline([(q[0], q[1], q[2] if len(q) > 2 else 0.0) for q in p], format="xyb", close=fermee, dxfattribs=self.attributs(**k)))

    def rectangle(self, a, b, **k):
        if min(abs(a[0] - b[0]), abs(a[1] - b[1])) < g.EPS:
            raise DonneesInvalides("Le rectangle n'a pas de surface.")
        return self.polyligne([a, (b[0], a[1]), b, (a[0], b[1])], True, **k)

    def polygone(self, centre, sommet, cotes: int, **k):
        if not 3 <= cotes <= 1000:
            raise DonneesInvalides("Un polygone a de 3 à 1000 côtés.")
        r, a = math.dist(centre, sommet), math.atan2(sommet[1] - centre[1], sommet[0] - centre[0])
        if r < g.EPS:
            raise DonneesInvalides("Le rayon est nul.")
        return self.polyligne([(centre[0] + r * math.cos(a + g.TAU * i / cotes), centre[1] + r * math.sin(a + g.TAU * i / cotes)) for i in range(cotes)], True, **k)

    def cercle(self, centre, rayon, **k):
        if rayon < g.EPS:
            raise DonneesInvalides("Le rayon est nul.")
        return self._creer("Cercle", self.msp.add_circle(centre, rayon, self.attributs(**k)))

    def arc(self, a, m, b, **k):
        x = g.arc_par_trois_points(a, m, b)
        if x is None:
            raise DonneesInvalides("Les trois points sont alignés.")
        return self._creer("Arc", self._entite(Courbe([x]), self.attributs(**k)))

    def ellipse(self, centre, bout, rapport, **k):
        v = Vec3(bout) - Vec3(centre)
        if v.magnitude < g.EPS or not 0 < rapport <= 1:
            raise DonneesInvalides("Le petit axe doit être plus court que le grand, et non nul.")
        return self._creer("Ellipse", self.msp.add_ellipse(centre, v, rapport, dxfattribs=self.attributs(**k)))

    def point(self, p, **k):
        return self._creer("Point", self.msp.add_point(p, self.attributs(**k)))

    def texte(self, p, texte: str, hauteur: float | None = None, angle: float = 0.0, ancrage: str = "BOTTOM_LEFT", **k):
        """hauteur en mm du papier."""
        if not texte.strip():
            raise DonneesInvalides("Le texte est vide.")
        h = (hauteur or 2.5) * self.echelle
        if "\n" in texte:
            e = self.msp.add_mtext(texte, self.attributs(style=STYLE_TEXTE, char_height=h, rotation=angle, **k))
            e.set_location(p, attachment_point={"BOTTOM_LEFT": 7, "MIDDLE_CENTER": 5}.get(ancrage, 7))
        else:
            e = self.msp.add_text(texte, height=h, rotation=angle, dxfattribs=self.attributs(style=STYLE_TEXTE, **k))
            e.set_placement(p, align=TextEntityAlignment[ancrage])
        return self._creer("Texte", e)

    def cote(self, genre: str, *p, texte: str = "<>", **k):
        """horizontale, verticale, alignee : (a, b, position) ; rayon, diametre : (centre, point du cercle) ; angulaire : (sommet, a, b, position)."""
        a = self.attributs(**{"layer": calque(self.doc, "COTES"), **k})
        o = {"dimstyle": STYLE_COTE, "text": texte, "dxfattribs": a}
        m = self.msp
        if genre in ("horizontale", "verticale", "alignee"):
            x, y, pos = p
            if genre == "alignee":
                v = Vec2(y) - Vec2(x)
                if v.magnitude < g.EPS:
                    raise DonneesInvalides("Les deux points à coter sont confondus.")
                d = m.add_aligned_dim(p1=x, p2=y, distance=(Vec2(pos) - Vec2(x)).dot(v.normalize().orthogonal()), **o)
            else:
                if abs(x[0] - y[0] if genre == "horizontale" else x[1] - y[1]) < g.EPS:
                    raise DonneesInvalides("La cote serait nulle dans cette direction.")
                d = m.add_linear_dim(base=pos, p1=x, p2=y, angle=0 if genre == "horizontale" else 90, **o)
        elif genre in ("rayon", "diametre"):
            c, q = p
            r = math.dist(c, q)
            ang = math.degrees(math.atan2(q[1] - c[1], q[0] - c[0]))
            fl = {"override": {"dimtsz": 0.0, "dimblk": "", "dimblk1": "", "dimblk2": "", "dimasz": 2.5}}
            d = (m.add_radius_dim if genre == "rayon" else m.add_diameter_dim)(center=c, radius=r, angle=ang, **o, **fl)
        elif genre == "angulaire":
            s, x, y, pos = p
            d = m.add_angular_dim_3p(base=pos, center=s, p1=x, p2=y, override={"dimtsz": 0.0, "dimblk": "", "dimblk1": "", "dimblk2": "", "dimasz": 2.5}, **o)
        else:
            raise DonneesInvalides(f"Cote inconnue : {genre}.")
        d.render()
        return self._creer("Cote", d.dimension)

    def hachure(self, entites, motif: str = "ANSI31", pas: float = 1.0, angle: float = 0.0, **k):
        """Contours fermés choisis : polylignes, cercles, ou lignes et arcs qui se referment."""
        boucles = _boucles([c for e in entites if (c := courbe(e))])
        if not boucles:
            raise DonneesInvalides("Choisissez un contour fermé : cercle, polyligne fermée, ou lignes et arcs qui se rejoignent.")
        h = self.msp.add_hatch(color=256, dxfattribs=self.attributs(**{"layer": calque(self.doc, "HACHURES"), **k}))
        if motif != "SOLID":
            h.set_pattern_fill(motif, scale=pas * self.echelle, angle=angle)
        for b in boucles:
            h.paths.add_polyline_path(_sommets(b), is_closed=True)
        return self._creer("Hachures", h)

    def _entite(self, c: Courbe, attributs: dict):
        """Entité DXF la plus simple qui décrit la courbe. Elle est ajoutée à l'espace objet."""
        if len(c.elements) == 1:
            x = c.elements[0]
            if isinstance(x, Seg):
                return self.msp.add_line(x.a, x.b, attributs)
            if abs(abs(x.da) - g.TAU) < 1e-9:
                return self.msp.add_circle(x.c, x.r, attributs)
            a0, a1 = (x.a0, x.a0 + x.da) if x.da > 0 else (x.a0 + x.da, x.a0)
            return self.msp.add_arc(x.c, x.r, math.degrees(a0) % 360, math.degrees(a1) % 360, dxfattribs=attributs)
        return self.msp.add_lwpolyline(_sommets(c), format="xyb", close=c.fermee, dxfattribs=attributs)

    @staticmethod
    def _style(e) -> dict:
        return {k: e.dxf.get(k) for k in ("layer", "color", "linetype", "lineweight", "ltscale", "true_color") if e.dxf.hasattr(k)}

    # -- édition

    def _verifier(self, entites):
        entites = list(entites)
        if not entites:
            raise DonneesInvalides("Choisissez d'abord des objets.")
        if any(not self.modifiable(e) for e in entites):
            raise DonneesInvalides("Un des objets est sur un calque verrouillé.")
        return entites

    def supprimer(self, entites):
        self._noter("Effacer", self._verifier(entites), [])

    def _copie(self, e):
        c = e.copy()
        self.msp.add_entity(c)
        return c

    def transformer(self, entites, m: Matrix44, nom="Transformer", copier=False) -> list:
        entites = self._verifier(entites) if not copier else list(entites)
        r = []
        for e in entites:
            c = self._copie(e)
            try:
                c.transform(m)
                if c.dxftype() == "DIMENSION":
                    c.render()
            except Exception as x:  # noqa: BLE001
                for z in [*r, c]:
                    self.msp.unlink_entity(z)
                raise DonneesInvalides(f"Cet objet ne peut pas être transformé : {e.dxftype()}.") from x
            r.append(c)
        self._noter(nom, [] if copier else entites, r)
        return r

    def deplacer(self, entites, a, b, copier=False):
        return self.transformer(entites, Matrix44.translate(b[0] - a[0], b[1] - a[1], 0), "Copier" if copier else "Déplacer", copier)

    def reseau(self, entites, nx: int, ny: int, dx: float, dy: float):
        if nx * ny < 2 or nx * ny > 10000:
            raise DonneesInvalides("Un réseau compte de 2 à 10 000 copies.")
        r = []
        for i in range(nx):
            for j in range(ny):
                if i or j:
                    for e in entites:
                        c = self._copie(e)
                        c.transform(Matrix44.translate(i * dx, j * dy, 0))
                        r.append(c)
        self._noter("Réseau", [], r)
        return r

    def reseau_polaire(self, entites, centre, n: int, total: float = 360.0):
        if not 2 <= n <= 1000:
            raise DonneesInvalides("Un réseau polaire compte de 2 à 1000 positions.")
        pas = total / n if abs(abs(total) - 360) < 1e-9 else total / (n - 1)
        r = []
        for i in range(1, n):
            m = _autour(centre, Matrix44.z_rotate(math.radians(pas * i)))
            for e in entites:
                c = self._copie(e)
                c.transform(m)
                r.append(c)
        self._noter("Réseau polaire", [], r)
        return r

    def tourner(self, entites, centre, degres, copier=False):
        return self.transformer(entites, _autour(centre, Matrix44.z_rotate(math.radians(degres))), "Rotation", copier)

    def mettre_echelle(self, entites, centre, k, copier=False):
        if k <= 0:
            raise DonneesInvalides("Le facteur d'échelle doit être positif.")
        return self.transformer(entites, _autour(centre, Matrix44.scale(k, k, k)), "Échelle", copier)

    def symetrie(self, entites, a, b, copier=True):
        if math.dist(a, b) < g.EPS:
            raise DonneesInvalides("L'axe de symétrie a deux points confondus.")
        t = math.atan2(b[1] - a[1], b[0] - a[0])
        m = Matrix44.translate(-a[0], -a[1], 0) @ Matrix44.z_rotate(-t) @ Matrix44.scale(1, -1, 1) @ Matrix44.z_rotate(t) @ Matrix44.translate(a[0], a[1], 0)
        textes = [e for e in entites if e.dxftype() in ("TEXT", "MTEXT")]
        r = self.transformer(entites, m, "Symétrie", copier)
        if textes:  # un texte reste lisible : on le remet à l'endroit autour de son point
            for e, c in zip(entites, r, strict=True):
                if e.dxftype() in ("TEXT", "MTEXT"):
                    b_ = boite(c)
                    p = Vec3((b_[0] + b_[2]) / 2, (b_[1] + b_[3]) / 2) if b_ else Vec3(c.dxf.insert)
                    c.transform(Matrix44.translate(-p.x, -p.y, 0) @ Matrix44.z_rotate(-t) @ Matrix44.scale(1, -1, 1) @ Matrix44.z_rotate(t) @ Matrix44.translate(p.x, p.y, 0))
        return r

    def decaler(self, e, distance: float, cote):
        """Copie parallèle, du côté du point `cote`."""
        c = courbe(e)
        if c is None:
            raise DonneesInvalides("Seuls les lignes, arcs, cercles et polylignes se décalent.")
        s, q, _ = c.proche(cote)
        k = min(int(s), c.n - 1)
        u = c.elements[k].direction(s - k)
        signe = 1 if u[0] * (cote[1] - q[1]) - u[1] * (cote[0] - q[0]) > 0 else -1
        r = c.decalee(abs(distance) * signe)
        if r is None or not r.elements:
            raise DonneesInvalides("Le décalage est trop grand de ce côté.")
        return self._creer("Décaler", self._entite(r, self._style(e)))

    def _coupants(self, e, limites=None) -> list:
        b = boite(e)
        r = []
        for x in limites if limites is not None else self.visibles():
            if x is e or x.dxftype() in ("HATCH", "TEXT", "MTEXT", "DIMENSION"):
                continue
            c = boite(x)
            if limites is None and c and b and (c[0] > b[2] + 1e-6 or c[2] < b[0] - 1e-6 or c[1] > b[3] + 1e-6 or c[3] < b[1] - 1e-6):
                continue
            r += elements(x)
        return r

    def ajuster(self, e, p, limites=None):
        """Retire la partie cliquée, entre les deux objets qui la limitent."""
        self._verifier([e])
        c = courbe(e)
        if c is None:
            raise DonneesInvalides("Seuls les lignes, arcs, cercles et polylignes se coupent.")
        s = c.proche(p)[0]
        x = c.croisements(self._coupants(e, limites))
        x = [v for v in x if c.fermee or 1e-9 < v < c.n - 1e-9]
        if not x or (c.fermee and len(x) < 2):
            raise DonneesInvalides("Aucun autre objet ne coupe celui-ci à cet endroit.")
        avant = max((v for v in x if v < s), default=None)
        apres = min((v for v in x if v > s), default=None)
        if c.fermee:
            restes = [c.morceau(apres if apres is not None else x[0], avant if avant is not None else x[-1])]
        else:
            restes = [c.morceau(a, b) for a, b in ((0, avant), (apres, c.n)) if a is not None and b is not None]
        neufs = [self._entite(r, self._style(e)) for r in restes if r.elements]
        self._noter("Ajuster", [e], neufs)
        return neufs

    def prolonger(self, e, p, limites=None):
        """Allonge le bout le plus proche du point cliqué jusqu'au premier objet rencontré."""
        self._verifier([e])
        c = courbe(e)
        if c is None or c.fermee:
            raise DonneesInvalides("Seuls les lignes, arcs et polylignes ouvertes se prolongent.")
        fin = c.proche(p)[0] > c.n / 2 if c.n > 1 else c.proche(p)[0] > 0.5
        x = c.elements[-1] if fin else c.elements[0].inverse()
        autres = [z for y in (limites if limites is not None else self.visibles()) if y is not e and y.dxftype() not in ("HATCH", "TEXT", "MTEXT", "DIMENSION") for z in elements(y)]
        mieux = None
        for z in autres:
            for q in g.intersections(x, z, infini=True):
                if not g._sur(z, q):
                    continue
                t = x.param(q)
                if t > 1 + 1e-9 and (mieux is None or t < mieux):
                    mieux = t
        if mieux is None:
            raise DonneesInvalides("Aucun objet dans le prolongement.")
        n = x.morceau(0, mieux)
        es = [*c.elements[:-1], n] if fin else [n.inverse(), *c.elements[1:]]
        neuf = self._entite(Courbe(es), self._style(e))
        self._noter("Prolonger", [e], [neuf])
        return neuf

    def couper(self, e, a, b=None):
        """Coupe en un point, ou retire la partie entre deux points."""
        self._verifier([e])
        c = courbe(e)
        if c is None:
            raise DonneesInvalides("Seuls les lignes, arcs, cercles et polylignes se coupent.")
        s0 = c.proche(a)[0]
        s1 = c.proche(b)[0] if b else s0
        if c.fermee:
            if abs(s0 - s1) < 1e-9:
                raise DonneesInvalides("Un contour fermé se coupe entre deux points.")
            restes = [c.morceau(s1, s0)]
        else:
            s0, s1 = sorted((s0, s1))
            restes = [c.morceau(0, s0), c.morceau(s1, c.n)]
        neufs = [self._entite(r, self._style(e)) for r in restes if r.elements]
        self._noter("Couper", [e], neufs)
        return neufs

    def raccorder(self, e, f, rayon, pe, pf):
        self._verifier([e, f])
        ce, cf = courbe(e), courbe(f)
        if e is f and ce and ce.n > 1:
            return self._raccord_sommet(e, ce, rayon, pe, pf)
        if not ce or not cf or ce.n != 1 or cf.n != 1 or not isinstance(ce.elements[0], Seg) or not isinstance(cf.elements[0], Seg):
            raise DonneesInvalides("Le raccord s'applique à deux lignes, ou à deux côtés voisins d'une même polyligne.")
        r = g.raccord(ce.elements[0], cf.elements[0], rayon, pe, pf)
        if r is None:
            raise DonneesInvalides("Raccord impossible : lignes parallèles ou rayon trop grand.")
        neufs = [self._entite(Courbe([r[0]]), self._style(e)), self._entite(Courbe([r[1]]), self._style(f))]
        if r[2]:
            neufs.append(self._entite(Courbe([r[2]]), self._style(e)))
        self._noter("Raccord", [e, f], neufs)
        return neufs

    def _raccord_sommet(self, e, c, rayon, pe, pf):
        i, j = sorted(min(int(c.proche(p)[0]), c.n - 1) for p in (pe, pf))
        if c.fermee and i == 0 and j == c.n - 1 and c.n > 2:
            i, j = j, 0
        if (i + 1) % c.n != j or not all(isinstance(c.elements[k], Seg) for k in (i, j)):
            raise DonneesInvalides("Cliquez deux côtés droits voisins.")
        r = g.raccord(c.elements[i], c.elements[j], rayon, c.elements[i].a, c.elements[j].b)
        if r is None or r[2] is None:
            raise DonneesInvalides("Rayon nul ou trop grand pour ces deux côtés.")
        es = list(c.elements)
        es[i], es[j] = r[0], r[1]
        es.insert(i + 1, r[2])
        neuf = self._entite(Courbe(es, c.fermee), self._style(e))
        self._noter("Raccord", [e], [neuf])
        return [neuf]

    def chanfreiner(self, e, f, d1, d2, pe, pf):
        self._verifier([e, f])
        ce, cf = courbe(e), courbe(f)
        if e is f or not ce or not cf or ce.n != 1 or cf.n != 1 or not isinstance(ce.elements[0], Seg) or not isinstance(cf.elements[0], Seg):
            raise DonneesInvalides("Le chanfrein s'applique à deux lignes.")
        r = g.raccord(ce.elements[0], cf.elements[0], 0, pe, pf)
        if r is None or d1 >= r[0].longueur or d2 >= r[1].longueur or min(d1, d2) <= 0:
            raise DonneesInvalides("Chanfrein impossible : lignes parallèles ou distances trop grandes.")
        a, b = r[0].morceau(0, 1 - d1 / r[0].longueur), r[1].morceau(d2 / r[1].longueur, 1)
        neufs = [self._entite(Courbe([x]), self._style(y)) for x, y in ((a, e), (b, f), (Seg(a.b, b.a), e))]
        self._noter("Chanfrein", [e, f], neufs)
        return neufs

    def joindre(self, entites):
        """Lignes, arcs et polylignes bout à bout → une polyligne."""
        entites = self._verifier(entites)
        cs = [(e, courbe(e)) for e in entites]
        if any(c is None or c.fermee for _, c in cs) or len(cs) < 2:
            raise DonneesInvalides("Choisissez au moins deux lignes, arcs ou polylignes ouvertes.")
        b = _chainer([c for _, c in cs])
        if len(b) != 1:
            raise DonneesInvalides("Ces objets ne se touchent pas tous bout à bout.")
        neuf = self._entite(b[0], self._style(entites[0]))
        self._noter("Joindre", entites, [neuf])
        return neuf

    def exploser(self, entites):
        entites = self._verifier(entites)
        anciens, neufs = [], []
        for e in entites:
            c = courbe(e)
            if c and c.n > 1:
                r = [self._entite(Courbe([x]), self._style(e)) for x in c.elements]
            elif e.dxftype() in ("INSERT", "DIMENSION"):
                r = []
                for v in e.virtual_entities():
                    if v.dxftype() != "POINT" or e.dxftype() == "INSERT":
                        self.msp.add_entity(v)
                        r.append(v)
            else:
                continue
            anciens.append(e)
            neufs += r
        if not anciens:
            raise DonneesInvalides("Rien à décomposer : choisissez des polylignes, des blocs ou des cotes.")
        self._noter("Décomposer", anciens, neufs)
        return neufs

    def etirer(self, entites, fenetre, a, b):
        """Déplace les sommets compris dans la fenêtre (x0, y0, x1, y1) ; le reste ne bouge pas."""
        entites = self._verifier(entites)
        x0, x1, y0, y1 = *sorted((fenetre[0], fenetre[2])), *sorted((fenetre[1], fenetre[3]))
        dans = lambda p: x0 <= p[0] <= x1 and y0 <= p[1] <= y1  # noqa: E731
        d = (b[0] - a[0], b[1] - a[1])
        anciens, neufs = [], []
        for e in entites:
            c, touche = self._copie(e), False
            pts = self.poignees(c)
            etendues = [i for i, p in enumerate(pts) if p[1] in ("sommet", "position", "centre")]
            if etendues and all(dans(pts[i][0]) for i in etendues):
                c.transform(Matrix44.translate(*d, 0))
                touche = True
            else:
                for i in etendues:
                    if dans(pts[i][0]) and pts[i][1] == "sommet":
                        self._bouger(c, i, (pts[i][0][0] + d[0], pts[i][0][1] + d[1]))
                        touche = True
            if touche:
                if c.dxftype() == "DIMENSION":
                    c.render()
                anciens.append(e)
                neufs.append(c)
            else:
                self.msp.unlink_entity(c)
        if not anciens:
            raise DonneesInvalides("Aucun sommet dans la fenêtre.")
        self._noter("Étirer", anciens, neufs)
        return neufs

    # -- poignées

    COTE = ("defpoint2", "defpoint3", "defpoint", "defpoint4")

    def poignees(self, e) -> list[tuple[tuple[float, float], str]]:
        """Points de saisie : (position, rôle)."""
        t, xy = e.dxftype(), lambda v: (v.x, v.y)
        if t == "LINE":
            a, b = xy(e.dxf.start), xy(e.dxf.end)
            return [(a, "sommet"), (b, "sommet"), (((a[0] + b[0]) / 2, (a[1] + b[1]) / 2), "milieu")]
        if t == "LWPOLYLINE":
            return [((q[0], q[1]), "sommet") for q in e.get_points()]
        if t == "CIRCLE":
            c, r = xy(e.dxf.center), e.dxf.radius
            return [(c, "centre"), *(((c[0] + r * u, c[1] + r * v), "rayon") for u, v in ((1, 0), (0, 1), (-1, 0), (0, -1)))]
        if t == "ARC":
            x = courbe(e).elements[0]
            return [(x.point(0), "sommet"), (x.point(1), "sommet"), (x.point(0.5), "arc"), (x.c, "centre")]
        if t == "DIMENSION":
            g_ = e.dimtype
            noms = {0: ("defpoint2", "defpoint3"), 1: ("defpoint2", "defpoint3")}.get(g_, ())
            return [(xy(e.dxf.get(n)), "sommet") for n in noms] + ([(xy(e.dxf.defpoint), "ligne")] if noms else [(xy(e.dxf.defpoint), "position")])
        if t in ("TEXT", "MTEXT", "INSERT", "POINT"):
            p = e.dxf.get("align_point") if t == "TEXT" and (e.dxf.halign or e.dxf.valign) and e.dxf.hasattr("align_point") else e.dxf.location if t == "POINT" else e.dxf.insert
            return [(xy(p), "position")]
        if t == "ELLIPSE":
            return [(xy(e.dxf.center), "centre")]
        b = boite(e)
        return [(((b[0] + b[2]) / 2, (b[1] + b[3]) / 2), "position")] if b else []

    def _bouger(self, e, i, p):
        """Déplace la poignée i d'une copie, sans l'enregistrer dans l'historique."""
        t = e.dxftype()
        q, role = self.poignees(e)[i]
        if role in ("position", "centre", "milieu"):
            e.transform(Matrix44.translate(p[0] - q[0], p[1] - q[1], 0))
        elif t == "LINE":
            setattr(e.dxf, "start" if i == 0 else "end", Vec3(p))
        elif t == "LWPOLYLINE":
            with e.points("xyseb") as pts:
                pts[i] = (p[0], p[1], *pts[i][2:])
        elif t == "CIRCLE":
            e.dxf.radius = max(math.dist(self.poignees(e)[0][0], p), 1e-6)
        elif t == "ARC":
            x = courbe(e).elements[0]
            pts = {0: (p, x.point(0.5), x.point(1)), 1: (x.point(0), x.point(0.5), p), 2: (x.point(0), p, x.point(1))}[i]
            n = g.arc_par_trois_points(*pts)
            if n is None:
                raise DonneesInvalides("Les trois points de l'arc sont alignés.")
            a0, a1 = (n.a0, n.a0 + n.da) if n.da > 0 else (n.a0 + n.da, n.a0)
            e.dxf.extrusion = Vec3(0, 0, 1)
            e.dxf.center, e.dxf.radius, e.dxf.start_angle, e.dxf.end_angle = Vec3(n.c), n.r, math.degrees(a0) % 360, math.degrees(a1) % 360
        elif t == "DIMENSION":
            e.dxf.set({0: "defpoint2", 1: "defpoint3", 2: "defpoint"}[i], Vec3(p))

    def bouger_poignee(self, e, i, p):
        self._verifier([e])
        c = self._copie(e)
        try:
            self._bouger(c, i, p)
            if c.dxftype() == "DIMENSION":
                c.render()
        except Exception:
            self.msp.unlink_entity(c)
            raise
        self._noter("Modifier", [e], [c])
        return c

    # -- propriétés

    def proprietes(self, entites, **k):
        """layer, color, linetype, lineweight, ltscale, text, height…"""
        entites = self._verifier(entites)
        neufs = []
        for e in entites:
            c = self._copie(e)
            for n, v in k.items():
                if n == "text" and e.dxftype() == "MTEXT":
                    c.text = v
                elif n == "height" and e.dxftype() == "MTEXT":
                    c.dxf.char_height = v
                elif c.dxf.is_supported(n):
                    c.dxf.set(n, v)
            if c.dxftype() == "DIMENSION":
                c.render()
            neufs.append(c)
        self._noter("Propriétés", entites, neufs)
        return neufs

    # -- calques et blocs

    def _etat_calque(self, c):
        return {"flags": 0} | {k: c.dxf.get(k) for k in ("color", "linetype", "lineweight", "flags", "plot", "true_color") if c.dxf.hasattr(k)}

    def modifier_calque(self, nom: str, *, couleur=None, type_ligne=None, epaisseur=None, visible=None, verrouille=None):
        c = self.doc.layers.get(nom)
        avant = self._etat_calque(c)
        if couleur is not None:
            c.color = couleur if c.color > 0 else -abs(couleur)
        if type_ligne is not None:
            c.dxf.linetype = type_ligne
        if epaisseur is not None:
            c.dxf.lineweight = epaisseur
        if visible is not None:
            c.on() if visible else c.off()
            if visible:
                c.thaw()
        if verrouille is not None:
            c.lock() if verrouille else c.unlock()
        apres = self._etat_calque(c)
        self._noter("Calque", [], [], lambda: c.dxf.update(avant), lambda: c.dxf.update(apres))

    def ajouter_calque(self, nom: str, couleur=7, type_ligne="CONTINUOUS", epaisseur=25):
        nom = nom.strip()
        if not nom or any(x in nom for x in '<>/\\":;?*|=`'):
            raise DonneesInvalides("Nom de calque vide ou interdit.")
        if nom in self.doc.layers:
            raise DonneesInvalides(f"Le calque « {nom} » existe déjà.")
        a = dict(color=couleur, linetype=type_ligne, lineweight=epaisseur)
        self.doc.layers.add(nom, **a)
        self._noter("Nouveau calque", [], [], lambda: self.doc.layers.remove(nom), lambda: self.doc.layers.add(nom, **a))

    def supprimer_calque(self, nom: str):
        if nom in ("0", self.calque) or any(e.dxf.layer == nom for e in self.msp) or any(e.dxf.layer == nom for b in self.doc.blocks for e in b if not b.name.startswith("*")):
            raise DonneesInvalides("Ce calque est courant, réservé ou utilisé par des objets.")
        c = self.doc.layers.get(nom)
        a = {k: v for k, v in self._etat_calque(c).items()}
        self.doc.layers.remove(nom)
        self._noter("Supprimer le calque", [], [], lambda: self.doc.layers.add(nom, **{k: v for k, v in a.items() if k != "flags"}), lambda: self.doc.layers.remove(nom))

    def blocs(self) -> list[str]:
        return sorted(b.name for b in self.doc.blocks if not b.name.startswith(("*", "_")) and not b.is_any_layout)

    def creer_bloc(self, nom: str, entites, base):
        nom, entites = nom.strip(), self._verifier(entites)
        if not nom or nom in self.doc.blocks:
            raise DonneesInvalides("Donnez au bloc un nom nouveau.")
        b = self.doc.blocks.new(nom, base_point=(base[0], base[1]))
        for e in entites:
            b.add_entity(e.copy())
        i = self.msp.add_blockref(nom, base, self.attributs())
        self._noter("Créer un bloc", entites, [i])
        return i

    def inserer(self, nom: str, p, echelle=1.0, angle=0.0):
        if nom not in self.doc.blocks:
            raise DonneesInvalides(f"Bloc inconnu : {nom}.")
        return self._creer("Insérer", self.msp.add_blockref(nom, p, self.attributs(xscale=echelle, yscale=echelle, zscale=echelle, rotation=angle)))

    def ajouter_courbes(self, nom: str, courbes: list[tuple[Courbe, str]], bloc: str | None = None, p=(0, 0), angle=0.0):
        """Plusieurs courbes en une opération, sur leurs calques ; dans un bloc si un nom est donné."""
        if bloc:
            if bloc not in self.doc.blocks:
                b = self.doc.blocks.new(bloc)
                for c, k in courbes:
                    ajouter(b, c, calque(self.doc, k))
            return self.inserer(bloc, p, 1.0, angle)
        r = [ajouter(self.msp, c, calque(self.doc, k)) for c, k in courbes]
        m = Matrix44.z_rotate(math.radians(angle)) @ Matrix44.translate(p[0], p[1], 0)
        for e in r:
            e.transform(m)
        return self._creer(nom, *r)

    def regler_echelle(self, n: float):
        a = self.echelle
        regler_echelle(self.doc, n)
        cotes = [e for e in self.msp if e.dxftype() == "DIMENSION" and e.dxf.dimstyle == STYLE_COTE]
        neufs = []
        for e in cotes:
            c = self._copie(e)
            c.render()
            neufs.append(c)
        self._noter("Échelle du dessin", cotes, neufs, lambda: regler_echelle(self.doc, a), lambda: regler_echelle(self.doc, n))

    # -- accrochage

    def accrocher(self, p, rayon: float, depuis=None, modes=None, entites=None) -> tuple[tuple[float, float], str] | None:
        """Point remarquable le plus proche : (point, genre). Extrémités, milieux et centres l'emportent sur « proche »."""
        modes = modes or {"extremite", "milieu", "centre", "intersection", "perpendiculaire", "quadrant", "tangente", "insertion", "proche"}
        el, r = [], []
        for e in entites if entites is not None else self.visibles():
            if e.dxftype() in ("TEXT", "MTEXT", "INSERT", "POINT") and "insertion" in modes:
                r += [(q, "insertion") for q, _ in self.poignees(e)]
            el += [x for x in elements(e) if math.dist(x.proche(p)[1], p) <= rayon or (isinstance(x, Arc) and math.dist(x.c, p) <= rayon)]
        el = el[:400]
        for x in el:
            entier = isinstance(x, Arc) and abs(abs(x.da) - g.TAU) < 1e-9
            if "extremite" in modes and not entier:
                r += [(x.point(0), "extremite"), (x.point(1), "extremite")]
            if "milieu" in modes and not entier:
                r.append((x.point(0.5), "milieu"))
            if isinstance(x, Arc):
                if "centre" in modes:
                    r.append((x.c, "centre"))
                if "quadrant" in modes:
                    r += [(q, "quadrant") for u, v in ((1, 0), (0, 1), (-1, 0), (0, -1)) if x.param(q := (x.c[0] + x.r * u, x.c[1] + x.r * v)) <= 1]
                if "tangente" in modes and depuis:
                    r += [(q, "tangente") for q in g.tangentes(depuis, x.c, x.r) if x.param(q) <= 1]
            if "perpendiculaire" in modes and depuis:
                if isinstance(x, Seg):
                    t = x.param(depuis)
                    if 0 <= t <= 1:
                        r.append((x.point(t), "perpendiculaire"))
                elif math.dist(depuis, x.c) > g.EPS:
                    k = x.r / math.dist(depuis, x.c)
                    for s in (1, -1):
                        q = (x.c[0] + (depuis[0] - x.c[0]) * k * s, x.c[1] + (depuis[1] - x.c[1]) * k * s)
                        if x.param(q) <= 1:
                            r.append((q, "perpendiculaire"))
        if "intersection" in modes:
            for i, x in enumerate(el[:60]):
                for y in el[i + 1:60]:
                    r += [(q, "intersection") for q in g.intersections(x, y)]
        r = [(math.dist(q, p), q, n) for q, n in r if math.dist(q, p) <= rayon]
        if r:
            rang = {"extremite": 0, "intersection": 1, "centre": 2, "milieu": 2, "quadrant": 3, "perpendiculaire": 3, "tangente": 3, "insertion": 2}
            d, q, n = min(r, key=lambda z: (z[0] + rang[z[2]] * rayon * 0.12))
            return q, n
        if "proche" in modes and el:
            q = min((x.proche(p)[1] for x in el), key=lambda z: math.dist(z, p))
            return q, "proche"
        return None


def ajouter(espace, c: Courbe, calque_: str, **k):
    """Courbe → entité, dans un espace objet ou un bloc."""
    a = {"layer": calque_, **k}
    if len(c.elements) == 1:
        x = c.elements[0]
        if isinstance(x, Seg):
            return espace.add_line(x.a, x.b, a)
        if abs(abs(x.da) - g.TAU) < 1e-9:
            return espace.add_circle(x.c, x.r, a)
        a0, a1 = (x.a0, x.a0 + x.da) if x.da > 0 else (x.a0 + x.da, x.a0)
        return espace.add_arc(x.c, x.r, math.degrees(a0) % 360, math.degrees(a1) % 360, dxfattribs=a)
    return espace.add_lwpolyline(_sommets(c), format="xyb", close=c.fermee, dxfattribs=a)


def _sommets(c: Courbe) -> list[tuple[float, float, float]]:
    es = []
    for x in c.elements:  # la courbure d'une polyligne ne décrit pas plus d'un cercle : on garde une marge
        es += [x.morceau(0, 0.5), x.morceau(0.5, 1)] if isinstance(x, Arc) and abs(x.da) > math.pi * 1.5 else [x]
    r = [(*x.point(0), math.tan(x.da / 4) if isinstance(x, Arc) else 0.0) for x in es]
    if not c.fermee:
        r.append((*es[-1].point(1), 0.0))
    return r


def _chainer(cs: list[Courbe], tol=1e-4) -> list[Courbe]:
    """Assemble des courbes ouvertes bout à bout."""
    reste, r = [list(c.elements) for c in cs], []
    while reste:
        ch, avance = reste.pop(0), True
        while avance and reste:
            avance = False
            for i, x in enumerate(reste):
                for y in (x, [e.inverse() for e in reversed(x)]):
                    if math.dist(ch[-1].point(1), y[0].point(0)) < tol:
                        ch, avance = ch + y, True
                    elif math.dist(ch[0].point(0), y[-1].point(1)) < tol:
                        ch, avance = y + ch, True
                    if avance:
                        break
                if avance:
                    reste.pop(i)
                    break
        r.append(Courbe(ch, len(ch) > 1 and math.dist(ch[0].point(0), ch[-1].point(1)) < tol))
    return r


def _boucles(cs: list[Courbe]) -> list[Courbe]:
    ouvertes = _chainer([c for c in cs if not c.fermee]) if any(not c.fermee for c in cs) else []
    return [c for c in cs if c.fermee] + [c for c in ouvertes if c.fermee]


def _autour(p, m: Matrix44) -> Matrix44:
    return Matrix44.translate(-p[0], -p[1], 0) @ m @ Matrix44.translate(p[0], p[1], 0)
