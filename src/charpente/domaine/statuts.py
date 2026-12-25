"""Statuts officiels. Un statut n'est jamais déduit « au mieux » : chaque passage est contrôlé."""

from enum import StrEnum


class StatutMoteur(StrEnum):
    EN_ATTENTE = "En attente d'intégration"
    EN_PREPARATION = "Préparé"
    INTEGRE = "Intégré"
    EN_VALIDATION = "En validation"
    VALIDE = "Validé"
    SUSPENDU = "Suspendu"
    OBSOLETE = "Obsolète"
    ERREUR = "En erreur"

    @classmethod
    def _missing_(cls, valeur):
        """Libellés de la version 0.1.0, encore présents dans les résultats historiques (qui ne sont jamais réécrits)."""
        return {"En préparation": cls.EN_PREPARATION, "En cours de validation": cls.EN_VALIDATION, "Erreur": cls.ERREUR}.get(valeur)


# Passages autorisés. « Validé » ne s'atteint que depuis « En validation »
# (concordance réussie) ou en levant une suspension.
TRANSITIONS_MOTEUR: dict[StatutMoteur, set[StatutMoteur]] = {
    StatutMoteur.EN_ATTENTE: {StatutMoteur.EN_PREPARATION, StatutMoteur.INTEGRE, StatutMoteur.OBSOLETE},
    StatutMoteur.EN_PREPARATION: {StatutMoteur.INTEGRE, StatutMoteur.EN_ATTENTE, StatutMoteur.ERREUR},
    StatutMoteur.INTEGRE: {StatutMoteur.EN_VALIDATION, StatutMoteur.EN_PREPARATION, StatutMoteur.INTEGRE,
                           StatutMoteur.SUSPENDU, StatutMoteur.ERREUR, StatutMoteur.EN_ATTENTE, StatutMoteur.OBSOLETE},
    StatutMoteur.EN_VALIDATION: {StatutMoteur.VALIDE, StatutMoteur.INTEGRE, StatutMoteur.EN_VALIDATION,
                                 StatutMoteur.SUSPENDU, StatutMoteur.ERREUR, StatutMoteur.EN_ATTENTE, StatutMoteur.OBSOLETE},
    StatutMoteur.VALIDE: {StatutMoteur.SUSPENDU, StatutMoteur.INTEGRE, StatutMoteur.EN_VALIDATION,
                          StatutMoteur.ERREUR, StatutMoteur.EN_ATTENTE, StatutMoteur.OBSOLETE},
    StatutMoteur.SUSPENDU: {StatutMoteur.EN_VALIDATION, StatutMoteur.INTEGRE, StatutMoteur.ERREUR,
                            StatutMoteur.EN_ATTENTE, StatutMoteur.OBSOLETE},
    StatutMoteur.OBSOLETE: {StatutMoteur.EN_VALIDATION, StatutMoteur.EN_ATTENTE, StatutMoteur.ERREUR},
    StatutMoteur.ERREUR: {StatutMoteur.INTEGRE, StatutMoteur.EN_ATTENTE, StatutMoteur.SUSPENDU},
}

EXECUTABLES_EN_ESSAI = {StatutMoteur.INTEGRE, StatutMoteur.EN_VALIDATION, StatutMoteur.VALIDE}


class NiveauResultat(StrEnum):
    """Ce qui a réellement été fait — jamais un simple « Conforme »."""

    CALCUL_IMPOSSIBLE = "Calcul impossible"
    NON_CONCLUANT = "Résultat non concluant"
    CALCUL_NUMERIQUE = "Calcul numérique effectué"
    VERIFICATION_STRUCTURELLE = "Vérification structurelle effectuée"
    VERIFICATION_REGLEMENTAIRE = "Vérification réglementaire effectuée"
    VALIDE = "Résultat validé"


class ModeCalcul(StrEnum):
    PRODUCTION = "Production"
    ESSAI = "Essai (moteur non validé)"
