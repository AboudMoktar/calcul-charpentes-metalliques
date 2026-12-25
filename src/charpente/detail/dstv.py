"""Fichiers de fabrication DSTV (NC1) : plats percés et profilés, un fichier par repère.

Le format vient de la norme de fait du Deutscher Stahlbau-Verband. Je n'en ai pas le texte : l'ordre de l'en-tête, les blocs BO, AK, IK et l'origine des cotes sont ceux que montrent
des fichiers publics produits par d'autres logiciels. D'où deux règles :
- ce qui dépend d'une convention que ces fichiers ne tranchent pas (sens d'une face vue de dessous ou de l'arrière, cornière percée, coupe hors du plan de l'âme) n'est pas écrit : la pièce est
  refusée, avec la raison ;
- chaque fichier est relu et comparé à la pièce avant d'être rendu.

Aucune compatibilité avec une machine n'est déclarée : un essai sur la vôtre, avec une pièce sans valeur, est indispensable.

Vues : v, l'âme vue de face, x vers la droite depuis le début de la pièce, y vers le haut depuis le bord inférieur (suffixe u) ; o et u, semelles supérieure et inférieure.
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


def _trous(p: Piece, x0: float, h: float, b: float) -> list[tuple[str, float, float, float]]:
    """Trous d'un profilé, par face. Une semelle n'est acceptée que si son perçage est symétrique par rapport à l'âme : l'ordonnée ne dépend alors d'aucune convention de vue."""
    r, ailes = [], defaultdict(list)
    for t in p.percages:
        c, a = np.array(t.centre), np.abs(t.axe)
        if a[1] > 0.999:
            r.append(("v", c[0] - x0, c[2] + h / 2, t.d))
        elif a[2] > 0.999:
            ailes["o" if c[2] > 0 else "u"].append((c[0] - x0, c[1], t.d))
        else:
            raise DonneesInvalides("un trou n'est perpendiculaire ni à l'âme ni aux semelles")
    for face, ts in ailes.items():
        for x, y, d in ts:
            if not any(abs(x - x_) < 0.5 and abs(y + y_) < 0.5 and abs(d - d_) < 0.1 for x_, y_, d_ in ts):
                raise DonneesInvalides("perçage de semelle dissymétrique : le sens de cette vue n'est pas établi")
            r.append((face, x, y + b / 2, d))
    return sorted(r)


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
    h, b = float(d.get("h") or d.get("d") or 0), float(d.get("b") or d.get("d") or 0)
    if abs(c.debut[1]) > 1e-6 or abs(c.fin[1]) > 1e-6:
        raise DonneesInvalides("coupe biaise hors du plan de l'âme")
    biais = abs(c.debut[2]) > 1e-6 or abs(c.fin[2]) > 1e-6
    if (biais or p.percages) and forme not in ("I", "IPN", "PRS"):
        raise DonneesInvalides("coupe biaise ou perçage sur une section autre qu'un I : le sens des vues n'est pas établi")
    x = lambda pl, z: pl[0] + pl[2] * z  # noqa: E731
    x0 = min(x(c.debut, -h / 2), x(c.debut, h / 2))
    L = max(x(c.fin, -h / 2), x(c.fin, h / 2)) - x0
    contours = []
    if biais:
        bas, haut = [(x(pl, -h / 2) - x0, x(pl, h / 2) - x0) for pl in (c.debut, c.fin)], None
        (b0, h0), (b1, h1) = bas
        haut = [("v", [(b0, 0.0), (b1, 0.0), (h1, h), (h0, h), (b0, 0.0)]), ("o", [(h0, 0.0), (h1, 0.0), (h1, b), (h0, b), (h0, 0.0)]), ("u", [(b0, 0.0), (b1, 0.0), (b1, b), (b0, b), (b0, 0.0)])]
        contours = haut
    tf, tw = float(d.get("tf") or d.get("t") or 0), float(d.get("tw") or d.get("t") or 0)
    return [CODES[forme], L, h, b, tf, tw, float(d.get("r") or 0), float(p.masse_m or p.A * 7.85e-3), 0.0], _trous(p, x0, h, b), contours


def _aire_polygone(q: np.ndarray) -> float:
    x, y = q[:, 0], q[:, 1]
    return float((x * np.roll(y, -1) - np.roll(x, -1) * y).sum() / 2)


def ecrire(p: Piece, quantite: int = 1, affaire: str = "", plan: str = "", phase: str = "", peinture: float = 0.0) -> str:
    """Texte NC1 d'une pièce, relu et comparé. DonneesInvalides si une donnée dépend d'une convention non établie."""
    (code, L, h, b, tf, tw, r, masse, peint), trous, contours = _description(p)
    n = lambda v, k=2: f"{v + 0.0:11.{k}f}"  # noqa: E731
    l_ = ["ST", f"** {_ascii(p.repere)}.nc1", *(f"  {_ascii(t) or '-'}" for t in (affaire, plan, phase, p.repere, p.materiau)), f"  {int(quantite)}", f"  {_ascii(p.designation) or '-'}", f"  {code}",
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
        largeur = h if f == "v" else b
        if not (d / 2 <= x <= L - d / 2 and d / 2 <= y <= largeur - d / 2):
            raise DonneesInvalides(f"{p.repere} : un trou déborde de la face {f}.")


def fichiers(d: ModeleDetail, affaire: str = "", phase: str = "") -> list[Fichier]:
    """Un fichier par repère, avec sa quantité. Une pièce refusée figure dans la liste avec sa raison."""
    groupes: dict[str, list[Piece]] = defaultdict(list)
    for p in d.pieces:
        if p.genre in PROFILES + PLATS and p.repere:
            groupes[p.repere].append(p)
    r = []
    for k, ps in sorted(groupes.items(), key=lambda x: (re.sub(r"\d", "", x[0]), int(re.sub(r"\D", "", x[0]) or 0))):
        f = Fichier(k, len(ps), ps[0].designation)
        try:
            f.texte = ecrire(ps[0], len(ps), affaire, k, phase)
        except DonneesInvalides as e:
            f.refus = str(e)
        r.append(f)
    return r


def enregistrer(fs: list[Fichier], dossier) -> int:
    """Écrit les fichiers et un relevé, refus compris. Rend le nombre de fichiers NC1."""
    dossier.mkdir(parents=True, exist_ok=True)
    n = 0
    for f in fs:
        if f.texte:
            (dossier / f.nom).write_bytes(f.texte.encode("ascii"))
            n += 1
    releve = [AVERTISSEMENT, "", f"{n} repère(s) écrit(s) sur {len(fs)}.", ""]
    releve += [f"{f.repere} ; {f.quantite} ; {f.designation} ; " + (f.nom if f.texte else f"NON ÉCRIT : {f.refus}") for f in fs]
    (dossier / "releve.txt").write_text("\n".join(releve), encoding="utf-8-sig")
    return n
