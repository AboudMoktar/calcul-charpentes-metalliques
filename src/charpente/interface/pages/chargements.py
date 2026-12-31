"""Écran Chargements : surfaces de plancher, de toiture et de façade reportées sur les barres, puis descente de charges de l'analyse."""

from datetime import date
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QFileDialog, QLineEdit, QSplitter, QTabWidget, QVBoxLayout, QWidget

from ...domaine.erreurs import DonneesInvalides
from ...rapports.donnees import nombre_fr
from ...structure import descente, doublons, explication, surfaces, zones
from ...structure.modele import SAISIE, ChargeSurface, GroupeCharges, Surface
from ..composants import Formulaire, Page, Tableau, bloc, bouton, confirmer, ecrire_nombre, information, libelle, ligne, lire_nombre, liste, tenter
from ..vue3d import Vue3D

DIRECTIONS = {"Z, verticale": "z", "X": "x", "Y": "y", "Normale à la surface": "n"}


class PageChargements(Page):
    titre = "Chargements"
    soustitre = "Donnez les charges au m² une seule fois : le logiciel les reporte sur les barres, à chaque analyse, d'après la géométrie du moment."
    exige_projet = True

    def construire(self):
        self.actions.addWidget(bouton("Descente de charges", self.descendre, "principal", "Charges appliquées, poteaux et appuis, d'après l'analyse à jour"))
        self.onglets = QTabWidget()
        self.onglets.setObjectName("serre")
        self.corps_l.addWidget(self.onglets, 1)
        s = QSplitter(Qt.Orientation.Horizontal)
        s.setHandleWidth(12)
        s.setChildrenCollapsible(False)
        gauche = QWidget()
        v = QVBoxLayout(gauche)
        v.setContentsMargins(0, 8, 0, 0)
        self.t = Tableau(["Surface", "Usage", "Aire (m²)", "Porte", "Mailles", "Barres"], etirer=1)
        self.t.choisi.connect(self._montrer)
        self.t.active.connect(lambda _: self.modifier())
        f, w = bloc("Surfaces", libelle("Choisissez dans la vue les barres qui portent la surface et celles qui la bordent (Ctrl et glisser), ou un niveau entier.", "note"), self.t,
                    ligne(bouton("Ajouter", self.ajouter), bouton("Modifier", self.modifier), bouton("Trémie", self.tremie, aide="Vide ou remplit la maille dont trois points au moins sont choisis dans la vue"), bouton("Supprimer", self.supprimer, "danger")))
        w.setStretch(2, 1)
        v.addWidget(f, 3)
        self.tc = Tableau(["Cas", "Charge", "kN/m²", "Direction", "Total (kN)", "Origine"], etirer=5)
        self.tc.choisi.connect(self._un_cas)
        self.tc.active.connect(lambda _: self.modifier_charge())
        g, w = bloc("Charges de la surface choisie", self.tc, ligne(bouton("Ajouter", self.ajouter_charge), bouton("Modifier", self.modifier_charge), bouton("Par travées", self.par_travees, aide="Partage une charge d'exploitation en un cas par travée, pour les combinaisons en travées alternées"), bouton("Supprimer", self.supprimer_charge, "danger")))
        w.setStretch(1, 1)
        v.addWidget(g, 2)
        s.addWidget(gauche)
        self.vue = Vue3D()
        self.info = libelle("", "info")
        h, w = bloc("", self.vue, self.info)
        w.setStretch(0, 1)
        s.addWidget(h)
        s.setSizes([560, 660])
        self.onglets.addTab(s, "Surfaces")
        self.note = libelle("", "info")
        d = QWidget()
        self.dl = QVBoxLayout(d)
        self.dl.setContentsMargins(0, 8, 0, 0)
        self.dl.addWidget(self.note)
        self.td = QTabWidget()
        self.dl.addWidget(self.td, 1)
        self.dl.addLayout(ligne(bouton("Exporter en Excel", self.exporter)))
        self.onglets.addTab(d, "Descente de charges")
        self._onglet_doublons()
        self._onglet_groupes()
        self.tr = Tableau(["Cas", "Créée par", "Désignation", "Sur", "Valeur", "Total (kN)", "Document d'origine", "Reportée sur"], etirer=7)
        x = QWidget()
        v = QVBoxLayout(x)
        v.setContentsMargins(0, 8, 0, 0)
        v.addWidget(libelle("Toutes les charges du projet, ce qui les a créées, le document dont elles viennent, et les barres qui reçoivent les charges de surface.", "note"))
        v.addWidget(self.tr, 1)
        self.onglets.addTab(x, "Origine des charges")
        self.onglets.currentChanged.connect(lambda _: self._autres())
        self.tables: dict = {}
        self._pid = None

    def _onglet_doublons(self):
        x = QWidget()
        v = QVBoxLayout(x)
        v.setContentsMargins(0, 8, 0, 0)
        v.addWidget(libelle("Deux charges qui se ressemblent ne sont pas forcément la même. Le logiciel montre ce qui l'inquiète, et vous décidez : retirer la charge directe, lui donner une désignation, ou dire pourquoi les deux sont distinctes. "
                            "« Certain » empêche l'analyse ; « probable » arrête l'enchaînement automatique ; « possible » est un simple avertissement.", "note"))
        self.tdb = Tableau(["Certitude", "Première charge", "Seconde charge", "Éléments", "Valeurs", "Pourquoi", "Votre réponse"], etirer=5)
        self.tdb.choisi.connect(self._voir_doublon)
        v.addWidget(self.tdb, 1)
        self.ndb = libelle("", "info")
        v.addWidget(self.ndb)
        v.addLayout(ligne(bouton("Ce sont deux charges distinctes", self.distinctes), bouton("Retirer ma réponse", self.oublier), bouton("Retirer la charge directe", self.retirer_directe, "danger")))
        self.onglets.addTab(x, "Doubles comptages")
        self.doubles: dict[str, doublons.Doublon] = {}

    def _onglet_groupes(self):
        x = QWidget()
        v = QVBoxLayout(x)
        v.setContentsMargins(0, 8, 0, 0)
        v.addWidget(libelle("Quels cas variables peuvent agir ensemble. Sans groupe, chaque nature suit la règle habituelle. Le groupe et le cas dont il dépend se choisissent dans la fiche du cas (écran Structure, onglet Cas).", "note"))
        self.tg = Tableau(["Groupe", "Cas", "Règle"], etirer=1)
        v.addWidget(self.tg, 1)
        v.addLayout(ligne(bouton("Nouveau groupe", self.nouveau_groupe), bouton("Modifier", self.modifier_groupe), bouton("Déclarer incompatibles", self.incompatibles), bouton("Supprimer", self.supprimer_groupe, "danger")))
        self.onglets.addTab(x, "Groupes de charges")

    # ------------------------------------------------------------------ état

    def _autres(self):
        """Onglets qui demandent un calcul : remplis seulement quand on les regarde."""
        if self._pid is None:
            return
        titre = self.onglets.tabText(self.onglets.currentIndex())
        if titre.startswith("Doubles"):
            garde = self.tdb.cle()
            self.doubles = {d.cle: d for d in doublons.chercher(self.m, *self.n.structure.catalogues(self.m))}
            self.tdb.remplir((k, [d.niveau.capitalize() if d.ouvert else "Répondu", d.a, d.b, ", ".join(d.elements[:8]) + ("…" if len(d.elements) > 8 else ""), d.valeurs, d.risque, d.declare]) for k, d in self.doubles.items())
            choix = garde if garde in self.doubles else next(iter(self.doubles), None)
            if choix:
                self.tdb.selectionner(choix)
            self._voir_doublon(choix)
        elif titre.startswith("Groupes"):
            noms = [("g", g.nom) for g in self.m.groupes_charges]
            lignes = explication.compatibilites(self.m)
            r = iter(noms)
            inc = iter(range(len(self.m.incompatibles)))
            self.tg.remplir((next(r) if t.startswith("Groupe «") else ("i", next(inc)) if t == "Incompatibles" else ("x", k), [t, c, regle]) for k, (t, c, regle) in enumerate(lignes))
        elif titre.startswith("Origine"):
            self.tr.remplir((k, [x.cas, x.producteur, x.designation or "Sans désignation", x.ou, x.valeur, round(x.total, 2) if x.total is not None else None, x.origine or "Non renseignée", ", ".join(x.vers[:12]) + ("…" if len(x.vers) > 12 else "")]) for k, x in enumerate(doublons.registre(self.m)))

    def _voir_doublon(self, cle):
        d = self.doubles.get(cle)
        self.ndb.setText("Aucun double comptage trouvé. La recherche ne voit que des ressemblances : deux charges de désignations différentes ne sont jamais rapprochées." if not self.doubles else d.texte + (f" Votre réponse : {d.declare}" if d.declare else "") if d else "")
        if d:
            ids = {b.id for b in self.m.barres}
            self.vue.choisir([x for x in d.elements if x in ids])

    def _doublon(self) -> doublons.Doublon:
        d = self.doubles.get(self.tdb.cle())
        if d is None:
            raise DonneesInvalides("Choisissez une ligne du tableau.")
        return d

    @tenter
    def distinctes(self):
        d = self._doublon()

        def ok():
            m = self.m.model_copy(deep=True)
            doublons.declarer(m, d.cle, motif.text(), self.n.utilisateur(), f"{date.today():%d/%m/%Y}", *self.n.structure.catalogues(m))
            self._enregistrer(m, f"Charges déclarées distinctes : {', '.join(d.elements[:5])}, {motif.text().strip()[:80]}")
            self._autres()

        f = Formulaire(self, "Deux charges distinctes", ok, largeur=620, intro=d.texte + " Votre réponse est inscrite avec votre nom. Elle tombe si l'une des deux charges change.")
        motif = f.ajouter("Pourquoi sont-elles distinctes ? *", QLineEdit(d.declare))
        motif.setPlaceholderText("Seconde couche, cloison au droit de la poutre, équipement posé dessus…")
        f.exec()

    @tenter
    def oublier(self):
        d, m = self._doublon(), self.m.model_copy(deep=True)
        if d.ouvert:
            raise DonneesInvalides("Vous n'avez pas répondu à cette ligne.")
        m.independances = [x for x in m.independances if x.cle != d.cle]
        self._enregistrer(m, "Réponse à un double comptage retirée")
        self._autres()

    @tenter
    def retirer_directe(self):
        d = self._doublon()
        if not d.ou:
            raise DonneesInvalides("Ici, aucune des deux n'est une charge directe. Corrigez la surface, ou le cas qui ajoute le poids propre.")
        genre, k = d.ou
        nom = {"barre": "charges_barres", "point": "charges_points", "panneau": "charges_panneaux"}[genre]
        if not confirmer(self, f"Retirer {d.b if 'direct' in d.b or 'ponctuelle' in d.b or 'panneau' in d.b else 'la charge directe'}, sur {d.elements[0]} ? {d.valeurs}. L'autre charge reste. Une nouvelle révision est créée ; l'ancienne reste consultable.", "Retirer", danger=True):
            return
        m = self.m.model_copy(deep=True)
        setattr(m, nom, [c for i, c in enumerate(getattr(m, nom)) if i != k])
        self._enregistrer(m, f"Double comptage corrigé : charge directe retirée sur {d.elements[0]}")
        self._autres()

    # ------------------------------------------------------------------ groupes

    def _groupe(self, g: GroupeCharges | None):
        var = [c for c in self.m.cas if c.nature not in ("Permanente", "Accidentelle")]

        def ok():
            m = self.m.model_copy(deep=True)
            n = GroupeCharges(nom=nom.text().strip(), mode=mode.currentData(), distincte=dis.isChecked())
            if any(x.nom == n.nom for x in m.groupes_charges if g is None or x.nom != g.nom):
                raise DonneesInvalides(f"« {n.nom} » existe déjà.")
            m.groupes_charges = [n if x.nom == g.nom else x for x in m.groupes_charges] if g else [*m.groupes_charges, n]
            for c in m.cas:
                if c.id in coches:
                    c.groupe = n.nom if coches[c.id].isChecked() else "" if g and c.groupe == g.nom else c.groupe
            if g and g.nom != n.nom:
                m.incompatibles = [[n.nom if y == g.nom else y for y in x] for x in m.incompatibles]
            self._enregistrer(m, f"Groupe de charges {n.nom} enregistré")
            self._autres()

        if not var:
            raise DonneesInvalides("Créez d'abord des cas d'exploitation : écran Structure, onglet Cas.")
        f = Formulaire(self, f"Groupe {g.nom}" if g else "Nouveau groupe de charges", ok, largeur=600, intro="Travées alternées : les cas doivent se suivre dans l'ordre des travées. Le logiciel charge tout, une travée sur deux, puis deux voisines autour de chaque appui.")
        nom = f.ajouter("Nom *", QLineEdit(g.nom if g else ""))
        mode = f.ajouter("Règle", liste([(v.capitalize(), k) for k, v in explication.MODES.items()], g.mode if g else "un_seul"))
        dis = f.ajouter("", QCheckBox("Action distincte : dominante à son tour"))
        dis.setToolTip("Sans cette case, toute l'exploitation des planchers est une seule action, comme le demande l'EN 1991-1-1, 3.3.1(2)P : tous ses cas présents sont dominants ensemble.")
        dis.setChecked(bool(g and g.distincte))
        coches = {}
        for c in var[:40]:
            coches[c.id] = f.ajouter("", QCheckBox(f"{c.id} {c.nom}".strip()))
            coches[c.id].setChecked(bool(g and c.groupe == g.nom))
        f.exec()

    def _groupe_choisi(self) -> tuple:
        k = self.tg.cle()
        if not k or k[0] == "x":
            raise DonneesInvalides("Choisissez un groupe que vous avez créé, ou une ligne « Incompatibles ». Les autres lignes sont les règles habituelles de la norme.")
        return k

    @tenter
    def nouveau_groupe(self):
        self._groupe(None)

    @tenter
    def modifier_groupe(self):
        k = self._groupe_choisi()
        if k[0] == "i":
            raise DonneesInvalides("Une incompatibilité se supprime et se refait.")
        self._groupe(next(g for g in self.m.groupes_charges if g.nom == k[1]))

    @tenter
    def supprimer_groupe(self):
        k, m = self._groupe_choisi(), self.m.model_copy(deep=True)
        if k[0] == "i":
            del m.incompatibles[k[1]]
        else:
            m.groupes_charges = [g for g in m.groupes_charges if g.nom != k[1]]
            m.incompatibles = [x for x in m.incompatibles if k[1] not in x]
            for c in m.cas:
                c.groupe = "" if c.groupe == k[1] else c.groupe
        self._enregistrer(m, "Règle de compatibilité supprimée")
        self._autres()

    @tenter
    def incompatibles(self):
        noms = [*((f"Groupe {g.nom}", g.nom) for g in self.m.groupes_charges), *((f"Cas {c.id} {c.nom}".strip(), c.id) for c in self.m.cas if c.nature not in ("Permanente", "Accidentelle"))]
        if len(noms) < 2:
            raise DonneesInvalides("Il faut deux cas variables au moins.")

        def ok():
            if a.currentData() == b.currentData():
                raise DonneesInvalides("Choisissez deux groupes ou cas différents.")
            m = self.m.model_copy(deep=True)
            if sorted((a.currentData(), b.currentData())) not in [sorted(x) for x in m.incompatibles]:
                m.incompatibles.append([a.currentData(), b.currentData()])
            self._enregistrer(m, f"{a.currentData()} et {b.currentData()} déclarés incompatibles")
            self._autres()

        f = Formulaire(self, "Actions incompatibles", ok, largeur=560, intro="Ces deux actions ne seront jamais dans une même combinaison. À réserver à une impossibilité physique : par exemple un pont roulant à l'arrêt pour l'entretien.")
        a, b = f.ajouter("Première", liste(noms, noms[0][1])), f.ajouter("Seconde", liste(noms, noms[1][1]))
        f.exec()

    @tenter
    def par_travees(self):
        s, k = self._surface(), self.tc.cle()
        if k is None:
            raise DonneesInvalides("Choisissez une charge d'exploitation dans le tableau.")
        axes = [a for a in ("x", "y") if len(zones.files(self.m, a)) > 2]
        if not axes:
            raise DonneesInvalides("Il n'y a pas deux travées entre poteaux : rien à alterner.")

        def ok():
            m = self.m.model_copy(deep=True)
            n = zones.alterner(m, s.id, k, axe.currentData(), mode.currentData())
            self._enregistrer(m, f"Charge de {s.id} partagée en {len(n)} travées")

        f = Formulaire(self, "Une charge par travée", ok, "Partager", 600, "Une charge d'exploitation peut n'occuper qu'une partie du plancher, là où elle est la plus défavorable (EN 1991-1-1, 6.2.1). Cette charge devient un cas par travée ; les combinaisons les chargent tour à tour. Leur somme redonne la charge actuelle.")
        axe = f.ajouter("Travées selon", liste([(a.upper(), a) for a in axes], axes[0]))
        mode = f.ajouter("Règle", liste([("Travées alternées", "alternes"), ("Toutes les dispositions possibles", "independants")], "alternes"))
        f.exec()

    def charger(self):
        neuf = self._pid != self.pid
        self._pid, self.m = self.pid, self.n.structure.charger(self.pid)
        garde = None if neuf else self.t.cle()
        lignes = []
        for s in self.m.surfaces:
            try:
                ks = surfaces.mailles(self.m, s)
                lignes.append((s.id, [s.id + (f", {s.nom}" if s.nom else ""), s.categorie or "—", round(sum(k.aire for k in ks if not k.ouverte), 2), "Une direction" if s.report == "une" else "Deux directions", f"{sum(not k.ouverte for k in ks)}" + (f" + {n} vide(s)" if (n := sum(k.ouverte for k in ks)) else ""), len(s.barres)]))
            except DonneesInvalides as e:
                lignes.append((s.id, [s.id, str(e), None, "", "", len(s.barres)]))
        self.t.remplir(lignes)
        self.vue.definir(self.m, garder=not neuf)
        if self.m.surfaces:
            self.t.selectionner(garde if garde in {s.id for s in self.m.surfaces} else self.m.surfaces[0].id)
        self._montrer(self.t.cle())
        if neuf:
            self.tables = {}
            self._tables()
        if not self.m.barres:
            self.info.setText("Dessinez d'abord la structure.")
        self._autres()

    def _surface(self) -> Surface:
        s = next((s for s in self.m.surfaces if s.id == self.t.cle()), None)
        if s is None:
            raise DonneesInvalides("Choisissez une surface dans le tableau.")
        return s

    def _montrer(self, i):
        s = next((s for s in self.m.surfaces if s.id == i), None)
        if s is None:
            self.tc.remplir([])
            return
        try:
            aires = [surfaces.reports(self.m, s, c)[1] for c in s.charges]
            n = surfaces.reports(self.m, s)[2]
        except DonneesInvalides:
            aires, n = [None] * len(s.charges), None
        noms = {v: k for k, v in DIRECTIONS.items()}
        f = lambda c: abs(float(n["xyz".index(c.direction)])) if c.projete and c.direction != "n" else 1.0  # noqa: E731
        self.tc.remplir((k, [c.cas, c.libelle, c.q, noms[c.direction] + (", projetée" if c.projete else "") + (", zone" if c.zone else ""), round(c.q * aires[k] * f(c), 2) if aires[k] is not None else None, c.origine or "Non renseignée"]) for k, c in enumerate(s.charges))
        self.vue.choisir(s.barres)
        self._un_cas(0)

    def _un_cas(self, k):
        """La vue ne montre que le cas de la charge choisie : superposées, les valeurs ne se lisent pas."""
        s = next((s for s in self.m.surfaces if s.id == self.t.cle()), None)
        cas = s.charges[k].cas if s and k is not None and k < len(s.charges) else ""
        self.vue.cas_visible = cas
        self.vue.update()
        self.info.setText(f"Charges du cas {cas}, reportées sur les barres." if cas else f"{len(self.m.barres)} barres, {len(self.m.surfaces)} surface(s).")

    def _enregistrer(self, m, action):
        self.n.structure.enregistrer(self.pid, m, action)
        self.f.page("Structure")._pid = None
        self.charger()

    # ------------------------------------------------------------------ surfaces

    def _former(self, s: Surface | None):
        choisies = [b.id for b in self.m.barres if b.id in self.vue.barres_sel]
        z = {}
        for p in self.m.points:
            z.setdefault(round(p.z, 3), None)
        niveaux = [(f"Niveau {nombre_fr(v)} m ({len(b)} barres)", v) for v in sorted(z) if len(b := surfaces.niveau(self.m, v)) >= 3]
        sources = ([("Garder ses barres", "garder")] if s else []) + ([(f"Les {len(choisies)} barres choisies dans la vue", "vue")] if len(choisies) >= 3 else []) + niveaux
        if not sources:
            raise DonneesInvalides("Choisissez au moins trois barres dans la vue. Aucun niveau du modèle n'a trois barres horizontales.")

        def ok():
            m = self.m.model_copy(deep=True)
            src = source.currentData()
            barres = list(s.barres) if src == "garder" else choisies if src == "vue" else surfaces.niveau(m, src)
            x = Surface(id=code.text().strip(), nom=nom.text().strip(), barres=barres, report=report.currentData(), porteuse=porte.currentData() or "", categorie=usage.currentData() or "",
                        ouvertures=s.ouvertures if s and src == "garder" else [], charges=s.charges if s else [])
            if any(y.id == x.id for y in m.surfaces if s is None or y.id != s.id):
                raise DonneesInvalides(f"« {x.id} » existe déjà.")
            surfaces.reports(m, x)  # refusée ici plutôt qu'à l'analyse
            m.surfaces = [x if y.id == s.id else y for y in m.surfaces] if s else [*m.surfaces, x]
            self._enregistrer(m, f"Surface {x.id} enregistrée")
            self.t.selectionner(x.id)
            self._montrer(x.id)

        f = Formulaire(self, f"Surface {s.id}" if s else "Nouvelle surface", ok, largeur=620, intro="La surface n'ajoute aucune raideur : elle ne fait que porter des charges. Pour un plancher en tôle qui raidit la structure, voyez l'onglet Panneaux de l'écran Structure.")
        code = f.ajouter("Code *", QLineEdit(s.id if s else self.m.libre("S", "surfaces")))
        nom = f.ajouter("Nom", QLineEdit(s.nom if s else ""))
        source = f.ajouter("Barres", liste(sources, sources[0][1]))
        report = f.ajouter("Report", liste([("Une direction : bac, plancher sur solives, bardage", "une"), ("Deux directions : dalle appuyée sur ses quatre côtés", "deux")], s.report if s else "une"))
        porte = f.ajouter("Porte sur les barres parallèles à", liste([("Automatique : la surface porte dans son sens le plus court", ""), *((b.id, b.id) for b in self.m.barres if b.id in set(choisies) | set(s.barres if s else ()))], s.porteuse if s else ""))
        usage = f.ajouter("Usage (EN 1991-1-1)", liste([("Non précisé", ""), *((k, k) for k in surfaces.PLAGES)], s.categorie if s else ""))
        usage.setToolTip("Sert à comparer votre charge d'exploitation à la plage de la norme. La valeur reste la vôtre : l'annexe nationale la fixe.")
        f.exec()

    @tenter
    def ajouter(self):
        self._former(None)

    @tenter
    def modifier(self):
        self._former(self._surface())

    @tenter
    def supprimer(self):
        s, m = self._surface(), self.m.model_copy(deep=True)
        m.surfaces = [x for x in m.surfaces if x.id != s.id]
        self._enregistrer(m, f"Surface {s.id} supprimée")

    @tenter
    def tremie(self):
        s, pts = self._surface(), self.vue.points_sel
        if len(pts) < 3:
            raise DonneesInvalides("Choisissez dans la vue au moins trois points de la maille à vider ou à remplir (Ctrl).")
        m = self.m.model_copy(deep=True)
        x = next(y for y in m.surfaces if y.id == s.id)
        k = [k for k in surfaces.mailles(m, x) if pts <= set(k.points)]
        if len(k) != 1:
            raise DonneesInvalides("Ces points ne désignent pas une seule maille de cette surface.")
        reste = [o for o in x.ouvertures if not set(o) <= set(k[0].points)]
        x.ouvertures = reste if len(reste) < len(x.ouvertures) else [*x.ouvertures, list(k[0].points)]
        self._enregistrer(m, f"Trémies de la surface {s.id} modifiées")

    # ------------------------------------------------------------------ charges

    def _charge(self, rang: int | None):
        s = self._surface()
        c = s.charges[rang] if rang is not None else None
        if not self.m.cas:
            raise DonneesInvalides("Créez d'abord un cas de charge : écran Structure, onglet Cas.")

        def ok():
            q = lire_nombre(val.text(), "Valeur")
            if not q:
                raise DonneesInvalides("La valeur est obligatoire.")
            m = self.m.model_copy(deep=True)
            x = next(y for y in m.surfaces if y.id == s.id)
            n = ChargeSurface(cas=cas.currentData(), q=q, direction=di.currentData(), projete=pr.isChecked(), libelle=lib.text().strip(), origine=org.text().strip(), source=SAISIE, zone=c.zone if c else [])
            if rang is None:
                x.charges.append(n)
            else:
                x.charges[rang] = n
            self._enregistrer(m, f"Charge de la surface {s.id} enregistrée")

        plage = surfaces.PLAGES.get(s.categorie)
        f = Formulaire(self, f"Charge de la surface {s.id}", ok, largeur=600, intro="Vers le bas, la valeur est négative." + (f" Exploitation, « {s.categorie} » : la norme laisse à l'annexe nationale {nombre_fr(plage[0])}" + (f" à {nombre_fr(plage[1])}" if plage[1] < 1e9 else " au moins") + " kN/m²." if plage else ""))
        cas = f.ajouter("Cas de charge", liste([(f"{x.id} {x.nom}".strip(), x.id) for x in self.m.cas], c.cas if c else self.m.cas[0].id))
        lib = f.ajouter("Désignation", QLineEdit(c.libelle if c else ""))
        lib.setPlaceholderText("Bac acier, isolation, étanchéité, exploitation…")
        val = f.ajouter("Valeur (kN/m²) *", QLineEdit(ecrire_nombre(c.q) if c else ""))
        di = f.ajouter("Direction", liste(list(DIRECTIONS.items()), c.direction if c else "z"))
        pr = f.ajouter("", QCheckBox("Rapportée à la surface projetée (neige)"))
        pr.setChecked(bool(c and c.projete))
        org = f.ajouter("Origine", QLineEdit(c.origine if c else ""))
        org.setPlaceholderText("Fiche du fabricant, norme et annexe, demande du client…")
        f.exec()

    @tenter
    def ajouter_charge(self):
        self._charge(None)

    @tenter
    def modifier_charge(self):
        if self.tc.cle() is None:
            raise DonneesInvalides("Choisissez une charge dans le tableau.")
        self._charge(self.tc.cle())

    @tenter
    def supprimer_charge(self):
        s, k, m = self._surface(), self.tc.cle(), self.m.model_copy(deep=True)
        if k is None:
            raise DonneesInvalides("Choisissez une charge dans le tableau.")
        del next(y for y in m.surfaces if y.id == s.id).charges[k]
        self._enregistrer(m, f"Charge de la surface {s.id} supprimée")

    # ------------------------------------------------------------------ descente

    def _tables(self):
        while self.td.count():
            self.td.removeTab(0)
        for nom, (tete, lignes) in self.tables.items():
            t = Tableau(tete)
            t.remplir(enumerate(lignes))
            self.td.addTab(t, nom)
        if not self.tables:
            self.note.setText("Lancez « Descente de charges » après l'analyse de la structure.")

    @tenter
    def descendre(self):
        d = self.n.structure.descente(self.pid)
        self.tables = descente.tableaux(d)
        self._tables()
        self.note.setText("\n".join([f"Les réactions équilibrent les charges de chaque cas : écart de {max(c.ecart for c in d.cas):.0e} kN au plus. Les charges sont recalculées depuis vos données, les réactions viennent de l'analyse.", *d.avis]))
        self.onglets.setCurrentIndex(1)

    @tenter
    def exporter(self):
        from ...rapports.tableurs import excel

        if not self.tables:
            raise DonneesInvalides("Lancez d'abord la descente de charges.")
        ref = "".join(c if c.isalnum() or c in "-_" else "_" for c in self.n.projets.obtenir(self.pid).reference)
        f, _ = QFileDialog.getSaveFileName(self, "Enregistrer la descente de charges", f"{ref}_descente_de_charges.xlsx", "Excel (*.xlsx)")
        if f:
            excel(self.tables, Path(f))
            information(self, f"Enregistré : {f}")
