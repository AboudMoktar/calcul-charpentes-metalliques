"""Exports Excel et CSV."""

from __future__ import annotations

import csv
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from ..structure.resultats import UNITE_EFFORT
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
    t = {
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
    return t | _structure(d)


def _structure(d: DonneesRapport) -> dict:
    m, r = d.modele, d.analyse
    if m is None:
        return {}
    ap = {a.point: a.texte for a in m.appuis}
    t = {"Points": (["Point", "X (m)", "Y (m)", "Z (m)", "Mouvements bloqués"], [[p.id, p.x, p.y, p.z, ap.get(p.id, "")] for p in m.points]),
         "Barres": (["Barre", "Origine", "Extrémité", "Longueur (m)", "Profilé", "Matériau", "Nature", "Rotation (°)", "Libre à l'origine", "Libre à l'extrémité", "Raideurs saisies (kN.m/rad)"],
                    [[b.id, b.i, b.j, m.longueur(b), b.profil, b.materiau, b.nature, b.angle, ", ".join(b.relache_i), ", ".join(b.relache_j),
                      " ; ".join(f"{o} {k} {v:g}" for o, d in (("origine", b.raideur_i), ("extrémité", b.raideur_j)) for k, v in d.items())] for b in m.barres]),
         "Charges": (["Cas", "Sur", "Genre", "Repère", "Direction", "Valeur", "Valeur fin", "Début (m)", "Fin (m)", "Unité"],
                     [[c.cas, c.barre, c.genre, c.repere, c.direction, c.q1, c.q2, c.a, c.b, {"repartie": "kN/m", "ponctuelle": "kN", "moment": "kN.m", "thermique": "°C"}[c.genre]]
                      for c in m.charges_effectives] + [[c.cas, c.point, "point", "global", k, v, None, None, None, "kN" if k[0] == "f" else "kN.m"]
                                                    for c in m.charges_points for k, v in zip(("fx", "fy", "fz", "mx", "my", "mz"), c.vecteur, strict=True) if v]
                     + [[c.cas, c.point, "déplacement imposé", "global", k, v, None, None, None, "mm" if k[0] == "d" else "mrad"]
                        for c in m.deplacements_imposes for k, v in zip(("dx", "dy", "dz", "rx", "ry", "rz"), c.vecteur, strict=True) if v]),
         **({"Surfaces de charge": (["Surface", "Barres", "Report", "Cas", "Charge", "Valeur (kN/m²)", "Direction", "Projetée", "Origine"],
                                    [[s.id, ", ".join(s.barres), "Une direction" if s.report == "une" else "Deux directions", c.cas, c.libelle, c.q, c.direction, "Oui" if c.projete else "", c.origine] for s in m.surfaces for c in s.charges])} if m.surfaces else {}),
         **({"Panneaux": (["Panneau", "Coins", "Épaisseur (mm)", "Matériau", "Maille (m)", "Côtés tenus"], [[p.id, ", ".join(p.points), p.epaisseur, p.materiau, p.maille or None, " ; ".join(f"{k} : {', '.join(v)}" for k, v in p.appuis.items())] for p in m.panneaux]),
             "Charges des panneaux": (["Cas", "Panneau", "Direction", "Valeur (kN/m²)", "Projetée"], [[c.cas, c.panneau, c.direction, c.q, "Oui" if c.projete else ""] for c in m.charges_panneaux])} if m.panneaux else {}),
         "Combinaisons": (["Combinaison", "Type", "Cas", "Coefficient", "Origine"], [[c.id, c.type, k, v, c.origine] for c in m.combinaisons for k, v in c.facteurs.items()])}
    t |= {f"Maquette - {k}": v for k, v in d.nomenclatures.items() if v[1]}
    if d.bilan is not None:
        t["Qualification"] = (["Sujet", "Statut", "Détail"], [list(x) for x in d.bilan.lignes])
    if r is None or d.analyse_etat != "à jour":
        t["Analyse"] = (["État"], [[f"Analyse {d.analyse_etat} : aucun effort exporté."]])
        return t
    lignes, reac = [], []
    for type_, sources in (("ELU", r.sources("ELU")), ("ELS", r.sources("ELS")), ("Cas", r.cas_reels)):
        for b, env in (r.enveloppes(sources) if sources else {}).items():
            for k, (lo, hi) in env.items():
                lignes.append([b, type_, k, UNITE_EFFORT[k], lo.valeur, lo.source, lo.x, hi.valeur, hi.source, hi.x])
            if type_ == "ELS":
                for k, e in r.fleches(b, sources).items():
                    lignes.append([b, type_, k, "mm", e.valeur * 1000, e.source, e.x, None, "", None])
    for s in r.sources():
        R = r.reactions_noeuds(s)
        reac += [[s, p, *(float(x) for x in R[k])] for k, p in enumerate(r.points) if p in ap]
    t["Efforts"] = (["Barre", "Enveloppe", "Effort", "Unité", "Minimum", "Combinaison min", "x min (m)", "Maximum", "Combinaison max", "x max (m)"], lignes)
    v = d.verifications
    if v:
        t["Eurocode 3"] = (["Barre", "Profilé", "État", "Classe", "Contrôle", "Article", "Taux", "Combinaison", "x (m)", "Formule", "Valeurs", "Motif"],
                           [[x.barre, x.profil, x.etat, x.classe or None, c.libelle, c.article, c.taux, c.source, None if c.x is None else c.x / 1000, c.formule,
                             " ; ".join(f"{k} = {a:.6g} {u}" for k, (a, u) in c.valeurs.items()), c.remarque] for x in v.values() for c in x.controles]
                           + [[x.barre, x.profil, x.etat, None, "", "", None, "", None, "", "", x.motif] for x in v.values() if not x.controles])
    if d.assemblages:
        t["Assemblages"] = (["Assemblage", "Type", "État", "Contrôle", "Article", "Taux", "Combinaison", "Formule", "Valeurs", "Motif"],
                            [[x.id, x.type, x.etat, c.libelle, c.article, None if c.taux is None or c.taux == float("inf") else c.taux, c.source, c.formule,
                              " ; ".join(f"{k} = {a:.6g} {u}" for k, (a, u) in c.valeurs.items()), c.remarque] for x in d.assemblages.values() for c in x.controles]
                            + [[x.id, x.type, x.etat, "", "", None, "", "", "", x.motif] for x in d.assemblages.values() if not x.controles])
    if d.fondations:
        t["Fondations"] = (["Fondation", "Dimensions", "État", "Contrôle", "Article", "Taux", "Appui et combinaison", "Formule", "Valeurs", "Motif"],
                           [[x.id, f"{f.Bx:g} × {f.By:g} × {f.h:g} m", x.etat, c.libelle, c.article, None if c.taux is None or c.taux == float("inf") else c.taux, c.source, c.formule,
                             " ; ".join(f"{k} = {a:.6g} {u}" for k, (a, u) in c.valeurs.items()), c.remarque]
                            for f in d.modele.fondations for x in [d.fondations[f.id]] for c in x.controles or []]
                           + [[x.id, "", x.etat, "", "", None, "", "", "", x.motif] for x in d.fondations.values() if not x.controles])
    t["Réactions"] = (["Combinaison", "Point", "Rx (kN)", "Ry (kN)", "Rz (kN)", "Mx (kN.m)", "My (kN.m)", "Mz (kN.m)"], reac)
    t["Analyse"] = (["Rubrique", "Contenu"], [["Solveur", r.solveur], ["Révision du modèle", d.analyse_info.revision], *([k, v] for k, v in r.qualite.items()),
                                              *(["Hypothèse", h] for h in r.hypotheses), *(["Non traité", x] for x in r.non_traite),
                                              *(["Avertissement", x] for x in r.avertissements)])
    return t


LIGNES_FEUILLE = 1_000_000  # une feuille Excel en admet 1 048 576
ALLEGE = 20_000  # lignes au-delà desquelles le classeur est écrit au fil de l'eau


def _excel_allege(feuilles: dict, cible: Path) -> Path:
    """Très grands tableaux : lignes écrites au fil de l'eau, sans mise en forme des cellules, et suite sur une autre feuille quand une feuille est pleine. Aucune ligne n'est perdue."""
    from openpyxl.cell import WriteOnlyCell

    wb = Workbook(write_only=True)
    for nom, (tete, lignes) in feuilles.items():
        for part in range(0, max(1, len(lignes)), LIGNES_FEUILLE):
            morceau = lignes[part:part + LIGNES_FEUILLE]
            suite = f" ({part // LIGNES_FEUILLE + 1})" if part else ""
            ws = wb.create_sheet(nom[:31 - len(suite)] + suite)
            ws.freeze_panes = "A2"
            for i in range(len(tete)):
                w = max([len(str(tete[i])), *(len(str(li[i] or "")) for li in morceau[:300])])
                ws.column_dimensions[get_column_letter(i + 1)].width = min(70, max(11, w + 3))
            titres = [WriteOnlyCell(ws, x) for x in tete]
            for c in titres:
                c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="4C6070")
            ws.append(titres)
            for li in morceau:
                ws.append([_sur(v) for v in li])
            if morceau:
                ws.auto_filter.ref = f"A1:{get_column_letter(len(tete))}{len(morceau) + 1}"
    cible = Path(cible)
    cible.parent.mkdir(parents=True, exist_ok=True)
    wb.save(cible)
    return cible


def excel(feuilles: dict, cible: Path) -> Path:
    if sum(len(x[1]) for x in feuilles.values()) > ALLEGE:
        return _excel_allege(feuilles, cible)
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
