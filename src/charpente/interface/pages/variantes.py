"""Écran Variantes : plusieurs solutions pour le même projet, recalculées en entier et comparées critère par critère."""

from pathlib import Path

from PySide6.QtWidgets import QFileDialog, QFormLayout, QLineEdit, QTabWidget, QVBoxLayout, QWidget

from ...domaine.erreurs import DonneesInvalides
from ...structure import etages
from ...structure import variantes as va
from ...structure.modele import APPUIS_USUELS
from ..composants import Formulaire, Page, Tableau, bloc, bouton, confirmer, defilant, ecrire_nombre, information, libelle, ligne, lire_nombre, liste, tenter
from .etages import _nombres

PRIX = "variantes_prix"  # paramètre du logiciel, par projet
REGLE = "Chaque variante est un modèle complet, analysé et vérifié en entier. Le logiciel n'en choisit aucune : il montre ce que chacune gagne et perd. La plus légère n'est pas forcément la meilleure."


class PageVariantes(Page):
    titre = "Variantes"
    soustitre = "Comparez des sections, des implantations, des contreventements ou des planchers, sur plusieurs critères à la fois."
    exige_projet = True

    def construire(self):
        self.actions.addWidget(bouton("Calculer", self.calculer, "principal", "Recalcule le modèle actuel et les variantes qui ne sont pas à jour"))
        self.t = Tableau(["Repère", "Nom", "Résultats", "État", "Ce qui change", "Hypothèses"], etirer=4)
        self.t.choisi.connect(self._reserves)
        f, w = bloc("Variantes du projet", self.t, ligne(bouton("Ajouter", self.ajouter), bouton("Reprendre un autre projet", self.reprendre), bouton("Supprimer", self.supprimer, "danger"), bouton("Retenir cette variante", self.retenir, aide="Son modèle devient celui du projet, dans une nouvelle révision")))
        w.setStretch(1, 1)
        self.corps_l.addWidget(f, 2)
        self.onglets = QTabWidget()
        x = QWidget()
        v = QVBoxLayout(x)
        v.setContentsMargins(0, 8, 0, 0)
        self.tc = Tableau(["Critère", "Unité"], etirer=0)
        v.addWidget(self.tc, 1)
        v.addLayout(ligne(bouton("Poids des critères", self.poids), bouton("Prix", self.prix), bouton("Exporter en Excel", self.exporter)))
        self.onglets.addTab(x, "Comparaison")
        self.corps_l.addWidget(self.onglets, 4)
        self.info = libelle(REGLE, "info")
        self.corps_l.addWidget(self.info)
        self._poids: dict[str, float] = {}
        self._pid, self._x, self._v = None, x, v

    # ------------------------------------------------------------------ état

    def charger(self):
        if self._pid != self.pid:
            self._poids = {}
        self._pid, self.m = self.pid, self.n.structure.charger(self.pid)
        garde, prix = self.t.cle(), self._prix()
        ordre = sorted(self.m.variantes, key=lambda d: d["id"] != va.BASE)
        self.etats = {d["id"]: self.n.structure.etat_variante(self.m, d, prix) for d in ordre}
        self.t.remplir((d["id"], [d["id"], d["nom"], self.etats[d["id"]].capitalize(), (d.get("resultat") or {}).get("etat", ""), self._texte(d["change"]), d["hypotheses"]]) for d in ordre)
        if garde in self.etats:
            self.t.selectionner(garde)
        self._comparaison()
        self._reserves(self.t.cle())

    def _prix(self) -> dict:
        return self.n.parametre(f"{PRIX}_{self.pid}", {})

    def _texte(self, c: dict) -> str:
        if r := c.get("revision"):
            return f"Révision {r['revision']} de {r.get('reference', 'un autre projet')}"
        noms = {"travees_x": "travées selon X", "travees_y": "travées selon Y", "systeme": "stabilité", "palees": "contreventements", "position_palees": "place des palées", "plancher": "planchers", "entraxe_solives": "entraxe des solives"}
        tables = {"systeme": etages.SYSTEMES, "palees": etages.PALEES, "plancher": etages.PLANCHERS, "position_palees": {"rives": "travées de rive", "centre": "travée du milieu"}}
        t = [f"{noms.get(k, k)} : {' ; '.join(map(ecrire_nombre, v)) if isinstance(v, list) else tables[k].get(v, v) if k in tables else ecrire_nombre(v) if isinstance(v, (int, float)) else v}" for k, v in c.get("batiment", {}).items()]
        t += [f"{g.split(',')[0]} : {p}" for g, p in c.get("profils", {}).items()] + ([f"pieds : {c['appuis'].lower()}"] if c.get("appuis") else [])
        return ", ".join(t) or "Rien : c'est le modèle du projet"

    def _lignes(self) -> tuple[dict, dict]:
        """Seuls les résultats à jour se comparent."""
        ordre = sorted((d for d in self.m.variantes if d.get("resultat") and self.etats[d["id"]] == "à jour"), key=lambda d: d["id"] != va.BASE)
        return {d["id"]: d["resultat"] for d in ordre}, {d["id"]: d["nom"] or d["id"] for d in ordre}

    def _comparaison(self):
        L, noms = self._lignes()
        tete, lignes = va.tableau(L, noms, self._poids) if L else (["Critère", "Unité"], [])
        neuf = Tableau(tete, etirer=0)
        self._v.replaceWidget(self.tc, neuf)
        self.tc.deleteLater()
        self.tc = neuf
        self.tc.remplir(enumerate(lignes))
        for i in range(2, len(tete)):
            self.tc.setColumnWidth(i, 170)

    def _reserves(self, i):
        d = next((d for d in self.m.variantes if d["id"] == i), None)
        r = (d or {}).get("resultat") or {}
        t = [REGLE]
        if perimees := [k for k, e in self.etats.items() if e == "périmée"]:
            t.append(f"Résultats périmés, non comparés : {', '.join(perimees)}. Le modèle, un profilé ou un prix a changé depuis.")
        if r:
            a = r.get("analyse", {})
            t += ([f"{d['nom']} : {a['barres']} barres, {a['combinaisons']} combinaisons, {a['ordre']}."] if a else []) + r.get("reserves", [])
        self.info.setText("\n".join(t))

    def _enregistrer(self, m, action):
        self.n.structure.enregistrer(self.pid, m, action)
        self.f.page("Structure")._pid = None
        self.charger()

    def _choisie(self) -> dict:
        d = next((d for d in self.m.variantes if d["id"] == self.t.cle()), None)
        if d is None or d["id"] == va.BASE:
            raise DonneesInvalides("Choisissez une variante dans le tableau.")
        return d

    def _libre(self) -> str:
        pris, n = {d["id"] for d in self.m.variantes}, 1
        while f"V{n}" in pris:
            n += 1
        return f"V{n}"

    def _poser(self, d: dict):
        if any(x["id"] == d["id"] for x in self.m.variantes):
            raise DonneesInvalides(f"« {d['id']} » existe déjà.")
        m = self.m.model_copy(deep=True)
        m.variantes = [*m.variantes, d]
        self._enregistrer(m, f"Variante {d['id']} définie : {d['nom']}")

    # ------------------------------------------------------------------ saisie

    @tenter
    def ajouter(self):
        m = self.m
        if not m.barres:
            raise DonneesInvalides("Ce projet n'a pas encore de structure.")
        b, w = m.batiment, {}
        catalogue = [(p.designation + f"  ({p.famille})", p.cle) for p in self.n.catalogues.lister("profil")]

        def ok():
            c = {}
            if b:
                for k, quoi in (("travees_x", "Travées selon X"), ("travees_y", "Travées selon Y")):
                    if (v := _nombres(w[k].text(), quoi)) != list(b[k]):
                        c[k] = v
                if (v := lire_nombre(w["entraxe_solives"].text(), "Entraxe des solives")) and v != b["entraxe_solives"]:
                    c["entraxe_solives"] = v
                c |= {k: v for k in ("systeme", "palees", "position_palees", "plancher") if (v := w[k].currentData()) != b.get(k)}
            p = {g: v for g, x in profils.items() if (v := x.currentData()) != m.barre(grp[g][0]).profil}
            a = appuis.currentData() or ""
            self._poser(va.definition(ident.text(), nom.text() or ident.text(), hyp.text(), c, p, a))

        f = Formulaire(self, "Nouvelle variante", ok, "Ajouter", 720, "Partez du modèle actuel et ne changez que ce que cette variante modifie. Les charges, les règles et l'annexe nationale restent celles du projet."
                       + ("" if b else " Ce modèle ne vient pas du générateur de bâtiments à étages : pour une autre implantation, créez-la dans un autre projet, puis « Reprendre un autre projet »."))
        z = QWidget()
        g = QFormLayout(z)
        ident, nom, hyp = QLineEdit(self._libre()), QLineEdit(), QLineEdit()
        hyp.setPlaceholderText("Pourquoi cette variante, ce qu'elle suppose")
        for n, x in (("Repère *", ident), ("Nom", nom), ("Hypothèses", hyp)):
            g.addRow(n, x)
        if b:
            for k, n in (("travees_x", "Travées selon X (m) : implantation des portiques"), ("travees_y", "Travées selon Y (m)")):
                w[k] = QLineEdit(" ; ".join(ecrire_nombre(v) for v in b[k]))
                g.addRow(n, w[k])
            w["entraxe_solives"] = QLineEdit(ecrire_nombre(b["entraxe_solives"]))
            g.addRow("Entraxe des solives, au plus (m)", w["entraxe_solives"])
            for k, n, t in (("systeme", "Stabilité", etages.SYSTEMES), ("palees", "Contreventements", etages.PALEES), ("position_palees", "Palées dans les façades", {"rives": "Travées de rive", "centre": "Travée du milieu"}), ("plancher", "Raideur des planchers", etages.PLANCHERS)):
                w[k] = liste([(v, i) for i, v in t.items()], b.get(k))
                g.addRow(n, w[k])
        appuis = liste([("Ne pas changer", ""), *((k, k) for k in APPUIS_USUELS if "dx" in APPUIS_USUELS[k])], "")
        g.addRow("Pieds de poteau", appuis)
        grp, profils = va.groupes(m), {}
        for n, ids in grp.items():
            profils[n] = liste(catalogue, m.barre(ids[0]).profil)
            g.addRow(f"{n} ({len(ids)} barres)", profils[n])
        d = defilant(z)
        d.setMinimumHeight(460)
        f.form.addRow(d)
        f.champs = {"id": ident, "nom": nom, "hypotheses": hyp, "appuis": appuis, **w, **profils}
        f.exec()

    @tenter
    def reprendre(self):
        autres = [(f"{p.reference} — {p.designation}", p.id) for p in self.n.projets.lister() if p.id != self.pid and self.n.structure.revision(p.id)]
        if not autres:
            raise DonneesInvalides("Aucun autre projet n'a de structure.")

        def ok():
            i = projet.currentData()
            rev = self.n.structure.revision(i)
            ref = self.n.projets.obtenir(i).reference
            self._poser(va.definition(ident.text(), nom.text() or ref, hyp.text(), revision={"projet": i, "revision": rev, "reference": ref}))

        f = Formulaire(self, "Reprendre un autre projet", ok, "Ajouter", intro="La variante reprend la dernière révision de cet autre projet, telle qu'elle est aujourd'hui. Vérifiez que ses charges et ses règles sont les mêmes : la comparaison n'a de sens qu'à cette condition.")
        ident = f.ajouter("Repère *", QLineEdit(self._libre()))
        projet = f.ajouter("Projet", liste(autres, autres[0][1]))
        nom, hyp = f.ajouter("Nom", QLineEdit()), f.ajouter("Hypothèses", QLineEdit())
        f.champs = {"id": ident, "projet": projet, "nom": nom, "hypotheses": hyp}
        f.exec()

    @tenter
    def supprimer(self):
        d, m = self._choisie(), self.m.model_copy(deep=True)
        m.variantes = [x for x in m.variantes if x["id"] != d["id"]]
        self._enregistrer(m, f"Variante {d['id']} supprimée")

    @tenter
    def poids(self):
        L, _ = self._lignes()
        if not L:
            raise DonneesInvalides("Calculez d'abord les variantes.")
        codes = [k for k, c in va.CRITERES.items() if c.mieux and any(r["valeurs"].get(k) is not None for r in L.values())]

        def ok():
            self._poids = {k: v for k, x in w.items() if (v := lire_nombre(x.text(), va.CRITERES[k].nom))}
            va.notes(L, self._poids)
            self._comparaison()

        f = Formulaire(self, "Poids des critères", ok, "Appliquer", 560, "Donnez un poids aux critères qui comptent pour ce projet. Sans poids, aucune note n'est calculée. La note classe les variantes admissibles selon vos choix ; elle ne décide pas.")
        w = {k: f.ajouter(va.CRITERES[k].nom, QLineEdit(ecrire_nombre(self._poids.get(k)) if self._poids.get(k) else "")) for k in codes}
        f.champs = w
        f.exec()

    @tenter
    def prix(self):
        p = self._prix()

        def ok():
            v = {k: lire_nombre(w[k].text(), "Prix") for k in ("kg", "piece", "bout")}
            if any(x is not None and x < 0 for x in v.values()):
                raise DonneesInvalides("Un prix est positif.")
            if any(v.values()) and not w["origine"].text().strip():
                raise DonneesInvalides("Indiquez d'où viennent ces prix : devis, bordereau, date.")
            self.n.definir_parametre(f"{PRIX}_{self.pid}", {k: x for k, x in {**v, "devise": w["devise"].text().strip(), "origine": w["origine"].text().strip()}.items() if x} if any(v.values()) else {})
            self.charger()

        f = Formulaire(self, "Prix", ok, intro="Le logiciel ne connaît aucun prix. Sans eux, le coût n'apparaît pas. L'estimation est leur simple produit par les quantités du modèle : ni transport, ni peinture, ni marge.")
        w = {k: f.ajouter(n, QLineEdit(ecrire_nombre(p[k]) if p.get(k) else "")) for k, n in (("kg", "Par kilogramme d'acier fabriqué"), ("piece", "Par barre levée et posée"), ("bout", "Par bout de barre à assembler"))}
        w["devise"] = f.ajouter("Monnaie", QLineEdit(p.get("devise", "")))
        w["origine"] = f.ajouter("Origine des prix", QLineEdit(p.get("origine", "")))
        f.champs = w
        f.exec()

    # ------------------------------------------------------------------ calcul

    @tenter
    def calculer(self):
        n, pid, prix = self.n.structure, self.pid, self._prix()
        if not self.m.combinaisons:
            raise DonneesInvalides("Générez d'abord les combinaisons : écran Structure, onglet Combinaisons.")

        def fini(r):
            self.f.page("Structure")._pid = None
            self.charger()
            L, _ = self._lignes()
            bon = sum(x["etat"].startswith("Admissible") for x in L.values())
            information(self, f"{len(r)} modèles calculés, dont {bon} admissible(s).\n\n" + REGLE, "Variantes calculées")

        self.f.lancer("Variantes", lambda p: n.evaluer_variantes(pid, None, prix, p), fini)

    @tenter
    def retenir(self):
        d = self._choisie()
        r = d.get("resultat") or {}
        etat = self.etats[d["id"]]
        if etat != "à jour":
            raise DonneesInvalides(f"Les résultats de {d['id']} sont {'à calculer' if etat == 'à calculer' else etat + 's' if etat == 'périmée' else etat} : calculez les variantes avant d'en retenir une.")
        if not confirmer(self, f"Remplacer le modèle du projet par {d['id']}, {d['nom']} ? État : {r['etat'].lower()}. Le modèle actuel reste dans les révisions. L'analyse, les vérifications, les assemblages et les documents seront à refaire.", "Retenir"):
            return
        self.n.structure.retenir_variante(self.pid, d["id"])
        self.f.page("Structure")._pid = None
        self.charger()

    @tenter
    def exporter(self):
        from ...rapports.tableurs import excel

        L, noms = self._lignes()
        if not L:
            raise DonneesInvalides("Calculez d'abord les variantes.")
        f, _ = QFileDialog.getSaveFileName(self, "Exporter la comparaison", "variantes.xlsx", "Excel (*.xlsx)")
        if f:
            par = {d["id"]: d for d in self.m.variantes}
            prix = self._prix()
            excel({"Comparaison": va.tableau(L, noms, self._poids), "Définitions": (["Repère", "Nom", "Ce qui change", "Hypothèses", "Empreinte"], [[i, noms[i], self._texte(par[i]["change"]), par[i]["hypotheses"], L[i]["cle"][:16]] for i in L]),
                   "Réserves": (["Variante", "Réserve"], [[noms[i], t] for i, r in L.items() for t in r["reserves"]] + [["Toutes", REGLE]]), "Poids et prix": (["Donnée", "Valeur"], [*([va.CRITERES[k].nom, v] for k, v in self._poids.items()), *([k, v] for k, v in prix.items())])}, Path(f))
            information(self, "Comparaison exportée.")
