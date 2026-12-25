"""Composants communs : tableaux filtrables, formulaires, messages, tâches de fond."""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QObject, QRunnable, QSortFilterProxyModel, Qt, QThreadPool, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QFontMetrics, QStandardItem, QStandardItemModel
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QFrame,
                               QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea,
                               QTableView, QVBoxLayout, QWidget)

from ..domaine.erreurs import ErreurCharpente, Interrompu
from ..domaine.unites import UNITES_COURANTES
from ..donnees.journalisation import erreur_inattendue
from ..rapports.donnees import nombre_fr
from .style import COULEURS_STATUT

TRI = Qt.ItemDataRole.UserRole + 1
CLE = Qt.ItemDataRole.UserRole + 2


# ------------------------------------------------------------------ messages


def erreur(parent, exc: BaseException | str, titre="Opération impossible") -> None:
    if isinstance(exc, BaseException) and not isinstance(exc, ErreurCharpente):
        erreur_inattendue(titre, exc)
        texte = ("Une erreur inattendue s'est produite. Vos données enregistrées ne sont pas touchées. "
                 f"Référence : {type(exc).__name__}, voir le journal dans Paramètres.")
    else:
        texte = str(exc)
    boite(parent, QMessageBox.Icon.Warning, titre, texte)


def information(parent, texte: str, titre="Information") -> None:
    boite(parent, QMessageBox.Icon.Information, titre, texte)


def boite(parent, icone, titre, texte):
    b = QMessageBox(icone, titre, texte, QMessageBox.StandardButton.Ok, parent)
    b.setTextFormat(Qt.TextFormat.PlainText)
    b.exec()


def confirmer(parent, question: str, action: str, titre="Confirmation", danger=False) -> bool:
    b = QMessageBox(QMessageBox.Icon.Warning if danger else QMessageBox.Icon.Question, titre, question, parent=parent)
    b.setTextFormat(Qt.TextFormat.PlainText)
    oui = b.addButton(action, QMessageBox.ButtonRole.AcceptRole)
    non = b.addButton("Annuler", QMessageBox.ButtonRole.RejectRole)
    b.setDefaultButton(non if danger else oui)
    b.exec()
    return b.clickedButton() is oui


def tenter(fn):
    """Décorateur des actions d'écran : toute erreur devient un message clair, jamais un plantage."""

    def enveloppe(self, *_a, **_k):
        try:
            return fn(self)
        except Exception as e:  # noqa: BLE001
            erreur(self, e)

    enveloppe.__name__ = fn.__name__
    return enveloppe


# ------------------------------------------------------------------ mise en page


def libelle(texte="", nom="", retour=True) -> QLabel:
    x = QLabel(texte)
    x.setTextFormat(Qt.TextFormat.PlainText)
    x.setWordWrap(retour)
    if nom:
        x.setObjectName(nom)
    return x


def bouton(texte, action=None, genre="", aide="") -> QPushButton:
    b = QPushButton(texte)
    if genre:
        b.setObjectName(genre)
    if aide:
        b.setToolTip(aide)
    if action:
        b.clicked.connect(lambda: action())
    b.setAutoDefault(False)
    return b


def ligne(*widgets, etirer_fin=True, marge=0) -> QHBoxLayout:
    h = QHBoxLayout()
    h.setContentsMargins(marge, marge, marge, marge)
    h.setSpacing(8)
    for w in widgets:
        if w is None:
            h.addStretch(1)
        elif isinstance(w, tuple):
            h.addWidget(w[0], w[1])
        else:
            h.addWidget(w)
    if etirer_fin:
        h.addStretch(1)
    return h


def bloc(titre="", *contenu) -> tuple[QFrame, QVBoxLayout]:
    f = QFrame()
    f.setObjectName("bloc")
    v = QVBoxLayout(f)
    v.setContentsMargins(14, 12, 14, 14)
    v.setSpacing(9)
    if titre:
        v.addWidget(libelle(titre, "titrebloc"))
    for c in contenu:
        v.addLayout(c) if isinstance(c, (QHBoxLayout, QVBoxLayout, QFormLayout)) else v.addWidget(c)
    return f, v


class Page(QWidget):
    titre, soustitre = "", ""
    exige_projet = False

    def __init__(self, fenetre):
        super().__init__()
        self.setObjectName("page")
        self.f = fenetre
        self.racine = QVBoxLayout(self)
        self.racine.setContentsMargins(24, 18, 24, 18)
        self.racine.setSpacing(12)
        tete = QHBoxLayout()
        textes = QVBoxLayout()
        textes.setSpacing(2)
        textes.addWidget(libelle(self.titre, "titre", False))
        if self.soustitre:
            textes.addWidget(libelle(self.soustitre, "soustitre"))
        tete.addLayout(textes, 1)
        self.actions = QHBoxLayout()
        self.actions.setSpacing(8)
        tete.addLayout(self.actions)
        self.racine.addLayout(tete)
        self.vide = libelle("Ouvrez d'abord un projet : écran « Projets », puis double-clic sur une ligne.", "info")
        self.vide.setVisible(False)
        self.racine.addWidget(self.vide)
        self.corps = QWidget()
        self.corps_l = QVBoxLayout(self.corps)
        self.corps_l.setContentsMargins(0, 0, 0, 0)
        self.corps_l.setSpacing(12)
        self.racine.addWidget(self.corps, 1)
        self.construire()

    @property
    def n(self):
        return self.f.noyau

    @property
    def pid(self) -> str | None:
        return self.f.projet_id

    def construire(self): ...

    def charger(self): ...

    def rafraichir(self):
        manque = self.exige_projet and not self.pid
        self.vide.setVisible(manque)
        self.corps.setVisible(not manque)
        for i in range(self.actions.count()):
            if w := self.actions.itemAt(i).widget():
                w.setVisible(not manque)
        if not manque:
            self.charger()


def defilant(w: QWidget) -> QScrollArea:
    s = QScrollArea()
    s.setWidgetResizable(True)
    s.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    s.setWidget(w)
    return s


# ------------------------------------------------------------------ tableaux


class _Filtre(QSortFilterProxyModel):
    def __init__(self):
        super().__init__()
        self.mots: list[str] = []
        self.colonne_filtre: tuple[int, str] | None = None
        self.setSortRole(TRI)
        self.setSortCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)

    def definir(self, texte):
        self.mots = texte.casefold().split()
        self.invalidateFilter()

    def definir_colonne(self, colonne, valeur):
        self.colonne_filtre = (colonne, valeur) if valeur else None
        self.invalidateFilter()

    def filterAcceptsRow(self, r, parent):
        m = self.sourceModel()
        if self.colonne_filtre and m.index(r, self.colonne_filtre[0]).data() != self.colonne_filtre[1]:
            return False
        if not self.mots:
            return True
        t = " ".join(str(m.index(r, c).data() or "") for c in range(m.columnCount())).casefold()
        return all(x in t for x in self.mots)


class Tableau(QTableView):
    """Tableau trié et filtré. `remplir` reçoit des lignes (clé, [valeurs])."""

    choisi = Signal(object)
    active = Signal(object)

    def __init__(self, colonnes: list[str], multiple=False, etirer: int | None = None):
        super().__init__()
        self.colonnes = colonnes
        self.modele = QStandardItemModel(0, len(colonnes))
        self.modele.setHorizontalHeaderLabels(colonnes)
        self.filtre = _Filtre()
        self.filtre.setSourceModel(self.modele)
        self.setModel(self.filtre)
        self.setSortingEnabled(True)
        self.sortByColumn(-1, Qt.SortOrder.AscendingOrder)
        self.setAlternatingRowColors(True)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection if multiple
                              else QAbstractItemView.SelectionMode.SingleSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.verticalHeader().setVisible(False)
        self.verticalHeader().setDefaultSectionSize(30)
        self.setShowGrid(False)
        self.setTabKeyNavigation(False)
        h = self.horizontalHeader()
        h.setHighlightSections(False)
        h.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.etirer = len(colonnes) - 1 if etirer is None else etirer
        self.selectionModel().selectionChanged.connect(lambda *_: self.choisi.emit(self.cle()))
        self.activated.connect(lambda i: self.active.emit(i.siblingAtColumn(0).data(CLE)))

    def remplir(self, lignes) -> None:
        garde = self.cle()
        self.setUpdatesEnabled(False)
        self.modele.removeRows(0, self.modele.rowCount())
        for cle, valeurs in lignes:
            items = []
            for v in valeurs:
                it = QStandardItem()
                num = isinstance(v, (int, float)) and not isinstance(v, bool)
                if num:
                    t = nombre_fr(v)
                    it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                elif isinstance(v, datetime):
                    t = f"{v:%d/%m/%Y %H:%M}"
                else:
                    t = nombre_fr(v) if isinstance(v, bool) or v is None else str(v)
                it.setText(t)
                it.setToolTip(t if len(t) > 28 else "")
                it.setData(float(v) if num else v.timestamp() if isinstance(v, datetime) else t.casefold(), TRI)
                it.setData(cle, CLE)
                if t in COULEURS_STATUT:
                    it.setForeground(QBrush(QColor(COULEURS_STATUT[t])))
                    p = QFont(self.font())
                    p.setBold(True)
                    it.setFont(p)
                items.append(it)
            self.modele.appendRow(items)
        self._largeurs()
        self.setUpdatesEnabled(True)
        if garde is not None:
            self.selectionner(garde)
        if self.cle() is None:
            self.choisi.emit(None)

    def _largeurs(self):
        h = self.horizontalHeader()
        for c in range(len(self.colonnes)):
            if c == self.etirer:
                h.setSectionResizeMode(c, QHeaderView.ResizeMode.Stretch)
            else:
                h.setSectionResizeMode(c, QHeaderView.ResizeMode.Interactive)
                self.setColumnWidth(c, max(48, min(250, self._largeur(c))))
        # La colonne étirée garde une largeur lisible ; au-delà, le tableau défile horizontalement.
        reste = self.viewport().width() - sum(self.columnWidth(c) for c in range(len(self.colonnes)) if c != self.etirer)
        voulu = min(230, self._largeur(self.etirer))
        if self.isVisible() and reste < voulu:
            h.setSectionResizeMode(self.etirer, QHeaderView.ResizeMode.Interactive)
            self.setColumnWidth(self.etirer, voulu)

    def _largeur(self, c) -> int:
        p = QFont(self.font())
        p.setPixelSize(13)
        p.setBold(True)
        m = QFontMetrics(p)
        cellules = (self.modele.item(r, c).text() for r in range(min(self.modele.rowCount(), 300)))
        return max([m.horizontalAdvance(self.colonnes[c]) + 22, *(m.horizontalAdvance(t) + 28 for t in cellules)])

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.modele.rowCount():
            self._largeurs()

    def cle(self):
        i = self.selectionModel().selectedRows()
        return i[0].data(CLE) if i else None

    def cles(self) -> list:
        return [i.data(CLE) for i in self.selectionModel().selectedRows()]

    def selectionner(self, cle) -> None:
        for r in range(self.filtre.rowCount()):
            if self.filtre.index(r, 0).data(CLE) == cle:
                self.selectRow(r)
                return


def recherche(tableau: Tableau, invite="Rechercher", mini=230) -> QLineEdit:
    e = QLineEdit()
    e.setPlaceholderText(invite)
    e.setClearButtonEnabled(True)
    e.setMinimumWidth(mini)
    e.setMaximumWidth(290)
    e.textChanged.connect(tableau.filtre.definir)
    return e


# ------------------------------------------------------------------ saisie


def lire_nombre(texte: str, nom: str = "Valeur") -> float | None:
    t = texte.strip().replace("\u202f", "").replace("\u00a0", "").replace(" ", "").replace(",", ".")
    if not t:
        return None
    try:
        v = float(t)
    except ValueError:
        raise ErreurCharpente(f"{nom} : « {texte} » n'est pas un nombre.") from None
    if v != v or abs(v) == float("inf"):
        raise ErreurCharpente(f"{nom} : nombre non valide.")
    return v


def ecrire_nombre(v) -> str:
    return "" if v is None else (repr(float(v)).removesuffix(".0") if isinstance(v, (int, float)) and not isinstance(v, bool)
                                 else str(v)).replace(".", ",")


def liste(valeurs, courant="", libre=False) -> QComboBox:
    c = QComboBox()
    c.setEditable(libre)
    for v in valeurs:
        c.addItem(*v) if isinstance(v, tuple) else c.addItem(str(v), v)
    if libre:
        c.setCurrentText(str(courant or ""))
        c.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
    else:
        i = c.findData(courant)
        c.setCurrentIndex(max(i, 0))
    c.wheelEvent = lambda e: e.ignore()  # la molette ne doit jamais changer une donnée par accident
    return c


def liste_unites(courant="-") -> QComboBox:
    return liste(UNITES_COURANTES, courant or "-", libre=True)


def zone_texte(texte="", hauteur=76, invite="") -> QPlainTextEdit:
    t = QPlainTextEdit(texte)
    t.setFixedHeight(hauteur)
    t.setPlaceholderText(invite)
    t.setTabChangesFocus(True)
    return t


class Formulaire(QDialog):
    """Dialogue de saisie : reste ouvert, avec le message d'erreur, tant que l'enregistrement est refusé."""

    def __init__(self, parent, titre: str, enregistrer, action="Enregistrer", largeur=520, intro=""):
        super().__init__(parent)
        self.setWindowTitle(titre)
        self.setMinimumWidth(largeur)
        self._enregistrer = enregistrer
        v = QVBoxLayout(self)
        v.setContentsMargins(20, 18, 20, 16)
        v.setSpacing(11)
        if intro:
            v.addWidget(libelle(intro, "note"))
        self.form = QFormLayout()
        self.form.setHorizontalSpacing(14)
        self.form.setVerticalSpacing(9)
        self.form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        self.form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
        v.addLayout(self.form)
        self.message = libelle("", "alerte")
        self.message.setVisible(False)
        v.addWidget(self.message)
        bb = QDialogButtonBox()
        self.ok = bouton(action, genre="principal")
        self.ok.setDefault(True)
        bb.addButton(self.ok, QDialogButtonBox.ButtonRole.AcceptRole)
        bb.addButton(bouton("Annuler"), QDialogButtonBox.ButtonRole.RejectRole)
        bb.accepted.connect(self._valider)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)

    def ajouter(self, nom, w):
        self.form.addRow(nom, w)
        return w

    def _valider(self):
        try:
            self._enregistrer()
        except ErreurCharpente as e:
            self.message.setText(str(e))
            self.message.setVisible(True)
        except Exception as e:  # noqa: BLE001
            erreur(self, e)
        else:
            self.accept()


# ------------------------------------------------------------------ tâches de fond


class _Signaux(QObject):
    fini = Signal(object)
    echec = Signal(object)
    progres = Signal(int, int)


class Tache(QRunnable):
    """Exécute un travail hors de l'interface. `fn(progres)` ; le résultat revient dans le fil de l'interface."""

    _vivantes: set = set()

    def __init__(self, fn, fini, echec, progres=None):
        super().__init__()
        self.setAutoDelete(False)
        self.fn, self.s, self.arret = fn, _Signaux(), False
        self.s.fini.connect(fini)
        self.s.echec.connect(echec)
        if progres:
            self.s.progres.connect(progres)
        self.s.fini.connect(lambda _: Tache._vivantes.discard(self))
        self.s.echec.connect(lambda _: Tache._vivantes.discard(self))

    def lancer(self):
        Tache._vivantes.add(self)
        QThreadPool.globalInstance().start(self)

    def _avance(self, i, n):
        if self.arret:
            raise Interrompu("Travail interrompu.")
        self.s.progres.emit(i, n)

    def run(self):
        try:
            r = self.fn(self._avance)
        except (Exception, Interrompu) as e:  # noqa: BLE001
            self.s.echec.emit(e)
        else:
            self.s.fini.emit(r)


def occupe(actif: bool) -> None:
    if actif:
        QApplication.setOverrideCursor(Qt.CursorShape.BusyCursor)
    else:
        QApplication.restoreOverrideCursor()
