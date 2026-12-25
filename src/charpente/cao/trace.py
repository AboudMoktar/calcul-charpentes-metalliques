"""Tracé d'entités DXF en primitives simples, communes à l'écran et au PDF."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ezdxf.addons.drawing import Frontend, RenderContext
from ezdxf.addons.drawing.backend import Backend
from ezdxf.addons.drawing.config import BackgroundPolicy, ColorPolicy, Configuration, LineweightPolicy
from ezdxf.fonts import fonts
from ezdxf.math import Vec2
from ezdxf.path import Command

from ..paths import ressource


@dataclass
class Primitive:
    genre: str  # "trait", "plein", "point" ou "image"
    chemins: list  # chacun : [("M", x, y), ("L", x, y), ("C", x1, y1, x2, y2, x, y)…]
    couleur: str  # #rrggbb ou #rrggbbaa
    epaisseur: float  # mm
    image: tuple | None = None  # (fichier, matrice pixels → dessin (a, b, c, d, e, f))


def _commandes(p) -> list:
    r = [("M", p.start.x, p.start.y)]
    fin = p.start
    for c in p.commands():
        if c.type == Command.LINE_TO:
            r.append(("L", c.end.x, c.end.y))
        elif c.type == Command.CURVE4_TO:
            r.append(("C", c.ctrl1.x, c.ctrl1.y, c.ctrl2.x, c.ctrl2.y, c.end.x, c.end.y))
        elif c.type == Command.CURVE3_TO:
            a, b = fin.lerp(c.ctrl, 2 / 3), Vec2(c.end).lerp(c.ctrl, 2 / 3)
            r.append(("C", a.x, a.y, b.x, b.y, c.end.x, c.end.y))
        elif c.type == Command.MOVE_TO:
            r.append(("M", c.end.x, c.end.y))
        fin = Vec2(c.end)
    return r


class _Enregistreur(Backend):
    def __init__(self):
        super().__init__()
        self.r: list[Primitive] = []

    def _ajouter(self, genre, chemins, p):
        d = self.r[-1] if self.r else None
        if d and genre == "trait" and (d.genre, d.couleur, d.epaisseur) == (genre, p.color, p.lineweight):
            d.chemins += chemins
        else:
            self.r.append(Primitive(genre, chemins, p.color, p.lineweight))

    def set_background(self, color):
        pass

    def draw_point(self, pos, p):
        self._ajouter("point", [[("M", pos.x, pos.y)]], p)

    def draw_line(self, a, b, p):
        self._ajouter("trait", [[("M", a.x, a.y), ("L", b.x, b.y)]], p)

    def draw_solid_lines(self, lines, p):
        r = [[("M", a.x, a.y), ("L", b.x, b.y)] for a, b in lines]
        if r:
            self._ajouter("trait", r, p)

    def draw_path(self, path, p):
        self._ajouter("trait", [_commandes(path)], p)

    def draw_filled_paths(self, paths, p):
        r = [_commandes(x) for x in paths]
        if r:
            self._ajouter("plein", r, p)

    def draw_filled_polygon(self, points, p):
        v = points.vertices()
        if len(v) > 2:
            self._ajouter("plein", [[("M", v[0].x, v[0].y), *(("L", q.x, q.y) for q in v[1:])]], p)

    def draw_image(self, image_data, p):
        pass

    def clear(self):
        self.r = []


_polices = False


def preparer_polices() -> None:
    """Ajoute la police livrée à celles du poste : un dessin a toujours une police lisible."""
    global _polices
    if not _polices:
        _polices = True
        d = ressource("DejaVuSans.ttf").parent
        try:
            fonts.font_manager.build([str(d)], support_dirs=False) if not fonts.font_manager.has_font("DejaVuSans.ttf") else None
        except Exception:  # noqa: BLE001 — sans police trouvée, ezdxf en choisit une autre
            pass


class Traceur:
    """Rend les primitives de chaque entité. À reconstruire si les calques changent."""

    def __init__(self, doc, espace=None):
        preparer_polices()
        self.doc = doc
        self.dossier = Path(doc.filename).parent if doc.filename else None
        self.espace = espace or doc.modelspace()
        self.enr = _Enregistreur()
        self.ctx = RenderContext(doc)
        self.ctx.document_dir = None  # ezdxf ne cherche aucune image : un chemin réseau écrit dans un dessin reçu ferait contacter ce serveur
        self.ctx.set_current_layout(self.espace)
        cfg = Configuration(background_policy=BackgroundPolicy.WHITE, color_policy=ColorPolicy.COLOR, lineweight_policy=LineweightPolicy.ABSOLUTE)
        self.ctx.current_layout_properties.set_colors("#ffffff", "#000000")
        self.f = Frontend(self.ctx, self.enr, config=cfg)

    def tracer(self, entites) -> list[Primitive]:
        """Les images viennent en premier : elles servent de fond."""
        self.enr.r = []
        images, reste = [], []
        for e in entites:
            x = self._image(e) if e.dxftype() == "IMAGE" else None
            images.append(x) if x else reste.append(e)
        self.f.draw_entities(reste)
        r, self.enr.r = self.enr.r, []
        return images + r

    def _image(self, e) -> Primitive | None:
        """Seule une image rangée à côté du dessin est lue. Toute autre reste un cadre vide."""
        d = e.image_def
        if d is None or self.dossier is None or not e.dxf.flags & 1:
            return None
        nom = d.dxf.filename
        if nom != Path(nom.replace("\\", "/")).name or not (self.dossier / nom).is_file():
            return None
        o, u, v = e.dxf.insert, e.dxf.u_pixel, e.dxf.v_pixel
        h = e.dxf.image_size.y
        # pixels comptés depuis le haut
        return Primitive("image", [], "#000000", 0.0, (self.dossier / nom, (u.x, u.y, -v.x, -v.y, o.x + v.x * h, o.y + v.y * h)))


def en_pdf(pages: list[tuple], cible) -> None:
    """pages : (doc, largeur papier mm, hauteur papier mm, échelle dénominateur, (x, y) du coin bas gauche dans le dessin)."""
    from reportlab.lib.colors import Color
    from reportlab.pdfgen.canvas import Canvas

    mm = 72 / 25.4
    c = Canvas(str(cible), pageCompression=1)
    for doc, l, h, n, (x0, y0) in pages:
        c.setPageSize((l * mm, h * mm))
        k = mm / n
        c.setLineCap(1)
        c.setLineJoin(1)
        t = Traceur(doc)
        for p in t.tracer([e for e in t.espace]):
            if p.image:
                f, (a, b, cc, d, e, g) = p.image
                from reportlab.lib.utils import ImageReader

                im = ImageReader(str(f))
                w, hi = im.getSize()
                c.saveState()  # le carré unité de reportlab porte l'image, pied en bas
                c.transform(a * w * k, b * w * k, -cc * hi * k, -d * hi * k, (e + cc * hi - x0) * k, (g + d * hi - y0) * k)
                c.drawImage(im, 0, 0, 1, 1)
                c.restoreState()
                continue
            v = p.couleur.lstrip("#")
            rgb = [int(v[i:i + 2], 16) / 255 for i in (0, 2, 4)]
            a = int(v[6:8], 16) / 255 if len(v) == 8 else 1.0
            col = Color(*rgb, alpha=a)
            q = c.beginPath()
            for ch in p.chemins:
                for s in ch:
                    z = [(s[i] - (x0 if i % 2 else y0)) * k for i in range(1, len(s))]
                    if s[0] == "M":
                        q.moveTo(*z)
                    elif s[0] == "L":
                        q.lineTo(*z)
                    else:
                        q.curveTo(*z)
                if p.genre == "point":
                    q.lineTo(*z)
            if p.genre == "plein":
                c.setFillColor(col)
                c.drawPath(q, stroke=0, fill=1, fillMode=0)
            else:
                c.setStrokeColor(col)
                c.setLineWidth(max(p.epaisseur, 0.09) * mm)
                c.drawPath(q, stroke=1, fill=0)
        c.showPage()
    c.save()
