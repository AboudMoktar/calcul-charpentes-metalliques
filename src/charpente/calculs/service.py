"""Service de calcul : rassemble les données validées, interroge le dispatcher, exécute, conserve tout."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from sqlalchemy import literal_column, select
from sqlalchemy.orm import sessionmaker

from ..domaine.erreurs import DonneesInvalides, ErreurCharpente
from ..domaine.statuts import ModeCalcul, NiveauResultat, StatutMoteur
from ..donnees.base import (Element, EtatMoteur, Execution, Journal, Materiau, Profil, Projet, RegleRoutage,
                            ValidationResultat, maintenant, nouvel_id)
from ..moteurs.contrat import DemandeCalcul, Grandeur, ResultatCalcul, SpecEntree
from ..moteurs.registre import Registre
from ..structure.resultats import GRANDEURS_ANALYSE
from ..repartition.dispatcher import CRITERES, Dispatcher, PlanCalcul, Regle

ORDRE = literal_column("executions.rowid")  # ordre d'enregistrement : l'horloge du poste peut reculer, ou un projet venir d'un poste en avance


@dataclass
class ResultatEnregistre:
    execution: Execution
    resultat: ResultatCalcul
    validation: ValidationResultat | None
    a_jour: bool | None  # None : ne peut plus être vérifié (élément supprimé)

    @property
    def niveau_affiche(self) -> str:
        return NiveauResultat.VALIDE.value if self.validation else self.resultat.niveau.value


class ServiceCalculs:
    def __init__(self, sessions: sessionmaker, registre: Registre, projets, structure, auteur=lambda: ""):
        self._s, self.registre, self.projets, self.structure, self._auteur = sessions, registre, projets, structure, auteur
        self.dispatcher = Dispatcher(registre)

    # -- routage

    def regles(self) -> list[Regle]:
        with self._s() as s:
            return [Regle(r.moteur_id, r.conditions, r.depend_de, r.ordre, r.active, r.commentaire, r.id)
                    for r in s.scalars(select(RegleRoutage).order_by(RegleRoutage.ordre, RegleRoutage.id))]

    def enregistrer_regle(self, r: Regle) -> int:
        inconnus = set(r.conditions) - set(CRITERES)
        if inconnus:
            raise DonneesInvalides("Critère de routage inconnu.")
        if r.moteur_id in r.depend_de:
            raise DonneesInvalides("Un moteur ne peut pas dépendre de lui-même.")
        with self._s.begin() as s:
            for m in [r.moteur_id, *r.depend_de]:
                if s.get(EtatMoteur, m) is None:
                    raise DonneesInvalides(f"Moteur inconnu : {m}.")
            x = s.get(RegleRoutage, r.id) if r.id else None
            if x is None:
                x = RegleRoutage()
                s.add(x)
            x.moteur_id, x.conditions, x.depend_de = r.moteur_id, {k: v for k, v in r.conditions.items() if v}, r.depend_de
            x.ordre, x.active, x.commentaire = r.ordre, r.active, r.commentaire
            s.add(Journal(auteur=self._auteur(), categorie="Routage", action=f"Règle de routage enregistrée ({r.moteur_id})",
                          detail={"conditions": x.conditions, "depend_de": x.depend_de}))
            s.flush()
            return x.id

    def supprimer_regle(self, ident: int) -> None:
        with self._s.begin() as s:
            x = s.get(RegleRoutage, ident)
            s.add(Journal(auteur=self._auteur(), categorie="Routage", action=f"Règle de routage supprimée ({x.moteur_id})",
                          detail={"conditions": x.conditions}))
            s.delete(x)

    def descriptif(self, p: Projet, e: Element, profil: Profil | None = None) -> dict[str, Any]:
        profil = profil or e.profil
        return {"nature": e.nature, "fonction": e.fonction, "configuration": e.configuration,
                "sollicitation": e.sollicitations, "famille": profil.famille if profil else "",
                "norme": [n.norme_code for n in p.normes], "statique": p.statique, "analyse": self.structure.etat(p.id)}

    def planifier(self, pid: str, eid: str, mode=ModeCalcul.PRODUCTION, moteurs=None) -> PlanCalcul:
        p, e = self._charger(pid, eid)
        return self.dispatcher.planifier(self.descriptif(p, e), self.regles(), mode, moteurs)

    # -- assemblage des entrées

    def _charger(self, pid, eid) -> tuple[Projet, Element]:
        p = self.projets.obtenir(pid)
        e = next((x for x in p.elements if x.id == eid), None)
        if e is None:
            raise DonneesInvalides("Élément introuvable.")
        return p, e

    def resoudre(self, spec: SpecEntree, moteur_id: str, p: Projet, e: Element, profil: Profil | None,
                 materiau: Materiau | None, amont: dict[str, ResultatCalcul]) -> Grandeur | None:
        """Trouve la valeur d'une entrée. Renvoie None si elle manque : aucune valeur par défaut n'est inventée."""
        saisie = (e.parametres or {}).get(f"{moteur_id}.{spec.code}")
        if saisie is not None and saisie.get("valeur") not in (None, ""):
            return Grandeur(valeur=saisie["valeur"], unite=saisie.get("unite", spec.unite), origine="Saisie sur l'élément")
        src = spec.source.split(".") if spec.source else []
        if not src:
            return None
        g = src[0]
        if g in ("profil", "materiau") and len(src) == 2:
            o = profil if g == "profil" else materiau
            if o is None:
                return None
            if src[1] == "designation":
                return Grandeur(valeur=o.designation, origine=f"Catalogue : {o.source}")
            c = o.caracteristiques.get(src[1])
            return Grandeur(valeur=c["valeur"], unite=c["unite"], origine=f"{o.designation} — {o.source}") if c else None
        if g == "element" and len(src) == 2:
            if src[1] == "longueur":
                return None if e.longueur is None else Grandeur(valeur=e.longueur, unite=e.longueur_unite, origine=e.source)
            if src[1] in ("nature", "fonction", "configuration", "appuis"):
                v = getattr(e, src[1])
                return Grandeur(valeur=v, origine="Élément") if v else None
            c = (e.geometrie or {}).get(src[1])
            return Grandeur(valeur=c["valeur"], unite=c["unite"], origine=e.source) if isinstance(c, dict) else None
        if g in ("hypothese", "charge") and len(src) == 2:
            h = next((h for h in p.hypotheses if h.code == src[1]), None)
            if h is None:
                return None
            ref = f" ({h.norme_code})" if h.norme_code else ""
            return Grandeur(valeur=h.valeur["v"], unite=h.unite, origine=f"{h.libelle}{ref} — {h.origine}")
        if g == "analyse" and len(src) == 2:
            barre = (e.geometrie or {}).get("barre")
            if barre is None or self.structure.etat(p.id) != "à jour":
                return None
            x, r = self.structure.derniere(p.id)
            v = r.grandeur(src[1], barre)
            if v is None:
                return None
            ou = f", {v[2].source} à x = {v[2].x:.3f} m".replace(".", ",") if v[2].source else ""
            return Grandeur(valeur=v[0], unite=v[1], origine=f"Analyse de structure, révision {x.revision}{ou} (enveloppe {GRANDEURS_ANALYSE[src[1]][2]})")
        if g == "moteur" and len(src) == 4:
            r = amont.get(src[1])
            v = r.sorties.get(src[3]) if r else None
            return Grandeur(valeur=v.valeur, unite=v.unite, origine=f"Résultat {src[1]} v{r.moteur_version}") if v else None
        return None

    def preparer(self, p: Projet, e: Element, moteur_id: str, mode: ModeCalcul, amont=None, profil=None) -> DemandeCalcul:
        m = self.registre.moteur(moteur_id)
        profil = profil or e.profil
        entrees = {}
        for s in m.entrees:
            g = self.resoudre(s, moteur_id, p, e, profil, e.materiau, amont or {})
            if g is not None:
                entrees[s.code] = g
        utilisees = {s.source.split(".", 1)[1] for s in m.entrees if s.source.startswith(("hypothese.", "charge."))}
        return DemandeCalcul(
            projet_id=p.id, element_id=e.id, moteur_id=moteur_id, mode=mode, entrees=entrees,
            normes_projet=sorted(n.norme_code for n in p.normes),
            hypotheses=[{"code": h.code, "libelle": h.libelle, "valeur": h.valeur["v"], "unite": h.unite,
                         "norme": h.norme_code, "edition": next((n.norme.edition for n in p.normes
                                                                 if n.norme_code == h.norme_code), None),
                         "origine": h.origine} for h in p.hypotheses if h.code in utilisees])

    def _preconditions(self, p: Projet, e: Element) -> list[str]:
        pb = [] if e.valide else [f"Élément {e.repere} : données non validées. Vérifiez-les puis validez l'élément."]
        plans = {x.id: x.statut for x in p.plans}
        if isinstance((e.geometrie or {}).get("barre"), str):
            ecart = self.structure.ecart_element(self.structure.charger(p.id), e)
            if ecart:
                pb.append(f"Élément {e.repere} : {ecart}. Écran Structure, bouton « Créer les éléments », puis validez-le de nouveau.")
        return pb + self.projets.problemes_element(e, plans)

    def _analyse_manquante(self, p: Projet, e: Element, d: DemandeCalcul) -> str:
        """Explique pourquoi une liaison « analyse.… » n'a pas de valeur. Un effort facultatif compte aussi : l'ignorer fausserait le calcul."""
        vides = [s for s in self.registre.moteur(d.moteur_id).entrees if s.source.startswith("analyse.") and s.code not in d.entrees]
        if not vides:
            return ""
        etat = self.structure.etat(p.id)
        if etat != "à jour":
            return f"L'analyse de structure est {etat} : voyez l'écran Structure."
        if (e.geometrie or {}).get("barre") is None:
            return f"{e.repere} n'est relié à aucune barre du modèle de structure. Saisissez ses efforts sur l'élément."
        types = sorted({GRANDEURS_ANALYSE[s.source.split(".")[1]][2] for s in vides if s.source.split(".")[1] in GRANDEURS_ANALYSE})
        return f"Le modèle de structure ne définit aucune combinaison {' ni '.join(types)}." if types else "Grandeur d'analyse inconnue."

    def _familles_melangees(self, p: Projet, d: DemandeCalcul, normes_moteur: list[str]) -> str:
        fam = {n.norme_code: n.norme.famille for n in p.normes}
        codes = {h["norme"] for h in d.hypotheses if h["norme"]} | set(normes_moteur)
        f = {fam[c] for c in codes if c in fam}
        return ("Calcul refusé : il mélangerait des règles de familles différentes (" + ", ".join(sorted(f)) + ")."
                if len(f) > 1 else "")

    # -- exécution

    def calculer(self, pid: str, eid: str, mode: ModeCalcul = ModeCalcul.PRODUCTION,
                 moteurs: list[str] | None = None) -> tuple[PlanCalcul, list[ResultatCalcul]]:
        p, e = self._charger(pid, eid)
        pb = self._preconditions(p, e)
        if pb:
            raise DonneesInvalides(pb)
        self.registre.recharger()  # contrôle d'intégrité des moteurs juste avant usage
        plan = self.dispatcher.planifier(self.descriptif(p, e), self.regles(), mode, moteurs)
        lot, resultats, faits = nouvel_id(), [], {}
        with self._s.begin() as s:
            for i, etape in enumerate(plan.etapes, 1):
                d = self.preparer(p, e, etape.moteur_id, mode, faits)
                r = self._une_etape(p, e, d, etape, faits)
                if r.niveau not in (NiveauResultat.CALCUL_IMPOSSIBLE, NiveauResultat.NON_CONCLUANT):
                    faits[etape.moteur_id] = r
                if plan.alertes:
                    r.avertissements = [*r.avertissements, *plan.alertes]
                resultats.append(r)
                s.add(Execution(id=nouvel_id(), projet_id=pid, element_id=eid, element_repere=e.repere, lot=lot, ordre=i,
                                moteur_id=r.moteur_id, moteur_version=r.moteur_version, moteur_empreinte=r.moteur_empreinte,
                                niveau=r.niveau.value, mode=mode.value, demande=json.loads(d.model_dump_json()),
                                demande_empreinte=r.demande_empreinte, resultat=json.loads(r.model_dump_json()),
                                auteur=self._auteur()))
            if resultats:
                s.add(Journal(auteur=self._auteur(), projet_id=pid, categorie="Calculs",
                              action=f"Calcul de {e.repere} : {', '.join(x.moteur_id for x in resultats)} ({mode.value})",
                              detail={"lot": lot, "ordre": [x.moteur_id for x in resultats]}))
        return plan, resultats

    def _une_etape(self, p, e, d: DemandeCalcul, etape, faits) -> ResultatCalcul:
        m = self.registre.moteur(d.moteur_id)
        raison = etape.raison if not etape.executable else ""
        if not raison:
            amont = [x for x in etape.depend_de if x not in faits]
            raison = f"Le résultat de {', '.join(amont)} est nécessaire et n'est pas exploitable." if amont else ""
        raison = raison or self._familles_melangees(p, d, m.metadonnees.normes) or self._analyse_manquante(p, e, d)
        if raison:
            return ResultatCalcul(moteur_id=m.identifiant, moteur_nom=m.metadonnees.nom, moteur_version=m.metadonnees.version,
                                  moteur_statut=m.statut, mode=d.mode, niveau=NiveauResultat.CALCUL_IMPOSSIBLE,
                                  entrees=d.entrees, messages=[raison], demande_empreinte=d.empreinte())
        return m.calculer(d)

    def calculer_projet(self, pid: str, mode=ModeCalcul.PRODUCTION, progres=None) -> list[tuple[str, list, str]]:
        """Recalcule tous les éléments. Les anciens résultats restent dans l'historique."""
        p, sortie = self.projets.obtenir(pid), []
        for i, e in enumerate(p.elements, 1):
            try:
                _, r = self.calculer(pid, e.id, mode)
                sortie.append((e.repere, r, "" if r else "Aucun moteur affecté."))
            except ErreurCharpente as exc:
                sortie.append((e.repere, [], str(exc)))
            if progres:
                progres(i, len(p.elements))
        return sortie

    # -- historique

    def resultats(self, pid: str, eid: str | None = None, derniers: bool = False) -> list[ResultatEnregistre]:
        with self._s() as s:
            q = select(Execution).where(Execution.projet_id == pid).order_by(ORDRE.desc())
            if eid:
                q = q.where(Execution.element_id == eid)
            ex = list(s.scalars(q))
            val = {v.execution_id: v for v in s.scalars(
                select(ValidationResultat).join(Execution).where(Execution.projet_id == pid))}
        if derniers:
            vus, garde = set(), []
            for x in ex:
                k = (x.element_id, x.moteur_id)
                if k not in vus:
                    vus.add(k)
                    garde.append(x)
            ex = garde
        try:
            p = self.projets.obtenir(pid)
        except DonneesInvalides:
            p = None
        elements = {e.id: e for e in p.elements} if p else {}
        sortie = []
        for x in ex:
            r = ResultatCalcul.model_validate(x.resultat)
            sortie.append(ResultatEnregistre(x, r, val.get(x.id), self._a_jour(p, elements.get(x.element_id), x)))
        return sortie

    def _a_jour(self, p, e, x: Execution) -> bool | None:
        """Le résultat correspond-il encore aux données et au moteur actuels ?"""
        if e is None:
            return None
        if x.moteur_id not in self.registre.identifiants():
            return False  # résultat importé, calculé par un moteur absent de ce poste
        etat = self.registre.etat(x.moteur_id)
        if etat.empreinte != x.moteur_empreinte and x.moteur_empreinte:
            return False
        if not e.valide:
            return False
        try:
            amont = {}
            for s in self.registre.moteur(x.moteur_id).entrees:
                src = s.source.split(".")
                if len(src) == 4 and src[0] == "moteur" and s.code in x.demande["entrees"]:
                    g = Grandeur.model_validate(x.demande["entrees"][s.code])
                    dernier = self._dernier(x.projet_id, e.id, src[1])
                    v = dernier.resultat["sorties"].get(src[3]) if dernier else None
                    if v is None or [v["valeur"], v["unite"]] != [g.valeur, g.unite]:
                        return False
                    amont[src[1]] = ResultatCalcul.model_validate(dernier.resultat)
            return self.preparer(p, e, x.moteur_id, ModeCalcul(x.mode), amont).empreinte() == x.demande_empreinte
        except ErreurCharpente:
            return False

    def _dernier(self, pid, eid, moteur_id) -> Execution | None:
        with self._s() as s:
            return s.scalar(select(Execution).where(Execution.projet_id == pid, Execution.element_id == eid,
                                                    Execution.moteur_id == moteur_id).order_by(ORDRE.desc()).limit(1))

    def valider_resultat(self, execution_id: str, par: str, commentaire: str) -> None:
        """« Résultat validé » : décision d'une personne, sur un résultat complet, à jour et issu d'un moteur validé."""
        if not par.strip() or not commentaire.strip():
            raise DonneesInvalides("Nom et justification obligatoires pour valider un résultat.")
        with self._s() as s:
            x = s.get(Execution, execution_id)
        r = ResultatCalcul.model_validate(x.resultat)
        pb = []
        if r.mode != ModeCalcul.PRODUCTION or r.moteur_statut != StatutMoteur.VALIDE:
            pb.append("Le résultat provient d'un moteur non validé.")
        if r.niveau not in (NiveauResultat.VERIFICATION_STRUCTURELLE, NiveauResultat.VERIFICATION_REGLEMENTAIRE):
            pb.append("Aucune vérification complète n'a été effectuée.")
        elif not r.toutes_verifications_satisfaites:
            pb.append("Au moins une vérification n'est pas satisfaite.")
        actuel = next((z for z in self.resultats(x.projet_id, x.element_id) if z.execution.id == execution_id), None)
        if actuel is None or actuel.a_jour is not True:
            pb.append("Le résultat n'est plus à jour : recalculez d'abord.")
        if pb:
            raise DonneesInvalides(pb)
        with self._s.begin() as s:
            s.merge(ValidationResultat(execution_id=execution_id, par=par.strip(), commentaire=commentaire.strip(),
                                       date=maintenant()))
            s.add(Journal(auteur=self._auteur(), projet_id=x.projet_id, categorie="Calculs",
                          action=f"Résultat {x.moteur_id} de {x.element_repere} validé par {par.strip()}",
                          detail={"execution": execution_id}))
