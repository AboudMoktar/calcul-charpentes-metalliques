"""Exécuté avant le logiciel, dans le paquet Ubuntu seulement.

1. Sous Wayland, la fenêtre dessinée par Qt n'a pas ses boutons réduire, agrandir et fermer sur le bureau d'Ubuntu : le logiciel passe par Xwayland, présent d'office, et reprend une fenêtre ordinaire.
2. Un programme du système lancé par le logiciel (lecteur PDF, LibreOffice, gestionnaire de fichiers) ne doit pas hériter des bibliothèques et modules internes : il pourrait ne pas démarrer.
"""

import os
import subprocess
import sys

if os.environ.get("WAYLAND_DISPLAY") and os.environ.get("DISPLAY"):
    os.environ.setdefault("QT_QPA_PLATFORM", "xcb;wayland")

_interne, _lancer = os.path.realpath(sys._MEIPASS), subprocess.Popen.__init__


def _propre(env) -> dict:
    r = {k: v for k, v in env.items() if not k.startswith(("_PYI_", "_MEI", "PYSIDE", "QT_PLUGIN_PATH", "QML2_IMPORT_PATH"))}
    if r.get("QT_QPA_PLATFORM") == "xcb;wayland":
        r.pop("QT_QPA_PLATFORM")
    avant = r.pop("LD_LIBRARY_PATH_ORIG", None)
    if r.get("LD_LIBRARY_PATH", "").split(":")[0] and os.path.realpath(r["LD_LIBRARY_PATH"].split(":")[0]) == _interne:
        r.pop("LD_LIBRARY_PATH")
        if avant:
            r["LD_LIBRARY_PATH"] = avant
    return r


def _init(self, args, *a, **k):
    programme = args if isinstance(args, (str, bytes)) else next(iter(args), "")
    if not os.path.realpath(os.fsdecode(programme)).startswith(os.path.dirname(_interne) + os.sep) and len(a) < 10:
        k["env"] = _propre(os.environ if k.get("env") is None else k["env"])
    _lancer(self, args, *a, **k)


subprocess.Popen.__init__ = _init
