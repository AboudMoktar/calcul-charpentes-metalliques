#!/usr/bin/env python3
"""Contrôle un fichier juste après sa modification. Signale, ne corrige jamais.

Python : syntaxe, puis noms inconnus et imports inutiles (ruff, règles F et E9). JSON : lecture. Essais : ni essai, ni vérification en moins que dans le dernier commit. Agents et skills : en-tête."""

import ast
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path


def compter(texte: str) -> tuple[int, int]:
    a = ast.parse(texte)
    return sum(isinstance(n, ast.FunctionDef) and n.name.startswith("test_") for n in ast.walk(a)), sum(isinstance(n, ast.Assert) or isinstance(n, ast.Attribute) and n.attr == "raises" for n in ast.walk(a))


def entete(texte: str) -> dict[str, str]:
    x = re.match(r"---\n(.*?)\n---\n", texte, re.S)
    return dict(re.findall(r"^([\w-]+):[ \t]*(.*)$", x.group(1), re.M)) if x else {}


def defauts(p: Path) -> list[str]:
    if not p.is_file():
        return []
    if p.suffix == ".py":
        texte = p.read_text("utf-8")
        try:
            ast.parse(texte)
        except SyntaxError as e:
            return [f"{p.name}, ligne {e.lineno} : erreur de syntaxe, {e.msg}"]
        r = []
        if shutil.which("ruff"):
            x = subprocess.run(["ruff", "check", "--select", "F,E9", "--output-format", "concise", "--quiet", str(p)], capture_output=True, text=True, timeout=60)
            r += [y.replace(str(p.parent) + "/", "") for y in x.stdout.splitlines() if re.search(r":\d+:\d+:", y)][:8]
        if p.name.startswith("test_"):
            x = subprocess.run(["git", "-C", str(p.parent), "show", f"HEAD:./{p.name}"], capture_output=True, text=True, timeout=20)
            if x.returncode == 0:
                avant, apres = compter(x.stdout), compter(texte)
                if apres[0] < avant[0] or apres[1] < avant[1]:
                    r.append(f"{p.name} : {avant[0]} essais et {avant[1]} vérifications dans le dernier commit, {apres[0]} et {apres[1]} maintenant. Un essai n'est ni retiré ni affaibli : rétablissez-le, ou dites pourquoi au propriétaire.")
        return r
    if p.suffix == ".json":
        try:
            json.loads(p.read_text("utf-8"))
        except ValueError as e:
            return [f"{p.name} : JSON invalide, {e}"]
    if p.suffix == ".md" and ".claude" in p.parts and ("agents" in p.parts or p.name == "SKILL.md"):
        h = entete(p.read_text("utf-8"))
        return [f"{p.name} : champ « {k} » absent de l'en-tête" for k in ("name", "description") if not h.get(k)]
    return []


if __name__ == "__main__":
    e = json.load(sys.stdin).get("tool_input", {})
    r = defauts(Path(e.get("file_path") or ""))
    if r:
        print("Contrôle après modification :\n- " + "\n- ".join(r), file=sys.stderr)
        sys.exit(2)
