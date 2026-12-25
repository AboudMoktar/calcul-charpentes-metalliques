"""Assistant d'intégration d'un classeur Excel : tout se passe sur ce poste, l'original n'est jamais modifié."""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout, QLineEdit, QStackedWidget, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)
from pydantic import ValidationError

from ..domaine.erreurs import DonneesInvalides, ErreurCharpente
from ..donnees.catalogues import CARACTERISTIQUES_MATERIAU, CARACTERISTIQUES_PROFIL
from ..moteurs import classeur as cl
from ..moteurs import paquet as pq
from ..moteurs import tableur
from ..moteurs.concordance import cas_depuis_contenu
from ..moteurs.contrat import Metadonnees, SpecEntree, SpecSortie
from ..rapports.donnees import nombre_fr
from ..structure.resultats import GRANDEURS_ANALYSE
from .composants import (Tache, bloc, bouton, confirmer, defilant, ecrire_nombre, erreur, libelle, ligne, lire_nombre, liste, liste_unites,
                         zone_texte)

ROLES = [("Paramètre", "parametre"), ("Géométrie", "geometrie"), ("Profilé", "profil"), ("Matériau", "materiau"),
         ("Hypothèse", "hypothese"), ("Charge ou sollicitation", "charge")]
NATURES = [("Résultat", "resultat"), ("Valeur intermédiaire", "intermediaire"), ("Taux de travail", "taux_travail"),
           ("Vérification (texte ou vrai/faux)", "verification")]


def code_depuis(libelle_: str, pris: set[str]) -> str:
    t = unicodedata.normalize("NFKD", libelle_).encode("ascii", "ignore").decode()
    t = re.sub(r"\[.*?\]|\(.*?\)", " ", t)
    t = "_".join(re.findall(r"[A-Za-z0-9]+", t)[:4])[:32] or "v"
    t = t if not t[0].isdigit() else "v_" + t
    base, n = t, 2
    while t in pris:
        t, n = f"{base}_{n}", n + 1
    pris.add(t)
    return t


def clair(e: ValidationError) -> str:
    msgs = []
    for x in e.errors():
        m = x["msg"].removeprefix("Value error, ")
        if x["type"] == "string_pattern_mismatch":
            m = "le code ne contient que des lettres sans accent, chiffres et « _ », et ne commence pas par un chiffre"
        elif x["type"] == "string_too_short":
            m = "le libellé est obligatoire"
        msgs.append(m)
    return " ; ".join(msgs)


def _en_haut(w: QWidget) -> QWidget:
    z = QWidget()
    v = QVBoxLayout(z)
    v.setContentsMargins(0, 6, 0, 0)
    v.addWidget(w)
    v.addStretch(1)
    return z


class Editeur(QWidget):
    """Liste de cellules à cocher à gauche, réglages de la cellule choisie à droite."""

    def __init__(self, sorties: bool, moteurs: tuple[str, ...] = ()):
        super().__init__()
        self.moteurs = moteurs
        self.sorties, self.fiches, self.courant, self._bloque = sorties, [], None, False
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(12)
        g = QVBoxLayout()
        self.cherche = QLineEdit()
        self.cherche.setPlaceholderText("Rechercher un libellé ou une cellule")
        self.cherche.textChanged.connect(self._filtrer)
        self.seulement = QCheckBox("Retenues seulement")
        self.seulement.toggled.connect(self._filtrer)
        g.addLayout(ligne((self.cherche, 1), self.seulement, etirer_fin=False))
        self.t = QTableWidget(0, 5)
        self.t.setHorizontalHeaderLabels(["", "Libellé", "Cellule", "Valeur Excel", "Unité"])
        self.t.verticalHeader().setVisible(False)
        self.t.horizontalHeader().setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.t.setShowGrid(False)
        self.t.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.t.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.t.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        for c, l in enumerate((32, 260, 120, 108, 66)):
            self.t.setColumnWidth(c, l)
        self.t.horizontalHeader().setSectionResizeMode(1, self.t.horizontalHeader().ResizeMode.Stretch)
        self.t.currentCellChanged.connect(lambda r, *_: self._choisir(r))
        self.t.itemChanged.connect(self._coche)
        g.addWidget(self.t, 1)
        self.compte = libelle("", "note")
        g.addWidget(self.compte)
        h.addLayout(g, 1)
        z = QWidget()
        self.f = QFormLayout(z)
        self.f.setContentsMargins(0, 0, 6, 0)
        self.f.setVerticalSpacing(8)
        self.w = {}
        self._champs()
        b, _ = bloc("Réglages de la cellule", defilant(z))
        b.setFixedWidth(400)
        h.addWidget(b)
        self.panneau = z
        z.setEnabled(False)

    def _champ(self, cle, nom, w):
        self.w[cle] = w
        self.f.addRow(nom, w)
        sig = getattr(w, "currentTextChanged", None) or getattr(w, "toggled", None) or w.textChanged
        sig.connect(lambda *_: self._noter())

    def _champs(self):
        c = self._champ
        c("libelle", "Libellé *", QLineEdit())
        c("code", "Code *", QLineEdit())
        c("unite", "Unité", liste_unites())
        if self.sorties:
            c("nature", "Nature", liste(NATURES))
            c("seuil", "Seuil admis", QLineEdit())
            c("ok", "Satisfait si", QLineEdit())
            c("nok", "Non satisfait si", QLineEdit())
            c("portee", "Portée", liste([("Structurelle", "structurelle"), ("Réglementaire", "reglementaire")]))
            c("reference", "Article de norme", QLineEdit())
            self.w["ok"].setPlaceholderText("Exemple : OK ; VRAI")
            self.w["nok"].setPlaceholderText("Exemple : KO ; FAUX")
            self.w["seuil"].setPlaceholderText("Exemple : 1 ou 100")
        else:
            c("type", "Type", liste([("Nombre", "nombre"), ("Texte", "texte"), ("Oui / Non", "booleen")]))
            c("role", "Rôle", liste(ROLES))
            sources = ["", "element.longueur", "element.nature", "element.fonction", "element.appuis", "profil.designation"]
            sources += [f"profil.{k}" for k in CARACTERISTIQUES_PROFIL] + ["materiau.designation"] + [f"materiau.{k}" for k in CARACTERISTIQUES_MATERIAU]
            sources += ["hypothese.", "charge."] + [f"analyse.{k}" for k in GRANDEURS_ANALYSE] + [f"moteur.{i}.sortie." for i in self.moteurs]
            c("source", "Liaison", liste(sources, "", libre=True))
            self.w["source"].setToolTip("Où le logiciel trouve la valeur. Vide : elle est saisie sur l'élément.\n"
                                        "hypothese.CODE : hypothèse du projet. moteur.M0003.sortie.CODE : résultat d'un autre moteur.\n"
                                        "analyse.… : effort ou flèche enveloppe de l'analyse de structure.")
            c("obligatoire", "", QCheckBox("Donnée obligatoire"))
            c("minimum", "Minimum admis", QLineEdit())
            c("maximum", "Maximum admis", QLineEdit())
            c("choix", "Choix admis", QLineEdit())
            self.w["choix"].setPlaceholderText("Séparés par un point-virgule")
        c("description", "Remarque", QLineEdit()) if not self.sorties else None

    def remplir(self, props, anciens: dict[str, dict], cochees: set[str]):
        self._bloque = True
        self.fiches, pris = [], {a["code"] for a in anciens.values()}
        self.t.setRowCount(len(props))
        for r, p in enumerate(props):
            d = anciens.get(p.adresse)
            if d is None:
                d = {"libelle": p.libelle, "code": code_depuis(p.libelle, pris), "unite": p.unite or "-"}
                if self.sorties:
                    txt = isinstance(p.valeur, (str, bool))
                    d |= {"nature": "verification" if txt else "resultat", "seuil": "", "ok": "", "nok": "", "portee": "structurelle", "reference": ""}
                else:
                    d |= {"type": "booleen" if isinstance(p.valeur, bool) else "texte" if isinstance(p.valeur, str) else "nombre",
                          "role": "parametre", "source": "", "obligatoire": True, "minimum": "", "maximum": "", "choix": " ; ".join(p.choix),
                          "description": ""}
            self.fiches.append((p, d))
            case = QTableWidgetItem()
            case.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsSelectable)
            case.setCheckState(Qt.CheckState.Checked if p.adresse in cochees else Qt.CheckState.Unchecked)
            self.t.setItem(r, 0, case)
            for c, v in ((1, d["libelle"]), (2, p.adresse), (3, nombre_fr(p.valeur)), (4, d["unite"])):
                it = QTableWidgetItem(v)
                it.setToolTip(v)
                self.t.setItem(r, c, it)
        self._bloque = False
        self._compter()
        if props:
            self.t.setCurrentCell(0, 1)
            self._choisir(0)

    def _choisir(self, r):
        if r < 0 or r >= len(self.fiches):
            return
        self.courant, self._bloque = r, True
        self.panneau.setEnabled(True)
        for k, w in self.w.items():
            v = self.fiches[r][1].get(k, "")
            if isinstance(w, QCheckBox):
                w.setChecked(bool(v))
            elif isinstance(w, QLineEdit):
                w.setText(str(v))
            elif w.isEditable():
                w.setCurrentText(str(v))
            else:
                w.setCurrentIndex(max(0, w.findData(v)))
        self._bloque = False
        self._visibles()

    def _visibles(self):
        if self.sorties:
            n = self.w["nature"].currentData()
            for k in ("seuil",):
                self.f.setRowVisible(self.w[k], n == "taux_travail")
            for k in ("ok", "nok"):
                self.f.setRowVisible(self.w[k], n == "verification")
            for k in ("portee", "reference"):
                self.f.setRowVisible(self.w[k], n in ("taux_travail", "verification"))
        else:
            t = self.w["type"].currentData()
            for k in ("minimum", "maximum", "unite"):
                self.f.setRowVisible(self.w[k], t == "nombre")
            self.f.setRowVisible(self.w["choix"], t == "texte")

    def _noter(self):
        if self._bloque or self.courant is None:
            return
        d = self.fiches[self.courant][1]
        for k, w in self.w.items():
            d[k] = w.isChecked() if isinstance(w, QCheckBox) else w.text().strip() if isinstance(w, QLineEdit) else \
                w.currentText().strip() if w.isEditable() else w.currentData()
        self._bloque = True
        self.t.item(self.courant, 1).setText(d["libelle"])
        self.t.item(self.courant, 4).setText(d["unite"])
        # Régler une cellule, c'est vouloir s'en servir.
        self.t.item(self.courant, 0).setCheckState(Qt.CheckState.Checked)
        self._bloque = False
        self._visibles()
        self._compter()

    def _coche(self, it):
        if not self._bloque and it.column() == 0:
            self._compter()

    def _compter(self):
        self.compte.setText(f"{len(self.cochees())} retenue(s) sur {len(self.fiches)}")

    def cochees(self) -> list[int]:
        return [r for r in range(self.t.rowCount()) if self.t.item(r, 0) and self.t.item(r, 0).checkState() == Qt.CheckState.Checked]

    def _filtrer(self, *_):
        q, c = self.cherche.text().casefold(), set(self.cochees())
        for r, (p, d) in enumerate(self.fiches):
            self.t.setRowHidden(r, (q not in f"{d['libelle']} {p.adresse} {d['code']}".casefold())
                                or (self.seulement.isChecked() and r not in c))

    def etat(self) -> dict:
        c = set(self.cochees())
        return {p.adresse: {**d, "retenue": r in c} for r, (p, d) in enumerate(self.fiches)}

    def liaisons(self):
        r, pb = [], []
        sep = lambda t: [x.strip() for x in t.split(";") if x.strip()]  # noqa: E731
        for i in self.cochees():
            p, d = self.fiches[i]
            try:
                if self.sorties:
                    s = SpecSortie(code=d["code"], libelle=d["libelle"], unite=d["unite"] or "-", nature=d["nature"],
                                   seuil=lire_nombre(d["seuil"], "Seuil") if d["nature"] == "taux_travail" else None,
                                   valeurs_ok=sep(d["ok"]) if d["nature"] == "verification" else [],
                                   valeurs_nok=sep(d["nok"]) if d["nature"] == "verification" else [],
                                   portee=d["portee"] if d["nature"] in ("taux_travail", "verification") else "structurelle", reference=d["reference"])
                    r.append(pq.LiaisonSortie(spec=s, cellule=p.adresse))
                else:
                    nb, src = d["type"] == "nombre", d["source"]
                    if src.endswith(".") or (src and not re.fullmatch(
                            r"(element|profil|materiau|hypothese|charge|analyse)\.\w+|moteur\.M\d{2,}\.sortie\.\w+", src)):
                        raise DonneesInvalides(f"liaison incomplète « {src} »")
                    s = SpecEntree(code=d["code"], libelle=d["libelle"], type=d["type"], unite=(d["unite"] or "-") if nb else "-", role=d["role"],
                                   source=src, obligatoire=d["obligatoire"], description=d["description"],
                                   minimum=lire_nombre(d["minimum"], "Minimum") if nb else None,
                                   maximum=lire_nombre(d["maximum"], "Maximum") if nb else None, choix=sep(d["choix"]) if d["type"] == "texte" else [])
                    r.append(pq.LiaisonEntree(spec=s, cellule=p.adresse))
            except ValidationError as e:
                pb.append(f"{p.adresse}, {d['libelle']} : {clair(e)}.")
            except ErreurCharpente as e:
                pb.append(f"{p.adresse}, {d['libelle']} : {e}")
        if pb:
            raise DonneesInvalides(pb[:12])
        return r


class Assistant(QDialog):
    ETAPES = ["Classeur", "Entrées", "Sorties", "Identité et limites"]

    def __init__(self, parent, noyau, ident: str):
        super().__init__(parent)
        self.n, self.ident, self.analyse, self.contenu = noyau, ident, None, None
        self.setWindowTitle(f"Intégrer un classeur dans {ident}")
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint)
        self.resize(1180, 720)
        v = QVBoxLayout(self)
        v.setContentsMargins(22, 16, 22, 16)
        v.setSpacing(11)
        self.titre = libelle("", "titre")
        self.aide = libelle("", "note")
        v.addWidget(self.titre)
        v.addWidget(self.aide)
        self.pile = QStackedWidget()
        v.addWidget(self.pile, 1)
        self.alerte = libelle("", "alerte")
        self.alerte.setVisible(False)
        v.addWidget(self.alerte)
        self.b_brouillon = bouton("Enregistrer le brouillon et fermer", self.garder)
        self.b_prec = bouton("Précédent", lambda: self.aller(self.pile.currentIndex() - 1))
        self.b_suiv = bouton("Suivant", self.suivant, "principal")
        v.addLayout(ligne(bouton("Annuler", self.reject), self.b_brouillon, None, self.b_prec, self.b_suiv, etirer_fin=False))
        self._page_classeur()
        self.e, self.s = Editeur(False, tuple(i for i in noyau.registre.identifiants() if i != ident)), Editeur(True)
        self.pile.addWidget(self.e)
        self.pile.addWidget(self.s)
        self._page_identite()
        e = noyau.registre.etat(ident)
        self.i["nom"].setText(e.nom)
        self.i["categorie"].setText(e.categorie)
        self.i["description"].setPlainText(e.description)
        self.anciens = self._reprise()
        self.aller(0)

    # -- étapes

    def _page_classeur(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(12)
        self.b_choisir = bouton("Choisir le classeur Excel", self.choisir, "principal")
        self.execution = liste([("Formules reprises par le logiciel, sans Excel (conseillé)", ""), *((f"Classeur exécuté par {n} sur ce poste" + ("" if tableur.chercher(h) else " (introuvable)"), h) for h, n in tableur.HOTES.items())])
        self.macros = QCheckBox("Autoriser les macros du classeur")
        self.macros.setVisible(False)
        self.execution.currentIndexChanged.connect(lambda _: self.macros.setVisible(self.execution.currentData() == "excel"))
        self.execution.setToolTip("L'exécution par un tableur convient aux classeurs dont certaines formules ne peuvent pas être reprises. Elle est plus lente et exige que ce tableur reste installé.")
        v.addLayout(ligne(self.b_choisir, self.execution, self.macros))
        self.resume = libelle("Le classeur est lu sur ce poste, en lecture seule. Aucune donnée n'est envoyée.\n"
                              "Conseil : ouvrez-le d'abord dans Excel, vérifiez que les résultats sont justes, puis enregistrez-le et fermez-le.")
        z = QWidget()
        vz = QVBoxLayout(z)
        vz.addWidget(self.resume)
        vz.addStretch(1)
        f, _ = bloc("Analyse", defilant(z))
        v.addWidget(f, 1)
        self.pile.addWidget(w)

    def _page_identite(self):
        w = QWidget()
        f = QFormLayout(w)
        f.setVerticalSpacing(10)
        f.setHorizontalSpacing(14)
        self.i = {"nom": QLineEdit(), "categorie": QLineEdit(), "description": zone_texte(hauteur=62), "normes": QLineEdit(),
                  "domaine_validite": zone_texte(hauteur=62, invite="Cas couverts, hypothèses implicites du classeur"),
                  "non_couvert": zone_texte(hauteur=92, invite="Une par ligne. Exemple : déversement, assemblages, second ordre")}
        self.i["normes"].setPlaceholderText("Codes séparés par une virgule, identiques à ceux des hypothèses. Exemple : EN 1993-1-1")
        for k, nom in (("nom", "Nom du moteur *"), ("categorie", "Catégorie de calcul"), ("description", "Description"),
                       ("normes", "Normes appliquées"), ("domaine_validite", "Domaine de validité *"), ("non_couvert", "Vérifications non traitées *")):
            f.addRow(nom, self.i[k])
        self.tout = QCheckBox("Je confirme que ce moteur traite toutes les vérifications applicables à son domaine")
        f.addRow("", self.tout)
        f.setContentsMargins(0, 0, 0, 0)
        self.pile.addWidget(_en_haut(w))

    def aller(self, i):
        self.alerte.setVisible(False)
        self.pile.setCurrentIndex(i)
        self.titre.setText(f"{self.ident} — étape {i + 1} sur 4 : {self.ETAPES[i]}")
        self.aide.setText([
            "Le fichier d'origine n'est jamais modifié. Formules reprises : il n'est pas copié. Exécution par un tableur : une copie est gardée dans votre dossier local des moteurs.",
            "Cochez les cellules que l'utilisateur doit renseigner. Une cellule non cochée garde sa valeur actuelle comme constante du moteur.",
            "Cochez les résultats à restituer. Un taux de travail exige un seuil ; une vérification exige la réponse qui signifie « satisfait ».",
            "Ces informations figurent dans les rapports : ce qui n'est pas traité doit être dit."][i])
        self.b_prec.setEnabled(i > 0)
        self.b_suiv.setText("Intégrer le moteur" if i == 3 else "Suivant")
        self.b_suiv.setEnabled(self.analyse is not None)
        self.b_brouillon.setEnabled(self.analyse is not None)

    def _alerter(self, e):
        self.alerte.setText(str(e))
        self.alerte.setVisible(True)

    def suivant(self):
        i = self.pile.currentIndex()
        try:
            if i == 1 and not self.e.liaisons():
                raise DonneesInvalides("Cochez au moins une entrée.")
            if i == 2 and not self.s.liaisons():
                raise DonneesInvalides("Cochez au moins une sortie.")
            if i == 3:
                self.integrer()
                return
        except ErreurCharpente as e:
            self._alerter(e)
            return
        self.aller(i + 1)

    # -- lecture

    def choisir(self):
        f, _ = QFileDialog.getOpenFileName(self, "Classeur Excel de référence", "", "Classeurs Excel (*.xlsx *.xlsm)")
        if f:
            self.lire(Path(f))

    def lire(self, chemin: Path):
        self.chemin = chemin
        self.b_choisir.setEnabled(False)
        self.resume.setText("Lecture du classeur…")

        def travail(_):
            ct = cl.lire(chemin)
            return ct, cl.analyser(ct)

        def echec(e):
            self.b_choisir.setEnabled(True)
            self.resume.setText("")
            self._alerter(e) if isinstance(e, ErreurCharpente) else erreur(self, e)

        Tache(travail, self._lu, echec).lancer()

    def _lu(self, r):
        self.b_choisir.setEnabled(True)
        self.contenu, a = r
        self.analyse = a
        t = [f"{len(self.contenu.feuilles)} feuille(s) : {', '.join(self.contenu.feuilles)}",
             f"{a.nb_formules} formule(s), {a.nb_constantes} donnée(s) fixe(s) utilisée(s)",
             f"{len(a.entrees)} cellule(s) d'entrée possible(s), {len(a.sorties)} résultat(s) final(aux), {len(a.intermediaires)} valeur(s) intermédiaire(s)"]
        if a.fonctions:
            t.append("Fonctions Excel utilisées : " + ", ".join(a.fonctions))
        if a.bloquants:
            t += ["", "Points bloquants (l'intégration reste possible si les résultats choisis n'en dépendent pas) :"] + ["• " + x for x in a.bloquants]
        else:
            t += ["", "Toutes les formules sont prises en charge."]
        if a.avertissements:
            t += ["", "À noter :"] + ["• " + x for x in a.avertissements]
        meme = self.anciens.get("source") == self.contenu.empreinte
        if self.anciens:
            t += ["", "Les réglages précédents de ce moteur sont repris" + ("." if meme else
                                                                            ", mais le classeur a changé : contrôlez chaque cellule.")]
        self.resume.setText("\n".join(t))
        ae, as_ = self.anciens.get("entrees", {}), self.anciens.get("sorties", {})
        cochees = {k for k, d in ae.items() if d.get("retenue")} if ae else {c.adresse for c in a.entrees if c.choix}
        self.e.remplir(a.entrees, ae, cochees)
        self.s.remplir(a.sorties + a.intermediaires, as_, {k for k, d in as_.items() if d.get("retenue")})
        self.aller(0)

    # -- brouillon et reprise

    def _etat(self) -> dict:
        return {"source": self.contenu.empreinte if self.contenu else "", "entrees": self.e.etat(), "sorties": self.s.etat(),
                "identite": {k: (w.toPlainText() if hasattr(w, "toPlainText") else w.text()) for k, w in self.i.items()} | {"tout": self.tout.isChecked()}}

    def _reprise(self) -> dict:
        d = self.n.registre.brouillon(self.ident)
        if d is None and self.n.registre.etat(self.ident).version:
            try:
                p = self.n.registre.paquet(self.ident)
            except ErreurCharpente:
                return {}
            if p.genre not in ("classeur", "tableur"):
                return {}
            self.execution.setCurrentIndex(max(0, self.execution.findData(p.hote)))
            self.macros.setChecked(p.macros)
            m = p.metadonnees
            t = lambda v: ecrire_nombre(v)  # noqa: E731
            d = {"source": p.source_empreinte,
                 "entrees": {e.cellule: {"libelle": e.spec.libelle, "code": e.spec.code, "unite": e.spec.unite, "type": e.spec.type, "role": e.spec.role,
                                         "source": e.spec.source, "obligatoire": e.spec.obligatoire, "minimum": t(e.spec.minimum), "maximum": t(e.spec.maximum),
                                         "choix": " ; ".join(e.spec.choix), "description": e.spec.description, "retenue": True} for e in p.entrees},
                 "sorties": {s.cellule: {"libelle": s.spec.libelle, "code": s.spec.code, "unite": s.spec.unite, "nature": s.spec.nature,
                                         "seuil": t(s.spec.seuil), "ok": " ; ".join(s.spec.valeurs_ok), "nok": " ; ".join(s.spec.valeurs_nok),
                                         "portee": s.spec.portee, "reference": s.spec.reference, "retenue": True} for s in p.sorties},
                 "identite": {"nom": m.nom, "categorie": m.categorie, "description": m.description, "normes": ", ".join(m.normes),
                              "domaine_validite": m.domaine_validite, "non_couvert": "\n".join(m.non_couvert), "tout": not m.non_couvert}}
        for k, v in (d or {}).get("identite", {}).items():
            if k == "tout":
                self.tout.setChecked(bool(v))
            elif k in self.i:
                self.i[k].setPlainText(v) if hasattr(self.i[k], "setPlainText") else self.i[k].setText(v)
        return d or {}

    def garder(self):
        try:
            self.n.registre.enregistrer_brouillon(self.ident, self._etat())
        except Exception as e:  # noqa: BLE001
            erreur(self, e)
        else:
            self.accept()

    def reject(self):
        if self.analyse is None or confirmer(self, "Fermer sans enregistrer les réglages en cours ?", "Fermer sans enregistrer", danger=True):
            super().reject()

    # -- intégration

    def integrer(self):
        t = lambda k: (self.i[k].toPlainText() if hasattr(self.i[k], "toPlainText") else self.i[k].text()).strip()  # noqa: E731
        non = [x.strip(" -•") for x in t("non_couvert").splitlines() if x.strip(" -•")]
        pb = []
        if not t("nom"):
            pb.append("Le nom du moteur est obligatoire.")
        if not t("domaine_validite"):
            pb.append("Le domaine de validité est obligatoire.")
        if not non and not self.tout.isChecked():
            pb.append("Listez les vérifications non traitées, ou cochez la confirmation.")
        if pb:
            raise DonneesInvalides(pb)
        meta = Metadonnees(identifiant=self.ident, nom=t("nom"), categorie=t("categorie"), description=t("description"),
                           version=self.n.registre.prochaine_version(self.ident), domaine_validite=t("domaine_validite"), non_couvert=non,
                           normes=[x.strip() for x in t("normes").split(",") if x.strip()])
        hote, module = self.execution.currentData(), None
        if hote:
            module = self.chemin
            p = pq.construire_tableur(self.contenu, module, hote, meta, self.e.liaisons(), self.s.liaisons(), self.macros.isVisible() and self.macros.isChecked(), self.n.utilisateur())
        else:
            p = pq.construire(self.contenu, meta, self.e.liaisons(), self.s.liaisons(), self.n.utilisateur())
        try:
            cas = [cas_depuis_contenu(p, self.contenu, "Classeur d'origine")]
        except ErreurCharpente:
            cas = []  # classeur jamais recalculé par Excel : le contrôle demandera des cas
        self.n.registre.integrer(p, cas, module)
        self.accept()
