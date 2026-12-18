#!/usr/bin/env python3
"""SessionStart hook: injects a short project status into Claude's context.

Whatever this script prints on stdout is added to the session context.
"""
import os
import re
import subprocess
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[2]


def git(*args: str) -> str:
    try:
        out = subprocess.run(["git", *args], cwd=PROJECT, capture_output=True, text=True, timeout=5)
        return out.stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def section(markdown: str, title: str) -> str:
    match = re.search(rf"^## {re.escape(title)}\n(.*?)(?=^## |\Z)", markdown, re.S | re.M)
    return match.group(1).strip() if match else ""


lines = ["# État du projet interim-agents (hook SessionStart)"]

branch = git("branch", "--show-current")
changes = git("status", "--porcelain")
if branch:
    count = len(changes.splitlines()) if changes else 0
    lines.append(f"Branche : {branch} · fichiers modifiés non commités : {count}")
last = git("log", "-3", "--format=- %h %s")
if last:
    lines.append("Derniers commits :\n" + last)

progress = PROJECT / "docs" / "PROGRESS.md"
if progress.exists():
    text = progress.read_text(encoding="utf-8")
    for title in ("En cours", "Prochaines étapes"):
        body = section(text, title)
        if body:
            lines.append(f"## {title} (docs/PROGRESS.md)\n{body}")

lines.append("Rappel : mettre à jour docs/PROGRESS.md en fin de tâche.")
print("\n\n".join(lines))
