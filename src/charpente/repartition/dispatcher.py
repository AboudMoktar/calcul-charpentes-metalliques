"""Dispatcher : choisit les moteurs d'un élément, vérifie leur disponibilité, ordonne leurs dépendances.

La matrice de routage est une donnée (table `regles_routage`), vide à l'installation : le logiciel
n'invente aucune correspondance entre un élément et un moteur.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from ..domaine.erreurs import CycleDependances
from ..domaine.statuts import EXECUTABLES_EN_ESSAI, ModeCalcul, StatutMoteur
from ..moteurs.registre import Registre

CRITERES = {
    "nature": "Nature de l'élément",
    "fonction": "Fonction structurelle",
    "famille": "Famille de profilé",
    "sollicitation": "Sollicitation",
    "configuration": "Configuration",
    "norme": "Norme du projet",
}


@dataclass
class Regle:
    moteur_id: str
    conditions: dict[str, list[str]] = field(default_factory=dict)
    depend_de: list[str] = field(default_factory=list)
    ordre: int = 100
    active: bool = True
    commentaire: str = ""
    id: int | None = None


@dataclass
class Etape:
    moteur_id: str
    executable: bool
    raison: str = ""
    depend_de: list[str] = field(default_factory=list)
    demandee_par_dependance: bool = False


@dataclass
class PlanCalcul:
    etapes: list[Etape]
    alertes: list[str]
    mode: ModeCalcul

    @property
    def executable(self) -> bool:
        return bool(self.etapes) and all(e.executable for e in self.etapes)


class AnalyseGlobale(ABC):
    """Point d'accueil d'un futur module d'analyse globale (structures hyperstatiques, effets du second ordre…).

    Une implémentation reçoit le modèle du projet et renvoie les sollicitations par élément.
    Aucune n'est fournie : tant que c'est le cas, le logiciel signale les structures concernées.
    """

    nom: str

    @abstractmethod
    def analyser(self, projet_id: str) -> dict[str, dict]: ...


def _n(t: str) -> str:
    return " ".join(str(t).split()).casefold()


def correspond(regle: Regle, element: dict[str, object]) -> bool:
    """Toutes les conditions renseignées doivent être remplies ; une condition vide accepte tout."""
    for critere, acceptes in regle.conditions.items():
        if not acceptes:
            continue
        v = element.get(critere) or []
        valeurs = {_n(x) for x in (v if isinstance(v, (list, tuple, set)) else [v]) if x}
        if not valeurs & {_n(a) for a in acceptes}:
            return False
    return True


def dependances_declarees(registre: Registre, moteur_id: str) -> list[str]:
    """Dépendances déduites des liaisons d'entrée « moteur.Mxx.sortie.CODE »."""
    d = []
    for s in registre.moteur(moteur_id).entrees:
        p = s.source.split(".")
        if len(p) == 4 and p[0] == "moteur" and p[2] == "sortie" and p[1] not in d:
            d.append(p[1])
    return d


class Dispatcher:
    def __init__(self, registre: Registre, analyse_globale: AnalyseGlobale | None = None):
        self.registre, self.analyse_globale = registre, analyse_globale

    def planifier(self, element: dict[str, object], regles: list[Regle], mode: ModeCalcul,
                  moteurs: list[str] | None = None) -> PlanCalcul:
        alertes: list[str] = []
        if element.get("statique") == "Hyperstatique" and self.analyse_globale is None:
            alertes.append("Structure hyperstatique : une analyse globale est nécessaire et n'est pas disponible. "
                           "Les sollicitations doivent venir d'une étude externe ; une descente de charges "
                           "élément par élément serait trompeuse.")
        elif element.get("statique") in (None, "", "Non précisé"):
            alertes.append("Le caractère isostatique ou hyperstatique de la structure n'est pas précisé dans le projet.")
        actives = sorted((r for r in regles if r.active), key=lambda r: (r.ordre, r.moteur_id))
        retenus = moteurs or list(dict.fromkeys(r.moteur_id for r in actives if correspond(r, element)))
        if not retenus:
            alertes.append("Aucun moteur n'est affecté à cet élément : complétez la matrice de routage.")
            return PlanCalcul([], alertes, mode)
        manuelles: dict[str, list[str]] = {}
        for r in actives:
            manuelles.setdefault(r.moteur_id, []).extend(r.depend_de)
        deps = lambda m: list(dict.fromkeys(dependances_declarees(self.registre, m) + manuelles.get(m, [])))  # noqa: E731
        ordre = self._ordonner(retenus, deps)
        etapes: list[Etape] = []
        bloques: dict[str, str] = {}
        for m in ordre:
            d = deps(m)
            raison = self._indisponible(m, mode)
            if not raison:
                amont = [x for x in d if x in bloques]
                if amont:
                    raison = f"Dépend de {', '.join(amont)}, non disponible."
            if raison:
                bloques[m] = raison
            etapes.append(Etape(m, not raison, raison, d, m not in retenus))
        return PlanCalcul(etapes, alertes, mode)

    def _indisponible(self, ident: str, mode: ModeCalcul) -> str:
        st = self.registre.moteur(ident).statut
        if mode == ModeCalcul.PRODUCTION and st != StatutMoteur.VALIDE:
            return f"{ident} : {st.value}." if st not in EXECUTABLES_EN_ESSAI else \
                f"{ident} : {st.value}. Seul un moteur validé peut être utilisé en production."
        if st not in EXECUTABLES_EN_ESSAI:
            return f"{ident} : {st.value}."
        return ""

    @staticmethod
    def _ordonner(depart: list[str], deps) -> list[str]:
        ordre: list[str] = []
        etat: dict[str, int] = {}

        def visiter(m, chemin):
            if etat.get(m) == 2:
                return
            if etat.get(m) == 1:
                raise CycleDependances("Dépendance circulaire entre moteurs : " + " → ".join([*chemin, m]) + ".")
            etat[m] = 1
            for d in deps(m):
                visiter(d, [*chemin, m])
            etat[m] = 2
            ordre.append(m)

        for m in depart:
            visiter(m, [])
        return ordre
