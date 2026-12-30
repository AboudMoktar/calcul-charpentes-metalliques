"""De quoi dépend chaque résultat. Une seule réponse, pour les services, les écrans et l'enchaînement automatique.

La règle est écrite par exclusion : un résultat dépend de tout le modèle, sauf des données citées ici. Oublier une exclusion fait recalculer pour rien ; en ajouter une à tort garderait un résultat périmé.
C'est pourquoi un essai fait tourner chaque calcul sur un modèle qui note ce qui est lu, et refuse toute exclusion d'une donnée lue (tests/test_dependances.py)."""

from __future__ import annotations

import hashlib
import json

from .modele import ModeleStructure

_NOTES = {"programme", "conception", "selection"}  # compte rendu de ce qui a produit le modèle
_CHARGES = {"cas", "charges_points", "charges_barres", "charges_panneaux", "surfaces", "deplacements_imposes", "combinaisons", "seisme"}
EXCLUS: dict[str, set[str]] = {
    "barres": _NOTES | {"assemblages", "fondations", "sols", "approche_sol", "phases"},  # seuls y sont lus les boulons des cornières et αcr : ils sont ajoutés à la clé
    "assemblages": _NOTES | {"fondations", "sols", "approche_sol", "phases"},
    "fondations": _NOTES | {"verifications", "bracons", "phases"},
    "documents": _NOTES | _CHARGES | {"sols", "approche_sol", "phases", "panneaux", "options", "verifications", "annexe"},
}


def cle(m: ModeleStructure, resultat: str, *autres: str) -> str:
    """Empreinte de tout ce dont ce résultat dépend dans le modèle, et des autres clés données (analyse, catalogues)."""
    d = m.model_dump(mode="json", exclude=EXCLUS[resultat])
    d.setdefault("options", {})
    d = ModeleStructure._sans_neuf(d)
    if resultat == "barres":
        from .verification import boulons_par_aile

        d["boulons"] = boulons_par_aile(m)
        d["alpha_cr"] = (m.selection or {}).get("alpha_cr")  # lu par le contrôle du défaut en arc
    return hashlib.sha256(json.dumps([d, *autres], sort_keys=True).encode()).hexdigest()
