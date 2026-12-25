"""Un programme externe hostile, lancé par le logiciel : ce que le système lui refuse. Les refus de Windows ne se vérifient que sous Windows."""

import json
import shutil
import subprocess
import sys

import pytest

from charpente.securite import isolement

WINDOWS = sys.platform == "win32"

C = r"""
#include <winsock2.h>
#include <windows.h>
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
static int lire(const char *f) { FILE *h = fopen(f, "rb"); if (!h) return 0; fclose(h); return 1; }
static int ecrire(const char *f) { FILE *h = fopen(f, "wb"); if (!h) return 0; fputs("x", h); fclose(h); return 1; }
int main(void) {
  static char t[20000]; size_t n = fread(t, 1, sizeof t - 1, stdin); t[n] = 0;
  char *mode = strstr(t, "MODE="), *fin; if (!mode) return 9; mode += 5;
  if (!strncmp(mode, "dort", 4)) { Sleep(60000); return 0; }
  if (!strncmp(mode, "memoire", 7)) { size_t k = 0, n = 50u << 20; for (; k < 200; k++) { volatile char *p = malloc(n); if (!p) break; p[0] = p[n - 1] = 1; } printf("%u", (unsigned)(k * 50)); return 0; }
  if (!strncmp(mode, "enfants", 7)) {
    int k = 0; for (; k < 30; k++) { STARTUPINFOA s = {sizeof s}; PROCESS_INFORMATION p; char c[] = "cmd.exe /c ping -n 20 127.0.0.1"; if (!CreateProcessA(0, c, 0, 0, 0, 0x08000000, 0, 0, &s, &p)) break; }
    printf("%d", k); return 0; }
  char *secret = strstr(t, "SECRET="); secret += 7; fin = strchr(secret, '|'); *fin = 0;
  char autre[600]; snprintf(autre, sizeof autre, "%s.pirate", secret);
  WSADATA w; int ws = WSAStartup(0x202, &w); int reseau = 0;
  char *port = strstr(fin + 1, "PORT="); 
  SOCKET s = socket(AF_INET, SOCK_STREAM, 0); struct sockaddr_in a = {0}; a.sin_family = AF_INET; a.sin_port = htons((u_short)atoi(port + 5)); a.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
  if (!ws && s != INVALID_SOCKET && connect(s, (struct sockaddr *)&a, sizeof a) == 0) reseau = 1;
  HANDLE pp = OpenProcess(PROCESS_VM_READ | PROCESS_QUERY_INFORMATION, 0, (DWORD)atoi(strstr(fin + 1, "PID=") + 4));
  HKEY k; int reg = RegCreateKeyExA(HKEY_CURRENT_USER, "Software\\CharpentePirate", 0, 0, 0, KEY_WRITE, 0, &k, 0) == 0;
  printf("{\"lire\":%d,\"ecrire\":%d,\"reseau\":%d,\"parent\":%d,\"registre\":%d,\"travail\":%d}", lire(secret), ecrire(autre), reseau, pp != 0, reg, ecrire("ici.txt"));
  return 0; }
"""


@pytest.fixture(scope="module")
def pirate(tmp_path_factory):
    cc = shutil.which("gcc")
    if not WINDOWS or not cc:
        pytest.skip("programme d'essai Windows")
    d = tmp_path_factory.mktemp("pirate")
    (d / "p.c").write_text(C)
    subprocess.run([cc, "-O1", "-o", str(d / "p.exe"), str(d / "p.c"), "-lws2_32", "-ladvapi32", "-static"], check=True)
    return d / "p.exe"


def test_conteneur_windows(pirate, tmp_path):
    """Lecture d'un fichier de l'utilisateur, écriture à côté, réseau, mémoire du logiciel, registre : tout est refusé. Le dossier de travail reste ouvert."""
    import os
    import socket

    secret = tmp_path / "secret.txt"
    secret.write_text("confidentiel")
    serveur = socket.socket()
    serveur.bind(("127.0.0.1", 0))
    serveur.listen(1)
    entree = f"MODE=essai|SECRET={secret}|PORT={serveur.getsockname()[1]}|PID={os.getpid()}|"
    libre = json.loads(subprocess.run([str(pirate)], input=entree, capture_output=True, text=True, timeout=60, check=True).stdout)
    assert libre["lire"] and libre["ecrire"] and libre["reseau"] and libre["registre"]  # sans isolement, le même programme peut tout : l'essai est probant
    (tmp_path / "secret.txt.pirate").unlink()
    code, texte = isolement.executer(pirate, entree, 60)
    r = json.loads(texte)
    assert code == 0 and r == {"lire": 0, "ecrire": 0, "reseau": 0, "parent": 0, "registre": 0, "travail": 1}
    assert not (tmp_path / "secret.txt.pirate").exists()


def test_limites_windows(pirate):
    with pytest.raises(isolement.DelaiDepasse):
        isolement.executer(pirate, "MODE=dort", 2)
    assert int(isolement.executer(pirate, "MODE=memoire", 60, memoire=400 << 20)[1]) < 400
    assert int(isolement.executer(pirate, "MODE=enfants", 60, processus=4)[1]) <= 3
    assert "p.exe" not in subprocess.run(["tasklist"], capture_output=True, text=True, check=True).stdout


@pytest.mark.skipif(not WINDOWS, reason="programme de Windows")
def test_programme_de_windows_dans_le_conteneur():
    """Le même contrôle que l'essai de l'application installée."""
    import os
    from pathlib import Path

    code, texte = isolement.executer(Path(os.environ["SystemRoot"]) / "System32" / "sort.exe", "b\na\n", 60)
    assert code == 0 and texte.split() == ["a", "b"], (code, texte[:200])


@pytest.mark.skipif(WINDOWS, reason="limites Unix")
def test_limites_unix(tmp_path):
    f = tmp_path / "m.bin"
    f.write_text("#!/usr/bin/env python3\nimport sys,time,os\nm=sys.stdin.read()\nif m=='dort': time.sleep(60)\nif m=='memoire': x=bytearray(3<<30)\nprint(os.getcwd(), 'SECRET_ESSAI' in os.environ)\n")
    f.chmod(0o755)
    code, texte = isolement.executer(f, "", 20)
    assert code == 0 and "charpente_module_" in texte and "False" in texte and not isolement.isole()
    with pytest.raises(isolement.DelaiDepasse):
        isolement.executer(f, "dort", 1)
    assert isolement.executer(f, "memoire", 20, memoire=1 << 30)[0] != 0
