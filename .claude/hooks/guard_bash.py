#!/usr/bin/env python3
"""PreToolUse hook for Bash: blocks destructive or secret-leaking commands.

Complements the deny rules of settings.json (which match command prefixes only):
this one also catches dangerous commands chained with &&, ; or pipes.
"""
import json
import re
import sys

RULES = [
    (r"(^|[\s;&|])(cat|less|more|head|tail|bat|grep|source|\.)\s+[^|;&]*\.env(\s|$|[;&|])",
     "lecture de .env : les secrets ne doivent pas apparaître dans la conversation"),
    (r"\bprintenv\b|(^|[\s;&|])env(\s*$|\s*[|;&])",
     "affichage des variables d'environnement (peut contenir des secrets)"),
    (r"git\s+push\s+.*(--force|-f\b)", "git push forcé"),
    (r"git\s+reset\s+--hard", "git reset --hard (perte de travail)"),
    (r"docker\s+compose\s+down\s+.*-v\b|docker\s+compose\s+down\s+.*--volumes",
     "suppression des volumes Docker (perte de la base)"),
    (r"docker\s+(system|volume)\s+prune", "nettoyage Docker global"),
    (r"rm\s+-[a-zA-Z]*r[a-zA-Z]*f?\s+(/|~|\$HOME|\.\.)(\s|/|$)",
     "rm -rf en dehors du projet"),
    (r"(curl|wget)[^|]*\|\s*(sudo\s+)?(ba|z)?sh\b",
     "exécution d'un script téléchargé (curl | sh) : à lancer par l'utilisateur lui-même"),
    (r"\bsudo\b", "sudo : à lancer par l'utilisateur lui-même"),
]


def main() -> None:
    try:
        data = json.load(sys.stdin)
    except json.JSONDecodeError:
        sys.exit(0)

    command = (data.get("tool_input") or {}).get("command", "")
    for pattern, reason in RULES:
        if re.search(pattern, command):
            print(
                f"[guard_bash] Bloqué : {reason}. Si c'est vraiment nécessaire, "
                "explique pourquoi à l'utilisateur et laisse-le lancer la commande.",
                file=sys.stderr,
            )
            sys.exit(2)
    sys.exit(0)


if __name__ == "__main__":
    main()
