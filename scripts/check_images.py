"""Flag product pictures without a plain white background (docs/CATALOG_RULES.md).

Usage: uv run python scripts/check_images.py <csv with image_urls / variant_image>
Local file names are read relative to the CSV. Exits 1 when any picture fails.
"""

import csv
import io
import sys
import urllib.request
from pathlib import Path

from PIL import Image, ImageChops

MIN_SIDE = 450
MIN_WHITE = 0.9


def white_border(picture: Image.Image) -> float:
    """Share of pixels in the outer 3% of the picture that are close to white."""
    rgba = picture.convert("RGBA")
    flat = Image.alpha_composite(Image.new("RGBA", rgba.size, "white"), rgba).convert("RGB")
    red, green, blue = flat.split()
    light = ImageChops.darker(ImageChops.darker(red, green), blue).point(
        lambda value: 255 if value > 232 else 0
    )
    width, height = light.size
    edge = max(2, int(min(width, height) * 0.03))
    boxes = (
        (0, 0, width, edge),
        (0, height - edge, width, height),
        (0, 0, edge, height),
        (width - edge, 0, width, height),
    )
    white = total = 0
    for box in boxes:
        counts = light.crop(box).histogram()
        white += counts[255]
        total += sum(counts)
    return white / total


def problem(source: str, folder: Path) -> str | None:
    """Why this picture is not acceptable, or None."""
    try:
        if source.startswith("https://"):
            request = urllib.request.Request(source, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(request, timeout=60) as response:
                data = response.read()
        else:
            data = (folder / source).read_bytes()
        with Image.open(io.BytesIO(data)) as picture:
            if max(picture.size) < MIN_SIDE:
                return f"too small {picture.size}"
            share = white_border(picture)
    except (OSError, ValueError) as error:
        return f"unreadable: {error}"
    return None if share >= MIN_WHITE else f"background not white ({share:.0%})"


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__)
        return 2
    path = Path(argv[0])
    with path.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    pictures: dict[str, str] = {}
    for row in rows:
        cells = f"{row.get('image_urls') or ''}|{row.get('image_files') or ''}"
        for source in f"{cells}|{row.get('variant_image') or ''}".split("|"):
            if source.strip():
                pictures.setdefault(source.strip(), row.get("sku") or row.get("handle") or "?")
    failed = 0
    for source, label in pictures.items():
        reason = problem(source, path.parent)
        if reason:
            failed += 1
            print(f"{label}\t{reason}\t{source}")
    print(f"{len(pictures)} pictures checked, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
