"""Exigence non négociable : rien ne sort du poste, rien de confidentiel n'entre dans le dépôt."""

import ast
import logging
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest
from conftest import integrer

from charpente.donnees import sauvegardes

RACINE = Path(__file__).parent.parent
RESEAU = {"requests", "urllib", "urllib3", "http", "httpx", "aiohttp", "ftplib", "smtplib", "socketserver", "websockets",
          "xmlrpc", "webbrowser", "telnetlib", "paramiko"}


def _imports(f):
    for n in ast.walk(ast.parse(f.read_text("utf-8"))):
        if isinstance(n, ast.Import):
            yield from (a.name for a in n.names)
        elif isinstance(n, ast.ImportFrom) and n.module and n.level == 0:
            yield n.module


def test_aucun_module_reseau_dans_le_code():
    for f in (RACINE / "src").rglob("*.py"):
        for m in _imports(f):
            assert m.split(".")[0] not in RESEAU and "QtNetwork" not in m and "QtWebEngine" not in m, f"{f.name} importe {m}"
            # essai.py tente une connexion pour prouver que le verrou la refuse
            assert m != "socket" or f.name in ("reseau.py", "essai.py")


def test_verrou_reseau_actif():
    code = ("import sys; sys.path.insert(0, r'%s')\n"
            "from charpente.securite.reseau import verrouiller, ConnexionInterdite\nverrouiller()\n"
            "import socket, urllib.request\nn = 0\n"
            "for f in (lambda: socket.create_connection(('127.0.0.1', 9)), lambda: socket.socket().connect(('127.0.0.1', 9)),\n"
            "          lambda: urllib.request.urlopen('http://127.0.0.1:9'), lambda: socket.getaddrinfo('exemple.test', 80)):\n"
            "    try: f()\n    except OSError as e: n += 'uniquement en local' in str(e)\nprint(n)") % (RACINE / "src")
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    assert r.stdout.strip() == "4", r.stderr


def test_depot_sans_fichier_confidentiel():
    try:
        r = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=RACINE, capture_output=True, text=True, check=True)
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("hors dépôt Git")
    interdits = (".xls", ".xlsx", ".xlsm", ".xlsb", ".xltx", ".db", ".sqlite", ".sqlite3", ".ccproj", ".ccmoteurs")
    assert [f for f in r.stdout.splitlines() if f.strip('"').lower().endswith(interdits)] == []


def test_sauvegardes_et_journaux_sans_formule(noyau, classeurs):
    integrer(noyau, classeurs)
    with zipfile.ZipFile(noyau.sauvegarder()) as z:
        assert not [n for n in z.namelist() if n.startswith("moteurs")]
        contenu = b"".join(z.read(n) for n in z.namelist())
    logging.shutdown()
    contenu += b"".join(f.read_bytes() for f in noyau.emp.journaux.iterdir())
    for secret in (b"VLOOKUP", b"B6*B3", b"Coefficient", str(classeurs[0]).encode(), classeurs[0].name.encode()):
        assert secret not in contenu
    assert sauvegardes.verifier(sauvegardes.lister(noyau.emp)[0].chemin)["moteurs_inclus"] is False
