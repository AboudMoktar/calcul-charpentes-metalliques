"""Rassemble une seule fois ce que montrent tous les rapports (PDF, Excel, CSV)."""

from __future__ import annotations

from dataclasses import dataclass, field

from ..domaine.erreurs import ErreurCharpente
from ..domaine.statuts import ModeCalcul, NiveauResultat
from ..domaine.unites import convertir
from ..moteurs.contrat import Grandeur

INEXPLOITABLES = (NiveauResultat.CALCUL_IMPOSSIBLE, NiveauResultat.NON_CONCLUANT)

REVUE = ("Ce document présente des résultats de calcul. Il ne constitue pas une attestation de conformité. Une revue "
         "indépendante par un ingénieur structure qualifié est nécessaire avant toute utilisation pour un "
         "dimensionnement réel.")


def nombre_fr(v, chiffres: int = 6) -> str:
    if v is None:
        return "—"
    if isinstance(v, bool):
        return "Oui" if v else "Non"
    if isinstance(v, (int, float)):
        t = f"{v:.{chiffres}g}"
        if "e" in t:
            m, e = t.split("e")
            return f"{m.replace('.', ',')}·10^{int(e)}"
        ent, _, dec = t.partition(".")
        signe, ent = ("-", ent[1:]) if ent.startswith("-") else ("", ent)
        ent = f"{int(ent):,}".replace(",", "\u202f")
        return signe + ent + ("," + dec if dec else "")
    return str(v)


def ecart_fr(r: float) -> str:
    return "0 %" if r == 0 else nombre_fr(r * 100, 2) + " %"


def grandeur_fr(g: Grandeur) -> str:
    return nombre_fr(g.valeur) + (f" {g.unite}" if g.unite not in ("-", "") else "")


@dataclass
class DonneesRapport:
    projet: object
    alertes_normes: list[str]
    elements: list
    problemes: dict[str, list[str]]
    resultats: list  # derniers résultats (ResultatEnregistre)
    metres: list[tuple[str, int, float, float | None]]  # profilé, quantité, longueur m, masse kg
    modele: object = None  # ModeleStructure, s'il contient des barres
    analyse: object = None  # ResultatAnalyse
    analyse_info: object = None  # enregistrement : révision, date, auteur
    analyse_etat: str = "absente"
    verifications: dict | None = None  # Eurocode 3 : barre -> VerificationBarre
    verifications_motif: str = ""
    assemblages: dict | None = None
    fondations: dict | None = None
    bilan: object = None  # structure.bilan.Bilan
    complet: bool = False  # rapport complet : tous les tableaux, sans limite de lignes, en annexe
    annexes: dict = field(default_factory=dict)  # titre -> (en-têtes, lignes, largeurs), remplies par les chapitres
    nomenclatures: dict = field(default_factory=dict)  # ensembles, plats, boulonnerie, débit… tirés de la maquette

    @property
    def conclusion(self) -> list[str]:
        """Constat factuel : compte ce qui est fait et ce qui manque, ne conclut jamais « conforme »."""
        c = []
        calcules = {r.execution.element_id for r in self.resultats if r.resultat.niveau not in INEXPLOITABLES}
        sans = [e.repere for e in self.elements if e.id not in calcules]
        nok = [r for r in self.resultats if any(x.etat == "non_satisfait" for x in r.resultat.controles)]
        inex = [r for r in self.resultats if r.resultat.niveau in INEXPLOITABLES]
        perimes = [r for r in self.resultats if r.a_jour is False]
        essais = [r for r in self.resultats if r.resultat.mode == ModeCalcul.ESSAI]
        sansverif = [r for r in self.resultats if r.resultat.niveau == NiveauResultat.CALCUL_NUMERIQUE]
        c.append(f"{len(calcules & {e.id for e in self.elements})} élément(s) sur {len(self.elements)} disposent d'au "
                 "moins un résultat exploitable.")
        if sans:
            c.append("Éléments SANS résultat exploitable : " + ", ".join(sans) + ".")
        if nok:
            c.append("Vérifications NON SATISFAITES : " + ", ".join(
                f"{r.execution.element_repere} ({r.execution.moteur_id})" for r in nok) + ".")
        if inex:
            c.append(f"{len(inex)} calcul(s) impossible(s) ou non concluant(s), détaillés plus haut.")
        if sansverif:
            c.append(f"{len(sansverif)} calcul(s) purement numérique(s), sans vérification.")
        if perimes:
            c.append(f"{len(perimes)} résultat(s) périmé(s) : les données ou le moteur ont changé depuis, à recalculer.")
        if essais:
            c.append(f"{len(essais)} résultat(s) d'ESSAI issus de moteurs non validés : inutilisables pour un dimensionnement.")
        if self.modele is not None and self.analyse_etat != "à jour":
            c.append(f"Analyse de structure {self.analyse_etat.upper()} : les efforts ne correspondent pas au modèle actuel.")
        if self.verifications:
            from ..structure.verification import bilan

            c += [self.modele.annexe.avertissement()] if self.modele else []
            c += ["Eurocode 3 : " + x for x in bilan(self.verifications)]
        if self.assemblages is not None:
            from ..structure.assemblages import bilan as bilan_a

            c += ["Assemblages : " + x for x in bilan_a(self.assemblages, self.modele)]
        if self.fondations:
            from ..structure.fondations import bilan as bilan_f

            c += ["Fondations : " + x for x in bilan_f(self.fondations, self.modele)]
        if self.bilan is not None:
            c.append(f"Projet : {self.bilan.qualification.statut.value.upper()}" + (". À justifier : " + " ; ".join(self.bilan.manques) if self.bilan.manques else "") + ".")
        if not self.verifications and self.modele is not None:
            c.append("Vérification Eurocode 3 des barres NON RÉALISÉE" + (f" : {self.verifications_motif}" if self.verifications_motif else "."))
        nc = sorted({x for r in self.resultats for x in r.resultat.non_couvert})
        if nc:
            c.append("Vérifications NON TRAITÉES par les moteurs utilisés : " + ", ".join(nc) + ".")
        if not self.resultats:
            c.append("Aucun calcul n'a été réalisé sur ce projet.")
        return c


def rassembler(projets, calculs, structure, pid: str) -> DonneesRapport:
    p = projets.obtenir(pid)
    plans = {x.id: x.statut for x in p.plans}
    m: dict[str, list] = {}
    for e in p.elements:
        if e.longueur is None:
            continue
        nom = e.profil.designation if e.profil else "Profilé non défini"
        lg = convertir(e.longueur, e.longueur_unite, "m") * e.quantite
        c = e.profil.caracteristiques.get("masse") if e.profil else None
        kg = convertir(c["valeur"], c["unite"], "kg/m") * lg if c else None
        t = m.setdefault(nom, [0, 0.0, 0.0])
        t[0] += e.quantite
        t[1] += lg
        t[2] = None if kg is None or t[2] is None else t[2] + kg
    modele = structure.charger(pid)
    ecart = lambda e: [f"DIFFÈRE DU MODÈLE : {x}."] if modele.barres and (x := structure.ecart_element(modele, e)) else []  # noqa: E731
    return DonneesRapport(p, projets.alertes_normes(pid), p.elements,
                          {e.id: ([] if e.valide else ["Données non validées."]) + ecart(e) + projets.problemes_element(e, plans)
                           for e in p.elements},
                          sorted(calculs.resultats(pid, derniers=True),
                                 key=lambda r: (r.execution.element_repere, r.execution.moteur_id)),
                          [(k, *v) for k, v in sorted(m.items())], **_structure(structure, pid))


def _structure(service, pid: str) -> dict:
    modele = service.charger(pid)
    if not modele.barres:
        return {}
    d = service.derniere(pid)
    verif, motif, assem, fond = None, "", None, None
    try:
        verif = service.verifications(pid)
        assem = service.assemblages(pid)
        if modele.fondations:
            fond = service.fondations(pid)
    except ErreurCharpente as e:
        motif = str(e)
    from ..detail.nomenclature import tableaux
    from ..detail.pieces import modele_detail

    detail = modele_detail(modele, service.catalogues(modele)[0], soudures=True)
    return {"nomenclatures": tableaux(detail) if detail.pieces else {}, "verifications": verif, "assemblages": assem, "fondations": fond, "verifications_motif": motif, "modele": modele, "analyse": d[1] if d else None, "analyse_info": d[0] if d else None, "analyse_etat": service.etat(pid), "bilan": service.bilan(pid)}
