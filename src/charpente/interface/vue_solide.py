"""Vue des pièces solides : orbite, sélection, coupe, masquage par genre. Elle montre le modèle de détail ; elle ne le modifie pas."""

from __future__ import annotations

import math

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget

from ..detail.maillage import maillage
from ..detail.pieces import BOULONS, PLATS, PROFILES, SOUDURES, ModeleDetail
from .rendu_gl import RenduGL, RenduIndisponible
from .style import ACIER, ENCRE, MINIUM
from .vue3d import VUES

TEINTES = {"Poteau": "#7C93A6", "Poutre": "#8FA5B5", "Arbalétrier": "#8FA5B5", "Panne": "#B3BEC6", "Lisse": "#B3BEC6", "Contreventement": "#A7A08B",
           "Diagonale": "#A7A08B", "Montant": "#9DA99A", "Membrure": "#8FA5B5",
           "Membrure supérieure": "#8FA5B5", "Membrure inférieure": "#8FA5B5", "Sablière": "#B3BEC6", "Potelet": "#9DA99A", "Jambage": "#9DA99A", "Linteau": "#9DA99A", "Buton": "#A7A08B",
           "Poutre de plancher": "#8FA5B5", "Solive": "#B3BEC6", "Poteau de mezzanine": "#7C93A6", "Poutre de roulement": "#A58FA8", "Corbeau": "#A58FA8", "Platine": "#C98A5E", "Plat": "#C98A5E", "Gousset": "#C98A5E", "Couvre-joint": "#C98A5E", "Raidisseur": "#D3A079",
           "Boulon": "#4E5A63", "Tige": "#4E5A63", "Soudure": "#6E4A35"}
ETATS = {"Contrôles satisfaits": "#4E9A74", "Non satisfait": "#C2402F", "Incomplet": "#D0A03A", "Partiel": "#D98032", "Impossible": "#D0A03A", "": "#B9C3CA"}
FAMILLES = {"Profilés": PROFILES, "Plats": PLATS, "Boulons": BOULONS, "Soudures": SOUDURES}


class VueSolide(QWidget):
    piece_choisie = Signal(object)  # liste d'identifiants

    def __init__(self):
        super().__init__()
        self.setMinimumSize(360, 260)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.d, self.gl, self.motif = ModeleDetail([], []), None, ""
        self.sel: set[str] = set()
        self.masques: set[str] = set()  # familles masquées
        self.isolees: set[str] | None = None
        self.etats: dict[str, str] | None = None  # couleur selon la vérification, par barre et par assemblage
        self.reperes, self.aretes, self.coupe = False, True, None  # coupe : (axe 0/1/2, position mm, sens)
        self.vue, self._angles = "3D", tuple(math.radians(v) for v in VUES["3D"])
        self.centre, self.echelle = np.zeros(3), 0.05
        self._pos, self._bouge, self._image, self._cle_image = None, False, None, None
        self._g = None
        self._cadre()

    # -- données

    def definir(self, d: ModeleDetail, ajuster=False):
        neuf = not self.d.pieces
        self.d = d
        self.sel &= {p.id for p in d.pieces}
        self._maille = [(p, *maillage(p)) for p in d.pieces]
        self._construire()
        if neuf or ajuster:
            self.ajuster()

    def _visible(self, p) -> bool:
        return not any(p.genre in FAMILLES[f] for f in self.masques) and (self.isolees is None or p.id in self.isolees or p.barre in self.isolees)

    def _construire(self):
        v = [x for x in getattr(self, "_maille", []) if self._visible(x[0])]
        self._vues = [x[0] for x in v]
        self._n = [len(x[1]) for x in v]
        self._na = [len(x[3]) for x in v]
        if v:
            t = np.concatenate([x[1] for x in v])
            self._o = (t.reshape(-1, 3).min(0) + t.reshape(-1, 3).max(0)) / 2  # origine locale : garde la précision des flottants
            self._tri = t
            n = np.repeat(np.concatenate([x[2] for x in v]), 3, axis=0)
            self._faces = np.column_stack([t.reshape(-1, 3) - self._o, n])
            a = np.concatenate([x[3] for x in v]).reshape(-1, 3) - self._o
            self._lignes = np.column_stack([a, np.zeros_like(a)])
            self._ind = np.repeat(np.arange(len(v)), self._n)
        else:
            self._tri, self._faces, self._lignes, self._ind, self._o = np.zeros((0, 3, 3)), np.zeros((0, 6)), np.zeros((0, 6)), np.zeros(0, int), np.zeros(3)
        self._envoye = False
        self.redessiner()

    def _couleurs(self):
        c, a = [], []
        for p in self._vues:
            if p.id in self.sel:
                x = QColor("#E0683C")
            elif self.etats is not None:
                x = QColor(ETATS.get(self.etats.get(p.assemblage or p.barre or p.id, ""), ETATS[""]))
            else:
                x = QColor(TEINTES.get(p.nature if p.genre in PROFILES else p.genre, "#9AABB8"))
            c.append((x.red(), x.green(), x.blue(), 255))
            k = 0.45
            a.append((int(x.red() * k), int(x.green() * k), int(x.blue() * k), 255))
        if not c:
            return np.zeros((0, 4)), np.zeros((0, 4))
        return np.repeat(np.array(c), np.array(self._n) * 3, axis=0), np.repeat(np.array(a), np.array(self._na) * 2, axis=0)

    def redessiner(self):
        self._cle_image = None
        self.update()

    def colorer(self):
        if self.gl and self._envoye:
            c, a = self._couleurs()
            self.gl.recolorer("faces", c)
            self.gl.recolorer("aretes", a)
        self.redessiner()

    def choisir(self, ids):
        self.sel = set(ids)
        self.colorer()

    # -- caméra (mêmes conventions que la vue filaire)

    def _cadre(self):
        az, el = self._angles
        self.dr = np.array([-math.sin(az), math.cos(az), 0.0])
        self.ob = np.array([math.cos(el) * math.cos(az), math.cos(el) * math.sin(az), math.sin(el)])
        self.ha = np.cross(self.ob, self.dr)

    def definir_vue(self, nom):
        self.vue, self._angles = nom, tuple(math.radians(v) for v in VUES[nom])
        self._cadre()
        self.ajuster()

    def ajuster(self, ids=None):
        t = self._tri if ids is None else self._tri[np.isin(self._ind, [i for i, p in enumerate(self._vues) if p.id in ids])]
        if len(t):
            p = t.reshape(-1, 3)
            c = (p.min(0) + p.max(0)) / 2
            x, y = (p - c) @ self.dr, (p - c) @ self.ha
            self.centre = c + self.dr * (x.max() + x.min()) / 2 + self.ha * (y.max() + y.min()) / 2
            self.echelle = 0.9 * min(self.width() / max(np.ptp(x), 1), self.height() / max(np.ptp(y), 1))
        self.redessiner()

    def _mvp(self, l, h, echelle):
        rayon = float(np.abs(self._tri.reshape(-1, 3) - self.centre).max() * 1.8 + 1) if len(self._tri) else 1.0
        m = np.zeros((4, 4))
        m[0, :3], m[1, :3], m[2, :3] = self.dr * 2 * echelle / l, self.ha * 2 * echelle / h, -self.ob / rayon
        m[:3, 3] = m[:3, :3] @ (self._o - self.centre)
        m[3, 3] = 1
        return m

    def ecran(self, p) -> np.ndarray:
        r = np.atleast_2d(np.asarray(p, float)) - self.centre
        return np.stack([self.width() / 2 + r @ self.dr * self.echelle, self.height() / 2 - r @ self.ha * self.echelle], axis=1)

    def image(self, l=None, h=None, facteur=1.0):
        """Image du rendu. Sert aussi aux rapports."""
        if self.gl is None:
            self.gl = RenduGL()
            self._envoye = False
        if not self._envoye:
            c, a = self._couleurs()
            self.gl.charger("faces", self._faces, c)
            self.gl.charger("aretes", self._lignes, a)
            self._envoye = True
        l, h = l or self.width(), h or self.height()
        cp = None
        if self.coupe:
            ax, pos, s = self.coupe
            n = np.zeros(3)
            n[ax] = s
            cp = (*n, -s * (pos - self._o[ax]))
        return self.gl.rendre(int(l * facteur), int(h * facteur), self._mvp(l, h, self.echelle), self.ob, coupe=cp, aretes=self.aretes)

    # -- affichage

    def paintEvent(self, _):
        p = QPainter(self)
        r = self.devicePixelRatioF()
        cle = (self.width(), self.height(), r)
        if self.motif == "" and (self._cle_image != cle or self._image is None):
            try:
                self._image = self.image(facteur=r)
                self._image.setDevicePixelRatio(r)
                self._cle_image = cle
            except RenduIndisponible as e:
                self.motif = str(e)
        if self.motif:
            p.fillRect(self.rect(), QColor("#F6F8F9"))
            p.setPen(QColor(ENCRE))
            p.drawText(QRectF(30, 0, self.width() - 60, self.height()), Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, self.motif)
            return
        p.drawImage(0, 0, self._image)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.reperes:
            self._dessiner_reperes(p)
        self._triedre(p)
        if not self.d.pieces:
            p.setPen(QColor(ACIER))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Aucune barre à représenter")

    def _dessiner_reperes(self, p):
        p.setFont(QFont("Segoe UI", 8))
        vus = []
        for q in self._vues:
            if q.genre not in PROFILES and not (q.genre in PLATS and self.echelle > 0.25):
                continue
            c = q.corps[0]
            m = q.monde(((c.debut[0] + c.fin[0]) / 2, 0, 0))
            e = self.ecran(m)[0]
            t = q.repere if q.genre in PLATS else f"{q.id} ({q.repere})" if self.echelle > 0.08 else q.repere
            b = p.fontMetrics().boundingRect(t).adjusted(-4, -2, 4, 2)
            b.moveCenter(QPointF(*e).toPoint())
            if not self.rect().contains(b.center()) or any(b.intersects(o) for o in vus):
                continue
            vus.append(b)
            p.setPen(QPen(QColor("#B9C3CA"), 1))
            p.setBrush(QColor(255, 255, 255, 225))
            p.drawRoundedRect(b, 3, 3)
            p.setPen(QColor(MINIUM if q.id in self.sel else ENCRE))
            p.drawText(b, Qt.AlignmentFlag.AlignCenter, t)

    def _triedre(self, p):
        o = np.array([44.0, self.height() - 44.0])
        for i, (n, c) in enumerate((("X", "#A8261C"), ("Y", "#2B6E4F"), ("Z", "#2C5F8A"))):
            v = np.array([self.dr[i], -self.ha[i]]) * 28
            p.setPen(QPen(QColor(c), 2))
            p.drawLine(QPointF(*o), QPointF(*(o + v)))
            p.drawText(QPointF(*(o + v * 1.3 + [-4, 4])), n)

    # -- souris

    def sous(self, pos) -> str | None:
        """Pièce visible sous le curseur : premier triangle rencontré par le rayon."""
        if not len(self._tri):
            return None
        o = self.centre + self.dr * (pos.x() - self.width() / 2) / self.echelle + self.ha * (self.height() / 2 - pos.y()) / self.echelle
        a, b, c = self._tri[:, 0], self._tri[:, 1], self._tri[:, 2]
        d = -self.ob
        e1, e2 = b - a, c - a
        h = np.cross(d, e2)
        det = (e1 * h).sum(1)
        ok = np.abs(det) > 1e-9
        f = np.where(ok, 1 / np.where(ok, det, 1), 0)
        s = o - a
        u = f * (s * h).sum(1)
        q = np.cross(s, e1)
        v = f * (q @ d)
        t = f * (e2 * q).sum(1)
        ok &= (u >= 0) & (v >= 0) & (u + v <= 1)
        if self.coupe:
            ax, pc, sg = self.coupe
            ok &= sg * ((o[ax] + t * d[ax]) - pc) <= 0
        if not ok.any():
            return None
        return self._vues[int(self._ind[int(np.argmin(np.where(ok, t, np.inf)))])].id

    def mousePressEvent(self, e):
        self._pos, self._bouge = e.position(), False

    def mouseMoveEvent(self, e):
        if self._pos is None:
            return
        d = e.position() - self._pos
        if not self._bouge and d.manhattanLength() < 4:
            return
        self._bouge, self._pos = True, e.position()
        if e.buttons() & (Qt.MouseButton.MiddleButton | Qt.MouseButton.RightButton) or e.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            self.centre = self.centre - self.dr * d.x() / self.echelle + self.ha * d.y() / self.echelle
        else:
            az, el = self._angles
            self._angles = (az - d.x() * 0.008, max(-math.pi / 2, min(math.pi / 2, el + d.y() * 0.008)))
            self.vue = ""
            self._cadre()
        self.redessiner()

    def mouseReleaseEvent(self, e):
        if self._pos is not None and not self._bouge and e.button() == Qt.MouseButton.LeftButton:
            i = self.sous(e.position())
            if e.modifiers() & Qt.KeyboardModifier.ControlModifier:
                self.choisir(self.sel ^ ({i} if i else set()))
            else:
                self.choisir({i} if i else set())
            self.piece_choisie.emit(sorted(self.sel))
        self._pos = None

    def wheelEvent(self, e):
        f = 1.15 ** (e.angleDelta().y() / 120)
        q = e.position()
        v = self.dr * (q.x() - self.width() / 2) + self.ha * (self.height() / 2 - q.y())
        neuf = min(max(self.echelle * f, 1e-4), 50)
        self.centre = self.centre + v * (1 / self.echelle - 1 / neuf)
        self.echelle = neuf
        self.redessiner()

    def mouseDoubleClickEvent(self, e):
        i = self.sous(e.position())
        if i:
            self.ajuster({i})

    def resizeEvent(self, _):
        self._cle_image = None
