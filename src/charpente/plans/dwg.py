"""DWG : conversion locale par ODA File Converter, s'il est installé sur le poste. Aucun lecteur DWG n'est supposé."""

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from ..domaine.erreurs import DonneesInvalides

AIDE = ("Le format DWG demande l'outil gratuit « ODA File Converter » installé sur ce poste. Installez-le puis indiquez "
        "son emplacement dans Paramètres, ou enregistrez le plan en DXF depuis votre logiciel de dessin.")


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


def convertir_en_dxf(source: Path, cible: Path, chemin_configure: str = "") -> Path:
    return _convertir(source, cible, "DXF", chemin_configure)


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
