"""Fail if Git tracks (or would add) private data."""

import subprocess
import sys

PRIVATE_SUFFIXES = tuple(
    "." + s
    for s in "jpg jpeg jfif png webp gif bmp tif tiff heic avif csv tsv xls xlsx "
    "db db-wal db-shm sqlite log zip tar gz 7z".split()
)


def offending(paths: list[str]) -> list[str]:
    bad = []
    for path in paths:
        name = path.rsplit("/", 1)[-1]
        if path.startswith("tests/fixtures/"):
            continue
        if (
            path.startswith("workspace/")
            or path.lower().endswith(PRIVATE_SUFFIXES)
            or (name.startswith(".env") and name != ".env.example")
        ):
            bad.append(path)
    return bad


def main() -> int:
    listed = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    ).stdout
    bad = offending([p for p in listed.split("\0") if p])
    for path in bad:
        print(f"private file visible to Git: {path}", file=sys.stderr)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
