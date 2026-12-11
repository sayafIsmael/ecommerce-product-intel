"""Local OCR adapter (RapidOCR, ONNX). Imported lazily so the package works without it."""

import importlib.util
import io
import logging
from collections.abc import Sequence
from typing import Any, Protocol

from pipeline.contracts.ports import OcrLine


class OcrError(RuntimeError):
    pass


class OcrBackend(Protocol):
    name: str

    def available(self) -> bool: ...

    def read(self, image: bytes, suffix: str = ".jpg") -> Sequence[OcrLine]: ...


class RapidOcr:
    """PP-OCR multilingual models bundled with the `rapidocr` wheel; no network, no GPU."""

    name = "rapidocr"

    def __init__(self) -> None:
        self._engine: Any = None

    def available(self) -> bool:
        return importlib.util.find_spec("rapidocr") is not None

    def _load(self) -> Any:
        if self._engine is None:
            if not self.available():
                raise OcrError("rapidocr is not installed; run `uv sync`")
            from rapidocr import RapidOCR

            logging.getLogger("RapidOCR").setLevel(logging.WARNING)
            self._engine = RapidOCR()
        return self._engine

    def read(self, image: bytes, suffix: str = ".jpg") -> Sequence[OcrLine]:
        import numpy as np
        from PIL import Image, ImageOps

        with Image.open(io.BytesIO(image)) as handle:
            array = np.asarray(ImageOps.exif_transpose(handle).convert("RGB"))
        result = self._load()(array)
        if result.txts is None or result.boxes is None:
            return []
        lines: list[OcrLine] = []
        for text, box, score in zip(result.txts, result.boxes, result.scores, strict=True):
            if not str(text).strip():
                continue
            xs, ys = [p[0] for p in box], [p[1] for p in box]
            left, top = max(0, int(min(xs))), max(0, int(min(ys)))
            width, height = max(1, int(max(xs)) - left), max(1, int(max(ys)) - top)
            lines.append(
                OcrLine(
                    text=str(text).strip(),
                    box=(left, top, width, height),
                    confidence=min(1.0, max(0.0, float(score))),
                )
            )
        return sorted(lines, key=lambda line: (line.box[1], line.box[0]))
