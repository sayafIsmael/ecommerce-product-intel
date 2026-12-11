from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from pipeline.contracts.config import ProviderConfig, WorkflowProfile
from pipeline.contracts.jobs import JobSpec
from pipeline.contracts.packets import PacketRequest, PacketResponse, check_response
from pipeline.contracts.templates import MappingSpec, TemplateSpec, check_mapping
from pipeline.core.identity import job_identity

ROOT = Path(__file__).resolve().parents[2]
SHA = "a" * 64


def load(name: str) -> dict:
    return yaml.safe_load((ROOT / "config" / name).read_text(encoding="utf-8"))


def test_identity_ignores_input_order_and_tracks_version_and_config() -> None:
    base = JobSpec(stage="s", stage_version="1", input_hashes=("a", "b"))
    assert job_identity(base) == job_identity(base.model_copy(update={"input_hashes": ("b", "a")}))
    for change in ({"stage_version": "2"}, {"config_fingerprint": "x"}):
        assert job_identity(base) != job_identity(base.model_copy(update=change))


def test_examples_validate_and_unresolved_column_blocks_registration() -> None:
    WorkflowProfile.model_validate(load("profile.example.yaml"))
    ProviderConfig.model_validate(load("providers.example.yaml"))
    template = TemplateSpec.model_validate(load("mappings/example.template.yaml"))
    mapping = MappingSpec.model_validate(load("mappings/example.mapping.yaml"))
    assert check_mapping(template, mapping) == ["column needs mapping: Code"]


def test_reordered_columns_are_rejected() -> None:
    template = TemplateSpec.model_validate(load("mappings/example.template.yaml"))
    data = load("mappings/example.mapping.yaml")
    data["columns"][0]["column"], data["columns"][1]["column"] = "Size", "Product Name"
    errors = check_mapping(template, MappingSpec.model_validate(data))
    assert "mapping columns must match template names and order exactly" in errors


def test_paid_api_needs_explicit_approval() -> None:
    with pytest.raises(ValidationError):
        ProviderConfig(mode="api")


def response(**result: object) -> dict:
    return {
        "packet_id": "p1",
        "producer": {"agent": "test", "model": "mock"},
        "results": [{"job_id": 1, **result}],
    }


def test_packet_round_trip_and_cross_checks() -> None:
    request = PacketRequest(
        packet_id="p1",
        stage="s",
        job_ids=(1,),
        instructions="read",
        assets=({"asset_sha256": SHA, "path": "a.jpg"},),
    )
    good = PacketResponse.model_validate(response(status="ok", evidence=[{"asset_sha256": SHA}]))
    assert check_response(request, good) == []
    assert PacketResponse.model_validate_json(good.model_dump_json()) == good
    foreign = response(status="ok", evidence=[{"asset_sha256": "b" * 64}])
    assert check_response(request, PacketResponse.model_validate(foreign))


@pytest.mark.parametrize("result", [{"status": "ok"}, {"status": "unreadable"}, {"extra": 1}])
def test_packet_rejects_unsupported_claims(result: dict) -> None:
    with pytest.raises(ValidationError):
        PacketResponse.model_validate(response(**result))
