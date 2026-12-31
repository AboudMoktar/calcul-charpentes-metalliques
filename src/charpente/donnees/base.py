"""Base SQLite locale : schéma, versions de schéma, protections."""

from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime
from pathlib import Path

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint, create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker

from ..domaine.erreurs import IntegriteCompromise

VERSION_SCHEMA = 8


def maintenant() -> datetime:
    return datetime.now()


def nouvel_id() -> str:
    return uuid.uuid4().hex


class Base(DeclarativeBase):
    type_annotation_map = {dict: JSON, list: JSON}


class Projet(Base):
    __tablename__ = "projets"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=nouvel_id)
    reference: Mapped[str] = mapped_column(String(80), unique=True)
    designation: Mapped[str] = mapped_column(String(200))
    client: Mapped[str] = mapped_column(String(200), default="")
    localisation: Mapped[str] = mapped_column(String(200), default="")
    responsable: Mapped[str] = mapped_column(String(120), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    statique: Mapped[str] = mapped_column(String(40), default="Non précisé")
    cree_le: Mapped[datetime] = mapped_column(DateTime, default=maintenant)
    modifie_le: Mapped[datetime] = mapped_column(DateTime, default=maintenant, onupdate=maintenant)
    archive: Mapped[bool] = mapped_column(Boolean, default=False)
    supprime_le: Mapped[datetime | None] = mapped_column(DateTime, default=None)
    normes: Mapped[list["ProjetNorme"]] = relationship(cascade="all, delete-orphan")
    hypotheses: Mapped[list["Hypothese"]] = relationship(cascade="all, delete-orphan", order_by="Hypothese.id")
    elements: Mapped[list["Element"]] = relationship(cascade="all, delete-orphan", order_by="Element.repere")
    plans: Mapped[list["Plan"]] = relationship(cascade="all, delete-orphan", order_by="Plan.importe_le")


class Norme(Base):
    __tablename__ = "normes"
    code: Mapped[str] = mapped_column(String(60), primary_key=True)
    intitule: Mapped[str] = mapped_column(String(250))
    edition: Mapped[str] = mapped_column(String(80))
    famille: Mapped[str] = mapped_column(String(40))


class ProjetNorme(Base):
    __tablename__ = "projet_normes"
    projet_id: Mapped[str] = mapped_column(ForeignKey("projets.id", ondelete="CASCADE"), primary_key=True)
    norme_code: Mapped[str] = mapped_column(ForeignKey("normes.code"), primary_key=True)
    norme: Mapped[Norme] = relationship(lazy="joined")


class Hypothese(Base):
    __tablename__ = "hypotheses"
    __table_args__ = (UniqueConstraint("projet_id", "code"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    projet_id: Mapped[str] = mapped_column(ForeignKey("projets.id", ondelete="CASCADE"))
    categorie: Mapped[str] = mapped_column(String(60))
    code: Mapped[str] = mapped_column(String(60))
    libelle: Mapped[str] = mapped_column(String(200))
    valeur: Mapped[dict] = mapped_column(JSON)  # {"v": nombre | texte | booléen}
    unite: Mapped[str] = mapped_column(String(30), default="-")
    norme_code: Mapped[str | None] = mapped_column(ForeignKey("normes.code"), default=None)
    origine: Mapped[str] = mapped_column(String(250))


class Plan(Base):
    __tablename__ = "plans"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=nouvel_id)
    projet_id: Mapped[str] = mapped_column(ForeignKey("projets.id", ondelete="CASCADE"))
    nom: Mapped[str] = mapped_column(String(250))
    format: Mapped[str] = mapped_column(String(10))
    fichier: Mapped[str] = mapped_column(String(300))
    empreinte: Mapped[str] = mapped_column(String(64))
    unite: Mapped[str] = mapped_column(String(10), default="")
    statut: Mapped[str] = mapped_column(String(30), default="À valider")
    valide_par: Mapped[str] = mapped_column(String(120), default="")
    valide_le: Mapped[datetime | None] = mapped_column(DateTime, default=None)
    importe_le: Mapped[datetime] = mapped_column(DateTime, default=maintenant)
    notes: Mapped[list] = mapped_column(JSON, default=list)


class Element(Base):
    __tablename__ = "elements"
    __table_args__ = (UniqueConstraint("projet_id", "repere"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=nouvel_id)
    projet_id: Mapped[str] = mapped_column(ForeignKey("projets.id", ondelete="CASCADE"))
    repere: Mapped[str] = mapped_column(String(60))
    nature: Mapped[str] = mapped_column(String(80), default="")
    fonction: Mapped[str] = mapped_column(String(80), default="")
    configuration: Mapped[str] = mapped_column(String(80), default="")
    sollicitations: Mapped[list] = mapped_column(JSON, default=list)
    quantite: Mapped[int] = mapped_column(Integer, default=1)
    longueur: Mapped[float | None] = mapped_column(Float, default=None)
    longueur_unite: Mapped[str] = mapped_column(String(10), default="m")
    geometrie: Mapped[dict] = mapped_column(JSON, default=dict)
    appuis: Mapped[str] = mapped_column(String(120), default="")
    profil_id: Mapped[int | None] = mapped_column(ForeignKey("profils.id"), default=None)
    materiau_id: Mapped[int | None] = mapped_column(ForeignKey("materiaux.id"), default=None)
    parametres: Mapped[dict] = mapped_column(JSON, default=dict)  # {"M05.code": {"valeur":…, "unite":…}}
    plan_id: Mapped[str | None] = mapped_column(ForeignKey("plans.id", ondelete="SET NULL"), default=None)
    source: Mapped[str] = mapped_column(String(200), default="Saisie manuelle")
    valide: Mapped[bool] = mapped_column(Boolean, default=False)
    valide_par: Mapped[str] = mapped_column(String(120), default="")
    valide_le: Mapped[datetime | None] = mapped_column(DateTime, default=None)
    profil: Mapped["Profil | None"] = relationship(lazy="joined")
    materiau: Mapped["Materiau | None"] = relationship(lazy="joined")


class Profil(Base):
    __tablename__ = "profils"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    famille: Mapped[str] = mapped_column(String(60))
    designation: Mapped[str] = mapped_column(String(80))
    cle: Mapped[str] = mapped_column(String(80), unique=True)  # désignation normalisée : pas de doublon « IPE 200 » / « ipe200 »
    caracteristiques: Mapped[dict] = mapped_column(JSON, default=dict)  # {"Iy": {"valeur":…, "unite":…}}
    source: Mapped[str] = mapped_column(String(250))


class Materiau(Base):
    __tablename__ = "materiaux"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    designation: Mapped[str] = mapped_column(String(80))
    cle: Mapped[str] = mapped_column(String(80), unique=True)
    caracteristiques: Mapped[dict] = mapped_column(JSON, default=dict)
    source: Mapped[str] = mapped_column(String(250))


class EtatMoteur(Base):
    __tablename__ = "moteurs"
    identifiant: Mapped[str] = mapped_column(String(12), primary_key=True)
    statut: Mapped[str] = mapped_column(String(40))
    version: Mapped[str] = mapped_column(String(20), default="")
    empreinte: Mapped[str] = mapped_column(String(64), default="")
    nom: Mapped[str] = mapped_column(String(200), default="", server_default="")
    categorie: Mapped[str] = mapped_column(String(120), default="", server_default="")
    description: Mapped[str] = mapped_column(Text, default="", server_default="")
    concordance: Mapped[dict] = mapped_column(JSON, default=dict)
    valide_par: Mapped[str] = mapped_column(String(120), default="")
    valide_le: Mapped[datetime | None] = mapped_column(DateTime, default=None)
    commentaire: Mapped[str] = mapped_column(Text, default="")


class ModeleEnregistre(Base):
    """Modèle de structure d'un projet. Chaque enregistrement est une nouvelle révision ; aucune n'est écrasée."""

    __tablename__ = "modeles_structure"
    __table_args__ = (UniqueConstraint("projet_id", "revision"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    projet_id: Mapped[str] = mapped_column(ForeignKey("projets.id", ondelete="CASCADE"), index=True)
    revision: Mapped[int] = mapped_column(Integer)
    contenu: Mapped[dict] = mapped_column(JSON)
    empreinte: Mapped[str] = mapped_column(String(64))
    date: Mapped[datetime] = mapped_column(DateTime, default=maintenant)
    auteur: Mapped[str] = mapped_column(String(120), default="")


class AnalyseEnregistree(Base):
    """Résultat d'une analyse de structure, figé comme les autres résultats."""

    __tablename__ = "analyses"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=nouvel_id)
    projet_id: Mapped[str] = mapped_column(String(32), index=True)
    revision: Mapped[int] = mapped_column(Integer)
    empreinte: Mapped[str] = mapped_column(String(64))
    solveur: Mapped[str] = mapped_column(String(80))
    resultat: Mapped[dict] = mapped_column(JSON)
    date: Mapped[datetime] = mapped_column(DateTime, default=maintenant)
    auteur: Mapped[str] = mapped_column(String(120), default="")


class RegleRoutage(Base):
    __tablename__ = "regles_routage"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    moteur_id: Mapped[str] = mapped_column(ForeignKey("moteurs.identifiant"))
    ordre: Mapped[int] = mapped_column(Integer, default=100)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    conditions: Mapped[dict] = mapped_column(JSON, default=dict)  # {"nature": [...], "sollicitation": [...]}
    depend_de: Mapped[list] = mapped_column(JSON, default=list)
    commentaire: Mapped[str] = mapped_column(String(250), default="")


class Execution(Base):
    """Résultat historique : jamais modifié ni supprimé (garanti par des déclencheurs SQLite)."""

    __tablename__ = "executions"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=nouvel_id)
    projet_id: Mapped[str] = mapped_column(String(32), index=True)
    element_id: Mapped[str | None] = mapped_column(String(32), index=True, default=None)
    element_repere: Mapped[str] = mapped_column(String(60), default="")
    lot: Mapped[str] = mapped_column(String(32), index=True)
    ordre: Mapped[int] = mapped_column(Integer, default=1)
    moteur_id: Mapped[str] = mapped_column(String(12))
    moteur_version: Mapped[str] = mapped_column(String(20))
    moteur_empreinte: Mapped[str] = mapped_column(String(64))
    niveau: Mapped[str] = mapped_column(String(60))
    mode: Mapped[str] = mapped_column(String(40))
    demande: Mapped[dict] = mapped_column(JSON)
    demande_empreinte: Mapped[str] = mapped_column(String(64))
    resultat: Mapped[dict] = mapped_column(JSON)
    date: Mapped[datetime] = mapped_column(DateTime, default=maintenant, index=True)
    auteur: Mapped[str] = mapped_column(String(120), default="")


class ValidationResultat(Base):
    """Validation humaine d'un résultat, ajoutée à côté du résultat sans le modifier."""

    __tablename__ = "validations_resultats"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    execution_id: Mapped[str] = mapped_column(ForeignKey("executions.id"), unique=True)
    par: Mapped[str] = mapped_column(String(120))
    date: Mapped[datetime] = mapped_column(DateTime, default=maintenant)
    commentaire: Mapped[str] = mapped_column(Text, default="")


class VersionProjet(Base):
    __tablename__ = "versions_projet"
    __table_args__ = (UniqueConstraint("projet_id", "numero"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    projet_id: Mapped[str] = mapped_column(ForeignKey("projets.id", ondelete="CASCADE"), index=True)
    numero: Mapped[int] = mapped_column(Integer)
    libelle: Mapped[str] = mapped_column(String(200), default="")
    date: Mapped[datetime] = mapped_column(DateTime, default=maintenant)
    auteur: Mapped[str] = mapped_column(String(120), default="")
    instantane: Mapped[dict] = mapped_column(JSON)


class Rapport(Base):
    __tablename__ = "rapports"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=nouvel_id)
    projet_id: Mapped[str] = mapped_column(ForeignKey("projets.id", ondelete="CASCADE"), index=True)
    type: Mapped[str] = mapped_column(String(20))
    fichier: Mapped[str] = mapped_column(String(300))
    empreinte: Mapped[str] = mapped_column(String(64))
    date: Mapped[datetime] = mapped_column(DateTime, default=maintenant)


class Journal(Base):
    __tablename__ = "journal"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    date: Mapped[datetime] = mapped_column(DateTime, default=maintenant, index=True)
    auteur: Mapped[str] = mapped_column(String(120), default="")
    projet_id: Mapped[str | None] = mapped_column(String(32), index=True, default=None)
    categorie: Mapped[str] = mapped_column(String(40))
    action: Mapped[str] = mapped_column(String(250))
    detail: Mapped[dict] = mapped_column(JSON, default=dict)


class EtapeFaite(Base):
    """Passage d'une étape de l'enchaînement automatique, ou visa. Le dernier de chaque étape dit si elle est à jour ; les autres restent consultables."""

    __tablename__ = "etapes_faites"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    projet_id: Mapped[str] = mapped_column(ForeignKey("projets.id", ondelete="CASCADE"), index=True)
    etape: Mapped[str] = mapped_column(String(30))
    empreinte: Mapped[str] = mapped_column(String(64))  # de tout ce dont l'étape dépend
    statut: Mapped[str] = mapped_column(String(20))  # fait, erreur, propose, ecarte, vise
    resume: Mapped[str] = mapped_column(Text, default="")
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    duree: Mapped[float] = mapped_column(Float, default=0.0)
    date: Mapped[datetime] = mapped_column(DateTime, default=maintenant)
    auteur: Mapped[str] = mapped_column(String(120), default="")
    version: Mapped[str] = mapped_column(String(20), default="")


class Parametre(Base):
    __tablename__ = "parametres"
    cle: Mapped[str] = mapped_column(String(60), primary_key=True)
    valeur: Mapped[dict] = mapped_column(JSON)


_DECLENCHEURS = [
    "CREATE TRIGGER IF NOT EXISTS executions_figees BEFORE UPDATE ON executions "
    "BEGIN SELECT RAISE(ABORT, 'Un résultat enregistré ne peut pas être modifié.'); END",
    "CREATE TRIGGER IF NOT EXISTS executions_conservees BEFORE DELETE ON executions "
    "WHEN EXISTS (SELECT 1 FROM projets WHERE id = OLD.projet_id) "
    "BEGIN SELECT RAISE(ABORT, 'Un résultat enregistré ne peut pas être supprimé.'); END",
    "CREATE TRIGGER IF NOT EXISTS analyses_figees BEFORE UPDATE ON analyses "
    "BEGIN SELECT RAISE(ABORT, 'Une analyse enregistrée ne peut pas être modifiée.'); END",
    "CREATE TRIGGER IF NOT EXISTS analyses_conservees BEFORE DELETE ON analyses "
    "WHEN EXISTS (SELECT 1 FROM projets WHERE id = OLD.projet_id) "
    "BEGIN SELECT RAISE(ABORT, 'Une analyse enregistrée ne peut pas être supprimée.'); END",
    "CREATE TRIGGER IF NOT EXISTS journal_fige BEFORE UPDATE ON journal "
    "BEGIN SELECT RAISE(ABORT, 'Le journal ne peut pas être modifié.'); END",
    "CREATE TRIGGER IF NOT EXISTS etapes_figees BEFORE UPDATE ON etapes_faites "
    "BEGIN SELECT RAISE(ABORT, 'Un passage enregistré ne peut pas être modifié.'); END",
]

# Migrations : {version d'arrivée: [instructions SQL]}. Une sauvegarde est faite avant chaque migration.
MIGRATIONS: dict[int, list[str]] = {
    8: [],  # 0.23.0 : origine des charges, groupes de charges et déclarations d'indépendance dans le modèle
    7: [],  # 0.21.0 : étapes de l'enchaînement automatique, surfaces de charge et panneaux dans le modèle
    6: [],  # 0.12.0 : sols et fondations dans le modèle
    5: [],  # 0.11.0 : appuis élastiques, déplacements imposés, liaisons semi-rigides, origine des combinaisons et massifs dans le modèle
    4: [],  # 0.10.0 : programme de conception et nouveaux assemblages dans le modèle
    3: [],  # 0.3.0 : le modèle de structure porte de nouvelles données ; une version antérieure ne doit pas ouvrir cette base
    2: [  # 0.2.0 : nombre de moteurs illimité, nouveaux libellés de statut
        "ALTER TABLE moteurs ADD COLUMN nom VARCHAR(200) NOT NULL DEFAULT ''",
        "ALTER TABLE moteurs ADD COLUMN categorie VARCHAR(120) NOT NULL DEFAULT ''",
        "ALTER TABLE moteurs ADD COLUMN description TEXT NOT NULL DEFAULT ''",
        "UPDATE moteurs SET statut = 'Préparé' WHERE statut = 'En préparation'",
        "UPDATE moteurs SET statut = 'En validation' WHERE statut = 'En cours de validation'",
        "UPDATE moteurs SET statut = 'En erreur' WHERE statut = 'Erreur'",
        # Les 17 emplacements vides créés d'office disparaissent. Tout emplacement ayant servi est conservé tel quel.
        "DELETE FROM moteurs WHERE version = '' AND statut = 'En attente d''intégration' "
        "AND NOT EXISTS (SELECT 1 FROM regles_routage r WHERE r.moteur_id = identifiant OR r.depend_de LIKE '%' || identifiant || '%') "
        "AND NOT EXISTS (SELECT 1 FROM executions e WHERE e.moteur_id = identifiant) "
        "AND NOT EXISTS (SELECT 1 FROM journal j WHERE j.categorie = 'Moteurs' AND j.action LIKE identifiant || ' %')",
    ],
}


def ouvrir(chemin: Path, avant_migration=None) -> tuple[Engine, sessionmaker]:
    chemin.parent.mkdir(parents=True, exist_ok=True)
    existait = chemin.exists()
    if existait:
        controler_integrite(chemin)
    moteur = create_engine(f"sqlite:///{chemin}", connect_args={"timeout": 15})

    @event.listens_for(moteur, "connect")
    def _pragmas(cx, _):
        cx.execute("PRAGMA foreign_keys=ON")
        cx.execute("PRAGMA journal_mode=WAL")  # une coupure n'abîme pas la base
        cx.execute("PRAGMA synchronous=FULL")

    with moteur.connect() as cx:
        version = cx.execute(text("PRAGMA user_version")).scalar_one()
    if existait and version > VERSION_SCHEMA:
        moteur.dispose()
        raise IntegriteCompromise("Cette base a été créée par une version plus récente du logiciel. "
                                  "Installez la dernière version pour l'ouvrir.")
    if 0 < version < VERSION_SCHEMA and avant_migration:
        avant_migration()
    with moteur.begin() as cx:
        cx.exec_driver_sql("BEGIN IMMEDIATE")  # sans cela, SQLite valide chaque ALTER TABLE aussitôt : une panne laisserait la base à moitié migrée
        for v in range(version + 1, VERSION_SCHEMA + 1):
            if version > 0:
                for sql in MIGRATIONS.get(v, []):
                    cx.execute(text(sql))
        Base.metadata.create_all(cx)
        for sql in _DECLENCHEURS:
            cx.execute(text(sql))
        cx.execute(text(f"PRAGMA user_version={VERSION_SCHEMA}"))
    return moteur, sessionmaker(moteur, expire_on_commit=False)


def controler_integrite(chemin: Path) -> None:
    try:
        cx = sqlite3.connect(chemin)
        try:
            r = cx.execute("PRAGMA integrity_check").fetchone()[0]
            fk = cx.execute("PRAGMA foreign_key_check").fetchall()
        finally:
            cx.close()
    except sqlite3.DatabaseError as e:
        raise IntegriteCompromise("La base de données est endommagée. Restaurez une sauvegarde.") from e
    if r != "ok" or fk:
        raise IntegriteCompromise("Le contrôle d'intégrité de la base a échoué. Restaurez une sauvegarde.")
