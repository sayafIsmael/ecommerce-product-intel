"""Set up a fresh clone: install locked dependencies and initialise the workspace."""

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    uv = shutil.which("uv")
    if uv is None:
        print("uv is required: https://docs.astral.sh/uv/", file=sys.stderr)
        return 1
    for command in ([uv, "sync", "--locked"], [uv, "run", "pipeline", "init"]):
        if subprocess.run(command, cwd=ROOT).returncode != 0:
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
