"""Lecture PDF : aperçu, textes, distinction vectoriel / numérisé. Aucune géométrie n'en est tirée automatiquement."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import pypdfium2 as pdfium
import pypdfium2.raw as raw

from ..domaine.erreurs import DonneesInvalides
from .reconnaissance import designations


@dataclass
class PagePdf:
    numero: int
    largeur_mm: float
    hauteur_mm: float
    texte: str
    genre: str  # "vectoriel" | "numérisé" | "texte" | "vide"
    profils_lus: list[str] = field(default_factory=list)


def lire(chemin: Path) -> list[PagePdf]:
    try:
        doc = pdfium.PdfDocument(str(chemin))
    except pdfium.PdfiumError as e:
        raise DonneesInvalides("PDF illisible, endommagé ou protégé par un mot de passe.") from e
    try:
        pages = []
        for i in range(len(doc)):
            p = doc[i]
            w, h = p.get_size()
            t = p.get_textpage().get_text_bounded()
            traces = images = 0
            for n, o in enumerate(p.get_objects(max_depth=3)):
                traces += o.type == raw.FPDF_PAGEOBJ_PATH
                images += o.type == raw.FPDF_PAGEOBJ_IMAGE
                if n > 5000:
                    break
            genre = ("vectoriel" if traces >= 10 else "numérisé" if images and len(t.strip()) < 20
                     else "texte" if t.strip() else "vide")
            pages.append(PagePdf(i + 1, w / 72 * 25.4, h / 72 * 25.4, t, genre, designations(t)))
        return pages
    finally:
        doc.close()


def image(chemin: Path, page: int, largeur_px: int = 1600) -> tuple[bytes, int, int]:
    """Aperçu RGB brut d'une page (largeur, hauteur)."""
    doc = pdfium.PdfDocument(str(chemin))
    try:
        p = doc[page - 1]
        im = p.render(scale=largeur_px / p.get_width()).to_pil().convert("RGB")
        return im.tobytes(), im.width, im.height
    finally:
        doc.close()
