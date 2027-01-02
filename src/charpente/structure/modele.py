"""Modèle de structure (géométrie, liaisons, appuis, charges). Aucun calcul ici.

Unités fixes du modèle : m, kN, kN.m, kN/m, degrés. Repère global direct, Z vertical vers le haut.
"""

from __future__ import annotations

import hashlib
import json
import math
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, field_validator, model_validator

from ..domaine.erreurs import DonneesInvalides
from ..normes.referentiels import Annexe

FORMAT = 1
DDL = ("dx", "dy", "dz", "rx", "ry", "rz")
COURBES = ("a0", "a", "b", "c", "d")  # courbes de flambement, tableau 6.1 de l'EN 1993-1-1
RELACHEMENTS = ("N", "Vy", "Vz", "Mt", "My", "Mz")
NATURES_CAS = ("Permanente", "Exploitation", "Neige", "Vent", "Thermique", "Accidentelle", "Autre")
TYPES_COMBINAISON = ("ELU", "ELS", "GEO", "Autre")  # GEO : jeu C, pour le sol seulement (approche 1 de l'EN 1997-1)
UNITES = {"longueur": "m", "force": "kN", "moment": "kN.m", "repartie": "kN/m", "angle": "°"}


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True, allow_inf_nan=False)


Nom = Field(pattern=r"^[^\s;,=][^\s;,]{0,39}$")


class Point(_M):
    id: str = Nom
    x: float
    y: float = 0.0
    z: float = 0.0

    @property
    def xyz(self) -> tuple[float, float, float]:
        return self.x, self.y, self.z


class Barre(_M):
    """Pièce physique d'un seul tenant. Elle peut passer sur plusieurs points : le modèle analytique la découpe."""

    id: str = Nom
    i: str
    j: str
    profil: str = ""  # clé du catalogue
    materiau: str = ""
    angle: float = 0.0  # rotation de la section autour de l'axe de la barre, en degrés
    relache_i: list[str] = Field(default_factory=list)
    relache_j: list[str] = Field(default_factory=list)
    nature: str = ""
    groupe: str = ""
    decalage_y: float = 0.0  # mm, de l'axe de la barre par rapport à la ligne des points, dans le repère local
    decalage_z: float = 0.0
    guid: str = ""  # identifiant IFC d'origine, conservé à l'export
    traction_seule: bool = False  # contreventement souple : exige l'analyse par combinaison
    raideur_i: dict[str, float] = Field(default_factory=dict)  # assemblage semi-rigide : « My », « Mz » ou « Mt » → kN.m/rad
    raideur_j: dict[str, float] = Field(default_factory=dict)
    cable: bool = False  # ni flexion ni compression : exige l'analyse en grands déplacements
    tension_pose: float = Field(0.0, ge=0)  # kN, effort du câble posé, ses deux bouts tenus à leur place
    surlongueur: float = Field(0.0, ge=0, le=100)  # %, longueur à vide en plus de la distance entre les deux bouts

    @field_validator("relache_i", "relache_j")
    @classmethod
    def _relachements(cls, v):
        if set(v) - set(RELACHEMENTS):
            raise ValueError("relâchement inconnu")
        return [r for r in RELACHEMENTS if r in v]

    @field_validator("raideur_i", "raideur_j")
    @classmethod
    def _raideurs(cls, v):
        if set(v) - {"Mt", "My", "Mz"} or any(x <= 0 for x in v.values()):
            raise ValueError("une raideur d'assemblage est positive et porte sur Mt, My ou Mz ; pour une articulation, relâchez la liaison")
        return v

    @model_validator(mode="after")
    def _liaison_unique(self):
        if set(self.raideur_i) & set(self.relache_i) or set(self.raideur_j) & set(self.relache_j):
            raise ValueError("une même liaison ne peut pas être à la fois libre et semi-rigide")
        return self

    @model_validator(mode="after")
    def _pose_unique(self):
        if self.tension_pose and self.surlongueur:
            raise ValueError("un câble est posé tendu ou avec du mou, pas les deux")
        if not self.cable and (self.tension_pose or self.surlongueur):
            raise ValueError("la tension de pose et la surlongueur ne concernent qu'un câble")
        return self


class Appui(_M):
    point: str
    bloques: list[str] = Field(default_factory=list)
    ressorts: dict[str, float] = Field(default_factory=dict)  # appui élastique : dx, dy, dz en kN/m ; rx, ry, rz en kN.m/rad

    @field_validator("bloques")
    @classmethod
    def _bloques(cls, v):
        if set(v) - set(DDL):
            raise ValueError("un appui bloque des déplacements ou des rotations connus")
        return [d for d in DDL if d in v]

    @property
    def texte(self) -> str:
        return ", ".join([*self.bloques, *(f"{d} élastique {v:g} {'kN/m' if d[0] == 'd' else 'kN.m/rad'}" for d, v in self.ressorts.items())])

    @model_validator(mode="after")
    def _utile(self):
        if not self.bloques and not self.ressorts:
            raise ValueError("un appui bloque ou retient au moins un déplacement ou une rotation")
        if set(self.ressorts) - set(DDL) or any(x <= 0 for x in self.ressorts.values()) or set(self.ressorts) & set(self.bloques):
            raise ValueError("un ressort a une raideur positive, sur un mouvement qui n'est pas déjà bloqué")
        return self


APPUIS_USUELS = {
    "Encastrement": list(DDL), "Articulation": ["dx", "dy", "dz"], "Articulation, torsion bloquée": ["dx", "dy", "dz", "rz"],
    "Appui simple vertical": ["dz"], "Appui glissant selon X": ["dy", "dz"], "Appui glissant selon Y": ["dx", "dz"],
}
LIAISONS_USUELLES = {"Encastrée": [], "Articulée": ["My", "Mz"], "Rotule complète": ["Mt", "My", "Mz"]}


class CasCharge(_M):
    id: str = Nom
    nom: str = ""
    nature: Literal["Permanente", "Exploitation", "Neige", "Vent", "Thermique", "Accidentelle", "Autre"] = "Permanente"
    poids_propre: bool = False
    origine: str = ""
    categorie: str = ""  # catégorie EN 1990, tableau A1.1, pour la génération des combinaisons
    groupe: str = ""  # groupe de charges (GroupeCharges) ; vide : groupe habituel de sa nature
    avec: str = ""  # cas sans lequel celui-ci n'existe pas : freinage d'un pont, poussée d'un liquide
    famille: str = ""  # origine d'une action permanente (FAMILLES) : lue par la descente de charges
    source_distincte: bool = False  # permanente d'une autre origine que le poids de l'ouvrage, favorable ou défavorable à part (EN 1990, tableau A1.2(B), note 3)
    genere: str = ""  # version du logiciel qui a posé ses charges (neige, vent, séisme) ; vide : saisies à la main, ou version antérieure à la 0.26.0


FAMILLES = ("Poids propre", "Équipements permanents", "Bardages", "Couvertures", "Planchers", "Réseaux", "Éléments rapportés")


class GroupeCharges(_M):
    """Cas variables liés entre eux. Dit lesquels peuvent agir ensemble (structure.combinaisons)."""

    nom: str = Field(min_length=1, max_length=40)
    mode: Literal["ensemble", "independants", "alternes", "un_seul"] = "ensemble"
    distincte: bool = False  # action à part, dominante à son tour ; sinon toute l'exploitation des planchers est une seule action (EN 1991-1-1, 3.3.1(2)P)


class Independance(_M):
    """Deux charges signalées comme un double comptage possible, que l'utilisateur déclare distinctes. Tombe dès que l'une des deux change (structure.doublons)."""

    cle: str
    motif: str = Field(min_length=3)
    auteur: str = ""
    date: str = ""


SAISIE, BANDES = "Saisie", "Charge au m² sur barres parallèles"  # charges demandées une à une par l'utilisateur ; source vide : charge d'une version antérieure à la 0.23.0
A_LA_MAIN = ("", SAISIE, BANDES)


class ChargePoint(_M):
    cas: str
    point: str
    fx: float = 0.0
    fy: float = 0.0
    fz: float = 0.0
    mx: float = 0.0
    my: float = 0.0
    mz: float = 0.0
    libelle: str = ""  # ce que la charge représente : isolation, équipement, exploitation…
    origine: str = ""  # document ou calcul dont elle vient
    source: str = ""  # ce qui l'a créée : saisie, ou module du logiciel

    @property
    def vecteur(self):
        return [self.fx, self.fy, self.fz, self.mx, self.my, self.mz]


class DeplacementImpose(_M):
    """Tassement ou rotation d'appui, sur des mouvements bloqués. mm et mrad."""

    cas: str
    point: str
    dx: float = 0.0
    dy: float = 0.0
    dz: float = 0.0
    rx: float = 0.0
    ry: float = 0.0
    rz: float = 0.0

    @property
    def vecteur(self):
        return [self.dx, self.dy, self.dz, self.rx, self.ry, self.rz]


class ChargeBarre(_M):
    """Charge sur une barre.

    repartie   : de q1 (en a) à q2 (en b), kN/m. a et b en m depuis l'origine ; b vide = extrémité.
    ponctuelle : q1 en a, kN.   moment : q1 en a, kN.m (vecteur moment).   thermique : q1 = variation uniforme de température, °C.
    repere « projete » : charge globale rapportée à la longueur projetée, perpendiculairement à sa direction (neige).
    """

    cas: str
    barre: str
    genre: Literal["repartie", "ponctuelle", "moment", "thermique"] = "repartie"
    repere: Literal["global", "local", "projete"] = "global"
    direction: Literal["x", "y", "z"] = "z"
    q1: float
    q2: float | None = None
    a: float = Field(0.0, ge=0)
    b: float | None = None
    libelle: str = ""
    origine: str = ""
    source: str = ""

    @model_validator(mode="after")
    def _coherence(self):
        if self.genre != "repartie" and self.repere == "projete":
            raise ValueError("seule une charge répartie peut être projetée")
        if self.genre == "repartie" and self.b is not None and self.b <= self.a:
            raise ValueError("la fin de la charge doit dépasser son début")
        return self


class Combinaison(_M):
    id: str = Nom
    nom: str = ""
    type: Literal["ELU", "ELS", "GEO", "Autre"] = "ELU"
    facteurs: dict[str, float]
    origine: str = Field(min_length=1, description="Article de norme, note de calcul… Le logiciel ne propose aucun coefficient.")


class OptionsAnalyse(_M):
    """Linéaire par défaut. Au second ordre ou avec des barres en traction seule, chaque combinaison est calculée séparément."""

    second_ordre: bool = False
    grands_deplacements: bool = False  # équilibre sur la structure déformée, rotations finies et câbles ; comprend les effets du second ordre
    cisaillement: bool = False  # déformation d'effort tranchant (Timoshenko), avec les aires Avy et Avz du catalogue
    defaut_aplomb: float = Field(0.0, ge=0, le=0.05)  # φ, rad ; forces horizontales équivalentes φ × charges verticales
    direction_aplomb: Literal["+X", "-X", "+Y", "-Y"] = "+X"
    origine_aplomb: str = ""
    defaut_arc: bool = False  # au second ordre : e0 introduit dans chaque barre comprimée qui l'exige (EN 1993-1-1, 5.3.2(6)), structure.imperfections
    charge_critique: bool = False
    excentricites: bool = False  # décalages des barres pris en compte par des bras rigides
    modes: int = Field(0, ge=0, le=50)
    masses: dict[str, float] = Field(default_factory=dict)  # part de chaque cas prise comme masse, en plus de celle des barres


class MaintienLateral(_M):
    x: float = Field(ge=0)  # m depuis l'origine de la barre
    position: Literal["superieure", "inferieure", "axe", "section"] = "superieure"  # semelle tenue, ou section entière


class ParametresBarre(_M):
    """Données de vérification d'une barre. Longueurs en m ; vide : longueur de la barre."""

    barre: str
    exclue: bool = False
    Lcr_y: float | None = Field(None, gt=0)
    Lcr_z: float | None = Field(None, gt=0)
    Lcr_T: float | None = Field(None, gt=0)
    deplacable_y: bool = False
    deplacable_z: bool = False
    deversement: Literal["fourches", "encastree", "debut_libre", "fin_libre", "empeche"] = "fourches"
    maintiens: list[MaintienLateral] = Field(default_factory=list)
    charge: Literal["haut", "centre", "bas"] = "haut"
    aire_nette: float | None = Field(None, gt=0)  # cm²
    flexion_negligee: str = ""
    maintien_bouts: Literal["inconnu", "etabli", "insuffisant"] = "inconnu"  # cornière attachée par une aile : les pièces d'appui et les attaches s'opposent-elles à la rotation des bouts (EN 1993-1-1, BB.1.2(1)B) ?
    origine_maintien: str = ""  # sur quoi repose cette affirmation ; obligatoire si « etabli »
    ligne_charge: Literal["inconnue", "ame", "gravite", "cisaillement", "tenue"] = "inconnue"  # profil en U : où passent les charges transversales ; « tenue » : la barre ne peut pas tourner sous elles, un autre ouvrage la retient sur toute sa longueur
    origine_ligne: str = ""  # sur quoi repose cette position ; obligatoire quand elle supprime la torsion
    semelle_seule: bool = False  # poutre de roulement : l'effort horizontal est repris par la semelle supérieure seule, Mz est compté deux fois
    reduction: Literal["", "alpha_A", "alpha_n"] = ""  # réduction des charges d'exploitation demandée (structure.reductions) ; sa valeur est recalculée, jamais saisie
    fleche_z: float | None = Field(None, gt=0)  # limite L/valeur
    fleche_y: float | None = Field(None, gt=0)
    origine_fleche: str = ""

    @model_validator(mode="after")
    def _maintien_justifie(self):
        if self.maintien_bouts == "etabli" and not self.origine_maintien.strip():
            raise ValueError("un maintien des bouts établi se justifie : indiquez sur quoi il repose")
        if self.ligne_charge in ("cisaillement", "tenue") and not self.origine_ligne.strip():
            raise ValueError("une charge qui ne tord pas le profil se justifie : indiquez le détail qui la fait passer par le centre de cisaillement, ou ce qui empêche la barre de tourner")
        return self


TYPES_ASSEMBLAGE = {"platine_articulee": "Platine articulée", "plat_ame": "Plat d'âme", "semelle": "Pose sur semelle", "gousset": "Gousset boulonné", "encastrement": "Encastrement par platine",
                    "continuite": "Joint de continuité par platines", "pied": "Pied de poteau",
                    "soude": "Barre soudée sur son support", "eclisse": "Éclissage boulonné", "noeud_tube": "Barre de treillis soudée sur sa membrure"}


class Assemblage(_M):
    """Assemblage d'un bout de barre. Dimensions en mm dans `cotes` ; leur signification dépend du type (structure.assemblages.COTES)."""

    id: str = Nom
    type: Literal["platine_articulee", "plat_ame", "semelle", "gousset", "encastrement", "continuite", "pied", "soude", "eclisse", "noeud_tube"]
    barre: str
    bout: Literal["i", "j"] = "i"
    support: str = ""  # barre qui reçoit l'assemblage
    face: Literal["aile", "ame"] = "aile"  # face du support
    diametre: int = 20
    classe: str = "8.8"
    acier: str = ""  # matériau des platines ; vide : celui de la barre
    cotes: dict[str, float] = Field(default_factory=dict)


class Bracon(_M):
    """Cornière entre la semelle inférieure d'un arbalétrier, à x de son origine, et une panne qui y arrive (structure.bracons)."""

    id: str = Nom
    barre: str
    x: float = Field(gt=0)  # m
    panne: str
    profil: str = ""
    materiau: str = ""
    d: float = Field(0.0, ge=0, le=3)  # m le long de la panne ; 0 : à 45° environ
    diametre: Literal[12, 16, 20, 24] = 16
    classe: Literal["4.6", "5.6", "8.8", "10.9"] = "8.8"
    patte_t: float = Field(6.0, gt=0)  # pattes soudées : épaisseur et longueur soudée, mm
    patte_l: float = Field(80.0, gt=0)


class Sol(_M):
    """Terrain sous les fondations, valeurs caractéristiques. Tout vient de l'utilisateur : une valeur absente rend non vérifiés les contrôles qui en dépendent."""

    id: str = Nom
    description: str = ""
    origine: str = ""  # rapport géotechnique, référence et date
    gamma: float | None = None  # kN/m³
    gamma_sat: float | None = None
    phi: float | None = None  # degrés
    c: float | None = None  # kPa
    cu: float | None = None  # kPa
    delta: float | None = None  # degrés
    nappe: float | None = None  # m sous le terrain
    resistance: float | None = None  # kPa, valeur de calcul à l'ELU donnée par le rapport
    E: float | None = None  # MPa
    nu: float | None = None


class Fondation(_M):
    """Semelle isolée ou massif rectangulaire, le même sous un ou plusieurs appuis. Dimensions en m, armatures en mm. Bx, By selon X et Y globaux."""

    id: str = Nom
    points: list[str] = Field(min_length=1)  # appuis portés
    sol: str = ""
    Bx: float = Field(gt=0, le=20)
    By: float = Field(gt=0, le=20)
    h: float = Field(gt=0, le=5)
    D: float = Field(gt=0, le=10)  # profondeur de la sous-face sous le terrain fini
    ax: float = Field(gt=0, le=5)  # fût, ou platine du pied de poteau
    ay: float = Field(gt=0, le=5)
    hf: float = Field(0.0, ge=0, le=5)  # hauteur du fût
    dx: float = 0.0
    dy: float = 0.0
    fck: float = 25.0
    fyk: float = 500.0
    phix: int = 0
    sx: float = 0.0
    phiy: int = 0
    sy: float = 0.0
    phixs: int = 0
    sxs: float = 0.0
    phiys: int = 0
    sys: float = 0.0
    enrobage: float = Field(50.0, ge=20, le=150)
    crochets: bool = False
    fut_n: int = 0
    fut_phi: int = 0
    fut_cadre: int = 0
    fut_esp: float = 0.0
    tassement: float | None = Field(None, gt=0)  # mm admissible


class ReglagesEC3(_M):
    gamma_m0: float = Field(1.0, gt=0)
    gamma_m1: float = Field(1.0, gt=0)
    gamma_m2: float = Field(1.25, gt=0)
    origine: str = "Valeurs recommandées de l'EN 1993-1-1, 6.1(1). À confirmer avec l'annexe nationale applicable."
    courbes_lt: Literal["generale", "laminee"] = "generale"
    facteur_f: bool = False


class Phase(_M):
    """Une étape du montage. Ce qui n'est cité nulle part (barres, cas) est posé à la fin ; un appui non cité est là dès le début. Le poids d'une barre agit dès sa pose."""

    id: str = Nom
    nom: str = ""
    barres: list[str] = Field(default_factory=list)  # posées
    retirees: list[str] = Field(default_factory=list)  # étais, contreventements provisoires
    appuis: list[str] = Field(default_factory=list)  # points dont l'appui est mis en place
    appuis_retires: list[str] = Field(default_factory=list)
    cas: list[str] = Field(default_factory=list)  # charges appliquées à cette étape


class Panneau(_M):
    """Tôle, voile, plancher ou diaphragme plan à quatre coins, d'épaisseur constante, relié aux barres et aux points posés sur lui (structure.panneaux)."""

    id: str = Nom
    points: list[str] = Field(min_length=4, max_length=4)  # coins, en tournant
    epaisseur: float = Field(gt=0, le=2000)  # mm
    materiau: str = ""
    maille: float = Field(0.0, ge=0)  # m ; 0 : un huitième du plus grand côté
    nature: str = ""
    membrane: str = ""  # justification du rôle de diaphragme ; remplie, le panneau n'a de raideur que dans son plan, et ni poids ni flexion : les charges restent aux barres
    appuis: dict[Literal["1", "2", "3", "4"], list[str]] = Field(default_factory=dict)  # côté (1 : du premier au deuxième coin) → mouvements bloqués sur toute sa longueur

    @field_validator("appuis")
    @classmethod
    def _appuis(cls, v):
        if any(set(x) - set(DDL) for x in v.values()):
            raise ValueError("un appui bloque des déplacements ou des rotations connus")
        return {k: [d for d in DDL if d in x] for k, x in sorted(v.items()) if x}


class ChargePanneau(_M):
    """Charge uniforme sur tout un panneau, kN/m²."""

    cas: str
    panneau: str
    direction: Literal["x", "y", "z", "n"] = "z"  # n : normale au panneau, vers sa face supérieure
    q: float
    projete: bool = False  # rapportée à la surface vue dans la direction de la charge, comme la neige
    libelle: str = ""
    origine: str = ""
    source: str = ""


class ChargeSurface(_M):
    """Une couche ou une action d'une surface, kN/m²."""

    cas: str
    q: float
    direction: Literal["x", "y", "z", "n"] = "z"  # n : normale à la surface, vers le haut (façade : vers les coordonnées croissantes)
    projete: bool = False  # rapportée à la surface vue dans la direction de la charge, comme la neige
    libelle: str = ""  # bac acier, étanchéité, exploitation…
    origine: str = ""
    source: str = ""
    zone: list[list[str]] = Field(default_factory=list)  # mailles chargées, trois points au moins de chacune ; vide : toute la surface


class Surface(_M):
    """Plancher, toiture ou façade dont les charges au m² vont aux barres qui la portent (structure.surfaces). Elle n'a pas de raideur : c'est un moyen de charger."""

    id: str = Nom
    nom: str = ""
    barres: list[str] = Field(min_length=1)  # contour et porteurs, dans un même plan
    report: Literal["une", "deux"] = "une"
    porteuse: str = ""  # barre qui donne la direction des porteuses ; vide : la surface porte dans le sens le plus court de chaque maille
    ouvertures: list[list[str]] = Field(default_factory=list)  # trémies : trois points au moins de la maille vide
    categorie: str = ""  # usage selon l'EN 1991-1-1
    charges: list[ChargeSurface] = Field(default_factory=list)


class Attache(_M):
    """Où un équipement s'appuie : un point du modèle, ou une abscisse (m) sur une barre."""

    point: str = ""
    barre: str = ""
    x: float = Field(0.0, ge=0)

    @model_validator(mode="after")
    def _un_lieu(self):
        if bool(self.point) == bool(self.barre):
            raise ValueError("un équipement s'appuie sur un point ou sur une barre")
        return self


class Equipement(_M):
    """Pont roulant, machine, cuve ou ligne de tuyauterie. Ses données produisent des cas et des charges du modèle (structure.equipements) ; aucune n'est devinée."""

    id: str = Field(pattern=r"^[^\s;,=+]{1,20}$")
    genre: Literal["pont", "machine", "cuve", "tuyauterie"]
    nom: str = ""
    donnees: dict[str, float | str | bool | None] = Field(default_factory=dict)  # clés et unités : structure.equipements.CHAMPS
    attaches: list[Attache] = Field(default_factory=list)
    voies: list[list[str]] = Field(default_factory=list)  # pont : barres de chaque file de roulement
    origine: str = ""  # document du constructeur : référence, indice, date
    fiche: str = ""  # fiche de la bibliothèque dont il est tiré
    verifie: str = ""  # qui a comparé ses données au document, et quand ; vide : à vérifier
    empreinte: str = ""  # données, appuis et charges au moment de la génération
    rapport: dict = Field(default_factory=dict)  # ce que la génération a étudié, retenu et laissé de côté


class ModeleStructure(_M):
    format: int = FORMAT
    type_analyse: Literal["plan", "espace"] = "plan"  # plan : tout dans un plan vertical XZ
    gravite: float = Field(9.81, gt=0)  # m/s², pour convertir les masses linéiques en poids propre
    points: list[Point] = Field(default_factory=list)
    barres: list[Barre] = Field(default_factory=list)
    appuis: list[Appui] = Field(default_factory=list)
    cas: list[CasCharge] = Field(default_factory=list)
    charges_points: list[ChargePoint] = Field(default_factory=list)
    charges_barres: list[ChargeBarre] = Field(default_factory=list)
    deplacements_imposes: list[DeplacementImpose] = Field(default_factory=list)
    panneaux: list[Panneau] = Field(default_factory=list)
    charges_panneaux: list[ChargePanneau] = Field(default_factory=list)
    surfaces: list[Surface] = Field(default_factory=list)
    groupes_charges: list[GroupeCharges] = Field(default_factory=list)
    equipements: list[Equipement] = Field(default_factory=list)
    variantes: list[dict] = Field(default_factory=list)  # définitions et derniers résultats (structure.variantes) ; aucun calcul du modèle ne les lit
    incompatibles: list[list[str]] = Field(default_factory=list)  # paires de groupes ou de cas qui n'agissent jamais ensemble
    independances: list[Independance] = Field(default_factory=list)
    combinaisons: list[Combinaison] = Field(default_factory=list)
    options: OptionsAnalyse = Field(default_factory=OptionsAnalyse)
    reglages: ReglagesEC3 = Field(default_factory=ReglagesEC3)
    verifications: list[ParametresBarre] = Field(default_factory=list)
    assemblages: list[Assemblage] = Field(default_factory=list)
    bracons: list[Bracon] = Field(default_factory=list)
    sols: list[Sol] = Field(default_factory=list)
    fondations: list[Fondation] = Field(default_factory=list)
    approche_sol: Literal["1", "2", "3"] = "2"  # approche de calcul de l'EN 1997-1, à prendre dans l'annexe nationale
    annexe: Annexe = Field(default_factory=Annexe)  # paramètres nationaux retenus
    selection: dict | None = None  # d'où viennent les combinaisons, et empreinte du modèle qui les a produites (structure.selection)
    seisme: dict | None = None  # méthode, répartitions modales et empreinte de la structure pour laquelle les cas sismiques ont été établis (structure.seisme, structure.seisme_modal)
    phases: list[Phase] = Field(default_factory=list)  # phases de montage, dans l'ordre (structure.phases) ; vide : ouvrage calculé d'un seul tenant
    programme: dict | None = None  # données de conception dont ce modèle est issu (conception.programme)
    batiment: dict | None = None  # paramètres du bâtiment à étages dont ce modèle est issu (structure.etages)
    conception: dict | None = None  # compte rendu de cette conception : critères, étapes, hypothèses, empreinte du modèle proposé

    # -- accès

    _rangs: dict = PrivateAttr(default_factory=dict)  # identifiant → rang supposé, toujours contrôlé avant usage

    def _objet(self, liste: str, i: str, quoi: str):
        """Recherche directe. Le rang gardé n'est qu'une supposition : l'objet qui s'y trouve doit porter l'identifiant demandé, sinon la liste est relue."""
        objets, r = getattr(self, liste), self._rangs.get(liste)
        k = r.get(i) if r else None
        if k is not None and k < len(objets) and objets[k].id == i:
            return objets[k]
        o = _trouver(objets, i, quoi)
        self._rangs[liste] = {x.id: k for k, x in reversed(list(enumerate(objets)))}
        return o

    def point(self, i: str) -> Point:
        return self._objet("points", i, "Point")

    def barre(self, i: str) -> Barre:
        return self._objet("barres", i, "Barre")

    def longueur(self, b: Barre) -> float:
        return math.dist(self.point(b.i).xyz, self.point(b.j).xyz)

    def libre(self, prefixe: str, liste: str) -> str:
        """Premier identifiant libre : N1, N2…"""
        pris = {x.id for x in getattr(self, liste)}
        n = 1
        while f"{prefixe}{n}" in pris:
            n += 1
        return f"{prefixe}{n}"

    def empreinte(self) -> str:
        return hashlib.sha256(json.dumps(self._sans_neuf(self.model_dump(mode="json")), sort_keys=True).encode()).hexdigest()

    @staticmethod
    def _sans_neuf(d: dict) -> dict:
        """Options absentes des anciennes versions : éteintes, elles ne changent pas l'empreinte, et l'analyse d'un ancien projet reste à jour."""
        for k in ("defaut_arc", "grands_deplacements"):
            if not d["options"].get(k):
                d["options"].pop(k, None)
        for b in d["barres"]:
            if not b.get("cable"):
                for k in ("cable", "tension_pose", "surlongueur"):
                    b.pop(k, None)
        for k in ("seisme", "phases", "panneaux", "charges_panneaux", "surfaces", "groupes_charges", "incompatibles", "independances", "batiment", "equipements", "variantes"):
            if not d.get(k):
                d.pop(k, None)
        for c in d.get("cas", ()):
            c.pop("genere", None)  # une marque, sans effet sur le calcul
            for k in ("groupe", "avec", "famille", "source_distincte"):
                if not c.get(k):
                    c.pop(k, None)
        for k in ("charges_points", "charges_barres", "charges_panneaux"):
            for c in d.get(k, ()):
                for x in ("libelle", "origine", "source"):
                    if not c.get(x):
                        c.pop(x, None)
        for v in d.get("verifications", ()):
            if not v.get("reduction"):
                v.pop("reduction", None)
            if v.get("ligne_charge", "inconnue") == "inconnue" and not v.get("origine_ligne"):
                v.pop("ligne_charge", None), v.pop("origine_ligne", None)
        for p in d.get("panneaux", ()):
            if not p.get("membrane"):
                p.pop("membrane", None)
        for f in d.get("surfaces", ()):
            for c in f["charges"]:
                for x in ("source", "zone"):
                    if not c.get(x):
                        c.pop(x, None)
        if "annexe" in d:
            d["annexe"] = {k: v for k, v in d["annexe"].items() if k not in ("expression", "accident") or v != Annexe.model_fields[k].default}
        return d

    @staticmethod
    def _sans_etiquettes(d: dict) -> dict:
        """Ce qui dit d'où vient une charge sans changer ce qu'elle vaut : aucun calcul ne le lit."""
        for k in ("charges_points", "charges_barres", "charges_panneaux"):
            for c in d.get(k, ()):
                for x in ("libelle", "origine", "source"):
                    c.pop(x, None)
        for f in d.get("surfaces", ()):
            for c in f["charges"]:
                for x in ("libelle", "origine", "source"):
                    c.pop(x, None)
        d.pop("independances", None)
        return d

    def empreinte_dynamique(self) -> str:
        """Ce dont dépendent les modes de vibration : la structure et ses charges, cas sismiques exceptés."""
        d = self._sans_neuf(self.model_dump(mode="json", include={"type_analyse", "gravite", "points", "barres", "appuis", "cas", "charges_points", "charges_barres", "panneaux", "charges_panneaux", "surfaces", "options", "annexe"}))
        d["options"] = {k: d["options"][k] for k in ("excentricites", "cisaillement")}
        ids = {c["id"] for c in d["cas"] if c["categorie"] == "Séisme"}
        for k, cle in (("cas", "id"), ("charges_points", "cas"), ("charges_barres", "cas"), ("charges_panneaux", "cas")):
            if k in d:
                d[k] = [c for c in d[k] if c[cle] not in ids]
        for s in d.get("surfaces", ()):
            s["charges"] = [c for c in s["charges"] if c["cas"] not in ids]
        return hashlib.sha256(json.dumps(d, sort_keys=True).encode()).hexdigest()

    @property
    def charges_effectives(self) -> list[ChargeBarre]:
        """Charges des barres telles que l'analyse les prend : celles saisies, et celles que les surfaces leur apportent."""
        if not self.surfaces:
            return self.charges_barres
        from .surfaces import derivees

        return [*self.charges_barres, *derivees(self)]

    def empreinte_analyse(self) -> str:
        """Ce dont dépendent les efforts : les réglages de vérification n'en font pas partie."""
        d = self.model_dump(mode="json", exclude={"reglages", "verifications", "assemblages", "programme", "annexe", "conception", "selection", "sols", "fondations", "approche_sol", "bracons", "seisme", "independances", "groupes_charges", "incompatibles", "batiment", "equipements", "variantes"})
        if self._sans_neuf(d)["options"].get("defaut_arc"):  # e0 vient de l'annexe nationale
            d["e0"] = [self.annexe.v(f"e0_{c}") for c in COURBES]
        if self.fondations:  # les combinaisons gardées dépendent des appuis à justifier
            d["appuis_fondes"] = self.appuis_fondes
        self._sans_etiquettes(d)
        for c in d["cas"]:  # les groupes agissent par les combinaisons, qui sont dans la clé
            for k in ("groupe", "avec", "famille", "source_distincte"):
                c.pop(k, None)
        for b in d["barres"]:
            b.pop("groupe"), b.pop("guid")
            if not self.options.excentricites:  # un décalage ignoré par l'analyse ne la périme pas
                b.pop("decalage_y"), b.pop("decalage_z")
        return hashlib.sha256(json.dumps(d, sort_keys=True).encode()).hexdigest()

    @property
    def appuis_fondes(self) -> list[str]:
        return sorted({p for f in self.fondations for p in f.points})

    def parametres(self, barre: str) -> ParametresBarre:
        return next((v for v in self.verifications if v.barre == barre), None) or ParametresBarre(barre=barre)

    def tous_parametres(self) -> dict[str, ParametresBarre]:
        """Paramètres saisis, par barre. À employer dans les boucles sur toutes les barres."""
        r: dict[str, ParametresBarre] = {}
        for v in self.verifications:
            r.setdefault(v.barre, v)
        return r

    # -- modifications cohérentes : une suppression ou un renommage suit toutes les références

    def supprimer_point(self, i: str) -> None:
        for b in [b for b in self.barres if i in (b.i, b.j)]:
            self.supprimer_barre(b.id)
        for x in [x for x in self.panneaux if i in x.points]:
            self.supprimer_panneau(x.id)
        self.points = [p for p in self.points if p.id != i]
        self.appuis = [a for a in self.appuis if a.point != i]
        self.charges_points = [c for c in self.charges_points if c.point != i]
        self.deplacements_imposes = [c for c in self.deplacements_imposes if c.point != i]
        self.fondations = [f.model_copy(update={"points": [p for p in f.points if p != i]}) for f in self.fondations if f.points != [i]]
        self._phases(lambda k, x: None if k in ("appuis", "appuis_retires") and x == i else x)

    def supprimer_panneau(self, i: str) -> None:
        self.panneaux = [p for p in self.panneaux if p.id != i]
        self.charges_panneaux = [c for c in self.charges_panneaux if c.panneau != i]

    def supprimer_barre(self, i: str) -> None:
        self.barres = [b for b in self.barres if b.id != i]
        self.charges_barres = [c for c in self.charges_barres if c.barre != i]
        self.verifications = [v for v in self.verifications if v.barre != i]
        self.assemblages = [a for a in self.assemblages if i not in (a.barre, a.support)]
        self.bracons = [b for b in self.bracons if i not in (b.barre, b.panne)]
        self._surfaces(lambda x: None if x == i else x)
        self._phases(lambda k, x: None if k in ("barres", "retirees") and x == i else x)

    def supprimer_cas(self, i: str) -> None:
        self.cas = [c for c in self.cas if c.id != i]
        self.charges_points = [c for c in self.charges_points if c.cas != i]
        self.charges_barres = [c for c in self.charges_barres if c.cas != i]
        self.deplacements_imposes = [c for c in self.deplacements_imposes if c.cas != i]
        self.charges_panneaux = [c for c in self.charges_panneaux if c.cas != i]
        for s in self.surfaces:
            s.charges = [c for c in s.charges if c.cas != i]
        for c in self.cas:
            c.avec = "" if c.avec == i else c.avec
        self.incompatibles = [x for x in self.incompatibles if i not in x]
        self.options.masses = {k: v for k, v in self.options.masses.items() if k != i}
        gardees = []
        for c in self.combinaisons:
            f = {k: v for k, v in c.facteurs.items() if k != i}
            if f:
                gardees.append(c.model_copy(update={"facteurs": f}))
        self.combinaisons = gardees
        self._phases(lambda k, x: None if k == "cas" and x == i else x)
        if self.seisme and any(i in v for v in self.seisme.get("vecteurs", [])):
            self.seisme = None  # une répartition amputée d'un de ses modes n'a plus de sens

    def _surfaces(self, change) -> None:
        """Applique change(barre) → nouveau nom, ou None, aux barres des surfaces. Une surface sans barre disparaît."""
        for s in self.surfaces:
            s.porteuse = change(s.porteuse) or "" if s.porteuse else ""
        gardees = []
        for s in self.surfaces:
            if b := [y for x in s.barres if (y := change(x))]:
                s.barres = b
                gardees.append(s)
        self.surfaces = gardees

    def _phases(self, change) -> None:
        """Applique change(liste, nom) → nouveau nom, ou None pour le retirer, à tout ce que citent les phases."""
        for f in self.phases:
            for k in ("barres", "retirees", "appuis", "appuis_retires", "cas"):
                setattr(f, k, [y for x in getattr(f, k) if (y := change(k, x)) is not None])

    def renommer(self, genre: str, ancien: str, neuf: str) -> None:
        listes = {"point": "points", "barre": "barres", "cas": "cas", "combinaison": "combinaisons", "panneau": "panneaux"}
        objets = getattr(self, listes[genre])
        if ancien == neuf:
            return
        if any(o.id == neuf for o in objets):
            raise DonneesInvalides(f"« {neuf} » existe déjà.")
        _trouver(objets, ancien, genre.capitalize()).id = neuf
        listes_phase = {"point": ("appuis", "appuis_retires"), "barre": ("barres", "retirees"), "cas": ("cas",)}.get(genre, ())
        self._phases(lambda k, x: neuf if k in listes_phase and x == ancien else x)
        if genre == "cas" and self.seisme and "vecteurs" in self.seisme:
            self.seisme = {**self.seisme, "vecteurs": [{(neuf if k == ancien else k): v for k, v in w.items()} for w in self.seisme["vecteurs"]]}
        for e in self.equipements:
            for a in e.attaches:
                if genre in ("point", "barre") and getattr(a, genre) == ancien:
                    setattr(a, genre, neuf)
            if genre == "barre":
                e.voies = [[neuf if b == ancien else b for b in v] for v in e.voies]
        if genre == "point":
            for b in self.barres:
                b.i, b.j = (neuf if b.i == ancien else b.i), (neuf if b.j == ancien else b.j)
            for x in [*self.appuis, *self.charges_points, *self.deplacements_imposes]:
                if x.point == ancien:
                    x.point = neuf
            for x in self.panneaux:
                x.points = [neuf if p == ancien else p for p in x.points]
            for s in self.surfaces:
                s.ouvertures = [[neuf if p == ancien else p for p in x] for x in s.ouvertures]
                for c in s.charges:
                    c.zone = [[neuf if p == ancien else p for p in x] for x in c.zone]
            for f in self.fondations:
                f.points = [neuf if p == ancien else p for p in f.points]
        elif genre == "barre":
            self._surfaces(lambda x: neuf if x == ancien else x)
            for c in [*self.charges_barres, *self.verifications, *self.assemblages]:
                if c.barre == ancien:
                    c.barre = neuf
            for c in self.assemblages:
                if c.support == ancien:
                    c.support = neuf
            for c in self.bracons:
                c.barre, c.panne = (neuf if c.barre == ancien else c.barre), (neuf if c.panne == ancien else c.panne)
        elif genre == "panneau":
            for x in self.charges_panneaux:
                if x.panneau == ancien:
                    x.panneau = neuf
        elif genre == "cas":
            for x in [*self.charges_points, *self.charges_barres, *self.deplacements_imposes, *self.charges_panneaux, *(c for s in self.surfaces for c in s.charges)]:
                if x.cas == ancien:
                    x.cas = neuf
            for c in self.cas:
                c.avec = neuf if c.avec == ancien else c.avec
            self.incompatibles = [[neuf if k == ancien else k for k in x] for x in self.incompatibles]
            self.options.masses = {(neuf if k == ancien else k): v for k, v in self.options.masses.items()}
            for c in self.combinaisons:
                c.facteurs = {(neuf if k == ancien else k): v for k, v in c.facteurs.items()}


def _trouver(objets, i, quoi):
    for o in objets:
        if o.id == i:
            return o
    raise DonneesInvalides(f"{quoi} introuvable : {i}.")
