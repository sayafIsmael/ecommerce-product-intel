from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from pipeline.contracts.config import ProviderConfig, WorkflowProfile
from pipeline.contracts.jobs import JobSpec
from pipeline.contracts.packets import (
    PacketAsset,
    PacketRequest,
    PacketResponse,
    check_response,
)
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
        jobs=({"job_id": 1, "asset_sha256s": [SHA]},),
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


def test_identity_separates_jobs_over_the_same_asset() -> None:
    first = JobSpec(stage="s", stage_version="1", input_hashes=("h",), payload={"region": 1})
    assert job_identity(first) != job_identity(first.model_copy(update={"payload": {"region": 2}}))


@pytest.mark.parametrize("path", ["../x", "a/../../x", "/etc/x", "C:\\x", "\\\\host\\x", ""])
def test_packet_asset_path_stays_inside_the_packet(path: str) -> None:
    with pytest.raises(ValidationError):
        PacketAsset(asset_sha256=SHA, path=path)


def test_evidence_must_cite_that_jobs_own_asset() -> None:
    other = "b" * 64
    request = PacketRequest(
        packet_id="p1",
        stage="s",
        instructions="read",
        jobs=(
            {"job_id": 1, "asset_sha256s": [SHA]},
            {"job_id": 2, "asset_sha256s": [other]},
        ),
        assets=({"asset_sha256": SHA, "path": "a.jpg"}, {"asset_sha256": other, "path": "b.jpg"}),
    )
    crossed = response(status="ok", evidence=[{"asset_sha256": other}])
    crossed["results"].append({"job_id": 2, "status": "unreadable", "reason": "blur"})
    assert check_response(request, PacketResponse.model_validate(crossed)) == [
        "job 1: evidence cites an asset not given to this job"
    ]
    with pytest.raises(ValidationError):
        response_box = response(status="ok", evidence=[{"asset_sha256": SHA, "box": [0, 0, 0, 5]}])
        PacketResponse.model_validate(response_box)


def test_template_rejects_unknown_encoding_and_blankable_required_column() -> None:
    data = load("mappings/example.template.yaml")
    with pytest.raises(ValidationError):
        TemplateSpec.model_validate(data | {"encoding": "not-a-codec"})
    mapping = load("mappings/example.mapping.yaml")
    mapping["columns"][0]["missing"] = "blank"
    errors = check_mapping(TemplateSpec.model_validate(data), MappingSpec.model_validate(mapping))
    assert "required column may be left blank: Product Name" in errors
