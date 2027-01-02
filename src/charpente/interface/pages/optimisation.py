from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QDoubleSpinBox, QFileDialog, QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget

from ...calculs.optimisation import RAPPEL
from ...domaine.erreurs import DonneesInvalides
from ...domaine.statuts import ModeCalcul
from ...rapports.donnees import nombre_fr
from ...structure.optimisation import RAPPEL as RAPPEL_STRUCTURE
from ...structure.optimisation import Groupe, Optimiseur, groupes_possibles
from ...structure.verification import CONVIENT
from ..composants import Page, Tableau, bloc, bouton, confirmer, information, libelle, ligne, liste, recherche, tenter


class PageOptimisation(Page):
    titre = "Optimisation"
    soustitre = "Cherche des profilés plus légers. Chaque variante est recalculée : rien n'est extrapolé."
    exige_projet = True

    def construire(self):
        self.essai = QCheckBox("Mode essai")
        self.element, self.famille = liste([]), liste([])
        self.element.setMinimumWidth(170)
        self.famille.setMinimumWidth(130)
        self.famille.currentIndexChanged.connect(lambda _: self.cat.filtre.definir_colonne(1, self.famille.currentData()))
        self.cat = Tableau(["Profilé", "Famille", "Masse (kg/m)"], multiple=True, etirer=0)
        f, _ = bloc("Profilés à comparer", ligne(self.essai, None, bouton("Comparer la sélection", self.comparer, "principal"), etirer_fin=False), ligne(libelle("Élément", retour=False), (self.element, 1), etirer_fin=False),
                    ligne(self.famille, (recherche(self.cat, mini=100), 1), etirer_fin=False), self.cat,
                    libelle("Ctrl ou Maj pour en choisir plusieurs.", "note"))
        f.setFixedWidth(360)
        self.t = Tableau(["Profilé", "Masse totale (kg)", "Taux max.", "État", "Détail"])
        self.reserve = libelle(RAPPEL, "info")
        g, _ = bloc("Variantes", self.reserve, self.t, ligne(bouton("Retenir ce profilé", self.retenir), bouton("Exporter en Excel", self.exporter)))
        w = QWidget()
        wl = QVBoxLayout(w)
        wl.setContentsMargins(0, 10, 0, 0)
        wl.addLayout(ligne(f, (g, 1), etirer_fin=False), 1)
        onglets = QTabWidget()
        onglets.addTab(self._construire_structure(), "Structure entière, Eurocode 3")
        onglets.addTab(w, "Un élément, avec vos moteurs")
        self.corps_l.addWidget(onglets, 1)
        self.c, self.eid, self.r = None, None, None

    # ------------------------------------------------------------------ structure entière

    def _construire_structure(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 10, 0, 0)
        v.setSpacing(10)
        self.par = liste([("Même groupe, sinon même nature", "auto"), ("Même nature", "nature"), ("Même groupe", "groupe")])
        self.par.currentIndexChanged.connect(lambda _: self._groupes())
        self.taux = QDoubleSpinBox()
        self.taux.setRange(0.1, 1.0)
        self.taux.setSingleStep(0.05)
        self.taux.setValue(1.0)
        self.tg = QTableWidget(0, 6)
        self.tg.setHorizontalHeaderLabels(["Groupe de barres", "Barres", "Profilé actuel", "Famille à essayer", "h min. (mm)", "h max. (mm)"])
        self.tg.verticalHeader().setVisible(False)
        self.tg.horizontalHeader().setStretchLastSection(True)
        for i, x in enumerate((260, 60, 120, 220, 130)):
            self.tg.setColumnWidth(i, x)
        g, _ = bloc("Groupes recevant un même profilé", ligne(libelle("Réunir les barres de", retour=False), self.par, libelle("Taux de travail visé", retour=False), self.taux, None,
                                                               bouton("Chercher", self.chercher, "principal"), etirer_fin=False), self.tg)
        v.addWidget(g, 1)
        self.tr = Tableau(["Essai", "Masse (kg)", "Taux max.", "État", "Profilés"], etirer=4)
        self.lr = libelle(RAPPEL_STRUCTURE, "info")
        h, _ = bloc("Essais, tous réanalysés et revérifiés", self.lr, self.tr, ligne(bouton("Appliquer au modèle", self.appliquer), bouton("Exporter en Excel", self.exporter_structure)))
        v.addWidget(h, 1)
        return w

    def _groupes(self):
        m = self.n.structure.charger(self.pid)
        cat = {x.cle: x for x in self.n.catalogues.lister("profil")}
        fam = self.n.catalogues.familles()
        self._g = groupes_possibles(m, self.par.currentData()) if m.barres else {}
        self.tg.setRowCount(len(self._g))
        self._w = []
        for i, (nom, ids) in enumerate(self._g.items()):
            p = cat.get(m.barre(ids[0]).profil)
            for j, t in enumerate((nom, str(len(ids)), p.designation if p else "À définir")):
                it = QTableWidgetItem(t)
                it.setFlags(Qt.ItemFlag.ItemIsEnabled)
                self.tg.setItem(i, j, it)
            f = liste([("Ne pas changer", ""), *((x, x) for x in fam)], p.famille if p else "")
            lo, hi = QDoubleSpinBox(), QDoubleSpinBox()
            for x in (lo, hi):
                x.setRange(0, 2000)
                x.setDecimals(0)
                x.setSpecialValueText("—")
                x.wheelEvent = lambda e: e.ignore()
            for j, x in enumerate((f, lo, hi), 3):
                self.tg.setCellWidget(i, j, x)
            self.tg.setRowHeight(i, 34)
            self._w.append((f, lo, hi))

    @tenter
    def chercher(self):
        s = self.n.structure
        m = s.charger(self.pid)
        if not m.barres:
            raise DonneesInvalides("La structure ne contient aucune barre.")
        if not [c for c in m.combinaisons if c.type == "ELU"]:
            raise DonneesInvalides("Aucune combinaison ELU : créez-les dans Structure avant d'optimiser.")
        cat = {x.cle: x for x in self.n.catalogues.lister("profil")}
        h = lambda x: float((x.caracteristiques.get("h") or x.caracteristiques.get("d") or {}).get("valeur") or 0)  # noqa: E731
        groupes = []
        for (nom, ids), (f, lo, hi) in zip(self._g.items(), self._w, strict=True):
            if f.currentData():
                c = [k for k, x in cat.items() if x.famille == f.currentData() and h(x) >= lo.value() and (not hi.value() or h(x) <= hi.value())]
                if not c:
                    raise DonneesInvalides(f"{nom} : aucun profilé de cette famille entre ces hauteurs.")
                groupes.append(Groupe(nom, ids, m.barre(ids[0]).profil, c))
        utiles = {b.profil for b in m.barres} | {c for g in groupes for c in g.candidats}
        P, M = {k: cat[k].caracteristiques for k in utiles if k in cat}, s.catalogues(m)[1]
        self._base = m.empreinte()
        t = self.taux.value()

        def fini(r):
            self.r = r
            e = lambda x: "Vérifications satisfaites" if all(v == "Contrôles satisfaits" for v in x.etats.values()) else "Contrôles calculés satisfaits, vérification INCOMPLÈTE" if all(v in CONVIENT for v in x.etats.values()) else "Non satisfait" if "Non satisfait" in x.etats.values() else "Non concluant"  # noqa: E731
            self.tr.remplir((i, [("Retenu" if x is r.final and r.abouti else "Départ" if x is r.initial else str(i)), round(x.masse, 1), round(max(v), 3) if (v := [z for z in x.taux.values() if z is not None and z < 1e9]) else None, e(x),
                                 " ; ".join(f"{k.split(',')[0]} {cat[p].designation}" for k, p in x.profils.items()) + (f" — {x.note}" if x.note and x.note not in ("Départ", "Voisin") else "")]) for i, x in enumerate(r.tours))
            tete = (f"{nombre_fr(r.initial.masse, 5)} kg au départ, {nombre_fr(r.final.masse, 5)} kg retenus, soit {nombre_fr(round(100 * r.gain / r.initial.masse, 1))} % de moins." if r.abouti and r.gain > 0
                    else f"Le départ ne convenait pas. Solution retenue : {nombre_fr(r.final.masse, 5)} kg." if r.abouti and r.modele else "Aucun choix plus léger ne convient : les profilés actuels sont gardés." if r.abouti else "Aucune solution parmi ces familles.")
            self.lr.setText("\n".join([tete, *r.remarques]))

        self.f.lancer("Optimisation de la structure", lambda p: Optimiseur(m, groupes, P, M, t, p).optimiser(), fini)

    @tenter
    def appliquer(self):
        if self.r is None or self.r.modele is None:
            raise DonneesInvalides("Aucun nouveau choix à appliquer.")
        s = self.n.structure
        if s.charger(self.pid).empreinte() != self._base:
            raise DonneesInvalides("La structure a changé depuis cette recherche : relancez-la.")
        if confirmer(self, "Remplacer les profilés du modèle par ceux de la solution retenue ? L'analyse et les vérifications seront à relancer.", "Appliquer"):
            s.enregistrer(self.pid, self.r.modele, "Profilés optimisés")
            self.f.page("Structure")._pid = None
            self.r = None
            self.charger()
            information(self, "Profilés remplacés. Relancez l'analyse, les vérifications et reprenez les assemblages des barres modifiées.")

    @tenter
    def exporter_structure(self):
        from ...rapports.tableurs import excel

        if self.r is None:
            raise DonneesInvalides("Lancez d'abord une recherche.")
        f, _ = QFileDialog.getSaveFileName(self, "Exporter les essais", "optimisation.xlsx", "Excel (*.xlsx)")
        if f:
            r, noms = self.r, [g.nom for g in self.r.groupes]
            excel({"Essais": (["Essai", "Masse (kg)", *noms, *(f"Taux {n}" for n in noms), *(f"État {n}" for n in noms), "Note"],
                              [[t.numero, t.masse, *(t.profils[n] for n in noms), *(t.taux.get(n) for n in noms), *(t.etats[n] for n in noms), "Retenu" if t is r.final and r.abouti else t.note] for t in r.tours]),
                   "Réserves": (["Réserve"], [[x] for x in r.remarques])}, Path(f))
            information(self, "Essais exportés.")

    # ------------------------------------------------------------------ un élément


    def charger(self):
        from ...domaine.unites import convertir

        self._groupes()
        if self.r is not None and self.n.structure.charger(self.pid).empreinte() != self._base:
            self.r = None
            self.tr.remplir([])
            self.lr.setText(RAPPEL_STRUCTURE)
        p = self.n.projets.obtenir(self.pid)
        garde = self.element.currentData()
        self.element.clear()
        for e in p.elements:
            self.element.addItem(e.repere, e.id)
        self.element.setCurrentIndex(max(0, self.element.findData(garde)))
        fam = self.famille.currentData()
        self.famille.clear()
        self.famille.addItem("Toutes familles", "")
        for x in self.n.catalogues.familles():
            self.famille.addItem(x, x)
        self.famille.setCurrentIndex(max(0, self.famille.findData(fam)))
        m = lambda x: x.caracteristiques.get("masse")  # noqa: E731
        self.cat.remplir((x.id, [x.designation, x.famille, convertir(m(x)["valeur"], m(x)["unite"], "kg/m") if m(x) else None])
                         for x in self.n.catalogues.lister("profil"))
        if self.eid not in {e.id for e in p.elements}:
            self.c = None
            self.t.remplir([])
            self.reserve.setText(RAPPEL)

    @tenter
    def comparer(self):
        eid, profils = self.element.currentData(), self.cat.cles()
        if not eid:
            raise DonneesInvalides("Le projet ne contient aucun élément.")
        if not profils:
            raise DonneesInvalides("Sélectionnez au moins un profilé dans la liste.")
        mode = ModeCalcul.ESSAI if self.essai.isChecked() else ModeCalcul.PRODUCTION
        n, pid = self.n, self.pid

        def fini(c):
            self.c, self.eid = c, eid
            r = [RAPPEL] + c.alertes + (["Non traité par les moteurs utilisés : " + ", ".join(c.non_couvert) + "."] if c.non_couvert else [])
            if mode == ModeCalcul.ESSAI:
                r.insert(0, "ESSAI : moteurs non validés, comparaison sans valeur pour un dimensionnement.")
            self.reserve.setText("\n".join(r))
            self.t.remplir((v.profil_id, [v.designation + (" (actuel)" if v.actuel else ""), v.masse_totale, v.taux_max, v.etat, v.detail])
                           for v in c.variantes)

        self.f.lancer("Comparaison des profilés", lambda pr: n.optimisation.comparer(pid, eid, profils, mode, pr), fini)

    @tenter
    def retenir(self):
        v = next((v for v in self.c.variantes if v.profil_id == self.t.cle()), None) if self.c else None
        if v is None:
            return
        if v.etat != "Vérifications satisfaites":
            raise DonneesInvalides(f"{v.designation} : {v.etat.lower()}. Ce profilé ne peut pas être retenu depuis la comparaison.")
        if confirmer(self, f"Affecter {v.designation} à l'élément ? Ses données seront à valider de nouveau, puis à recalculer.", "Retenir"):
            self.n.projets.enregistrer_element(self.pid, self.eid, profil_id=v.profil_id)
            self.f.aller("Éléments structurels")

    @tenter
    def exporter(self):
        if self.c is None:
            raise DonneesInvalides("Lancez d'abord une comparaison.")
        f, _ = QFileDialog.getSaveFileName(self, "Exporter la comparaison", "comparaison.xlsx", "Excel (*.xlsx)")
        if f:
            self.n.rapports.exporter_comparaison(self.c, Path(f))
            information(self, "Comparaison exportée.")
