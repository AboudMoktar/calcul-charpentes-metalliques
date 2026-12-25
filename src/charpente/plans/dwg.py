"""DWG : lecture directe, sur le poste, par la bibliothèque libre ezdwg (MIT). ODA File Converter, s'il est installé, sert de secours et permet d'écrire en DWG."""

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from ..domaine.erreurs import DonneesInvalides

AIDE = ("Cette opération demande l'outil gratuit « ODA File Converter » installé sur ce poste. Installez-le puis indiquez "
        "son emplacement dans Paramètres, ou passez par le format DXF.")
VERSIONS = {"AC1009": "R11 et R12", "AC1012": "R13", "AC1014": "R14", "AC1015": "2000", "AC1018": "2004", "AC1021": "2007", "AC1024": "2010", "AC1027": "2013", "AC1032": "2018 et suivantes"}
OBJETS = {"3DSOLID": "solides 3D", "REGION": "régions", "BODY": "solides 3D", "SURFACE": "surfaces", "MESH": "maillages", "ACAD_TABLE": "tableaux", "MULTILEADER": "lignes de repère multiples", "WIPEOUT": "masques",
          "PDFUNDERLAY": "PDF en fond", "VIEWPORT": "", "IMAGE": "images"}


def lire(source: Path, cible: Path) -> list[str]:
    """Convertit un DWG en DXF sans outil extérieur. Rend les remarques : unité, version, objets laissés de côté."""
    source = Path(source)
    with source.open("rb") as f:
        v = f.read(6).decode("ascii", "replace")
    if not v.startswith("AC1"):
        raise DonneesInvalides("Ce fichier n'est pas un dessin DWG.")
    if v not in VERSIONS:
        raise DonneesInvalides(f"Version de DWG non lue ({v}). Enregistrez le dessin en DWG 2000 ou plus récent, ou en DXF.")
    try:
        import ezdwg
        import ezdxf

        r = ezdwg.to_dxf(str(source), str(cible))
        unite = ezdwg.read(str(source)).insunits
        d = ezdxf.readfile(cible)
        d.header["$INSUNITS"] = int(unite) if isinstance(unite, int) else 0  # la conversion ne reprend pas l'unité du dessin
        d.saveas(cible)
    except Exception as e:  # noqa: BLE001 — fichier abîmé ou construction inconnue du lecteur
        Path(cible).unlink(missing_ok=True)
        raise DonneesInvalides("Lecture du DWG impossible : le fichier est peut-être endommagé, ou contient une construction que le lecteur ne connaît pas. Enregistrez-le en DXF.") from e
    if not r.written_entities:
        Path(cible).unlink(missing_ok=True)
        raise DonneesInvalides("Aucun trait lisible dans ce DWG.")
    notes = [f"DWG {VERSIONS[v]} lu directement : {r.written_entities} objets. Contrôlez les cotes avant usage."]
    perdus = {**r.unqueried_by_type}
    for k, n in r.skipped_by_type.items():
        perdus[k] = perdus.get(k, 0) + n
    t = [f"{OBJETS.get(k, k)} ({n})" for k, n in sorted(perdus.items()) if OBJETS.get(k, k)]
    if t:
        notes.append("Objets du DWG non repris : " + ", ".join(t) + ".")
    return notes


def trouver(chemin_configure: str = "") -> Path | None:
    if chemin_configure:
        p = Path(chemin_configure)
        return p if p.is_file() else None
    for racine in (os.environ.get("ProgramFiles", r"C:\Program Files"), r"C:\Program Files (x86)"):
        base = Path(racine) / "ODA"
        if base.is_dir():
            for exe in sorted(base.glob("*/ODAFileConverter.exe"), reverse=True):
                return exe
    t = shutil.which("ODAFileConverter")
    return Path(t) if t else None


def convertir_en_dxf(source: Path, cible: Path, chemin_configure: str = "") -> list[str]:
    """Lecture directe ; à défaut, par le convertisseur ODA si le poste en dispose. Rend les remarques."""
    try:
        return lire(source, cible)
    except DonneesInvalides:
        if trouver(chemin_configure) is None:
            raise
        _convertir(source, cible, "DXF", chemin_configure)
        return ["Converti par ODA File Converter : contrôlez les cotes."]


def convertir_en_dwg(source: Path, cible: Path, chemin_configure: str = "") -> Path:
    return _convertir(source, cible, "DWG", chemin_configure)


def _convertir(source: Path, cible: Path, vers: str, chemin_configure: str) -> Path:
    exe = trouver(chemin_configure)
    if exe is None:
        raise DonneesInvalides(AIDE)
    de = "DWG" if vers == "DXF" else "DXF"
    with tempfile.TemporaryDirectory() as td:
        e, s = Path(td) / "entree", Path(td) / "sortie"
        e.mkdir()
        s.mkdir()
        shutil.copyfile(source, e / f"plan.{de.lower()}")
        options = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
        try:
            subprocess.run([str(exe), str(e), str(s), "ACAD2018", vers, "0", "1"], timeout=180, check=False, capture_output=True, **options)
        except (OSError, subprocess.TimeoutExpired) as x:
            raise DonneesInvalides("La conversion DWG n'a pas abouti.") from x
        r = next((f for f in s.iterdir() if f.suffix.upper() == f".{vers}"), None)
        if r is None:
            raise DonneesInvalides("La conversion DWG n'a produit aucun fichier : le fichier est peut-être endommagé.")
        shutil.copyfile(r, cible)
    return cible
