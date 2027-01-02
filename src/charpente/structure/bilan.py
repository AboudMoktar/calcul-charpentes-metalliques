"""Qualification d'un projet entier : ce qui est vérifié, ce qui échoue, et tout ce que rien ne vérifie.

Une somme de barres et d'assemblages satisfaits ne fait pas un ouvrage vérifié : les manques du projet comptent autant que ses taux.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from ..domaine.qualification import Qualification, Statut, reunir
from .analytique import TOLERANCE, _Nuage
from .combinaisons import APLOMB
from .modele import ModeleStructure
from .resultats import ResultatAnalyse



@dataclass
class Bilan:
    qualification: Qualification
    barres: Qualification | None = None
    assemblages: Qualification | None = None
    fondations: Qualification | None = None
    manques: list[str] = field(default_factory=list)

    @property
    def lignes(self) -> list[tuple[str, str, str]]:
        """(sujet, statut, détail)"""
        r = [("Projet", self.qualification.statut.value, "Aucune conformité n'est déclarée par le logiciel : elle revient à l'ingénieur responsable." if self.qualification.statut != Statut.ECHEC else ", ".join(self.qualification.echecs[:6]))]
        for nom, q in (("Barres", self.barres), ("Assemblages", self.assemblages), ("Fondations", self.fondations)):
            r.append((nom, q.statut.value if q else Statut.NON_VERIFIE.value, q.texte if q else "Aucun résultat à jour."))
        return r + [("À justifier", Statut.NON_VERIFIE.value, x) for x in self.manques]


def _raides(m: ModeleStructure) -> bool:
    return any(c.categorie == APLOMB for c in m.cas) or bool((m.options.second_ordre or m.options.grands_deplacements) and m.options.defaut_aplomb)


def sans_assemblage(m: ModeleStructure) -> list[str]:
    """Barres dont un bout touche une autre barre ou un appui sans qu'un assemblage l'y attache. Nœud par nœud : une barre qui porte d'autres attaches ailleurs, ou au même nœud, doit elle aussi être attachée.

    Au nœud où des barres s'attachent sur un bout libre, ce bout est celui du support : un seul par nœud, et aucun sur un appui ou contre une barre qui passe."""
    barres, appuyes, faits = {b.id: b for b in m.barres}, {a.point for a in m.appuis}, {(x.barre, x.bout) for x in m.assemblages}
    porte = {(x.support, getattr(barres[x.barre], x.bout)) for x in m.assemblages if x.support and x.barre in barres}
    sur = _Nuage({p.id: p for p in m.points})
    bouts: dict[str, list] = {}
    for b in m.barres:
        for bout, n in (("i", b.i), ("j", b.j)):
            bouts.setdefault(n, []).append((b.id, bout))
    passent = {n for b in m.barres if math.dist(m.point(b.i).xyz, m.point(b.j).xyz) > TOLERANCE for _, n in sur.sur(b)[1:-1]}
    r = []
    for n, tous in bouts.items():
        if len(tous) < 2 and n not in appuyes and n not in passent:
            continue  # bout libre
        libres = [x for x in tous if x not in faits]
        support = next((x for x in libres if (x[0], n) in porte), None)
        if support and n not in appuyes and n not in passent:
            libres.remove(support)
        r += [i for i, _ in libres]
    rang = {b.id: k for k, b in enumerate(m.barres)}
    return sorted(r, key=rang.get)


def bilan_projet(m: ModeleStructure, etat_analyse: str, r: ResultatAnalyse | None, verif: dict | None, assem: dict | None, fond: dict | None = None) -> Bilan:
    """etat_analyse : celui du service, « à jour » ou non. Rien de périmé n'entre dans le bilan."""
    frais = etat_analyse == "à jour"
    verif, assem = (verif or {}) if frais else {}, (assem or {}) if frais else {}
    manques = [] if frais else [f"Analyse de structure {etat_analyse} : aucun résultat n'est repris"]
    if frais and r is not None:
        a = [x for x in (r.complements.get("alpha_cr") or {}).values() if x is not None]
        a += [m.selection["alpha_cr"]] if m.selection and m.selection.get("alpha_cr") else []
        if not r.complements.get("second_ordre") and (not a or min(a) < m.annexe.v("alpha_cr")):
            manques.append("Stabilité d'ensemble : αcr non calculé, le premier ordre n'est pas justifié (EN 1993-1-1, 5.2.1)" if not a else
                           f"Stabilité d'ensemble : αcr = {min(a):.1f}, analyse au second ordre nécessaire (EN 1993-1-1, 5.2.1)".replace(".", ",", 1))
        if not _raides(m):
            manques.append("Défaut d'aplomb : absent des combinaisons (EN 1993-1-1, 5.3.2)")
    from .generees import anciennes

    manques += anciennes(m)
    if not m.annexe.confirmee:
        manques.append("Annexe nationale : non confirmée")
    attendues = {b.id for b in m.barres}
    if attendues - set(verif):
        manques.append(f"Barres : {len(attendues - set(verif))} sur {len(attendues)} sans vérification à jour")
    if not m.assemblages:
        manques.append("Assemblages : aucun n'est défini")
    elif {x.id for x in m.assemblages} - set(assem):
        manques.append(f"Assemblages : {len({x.id for x in m.assemblages} - set(assem))} sur {len(m.assemblages)} sans vérification à jour")
    from .rigidites import negligees

    mous = negligees(m, {x.id: x.rigidite for x in assem.values() if getattr(x, "rigidite", None)})
    if mous:
        manques.append(f"Rigidité des assemblages : {len(mous)} semi-rigide(s) que l'analyse traite comme rigides ({', '.join(mous[:6])}{'…' if len(mous) > 6 else ''}) (EN 1993-1-8, 5.1)")
    hors_norme = [i for i, x in assem.items() if any(c.partiel for c in x.controles)]
    if hors_norme:
        manques.append(f"Assemblages : {len(hors_norme)} calculé(s) au moins en partie par une méthode hors norme, non validée ({', '.join(hors_norme[:6])}{'…' if len(hors_norme) > 6 else ''}). À justifier par un autre moyen")
    if m.assemblages:
        sans = sans_assemblage(m)
        if sans:
            manques.append(f"Assemblages : {len(sans)} bout(s) de barre sans assemblage défini ({', '.join(dict.fromkeys(sans[:6]))}{'…' if len(sans) > 6 else ''})")
    poses = {(b.barre, round(b.x, 2)) for b in m.bracons}
    supposes = sum(t.position in ("section", "inferieure") and (v.barre, round(t.x, 2)) not in poses for v in m.verifications for t in v.maintiens)
    if supposes:
        manques.append(f"Bracons ou diaphragmes tenant la semelle inférieure ({supposes} points) : supposés, ni modélisés ni calculés")
    if any(b.groupe == "Membrures inférieures" for b in m.barres):
        manques.append("Membrures inférieures : leurs butons ne reçoivent pas d'effort de stabilisation (EN 1993-1-1, 5.3.3)")
    fond = (fond or {}) if frais else {}
    if not m.fondations:
        manques.append("Fondations et sol : non calculés")
    else:
        sans_f = {a.point for a in m.appuis} - set(m.appuis_fondes)
        if sans_f:
            manques.append(f"Fondations : {len(sans_f)} appui(s) sans fondation définie")
        if {f.id for f in m.fondations} - set(fond):
            manques.append("Fondations : sans vérification à jour")
        if any(not s.origine.strip() for s in m.sols):
            manques.append("Sol : origine des caractéristiques non renseignée (rapport géotechnique)")
    qb = reunir(x.qualification for x in verif.values()) if verif else None
    qa = reunir(x.qualification for x in assem.values()) if assem else None
    qf = reunir(x.qualification for x in fond.values()) if fond else None
    return Bilan(reunir([q for q in (qb, qa, qf) if q], manques), qb, qa, qf, manques)
