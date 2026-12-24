"""Analyse LOCALE d'un classeur Excel : lecture seule, aucune écriture, aucun envoi.

Produit une fiche : feuilles, entrées probables, sorties probables, constantes, contrôles, dépendances
et points bloquants. Le choix final des entrées et sorties appartient toujours à l'utilisateur.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

import openpyxl
from openpyxl.utils.datetime import to_excel
from openpyxl.worksheet.formula import ArrayFormula, DataTableFormula

from ..domaine.erreurs import ClasseurIllisible, FormuleNonPriseEnCharge
from ..domaine.unites import unite_valide
from . import formules as fx

Cle = tuple[str, int, int]


def adresse(cle: Cle) -> str:
    f, l, c = cle
    nom = f if re.fullmatch(r"[A-Za-z_][\w.]*", f) else "'" + f.replace("'", "''") + "'"
    return f"{nom}!{fx.col_lettres(c)}{l}"


def cle_depuis_adresse(a: str) -> Cle:
    r = fx.analyser_reference(a, "")
    if not r[1] or r[2] != r[4] or r[3] != r[5]:
        raise ClasseurIllisible(f"Adresse de cellule attendue sous la forme Feuille!B12, reçu « {a} ».")
    return (r[1], r[2], r[3])


def empreinte_fichier(chemin: Path) -> str:
    h = hashlib.sha256()
    with open(chemin, "rb") as f:
        for bloc in iter(lambda: f.read(1 << 20), b""):
            h.update(bloc)
    return h.hexdigest()


def _brut(v):
    if isinstance(v, (dt.datetime, dt.date, dt.time)):
        return float(to_excel(v)) if not isinstance(v, dt.time) else (v.hour * 3600 + v.minute * 60 + v.second) / 86400
    if isinstance(v, dt.timedelta):
        return v.total_seconds() / 86400
    if isinstance(v, int) and not isinstance(v, bool):
        return float(v)
    return v if v is None or isinstance(v, (bool, float, str)) else str(v)


@dataclass
class Contenu:
    """Contenu exact du classeur : formules d'un côté, dernières valeurs calculées par Excel de l'autre."""

    cellules: dict[Cle, object]
    valeurs_excel: dict[Cle, object]
    noms: dict[str, str]
    matrices: dict[Cle, tuple[int, int]]
    dimensions: dict[str, tuple[int, int]]
    feuilles: list[str]
    masquees: list[str]
    validations: dict[Cle, list[str]]
    tableaux_donnees: list[Cle]
    iteratif: bool
    macros: bool
    empreinte: str

    def evaluateur(self, remplacements: dict[Cle, object] | None = None, langue: str = "en") -> fx.Evaluateur:
        return fx.Evaluateur({**self.cellules, **(remplacements or {})}, self.noms, self.matrices,
                             dict(self.dimensions), langue)

    def langue(self, cles) -> str:
        """« fr » ou « en » : la langue qui redonne le mieux les textes calculés par Excel."""
        def justes(langue):
            ev, n = self.evaluateur(langue=langue), 0
            for k in cles:
                if self.est_formule(k) and isinstance(self.valeurs_excel.get(k), str):
                    try:
                        n += ev.valeur(*k) == self.valeurs_excel[k]
                    except Exception:  # noqa: BLE001
                        continue
            return n

        return "en" if justes("en") > justes("fr") else "fr"

    def est_formule(self, k: Cle) -> bool:
        v = self.cellules.get(k)
        return isinstance(v, str) and v.startswith("=") and len(v) > 1


def lire(chemin: str | Path) -> Contenu:
    chemin = Path(chemin)
    if not chemin.is_file():
        raise ClasseurIllisible("Fichier introuvable.")
    if chemin.suffix.lower() not in (".xlsx", ".xlsm"):
        raise ClasseurIllisible("Format non lisible directement. Ouvrez le fichier dans Excel puis « Enregistrer sous » "
                                "au format .xlsx (une copie : l'original n'est pas touché).")
    avant = empreinte_fichier(chemin)
    try:
        wf = openpyxl.load_workbook(chemin, data_only=False, read_only=False, keep_links=False)
        wv = openpyxl.load_workbook(chemin, data_only=True, read_only=False, keep_links=False)
        with zipfile.ZipFile(chemin) as z:
            macros = any(n.endswith("vbaProject.bin") for n in z.namelist())
    except (zipfile.BadZipFile, KeyError, ValueError, TypeError, OSError) as e:
        raise ClasseurIllisible("Classeur illisible : il est peut-être protégé par un mot de passe d'ouverture, "
                                "endommagé ou encore ouvert dans Excel.") from e
    cellules, valeurs, matrices, dims, valid, tables, masquees = {}, {}, {}, {}, {}, [], []
    for ws in wf.worksheets:
        f = ws.title
        if ws.sheet_state != "visible":
            masquees.append(f)
        ml = mc = 0
        for ligne in ws.iter_rows():
            for c in ligne:
                v = c.value
                if v is None:
                    continue
                k = (f, c.row, c.column)
                ml, mc = max(ml, c.row), max(mc, c.column)
                if isinstance(v, ArrayFormula):
                    r = fx.analyser_reference(v.ref, f)
                    matrices[k] = (r[4] - r[2] + 1, r[5] - r[3] + 1)
                    v = v.text if v.text.startswith("=") else "=" + v.text
                elif isinstance(v, DataTableFormula):
                    tables.append(k)
                    v = "=TABLE()"
                elif c.data_type == "s" and isinstance(v, str) and v.startswith("="):
                    v = "'" + v  # texte commençant par « = », pas une formule
                cellules[k] = _brut(v)
        dims[f] = (ml, mc)
        for dv in ws.data_validations.dataValidation:
            if dv.type == "list" and dv.formula1:
                for plage in dv.sqref.ranges:
                    if plage.size["rows"] * plage.size["columns"] <= 400:
                        for l, c in plage.cells:
                            valid[(f, l, c)] = dv.formula1
    for ws in wv.worksheets:
        for ligne in ws.iter_rows():
            for c in ligne:
                if c.value is not None:
                    valeurs[(ws.title, c.row, c.column)] = _brut(c.value)
    noms = {}
    sources = [(None, wf.defined_names)] + [(ws.title, ws.defined_names) for ws in wf.worksheets]
    for _f, dn in sources:
        for n, d in dn.items():
            if d.attr_text and not n.startswith("_xlnm"):
                noms.setdefault(n.upper(), "=" + d.attr_text)
    contenu = Contenu(cellules, valeurs, noms, matrices, dims, wf.sheetnames, masquees, {}, tables,
                      bool(wf.calculation and wf.calculation.iterate), macros, avant)
    # Listes déroulantes : elles deviennent les choix autorisés de l'entrée.
    ev = None
    for k, f1 in valid.items():
        if f1.startswith('"'):
            contenu.validations[k] = [x.strip() for x in f1.strip('"').split(",")]
        else:
            try:
                ev = ev or contenu.evaluateur()
                p = ev._ev(fx.analyser(f1, k[0]), k, True)
                if isinstance(p, fx.Plage):
                    contenu.validations[k] = [fx.texte(v) for v in p.plat() if v not in (None, "")]
            except Exception:
                continue
    if empreinte_fichier(chemin) != avant:
        raise ClasseurIllisible("Le fichier a changé pendant la lecture. Fermez-le dans Excel puis recommencez.")
    return contenu


# ------------------------------------------------------------------------------------------ analyse


@dataclass
class CelluleProposee:
    cle: Cle
    adresse: str
    libelle: str
    unite: str
    valeur: object
    choix: list[str] = field(default_factory=list)
    utilisee_par: int = 0
    libelle_devine: bool = True


@dataclass
class Analyse:
    contenu: Contenu
    entrees: list[CelluleProposee]
    sorties: list[CelluleProposee]
    intermediaires: list[CelluleProposee]
    nb_formules: int
    nb_constantes: int
    fonctions: dict[str, int]
    bloquants: list[str]
    avertissements: list[str]
    cellules_bloquantes: set[Cle]

    @property
    def integrable(self) -> bool:
        return not self.cellules_bloquantes


def _texte_voisin(ct: Contenu, k: Cle) -> str:
    """Libellé probable : premier texte à gauche, sinon au-dessus."""
    f, l, c = k
    for cc in range(c - 1, max(0, c - 8), -1):
        v = ct.valeurs_excel.get((f, l, cc))
        if isinstance(v, str) and len(v.strip()) > 1 and not (unite_valide(v) and len(v) < 8):
            return v.strip().rstrip(":= ")[:120]
    for ll in range(l - 1, max(0, l - 6), -1):
        v = ct.valeurs_excel.get((f, ll, c))
        if isinstance(v, str) and len(v.strip()) > 1:
            return v.strip().rstrip(":= ")[:120]
    return ""


def _unite_voisine(ct: Contenu, k: Cle) -> str:
    f, l, c = k
    for cc in (c + 1, c - 1, c + 2):
        v = ct.valeurs_excel.get((f, l, cc))
        if isinstance(v, str) and 0 < len(v.strip()) <= 12:
            t = v.strip().strip("[]()")
            if t and unite_valide(t) and t not in ("-",):
                return t
    lib = _texte_voisin(ct, k)
    m = re.search(r"[\[(]([^\[\]()]{1,10})[\])]\s*$", lib)
    if m and unite_valide(m.group(1)):
        return m.group(1)
    return ""


def antecedents(ct: Contenu, k: Cle) -> tuple[set[Cle], bool]:
    """Cellules lues par la formule en k ; second élément : vrai si une partie dépend de références dynamiques."""
    v = ct.cellules[k]
    arbre = fx.analyser(v, k[0])
    casse = {f.casefold(): f for f in ct.feuilles}
    lus = set()
    for r in fx.references(arbre, ct.noms, k[0]):
        f = casse.get(r[1].casefold(), r[1])
        ml, mc = ct.dimensions.get(f, (0, 0))
        for l in range(r[2], min(r[4], ml) + 1):
            for c in range(r[3], min(r[5], mc) + 1):
                if (f, l, c) in ct.cellules:
                    lus.add((f, l, c))
    dyn = False
    pile = [arbre]
    while pile:
        a = pile.pop()
        dyn = dyn or bool(fx.fonctions_utilisees(a) & fx.REFERENCES_DYNAMIQUES)
        for n in fx.parcourir(a):
            if n[0] == "nom" and n[1] in ct.noms and len(pile) < 50:
                try:
                    s = fx.analyser(ct.noms[n[1]], k[0])
                    if s != a:
                        pile.append(s)
                except FormuleNonPriseEnCharge:
                    pass
    return lus, dyn


def analyser(contenu: Contenu) -> Analyse:
    ct = contenu
    connues = fx.fonctions_prises_en_charge()
    fonctions: dict[str, int] = {}
    raisons: dict[str, int] = {}
    mauvaises: set[Cle] = set()
    lus_par: dict[Cle, int] = {}
    formules = [k for k in ct.cellules if ct.est_formule(k)]

    def bloquer(k, raison):
        mauvaises.add(k)
        raisons[raison] = raisons.get(raison, 0) + 1

    for k in formules:
        if k in ct.tableaux_donnees:
            bloquer(k, "Table de données Excel (analyse de scénarios)")
            continue
        try:
            arbre = fx.analyser(ct.cellules[k], k[0])
        except FormuleNonPriseEnCharge as e:
            bloquer(k, str(e).rstrip("."))
            continue
        fs = fx.fonctions_utilisees(arbre)
        for nom in fs:
            fonctions[nom] = fonctions.get(nom, 0) + 1
        for nom in sorted(fs & fx.VOLATILES):
            bloquer(k, f"Fonction {nom} : le résultat changerait d'un jour ou d'un calcul à l'autre")
        for nom in sorted(fs - connues - fx.VOLATILES):
            bloquer(k, f"Fonction {nom} non prise en charge (fonction personnalisée VBA ou à ajouter au logiciel)")
        for n in fx.parcourir(arbre):
            if n[0] == "nom" and n[1] not in ct.noms:
                bloquer(k, "Nom défini introuvable dans le classeur")
        for a in antecedents(ct, k)[0]:
            lus_par[a] = lus_par.get(a, 0) + 1

    def fiche(k) -> CelluleProposee:
        lib = _texte_voisin(ct, k)
        return CelluleProposee(k, adresse(k), lib or adresse(k), _unite_voisine(ct, k),
                               ct.valeurs_excel.get(k, ct.cellules.get(k)), ct.validations.get(k, []),
                               lus_par.get(k, 0), bool(lib))

    ordre = {f: i for i, f in enumerate(ct.feuilles)}
    tri = lambda c: (ordre.get(c.cle[0], 99), c.cle[1], c.cle[2])  # noqa: E731
    constantes = [k for k, v in ct.cellules.items() if not ct.est_formule(k) and k in lus_par
                  and not any(k == (a[0], a[1] + i, a[2] + j) for a, (n, m) in ct.matrices.items()
                              for i in range(n) for j in range(m))]
    # Une constante lue au sein d'un grand tableau de référence est une donnée de catalogue, pas une saisie.
    entrees = [fiche(k) for k in constantes if not isinstance(ct.cellules[k], str) or k in ct.validations]
    sorties = [fiche(k) for k in formules if k not in lus_par]
    inter = [fiche(k) for k in formules if k in lus_par]
    avert = []
    if ct.masquees:
        avert.append(f"{len(ct.masquees)} feuille(s) masquée(s), prises en compte dans l'analyse.")
    if ct.macros:
        avert.append("Le classeur contient des macros VBA : elles ne sont ni lues ni exécutées. "
                     "Si un résultat en dépend, le moteur doit être écrit en Python local.")
    if ct.iteratif:
        avert.append("Le calcul itératif est activé : un résultat obtenu par itération ne peut pas être repris tel quel.")
    if formules and not any(k in ct.valeurs_excel for k in formules):
        avert.append("Aucune valeur calculée n'est enregistrée : ouvrez le classeur dans Excel et enregistrez-le "
                     "pour permettre le contrôle de concordance.")
    return Analyse(ct, sorted(entrees, key=tri), sorted(sorties, key=tri), sorted(inter, key=tri), len(formules),
                   len(constantes), dict(sorted(fonctions.items())),
                   [f"{r} : {n} cellule(s)." for r, n in sorted(raisons.items())], avert, mauvaises)


def fermeture(ct: Contenu, depart: list[Cle], arrets: set[Cle]) -> set[Cle]:
    """Toutes les cellules nécessaires au calcul de `depart`. S'arrête aux entrées (`arrets`)."""
    vus: set[Cle] = set()
    pile = list(depart)
    ancre = {(a[0], a[1] + i, a[2] + j): a for a, (n, m) in ct.matrices.items() for i in range(n) for j in range(m)}
    while pile:
        k = pile.pop()
        if k in vus:
            continue
        vus.add(k)
        if k in ancre and ancre[k] != k:
            pile.append(ancre[k])
            continue
        if k in arrets or not ct.est_formule(k):
            continue
        lus, dyn = antecedents(ct, k)
        if dyn:
            return set(ct.cellules)  # OFFSET / INDIRECT : on conserve tout, aucune supposition
        pile.extend(lus)
    return vus
