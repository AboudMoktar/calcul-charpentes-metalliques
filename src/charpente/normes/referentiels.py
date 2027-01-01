"""Référentiels réglementaires et paramètres nationaux.

Chaque famille de textes reste séparée : une vérification appartient à un seul référentiel, et les coefficients de l'un ne servent jamais à l'autre.
Un domaine « non réalisé » n'a aucune règle programmée : il figure ici comme emplacement prévu et refuse tout calcul.
Les valeurs par défaut des paramètres nationaux sont les valeurs RECOMMANDÉES par les Eurocodes. Le logiciel ne connaît aucune annexe nationale.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ..domaine.erreurs import DonneesInvalides

REALISE, NON_REALISE = "Opérationnel", "Non réalisé"


@dataclass(frozen=True)
class Domaine:
    cle: str
    referentiel: str
    nom: str
    texte: str
    statut: str
    limites: str
    calcul: Callable | None = None  # point d'entrée d'un futur module


DOMAINES = {d.cle: d for d in (
    Domaine("en1990", "Eurocodes", "Bases de calcul, combinaisons", "EN 1990:2002", REALISE, "Combinaisons (6.10) ou (6.10a) et (6.10b), (6.11b), (6.12b), (6.14b) à (6.16b), jeu C pour le sol. Édition de 2002 avec son amendement A1 : la nouvelle génération (EN 1990:2023) n'est pas programmée."),
    Domaine("en1991-1-3", "Eurocodes", "Neige", "EN 1991-1-3:2003", REALISE, "Toitures à un ou deux versants et noues. Accumulations contre obstacles, neige exceptionnelle et débords non traités."),
    Domaine("en1991-1-4", "Eurocodes", "Vent", "EN 1991-1-4:2005", REALISE, "Bâtiments fermés ou à face dominante, un ou deux versants, terrasse. Effets dynamiques (cscd) et effets de site non traités."),
    Domaine("en1993-1-1", "Eurocodes", "Barres en acier", "EN 1993-1-1:2005", REALISE, "Sections de classe 1 à 4, la classe 4 en compression seule."),
    Domaine("en1993-1-8", "Eurocodes", "Assemblages en acier", "EN 1993-1-8:2005", REALISE, "Types listés dans l'écran « Assemblages ». Rigidité des nœuds non calculée."),
    Domaine("cm66", "Règles CM66", "Constructions en acier", "Règles CM66 et additif 80", NON_REALISE, "Aucune règle programmée. Leur texte est nécessaire pour les écrire."),
    Domaine("nv65", "Règles NV65", "Neige et vent", "Règles NV65", NON_REALISE, "Aucune règle programmée. Leur texte est nécessaire pour les écrire."),
    Domaine("fatigue", "Eurocodes", "Fatigue", "EN 1993-1-9", NON_REALISE, "Emplacement prévu. Nécessaire pour les poutres de roulement."),
    Domaine("incendie", "Eurocodes", "Résistance au feu", "EN 1993-1-2", NON_REALISE, "Emplacement prévu."),
    Domaine("seisme", "Eurocodes", "Séisme", "EN 1998-1:2004", REALISE, "Structures peu dissipatives (DCL) : forces latérales et analyse modale spectrale. Ni ductilité, ni règles de détail des classes DCM et DCH."),
    Domaine("ancrages", "Eurocodes", "Ancrages dans le béton", "EN 1992-4:2018", REALISE, "Tiges à tête, sans armature d'ancrage. Tiges scellées ou chevilles non traitées."),
)}


def calculer(cle: str, *args, **k):
    """Appelle le module d'un domaine. Refuse clairement ceux qui n'existent pas."""
    d = DOMAINES.get(cle)
    if d is None:
        raise DonneesInvalides(f"Domaine réglementaire inconnu : {cle}.")
    if d.calcul is None:
        raise DonneesInvalides(f"{d.nom} ({d.texte}) : " + ("aucun calcul n'est programmé dans cette version." if d.statut == NON_REALISE else "ce domaine se calcule depuis son écran."))
    return d.calcul(*args, **k)


@dataclass(frozen=True)
class Parametre:
    nom: str
    recommande: float
    clause: str
    mini: float
    maxi: float


PARAMETRES = {
    "gamma_g_sup": Parametre("γG, action permanente défavorable", 1.35, "EN 1990, tableau A1.2(B)", 1.0, 2.0),
    "gamma_g_inf": Parametre("γG, action permanente favorable", 1.0, "EN 1990, tableau A1.2(B)", 0.5, 1.0),
    "gamma_q": Parametre("γQ, actions variables", 1.5, "EN 1990, tableau A1.2(B)", 1.0, 2.0),
    "xi": Parametre("ξ, réduction de γG dans (6.10b)", 0.85, "EN 1990, tableau A1.2(B), note 2", 0.75, 1.0),
    "gamma_g_geo": Parametre("γG, jeu C (sol, approche 1)", 1.0, "EN 1990, tableau A1.2(C)", 1.0, 1.35),
    "gamma_q_geo": Parametre("γQ, jeu C (sol, approche 1)", 1.3, "EN 1990, tableau A1.2(C)", 1.0, 1.5),
    "gamma_g_sup_equ": Parametre("γG, équilibre EQU, part qui renverse", 1.10, "EN 1990, tableau A1.2(A)", 1.0, 1.5),
    "gamma_g_inf_equ": Parametre("γG, équilibre EQU, part qui retient", 0.90, "EN 1990, tableau A1.2(A)", 0.5, 1.0),
    "gamma_pont": Parametre("γQ, ponts roulants", 1.35, "EN 1991-3, tableau A.1", 1.0, 2.0),
    "gamma_m0": Parametre("γM0, section", 1.0, "EN 1993-1-1, 6.1(1)", 1.0, 1.5),
    "gamma_m1": Parametre("γM1, stabilité", 1.0, "EN 1993-1-1, 6.1(1)", 1.0, 1.5),
    "gamma_m2": Parametre("γM2, rupture et assemblages", 1.25, "EN 1993-1-1, 6.1(1) ; EN 1993-1-8, 2.2(2)", 1.0, 1.75),
    "phi0": Parametre("φ0, défaut d'aplomb initial", 1 / 200, "EN 1993-1-1, 5.3.2(3)", 1 / 500, 1 / 100),
    "alpha_cr": Parametre("αcr au-delà duquel le premier ordre suffit", 10.0, "EN 1993-1-1, 5.2.1(3)", 5.0, 20.0),
    **{f"e0_{c}": Parametre(f"e0/L, défaut en arc, courbe {c}, analyse élastique", 1 / n, "EN 1993-1-1, 5.3.2(3), tableau 5.1", 1 / 1000, 1 / 50) for c, n in (("a0", 350), ("a", 300), ("b", 250), ("c", 200), ("d", 150))},
    "gamma_c": Parametre("γc, béton sous les platines", 1.5, "EN 1992-1-1, tableau 2.1N", 1.2, 2.0),
    "rho": Parametre("ρ, masse volumique de l'air (kg/m³)", 1.25, "EN 1991-1-4, 4.5(1)", 1.0, 1.4),
    "kl": Parametre("kl, turbulence", 1.0, "EN 1991-1-4, 4.4(1)", 0.5, 1.5),
    "ce": Parametre("Ce, exposition de la neige", 1.0, "EN 1991-1-3, 5.2(7), site normal", 0.7, 1.3),
    "alpha_A_k": Parametre("k dans αA = k·ψ0 + A0/A, réduction selon l'aire chargée", 5 / 7, "EN 1991-1-1, 6.3.1.2(10)", 0.5, 1.5),
    "alpha_A_0": Parametre("A0 dans αA (m²)", 10.0, "EN 1991-1-1, 6.3.1.2(10)", 1.0, 20.0),
    "alpha_A_min": Parametre("αA minimal, catégories C et D", 0.6, "EN 1991-1-1, 6.3.1.2(10)", 0.5, 1.0),
    "alpha_n_a": Parametre("a dans αn = a + b/n, réduction selon le nombre d'étages ; ψ0 par défaut", 0.7, "EN 1991-1-1, 6.3.1.2(11)", 0.3, 1.0),
    "alpha_n_b": Parametre("b dans αn ; 2·(1 - ψ0) par défaut", 0.6, "EN 1991-1-1, 6.3.1.2(11)", 0.0, 2.0),
    "ct": Parametre("Ct, coefficient thermique", 1.0, "EN 1991-1-3, 5.2(8)", 0.5, 1.0),
}


class Annexe(BaseModel):
    """Paramètres nationaux d'un projet. Seules les valeurs qui diffèrent des recommandations sont gardées."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    nom: str = ""  # « NF EN 1993-1-1/NA », « NA to BS EN… »
    edition: str = ""
    confirmee: bool = False
    par: str = ""
    le: str = ""
    valeurs: dict[str, float] = Field(default_factory=dict)
    psi: dict[str, tuple[float, float, float]] = Field(default_factory=dict)
    expression: Literal["6.10", "6.10ab", "6.10a permanentes seules"] = "6.10"  # choix national, tableau A1.2(B), note 1
    accident: Literal["psi1", "psi2"] = "psi1"  # action variable dominante en situation accidentelle : ψ1 ou ψ2, choix national (tableau A1.3)

    @model_validator(mode="after")
    def _bornes(self):
        for k, v in self.valeurs.items():
            if k not in PARAMETRES:
                raise ValueError(f"paramètre national inconnu : {k}")
            p = PARAMETRES[k]
            if not p.mini - 1e-12 <= v <= p.maxi + 1e-12:
                raise ValueError(f"{p.nom} : valeur attendue entre {p.mini:g} et {p.maxi:g}")
        if any(not 0 <= x <= 1.0 for t in self.psi.values() for x in t):
            raise ValueError("ψ : valeurs attendues entre 0 et 1")
        if self.confirmee and not (self.nom.strip() and self.par.strip()):
            raise ValueError("une annexe confirmée a un nom et un responsable")
        return self

    def v(self, code: str) -> float:
        return self.valeurs.get(code, PARAMETRES[code].recommande)

    @property
    def intitule(self) -> str:
        return (f"{self.nom}{', ' + self.edition if self.edition else ''}" if self.nom else "valeurs recommandées des Eurocodes, sans annexe nationale")

    def origine(self, clause: str = "") -> str:
        return (f"{clause} ; " if clause else "") + self.intitule + ("" if self.confirmee else " (NON CONFIRMÉE)")

    def avertissement(self) -> str:
        if self.confirmee:
            return f"Paramètres nationaux : {self.intitule}, confirmés par {self.par}{' le ' + self.le if self.le else ''}."
        return (f"ANNEXE NATIONALE NON CONFIRMÉE : calculs faits avec {self.intitule if not self.nom else 'les valeurs saisies pour ' + self.intitule}. "
                "Ils ne valent pour aucun pays tant que l'annexe applicable n'est pas renseignée et confirmée (écran « Hypothèses »).")
