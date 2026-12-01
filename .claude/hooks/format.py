#!/usr/bin/env python3
"""PostToolUse hook: formats and lints the file that was just written.

- Python: ruff format + ruff check --fix (via ruff, uv run ruff or uvx ruff).
- TS/JS/CSS/JSON/MD under frontend/: prettier from frontend/node_modules.
Remaining lint errors are sent back to Claude (exit 2) so it fixes them.
Missing tools are skipped silently: the hook never breaks the session.
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[2]


def ruff_cmd(cwd: Path) -> list[str] | None:
    if shutil.which("ruff"):
        return ["ruff"]
    if shutil.which("uv") and (cwd / "pyproject.toml").exists():
        return ["uv", "run", "--quiet", "ruff"]
    if shutil.which("uvx"):
        return ["uvx", "--quiet", "ruff"]
    return None


def run(cmd: list[str], cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=50)


def python_module_root(path: Path) -> Path:
    for parent in path.parents:
        if (parent / "pyproject.toml").exists():
            return parent
        if parent == PROJECT:
            break
    return PROJECT


def main() -> None:
    try:
        data = json.load(sys.stdin)
    except json.JSONDecodeError:
        sys.exit(0)

    raw = (data.get("tool_input") or {}).get("file_path")
    if not raw:
        sys.exit(0)
    path = Path(raw).resolve()
    if not path.exists() or PROJECT not in path.parents:
        sys.exit(0)

    try:
        if path.suffix == ".py":
            root = python_module_root(path)
            ruff = ruff_cmd(root)
            if not ruff:
                sys.exit(0)
            run([*ruff, "format", str(path)], root)
            check = run([*ruff, "check", "--fix", str(path)], root)
            if check.returncode not in (0, None) and check.stdout.strip():
                print(f"[format] ruff signale des problèmes à corriger :\n{check.stdout[-3000:]}",
                      file=sys.stderr)
                sys.exit(2)

        elif path.suffix in {".ts", ".tsx", ".js", ".jsx", ".css", ".json", ".md"}:
            frontend = PROJECT / "frontend"
            prettier = frontend / "node_modules" / ".bin" / "prettier"
            if frontend in path.parents and prettier.exists():
                run([str(prettier), "--write", str(path)], frontend)
    except (subprocess.TimeoutExpired, OSError):
        pass

    sys.exit(0)


if __name__ == "__main__":
    main()
