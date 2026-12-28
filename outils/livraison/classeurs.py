"""Classeurs à remplir par l'évaluateur. Écrits ici, jamais enregistrés dans le dépôt, qui n'admet aucun classeur."""

import csv
import math
from pathlib import Path

from openpyxl import Workbook
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter as L
from openpyxl.worksheet.datavalidation import DataValidation

VERSION = "0.17.1"
AVIS = f"Version {VERSION} candidate, non validée. Interdite pour un ouvrage réel et pour la fabrication."
N, G = Font(name="Arial", size=10), Font(name="Arial", size=10, bold=True)
TITRE, SOUS, BLANC, ROUGE = Font(name="Arial", size=15, bold=True, color="1D2A35"), Font(name="Arial", size=11, bold=True, color="A33B12"), Font(name="Arial", size=10, bold=True, color="FFFFFF"), Font(name="Arial", size=10, bold=True, color="A33B12")
SAISIE, ENTETE, CLAIR = PatternFill("solid", fgColor="FFF7CC"), PatternFill("solid", fgColor="3F5261"), PatternFill("solid", fgColor="EEF2F5")
TRAIT = Side(style="thin", color="C9D2D9")
CADRE = Border(TRAIT, TRAIT, TRAIT, TRAIT)
HAUT = Alignment(wrap_text=True, vertical="top")
GRAVITES = ["Aucune", "Remarque", "Mineure", "Majeure", "Critique"]
CATEGORIES = ["Erreur de calcul", "Erreur normative", "Erreur de modélisation", "Résultat incohérent", "Résultat non reproductible", "Défaut de stabilité numérique", "Problème d'interface", "Problème d'installation", "Problème de performance", "Fonctionnalité manquante"]
STATUTS = ["Ouverte", "Confirmée", "Expliquée", "Corrigée, à revoir", "Close"]


def mettre(ws, ref, v, police=N, fond=None, cadre=False, fmt=None):
    c = ws[ref]
    c.value, c.font, c.alignment = v, police, HAUT
    if fond:
        c.fill = fond
    if cadre:
        c.border = CADRE
    if fmt:
        c.number_format = fmt
    return c


def feuille(wb, nom, titre, largeurs, paysage=False):
    ws = wb.active if wb.active.title == "Sheet" and wb.active["A1"].value is None else wb.create_sheet()
    ws.title = nom
    for i, w in enumerate(largeurs, 1):
        ws.column_dimensions[L(i)].width = w
    mettre(ws, "A1", titre, TITRE).alignment = Alignment(vertical="center")
    ws.row_dimensions[1].height = 26
    mettre(ws, "A2", AVIS, ROUGE).alignment = Alignment(vertical="center")
    ws.sheet_view.showGridLines = False
    ws.page_setup.orientation, ws.page_setup.paperSize = "landscape" if paysage else "portrait", 9
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.oddFooter.left.text, ws.oddFooter.right.text = f"Évaluation {VERSION}", "&A, page &P"
    return ws


def entete(ws, ligne, noms):
    for j, n in enumerate(noms, 1):
        c = mettre(ws, f"{L(j)}{ligne}", n, BLANC, ENTETE, True)
        c.alignment = Alignment(wrap_text=True, vertical="center")


def liste(ws, valeurs, plage):
    v = DataValidation(type="list", formula1='"' + ",".join(valeurs) + '"' if isinstance(valeurs, list) else valeurs, allow_blank=True)
    ws.add_data_validation(v)
    v.add(plage)


def hauteur(texte, largeur):
    return max(15, min(400, 13.5 * sum(max(1, math.ceil(len(x) / max(1, largeur * 1.05))) for x in str(texte).split("\n")) + 4))


def lignes_simples(ws, r, textes, fusion, largeur):
    for t in textes:
        ws.merge_cells(f"A{r}:{fusion}{r}")
        mettre(ws, f"A{r}", t)
        ws.row_dimensions[r].height = hauteur(t, largeur)
        r += 1
    return r


# ------------------------------------------------------------------ fiches de comparaison

COLS = ["Grandeur", "Unité", "11. Référence indépendante", "12. Résultat du logiciel", "13. Écart absolu", "14. Écart relatif", "Écart admis", "À expliquer ?"]


def _admis(nom, code):
    if nom.startswith("Taux"):
        return 0.10 if code[0] == "D" else 0.05
    if nom.startswith(("Fréquence", "Facteur critique")) or code in ("B04", "B10"):
        return 0.02
    return 0.005 if nom.startswith("Réaction") else 0.01


def _tableau(ws, r, grandeurs, code):
    entete(ws, r, COLS)
    ws.row_dimensions[r].height = 30
    d = r + 1
    for k, (nom, unite) in enumerate(grandeurs):
        i = d + k
        mettre(ws, f"A{i}", nom, cadre=True), mettre(ws, f"B{i}", unite, cadre=True)
        ws.row_dimensions[i].height = hauteur(nom or "", 50)
        for q in "CD":
            mettre(ws, f"{q}{i}", None, Font(name="Arial", size=10, color="0000FF"), SAISIE, True, "#,##0.000")
        mettre(ws, f"E{i}", f'=IF(OR(C{i}="",D{i}=""),"",D{i}-C{i})', cadre=True, fmt="#,##0.000")
        mettre(ws, f"F{i}", f'=IF(OR(C{i}="",D{i}=""),"",IF(C{i}=0,"référence nulle",(D{i}-C{i})/ABS(C{i})))', cadre=True, fmt="0.00%")
        mettre(ws, f"G{i}", _admis(nom or "", code), Font(name="Arial", size=10, color="0000FF"), SAISIE, True, "0.0%")
        mettre(ws, f"H{i}", f'=IF(F{i}="","",IF(ISNUMBER(F{i}),IF(ABS(F{i})>G{i},"Oui","Non"),"Voir écart absolu"))', cadre=True)
    f = d + len(grandeurs) - 1
    ws.conditional_formatting.add(f"H{d}:H{f}", FormulaRule(formula=[f'H{d}="Oui"'], fill=PatternFill("solid", bgColor="F4C7B8"), font=Font(bold=True, color="A33B12")))
    return d, f


def _fiche(wb, nom, x, grandeurs):
    ws = feuille(wb, nom, f"{x['code']}  {x['titre']}", [52, 9, 17, 17, 14, 14, 11, 15])
    champs = [("1. Identifiant", x["code"]), ("2. Description", f"{x['famille']}. {x['titre']}."), ("3. Géométrie, points (m)", " ; ".join(x["géométrie"])), ("    Barres", "\n".join(x["barres"]) if not x["nombreux"] else " | ".join(x["barres"])),
              ("4. Matériaux", ", ".join(x["matériaux"])), ("5. Sections", ", ".join(x["sections"])), ("6. Appuis", "\n".join(x["appuis"])), *([("    Assemblages", "\n".join(x["assemblages"]))] if x["assemblages"] else []),
              ("7. Hypothèses", x["hypothèses"] + (" Réglages : " + " ; ".join(x["paramètres"]) if x["paramètres"] else "")), ("8. Normes et éditions", x["normes"]), ("9. Chargements", "\n".join(x["chargements"]) if not x["nombreux"] else " | ".join(x["chargements"])), ("10. Combinaisons", "\n".join(x["combinaisons"]))]
    r = 4
    for n, t in champs:
        ws.merge_cells(f"B{r}:H{r}")
        mettre(ws, f"A{r}", n, G, CLAIR, True), mettre(ws, f"B{r}", t, fond=None if x["code"] != "—" else SAISIE, cadre=True)
        ws.row_dimensions[r].height = hauteur(t, 96)
        r += 1
    if x["états attendus"]:
        ws.merge_cells(f"B{r}:H{r}")
        mettre(ws, f"A{r}", "Réponse juste du logiciel", G, CLAIR, True), mettre(ws, f"B{r}", f"État « {x['états attendus']} »", G, cadre=True)
        r += 1
    r += 1
    d, f = _tableau(ws, r, grandeurs, x["code"])
    r = f + 2
    libres = {}
    for n, h in (("État affiché par le logiciel", 18), ("Mode de ruine, ou contrôle déterminant", 30), ("15. Analyse des écarts", 80), ("16. Gravité", 18), ("17. Conclusion de l'ingénieur", 60), ("Nom, date, outil de référence", 30)):
        ws.merge_cells(f"B{r}:H{r}")
        mettre(ws, f"A{r}", n, G, CLAIR, True), mettre(ws, f"B{r}", None, fond=SAISIE, cadre=True)
        ws.row_dimensions[r].height = h
        libres[n[:3]] = f"B{r}"
        r += 1
    liste(ws, GRAVITES, libres["16."])
    ws.freeze_panes = "A3"
    return ws, d, f, libres


def fiches(sortie: Path, cas: list[dict]) -> None:
    wb = Workbook()
    ws = feuille(wb, "Lisez-moi", "Fiches de comparaison des calculs", [30, 16, 18, 18, 14, 14, 12, 16])
    r = lignes_simples(ws, 4, ["Une feuille par cas, 33 cas définis. La feuille « Modèle vierge » sert à vos propres cas : copiez-la.",
                               "Cellules jaunes : à remplir par vous. Les autres se calculent.",
                               "1. Calculez de votre côté et remplissez la colonne 11. Datez.   2. Saisissez le cas dans le logiciel installé, remplissez la colonne 12.   3. Expliquez chaque écart signalé.",
                               "Conventions : N positif en traction ; My positif si la fibre inférieure d'une poutre est tendue ; réactions = action de l'appui sur la structure ; Z vers le haut. Âme des barres horizontales verticale ; âme des poteaux dans le plan XZ, axe local z vers -X. Si la vôtre diffère, comparez les valeurs absolues et dites-le.",
                               "Les écarts admis proposés sont des seuils d'attention, à fixer AVANT de comparer. « Non » dans la dernière colonne ne veut pas dire « conforme » : un faible écart ne prouve pas la conformité.",
                               "Taux cités : ce sont ceux que le logiciel affiche pour ce contrôle. Si votre norme ou votre outil ne l'a pas, écrivez-le dans l'analyse.",
                               "« Sous pli » (dossier Z) : réponses de l'auteur, à ouvrir en dernier."], "H", 140)
    mettre(ws, f"A{r + 1}", "Exemple de ligne remplie, valeurs fictives", SOUS)
    entete(ws, r + 2, COLS)
    i = r + 3
    for q, v, fmt in (("A", "Réaction Rz en A, ELU1", None), ("B", "kN", None), ("C", 100.0, "#,##0.000"), ("D", 100.4, "#,##0.000"), ("G", 0.005, "0.0%")):
        mettre(ws, f"{q}{i}", v, fond=SAISIE if q in "CDG" else None, cadre=True, fmt=fmt)
    mettre(ws, f"E{i}", f"=D{i}-C{i}", cadre=True, fmt="#,##0.000"), mettre(ws, f"F{i}", f"=(D{i}-C{i})/ABS(C{i})", cadre=True, fmt="0.00%"), mettre(ws, f"H{i}", f'=IF(ABS(F{i})>G{i},"Oui","Non")', cadre=True)
    sy = feuille(wb, "Synthèse", "Synthèse des comparaisons", [9, 58, 15, 13, 15, 14, 13, 50], paysage=True)
    entete(sy, 4, ["Cas", "Objet", "Grandeurs prévues", "Comparées", "Plus grand écart", "À expliquer", "Gravité", "Conclusion"])
    sy.row_dimensions[4].height = 30
    for k, x in enumerate(cas):
        f_ = x["fiche"]
        _, d, f, lib = _fiche(wb, f_["code"], f_, [(g[0], g[1]) for g in x["logiciel"]["grandeurs"]])
        i, c = 5 + k, f_["code"]
        o = f"'{c}'"  # apostrophes obligatoires : « C10 » est aussi une adresse de cellule
        mettre(sy, f"A{i}", c, G, cadre=True).hyperlink = f"#{o}!A1"
        for q, v, fmt in (("B", f_["titre"], None), ("C", f"=ROWS({o}!A{d}:A{f})", "0"), ("D", f'=SUMPRODUCT(--({o}!C{d}:C{f}<>""),--({o}!D{d}:D{f}<>""))', "0"),
                          ("E", f'=IF(COUNT({o}!F{d}:F{f})=0,"",MAX(MAX({o}!F{d}:F{f}),-MIN({o}!F{d}:F{f})))', "0.00%"), ("F", f'=COUNTIF({o}!H{d}:H{f},"Oui")+COUNTIF({o}!H{d}:H{f},"Voir*")', "0"),
                          ("G", f'=IF({o}!{lib["16."]}="","",{o}!{lib["16."]})', None), ("H", f'=IF({o}!{lib["17."]}="","Non évalué",{o}!{lib["17."]})', None)):
            mettre(sy, f"{q}{i}", v, cadre=True, fmt=fmt)
        sy.row_dimensions[i].height = hauteur(f_["titre"], 58)
    t = 5 + len(cas)
    mettre(sy, f"B{t}", "Total", G, CLAIR, True)
    for q in "CDF":
        mettre(sy, f"{q}{t}", f"=SUM({q}5:{q}{t - 1})", G, CLAIR, True, "0")
    sy.freeze_panes = "C5"
    vide = dict.fromkeys(("géométrie", "barres", "matériaux", "sections", "appuis", "assemblages", "paramètres", "chargements", "combinaisons"), []) | {"code": "—", "titre": "Modèle vierge, à copier", "famille": "", "hypothèses": "", "normes": "", "états attendus": "", "nombreux": False}
    ws, *_ = _fiche(wb, "Modèle vierge", vide, [("", "")] * 20)
    ws["B4"].value = ws["B5"].value = None
    wb.save(sortie)


# ------------------------------------------------------------------ anomalies

COLS_ANO = ["N°", "Date", "Évaluateur", "Catégorie", "Gravité", "Description", "Scénario pour la reproduire", "Résultat attendu, et sa source", "Résultat obtenu", "Preuves jointes", "Écran, barre ou cas", "Poste", "Statut", "Suite donnée"]


def anomalies(sortie: Path, connues: list[list[str]]) -> None:
    wb = Workbook()
    ws = feuille(wb, "Lisez-moi", "Registre des anomalies", [28, 90])
    r = lignes_simples(ws, 4, ["Une ligne par anomalie, dans la feuille « Registre ». Cellules jaunes : à remplir.", "Joignez le projet (.ccproj), une capture et la note de calcul. Citez toujours la version et l'empreinte de l'installateur.",
                               "« Incomplet » ou « Partiel » n'est pas une anomalie, c'est une limite annoncée. Une limite NON annoncée en est une, et la plus grave.", "La feuille « Déjà connues » évite de signaler deux fois la même chose. Contestez-la si elle minimise."], "B", 118)
    entete(ws, r + 1, ["Gravité", "Sens"])
    for k, (a, b) in enumerate((("Critique", "Résultat du côté non sûr, sans avertissement"), ("Majeure", "Résultat faux du côté sûr, ou limite mal annoncée"), ("Mineure", "Gêne, sans effet sur un résultat"), ("Remarque", "Proposition")), r + 2):
        mettre(ws, f"A{k}", a, G, cadre=True), mettre(ws, f"B{k}", b, cadre=True)
    r += 7
    mettre(ws, f"A{r}", "Version", G, CLAIR, True), mettre(ws, f"B{r}", f"{VERSION}, commit 06d4e58f70f82ed7330eed407e915ec57c28188a", cadre=True)
    reg = feuille(wb, "Registre", "Registre", [7, 12, 16, 22, 12, 38, 38, 34, 34, 22, 18, 14, 16, 30], paysage=True)
    entete(reg, 4, COLS_ANO)
    reg.row_dimensions[4].height = 30
    exemple = ["Ex.", "05/01/2027", "Exemple fictif", "Résultat incohérent", "Mineure", "Flèche affichée en m dans un tableau en mm", "Ouvrir B01, onglet Résultats", "30,4 mm, à la main", "0,0304", "capture_1.png", "Structure, barre P", "Poste 1", "Ouverte", "Ligne d'exemple, à effacer"]
    for j, v in enumerate(exemple, 1):
        mettre(reg, f"{L(j)}5", v, Font(name="Arial", size=10, italic=True, color="5B6B78"), CLAIR, True)
    reg.row_dimensions[5].height = 42
    for i in range(6, 106):
        mettre(reg, f"A{i}", i - 5, cadre=True)
        for j in range(2, 15):
            mettre(reg, f"{L(j)}{i}", None, fond=SAISIE, cadre=True, fmt="dd/mm/yyyy" if j == 2 else None)
        reg.row_dimensions[i].height = 42
    ws2 = feuille(wb, "Bilan", "Bilan", [32, 14, 14, 14, 14, 14], paysage=True)
    entete(ws2, 4, ["Catégorie", *GRAVITES[1:], "Total"])
    for k, c in enumerate(CATEGORIES, 5):
        mettre(ws2, f"A{k}", c, G, cadre=True)
        for j in range(2, 6):
            mettre(ws2, f"{L(j)}{k}", f"=COUNTIFS(Registre!$D$6:$D$105,$A{k},Registre!$E$6:$E$105,{L(j)}$4)", cadre=True, fmt="0")
        mettre(ws2, f"F{k}", f"=SUM(B{k}:E{k})", G, cadre=True, fmt="0")
    t = 5 + len(CATEGORIES)
    mettre(ws2, f"A{t}", "Total", G, CLAIR, True)
    for j in range(2, 7):
        mettre(ws2, f"{L(j)}{t}", f"=SUM({L(j)}5:{L(j)}{t - 1})", G, CLAIR, True, "0")
    mettre(ws2, f"A{t + 2}", "Encore ouvertes", G), mettre(ws2, f"B{t + 2}", '=COUNTIF(Registre!$M$6:$M$105,"Ouverte")+COUNTIF(Registre!$M$6:$M$105,"Confirmée")', G, fmt="0")
    for q, i in zip(CATEGORIES, range(4, 14), strict=True):
        mettre(ws2, f"H{i}", q, Font(name="Arial", size=9, color="5B6B78"))
    ws2.column_dimensions["H"].hidden = True
    liste(reg, "=Bilan!$H$4:$H$13", "D6:D105"), liste(reg, GRAVITES[1:], "E6:E105"), liste(reg, STATUTS, "M6:M105")
    reg.freeze_panes, reg.auto_filter.ref = "D5", "A4:N105"
    co = feuille(wb, "Déjà connues", "Anomalies et limites déjà connues de l'auteur", [12, 22, 12, 70, 60], paysage=True)
    entete(co, 4, ["Repère", "Catégorie", "Gravité", "Description", "Suite"])
    for i, li in enumerate(connues, 5):
        for j, v in enumerate(li, 1):
            mettre(co, f"{L(j)}{i}", v, G if j == 1 else N, cadre=True)
        co.row_dimensions[i].height = max(hauteur(li[3], 70), hauteur(li[4], 60))
    co.freeze_panes = "A5"
    wb.save(sortie)


# ------------------------------------------------------------------ maturité


def maturite(sortie: Path, source: Path) -> None:
    L_ = list(csv.reader(source.open(encoding="utf-8"), delimiter=";"))
    wb = Workbook()
    ws = feuille(wb, "Matrice", "Matrice de maturité des fonctions", [13, 34, 18, 22, 22, 26, 26, 38, 13, 18, 32], paysage=True)
    entete(ws, 4, L_[0])
    ws.row_dimensions[4].height = 30
    fonds = {"Évaluable": "DCEBE0", "Évaluable avec réserves": "FBF0CF", "Étude seulement": "F7D9CC", "Indisponible": "E3E7EA"}
    for i, li in enumerate(L_[1:], 5):
        for j, v in enumerate(li, 1):
            mettre(ws, f"{L(j)}{i}", v, G if j == 2 or v.startswith("INTERDIT") else N, PatternFill("solid", fgColor=fonds[v]) if j == 10 else None, True)
        ws.row_dimensions[i].height = max(hauteur(v, w) for v, w in zip(li, (13, 34, 18, 22, 22, 26, 26, 38, 13, 18, 32), strict=True))
    f = 3 + len(L_)
    ws.freeze_panes, ws.auto_filter.ref = "C5", f"A4:K{f}"
    b = feuille(wb, "Lecture", "Lire la matrice", [40, 82, 14])
    r = 4
    for titre, xs in (("Niveau de preuve : cinq niveaux, à ne pas confondre", (("Implémenté", "Le code est présent"), ("Testé automatiquement", "Des essais écrits par l'auteur l'exécutent"), ("Vérifié manuellement par l'auteur", "Calcul indépendant du code, fait par l'auteur"),
                                                                             ("Comparé à une référence externe", "Exemple publié ou autre logiciel, nommé ; comparaison faite par l'auteur"), ("Validé indépendamment", "Relu par un ingénieur extérieur. AUCUNE FONCTION À CE JOUR"))),
                      ("Niveau de maturité", (("Évaluable", "Prête à être éprouvée dans son domaine"), ("Évaluable avec réserves", "Domaine étroit, ou donnée à votre charge"), ("Étude seulement", "Hors norme, ou jamais essayée en conditions réelles"), ("Indisponible", "Non programmée")))):
        entete(b, r, [titre, "Sens", "Fonctions"])
        col = "E" if "preuve" in titre else "J"
        for a, s in xs:
            r += 1
            mettre(b, f"A{r}", a, G, cadre=True), mettre(b, f"B{r}", s, cadre=True), mettre(b, f"C{r}", f'=COUNTIF(Matrice!${col}$5:${col}${f},A{r}&"{"*" if col == "E" else ""}")', cadre=True, fmt="0")
        r += 2
    lignes_simples(b, r, ["Aucun niveau de cette matrice n'autorise un dimensionnement réel."], "B", 118)
    wb.save(sortie)


# ------------------------------------------------------------------ poste


def poste(sortie: Path, controles: list[dict]) -> None:
    wb = Workbook()
    ws = feuille(wb, "Lisez-moi", "Essais sur ordinateurs physiques", [110])
    lignes_simples(ws, 4, ["Une feuille par ordinateur : « Poste 1 » à « Poste 3 ». Cellules jaunes : à remplir.", "Visez au moins : un Windows 10 et un Windows 11, un processeur Intel et un AMD, une carte graphique intégrée et une dédiée.",
                           "Un essai non fait reste « Non fait ». N'annoncez une compatibilité que pour le poste réellement essayé.", "La feuille « Machines virtuelles » donne ce que l'auteur a fait. CE N'EST PAS un essai sur ordinateur physique."], "A", 108)
    essais = [("Installation", "Empreinte SHA-256 contrôlée", "b1f3be8b…30c04b6"), ("Installation", "Alerte de Windows et de l'antivirus", "« Éditeur inconnu » attendu ; autre alerte à noter"), ("Installation", "Installation sans droit d'administrateur", "Réussie"), ("Démarrage", "Premier lancement, durée", "Fenêtre ouverte"),
              ("Démarrage", "Textes lisibles, rien de coupé, à la mise à l'échelle du poste", "Lisible"), ("Auto-contrôle", "CalculCharpentes.exe --essai rapport.txt", "Toutes les lignes « OK »"), ("Auto-contrôle", "Le même, réseau coupé", "Toutes les lignes « OK »"),
              ("Projets", "Créer un projet et le portique de la prise en main", "Enregistré"), ("Projets", "Fermer, rouvrir", "Modèle identique"), ("Projets", "Exporter, importer sur un autre poste", "Modèle identique"), ("Calculs", "Cas B02 : réactions et αcr", "Mêmes valeurs que sur un autre poste"),
              ("Calculs", "Cas B04, second ordre", "Idem"), ("Affichage", "Maquette 3D : rotation, zoom, sélection", "Fluide, sans défaut"), ("Affichage", "Deux écrans, changement de résolution", "Fenêtre correcte"), ("Rapports", "Note PDF et classeur Excel, ouverts sur le poste", "Complets, lisibles"),
              ("Exports", "IFC, STEP, DXF, ouverts dans votre CAO", "Lisibles"), ("Performance", "Conception automatique d'un petit hall, durée", "Une à cinq minutes"), ("Arrêt", "Programme arrêté de force pendant un calcul, puis relancé", "Projet intact"),
              ("Désinstallation", "Programme retiré, projets conservés", "Réussie"), ("Désinstallation", "Réinstallation : projets retrouvés", "Réussie")]
    for k in (1, 2, 3):
        ws = feuille(wb, f"Poste {k}", f"Poste {k}", [18, 52, 36, 16, 14, 44], paysage=True)
        r = 4
        for n in ("Type : ordinateur physique ou machine virtuelle", "Windows : édition, version, build", "Processeur", "Mémoire vive", "Carte graphique et pilote", "Écran : résolution, mise à l'échelle", "Disque : type, place libre", "Antivirus", "Évaluateur, date"):
            ws.merge_cells(f"A{r}:B{r}"), ws.merge_cells(f"C{r}:F{r}")
            mettre(ws, f"A{r}", n, G, CLAIR, True), mettre(ws, f"C{r}", None, fond=SAISIE, cadre=True)
            r += 1
        liste(ws, ["Ordinateur physique", "Machine virtuelle"], "C4")
        r += 1
        entete(ws, r, ["Étape", "Essai", "Attendu", "Résultat", "Durée", "Remarques, N° d'anomalie"])
        d = r + 1
        for a, b, c in essais:
            r += 1
            for q, v in zip("ABC", (a, b, c), strict=True):
                mettre(ws, f"{q}{r}", v, cadre=True)
            mettre(ws, f"D{r}", "Non fait", fond=SAISIE, cadre=True), mettre(ws, f"E{r}", None, fond=SAISIE, cadre=True), mettre(ws, f"F{r}", None, fond=SAISIE, cadre=True)
            ws.row_dimensions[r].height = max(hauteur(b, 52), hauteur(c, 36))
        liste(ws, ["Non fait", "Réussi", "Échoué", "Réussi avec réserve"], f"D{d}:D{r}")
        mettre(ws, f"A{r + 2}", "Réussis", G), mettre(ws, f"B{r + 2}", f'=COUNTIF(D{d}:D{r},"Réussi*")&" sur "&ROWS(D{d}:D{r})', G)
        mettre(ws, f"A{r + 3}", "Échoués", G), mettre(ws, f"B{r + 3}", f'=COUNTIF(D{d}:D{r},"Échoué")', G, fmt="0")
        mettre(ws, f"A{r + 4}", "Non faits", G), mettre(ws, f"B{r + 4}", f'=COUNTIF(D{d}:D{r},"Non fait")', G, fmt="0")
    for k, x in enumerate(controles, 1):
        p = x["poste"]
        ws = feuille(wb, f"Machine virtuelle {k}", f"Machine virtuelle : {p['windows']}, {p['processeur']}", [14, 120], paysage=True)
        r = lignes_simples(ws, 4, [f"Fait par l'auteur sur {p['machine']}, essai n° {x['essai GitHub']}, {x['fait le (UTC)'][:19].replace('T', ' ')} UTC. CE N'EST PAS UN ORDINATEUR PHYSIQUE.",
                                   *(["Processeur ARM : le logiciel, compilé pour x64, y passe par l'émulation de Windows."] if "ARM" in p["processeur"] else [])], "B", 130)
        entete(ws, r + 1, ["Résultat", "Contrôle"])
        for i, (ok, quoi) in enumerate(x["contrôles"], r + 2):
            mettre(ws, f"A{i}", "Réussi" if ok else "ÉCHOUÉ", G, cadre=True), mettre(ws, f"B{i}", quoi, cadre=True)
            ws.row_dimensions[i].height = hauteur(quoi, 120)
    wb.save(sortie)


# ------------------------------------------------------------------ sous pli


def sous_pli(sortie: Path, cas: list[dict]) -> None:
    wb = Workbook()
    ws = feuille(wb, "Réponses", "SOUS PLI : réponses du logiciel, à ouvrir en dernier", [8, 50, 66, 10, 16], paysage=True)
    lignes_simples(ws, 3, ["Calculées par l'auteur avec le code livré. Elles disent si votre installation répond comme la sienne, NON si la réponse est juste."], "E", 145)
    entete(ws, 5, ["Cas", "Objet", "Grandeur ou état", "Unité", "Réponse"])
    i = 6
    for x in cas:
        for q, v in x["logiciel"]["états"].items():
            for col, t in zip("ABCDE", (x["fiche"]["code"], x["fiche"]["titre"], f"État, {q.lower()}", "", v), strict=True):
                mettre(ws, f"{col}{i}", t, G if col == "E" else N, cadre=True)
            ws.row_dimensions[i].height = hauteur(x["fiche"]["titre"], 50)
            i += 1
        for nom, u, v in x["logiciel"]["grandeurs"]:
            for col, t in zip("ABCDE", (x["fiche"]["code"], x["fiche"]["titre"], nom, u, "non calculé" if v is None else v), strict=True):
                mettre(ws, f"{col}{i}", t, cadre=True, fmt="#,##0.000" if col == "E" else None)
            ws.row_dimensions[i].height = max(hauteur(x["fiche"]["titre"], 50), hauteur(nom, 66))
            i += 1
    ws.freeze_panes, ws.auto_filter.ref = "A6", f"A5:E{i - 1}"
    wb.save(sortie)
