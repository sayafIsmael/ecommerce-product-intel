import importlib.util
from pathlib import Path

from PIL import Image, ImageDraw

SPEC = importlib.util.spec_from_file_location(
    "check_images", Path(__file__).parent.parent / "scripts" / "check_images.py"
)
assert SPEC and SPEC.loader
check_images = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(check_images)


def test_clean_shot_passes_and_shelf_crop_fails(tmp_path: Path) -> None:
    clean = Image.new("RGB", (600, 600), "white")
    ImageDraw.Draw(clean).rectangle((200, 100, 400, 500), fill="navy")
    clean.save(tmp_path / "clean.png")
    Image.new("RGB", (600, 600), (90, 80, 70)).save(tmp_path / "shelf.png")

    assert check_images.problem("clean.png", tmp_path) is None
    assert "not white" in check_images.problem("shelf.png", tmp_path)
