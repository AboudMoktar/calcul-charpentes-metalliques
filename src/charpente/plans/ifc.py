"""IFC : extraction des barres si le composant optionnel IfcOpenShell est présent (non fourni dans l'installateur)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ..domaine.erreurs import DonneesInvalides

NATURES = {"IfcBeam": "Poutre", "IfcColumn": "Poteau", "IfcMember": "Barre"}


@dataclass
class BarreIfc:
    identifiant: str
    nature: str
    nom: str
    profil_lu: str
    longueur: float | None
    unite: str


def disponible() -> bool:
    try:
        import ifcopenshell  # noqa: F401

        return True
    except ImportError:
        return False


def lire(chemin: Path) -> list[BarreIfc]:
    if not disponible():
        raise DonneesInvalides("Lecture IFC en attente : le composant IfcOpenShell n'est pas installé dans cette version.")
    import ifcopenshell
    import ifcopenshell.util.element as ue
    import ifcopenshell.util.unit as uu

    try:
        f = ifcopenshell.open(str(chemin))
    except Exception as e:
        raise DonneesInvalides("Fichier IFC illisible.") from e
    echelle, r = uu.calculate_unit_scale(f), []
    for classe, nature in NATURES.items():
        for e in f.by_type(classe):
            profil = ""
            m = ue.get_material(e)
            if m is not None and m.is_a("IfcMaterialProfileSetUsage"):
                m = m.ForProfileSet
            if m is not None and m.is_a("IfcMaterialProfileSet"):
                for mp in m.MaterialProfiles or []:
                    profil = (mp.Profile and mp.Profile.ProfileName) or mp.Name or ""
            q = ue.get_psets(e, qtos_only=True)
            lg = next((v["Length"] for v in q.values() if isinstance(v.get("Length"), (int, float))), None)
            r.append(BarreIfc(e.GlobalId, nature, e.Tag or e.Name or "", profil or (e.ObjectType or ""),
                              lg * echelle if lg else None, "m"))
    return r
