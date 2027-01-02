"""Rapport PDF : page de garde, hypothèses, éléments, résultats détaillés, réserves, conclusion."""

from __future__ import annotations

import itertools
from datetime import datetime
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (BaseDocTemplate, Frame, KeepTogether, NextPageTemplate, PageBreak, PageTemplate, Paragraph,
                                Spacer, Table, TableStyle)

from .. import NOM_APPLICATION, __version__
from ..domaine.statuts import ModeCalcul, NiveauResultat
from ..paths import ressource
from .donnees import INEXPLOITABLES, REVUE, DonneesRapport, grandeur_fr, nombre_fr

ENCRE, ACIER, FILET, FOND = (colors.HexColor(c) for c in ("#1D2A35", "#4C6070", "#C9D2D9", "#F3F6F8"))
MINIUM, VERT, AMBRE = (colors.HexColor(c) for c in ("#B5421B", "#2B6E4F", "#8A5A00"))
ETATS = {"satisfait": ("Satisfait", VERT), "non_satisfait": ("NON SATISFAIT", MINIUM), "non_evalue": ("Non évalué", AMBRE)}


def _polices():
    if "Corps" not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont("Corps", str(ressource("DejaVuSans.ttf"))))
        pdfmetrics.registerFont(TTFont("Corps-Gras", str(ressource("DejaVuSans-Bold.ttf"))))
        pdfmetrics.registerFontFamily("Corps", normal="Corps", bold="Corps-Gras", italic="Corps", boldItalic="Corps-Gras")


def _styles():
    b = ParagraphStyle("b", fontName="Corps", fontSize=9, leading=13, textColor=ENCRE, alignment=TA_LEFT)
    return {
        "b": b, "p": ParagraphStyle("p", parent=b, fontSize=8, leading=11),
        "h1": ParagraphStyle("h1", parent=b, fontName="Corps-Gras", fontSize=14, leading=19, spaceBefore=14, spaceAfter=6, keepWithNext=1),
        "h2": ParagraphStyle("h2", parent=b, fontName="Corps-Gras", fontSize=10.5, leading=14, spaceBefore=10, spaceAfter=4, keepWithNext=1),
        "titre": ParagraphStyle("t", parent=b, fontName="Corps-Gras", fontSize=24, leading=31),
        "alerte": ParagraphStyle("a", parent=b, textColor=MINIUM),
        "tete": ParagraphStyle("te", parent=b, fontName="Corps-Gras", fontSize=8, leading=11, textColor=colors.white),
    }


def _tableau(entetes, lignes, largeurs, st, styles_supp=()):
    P = lambda x, s: x if hasattr(x, "wrap") else Paragraph(escape(str(x)), s)  # noqa: E731
    t = Table([[P(x, st["tete"]) for x in entetes]] + [[P(x, st["p"]) for x in li] for li in lignes],
              colWidths=[x * mm for x in largeurs], repeatRows=1)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), ACIER), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                           ("LINEBELOW", (0, 1), (-1, -1), 0.4, FILET), ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, FOND]),
                           ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5), *styles_supp]))
    return t


LIGNES_PAGE = 58  # lignes d'un tableau d'annexe par morceau : une page A4


def _grand_tableau(entetes, lignes, largeurs):
    """Tableau d'annexe, sans limite de lignes : texte simple, en morceaux d'une page. Un paragraphe mis en forme par cellule prendrait des heures sur une grande structure."""
    from reportlab.pdfbase.pdfmetrics import stringWidth

    corps, police = 7, "Corps"
    connus: dict[tuple[str, int], str] = {}

    def rogner(x, c):
        t = str(x)
        if (t, c) not in connus:
            u, place = t, largeurs[c] * mm - 5
            while u and stringWidth(u, police, corps) > place:
                u = u[:-1]
            connus[t, c] = t if u == t else u[:-1] + "…"
        return connus[t, c]

    style = TableStyle([("FONT", (0, 0), (-1, -1), police, corps), ("FONT", (0, 0), (-1, 0), "Corps-Gras", corps), ("BACKGROUND", (0, 0), (-1, 0), ACIER), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("TEXTCOLOR", (0, 1), (-1, -1), ENCRE),
                        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, FOND]), ("TOPPADDING", (0, 0), (-1, -1), 1.2), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.8), ("LEFTPADDING", (0, 0), (-1, -1), 2.5), ("RIGHTPADDING", (0, 0), (-1, -1), 2.5)])
    r = []
    for k in range(0, len(lignes), LIGNES_PAGE):
        r.append(Table([entetes, *([rogner(x, c) for c, x in enumerate(li)] for li in lignes[k:k + LIGNES_PAGE])], colWidths=[x * mm for x in largeurs], rowHeights=[4.05 * mm] * (1 + len(lignes[k:k + LIGNES_PAGE])), style=style))
    return r


def _annexes(d, st, P, titre):
    """Rapport complet : toutes les lignes que les chapitres résument."""
    if not d.complet or not d.annexes:
        return []
    f = [PageBreak(), titre("Annexes : tableaux complets")]
    for nom, (tete, lignes, larg) in d.annexes.items():
        f += [P(f"{nom}, {len(lignes)} lignes", "h2"), *_grand_tableau(tete, lignes, larg), Spacer(1, 3 * mm)]
    return f


def generer(d: DonneesRapport, cible: Path, societe: str = "", auteur: str = "") -> Path:
    _polices()
    st, p, date = _styles(), d.projet, datetime.now()

    def pied(c, doc):
        c.saveState()
        c.setFont("Corps", 7.5)
        c.setFillColor(ACIER)
        c.setStrokeColor(FILET)
        c.line(18 * mm, 15 * mm, A4[0] - 18 * mm, 15 * mm)
        c.drawString(18 * mm, 10.5 * mm, f"{p.reference} — {date:%d/%m/%Y %H:%M} — {NOM_APPLICATION} {__version__}"[:95])
        c.drawRightString(A4[0] - 18 * mm, 10.5 * mm, f"Page {doc.page}")
        c.restoreState()

    def garde(c, doc):
        c.saveState()
        c.setFillColor(ENCRE)
        c.rect(0, A4[1] - 62 * mm, A4[0], 62 * mm, stroke=0, fill=1)
        c.setFillColor(MINIUM)
        c.rect(0, A4[1] - 64 * mm, A4[0], 2 * mm, stroke=0, fill=1)
        c.setFillColor(colors.white)
        c.setFont("Corps-Gras", 20)
        c.drawString(18 * mm, A4[1] - 34 * mm, "Note de calcul")
        c.setFont("Corps", 11)
        c.drawString(18 * mm, A4[1] - 44 * mm, "Charpente métallique")
        if societe:
            c.drawRightString(A4[0] - 18 * mm, A4[1] - 34 * mm, societe[:60])
        c.restoreState()
        pied(c, doc)

    cible = Path(cible)
    cible.parent.mkdir(parents=True, exist_ok=True)
    doc = BaseDocTemplate(str(cible), pagesize=A4, title=f"Note de calcul {p.reference}", author=auteur or NOM_APPLICATION,
                          leftMargin=18 * mm, rightMargin=18 * mm, topMargin=18 * mm, bottomMargin=20 * mm)
    larg = A4[0] - 36 * mm
    doc.addPageTemplates([
        PageTemplate("garde", [Frame(18 * mm, 20 * mm, larg, A4[1] - 95 * mm, 0, 0, 0, 0)], onPage=garde),
        PageTemplate("corps", [Frame(18 * mm, 20 * mm, larg, A4[1] - 38 * mm, 0, 0, 0, 0)], onPage=pied)])
    P = lambda t, s="b": Paragraph(escape(str(t)), st[s])  # noqa: E731
    numeros = itertools.count(1)
    titre = lambda t: P(f"{next(numeros)}. {t}", "h1")  # noqa: E731
    f = [NextPageTemplate("corps"), P(p.designation, "titre"), Spacer(1, 8 * mm)]
    ident = [("Référence", p.reference), ("Client", p.client), ("Localisation", p.localisation),
             ("Responsable", p.responsable), ("Créé le", f"{p.cree_le:%d/%m/%Y}"), ("Structure", p.statique),
             ("Rapport établi le", f"{date:%d/%m/%Y à %H:%M}" + (f" par {auteur}" if auteur else ""))]
    t = Table([[P(a, "p"), P(b or "Non renseigné")] for a, b in ident], colWidths=[42 * mm, larg - 42 * mm])
    t.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), 0.4, FILET), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                           ("LEFTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
    encadre = Table([[P(REVUE, "p")]], colWidths=[larg])
    encadre.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.8, MINIUM), ("LEFTPADDING", (0, 0), (-1, -1), 8),
                                 ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 7)]))
    f += [t, Spacer(1, 8 * mm), encadre, PageBreak()]

    f += [titre("Synthèse")] + [P("• " + x, "alerte" if any(m in x for m in ("NON SATISF", "SANS", "ESSAI", "périmé", "NON RÉALISÉE", "INCOMPLÈTE", "IMPOSSIBLE", "EXCLUES", "NON TRAITÉ", "PAS VÉRIFIÉS")) else "b")
                                     for x in d.conclusion]
    if p.description:
        f += [titre("Description de la structure"), P(p.description)]
    else:
        f += [titre("Description de la structure"), P("Aucune description renseignée.")]

    f += [titre("Normes et hypothèses")]
    if p.normes:
        f.append(_tableau(["Norme", "Intitulé", "Édition"], [(n.norme.code, n.norme.intitule, n.norme.edition) for n in p.normes],
                          [28, 100, 46], st))
    else:
        f.append(P("Aucune norme retenue dans le projet.", "alerte"))
    f += [P("Attention : " + a, "alerte") for a in d.alertes_normes] + [Spacer(1, 3 * mm)]
    if p.hypotheses:
        f.append(_tableau(["Hypothèse", "Valeur", "Norme", "Origine"],
                          [(f"{h.libelle} ({h.code})", nombre_fr(h.valeur["v"]) + ("" if h.unite == "-" else f" {h.unite}"),
                            h.norme_code or "—", h.origine) for h in p.hypotheses], [62, 32, 26, 54], st))
    else:
        f.append(P("Aucune hypothèse enregistrée."))

    f += _qualification(d, st, P, titre)
    f += _conception(d, st, P, titre)
    f += _structure(d, st, P, titre)
    f += _eurocode(d, st, P, titre)
    f += _assemblages(d, st, P, titre)
    f += _fondations(d, st, P, titre)
    f += _nomenclatures(d, st, P, titre)

    f += [titre("Éléments étudiés")]
    if d.elements:
        f.append(_tableau(["Repère", "Nature", "Profilé", "Matériau", "Longueur", "Qté", "Données"],
                          [(e.repere, e.nature or "—", e.profil.designation if e.profil else "—",
                            e.materiau.designation if e.materiau else "—",
                            "—" if e.longueur is None else f"{nombre_fr(e.longueur)} {e.longueur_unite}", e.quantite,
                            f"Validées par {e.valide_par}" if e.valide else "NON VALIDÉES") for e in d.elements],
                          [22, 28, 28, 24, 24, 12, 36], st))
        f += [P("Métré", "h2"), _tableau(["Profilé", "Quantité", "Longueur totale (m)", "Masse (kg)"],
                                         [(a, q, nombre_fr(lg), nombre_fr(m) if m is not None else "Masse linéique inconnue")
                                          for a, q, lg, m in d.metres], [62, 28, 42, 42], st)]
    else:
        f.append(P("Aucun élément défini."))

    f += [titre("Résultats et vérifications")]
    if not d.resultats:
        f.append(P("Aucun calcul réalisé.", "alerte"))
    for r in d.resultats:
        f += _resultat(r, st, P)

    sans = [e for e in d.elements if e.id not in {r.execution.element_id for r in d.resultats}]
    f += [titre("Vérifications non effectuées et réserves")]
    res = [f"{e.repere} : aucun calcul." for e in sans]
    res += [f"{e.repere} : {x}" for e in d.elements for x in d.problemes[e.id]]
    nc = sorted({x for r in d.resultats for x in r.resultat.non_couvert})
    res += [f"Non traité par les moteurs utilisés : {x}." for x in nc]
    f += [P("• " + x) for x in res] or [P("Aucune réserve automatique. La revue indépendante reste nécessaire.")]
    f += [titre("Conclusion")] + [P("• " + x) for x in d.conclusion] + [Spacer(1, 3 * mm), P(REVUE)]
    f += _annexes(d, st, P, titre)
    doc.build(f)
    return cible


def _conception(d, st, P, titre):
    """Origine du modèle quand le logiciel l'a proposé : programme, critères, cheminement et hypothèses."""
    c = getattr(d.modele, "conception", None) if d.modele else None
    if not c:
        return []
    f, n, p = [titre("Conception automatique")], nombre_fr, d.modele.programme or {}
    if c["empreinte"] != d.modele.empreinte_analyse():
        f.append(P("La structure a été modifiée depuis cette conception : ce chapitre décrit la solution d'origine, non le modèle actuel.", "alerte"))
    f += [P(f"Solution proposée par le logiciel (version {c['version']}, {c['date']}) à partir du programme saisi, {c['combinaisons']} combinaisons étudiées. " + ("" if not c["abouti"] else "Tous les contrôles programmés étaient satisfaits." if c.get("etat", "Contrôles satisfaits") == "Contrôles satisfaits" else f"Les contrôles calculés étaient satisfaits, mais {len(k)} barre(s) restaient INCOMPLÈTES ou PARTIELLES ({', '.join(k[:8])}{'…' if len(k) > 8 else ''})." if (k := c.get("barres_incompletes")) else "Barres satisfaites ; des assemblages reposaient sur une méthode PARTIELLE, hors norme." if c.get("etat") == "Partiel" else "Barres satisfaites ; des assemblages restaient INCOMPLETS.")),
          *([] if c["abouti"] else [P("Cette solution NE SATISFAIT PAS tous les contrôles.", "alerte")]), P("Une proposition calculée n'est pas une validation : la décision et la responsabilité restent celles de l'ingénieur.", "alerte")]
    if p:
        noms = (("usage", "Usage"), ("longueur", "Longueur (m)"), ("nefs", "Portées des nefs (m)"), ("hauteur", "Hauteur à l'égout (m)"), ("pente", "Pente (%)"), ("toiture", "Toiture"), ("ossature", "Ossature"), ("portiques", "Portiques"),
                ("pied", "Pieds de poteaux"), ("couverture", "Couverture (kN/m²)"), ("bardage", "Bardage (kN/m²)"), ("equipements", "Équipements (kN/m²)"), ("entretien", "Entretien (kN/m²)"), ("origine_charges", "Origine des charges"),
                ("vb", "Vent, vb (m/s)"), ("terrain", "Terrain"), ("sk", "Neige, sk (kN/m²)"), ("origine_site", "Origine de vb et sk"))
        ecrire = lambda v: " ; ".join(n(x) for x in v) if isinstance(v, list) else n(v) if isinstance(v, (int, float)) else str(v).replace("_", " ")  # noqa: E731
        f.append(_tableau(["Donnée du programme", "Valeur"], [(t, ecrire(p.get(k))) for k, t in noms if p.get(k) not in (None, "", 0.0)], [70, 104], st))
    f += [Spacer(1, 2 * mm), P("Profilés retenus", "h2"), _tableau(["Élément", "Profilé", "Masse (kg)", "Taux", "Barre", "Contrôle dominant"], [(a, b, n(m), "—" if t is None else n(t, 3), i, x) for a, b, m, t, i, x in c["profils"]], [38, 32, 22, 16, 18, 48], st),
          P("Critères d'ensemble", "h2"), _tableau(["Critère", "Taux", "Détail"], [(a, "—" if t is None else n(t, 3), x) for a, t, x in c["criteres"]], [66, 16, 92], st),
          P("Cheminement", "h2"), _tableau(["Étape", "Masse (kg)", "Bilan"], [(a, n(b), x) for a, b, x in c["etapes"]], [16, 24, 134], st), P("Hypothèses et limites", "h2")]
    return f + [P("• " + x, "alerte" if any(k in x for k in ("NON CONFIRMÉE", "non justifiés", "s'interpénètrent", "non contrôlées")) else "b") for x in c["notes"]]


def _ou(d) -> str:
    return "tableau complet en annexe" if d.complet else "voir le rapport complet ou l'export Excel"


def _structure(d, st, P, titre):
    """Modèle, charges, combinaisons et analyse. Les efforts ne sont imprimés que s'ils correspondent au modèle actuel."""
    m, r = d.modele, d.analyse
    if m is None:
        return []
    f = [titre("Modèle de structure et charges"),
         P(f"{len(m.points)} points, {len(m.barres)} barres, {len(m.appuis)} appuis. Analyse {'dans le plan XZ' if m.type_analyse == 'plan' else 'dans l’espace'}. "
           "Coordonnées en m, Z vers le haut.")]
    n = nombre_fr
    f += [P("Cas de charge", "h2"), _tableau(["Cas", "Nom", "Nature", "Poids propre", "Origine"],
                                             [(c.id, c.nom or "—", c.nature, "Oui" if c.poids_propre else "Non", c.origine or "Non renseignée") for c in m.cas], [20, 46, 28, 24, 56], st)]
    lignes = [(c.cas, c.barre, {"repartie": "Répartie", "ponctuelle": "Ponctuelle", "moment": "Moment", "thermique": "Température"}[c.genre],
               f"{c.direction.upper()} {({'global': 'global', 'local': 'local', 'projete': 'projeté'})[c.repere]}",
               n(c.q1) + (f" à {n(c.q2)}" if c.q2 is not None else "") + {"repartie": " kN/m", "ponctuelle": " kN", "moment": " kN.m", "thermique": " °C"}[c.genre]
               + (f" (de {n(c.a)} m" + (f" à {n(c.b)} m)" if c.b is not None else ")") if c.a or c.b is not None else "")) for c in m.charges_effectives]
    lignes += [(c.cas, c.point, "Sur un point", "global", " ; ".join(f"{k} {n(v)} {u}" for k, v, u in zip(
        ("Fx", "Fy", "Fz", "Mx", "My", "Mz"), c.vecteur, ["kN"] * 3 + ["kN.m"] * 3, strict=True) if v)) for c in m.charges_points]
    if lignes:
        f += [P("Charges", "h2"), _tableau(["Cas", "Sur", "Genre", "Direction", "Valeur"], lignes[:400], [20, 26, 30, 32, 66], st)]
        if len(lignes) > 400:
            d.annexes["Charges"] = (["Cas", "Sur", "Genre", "Direction", "Valeur"], lignes, [20, 30, 28, 30, 66])
            f.append(P(f"{len(lignes) - 400} autres charges : {_ou(d)}."))
    if m.surfaces:
        from ..structure.surfaces import reports

        f += [P("Surfaces de charge", "h2"), _tableau(["Surface", "Cas", "Charge", "Valeur (kN/m²)", "Aire (m²)", "Origine"], [
            (s.id, c.cas, c.libelle or "—", n(c.q) + (" projetée" if c.projete else "") + (", normale" if c.direction == "n" else f", {c.direction.upper()}"), n(round(reports(m, s)[1], 2)), c.origine or "Non renseignée") for s in m.surfaces for c in s.charges], [20, 18, 40, 36, 20, 40], st),
            P("Report sur les barres : une direction, moitié sur chacune des deux barres qui portent chaque bande ; deux directions, à la barre la plus proche. Les charges de barres ci-dessus comprennent celles des surfaces.", "p")]
    if m.panneaux:
        f += [P("Panneaux", "h2"), _tableau(["Panneau", "Coins", "Épaisseur (mm)", "Matériau", "Côtés tenus"], [(p.id, ", ".join(p.points), n(p.epaisseur), p.materiau, " ; ".join(f"{k} : {', '.join(x)}" for k, x in p.appuis.items()) or "—") for p in m.panneaux], [22, 62, 26, 26, 38], st)]
        if m.charges_panneaux:
            f.append(_tableau(["Cas", "Panneau", "Direction", "Valeur (kN/m²)"], [(c.cas, c.panneau, ("Normale" if c.direction == "n" else c.direction.upper()) + (" projetée" if c.projete else ""), n(c.q)) for c in m.charges_panneaux], [30, 40, 50, 54], st))
    if m.combinaisons:
        f += [P("Combinaisons", "h2"), _tableau(["Nom", "Type", "Coefficients", "Origine"], [
            (c.id, c.type, " + ".join(f"{n(v)} {k}" for k, v in c.facteurs.items()), c.origine) for c in m.combinaisons], [22, 16, 72, 64], st)]
    f.append(P("Analyse de structure", "h2"))
    if r is None or d.analyse_etat != "à jour":
        return [*f, P(f"Analyse {d.analyse_etat} : aucun effort n'est imprimé.", "alerte")]
    q = r.qualite
    f += [P(f"{r.solveur}, révision {d.analyse_info.revision} du modèle, {d.analyse_info.date:%d/%m/%Y %H:%M}. {q['noeuds']} nœuds, {q['troncons']} tronçons. "
            f"Écart d'équilibre {q['equilibre']:.0e} (admis 1e-06), conditionnement réciproque {q['rcond']:.0e}."),
          P("Hypothèses : " + " ; ".join(r.hypotheses) + ".", "p"), P("Non traité par l'analyse : " + ", ".join(r.non_traite) + ".", "alerte")]
    f += [P("Avertissement : " + a, "alerte" if a.startswith("αcr") else "p") for a in r.avertissements]
    c = r.complements
    if c.get("alpha_cr"):
        ordre = sorted(c["alpha_cr"].items(), key=lambda x: float("inf") if x[1] is None else x[1])  # la plus petite d'abord
        f += [P("Multiplicateurs critiques", "h2"), _tableau(["Combinaison", "αcr"], [(k, "Aucun flambement (traction)" if v is None else n(v, 4)) for k, v in ordre[:200]], [60, 60], st)]
        if len(ordre) > 200:
            f.append(P(f"Les 200 plus petites valeurs sur {len(ordre)}."))
    if c.get("stabilite"):
        ordre = sorted(c["stabilite"].items(), key=lambda x: float("inf") if x[1]["seuil"] is None else x[1]["seuil"])
        f += [P("Stabilité sous grands déplacements", "h2"), _tableau(["Combinaison", "Rigidité restante (%)", "Seuil d'instabilité estimé (multiple de la combinaison)"], [
            (k, n(round(100 * x["reste"], 1)), "Aucun en vue" if x["seuil"] is None or x["seuil"] > 10 else n(x["seuil"], 3)) for k, x in ordre[:200]], [50, 50, 74], st),
            P("Part de rigidité que les efforts laissent à la structure, et prolongement jusqu'à zéro. Élastique, sans gauchissement ni flambement par torsion : ce n'est pas une résistance de l'EN 1993-1-1, 6.3.", "p")]
    if c.get("modes"):
        f += [P("Modes propres", "h2"), _tableau(["Mode", "Fréquence (Hz)", "Période (s)", "Masse X (%)", "Masse Y (%)", "Masse Z (%)"], [
            (i, n(x["frequence"], 4), n(1 / x["frequence"], 4), *(n(round(100 * y, 1)) for y in x["masses"])) for i, x in enumerate(c["modes"], 1)], [20, 32, 30, 30, 30, 30], st)]
    if c.get("detendues"):
        f.append(P("Barres en traction seule ou câbles détendus : " + " ; ".join(f"{k} : {', '.join(v)}" for k, v in c["detendues"].items()) + ".", "p"))
    elu, els = r.sources("ELU"), r.sources("ELS")
    sources = elu or r.cas_reels
    if r.panneaux:
        from ..structure.panneaux import bilan

        f += [P("Panneaux, " + ("combinaisons ELU" if elu else "cas de charge"), "h2"), _tableau(["Panneau", "Contrainte équivalente (MPa)", "Sous", "Déplacement (mm)", "Sous"], [
            (x.panneau, n(x.contrainte, 4), x.source, n(x.deplacement * 1000, 4), x.source_u) for x in bilan(r)], [34, 46, 30, 34, 30], st),
            P("Contrainte de von Mises élastique, au centre des mailles, la plus forte des deux faces. Le voilement et les attaches des panneaux ne sont pas vérifiés.", "alerte")]
    barres = list(r._t) if d.complet else list(r._t)[:300]
    lignes, fleches = [], r.fleches_groupees(barres, els)["fleche_z"] if els else None
    for rang, (b, e) in enumerate(r.enveloppes(sources, barres).items()):
        v = lambda x: n(round(x.valeur, 3) + 0.0, 5)  # noqa: E731
        ab = lambda k, e=e: max(e[k], key=lambda z: abs(z.valeur))  # noqa: E731
        lignes.append((b, v(e["N"][0]), v(e["N"][1]), n(abs(round(ab("Vz").valeur, 3)), 5), v(e["My"][0]), v(e["My"][1]), n(abs(round(ab("Mz").valeur, 3)), 5),
                       "—" if fleches is None else n(abs(float(fleches[rang])) * 1000, 4)))
    f += [P("Enveloppe " + ("des combinaisons ELU" if elu else "des cas de charge, aucune combinaison ELU définie") + (", flèche des combinaisons ELS" if els else ""), "h2"),
          _tableau(["Barre", "N min (kN)", "N max (kN)", "|Vz| (kN)", "My min (kN.m)", "My max (kN.m)", "|Mz| (kN.m)", "Flèche z (mm)"], lignes[:300], [22, 21, 21, 20, 23, 23, 22, 22], st),
          P("Traction positive. My positif : face inférieure tendue. Les extrêmes d'une ligne peuvent provenir de combinaisons différentes.", "p")]
    if len(r._t) > 300:
        d.annexes["Enveloppes"] = (["Barre", "N min (kN)", "N max (kN)", "|Vz| (kN)", "My min (kN.m)", "My max (kN.m)", "|Mz| (kN.m)", "Flèche z (mm)"], lignes, [28, 20, 20, 19, 22, 22, 21, 22])
        f.append(P(f"Tableau limité à 300 barres sur {len(r._t)} : {_ou(d)}."))
    lignes = []
    ap = {a.point for a in m.appuis}
    for s in (elu + els) or r.cas_reels:
        R = r.reactions_noeuds(s)
        lignes += [(s, p, *(n(round(float(x), 3) + 0.0, 5) for x in R[k])) for k, p in enumerate(r.points) if p in ap]
    f += [P("Réactions d'appui", "h2"), _tableau(["Combinaison", "Point", "Rx (kN)", "Ry (kN)", "Rz (kN)", "Mx (kN.m)", "My (kN.m)", "Mz (kN.m)"], lignes[:300],
                                                 [28, 20, 21, 21, 21, 21, 21, 21], st)]
    if len(lignes) > 300:
        d.annexes["Réactions d'appui"] = (["Combinaison", "Point", "Rx (kN)", "Ry (kN)", "Rz (kN)", "Mx (kN.m)", "My (kN.m)", "Mz (kN.m)"], lignes, [28, 26, 20, 20, 20, 20, 20, 20])
        f.append(P(f"Tableau limité à 300 lignes sur {len(lignes)} : {_ou(d)}."))
    return f


def _issue(c, taux) -> str:
    """Issue d'un contrôle dans la colonne « Taux » : jamais un nombre seul quand il ne vaut pas une vérification normative."""
    if c.taux is None:
        return {"non_applicable": "Sans objet", "satisfait": "Condition remplie"}.get(c.etat, "Non vérifié")
    return taux(c.taux) + (" (partiel)" if c.partiel else "")


ALERTE_PARTIEL = ("« Partiel » : un contrôle au moins repose sur une méthode hors norme, non validée par un ingénieur indépendant. Son taux n'est PAS une vérification normative, "
                  "et l'assemblage n'est pas déclaré conforme : justifiez-le par un autre moyen.")


def _qualification(d, st, P, titre):
    """Ce qui est vérifié, ce qui échoue, et ce que rien ne vérifie."""
    if d.bilan is None:
        return []
    coul = {"Échec": MINIUM, "Non vérifié": AMBRE}
    return [titre("Qualification du projet"),
            P("Un contrôle obligatoire absent ou non exécuté rend l'ensemble « Non vérifié », quels que soient les taux. Aucune méthode de ce logiciel n'a été validée par un tiers.", "p"), Spacer(1, 1.5 * mm),
            _tableau(["Sujet", "Statut", "Détail"], [(a, Paragraph(f'<font color="{coul.get(b, ACIER).hexval().replace("0x", "#")}"><b>{escape(b)}</b></font>', st["p"]), c) for a, b, c in d.bilan.lignes], [28, 34, 112], st)]


def _eurocode(d, st, P, titre):
    """Contrôles Eurocode 3 : tableau de synthèse, puis détail des barres les plus sollicitées."""
    from ..normes import ec3_barres as ec

    v = d.verifications
    if d.modele is None:
        return []
    f = [titre("Vérification des barres, Eurocode 3")]
    if not v:
        return [*f, P("Non réalisée. " + d.verifications_motif, "alerte")]
    g, n = d.modele.reglages, nombre_fr
    f.append(P(d.modele.annexe.avertissement(), "p" if d.modele.annexe.confirmee else "alerte"))
    f += [P(f"{ec.NORME}. γM0 = {n(g.gamma_m0)}, γM1 = {n(g.gamma_m1)}, γM2 = {n(g.gamma_m2)}. Origine : {g.origine}"),
          P("Déversement : " + ("cas général, 6.3.2.2" if g.courbes_lt == "generale" else "profilés laminés, 6.3.2.3" + (", facteur f" if g.facteur_f else ""))
            + ". Moment critique calculé numériquement sur le diagramme de moment réel. Interactions : annexe B.", "p"),
          P("Non traité : " + ", ".join(ec.NON_TRAITE) + ".", "alerte")]
    coul = {"Contrôles satisfaits": VERT, "Non satisfait": MINIUM, "Incomplet": AMBRE, "Partiel": AMBRE, "Impossible": MINIUM}
    ordre = sorted(v.values(), key=lambda x: -(x.taux if x.taux is not None else 99))
    etat = lambda x: Paragraph(f'<font color="{coul.get(x.etat, ACIER).hexval().replace("0x", "#")}"><b>{escape(x.etat)}</b></font>', st["p"])  # noqa: E731
    f.append(_tableau(["Barre", "Profilé", "Taux", "Contrôle dominant", "Article", "Combinaison", "État"], [
        (x.barre, x.profil, "—" if x.taux is None else n(x.taux, 3), x.dominant.libelle if x.dominant else x.motif, x.dominant.article if x.dominant else "",
         x.dominant.source if x.dominant else "", etat(x)) for x in ordre[:400]], [18, 26, 15, 46, 25, 20, 24], st))
    if len(ordre) > 400:
        d.annexes["Vérification des barres, de la plus sollicitée à la moins sollicitée"] = (["Barre", "Profilé", "Taux", "Contrôle dominant", "Article", "Combinaison", "État"], [
            (x.barre, x.profil, "—" if x.taux is None else n(x.taux, 3), x.dominant.libelle if x.dominant else x.motif, x.dominant.article if x.dominant else "", x.dominant.source if x.dominant else "", x.etat) for x in ordre], [26, 26, 13, 48, 21, 18, 22])
        f.append(P(f"Tableau limité aux 400 barres les plus sollicitées sur {len(ordre)} : {_ou(d)}."))
    detail, vus = [], set()
    for x in ordre:  # une barre par profilé et par contrôle dominant, puis toutes celles qui ne sont pas satisfaites
        cle = (x.profil, x.dominant.code if x.dominant else x.motif)
        if x.controles and (cle not in vus or x.etat != "Contrôles satisfaits") and len(detail) < 40:
            vus.add(cle)
            detail.append(x)
    for x in detail:
        f += [P(f"{x.barre} — {x.profil}, classe {x.classe}, taux {'—' if x.taux is None else n(x.taux, 3)}", "h2"),
              _tableau(["Contrôle", "Taux", "Calcul"], [
                  (f"{c.libelle} ({c.article})", _issue(c, lambda t: n(t, 3)),
                   " ; ".join(z for z in (c.formule, ", ".join(f"{k} = {n(a, 4)}{'' if u == '-' else ' ' + u}" for k, (a, u) in c.valeurs.items()),
                                          c.source + (f", x = {n(c.x / 1000, 3)} m" if c.x is not None else ""), c.remarque) if z)) for c in x.controles], [48, 18, 108], st)]
        f += [P("• " + r, "p") for r in x.reserves]
    if len(detail) < sum(bool(x.controles) for x in ordre):
        f.append(P("Détail donné pour les barres représentatives de chaque profilé et de chaque contrôle dominant. Le détail de toutes les barres figure dans l'export Excel."))
    return f


def _nomenclatures(d, st, P, titre):
    if not d.nomenclatures:
        return []
    f = [titre("Nomenclature et métré de la structure"), P("Tirés de la maquette 3D. Masse des profilés : masse linéique du catalogue sur la longueur à l'axe, trous non déduits.", "p"), Spacer(1, 1.5 * mm)]
    choix = {"Métré": ([0, 1, 2, 3, 4], [56, 26, 26, 34, 32]), "Ensembles": ([0, 1, 2, 3, 5, 7, 8], [18, 20, 40, 22, 26, 24, 24]), "Plats": ([0, 1, 2, 3, 4, 8], [18, 20, 26, 54, 26, 30]), "Boulonnerie": ([0, 1, 2], [40, 90, 44])}
    for nom, (cols, larg) in choix.items():
        c, l = d.nomenclatures.get(nom, ([], []))
        if l:
            f += [P(nom, "h2"), _tableau([c[i] for i in cols], [["" if x[i] is None else nombre_fr(x[i], 5) if isinstance(x[i], (int, float)) else x[i] for i in cols] for x in l], larg, st), Spacer(1, 2 * mm)]
    f.append(P("Débit complet et liste des barres : export Excel du rapport.", "p"))
    return f


def _assemblages(d, st, P, titre):
    from ..normes import ec3_assemblages as ea
    from ..structure.assemblages import COTES

    if d.modele is None or (not d.assemblages and not d.modele.assemblages):
        return []
    f, n = [titre("Vérification des assemblages")], nombre_fr
    if d.assemblages is None:
        return [*f, P("Non réalisée. " + d.verifications_motif, "alerte")]
    f.append(P(d.modele.annexe.avertissement(), "p" if d.modele.annexe.confirmee else "alerte"))
    f += [P(f"{ea.NORME}. γM2 = {n(d.modele.reglages.gamma_m2)}."), P("Non traité : " + ", ".join(ea.NON_TRAITE) + ".", "alerte")]
    par_id, coul = {a.id: a for a in d.modele.assemblages}, {"Contrôles satisfaits": VERT, "Non satisfait": MINIUM, "Incomplet": AMBRE, "Partiel": AMBRE, "Impossible": MINIUM}
    fini = lambda t: "—" if t is None else "∞" if t == float("inf") else n(t, 3)  # noqa: E731
    f.append(_tableau(["Nom", "Type", "Barre", "Boulons", "Taux", "Contrôle dominant", "État"], [
        (x.id, x.type, par_id[x.id].barre, f"M{par_id[x.id].diametre} {par_id[x.id].classe}", fini(x.taux), x.dominant.libelle if x.dominant else x.motif,
         Paragraph(f'<font color="{coul.get(x.etat, ACIER).hexval().replace("0x", "#")}"><b>{escape(x.etat)}</b></font>', st["p"])) for x in d.assemblages.values()], [16, 34, 18, 20, 14, 46, 26], st))
    if partiels := [x.id for x in d.assemblages.values() if any(c.partiel for c in x.controles)]:
        f.append(P(f"{len(partiels)} assemblage(s) concerné(s) : {', '.join(partiels[:30])}{'…' if len(partiels) > 30 else ''}. {ALERTE_PARTIEL}", "alerte"))
    vus = set()
    for x in sorted(d.assemblages.values(), key=lambda z: -(z.taux or 0)):
        a = par_id[x.id]
        cle = (a.type, d.modele.barre(a.barre).profil, a.diametre, a.classe, tuple(sorted(a.cotes.items())))
        if not x.controles or cle in vus or len(vus) >= 30:
            continue
        vus.add(cle)
        f += [P(f"{x.id} — {x.type}, {a.barre}" + (f" sur {a.support}" if a.support else ""), "h2"),
              P(" ; ".join(f"{COTES[a.type][k][0]} {n(v)} {COTES[a.type][k][1]}".strip() for k, v in a.cotes.items() if k in COTES[a.type] and v) + ".", "p"), Spacer(1, 1.5 * mm),
              _tableau(["Contrôle", "Taux", "Calcul"], [
                  (f"{c.libelle} ({c.article})", _issue(c, fini),
                   " ; ".join(z for z in (c.formule, ", ".join(f"{k} = {n(v, 4)}{'' if u in ('-', '') else ' ' + u}" for k, (v, u) in c.valeurs.items()), c.source, c.remarque) if z)) for c in x.controles], [52, 18, 104], st)]
        f += [P("• " + r, "p") for r in x.reserves]
    return f


def _fondations(d, st, P, titre):
    from ..normes import ec7_fondations as e7

    if d.modele is None or not d.modele.fondations:
        return []
    f, n, m = [titre("Vérification des fondations")], nombre_fr, d.modele
    if d.fondations is None:
        return [*f, P("Non réalisée. " + d.verifications_motif, "alerte")]
    f += [P(f"{e7.EC7} et {e7.EC2}. {e7.APPROCHES[m.approche_sol].nom}, valeurs recommandées de l'annexe A : à confirmer avec l'annexe nationale."),
          P("Non traité : sols stratifiés, pentes, butée, consolidation, tassements différentiels, pieux, longrines, séisme, recouvrement des tiges d'ancrage avec les barres du fût.", "alerte"), P("Sol", "h2")]
    v = lambda x, u: "—" if x is None else f"{n(x)} {u}".strip()  # noqa: E731
    f.append(_tableau(["Sol", "γ ; γsat", "φ'k ; c'k", "cu,k", "δk", "Nappe", "σRd du rapport", "E ; ν", "Origine"], [
        (f"{x.id} {x.description}".strip(), f"{v(x.gamma, '')} ; {v(x.gamma_sat, 'kN/m³')}", f"{v(x.phi, '°')} ; {v(x.c, 'kPa')}", v(x.cu, "kPa"), v(x.delta, "°"), v(x.nappe, "m"), v(x.resistance, "kPa"), f"{v(x.E, 'MPa')} ; {v(x.nu, '')}", x.origine or "Non renseignée") for x in m.sols],
        [18, 24, 22, 15, 12, 14, 18, 22, 29], st))
    coul = {"Contrôles satisfaits": VERT, "Non satisfait": MINIUM, "Incomplet": AMBRE, "Partiel": AMBRE, "Impossible": MINIUM}
    fini = lambda t: "—" if t is None else "∞" if t == float("inf") else n(t, 3)  # noqa: E731
    par, nappe = {x.id: x for x in m.fondations}, lambda a, b: f"HA{a}/{b:g}" if a and b else "—"
    f += [Spacer(1, 2 * mm), P("Fondations", "h2"), _tableau(["Nom", "Appuis", "Bx × By × h (m)", "D (m)", "Nappe inf. X ; Y", "Béton ; acier", "Taux", "État"], [
        (x.id, ", ".join(par[x.id].points), f"{n(par[x.id].Bx)} × {n(par[x.id].By)} × {n(par[x.id].h)}", n(par[x.id].D), f"{nappe(par[x.id].phix, par[x.id].sx)} ; {nappe(par[x.id].phiy, par[x.id].sy)}", f"{n(round(x.beton, 2))} m³ ; {n(round(x.acier, 1))} kg", fini(x.taux),
         Paragraph(f'<font color="{coul.get(x.etat, ACIER).hexval().replace("0x", "#")}"><b>{escape(x.etat)}</b></font>', st["p"])) for x in d.fondations.values()], [13, 36, 30, 12, 27, 26, 12, 18], st)]
    for x in d.fondations.values():
        a = par[x.id]
        f += [P(f"{x.id} — sol {a.sol}", "h2"), P(f"Fût ou platine {n(a.ax)} × {n(a.ay)} m" + (f", hauteur {n(a.hf)} m, " + (f"{a.fut_n} HA{a.fut_phi}, cadres HA{a.fut_cadre}/{a.fut_esp:g}" if a.fut_n else "ferraillage non défini") if a.hf else "") + f". Béton fck {n(a.fck)} MPa, acier fyk {n(a.fyk)} MPa, enrobage {n(a.enrobage)} mm. "
              f"Nappe supérieure : {nappe(a.phixs, a.sxs)} ; {nappe(a.phiys, a.sys)}." + (" Barres inférieures avec crochets." if a.crochets else ""), "p"), Spacer(1, 1.5 * mm)]
        if not x.controles:
            f.append(P("Vérification impossible : " + x.motif, "alerte"))
            continue
        f.append(_tableau(["Contrôle", "Taux", "Calcul"], [
            (f"{c.libelle} ({c.article})", _issue(c, fini),
             " ; ".join(z for z in (c.formule, ", ".join(f"{k} = {n(q, 4)}{'' if u == '-' else ' ' + u}" for k, (q, u) in c.valeurs.items()), c.source, c.remarque) if z)) for c in x.controles], [52, 18, 104], st))
        f += [P("• " + r, "p") for r in x.reserves]
    return f


def _resultat(r, st, P):
    x, e = r.resultat, r.execution
    titre = f"{e.element_repere} — {x.moteur_id} {x.moteur_nom}".strip()
    f = [P(titre, "h2"), P(f"{r.niveau_affiche}. Calcul du {e.date:%d/%m/%Y %H:%M}, moteur v{x.moteur_version} "
                          f"({x.moteur_statut.value}), empreinte {x.moteur_empreinte[:12] or '—'}.", "p")]
    if r.a_jour is False:
        f.append(P("RÉSULTAT PÉRIMÉ : les données ou le moteur ont changé depuis ce calcul.", "alerte"))
    if x.mode == ModeCalcul.ESSAI:
        f.append(P("ESSAI : moteur non validé, résultat inutilisable pour un dimensionnement.", "alerte"))
    f.append(P(x.conclusion(), "alerte" if x.niveau in INEXPLOITABLES or any(c.etat == "non_satisfait" for c in x.controles) else "b"))
    if r.validation:
        f.append(P(f"Validé par {r.validation.par} le {r.validation.date:%d/%m/%Y} : {r.validation.commentaire}", "p"))
    f = [KeepTogether(f), Spacer(1, 2 * mm)]
    if x.entrees:
        f += [_tableau(["Donnée d'entrée", "Valeur", "Origine"],
                       [(x.libelles.get(k, k), grandeur_fr(g), g.origine) for k, g in x.entrees.items()], [66, 38, 70], st),
              Spacer(1, 2 * mm)]
    if x.niveau != NiveauResultat.CALCUL_IMPOSSIBLE and x.sorties:
        f += [_tableau(["Résultat", "Valeur"], [(x.libelles.get(k, k), grandeur_fr(g)) for k, g in x.sorties.items()], [112, 62], st),
              Spacer(1, 2 * mm)]
    if x.controles:
        coul = [("TEXTCOLOR", (1, i), (1, i), ETATS[c.etat][1]) for i, c in enumerate(x.controles, 1)]
        lignes = [(c.libelle, Paragraph(f'<font color="{ETATS[c.etat][1].hexval().replace("0x", "#")}"><b>{ETATS[c.etat][0]}</b></font>', st["p"]),
                   c.detail, f"{c.portee.capitalize()}" + (f" — {c.reference}" if c.reference else "")) for c in x.controles]
        f += [_tableau(["Vérification", "État", "Détail", "Portée"], lignes, [66, 30, 34, 44], st, coul), Spacer(1, 2 * mm)]
    f += [P("Avertissement : " + a, "p") for a in x.avertissements]
    if x.domaine_validite:
        f.append(P("Domaine de validité du moteur : " + x.domaine_validite, "p"))
    if x.normes:
        f.append(P("Normes appliquées par le moteur : " + ", ".join(x.normes), "p"))
    return f
