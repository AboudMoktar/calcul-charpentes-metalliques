"""Programme d'un bâtiment : tout ce qu'il faut savoir pour en générer la charpente. Longueurs en m, charges en kN et kN/m²."""

from __future__ import annotations

import math
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ..domaine.erreurs import DonneesInvalides
from ..normes.referentiels import Annexe

TOITURES = {"deux_versants": "Deux versants par nef", "deux_versants_unique": "Deux versants sur tout le bâtiment", "monopente": "Un seul versant", "terrasse": "Toiture-terrasse"}
OSSATURES = {"portique": "Portiques en profilés", "treillis": "Poteaux et fermes en treillis"}
FACES = {"gauche": "Long pan gauche (X = 0)", "droite": "Long pan droit", "avant": "Pignon avant (Y = 0)", "arriere": "Pignon arrière"}
USAGES = ["Hangar", "Atelier industriel", "Entrepôt", "Bâtiment agricole", "Commerce", "Bureaux", "Équipement sportif", "Autre"]

# rôle d'une barre dans l'ouvrage : (nature, préfixe du nom, familles proposées)
ROLES: dict[str, tuple[str, str, tuple[str, ...]]] = {
    "Poteaux": ("Poteau", "PO", ("HEA", "HEB")),
    "Poteaux intérieurs": ("Poteau", "PI", ("HEA", "HEB")),
    "Arbalétriers": ("Arbalétrier", "AR", ("IPE", "HEA")),
    "Membrures supérieures": ("Membrure supérieure", "MS", ("Tubes carrés laminés à chaud",)),
    "Membrures inférieures": ("Membrure inférieure", "MI", ("Tubes carrés laminés à chaud",)),
    "Âmes de ferme": ("Diagonale", "AM", ("Tubes carrés laminés à chaud",)),
    "Pannes": ("Panne", "PA", ("IPE",)),
    "Sablières": ("Sablière", "SA", ("HEA", "HEB")),
    "Lisses": ("Lisse", "LI", ("IPE",)),
    "Potelets": ("Potelet", "PT", ("IPE", "HEA")),
    "Jambages et linteaux": ("Jambage", "JA", ("IPE", "HEA")),
    "Contreventements": ("Contreventement", "CV", ("L à ailes égales", "Tubes ronds laminés à chaud")),
    "Butons": ("Buton", "BU", ("HEA",)),
    "Poutres de plancher": ("Poutre de plancher", "PP", ("IPE", "HEA", "HEB")),
    "Solives": ("Solive", "SO", ("IPE",)),
    "Poteaux de mezzanine": ("Poteau de mezzanine", "PM", ("HEA", "HEB")),
    "Poutres de roulement": ("Poutre de roulement", "PR", ("HEB", "HEA")),
    "Corbeaux": ("Corbeau", "CO", ("HEB", "HEA")),
}


class _P(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True, allow_inf_nan=False)


class Ouverture(_P):
    nom: str = ""
    face: Literal["gauche", "droite", "avant", "arriere"] = "avant"
    axe: float  # m, depuis l'origine de la face (Y = 0 pour un long pan, X = 0 pour un pignon)
    largeur: float = Field(gt=0.3)
    hauteur: float = Field(gt=0.3)

    @property
    def bords(self) -> tuple[float, float]:
        return self.axe - self.largeur / 2, self.axe + self.largeur / 2


class Mezzanine(_P):
    nef: int = Field(1, ge=1)
    portique_debut: int = Field(1, ge=1)
    portique_fin: int = Field(2, ge=2)
    niveau: float = Field(gt=1.0)
    permanente: float = Field(gt=0)  # kN/m², plancher et cloisons, hors ossature
    exploitation: float = Field(gt=0)
    categorie: str = "B : bureaux"
    origine: str = ""
    entraxe_solives: float = Field(2.5, gt=0.3)
    poteaux: int = Field(0, ge=0, le=10)  # intermédiaires, par portique


class PontRoulant(_P):
    """Actions données par le constructeur du pont, coefficients dynamiques compris (EN 1991-3)."""

    nef: int = Field(1, ge=1)
    niveau_rail: float = Field(gt=1.0)
    excentrement: float = Field(0.5, gt=0.1)  # du poteau au rail
    galets: int = Field(2, ge=1, le=4)  # par rail
    empattement: float = Field(3.0, ge=0)
    galet_max: float = Field(gt=0)  # kN par galet, chariot proche
    galet_min: float = Field(ge=0)
    transversal: float = Field(ge=0)  # kN par galet
    longitudinal: float = Field(0.0, ge=0)  # kN par rail
    origine: str = ""


class Programme(_P):
    usage: str = "Hangar"
    # géométrie
    longueur: float = Field(30.0, gt=0)
    nefs: list[float] = Field(default_factory=lambda: [20.0], min_length=1, max_length=8)  # portées libres
    hauteur: float = Field(6.0, gt=1.5)  # à l'égout, axe
    pente: float = Field(10.0, ge=0, le=100)  # %
    toiture: Literal["deux_versants", "deux_versants_unique", "monopente", "terrasse"] = "deux_versants"
    ossature: Literal["portique", "treillis"] = "portique"
    portiques: int = Field(7, ge=2, le=60)
    hauteur_libre: float = Field(0.0, ge=0)  # exigée sous la structure ; 0 : aucune
    pied: Literal["Articulation", "Encastrement"] = "Articulation"
    # éléments secondaires
    entraxe_pannes: float = Field(2.0, gt=0.4, le=6)
    entraxe_lisses: float = Field(2.0, gt=0.4, le=6)
    entraxe_potelets: float = Field(5.0, gt=1)
    hauteur_ferme: float = Field(0.0, ge=0)  # sur appui ; 0 : portée / 14
    bracons: bool = True  # tiennent la semelle inférieure des arbalétriers, une panne sur deux
    travees_contreventees: list[int] = Field(default_factory=list)  # vide : choix automatique
    contreventement_interieur: bool = False  # files de poteaux intérieures
    contreventement: Literal["croix", "tubes"] = "croix"  # croix en traction seule, ou une diagonale en tube
    ouvertures: list[Ouverture] = Field(default_factory=list)
    mezzanines: list[Mezzanine] = Field(default_factory=list)
    ponts: list[PontRoulant] = Field(default_factory=list)
    # matériaux
    acier: str = "S235"
    acier_secondaire: str = ""  # vide : le même
    familles: dict[str, list[str]] = Field(default_factory=dict)  # rôle → familles admises, si elles diffèrent de ROLES
    profils: dict[str, str] = Field(default_factory=dict)  # rôle → profilé
    # actions
    couverture: float = Field(0.15, ge=0)  # kN/m² de toiture
    bardage: float = Field(0.15, ge=0)
    equipements: float = Field(0.0, ge=0)  # suspendus à la toiture
    entretien: float = Field(0.0, ge=0)  # toiture, catégorie H
    origine_charges: str = ""
    vb: float = Field(0.0, ge=0)
    terrain: str = "II : herbe, obstacles isolés"
    c0: float = Field(1.0, gt=0)
    cpi: list[float] = Field(default_factory=lambda: [0.2, -0.3])
    face_ouverte: Literal["", "gauche", "droite", "avant", "arriere"] = ""  # face dominante (7.2.9(5))
    rapport_ouvertures: float = Field(3.0, ge=2)
    frottement: float = Field(0.04, ge=0, le=0.1)  # cfr, tableau 7.10
    sk: float = Field(0.0, ge=0)
    altitude_haute: bool = False
    retenue_neige: bool = False
    origine_site: str = ""  # carte et annexe nationale de vb et sk
    # critères
    taux_max: float = Field(1.0, gt=0.3, le=1)
    fleche_toiture: float = Field(200, gt=0)  # L / …
    fleche_plancher: float = Field(300, gt=0)
    fleche_lisses: float = Field(150, gt=0)
    fleche_roulement: float = Field(600, gt=0)
    deplacement_tete: float = Field(150, gt=0)  # H / …
    ordre: Literal["premier", "second"] = "premier"  # premier : la raideur est augmentée jusqu'à αcr ≥ 10 ; second : analyse au second ordre, αcr ≥ 4
    origine_fleches: str = "Limites d'usage proposées par le logiciel : l'EN 1993-1-1 (7.2) renvoie au projet et à l'annexe nationale"
    fck: float = Field(25, gt=0)  # béton sous les pieds de poteaux, MPa
    # massifs de fondation, mm ; 0 : inconnu, l'ancrage reste alors « non vérifié ». Leur propre résistance et le sol ne sont pas calculés.
    massif_x: float = Field(0, ge=0)  # largeur dans le plan du portique
    massif_y: float = Field(0, ge=0)
    massif_h: float = Field(0, ge=0)
    ancrage_hef: float = Field(0, ge=0)  # profondeur efficace des tiges à tête
    ancrage_tete: float = Field(0, ge=0)  # diamètre d'appui de la tête, en multiple du diamètre de la tige
    beton_fissure: bool = True
    armature_fendage: bool = False
    rigidites: bool = True  # rigidité des assemblages calculée et reprise dans l'analyse finale ; sinon ils sont supposés parfaitement rigides, et le bilan le signale
    annexe: Annexe = Field(default_factory=Annexe)
    prix: dict[str, float] = Field(default_factory=dict)  # « acier » par kg, « assemblage » par pièce, « montage » par kg

    @model_validator(mode="after")
    def _roles(self):
        for d in (self.familles, self.profils):
            if set(d) - set(ROLES):
                raise ValueError("rôle inconnu : " + ", ".join(sorted(set(d) - set(ROLES))))
        return self

    # -- grandeurs déduites

    @property
    def entraxe(self) -> float:
        return self.longueur / (self.portiques - 1)

    @property
    def largeur(self) -> float:
        return sum(self.nefs)

    @property
    def files(self) -> list[float]:
        """Abscisses X des files de poteaux."""
        r = [0.0]
        for p in self.nefs:
            r.append(round(r[-1] + p, 6))
        return r

    @property
    def portees(self) -> list[float]:
        return [round(k * self.entraxe, 6) for k in range(self.portiques)]

    def faitages(self) -> list[float]:
        X = self.files
        if self.toiture == "deux_versants":
            return [round((a + b) / 2, 6) for a, b in zip(X, X[1:], strict=False)]
        return [round(self.largeur / 2, 6)] if self.toiture == "deux_versants_unique" else []

    def cote_toit(self, x: float) -> float:
        p, X = self.pente / 100, self.files
        if self.toiture == "terrasse":
            return self.hauteur
        if self.toiture == "monopente":
            return self.hauteur + p * x
        if self.toiture == "deux_versants_unique":
            return self.hauteur + p * min(x, self.largeur - x)
        a, b = next((a, b) for a, b in zip(X, X[1:], strict=False) if x <= b + 1e-9)
        return self.hauteur + p * max(0.0, min(x - a, b - x))

    @property
    def faite(self) -> float:
        return max(self.cote_toit(x) for x in [*self.files, *self.faitages()])

    @property
    def angle(self) -> float:
        return 0.0 if self.toiture == "terrasse" else math.degrees(math.atan(self.pente / 100))

    def versants(self) -> list[tuple[float, float, float, float]]:
        """(x0, x1, z0, z1) de chaque plan de toiture, de gauche à droite. Les files intérieures ne coupent pas un versant continu."""
        X = {0.0, self.largeur, *self.faitages()}
        if self.toiture == "deux_versants":
            X |= set(self.files)
        x = sorted(X)
        return [(a, b, self.cote_toit(a), self.cote_toit(b)) for a, b in zip(x, x[1:], strict=False)]

    def h_ferme(self, nef: int) -> float:
        return self.hauteur_ferme or round(max(0.6, self.nefs[nef] / 14 - (self.pente / 100 * self.nefs[nef] / 4 if "deux" in self.toiture else 0)), 2)

    def controler(self) -> list[str]:
        """Refuse un programme impossible ; rend les remarques sur un programme inhabituel."""
        pb, notes = [], []
        e, X = self.entraxe, self.files
        if any(p <= 1 for p in self.nefs):
            pb.append("Chaque nef doit dépasser 1 m de portée.")
        if not 2 <= e <= 15:
            pb.append(f"L'entraxe des portiques est de {e:.2f} m : il doit être compris entre 2 et 15 m. Changez leur nombre.".replace(".", ",", 1))
        if self.toiture == "terrasse" and self.ossature == "treillis" and self.hauteur - max(self.h_ferme(k) for k in range(len(self.nefs))) < 1.5:
            pb.append("La hauteur ne laisse pas de place sous les fermes.")
        if self.ossature == "treillis" and self.portiques < 4:
            pb.append("Fermes : quatre portiques au moins, les deux pignons étant des portiques en profilés portés par leurs potelets.")
        if self.toiture != "terrasse" and self.pente <= 0:
            pb.append("Indiquez une pente, ou choisissez une toiture-terrasse.")
        if self.angle > 45:
            pb.append("Pente limitée à 100 % (45 degrés).")
        if self.toiture != "terrasse" and self.pente < 3:
            notes.append("Pente inférieure à 3 % : l'écoulement et l'accumulation d'eau sont à étudier.")
        if any(not 1 <= t < self.portiques for t in self.travees_contreventees):
            pb.append(f"Travées contreventées : numéros de 1 à {self.portiques - 1}.")
        for o in self.ouvertures:
            lim = self.longueur if o.face in ("gauche", "droite") else self.largeur
            haut = self.cote_toit(0 if o.face == "gauche" else self.largeur) if o.face in ("gauche", "droite") else min(self.cote_toit(min(max(v, 0), self.largeur)) for v in o.bords)
            nom = o.nom or f"Ouverture de {o.largeur:g} m"
            if o.bords[0] < 0.2 or o.bords[1] > lim - 0.2:
                pb.append(f"{nom} : elle sort de sa façade.")
            elif o.hauteur > haut - 0.3:
                pb.append(f"{nom} : trop haute pour sa façade.")
            grille = self.portees if o.face in ("gauche", "droite") else X
            if any(o.bords[0] - 0.05 < g < o.bords[1] + 0.05 for g in grille):
                pb.append(f"{nom} : un poteau principal la traverse. Déplacez-la ou changez la trame.")
            if any(abs(o.hauteur - v) < 0.3 for v in [*(m.niveau for m in self.mezzanines), *(q.niveau_rail for q in self.ponts)]):
                pb.append(f"{nom} : son linteau est au niveau d'un plancher ou d'un rail. Décalez-le d'au moins 30 cm.")
        for i, a in enumerate(self.ouvertures):
            for b in self.ouvertures[i + 1:]:
                if a.face == b.face and a.bords[0] < b.bords[1] + 0.3 and b.bords[0] < a.bords[1] + 0.3:
                    pb.append("Deux ouvertures se chevauchent sur la même façade.")
        libre = self.hauteur - (max(self.h_ferme(k) for k in range(len(self.nefs))) if self.ossature == "treillis" else 0)
        if self.hauteur_libre and libre < self.hauteur_libre:
            pb.append(f"Hauteur libre exigée : {self.hauteur_libre:g} m ; l'axe de la structure est à {libre:.2f} m. Augmentez la hauteur à l'égout.".replace(".", ","))
        for m in self.mezzanines:
            if m.nef > len(self.nefs) or not m.portique_debut < m.portique_fin <= self.portiques:
                pb.append("Mezzanine : nef ou portiques inexistants.")
            elif m.niveau > libre - 0.5:
                pb.append("Mezzanine : niveau trop haut.")
            if not m.origine.strip():
                pb.append("Mezzanine : indiquez l'origine des charges.")
        for q in self.ponts:
            if q.nef > len(self.nefs):
                pb.append("Pont roulant : nef inexistante.")
            elif 2 * q.excentrement > self.nefs[q.nef - 1] / 2:
                pb.append("Pont roulant : excentrement trop grand.")
            if q.niveau_rail > libre - 0.5:
                pb.append("Pont roulant : rail trop haut.")
            if q.empattement >= e:
                pb.append("Pont roulant : l'empattement dépasse l'entraxe des portiques, cas non traité.")
            if q.galet_min > q.galet_max:
                pb.append("Pont roulant : la réaction minimale dépasse la maximale.")
            if not q.origine.strip():
                pb.append("Pont roulant : indiquez l'origine des actions (constructeur, EN 1991-3).")
            if any(q.nef == m.nef and abs(q.niveau_rail - m.niveau) < 0.3 for m in self.mezzanines):
                pb.append("Pont roulant et mezzanine au même niveau.")
        if (self.couverture or self.bardage or self.equipements or self.entretien) and not self.origine_charges.strip():
            pb.append("Indiquez l'origine des charges de couverture, de bardage et d'entretien.")
        if (self.vb or self.sk) and not self.origine_site.strip():
            pb.append("Indiquez l'origine de vb et sk : carte, annexe nationale, étude.")
        if not self.vb:
            notes.append("Aucun vent : le contreventement et les pignons ne sont pas dimensionnés pour lui.")
        if not self.sk:
            notes.append("Aucune neige.")
        if self.ossature == "treillis" and self.ponts:
            notes.append("Pont roulant sous fermes : la rigidité latérale est à contrôler avec soin.")
        if self.longueur > 60 and len(self.travees_contreventees) < 3:
            notes.append("Bâtiment de plus de 60 m : la dilatation et un joint éventuel sont à étudier.")
        if pb:
            raise DonneesInvalides(pb)
        return notes
