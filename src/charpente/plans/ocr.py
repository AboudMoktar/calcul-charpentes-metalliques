"""Reconnaissance des textes d'un plan numérisé, sur le poste et sans réseau.

Modèles PaddleOCR (Apache-2.0) au format ONNX : l'un repère les lignes de texte, l'autre les lit. Une lecture reste une hypothèse :
les textes vont sur un calque à part, avec leur indice de confiance, et ne servent jamais de cotes sans contrôle humain.
"""

from __future__ import annotations

import importlib.util
import math
import sys
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np

from ..domaine.erreurs import DonneesInvalides

CALQUE = "TEXTE RECONNU A VERIFIER"
TUILE, RECOUVREMENT = 1280, 160
SEUIL_PIXEL, SEUIL_BOITE, SEUIL_TEXTE = 0.3, 0.5, 0.6
AGRANDIR = 1.6  # les zones repérées sont plus étroites que le texte
ADMIS = set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789 .,;:!?'\"()[]{}<>=+-*/\\%&@#_|~°±×÷²³≤≥≈ØøΦφαβγδεθλμµσπΩ√∞ÀÂÄÇÉÈÊËÎÏÔÖÙÛÜàâäçéèêëîïôöùûüœŒ€§")


@dataclass
class Texte:
    texte: str
    confiance: float
    centre: tuple[float, float]  # points de l'image, y vers le bas
    largeur: float
    hauteur: float
    angle: float  # degrés, sens trigonométrique vu à l'écran


def dossier_modeles() -> Path | None:
    p = Path(getattr(sys, "_MEIPASS", "")) / "ocr" if getattr(sys, "frozen", False) else None
    if p is None:
        s = importlib.util.find_spec("rapidocr")
        p = Path(next(iter(s.submodule_search_locations))) / "models" if s and s.submodule_search_locations else None
    return p if p and list(p.glob("*det*.onnx")) and list(p.glob("*rec*.onnx")) else None


def disponible() -> bool:
    return importlib.util.find_spec("onnxruntime") is not None and dossier_modeles() is not None


@lru_cache(maxsize=1)
def _modeles():
    d = dossier_modeles()
    if d is None or importlib.util.find_spec("onnxruntime") is None:
        raise DonneesInvalides("La reconnaissance de texte n'est pas installée sur ce poste.")
    import onnxruntime as ort

    if hasattr(ort, "disable_telemetry_events"):
        ort.disable_telemetry_events()  # la version Windows en contient : coupée avant tout usage
    o = ort.SessionOptions()
    o.log_severity_level = 3
    det, rec = (ort.InferenceSession(str(next(iter(sorted(d.glob(f"*{k}*.onnx"))))), o, providers=["CPUExecutionProvider"]) for k in ("det", "rec"))
    car = rec.get_modelmeta().custom_metadata_map["character"].split("\n")
    n = rec.get_outputs()[0].shape[-1]
    table = ["", *car][:n]
    table += [" "] * (n - len(table))  # dernier symbole : l'espace
    ok = np.array([i == 0 or t in ADMIS for i, t in enumerate(table)])
    return det, rec, table, ok


def _boites(proba: np.ndarray) -> list[tuple[float, float, float, float, float]]:
    """(cx, cy, largeur, hauteur, angle en degrés, y vers le bas) des zones de texte : rectangle d'aire minimale de chaque tache."""
    lab, n = _taches(proba > SEUIL_PIXEL)
    r = []
    if not n:
        return r
    ys, xs = np.nonzero(lab)
    k = lab[ys, xs]
    ordre = np.argsort(k, kind="stable")
    for z in np.split(ordre, np.flatnonzero(np.diff(k[ordre])) + 1):
        if len(z) < 12 or proba[ys[z], xs[z]].mean() < SEUIL_BOITE:
            continue
        p = np.stack([xs[z], ys[z]], 1).astype(float)
        meilleur = None
        for a in range(0, 90, 2):
            t = math.radians(a)
            u, v = p @ (math.cos(t), math.sin(t)), p @ (-math.sin(t), math.cos(t))
            w, h = np.ptp(u) + 1, np.ptp(v) + 1
            aire = w * h * (1.0 if a == 0 else 1.03)  # à égalité, une ligne droite est préférée
            if meilleur is None or aire < meilleur[0]:
                meilleur = (aire, a, w, h, (u.min() + u.max()) / 2, (v.min() + v.max()) / 2)
        _, a, w, h, cu, cv = meilleur
        t = math.radians(a)
        plus = w * h * AGRANDIR / (2 * (w + h)) * 2
        c = (cu * math.cos(t) - cv * math.sin(t), cu * math.sin(t) + cv * math.cos(t))
        w, h = w + plus, h + plus
        if min(w, h) >= 6:
            r.append((*c, w, h, float(a)) if w >= h else (*c, h, w, float(a) - 90))
    return r


def _taches(m: np.ndarray) -> tuple[np.ndarray, int]:
    """Composantes connexes (8 voisins), par suites horizontales de pixels et union des suites qui se touchent."""
    h, w = m.shape
    d = np.diff(np.pad(m.astype(np.int8), ((0, 0), (1, 1))), axis=1)
    ly, a = np.nonzero(d == 1)
    _, b = np.nonzero(d == -1)
    n = len(ly)
    pere = list(range(n))

    def racine(i):
        while pere[i] != i:
            pere[i] = pere[pere[i]]
            i = pere[i]
        return i

    debut = np.searchsorted(ly, np.arange(h + 1))
    for y in range(1, h):
        i, j = debut[y - 1], debut[y]
        while i < debut[y] and j < debut[y + 1]:
            if a[i] <= b[j] and a[j] <= b[i]:
                ri, rj = racine(i), racine(j)
                if ri != rj:
                    pere[max(ri, rj)] = min(ri, rj)
            if b[i] < b[j]:
                i += 1
            else:
                j += 1
    r = np.zeros((h, w), np.int32)
    num: dict[int, int] = {}
    for i in range(n):
        r[ly[i], a[i]:b[i]] = num.setdefault(racine(i), len(num) + 1)
    return r, len(num)


def _decouper(im, b, tour: int = 0):
    """Bande de texte redressée, haute de 48 points."""
    from PIL import Image

    cx, cy, w, h, ang = b
    t = math.radians(ang + tour)
    e = h / 48
    W = max(16, min(3200, int(round(w / e))))
    ex, ey = (math.cos(t) * e, math.sin(t) * e), (-math.sin(t) * e, math.cos(t) * e)
    return im.transform((W, 48), Image.Transform.AFFINE, (ex[0], ey[0], cx - ex[0] * W / 2 - ey[0] * 24, ex[1], ey[1], cy - ex[1] * W / 2 - ey[1] * 24), Image.Resampling.BICUBIC, fillcolor=(255, 255, 255))


def _lire(bandes) -> list[tuple[str, float]]:
    _, rec, table, ok = _modeles()
    r: list = [None] * len(bandes)
    ordre = sorted(range(len(bandes)), key=lambda i: bandes[i].width)
    for d in range(0, len(ordre), 8):
        lot = ordre[d:d + 8]
        W = max(bandes[i].width for i in lot)
        x = np.zeros((len(lot), 3, 48, W), np.float32)
        for k, i in enumerate(lot):
            a = np.asarray(bandes[i], np.float32)[:, :, ::-1]
            x[k, :, :, : a.shape[1]] = (a / 127.5 - 1).transpose(2, 0, 1)
        p = rec.run(None, {rec.get_inputs()[0].name: x})[0]
        for k, i in enumerate(lot):
            q = p[k][:, ok]
            j = q.argmax(1)
            v = q[np.arange(len(j)), j]
            vrais = np.flatnonzero(ok)[j]
            garde = (vrais != 0) & np.concatenate([[True], vrais[1:] != vrais[:-1]])
            r[i] = ("".join(table[c] for c in vrais[garde]).strip(), float(v[garde].mean()) if garde.any() else 0.0)
    return r


def reconnaitre(im, avance=None) -> list[Texte]:
    """im : image PIL. Les grandes feuilles sont lues par carreaux qui se recouvrent."""
    det, *_ = _modeles()
    im = im.convert("RGB")
    pas = TUILE - RECOUVREMENT
    carreaux = [(x, y) for y in range(0, max(1, im.height - RECOUVREMENT), pas) for x in range(0, max(1, im.width - RECOUVREMENT), pas)]
    boites = []
    for n, (x, y) in enumerate(carreaux, 1):
        a = np.asarray(im.crop((x, y, min(im.width, x + TUILE), min(im.height, y + TUILE))), np.float32)[:, :, ::-1]
        if a.min() < 200:  # un carreau blanc n'a rien à lire
            h, w = (32 * math.ceil(t / 32) for t in a.shape[:2])
            p = np.ones((1, 3, h, w), np.float32)
            p[0, :, : a.shape[0], : a.shape[1]] = (a / 127.5 - 1).transpose(2, 0, 1)
            pr = det.run(None, {det.get_inputs()[0].name: p})[0][0, 0]
            for b in _boites(pr):
                dedans = lambda c, t0, taille, fin: (c - t0 >= RECOUVREMENT / 2 or t0 == 0) and (c - t0 < taille - RECOUVREMENT / 2 or t0 + taille >= fin)  # noqa: E731
                if dedans(b[0] + x, x, TUILE, im.width) and dedans(b[1] + y, y, TUILE, im.height):
                    boites.append((b[0] + x, b[1] + y, *b[2:]))
        if avance:
            avance(n, len(carreaux) + 1)
    if not boites:
        return []
    # chaque bande est lue dans les deux sens de lecture possibles ; la plus sûre l'emporte. Un texte presque carré est aussi essayé debout.
    essais = [(i, t) for i, b in enumerate(boites) for t in ((0, 180) if b[2] > 1.4 * b[3] else (0, 90, 180, 270))]
    def bande(i, t):
        cx, cy, w, h, a = boites[i]
        return _decouper(im, (cx, cy, h, w, a) if t in (90, 270) else boites[i], t)

    lus = _lire([bande(i, t) for i, t in essais])
    mieux: dict[int, tuple] = {}
    for (i, t), (s, c) in zip(essais, lus, strict=True):
        ang = (-(boites[i][4] + t) + 180) % 360 - 180
        c += 0.02 if -91 < ang <= 91 else 0  # les plans se lisent d'en bas ou de droite
        if s and (i not in mieux or c > mieux[i][1]):
            mieux[i] = (s, c, ang, t)
    r = []
    for i, (s, c, ang, t) in sorted(mieux.items()):
        c = min(1.0, c - (0.02 if -91 < ang <= 91 else 0))
        if c >= SEUIL_TEXTE and any(z.isalnum() for z in s):
            cx, cy, w, h, _ = boites[i]
            r.append(Texte(s, c, (cx, cy), *((h, w) if t in (90, 270) else (w, h)), ang))
    if avance:
        avance(1, 1)
    return r


def ecrire(doc, textes: list[Texte], largeur_px: int, hauteur_px: int, largeur_mm: float) -> int:
    """Pose les textes lus sur leur calque, à l'échelle du dessin où l'image occupe largeur_mm."""
    from ezdxf.enums import TextEntityAlignment

    if CALQUE not in doc.layers:
        doc.layers.add(CALQUE, color=6)
    e, m = largeur_mm / largeur_px, doc.modelspace()
    for t in textes:
        x = m.add_text(t.texte, height=max(0.1, t.hauteur * 0.62 * e), rotation=t.angle, dxfattribs={"layer": CALQUE})
        x.set_placement((t.centre[0] * e, (hauteur_px - t.centre[1]) * e), align=TextEntityAlignment.MIDDLE_CENTER)
    return len(textes)
