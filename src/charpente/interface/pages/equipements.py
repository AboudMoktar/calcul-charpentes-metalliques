"""Écran Équipements : ponts roulants, machines, cuves et tuyauteries, leurs charges, et la bibliothèque de fiches."""

from datetime import date

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QFormLayout, QLineEdit, QPlainTextEdit, QSplitter, QTabWidget, QVBoxLayout, QWidget

from ...domaine.erreurs import DonneesInvalides
from ...structure import equipements as eq
from ...structure.modele import Attache, Equipement
from ..composants import Formulaire, Page, Tableau, bloc, bouton, confirmer, defilant, ecrire_nombre, information, libelle, ligne, lire_nombre, liste, tenter, zone_texte
from ..vue3d import Vue3D


def lire_appuis(texte: str) -> list[Attache]:
    r = []
    for x in filter(str.strip, texte.splitlines()):
        a, _, b = (y.strip() for y in x.partition(" à "))
        r.append(Attache(barre=a, x=lire_nombre(b.removesuffix("m").strip(), f"Appui {a}") or 0.0) if b else Attache(point=a))
    return r


def ecrire_appuis(attaches: list[Attache]) -> str:
    return "\n".join(a.point or f"{a.barre} à {ecrire_nombre(a.x) or '0'} m" for a in attaches)


def deux_files(m, ids: list[str]) -> list[list[str]]:
    """Partage des barres choisies en deux files parallèles, d'après leur position en travers."""
    if len(ids) < 2:
        return [ids, []]
    P = np.array([(np.array(m.point(m.barre(i).i).xyz) + np.array(m.point(m.barre(i).j).xyz)) / 2 for i in ids])
    b = m.barre(ids[0])
    u = np.array(m.point(b.j).xyz) - np.array(m.point(b.i).xyz)
    t = np.array([-u[1], u[0]]) / max(1e-9, float(np.hypot(*u[:2])))
    y = P[:, :2] @ t
    milieu = (y.min() + y.max()) / 2
    return [[i for i, v in zip(ids, y, strict=True) if v <= milieu], [i for i, v in zip(ids, y, strict=True) if v > milieu]]


class PageEquipements(Page):
    titre = "Équipements"
    soustitre = "Ponts roulants, machines, cuves et tuyauteries. Leurs données viennent du constructeur ; le logiciel en tire des cas et des charges du modèle."
    exige_projet = True

    def construire(self):
        self.actions.addWidget(bouton("Générer les charges", self.generer, "principal", "Remplace les cas et les charges de l'équipement choisi par ceux de ses données actuelles"))
        s = QSplitter(Qt.Orientation.Horizontal)
        s.setHandleWidth(12)
        s.setChildrenCollapsible(False)
        gauche = QWidget()
        v = QVBoxLayout(gauche)
        v.setContentsMargins(0, 0, 0, 0)
        self.t = Tableau(["Repère", "Genre", "Nom", "Charges", "Données", "Document"], etirer=5)
        self.t.choisi.connect(self._montrer)
        self.t.active.connect(lambda _: self.modifier())
        self.genre = liste([(n, k) for k, n in eq.GENRES.items()], "pont")
        f, w = bloc("Équipements du projet", libelle("Choisissez d'abord dans la vue les barres ou les points qui portent l'équipement : ils seront proposés.", "note"), self.t,
                    ligne(self.genre, bouton("Ajouter", self.ajouter), bouton("Modifier", self.modifier), bouton("Supprimer", self.supprimer, "danger")),
                    ligne(bouton("Données vérifiées", self.verifier, aide="Inscrit votre nom : vous avez comparé chaque valeur au document du constructeur"), bouton("Ranger en bibliothèque", self.ranger), bouton("Prendre en bibliothèque", self.prendre)))
        w.setStretch(1, 1)
        v.addWidget(f, 2)
        self.onglets = QTabWidget()
        self.cr = QPlainTextEdit()
        self.cr.setReadOnly(True)
        self.te = Tableau(["Cas", "État", "Retenu pour"], etirer=1)
        self.te.choisi.connect(self._cas)
        self.tv = Tableau(["Effort, équipement seul", "Minimum", "Maximum"], etirer=0)
        self.tr = Tableau(["Cas", "Appui", "Fx (kN)", "Fy (kN)", "Fz (kN)"], etirer=1)
        self.tr.choisi.connect(lambda k: self._cas(k[0] if k else None))
        for x, nom in ((self.cr, "Compte rendu"), (self.te, "Positions retenues"), (self.tv, "Enveloppe"), (self.tr, "Efforts sur les appuis")):
            self.onglets.addTab(x, nom)
        v.addWidget(self.onglets, 4)
        s.addWidget(gauche)
        self.vue = Vue3D()
        self.info = libelle("", "info")
        h, w = bloc("", self.vue, self.info)
        w.setStretch(0, 1)
        s.addWidget(h)
        s.setSizes([620, 600])
        self.corps_l.addWidget(s, 1)
        self._pid = None

    # ------------------------------------------------------------------ état

    def charger(self):
        neuf = self._pid != self.pid
        self._pid, self.m = self.pid, self.n.structure.charger(self.pid)
        garde = None if neuf else self.t.cle()
        self.t.remplir((e.id, [e.id, eq.GENRES[e.genre], e.nom, "À générer" if not e.empreinte else "À refaire" if eq.perime(self.m, e) else f"{len(e.rapport.get('cas', ()))} cas", eq.statut(e.verifie), e.origine or "Non renseigné"]) for e in self.m.equipements)
        self.vue.definir(self.m, garder=not neuf)
        ids = [e.id for e in self.m.equipements]
        if ids:
            self.t.selectionner(garde if garde in ids else ids[0])
        self._montrer(self.t.cle())
        if not self.m.barres:
            self.info.setText("Dessinez d'abord la structure.")

    def _equipement(self) -> Equipement:
        e = next((e for e in self.m.equipements if e.id == self.t.cle()), None)
        if e is None:
            raise DonneesInvalides("Choisissez un équipement dans le tableau.")
        return e

    def _biblio(self) -> dict:
        return self.n.parametre(eq.BIBLIOTHEQUE, {})

    def _montrer(self, i):
        e = next((e for e in self.m.equipements if e.id == i), None)
        for t in (self.te, self.tv, self.tr):
            t.remplir([])
        if e is None:
            self.cr.setPlainText("Aucun équipement. Ajoutez-en un, ou prenez une fiche de la bibliothèque.")
            return
        r, L = e.rapport, [f"{eq.GENRES[e.genre]} {e.id} {e.nom}".strip(), f"Document : {e.origine or 'non renseigné'}. {eq.statut(e.verifie)}."]
        if e.fiche:
            L.append(f"Fiche {e.fiche}" + (f" : {x}" if (x := eq.ecart_fiche(self._biblio(), e)) else ", identique."))
        if not e.empreinte:
            L.append("Ses charges ne sont pas générées : l'analyse est bloquée jusque-là.")
        elif eq.perime(self.m, e):
            L.append("Ses données, ses appuis ou ses charges ont changé depuis la génération : l'analyse est bloquée. Le compte rendu ci-dessous est l'ancien.")
        C = eq.champs(e.genre)
        L += ["", "Données", *(f"  {C[k].nom} : {eq.nombre(x, 4) if isinstance(x, (int, float)) and not isinstance(x, bool) else 'oui' if x is True else dict(C[k].choix).get(x, x)} {C[k].unite}".rstrip() for k, x in e.donnees.items() if k in C and x not in (None, "", False))]
        for p in r.get("ponts", ()):
            noms = {"phi1": "φ1", "phi2": "φ2", "phi3": "φ3", "phi4": "φ4", "phi5": "φ5", "xi1": "ξ1", "xi2": "ξ2", "ls": "ls (m)", "h": "h (m)", "K": "K (kN)", "HL": "HL (kN)", "HT1": "HT,1 (kN)", "HT2": "HT,2 (kN)", "HT3": "HT,3 (kN)", "S": "S (kN)"}
            L += ["", f"Actions de {p['id']} (EN 1991-3:2006)", f"  Galets, file du chariot puis l'autre : en charge {' et '.join(eq.nombre(x) for x in p['Qr_max'])} kN ; à vide {' et '.join(eq.nombre(x) for x in p['Qr_min'])} kN",
                  "  " + " ; ".join(f"{n} = {eq.nombre(p[k], 3)}" for k, n in noms.items() if k in p), *(f"  {n} : {p[k]}" for k, n in (("phi2_origine", "φ2"), ("K_origine", "K"), ("S_origine", "S")) if k in p)]
        if r.get("hypotheses"):
            L += ["", "Ce que ces charges supposent", *("  " + h for h in r["hypotheses"])]
        self.cr.setPlainText("\n".join(L))
        self.te.remplir((x["cas"], [x["cas"], x["etat"], " ; ".join(x["pour"])]) for x in r.get("etats", ()))
        self.tv.remplir((k, [n, a, b]) for k, (n, a, b) in enumerate(r.get("enveloppe", ())))
        lieux = [a.point or f"{a.barre} à {eq.nombre(a.x)} m" for a in e.attaches]
        self.tr.remplir(((c, k), [c, lieux[k] if k < len(lieux) else "", *x]) for c, R in r.get("reactions", {}).items() for k, x in enumerate(R))
        self.vue.choisir([a.barre for a in e.attaches if a.barre] + [b for f in e.voies for b in f])
        cas = r.get("cas", ())
        self._cas(cas[0] if cas else None)

    def _cas(self, c):
        self.vue.cas_visible = c or ""
        self.vue.update()
        nom = next((x.nom for x in self.m.cas if x.id == c), "")
        self.info.setText(f"{c} : {nom}" if c else f"{len(self.m.barres)} barres.")

    def _enregistrer(self, m, action, choix=None):
        self.n.structure.enregistrer(self.pid, m, action)
        self.f.page("Structure")._pid = None
        self.charger()
        if choix:
            self.t.selectionner(choix)
            self._montrer(choix)

    # ------------------------------------------------------------------ saisie

    def _former(self, e: Equipement, neuf: bool):
        C, w = eq.champs(e.genre), {}
        barres, points = [b.id for b in self.m.barres if b.id in self.vue.barres_sel], [p.id for p in self.m.points if p.id in self.vue.points_sel]
        pont = e.genre == "pont"

        def ok():
            d = {}
            for k, c in C.items():
                x = w[k]
                v = x.isChecked() if c.genre == "oui" else x.currentData() if c.genre == "choix" else x.text().strip() if c.genre == "texte" else lire_nombre(x.text(), c.nom)
                if v not in (None, "", False):
                    d[k] = v
            m = self.m.model_copy(deep=True)
            i = ident.text().strip()
            if any(y.id == i for y in m.equipements if neuf or y.id != e.id):
                raise DonneesInvalides(f"« {i} » existe déjà.")
            x = e.model_copy(update={"id": i, "nom": nom.text().strip(), "donnees": d, "origine": org.text().strip()}, deep=True)
            x = Equipement.model_validate(x.model_dump())
            if pont:
                x.voies = [[b.strip() for b in y.text().replace(",", ";").split(";") if b.strip()] for y in files]
            else:
                x.attaches = lire_appuis(appuis.toPlainText())
            if eq.empreinte_donnees(x.genre, x.donnees, x.origine) != eq.empreinte_donnees(e.genre, e.donnees, e.origine):
                x.verifie = ""  # la vérification portait sur les valeurs précédentes
            if not neuf and i != e.id:  # ses cas portent son repère : ils sont à refaire
                eq.retirer_charges(m, next(y for y in m.equipements if y.id == e.id))
                x.empreinte, x.rapport = "", {}
            m.equipements = [*m.equipements, x] if neuf else [x if y.id == e.id else y for y in m.equipements]
            manque = eq.defauts(x.genre, x.donnees) + ([] if x.origine else ["document d'origine"])
            self._enregistrer(m, f"Équipement {i} enregistré", i)
            if manque:
                information(self, "Il manque encore, pour générer les charges :\n\n" + "\n".join("• " + y for y in manque), "Équipement enregistré")

        f = Formulaire(self, f"{eq.GENRES[e.genre]} {'' if neuf else e.id}".strip(), ok, largeur=720, intro="Recopiez les valeurs du document du constructeur. Une donnée laissée vide n'est jamais remplacée par une valeur supposée : le compte rendu dit ce qui n'est pas étudié. L'astérisque marque ce qui est toujours demandé.")
        z = QWidget()
        g = QFormLayout(z)
        ident, nom, org = QLineEdit(e.id), QLineEdit(e.nom), QLineEdit(e.origine)
        org.setPlaceholderText("Plan ou fiche du constructeur, référence, indice, date")
        for n, x in (("Repère *", ident), ("Nom", nom), ("Document d'origine *", org)):
            g.addRow(n, x)
        files, appuis = [], None
        if pont:
            sel = deux_files(self.m, barres) if len(barres) >= 2 else e.voies or [[], []]
            for k in (0, 1):
                files.append(QLineEdit(" ; ".join(sel[k])))
                files[k].setPlaceholderText("Barres de la file, séparées par des points-virgules")
                g.addRow(f"Poutres de roulement, file {k + 1} *", files[k])
        else:
            propose = [Attache(point=p) for p in points] + [Attache(barre=b, x=round(self.m.longueur(self.m.barre(b)) / 2, 3)) for b in barres]
            appuis = zone_texte(ecrire_appuis(propose if propose and not e.attaches else e.attaches), 90, "Un par ligne : un point (P12), ou une barre et sa distance (SO3 à 1,5 m)")
            g.addRow("Appuis *", appuis)
        for k, c in C.items():
            v = e.donnees.get(k)
            if c.genre == "oui":
                x = QCheckBox()
                x.setChecked(bool(v))
            elif c.genre == "choix":
                x = liste([(t, y) for y, t in c.choix] if c.choix and c.choix[0][0] == "" else [("À choisir", ""), *((t, y) for y, t in c.choix)], v or "")
            else:
                x = QLineEdit("" if v is None else v if isinstance(v, str) else ecrire_nombre(v))
            x.setToolTip(c.aide)
            w[k] = x
            g.addRow(c.nom + (f" ({c.unite})" if c.unite else "") + (" *" if c.requis else ""), x)
        d = defilant(z)
        d.setMinimumHeight(500)
        f.form.addRow(d)
        f.champs = {**w, "id": ident, "nom": nom, "origine": org, "appuis": appuis, "files": files}
        f.exec()

    def _libre(self, genre: str) -> str:
        pris, n = {e.id for e in self.m.equipements}, 1
        while f"{eq.PREFIXES[genre]}{n}" in pris:
            n += 1
        return f"{eq.PREFIXES[genre]}{n}"

    @tenter
    def ajouter(self):
        if not self.m.barres:
            raise DonneesInvalides("Dessinez d'abord la structure.")
        g = self.genre.currentData()
        self._former(Equipement(id=self._libre(g), genre=g), True)

    @tenter
    def modifier(self):
        self._former(self._equipement(), False)

    @tenter
    def supprimer(self):
        e, m = self._equipement(), self.m.model_copy(deep=True)
        if not confirmer(self, f"Supprimer {e.id}, ses cas et ses charges ? Les combinaisons qui les citent sont retirées ou réduites. Une nouvelle révision est créée ; l'ancienne reste consultable.", "Supprimer", danger=True):
            return
        eq.supprimer(m, e.id)
        self._enregistrer(m, f"Équipement {e.id} supprimé")

    @tenter
    def verifier(self):
        e = self._equipement()
        qui = self.n.utilisateur()
        if not qui:
            raise DonneesInvalides("Indiquez d'abord votre nom dans Paramètres.")
        eq.lire(e)
        if not confirmer(self, f"Vous déclarez avoir comparé chaque donnée de {e.id} à « {e.origine} ». Votre nom et la date sont inscrits. Toute modification ultérieure annule cette déclaration.", "Je l'ai fait"):
            return
        m = self.m.model_copy(deep=True)
        next(x for x in m.equipements if x.id == e.id).verifie = f"{qui} le {date.today():%d/%m/%Y}"
        self._enregistrer(m, f"Données de {e.id} vérifiées par {qui}", e.id)

    # ------------------------------------------------------------------ bibliothèque

    @tenter
    def ranger(self):
        e, b = self._equipement(), self._biblio()

        def ok():
            self.n.definir_parametre(eq.BIBLIOTHEQUE, eq.ranger(b, e, code.text(), self.n.utilisateur(), f"{date.today():%d/%m/%Y}"))
            m = self.m.model_copy(deep=True)
            next(x for x in m.equipements if x.id == e.id).fiche = f"{code.text().strip()}, indice {len(self._biblio()[code.text().strip()])}"
            self._enregistrer(m, f"Équipement {e.id} rangé en bibliothèque", e.id)

        f = Formulaire(self, "Ranger en bibliothèque", ok, intro="La fiche garde les données, le document d'origine et l'état de vérification. Ranger une fiche du même nom crée un nouvel indice ; les précédents restent.")
        code = f.ajouter("Nom de la fiche *", QLineEdit(e.fiche.rpartition(", indice ")[0] or e.nom))
        f.champs = {"code": code}
        f.exec()

    @tenter
    def prendre(self):
        b = self._biblio()
        if not b:
            raise DonneesInvalides("La bibliothèque est vide. Elle l'est à l'installation : le logiciel ne fournit aucune donnée de constructeur. Saisissez un équipement, puis rangez-le.")

        def ok():
            e = eq.depuis_fiche(b, choix.currentData(), self._libre(b[choix.currentData()][-1]["genre"]))
            m = self.m.model_copy(deep=True)
            m.equipements.append(e)
            self._enregistrer(m, f"Équipement {e.id} tiré de la fiche {e.fiche}", e.id)

        f = Formulaire(self, "Prendre en bibliothèque", ok, "Ajouter au projet", intro="L'équipement arrive sans appuis : modifiez-le pour les donner.")
        choix = f.ajouter("Fiche", liste([(f"{k}, indice {len(v)} ({eq.GENRES[v[-1]['genre']]}, {eq.statut(v[-1]['verifie']).lower()})", k) for k, v in sorted(b.items())]))
        f.champs = {"choix": choix}
        f.exec()

    # ------------------------------------------------------------------ génération

    @tenter
    def generer(self):
        e, pid, n = self._equipement(), self.pid, self.n.structure

        def calcul(progres):
            m = n.charger(pid)
            r = eq.generer(m, e.id, *n.catalogues(m), progres=progres)
            n.enregistrer(pid, m, f"Charges de {e.id} générées : {len(r['cas'])} cas")
            return r

        def fini(r):
            self.f.page("Structure")._pid = None
            self.charger()
            self.t.selectionner(e.id)
            self._montrer(e.id)
            suite = "Les combinaisons du projet seront refaites à la prochaine analyse." if self.m.selection else "Générez ensuite les combinaisons : écran Structure, onglet Combinaisons."
            information(self, f"{len(r['cas'])} cas de charge." + (f" {r['retenus']} états gardés sur {r['etudies']} étudiés ; plus grande perte sur un effort extrême : {eq.nombre(100 * r['perte'])} %." if "retenus" in r else "") + "\n\n" + suite, "Charges générées")

        self.f.lancer(f"Charges de {e.id}", calcul, fini)
