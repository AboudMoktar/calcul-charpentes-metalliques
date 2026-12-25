"""Outils de dessin propres à la charpente métallique : sections, élévations, trous, repères, niveaux, soudures, files, cartouche."""

from __future__ import annotations

import math

from ezdxf.enums import TextEntityAlignment as Al

from ..domaine.erreurs import DonneesInvalides
from ..sections.geometrie import contour_exact
from .document import STYLE_TEXTE, calque
from .geometrie import Arc, Courbe, Seg, arc_par_trois_points

FORMATS = {"A4": (297.0, 210.0), "A3": (420.0, 297.0), "A2": (594.0, 420.0), "A1": (841.0, 594.0), "A0": (1189.0, 841.0)}
ECHELLES = (1, 2, 2.5, 5, 10, 15, 20, 25, 30, 40, 50, 75, 100, 150, 200, 250, 500, 1000)
MARGE, CARTOUCHE = 10.0, (180.0, 42.0)


def _courbes(boucles) -> list[Courbe]:
    r = []
    for b in boucles:
        r.append(Courbe([Seg(s[1], s[2]) if s[0] == "L" else arc_par_trois_points(*s[1:]) for s in b], True))
    return r


def section(forme: str, d: dict) -> list[tuple[Courbe, str]]:
    """Coupe d'un profilé à l'échelle 1, centrée sur son centre de gravité, congés exacts."""
    return [(c, "PROFILES") for c in _courbes(contour_exact(forme, d))]


def elevation(forme: str, d: dict, longueur: float, face: str = "ame") -> list[tuple[Courbe, str]]:
    """Vue de côté (« ame ») ou de dessus (« aile ») d'un profilé couché, origine à gauche sur l'axe."""
    if longueur <= 0:
        raise DonneesInvalides("La longueur doit être positive.")
    L = lambda y, c="PROFILES": (Courbe([Seg((0, y), (longueur, y))]), c)  # noqa: E731
    h, b = d.get("h") or d["d"], d.get("b") or d.get("d")
    r = []
    H = h if face == "ame" else b
    cadre = Courbe([Seg((0, -H / 2), (longueur, -H / 2)), Seg((longueur, -H / 2), (longueur, H / 2)), Seg((longueur, H / 2), (0, H / 2)), Seg((0, H / 2), (0, -H / 2))], True)
    r.append((cadre, "PROFILES"))
    if "tf" in d:
        if face == "ame":
            r += [L(h / 2 - d["tf"]), L(-h / 2 + d["tf"])]
        elif forme in ("U", "UPN"):
            r.append(L(-b / 2 + d["tw"], "CACHE"))
        else:
            r += [L(d["tw"] / 2, "CACHE"), L(-d["tw"] / 2, "CACHE")]
    elif "t" in d:
        r += [L(H / 2 - d["t"], "CACHE"), L(-H / 2 + d["t"], "CACHE")] if forme != "L" else [L(-H / 2 + d["t"], "PROFILES")]
    r.append((Courbe([Seg((-H * 0.1, 0), (longueur + H * 0.1, 0))]), "AXES"))
    return r


def trou(d0: float) -> list[tuple[Courbe, str]]:
    k = d0 * 0.8
    return [(Courbe([Arc((0, 0), d0 / 2, 0, 2 * math.pi)], True), "BOULONS"), (Courbe([Seg((-k, 0), (k, 0))]), "AXES"), (Courbe([Seg((0, -k), (0, k))]), "AXES")]


def percage(d0: float, nx: int, ny: int, px: float, py: float) -> list[tuple[Courbe, str]]:
    """Groupe de trous, origine au premier trou en bas à gauche."""
    if not (0 < nx <= 60 and 0 < ny <= 60) or d0 <= 0 or (nx > 1 and px < d0) or (ny > 1 and py < d0):
        raise DonneesInvalides("Nombre de trous, diamètre ou entraxes incohérents.")
    r = []
    for i in range(nx):
        for j in range(ny):
            for c, k in trou(d0):
                r.append((Courbe([_glisser(e, i * px, j * py) for e in c.elements], c.fermee), k))
    return r


def _glisser(e, dx, dy):
    if isinstance(e, Seg):
        return Seg((e.a[0] + dx, e.a[1] + dy), (e.b[0] + dx, e.b[1] + dy))
    return Arc((e.c[0] + dx, e.c[1] + dy), e.r, e.a0, e.da)


# ------------------------------------------------------------------ annotations (tailles papier : mm × échelle n)


def ecrire(m, p, t, h, n, cal="TEXTES", al="BOTTOM_LEFT", angle=0.0, gras=False):
    e = m.add_text(str(t), height=h * n, rotation=angle, dxfattribs={"layer": calque(m.doc, cal), "style": STYLE_TEXTE, **({"lineweight": 35} if gras else {})})
    e.set_placement(p, align=Al[al])
    return e


def repere(m, cible, position, texte: str, n: float):
    """Étiquette avec trait de rappel fléché vers la pièce."""
    a = {"layer": calque(m.doc, "TEXTES")}
    l = largeur(texte, 2.5) * n + 2 * n
    s = 1 if position[0] >= cible[0] else -1
    r = [m.add_line(cible, position, a), m.add_line(position, (position[0] + s * l, position[1]), a), m.add_circle(cible, 0.5 * n, a)]
    r.append(ecrire(m, (position[0] + (n if s > 0 else -l + n), position[1] + 0.8 * n), texte, 2.5, n))
    return r


def niveau(m, p, z: float, n: float):
    """Cote de niveau, z en mm."""
    a = {"layer": calque(m.doc, "COTES")}
    r = [m.add_lwpolyline([p, (p[0] - 1.5 * n, p[1] + 2.6 * n), (p[0] + 1.5 * n, p[1] + 2.6 * n)], close=True, dxfattribs=a), m.add_line(p, (p[0] + 12 * n, p[1]), a)]
    v = z / 1000
    r.append(ecrire(m, (p[0] + 2.4 * n, p[1] + 0.8 * n), ("±" if abs(v) < 5e-4 else "+" if v > 0 else "−") + f"{abs(v):.3f}".replace(".", ","), 2.5, n, "COTES"))
    return r


def soudure(m, cible, position, texte: str, n: float, pourtour=False):
    """Symbole de soudure d'angle (ISO 2553) : ligne de repère, triangle, gorge."""
    a = {"layer": calque(m.doc, "SOUDURES")}
    s = 1 if position[0] >= cible[0] else -1
    l = (largeur(texte, 2.5) + 9) * n
    x0 = min(position[0], position[0] + s * l)
    r = [m.add_line(cible, position, a), m.add_line(position, (position[0] + s * l, position[1]), a)]
    u = (cible[0] - position[0], cible[1] - position[1])
    k = math.hypot(*u) or 1
    u = (u[0] / k, u[1] / k)
    r.append(m.add_solid([cible, (cible[0] - u[0] * 2 * n - u[1] * 0.5 * n, cible[1] - u[1] * 2 * n + u[0] * 0.5 * n), (cible[0] - u[0] * 2 * n + u[1] * 0.5 * n, cible[1] - u[1] * 2 * n - u[0] * 0.5 * n)], a))
    r.append(ecrire(m, (x0 + 1.5 * n, position[1] + 0.8 * n), texte, 2.5, n, "SOUDURES"))
    xt = x0 + (largeur(texte, 2.5) + 3) * n
    r.append(m.add_lwpolyline([(xt, position[1]), (xt, position[1] + 3 * n), (xt + 3 * n, position[1])], close=True, dxfattribs=a))
    if pourtour:
        r.append(m.add_circle(position, 1.2 * n, a))
    return r


def file(m, a, b, nom: str, n: float, deux=False):
    """Axe de file avec bulle au premier point (et au second)."""
    u = (b[0] - a[0], b[1] - a[1])
    k = math.hypot(*u)
    if k < 1e-9:
        raise DonneesInvalides("Les deux points de la file sont confondus.")
    u = (u[0] / k, u[1] / k)
    r = [m.add_line(a, b, {"layer": calque(m.doc, "AXES")})]
    for p, s in ((a, -1), (b, 1)) if deux else ((a, -1),):
        c = (p[0] + s * u[0] * 4 * n, p[1] + s * u[1] * 4 * n)
        r += [m.add_circle(c, 4 * n, {"layer": calque(m.doc, "COTES")}), ecrire(m, c, nom, 3.5, n, "COTES", "MIDDLE_CENTER")]
    return r


def largeur(texte: str, h: float) -> float:
    """Largeur approchée d'un texte, en mm papier."""
    return 0.72 * h * len(str(texte))


def tableau(m, p, colonnes: list[tuple[str, float]], lignes: list[list], n: float, h=5.0, taille=2.2, titre=""):
    """Tableau dont le coin haut gauche est en p. colonnes : (titre, largeur en mm papier). Rend la hauteur en mm papier."""
    a = {"layer": calque(m.doc, "CARTOUCHE"), "lineweight": 18}
    L = sum(w for _, w in colonnes)
    y = p[1]
    if titre:
        ecrire(m, (p[0], y - 3.6 * n), titre, 3, n, gras=True)
        y -= 5.5 * n
    haut = y
    for i, l in enumerate([[c for c, _ in colonnes], *lignes]):
        m.add_line((p[0], y), (p[0] + L * n, y), a)
        x = p[0]
        for (_, w), v in zip(colonnes, l, strict=True):
            t = str("" if v is None else v)
            k = min(1.0, (w - 1.6) / max(largeur(t, taille), 0.1))
            nombre = i > 0 and t.lstrip("-+").replace(" ", "").replace(",", "").replace("\u202f", "").isdigit()
            ecrire(m, ((x + (w - 0.8) * n) if nombre else (x + 0.8 * n), y - (h + taille) / 2 * n), t, taille * max(k, 0.6), n, al="BOTTOM_RIGHT" if nombre else "BOTTOM_LEFT", gras=i == 0)
            x += w * n
        y -= h * n
    m.add_line((p[0], y), (p[0] + L * n, y), a)
    x = p[0]
    for w in [0, *(w for _, w in colonnes)]:
        x += w * n
        m.add_line((x, haut), (x, y), a)
    return (p[1] - y) / n


def feuille(m, format_: str, n: float, infos: dict, origine=(0.0, 0.0)) -> tuple[float, float, float, float]:
    """Cadre et cartouche. Rend la zone utile (x0, y0, x1, y1) dans l'unité du dessin, au-dessus du cartouche."""
    if format_ not in FORMATS:
        raise DonneesInvalides(f"Format inconnu : {format_}.")
    l, h = FORMATS[format_]
    ox, oy = origine
    X = lambda x, y: (ox + x * n, oy + y * n)  # noqa: E731
    a = {"layer": calque(m.doc, "CARTOUCHE")}
    m.add_lwpolyline([X(0, 0), X(l, 0), X(l, h), X(0, h)], close=True, dxfattribs=a | {"lineweight": 9, "color": 8})
    m.add_lwpolyline([X(MARGE, MARGE), X(l - MARGE, MARGE), X(l - MARGE, h - MARGE), X(MARGE, h - MARGE)], close=True, dxfattribs=a | {"lineweight": 50})
    cw, ch = CARTOUCHE
    x0, y0 = l - MARGE - cw, MARGE
    fin = a | {"lineweight": 18}
    m.add_lwpolyline([X(x0, y0), X(x0 + cw, y0), X(x0 + cw, y0 + ch), X(x0, y0 + ch)], close=True, dxfattribs=a | {"lineweight": 50})
    for p, q in (((0, 24), (cw, 24)), ((0, 12), (cw, 12)), ((60, 0), (60, 24)), ((100, 0), (100, 24)), ((140, 0), (140, 24))):
        m.add_line(X(x0 + p[0], y0 + p[1]), X(x0 + q[0], y0 + q[1]), fin)
    v = lambda k: str(infos.get(k) or "")  # noqa: E731

    def case(x, y, w, titre, texte, t=3.0):
        ecrire(m, X(x0 + x + 1.2, y0 + y + 8.8), titre, 1.8, n, "CARTOUCHE")
        ecrire(m, X(x0 + x + 1.2, y0 + y + 2.6), texte, min(t, t * (w - 2.4) / max(largeur(texte, t), 0.1)), n)

    ecrire(m, X(x0 + 1.5, y0 + 35), v("titre"), min(4.5, 4.5 * (cw - 3) / max(largeur(v("titre"), 4.5), 0.1)), n, gras=True)
    ecrire(m, X(x0 + 1.5, y0 + 28.5), v("projet"), min(3.2, 3.2 * (cw - 3) / max(largeur(v("projet"), 3.2), 0.1)), n)
    case(0, 12, 60, "Référence du projet", v("reference"))
    case(60, 12, 40, "Plan n°", v("numero"))
    case(100, 12, 40, "Échelle", f"1:{n:g}".replace(".", ","))
    case(140, 12, 40, "Format", format_)
    case(0, 0, 60, "Établi par", v("auteur"))
    case(60, 0, 40, "Date", v("date"))
    case(100, 0, 40, "Révision", v("revision") or "0")
    case(140, 0, 40, "État", v("etat") or "À vérifier")
    m.doc.header["$EXTMIN"], m.doc.header["$EXTMAX"] = (*X(0, 0), 0), (*X(l, h), 0)
    return (*X(MARGE + 5, MARGE + ch + 5), *X(l - MARGE - 5, h - MARGE - 5))


def echelle_pour(l: float, h: float, dispo_l: float, dispo_h: float) -> float:
    """Plus petite échelle normalisée qui fait tenir l × h (mm réels) dans la place disponible (mm papier)."""
    k = max(l / dispo_l, h / dispo_h)
    return next((e for e in ECHELLES if e >= k - 1e-9), ECHELLES[-1])


