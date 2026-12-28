"""Contrôle de l'installateur livré, sur un poste d'essai Windows : le vrai fichier, pas ce qu'en dit un ancien journal.

    python controler_installateur.py <installateur.exe> <racine du dépôt au commit livré> <dossier du rapport> <SHA-256 attendu>

Le logiciel est installé, essayé réseau coupé, puis désinstallé. À ne lancer que sur une machine d'essai."""

import hashlib
import json
import os
import platform
import struct
import subprocess
import sys
import time
import winreg
from datetime import UTC, datetime
from pathlib import Path

from correspondance import comparer

INST, DEPOT, RAP, ATTENDU = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4].lower()
RAP.mkdir(parents=True, exist_ok=True)
LOCAL = Path(os.environ["LOCALAPPDATA"])
APP, DONNEES = LOCAL / "Programs" / "CalculCharpentes", LOCAL / "CalculCharpentes"
EXE = APP / "CalculCharpentes.exe"
CLE = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\CalculCharpentes"
REGLE = "Controle CalculCharpentes hors ligne"
rapport, echecs = {}, 0


def dire(ok, quoi):
    global echecs
    print(("OK     " if ok else "ECHEC  ") + quoi, flush=True)
    rapport.setdefault("contrôles", []).append([bool(ok), quoi])
    echecs += not ok
    return ok


def compile_le(f: Path) -> str:
    """Date écrite par l'éditeur de liens dans l'en-tête du programme."""
    with f.open("rb") as h:
        t = h.read(4096)
    pe = struct.unpack_from("<I", t, 0x3C)[0]
    return datetime.fromtimestamp(struct.unpack_from("<I", t, pe + 8)[0], UTC).isoformat()


def version(f: Path) -> dict:
    ps = f"(Get-Item -LiteralPath '{f}').VersionInfo | Select-Object FileVersion,ProductVersion,ProductName | ConvertTo-Json"
    return json.loads(subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, check=True).stdout)


def lancer(*a, delai=900):
    return subprocess.run([str(x) for x in a], timeout=delai, check=False).returncode


v = sys.getwindowsversion()
rapport["poste"] = {"windows": platform.platform(), "build": v.build, "type": "poste de travail" if v.product_type == 1 else "serveur", "processeur": os.environ.get("RUNNER_ARCH") or os.environ.get("PROCESSOR_ARCHITEW6432") or os.environ.get("PROCESSOR_ARCHITECTURE"),
                    "machine": "virtuelle (GitHub Actions)" if os.environ.get("GITHUB_ACTIONS") else "à préciser"}
print(rapport["poste"], flush=True)
sha = hashlib.sha256(INST.read_bytes()).hexdigest()
signature = subprocess.run(["pwsh", "-NoProfile", "-Command", f"(Get-AuthenticodeSignature -LiteralPath '{INST}').Status"], capture_output=True, text=True, check=False).stdout.strip()
rapport["installateur"] = {"nom": INST.name, "octets": INST.stat().st_size, "sha256": sha, "signature": signature}
print(rapport["installateur"], flush=True)
dire(sha == ATTENDU, f"SHA-256 recalculé sur le fichier : {sha}")
dire(lancer(INST, "/S") == 0 and EXE.is_file(), "installation silencieuse")
with winreg.OpenKey(winreg.HKEY_CURRENT_USER, CLE) as k:
    inscrit = winreg.QueryValueEx(k, "DisplayVersion")[0]
rapport["programme"] = {"version inscrite": inscrit, "version du fichier": version(EXE), "assemblé le (UTC)": datetime.fromtimestamp(EXE.stat().st_mtime, UTC).isoformat(), "amorce compilée le (UTC)": compile_le(EXE),
                        "sha256 du programme": hashlib.sha256(EXE.read_bytes()).hexdigest(), "octets installés": sum(f.stat().st_size for f in APP.rglob("*") if f.is_file()), "fichiers installés": sum(f.is_file() for f in APP.rglob("*"))}
print(rapport["programme"], flush=True)
attendue = INST.name.split("-")[1]
dire(inscrit == attendue and rapport["programme"]["version du fichier"]["FileVersion"].strip() == attendue, f"version {attendue} : nom du fichier, propriétés du programme et liste des programmes installés")
r = rapport["correspondance"] = comparer(APP, DEPOT)
dire(not (r["différents"] or r["inconnus du dépôt"] or r["ressources différentes"] or r["absents du programme"]), f"programme livré identique au code du dépôt : {r['modules livrés']} modules comparés instruction par instruction, {r['ressources']} ressources")
coupe = lancer("netsh", "advfirewall", "firewall", "add", "rule", f"name={REGLE}", "dir=out", "action=block", f"program={EXE}", "enable=yes")
dire(coupe == 0, "réseau coupé pour le programme installé")
if not os.environ.get("RAPIDE"):  # mise au point du pilotage à l'écran seulement
    code = lancer(EXE, "--essai", RAP / "autocontrole.txt", f"captures={RAP / 'ecrans.png'}")
    texte = (RAP / "autocontrole.txt").read_text("utf-8")
    print(texte, flush=True)
    dire(code == 0, "auto-contrôle du programme installé, réseau coupé")
if "--projet" in sys.argv:
    dire(lancer(sys.executable, Path(__file__).parent / "essai_projet.py", EXE, DONNEES / "base" / "charpente.db", RAP / "captures") == 0, "projet créé à l'écran, enregistré, rouvert à l'identique, réseau coupé")
else:
    p = subprocess.Popen([str(EXE)])
    time.sleep(25)
    dire(p.poll() is None and (DONNEES / "base" / "charpente.db").exists(), "démarrage normal")
    lancer("taskkill", "/PID", p.pid, "/F", "/T")
    time.sleep(3)
lancer("taskkill", "/IM", EXE.name, "/F", "/T")  # un essai arrêté en route laisse le programme ouvert, et la désinstallation le refuse
time.sleep(3)
lancer(APP / "desinstaller.exe", "/S")
for _ in range(60):
    if not EXE.exists():
        break
    time.sleep(1)
dire(not EXE.exists() and (DONNEES / "base" / "charpente.db").exists(), "désinstallation ; les données de l'utilisateur restent")
lancer("netsh", "advfirewall", "firewall", "delete", "rule", f"name={REGLE}")
rapport["fait le (UTC)"] = datetime.now(UTC).isoformat()
rapport["essai GitHub"] = os.environ.get("GITHUB_RUN_ID", "")
(RAP / "controle_installateur.json").write_text(json.dumps(rapport, ensure_ascii=False, indent=1), "utf-8")
print("RESULTAT :", "conforme" if not echecs else f"{echecs} écart(s)")
sys.exit(bool(echecs))
