"""Construit le paquet Ubuntu (.deb, 64 bits Intel ou AMD) à partir du même code et du même fichier PyInstaller que l'installateur Windows.

    python packaging/linux/construire_deb.py [dossier de sortie]

À lancer sous Ubuntu, avec les versions de packaging/requirements-windows.txt et packaging/requirements-modeles.txt. Rien n'est changé dans src/.
Les bibliothèques du système (X11, Wayland, GTK, libstdc++…) sont retirées du paquet et déclarées en dépendances : embarquées, celles d'un Ubuntu gênent le pilote graphique d'un autre.
"""

import shutil
import subprocess
import sys
from pathlib import Path

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI.parent))
import construire  # noqa: E402

REVISION = 2  # du paquet : le logiciel est le même
NOM, OPT = "calcul-charpentes-metalliques", "opt/calcul-charpentes"
GARDEES = ("libbz2.so", "libffi.so", "liblzma.so", "libpython")  # employées par Python, dont le nom ou la version change d'un Ubuntu à l'autre
DEPENDANCES = ["libc6 (>= 2.35)", "libstdc++6", "libgcc-s1", "zlib1g", "libexpat1", "libegl1", "libgl1", "libopengl0", "libfontconfig1", "libdbus-1-3", "libglib2.0-0t64 | libglib2.0-0", "libxkbcommon0", "libxkbcommon-x11-0",
               "libx11-6", "libx11-xcb1", "libxcb1", "libxcb-cursor0", "libxcb-glx0", "libxcb-icccm4", "libxcb-image0", "libxcb-keysyms1", "libxcb-randr0", "libxcb-render-util0", "libxcb-render0", "libxcb-shape0", "libxcb-shm0",
               "libxcb-sync1", "libxcb-util1", "libxcb-xfixes0", "libxcb-xkb1", "libwayland-client0", "libwayland-cursor0", "libwayland-egl1", "xdg-utils"]


def alleger(d: Path) -> list[str]:
    """Retire les bibliothèques prises dans le système, et les modules de Qt sans usage ici."""
    interne, otees = d / "_internal", []
    systeme = {f.name for r in ("/lib/x86_64-linux-gnu", "/usr/lib/x86_64-linux-gnu") for f in Path(r).glob("*.so*")}
    for f in interne.glob("*.so*"):
        if not f.is_symlink() and f.name in systeme and not f.name.startswith(GARDEES):
            f.unlink()
            otees.append(f.name)
    qt = interne / "PySide6" / "Qt"
    for motif in ("plugins/platformthemes/libqgtk3.so", "plugins/platforms/libqeglfs.so", "plugins/platforms/libqlinuxfb.so", "plugins/platforms/libqvkkhrdisplay.so", "plugins/platforms/libqvnc.so", "plugins/platforms/libqminimalegl.so",
                  "plugins/egldeviceintegrations", "lib/libQt6EglF*", "lib/libQt6Network*"):
        for f in qt.glob(motif):
            shutil.rmtree(f) if f.is_dir() else f.unlink()
            otees.append(f.name)
    for f in interne.iterdir():  # raccourcis vers ce qui vient d'être retiré
        if f.is_symlink() and not f.exists():
            f.unlink()
    return sorted(otees)


def paquet(d: Path, sortie: Path) -> Path:
    racine = construire.ICI / "construction" / "deb"
    shutil.rmtree(racine, ignore_errors=True)
    (racine / "DEBIAN").mkdir(parents=True)
    (racine / "usr/share/applications").mkdir(parents=True)
    (racine / OPT).parent.mkdir(parents=True)
    shutil.copytree(d, racine / OPT, symlinks=True)
    shutil.copyfile(construire.RACINE / "src/charpente/ressources/icone.png", racine / OPT / "icone.png")
    (racine / "usr/share/applications" / f"{NOM}.desktop").write_text(
        f"[Desktop Entry]\nType=Application\nName=Calcul Charpentes Métalliques\nComment=Version {construire.VERSION}, à évaluer : aucun résultat n'est relu par un ingénieur\nExec=/{OPT}/CalculCharpentes\n"
        f"Icon=/{OPT}/icone.png\nTerminal=false\nCategories=Engineering;Science;\n", "utf-8")
    taille = sum(f.stat().st_size for f in racine.rglob("*") if f.is_file() and not f.is_symlink()) // 1024
    (racine / "DEBIAN/control").write_text(
        f"Package: {NOM}\nVersion: {construire.VERSION}-{REVISION}\nArchitecture: amd64\nMaintainer: Mokhtar ABOUD <aucune-adresse@invalid>\nInstalled-Size: {taille}\nSection: science\nPriority: optional\nDepends: {', '.join(DEPENDANCES)}\n"
        "Description: Calcul de charpentes métalliques (version d'évaluation)\n Fonctionne sans Internet. À évaluer : aucun ingénieur structure n'a relu ses résultats.\n Ne pas employer pour un ouvrage réel ni pour la fabrication.\n", "utf-8")
    for f in racine.rglob("*"):
        if not f.is_symlink():
            f.chmod(0o755 if f.is_dir() or f.name == "CalculCharpentes" or ".so" in f.name else 0o644)
    sortie.mkdir(parents=True, exist_ok=True)
    cible = sortie / f"CalculCharpentes-{construire.VERSION}-ubuntu-{REVISION}.deb"
    subprocess.run(["dpkg-deb", "--root-owner-group", "-Zxz", "-z6", "--build", str(racine), str(cible)], check=True)
    return cible


if __name__ == "__main__":
    spec = construire.ICI / "CalculCharpentes.spec"
    origine = spec.read_text("utf-8")
    if origine.count("    noarchive=False,\n") != 1:
        sys.exit("CalculCharpentes.spec a changé : revoir l'ajout de demarrage.py")
    try:  # même recette que Windows, avec demarrage.py en plus
        spec.write_text(origine.replace("    noarchive=False,\n", f"    noarchive=False, runtime_hooks=[{str(ICI / 'demarrage.py')!r}],\n"), "utf-8")
        construire.executable()
    finally:
        spec.write_text(origine, "utf-8")
    d = construire.ICI / "sortie" / "CalculCharpentes"
    print("Retirées :", ", ".join(alleger(d)))
    print("Paquet :", paquet(d, Path(sys.argv[1]) if len(sys.argv) > 1 else construire.ICI / "sortie"))
