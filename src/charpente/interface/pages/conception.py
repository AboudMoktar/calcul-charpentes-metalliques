from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QCheckBox, QFileDialog, QFormLayout, QLineEdit, QSpinBox, QSplitter, QStackedWidget, QTabWidget, QVBoxLayout, QWidget

from ...domaine.qualification import PARTIEL
from ...conception import atelier, batiment, charges
from ...conception.dimensionnement import AVERTISSEMENT
from ...conception.programme import FACES, OSSATURES, ROLES, TOITURES, USAGES, Mezzanine, Ouverture, PontRoulant, Programme
from ...domaine.erreurs import DonneesInvalides
from ...normes import ec1_climat as ec1
from ...rapports.donnees import nombre_fr
from ...structure.combinaisons import PSI
from ..composants import Formulaire, Page, Tableau, bloc, bouton, confirmer, defilant, ecrire_nombre, information, libelle, ligne, lire_nombre, liste, tenter
from ..vue3d import VUES, Vue3D

CLE = "conception"  # paramètre du projet où le programme est gardé entre deux ouvertures

# onglet : [(libellé, attribut, genre, unité ou choix, aide)]
CHAMPS = {
    "Bâtiment": [
        ("Usage", "usage", "liste", [(u, u) for u in USAGES], ""),
        ("Longueur (m)", "longueur", "nombre", "", ""),
        ("Portées des nefs (m)", "nefs", "nombres", "", "Une valeur par nef, séparées par « ; »."),
        ("Hauteur à l'égout (m)", "hauteur", "nombre", "", "À l'axe de la structure."),
        ("Hauteur libre exigée (m)", "hauteur_libre", "nombre", "", "0 : aucune exigence."),
        ("Toiture", "toiture", "liste", [(v, k) for k, v in TOITURES.items()], ""),
        ("Pente (%)", "pente", "nombre", "", ""),
        ("Ossature", "ossature", "liste", [(v, k) for k, v in OSSATURES.items()], ""),
        ("Nombre de portiques", "portiques", "entier", (2, 60), "Pignons compris."),
        ("Pieds de poteaux", "pied", "liste", [("Articulés", "Articulation"), ("Encastrés", "Encastrement")], "Un pied encastré charge davantage les fondations."),
        ("Acier", "acier", "acier", "", ""),
        ("Acier des éléments secondaires", "acier_secondaire", "acier?", "", ""),
    ],
    "Éléments": [
        ("Entraxe maximal des pannes (m)", "entraxe_pannes", "nombre", "", "Fixé par la portée de la couverture."),
        ("Entraxe maximal des lisses (m)", "entraxe_lisses", "nombre", "", "Fixé par la portée du bardage."),
        ("Entraxe des potelets de pignon (m)", "entraxe_potelets", "nombre", "", ""),
        ("Hauteur des fermes sur appui (m)", "hauteur_ferme", "nombre", "", "0 : portée / 14."),
        ("Bracons sous une panne sur deux", "bracons", "case", "", "Ils tiennent la semelle inférieure des arbalétriers."),
        ("Contreventement", "contreventement", "liste", [("Croix tendues", "croix"), ("Une diagonale en tube (attaches à concevoir)", "tubes")], ""),
        ("Travées contreventées", "travees_contreventees", "entiers", "", "Numéros séparés par « ; ». Vide : premières, dernières, et milieu au-delà de 50 m."),
        ("Contreventer aussi les files intérieures", "contreventement_interieur", "case", "", ""),
    ],
    "Charges": [
        ("Couverture (kN/m² de toiture)", "couverture", "nombre", "", ""),
        ("Bardage (kN/m²)", "bardage", "nombre", "", ""),
        ("Équipements suspendus (kN/m²)", "equipements", "nombre", "", ""),
        ("Entretien de la toiture (kN/m²)", "entretien", "nombre", "", "Catégorie H, jamais cumulée avec la neige ou le vent."),
        ("Origine de ces charges", "origine_charges", "texte", "", "Fiche du fabricant, cahier des charges…"),
        ("Vent de base vb (m/s)", "vb", "nombre", "", "0 : pas de vent."),
        ("Terrain", "terrain", "liste", [(t, t) for t in ec1.TERRAINS], ""),
        ("Coefficient orographique c0", "c0", "nombre", "", ""),
        ("Pressions intérieures cpi", "cpi", "nombres", "", "Séparées par « ; »."),
        ("Façade dominante ouverte", "face_ouverte", "liste", [("Aucune", ""), *((v, k) for k, v in FACES.items())], "Le cpi en est alors déduit (7.2.9(5))."),
        ("Aire de ses ouvertures / autres faces", "rapport_ouvertures", "nombre", "", "Au moins 2."),
        ("Frottement du vent cfr", "frottement", "nombre", "", "0,01 lisse ; 0,02 rugueux ; 0,04 nervuré (tableau 7.10). 0 : ignoré."),
        ("Neige au sol sk (kN/m²)", "sk", "nombre", "", "0 : pas de neige."),
        ("Altitude supérieure à 1000 m", "altitude_haute", "case", "", ""),
        ("Neige retenue sur le toit", "retenue_neige", "case", "", ""),
        ("Origine de vb et sk", "origine_site", "texte", "", "Carte, annexe nationale, étude."),
    ],
    "Fondations": [
        ("Béton des fondations fck (MPa)", "fck", "nombre", "", ""),
        ("Massif, largeur dans le plan du portique (mm)", "massif_x", "nombre", "", "0 : inconnue. L'ancrage des tiges reste alors « non vérifié »."),
        ("Massif, largeur dans l'autre sens (mm)", "massif_y", "nombre", "", "Poteau supposé centré."),
        ("Massif, épaisseur (mm)", "massif_h", "nombre", "", ""),
        ("Tiges à tête, profondeur efficace hef (mm)", "ancrage_hef", "nombre", "", "EN 1992-4."),
        ("Tête, diamètre d'appui / diamètre de tige", "ancrage_tete", "nombre", "", "Donné par le fabricant des tiges."),
        ("Béton fissuré", "beton_fissure", "case", "", "Cas défavorable, à garder sans justification contraire."),
        ("Armature limitant les fissures à 0,3 mm", "armature_fendage", "case", "", "Condition pour écarter le fendage (7.2.1.7)."),
    ],
    "Critères": [
        ("Taux de travail maximal", "taux_max", "nombre", "", "Entre 0,3 et 1."),
        ("Flèche de toiture, L /", "fleche_toiture", "nombre", "", ""),
        ("Flèche de plancher, L /", "fleche_plancher", "nombre", "", ""),
        ("Flèche des lisses et potelets, L /", "fleche_lisses", "nombre", "", ""),
        ("Flèche des poutres de roulement, L /", "fleche_roulement", "nombre", "", ""),
        ("Déplacement en tête, H /", "deplacement_tete", "nombre", "", ""),
        ("Origine de ces limites", "origine_fleches", "texte", "", ""),
        ("Analyse", "ordre", "liste", [("Premier ordre, αcr ≥ 10 imposé", "premier"), ("Second ordre, αcr ≥ 4 imposé", "second")], "Le second ordre est plus long à calculer."),
        ("Reprendre la rigidité calculée des assemblages", "rigidites", "case", "", "Plus long, plus juste : la plupart des encastrements par platine sont semi-rigides."),
        ("Prix de l'acier, par kg", "prix.acier", "nombre", "", "Facultatif, dans votre monnaie."),
        ("Prix du montage, par kg", "prix.montage", "nombre", "", ""),
        ("Prix d'un assemblage", "prix.assemblage", "nombre", "", ""),
    ],
}


class PageConception(Page):
    titre = "Conception"
    soustitre = "Décrivez l'ouvrage : le logiciel génère la charpente, choisit les profilés et les assemblages, puis vérifie. La décision reste la vôtre."
    exige_projet = True
    etape = Signal(str)

    def construire(self):
        self.c = None  # conception en cours, non adoptée
        self.variantes, self.w, self._pid = [], {}, None
        self.actions.addWidget(bouton("Aperçu", self.apercu))
        self.actions.addWidget(bouton("Comparer des variantes", self.comparer))
        self.actions.addWidget(bouton("Concevoir", self.concevoir, "principal"))
        self.formulaire = _Rubriques()
        for nom, champs in CHAMPS.items():
            w = QWidget()
            f = QFormLayout(w)
            f.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
            f.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
            f.setVerticalSpacing(8)
            for texte, attr, genre, opt, aide in champs:
                x = self._champ(genre, opt)
                x.setToolTip(aide)
                self.w[attr] = (genre, x, texte)
                f.addRow(texte, x)
                if aide:
                    f.addRow("", libelle(aide, "note"))
            self.formulaire.addTab(defilant(w), nom)
        self.formulaire.addTab(defilant(self._ouvrages()), "Ouvrages")
        self.formulaire.addTab(defilant(self._familles()), "Profilés")
        gauche, _ = bloc("Programme", self.formulaire)
        gauche.setMinimumWidth(380)

        self.vue = Vue3D()
        self.c_vue = liste([(k, k) for k in VUES])
        self.c_vue.activated.connect(lambda _: self.vue.definir_vue(self.c_vue.currentData()))
        self.l_vue = libelle("", "note")
        a = QWidget()
        al = QVBoxLayout(a)
        al.setContentsMargins(0, 8, 0, 0)
        al.addLayout(ligne(self.c_vue, bouton("Recadrer", self.vue.ajuster), (self.l_vue, 1), etirer_fin=False))
        al.addWidget(self.vue, 1)
        self.t_roles = Tableau(["Élément", "Profilé", "Barres", "Masse (kg)", "Taux", "Barre", "Contrôle dominant"], etirer=6)
        self.t_crit = Tableau(["Critère d'ensemble", "Taux", "Détail"], etirer=2)
        self.t_ass = Tableau(["Assemblage", "Nombre", "Taux", "État"], etirer=0)
        self.t_etapes = Tableau(["Étape", "Masse (kg)", "Bilan", "Profilés"], etirer=3)
        self.t_var = Tableau(["Mesure"], etirer=0)
        self.notes = libelle("", "")
        self.notes.setContentsMargins(0, 10, 12, 10)
        self.notes.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.bilan = libelle(AVERTISSEMENT, "info")
        s = QWidget()
        sl = QVBoxLayout(s)
        sl.setContentsMargins(0, 8, 0, 0)
        for x, k in ((self.t_roles, 5), (self.t_crit, 3), (self.t_ass, 4)):
            sl.addWidget(x, k)
        self.lv = libelle("Aucune variante étudiée.", "info")
        v = QWidget()
        vl = QVBoxLayout(v)
        vl.setContentsMargins(0, 8, 0, 0)
        vl.addWidget(self.lv)
        vl.addWidget(self.t_var, 1)
        self.c_var = liste([])
        vl.addLayout(ligne(libelle("Variante", retour=False), self.c_var, bouton("Voir en détail", self.voir_variante), None, bouton("Exporter en Excel", self.exporter), etirer_fin=False))
        self.onglets = QTabWidget()
        for x, nom in ((a, "Vue 3D"), (s, "Solution"), (v, "Variantes"), (self.t_etapes, "Étapes"), (defilant(self.notes), "Hypothèses et limites")):
            self.onglets.addTab(x, nom)
        droite, dl = bloc("", self.bilan, self.onglets, ligne(None, bouton("Adopter dans la structure", self.adopter, "principal"), etirer_fin=False))
        dl.setStretch(1, 1)
        sep = QSplitter()
        sep.addWidget(gauche)
        sep.addWidget(droite)
        sep.setStretchFactor(1, 1)
        sep.setSizes([400, 900])
        self.corps_l.addWidget(sep, 1)
        self.etape.connect(lambda t: self.f.lib_etat.setText(t[:110]))

    # ------------------------------------------------------------------ saisie

    def _champ(self, genre, opt):
        if genre == "liste":
            return liste(opt)
        if genre.startswith("acier"):
            return liste([])
        if genre == "case":
            return QCheckBox()
        if genre == "entier":
            x = QSpinBox()
            x.setRange(*opt)
            x.wheelEvent = lambda e: e.ignore()
            return x
        return QLineEdit()

    def _ouvrages(self):
        w = QWidget()
        v = QVBoxLayout(w)
        self._l = {"ouvertures": [], "mezzanines": [], "ponts": []}
        self._t = {}
        for cle, titre, cols, ouvrir in (("ouvertures", "Portes et ouvertures", ["Nom", "Façade", "Axe (m)", "Dimensions"], self.ouverture),
                                         ("mezzanines", "Mezzanines", ["Nef", "Portiques", "Niveau (m)", "Exploitation"], self.mezzanine),
                                         ("ponts", "Ponts roulants", ["Nef", "Rail (m)", "Galet max. (kN)", "Transversal (kN)"], self.pont)):
            t = self._t[cle] = Tableau(cols, etirer=0)
            t.setMinimumHeight(120)
            t.doubleClicked.connect(lambda _, o=ouvrir, t=t: o(t.cle()))
            b, _ = bloc(titre, t, ligne(bouton("Ajouter", lambda o=ouvrir: o(None)), bouton("Supprimer", lambda c=cle: self._oter(c))))
            v.addWidget(b)
        v.addStretch(1)
        return w

    def _familles(self):
        w = QWidget()
        f = QFormLayout(w)
        f.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        f.addRow(libelle("Familles admises, séparées par « ; ». Vide : le choix du logiciel. Un profilé imposé n'est jamais changé.", "note"))
        self._fam = {}
        for r, (_, _, fam) in ROLES.items():
            a, b = QLineEdit(), liste([], libre=True)
            a.setPlaceholderText(" ; ".join(fam))
            b.setMinimumWidth(110)
            b.lineEdit().setPlaceholderText("Imposé")
            self._fam[r] = (a, b)
            f.addRow(r, _paire(a, b))
        return w

    def _oter(self, cle):
        i = self._t[cle].cle()
        if i is not None:
            self._l[cle].pop(i)
            self._listes()

    def _listes(self):
        L = self._l
        self._t["ouvertures"].remplir((i, [o.nom or "Ouverture", FACES[o.face], o.axe, f"{nombre_fr(o.largeur)} × {nombre_fr(o.hauteur)} m"]) for i, o in enumerate(L["ouvertures"]))
        self._t["mezzanines"].remplir((i, [m.nef, f"{m.portique_debut} à {m.portique_fin}", m.niveau, f"{nombre_fr(m.exploitation)} kN/m²"]) for i, m in enumerate(L["mezzanines"]))
        self._t["ponts"].remplir((i, [q.nef, q.niveau_rail, q.galet_max, q.transversal]) for i, q in enumerate(L["ponts"]))

    def _editer(self, titre, cle, i, classe, champs, intro=""):
        x = self._l[cle][i] if i is not None else None
        w = {}

        def enregistrer():
            d = {}
            for texte, a, genre, _ in champs:
                v = w[a]
                d[a] = v.currentData() if genre == "liste" else v.text().strip() if genre == "texte" else lire_nombre(v.text(), texte)
                if d[a] is None:
                    raise DonneesInvalides(f"{texte} : valeur attendue.")
                if genre == "entier":
                    d[a] = int(d[a])
            try:
                neuf = classe(**d)
            except ValueError as e:
                raise DonneesInvalides(_lisible(e, {a: t for t, a, _, _ in champs})) from None
            if i is None:
                self._l[cle].append(neuf)
            else:
                self._l[cle][i] = neuf
            self._listes()

        f = Formulaire(self, titre, enregistrer, intro=intro)
        for texte, a, genre, opt in champs:
            v = getattr(x, a) if x else (opt if genre != "liste" else opt[0][1])
            w[a] = f.ajouter(texte, liste(opt, v) if genre == "liste" else QLineEdit(str(v) if genre == "texte" else ecrire_nombre(v)))
        f.exec()

    def ouverture(self, i=None):
        self._editer("Ouverture", "ouvertures", i, Ouverture, [("Nom", "nom", "texte", "Porte"), ("Façade", "face", "liste", [(v, k) for k, v in FACES.items()]),
                     ("Axe depuis l'origine de la façade (m)", "axe", "nombre", None), ("Largeur (m)", "largeur", "nombre", 4.0), ("Hauteur (m)", "hauteur", "nombre", 4.0)],
                     "Elle se place entre deux poteaux principaux. Le vantail est supposé porté par ses jambages.")

    def mezzanine(self, i=None):
        self._editer("Mezzanine", "mezzanines", i, Mezzanine, [("Nef", "nef", "entier", 1), ("Du portique", "portique_debut", "entier", 1), ("Au portique", "portique_fin", "entier", 3), ("Niveau (m)", "niveau", "nombre", 3.0),
                     ("Charge permanente (kN/m²)", "permanente", "nombre", None), ("Exploitation (kN/m²)", "exploitation", "nombre", None),
                     ("Catégorie (EN 1990, A1.1)", "categorie", "liste", [(k, k) for k in PSI if k[:2] in ("A ", "B ", "C ", "D ", "E ")]), ("Origine des charges", "origine", "texte", ""),
                     ("Entraxe maximal des solives (m)", "entraxe_solives", "nombre", 2.5), ("Poteaux intermédiaires par portique", "poteaux", "entier", 1)])

    def pont(self, i=None):
        self._editer("Pont roulant", "ponts", i, PontRoulant, [("Nef", "nef", "entier", 1), ("Niveau du rail (m)", "niveau_rail", "nombre", 5.0), ("Du poteau au rail (m)", "excentrement", "nombre", 0.5),
                     ("Galets par rail", "galets", "entier", 2), ("Empattement (m)", "empattement", "nombre", 3.0), ("Galet le plus chargé (kN)", "galet_max", "nombre", None), ("Galet le moins chargé (kN)", "galet_min", "nombre", None),
                     ("Effort transversal par galet (kN)", "transversal", "nombre", None), ("Effort longitudinal par rail (kN)", "longitudinal", "nombre", 0.0), ("Origine des actions", "origine", "texte", "")],
                     "Reprenez les actions données par le constructeur, coefficients dynamiques compris (EN 1991-3).")

    def programme(self) -> Programme:
        d, prix = {}, {}
        for a, (genre, x, texte) in self.w.items():
            if genre in ("liste", "acier", "acier?"):
                v = x.currentData() or ""
            elif genre == "case":
                v = x.isChecked()
            elif genre == "entier":
                v = x.value()
            elif genre in ("nombres", "entiers"):
                v = [lire_nombre(t, texte) for t in x.text().split(";") if t.strip()]
                if genre == "entiers":
                    v = [int(t) for t in v]
            elif genre == "texte":
                v = x.text().strip()
            else:
                v = lire_nombre(x.text(), texte)
            if a.startswith("prix."):
                if v:
                    prix[a[5:]] = v
            elif v is None:
                raise DonneesInvalides(f"{texte} : valeur attendue.")
            else:
                d[a] = v
        cat = set(self.n.catalogues.familles())
        fam, prof = {}, {}
        cles = {x.designation: x.cle for x in self.n.catalogues.lister("profil")}
        for r, (a, b) in self._fam.items():
            v = [t.strip() for t in a.text().split(";") if t.strip()]
            if set(v) - cat:
                raise DonneesInvalides(f"{r} : famille inconnue, {', '.join(sorted(set(v) - cat))}. Familles du catalogue : {', '.join(sorted(cat))}.")
            if v:
                fam[r] = v
            t = b.currentText().strip()
            if t:
                if t not in cles and t not in cles.values():
                    raise DonneesInvalides(f"{r} : profilé « {t} » absent du catalogue.")
                prof[r] = cles.get(t, t)
        try:
            return Programme(**d, annexe=self.n.structure.charger(self.pid).annexe, prix=prix, familles=fam, profils=prof, **self._l)
        except ValueError as e:
            raise DonneesInvalides(_lisible(e, {a: t for a, (_, _, t) in self.w.items()})) from None

    def remplir(self, p: Programme):
        for a, (genre, x, _) in self.w.items():
            v = p.prix.get(a[5:]) if a.startswith("prix.") else getattr(p, a)
            if genre in ("liste", "acier", "acier?"):
                x.setCurrentIndex(max(0, x.findData(v)))
            elif genre == "case":
                x.setChecked(v)
            elif genre == "entier":
                x.setValue(v)
            elif genre in ("nombres", "entiers"):
                x.setText(" ; ".join(ecrire_nombre(t) for t in v))
            else:
                x.setText(ecrire_nombre(v) if genre == "nombre" else v)
        for r, (a, b) in self._fam.items():
            a.setText(" ; ".join(p.familles.get(r, [])))
            b.setCurrentText(p.profils.get(r, ""))
        self._l = {k: list(getattr(p, k)) for k in ("ouvertures", "mezzanines", "ponts")}
        self._listes()

    def charger(self):
        aciers = [x.cle for x in self.n.catalogues.lister("materiau")]
        for a in ("acier", "acier_secondaire"):
            x = self.w[a][1]
            v = x.currentData()
            x.clear()
            if a == "acier_secondaire":
                x.addItem("Le même", "")
            for k in aciers:
                x.addItem(k, k)
            x.setCurrentIndex(max(0, x.findData(v)))
        if self._pid == self.pid:
            return
        self._pid, self.c, self.variantes = self.pid, None, []
        self._vider()
        m = self.n.structure.charger(self.pid)
        t = self.n.parametre(f"{CLE}.{self.pid}")
        try:
            p = Programme.model_validate_json(t) if t else Programme.model_validate(m.programme | {"profils": {}}) if m.programme else Programme(acier="S235" if "S235" in aciers else (aciers or ["S235"])[0])
        except ValueError:
            p = Programme()
        self.remplir(p)
        self.vue.definir(m, garder=False)
        self.vue.ajuster()
        self.l_vue.setText("Structure actuelle du projet." if m.barres else "Renseignez le programme, puis « Aperçu ».")

    def quitter(self):
        if self._pid:
            try:
                self.n.definir_parametre(f"{CLE}.{self._pid}", self.programme().model_dump_json())
            except DonneesInvalides:
                pass  # saisie en cours : elle reste à l'écran, l'ancienne reste enregistrée

    # ------------------------------------------------------------------ travaux

    def _catalogues(self):
        p = self.n.catalogues.lister("profil")
        return {x.cle: x.caracteristiques for x in p}, {x.cle: x.caracteristiques for x in self.n.catalogues.lister("materiau")}, {x.cle: x.famille for x in p}

    def _vider(self):
        for t in (self.t_roles, self.t_crit, self.t_ass, self.t_etapes, self.t_var):
            t.remplir([])
        self.notes.setText("")
        self.c_var.clear()
        self.lv.setText("Aucune variante étudiée.")
        self.bilan.setObjectName("info")
        self.bilan.setText(AVERTISSEMENT)

    @tenter
    def apercu(self):
        """Géométrie et charges, sans dimensionnement."""
        p = self.programme()
        o = batiment.generer(p)
        m, notes = charges.charger(o)
        self._dessiner(m)
        self.l_vue.setText(f"Aperçu non dimensionné : {len(m.points)} points, {len(m.barres)} barres, {len(m.cas)} cas de charge, portiques tous les {nombre_fr(round(p.entraxe, 3))} m.")
        self.notes.setText("\n\n".join([*o.notes, *notes]))
        self.onglets.setCurrentIndex(0)
        self.quitter()

    @tenter
    def concevoir(self):
        p = self.programme()
        p.controler()
        self.quitter()
        cat = self._catalogues()

        def fini(c):
            self.c = c
            self.montrer(c)

        self.f.lancer("Conception", lambda a: atelier.concevoir(p, *cat, self._suivi(a), imposes=set(p.profils)), fini)

    def _suivi(self, a):
        def dire(i, n, texte):
            self.etape.emit(texte)
            a(i, n)
        return dire

    def _dessiner(self, m):
        """La géométrie seule : les charges, trop nombreuses, se lisent dans l'écran « Structure »."""
        self.vue.definir(m.model_copy(update={"charges_barres": [], "charges_points": []}), garder=False)
        self.vue.ajuster()

    def montrer(self, c):
        cat = {x.cle: x.designation for x in self.n.catalogues.lister("profil")}
        roles = {}
        for b in c.modele.barres:
            roles[b.groupe] = roles.get(b.groupe, 0) + 1
        tx = lambda x: None if x is None or x > 1e6 else round(float(x), 3)  # noqa: E731
        self.t_roles.remplir((r, [r, cat.get(c.programme.profils[r], c.programme.profils[r]), roles[r], round(c.masses[r]), tx(t), b, d]) for r, (t, b, d) in c.taux.items())
        self.t_crit.remplir((x.code, [x.nom, tx(x.taux), x.detail]) for x in c.criteres)
        self.t_ass.remplir((i, [g[0], g[1], tx(g[2]), g[3]]) for i, g in enumerate(c.attaches.groupes if c.attaches else []))
        self.t_etapes.remplir((e.numero, [e.numero, round(e.masse), e.note, " ; ".join(f"{k} {cat.get(v, v)}" for k, v in e.profils.items())]) for e in c.etapes)
        self.notes.setText("\n\n".join(["• " + x for x in c.notes] + (["Barres non satisfaites ou incomplètes :\n" + "\n".join(c.anomalies)] if c.anomalies else [])))
        inc = sum(g[1] for g in c.attaches.groupes if g[3].startswith("Incomplet")) if c.attaches else 0
        par = sum(x.etat == PARTIEL for x in c.attaches.verification.values()) if c.attaches else 0
        manque = c.barres_incompletes
        s = c.programme.largeur * c.programme.longueur
        t = (f"{f'Contrôles calculés satisfaits, {len(manque)} barre(s) INCOMPLÈTE(S)' if manque else 'Barres satisfaites, assemblages INCOMPLETS' if inc else 'Barres satisfaites, assemblages PARTIELS' if par else 'Contrôles programmés satisfaits'} : {nombre_fr(round(c.masse), 6)} kg de profilés, {nombre_fr(round(c.masse / s, 1))} kg/m² au sol." if c.abouti else
             f"SOLUTION NON SATISFAISANTE ({nombre_fr(round(c.masse), 6)} kg). Voir l'onglet « Hypothèses et limites ».")
        t += (f" {', '.join(manque[:8])}{'…' if len(manque) > 8 else ''} : des contrôles restent à faire par ailleurs. {c.verification[manque[0]].manque}." if manque else "") + (f" {inc} assemblage(s) gardent un contrôle à faire par ailleurs." if inc else "") + (f" {par} assemblage(s) calculé(s) en partie par une méthode hors norme, non validée, à justifier par un autre moyen." if par else "") + (f" {sum(map(len, c.attaches.non_definis.values()))} bout(s) de barre sans assemblage." if c.attaches and c.attaches.non_definis else "")
        self.bilan.setText(t + "\n" + AVERTISSEMENT)
        self.bilan.setObjectName("info" if c.abouti and not inc and not par and not manque else "alerte")
        self.bilan.style().unpolish(self.bilan)
        self.bilan.style().polish(self.bilan)
        self._dessiner(c.modele)
        self.l_vue.setText("Solution proposée, non encore adoptée.")
        self.onglets.setCurrentIndex(1)

    @tenter
    def comparer(self):
        p = self.programme()
        p.controler()
        self.quitter()
        proposees = atelier.variantes_proposees(p)
        cases = {}

        def lancer():
            choix = [v for i, v in enumerate(proposees) if i == 0 or cases[i].isChecked()]
            if len(choix) < 2:
                raise DonneesInvalides("Cochez au moins une variante à comparer au projet de base.")
            cat = self._catalogues()

            def fini(vs):
                self.variantes = vs
                self._montrer_variantes()

            self.f.lancer("Variantes", lambda a: atelier.comparer(choix, *cat, self._suivi(a)), fini)

        f = Formulaire(self, "Comparer des variantes", lancer, "Comparer", intro="Chaque variante est conçue et vérifiée entièrement, assemblages compris. Comptez une à quelques minutes pour chacune.")
        for i, v in enumerate(proposees[1:], 1):
            cases[i] = QCheckBox(v.nom)
            cases[i].setChecked(i <= 3)
            f.form.addRow(cases[i])
        f.exec()

    def _montrer_variantes(self):
        vs = self.variantes
        cadre = self.t_var.parentWidget().layout()
        neuf = Tableau(["Mesure", *(v.nom for v in vs)], etirer=0)
        cadre.replaceWidget(self.t_var, neuf)
        self.t_var.hide()
        self.t_var.deleteLater()
        self.t_var = neuf
        neuf.remplir(self._lignes_variantes())
        self.c_var.clear()
        for i, v in enumerate(vs):
            self.c_var.addItem(v.nom, i)
        self.lv.setText("Aucune variante n'est désignée comme la meilleure : la plus légère n'est pas forcément la plus simple, ni la plus sûre. Le choix revient à l'ingénieur.")
        self.onglets.setCurrentIndex(2)

    def _lignes_variantes(self):
        vs = self.variantes
        r = [("etat", ["État", *(v.conception.etat if v.conception and v.conception.abouti else "Non satisfait" if v.conception else "Impossible" for v in vs)])]
        for k, (nom, unite, dec, _) in atelier.MESURES.items():
            if any(v.mesures.get(k) is not None for v in vs):
                r.append((k, [f"{nom} ({unite})" if unite else nom, *(None if (x := v.mesures.get(k)) is None else round(float(x), dec) if x != float("inf") else "∞" for v in vs)]))
        for k in ("avantages", "inconvenients"):
            n = max((len(getattr(v, k)) for v in vs), default=0)
            for i in range(n):
                r.append((f"{k}{i}", [("Avantage" if k == "avantages" else "Inconvénient"), *(getattr(v, k)[i] if i < len(getattr(v, k)) else "" for v in vs)]))
        return r

    @tenter
    def voir_variante(self):
        i = self.c_var.currentData()
        if i is None:
            raise DonneesInvalides("Comparez d'abord des variantes.")
        v = self.variantes[i]
        if v.conception is None:
            raise DonneesInvalides(f"{v.nom} : {v.erreur}")
        self.c = v.conception
        self.montrer(self.c)

    @tenter
    def exporter(self):
        from ...rapports.tableurs import excel

        if not self.variantes:
            raise DonneesInvalides("Comparez d'abord des variantes.")
        f, _ = QFileDialog.getSaveFileName(self, "Exporter les variantes", "variantes.xlsx", "Excel (*.xlsx)")
        if f:
            excel({"Variantes": (["Mesure", *(v.nom for v in self.variantes)], [x for _, x in self._lignes_variantes()]), "Réserves": (["Réserve"], [[AVERTISSEMENT], [self.lv.text()]])}, Path(f))
            information(self, "Variantes exportées.")

    @tenter
    def adopter(self):
        c = self.c
        if c is None:
            raise DonneesInvalides("Lancez d'abord la conception.")
        s, pid = self.n.structure, self.pid
        a = s.charger(pid)
        q = "Remplacer la structure du projet par cette solution ? La structure actuelle reste dans les révisions." if a.barres else "Enregistrer cette solution comme structure du projet ?"
        if not c.abouti:
            q = "Cette solution NE SATISFAIT PAS tous les contrôles. " + q
        if not confirmer(self, q, "Adopter", danger=not c.abouti):
            return

        def travail(av):
            av(0, 4)
            c.modele.conception = atelier.compte_rendu(c, s.catalogues(c.modele)[0])
            s.enregistrer(pid, c.modele, "Structure conçue automatiquement")
            av(1, 4)
            s.analyser(pid)
            av(2, 4)
            s.verifications(pid)
            av(3, 4)
            if c.modele.assemblages:
                s.assemblages(pid)
            av(4, 4)

        def fini(_):
            self.f.page("Structure")._pid = None
            self.l_vue.setText("Solution adoptée, enregistrée et analysée.")
            information(self, "Structure enregistrée, analysée et vérifiée. Barres, charges, combinaisons et assemblages restent modifiables dans les autres écrans ; toute modification demande une nouvelle analyse.")

        self.f.lancer("Enregistrement, analyse et vérification", travail, fini)


class _Rubriques(QWidget):
    """Une rubrique du programme à la fois, choisie dans une liste : tous les noms restent lisibles."""

    def __init__(self):
        super().__init__()
        self.choix, self.pile = liste([]), QStackedWidget()
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.addWidget(self.choix)
        v.addWidget(self.pile, 1)
        self.choix.currentIndexChanged.connect(self.pile.setCurrentIndex)

    def addTab(self, w, nom):  # noqa: N802 — même usage qu'un QTabWidget
        self.pile.addWidget(w)
        self.choix.addItem(nom)

    def setCurrentIndex(self, i):  # noqa: N802
        self.choix.setCurrentIndex(i)


def _paire(a, b):
    w = QWidget()
    h = ligne((a, 1), b, etirer_fin=False)
    w.setLayout(h)
    return w


def _lisible(e, noms) -> str:
    """Messages de pydantic, en français et avec le nom du champ à l'écran."""
    r = []
    for x in getattr(e, "errors", lambda: [{"loc": (), "msg": str(e), "type": ""}])():
        c = x.get("ctx", {})
        nom = noms.get(str(x["loc"][0]), str(x["loc"][0])) if x["loc"] else "Donnée"
        borne = next((f"{t} {nombre_fr(c[k])}" for k, t in (("gt", "doit dépasser"), ("ge", "doit être au moins égal à"), ("le", "ne doit pas dépasser"), ("lt", "doit rester inférieur à")) if k in c), "")
        r.append(f"{nom} : {borne or 'valeur non admise'}.")
    return "\n".join(r)
