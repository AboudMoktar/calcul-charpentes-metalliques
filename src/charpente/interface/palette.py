"""Recherche rapide, Ctrl+K : écrans, barres, points, combinaisons et projets, au clavier."""

from __future__ import annotations

from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import QDialog, QLineEdit, QListWidget, QListWidgetItem, QVBoxLayout

from .composants import libelle

MONTRES = 40


class Palette(QDialog):
    """`entrees(texte)` rend (titre, détail, action) ; Entrée lance la ligne choisie."""

    def __init__(self, parent, entrees):
        super().__init__(parent)
        self.setWindowTitle("Recherche rapide")
        self.resize(560, 420)
        self._entrees = entrees
        v = QVBoxLayout(self)
        v.setContentsMargins(14, 14, 14, 12)
        v.setSpacing(8)
        self.champ = QLineEdit()
        self.champ.setPlaceholderText("Écran, barre, point, combinaison, projet…")
        self.champ.installEventFilter(self)
        self.champ.textChanged.connect(self._chercher)
        self.champ.returnPressed.connect(self._lancer)
        self.liste = QListWidget()
        self.liste.itemActivated.connect(lambda _: self._lancer())
        v.addWidget(self.champ)
        v.addWidget(self.liste, 1)
        v.addWidget(libelle("Flèches pour choisir, Entrée pour ouvrir, Échap pour fermer.", "note"))
        self._chercher("")

    def eventFilter(self, o, e):  # noqa: N802
        if e.type() == QEvent.Type.KeyPress and e.key() in (Qt.Key.Key_Down, Qt.Key.Key_Up):
            n = self.liste.count()
            if n:
                self.liste.setCurrentRow((self.liste.currentRow() + (1 if e.key() == Qt.Key.Key_Down else -1)) % n)
            return True
        return super().eventFilter(o, e)

    def _chercher(self, texte: str) -> None:
        self.liste.clear()
        for titre, detail, action in self._entrees(texte.strip())[:MONTRES]:
            i = QListWidgetItem(f"{titre}    {detail}" if detail else titre)
            i.setData(Qt.ItemDataRole.UserRole, action)
            self.liste.addItem(i)
        self.liste.setCurrentRow(0)

    def _lancer(self) -> None:
        i = self.liste.currentItem()
        if i is not None:
            self.accept()
            i.data(Qt.ItemDataRole.UserRole)()


def entrees(f):
    """Ce que l'on peut atteindre depuis la fenêtre `f`. Les noms qui commencent par le texte passent d'abord."""
    ecrans = [(n, "Écran", lambda n=n: f.aller(n)) for n in f.boutons]
    projets = [(p.reference, f"Projet, {p.designation}", lambda i=p.id: f.ouvrir_projet(i)) for p in f.noyau.projets.lister()]

    def montrer(barres=(), points=()):
        f.aller("Structure")
        p = f.page("Structure")
        p.vue.choisir(barres, points)
        p._depuis_vue()
        if barres:
            p.vue.ajuster(barres)

    def chercher(texte: str) -> list:
        t = texte.casefold()
        if not t:
            return ecrans
        r = [x for x in [*ecrans, *projets] if all(m in f"{x[0]} {x[1]}".casefold() for m in t.split())]
        page = f.page("Structure")
        m = page.m if f.projet_id and page._pid == f.projet_id else f.noyau.structure.charger(f.projet_id) if f.projet_id else None
        if m is not None:
            r += [(b.id, f"Barre, {b.profil}", lambda i=b.id: montrer([i])) for b in m.barres if t in b.id.casefold()][:400]
            r += [(p.id, "Point", lambda i=p.id: montrer((), [i])) for p in m.points if t in p.id.casefold()][:400]
            groupes = dict.fromkeys(b.groupe for b in m.barres if b.groupe and t in b.groupe.casefold())
            r += [(g, "Groupe de barres", lambda g=g: montrer([b.id for b in m.barres if b.groupe == g])) for g in groupes]
        return sorted(r, key=lambda x: (x[0].casefold() != t, not x[0].casefold().startswith(t)))

    return chercher
