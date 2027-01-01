"""Vue 3D filaire de la structure, dessinée par Qt : axes, appuis, liaisons, charges, déformée, diagrammes, enveloppes et réactions.

Aucune carte graphique n'est nécessaire. La vue affiche des données ; elle ne calcule aucun effort.
Projections et choix des traits sont faits par tableaux entiers : une ossature de plusieurs dizaines de milliers de barres reste manipulable.
"""

from __future__ import annotations

import math

import numpy as np
from PySide6.QtCore import QLineF, QPoint, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from ..domaine.erreurs import DonneesInvalides
from ..rapports.donnees import nombre_fr
from ..structure.analytique import axes_locaux
from ..structure.modele import ModeleStructure
from .style import ACIER, ACIER_CLAIR, BLEU, ENCRE, MINIUM, VERT

VUES = {"3D": (-55.0, 22.0), "Face XZ": (-90.0, 0.0), "Dessus XY": (-90.0, 90.0), "Côté YZ": (0.0, 0.0)}
DIAGRAMMES = {"Aucun": None, "Déformée": "u", "Effort normal N": "N", "Effort tranchant Vz": "Vz", "Moment My": "My", "Effort tranchant Vy": "Vy",
              "Moment Mz": "Mz", "Torsion Mt": "Mt", "Réactions d'appui": "R"}
# Résultats des panneaux, ajoutés à la liste quand la structure en a. Efforts par mètre, dans les axes du panneau (x : du premier au deuxième coin).
DIAGRAMMES_PANNEAUX = {"Panneaux : contrainte équivalente": "P:vm", "Panneaux : effort nx": "P:nx", "Panneaux : effort ny": "P:ny", "Panneaux : cisaillement nxy": "P:nxy", "Panneaux : moment mx": "P:mx",
                       "Panneaux : moment my": "P:my", "Panneaux : moment mxy": "P:mxy", "Panneaux : tranchant qx": "P:qx", "Panneaux : tranchant qy": "P:qy"}
ENVELOPPE = "≡"  # source « ≡ELU » : minimum et maximum de toutes les combinaisons de ce type
FLUIDE = 6000  # barres visibles au-delà desquelles le dessin s'allège pendant un mouvement
# Direction locale du tracé : les moments sont dessinés du côté tendu.
AXE_TRACE = {"N": (2, 1), "Vz": (2, 1), "My": (2, -1), "Vy": (1, 1), "Mz": (1, -1), "Mt": (2, 1)}
ABSENTE = "#B4C0C8"


def degrade(x: float) -> QColor:
    """Du bleu au rouge par le gris clair, lisible sans distinguer le rouge du vert."""
    x = min(1.0, max(0.0, float(x)))
    pts = [(0.0, (44, 95, 138)), (0.25, (127, 178, 209)), (0.5, (232, 234, 235)), (0.75, (227, 160, 80)), (1.0, (168, 38, 28))]
    for (a, p), (b, q) in zip(pts, pts[1:], strict=False):
        if x <= b:
            t = (x - a) / (b - a)
            return QColor(*(round(u + (v - u) * t) for u, v in zip(p, q, strict=True)))
    return QColor(*pts[-1][1])


class _Geometrie:
    """Points et barres du modèle en tableaux, préparés une fois par modèle."""

    def __init__(self, m: ModeleStructure):
        self.points = [p.id for p in m.points]
        self.ind = {p: k for k, p in enumerate(self.points)}
        self.P = np.array([p.xyz for p in m.points], float).reshape(-1, 3)
        self.liste = [b for b in m.barres if b.i in self.ind and b.j in self.ind]
        self.barres = [b.id for b in self.liste]
        self.rang = {b: k for k, b in enumerate(self.barres)}
        self.I = np.array([self.ind[b.i] for b in self.liste], int)
        self.J = np.array([self.ind[b.j] for b in self.liste], int)
        libre = lambda r: "My" in r or "Mz" in r  # noqa: E731
        self.rot_i = np.array([libre(b.relache_i) for b in self.liste], bool)
        self.rot_j = np.array([libre(b.relache_j) for b in self.liste], bool)
        try:
            self.charges = m.charges_effectives  # celles des surfaces comprises
        except DonneesInvalides:  # surface à corriger : l'écran le dit, la vue montre le reste
            self.charges = m.charges_barres
        self.appuis = [(a, self.ind[a.point]) for a in m.appuis if a.point in self.ind]


def files_et_niveaux(m: ModeleStructure) -> tuple[list[tuple[str, float]], list[tuple[str, float]], list[tuple[str, float]]]:
    """Repères de lecture tirés du modèle : files 1, 2, 3… selon X et A, B, C… selon Y, au droit des appuis ; niveaux au droit des barres horizontales. Aucune donnée enregistrée."""
    P = {p.id: p.xyz for p in m.points}

    def distincts(v, pas=0.05):
        r: list[float] = []
        for x in sorted(v):
            if not r or x - r[-1] > pas:
                r.append(x)
        return r

    def lettre(k):
        t = ""
        k += 1
        while k:
            k, q = divmod(k - 1, 26)
            t = chr(65 + q) + t
        return t

    ap = [P[a.point] for a in m.appuis if a.point in P]
    z = [P[b.i][2] for b in m.barres if b.i in P and b.j in P and abs(P[b.i][2] - P[b.j][2]) < 1e-3]
    xs, ys, zs = distincts(p[0] for p in ap), distincts(p[1] for p in ap), distincts([*(p[2] for p in ap), *z])
    return [(str(k + 1), x) for k, x in enumerate(xs)], [(lettre(k), y) for k, y in enumerate(ys)], [(f"{x:+.2f} m".replace(".", ","), x) for x in zs]


class Vue3D(QWidget):
    selection_changee = Signal()
    double_clic = Signal(str, str)  # genre, identifiant
    point_choisi = Signal(object)  # identifiant existant, ou (x, y, z)
    menu_demande = Signal(QPoint)  # clic droit, position globale
    vue_changee = Signal(str)
    filtre_change = Signal()

    def __init__(self):
        super().__init__()
        self.setMinimumSize(360, 260)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("Vue de la structure")
        self.m = ModeleStructure()
        self._geo = _Geometrie(self.m)
        self.barres_sel: set[str] = set()
        self.points_sel: set[str] = set()
        self.panneau_sel = ""
        self._maxi_u = 0.0  # plus fort déplacement dessiné, panneaux compris
        self.alertes: set[tuple[str, str]] = set()
        self.noms, self.charges, self.sections, self.reperes = True, True, False, False
        self.cachees: set[str] = set()
        self.isolees: set[str] | None = None
        self.coupe: tuple[int, float, float] | None = None  # axe, de, à (m) : tranche du modèle
        self.couleurs: dict[str, str] | None = None  # couleur de chaque barre, avec sa légende
        self.legende_couleurs: tuple[str, list[tuple[str, str]]] = ("", [])
        self.absentes: set[str] = set()  # barres qui ne sont pas en place dans l'état provisoire affiché
        self.decrire = None  # barre → complément de l'infobulle
        self._masque = None
        self.cas_visible = ""
        self.resultat = self.source = self.grandeur = None
        self._trace: tuple | None = None
        self.amplitude = 1.0
        self.dessin, self.depart, self.pas = False, None, 0.5
        self._pos = self._depuis = None
        self._bouge = False
        self._lasso: tuple[QPointF, QPointF] | None = None
        self._survol = None
        self._mouvement = False
        self._cadree = True
        self._repos = QTimer(self)
        self._repos.setSingleShot(True)
        self._repos.setInterval(180)
        self._repos.timeout.connect(self._au_repos)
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

    def ajuster(self, barres=None):
        """Cadre ce qui est visible, ou seulement ces barres."""
        if self.m.points:
            g, p = self._geo, self._geo.P
            k = [g.rang[b] for b in barres if b in g.rang] if barres else np.nonzero(self.visibles())[0] if self.filtre_actif else []
            if len(k):
                p = g.P[np.unique(np.concatenate([g.I[k], g.J[k]]))]
            self.centre = (p.min(axis=0) + p.max(axis=0)) / 2
            e = np.array([(p - self.centre) @ self.d, (p - self.centre) @ self.h])
            l, h = np.ptp(e[0]) + 1e-6, np.ptp(e[1]) + 1e-6
            self.centre = self.centre + self.d * (e[0].max() + e[0].min()) / 2 + self.h * (e[1].max() + e[1].min()) / 2
            self.echelle = min(max(80, self.width() - 170) / max(l, 1), max(60, self.height() - 150) / max(h, 1), 250)
        self._cadree = barres is None
        self.update()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self._cadree:  # tant que l'utilisateur n'a pas bougé la vue, elle reste cadrée
            self.ajuster()

    def ecran(self, p) -> np.ndarray:
        r = np.atleast_2d(np.asarray(p, float)) - self.centre
        return np.stack([self.width() / 2 + r @ self.d * self.echelle, self.height() / 2 - r @ self.h * self.echelle], axis=1)

    def monde(self, pos: QPointF) -> np.ndarray:
        """Point du plan de la vue passant par le centre (vues à plat seulement)."""
        return self.centre + self.d * (pos.x() - self.width() / 2) / self.echelle + self.h * (self.height() / 2 - pos.y()) / self.echelle

    # -- filtre d'affichage : ce qui est caché reste dans le modèle et dans le calcul

    @property
    def filtre_actif(self) -> bool:
        return bool(self.cachees) or self.isolees is not None or self.coupe is not None

    def visibles(self) -> np.ndarray:
        """Barres montrées, dans l'ordre du modèle."""
        if self._masque is None:
            g = self._geo
            v = np.ones(len(g.barres), bool)
            if self.isolees is not None:
                v &= np.array([b in self.isolees for b in g.barres], bool)
            if self.cachees:
                v &= np.array([b not in self.cachees for b in g.barres], bool)
            if self.coupe is not None and len(v):  # une barre est montrée si elle passe dans la tranche
                axe, lo, hi = self.coupe
                a, b = g.P[g.I, axe], g.P[g.J, axe]
                v &= (np.maximum(a, b) >= lo - 1e-6) & (np.minimum(a, b) <= hi + 1e-6)
            self._masque = v
        return self._masque

    def _filtrer(self):
        self._masque = self._trace = None
        self.update()
        self.filtre_change.emit()

    def masquer(self, barres):
        self.cachees |= set(barres)
        self.barres_sel -= self.cachees
        self._filtrer()
        self.selection_changee.emit()

    def isoler(self, barres):
        self.isolees = set(barres) or None
        self.cachees -= set(barres)
        self._filtrer()
        self.ajuster()

    def tout_montrer(self):
        self.isolees, self.cachees, self.coupe = None, set(), None
        self._filtrer()

    def couper(self, coupe: tuple[int, float, float] | None):
        self.coupe = coupe
        self._filtrer()

    def colorer(self, couleurs: dict[str, str] | None, titre: str = "", legende=()):
        self.couleurs, self.legende_couleurs = couleurs, (titre, list(legende))
        self.update()

    # -- vues enregistrées

    def etat_vue(self) -> dict:
        return {"vue": self.vue, "angles": list(self._angles), "centre": self.centre.tolist(), "echelle": self.echelle, "cachees": sorted(self.cachees),
                "isolees": None if self.isolees is None else sorted(self.isolees), "coupe": self.coupe}

    def reprendre_vue(self, d: dict) -> None:
        self.vue = d["vue"]
        self._angles = tuple(float(x) for x in d["angles"])
        self._cadre()
        self.centre, self.echelle = np.array(d["centre"], float), float(d["echelle"])
        connues = set(self._geo.rang)
        self.cachees = set(d.get("cachees") or ()) & connues
        self.isolees = (set(d["isolees"]) & connues or None) if d.get("isolees") else None
        self.coupe = tuple(d["coupe"]) if d.get("coupe") else None
        self._cadree = False
        self._filtrer()

    # -- données

    def definir(self, m: ModeleStructure, garder=True):
        neuf = not self.m.points and m.points
        self.m, self._geo = m, _Geometrie(m)
        self._masque = self._trace = None
        ids_b, ids_p = {b.id for b in m.barres}, {p.id for p in m.points}
        self.cachees &= ids_b
        if self.isolees is not None:
            self.isolees = self.isolees & ids_b or None
        if self.couleurs is not None:  # couleurs d'un résultat : elles ne valent que pour le modèle qui l'a produit
            self.couleurs = None
        self.barres_sel &= ids_b
        self.points_sel &= ids_p
        if self.depart not in ids_p:
            self.depart = None
        if neuf or not garder:
            self.ajuster()
        self.update()

    def montrer_resultat(self, resultat, source, grandeur, amplitude=1.0):
        if (resultat, source, grandeur) != (self.resultat, self.source, self.grandeur):
            self._trace = None
        self.resultat, self.source, self.grandeur, self.amplitude = resultat, source, grandeur, amplitude
        self.update()

    def choisir(self, barres=(), points=()):
        self.barres_sel, self.points_sel = set(barres), set(points)
        self.update()
        self.selection_changee.emit()

    # -- souris

    def _points_visibles(self) -> np.ndarray:
        g = self._geo
        v = np.ones(len(g.points), bool)
        if self.filtre_actif:
            v[:] = False
            k = self.visibles()
            v[g.I[k]] = v[g.J[k]] = True
        return v

    def _sous(self, pos: QPointF) -> tuple[str, str] | None:
        g = self._geo
        if not len(g.P):
            return None
        q = np.array([pos.x(), pos.y()])
        e = self.ecran(g.P)
        d = np.where(self._points_visibles(), np.linalg.norm(e - q, axis=1), np.inf)
        k = int(np.argmin(d))
        if d[k] < 9:
            return "point", g.points[k]
        vus = np.nonzero(self.visibles())[0]
        if not len(vus):
            return None
        a, b = e[g.I[vus]], e[g.J[vus]]
        v = b - a
        n = np.maximum((v**2).sum(axis=1), 1e-9)
        t = np.clip(((q - a) * v).sum(axis=1) / n, 0, 1)
        d = np.linalg.norm(a + t[:, None] * v - q, axis=1)
        k = int(np.argmin(d))
        return ("barre", g.barres[vus[k]]) if d[k] < 7 else None

    def dans_cadre(self, p0: QPointF, p1: QPointF) -> list[str]:
        """Barres prises dans un rectangle de l'écran. De gauche à droite : entières ; de droite à gauche : tout ce qu'il touche."""
        g, vus = self._geo, np.nonzero(self.visibles())[0]
        if not len(vus):
            return []
        lo = np.array([min(p0.x(), p1.x()), min(p0.y(), p1.y())])
        hi = np.array([max(p0.x(), p1.x()), max(p0.y(), p1.y())])
        e = self.ecran(g.P)
        a, b = e[g.I[vus]], e[g.J[vus]]
        dedans = lambda x: ((x >= lo) & (x <= hi)).all(axis=1)  # noqa: E731
        if p1.x() >= p0.x():
            pris = dedans(a) & dedans(b)
        else:  # part [t0, t1] du segment comprise entre les bords, direction par direction
            d = b - a
            with np.errstate(divide="ignore", invalid="ignore"):
                u, v = (lo - a) / d, (hi - a) / d
            plat = np.abs(d) < 1e-9
            t0 = np.where(plat, np.where((a >= lo) & (a <= hi), -np.inf, np.inf), np.minimum(u, v)).max(axis=1)
            t1 = np.where(plat, np.inf, np.maximum(u, v)).min(axis=1)
            pris = np.maximum(t0, 0) <= np.minimum(t1, 1)
        return [g.barres[k] for k in vus[pris]]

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
        self._pos, self._depuis, self._bouge = e.position(), e.position(), False

    def _en_mouvement(self):
        self._mouvement, self._cadree = True, False
        self._repos.start()

    def _au_repos(self):
        self._mouvement = False
        self.update()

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
        if e.buttons() & Qt.MouseButton.LeftButton and e.modifiers() & Qt.KeyboardModifier.ControlModifier and not self.dessin or self._lasso:
            self._lasso = (self._depuis, e.position())
            self.update()
            return
        self._en_mouvement()
        plat = self.vue != "3D" and self.vue in VUES
        if e.buttons() & Qt.MouseButton.LeftButton and not plat and not e.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            az, el = self._angles
            self._angles = (az - d.x() * 0.008, max(-math.pi / 2, min(math.pi / 2, el + d.y() * 0.008)))
            self.vue = "libre"
            self._cadre()
            self.vue_changee.emit("libre")
        else:
            self.centre = self.centre - self.d * d.x() / self.echelle + self.h * d.y() / self.echelle
        self.update()

    def mouseReleaseEvent(self, e):
        if self._lasso:
            pris = self.dans_cadre(*self._lasso)
            self._lasso = self._pos = None
            self.barres_sel |= set(pris)
            self.update()
            self.selection_changee.emit()
            return
        if self._pos is not None and not self._bouge and e.button() == Qt.MouseButton.RightButton and not self.dessin:
            s = self._sous(e.position())
            if s and s[0] == "barre" and s[1] not in self.barres_sel:
                self.choisir([s[1]])
            self._pos = None
            self.menu_demande.emit(e.globalPosition().toPoint())
            return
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
        self._en_mouvement()
        self.update()

    def keyPressEvent(self, e):
        """Flèches : déplacer. + et - : zoom. F : ajuster. 1 à 4 : vues. H : masquer. I : isoler. A : tout montrer. Échap : ne plus rien choisir."""
        k, K = e.key(), Qt.Key
        if e.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier):
            return super().keyPressEvent(e)
        pas = 60 / self.echelle
        if k in (K.Key_Left, K.Key_Right, K.Key_Up, K.Key_Down):
            self.centre = self.centre + {K.Key_Left: -self.d, K.Key_Right: self.d, K.Key_Up: self.h, K.Key_Down: -self.h}[k] * pas
        elif k in (K.Key_Plus, K.Key_Equal, K.Key_Minus):
            self.echelle = min(5000.0, max(0.5, self.echelle * (1 / 1.2 if k == K.Key_Minus else 1.2)))
        elif k == K.Key_F:
            self.ajuster(self.barres_sel or None)
        elif K.Key_1 <= k <= K.Key_4:
            nom = list(VUES)[k - K.Key_1]
            self.definir_vue(nom)
            self.vue_changee.emit(nom)
        elif k == K.Key_H and self.barres_sel:
            self.masquer(self.barres_sel)
        elif k == K.Key_I and self.barres_sel:
            self.isoler(self.barres_sel)
        elif k == K.Key_A:
            self.tout_montrer()
        elif k == K.Key_Escape:
            self.choisir()
        else:
            return super().keyPressEvent(e)
        self.update()
        return None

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
        t = f"{b.id} {b.nature} — {b.profil or 'sans profilé'}, {nombre_fr(self.m.longueur(b), 5)} m"
        return t + (f"\n{x}" if self.decrire and (x := self.decrire(b.id)) else "")

    # -- dessin

    def paintEvent(self, _):
        g = QPainter(self)
        self._leger = self._mouvement and int(self.visibles().sum()) > FLUIDE
        g.setRenderHint(QPainter.RenderHint.Antialiasing, not self._leger)
        g.fillRect(self.rect(), QColor("white"))
        self._grille(g)
        if self.m.points:
            self._structure(g)
        else:
            g.setPen(QColor(ACIER))
            g.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Aucune géométrie.\nUtilisez « Générer », ou ajoutez des points et des barres.")
        self._trieedre(g)
        if self._lasso:
            c = QColor(BLEU if self._lasso[1].x() >= self._lasso[0].x() else VERT)
            g.setPen(QPen(c, 1, Qt.PenStyle.SolidLine if self._lasso[1].x() >= self._lasso[0].x() else Qt.PenStyle.DashLine))
            c.setAlpha(28)
            g.setBrush(c)
            g.drawRect(QRectF(*self._lasso).normalized())
        g.end()

    def _grille(self, g):
        p = self._geo.P if len(self._geo.P) else np.array([[0, 0, 0], [10, 0, 5.0]])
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

    def _segments(self, a: np.ndarray, b: np.ndarray) -> list[QLineF]:
        """Traits dont l'encombrement touche l'écran."""
        L, H = self.width(), self.height()
        lo, hi = np.minimum(a, b), np.maximum(a, b)
        k = (hi[:, 0] >= -4) & (lo[:, 0] <= L + 4) & (hi[:, 1] >= -4) & (lo[:, 1] <= H + 4)
        return [QLineF(*x) for x in np.hstack([a[k], b[k]]).tolist()]

    def _structure(self, g):
        m, geo = self.m, self._geo
        P, ind = geo.P, geo.ind
        e = self.ecran(P)
        vus = np.nonzero(self.visibles())[0]
        trace = self.resultat is not None and self.grandeur
        fin = "#9AA8B2" if trace else ACIER
        if self.reperes:
            self._files(g)
        if m.panneaux:
            self._panneaux(g, bool(trace))
        genre = np.full(len(vus), fin, dtype=object)
        epais = {fin: 1.6 if trace else 2.4 if len(vus) < 4000 else 1.4}
        if self.couleurs is not None:
            for n, k in enumerate(vus):
                c = self.couleurs.get(geo.barres[k], "#C9D1D6")
                genre[n] = c
            epais |= {c: 3.0 if len(vus) < 4000 else 1.8 for c in set(genre)}
        if self.absentes and trace:
            genre[[n for n, k in enumerate(vus) if geo.barres[k] in self.absentes]] = ABSENTE
            epais[ABSENTE] = 1.2
        if self.alertes or self.barres_sel:
            for n, k in enumerate(vus):
                i = geo.barres[k]
                if i in self.barres_sel:
                    genre[n] = MINIUM
                elif ("barre", i) in self.alertes:
                    genre[n] = "#A8261C"
        epais |= {MINIUM: 3.6, "#A8261C": 3.2} if self.alertes or self.barres_sel else {}
        a, z = e[geo.I[vus]], e[geo.J[vus]]
        for c in sorted(set(genre), key=lambda x: (x == MINIUM, x == "#A8261C", x)):
            k = genre == c
            g.setPen(QPen(QColor(c), 1.2 if self._leger else epais.get(c, 2.4), Qt.PenStyle.DotLine if c == ABSENTE else Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap if self._leger or len(vus) > 4000 else Qt.PenCapStyle.RoundCap))
            g.drawLines(self._segments(a[k], z[k]))
        pts_vus = self._points_visibles()
        if not self._leger:
            self._liaisons(g, vus, a, z)
            tenus = [(x, k) for x, k in geo.appuis if pts_vus[k]]
            if len(tenus) <= 1500 and self.echelle * (np.ptp(P, axis=0).max() + 1) / max(1, len(tenus)) ** 0.5 > 60:
                for x, k in tenus:
                    self._appui(g, x, P[k])
            elif tenus:
                q = e[[k for _, k in tenus]]
                g.setPen(QPen(QColor(VERT), 5))
                g.drawPointsNp(q[:, 0].copy(), q[:, 1].copy())
        if trace and not (self._leger and self.grandeur != "u"):
            self._resultat(g)
        elif self.charges and not trace:
            self._charges(g, ind, P)
        dense = len(m.points) > (40 if self.vue in ("3D", "libre") else 400)
        if not self._leger:
            g.setFont(self._police(11))
            # vus de loin, les points d'une grande structure se touchent et cachent les barres : ils reviennent en zoomant
            serres = len(vus) > 300 and float(np.median(np.linalg.norm(z - a, axis=1))) < 16
            if len(P) > 3000 and not serres:
                q = e[pts_vus]
                g.setPen(QPen(QColor(ENCRE), 2.2))
                g.drawPointsNp(q[:, 0].copy(), q[:, 1].copy())
            marques = self.points_sel | {i for q, i in self.alertes if q == "point"} | ({self.depart} if self.depart else set())
            for i in (geo.points if len(P) <= 3000 and not serres else marques):
                if i not in ind or (not pts_vus[ind[i]] and i not in marques):
                    continue
                x, y = e[ind[i]]
                sel, al = i in self.points_sel or i == self.depart, ("point", i) in self.alertes
                r = 5 if sel or al else 2.6
                g.setPen(Qt.PenStyle.NoPen)
                g.setBrush(QColor(MINIUM if sel else "#A8261C" if al else ENCRE))
                g.drawEllipse(QPointF(x, y), r, r)
                if (self.noms and not dense and not trace) or sel:
                    g.setPen(QColor(ENCRE))
                    g.drawText(QPointF(x + 6, y - 5), i)
        long = np.linalg.norm(z - a, axis=1) > 46
        a_nommer = np.nonzero(long & (a[:, 0] > -50) & (a[:, 0] < self.width() + 50) & (a[:, 1] > -50) & (a[:, 1] < self.height() + 50))[0]
        if (self.noms or self.sections) and len(a_nommer) < 160 and (not dense or len(vus) < 160 or len(a_nommer) < 60) and not trace and not self._leger:
            g.setFont(self._police(10))
            g.setPen(QColor(ACIER))
            for n in a_nommer:
                b = geo.liste[vus[n]]
                t = " ".join(x for x in ((b.id if self.noms else ""), (b.profil if self.sections else "")) if x)
                g.drawText(QPointF((a[n, 0] + z[n, 0]) / 2 + 4, (a[n, 1] + z[n, 1]) / 2 - 4), t)
        if self.couleurs is not None:
            self._echelle_couleurs(g)
        if self.absentes and trace:
            g.setFont(self._police(11))
            g.setPen(QColor(ACIER))
            g.drawText(QRectF(10, self.height() - 60, self.width() - 88, 18), Qt.AlignmentFlag.AlignLeft, "En pointillé : barres pas en place")
        if self.filtre_actif:
            g.setFont(self._police(11, True))
            g.setPen(QColor("#8A5A00"))
            g.drawText(QRectF(10, self.height() - 42, self.width() - 88, 18), Qt.AlignmentFlag.AlignLeft, f"Partiel : {len(vus)} barres sur {len(geo.barres)}. A : tout")
        if self.dessin and self.depart and getattr(self, "_souris", None) is not None:
            s = self._accrocher(self._souris)
            if s is not None:
                f = self.ecran(m.point(s).xyz if isinstance(s, str) else s)[0]
                g.setPen(QPen(QColor(MINIUM), 1.5, Qt.PenStyle.DashLine))
                g.drawLine(QLineF(*e[ind[self.depart]], *f))
                if not isinstance(s, str):
                    g.drawText(QPointF(f[0] + 8, f[1] - 8), " ; ".join(nombre_fr(v) for v in s) + " m")

    def _echelle_couleurs(self, g):
        titre, lignes = self.legende_couleurs
        g.setFont(self._police(11, True))
        titre_large = g.fontMetrics().horizontalAdvance(titre)  # le titre est en gras, plus large
        g.setFont(self._police(11))
        fm = g.fontMetrics()
        large = max([titre_large + 4, *(fm.horizontalAdvance(t) + 30 for _, t in lignes)], default=0) + 16
        haut = 24 + 17 * len(lignes)
        x, y = self.width() - large - 10, 34
        g.setPen(QPen(QColor("#D3DADF"), 1))
        g.setBrush(QColor(255, 255, 255, 235))
        g.drawRect(QRectF(x, y, large, haut))
        g.setPen(QColor(ENCRE))
        g.setFont(self._police(11, True))
        g.drawText(QPointF(x + 8, y + 16), titre)
        g.setFont(self._police(11))
        for k, (c, t) in enumerate(lignes):
            yy = y + 24 + 17 * k
            g.fillRect(QRectF(x + 8, yy + 4, 16, 8), QColor(c))
            g.setPen(QColor(ENCRE))
            g.drawText(QPointF(x + 30, yy + 12), t)

    def _files(self, g):
        """Files et niveaux tirés des appuis et des barres horizontales."""
        if getattr(self, "_reperes_de", None) is not self.m:
            self._reperes_de, self._reperes = self.m, files_et_niveaux(self.m)
        X, Y, Z = self._reperes
        lo, hi = self._geo.P.min(axis=0), self._geo.P.max(axis=0)
        marge = 46 / self.echelle
        g.setFont(self._police(11, True))
        plan = {"Face XZ": "x", "Côté YZ": "y"}.get(self.vue, "xy")
        dessus = None
        for axe, rep in ((0, X), (1, Y)):
            if "xy"[axe] not in plan:
                continue
            autre, occupe = 1 - axe, -1e9
            for nom, v in rep:
                a, b = np.array(lo), np.array(lo)
                a[axe] = b[axe] = v
                if plan == "xy":
                    a[autre], b[autre] = lo[autre] - marge, hi[autre] + marge / 2
                else:
                    a[2], b[2] = lo[2] - marge, hi[2] + marge / 2
                p, q = self.ecran(a)[0], self.ecran(b)[0]
                g.setPen(QPen(QColor("#B9C4CB"), 1, Qt.PenStyle.DashDotLine))
                g.drawLine(QLineF(*p, *q))
                cle = p[0] if plan != "xy" or axe == 0 else p[1] + p[0]
                if abs(cle - occupe) > 24:
                    occupe = cle
                    g.setPen(QPen(QColor(ACIER), 1.2))
                    g.setBrush(QColor("white"))
                    g.drawEllipse(QPointF(*p), 10, 10)
                    g.drawText(QRectF(p[0] - 14, p[1] - 9, 28, 18), Qt.AlignmentFlag.AlignCenter, nom)
        if self.vue != "Dessus XY":
            for nom, v in Z:
                a = np.array([lo[0], lo[1], v]) if plan != "xy" else np.array([hi[0], lo[1], v])
                b = np.array([hi[0], hi[1], v]) if plan != "xy" else a
                p = max(self.ecran([a, b]), key=lambda t: t[0])
                if dessus is not None and abs(p[1] - dessus) < 14:
                    continue
                dessus = p[1]
                g.setPen(QPen(QColor(ACIER), 1))
                g.drawLine(QLineF(p[0] + 8, p[1], p[0] + 40, p[1]))
                g.drawText(QPointF(p[0] + 12, p[1] - 3), nom)

    def _liaisons(self, g, vus, a, z):
        geo = self._geo
        v = z - a
        n = np.linalg.norm(v, axis=1)
        ici = (n >= 26) & (np.maximum(a, z)[:, 0] > 0) & (np.minimum(a, z)[:, 0] < self.width()) & (np.maximum(a, z)[:, 1] > 0) & (np.minimum(a, z)[:, 1] < self.height())
        if ici.sum() > 1500:
            return
        g.setPen(QPen(QColor(ENCRE), 1.4))
        g.setBrush(QColor("white"))
        u = v / np.maximum(n, 1e-9)[:, None]
        for k in np.nonzero(ici & geo.rot_i[vus])[0]:
            g.drawEllipse(QPointF(*(a[k] + 9 * u[k])), 3.4, 3.4)
        for k in np.nonzero(ici & geo.rot_j[vus])[0]:
            g.drawEllipse(QPointF(*(z[k] - 9 * u[k])), 3.4, 3.4)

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
        pts = self._points_visibles()
        montrees = {self._geo.barres[k] for k in np.nonzero(self.visibles())[0]}
        for c in self._geo.charges:
            if (not self.cas_visible or c.cas == self.cas_visible) and c.barre in montrees:
                cb.append(c)
        for c in m.charges_points:
            if (not self.cas_visible or c.cas == self.cas_visible) and c.point in ind:
                cp.append(c)
        if len(cb) + len(cp) > 90:
            self._legende(g, "Charges masquées : choisissez un cas, onglet Cas" if not self.cas_visible or len(cb) + len(cp) > 600 else "")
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
                g.drawText(QPointF(p0[0] + 4, p0[1] - 4), f"{nombre_fr(c.q1, 4)} kN" + (".m" if c.genre == "moment" else ""))
        for c in cp:
            p = P[ind[c.point]]
            for k, (val, u) in enumerate(zip(c.vecteur, ["kN"] * 3 + ["kN.m"] * 3, strict=True)):
                if val:
                    v = np.eye(3)[k % 3]
                    p1, p0 = self.ecran(p)[0], self.ecran(p - v * math.copysign(46, val) / self.echelle)[0]
                    self._fleche(g, p0, p1)
                    g.drawText(QPointF(p0[0] + 4, p0[1] - 4), f"{nombre_fr(val)} {u}")

    def _preparer_trace(self) -> tuple | None:
        """Courbes à dessiner, en tableaux : (rangs des tronçons, lignes de base (t, n, 3), valeurs [(t, n)…], côté du tracé (t, 3), déplacements ou None). Gardées tant que ni le résultat, ni la grandeur, ni le filtre ne changent."""
        if self._trace is None:
            r, src, geo = self.resultat, self.source, self._geo
            connues = [geo.barres[k] for k in np.nonzero(self.visibles())[0] if geo.barres[k] in r._t and geo.barres[k] not in self.absentes]
            if not connues:
                return None
            t, _ = r._rang(connues)
            n = 21 if len(t) < 300 else 9 if len(t) < 3000 else 5
            depart = r.noeuds[r.connexion[t, 0]] + r.excentre[t]
            base = depart[:, None] + (np.linspace(0, 1, n)[None] * r.longueur[t][:, None])[..., None] * r.rotation[t, 0][:, None]
            if self.grandeur == "u":
                if src in r.formes:
                    f = r.formes[src][:, :3]
                    u = np.stack([f[r.connexion[t, 0]], f[r.connexion[t, 1]]], axis=1)
                    base = np.stack([r.noeuds[r.connexion[t, 0]], r.noeuds[r.connexion[t, 1]]], axis=1)
                elif src.startswith(ENVELOPPE):
                    return None
                else:
                    u = r.deformees(src, t, n)[2]
                self._trace = (t, base, [], None, u)
            else:
                axe, signe = AXE_TRACE[self.grandeur]
                v = list(r.valeurs_extremes(r.sources(src[1:]), self.grandeur, t, n)) if src.startswith(ENVELOPPE) else [r.valeurs(src, self.grandeur, t, n)]
                self._trace = (t, base, v, (axe, signe), None)
        return self._trace

    def _reactions(self, g):
        r, src = self.resultat, self.source
        if src in r.formes or src.startswith(ENVELOPPE):
            self._legende(g, "Réactions : choisissez un cas ou une combinaison")
            return
        R, pts, ou = r.reactions_noeuds(src), self._points_visibles(), {p: k for k, p in enumerate(r.points)}
        tenus = [(a.point, k) for a, k in self._geo.appuis if a.point in ou and pts[k]]
        F = np.array([R[ou[p], :3] for p, _ in tenus]).reshape(-1, 3)
        maxi = float(np.abs(F).max(initial=0))
        if maxi < 1e-9:
            self._legende(g, "Aucune réaction")
            return
        g.setFont(self._police(10, True))
        for (_, k), f in zip(tenus, F, strict=True):
            for c in range(3):
                if abs(f[c]) < 0.01 * maxi:
                    continue
                v = np.eye(3)[c]
                lg = (16 + 44 * abs(f[c]) / maxi) * self.amplitude ** 0.5
                pointe = self.ecran(self._geo.P[k])[0]
                sens = np.array([v @ self.d, -(v @ self.h)]) * math.copysign(1, f[c])
                if np.linalg.norm(sens) < 0.15:
                    continue
                g.setPen(QPen(QColor(VERT), 1.8))
                g.setBrush(QColor(VERT))
                self._fleche(g, pointe - sens * lg, pointe)
                if len(tenus) <= 60:
                    p = pointe - sens * lg
                    self._valeur(g, p, nombre_fr(float(f[c]), 3))
        self._legende(g, f"Action des appuis sur la structure, en kN. {src}. Maximum {nombre_fr(maxi, 4)} kN")

    def _courbes(self, g, e: np.ndarray, epaisseur: float):
        """(t, n, 2) : lignes brisées. Beaucoup : tous leurs traits en un seul appel."""
        g.setPen(QPen(QColor(MINIUM), epaisseur))
        if len(e) <= 1500:
            for x in e:
                g.drawPolyline(QPolygonF([QPointF(*p) for p in x.tolist()]))
        else:
            g.drawLines(self._segments(e[:, :-1].reshape(-1, 2), e[:, 1:].reshape(-1, 2)))

    def _resultat(self, g):
        if self.grandeur == "R":
            self._reactions(g)
            return
        if self.grandeur.startswith("P:"):
            return
        r, src, x = self.resultat, self.source, self._preparer_trace()
        g.setFont(self._police(11, True))
        if x is None:
            self._legende(g, "Déformée : choisissez un cas ou une combinaison" if self.grandeur == "u" and src.startswith(ENVELOPPE) else "")
            return
        t, base, courbes, cote, u = x
        projeter = lambda p: self.ecran(p.reshape(-1, 3)).reshape(*p.shape[:2], 2)  # noqa: E731
        if u is not None:
            nu = np.linalg.norm(u, axis=2)
            maxi = float(nu.max(initial=0))
            if maxi <= 0:
                return
            k = 55 / self.echelle / (max(maxi, self._maxi_u) if self.m.panneaux and r.mailles is not None else maxi) * self.amplitude
            e = projeter(base + k * u)
            self._courbes(g, e, 2.2 if len(t) < 4000 else 1.2)
            if src in r.formes:
                i = src.removeprefix("Flambement ")
                a, modes = r.complements.get("alpha_cr", {}).get(i), r.complements.get("modes", [])
                self._legende(g, f"{src}, αcr = {nombre_fr(a, 4)}. Échelle arbitraire" if a else f"{src}, {nombre_fr(modes[int(src[5:]) - 1]['frequence'], 4)} Hz. Échelle arbitraire"
                              if src.startswith("Mode ") else src)
            else:
                i = np.unravel_index(int(np.argmax(nu)), nu.shape)
                self._valeur(g, e[i], f"{nombre_fr(maxi * 1000, 4)} mm")
                self._legende(g, f"Déformée amplifiée {nombre_fr(k, 3)} fois. {src}")
            return
        maxi = max(float(np.abs(v).max(initial=0)) for v in courbes)
        if maxi < 1e-9:
            self._legende(g, "Effort nul partout")
            return
        haut = min(55, max(6, 0.6 * float(np.median(r.longueur[t])) * self.echelle)) if len(t) > 600 else 55  # dans une ossature dense, un diagramme plus haut que sa barre cache les autres
        k = haut / self.echelle / maxi * self.amplitude
        unite = "kN" if self.grandeur in ("N", "Vy", "Vz") else "kN.m"
        axe, signe = cote
        v = r.rotation[t, axe]
        tranche = np.hypot(v @ self.d, v @ self.h) < 0.2  # tracé vu par la tranche : on le rabat dans l'autre plan
        v = np.where(tranche[:, None], r.rotation[t, 3 - axe], v)
        e0 = projeter(base)
        etiquettes, nb = [], len({r.barres[q] for q in t}) if len(t) < 400 else len(t)
        for val in courbes:
            e1 = projeter(base + (signe * k * val)[..., None] * v[:, None])
            if len(t) <= 1500:
                c = QColor(MINIUM)
                c.setAlpha(45)
                g.setBrush(QBrush(c))
                g.setPen(Qt.PenStyle.NoPen)
                for p0, p1 in zip(e0.tolist(), e1.tolist(), strict=True):
                    g.drawPolygon(QPolygonF([QPointF(*p) for p in p0] + [QPointF(*p) for p in p1[::-1]]))
            self._courbes(g, e1, 1.5 if len(t) < 4000 else 1.0)
            g.setPen(QPen(QColor(MINIUM), 1.0))
            fort = np.abs(val[:, [0, -1]]) > 0.01 * maxi
            g.drawLines(self._segments(np.concatenate([e0[fort[:, 0], 0], e0[fort[:, 1], -1]]), np.concatenate([e1[fort[:, 0], 0], e1[fort[:, 1], -1]])))
            seuil = 0.02 if nb < 60 else 0.98
            pics = np.nonzero(np.abs(val).max(axis=1) > seuil * maxi)[0]
            if self.barres_sel and len(self.barres_sel) < 60:
                pics = np.union1d(pics, np.array([n for n in range(len(t)) if r.barres[t[n]] in self.barres_sel], int))  # la barre choisie peut être masquée : liste vide
            for n in pics[:400]:
                for i in {int(np.argmax(val[n])), int(np.argmin(val[n]))}:
                    if abs(val[n, i]) > 0.02 * maxi:
                        etiquettes.append((e1[n, i], float(val[n, i])))
        occupes = []
        for p, w in sorted(etiquettes, key=lambda z: -abs(z[1])):
            if len(occupes) < 120 and all(abs(p[0] - q[0]) > 42 or abs(p[1] - q[1]) > 15 for q in occupes):
                occupes.append(p)
                self._valeur(g, p, nombre_fr(w, 4))
        nom = next(n for n, c in DIAGRAMMES.items() if c == self.grandeur)
        self._legende(g, f"{nom}, en {unite}. " + (f"Enveloppe {src[1:]}, minimum et maximum de {len(r.sources(src[1:]))} combinaisons" if src.startswith(ENVELOPPE) else src) + f". Maximum {nombre_fr(maxi, 4)} {unite}")

    def _valeur(self, g, p, t):
        r = QRectF(p[0] + 4, p[1] - 17, g.fontMetrics().horizontalAdvance(t) + 8, 17)
        g.setPen(Qt.PenStyle.NoPen)
        g.setBrush(QColor(255, 255, 255, 215))
        g.drawRect(r)
        g.setPen(QColor(ENCRE))
        g.drawText(r, Qt.AlignmentFlag.AlignCenter, t)

    def _panneaux(self, g, trace: bool):
        """Panneaux : simples surfaces, ou mailles colorées par le résultat choisi, ou déformées."""
        r, src = self.resultat, self.source
        if self.filtre_actif:
            return
        if not trace or (self.grandeur != "u" and not self.grandeur.startswith("P:")):
            for p in self.m.panneaux:
                if all(c in self._geo.ind for c in p.points):
                    e = self.ecran(self._geo.P[[self._geo.ind[c] for c in p.points]])
                    sel = p.id == self.panneau_sel
                    c = QColor(MINIUM if sel else BLEU)
                    c.setAlpha(70 if sel else 34)
                    g.setBrush(c)
                    g.setPen(QPen(QColor(MINIUM if sel else BLEU), 1.6 if sel else 0.8))
                    g.drawPolygon(QPolygonF([QPointF(*x) for x in e]))
                    if self.noms and not trace:
                        g.setPen(QColor(BLEU))
                        g.setFont(self._police(11, True))
                        g.drawText(QPointF(*e.mean(axis=0)), p.id)
            return
        if r.mailles is None:
            return
        X = r.noeuds
        if self.grandeur == "u":
            if src.startswith(ENVELOPPE):
                return
            u = r.formes[src][:, :3] if src in r.formes else r.deplacement_noeuds(src)[:, :3]
            maxi = float(np.linalg.norm(u, axis=1).max(initial=0))
            if maxi <= 0:
                return
            if (x := self._preparer_trace()) is not None and x[4] is not None:  # même échelle pour les barres et les panneaux
                maxi = max(maxi, float(np.linalg.norm(x[4], axis=2).max(initial=0)))
            self._maxi_u = maxi
            X = X + 55 / self.echelle / maxi * self.amplitude * u
        coins = X[r.mailles]
        e = self.ecran(coins.reshape(-1, 3)).reshape(-1, 4, 2)
        ordre = np.argsort((coins.mean(axis=1) - self.centre) @ self.o)  # les mailles proches cachent les lointaines
        g.setPen(QPen(QColor(255, 255, 255, 120), 0.5))
        if self.grandeur == "u":
            c = QColor(BLEU)
            c.setAlpha(60)
            g.setBrush(c)
            for k in ordre:
                g.drawPolygon(QPolygonF([QPointF(*x) for x in e[k]]))
            return
        v, titre, unite = self._valeurs_panneaux()
        bas, haut = float(v.min()), float(v.max())
        if self.grandeur == "P:vm":
            bas = 0.0
        else:
            haut = max(abs(bas), abs(haut))
            bas = -haut
        if haut <= bas:
            haut = bas + 1.0
        for k in ordre:
            c = degrade((v[k] - bas) / (haut - bas))
            g.setBrush(c)
            g.drawPolygon(QPolygonF([QPointF(*x) for x in e[k]]))
        k = int(np.argmax(np.abs(v)))
        self._legende(g, f"{titre}. {src.removeprefix(ENVELOPPE)}. Maximum {nombre_fr(float(v[k]), 4)} {unite}, {r.panneaux[k]}")
        x0, y0, h = self.width() - 92, 44, 150
        for i in range(h):
            g.setPen(QPen(degrade(1 - i / h), 1))
            g.drawLine(QPointF(x0, y0 + i), QPointF(x0 + 14, y0 + i))
        g.setPen(QColor(ENCRE))
        g.setFont(self._police(10))
        for i in range(5):
            g.drawText(QPointF(x0 + 18, y0 + 4 + i * h / 4), nombre_fr(haut - i * (haut - bas) / 4, 3))
        g.drawText(QPointF(x0, y0 - 8), unite)
        g.setBrush(Qt.BrushStyle.NoBrush)

    def _valeurs_panneaux(self) -> tuple[np.ndarray, str, str]:
        """Valeur de chaque maille pour le résultat choisi. Enveloppe : la plus forte en valeur absolue, avec son signe."""
        from ..structure.panneaux import EFFORTS_PANNEAU

        r, src, quoi = self.resultat, self.source, self.grandeur[2:]
        cle = (src, quoi, r.signature(src) if not src.startswith(ENVELOPPE) else tuple(r.sources(src[1:])))
        if getattr(self, "_mailles_de", None) != (id(r), cle):
            sources = r.sources(src[1:]) if src.startswith(ENVELOPPE) else [src]
            if quoi == "vm":
                v = r.von_mises(sources)[0]
            else:
                t = np.array([r.efforts_panneaux(s)[:, list(EFFORTS_PANNEAU).index(quoi)] for s in sources])
                v = t[np.abs(t).argmax(axis=0), np.arange(t.shape[1])]
            self._mailles_de, self._mailles = (id(r), cle), v
        return self._mailles, "Contrainte équivalente des panneaux" if quoi == "vm" else f"Panneaux, {quoi}", "MPa" if quoi == "vm" else EFFORTS_PANNEAU[quoi]

    def _legende(self, g, t):
        g.setPen(QColor(ENCRE))
        g.setFont(self._police(12, True))
        g.drawText(QPointF(12, 22), t)
