"""Écran Plaques : platine, tôle ou plancher calculé par éléments finis. Outil d'étude, sans lien automatique avec la structure."""

from __future__ import annotations

import math

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen
from PySide6.QtWidgets import QFormLayout, QLineEdit, QPlainTextEdit, QSplitter, QToolTip, QWidget

from ...domaine.erreurs import DonneesInvalides
from ...rapports.donnees import nombre_fr
from ...structure.plaques import APPUIS, BORDS, NON_TRAITE, ChargePlaque, Ouverture, Plaque, calculer
from ..composants import Page, bloc, bouton, defilant, ecrire_nombre, libelle, ligne, lire_nombre, liste, tenter

CHAMPS = {"Flèche w (mm)": "w", "Von Mises (MPa)": "vm", "Moment mx (kN.m/m)": "mx", "Moment my (kN.m/m)": "my", "Moment mxy (kN.m/m)": "mxy", "Effort nx (kN/m)": "nx", "Effort ny (kN/m)": "ny", "Effort nxy (kN/m)": "nxy"}
# Palette divergente bleu, gris clair, orangé ; séquentielle pour les grandeurs positives.
DIV = np.array([[33, 82, 133], [109, 158, 201], [236, 238, 240], [231, 154, 109], [163, 58, 22]], float)
SEQ = np.array([[240, 243, 245], [201, 214, 224], [231, 178, 134], [205, 98, 50], [122, 34, 12]], float)


class Carte(QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumSize(360, 260)
        self.setMouseTracking(True)
        self.v = None

    def montrer(self, r, p, titre, v, noeuds):
        self.r, self.p, self.titre, self.v, self.noeuds = r, p, titre, v, noeuds
        m = np.nanmax(np.abs(v)) or 1.0
        self.signe = np.nanmin(v) < -1e-6 * m
        self.max = float(m)
        # image régulière : la grille de calcul ne l'est pas toujours
        nx, ny = 480, max(2, int(480 * p.H / p.L))
        X, Y = (np.arange(nx) + 0.5) * p.L / nx, (np.arange(ny) + 0.5) * p.H / ny
        i, j = np.clip(np.searchsorted(r.x, X) - 1, 0, len(r.x) - 2), np.clip(np.searchsorted(r.y, Y) - 1, 0, len(r.y) - 2)
        if noeuds:
            s, t = (X - r.x[i]) / np.diff(r.x)[i], ((Y - r.y[j]) / np.diff(r.y)[j])[:, None]
            g = (v[np.ix_(j, i)] * (1 - s) + v[np.ix_(j, i + 1)] * s) * (1 - t) + (v[np.ix_(j + 1, i)] * (1 - s) + v[np.ix_(j + 1, i + 1)] * s) * t
        else:
            g = v[np.ix_(j, i)]
        g = np.where(r.plein[np.ix_(j, i)], g, np.nan)
        k = (g / m + 1) / 2 if self.signe else g / m
        im = self._couleurs(np.nan_to_num(k))
        im[np.isnan(g)] = 255
        self.im = np.ascontiguousarray(im[::-1].astype(np.uint8))
        self.image = QImage(self.im.data, nx, ny, nx * 3, QImage.Format.Format_RGB888)
        self.g = g
        self.update()

    def _couleurs(self, k):
        c = DIV if self.signe else SEQ
        z = np.clip(k, 0, 1) * (len(c) - 1)
        i = np.minimum(z.astype(int), len(c) - 2)
        return c[i] + (c[i + 1] - c[i]) * (z - i)[..., None]

    def _cadre(self) -> QRectF:
        d = 20
        l, h = self.width() - 2 * d - 90, self.height() - 2 * d - 24
        k = min(l / self.p.L, h / self.p.H)
        w, z = self.p.L * k, self.p.H * k
        return QRectF(d + (l - w) / 2, d + 24 + (h - z) / 2, w, z)

    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("white"))
        if self.v is None:
            p.setPen(QColor("#4C6070"))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Renseignez la plaque puis lancez le calcul.")
            return
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        c = self._cadre()
        p.drawImage(c, self.image)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        for b, (x0, y0, x1, y1) in {"gauche": (c.left(), c.top(), c.left(), c.bottom()), "droite": (c.right(), c.top(), c.right(), c.bottom()), "bas": (c.left(), c.bottom(), c.right(), c.bottom()),
                                    "haut": (c.left(), c.top(), c.right(), c.top())}.items():
            g = self.p.bords.get(b, "libre")
            p.setPen(QPen(QColor("#1D2A35"), {"libre": 1, "appuye": 2, "encastre": 5}[g], Qt.PenStyle.DashLine if g == "appuye" else Qt.PenStyle.SolidLine))
            p.drawLine(QPointF(x0, y0), QPointF(x1, y1))
        p.setPen(QColor("#1D2A35"))
        p.setFont(QFont("Segoe UI", 10))
        p.drawText(QPointF(20, 26), self.titre)
        x, y, h = self.width() - 92, c.top(), max(c.height(), 120)
        for i in range(int(h)):
            k = 1 - i / h
            p.setPen(QColor(*(int(v) for v in self._couleurs(np.array([k]))[0])))
            p.drawLine(QPointF(x, y + i), QPointF(x + 14, y + i))
        p.setPen(QColor("#4C6070"))
        p.setFont(QFont("Segoe UI", 8))
        for k in (1, 0.5, 0):
            v = self.max * (2 * k - 1) if self.signe else self.max * k
            p.drawText(QPointF(x + 19, y + (1 - k) * h + 4), nombre_fr(v, 3))

    def mouseMoveEvent(self, e):
        if self.v is None:
            return
        c = self._cadre()
        if c.contains(e.position()):
            x, y = (e.position().x() - c.left()) / c.width() * self.p.L, (c.bottom() - e.position().y()) / c.height() * self.p.H
            j, i = min(int(y / self.p.H * self.g.shape[0]), self.g.shape[0] - 1), min(int(x / self.p.L * self.g.shape[1]), self.g.shape[1] - 1)
            v = self.g[j, i]
            QToolTip.showText(e.globalPosition().toPoint(), f"x {x:.0f}  y {y:.0f} mm\n" + ("Ouverture" if math.isnan(v) else nombre_fr(float(v), 4)), self)


def _lignes(t: str, n: tuple[int, ...], quoi: str) -> list[list[float]]:
    r = []
    for li in t.splitlines():
        if li.strip():
            v = [lire_nombre(x, quoi) for x in li.split(";")]
            if len(v) not in n or None in v:
                raise DonneesInvalides(f"{quoi} : ligne « {li.strip()} » incomplète.")
            r.append(v)
    return r


class PagePlaques(Page):
    titre = "Plaques"
    soustitre = "Éléments finis de plaque : flexion, efforts dans le plan, voilement élastique. Rien n'est repris de la structure ni enregistré dans le projet."

    def construire(self):
        self.actions.addWidget(bouton("Calculer", self.calculer, "principal"))
        s = QSplitter(Qt.Orientation.Horizontal)
        s.setHandleWidth(12)
        s.setChildrenCollapsible(False)
        z = QWidget()
        f = QFormLayout(z)
        f.setContentsMargins(0, 0, 8, 0)
        f.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        f.setVerticalSpacing(7)
        self.c = {}
        for k, n, v in (("L", "Longueur x (mm)", 1000), ("H", "Hauteur y (mm)", 1000), ("t", "Épaisseur (mm)", 10), ("E", "Module E (MPa)", 210000), ("nu", "Poisson", 0.3), ("maille", "Maille (mm), 0 : auto", 0)):
            self.c[k] = QLineEdit(ecrire_nombre(v))
            f.addRow(n, self.c[k])
        self.b = {}
        for b in BORDS:
            self.b[b] = liste([(v, k) for k, v in APPUIS.items()], "appuye")
            f.addRow(f"Bord {b}", self.b[b])
        self.q = QLineEdit("10")
        f.addRow("Pression (kN/m²)", self.q)
        self.zones, self.pts, self.appuis, self.trous = (QPlainTextEdit() for _ in range(4))
        for w, n, a in ((self.zones, "Pressions locales", "x0 ; y0 ; x1 ; y1 ; kN/m²"), (self.pts, "Charges ponctuelles", "x ; y ; kN"), (self.appuis, "Appuis ponctuels", "x ; y"), (self.trous, "Ouvertures", "x0 ; y0 ; x1 ; y1")):
            w.setFixedHeight(46)
            w.setPlaceholderText(a + ", une par ligne, en mm")
            f.addRow(n, w)
        self.eff = {}
        for b in BORDS:
            n_, t_ = QLineEdit("0"), QLineEdit("0")
            n_.setToolTip("Effort normal au bord, traction positive")
            t_.setToolTip("Effort tangent au bord")
            n_.setMinimumWidth(50)
            t_.setMinimumWidth(50)
            self.eff[b] = (n_, t_)
            w = QWidget()
            w.setLayout(ligne(n_, t_, etirer_fin=False))
            f.addRow(f"Efforts, {b} (kN/m)", w)
        self.tenu = liste([("Aucun, efforts équilibrés", ""), *((f"Bord {b} tenu", b) for b in BORDS)])
        f.addRow("Tenue dans le plan", self.tenu)
        g, _ = bloc("Données", defilant(z))
        s.addWidget(g)
        self.carte = Carte()
        self.champ = liste(list(CHAMPS.items()), "vm")
        self.champ.currentIndexChanged.connect(lambda _: self._montrer())
        self.res = libelle("", "info")
        self.res.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        d, v = bloc("Résultats", ligne(self.champ, libelle("Efforts de bord : normal, puis tangent. Traction positive.", "note", False)), self.carte, self.res)
        v.setStretch(2, 1)
        s.addWidget(d)
        s.setSizes([430, 720])
        self.corps_l.addWidget(s, 1)
        self.r = None

    def lire(self) -> Plaque:
        k = {n: lire_nombre(w.text(), n) for n, w in self.c.items()}
        if None in [k[x] for x in ("L", "H", "t", "E", "nu")]:
            raise DonneesInvalides("Dimensions, épaisseur, module et coefficient de Poisson sont obligatoires.")
        ch = []
        if q := lire_nombre(self.q.text(), "Pression"):
            ch.append(ChargePlaque("surface", q / 1000))
        ch += [ChargePlaque("surface", v[4] / 1000, *v[:4]) for v in _lignes(self.zones.toPlainText(), (5,), "Pressions locales")]
        ch += [ChargePlaque("point", v[2] * 1000, v[0], v[1]) for v in _lignes(self.pts.toPlainText(), (3,), "Charges ponctuelles")]
        for b, (n, t) in self.eff.items():
            x, y = lire_nombre(n.text(), "Effort normal") or 0, lire_nombre(t.text(), "Effort tangent") or 0
            if x or y:
                ch.append(ChargePlaque("bord", bord=b, n=x, t=y))
        te = self.tenu.currentData()
        return Plaque(k["L"], k["H"], k["t"], k["E"], k["nu"], {b: w.currentData() for b, w in self.b.items()}, {te: "xy"} if te else {},
                      [Ouverture(*v) for v in _lignes(self.trous.toPlainText(), (4,), "Ouvertures")], [tuple(v) for v in _lignes(self.appuis.toPlainText(), (2,), "Appuis ponctuels")], ch, k["maille"] or 0.0)

    @tenter
    def calculer(self):
        p = self.lire()

        def fini(r):
            self.p, self.r = p, r
            self._montrer()
            f = lambda v, n=4: nombre_fr(float(v), n)  # noqa: E731
            t = []
            if r.charge or np.nanmax(np.abs(r.w)) > 0:
                t.append(f"Flèche maximale {f(np.nanmax(np.abs(r.w)))} mm. Charge {f(r.charge / 1000)} kN, réactions {f(r.reaction / 1000)} kN.")
            t.append(f"Von Mises maximal {f(np.nanmax(r.vm))} MPa au centre des éléments, sur la face la plus sollicitée. Moments extrêmes : mx {f(np.nanmin(r.m[..., 0]) / 1000)} à {f(np.nanmax(r.m[..., 0]) / 1000)}, "
                     f"my {f(np.nanmin(r.m[..., 1]) / 1000)} à {f(np.nanmax(r.m[..., 1]) / 1000)} kN.m/m.")
            if r.voilement:
                t.append("Voilement élastique : multiplicateurs critiques des efforts dans le plan " + " ; ".join(f(x) for x in r.voilement) + ".")
            elif any(c.genre == "bord" for c in p.charges):
                t.append("Aucun voilement : la plaque n'est comprimée dans aucune direction.")
            t += r.avertissements + [f"{int(r.plein.sum())} éléments. Non traité : " + ", ".join(NON_TRAITE) + "."]
            self.res.setText("\n".join(t))

        self.f.lancer("Calcul de la plaque", lambda _: calculer(p, 3 if any(c.genre == "bord" for c in p.charges) else 0), fini)

    def _montrer(self):
        if self.r is None:
            return
        k, r = self.champ.currentData(), self.r
        v, noeuds = {"w": (r.w, True), "vm": (r.vm, False), "mx": (r.m[..., 0] / 1000, False), "my": (r.m[..., 1] / 1000, False), "mxy": (r.m[..., 2] / 1000, False), "nx": (r.n[..., 0], False), "ny": (r.n[..., 1], False), "nxy": (r.n[..., 2], False)}[k]
        self.carte.montrer(r, self.p, self.champ.currentText(), v, noeuds)
