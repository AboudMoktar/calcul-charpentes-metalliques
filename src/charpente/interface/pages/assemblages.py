"""Écran Assemblages : définition, dimensions proposées, vérification EN 1993-1-8."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLineEdit, QSplitter, QTextBrowser

from ...domaine.erreurs import DonneesInvalides
from ...normes.ec3_assemblages import BOULONS, CLASSES, NORME
from ...structure.assemblages import COTES, bilan, normaliser, proposer
from ...structure.modele import TYPES_ASSEMBLAGE, Assemblage
from ...structure.verification import section_du_catalogue
from ..composants import Formulaire, Page, Tableau, bouton, confirmer, ecrire_nombre, information, libelle, ligne, lire_nombre, liste, recherche, tenter
from .verifications import html_verification


class _Vue:
    """Présente une vérification d'assemblage comme celle d'une barre."""

    def __init__(self, x):
        self.barre, self.profil, self.classe = x.id, x.type, "—"
        self.etat, self.taux, self.motif, self.controles, self.reserves = x.etat, x.taux, x.motif, x.controles, x.reserves
        self.qualification = x.qualification


class PageAssemblages(Page):
    titre = "Assemblages"
    soustitre = f"Boulons, soudures, platines et goussets selon l'{NORME}, efforts repris de l'analyse au bout de chaque barre."
    exige_projet = True

    def construire(self):
        self.actions.addWidget(bouton("Ajouter", self.ajouter))
        self.actions.addWidget(bouton("Reprendre les rigidités", self.rigidites, aide="Calcule la rigidité en rotation de chaque assemblage et la reprend dans l'analyse (EN 1993-1-8, 6.3 et 5.1)"))
        self.actions.addWidget(bouton("Vérifier", self.verifier, "principal"))
        self.t = Tableau(["Nom", "Taux max.", "État", "Barre", "Type", "Contrôle dominant", "Bout", "Support", "Boulons"], multiple=True, etirer=5)
        self.t.choisi.connect(self._montrer)
        self.t.active.connect(lambda _: self.modifier())
        self.corps_l.addLayout(ligne(recherche(self.t, "Rechercher un assemblage")))
        s = QSplitter(Qt.Orientation.Horizontal)
        s.setHandleWidth(12)
        s.setChildrenCollapsible(False)
        s.addWidget(self.t)
        self.detail = QTextBrowser()
        self.detail.setOpenLinks(False)
        s.addWidget(self.detail)
        s.setSizes([700, 420])
        self.corps_l.addWidget(s, 1)
        self.resume = libelle("", "info")
        self.corps_l.addWidget(self.resume)
        self.corps_l.addLayout(ligne(bouton("Modifier", self.modifier), bouton("Appliquer à d'autres barres", self.copier), bouton("Supprimer", self.supprimer, "danger")))
        self.v = {}

    def charger(self):
        s = self.n.structure
        self.m = s.charger(self.pid)
        self.v = s.assemblages_connus(self.pid) or {}
        self._remplir()

    def _remplir(self):
        def ligne_(a):
            x = self.v.get(a.id)
            taux = None if x is None or x.taux is None or x.taux == float("inf") else round(x.taux, 3)
            return a.id, [a.id, taux, x.etat if x else "À vérifier", a.barre, TYPES_ASSEMBLAGE[a.type], (x.dominant.libelle if x.dominant else x.motif) if x else "",
                          {"i": "Origine", "j": "Extrémité"}[a.bout], a.support or "—", f"M{a.diametre} {a.classe}"]
        self.t.remplir(ligne_(a) for a in self.m.assemblages)
        self.resume.setText("\n".join([self.m.annexe.avertissement(), *bilan(self.v, self.m)]) if self.v else "Aucun assemblage défini." if not self.m.assemblages else "Lancez la vérification.")
        self._montrer(self.t.cle())

    def _montrer(self, cle):
        x = self.v.get(cle)
        self.detail.setHtml(html_verification(_Vue(x)) if x else "<p style='color:#4C6070'>Choisissez un assemblage vérifié pour lire ses contrôles.</p>")

    @tenter
    def verifier(self):
        if not self.m.assemblages:
            raise DonneesInvalides("Ajoutez d'abord un assemblage.")
        n, pid = self.n, self.pid
        n.structure.verifier_pret(pid)
        self.f.lancer("Vérification des assemblages", lambda _: n.structure.assemblages(pid), lambda v: (setattr(self, "v", v), self._remplir()))

    @tenter
    def rigidites(self):
        n, pid = self.n, self.pid
        n.structure.verifier_pret(pid)

        def fini(x):
            v = x["rigidites"].values()
            mous = [f"{z.assemblage} : {z.classe}, {z.kN_m:,.0f} kN.m/rad".replace(",", " ") for z in v if z.classe != "rigide"]
            p = self.f.page("Structure")
            if p._pid == pid:
                p._pid = None
            self.charger()
            information(self, f"{len(v)} assemblage(s) étudié(s). " + (f"{len(mous)} semi-rigide(s), repris dans l'analyse :\n• " + "\n• ".join(mous[:20]) if mous else "Tous sont rigides : l'analyse ne change pas.")
                        + ("\n\nNon calculables :\n• " + "\n• ".join(f"{i} : {t}" for i, t in list(x["refus"].items())[:10]) if x["refus"] else "") + "\n\nRelancez les vérifications des barres et des assemblages.")

        self.f.lancer("Rigidité des assemblages", lambda _: n.structure.reprendre_rigidites(pid), fini)

    def _enregistrer(self, action):
        self.n.structure.enregistrer(self.pid, self.m, action)
        p = self.f.page("Structure")
        if p._pid == self.pid:
            p._pid = None
        self.charger()

    def _section(self, barre):
        b = self.m.barre(barre)
        x = self.n.structure.catalogues(self.m)[0].get(b.profil)
        if x is None:
            raise DonneesInvalides(f"{barre} : choisissez d'abord son profilé.")
        return section_du_catalogue(b.profil, x)

    def _formulaire(self, a: Assemblage | None):
        if not self.m.barres:
            raise DonneesInvalides("Le modèle ne contient aucune barre.")
        ids = [b.id for b in self.m.barres]

        def ok():
            t = typ.currentData()
            x = Assemblage(id=nom.text().strip(), type=t, barre=barre.currentData(), bout=bout.currentData(), support=sup.currentData(), face=face.currentData(), diametre=d.currentData(),
                           classe=cl.currentData(), acier=acier.currentData(), cotes={k: v for k, e in w.items() if k in COTES[t] and (v := lire_nombre(e.text(), COTES[t][k][0])) is not None})
            normaliser(x)
            if x.support == x.barre:
                raise DonneesInvalides("Le support doit être une autre barre.")
            if any(y.id == x.id and y is not a for y in self.m.assemblages):
                raise DonneesInvalides(f"« {x.id} » existe déjà.")
            if any((y.barre, y.bout) == (x.barre, x.bout) and y is not a for y in self.m.assemblages):
                raise DonneesInvalides(f"Ce bout de {x.barre} porte déjà un assemblage.")
            self.m.assemblages = [x if y is a else y for y in self.m.assemblages] + ([] if a else [x])
            self._enregistrer("Assemblage modifié" if a else "Assemblage ajouté")

        f = Formulaire(self, f"Assemblage {a.id}" if a else "Nouvel assemblage", ok, largeur=640, intro="Les dimensions proposées sont un point de départ : seule la vérification dit si elles conviennent.")
        nom = f.ajouter("Nom *", QLineEdit(a.id if a else self.m.libre("A", "assemblages")))
        typ = f.ajouter("Type", liste([(v, k) for k, v in TYPES_ASSEMBLAGE.items()], a.type if a else "platine_articulee"))
        barre = f.ajouter("Barre", liste(ids, a.barre if a else ids[0]))
        bout = f.ajouter("Bout de la barre", liste([("Origine", "i"), ("Extrémité", "j")], a.bout if a else "i"))
        sup = f.ajouter("Support", liste([("Aucun", ""), *((i, i) for i in ids)], a.support if a else ""))
        face = f.ajouter("Face du support", liste([("Semelle", "aile"), ("Âme", "ame")], a.face if a else "aile"))
        d = f.ajouter("Diamètre des boulons", liste([(f"M{x}", x) for x in BOULONS], a.diametre if a else 20))
        cl = f.ajouter("Classe", liste(list(CLASSES), a.classe if a else "8.8"))
        acier = f.ajouter("Acier des platines", liste([("Celui de la barre", ""), *((x.designation, x.cle) for x in self.n.catalogues.lister("materiau"))], a.acier if a else ""))

        def proposition():
            try:
                c = proposer(typ.currentData(), self._section(barre.currentData()), self._section(sup.currentData()) if sup.currentData() else None, d.currentData())
                for k, v in c.items():
                    w[k].setText(ecrire_nombre(v))
                f.message.setVisible(False)
            except Exception as e:  # noqa: BLE001
                f.message.setText(str(e))
                f.message.setVisible(True)

        def support_probable():
            """Une autre barre qui passe par le même point, poteau de préférence."""
            b = self.m.barre(barre.currentData())
            p = b.i if bout.currentData() == "i" else b.j
            voisins = sorted((x for x in self.m.barres if x.id != b.id and p in (x.i, x.j)), key=lambda x: x.nature != "Poteau")
            sup.setCurrentIndex(max(0, sup.findData(voisins[0].id if voisins else "")))

        f.ajouter("", bouton("Proposer des dimensions", proposition))
        w = {}
        for k in dict.fromkeys(k for t in COTES.values() for k in t):
            w[k] = f.ajouter(k, QLineEdit(ecrire_nombre(a.cotes.get(k)) if a else ""))

        def maj():
            t = typ.currentData()
            for k, e in w.items():
                f.form.setRowVisible(e, k in COTES[t])
                if k in COTES[t]:
                    f.form.labelForField(e).setText(COTES[t][k][0] + (f" ({COTES[t][k][1]})" if COTES[t][k][1] else ""))
            f.form.setRowVisible(face, t in ("platine_articulee", "plat_ame", "soude"))
            f.form.setRowVisible(d, t != "soude")
            f.form.setRowVisible(cl, t != "soude")
            f.form.setRowVisible(acier, t != "soude")
            f.form.labelForField(sup).setText("Barre d'en face" if t in ("eclisse", "continuite") else "Support")
            f.form.setRowVisible(sup, t != "pied")

        def nouveau():
            maj()
            if not a:
                support_probable()
                proposition()

        typ.currentIndexChanged.connect(lambda _: nouveau())
        for c in (barre, bout):
            c.currentIndexChanged.connect(lambda _: nouveau())
        nouveau()
        f.exec()

    @tenter
    def ajouter(self):
        self._formulaire(None)

    @tenter
    def modifier(self):
        a = next((x for x in self.m.assemblages if x.id == self.t.cle()), None)
        if a:
            self._formulaire(a)

    @tenter
    def copier(self):
        """Même assemblage sur toutes les barres de même profilé et de même nature qui n'en ont pas à ce bout."""
        a = next((x for x in self.m.assemblages if x.id == self.t.cle()), None)
        if a is None:
            raise DonneesInvalides("Choisissez l'assemblage à reproduire.")
        b = self.m.barre(a.barre)
        pris = {(x.barre, x.bout) for x in self.m.assemblages}
        cibles = []
        for x in self.m.barres:
            if (x.profil, x.materiau, x.nature) != (b.profil, b.materiau, b.nature):
                continue
            for bt in (["i", "j"] if a.type != "pied" else [a.bout]):
                if (x.id, bt) in pris:
                    continue
                p = x.i if bt == "i" else x.j
                s = next((y for y in self.m.barres if y.id != x.id and p in (y.i, y.j) and a.support and y.profil == self.m.barre(a.support).profil), None)
                if a.type == "pied" and not any(ap.point == p for ap in self.m.appuis):
                    continue
                if a.support and s is None:
                    continue
                cibles.append((x.id, bt, s.id if s else ""))
        if not cibles:
            raise DonneesInvalides("Aucun autre bout de barre semblable, avec le même type de support.")
        if confirmer(self, f"Reproduire {a.id} sur {len(cibles)} bout(s) de barres semblables ?", "Reproduire"):
            for i, bt, s in cibles:
                self.m.assemblages = [*self.m.assemblages, a.model_copy(update={"id": self.m.libre("A", "assemblages"), "barre": i, "bout": bt, "support": s}, deep=True)]
            self._enregistrer(f"{len(cibles)} assemblage(s) reproduit(s)")

    @tenter
    def supprimer(self):
        ids = self.t.cles()
        if ids and confirmer(self, f"Supprimer {len(ids)} assemblage(s) ?", "Supprimer", danger=True):
            self.m.assemblages = [a for a in self.m.assemblages if a.id not in ids]
            self._enregistrer("Assemblage supprimé")
