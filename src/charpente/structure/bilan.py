"""Qualification d'un projet entier : ce qui est vérifié, ce qui échoue, et tout ce que rien ne vérifie.

Une somme de barres et d'assemblages satisfaits ne fait pas un ouvrage vérifié : les manques du projet comptent autant que ses taux.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ..domaine.qualification import Qualification, Statut, reunir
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
    return any(c.categorie == APLOMB for c in m.cas) or bool(m.options.second_ordre and m.options.defaut_aplomb)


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
    if m.assemblages:
        faits = {(x.barre, x.bout) for x in m.assemblages}
        appuyes = {a.point for a in m.appuis}
        noeuds: dict[str, int] = {}
        for b in m.barres:
            noeuds[b.i], noeuds[b.j] = noeuds.get(b.i, 0) + 1, noeuds.get(b.j, 0) + 1
        portes = {b.id for b in m.barres} & {x.support for x in m.assemblages}
        sans = [b.id for b in m.barres for bout, n in (("i", b.i), ("j", b.j)) if (b.id, bout) not in faits and (noeuds[n] > 1 or n in appuyes) and b.id not in portes]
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
