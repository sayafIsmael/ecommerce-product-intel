"""Optional local barcode reading through zxing-cpp. Absence is not an error."""

import importlib.util
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol


class BarcodeError(RuntimeError):
    pass


class BarcodeBackend(Protocol):
    name: str

    def available(self) -> bool: ...

    def read(self, path: Path) -> list[dict[str, Any]]: ...


@dataclass(frozen=True)
class ZxingBarcodes:
    name: str = "zxing-cpp"

    def available(self) -> bool:
        return importlib.util.find_spec("zxingcpp") is not None

    def read(self, path: Path) -> list[dict[str, Any]]:
        if not self.available():
            return []
        zxingcpp = importlib.import_module("zxingcpp")
        from PIL import Image

        with Image.open(path) as image:
            results = zxingcpp.read_barcodes(image)
        values: list[dict[str, Any]] = []
        for result in results:
            position = getattr(result, "position", None)
            box = None
            if position is not None:
                box = [
                    int(position.top_left.x),
                    int(position.top_left.y),
                    int(position.bottom_right.x - position.top_left.x),
                    int(position.bottom_right.y - position.top_left.y),
                ]
            values.append(
                {
                    "text": str(result.text),
                    "format": str(getattr(result, "format", "")),
                    "box": box,
                }
            )
        return values
