"""The single quality gate. Run: uv run python scripts/verify.py"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = sys.executable

CHECKS: tuple[tuple[str, list[str]], ...] = (
    ("format", [PY, "-m", "ruff", "format", "--check", "."]),
    ("lint", [PY, "-m", "ruff", "check", "."]),
    ("types", [PY, "-m", "mypy"]),
    ("imports", [PY, "-c", "from importlinter.cli import lint_imports_command as c; c()"]),
    ("tests", [PY, "-m", "pytest"]),
    ("tasks", [PY, "scripts/check_registry.py"]),
    ("schemas", [PY, "scripts/export_schemas.py", "--check"]),
    ("private", [PY, "scripts/check_private.py"]),
)


def main() -> int:
    failed = []
    for name, command in CHECKS:
        print(f"== {name}", flush=True)
        if subprocess.run(command, cwd=ROOT).returncode != 0:
            failed.append(name)
    print(f"FAILED: {', '.join(failed)}" if failed else "ALL CHECKS PASSED")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
