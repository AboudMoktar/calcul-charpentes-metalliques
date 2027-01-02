"""Essai complet de l'installateur sous Windows : installer, contrôler, mettre à jour, désinstaller. Échoue au premier écart.

À n'utiliser que sur une machine d'essai : le logiciel est désinstallé à la fin (les données ne le sont jamais).
"""

import hashlib
import os
import sqlite3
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
ancien = Path(sys.argv[1]) if len(sys.argv) > 1 else None


def lancer(*a, attendu=0):
    r = subprocess.run([str(x) for x in a], timeout=600, check=False).returncode
    if r != attendu:
        sys.exit(f"ECHEC : {Path(a[0]).name} {a[1:]} a renvoyé {r} au lieu de {attendu}")


def verifier(ok, quoi):
    print(("OK     " if ok else "ECHEC  ") + quoi, flush=True)
    if not ok:
        sys.exit(1)


v = sys.getwindowsversion()
with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion") as k:
    produit = winreg.QueryValueEx(k, "ProductName")[0]
if v.product_type == 1 and v.build >= 22000:  # le registre de Windows 11 garde le nom « Windows 10 »
    produit = produit.replace("Windows 10", "Windows 11")
print(f"{produit}, version {v.major}.{v.minor}.{v.build}, produit de type {'poste de travail' if v.product_type == 1 else 'serveur'}, processeur {os.environ.get('PROCESSOR_ARCHITECTURE')}", flush=True)
if ancien:  # poste où l'ancienne version a déjà servi
    lancer(ancien, "/S")
    p = subprocess.Popen([str(APP / "CalculCharpentes.exe")])
    time.sleep(20)
    verifier(p.poll() is None and (DONNEES / "base" / "charpente.db").exists(), f"ancienne version installée et lancée ({ancien.name})")
    subprocess.run(["taskkill", "/PID", str(p.pid), "/F", "/T"], check=False, capture_output=True)
    time.sleep(3)
    cx = sqlite3.connect(DONNEES / "base" / "charpente.db")
    avant = cx.execute("PRAGMA user_version").fetchone()[0]
    cx.execute("INSERT INTO parametres (cle, valeur) VALUES ('temoin', '{\"v\": \"conservé\"}')")
    cx.commit()
    cx.close()
lancer(installateur, "/S")
exe = APP / "CalculCharpentes.exe"
verifier(exe.exists(), "installation silencieuse")
pris = [f.stat().st_size for f in APP.rglob("*") if f.is_file()]
print(f"Taille installée : {sum(pris) / 1e6:.0f} Mo, {len(pris)} fichiers", flush=True)
verifier((APP / "_internal" / "licences" / "LGPL-3.0.txt").exists() and len(list((APP / "_internal" / "licences").iterdir())) > 15, "textes de licence installés")
with winreg.OpenKey(winreg.HKEY_CURRENT_USER, CLE) as k:
    verifier(winreg.QueryValueEx(k, "DisplayVersion")[0] in installateur.name, "inscription dans les programmes installés")
# hors ligne : le pare-feu interdit toute sortie au programme installé, en plus du verrou interne
REGLE = "Essai CalculCharpentes hors ligne"
r = subprocess.run(["netsh", "advfirewall", "firewall", "add", "rule", f"name={REGLE}", "dir=out", "action=block", f"program={exe}", "enable=yes"], check=False, capture_output=True)
verifier(r.returncode == 0, "accès au réseau coupé pour le programme installé (pare-feu de Windows)")
lancer(exe, "--essai", SORTIE / "essai_windows.txt", f"captures={SORTIE / 'ecran_windows.png'}")
print((SORTIE / "essai_windows.txt").read_text("utf-8"))
p = subprocess.Popen([str(exe)])
time.sleep(20)
verifier(p.poll() is None and (DONNEES / "base" / "charpente.db").exists(), "lancement normal, base créée")
connexions = [li for li in subprocess.run(["netstat", "-ano"], capture_output=True, text=True, errors="replace", check=False).stdout.splitlines() if li.split()[-1:] == [str(p.pid)]]
verifier(not connexions, "aucune connexion ouverte par le logiciel")
if ancien:
    cx = sqlite3.connect(DONNEES / "base" / "charpente.db")
    apres, temoin = cx.execute("PRAGMA user_version").fetchone()[0], cx.execute("SELECT valeur FROM parametres WHERE cle = 'temoin'").fetchone()
    cx.close()
    verifier(apres > avant and temoin and "conserv" in temoin[0] and list((DONNEES / "sauvegardes").glob("*avant-migration.zip")),
             f"mise à jour depuis {ancien.name} : base migrée ({avant} vers {apres}), données conservées, sauvegarde faite avant")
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
subprocess.run(["netsh", "advfirewall", "firewall", "delete", "rule", f"name={REGLE}"], check=False, capture_output=True)
print(f"{installateur.name} : {installateur.stat().st_size / 1e6:.0f} Mo, SHA-256 {hashlib.sha256(installateur.read_bytes()).hexdigest()}")
print("RESULTAT : installateur conforme")
