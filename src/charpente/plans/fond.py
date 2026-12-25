"""PDF et images de plans transformés en dessins modifiables.

PDF vectoriel : ses traits deviennent des lignes, arcs et polylignes, ses textes des textes. PDF numérisé ou image : posé en fond, à caler puis à
redessiner. Rien n'est interprété : l'échelle est donnée par l'utilisateur et les cotes restent à contrôler.
"""

from __future__ import annotations

import ctypes
import math
from pathlib import Path

from ..cao import document as cd
from ..domaine.erreurs import DonneesInvalides

IMAGES = (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp")
MAX_COTE = 9000  # pixels
MAX_TRAITS = 300_000
PT = 25.4 / 72
CALQUES = {"FOND": 8, "PDF-TRAITS": 7, "PDF-REMPLIS": 8, "PDF-TEXTES": 7}


def ouvrir_image(chemin: Path):
    """Image RGB redressée et bornée en taille, et sa résolution (points par pouce, ou None)."""
    from PIL import Image, ImageOps, UnidentifiedImageError

    try:
        im = Image.open(chemin)
        dpi = im.info.get("dpi")
        im = ImageOps.exif_transpose(im).convert("RGB")
    except (OSError, UnidentifiedImageError, ValueError, Image.DecompressionBombError) as e:
        raise DonneesInvalides("Image illisible, endommagée ou trop grande.") from e
    r = float(dpi[0]) if dpi and dpi[0] and 40 <= float(dpi[0]) <= 2400 else None
    k = MAX_COTE / max(im.size)
    if k < 1:
        im = im.resize((round(im.width * k), round(im.height * k)))
        r = r * k if r else None
    return im, r


def poser_image(doc, im, fichier: Path, largeur_mm: float) -> None:
    """Enregistre l'image à côté du dessin et la pose à l'origine, sur le calque FOND."""
    im.save(fichier)
    d = doc.add_image_def(fichier.name, im.size)
    doc.modelspace().add_image(d, (0, 0), (largeur_mm, largeur_mm * im.height / im.width), dxfattribs={"layer": "FOND"})


def _document(echelle: float):
    doc = cd.nouveau(echelle, True)
    for n, c in CALQUES.items():
        if n not in doc.layers:
            doc.layers.add(n, color=c)
    return doc


def depuis_image(chemin: Path, echelle: float, cible: Path):
    im, dpi = ouvrir_image(chemin)
    doc = _document(echelle)
    poser_image(doc, im, cible, im.width / (dpi or 150) * 25.4 * echelle)
    return doc, ["Image posée en fond, sans échelle garantie : utilisez l'outil « Caler sur une cote »."]


# ------------------------------------------------------------------ PDF


def _produit(a, b):
    """a puis b, matrices PDF (a, b, c, d, e, f)."""
    return (a[0] * b[0] + a[1] * b[2], a[0] * b[1] + a[1] * b[3], a[2] * b[0] + a[3] * b[2], a[2] * b[1] + a[3] * b[3], a[4] * b[0] + a[5] * b[2] + b[4], a[4] * b[1] + a[5] * b[3] + b[5])


def _arc(p):
    """Courbe de Bézier → (centre, rayon, angle de départ, angle parcouru) si elle suit un cercle, sinon None."""
    q = [tuple(sum(w * z[i] for w, z in zip(((1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t**3), p, strict=True)) for i in (0, 1)) for t in (0, 0.25, 0.5, 0.75, 1)]
    (x1, y1), (x2, y2), (x3, y3) = q[0], q[2], q[4]
    d = 2 * (x1 * (y2 - y3) + x2 * (y3 - y1) + x3 * (y1 - y2))
    if abs(d) < 1e-9:
        return None
    cx = ((x1**2 + y1**2) * (y2 - y3) + (x2**2 + y2**2) * (y3 - y1) + (x3**2 + y3**2) * (y1 - y2)) / d
    cy = ((x1**2 + y1**2) * (x3 - x2) + (x2**2 + y2**2) * (x1 - x3) + (x3**2 + y3**2) * (x2 - x1)) / d
    r = math.hypot(x1 - cx, y1 - cy)
    if any(abs(math.hypot(x - cx, y - cy) - r) > 2e-3 * r for x, y in q) or r > 1e4 * math.dist(q[0], q[4]) + 1e-9:
        return None
    a = [math.atan2(y - cy, x - cx) for x, y in q]
    s = 1 if d > 0 else -1
    return (cx, cy), r, a[0], ((a[4] - a[0]) * s) % math.tau * s


class _Lecteur:
    def __init__(self, page, echelle, doc):
        import pypdfium2.raw as raw

        self.raw, self.k, self.doc, self.msp, self.n = raw, PT * echelle, doc, doc.modelspace(), 0
        x0, y0, x1, y1 = page.get_cropbox() if page.get_cropbox(fallback_ok=False) else page.get_mediabox()
        w, h, r, k = x1 - x0, y1 - y0, page.get_rotation() % 360, self.k
        tourne = {0: (1, 0, 0, 1, 0, 0), 90: (0, -1, 1, 0, 0, w), 180: (-1, 0, 0, -1, w, h), 270: (0, 1, -1, 0, h, 0)}[r]
        self.base = _produit(_produit((1, 0, 0, 1, -x0, -y0), tourne), (k, 0, 0, k, 0, 0))
        self.vus: set = set()

    def objets(self, objs, m, prof=0):
        raw = self.raw
        for o in objs:
            f = raw.FS_MATRIX()
            raw.FPDFPageObj_GetMatrix(o, f)
            q = _produit((f.a, f.b, f.c, f.d, f.e, f.f), m)
            t = raw.FPDFPageObj_GetType(o)
            if t == raw.FPDF_PAGEOBJ_PATH:
                self.chemin(o, q)
            elif t == raw.FPDF_PAGEOBJ_FORM and prof < 12:
                self.objets((raw.FPDFFormObj_GetObject(o, i) for i in range(raw.FPDFFormObj_CountObjects(o))), q, prof + 1)

    def style(self, o, m):
        raw = self.raw
        r, g, b, a = (ctypes.c_uint() for _ in range(4))
        att = {}
        if raw.FPDFPageObj_GetStrokeColor(o, r, g, b, a) and (r.value, g.value, b.value) != (0, 0, 0):
            att["true_color"] = r.value << 16 | g.value << 8 | b.value
        w = ctypes.c_float()
        if raw.FPDFPageObj_GetStrokeWidth(o, w):
            v = w.value * math.sqrt(abs(m[0] * m[3] - m[1] * m[2])) / self.k * PT * 100  # centièmes de mm sur le papier
            att["lineweight"] = min((x for x in cd.EPAISSEURS if x >= 0), key=lambda x: abs(x - v))
        return att

    def chemin(self, o, m):
        raw = self.raw
        mode, trait = ctypes.c_int(), ctypes.c_int()
        raw.FPDFPath_GetDrawMode(o, mode, trait)
        if not mode.value and not trait.value:
            return  # tracé de découpe, invisible
        att = self.style(o, m) if trait.value else {}
        att["layer"] = "PDF-TRAITS" if trait.value else "PDF-REMPLIS"
        sous, p, bez = [], None, []
        x, y = ctypes.c_float(), ctypes.c_float()
        for i in range(raw.FPDFPath_CountSegments(o)):
            s = raw.FPDFPath_GetPathSegment(o, i)
            raw.FPDFPathSegment_GetPoint(s, x, y)
            q = (x.value * m[0] + y.value * m[2] + m[4], x.value * m[1] + y.value * m[3] + m[5])
            t = raw.FPDFPathSegment_GetType(s)
            if t == raw.FPDF_SEGMENT_MOVETO:
                sous.append([[q], []])
            elif not sous:
                continue
            elif t == raw.FPDF_SEGMENT_LINETO:
                sous[-1][1].append(("L", p, q))
            else:
                bez.append(q)
                if len(bez) < 3:
                    continue
                sous[-1][1].append(("B", p, *bez))
                bez = []
            p = q
            if raw.FPDFPathSegment_GetClose(s) and sous[-1][1]:
                d = sous[-1][0][0]
                if math.dist(p, d) > 1e-6:
                    sous[-1][1].append(("L", p, d))
                p = d
        for _, segs in sous:
            self.tracer(segs, att)

    def tracer(self, segs, att):
        self.n += len(segs)
        if self.n > MAX_TRAITS:
            raise DonneesInvalides("Ce PDF contient trop de traits pour être converti.")
        segs = [s for s in segs if math.dist(s[1], s[-1]) > 1e-7 or s[0] == "B"]
        if not segs:
            return
        cle = (att["layer"], *(round(v, 3) for s in segs for q in s[1:] for v in q))
        if cle in self.vus:  # beaucoup de PDF repassent plusieurs fois le même trait
            return
        self.vus.add(cle)
        arcs = [_arc(s[1:]) if s[0] == "B" else None for s in segs]
        if all(arcs):
            (c, r, a0, _), tot = arcs[0], sum(a[3] for a in arcs)
            if all(math.dist(a[0], c) < 5e-3 * r and abs(a[1] - r) < 5e-3 * r for a in arcs):
                if abs(tot) > math.tau - 1e-2:
                    self.msp.add_circle(c, r, dxfattribs=att)
                else:
                    a, b = (a0, a0 + tot) if tot > 0 else (a0 + tot, a0)
                    self.msp.add_arc(c, r, math.degrees(a), math.degrees(b), dxfattribs=att)
                return
        if len(segs) == 1 and segs[0][0] == "L":
            self.msp.add_line(segs[0][1], segs[0][2], dxfattribs=att)
            return
        pts = []
        for s, a in zip(segs, arcs, strict=True):
            if s[0] == "L":
                pts.append((*s[1], 0.0))
            elif a:
                pts.append((*s[1], math.tan(a[3] / 4)))
            else:
                for i in range(12):
                    t = i / 12
                    pts.append((*(sum(w * z[j] for w, z in zip(((1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t**3), s[1:], strict=True)) for j in (0, 1)), 0.0))
        fin = segs[-1][-1]
        ferme = math.dist(fin, segs[0][1]) < 1e-6
        if not ferme:
            pts.append((*fin, 0.0))
        self.msp.add_lwpolyline(pts, format="xyb", close=ferme, dxfattribs=att)

    def textes(self, page):
        tp = page.get_textpage()
        m = self.base
        for i in range(tp.count_rects()):
            g, b, d, h = tp.get_rect(i)
            t = " ".join(tp.get_text_bounded(g, b, d, h).split())
            if not t:
                continue
            q = [(x * m[0] + y * m[2] + m[4], x * m[1] + y * m[3] + m[5]) for x, y in ((g, b), (d, h))]
            x0, x1, y0, y1 = min(q[0][0], q[1][0]), max(q[0][0], q[1][0]), min(q[0][1], q[1][1]), max(q[0][1], q[1][1])
            debout = len(t) > 1 and y1 - y0 > 1.5 * (x1 - x0)
            haut = max((x1 - x0) if debout else (y1 - y0), 1e-3)
            self.msp.add_text(t, height=haut * 0.8, rotation=90 if debout else 0, dxfattribs={"layer": "PDF-TEXTES", "insert": (x1 if debout else x0, y0), "style": cd.STYLE_TEXTE})


def depuis_pdf(chemin: Path, page: int, echelle: float, cible: Path):
    """Page d'un PDF → dessin en mm. Les pages numérisées deviennent une image de fond."""
    import pypdfium2 as pdfium

    from .pdf import lire

    if echelle <= 0:
        raise DonneesInvalides("L'échelle doit être positive.")
    infos = lire(chemin)
    if not 1 <= page <= len(infos):
        raise DonneesInvalides("Cette page n'existe pas.")
    doc = _document(echelle)
    pdf = pdfium.PdfDocument(str(chemin))
    try:
        p = pdf[page - 1]
        if infos[page - 1].genre == "numérisé":
            k = min(300 / 72, MAX_COTE / max(p.get_size()))
            im = p.render(scale=k).to_pil().convert("RGB")
            poser_image(doc, im, cible, infos[page - 1].largeur_mm * echelle)
            return doc, ["Page numérisée posée en fond. Calez-la sur une cote connue avant de redessiner."]
        lec = _Lecteur(p, echelle, doc)
        import pypdfium2.raw as raw

        lec.objets((raw.FPDFPage_GetObject(p, i) for i in range(raw.FPDFPage_CountObjects(p))), lec.base)
        lec.textes(p)
        if not len(doc.modelspace()):
            raise DonneesInvalides("Cette page ne contient aucun trait lisible.")
        return doc, [f"Converti d'un PDF en supposant une échelle 1:{echelle:g}. Mesurez une cote connue, puis utilisez « Caler sur une cote » si elle diffère.".replace(".", ",", 0)]
    finally:
        pdf.close()
