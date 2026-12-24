"""Exports Excel et CSV."""

from __future__ import annotations

import csv
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .donnees import REVUE, DonneesRapport

LIBELLE_ETAT = {"satisfait": "Satisfait", "non_satisfait": "NON SATISFAIT", "non_evalue": "Non évalué"}


def _sur(v):
    """Un texte importé ne doit jamais devenir une formule active dans l'export."""
    if isinstance(v, bool):
        return "Oui" if v else "Non"
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@") and len(v) > 1:
        return "'" + v
    return v


def tables(d: DonneesRapport) -> dict[str, tuple[list[str], list[list]]]:
    p = d.projet
    res = d.resultats
    return {
        "Synthèse": (["Rubrique", "Contenu"],
                     [["Référence", p.reference], ["Désignation", p.designation], ["Client", p.client],
                      ["Localisation", p.localisation], ["Responsable", p.responsable], ["Structure", p.statique],
                      ["Normes", ", ".join(f"{n.norme.code} ({n.norme.edition})" for n in p.normes)]]
                     + [["Constat", x] for x in d.conclusion] + [["Réserve", REVUE]]),
        "Hypothèses": (["Code", "Libellé", "Catégorie", "Valeur", "Unité", "Norme", "Origine"],
                       [[h.code, h.libelle, h.categorie, h.valeur["v"], h.unite, h.norme_code or "", h.origine] for h in p.hypotheses]),
        "Éléments": (["Repère", "Nature", "Fonction", "Configuration", "Sollicitations", "Profilé", "Matériau", "Longueur",
                      "Unité", "Quantité", "Données validées", "Source"],
                     [[e.repere, e.nature, e.fonction, e.configuration, ", ".join(e.sollicitations or []),
                       e.profil.designation if e.profil else "", e.materiau.designation if e.materiau else "", e.longueur,
                       e.longueur_unite, e.quantite, e.valide, e.source] for e in d.elements]),
        "Données d'entrée": (["Repère", "Moteur", "Version", "Donnée", "Valeur", "Unité", "Origine"],
                             [[r.execution.element_repere, r.resultat.moteur_id, r.resultat.moteur_version,
                               r.resultat.libelles.get(k, k), g.valeur, g.unite, g.origine]
                              for r in res for k, g in r.resultat.entrees.items()]),
        "Résultats": (["Repère", "Moteur", "Version", "Niveau", "Mode", "À jour", "Date", "Résultat", "Valeur", "Unité"],
                      [[r.execution.element_repere, r.resultat.moteur_id, r.resultat.moteur_version, r.niveau_affiche,
                        r.resultat.mode.value, {True: "Oui", False: "NON", None: "Élément supprimé"}[r.a_jour],
                        r.execution.date, x[0], x[1], x[2]]
                       for r in res for x in ([[r.resultat.libelles.get(k, k), g.valeur, g.unite]
                                               for k, g in r.resultat.sorties.items()]
                                              or [[" ".join(r.resultat.messages) or "—", None, ""]])]),
        "Vérifications": (["Repère", "Moteur", "Vérification", "État", "Détail", "Portée", "Référence", "Non traité par le moteur"],
                          [[r.execution.element_repere, r.resultat.moteur_id, c.libelle, LIBELLE_ETAT[c.etat], c.detail, c.portee,
                            c.reference, ", ".join(r.resultat.non_couvert)] for r in res for c in r.resultat.controles]),
        "Métré": (["Profilé", "Quantité", "Longueur totale (m)", "Masse (kg)"],
                  [[a, q, lg, m if m is not None else "Masse linéique inconnue"] for a, q, lg, m in d.metres]),
    }


def excel(feuilles: dict, cible: Path) -> Path:
    wb = Workbook()
    wb.remove(wb.active)
    for nom, (tete, lignes) in feuilles.items():
        ws = wb.create_sheet(nom[:31])
        ws.append(tete)
        for li in lignes:
            ws.append([_sur(v) for v in li])
        for c in ws[1]:
            c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="4C6070")
        ws.freeze_panes = "A2"
        if lignes:
            ws.auto_filter.ref = ws.dimensions
        for i in range(1, len(tete) + 1):
            w = max([len(str(tete[i - 1]))] + [len(str(li[i - 1] or "")) for li in lignes])
            ws.column_dimensions[get_column_letter(i)].width = min(70, max(11, w + 3))
        for ligne in ws.iter_rows(min_row=2):
            for c in ligne:
                c.alignment = Alignment(vertical="top", wrap_text=isinstance(c.value, str) and len(c.value) > 60)
                if hasattr(c.value, "year"):
                    c.number_format = "dd/mm/yyyy hh:mm"
    cible = Path(cible)
    cible.parent.mkdir(parents=True, exist_ok=True)
    wb.save(cible)
    return cible


def fichier_csv(tete: list[str], lignes: list[list], cible: Path) -> Path:
    """CSV lisible par un Excel français : point-virgule, virgule décimale, UTF-8 avec BOM."""
    def f(v):
        if isinstance(v, bool) or v is None:
            return "" if v is None else _sur(v)
        return repr(float(v)).replace(".", ",") if isinstance(v, float) else _sur(v)

    cible = Path(cible)
    cible.parent.mkdir(parents=True, exist_ok=True)
    with open(cible, "w", newline="", encoding="utf-8-sig") as h:
        w = csv.writer(h, delimiter=";")
        w.writerow(tete)
        w.writerows([[f(v) for v in li] for li in lignes])
    return cible
