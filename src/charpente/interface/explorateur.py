"""Explorateur : tout le contenu de la structure en arborescence. Cliquer montre dans la vue, double-cliquer ouvre l'écran concerné."""

from collections import defaultdict

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QHeaderView, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget

from ..structure.modele import TYPES_ASSEMBLAGE, ModeleStructure
from .composants import libelle

ROUGE, AMBRE = QColor("#B3261E"), QColor("#8A5A00")
DONNEE = Qt.ItemDataRole.UserRole


class Explorateur(QWidget):
    choisi = Signal(list, list)  # barres, points
    ouvrir = Signal(str)  # écran

    def __init__(self):
        super().__init__()
        self.arbre = QTreeWidget()
        self.arbre.setColumnCount(2)
        self.arbre.setHeaderLabels(["Élément", "Détail"])
        self.arbre.header().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.arbre.setUniformRowHeights(True)
        self.arbre.itemSelectionChanged.connect(self._choisir)
        self.arbre.itemDoubleClicked.connect(lambda i, _: (d := i.data(0, DONNEE)) and d.get("ecran") and self.ouvrir.emit(d["ecran"]))
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 8, 0, 0)
        v.addWidget(libelle("Un clic montre les barres dans la vue. Un double-clic ouvre l'écran concerné.", "note"))
        v.addWidget(self.arbre, 1)

    def _noeud(self, parent, texte, detail="", barres=(), points=(), ecran="", couleur=None):
        i = QTreeWidgetItem(parent, [texte, str(detail)])
        i.setData(0, DONNEE, {"barres": list(barres), "points": list(points), "ecran": ecran})
        if couleur:
            i.setForeground(0, couleur)
            i.setForeground(1, couleur)
        return i

    def _choisir(self):
        b, p = [], []
        for i in self.arbre.selectedItems():
            d = i.data(0, DONNEE) or {}
            b += d.get("barres", [])
            p += d.get("points", [])
        self.choisi.emit(b, p)

    def remplir(self, m: ModeleStructure, alertes=(), etat: str = "", verif: dict | None = None, assem: dict | None = None, revisions=(), bilan=None) -> None:
        """alertes : constats du contrôle de modèle ; verif, assem : derniers contrôles à jour ; revisions : (numéro, date, auteur)."""
        a = self.arbre
        ouverts = {self._chemin(i) for i in self._tous() if i.isExpanded()}
        a.blockSignals(True)
        a.clear()
        n = self._noeud
        if m.programme:
            p = m.programme
            n(a, "Programme de conception", f"{p.get('longueur')} m, {len(p.get('nefs', []))} nef(s), {p.get('portiques')} portiques".replace(".", ","), ecran="Conception")
        g = n(a, "Barres", len(m.barres))
        par = defaultdict(lambda: defaultdict(list))
        for b in m.barres:
            par[b.groupe or b.nature or "Sans groupe"][b.profil or "Profilé à définir"].append(b)
        for nom, profils in sorted(par.items()):
            tous = [b.id for v in profils.values() for b in v]
            x = n(g, nom, len(tous), tous)
            for prof, bs in sorted(profils.items()):
                y = n(x, prof, len(bs), [b.id for b in bs])
                for b in bs:
                    v = (verif or {}).get(b.id)
                    t = f"{m.longueur(b):.2f} m".replace(".", ",") + (f", taux {v.taux:.2f}".replace(".", ",") if v and v.taux is not None else "") + (f", {v.etat.lower()}" if v and v.etat != "Contrôles satisfaits" else "")
                    n(y, b.id, t, [b.id], couleur=ROUGE if v and v.etat == "Non satisfait" else AMBRE if v and v.etat != "Contrôles satisfaits" else None)
        n(a, "Points", len(m.points), points=[p.id for p in m.points])
        g = n(a, "Appuis", len(m.appuis), points=[x.point for x in m.appuis])
        for x in m.appuis:
            n(g, x.point, x.texte, points=[x.point])
        g = n(a, "Cas de charge", len(m.cas))
        for c in m.cas:
            q = [z.barre for z in m.charges_barres if z.cas == c.id]
            n(g, f"{c.id}, {c.nom}", f"{c.nature}, {len(q) + sum(z.cas == c.id for z in [*m.charges_points, *m.deplacements_imposes])} charge(s)", dict.fromkeys(q))
        g = n(a, "Combinaisons", len(m.combinaisons))
        for t in ("ELU", "ELS"):
            cs = [c for c in m.combinaisons if c.type == t]
            x = n(g, t, len(cs))
            for c in cs[:400]:
                n(x, c.id, c.nom)
            if len(cs) > 400:
                n(x, f"{len(cs) - 400} autres", "onglet Combinaisons")
        g = n(a, "Assemblages", len(m.assemblages), ecran="Assemblages")
        types = defaultdict(list)
        for x in m.assemblages:
            types[x.type].append(x)
        for t, xs in types.items():
            y = n(g, TYPES_ASSEMBLAGE[t], len(xs), [x.barre for x in xs], ecran="Assemblages")
            for x in xs:
                v = (assem or {}).get(x.id)
                n(y, x.id, f"{x.barre}{' sur ' + x.support if x.support else ''}" + (f", {v.etat.lower()}" if v else ""), [x.barre, *([x.support] if x.support else [])], ecran="Assemblages",
                  couleur=ROUGE if v and v.etat == "Non satisfait" else AMBRE if v and v.etat != "Contrôles satisfaits" else None)
        if bilan:
            couleur = {"Échec": ROUGE, "Non vérifié": AMBRE}
            g = n(a, "Qualification du projet", bilan.qualification.statut.value.lower(), couleur=couleur.get(bilan.qualification.statut.value))
            for sujet, statut, detail in bilan.lignes[1:]:
                n(g, sujet, detail, couleur=couleur.get(statut)).setToolTip(1, detail)
        r = n(a, "Résultats", f"analyse {etat}" if etat else "", ecran="Vérification EC3")
        if verif:
            for x in sorted((v for v in verif.values() if v.taux is not None), key=lambda v: -v.taux)[:10]:
                n(r, x.barre, f"taux {x.taux:.2f}, {x.dominant.libelle.lower() if x.dominant else ''}".replace(".", ",", 1), [x.barre], ecran="Vérification EC3", couleur=ROUGE if x.taux > 1 else None)
        g = n(a, "Alertes", len(alertes), couleur=ROUGE if any(c.gravite == "bloquant" for c in alertes) else AMBRE if alertes else None)
        for c in alertes[:200]:
            o = c.objet or ("", "")
            n(g, "À corriger" if c.gravite == "bloquant" else "À contrôler", c.texte, [o[1]] if o[0] == "barre" else [], [o[1]] if o[0] == "point" else [], couleur=ROUGE if c.gravite == "bloquant" else AMBRE).setToolTip(1, c.texte)
        if len(alertes) > 200:
            n(g, f"{len(alertes) - 200} autres", "corrigez les premières, puis contrôlez de nouveau")
        g = n(a, "Historique", f"{len(revisions)} révision(s)")
        for num, quand, qui in revisions[:50]:
            n(g, f"Révision {num}", f"{quand}{', ' + qui if qui else ''}")
        for i in self._tous():
            if self._chemin(i) in ouverts or (not ouverts and i.parent() is None and i.text(0) == "Barres"):
                i.setExpanded(True)
        a.blockSignals(False)

    def _tous(self):
        def suite(i):
            yield i
            for k in range(i.childCount()):
                yield from suite(i.child(k))

        for k in range(self.arbre.topLevelItemCount()):
            yield from suite(self.arbre.topLevelItem(k))

    @staticmethod
    def _chemin(i):
        r = []
        while i is not None:
            r.append(i.text(0))
            i = i.parent()
        return tuple(r)
