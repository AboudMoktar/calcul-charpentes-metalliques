"""Composants communs : tableaux filtrables, formulaires, messages, tâches de fond."""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QAbstractTableModel, QItemSelection, QItemSelectionModel, QModelIndex, QObject, QRunnable, Qt, QThreadPool, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QFontMetrics
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QFrame,
                               QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea,
                               QTableView, QVBoxLayout, QWidget)

from ..domaine.erreurs import ErreurCharpente, Interrompu
from ..domaine.unites import UNITES_COURANTES
from ..donnees.journalisation import erreur_inattendue
from ..rapports.donnees import nombre_fr
from .style import COULEURS_STATUT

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


def _texte(v) -> str:
    return f"{v:%d/%m/%Y %H:%M}" if isinstance(v, datetime) else nombre_fr(v) if v is None or isinstance(v, (bool, int, float)) else str(v)


def _nombre(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _rang(v):
    """Valeur de tri : les nombres entre eux, les textes sans tenir compte des majuscules, les cases vides à la fin."""
    if v is None:
        return 2, 0.0, ""
    if isinstance(v, datetime):
        return 0, v.timestamp(), ""
    return (0, float(v), "") if _nombre(v) else (1, 0.0, _texte(v).casefold())


class _Cellule:
    """Lecture d'une cellule."""

    def __init__(self, texte):
        self._t = texte

    def text(self) -> str:
        return self._t


class _Donnees(QAbstractTableModel):
    """Lignes d'un tableau. Rien n'est fabriqué par cellule : l'affichage ne demande que les lignes visibles, d'où des tableaux de plusieurs dizaines de milliers de lignes."""

    def __init__(self, colonnes):
        super().__init__()
        self.colonnes, self.cles, self.valeurs = colonnes, [], []
        self._gras = QFont()
        self._gras.setBold(True)

    def poser(self, lignes) -> None:
        self.beginResetModel()
        self.cles, self.valeurs = [], []
        for cle, valeurs in lignes:
            self.cles.append(cle)
            self.valeurs.append(tuple(valeurs))
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()) -> int:  # noqa: B008, N802
        return 0 if parent.isValid() else len(self.cles)

    def columnCount(self, parent=QModelIndex()) -> int:  # noqa: B008, N802
        return 0 if parent.isValid() else len(self.colonnes)

    def item(self, r, c) -> _Cellule:
        return _Cellule(_texte(self.valeurs[r][c]))

    def valeur(self, r, c, role):
        if role == CLE:
            return self.cles[r]
        v = self.valeurs[r][c] if c < len(self.valeurs[r]) else None
        if role == Qt.ItemDataRole.DisplayRole:
            return _texte(v)
        if role == Qt.ItemDataRole.TextAlignmentRole:
            return Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter if _nombre(v) else None
        if role == Qt.ItemDataRole.ToolTipRole:
            t = _texte(v)
            return t if len(t) > 28 else None
        if role in (Qt.ItemDataRole.ForegroundRole, Qt.ItemDataRole.FontRole) and isinstance(v, str) and v in COULEURS_STATUT:
            return QBrush(QColor(COULEURS_STATUT[v])) if role == Qt.ItemDataRole.ForegroundRole else self._gras
        return None

    def data(self, i, role=Qt.ItemDataRole.DisplayRole):
        return self.valeur(i.row(), i.column(), role) if i.isValid() else None


class _Filtre(QAbstractTableModel):
    """Lignes retenues par la recherche, dans l'ordre du tri. Conditions par colonne : « =valeur » exacte, ou bornes numériques."""

    refiltre = Signal()

    def __init__(self, source: _Donnees):
        super().__init__()
        self.source, self.mots, self.colonne_filtre = source, [], None
        self.bornes: dict[int, tuple[float | None, float | None]] = {}
        self.tri: tuple[int, bool] | None = None
        self.ordre: list[int] = []
        source.modelReset.connect(self.refaire)

    # -- choix des lignes

    def definir(self, texte: str) -> None:
        self.mots = texte.casefold().split()
        self.refaire()

    def definir_colonne(self, colonne, valeur) -> None:
        self.colonne_filtre = (colonne, valeur) if valeur else None
        self.refaire()

    def definir_bornes(self, colonne: int, mini: float | None, maxi: float | None) -> None:
        self.bornes.pop(colonne, None)
        if mini is not None or maxi is not None:
            self.bornes[colonne] = (mini, maxi)
        self.refaire()

    def _garde(self, v) -> bool:
        if self.colonne_filtre and _texte(v[self.colonne_filtre[0]]) != self.colonne_filtre[1]:
            return False
        for c, (lo, hi) in self.bornes.items():
            if not _nombre(v[c]) or (lo is not None and v[c] < lo) or (hi is not None and v[c] > hi):
                return False
        if self.mots:
            t = " ".join(_texte(x) for x in v).casefold()
            return all(x in t for x in self.mots)
        return True

    def _ranger(self) -> list[int]:
        s = self.source.valeurs
        r = [k for k, v in enumerate(s) if self._garde(v)] if self.mots or self.colonne_filtre or self.bornes else list(range(len(s)))
        if self.tri:
            c, inverse = self.tri
            r.sort(key=lambda k: _rang(s[k][c]), reverse=inverse)
        return r

    def refaire(self) -> None:
        self.beginResetModel()
        self.ordre = self._ranger()
        self.endResetModel()
        self.refiltre.emit()

    def sort(self, colonne, ordre=Qt.SortOrder.AscendingOrder) -> None:
        self.tri = (colonne, ordre == Qt.SortOrder.DescendingOrder) if colonne >= 0 else None
        self.layoutAboutToBeChanged.emit()
        anciens = self.persistentIndexList()
        lignes = [(self.ordre[i.row()], i.column()) for i in anciens]
        self.ordre = self._ranger()
        ou = {k: n for n, k in enumerate(self.ordre)} if anciens else {}
        self.changePersistentIndexList(anciens, [self.index(ou[k], c) if k in ou else QModelIndex() for k, c in lignes])
        self.layoutChanged.emit()

    # -- lecture par le tableau

    def rowCount(self, parent=QModelIndex()) -> int:  # noqa: B008, N802
        return 0 if parent.isValid() else len(self.ordre)

    def columnCount(self, parent=QModelIndex()) -> int:  # noqa: B008, N802
        return 0 if parent.isValid() else len(self.source.colonnes)

    def data(self, i, role=Qt.ItemDataRole.DisplayRole):
        return self.source.valeur(self.ordre[i.row()], i.column(), role) if i.isValid() else None

    def headerData(self, n, sens, role=Qt.ItemDataRole.DisplayRole):  # noqa: N802
        return self.source.colonnes[n] if sens == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole else None


class Tableau(QTableView):
    """Tableau trié et filtré, sans limite de lignes. `remplir` reçoit des lignes (clé, [valeurs])."""

    choisi = Signal(object)
    active = Signal(object)

    def __init__(self, colonnes: list[str], multiple=False, etirer: int | None = None):
        super().__init__()
        self.colonnes = colonnes
        self.modele = _Donnees(colonnes)
        self.filtre = _Filtre(self.modele)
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
        self._garde: list = []
        self.filtre.modelAboutToBeReset.connect(lambda: setattr(self, "_garde", self.cles()))
        self.filtre.refiltre.connect(self._retrouver)
        self.selectionModel().selectionChanged.connect(lambda *_: self.choisi.emit(self.cle()))
        self.activated.connect(lambda i: self.active.emit(i.data(CLE)))

    def remplir(self, lignes) -> None:
        self.setUpdatesEnabled(False)
        self.modele.poser(lignes)
        self._largeurs()
        self.setUpdatesEnabled(True)

    def _retrouver(self) -> None:
        """Après un nouveau contenu ou un filtre : la même sélection, pour ce qui est encore là."""
        if self._garde:
            self.selectionner_tous(self._garde, montrer=False)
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
        p = self.selectionModel().selection()
        r = min((x.top() for x in p), default=None)
        return self.modele.cles[self.filtre.ordre[r]] if r is not None and r < len(self.filtre.ordre) and self.filtre.ordre[r] < len(self.modele.cles) else None

    def cles(self) -> list:
        """Clés choisies, dans l'ordre du tableau."""
        return [self.modele.cles[self.filtre.ordre[r]] for p in sorted(self.selectionModel().selection(), key=lambda p: p.top()) for r in range(p.top(), p.bottom() + 1) if r < len(self.filtre.ordre) and self.filtre.ordre[r] < len(self.modele.cles)]

    def selectionner(self, cle) -> None:
        self.selectionner_tous([cle])

    def selectionner_tous(self, cles, montrer: bool = True) -> None:
        """Choisit toutes les lignes de ces clés, en une seule fois."""
        voulues = {c for c in cles if c.__hash__}
        rangs = [n for n, k in enumerate(self.filtre.ordre) if self.modele.cles[k] in voulues]
        if not rangs:
            return
        if self.selectionMode() == QAbstractItemView.SelectionMode.SingleSelection:
            rangs = rangs[:1]
        choix, debut = QItemSelection(), rangs[0]
        for n, r in enumerate(rangs):  # lignes voisines réunies : une plage plutôt que mille
            if n + 1 == len(rangs) or rangs[n + 1] != r + 1:
                choix.select(self.filtre.index(debut, 0), self.filtre.index(r, len(self.colonnes) - 1))
                debut = rangs[n + 1] if n + 1 < len(rangs) else r
        self.selectionModel().select(choix, QItemSelectionModel.SelectionFlag.ClearAndSelect | QItemSelectionModel.SelectionFlag.Rows)
        self.selectionModel().setCurrentIndex(self.filtre.index(rangs[0], 0), QItemSelectionModel.SelectionFlag.NoUpdate)
        if montrer:
            self.scrollTo(self.filtre.index(rangs[0], 0))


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

    def showEvent(self, e):
        """Un formulaire plus haut que l'écran défile : ses boutons restent toujours visibles."""
        place, v = self.screen().availableGeometry().height() - 60, self.layout()
        self.ensurePolished()
        v.activate()
        largeur = max(self.width(), self.sizeHint().width())
        haut = max(self.sizeHint().height(), v.totalHeightForWidth(largeur))  # le texte d'introduction se replie : la hauteur dépend de la largeur
        if self.form.parent() is v and haut > place:
            rang = v.indexOf(self.form)
            v.takeAt(rang)
            self.form.setParent(None)
            corps, zone = QWidget(), QScrollArea()
            corps.setLayout(self.form)
            self.form.setContentsMargins(0, 0, 8, 0)
            zone.setWidgetResizable(True)
            zone.setFrameShape(QFrame.Shape.NoFrame)
            zone.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            zone.setWidget(corps)
            v.insertWidget(rang, zone, 1)
            v.activate()
            largeur, haut = max(largeur, corps.sizeHint().width() + 70), place
        self.resize(largeur, haut)
        super().showEvent(e)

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
