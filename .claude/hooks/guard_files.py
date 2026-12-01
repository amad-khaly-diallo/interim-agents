#!/usr/bin/env python3
"""PreToolUse hook: blocks file writes that would leak secrets or touch protected files.

Exit code 2 blocks the tool call and sends stderr back to Claude as feedback.
"""
import json
import re
import sys
from pathlib import PurePath

PROTECTED_NAMES = {"package-lock.json", "uv.lock", "pnpm-lock.yaml", "yarn.lock"}

SECRET_PATTERNS = {
    "clé Anthropic": r"sk-ant-[A-Za-z0-9_\-]{20,}",
    "clé OpenAI": r"sk-(?:proj-)?[A-Za-z0-9_\-]{32,}",
    "clé AWS": r"AKIA[0-9A-Z]{16}",
    "token GitHub": r"gh[pousr]_[A-Za-z0-9]{36,}",
    "token Telegram": r"\b\d{8,10}:[A-Za-z0-9_\-]{35}\b",
    "clé Google": r"AIza[0-9A-Za-z_\-]{35}",
    "clé privée": r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
}


def block(msg: str) -> None:
    print(f"[guard_files] Bloqué : {msg}", file=sys.stderr)
    sys.exit(2)


def main() -> None:
    try:
        data = json.load(sys.stdin)
    except json.JSONDecodeError:
        sys.exit(0)

    tool_input = data.get("tool_input") or {}
    path = tool_input.get("file_path") or tool_input.get("notebook_path") or ""
    name = PurePath(path).name

    if name == ".env" or (name.startswith(".env.") and name != ".env.example"):
        block(
            f"{name} contient les secrets locaux et ne doit pas être modifié par l'IA. "
            "Ajoute la variable dans .env.example et demande à l'utilisateur de la remplir dans .env."
        )

    if name in PROTECTED_NAMES:
        block(f"{name} est généré automatiquement. Utilise `uv add` / `npm install` au lieu de l'éditer.")

    content = " ".join(
        str(tool_input.get(k, ""))
        for k in ("content", "new_string", "new_source")
    )
    for edit in tool_input.get("edits") or []:
        content += " " + str(edit.get("new_string", ""))

    for label, pattern in SECRET_PATTERNS.items():
        if re.search(pattern, content):
            block(
                f"le contenu ressemble à un(e) {label}. Les secrets vont dans .env, "
                "et le code les lit via la configuration (os.environ / pydantic-settings)."
            )

    sys.exit(0)


if __name__ == "__main__":
    main()
