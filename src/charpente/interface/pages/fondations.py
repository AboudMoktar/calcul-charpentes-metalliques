"""Écran Fondations : sols, semelles isolées et massifs, dimensions proposées, vérification EN 1997-1 et EN 1992-1-1."""

from html import escape

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QFormLayout, QLineEdit, QSplitter, QTabWidget, QTextBrowser, QWidget

from ...domaine.erreurs import DonneesInvalides
from ...normes.ec7_fondations import APPROCHES
from ...rapports.donnees import nombre_fr
from ...structure.fondations import bilan, reporter_beton, terrain
from ...structure.modele import Fondation, Sol
from ..composants import Formulaire, Page, Tableau, bouton, confirmer, ecrire_nombre, information, libelle, ligne, lire_nombre, liste, recherche, tenter
from .verifications import html_verification

CHAMPS_SOL = [
    ("gamma", "Poids volumique γ (kN/m³)", "Au-dessus de la nappe."), ("gamma_sat", "Poids volumique saturé γsat (kN/m³)", "Nécessaire si la nappe est proche de la base."), ("phi", "Angle de frottement φ'k (°)", ""), ("c", "Cohésion effective c'k (kPa)", "0 si le rapport le demande."),
    ("cu", "Cohésion non drainée cu,k (kPa)", "Sols fins, à court terme."), ("delta", "Frottement béton-sol δk (°)", "EN 1997-1, 6.5.3(10). Nécessaire au glissement."), ("nappe", "Profondeur de la nappe (m)", "Vide : absente, d'après le rapport."),
    ("resistance", "Résistance de calcul du sol σRd (kPa)", "Donnée par le rapport à l'ELU : elle remplace le calcul de portance."), ("E", "Module d'élasticité E (MPa)", "Pour le tassement."), ("nu", "Coefficient de Poisson ν", "Pour le tassement."),
]
ONGLETS = {
    "Dimensions": [("Bx", "Largeur selon X (m)"), ("By", "Largeur selon Y (m)"), ("h", "Épaisseur (m)"), ("D", "Profondeur de la sous-face (m)"), ("hf", "Hauteur du fût (m), 0 : sans fût"), ("ax", "Fût ou platine, selon X (m)"), ("ay", "Fût ou platine, selon Y (m)"),
                   ("dx", "Décalage du poteau selon X (m)"), ("dy", "Décalage du poteau selon Y (m)"), ("tassement", "Tassement admissible (mm)")],
    "Béton et armatures": [("fck", "Béton fck (MPa)"), ("fyk", "Acier fyk (MPa)"), ("enrobage", "Enrobage (mm)"), ("phix", "Nappe inférieure selon X, diamètre (mm)"), ("sx", "Espacement (mm)"), ("phiy", "Nappe inférieure selon Y, diamètre (mm)"), ("sy", "Espacement (mm)"),
                           ("phixs", "Nappe supérieure selon X, diamètre (mm)"), ("sxs", "Espacement (mm)"), ("phiys", "Nappe supérieure selon Y, diamètre (mm)"), ("sys", "Espacement (mm)")],
    "Fût": [("fut_n", "Barres verticales, multiple de 4"), ("fut_phi", "Diamètre (mm)"), ("fut_cadre", "Cadres, diamètre (mm)"), ("fut_esp", "Cadres, espacement (mm)")],
}
ENTIERS = ("phix", "phiy", "phixs", "phiys", "fut_n", "fut_phi", "fut_cadre")


def _dim(f: Fondation) -> str:
    return f"{nombre_fr(f.Bx)} × {nombre_fr(f.By)} × {nombre_fr(f.h)} m"


def _nappe(d, s) -> str:
    return f"HA{d} tous les {s:g} mm".replace(".", ",") if d and s else "aucune"


class _Vue:
    """Présente une fondation comme une barre vérifiée."""

    def __init__(self, f, x):
        self.barre, self.profil, self.classe = f.id, _dim(f), "—"
        self.etat, self.taux, self.motif, self.controles, self.reserves, self.qualification = x.etat, x.taux, x.motif, x.controles, x.reserves, x.qualification


class PageFondations(Page):
    titre = "Fondations"
    soustitre = "Semelles isolées et massifs sous les appuis, d'après les réactions de l'analyse. Sol selon l'EN 1997-1, béton selon l'EN 1992-1-1."
    exige_projet = True

    def construire(self):
        self.actions.addWidget(bouton("Sols", self.sols))
        self.actions.addWidget(bouton("Proposer pour tous les appuis", self.proposer))
        self.actions.addWidget(bouton("Vérifier", self.verifier, "principal"))
        self.t = Tableau(["Nom", "Taux max.", "État", "Appuis", "Dimensions", "Contrôle dominant", "Sol", "Béton (m³)", "Acier (kg)"], multiple=True, etirer=5)
        self.t.choisi.connect(self._montrer)
        self.t.active.connect(lambda _: self.modifier())
        self.approche = liste([(a.nom, k) for k, a in APPROCHES.items()])
        self.approche.setToolTip("L'annexe nationale de l'EN 1997-1 fixe l'approche de calcul.")
        self.approche.activated.connect(lambda _: self._changer_approche())
        self.corps_l.addLayout(ligne(recherche(self.t, "Rechercher une fondation"), self.approche))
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
        self.corps_l.addLayout(ligne(bouton("Ajouter", self.ajouter), bouton("Modifier", self.modifier), bouton("Redimensionner", self.redimensionner), bouton("Supprimer", self.supprimer, "danger")))
        self.v = {}

    def charger(self):
        s = self.n.structure
        self.m = s.charger(self.pid)
        self.v = s.fondations_connues(self.pid) or {}
        self.approche.setCurrentIndex(self.approche.findData(self.m.approche_sol))
        self._remplir()

    def _remplir(self):
        def rang(f):
            x = self.v.get(f.id)
            return f.id, [f.id, None if x is None or x.taux is None or x.taux == float("inf") else round(x.taux, 3), x.etat if x else "À vérifier", ", ".join(f.points), _dim(f),
                          (x.dominant.libelle if x.dominant else x.motif) if x else "", f.sol or "—", round(x.beton, 2) if x else None, round(x.acier, 1) if x else None]
        self.t.remplir(rang(f) for f in self.m.fondations)
        if self.v:
            t = [APPROCHES[self.m.approche_sol].nom + " : à confirmer avec l'annexe nationale.", *bilan(self.v, self.m)]
        elif not self.m.sols:
            t = ["Saisissez d'abord le sol, d'après le rapport géotechnique. Le logiciel n'en suppose aucune valeur."]
        else:
            t = ["Aucune fondation définie." if not self.m.fondations else "Lancez la vérification."]
        self.resume.setText("\n".join(t))
        self._montrer(self.t.cle())

    def _montrer(self, cle):
        f = next((x for x in self.m.fondations if x.id == cle), None)
        if f is None:
            self.detail.setHtml("<p style='color:#4C6070'>Choisissez une fondation pour lire son détail.</p>")
            return
        d = [("Appuis", ", ".join(f.points)), ("Semelle", _dim(f)), ("Sous-face", f"{nombre_fr(f.D)} m sous le terrain"), ("Fût" if f.hf else "Platine", f"{nombre_fr(f.ax)} × {nombre_fr(f.ay)} m" + (f", hauteur {nombre_fr(f.hf)} m" if f.hf else "")),
             ("Béton, acier", f"fck {nombre_fr(f.fck)} MPa, fyk {nombre_fr(f.fyk)} MPa"), ("Nappe inférieure", f"X : {_nappe(f.phix, f.sx)} ; Y : {_nappe(f.phiy, f.sy)}" + (", avec crochets" if f.crochets else "")), ("Nappe supérieure", f"X : {_nappe(f.phixs, f.sxs)} ; Y : {_nappe(f.phiys, f.sys)}")]
        if f.hf:
            d.append(("Armatures du fût", f"{f.fut_n} HA{f.fut_phi}, cadres HA{f.fut_cadre} tous les {f.fut_esp:g} mm" if f.fut_n else "non définies"))
        h = "<table cellspacing='0' cellpadding='2'>" + "".join(f"<tr><td style='color:#4C6070'>{escape(a)}</td><td>{escape(b)}</td></tr>" for a, b in d) + "</table>"
        x = self.v.get(cle)
        self.detail.setHtml((html_verification(_Vue(f, x)) if x else f"<h3 style='margin:0'>{escape(f.id)}</h3><p>À vérifier.</p>") + "<h4>Description</h4>" + h)

    def _enregistrer(self, action):
        self.n.structure.enregistrer(self.pid, self.m, action)
        p = self.f.page("Structure")
        if p._pid == self.pid:
            p._pid = None
        self.charger()

    @tenter
    def _changer_approche(self):
        self.m.approche_sol = self.approche.currentData()
        self._enregistrer("Approche de calcul des fondations modifiée")

    # ------------------------------------------------------------------ sols

    @tenter
    def sols(self):
        """Un sol à la fois : choisi dans la liste, ou nouveau."""
        choix = liste([("Nouveau sol", ""), *((f"{x.id} {x.description}".strip(), x.id) for x in self.m.sols)], self.m.sols[0].id if self.m.sols else "")

        def ok():
            x = Sol(id=nom.text().strip(), description=desc.text().strip(), origine=orig.text().strip(), **{k: lire_nombre(e.text(), t) for (k, t, _), e in zip(CHAMPS_SOL, w, strict=True)})
            if not x.origine:
                raise DonneesInvalides("Indiquez l'origine des valeurs : référence et date du rapport géotechnique.")
            terrain(x)
            anc = choix.currentData()
            if any(y.id == x.id and y.id != anc for y in self.m.sols):
                raise DonneesInvalides(f"« {x.id} » existe déjà.")
            self.m.sols = [x if y.id == anc else y for y in self.m.sols] + ([] if anc else [x])
            for f_ in self.m.fondations:
                if anc and f_.sol == anc:
                    f_.sol = x.id
            self._enregistrer("Sol enregistré")

        f = Formulaire(self, "Caractéristiques du sol", ok, largeur=600, intro="Valeurs caractéristiques, tirées du rapport géotechnique. Laissez vide ce que vous ne connaissez pas : les contrôles concernés seront « non vérifiés ».")
        f.ajouter("Sol", choix)
        nom, desc, orig = f.ajouter("Nom *", QLineEdit()), f.ajouter("Description", QLineEdit()), f.ajouter("Origine des valeurs *", QLineEdit())
        w = []
        for _, t, aide in CHAMPS_SOL:
            e = f.ajouter(t, QLineEdit())
            e.setPlaceholderText(aide)
            w.append(e)

        def montrer():
            x = next((y for y in self.m.sols if y.id == choix.currentData()), None)
            nom.setText(x.id if x else self.m.libre("S", "sols"))
            desc.setText(x.description if x else "")
            orig.setText(x.origine if x else "")
            for (k, _, _), e in zip(CHAMPS_SOL, w, strict=True):
                e.setText(ecrire_nombre(getattr(x, k)) if x else "")

        choix.currentIndexChanged.connect(lambda _: montrer())
        montrer()
        f.exec()

    # ------------------------------------------------------------------ fondations

    def _exiger_sol(self):
        if not self.m.sols:
            raise DonneesInvalides("Saisissez d'abord le sol, d'après le rapport géotechnique (bouton « Sols »).")

    @tenter
    def proposer(self):
        self._exiger_sol()
        if not self.m.appuis:
            raise DonneesInvalides("Le modèle n'a aucun appui.")
        p = self.m.programme or {}

        def ok():
            v = {k: lire_nombre(e.text(), k) for k, e in w.items()}
            if None in (v["D"], v["hf"], v["fck"], v["enrobage"]):
                raise DonneesInvalides("Profondeur, hauteur du fût, béton et enrobage sont attendus.")
            base = Fondation(id="F0", points=["-"], sol=sol.currentData(), Bx=0.5, By=0.5, h=0.3, ax=0.3, ay=0.3, **v)
            if self.m.fondations and not confirmer(self, f"Remplacer les {len(self.m.fondations)} type(s) de fondation actuels ?", "Remplacer"):
                return
            self._dimensionner(base, None)

        f = Formulaire(self, "Proposer les fondations", ok, "Dimensionner", intro="Un type de semelle par famille de poteaux, la plus petite que ce sol et ces réactions admettent. À faire vérifier par un ingénieur.")
        sol = f.ajouter("Sol", liste([(x.id, x.id) for x in self.m.sols]))
        w = {k: f.ajouter(t, QLineEdit(ecrire_nombre(v))) for k, t, v in (("D", "Profondeur de la sous-face (m)", None), ("hf", "Hauteur du fût (m), 0 : sans fût", 0.0), ("fck", "Béton fck (MPa)", p.get("fck") or 25.0), ("enrobage", "Enrobage (mm)", 50.0), ("tassement", "Tassement admissible (mm)", None))}
        w["D"].setPlaceholderText("Au moins la profondeur hors gel et celle du bon sol")
        f.exec()

    def _dimensionner(self, base, ids):
        n, pid = self.n, self.pid

        def fini(refus):
            p = self.f.page("Structure")
            if p._pid == pid:
                p._pid = None
            self.charger()
            if refus:
                information(self, "Non dimensionnées :\n• " + "\n• ".join(refus))

        self.f.lancer("Dimensionnement des fondations", lambda _: (n.structure.dimensionner_fondations(pid, base, ids), n.structure.fondations(pid))[0], fini)

    @tenter
    def redimensionner(self):
        ids = self.t.cles()
        if not ids:
            raise DonneesInvalides("Choisissez les fondations à redimensionner.")
        self._dimensionner(None, ids)

    @tenter
    def verifier(self):
        if not self.m.fondations:
            raise DonneesInvalides("Ajoutez d'abord une fondation.")
        n, pid = self.n, self.pid

        def travail(_):
            if n.structure.etat(pid) == "périmée":  # les combinaisons déterminantes suivent les appuis à justifier
                n.structure.analyser(pid)
            return n.structure.fondations(pid)

        self.f.lancer("Vérification des fondations", travail, lambda v: (self.charger(), setattr(self, "v", v), self._remplir()))

    def _formulaire(self, a: Fondation | None):
        self._exiger_sol()
        pris = {p for f in self.m.fondations if f is not a for p in f.points}
        libres = [x.point for x in self.m.appuis if x.point not in pris]
        if not libres:
            raise DonneesInvalides("Tous les appuis ont déjà une fondation.")

        def ok():
            pts = [p.strip() for p in points.text().split(",") if p.strip()]
            faux = [p for p in pts if p not in libres]
            if faux or not pts:
                raise DonneesInvalides(f"Appuis inconnus ou déjà fondés : {', '.join(faux)}." if faux else "Indiquez au moins un appui.")
            v = {}
            for c in ONGLETS.values():
                for k, t in c:
                    x = lire_nombre(w[k].text(), t)
                    if x is None and k in ("Bx", "By", "h", "D", "ax", "ay", "fck", "fyk", "enrobage"):
                        raise DonneesInvalides(f"{t} : valeur attendue.")
                    if x is not None or k == "tassement":
                        v[k] = int(x) if k in ENTIERS else x
            try:
                x = Fondation(id=nom.text().strip(), points=pts, sol=sol.currentData(), crochets=crochets.isChecked(), **v)
            except ValueError as e:
                raise DonneesInvalides("Valeur hors limites : " + ", ".join(str(z["loc"][-1]) for z in e.errors()) + ".") from None
            if any(y.id == x.id and y is not a for y in self.m.fondations):
                raise DonneesInvalides(f"« {x.id} » existe déjà.")
            self.m.fondations = [x if y is a else y for y in self.m.fondations] + ([] if a else [x])
            reporter_beton(self.m)  # l'ancrage des tiges suit le béton de la fondation
            self._enregistrer("Fondation modifiée" if a else "Fondation ajoutée")

        f = Formulaire(self, f"Fondation {a.id}" if a else "Nouvelle fondation", ok, largeur=620)
        nom = f.ajouter("Nom *", QLineEdit(a.id if a else self.m.libre("F", "fondations")))
        points = f.ajouter("Appuis portés", QLineEdit(", ".join(a.points if a else libres[:1])))
        sol = f.ajouter("Sol", liste([(x.id, x.id) for x in self.m.sols], a.sol if a else ""))
        tabs, w = QTabWidget(), {}
        for titre, champs in ONGLETS.items():
            q = QWidget()
            g = QFormLayout(q)
            g.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
            for k, t in champs:
                w[k] = QLineEdit(ecrire_nombre(getattr(a, k)) if a else {"fck": "25", "fyk": "500", "enrobage": "50", "hf": "0"}.get(k, ""))
                g.addRow(t, w[k])
            if titre.startswith("Béton"):
                crochets = QCheckBox()
                crochets.setChecked(bool(a and a.crochets))
                g.addRow("Crochets aux bouts des barres inférieures", crochets)
            tabs.addTab(q, titre)
        f.form.addRow(tabs)
        f.exec()

    @tenter
    def ajouter(self):
        self._formulaire(None)

    @tenter
    def modifier(self):
        a = next((x for x in self.m.fondations if x.id == self.t.cle()), None)
        if a:
            self._formulaire(a)

    @tenter
    def supprimer(self):
        ids = self.t.cles()
        if ids and confirmer(self, f"Supprimer {len(ids)} type(s) de fondation ?", "Supprimer", danger=True):
            self.m.fondations = [f for f in self.m.fondations if f.id not in ids]
            self._enregistrer("Fondation supprimée")
