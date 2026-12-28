"""Qualification des résultats : une seule règle pour les barres, les assemblages, les ancrages et le projet.

Deux questions distinctes, jamais confondues :
- l'issue d'un contrôle : satisfait, partiel (méthode hors norme, non validée), échec, non vérifié, non applicable (avec sa raison) ;
- la maturité de la méthode employée : ce qui prouve qu'elle est juste.

Règle : un contrôle obligatoire absent, incomplet ou non exécuté rend l'ensemble « Non vérifié ». Un taux, si bas soit-il, ne le cache jamais.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from enum import StrEnum


class Statut(StrEnum):
    NON_DEVELOPPE = "Non développé"
    EN_DEVELOPPEMENT = "En développement"
    IMPLEMENTE = "Implémenté, non validé"
    CAS_REFERENCE = "Validé sur cas de référence"
    VALIDE_PERIMETRE = "Validé dans son périmètre déclaré"
    NON_VERIFIE = "Non vérifié"
    PARTIEL = "Partiel, méthode hors norme"
    ECHEC = "Échec"
    NON_APPLICABLE = "Non applicable"


MATURITES = (Statut.NON_DEVELOPPE, Statut.EN_DEVELOPPEMENT, Statut.IMPLEMENTE, Statut.CAS_REFERENCE, Statut.VALIDE_PERIMETRE)  # de la moins à la plus prouvée


@dataclass
class Controle:
    code: str
    libelle: str
    article: str
    taux: float | None  # None : non vérifié, ou non applicable si `sans_objet` en donne la raison
    source: str = ""
    x: float | None = None
    formule: str = ""
    valeurs: dict[str, tuple[float, str]] = field(default_factory=dict)
    motif: str = ""
    sans_objet: str = ""  # justification : le contrôle ne s'applique pas à ce cas
    partiel: str = ""  # méthode hors norme, non validée : pourquoi un taux inférieur à 1 ne vaut pas une vérification normative
    remplie: bool = False  # condition d'application contrôlée et remplie : satisfait, sans taux de résistance à comparer aux autres

    def __post_init__(self):
        if self.taux is not None and self.taux != self.taux:  # taux indéfini : ni satisfait, ni comparable aux autres ; il se perdrait dans un maximum
            self.taux, self.motif = None, self.motif or "taux indéfini : données incompatibles entre elles"
        if self.taux is not None and self.sans_objet:
            raise ValueError(f"{self.code} : un contrôle calculé ne peut pas être sans objet.")
        if self.remplie and (self.taux is not None or self.sans_objet):
            raise ValueError(f"{self.code} : une condition remplie n'a ni taux, ni raison d'être sans objet.")

    @property
    def etat(self) -> str:
        if self.sans_objet:
            return "non_applicable"
        if self.remplie:
            return "satisfait"
        return "non_traite" if self.taux is None else "non_satisfait" if self.taux > 1.0 else "partiel" if self.partiel else "satisfait"

    @property
    def remarque(self) -> str:
        """Ce qui accompagne le contrôle partout où il est montré : écran, note, classeur."""
        return " ".join(x for x in (f"PARTIEL, hors norme : {self.partiel}." if self.partiel else "", self.motif, f"Sans objet : {self.sans_objet}" if self.sans_objet else "") if x)

    @property
    def statut(self) -> Statut:
        """Issue du contrôle ; satisfait, il porte la maturité de sa méthode."""
        return {"non_applicable": Statut.NON_APPLICABLE, "non_traite": Statut.NON_VERIFIE, "non_satisfait": Statut.ECHEC, "partiel": Statut.PARTIEL}.get(self.etat) or maturite(self)


PARTIEL = "Partiel"  # état d'une barre ou d'un assemblage ; jamais « Contrôles satisfaits »


def garder_le_pire(pires: dict[str, Controle], c: Controle) -> None:
    """Retient pour chaque code le cas le plus défavorable : non vérifié, puis plus fort taux, puis sans objet."""
    v = pires.get(c.code)
    rang = lambda z: (2, 0.0) if z.etat == "non_traite" else (0, 0.0) if z.etat == "non_applicable" else (1, z.taux or 0.0)  # noqa: E731
    if v is None or rang(c) > rang(v):
        pires[c.code] = c


def ordonner(cs: Iterable[Controle]) -> list[Controle]:
    """Non vérifiés d'abord, puis du plus fort au plus faible taux, sans objet à la fin."""
    return sorted(cs, key=lambda c: ({"non_traite": 0, "non_applicable": 2}.get(c.etat, 1), -(c.taux or 0.0)))


def etat_global(controles: Iterable[Controle]) -> str:
    """« Non satisfait » dès qu'un contrôle échoue ; « Incomplet » si un contrôle n'est pas vérifié, ou s'il n'y en a aucun ; « Partiel » si un contrôle repose sur une méthode hors norme non validée."""
    e = {c.etat for c in controles} - {"non_applicable"}
    return "Non satisfait" if "non_satisfait" in e else "Incomplet" if "non_traite" in e or not e else PARTIEL if "partiel" in e else "Contrôles satisfaits"


# ------------------------------------------------------------------ maturité des méthodes


@dataclass(frozen=True)
class Methode:
    """Ce qui est prouvé d'une méthode de calcul. `references` : exemples publiés rejoués par les essais."""

    statut: Statut
    references: str = ""
    perimetre: str = ""
    valide_par: str = ""  # personne qualifiée et indépendante ; seule elle permet « Validé dans son périmètre déclaré »

    def __post_init__(self):
        if self.statut == Statut.VALIDE_PERIMETRE and not (self.valide_par.strip() and self.perimetre.strip()):
            raise ValueError("Une méthode validée dans son périmètre a un valideur nommé et un périmètre écrit.")
        if self.statut == Statut.CAS_REFERENCE and not self.references.strip():
            raise ValueError("Une méthode validée sur cas de référence cite ces cas.")


_registre: dict[str, Methode] = {}


def declarer(methode: Methode, *codes: str) -> None:
    for c in codes:
        _registre[c] = methode


def methode(domaine: str, code: str) -> Methode:
    """Méthode déclarée pour ce contrôle, puis pour tout son domaine ; à défaut : implémentée, non validée."""
    return _registre.get(f"{domaine}:{code}") or _registre.get(f"{domaine}:*") or Methode(Statut.IMPLEMENTE)


def maturite(c: Controle, domaine: str = "") -> Statut:
    return methode(domaine, c.code).statut if domaine else Statut.IMPLEMENTE


@dataclass
class Qualification:
    """Statut d'un élément : l'issue de ses contrôles, puis la méthode la moins prouvée parmi celles qui ont servi."""

    statut: Statut
    taux: float | None
    non_verifies: list[str] = field(default_factory=list)
    echecs: list[str] = field(default_factory=list)
    partiels: list[str] = field(default_factory=list)

    @property
    def conforme(self) -> bool:
        """Vrai seulement si tout est vérifié, satisfait, et si chaque méthode a été validée par une personne nommée."""
        return self.statut == Statut.VALIDE_PERIMETRE

    @property
    def texte(self) -> str:
        if self.statut == Statut.ECHEC:
            return "Échec : " + ", ".join(self.echecs[:4])
        if self.statut == Statut.NON_VERIFIE:
            return "Non vérifié : " + ", ".join(self.non_verifies[:4] or ["aucun contrôle"])
        if self.statut == Statut.PARTIEL:
            return "Partiel, méthode hors norme non validée : " + ", ".join(self.partiels[:4]) + ". À justifier par un autre moyen"
        return f"Contrôles satisfaits. Méthode la moins prouvée : {self.statut.value.lower()}"


def qualifier(controles: Iterable[Controle], domaine: str = "", motif: str = "") -> Qualification:
    """motif : vérification impossible ou élément exclu ; l'élément est alors non vérifié, quels que soient ses contrôles."""
    cs = [c for c in controles if c.etat != "non_applicable"]
    t = max((c.taux for c in cs if c.taux is not None), default=None)
    ko, nv = [c.libelle for c in cs if c.etat == "non_satisfait"], [c.libelle for c in cs if c.etat == "non_traite"]
    pa = [c.libelle for c in cs if c.etat == "partiel"]
    if ko:
        return Qualification(Statut.ECHEC, t, nv, ko, pa)
    if motif or nv or not cs:
        return Qualification(Statut.NON_VERIFIE, t, [*([motif] if motif else []), *nv], ko, pa)
    if pa:
        return Qualification(Statut.PARTIEL, t, [], [], pa)
    return Qualification(min((maturite(c, domaine) for c in cs), key=MATURITES.index), t)


def reunir(qs: Iterable[Qualification], manques: Iterable[str] = ()) -> Qualification:
    """Statut d'un ensemble : le plus défavorable. `manques` : ce que le projet exige et que rien ne vérifie."""
    qs, manques = list(qs), list(manques)
    t = max((q.taux for q in qs if q.taux is not None), default=None)
    ko, nv = [x for q in qs for x in q.echecs], [*manques, *(x for q in qs for x in q.non_verifies)]
    uniques = lambda v: list(dict.fromkeys(v))  # noqa: E731
    pa = uniques(x for q in qs for x in q.partiels)
    if any(q.statut == Statut.ECHEC for q in qs):
        return Qualification(Statut.ECHEC, t, uniques(nv), uniques(ko), pa)
    if not qs or nv or any(q.statut == Statut.NON_VERIFIE for q in qs):
        return Qualification(Statut.NON_VERIFIE, t, uniques(nv), [], pa)
    if any(q.statut == Statut.PARTIEL for q in qs):
        return Qualification(Statut.PARTIEL, t, [], [], pa)
    return Qualification(min((q.statut for q in qs), key=MATURITES.index), t)


# ------------------------------------------------------------------ contrôles obligatoires


@dataclass(frozen=True)
class Exigence:
    """Contrôle qui doit figurer au résultat. codes : l'un d'eux suffit. si : condition sur la sollicitation ; None : toujours."""

    codes: tuple[str, ...]
    libelle: str
    article: str
    si: Callable[..., bool] | None = None


def completer(controles: list[Controle], exigences: Iterable[Exigence], **sollicitation) -> list[Controle]:
    """Ajoute « non vérifié » pour chaque contrôle obligatoire que le calcul n'a pas rendu : un oubli du code devient visible au lieu de passer pour un succès."""
    faits = {c.code for c in controles}
    manque = [Controle(x.codes[0], x.libelle, x.article, None, motif="contrôle obligatoire que le calcul n'a pas rendu")
              for x in exigences if not faits & set(x.codes) and (x.si is None or x.si(**sollicitation))]
    return [*controles, *manque]
