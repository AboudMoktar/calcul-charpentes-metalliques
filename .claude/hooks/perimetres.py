#!/usr/bin/env python3
"""Périmètre des agents. Lit, ne modifie rien.

    python3 .claude/hooks/perimetres.py                       contrôle : motifs sans fichier, fichiers à deux agents, fichiers sans agent
    python3 .claude/hooks/perimetres.py <agent> <base>        fichiers modifiés depuis <base> hors du périmètre de l'agent (à lancer avant d'intégrer son travail)"""

import fnmatch
import json
import subprocess
import sys
from pathlib import Path

ICI = Path(__file__).resolve().parent
TOUS = json.loads((ICI / "perimetres.json").read_text("utf-8"))


def dans(f, motifs):
    return any(fnmatch.fnmatch(f, x) for x in motifs if x[0] != "!") and not any(fnmatch.fnmatch(f, x[1:]) for x in motifs if x[0] == "!")


def git(*a):
    return subprocess.run(["git", *a], capture_output=True, text=True, check=True).stdout.splitlines()


if __name__ == "__main__":
    if len(sys.argv) == 3:
        agent, base = sys.argv[1:]
        modifies = {*git("diff", "--name-only", base), *git("ls-files", "--others", "--exclude-standard")}
        dehors = sorted(f for f in modifies if not dans(f, TOUS[agent]))
        print("\n".join("Hors périmètre : " + f for f in dehors) or f"{len(modifies)} fichiers modifiés, tous dans le périmètre de {agent}.")
        sys.exit(bool(dehors))
    fichiers, faute = git("ls-files"), False
    for a, motifs in TOUS.items():
        for x in motifs:
            if not any(fnmatch.fnmatch(f, x.lstrip("!")) for f in fichiers):
                print(f"Motif sans fichier : {a}, {x}")
                faute = True
    for f in fichiers:
        qui = [a for a, motifs in TOUS.items() if dans(f, motifs)]
        if len(qui) > 1:
            print(f"Deux agents pour {f} : {', '.join(qui)}")
            faute = True
    commun = [f for f in fichiers if f.startswith("src/") and f.endswith(".py") and not any(dans(f, m) for m in TOUS.values())]
    print(f"{len(commun)} fichiers de src/ sans agent : réservés au CTO (modèle central, services, écrans).")
    if "-v" in sys.argv:
        print("  " + "\n  ".join(commun))
    sys.exit(faute)
