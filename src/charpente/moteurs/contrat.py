"""Contrat commun à tous les moteurs, sans limite de nombre : entrées, sorties, contrôles et niveau de résultat.

Le reste du logiciel ne connaît que ce contrat. Il ignore comment un moteur calcule.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from abc import ABC, abstractmethod
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ..domaine.erreurs import DonneesInvalides, ErreurCharpente, ErreurUnite, MoteurIndisponible
from ..domaine.statuts import ModeCalcul, NiveauResultat, StatutMoteur
from ..domaine.unites import SANS_UNITE, compatibles, convertir, unite_valide

# M0001, M0002… sans maximum. Les identifiants à deux chiffres de la version 0.1.0 restent lus.
FORME_IDENTIFIANT = re.compile(r"M\d{2,}")


def identifiant_valide(v: str) -> bool:
    return bool(FORME_IDENTIFIANT.fullmatch(v))


Valeur = float | bool | str | None


class _Modele(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)


class Grandeur(_Modele):
    """Une valeur ne circule jamais sans son unité ni son origine."""

    valeur: Valeur = None
    unite: str = SANS_UNITE
    origine: str = "Saisie"


RoleEntree = Literal["geometrie", "profil", "materiau", "hypothese", "charge", "parametre"]


class SpecEntree(_Modele):
    code: str = Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")
    libelle: str = Field(min_length=1)
    type: Literal["nombre", "texte", "booleen"] = "nombre"
    unite: str = SANS_UNITE
    role: RoleEntree = "parametre"
    obligatoire: bool = True
    minimum: float | None = None
    maximum: float | None = None
    choix: list[str] = Field(default_factory=list)
    source: str = Field("", description="Liaison automatique : profil.Iy, materiau.fy, element.longueur, "
                                        "hypothese.CODE, charge.CODE, analyse.N_max, "
                                        "moteur.M0003.sortie.X. Vide : saisie.")
    description: str = ""

    @field_validator("unite")
    @classmethod
    def _unite(cls, v):
        if not unite_valide(v):
            raise ValueError(f"unité non reconnue : {v}")
        return v or SANS_UNITE

    @model_validator(mode="after")
    def _bornes(self):
        if self.minimum is not None and self.maximum is not None and self.minimum > self.maximum:
            raise ValueError("le minimum dépasse le maximum")
        return self


class SpecSortie(_Modele):
    code: str = Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")
    libelle: str = Field(min_length=1)
    unite: str = SANS_UNITE
    nature: Literal["resultat", "intermediaire", "taux_travail", "verification"] = "resultat"
    # Taux de travail : le seuil est déclaré par l'intégrateur, jamais supposé par le logiciel.
    seuil: float | None = None
    # Vérification : valeurs renvoyées par le classeur qui signifient « satisfait » / « non satisfait ».
    valeurs_ok: list[str] = Field(default_factory=list)
    valeurs_nok: list[str] = Field(default_factory=list)
    portee: Literal["structurelle", "reglementaire"] = "structurelle"
    reference: str = Field("", description="Article de norme ; obligatoire si la portée est réglementaire")
    tolerance_absolue: float = 1e-9

    @field_validator("unite")
    @classmethod
    def _unite(cls, v):
        if not unite_valide(v):
            raise ValueError(f"unité non reconnue : {v}")
        return v or SANS_UNITE

    @model_validator(mode="after")
    def _coherence(self):
        if self.nature == "taux_travail" and self.seuil is None:
            raise ValueError(f"« {self.libelle} » : un taux de travail exige un seuil explicite")
        if self.nature == "verification" and not self.valeurs_ok:
            raise ValueError(f"« {self.libelle} » : indiquez la valeur qui signifie « satisfait »")
        if self.portee == "reglementaire" and not self.reference.strip():
            raise ValueError(f"« {self.libelle} » : une vérification réglementaire exige sa référence normative")
        return self

    @property
    def est_verification(self) -> bool:
        return self.nature in ("taux_travail", "verification")


class Metadonnees(_Modele):
    identifiant: str
    nom: str = ""
    description: str = ""
    version: str = "0"
    categorie: str = ""
    normes: list[str] = Field(default_factory=list, description="Codes des normes que le moteur applique")
    domaine_validite: str = ""
    non_couvert: list[str] = Field(default_factory=list, description="Vérifications explicitement NON traitées")

    @field_validator("identifiant")
    @classmethod
    def _ident(cls, v):
        if not identifiant_valide(v):
            raise ValueError("identifiant attendu sous la forme M0001")
        return v


class DemandeCalcul(_Modele):
    projet_id: str
    element_id: str | None = None
    moteur_id: str
    mode: ModeCalcul = ModeCalcul.PRODUCTION
    entrees: dict[str, Grandeur] = Field(default_factory=dict)
    normes_projet: list[str] = Field(default_factory=list)
    hypotheses: list[dict[str, Any]] = Field(default_factory=list, description="Hypothèses figées au moment du calcul")

    def empreinte(self) -> str:
        """Identifie les données : si elle change, le résultat enregistré n'est plus à jour."""
        contenu = {
            "moteur": self.moteur_id,
            "entrees": {k: [v.valeur, v.unite] for k, v in sorted(self.entrees.items())},
            "normes": sorted(self.normes_projet),
            "hypotheses": self.hypotheses,
        }
        return hashlib.sha256(json.dumps(contenu, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


class Controle(_Modele):
    libelle: str
    etat: Literal["satisfait", "non_satisfait", "non_evalue"]
    portee: Literal["structurelle", "reglementaire"] = "structurelle"
    reference: str = ""
    detail: str = ""


class ResultatCalcul(_Modele):
    moteur_id: str
    moteur_nom: str = ""
    moteur_version: str = "0"
    moteur_empreinte: str = ""
    moteur_statut: StatutMoteur
    mode: ModeCalcul
    niveau: NiveauResultat
    entrees: dict[str, Grandeur] = Field(default_factory=dict)
    libelles: dict[str, str] = Field(default_factory=dict)
    sorties: dict[str, Grandeur] = Field(default_factory=dict)
    controles: list[Controle] = Field(default_factory=list)
    taux_max: float | None = None
    messages: list[str] = Field(default_factory=list)
    avertissements: list[str] = Field(default_factory=list)
    non_couvert: list[str] = Field(default_factory=list)
    normes: list[str] = Field(default_factory=list)
    domaine_validite: str = ""
    demande_empreinte: str = ""
    date: datetime = Field(default_factory=lambda: datetime.now().astimezone())
    duree_ms: float = 0.0

    @property
    def toutes_verifications_satisfaites(self) -> bool:
        return bool(self.controles) and all(c.etat == "satisfait" for c in self.controles)

    def conclusion(self) -> str:
        """Phrase de synthèse : dit ce qui a été vérifié, et ce qui ne l'a pas été."""
        if self.niveau == NiveauResultat.CALCUL_IMPOSSIBLE:
            return "Calcul impossible : " + (" ".join(self.messages) or "données insuffisantes.")
        if self.niveau == NiveauResultat.NON_CONCLUANT:
            return "Résultat non concluant : il ne doit pas être utilisé. " + " ".join(self.messages)
        prefixe = "ESSAI, moteur non validé. " if self.mode == ModeCalcul.ESSAI else ""
        if not self.controles:
            return prefixe + "Valeurs calculées, aucune vérification effectuée par ce moteur."
        ok = sum(c.etat == "satisfait" for c in self.controles)
        nok = sum(c.etat == "non_satisfait" for c in self.controles)
        phrase = f"{prefixe}{ok} vérification(s) satisfaite(s) sur {len(self.controles)}"
        phrase += f", {nok} NON SATISFAITE(S)." if nok else "."
        if self.non_couvert:
            phrase += " Non traité par ce moteur : " + ", ".join(self.non_couvert) + "."
        return phrase


class Moteur(ABC):
    """Base de tous les moteurs. `calculer` est le même pour tous ; seul `_executer` change."""

    metadonnees: Metadonnees
    entrees: list[SpecEntree]
    sorties: list[SpecSortie]
    statut: StatutMoteur = StatutMoteur.EN_ATTENTE

    @property
    def identifiant(self) -> str:
        return self.metadonnees.identifiant

    @abstractmethod
    def empreinte(self) -> str:
        """Empreinte du contenu calculant : elle change dès qu'une formule ou une liaison change."""

    @abstractmethod
    def _executer(self, valeurs: dict[str, Valeur]) -> dict[str, Any]:
        """Reçoit les entrées déjà converties dans les unités du moteur, renvoie les sorties brutes."""

    # -- contrôles communs

    def valider_entrees(self, demande: DemandeCalcul) -> tuple[dict[str, Valeur], list[str], list[str]]:
        """-> (valeurs converties, problèmes bloquants, sorties de domaine)"""
        valeurs: dict[str, Valeur] = {}
        problemes, hors_domaine = [], []
        for s in self.entrees:
            g = demande.entrees.get(s.code)
            if g is None or g.valeur is None or g.valeur == "":
                if s.obligatoire:
                    problemes.append(f"Donnée obligatoire manquante : {s.libelle}.")
                continue
            v = g.valeur
            if s.type == "nombre":
                if isinstance(v, (bool, str)):
                    problemes.append(f"{s.libelle} : un nombre est attendu.")
                    continue
                if not math.isfinite(v):
                    problemes.append(f"{s.libelle} : valeur non finie.")
                    continue
                try:
                    v = convertir(float(v), g.unite, s.unite)
                except ErreurUnite as e:
                    problemes.append(f"{s.libelle} : {e}")
                    continue
                if (s.minimum is not None and v < s.minimum) or (s.maximum is not None and v > s.maximum):
                    bornes = f"[{'-∞' if s.minimum is None else f'{s.minimum:g}'} ; " \
                             f"{'+∞' if s.maximum is None else f'{s.maximum:g}'}] {s.unite}"
                    hors_domaine.append(f"{s.libelle} = {v:g} {s.unite} est hors du domaine de validité {bornes}.")
            elif s.type == "booleen":
                if not isinstance(v, bool):
                    problemes.append(f"{s.libelle} : oui ou non attendu.")
                    continue
            else:
                v = str(v)
                if s.choix and v not in s.choix:
                    problemes.append(f"{s.libelle} : « {v} » ne fait pas partie des choix du moteur.")
                    continue
            valeurs[s.code] = v
        inconnues = set(demande.entrees) - {s.code for s in self.entrees}
        if inconnues:
            problemes.append("Entrées inconnues du moteur : " + ", ".join(sorted(inconnues)) + ".")
        return valeurs, problemes, hors_domaine

    def calculer(self, demande: DemandeCalcul) -> ResultatCalcul:
        import time

        t0 = time.perf_counter()
        m = self.metadonnees
        r = dict(
            moteur_id=m.identifiant, moteur_nom=m.nom, moteur_version=m.version, moteur_statut=self.statut,
            mode=demande.mode, entrees=demande.entrees, normes=m.normes, non_couvert=m.non_couvert,
            domaine_validite=m.domaine_validite, demande_empreinte=demande.empreinte(),
            libelles={s.code: s.libelle for s in [*self.entrees, *self.sorties]},
        )

        def fin(niveau, **k):
            return ResultatCalcul(niveau=niveau, duree_ms=(time.perf_counter() - t0) * 1000, **r, **k)

        valeurs, problemes, hors = self.valider_entrees(demande)
        if problemes:
            return fin(NiveauResultat.CALCUL_IMPOSSIBLE, messages=problemes)
        if hors:
            # Hors domaine : on n'affiche aucun chiffre, il serait trompeur.
            return fin(NiveauResultat.NON_CONCLUANT, messages=hors)
        r["moteur_empreinte"] = self.empreinte()
        try:
            brutes = self._executer(valeurs)
        except ErreurCharpente as e:
            return fin(NiveauResultat.CALCUL_IMPOSSIBLE, messages=[str(e)])
        except Exception as e:  # un moteur local défaillant ne doit jamais passer pour un résultat
            return fin(NiveauResultat.CALCUL_IMPOSSIBLE,
                       messages=[f"Le moteur {m.identifiant} s'est arrêté sur une erreur interne ({type(e).__name__})."])

        sorties, controles, messages, avert, taux = {}, [], [], [], []
        for s in self.sorties:
            v = brutes.get(s.code)
            if v is None or (isinstance(v, float) and not math.isfinite(v)) or (
                    not isinstance(v, (bool, int, float, str))):
                messages.append(f"{s.libelle} : le moteur n'a pas produit de valeur exploitable"
                                + (f" ({v})." if v is not None else "."))
                if s.est_verification:
                    controles.append(Controle(libelle=s.libelle, etat="non_evalue", portee=s.portee,
                                              reference=s.reference))
                continue
            sorties[s.code] = Grandeur(valeur=v, unite=s.unite, origine=f"Moteur {m.identifiant}")
            if s.nature == "taux_travail":
                if isinstance(v, (bool, str)):
                    controles.append(Controle(libelle=s.libelle, etat="non_evalue", portee=s.portee,
                                              reference=s.reference, detail="Valeur non numérique."))
                    continue
                ok = v <= s.seuil  # comparaison sur la valeur exacte : aucun arrondi avant décision
                taux.append(v / s.seuil if s.seuil else v)
                controles.append(Controle(
                    libelle=s.libelle, etat="satisfait" if ok else "non_satisfait", portee=s.portee,
                    reference=s.reference, detail=f"{formater(v, s.seuil)} {'≤' if ok else '>'} {s.seuil:g}".replace(".", ",")))
            elif s.nature == "verification":
                t = _norme_texte(v)
                if t in map(_norme_texte, s.valeurs_ok):
                    etat = "satisfait"
                elif t in map(_norme_texte, s.valeurs_nok):
                    etat = "non_satisfait"
                else:
                    etat = "non_evalue"
                    avert.append(f"{s.libelle} : réponse « {v} » non prévue dans l'intégration, contrôle non évalué.")
                controles.append(Controle(libelle=s.libelle, etat=etat, portee=s.portee, reference=s.reference,
                                          detail=str(v)))
        if messages or any(c.etat == "non_evalue" for c in controles):
            niveau = NiveauResultat.NON_CONCLUANT
            messages = messages or ["Au moins un contrôle n'a pas pu être évalué."]
        elif not controles:
            niveau = NiveauResultat.CALCUL_NUMERIQUE
        elif all(c.portee == "reglementaire" for c in controles) and m.normes:
            niveau = NiveauResultat.VERIFICATION_REGLEMENTAIRE
        else:
            niveau = NiveauResultat.VERIFICATION_STRUCTURELLE
        if demande.mode == ModeCalcul.ESSAI:
            avert.insert(0, "Calcul d'essai : le moteur n'est pas validé, résultat inutilisable pour un dimensionnement.")
        etrangeres = [n for n in m.normes if n not in demande.normes_projet]
        if etrangeres:
            avert.append("Norme(s) du moteur absente(s) des normes du projet : " + ", ".join(etrangeres) + ".")
        return fin(niveau, sorties=sorties, controles=controles, messages=messages, avertissements=avert,
                   taux_max=max(taux) if taux else None)


def _norme_texte(v) -> str:
    if isinstance(v, bool):
        return "vrai" if v else "faux"
    if isinstance(v, (int, float)):
        return f"{v:g}"
    t = str(v).strip().casefold()
    return {"true": "vrai", "false": "faux"}.get(t, t)


def formater(v: float, seuil: float | None = None, chiffres: int = 5) -> str:
    """Affichage qui ne masque jamais un dépassement : 1,00004 pour un seuil de 1 ne s'écrit pas « 1 »."""
    for n in range(chiffres, 16):
        t = f"{v:.{n}g}"
        x = float(t)
        if seuil is None or ((x > seuil) - (x < seuil)) == ((v > seuil) - (v < seuil)):
            return t
    return repr(v)


class MoteurEnAttente(Moteur):
    """Emplacement réservé : aucune formule, aucun résultat."""

    def __init__(self, identifiant: str, nom: str = "", categorie: str = "", description: str = ""):
        self.metadonnees = Metadonnees(identifiant=identifiant, nom=nom, categorie=categorie, description=description)
        self.entrees, self.sorties = [], []
        self.statut = StatutMoteur.EN_ATTENTE

    def empreinte(self) -> str:
        return ""

    def _executer(self, valeurs):
        raise MoteurIndisponible(f"Moteur {self.identifiant} : En attente d'intégration.")

    def calculer(self, demande: DemandeCalcul) -> ResultatCalcul:
        return ResultatCalcul(
            moteur_id=self.identifiant, moteur_statut=self.statut, mode=demande.mode,
            niveau=NiveauResultat.CALCUL_IMPOSSIBLE, entrees=demande.entrees,
            demande_empreinte=demande.empreinte(),
            messages=[f"Moteur {self.identifiant} : {self.statut.value}."])


def verifier_specifications(entrees: list[SpecEntree], sorties: list[SpecSortie]) -> None:
    pb = []
    for titre, specs in (("entrée", entrees), ("sortie", sorties)):
        codes = [s.code for s in specs]
        pb += [f"Code d'{titre} en double : {c}." if titre == "entrée" else f"Code de {titre} en double : {c}."
               for c in sorted({c for c in codes if codes.count(c) > 1})]
    if not sorties:
        pb.append("Le moteur doit déclarer au moins une sortie.")
    if pb:
        raise DonneesInvalides(pb)


__all__ = ["compatibles", "identifiant_valide", "Grandeur", "SpecEntree", "SpecSortie", "Metadonnees", "DemandeCalcul",
           "Controle", "ResultatCalcul", "Moteur", "MoteurEnAttente", "verifier_specifications", "formater"]
