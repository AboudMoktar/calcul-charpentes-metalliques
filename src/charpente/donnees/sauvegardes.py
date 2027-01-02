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
from ..domaine.erreurs import DonneesInvalides, IntegriteCompromise
from ..paths import Emplacements
from .base import VERSION_SCHEMA, controler_integrite

CONSERVEES_AUTO = 15


class RestaurationInachevee(DonneesInvalides):
    """Données à moitié remplacées : le logiciel ne doit plus rien y lire ni y écrire avant d'être relancé."""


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
            schema = dst.execute("PRAGMA user_version").fetchone()[0]  # celui de la base copiée, pas celui du logiciel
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
                {"date": date.isoformat(), "genre": genre, "logiciel": __version__, "schema": schema,
                 "empreintes": empreintes, "moteurs_inclus": False}, ensure_ascii=False, indent=1))
    verifier(tmp)
    _sur_disque(tmp)
    os.replace(tmp, cible)
    if genre == "automatique":
        for s in [x for x in lister(emp) if x.genre == "automatique"][CONSERVEES_AUTO:]:
            s.chemin.unlink(missing_ok=True)
    return cible


def _sur_disque(f: Path) -> None:
    """Attend que le contenu soit vraiment écrit : sans cela, une coupure de courant peut laisser un fichier vide sous son nom définitif."""
    with open(f, "rb+") as x:
        os.fsync(x.fileno())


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
            _sur_disque(cible)  # avant la marque : au redémarrage, elle dira que ces fichiers sont complets
    controler_integrite(neuf / "base" / "charpente.db")
    (neuf / "projets").mkdir(exist_ok=True)
    anciens, base_ancienne = emp.racine / "projets.ancien", emp.base.with_suffix(".ancienne")
    shutil.rmtree(anciens, ignore_errors=True)
    base_ancienne.unlink(missing_ok=True)
    etat = {"date": datetime.now().isoformat(), "securite": securite.name, "projets": emp.projets.exists(), "base": emp.base.exists(), "sens": "poser", "empreintes": m["empreintes"]}
    _marquer(emp, etat)
    # Tout ou rien : si un fichier est ouvert ailleurs, chaque remplacement déjà fait est défait.
    defaire: list[tuple[Path, Path]] = []
    try:
        for de, vers in ((emp.projets, anciens), (neuf / "projets", emp.projets), (emp.base, base_ancienne), (neuf / "base" / "charpente.db", emp.base)):
            if vers == emp.base:
                _oublier_journal(emp)
            if de.exists():
                os.replace(de, vers)
                defaire.append((vers, de))
    except OSError as e:
        try:
            for de, vers in reversed(defaire):
                os.replace(de, vers)
        except OSError as e2:  # ni l'un ni l'autre : le prochain démarrage remettra l'état d'avant, jamais la sauvegarde
            _marquer(emp, {**etat, "sens": "defaire"})
            raise RestaurationInachevee("Restauration impossible, et l'état d'avant n'a pas pu être remis en place : un fichier du dossier de données est ouvert dans un autre programme. "
                                        f"Fermez ce programme, puis le logiciel, et relancez-le : vos données d'avant y seront remises. Elles sont aussi dans la sauvegarde {securite.name}.") from e2
        (emp.racine / MARQUE).unlink(missing_ok=True)
        shutil.rmtree(neuf, ignore_errors=True)
        raise DonneesInvalides("Restauration impossible : un fichier du dossier de données est ouvert dans un autre programme. Fermez-le puis recommencez. "
                               "Rien n'a été modifié.") from e
    _nettoyer(emp)
    return securite


MARQUE = "restauration.json"


def _marquer(emp: Emplacements, etat: dict) -> None:
    """Remplace la marque d'un coup : une coupure laisse l'ancienne ou la nouvelle, jamais une moitié."""
    tmp = emp.racine / (MARQUE + ".partiel")
    tmp.write_text(json.dumps(etat), "utf-8")
    _sur_disque(tmp)
    os.replace(tmp, emp.racine / MARQUE)


def _oublier_journal(emp: Emplacements) -> None:
    """Le journal d'écriture de l'ancienne base ne doit jamais être rejoué sur la nouvelle."""
    for ext in ("-wal", "-shm"):
        Path(str(emp.base) + ext).unlink(missing_ok=True)


def _nettoyer(emp: Emplacements) -> None:
    for nom in (MARQUE, MARQUE + ".partiel"):
        (emp.racine / nom).unlink(missing_ok=True)
    shutil.rmtree(emp.racine / "projets.ancien", ignore_errors=True)
    shutil.rmtree(emp.racine / "restauration.tmp", ignore_errors=True)
    emp.base.with_suffix(".ancienne").unlink(missing_ok=True)


def _complete(emp: Emplacements, neuf: Path, empreintes: dict[str, str]) -> bool:
    """Chaque fichier de la sauvegarde est là, intact, décompressé ou déjà à sa place."""
    for nom, e in empreintes.items():
        sous = nom.partition("/")[2]
        place = emp.base if nom == "base/charpente.db" else emp.projets / sous
        f = neuf / nom if (neuf / nom).exists() else place
        if not f.is_file() or _sha(f.read_bytes()) != e:
            return False
    return True


def reprendre_restauration(emp: Emplacements) -> str:
    """Au démarrage : termine une restauration coupée en route (arrêt du poste, coupure de courant), si chacun de ses fichiers est intact ; sinon, remet l'état d'avant. Rend ce qu'il faut en dire, ou rien.

    L'état trouvé est d'abord sauvegardé : si du travail a été fait entre-temps, il n'est pas perdu."""
    marque = emp.racine / MARQUE
    if not marque.exists():
        shutil.rmtree(emp.racine / "restauration.tmp", ignore_errors=True)  # coupure avant tout remplacement
        return ""
    try:
        m = json.loads(marque.read_text("utf-8"))
    except ValueError:  # coupure pendant l'écriture de la marque : aucun remplacement n'avait commencé
        m = None
    neuf, anciens, base_ancienne = emp.racine / "restauration.tmp", emp.racine / "projets.ancien", emp.base.with_suffix(".ancienne")
    if m is None or not neuf.exists() and m.get("sens") != "defaire":
        _nettoyer(emp)
        return ""
    vu = ""
    try:
        if emp.base.exists():
            try:
                vu = f" L'état trouvé au démarrage est dans la sauvegarde {creer(emp, 'avant-reprise').name}."
            except (IntegriteCompromise, sqlite3.Error):  # base abîmée par la coupure : rien à en garder
                pass
        if m.get("sens") == "defaire" or not _complete(emp, neuf, m.get("empreintes", {})):
            _defaire(emp, m, anciens, base_ancienne)
            _nettoyer(emp)
            return f"Une restauration n'a pas pu être menée à bien : vos données d'avant ont été remises en place. Elles sont aussi dans la sauvegarde {m['securite']}.{vu} Recommencez la restauration."
        _poser(emp, m, neuf, anciens, base_ancienne)
    except OSError as e:
        raise DonneesInvalides("Une restauration interrompue doit être terminée, mais un fichier du dossier de données est ouvert dans un autre programme, ou la place manque sur le disque. Fermez ce programme ou libérez de la place, puis relancez le logiciel.") from e
    _nettoyer(emp)
    return f"Une restauration avait été interrompue : elle vient d'être terminée. L'état précédent reste dans la sauvegarde {m['securite']}.{vu}"


def _defaire(emp: Emplacements, m: dict, anciens: Path, base_ancienne: Path) -> None:
    if anciens.exists():
        if emp.projets.exists():
            shutil.rmtree(emp.projets)
        os.replace(anciens, emp.projets)
    if base_ancienne.exists():
        _oublier_journal(emp)
        os.replace(base_ancienne, emp.base)
    elif not m["base"]:
        _oublier_journal(emp)
        emp.base.unlink(missing_ok=True)


def _poser(emp: Emplacements, m: dict, neuf: Path, anciens: Path, base_ancienne: Path) -> None:
    if (neuf / "projets").exists():
        if m["projets"] and not anciens.exists():
            os.replace(emp.projets, anciens)
        elif emp.projets.exists():
            shutil.rmtree(emp.projets)  # dossier vide recréé par l'ouverture du logiciel
        os.replace(neuf / "projets", emp.projets)
    if (neuf / "base" / "charpente.db").exists():
        if m["base"] and not base_ancienne.exists():
            os.replace(emp.base, base_ancienne)
        _oublier_journal(emp)
        emp.base.unlink(missing_ok=True)
        os.replace(neuf / "base" / "charpente.db", emp.base)


def automatique_si_necessaire(emp: Emplacements) -> Path | None:
    """Au plus une sauvegarde automatique par jour, au démarrage."""
    if not emp.base.exists():
        return None
    autos = [s for s in lister(emp) if s.genre == "automatique"]
    if autos and autos[0].date.date() == datetime.now().date():
        return None
    return creer(emp, "automatique")
