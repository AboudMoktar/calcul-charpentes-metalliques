"""Met en page un document Markdown du dépôt en PDF : titres, listes, tableaux, encadrés, code. Sous-ensemble suffisant pour nos documents."""

import re
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A3, A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import BaseDocTemplate, CondPageBreak, Frame, PageTemplate, Paragraph, Preformatted, Spacer, Table, TableStyle

RES = Path(__file__).parents[2] / "src" / "charpente" / "ressources"
pdfmetrics.registerFont(TTFont("T", str(RES / "DejaVuSans.ttf")))
pdfmetrics.registerFont(TTFont("TB", str(RES / "DejaVuSans-Bold.ttf")))
pdfmetrics.registerFontFamily("T", normal="T", bold="TB", italic="T", boldItalic="TB")
ENCRE, ACCENT, GRIS, FOND = colors.HexColor("#1D2A35"), colors.HexColor("#A33B12"), colors.HexColor("#5B6B78"), colors.HexColor("#EEF2F5")


def _style(nom, taille, avant=0, apres=4, police="T", couleur=ENCRE, interligne=1.38, **k):
    return ParagraphStyle(nom, fontName=police, fontSize=taille, leading=taille * interligne, spaceBefore=avant, spaceAfter=apres, textColor=couleur, alignment=TA_LEFT, **k)


def styles(e=1.0):
    return {"p": _style("p", 9.5 * e), "h1": _style("h1", 18 * e, 0, 8, "TB"), "h2": _style("h2", 13 * e, 12, 5, "TB", ACCENT, keepWithNext=1), "h3": _style("h3", 10.5 * e, 8, 3, "TB", keepWithNext=1),
            "li": _style("li", 9.5 * e, 0, 2, leftIndent=14, bulletIndent=3), "q": _style("q", 9.5 * e, 4, 8, backColor=FOND, borderPadding=6, leftIndent=6, rightIndent=6),
            "td": _style("td", 8 * e, 0, 0), "th": _style("th", 8 * e, 0, 0, "TB", colors.white), "code": _style("code", 7.6 * e, 2, 6, backColor=FOND)}


def en_ligne(t: str) -> str:
    t = t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    t = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", t)
    t = re.sub(r"\[([^\]]*)\]\((https?://[^)]+)\)", r'<link href="\2" color="#A33B12">\1</link>', t)
    t = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", t)
    t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)
    t = re.sub(r"(?<![\w*])\*([^*\n]+)\*(?![\w*])", r"\1", t)
    return re.sub(r"`([^`]+)`", r'<font color="#41525F">\1</font>', t)


def _largeurs(lignes, total):
    n = len(lignes[0])
    poids = []
    for j in range(n):
        mots = [max((len(m) for m in re.split(r"\s+", re.sub(r"[*`]|\]\([^)]*\)", "", x[j]))), default=1) for x in lignes]
        longueur = [len(re.sub(r"[*`]|\]\([^)]*\)", "", x[j])) for x in lignes]
        vide = 45 if len(lignes) > 3 and not any(longueur[1:]) else 0  # colonne à remplir par le lecteur
        poids.append((min(max(mots), 20), vide or max(4, (sum(longueur) / len(longueur)) ** 0.75 + max(longueur) ** 0.6)))
    mini = [m * 4.7 + 9 for m, _ in poids]
    if sum(mini) >= total:
        return [total * m / sum(mini) for m in mini]
    reste, somme = total - sum(mini), sum(p for _, p in poids)
    return [m + reste * p / somme for m, (_, p) in zip(mini, poids, strict=True)]


def tableau(lignes, S, total):
    corps = [[Paragraph(en_ligne(c), S["th" if i == 0 and any(lignes[0]) else "td"]) for c in li] for i, li in enumerate(lignes)]
    t = Table(corps if any(lignes[0]) else corps[1:], colWidths=_largeurs(lignes, total), repeatRows=1 if any(lignes[0]) else 0)
    st = [("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 0.4, colors.HexColor("#C9D2D9")), ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
          ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5)]
    t.setStyle(TableStyle([*st, ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#3F5261"))] if any(lignes[0]) else st))
    return t


def _cellules(li):
    return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", li.strip().strip("|"))]


def flux(md: str, S, total) -> list:
    r, L, i = [], md.split("\n"), 0
    para: list[str] = []

    def vider():
        if para:
            r.append(Paragraph(en_ligne(" ".join(para)), S["p"]))
            para.clear()

    while i < len(L):
        li = L[i]
        if li.startswith("```"):
            vider()
            j = next(k for k in range(i + 1, len(L)) if L[k].startswith("```"))
            r.append(Preformatted("\n".join(L[i + 1:j]), S["code"], maxLineLength=110))
            i = j
        elif li.startswith("|") and i + 1 < len(L) and re.match(r"^\|[\s:|-]+\|$", L[i + 1].strip()):
            vider()
            lignes, i = [_cellules(li)], i + 2
            while i < len(L) and L[i].startswith("|"):
                c = _cellules(L[i])
                lignes.append((c + [""] * len(lignes[0]))[:len(lignes[0])])
                i += 1
            r += [Spacer(1, 3), tableau(lignes, S, total), Spacer(1, 7)]
            continue
        elif m := re.match(r"^(#{1,4}) (.*)", li):
            vider()
            r += [CondPageBreak(75), Paragraph(en_ligne(m[2]), S[f"h{min(len(m[1]), 3)}"])]  # un titre ne reste pas seul en bas de page
        elif li.startswith(">"):
            vider()
            bloc = []
            while i < len(L) and L[i].startswith(">"):
                bloc.append(L[i].lstrip("> "))
                i += 1
            r += [Spacer(1, 4), Paragraph(en_ligne(" ".join(bloc)), S["q"]), Spacer(1, 4)]
            continue
        elif m := re.match(r"^\s*(?:([-*])|(\d+)\.)\s+(.*)", li):
            vider()
            suite = [m[3]]
            while i + 1 < len(L) and re.match(r"^\s{2,}\S", L[i + 1]) and not re.match(r"^\s*([-*]|\d+\.)\s", L[i + 1]):
                i += 1
                suite.append(L[i].strip())
            r.append(Paragraph(en_ligne(" ".join(suite)), S["li"], bulletText="•" if m[1] else f"{m[2]}."))
        elif not li.strip():
            vider()
        else:
            para.append(li.strip())
        i += 1
    vider()
    return r


def ecrire(sortie: Path, md: str, titre: str, pied: str, format_="A4", echelle=1.0) -> None:
    page = landscape(A3) if format_ == "A3" else A4
    marge = 18 * mm

    def decor(c, d):
        c.saveState()
        c.setFont("T", 7)
        c.setFillColor(GRIS)
        c.drawString(marge, 10 * mm, pied)
        c.drawRightString(page[0] - marge, 10 * mm, f"page {d.page}")
        c.restoreState()

    doc = BaseDocTemplate(str(sortie), pagesize=page, leftMargin=marge, rightMargin=marge, topMargin=16 * mm, bottomMargin=18 * mm, title=titre, author="Calcul Charpentes Métalliques", subject=pied, lang="fr")
    doc.addPageTemplates(PageTemplate(frames=[Frame(marge, 18 * mm, page[0] - 2 * marge, page[1] - 34 * mm, 0, 0, 0, 0)], onPage=decor))
    doc.build(flux(md, styles(echelle), page[0] - 2 * marge))
