"""Vue 3D filaire de la structure, dessinée par Qt : axes, appuis, liaisons, charges, déformée et diagrammes.

Aucune carte graphique n'est nécessaire. La vue affiche des données ; elle ne calcule aucun effort.
"""

from __future__ import annotations

import math

import numpy as np
from PySide6.QtCore import QLineF, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from ..rapports.donnees import nombre_fr
from ..structure.analytique import axes_locaux
from ..structure.modele import ModeleStructure
from .style import ACIER, ACIER_CLAIR, BLEU, ENCRE, MINIUM, VERT

VUES = {"3D": (-55.0, 22.0), "Face XZ": (-90.0, 0.0), "Dessus XY": (-90.0, 90.0), "Côté YZ": (0.0, 0.0)}
DIAGRAMMES = {"Aucun": None, "Déformée": "u", "Effort normal N": "N", "Effort tranchant Vz": "Vz", "Moment My": "My", "Effort tranchant Vy": "Vy",
              "Moment Mz": "Mz", "Torsion Mt": "Mt"}
# Direction locale du tracé : les moments sont dessinés du côté tendu.
AXE_TRACE = {"N": (2, 1), "Vz": (2, 1), "My": (2, -1), "Vy": (1, 1), "Mz": (1, -1), "Mt": (2, 1)}


class Vue3D(QWidget):
    selection_changee = Signal()
    double_clic = Signal(str, str)  # genre, identifiant
    point_choisi = Signal(object)  # identifiant existant, ou (x, y, z)

    def __init__(self):
        super().__init__()
        self.setMinimumSize(360, 260)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.m = ModeleStructure()
        self.barres_sel: set[str] = set()
        self.points_sel: set[str] = set()
        self.alertes: set[tuple[str, str]] = set()
        self.noms, self.charges, self.sections = True, True, False
        self.cas_visible = ""
        self.resultat = self.source = self.grandeur = None
        self.amplitude = 1.0
        self.dessin, self.depart, self.pas = False, None, 0.5
        self._pos = None
        self._bouge = False
        self._survol = None
        self.vue = "3D"
        self._cadre()
        self.centre, self.echelle = np.zeros(3), 60.0

    # -- caméra

    def _cadre(self):
        az, el = (math.radians(v) for v in VUES.get(self.vue, VUES["3D"])) if self.vue in VUES else self._angles
        self._angles = (az, el)
        # droite de l'écran, haut de l'écran, vers l'observateur
        self.d = np.array([-math.sin(az), math.cos(az), 0.0])
        self.o = np.array([math.cos(el) * math.cos(az), math.cos(el) * math.sin(az), math.sin(el)])
        self.h = np.cross(self.o, self.d)

    def definir_vue(self, nom: str):
        self.vue = nom
        self._cadre()
        self.ajuster()

    def ajuster(self):
        if self.m.points:
            p = np.array([x.xyz for x in self.m.points])
            self.centre = (p.min(axis=0) + p.max(axis=0)) / 2
            e = np.array([(p - self.centre) @ self.d, (p - self.centre) @ self.h])
            l, h = np.ptp(e[0]) + 1e-6, np.ptp(e[1]) + 1e-6
            self.centre = self.centre + self.d * (e[0].max() + e[0].min()) / 2 + self.h * (e[1].max() + e[1].min()) / 2
            self.echelle = min(max(80, self.width() - 190) / max(l, 1), max(60, self.height() - 150) / max(h, 1), 250)
        self.update()

    def ecran(self, p) -> np.ndarray:
        r = np.atleast_2d(np.asarray(p, float)) - self.centre
        return np.stack([self.width() / 2 + r @ self.d * self.echelle, self.height() / 2 - r @ self.h * self.echelle], axis=1)

    def monde(self, pos: QPointF) -> np.ndarray:
        """Point du plan de la vue passant par le centre (vues à plat seulement)."""
        return self.centre + self.d * (pos.x() - self.width() / 2) / self.echelle + self.h * (self.height() / 2 - pos.y()) / self.echelle

    # -- données

    def definir(self, m: ModeleStructure, garder=True):
        neuf = not self.m.points and m.points
        self.m = m
        ids_b, ids_p = {b.id for b in m.barres}, {p.id for p in m.points}
        self.barres_sel &= ids_b
        self.points_sel &= ids_p
        if self.depart not in ids_p:
            self.depart = None
        if neuf or not garder:
            self.ajuster()
        self.update()

    def montrer_resultat(self, resultat, source, grandeur, amplitude=1.0):
        self.resultat, self.source, self.grandeur, self.amplitude = resultat, source, grandeur, amplitude
        self.update()

    def choisir(self, barres=(), points=()):
        self.barres_sel, self.points_sel = set(barres), set(points)
        self.update()
        self.selection_changee.emit()

    # -- souris

    def _sous(self, pos: QPointF) -> tuple[str, str] | None:
        if not self.m.points:
            return None
        q = np.array([pos.x(), pos.y()])
        e = self.ecran([p.xyz for p in self.m.points])
        d = np.linalg.norm(e - q, axis=1)
        k = int(np.argmin(d))
        if d[k] < 9:
            return "point", self.m.points[k].id
        ind = {p.id: i for i, p in enumerate(self.m.points)}
        paires = [(b.id, ind[b.i], ind[b.j]) for b in self.m.barres if b.i in ind and b.j in ind]
        if not paires:
            return None
        a, b = e[[x[1] for x in paires]], e[[x[2] for x in paires]]
        v = b - a
        n = np.maximum((v**2).sum(axis=1), 1e-9)
        t = np.clip(((q - a) * v).sum(axis=1) / n, 0, 1)
        d = np.linalg.norm(a + t[:, None] * v - q, axis=1)
        k = int(np.argmin(d))
        return ("barre", paires[k][0]) if d[k] < 7 else None

    def _accrocher(self, pos):
        s = self._sous(pos)
        if s and s[0] == "point":
            return s[1]
        if self.vue in VUES and self.vue != "3D":
            w = self.monde(pos)
            axe = {"Face XZ": 1, "Dessus XY": 2, "Côté YZ": 0}[self.vue]
            w = np.round(w / self.pas) * self.pas
            w[axe] = self.m.point(self.depart).xyz[axe] if self.depart else (self.m.points[0].xyz[axe] if self.m.points and axe != 2 else 0.0)
            return tuple(float(x) + 0.0 for x in w)
        return None

    def mousePressEvent(self, e):
        self._pos, self._bouge = e.position(), False

    def mouseMoveEvent(self, e):
        if self._pos is None or not e.buttons():
            s = self._accrocher(e.position()) if self.dessin else self._sous(e.position())
            if s != self._survol:
                self._survol = s
                self.setCursor(Qt.CursorShape.CrossCursor if self.dessin else Qt.CursorShape.PointingHandCursor if s else Qt.CursorShape.ArrowCursor)
                self.setToolTip(self._infobulle(s) if not self.dessin else "")
            if self.dessin:
                self._souris = e.position()
                self.update()
            return
        d = e.position() - self._pos
        if d.manhattanLength() < 4 and not self._bouge:
            return
        self._bouge, self._pos = True, e.position()
        plat = self.vue != "3D" and self.vue in VUES
        if e.buttons() & Qt.MouseButton.LeftButton and not plat and not e.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            az, el = self._angles
            self._angles = (az - d.x() * 0.008, max(-math.pi / 2, min(math.pi / 2, el + d.y() * 0.008)))
            self.vue = "libre"
            self._cadre()
        else:
            self.centre = self.centre - self.d * d.x() / self.echelle + self.h * d.y() / self.echelle
        self.update()

    def mouseReleaseEvent(self, e):
        if self._pos is not None and not self._bouge and e.button() == Qt.MouseButton.LeftButton:
            if self.dessin:
                s = self._accrocher(e.position())
                if s is not None:
                    self.point_choisi.emit(s)
            else:
                s, ajout = self._sous(e.position()), bool(e.modifiers() & Qt.KeyboardModifier.ControlModifier)
                if not ajout:
                    self.barres_sel, self.points_sel = set(), set()
                if s:
                    cible = self.barres_sel if s[0] == "barre" else self.points_sel
                    cible.symmetric_difference_update({s[1]}) if ajout else cible.add(s[1])
                self.update()
                self.selection_changee.emit()
        self._pos = None

    def mouseDoubleClickEvent(self, e):
        s = self._sous(e.position())
        if s and not self.dessin:
            self.double_clic.emit(*s)

    def wheelEvent(self, e):
        f = 1.15 ** (e.angleDelta().y() / 120)
        avant = self.monde(e.position())
        self.echelle = min(5000.0, max(0.5, self.echelle * f))
        self.centre = self.centre + avant - self.monde(e.position())
        self.update()

    def leaveEvent(self, e):
        self._survol = None

    def _infobulle(self, s):
        if not s:
            return ""
        if s[0] == "point":
            p = self.m.point(s[1])
            t = f"{p.id} : {nombre_fr(p.x)} ; {nombre_fr(p.y)} ; {nombre_fr(p.z)} m"
            return t
        b = self.m.barre(s[1])
        return f"{b.id} {b.nature} — {b.profil or 'sans profilé'}, {nombre_fr(self.m.longueur(b), 5)} m"

    # -- dessin

    def paintEvent(self, _):
        g = QPainter(self)
        g.setRenderHint(QPainter.RenderHint.Antialiasing)
        g.fillRect(self.rect(), QColor("white"))
        self._grille(g)
        if self.m.points:
            self._structure(g)
        else:
            g.setPen(QColor(ACIER))
            g.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Aucune géométrie.\nUtilisez « Générer », ou ajoutez des points et des barres.")
        self._trieedre(g)
        g.end()

    def _grille(self, g):
        p = np.array([x.xyz for x in self.m.points]) if self.m.points else np.array([[0, 0, 0], [10, 0, 5.0]])
        plat = self.vue in ("Face XZ", "Côté YZ")
        lo, hi = p.min(axis=0), p.max(axis=0)
        pas = 10 ** math.ceil(math.log10(max(28 / self.echelle, 1e-3)))
        for f in (0.2, 0.5):
            if pas * f * self.echelle >= 22:
                pas *= f
                break
        axes = {"Face XZ": (0, 2), "Côté YZ": (1, 2)}.get(self.vue, (0, 1))
        a, b = axes
        fix = 3 - a - b
        lim = []
        for k in axes:
            m = max(pas * 2, (hi[k] - lo[k]) * 0.15)
            lim.append((math.floor((lo[k] - m) / pas) * pas, math.ceil((hi[k] + m) / pas) * pas))
        if (lim[0][1] - lim[0][0]) / pas > 200 or (lim[1][1] - lim[1][0]) / pas > 200:
            return
        seg = []
        cote = lo[fix] if plat else 0.0
        for k, autre, (u0, u1), (v0, v1) in ((a, b, lim[0], lim[1]), (b, a, lim[1], lim[0])):
            for u in np.arange(u0, u1 + pas / 2, pas):
                s = np.zeros((2, 3))
                s[:, k], s[:, autre], s[:, fix] = u, (v0, v1), cote
                seg.append(s)
        e = self.ecran(np.array(seg).reshape(-1, 3)).reshape(-1, 2, 2)
        g.setPen(QPen(QColor("#E9EDF0"), 1))
        g.drawLines([QLineF(*s[0], *s[1]) for s in e])
        g.setPen(QColor(ACIER_CLAIR))
        g.setFont(self._police(10))
        g.drawText(QRectF(10, self.height() - 24, 260, 18), Qt.AlignmentFlag.AlignLeft, f"Grille : {nombre_fr(pas)} m")

    def _police(self, px, gras=False):
        f = QFont(self.font())
        f.setPixelSize(px)
        f.setBold(gras)
        return f

    def _trieedre(self, g):
        c = QPointF(self.width() - 44, self.height() - 40)
        g.setFont(self._police(11, True))
        for v, nom, coul in ((np.eye(3)[0], "X", "#A8261C"), (np.eye(3)[1], "Y", VERT), (np.eye(3)[2], "Z", BLEU)):
            f = QPointF(c.x() + v @ self.d * 26, c.y() - v @ self.h * 26)
            g.setPen(QPen(QColor(coul), 2))
            if (f - c).manhattanLength() > 5:
                g.drawLine(c, f)
                g.drawText(QPointF(f.x() + 3, f.y() - 2), nom)

    def _structure(self, g):
        m = self.m
        ind = {p.id: i for i, p in enumerate(m.points)}
        P = np.array([p.xyz for p in m.points])
        e = self.ecran(P)
        barres = [b for b in m.barres if b.i in ind and b.j in ind]
        trace = self.resultat is not None and self.grandeur
        fin = "#9AA8B2" if trace else ACIER
        groupes = {"n": [], "s": [], "a": []}
        for b in barres:
            q = QLineF(*e[ind[b.i]], *e[ind[b.j]])
            groupes["s" if b.id in self.barres_sel else "a" if ("barre", b.id) in self.alertes else "n"].append(q)
        for k, coul, l in (("n", fin, 1.6 if trace else 2.4), ("a", "#A8261C", 3.2), ("s", MINIUM, 3.6)):
            if groupes[k]:
                g.setPen(QPen(QColor(coul), l, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                g.drawLines(groupes[k])
        self._liaisons(g, barres, e, ind)
        for a in m.appuis:
            if a.point in ind:
                self._appui(g, a, P[ind[a.point]])
        if trace:
            self._resultat(g, barres)
        elif self.charges:
            self._charges(g, ind, P)
        dense = len(m.points) > (40 if self.vue in ("3D", "libre") else 400)
        g.setFont(self._police(11))
        for p in m.points:
            x, y = e[ind[p.id]]
            sel, al = p.id in self.points_sel or p.id == self.depart, ("point", p.id) in self.alertes
            r = 5 if sel or al else 2.6
            g.setPen(Qt.PenStyle.NoPen)
            g.setBrush(QColor(MINIUM if sel else "#A8261C" if al else ENCRE))
            g.drawEllipse(QPointF(x, y), r, r)
            if (self.noms and not dense and not trace) or sel:
                g.setPen(QColor(ENCRE))
                g.drawText(QPointF(x + 6, y - 5), p.id)
        if (self.noms or self.sections) and not dense and len(barres) < 250 and not trace:
            g.setFont(self._police(10))
            g.setPen(QColor(ACIER))
            for b in barres:
                a, z = e[ind[b.i]], e[ind[b.j]]
                if np.linalg.norm(z - a) > 46:
                    t = " ".join(x for x in ((b.id if self.noms else ""), (b.profil if self.sections else "")) if x)
                    g.drawText(QPointF((a[0] + z[0]) / 2 + 4, (a[1] + z[1]) / 2 - 4), t)
        if self.dessin and self.depart and getattr(self, "_souris", None) is not None:
            s = self._accrocher(self._souris)
            if s is not None:
                f = self.ecran(m.point(s).xyz if isinstance(s, str) else s)[0]
                g.setPen(QPen(QColor(MINIUM), 1.5, Qt.PenStyle.DashLine))
                g.drawLine(QLineF(*e[ind[self.depart]], *f))
                if not isinstance(s, str):
                    g.drawText(QPointF(f[0] + 8, f[1] - 8), " ; ".join(nombre_fr(v) for v in s) + " m")

    def _liaisons(self, g, barres, e, ind):
        g.setPen(QPen(QColor(ENCRE), 1.4))
        g.setBrush(QColor("white"))
        for b in barres:
            a, z = e[ind[b.i]], e[ind[b.j]]
            n = np.linalg.norm(z - a)
            if n < 26:
                continue
            u = (z - a) / n
            if "My" in b.relache_i or "Mz" in b.relache_i:
                g.drawEllipse(QPointF(*(a + 9 * u)), 3.4, 3.4)
            if "My" in b.relache_j or "Mz" in b.relache_j:
                g.drawEllipse(QPointF(*(z - 9 * u)), 3.4, 3.4)

    def _appui(self, g, a, p):
        x, y = self.ecran(p)[0]
        g.setPen(QPen(QColor(VERT), 1.8))
        g.setBrush(QColor("#DCEBE3"))
        rot, trans = {"rx", "ry", "rz"} & set(a.bloques), {"dx", "dy", "dz"} & set(a.bloques)
        if len(trans) == 3 and ("ry" in rot):
            g.drawRect(QRectF(x - 9, y, 18, 7))
        else:
            g.drawPolygon(QPolygonF([QPointF(x, y), QPointF(x - 8, y + 12), QPointF(x + 8, y + 12)]))
            if len(trans) < 3:
                g.drawLine(QPointF(x - 9, y + 16), QPointF(x + 9, y + 16))

    def _fleche(self, g, pied, pointe):
        d = pointe - pied
        n = np.linalg.norm(d)
        g.drawLine(QLineF(*pied, *pointe))
        if n > 5:
            u = d / n
            v = np.array([-u[1], u[0]])
            g.drawPolygon(QPolygonF([QPointF(*pointe), QPointF(*(pointe - 7 * u + 3 * v)), QPointF(*(pointe - 7 * u - 3 * v))]))

    def _charges(self, g, ind, P):
        m, cb, cp = self.m, [], []
        for c in m.charges_barres:
            if (not self.cas_visible or c.cas == self.cas_visible) and any(b.id == c.barre for b in m.barres):
                cb.append(c)
        for c in m.charges_points:
            if (not self.cas_visible or c.cas == self.cas_visible) and c.point in ind:
                cp.append(c)
        if len(cb) + len(cp) > 90:
            self._legende(g, "Charges trop nombreuses : choisissez un cas dans l’onglet Cas pour les voir" if not self.cas_visible or len(cb) + len(cp) > 600 else "")
            if not self.cas_visible or len(cb) + len(cp) > 600:
                return
        ecrire = len(cb) + len(cp) <= 40
        maxi = max([abs(v) for c in cb if c.genre == "repartie" for v in (c.q1, c.q2 or 0)] or [1]) or 1
        g.setPen(QPen(QColor(BLEU), 1.3))
        g.setBrush(QColor(BLEU))
        g.setFont(self._police(10))
        barres = {b.id: b for b in m.barres}
        for c in cb:
            b = barres[c.barre]
            if b.i not in ind or b.j not in ind:
                continue
            A, B = P[ind[b.i]], P[ind[b.j]]
            lg = np.linalg.norm(B - A)
            if lg < 1e-6:
                continue
            u = (B - A) / lg
            axe = "xyz".index(c.direction)
            if c.genre == "thermique":
                k = self.ecran((A + B) / 2)[0]
                g.drawText(QPointF(k[0] + 3, k[1] + 12), f"ΔT {nombre_fr(c.q1)} °C")
                continue
            v = axes_locaux(A, B, b.angle)[axe] if c.repere == "local" else np.eye(3)[axe]
            if c.genre == "repartie":
                q2, fin = c.q1 if c.q2 is None else c.q2, lg if c.b is None else c.b
                s = np.linspace(0, 1, max(3, min(12, int(lg * self.echelle / 45) + 2)))
                pts = A + np.outer(c.a + s * (fin - c.a), u)
                val = (c.q1 + s * (q2 - c.q1)) / maxi * 30 / self.echelle
                bouts, pieds = self.ecran(pts), self.ecran(pts - np.outer(val, v))
                for p0, p1 in zip(pieds, bouts, strict=True):
                    self._fleche(g, p0, p1)
                g.drawPolyline(QPolygonF([QPointF(*x) for x in pieds]))
                t = nombre_fr(c.q1, 3) + (f" à {nombre_fr(q2, 3)}" if q2 != c.q1 else "") + " kN/m"
                k = pieds[len(pieds) // 2]
                if ecrire:
                    g.drawText(QPointF(k[0] + 3, k[1] - 4), t)
            else:
                p = A + u * min(c.a, lg)
                p1, p0 = self.ecran(p)[0], self.ecran(p - v * math.copysign(44, c.q1) / self.echelle)[0]
                self._fleche(g, p0, p1)
                g.drawText(QPointF(p0[0] + 4, p0[1] - 4), f"{nombre_fr(c.q1)} kN" + (".m" if c.genre == "moment" else ""))
        for c in cp:
            p = P[ind[c.point]]
            for k, (val, u) in enumerate(zip(c.vecteur, ["kN"] * 3 + ["kN.m"] * 3, strict=True)):
                if val:
                    v = np.eye(3)[k % 3]
                    p1, p0 = self.ecran(p)[0], self.ecran(p - v * math.copysign(46, val) / self.echelle)[0]
                    self._fleche(g, p0, p1)
                    g.drawText(QPointF(p0[0] + 4, p0[1] - 4), f"{nombre_fr(val)} {u}")

    def _resultat(self, g, barres):
        r, src = self.resultat, self.source
        connues = [b for b in barres if b.id in r._t]
        n = 21 if len(connues) < 300 else 5
        g.setFont(self._police(11, True))
        if self.grandeur == "u":
            d = {b.id: r.deformee(src, b.id, n) if src not in r.formes else r.forme(src, b.id) for b in connues}
            maxi = max((float(np.linalg.norm(x["u"], axis=1).max()) for x in d.values()), default=0)
            if maxi <= 0:
                return
            k = 55 / self.echelle / maxi * self.amplitude
            g.setPen(QPen(QColor(MINIUM), 2.2))
            pic = None
            for x in d.values():
                e = self.ecran(x["position"] + k * x["u"])
                g.drawPolyline(QPolygonF([QPointF(*p) for p in e]))
                nu = np.linalg.norm(x["u"], axis=1)
                i = int(np.argmax(nu))
                if nu[i] == maxi:
                    pic = (e[i], nu[i])
            if pic and src not in r.formes:
                self._valeur(g, pic[0], f"{nombre_fr(pic[1] * 1000, 4)} mm")
            if src in r.formes:
                i = src.removeprefix("Flambement ")
                a, modes = r.complements.get("alpha_cr", {}).get(i), r.complements.get("modes", [])
                self._legende(g, f"{src}, αcr = {nombre_fr(a, 4)}. Échelle arbitraire" if a else f"{src}, {nombre_fr(modes[int(src[5:]) - 1]['frequence'], 4)} Hz. Échelle arbitraire"
                              if src.startswith("Mode ") else src)
            else:
                self._legende(g, f"Déformée amplifiée {nombre_fr(k, 3)} fois")
            return
        d = {b.id: r.efforts(src, b.id, n) for b in connues}
        maxi = max((float(np.abs(x[self.grandeur]).max()) for x in d.values()), default=0)
        axe, signe = AXE_TRACE[self.grandeur]
        if maxi < 1e-9:
            self._legende(g, "Effort nul partout")
            return
        k = 55 / self.echelle / maxi * self.amplitude
        unite = "kN" if self.grandeur in ("N", "Vy", "Vz") else "kN.m"
        etiquettes = []
        for b in connues:
            x = d[b.id]
            t = r._t[b.id]
            R, o = r.rotation[t[0]], r.noeuds[r.connexion[t[0], 0]] + r.excentre[t[0]]
            v = R[axe]
            if np.hypot(v @ self.d, v @ self.h) < 0.2:  # tracé vu par la tranche : on le rabat dans l'autre plan
                v = R[3 - axe]
            base = o + np.outer(x["x"], R[0])
            e0, e1 = self.ecran(base), self.ecran(base + np.outer(signe * k * x[self.grandeur], v))
            pol = QPolygonF([QPointF(*p) for p in e0] + [QPointF(*p) for p in e1[::-1]])
            c = QColor(MINIUM)
            c.setAlpha(45)
            g.setBrush(QBrush(c))
            g.setPen(QPen(QColor(MINIUM), 1.5))
            g.drawPolygon(pol)
            y = x[self.grandeur]
            for i in {int(np.argmax(y)), int(np.argmin(y))}:
                if abs(y[i]) > 0.02 * maxi and (len(connues) < 60 or b.id in self.barres_sel or abs(y[i]) > 0.98 * maxi):
                    etiquettes.append((e1[i], f"{nombre_fr(float(y[i]), 4)}"))
        occupes = []
        for p, t in sorted(etiquettes, key=lambda z: -abs(float(z[1].replace(",", ".").replace("\u202f", "").split("·")[0]))):
            if all(abs(p[0] - q[0]) > 42 or abs(p[1] - q[1]) > 15 for q in occupes):
                occupes.append(p)
                self._valeur(g, p, t)
        self._legende(g, f"{next(n for n, c in DIAGRAMMES.items() if c == self.grandeur)}, en {unite}. {src}. Maximum {nombre_fr(maxi, 4)} {unite}")

    def _valeur(self, g, p, t):
        r = QRectF(p[0] + 4, p[1] - 17, g.fontMetrics().horizontalAdvance(t) + 8, 17)
        g.setPen(Qt.PenStyle.NoPen)
        g.setBrush(QColor(255, 255, 255, 215))
        g.drawRect(r)
        g.setPen(QColor(ENCRE))
        g.drawText(r, Qt.AlignmentFlag.AlignCenter, t)

    def _legende(self, g, t):
        g.setPen(QColor(ENCRE))
        g.setFont(self._police(12, True))
        g.drawText(QPointF(12, 22), t)
