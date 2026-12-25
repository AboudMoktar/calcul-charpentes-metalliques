# PyInstaller : application Windows autonome, sans console, sans composant réseau.
from pathlib import Path

racine = Path(SPECPATH).parent
a = Analysis(
    [str(racine / "packaging" / "lanceur.py")],
    pathex=[str(racine / "src")],
    datas=[(str(racine / "src" / "charpente" / "ressources"), "charpente/ressources"), (str(racine / "packaging" / "construction_licences"), "licences")],
    # scipy._cyutility : importé par le code compilé de SciPy 1.16, PyInstaller ne l'ajoute de lui-même qu'à partir de la 1.17
    hiddenimports=["charpente.essai", "sqlalchemy.dialects.sqlite", "scipy._cyutility", "OCP"],
    excludes=["PySide6.QtNetwork", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtWebEngineCore",
              "PySide6.QtDBus", "tkinter", "matplotlib", "pytest", "IPython", "pandas", "Pynite", "scipy.stats", "scipy.signal", "scipy.integrate", "scipy.optimize", "scipy.ndimage",
              "scipy.interpolate", "scipy.io", "scipy.fft", "scipy.spatial", "ifcopenshell", "shapely",
              "ezdxf.addons.drawing.matplotlib", "ezdxf.addons.drawing.pyqt", "setuptools", "pip"],
    noarchive=False,
)
# opengl32sw.dll est gardé : Qt s'en sert quand le pilote graphique manque (bureau à distance, machine virtuelle)
inutiles = ("qt6network", "qt6qml", "qt6quick", "qt6openglwidgets", "qt6pdf", "qt6virtualkeyboard", "qtuiotouch", "qwebp", "qtiff",
            "qicns", "qtga", "qwbmp", "qtlsbackend", "qopensslbackend", "qschannelbackend", "qcertonlybackend", "networkinformation")
a.binaries = [b for b in a.binaries if not any(x in b[0].lower().replace("\\", "/") for x in inutiles)]
a.datas = [d for d in a.datas if "translations" not in d[0] or d[0].lower().endswith(("qtbase_fr.qm", "qt_fr.qm"))]
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="CalculCharpentes", console=False, upx=False,
          icon=str(racine / "packaging" / "icone.ico"), version=str(racine / "packaging" / "version.txt"))
coll = COLLECT(exe, a.binaries, a.datas, upx=False, name="CalculCharpentes")
