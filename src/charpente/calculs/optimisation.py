"""Comparaison de profilés. Chaque variante est recalculée par les moteurs ; rien n'est extrapolé."""

from __future__ import annotations

from dataclasses import dataclass, field

from ..domaine.erreurs import DonneesInvalides
from ..domaine.statuts import ModeCalcul, NiveauResultat
from ..domaine.unites import convertir
from ..moteurs.contrat import ResultatCalcul

RAPPEL = ("Aide au choix, pas une validation structurelle : après avoir retenu un profilé, validez l'élément, "
          "recalculez-le, et traitez séparément les vérifications listées comme non couvertes.")


@dataclass
class Variante:
    profil_id: int
    designation: str
    famille: str
    masse_totale: float | None  # kg, quantité comprise
    taux_max: float | None
    etat: str  # "Vérifications satisfaites" | "Non satisfait" | "Non concluant"
    resultats: list[ResultatCalcul] = field(default_factory=list)
    detail: str = ""
    actuel: bool = False


@dataclass
class Comparaison:
    variantes: list[Variante]
    non_couvert: list[str]
    alertes: list[str]
    mode: ModeCalcul


class Optimisation:
    def __init__(self, calculs, catalogues):
        self.calculs, self.catalogues = calculs, catalogues

    def comparer(self, pid: str, eid: str, profils: list[int], mode=ModeCalcul.PRODUCTION, progres=None) -> Comparaison:
        c = self.calculs
        p, e = c._charger(pid, eid)
        pb = c._preconditions(p, e)
        if pb:
            raise DonneesInvalides(pb)
        tous = {x.id: x for x in self.catalogues.lister("profil")}
        retenus = [tous[i] for i in profils if i in tous]
        if not retenus:
            raise DonneesInvalides("Choisissez au moins un profilé à comparer.")
        variantes, non_couvert, alertes = [], [], []
        for n, prof in enumerate(retenus, 1):
            # La famille du profilé peut changer le moteur applicable : on route chaque variante.
            plan = c.dispatcher.planifier(c.descriptif(p, e, prof), c.regles(), mode)
            alertes += [a for a in plan.alertes if a not in alertes]
            faits, res = {}, []
            for etape in plan.etapes:
                if prof.id != e.profil_id and any(s.source.startswith("analyse.") for s in c.registre.moteur(etape.moteur_id).entrees):
                    a = (f"Les efforts viennent de l'analyse faite avec {e.profil.designation} : changer de profilé peut les modifier (raideur, poids propre). "
                         "Reportez le profilé retenu dans le modèle et relancez l'analyse.")
                    alertes += [a] if a not in alertes else []
                r = c._une_etape(p, e, c.preparer(p, e, etape.moteur_id, mode, faits, prof), etape, faits)
                if r.niveau not in (NiveauResultat.CALCUL_IMPOSSIBLE, NiveauResultat.NON_CONCLUANT):
                    faits[etape.moteur_id] = r
                res.append(r)
                non_couvert += [x for x in r.non_couvert if x not in non_couvert]
            variantes.append(self._variante(e, prof, res))
            if progres:
                progres(n, len(retenus))
        rang = {"Vérifications satisfaites": 0, "Non satisfait": 1, "Non concluant": 2}
        variantes.sort(key=lambda v: (rang[v.etat], v.masse_totale is None, v.masse_totale or 0, v.designation))
        return Comparaison(variantes, non_couvert, alertes, mode)

    @staticmethod
    def _variante(e, prof, res) -> Variante:
        masse = None
        m = prof.caracteristiques.get("masse")
        if m and e.longueur:
            masse = convertir(m["valeur"], m["unite"], "kg/m") * convertir(e.longueur, e.longueur_unite, "m") * e.quantite
        taux = [r.taux_max for r in res if r.taux_max is not None]
        if not res or any(r.niveau in (NiveauResultat.CALCUL_IMPOSSIBLE, NiveauResultat.NON_CONCLUANT) for r in res):
            etat = "Non concluant"
            detail = "; ".join(m for r in res for m in r.messages) or "Aucun moteur affecté."
        elif any(c.etat == "non_satisfait" for r in res for c in r.controles):
            etat = "Non satisfait"
            detail = "; ".join(f"{c.libelle} {c.detail}" for r in res for c in r.controles if c.etat == "non_satisfait")
        elif not any(r.controles for r in res):
            etat, detail = "Non concluant", "Les moteurs applicables ne réalisent aucune vérification."
        else:
            etat = "Vérifications satisfaites"
            detail = f"{sum(len(r.controles) for r in res)} vérification(s) réalisée(s)."
        return Variante(prof.id, prof.designation, prof.famille, masse, max(taux) if taux else None, etat, res, detail,
                        prof.id == e.profil_id)
