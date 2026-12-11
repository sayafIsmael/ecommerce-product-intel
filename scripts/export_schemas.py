"""Write JSON Schemas of the external contracts to config/schemas. `--check` detects drift."""

import json
import sys
from pathlib import Path

from pydantic import BaseModel

from pipeline.contracts.config import ProviderConfig, WorkflowProfile
from pipeline.contracts.discovery import DiscoveryOutput
from pipeline.contracts.packets import PacketRequest, PacketResponse
from pipeline.contracts.review import ReviewItem
from pipeline.contracts.templates import MappingSpec, TemplateSpec

OUT = Path(__file__).resolve().parent.parent / "config" / "schemas"
MODELS: tuple[type[BaseModel], ...] = (
    PacketRequest,
    PacketResponse,
    DiscoveryOutput,
    ReviewItem,
    TemplateSpec,
    MappingSpec,
    ProviderConfig,
    WorkflowProfile,
)


def render(model: type[BaseModel]) -> str:
    return json.dumps(model.model_json_schema(), indent=2, sort_keys=True) + "\n"


def main(argv: list[str]) -> int:
    stale = []
    for model in MODELS:
        path = OUT / f"{model.__name__}.schema.json"
        text = render(model)
        if "--check" in argv:
            if not path.exists() or path.read_text(encoding="utf-8") != text:
                stale.append(path.name)
        else:
            OUT.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8", newline="\n")
    if stale:
        print(f"stale schemas, run scripts/export_schemas.py: {stale}", file=sys.stderr)
    return 1 if stale else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
