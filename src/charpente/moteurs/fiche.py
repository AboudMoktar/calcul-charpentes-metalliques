"""Fiche technique d'un moteur, écrite dans le dossier confidentiel du poste. Elle contient les formules."""

from __future__ import annotations

from html import escape
from pathlib import Path

from . import formules as fx
from .classeur import cle_depuis_adresse
from .concordance import RapportConcordance
from .contrat import Moteur
from .paquet import Paquet


def _tab(tete, lignes):
    e = lambda x: escape("" if x is None else str(x))  # noqa: E731
    return ("<table><tr>" + "".join(f"<th>{e(c)}</th>" for c in tete) + "</tr>"
            + "".join("<tr>" + "".join(f"<td>{e(c)}</td>" for c in li) + "</tr>" for li in lignes) + "</table>")


def ecrire(cible: Path, p: Paquet, moteur: Moteur, r: RapportConcordance | None = None) -> Path:
    m = p.metadonnees
    formules = [(a, v) for a, v in p.cellules.items() if isinstance(v, str) and v.startswith("=") and len(v) > 1]
    constantes = [(a, v) for a, v in p.cellules.items() if (a, v) not in formules]
    fct: dict[str, int] = {}
    deps = []
    for a, v in formules:
        arbre = fx.analyser(v, cle_depuis_adresse(a)[0])
        for n in fx.fonctions_utilisees(arbre):
            fct[n] = fct.get(n, 0) + 1
        lus = {f"{x[1]}!{fx.col_lettres(x[3])}{x[2]}" + ("" if x[2:4] == x[4:6] else f":{fx.col_lettres(x[5])}{x[4]}")
               for x in fx.references(arbre, {k: w for k, w in p.noms.items()}, cle_depuis_adresse(a)[0])}
        deps.append((a, v, ", ".join(sorted(lus))))
    feuilles = sorted({cle_depuis_adresse(a)[0] for a in p.cellules} | {cle_depuis_adresse(e.cellule)[0] for e in p.entrees if e.cellule})
    h = [f"<h1>Fiche technique {m.identifiant} — {escape(m.nom)}</h1><p class='c'>CONFIDENTIEL. Document local, à ne pas transmettre.</p>",
         _tab(["Rubrique", "Contenu"], [
             ("Version", m.version), ("Statut", moteur.statut.value), ("Catégorie", m.categorie), ("Description", m.description),
             ("Normes appliquées", ", ".join(m.normes)), ("Domaine de validité", m.domaine_validite),
             ("Vérifications non traitées", ", ".join(m.non_couvert)), ("Feuilles utilisées", ", ".join(feuilles)),
             ("Empreinte du classeur source", p.source_empreinte), ("Empreinte du moteur", p.empreinte()),
             ("Intégré par", f"{p.integre_par or '—'} le {p.cree_le:%d/%m/%Y %H:%M}"),
             ("Fonctions Excel utilisées", ", ".join(f"{k} ({n})" for k, n in sorted(fct.items())))]),
         "<h2>Entrées</h2>", _tab(["Code", "Libellé", "Cellule", "Unité", "Rôle", "Liaison", "Minimum", "Maximum", "Choix"], [
             (e.spec.code, e.spec.libelle, e.cellule, e.spec.unite, e.spec.role, e.spec.source or "Saisie", e.spec.minimum, e.spec.maximum,
              ", ".join(e.spec.choix)) for e in p.entrees]),
         "<h2>Sorties</h2>", _tab(["Code", "Libellé", "Cellule", "Unité", "Nature", "Seuil", "Satisfait si", "Portée", "Référence"], [
             (s.spec.code, s.spec.libelle, s.cellule, s.spec.unite, s.spec.nature, s.spec.seuil, ", ".join(s.spec.valeurs_ok), s.spec.portee,
              s.spec.reference) for s in p.sorties])]
    if r:
        h += ["<h2>Concordance avec Excel</h2>", f"<p>{r.nb_cas} cas, {r.nb_comparaisons} comparaisons, {len(r.refus)} hors tolérance, "
              f"écart relatif maximal {r.ecart_max:.2e}.</p>"]
        if r.refus:
            h.append(_tab(["Cas", "Grandeur", "Excel", "Logiciel", "Écart relatif"], [(e.cas, e.libelle, e.excel, e.logiciel, e.ecart_relatif) for e in r.refus]))
    h += ["<h2>Formules et dépendances</h2>", _tab(["Cellule", "Formule", "Cellules lues"], deps),
          "<h2>Constantes et données fixes</h2>", _tab(["Cellule", "Valeur"], constantes)]
    if p.code_python:
        h += ["<h2>Code local</h2>", f"<pre>{escape(p.code_python)}</pre>"]
    css = ("body{font:13px 'Segoe UI',sans-serif;color:#1D2A35;margin:32px;max-width:1200px}table{border-collapse:collapse;width:100%;margin:8px 0 20px}"
           "td,th{border:1px solid #D3DADF;padding:4px 7px;text-align:left;vertical-align:top;word-break:break-word}th{background:#F3F6F8}.c{color:#A8261C;font-weight:600}")
    cible.write_text(f"<!DOCTYPE html><html lang='fr'><meta charset='utf-8'><title>{m.identifiant}</title><style>{css}</style>{''.join(h)}</html>", "utf-8")
    return cible
