"""Zone de dessin 2D : affichage, zoom, sélection, poignées et accrochages. Les commandes viennent de cao.commandes."""

from __future__ import annotations

import math

from PySide6.QtCore import QLineF, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPainterPath, QPen, QPixmap, QPolygonF, QTransform
from PySide6.QtWidgets import QWidget

from ..cao.commandes import Session, apercu
from ..cao.document import boite, elements
from ..cao.geometrie import Arc, Seg
from ..cao.trace import Traceur
from ..domaine.erreurs import ErreurCharpente
from .style import MINIUM

BLEU = "#2F6FA8"
MODES = {"extremite": "Extrémité", "milieu": "Milieu", "centre": "Centre", "intersection": "Intersection", "perpendiculaire": "Perpendiculaire", "quadrant": "Quadrant", "tangente": "Tangente",
         "insertion": "Insertion", "proche": "Proche"}


class _Trace:
    __slots__ = ("boite", "e", "image", "traits")

    def __init__(self, e, primitives, b):
        self.e, self.boite, self.traits = e, b, []
        self.image = None
        for p in primitives:
            if p.image:
                im = QPixmap(str(p.image[0]))
                self.image = (im, QTransform(*p.image[1])) if not im.isNull() else None
                continue
            q = QPainterPath()
            q.setFillRule(Qt.FillRule.OddEvenFill)
            for ch in p.chemins:
                for c in ch:
                    if c[0] == "M":
                        q.moveTo(c[1], c[2])
                    elif c[0] == "L":
                        q.lineTo(c[1], c[2])
                    else:
                        q.cubicTo(*c[1:])
            v = p.couleur
            coul = QColor(v[:7])
            if len(v) == 9:
                coul.setAlpha(int(v[7:9], 16))
            self.traits.append((p.genre, q, coul, p.epaisseur))


class VueCAO(QWidget):
    selection_changee = Signal()
    curseur = Signal(str)
    erreur = Signal(str)
    clavier = Signal(str)

    def __init__(self, session: Session | None = None, lecture=False):
        super().__init__()
        self.lecture = lecture
        self.setMinimumSize(320, 240)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.echelle, self.ox, self.oy = 1.0, 0.0, 0.0  # pixels par unité, dessin du coin haut gauche
        self.modes = set(MODES) - {"proche", "tangente"}
        self.accroche, self.ortho, self.grille, self.pas = True, False, False, 100.0
        self.epaisseurs = True
        self._cache: QPixmap | None = None
        self._pos = self._drag = self._fenetre = self._poignee = None
        self._snap = None
        self.s = None
        if session:
            self.ouvrir(session)

    # -- document

    def ouvrir(self, s: Session):
        self.s = s
        s.d.change.append(self._change)
        s.apres.append(self.update)
        self.reconstruire()
        self.ajuster()

    def reconstruire(self):
        self.t = Traceur(self.s.d.doc)
        self.traces: dict[int, _Trace] = {}
        for e in self.s.d.visibles():
            self._ajouter(e)
        self._invalider()

    def _ajouter(self, e):
        try:
            p = self.t.tracer([e])
        except Exception:  # noqa: BLE001 — une entité défectueuse n'empêche pas de voir le reste
            p = []
        self.traces[id(e)] = _Trace(e, p, boite(e))

    def _change(self, retires, ajoutes):
        if retires is None:
            self.reconstruire()
            return
        for e in retires:
            self.traces.pop(id(e), None)
        vis = {id(e) for e in self.s.d.visibles()} if ajoutes else ()
        for e in ajoutes:
            if id(e) in vis:
                self._ajouter(e)
        self._invalider()

    def _invalider(self):
        self._cache = None
        self.update()

    # -- repère

    def monde(self, p) -> tuple[float, float]:
        return self.ox + p.x() / self.echelle, self.oy - p.y() / self.echelle

    def ecran(self, p) -> QPointF:
        return QPointF((p[0] - self.ox) * self.echelle, (self.oy - p[1]) * self.echelle)

    def emprise(self):
        b = [t.boite for t in self.traces.values() if t.boite]
        return (min(x[0] for x in b), min(x[1] for x in b), max(x[2] for x in b), max(x[3] for x in b)) if b else None

    def ajuster(self, b=None):
        b = b or self.emprise() or (0, 0, 420 * self.s.d.echelle, 297 * self.s.d.echelle)
        l, h = max(b[2] - b[0], 1e-6), max(b[3] - b[1], 1e-6)
        self.echelle = 0.94 * min(max(self.width(), 50) / l, max(self.height(), 50) / h)
        self.ox = (b[0] + b[2]) / 2 - self.width() / 2 / self.echelle
        self.oy = (b[1] + b[3]) / 2 + self.height() / 2 / self.echelle
        self._invalider()

    def zoomer(self, f, centre=None):
        c = centre or QPointF(self.width() / 2, self.height() / 2)
        w = self.monde(c)
        self.echelle = min(max(self.echelle * f, 1e-7), 1e6)
        self.ox, self.oy = w[0] - c.x() / self.echelle, w[1] + c.y() / self.echelle
        self._invalider()

    # -- affichage

    def _stylo(self, coul, ep):
        q = QPen(coul, max(1.0, ep * 3.2) if self.epaisseurs else 1.0)
        q.setCosmetic(True)
        q.setCapStyle(Qt.PenCapStyle.FlatCap)
        return q

    def _peindre(self, p: QPainter, traces, couleur=None, plus=0.0):
        p.save()
        p.scale(self.echelle, -self.echelle)
        p.translate(-self.ox, -self.oy)
        x0, y1 = self.ox, self.oy
        x1, y0 = x0 + self.width() / self.echelle, y1 - self.height() / self.echelle
        mini = 1.2 / self.echelle
        traces = list(traces)
        for t in traces:  # les fonds d'abord
            if t.image:
                if couleur:
                    p.setPen(self._stylo(couleur, 0.35))
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.drawPolygon(t.image[1].map(QPolygonF(QRectF(t.image[0].rect()))))
                    continue
                p.save()
                p.setTransform(t.image[1], True)
                p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
                p.setOpacity(0.55)
                p.drawPixmap(0, 0, t.image[0])
                p.restore()
        for t in traces:
            b = t.boite
            if b and (b[0] > x1 or b[2] < x0 or b[1] > y1 or b[3] < y0):
                continue
            petit = b and max(b[2] - b[0], b[3] - b[1]) < mini
            for genre, q, coul, ep in t.traits:
                c = couleur or coul
                if petit:
                    p.setPen(self._stylo(c, 0.1))
                    p.drawPoint(QPointF(b[0], b[1]))
                    break
                if genre == "plein":
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(QBrush(c))
                else:
                    s = self._stylo(c, ep + plus)
                    if genre == "point":
                        s.setWidthF(4)
                        s.setCapStyle(Qt.PenCapStyle.RoundCap)
                    p.setPen(s)
                    p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawPath(q)
        p.restore()

    def paintEvent(self, _):
        p = QPainter(self)
        if self.s is None:
            p.fillRect(self.rect(), QColor("#F6F8F9"))
            return
        r = self.devicePixelRatioF()
        if self._cache is None or self._cache.size() != self.size() * r:
            self._cache = QPixmap(self.size() * r)
            self._cache.setDevicePixelRatio(r)
            self._cache.fill(QColor("white"))
            q = QPainter(self._cache)
            q.setRenderHint(QPainter.RenderHint.Antialiasing)
            if self.grille:
                self._grille(q)
            self._peindre(q, self.traces.values())
            q.end()
        p.drawPixmap(0, 0, self._cache)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._peindre(p, [self.traces[id(e)] for e in self.s.sel if id(e) in self.traces], QColor(MINIUM), 0.3)
        if not self.lecture and self.s.demande is None:
            for e in self.s.sel[:200]:
                for i, (q, role) in enumerate(self.s.d.poignees(e)):
                    c = self.ecran(q)
                    chaud = self._poignee and self._poignee[0] is e and self._poignee[1] == i
                    p.setPen(QPen(QColor("white"), 1))
                    p.setBrush(QColor(MINIUM if chaud else BLEU))
                    p.drawRect(QRectF(c.x() - 4, c.y() - 4, 8, 8))
        self._elastique(p)
        if self._fenetre:
            a, b = self._fenetre
            croise = b.x() < a.x()
            c = QColor("#2B6E4F" if croise else BLEU)
            p.setPen(QPen(c, 1, Qt.PenStyle.DashLine if croise else Qt.PenStyle.SolidLine))
            c.setAlpha(28)
            p.setBrush(c)
            p.drawRect(QRectF(a, b).normalized())
        if self._snap:
            self._marque(p)

    def _grille(self, p):
        pas = self.pas
        while pas * self.echelle < 12:
            pas *= 5 if round(math.log10(pas / self.pas)) % 2 == 0 else 2
        p.setPen(QPen(QColor("#E3E9ED"), 1))
        x0, y1 = self.ox, self.oy
        n, m = int(self.width() / self.echelle / pas) + 2, int(self.height() / self.echelle / pas) + 2
        if n * m > 200000:
            return
        for i in range(n):
            x = (math.floor(x0 / pas) + i) * pas
            c = self.ecran((x, 0)).x()
            p.drawLine(QLineF(c, 0, c, self.height()))
        for j in range(m):
            y = (math.floor(y1 / pas) - j) * pas
            c = self.ecran((0, y)).y()
            p.drawLine(QLineF(0, c, self.width(), c))
        p.setPen(QPen(QColor("#B9C3CA"), 1))
        o = self.ecran((0, 0))
        p.drawLine(QLineF(o.x(), 0, o.x(), self.height()))
        p.drawLine(QLineF(0, o.y(), self.width(), o.y()))

    def _elastique(self, p):
        w = self._point_courant()
        es = apercu(self.s.demande, w) if self.s.demande else []
        if self._poignee and w:
            e, i = self._poignee
            c = e.copy()
            try:
                if c.dxftype() != "DIMENSION":
                    self.s.d._bouger(c, i, w)
                    es = elements(c)
            except Exception:  # noqa: BLE001
                es = []
        if not es:
            return
        p.setPen(QPen(QColor(MINIUM), 1.2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        for x in es:
            if isinstance(x, Seg):
                p.drawLine(QLineF(self.ecran(x.a), self.ecran(x.b)))
            elif isinstance(x, Arc):
                n = max(6, int(abs(x.da) * 12))
                p.drawPolyline(QPolygonF([self.ecran(x.point(k / n)) for k in range(n + 1)]))
        d = self.s.demande.depuis if self.s.demande else None
        if d and w:
            p.setFont(QFont("Segoe UI", 8))
            p.setPen(QColor("#4C6070"))
            L, a = math.dist(d, w), math.degrees(math.atan2(w[1] - d[1], w[0] - d[0])) % 360
            c = self.ecran(w)
            p.drawText(QPointF(c.x() + 14, c.y() + 22), f"{L:.1f}  {a:.1f}°".replace(".", ","))

    def _marque(self, p):
        (q, genre), c = self._snap, None
        c = self.ecran(q)
        p.setPen(QPen(QColor("#2B6E4F"), 2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        x, y, k = c.x(), c.y(), 6
        if genre in ("extremite", "insertion"):
            p.drawRect(QRectF(x - k, y - k, 2 * k, 2 * k))
        elif genre == "milieu":
            p.drawPolygon(QPolygonF([QPointF(x - k, y + k), QPointF(x + k, y + k), QPointF(x, y - k)]))
        elif genre in ("centre", "tangente"):
            p.drawEllipse(c, k, k)
        elif genre == "quadrant":
            p.drawPolygon(QPolygonF([QPointF(x - k, y), QPointF(x, y - k), QPointF(x + k, y), QPointF(x, y + k)]))
        else:
            p.drawLine(QLineF(x - k, y - k, x + k, y + k))
            p.drawLine(QLineF(x - k, y + k, x + k, y - k))
        p.setFont(QFont("Segoe UI", 8))
        p.drawText(QPointF(x + 10, y - 8), MODES.get(genre, genre))

    # -- saisie

    def _attend_point(self) -> bool:
        return bool(self._poignee) or (self.s.demande is not None and self.s.demande.genre == "point")

    def _depart(self):
        if self._poignee:
            return self.s.d.poignees(self._poignee[0])[self._poignee[1]][0]
        return self.s.demande.depuis if self.s.demande else None

    def _point_courant(self):
        """Point visé : accrochage, puis orthogonal, puis grille."""
        if self._pos is None:
            return None
        if self._snap:
            return self._snap[0]
        w, d = self.monde(self._pos), self._depart()
        if self.ortho and d:
            w = (w[0], d[1]) if abs(w[0] - d[0]) > abs(w[1] - d[1]) else (d[0], w[1])
        if self.grille and not self.ortho:
            w = (round(w[0] / self.pas) * self.pas, round(w[1] / self.pas) * self.pas)
        return w

    def _proches(self, w, r):
        return [t.e for t in self.traces.values() if t.boite and t.boite[0] - r <= w[0] <= t.boite[2] + r and t.boite[1] - r <= w[1] <= t.boite[3] + r]

    def sous(self, pos):
        """Entité sous le curseur, la plus proche à 6 pixels."""
        w, r = self.monde(pos), 6 / self.echelle
        mieux = None
        for e in self._proches(w, r):
            t = e.dxftype()
            el = elements(e)
            d = min((math.dist(x.proche(w)[1], w) for x in el), default=math.inf)
            if t in ("TEXT", "MTEXT", "HATCH", "IMAGE", "WIPEOUT") or (t in ("DIMENSION", "INSERT") and d > r):
                b = self.traces[id(e)].boite
                if t != "WIPEOUT" and b[0] <= w[0] <= b[2] and b[1] <= w[1] <= b[3]:
                    d = min(d, r * (0.9 if t in ("TEXT", "MTEXT") else 0.99))
            if d <= r and (mieux is None or d < mieux[0]):
                mieux = (d, e)
        return mieux[1] if mieux else None

    def _agir(self, f, *a):
        try:
            f(*a)
        except ErreurCharpente as x:
            self.erreur.emit(str(x))
        self.update()

    def mousePressEvent(self, e):
        self._pos = e.position()
        if e.button() == Qt.MouseButton.MiddleButton or (e.button() == Qt.MouseButton.LeftButton and (self.lecture or e.modifiers() & Qt.KeyboardModifier.AltModifier)):
            self._drag = e.position()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            return
        if self.lecture or self.s is None:
            return
        if e.button() == Qt.MouseButton.RightButton:
            if self._poignee:
                self._poignee = None
                self.update()
            elif self.s.demande:
                self.valider()
            return
        self._survol()
        d = self.s.demande
        if self._poignee:
            en, i = self._poignee
            w = self._point_courant()
            self._poignee = None

            def fait():
                self.s.sel = [self.s.d.bouger_poignee(en, i, w)]

            self._agir(fait)
            self.selection_changee.emit()
        elif d and d.genre == "point":
            self._agir(self.s.envoyer, self._point_courant())
        elif d and d.genre == "objet":
            en = self.sous(e.position())
            if en is not None:
                self._agir(self.s.envoyer, (en, self.monde(e.position())))
        else:
            if d is None:
                for en in self.s.sel[:200]:
                    for i, (q, _) in enumerate(self.s.d.poignees(en)):
                        c = self.ecran(q)
                        if abs(c.x() - e.position().x()) <= 5 and abs(c.y() - e.position().y()) <= 5 and self.s.d.modifiable(en):
                            self._poignee = (en, i)
                            self.update()
                            return
            en = self.sous(e.position())
            if en is not None:
                if e.modifiers() & (Qt.KeyboardModifier.ShiftModifier | Qt.KeyboardModifier.ControlModifier) or d is not None:
                    self.s.sel = [x for x in self.s.sel if x is not en] if any(x is en for x in self.s.sel) else [*self.s.sel, en]
                else:
                    self.s.sel = [en]
                self.selection_changee.emit()
            else:
                self._fenetre = [e.position(), e.position()]
            self.update()

    def mouseMoveEvent(self, e):
        self._pos = e.position()
        if self.s is None:
            return
        if self._drag is not None:
            d = e.position() - self._drag
            self._drag = e.position()
            self.ox -= d.x() / self.echelle
            self.oy += d.y() / self.echelle
            self._invalider()
            return
        if self._fenetre:
            self._fenetre[1] = e.position()
        self._survol()
        w = self._point_courant()
        self.curseur.emit(f"X {w[0]:.1f}   Y {w[1]:.1f}".replace(".", ","))
        self.update()

    def _survol(self):
        self._snap = None
        if self.accroche and self._attend_point() and self._pos is not None:
            w, r = self.monde(self._pos), 11 / self.echelle
            es = self._proches(w, r)
            if self._poignee:
                es = [x for x in es if x is not self._poignee[0]]
            self._snap = self.s.d.accrocher(w, r, self._depart(), self.modes, es[:150])

    def mouseReleaseEvent(self, e):
        if self._drag is not None:
            self._drag = None
            self.unsetCursor()
            return
        if self._fenetre:
            a, b = self._fenetre
            self._fenetre = None
            if (b - a).manhattanLength() > 6:
                self._selection_fenetre(self.monde(a), self.monde(b), b.x() < a.x(), bool(e.modifiers()) or self.s.demande is not None)
            elif not e.modifiers() and self.s.demande is None:
                self.s.sel = []
            self.selection_changee.emit()
            self.update()

    def _selection_fenetre(self, a, b, croise, ajouter):
        """De gauche à droite : objets entièrement compris. De droite à gauche : objets touchés aussi."""
        x0, x1, y0, y1 = min(a[0], b[0]), max(a[0], b[0]), min(a[1], b[1]), max(a[1], b[1])
        r = []
        cadre = [Seg(p, q) for p, q in (((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0)))]
        from ..cao.geometrie import intersections

        for t in self.traces.values():
            c = t.boite
            if not c:
                continue
            if c[0] >= x0 and c[2] <= x1 and c[1] >= y0 and c[3] <= y1:
                r.append(t.e)
            elif croise and not (c[0] > x1 or c[2] < x0 or c[1] > y1 or c[3] < y0):
                el = elements(t.e)
                if any(x0 <= x.point(0)[0] <= x1 and y0 <= x.point(0)[1] <= y1 for x in el) or any(intersections(x, s) for x in el for s in cadre) or not el:
                    r.append(t.e)
        self.s.sel = [*self.s.sel, *(e for e in r if not any(e is x for x in self.s.sel))] if ajouter else r

    def valider(self):
        """Entrée ou clic droit : termine la demande en cours."""
        d = self.s.demande
        if d:
            self._agir(self.s.envoyer, self.s.sel if d.genre == "selection" else None)

    def wheelEvent(self, e):
        self.zoomer(1.2 ** (e.angleDelta().y() / 120), e.position())

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.MouseButton.MiddleButton:
            self.ajuster()

    def leaveEvent(self, _):
        self._snap = None
        self.update()

    def keyPressEvent(self, e):
        k = e.key()
        if self.lecture or self.s is None:
            return super().keyPressEvent(e)
        if k == Qt.Key.Key_Escape:
            self.annuler_saisie()
        elif k in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if self.s.demande:
                self.valider()
            else:
                self._agir(self.s.ecrire, "")
        elif k in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace) and self.s.sel and not self.s.demande:
            self._agir(self.s.lancer, "Effacer")
        elif e.text() and e.text().isprintable() and not e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.clavier.emit(e.text())  # la frappe va à la ligne de commande
        else:
            super().keyPressEvent(e)

    def annuler_saisie(self):
        if self._poignee:
            self._poignee = None
        elif self.s.demande:
            self.s.abandonner()
        else:
            self.s.sel = []
        self._fenetre = None
        self.selection_changee.emit()
        self.update()

    def resizeEvent(self, _):
        self._cache = None
