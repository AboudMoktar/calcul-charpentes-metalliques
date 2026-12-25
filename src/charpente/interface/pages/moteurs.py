from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFileDialog, QLineEdit, QMenu, QSpinBox, QSplitter, QTabWidget, QTextBrowser, QVBoxLayout, QWidget

from ...domaine.erreurs import DonneesInvalides, ErreurCharpente
from ...domaine.statuts import StatutMoteur as S
from ...moteurs import classeur as cl
from ...moteurs import fiche, paquet as pq
from ...moteurs.concordance import CAS_MINIMUM, cas_depuis_contenu
from ...moteurs.contrat import identifiant_valide
from ...rapports.donnees import ecart_fr, nombre_fr
from ...rapports.tableurs import excel
from ...repartition.dispatcher import CRITERES, Regle, dependances_declarees
from ..composants import (Formulaire, Page, Tableau, bouton, confirmer, information, libelle, ligne, liste, recherche, tenter, zone_texte)
from ..dialogues import _Dialogue
from ..integration import Assistant
from .elements import NATURES, SOLLICITATIONS


class PageMoteurs(Page):
    titre = "Moteurs de calcul"
    soustitre = "Bibliothèque sans limite de nombre. Un moteur n'est utilisable en production qu'après intégration, concordance avec Excel et validation nominative."

    def construire(self):
        self.actions.addWidget(bouton("Nouveau moteur", self.nouveau, "principal"))
        o = QTabWidget()
        self.corps_l.addWidget(o, 1)
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 12, 0, 0)
        s = QSplitter(Qt.Orientation.Horizontal)
        s.setHandleWidth(12)
        self.t = Tableau(["Moteur", "Nom", "Catégorie", "Statut", "Version", "Concordance"], etirer=1)
        self.t.choisi.connect(self._montrer)
        self.t.active.connect(lambda _: self.integrer())
        g = QWidget()
        vg = QVBoxLayout(g)
        vg.setContentsMargins(0, 0, 0, 0)
        vg.setSpacing(8)
        self.categorie = liste([])
        self.categorie.setMinimumWidth(170)
        self.categorie.currentIndexChanged.connect(lambda _: self.t.filtre.definir_colonne(2, self.categorie.currentData()))
        vg.addLayout(ligne(recherche(self.t, "Rechercher un moteur"), self.categorie))
        vg.addWidget(self.t, 1)
        s.addWidget(g)
        self.detail = QTextBrowser()
        s.addWidget(self.detail)
        s.setSizes([720, 370])
        s.setChildrenCollapsible(False)
        v.addWidget(s, 1)
        self.b = {k: bouton(n, a, g) for k, n, a, g in [
            ("integrer", "Intégrer un classeur", self.integrer, ""), ("cas", "Ajouter des cas Excel", self.ajouter_cas, ""),
            ("controler", "Contrôler la concordance", self.controler, ""), ("valider", "Valider", self.valider, ""),
            ("suspendre", "Suspendre", self.suspendre, ""), ("reprendre", "Lever la suspension", self.reprendre, ""),
            ("fiche", "Fiche technique", self.fiche, ""), ("versions", "Versions", self.versions, ""),
            ("python", "Module local (Python, C++, programme)", self.python, ""), ("decrire", "Modifier la description", self.decrire, ""),
            ("obsolete", "Déclarer obsolète", self.obsolete, ""), ("retirer", "Retirer", self.retirer, "danger"),
            ("supprimer", "Supprimer l'emplacement", self.supprimer, "danger")]}
        premiers = ("integrer", "cas", "controler", "valider", "suspendre", "reprendre")
        plus, menu = bouton("Plus     "), QMenu(self)
        for k in [k for k in self.b if k not in premiers]:
            b = self.b[k]
            a = menu.addAction(b.text())
            a.triggered.connect(lambda _=False, b=b: b.click())
            menu.aboutToShow.connect(lambda a=a, b=b: a.setEnabled(b.isEnabled()))
            b.setParent(w)
            b.hide()
        plus.setMenu(menu)
        v.addLayout(ligne(*(self.b[k] for k in premiers), None, plus, etirer_fin=False))
        o.addTab(w, "Bibliothèque")

        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 12, 0, 0)
        v.setSpacing(10)
        v.addWidget(libelle("Une règle associe un moteur aux éléments qui remplissent toutes ses conditions. Une condition vide accepte tout. "
                            "Aucune règle n'est fournie : c'est à vous de les définir.", "note"))
        self.tr = Tableau(["Ordre", "Moteur", "Conditions", "Dépend de", "Active", "Commentaire"], etirer=2)
        self.tr.active.connect(lambda _: self.modifier_regle())
        v.addWidget(self.tr, 1)
        v.addLayout(ligne(bouton("Ajouter une règle", self.ajouter_regle, "principal"), bouton("Modifier", self.modifier_regle),
                          bouton("Supprimer", self.supprimer_regle, "danger")))
        o.addTab(w, "Matrice de routage")

        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 12, 0, 0)
        v.setSpacing(10)
        v.addWidget(libelle("Correspondance entre les données du projet et chaque moteur. Elle se remplit au fil des intégrations.", "note"))
        self.tc = Tableau(["Moteur", "Sens", "Code", "Libellé", "Unité", "Liaison ou nature"], etirer=3)
        v.addWidget(self.tc, 1)
        v.addLayout(ligne(bouton("Exporter en Excel", self.exporter_matrice)))
        o.addTab(w, "Matrice de correspondance")

    # -- affichage

    def charger(self):
        r = self.n.registre
        self.et = {e.identifiant: e for e in r.etats()}
        self.t.remplir((i, [i, r.moteur(i).metadonnees.nom or e.nom or "Sans nom", e.categorie or "—", e.statut, e.version or "—", self._conc(e)]) for i, e in self.et.items())
        if self.t.cle() is None and self.et:
            self.t.selectionner(next(iter(self.et)))
        cat = self.categorie.currentData()
        self.categorie.clear()
        self.categorie.addItem("Toutes catégories", "")
        for c in sorted({e.categorie or "—" for e in self.et.values()}):
            self.categorie.addItem(c, c)
        self.categorie.setCurrentIndex(max(0, self.categorie.findData(cat)))
        self.regles = {x.id: x for x in self.n.calculs.regles()}
        self.tr.remplir((k, [x.ordre, x.moteur_id, " ; ".join(f"{CRITERES[c]} : {', '.join(v)}" for c, v in x.conditions.items()) or "Tous les éléments",
                             ", ".join(dict.fromkeys(x.depend_de + dependances_declarees(r, x.moteur_id))) or "—", x.active, x.commentaire])
                        for k, x in self.regles.items())
        self.tc.remplir(((i, n), li) for n, (i, li) in enumerate(self._matrice()))
        self._montrer(self.t.cle())

    def _matrice(self):
        for m in self.n.registre.tous():
            i = m.identifiant
            for s in m.entrees:
                yield i, [i, "Entrée", s.code, s.libelle, s.unite, s.source or "Saisie sur l'élément"]
            for s in m.sorties:
                yield i, [i, "Sortie", s.code, s.libelle, s.unite, {"taux_travail": f"Taux de travail, seuil {nombre_fr(s.seuil)}",
                                                                    "verification": "Vérification", "intermediaire": "Intermédiaire"}.get(s.nature, "Résultat")]
            if not m.sorties:
                yield i, [i, "—", "", "À compléter lors de l'intégration", "", m.statut.value]

    @staticmethod
    def _conc(e):
        c = e.concordance or {}
        if not c:
            return "—"
        return "Hors tolérance" if c["refus"] else "Concordant" if c["suffisant"] else f"{c['distincts']} cas sur {CAS_MINIMUM}"

    def _montrer(self, i):
        from html import escape as h

        for b in self.b.values():
            b.setEnabled(i is not None)
        if i is None:
            self.detail.setHtml("" if self.et else "<h3>Aucun moteur</h3><p>La bibliothèque est vide et n'a pas de taille maximale. Cliquez sur « Nouveau moteur » "
                                "pour réserver un emplacement par calcul, au rythme de vos besoins : l'identifiant M0001, M0002… est attribué automatiquement.</p>"
                                "<p>Vos classeurs Excel restent sur ce poste : l'intégration se fait ici, sans aucun envoi.</p>")
            return
        e, m = self.et[i], self.n.registre.moteur(i)
        st, md = S(e.statut), m.metadonnees
        a = bool(e.version) and st != S.ERREUR
        self.b["integrer"].setText("Reprendre l'intégration" if st == S.EN_PREPARATION else "Mettre à jour" if a else "Intégrer un classeur")
        self.b["obsolete"].setEnabled(st not in (S.OBSOLETE, S.EN_PREPARATION, S.ERREUR))
        self.b["decrire"].setEnabled(not e.version)
        self.b["supprimer"].setEnabled(not e.version)
        for k, ok in (("cas", a), ("controler", a), ("valider", st == S.EN_VALIDATION), ("fiche", a), ("versions", bool(e.version)),
                      ("retirer", st != S.EN_ATTENTE), ("suspendre", st in (S.INTEGRE, S.EN_VALIDATION, S.VALIDE))):
            self.b[k].setEnabled(ok)
        self.b["suspendre"].setVisible(st != S.SUSPENDU)
        self.b["reprendre"].setVisible(st in (S.SUSPENDU, S.OBSOLETE))
        self.b["reprendre"].setText("Remettre en service" if st == S.OBSOLETE else "Lever la suspension")
        t = [f"<h3>{i} — {h(md.nom or e.nom or 'Sans nom')}</h3><p><b>{h(st.value)}</b></p>"]
        if st == S.EN_ATTENTE:
            t.append("<p>Aucune formule n'est présente dans cet emplacement : il ne produit aucun résultat.</p><h4>Pour l'intégrer</h4><ol>"
                     "<li>Ouvrez le classeur dans Excel, vérifiez-le, enregistrez-le et fermez-le.</li><li>Cliquez sur « Intégrer un classeur » : "
                     "il est lu sur ce poste, sans aucun envoi.</li><li>Désignez les entrées et les sorties.</li>"
                     f"<li>Ajoutez des copies du classeur avec d'autres données : au moins {CAS_MINIMUM} cas différents.</li>"
                     "<li>Contrôlez la concordance, puis validez.</li></ol>")
        elif st == S.EN_PREPARATION:
            t.append("<p>Intégration commencée. Cliquez sur « Reprendre l'intégration » puis choisissez de nouveau le classeur.</p>")
        else:
            if e.commentaire:
                t.append(f"<p>{h(e.commentaire)}</p>")
            c = e.concordance or {}
            t.append("<h4>Concordance avec Excel</h4><p>" + (
                f"{c['cas']} cas dont {c['distincts']} distincts, {c['comparaisons']} valeurs comparées, {c['refus']} hors tolérance.<br>"
                f"Écart relatif maximal : {ecart_fr(c['ecart_max'])} (admis : 0,01 %)." if c else "Pas encore contrôlée.") + "</p>")
            if e.valide_par:
                t.append(f"<p>Validé par {h(e.valide_par)} le {e.valide_le:%d/%m/%Y}.</p>")
            t.append(f"<h4>Définition</h4><p>{h(md.description or 'Sans description.')}<br>Catégorie : {h(md.categorie or '—')}<br>Normes : {h(', '.join(md.normes) or '—')}<br>"
                     f"Domaine de validité : {h(md.domaine_validite or '—')}</p><p>{len(m.entrees)} entrée(s), {len(m.sorties)} sortie(s).</p>")
            if md.non_couvert:
                t.append("<h4>Non traité</h4><ul>" + "".join(f"<li>{h(x)}</li>" for x in md.non_couvert) + "</ul>")
        self.detail.setHtml("".join(t))

    # -- cycle de vie

    @tenter
    def integrer(self):
        i = self.t.cle()
        if Assistant(self, self.n, i).exec():
            self.charger()
            if self.n.registre.etat(i).statut == S.INTEGRE.value:
                self.controler()

    def _identite(self, titre, action, enregistrer, e=None, nombre=False):
        f = Formulaire(self, titre, lambda: enregistrer(nom.text(), cat.currentText(), des.toPlainText(), nb.value() if nombre else 1), action)
        nom = f.ajouter("Nom *", QLineEdit(e.nom if e else ""))
        cat = f.ajouter("Catégorie", liste(sorted({x.categorie for x in self.et.values() if x.categorie}), e.categorie if e else "", libre=True))
        des = f.ajouter("Description", zone_texte(e.description if e else "", 70))
        if nombre:
            nb = f.ajouter("Nombre d'emplacements", QSpinBox())
            nb.setRange(1, 500)
            nb.setToolTip("Au-delà d'un, les noms sont numérotés ; vous les modifierez ensuite")
        return f.exec()

    @tenter
    def nouveau(self):
        cree = []

        def ok(nom, cat, des, n):
            for k in range(n):
                cree.append(self.n.registre.creer(nom if n == 1 else f"{nom} {k + 1}", cat, des))

        if self._identite("Nouveau moteur", "Créer", ok, nombre=True):
            self.charger()
            self.t.selectionner(cree[0])

    @tenter
    def decrire(self):
        i = self.t.cle()
        if self._identite(f"Description de {i}", "Enregistrer", lambda n, c, d, _: self.n.registre.decrire(i, n, c, d), self.et[i]):
            self.charger()

    @tenter
    def obsolete(self):
        i = self.t.cle()
        f = Formulaire(self, f"Déclarer {i} obsolète", lambda: self.n.registre.declarer_obsolete(i, m.toPlainText()), "Déclarer obsolète",
                       intro="Le moteur ne pourra plus être utilisé. Ses résultats passés restent consultables.")
        m = f.ajouter("Motif et remplaçant *", zone_texte("", 80))
        if f.exec():
            self.charger()

    @tenter
    def supprimer(self):
        i = self.t.cle()
        if confirmer(self, f"Supprimer l'emplacement {i} ? Il n'a jamais servi.", "Supprimer", danger=True):
            self.n.registre.supprimer(i)
            self.charger()

    @tenter
    def ajouter_cas(self):
        i = self.t.cle()
        fs, _ = QFileDialog.getOpenFileNames(self, "Copies du classeur avec d'autres données d'entrée", "", "Classeurs Excel (*.xlsx *.xlsm)")
        if not fs:
            return
        reg = self.n.registre

        def travail(progres):
            p, cas, refus = reg.paquet(i), [], []
            n0 = len(reg.cas(i))
            for k, f in enumerate(fs, 1):
                try:
                    cas.append(cas_depuis_contenu(p, cl.lire(Path(f)), f"Cas {n0 + len(cas) + 1}"))
                except ErreurCharpente as e:
                    refus.append(f"{Path(f).name} : {e}")
                progres(k, len(fs))
            if cas:
                reg.ajouter_cas(i, cas)
            return len(cas), refus

        def fini(r):
            if r[1]:
                information(self, f"{r[0]} cas ajouté(s).\n\nRefusés :\n" + "\n".join(r[1]))
            if r[0]:
                self.controler()

        self.f.lancer("Lecture des cas", travail, fini)

    @tenter
    def controler(self):
        i = self.t.cle()
        self.f.lancer("Contrôle de concordance", lambda _: self.n.registre.controler(i), lambda r: (self.charger(), Concordance(self, i, r).exec()))

    @tenter
    def valider(self):
        i = self.t.cle()
        f = Formulaire(self, f"Valider {i}", lambda: self.n.registre.valider(i, nom.text(), com.toPlainText()), "Valider le moteur", 560,
                       "La concordance prouve que le logiciel reproduit votre classeur. Elle ne prouve pas la conformité réglementaire : c'est votre "
                       "validation, en votre nom, et la revue d'un ingénieur structure qualifié qui engagent son usage.")
        nom = f.ajouter("Nom *", QLineEdit(self.n.utilisateur()))
        com = f.ajouter("Fondement *", zone_texte("", 90, "Contrôles réalisés, cas couverts, réserves"))
        if f.exec():
            self.charger()

    @tenter
    def suspendre(self):
        i = self.t.cle()
        f = Formulaire(self, f"Suspendre {i}", lambda: self.n.registre.suspendre(i, m.toPlainText()), "Suspendre")
        m = f.ajouter("Motif *", zone_texte("", 80))
        if f.exec():
            self.charger()

    @tenter
    def reprendre(self):
        self.n.registre.reprendre(self.t.cle())
        self.charger()

    @tenter
    def retirer(self):
        i = self.t.cle()
        if confirmer(self, f"Remettre {i} en attente d'intégration ?\nLes versions intégrées et les résultats passés sont conservés.", "Retirer", danger=True):
            if self.et[i].statut == S.EN_PREPARATION.value:
                self.n.registre.abandonner_brouillon(i)
            else:
                self.n.registre.retirer(i)
            self.charger()

    @tenter
    def fiche(self):
        from .rapports import ouvrir

        i, r = self.t.cle(), self.n.registre
        p = r.paquet(i)
        ouvrir(fiche.ecrire(pq.dossier(r.dossier, i, p.metadonnees.version) / "fiche.html", p, r.moteur(i), r.comparer(i)))

    @tenter
    def versions(self):
        i, r = self.t.cle(), self.n.registre
        v = pq.versions(r.dossier, i)
        f = Formulaire(self, f"Versions de {i}", lambda: r.activer_version(i, c.currentData()), "Activer cette version",
                       intro="Une version réactivée repart au statut « Intégré » : elle doit être contrôlée et validée de nouveau.")
        c = f.ajouter("Version", liste([(f"Version {x}" + (" (active)" if x == self.et[i].version else ""), x) for x in v], self.et[i].version))
        if f.exec():
            self.charger()

    @tenter
    def python(self):
        from ..module_local import AssistantModule

        if AssistantModule(self, self.n, self.t.cle()).exec():
            self.charger()

    # -- routage

    def _regle(self, x=None):
        if not self.et:
            raise DonneesInvalides("Créez d'abord un moteur.")
        w = {}
        sugg = {"nature": NATURES, "sollicitation": SOLLICITATIONS, "famille": self.n.catalogues.familles(),
                "norme": [z.code for z in self.n.projets.normes()]}

        def ok():
            sep = lambda t: [z.strip() for z in t.split(",") if z.strip()]  # noqa: E731
            dep = sep(d.text().upper())
            if any(not identifiant_valide(z) for z in dep):
                raise DonneesInvalides("Dépendances attendues sous la forme M0001, M0002.")
            self.n.calculs.enregistrer_regle(Regle(m.currentData(), {k: sep(c.currentText()) for k, c in w.items()}, dep, o.value(),
                                                   act.currentData(), com.text(), x.id if x else None))

        f = Formulaire(self, "Règle de routage", ok, intro="Plusieurs valeurs possibles : séparez-les par une virgule.")
        m = f.ajouter("Moteur *", liste([(f"{i} {self.n.registre.moteur(i).metadonnees.nom}".strip(), i) for i in self.et], x.moteur_id if x else None))
        for k, nom in CRITERES.items():
            w[k] = f.ajouter(nom, liste(sugg.get(k, []), ", ".join(x.conditions.get(k, [])) if x else "", libre=True))
        d = f.ajouter("Dépend aussi de", QLineEdit(", ".join(x.depend_de) if x else ""))
        d.setPlaceholderText("Les liaisons entre moteurs sont déjà détectées")
        o = f.ajouter("Ordre", QSpinBox())
        o.setRange(1, 999)
        o.setValue(x.ordre if x else 100)
        act = f.ajouter("Active", liste([("Oui", True), ("Non", False)], x.active if x else True))
        com = f.ajouter("Commentaire", QLineEdit(x.commentaire if x else ""))
        if f.exec():
            self.charger()

    @tenter
    def ajouter_regle(self):
        self._regle()

    @tenter
    def modifier_regle(self):
        if self.tr.cle():
            self._regle(self.regles[self.tr.cle()])

    @tenter
    def supprimer_regle(self):
        if self.tr.cle() and confirmer(self, "Supprimer cette règle de routage ?", "Supprimer", danger=True):
            self.n.calculs.supprimer_regle(self.tr.cle())
            self.charger()

    @tenter
    def exporter_matrice(self):
        f, _ = QFileDialog.getSaveFileName(self, "Exporter la matrice", "matrice_correspondance.xlsx", "Excel (*.xlsx)")
        if f:
            excel({"Correspondance": (self.tc.colonnes, [li for _, li in self._matrice()])}, Path(f))
            information(self, "Matrice exportée. Elle ne contient aucune formule.")


class Concordance(_Dialogue):
    def __init__(self, parent, i, r):
        super().__init__(parent, f"Concordance de {i} avec Excel", 940, 560)
        self.v.addWidget(libelle(f"{r.nb_cas} cas dont {r.nb_cas_distincts} distinct(s), {r.nb_comparaisons} valeurs comparées, "
                                 f"{len(r.refus)} hors tolérance. Écart relatif maximal {ecart_fr(r.ecart_max)}, admis 0,01 %."))
        m = r.manques()
        self.v.addWidget(libelle("\n".join(["Le moteur ne peut pas encore être validé :", *m]) if m else
                                 "Concordance suffisante : le moteur peut être soumis à votre validation.", "alerte" if m else "info"))
        t = Tableau(["Cas", "Grandeur", "Valeur Excel", "Valeur logiciel", "Écart relatif", "État"], etirer=1)
        e = sorted(r.ecarts, key=lambda x: (x.accepte, x.intermediaire))[:3000]
        t.remplir((k, [x.cas, x.libelle, x.excel, x.logiciel if isinstance(x.logiciel, (int, float, str, bool, type(None))) else str(x.logiciel),
                       "—" if x.ecart_relatif is None else ecart_fr(x.ecart_relatif), "Concordant" if x.accepte else "Hors tolérance"]) for k, x in enumerate(e))
        self.v.addWidget(t, 1)
        self.v.addLayout(ligne(None, bouton("Fermer", self.accept), etirer_fin=False))
