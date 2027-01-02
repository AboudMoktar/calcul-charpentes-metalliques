"""De quoi dépend chaque résultat. Une seule réponse, pour les services, les écrans et l'enchaînement automatique.

La règle est écrite par exclusion : un résultat dépend de tout le modèle, sauf des données citées ici. Oublier une exclusion fait recalculer pour rien ; en ajouter une à tort garderait un résultat périmé.
C'est pourquoi un essai fait tourner chaque calcul sur un modèle qui note ce qui est lu, et refuse toute exclusion d'une donnée lue (tests/test_dependances.py)."""

from __future__ import annotations

import hashlib
import json

from .modele import ModeleStructure

_NOTES = {"programme", "conception", "selection", "groupes_charges", "incompatibles", "independances", "batiment", "equipements", "variantes"}  # comptes rendus, et réglages qui n'agissent que par les combinaisons
CONTROLE = {"annexe", "approche_sol", "assemblages", "batiment", "bracons", "fondations", "format", "reglages", "seisme", "selection", "sols", "variantes"}  # seules données que le contrôle avant calcul ne lit pas
_CHARGES = {"cas", "charges_points", "charges_barres", "charges_panneaux", "surfaces", "deplacements_imposes", "combinaisons", "seisme"}
EXCLUS: dict[str, set[str]] = {
    "barres": _NOTES | {"assemblages", "fondations", "sols", "approche_sol", "phases"},  # seuls y sont lus les boulons des cornières et αcr : ils sont ajoutés à la clé
    "assemblages": _NOTES | {"fondations", "sols", "approche_sol", "phases"},
    "fondations": _NOTES | {"verifications", "bracons", "phases"},
    "documents": _NOTES - {"batiment"} | _CHARGES | {"sols", "approche_sol", "phases", "panneaux", "options", "verifications", "annexe"},  # un bâtiment à étages a un plan par plancher
}


def cle_controle(m: ModeleStructure) -> str:
    """Empreinte de ce que lit le contrôle avant calcul. Des vérifications, il ne lit que la place des maintiens : changer une limite de flèche ne doit pas tout refaire."""
    d = m.model_dump(mode="json", exclude=CONTROLE | {"verifications"})
    d["maintiens"] = [[v.barre, [t.x for t in v.maintiens]] for v in m.verifications if v.maintiens]
    return hashlib.sha256(json.dumps(d, sort_keys=True).encode()).hexdigest()


def cle(m: ModeleStructure, resultat: str, *autres: str) -> str:
    """Empreinte de tout ce dont ce résultat dépend dans le modèle, et des autres clés données (analyse, catalogues)."""
    d = m.model_dump(mode="json", exclude=EXCLUS[resultat])
    d.setdefault("options", {})
    d = ModeleStructure._sans_etiquettes(ModeleStructure._sans_neuf(d))
    for c in d.get("cas", ()):
        for k in ("groupe", "avec", "famille", "source_distincte"):
            c.pop(k, None)
    if resultat == "barres":
        from .verification import _galets, boulons_par_aile

        d["boulons"] = boulons_par_aile(m)
        d["galets"] = sorted(_galets(m).items())  # poutres de roulement, d'après les ponts déclarés
        d["alpha_cr"] = (m.selection or {}).get("alpha_cr")  # lu par le contrôle du défaut en arc
    return hashlib.sha256(json.dumps([d, *autres], sort_keys=True).encode()).hexdigest()
