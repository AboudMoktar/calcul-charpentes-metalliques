# PyInstaller : application Windows autonome, sans console, sans composant réseau.
from importlib.util import find_spec
from pathlib import Path

racine = Path(SPECPATH).parent
modeles = Path(next(iter(find_spec("rapidocr").submodule_search_locations))) / "models"  # les modèles seuls, pas le paquet
ocr = [(str(f), "ocr") for f in modeles.glob("PP-OCR*.onnx")]
if len(ocr) != 2:
    raise SystemExit("Modèles de reconnaissance de texte absents : pip install --no-deps -r packaging/requirements-modeles.txt")
a = Analysis(
    [str(racine / "packaging" / "lanceur.py")],
    pathex=[str(racine / "src")],
    datas=[(str(racine / "src" / "charpente" / "ressources"), "charpente/ressources"), (str(racine / "packaging" / "construction_licences"), "licences"),
           (str(racine / "packaging" / "construction_manifeste" / "manifeste.json"), "controle"), *ocr],  # manifeste : packaging/manifeste.py
    # scipy._cyutility : importé par le code compilé de SciPy 1.16, PyInstaller ne l'ajoute de lui-même qu'à partir de la 1.17
    hiddenimports=["charpente.essai", "sqlalchemy.dialects.sqlite", "scipy._cyutility", "OCP"],
    excludes=["PySide6.QtNetwork", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtWebEngineCore",
              "PySide6.QtDBus", "tkinter", "matplotlib", "pytest", "IPython", "pandas", "Pynite", "scipy.stats", "scipy.signal", "scipy.integrate", "scipy.ndimage",
              "scipy.interpolate", "scipy.io", "ifcopenshell", "shapely", "rapidocr", "cv2", "onnx", "sympy",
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
