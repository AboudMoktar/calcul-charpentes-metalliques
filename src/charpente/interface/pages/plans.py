from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QImage, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QCheckBox, QFileDialog, QGraphicsPathItem, QGraphicsScene, QGraphicsView, QLineEdit, QSpinBox, QSplitter, QVBoxLayout, QWidget

from ...domaine.erreurs import DonneesInvalides
from ...plans import dxf, fond, ifc, ocr, pdf
from ..composants import Formulaire, Page, Tableau, bloc, bouton, confirmer, libelle, ligne, lire_nombre, liste, recherche, tenter
from ..style import ACIER, ENCRE, MINIUM
from .elements import NATURES


class Vue(QGraphicsView):
    """Vue 2D : molette pour zoomer, glisser pour déplacer, clic sur une barre pour la choisir."""

    def __init__(self, au_choix):
        super().__init__()
        self.setScene(QGraphicsScene(self))
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setBackgroundBrush(QBrush(QColor("white")))
        self.setFrameShape(self.Shape.NoFrame)
        self.setMinimumSize(320, 240)
        self.au_choix, self.barres, self._depart = au_choix, {}, None

    def wheelEvent(self, e):
        f = 1.2 if e.angleDelta().y() > 0 else 1 / 1.2
        self.scale(f, f)

    def mousePressEvent(self, e):
        self._depart = e.position()
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e):
        super().mouseReleaseEvent(e)
        if self._depart is not None and (e.position() - self._depart).manhattanLength() < 4:
            r = QRectF(self.mapToScene((e.position().toPoint())), self.mapToScene(e.position().toPoint())).normalized()
            m = 5 / max(self.transform().m11(), 1e-9)
            for it in self.scene().items(r.adjusted(-m, -m, m, m)):
                if it.data(0) is not None:
                    self.au_choix(it.data(0))
                    break

    def ajuster(self):
        r = self.scene().itemsBoundingRect()
        if r.isValid() and not r.isEmpty():
            self.fitInView(r.adjusted(-r.width() * .04, -r.height() * .04, r.width() * .04, r.height() * .04), Qt.AspectRatioMode.KeepAspectRatio)

    def dessin(self, d: dxf.Dessin):
        s = self.scene()
        s.clear()
        self.barres = {}
        fond = QPainterPath()
        for t in d.traces:
            fond.moveTo(t.points[0][0], -t.points[0][1])
            for x, y in t.points[1:]:
                fond.lineTo(x, -y)
            if t.ferme:
                fond.closeSubpath()
        g = QGraphicsPathItem(fond)
        g.setPen(self._crayon("#A9B6BF", 1))
        s.addItem(g)
        for b in d.barres:
            p = QPainterPath()
            p.moveTo(b.a[0], -b.a[1])
            p.lineTo(b.b[0], -b.b[1])
            it = QGraphicsPathItem(p)
            it.setPen(self._crayon(ENCRE if b.profil_lu else ACIER, 2))
            it.setData(0, b.index)
            s.addItem(it)
            self.barres[b.index] = it
        for t in d.textes[:3000]:
            it = s.addSimpleText(t.texte[:80], QFont("Segoe UI", 10))
            it.setBrush(QColor(ACIER))
            k = t.hauteur / 10
            it.setScale(k)
            it.setPos(t.x, -t.y - 14 * k)
        s.setSceneRect(s.itemsBoundingRect())
        self.resetTransform()
        self.ajuster()

    def image(self, data, w, h):
        self.scene().clear()
        self.barres = {}
        self.scene().addPixmap(QPixmap.fromImage(QImage(data, w, h, w * 3, QImage.Format.Format_RGB888).copy()))
        self.scene().setSceneRect(0, 0, w, h)
        self.resetTransform()
        self.ajuster()

    def vider(self):
        self.scene().clear()
        self.barres = {}

    @staticmethod
    def _crayon(c, l):
        p = QPen(QColor(c), l)
        p.setCosmetic(True)
        return p

    def surligner(self, choisis):
        for i, it in self.barres.items():
            it.setPen(self._crayon(MINIUM, 4) if i in choisis else self._crayon(ACIER, 2))
            it.setZValue(1 if i in choisis else 0)


class PagePlans(Page):
    titre = "Plans"
    soustitre = "Les données lues sur un plan sont des propositions : elles ne servent à un calcul qu'après votre validation."
    exige_projet = True

    def construire(self):
        self.actions.addWidget(bouton("Importer un plan", self.importer, "principal"))
        self.t = Tableau(["Plan", "Format", "Unité", "État"], etirer=0)
        self.t.choisi.connect(self._ouvrir)
        self.notes = libelle("", "note")
        self.b_conv = bouton("Convertir en dessin", self.convertir)
        self.unite = liste([("Non définie", ""), "mm", "cm", "m", "inch", "ft"], "")
        g, _ = bloc("Plans du projet", self.t, self.notes, ligne(libelle("Unité du dessin", retour=False), self.unite, bouton("Appliquer", self.appliquer)),
                    ligne(bouton("Valider le plan", self.valider, "principal"), self.b_conv, bouton("Supprimer", self.supprimer, "danger")))
        self.vue = Vue(self._depuis_vue)
        self.page = QSpinBox()
        self.page.setPrefix("Page ")
        self.page.valueChanged.connect(lambda _: self._page_pdf())
        self.page.setVisible(False)
        c, _ = bloc("Vue 2D", ligne(bouton("Ajuster", self.vue.ajuster), self.page, libelle("Molette : zoom. Glisser : déplacer. Clic : choisir une barre.", "note", False)), self.vue)
        self.tb = Tableau(["N°", "Calque", "Longueur (m)", "Profilé lu", "Au catalogue"], multiple=True, etirer=3)
        self.tb.choisi.connect(lambda _: self.vue.surligner(set(self.tb.cles())))
        self.calque = liste([("Tous les calques", "")])
        self.calque.setMinimumWidth(140)
        self.calque.currentIndexChanged.connect(lambda _: self.tb.filtre.definir_colonne(1, self.calque.currentData()))
        b, _ = bloc("Barres repérées", ligne(self.calque, (recherche(self.tb, mini=100), 1), etirer_fin=False), self.tb,
                    ligne(bouton("Créer les éléments choisis", self.creer, "principal")))
        gauche = QSplitter(Qt.Orientation.Vertical)
        for w in (g, b):
            gauche.addWidget(w)
        gauche.setSizes([330, 380])
        s = QSplitter(Qt.Orientation.Horizontal)
        s.addWidget(gauche)
        z = QWidget()
        vz = QVBoxLayout(z)
        vz.setContentsMargins(0, 0, 0, 0)
        vz.addWidget(c)
        s.addWidget(z)
        for x in (s, gauche):
            x.setHandleWidth(12)
            x.setChildrenCollapsible(False)
        s.setSizes([440, 640])
        self.corps_l.addWidget(s, 1)
        self.plan, self.barres, self._vu = None, {}, None

    def charger(self):
        self.plans = {p.id: p for p in self.n.projets.obtenir(self.pid).plans}
        self._vu = None
        self.t.remplir((p.id, [p.nom, p.format, p.unite or "—", p.statut]) for p in self.plans.values())
        if self.t.cle() is None and self.plans:
            self.t.selectionner(next(iter(self.plans)))
        self._ouvrir(self.t.cle())

    def _ouvrir(self, pid):
        if pid == self._vu and pid is not None:
            return
        self._vu = pid
        self.plan = self.plans.get(pid)
        self.barres = {}
        self.tb.remplir([])
        self.page.setVisible(False)
        if self.plan is None:
            self.vue.vider()
            self.notes.setText("Formats acceptés : DXF, DWG, IFC, PDF et images. Un DWG est lu directement, sans autre logiciel.")
            return
        p = self.plan
        self.b_conv.setVisible(p.format in ("PDF", "Image"))
        self.notes.setText("\n".join("• " + x for x in p.notes) or "Aucune anomalie détectée.")
        self.unite.setCurrentIndex(max(0, self.unite.findData(p.unite)))
        try:
            if p.format in ("DXF", "DWG"):
                d = self.n.plans.dessin(p)
                self.vue.dessin(d)
                lg = lambda b: round(dxf.longueur_en(b, p.unite), 4) if p.unite else None  # noqa: E731
                self.barres = {b.index: (b.calque, lg(b), b.profil_lu) for b in d.barres if b.longueur > 1e-9}
            elif p.format == "PDF":
                pages = pdf.lire(self.n.plans.chemin(p))
                lus = list(dict.fromkeys(x for g in pages for x in g.profils_lus))
                self.notes.setText(self.notes.text() + ("\n• Profilés lus dans le texte : " + ", ".join(lus[:25]) if lus else ""))
                self.page.setRange(1, len(pages))
                self.page.setVisible(len(pages) > 1)
                self._page_pdf()
            elif p.format == "Image":
                im, _ = fond.ouvrir_image(self.n.plans.chemin(p))
                im.thumbnail((2400, 2400))
                self.vue.image(im.tobytes(), im.width, im.height)
            else:
                self.vue.vider()
                self.barres = {i: (b.nature, b.longueur, b.profil_lu) for i, b in enumerate(ifc.lire(self.n.plans.chemin(p)))}
        except Exception as e:  # noqa: BLE001
            self.vue.vider()
            self.notes.setText(str(e) if isinstance(e, DonneesInvalides) else "Ce plan ne peut pas être affiché.")
        cat = self.n.catalogues
        self.tb.remplir((i, [i + 1, c, l, q or None, None if not q else "Disponible" if cat.trouver("profil", q) else "Absent"]) for i, (c, l, q) in self.barres.items())
        self.calque.clear()
        self.calque.addItem("Tous les calques", "")
        for c in sorted({c for c, _, _ in self.barres.values()}):
            self.calque.addItem(c, c)

    def _page_pdf(self):
        if self.plan and self.plan.format == "PDF":
            self.vue.image(*pdf.image(self.n.plans.chemin(self.plan), self.page.value()))

    def _depuis_vue(self, i):
        self.tb.selectionner(i)

    @tenter
    def importer(self):
        f, _ = QFileDialog.getOpenFileName(self, "Importer un plan", "", "Plans (*.dxf *.dwg *.pdf *.ifc *.png *.jpg *.jpeg *.tif *.tiff *.bmp)")
        if f:
            n, pid = self.n, self.pid
            self.f.lancer("Lecture du plan", lambda _: n.plans.importer(pid, Path(f)), lambda p: (self.charger(), self.t.selectionner(p.id)))

    @tenter
    def convertir(self):
        p, page = self.plan, self.page.value() if self.plan.format == "PDF" else 1

        def ok():
            e = lire_nombre(w.text(), "Échelle")
            self._demande = (e, lire.isChecked())

        f = Formulaire(self, "Convertir en dessin", ok, "Convertir", intro="Donnez l'échelle écrite sur le plan. Un plan photocopié ou photographié n'est plus à l'échelle : calez ensuite le dessin sur une cote connue.")
        w = f.ajouter("Échelle 1 :", QLineEdit("50"))
        lire = f.ajouter("", QCheckBox("Reconnaître les textes de l'image"))
        lire.setEnabled(ocr.disponible())
        lire.setToolTip("Pour une image ou une page numérisée. Les textes lus vont sur un calque à part et sont à vérifier un par un." if ocr.disponible() else "Non installé sur ce poste.")
        if f.exec():
            (e, textes), n = self._demande, self.n
            self.f.lancer("Conversion du plan", lambda a: n.plans.convertir(p.id, page, e, textes, a), self.f.page("Dessin 2D").ouvrir_plan)

    @tenter
    def appliquer(self):
        if self.plan:
            self.n.plans.definir_unite(self.plan.id, self.unite.currentData())
            self.charger()

    @tenter
    def valider(self):
        if self.plan and confirmer(self, f"Attestez-vous avoir contrôlé l'unité et les cotes de « {self.plan.nom} » ?", "Valider le plan"):
            self.n.plans.valider(self.plan.id, self.n.utilisateur())
            self.charger()

    @tenter
    def supprimer(self):
        if self.plan and confirmer(self, f"Supprimer le plan « {self.plan.nom} » du projet ?", "Supprimer", danger=True):
            self.n.plans.supprimer(self.plan.id)
            self.charger()

    @tenter
    def creer(self):
        ids = self.tb.cles()
        if not ids:
            raise DonneesInvalides("Choisissez une ou plusieurs barres dans la liste ou sur la vue.")
        if any(self.barres[i][1] is None for i in ids) and self.plan.format != "IFC":
            raise DonneesInvalides("Définissez d'abord l'unité du dessin.")

        def ok():
            pre = prefixe.text().strip()
            if not pre:
                raise DonneesInvalides("Le préfixe est obligatoire.")
            pris = {e.repere for e in self.n.projets.obtenir(self.pid).elements}
            choix, k = [], 1
            for i in ids:
                while f"{pre}{k}" in pris:
                    k += 1
                pris.add(f"{pre}{k}")
                choix.append((f"{pre}{k}", nature.currentText().strip(), self.barres[i][1], self.barres[i][2]))
            self.n.plans.creer_elements(self.plan, choix)

        f = Formulaire(self, f"Créer {len(ids)} élément(s)", ok, "Créer", intro="Les éléments créés restent à valider : contrôlez longueur, profilé et matériau.")
        prefixe = f.ajouter("Préfixe des repères *", QLineEdit("P"))
        nature = f.ajouter("Nature", liste(NATURES, "", libre=True))
        if f.exec():
            self.f.aller("Éléments structurels")
