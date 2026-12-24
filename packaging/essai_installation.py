"""Essai complet de l'installateur sous Windows : installer, contrôler, mettre à jour, désinstaller. Échoue au premier écart.

À n'utiliser que sur une machine d'essai : le logiciel est désinstallé à la fin (les données ne le sont jamais).
"""

import os
import subprocess
import sys
import time
import winreg
from pathlib import Path

SORTIE = Path(__file__).parent / "sortie"
LOCAL = Path(os.environ["LOCALAPPDATA"])
APP, DONNEES = LOCAL / "Programs" / "CalculCharpentes", LOCAL / "CalculCharpentes"
CLE = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\CalculCharpentes"
installateur = next(SORTIE.glob("*-installation.exe"))


def lancer(*a, attendu=0):
    r = subprocess.run([str(x) for x in a], timeout=600, check=False).returncode
    if r != attendu:
        sys.exit(f"ECHEC : {Path(a[0]).name} {a[1:]} a renvoyé {r} au lieu de {attendu}")


def verifier(ok, quoi):
    print(("OK     " if ok else "ECHEC  ") + quoi, flush=True)
    if not ok:
        sys.exit(1)


v = sys.getwindowsversion()
print(f"Windows {v.major}.{v.minor}.{v.build}")
lancer(installateur, "/S")
exe = APP / "CalculCharpentes.exe"
verifier(exe.exists(), "installation silencieuse")
with winreg.OpenKey(winreg.HKEY_CURRENT_USER, CLE) as k:
    verifier(winreg.QueryValueEx(k, "DisplayVersion")[0] in installateur.name, "inscription dans les programmes installés")
lancer(exe, "--essai", SORTIE / "essai_windows.txt", f"captures={SORTIE / 'ecran_windows.png'}")
print((SORTIE / "essai_windows.txt").read_text("utf-8"))
p = subprocess.Popen([str(exe)])
time.sleep(20)
verifier(p.poll() is None and (DONNEES / "base" / "charpente.db").exists(), "lancement normal, base créée")
lancer(installateur, "/S", attendu=2)
verifier(p.poll() is None, "installation refusée tant que le logiciel est ouvert")
subprocess.run(["taskkill", "/PID", str(p.pid), "/F", "/T"], check=False, capture_output=True)
time.sleep(3)
(DONNEES / "projets" / "temoin.txt").write_text("temoin")
(APP / "_internal" / "ancien.txt").write_text("fichier d'une ancienne version")
lancer(installateur, "/S")
verifier(not (APP / "_internal" / "ancien.txt").exists() and (DONNEES / "projets" / "temoin.txt").exists(), "mise à jour, données conservées")
lancer(APP / "desinstaller.exe", "/S")
for _ in range(60):
    if not exe.exists():
        break
    time.sleep(1)
verifier(not exe.exists() and (DONNEES / "projets" / "temoin.txt").exists() and (DONNEES / "base" / "charpente.db").exists(), "désinstallation, données conservées")
print("RESULTAT : installateur conforme")
