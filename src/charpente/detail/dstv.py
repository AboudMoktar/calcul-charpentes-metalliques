"""Fichiers de fabrication DSTV (NC1) : plats percés et profilés, un fichier par repère.

Le format vient de la norme de fait du Deutscher Stahlbau-Verband (« Standard description for steel structure pieces for the numerical controls », 7e édition, juillet 1998). Son texte publié (lettres des
faces, blocs, cotes) a été lu ; ses figures, non. Le repère des vues est celui qu'un lecteur libre tire de la page 7 de cette édition (peter-marien/Dstv-viewer) et qu'un second emploie aussi pour les semelles
(azwsd/OpenSteel) :
- x va du début à la fin de la pièce, y du dessous (u) vers le dessus (o), z de l'arrière (h) vers l'avant (v), repère direct ;
- âme (v, h) : y compté depuis le bord inférieur ; semelles (o, u) : y compté depuis l'arrière ;
- U : âme à l'arrière ; cornière : une aile à l'arrière, l'autre en bas ; tube : quatre faces.
Jusqu'à la 0.14.0, une semelle percée d'un seul côté de l'âme était refusée, faute de ce repère. Chaque fichier est relu et comparé à la pièce avant d'être rendu.

Aucune compatibilité avec une machine n'est déclarée : un fichier produit n'est pas un fichier essayé. Un essai sur la vôtre, avec une pièce sans valeur, est indispensable.
"""

from __future__ import annotations

import math
import re
from collections import defaultdict
from dataclasses import dataclass, field

import numpy as np

from ..domaine.erreurs import DonneesInvalides
from .pieces import PLATS, PROFILES, ModeleDetail, Piece, _points

CODES = {"I": "I", "IPN": "I", "PRS": "I", "U": "U", "UPN": "U", "L": "L", "RHS": "M", "CHS": "RO", "ROND": "RU"}
TOLERANCE = 0.02  # mm, à la relecture
AVERTISSEMENT = "Fichiers NC1 relus et comparés à la maquette, jamais essayés sur une machine. Contrôlez une pièce d'essai avant toute fabrication."


@dataclass
class Fichier:
    repere: str
    quantite: int
    designation: str
    texte: str = ""
    refus: str = ""

    @property
    def nom(self) -> str:
        return re.sub(r"[^A-Za-z0-9_-]", "_", self.repere) + ".nc1"


@dataclass
class Lecture:
    """Contenu relu d'un fichier : en-tête, trous (face, x, y, d), contours (face, points)."""

    entete: list[str] = field(default_factory=list)
    trous: list[tuple[str, float, float, float]] = field(default_factory=list)
    contours: list[tuple[str, list[tuple[float, float]]]] = field(default_factory=list)
    interieurs: list[tuple[str, list[tuple[float, float]]]] = field(default_factory=list)
    ignores: list[str] = field(default_factory=list)  # blocs non repris

    def nombre(self, rang: int) -> float:
        return float(self.entete[rang].split(",")[0])


ENTETE = ("affaire", "plan", "phase", "repère", "nuance", "quantité", "profil", "code", "longueur", "hauteur", "largeur", "épaisseur de semelle", "épaisseur d'âme", "rayon", "masse par mètre",
          "surface à peindre", "coupe d'âme, début", "coupe d'âme, fin", "coupe de semelle, début", "coupe de semelle, fin", "texte 1", "texte 2", "texte 3", "texte 4")


def _ascii(t: str, n: int = 60) -> str:
    import unicodedata

    return "".join(c for c in unicodedata.normalize("NFKD", t.replace("×", "x")) if 32 <= ord(c) < 127)[:n].strip()


# section de la pièce → repère du format : (y vers l'arrière, z vers le haut). Des rotations seulement, jamais un miroir
_TOURS = {"L": np.array([[0.0, -1.0], [1.0, 0.0]]), "U": -np.eye(2), "UPN": -np.eye(2)}


def _description(p: Piece) -> tuple[list, list, list]:
    """(dimensions de l'en-tête, trous, contours) d'une pièce, dans les vues du format."""
    c = p.corps[0]
    if p.genre in PLATS:
        coins, trous = _points(p)
        if any(s[0] != "L" for s in c.boucles[0]):
            raise DonneesInvalides("contour courbe non pris en charge")
        g, t = coins.min(0), p.dimensions["t"]
        L, H = np.ptp(coins, axis=0)
        aire = _aire_polygone(coins)
        q = coins if aire > 0 else coins[::-1]
        contour = [tuple(v) for v in (q - g).tolist()]
        return ["B", L, H, t, t, t, 0.0, H * t * 7.85e-3, 2 * (H + t) / 1000], sorted(("v", y - g[0], z - g[1], d) for y, z, d in trous.tolist()), [("v", [*contour, contour[0]])]
    d, forme = p.dimensions, p.forme
    if forme not in CODES:
        raise DonneesInvalides("forme de section sans code DSTV")
    Q = _TOURS.get(forme, np.eye(2))
    sec = np.vstack([b for k in p.corps for b in k.points()]) @ Q.T  # (arrière, haut)
    (y0, z0), (y1, z1) = sec.min(0), sec.max(0)
    h, b = float(z1 - z0), float(y1 - y0)
    plans = [[(k.debut[0], *(Q @ k.debut[1:])), (k.fin[0], *(Q @ k.fin[1:]))] for k in p.corps]
    biais = any(abs(v) > 1e-6 for q in plans for pl in q for v in pl[1:])
    ronde = forme in ("CHS", "ROND")
    if ronde and (biais or p.percages):
        raise DonneesInvalides("coupe biaise ou perçage sur une section ronde : développement non programmé")
    debut = lambda y, z: max(q[0][0] + q[0][1] * y + q[0][2] * z for q in plans)  # noqa: E731 — la matière commence après tous les plans du début
    fin = lambda y, z: min(q[1][0] + q[1][1] * y + q[1][2] * z for q in plans)  # noqa: E731
    # faces : (nom, abscisse de face s → point (y, z) de la section, largeur)
    haut_, bas_ = ("o", lambda s: (y1 - s, z1), b), ("u", lambda s: (y1 - s, z0), b)
    faces = {"RHS": [("v", lambda s: (y0, z0 + s), h), ("h", lambda s: (y1, z0 + s), h), haut_, bas_], "L": [("v", lambda s: (y1, z0 + s), h), bas_], "U": [("v", lambda s: (y1, z0 + s), h), haut_, bas_]}
    faces = faces.get("U" if forme == "UPN" else forme, [("v", lambda s: (0.0, z0 + s), h), haut_, bas_])
    x0 = min(debut(*f(s)) for _, f, w in faces for s in (0.0, w))
    L = max(fin(*f(s)) for _, f, w in faces for s in (0.0, w / 2, w)) - x0
    contours = []
    if biais:
        for nom, f, w in faces:
            ss = [0.0, w / 2, w] if len(plans) > 1 else [0.0, w]
            g_, d_ = [(debut(*f(s)) - x0, s) for s in ss], [(fin(*f(s)) - x0, s) for s in ss]
            pts = [g_[0], *d_, *reversed(g_[1:]), g_[0]]
            garde = [q for i, q in enumerate(pts[:-1]) if i == 0 or not _aligne(pts[i - 1], q, pts[i + 1])]
            contours.append((nom, [*garde, garde[0]]))
    trous = []
    for t in p.percages:
        cy, cz = Q @ np.array(t.centre[1:], float)
        ay, az = np.abs(Q @ np.array(t.axe[1:], float))
        if ay > 0.999:
            trous.append(("h" if forme == "RHS" and cy > (y0 + y1) / 2 else "v", t.centre[0] - x0, cz - z0, t.d))
        elif az > 0.999:
            trous.append(("o" if forme != "L" and cz > (z0 + z1) / 2 else "u", t.centre[0] - x0, y1 - cy, t.d))
        else:
            raise DonneesInvalides("un trou n'est perpendiculaire à aucune face")
    tf, tw = float(d.get("tf") or d.get("t") or 0), float(d.get("tw") or d.get("t") or 0)
    return [CODES[forme], L, h, b, tf, tw, float(d.get("r") or 0), float(p.masse_m or p.A * 7.85e-3), 0.0], sorted(trous), contours


def _aligne(a, b, c) -> bool:
    return abs((b[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (b[1] - a[1])) < 1e-6 * max(1.0, math.dist(a, c)) and math.dist(a, b) + math.dist(b, c) < math.dist(a, c) + 1e-6


def _aire_polygone(q: np.ndarray) -> float:
    x, y = q[:, 0], q[:, 1]
    return float((x * np.roll(y, -1) - np.roll(x, -1) * y).sum() / 2)


def ecrire(p: Piece, quantite: int = 1, affaire: str = "", plan: str = "", phase: str = "", peinture: float = 0.0, marque: str = "") -> str:
    """Texte NC1 d'une pièce, relu et comparé. marque : révision du modèle dont il vient, en commentaire. DonneesInvalides si une donnée dépend d'une convention non établie."""
    (code, L, h, b, tf, tw, r, masse, peint), trous, contours = _description(p)
    n = lambda v, k=2: f"{v + 0.0:11.{k}f}"  # noqa: E731
    l_ = ["ST", f"** {_ascii(p.repere)}.nc1", *([f"** {_ascii(marque, 76)}"] if marque else []), *(f"  {_ascii(t) or '-'}" for t in (affaire, plan, phase, p.repere, p.materiau)), f"  {int(quantite)}", f"  {_ascii(p.designation) or '-'}", f"  {code}",
          *(n(v) for v in (L, h, b, tf, tw, r)), n(masse, 3), n(peinture or peint, 3), *(n(0.0, 3) for _ in range(4)), "", "", "", ""]
    if trous:
        l_ += ["BO", *(f"  {f} {x:10.2f}u{y + 0.0:10.2f}{d:10.2f}{0:10.2f}" for f, x, y, d in trous)]
    for f, pts in contours:
        l_ += ["AK", *(f"  {f} {x + 0.0:10.2f}u{y + 0.0:10.2f}{0:10.2f}" for x, y in pts)]
    texte = "\r\n".join([*l_, "EN", ""])
    controler(p, texte)
    return texte


def lire(texte: str) -> Lecture:
    """Relit un fichier NC1 : en-tête, trous ronds et contours. Les blocs non repris sont nommés dans `ignores`."""
    lignes = texte.replace("\r\n", "\n").split("\n")
    if not lignes or lignes[0].strip() != "ST":
        raise DonneesInvalides("Ce fichier ne commence pas par le bloc ST d'un fichier DSTV.")
    r, i = Lecture(), 1
    while i < len(lignes) and len(r.entete) < len(ENTETE):
        if re.fullmatch(r"(BO|SI|AK|IK|PU|KO|SC|KA|EN|PR|UE|[EBSAIPK]\d)\s*", lignes[i]):
            break
        if not lignes[i].startswith("**"):
            r.entete.append(lignes[i].strip())
        i += 1
    bloc, face, fini = "", "v", False
    for s in lignes[i:]:
        t = s.strip()
        if re.fullmatch(r"[A-Z][A-Z0-9]", t) and not s.startswith("  "):
            bloc, face, fini = t, "v", t == "EN"
            if bloc in ("AK", "IK"):
                (r.contours if bloc == "AK" else r.interieurs).append(("", []))
            elif bloc not in ("BO", "EN") and bloc not in r.ignores:
                r.ignores.append(bloc)
            continue
        if not t or t.startswith("**") or bloc not in ("BO", "AK", "IK"):
            continue
        if (m := re.match(r"([vouh])\s", t)):
            face, t = m.group(1), t[1:]
        v = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", t)]
        if bloc == "BO":
            r.trous.append((face, v[0], v[1], v[2]))
        else:
            liste = r.contours if bloc == "AK" else r.interieurs
            liste[-1] = (face, [*liste[-1][1], (v[0], v[1])])
    if not fini:
        raise DonneesInvalides("Fichier DSTV incomplet : le bloc EN manque.")
    return r


def controler(p: Piece, texte: str) -> None:
    """Relit le fichier et le compare à la pièce : dimensions, trous, contours, et position de chaque trou dans la matière."""
    (code, L, h, b, tf, tw, *_), trous, contours = _description(p)
    r = lire(texte)
    ecart = lambda a, b_: abs(a - b_) > TOLERANCE  # noqa: E731
    if len(r.entete) != len(ENTETE) or r.entete[7] != code or any(ecart(r.nombre(8 + k), v) for k, v in enumerate((L, h, b, tf, tw))):
        raise DonneesInvalides(f"{p.repere} : l'en-tête NC1 relu diffère de la pièce.")
    if len(r.trous) != len(trous) or any(a[0] != c[0] or any(ecart(x, y) for x, y in zip(a[1:], c[1:], strict=True)) for a, c in zip(r.trous, trous, strict=True)):
        raise DonneesInvalides(f"{p.repere} : les trous relus diffèrent de la pièce.")
    if [f for f, _ in r.contours] != [f for f, _ in contours] or any(len(a) != len(c) or any(math.dist(x, y) > TOLERANCE for x, y in zip(a, c, strict=True)) for (_, a), (_, c) in zip(r.contours, contours, strict=True)):
        raise DonneesInvalides(f"{p.repere} : le contour relu diffère de la pièce.")
    for f, x, y, d in r.trous:
        largeur = h if f in "vh" else b
        if not (d / 2 <= x <= L - d / 2 and d / 2 <= y <= largeur - d / 2):
            raise DonneesInvalides(f"{p.repere} : un trou déborde de la face {f}.")


def fichiers(d: ModeleDetail, affaire: str = "", phase: str = "", marque: str = "") -> list[Fichier]:
    """Un fichier par repère, avec sa quantité. Une pièce refusée figure dans la liste avec sa raison."""
    groupes: dict[str, list[Piece]] = defaultdict(list)
    for p in d.pieces:
        if p.genre in PROFILES + PLATS and p.repere:
            groupes[p.repere].append(p)
    r = []
    for k, ps in sorted(groupes.items(), key=lambda x: (re.sub(r"\d", "", x[0]), int(re.sub(r"\D", "", x[0]) or 0))):
        f = Fichier(k, len(ps), ps[0].designation)
        try:
            f.texte = ecrire(ps[0], len(ps), affaire, k, phase, marque=marque)
        except DonneesInvalides as e:
            f.refus = str(e)
        r.append(f)
    return r


def enregistrer(fs: list[Fichier], dossier, marque: str = "") -> int:
    """Écrit les fichiers et un relevé, refus compris. Rend le nombre de fichiers NC1."""
    dossier.mkdir(parents=True, exist_ok=True)
    n = 0
    for f in fs:
        if f.texte:
            (dossier / f.nom).write_bytes(f.texte.encode("ascii"))
            n += 1
    releve = [AVERTISSEMENT, *([marque + "."] if marque else []), "", f"{n} repère(s) écrit(s) sur {len(fs)}.", ""]
    releve += [f"{f.repere} ; {f.quantite} ; {f.designation} ; " + (f.nom if f.texte else f"NON ÉCRIT : {f.refus}") for f in fs]
    (dossier / "releve.txt").write_text("\n".join(releve), encoding="utf-8-sig")
    return n
