"""Dialogues partagés entre plusieurs écrans."""

from __future__ import annotations

import json

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QHeaderView, QInputDialog, QLineEdit, QTableWidget, QTableWidgetItem, QVBoxLayout)

from ..domaine.unites import unite_valide
from ..moteurs.contrat import ResultatCalcul
from ..rapports.donnees import grandeur_fr
from .composants import (Tableau, bouton, confirmer, ecrire_nombre, erreur, libelle, ligne, lire_nombre, liste, liste_unites,
                         recherche, tenter)


class _Dialogue(QDialog):
    def __init__(self, parent, titre, l=860, h=520):
        super().__init__(parent)
        self.setWindowTitle(titre)
        self.resize(l, h)
        self.v = QVBoxLayout(self)
        self.v.setContentsMargins(20, 16, 20, 16)
        self.v.setSpacing(10)


class Versions(_Dialogue):
    def __init__(self, parent, n, pid):
        super().__init__(parent, "Versions du projet")
        self.n, self.pid = n, pid
        self.v.addWidget(libelle("Une version fige les informations, hypothèses et éléments du projet. Revenir à une version "
                                 "enregistre d'abord l'état actuel : rien n'est perdu.", "note"))
        self.t = Tableau(["N°", "Libellé", "Date", "Auteur", "Éléments"], etirer=1)
        self.v.addWidget(self.t, 1)
        self.v.addLayout(ligne(bouton("Enregistrer une version", self.creer, "principal"),
                               bouton("Revenir à cette version", self.restaurer), None, bouton("Fermer", self.accept), etirer_fin=False))
        self.charger()

    def charger(self):
        self.t.remplir((v.numero, [v.numero, v.libelle, v.date, v.auteur or "—", len(v.instantane["elements"])])
                       for v in self.n.projets.versions(self.pid))

    @tenter
    def creer(self):
        t, ok = QInputDialog.getText(self, "Nouvelle version", "Libellé de la version")
        if ok:
            self.n.projets.creer_version(self.pid, t)
            self.charger()

    @tenter
    def restaurer(self):
        num = self.t.cle()
        if num and confirmer(self, f"Revenir à la version {num} ? L'état actuel sera conservé dans une nouvelle version.", "Revenir"):
            self.n.projets.restaurer_version(self.pid, num)
            self.charger()


def _clair(d) -> str:
    """Détail du journal en langage simple."""
    if not d:
        return ""
    if "changements" in d:
        return " ; ".join(f"{k} : {_v(a)} → {_v(b)}" for k, (a, b) in d["changements"].items())
    if "avant" in d or "apres" in d:
        return f"{_v(d.get('avant'))} → {_v(d.get('apres'))}"
    return " ; ".join(f"{k} : {_v(v)}" for k, v in d.items() if v not in ("", None))


def _v(x):
    if x is None or x == "":
        return "vide"
    if isinstance(x, dict):
        return ", ".join(f"{k} {_v(v)}" for k, v in x.items())
    return json.dumps(x, ensure_ascii=False) if isinstance(x, list) else str(x)


class Historique(_Dialogue):
    def __init__(self, parent, n, pid=None):
        super().__init__(parent, "Historique des modifications", 980, 560)
        t = Tableau(["Date", "Auteur", "Domaine", "Action", "Détail"], etirer=4)
        self.v.addLayout(ligne(recherche(t)))
        self.v.addWidget(t, 1)
        self.v.addLayout(ligne(None, bouton("Fermer", self.accept), etirer_fin=False))
        t.remplir((j.id, [j.date, j.auteur or "—", j.categorie, j.action, _clair(j.detail)]) for j in n.projets.historique(pid, 2000))


class DonneesMoteurs(_Dialogue):
    """Toutes les entrées d'un ou plusieurs moteurs pour un élément : valeur trouvée, origine, saisie éventuelle."""

    def __init__(self, parent, n, pid, eid, moteurs: list[str]):
        super().__init__(parent, "Données des moteurs", 1040, 600)
        self.n, self.pid, self.eid = n, pid, eid
        self.p, self.e = n.calculs._charger(pid, eid)
        self.v.addWidget(libelle(f"Élément {self.e.repere}. Une saisie faite ici remplace la valeur trouvée automatiquement ; "
                                 "videz-la pour revenir à la valeur automatique.", "note"))
        self.t = QTableWidget(0, 7)
        self.t.setHorizontalHeaderLabels(["Moteur", "Donnée", "Valeur utilisée", "Origine", "Saisie", "Unité", "État"])
        self.t.verticalHeader().setVisible(False)
        self.t.horizontalHeader().setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.t.setShowGrid(False)
        self.lignes = []
        for m in moteurs:
            for s in n.registre.moteur(m).entrees:
                self._ligne(m, s)
        h = self.t.horizontalHeader()
        for c, l in enumerate((70, 230, 130, 250, 130, 96, 96)):
            self.t.setColumnWidth(c, l)
        h.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.v.addWidget(self.t, 1)
        if not self.lignes:
            self.v.addWidget(libelle("Aucune donnée à renseigner : les moteurs concernés ne sont pas encore intégrés.", "info"))
        self.v.addLayout(ligne(None, bouton("Annuler", self.reject), bouton("Enregistrer", self.enregistrer, "principal"), etirer_fin=False))

    def _ligne(self, m, s):
        r = self.t.rowCount()
        self.t.insertRow(r)
        self.t.setRowHeight(r, 38)
        cle = f"{m}.{s.code}"
        saisie = (self.e.parametres or {}).get(cle, {})
        if s.source.startswith("moteur."):
            trouve, origine = "Au calcul", f"Résultat du moteur {s.source.split('.')[1]}"
        else:
            g = self.n.calculs.resoudre(s, m, self.p, self.e, self.e.profil, self.e.materiau, {})
            trouve, origine = (grandeur_fr(g), g.origine) if g else ("—", s.source or "À saisir")
        etat = "Disponible" if trouve != "—" else ("Manquante" if s.obligatoire else "Facultative")
        for c, t in ((0, m), (1, s.libelle), (2, trouve), (3, origine), (6, etat)):
            it = QTableWidgetItem(t)
            it.setFlags(Qt.ItemFlag.ItemIsEnabled)
            it.setToolTip(s.description or t)
            self.t.setItem(r, c, it)
        if s.type == "booleen":
            w = liste([("", None), ("Oui", True), ("Non", False)], saisie.get("valeur"))
        elif s.choix:
            w = liste([("", None), *((c, c) for c in s.choix)], saisie.get("valeur"))
        else:
            w = QLineEdit(ecrire_nombre(saisie.get("valeur")) if s.type == "nombre" else str(saisie.get("valeur") or ""))
        u = liste_unites(saisie.get("unite", s.unite)) if s.type == "nombre" else None
        self.t.setCellWidget(r, 4, w)
        if u:
            self.t.setCellWidget(r, 5, u)
        self.lignes.append((cle, s, w, u))

    def enregistrer(self):
        try:
            d = {k: v for k, v in (self.e.parametres or {}).items() if k not in {x[0] for x in self.lignes}}
            for cle, s, w, u in self.lignes:
                v = w.currentData() if hasattr(w, "currentData") else (lire_nombre(w.text(), s.libelle) if s.type == "nombre"
                                                                       else w.text().strip() or None)
                if v is None:
                    continue
                unite = u.currentText().strip() if u else "-"
                if not unite_valide(unite):
                    from ..domaine.erreurs import ErreurUnite

                    raise ErreurUnite(f"{s.libelle} : unité non reconnue « {unite} ».")
                d[cle] = {"valeur": v, "unite": unite}
            self.n.projets.enregistrer_element(self.pid, self.eid, parametres=d)
        except Exception as e:  # noqa: BLE001
            erreur(self, e)
        else:
            self.accept()


def html_resultat(r) -> str:
    """Fiche complète d'un résultat enregistré."""
    from html import escape as h

    from .style import ACIER, AMBRE, FILET, ROUGE, VERT

    x: ResultatCalcul = r.resultat
    e = r.execution
    coul = {"satisfait": (VERT, "Satisfait"), "non_satisfait": (ROUGE, "NON SATISFAIT"), "non_evalue": (AMBRE, "Non évalué")}
    td = f"style='padding:4px 8px;border-bottom:1px solid {FILET}'"

    def tab(entetes, lignes):
        t = "".join(f"<td style='padding:4px 8px;color:{ACIER};font-weight:600'>{c}</td>" for c in entetes)
        return f"<table width='100%' cellspacing='0'><tr>{t}</tr>" + "".join(
            "<tr>" + "".join(f"<td {td}>{c}</td>" for c in li) + "</tr>" for li in lignes) + "</table>"

    s = [f"<h3>{h(e.element_repere)} — {x.moteur_id} {h(x.moteur_nom)}</h3><p><b>{h(r.niveau_affiche)}</b><br>{h(x.conclusion())}</p>"]
    if r.a_jour is False:
        s.append(f"<p style='color:{ROUGE}'><b>Résultat périmé</b> : les données ou le moteur ont changé depuis. Recalculez l'élément.</p>")
    if r.validation:
        s.append(f"<p style='color:{VERT}'>Validé par {h(r.validation.par)} le {r.validation.date:%d/%m/%Y} : {h(r.validation.commentaire)}</p>")
    if x.controles:
        s.append("<h4>Vérifications</h4>" + tab(["Contrôle", "État", "Détail", "Portée"], [
            [h(c.libelle), f"<b style='color:{coul[c.etat][0]}'>{coul[c.etat][1]}</b>", h(c.detail),
             c.portee + (f"<br>{h(c.reference)}" if c.reference else "")] for c in x.controles]))
    if x.sorties:
        s.append("<h4>Résultats</h4>" + tab(["Grandeur", "Valeur"], [[h(x.libelles.get(k, k)), h(grandeur_fr(g))] for k, g in x.sorties.items()]))
    if x.entrees:
        s.append("<h4>Données d'entrée</h4>" + tab(["Donnée", "Valeur", "Origine"], [
            [h(x.libelles.get(k, k)), h(grandeur_fr(g)), h(g.origine)] for k, g in x.entrees.items()]))
    if x.avertissements:
        s.append("<h4>Avertissements</h4><ul>" + "".join(f"<li>{h(a)}</li>" for a in x.avertissements) + "</ul>")
    if x.non_couvert:
        s.append("<h4>Non traité par ce moteur</h4><ul>" + "".join(f"<li>{h(a)}</li>" for a in x.non_couvert) + "</ul>")
    s.append(f"<h4>Traçabilité</h4><p style='color:{ACIER}'>Calcul du {e.date:%d/%m/%Y %H:%M:%S} par {h(e.auteur or 'non renseigné')}<br>"
             f"Moteur {x.moteur_id} version {h(x.moteur_version)}, statut au calcul : {h(x.moteur_statut.value)}<br>"
             f"Empreinte {x.moteur_empreinte[:16] or '—'}<br>Domaine de validité : {h(x.domaine_validite or 'non renseigné')}<br>"
             f"Normes du moteur : {h(', '.join(x.normes) or 'non renseignées')}</p>")
    return "".join(s)
