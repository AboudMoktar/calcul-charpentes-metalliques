"""Statuts officiels. Un statut n'est jamais déduit « au mieux » : chaque passage est contrôlé."""

from enum import StrEnum


class StatutMoteur(StrEnum):
    EN_ATTENTE = "En attente d'intégration"
    EN_PREPARATION = "En préparation"
    INTEGRE = "Intégré"
    EN_VALIDATION = "En cours de validation"
    VALIDE = "Validé"
    SUSPENDU = "Suspendu"
    ERREUR = "Erreur"


# Passages autorisés. « Validé » ne s'atteint que depuis « En cours de validation »
# (concordance réussie) ou en levant une suspension.
TRANSITIONS_MOTEUR: dict[StatutMoteur, set[StatutMoteur]] = {
    StatutMoteur.EN_ATTENTE: {StatutMoteur.EN_PREPARATION, StatutMoteur.INTEGRE},
    StatutMoteur.EN_PREPARATION: {StatutMoteur.INTEGRE, StatutMoteur.EN_ATTENTE, StatutMoteur.ERREUR},
    StatutMoteur.INTEGRE: {StatutMoteur.EN_VALIDATION, StatutMoteur.EN_PREPARATION, StatutMoteur.INTEGRE,
                           StatutMoteur.SUSPENDU, StatutMoteur.ERREUR, StatutMoteur.EN_ATTENTE},
    StatutMoteur.EN_VALIDATION: {StatutMoteur.VALIDE, StatutMoteur.INTEGRE, StatutMoteur.EN_VALIDATION,
                                 StatutMoteur.SUSPENDU, StatutMoteur.ERREUR, StatutMoteur.EN_ATTENTE},
    StatutMoteur.VALIDE: {StatutMoteur.SUSPENDU, StatutMoteur.INTEGRE, StatutMoteur.EN_VALIDATION,
                          StatutMoteur.ERREUR, StatutMoteur.EN_ATTENTE},
    StatutMoteur.SUSPENDU: {StatutMoteur.EN_VALIDATION, StatutMoteur.INTEGRE, StatutMoteur.ERREUR,
                            StatutMoteur.EN_ATTENTE},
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
