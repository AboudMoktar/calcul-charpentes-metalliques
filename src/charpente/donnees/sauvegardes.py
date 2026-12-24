"""Sauvegarde et restauration. Les moteurs confidentiels en sont exclus : ils ont leur propre sauvegarde."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
import zipfile
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .. import __version__
from ..domaine.erreurs import IntegriteCompromise
from ..paths import Emplacements
from .base import VERSION_SCHEMA, controler_integrite

CONSERVEES_AUTO = 15


@dataclass
class Sauvegarde:
    chemin: Path
    date: datetime
    genre: str
    version: str

    @property
    def taille(self) -> int:
        return self.chemin.stat().st_size


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def creer(emp: Emplacements, genre: str = "manuelle", cible: Path | None = None) -> Path:
    date = datetime.now()
    cible = cible or emp.sauvegardes / f"sauvegarde_{date:%Y-%m-%d_%Hh%Mm%S}_{date.microsecond // 1000:03d}_{genre}.zip"
    cible.parent.mkdir(parents=True, exist_ok=True)
    tmp = cible.with_suffix(".partiel")
    with tempfile.TemporaryDirectory() as td:
        copie = Path(td) / "charpente.db"
        # API de sauvegarde SQLite : copie cohérente même si l'application écrit en même temps.
        with closing(sqlite3.connect(emp.base)) as src, closing(sqlite3.connect(copie)) as dst:
            src.backup(dst)
        controler_integrite(copie)
        empreintes = {}
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            def ajouter(nom, data):
                empreintes[nom] = _sha(data)
                z.writestr(nom, data)

            ajouter("base/charpente.db", copie.read_bytes())
            for f in sorted(emp.projets.rglob("*")):
                if f.is_file():
                    ajouter("projets/" + f.relative_to(emp.projets).as_posix(), f.read_bytes())
            z.writestr("manifeste.json", json.dumps(
                {"date": date.isoformat(), "genre": genre, "logiciel": __version__, "schema": VERSION_SCHEMA,
                 "empreintes": empreintes, "moteurs_inclus": False}, ensure_ascii=False, indent=1))
    verifier(tmp)
    os.replace(tmp, cible)
    if genre == "automatique":
        for s in [x for x in lister(emp) if x.genre == "automatique"][CONSERVEES_AUTO:]:
            s.chemin.unlink(missing_ok=True)
    return cible


def verifier(chemin: Path) -> dict:
    try:
        with zipfile.ZipFile(chemin) as z:
            m = json.loads(z.read("manifeste.json"))
            for nom, e in m["empreintes"].items():
                if _sha(z.read(nom)) != e:
                    raise IntegriteCompromise("Sauvegarde altérée : elle ne peut pas être restaurée.")
            return m
    except (zipfile.BadZipFile, KeyError, ValueError, OSError) as e:
        raise IntegriteCompromise("Ce fichier n'est pas une sauvegarde valide.") from e


def lister(emp: Emplacements) -> list[Sauvegarde]:
    r = []
    for f in emp.sauvegardes.glob("*.zip"):
        try:
            with zipfile.ZipFile(f) as z:
                m = json.loads(z.read("manifeste.json"))
            r.append(Sauvegarde(f, datetime.fromisoformat(m["date"]), m["genre"], m["logiciel"]))
        except Exception:  # noqa: BLE001 — fichier étranger dans le dossier
            continue
    return sorted(r, key=lambda s: s.date, reverse=True)


def restaurer(emp: Emplacements, chemin: Path) -> Path:
    """La base doit être fermée. Une sauvegarde de sécurité de l'état actuel est faite d'abord."""
    m = verifier(chemin)
    if m["schema"] > VERSION_SCHEMA:
        raise IntegriteCompromise("Sauvegarde créée par une version plus récente du logiciel.")
    securite = creer(emp, "avant-restauration")
    neuf = emp.racine / "restauration.tmp"
    shutil.rmtree(neuf, ignore_errors=True)
    with zipfile.ZipFile(chemin) as z:
        for nom in m["empreintes"]:
            cible = (neuf / nom).resolve()
            if not cible.is_relative_to(neuf.resolve()):
                raise IntegriteCompromise("Sauvegarde refusée : chemin de fichier anormal.")
            cible.parent.mkdir(parents=True, exist_ok=True)
            cible.write_bytes(z.read(nom))
    controler_integrite(neuf / "base" / "charpente.db")
    for ext in ("-wal", "-shm"):
        Path(str(emp.base) + ext).unlink(missing_ok=True)
    os.replace(neuf / "base" / "charpente.db", emp.base)
    anciens = emp.racine / "projets.ancien"
    shutil.rmtree(anciens, ignore_errors=True)
    if emp.projets.exists():
        os.replace(emp.projets, anciens)
    (neuf / "projets").mkdir(exist_ok=True)
    os.replace(neuf / "projets", emp.projets)
    shutil.rmtree(anciens, ignore_errors=True)
    shutil.rmtree(neuf, ignore_errors=True)
    return securite


def automatique_si_necessaire(emp: Emplacements) -> Path | None:
    """Au plus une sauvegarde automatique par jour, au démarrage."""
    if not emp.base.exists():
        return None
    autos = [s for s in lister(emp) if s.genre == "automatique"]
    if autos and autos[0].date.date() == datetime.now().date():
        return None
    return creer(emp, "automatique")
