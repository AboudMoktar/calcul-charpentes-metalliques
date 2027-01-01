#!/usr/bin/env python3
"""Journal local des opérations importantes : .claude/journal/operations.jsonl, hors du dépôt. Les jetons y sont masqués.

Appelé après chaque commande (PostToolUse), il ne garde que les opérations Git et GitHub qui écrivent. garde.py y note aussi ses refus et ses demandes."""

import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

ECRIT = re.compile(r"\bgit\b[^;&|\n]*\b(commit|push|merge|rebase|reset|cherry-pick|revert|tag|branch|worktree|stash|pull|rm|clean)\b|\bgh\s+(workflow|release|pr|run\s+cancel|api)\b")
SECRET = re.compile(r"gh[pousr]_\w+|github_pat_\w+|sk-[\w-]{12,}|(?<=://)[^/\s:@]+:[^/\s@]+(?=@)|(?i:(token|password|secret|api_?key)\s*[=:]\s*)\S+")


def noter(appel: dict, decision: str, raison: str = "") -> None:
    try:
        d = Path(os.environ.get("CLAUDE_PROJECT_DIR") or appel.get("cwd") or ".") / ".claude/journal"
        d.mkdir(parents=True, exist_ok=True)
        e = appel.get("tool_input", {})
        quoi = SECRET.sub("•••", str(e.get("command") or e.get("file_path") or ""))[:400]
        ligne = {"date": datetime.now().astimezone().isoformat(timespec="seconds"), "session": str(appel.get("session_id", ""))[:8], "agent": appel.get("agent_type") or "principal", "outil": appel.get("tool_name"), "decision": decision, "quoi": quoi}
        with (d / "operations.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(ligne | ({"raison": raison[:300]} if raison else {}), ensure_ascii=False) + "\n")
    except OSError:
        pass  # un journal impossible à écrire ne bloque pas le travail


if __name__ == "__main__":
    a = json.load(sys.stdin)
    if ECRIT.search(str(a.get("tool_input", {}).get("command", ""))):
        noter(a, "exécutée" if a.get("hook_event_name") != "PostToolUseFailure" else "échouée")
