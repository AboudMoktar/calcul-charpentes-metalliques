#!/usr/bin/env python3
"""Conditions à remplir avant un essai Windows ou une livraison. Lit, ne corrige rien.

    python3 .claude/hooks/livraison.py [dossier] [--complet]

--complet : ajoute ce que demande une livraison, c'est-à-dire la ligne remplie du journal. Un résultat vide ne dit pas que le logiciel est juste."""

import json
import re
import subprocess
import sys
from pathlib import Path

ATTENDUS = json.loads((Path(__file__).resolve().parent / "politique.json").read_text("utf-8"))["branches_protegees"]


def defauts(ou: Path, complet: bool = False) -> list[str]:
    g = lambda *a: subprocess.run(["git", "-C", str(ou), *a], capture_output=True, text=True, timeout=30).stdout.strip()  # noqa: E731
    racine, r = Path(g("rev-parse", "--show-toplevel") or "."), []
    if not (racine / "src/charpente/__init__.py").is_file():
        return ["ce dossier n'est pas celui du projet"]
    b = g("symbolic-ref", "--short", "-q", "HEAD")
    if not b:
        r.append("aucune branche active")
    if b in ATTENDUS:
        r.append(f"la branche « {b} » est protégée")
    if g("status", "--porcelain"):
        r.append("des modifications ne sont pas enregistrées : l'essai porterait sur un autre code que celui-ci")
    distant = {y.removeprefix("refs/heads/"): x for x, _, y in (z.partition("\t") for z in g("ls-remote", "--heads", "origin").splitlines())}  # demandé à GitHub : la copie locale peut ne suivre que main
    if not distant:
        r.append("GitHub ne répond pas : impossible de savoir ce qui y est")
    elif b and distant.get(b) != g("rev-parse", "HEAD"):
        r.append("le dernier commit n'est pas sur GitHub : poussez la branche d'abord")
    v = re.search(r'__version__ = "([^"]+)"', (racine / "src/charpente/__init__.py").read_text("utf-8")).group(1)
    for nom in ("README.md", "docs/ETAT.md", "docs/JOURNAL.md"):
        if v not in (racine / nom).read_text("utf-8"):
            r.append(f"{nom} ne cite pas la version {v}")
    interdits = [x for x in g("ls-files").splitlines() if re.search(r"\.(xls\w?|xlt\w|ods|ccproj|ccmoteurs|db|sqlite3?)$", x, re.I)]
    if interdits:
        r.append("fichiers confidentiels suivis par Git : " + ", ".join(interdits[:5]))
    if complet:
        r += [f"la branche protégée « {x} » n'est plus au commit attendu {y[:10]} (.claude/hooks/politique.json)" for x, y in ATTENDUS.items() if distant and distant.get(x) != y]
        ligne = next((x for x in (racine / "docs/JOURNAL.md").read_text("utf-8").splitlines() if x.startswith(f"| {v}")), "")
        if not ligne:
            r.append(f"docs/JOURNAL.md n'a pas de ligne d'essais pour la {v}")
        elif "@" in ligne or not re.search(r"`[0-9a-f]{40}`", ligne) or not re.search(r"`[0-9a-f]{64}`", ligne):
            r.append(f"la ligne {v} de docs/JOURNAL.md est incomplète : commit essayé, résultats, SHA-256")
    return r


if __name__ == "__main__":
    a = [x for x in sys.argv[1:] if not x.startswith("--")]
    d = defauts(Path(a[0] if a else "."), "--complet" in sys.argv)
    print("\n".join("À corriger : " + x for x in d) or "Conditions remplies. Ce n'est pas une validation du logiciel.")
    sys.exit(bool(d))
