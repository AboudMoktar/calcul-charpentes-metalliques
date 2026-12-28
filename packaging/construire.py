"""Construit l'installateur Windows. À lancer sous Windows :

    py -3.13 -m venv .venv && .venv\\Scripts\\pip install -e .[dev]
    .venv\\Scripts\\python packaging\\construire.py

Nécessite NSIS (https://nsis.sourceforge.io) pour l'étape finale. Refuse de construire si un test échoue.
"""

import re
import shutil
import subprocess
import sys
from pathlib import Path

import licences
import manifeste

ICI = Path(__file__).parent
RACINE = ICI.parent
VERSION = re.search(r'__version__ = "([\d.]+)"', (RACINE / "src/charpente/__init__.py").read_text("utf-8")).group(1)


def fichier_version() -> None:
    n = tuple(int(x) for x in VERSION.split(".")) + (0,)
    champs = {"FileDescription": "Calcul Charpentes Métalliques", "ProductName": "Calcul Charpentes Métalliques", "FileVersion": VERSION,
              "ProductVersion": VERSION, "OriginalFilename": "CalculCharpentes.exe", "InternalName": "CalculCharpentes"}
    s = ", ".join(f"StringStruct({k!r}, {v!r})" for k, v in champs.items())
    (ICI / "version.txt").write_text(
        f"VSVersionInfo(ffi=FixedFileInfo(filevers={n}, prodvers={n}, mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),\n"
        f"kids=[StringFileInfo([StringTable('040C04B0', [{s}])]), VarFileInfo([VarStruct('Translation', [1036, 1200])])])\n", "utf-8")


def executable() -> None:
    fichier_version()
    licences.rassembler()
    manifeste.ecrire(ICI / "construction_manifeste" / "manifeste.json")
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--distpath", str(ICI / "sortie"),
                    "--workpath", str(ICI / "construction"), str(ICI / "CalculCharpentes.spec")], check=True, cwd=RACINE)


def installateur() -> Path:
    nsis = shutil.which("makensis") or r"C:\Program Files (x86)\NSIS\makensis.exe"
    subprocess.run([nsis, "-V2", "-INPUTCHARSET", "UTF8", f"-DVERSION={VERSION}", str(ICI / "installateur.nsi")], check=True, cwd=ICI)
    return ICI / "sortie" / f"CalculCharpentes-{VERSION}-installation.exe"


if __name__ == "__main__":
    if "--installateur-seul" not in sys.argv:
        if "--sans-tests" not in sys.argv:
            subprocess.run([sys.executable, "-m", "pytest", "-q"], check=True, cwd=RACINE)
        executable()
        essai = ICI / "construction" / "essai.txt"
        code = subprocess.run([str(ICI / "sortie" / "CalculCharpentes" / "CalculCharpentes.exe"), "--essai", str(essai)]).returncode
        print(essai.read_text("utf-8") if essai.exists() else "Aucun rapport : l'exécutable n'a pas démarré", flush=True)
        if code:
            sys.exit(f"Contrôle de l'exécutable en échec (code {code})")
    if "--executable-seul" not in sys.argv:
        print("Installateur :", installateur())
