"""Rassemble les textes de licence de tout ce qui est livré, depuis l'environnement même qui construit l'exécutable.

La construction échoue si un composant livré n'a pas de texte de licence.
"""

import re
import shutil
import sys
from importlib.metadata import distribution, requires
from pathlib import Path

ICI = Path(__file__).parent
CIBLE = ICI / "construction_licences"
# Outils de construction ou d'essai : absents du logiciel installé.
OUTILS = {"pyinstaller", "pyinstaller-hooks-contrib", "pytest", "iniconfig", "pluggy", "pygments", "colorama", "altgraph", "pefile", "pywin32-ctypes",
          "setuptools", "greenlet"}
LGPL = {"pyside6-essentials", "shiboken6", "ifcopenshell", "cadquery-ocp-novtk", "cadquery-ocp-proxy"}  # textes fournis dans textes_licences
nom = lambda x: re.sub(r"[-_.]+", "-", x).lower()  # noqa: E731


def livres() -> list[str]:
    """Composants des exigences et leurs dépendances installées."""
    lignes = (ICI / "requirements-windows.txt").read_text("utf-8").splitlines()
    a_voir, vus = [nom(re.split(r"[=<>~! ;\[]", x, maxsplit=1)[0]) for x in lignes if x.strip() and not x.startswith("#")], []
    while a_voir:
        n = a_voir.pop()
        if n in vus or n in OUTILS:
            continue
        try:
            for r in requires(n) or []:
                if "extra ==" not in r:
                    a_voir.append(nom(re.split(r"[=<>~!; \[(]", r, maxsplit=1)[0]))
            vus.append(n)
        except Exception:  # noqa: BLE001 — dépendance d'une autre plateforme, non installée
            continue
    return sorted(vus)


def rassembler() -> Path:
    shutil.rmtree(CIBLE, ignore_errors=True)
    CIBLE.mkdir(parents=True)
    for f in (ICI / "textes_licences").glob("*.txt"):
        shutil.copyfile(f, CIBLE / f.name)
    py = Path(sys.base_prefix) / "LICENSE.txt"
    if py.exists():
        shutil.copyfile(py, CIBLE / "Python.txt")
    lignes, manques = [f"Python {sys.version.split()[0]} : PSF-2.0"], []
    for n in livres():
        d = distribution(n)
        textes = [f for f in d.files or [] if re.search(r"(licen[cs]e|copying|notice)", f.name, re.I) and not f.name.endswith((".py", ".pyc"))]
        textes += [f for f in d.files or [] if "/licenses/" in f.as_posix().lower() and f.suffix.lower() in ("", ".txt", ".md") and f not in textes]
        textes = [f for f in textes if ".dist-info" in str(f) or f.parent.name.lower() == n.replace("-", "_")] or textes[:3]
        for k, f in enumerate(textes):
            if Path(d.locate_file(f)).is_file():
                shutil.copyfile(d.locate_file(f), CIBLE / f"{d.metadata['Name']}{'' if not k else f'_{f.stem[:40]}'}.txt")
        if not textes and n not in LGPL:
            manques.append(n)
        licence = d.metadata.get("License-Expression") or (d.metadata.get("License") or "").strip().splitlines()[:1] or "voir le texte joint"
        licence = licence if isinstance(licence, str) else licence[0]
        lignes.append(f"{d.metadata['Name']} {d.version} : {'LGPL-3.0' if n in ('pyside6-essentials', 'shiboken6') else licence[:90]}")
    if manques:
        sys.exit("Texte de licence introuvable pour : " + ", ".join(manques))
    (CIBLE / "LISEZMOI.txt").write_text(
        "Composants tiers livrés avec Calcul Charpentes Métalliques\n\n" + "\n".join(lignes) + "\nPolices DejaVu : licence DejaVu / Bitstream Vera\n\n"
        "Qt, PySide6 et Shiboken sont utilisés sans modification sous la licence LGPL-3.0 (textes LGPL-3.0.txt et GPL-3.0.txt). Ils restent dans des\n"
        "fichiers séparés, dans le dossier « _internal » : vous pouvez les remplacer par une version compatible de votre choix. Leur rétro-ingénierie\n"
        "est permise pour déboguer un tel remplacement. Sources : https://download.qt.io/official_releases/ et https://code.qt.io/\n\n"
        "Open CASCADE Technology (noyau de solides) est utilisé sans modification, à travers le module OCP, sous la licence LGPL-2.1 avec exception\n"
        "(OpenCASCADE_LGPL-2.1.txt, OpenCASCADE_exception.txt). Ses bibliothèques restent dans des fichiers séparés, remplaçables, dans\n"
        "« _internal ». Sources : https://github.com/Open-Cascade-SAS/OCCT et https://github.com/CadQuery/OCP\n"
        "Reconnaissance de texte : modèles PP-OCRv6 de PaddleOCR, au format ONNX, tirés du paquet RapidOCR 3.10.1 (Apache-2.0).\n"
        "Le dessin DWG qui sert au contrôle de l'installation vient d'ACadSharp (MIT).\n\n"
        "Open CASCADE est livré avec FreeImage (FIPL), LibRaw (LGPL-2.1 ou CDDL-1.0), OpenEXR, Imath, FreeType, libjpeg-turbo, Little CMS, libpng, libtiff,\n"
        "libwebp, OpenJPEG, OpenJPH, LERC, libdeflate, liblzma, zlib et zstd : un texte par composant dans ce dossier.\n", "utf-8")
    return CIBLE


if __name__ == "__main__":
    print(rassembler(), len(list(CIBLE.iterdir())), "fichiers")
    print((CIBLE / "LISEZMOI.txt").read_text("utf-8"))
