import json
from pathlib import Path
from typing import Any

import pytest
from conftest import Dataset

from pipeline.contracts.jobs import JobState
from pipeline.core import packets
from pipeline.core.packets import build_packets, submit


def build(ds: Dataset, *prefixes: str, limit: int = 8, lease: float = 3600) -> list[Path]:
    built = build_packets(
        ds.engine,
        ds.workspace,
        "d1",
        ds.dataset_id,
        "discover",
        ds.workspace / "artifacts" / "packets",
        limit=limit,
        lease_seconds=lease,
        asset_prefixes=prefixes,
    )
    return [b.path for b in built]


def respond(
    packet: Path, output: dict[str, Any] | None, *, status: str = "ok", **extra: Any
) -> Path:
    request = json.loads((packet / "request.json").read_text("utf-8"))
    job = request["jobs"][0]
    sha = job["asset_sha256s"][0]
    result: dict[str, Any] = {"job_id": job["job_id"], "status": status}
    if status == "ok":
        result["output"] = output
        result["evidence"] = [{"asset_sha256": sha, "box": [0, 0, 10, 10]}]
    else:
        result["reason"] = extra.get("reason", "cannot read")
    body = {
        "packet_id": request["packet_id"],
        "producer": {"agent": "test-agent", "model": "mock-1"},
        "results": [result],
    }
    path = packet / "response.json"
    path.write_text(json.dumps(body), encoding="utf-8")
    return path


def region(x: int = 0, role: str = "primary") -> dict[str, Any]:
    return {"x": x, "y": 0, "width": 20, "height": 20, "role": role}


def variant(
    size: str = "200ml", *, prices: list[dict[str, Any]] | None = None, **kw: Any
) -> dict[str, Any]:
    return {
        "size": size,
        "region_index": kw.pop("region_index", 0),
        "confidence": 0.9,
        "prices": prices or [],
        **kw,
    }


def price(amount: int = 243000, basis: str = "explicit", raw: str = "2430/-") -> dict[str, Any]:
    return {"raw_text": raw, "amount_minor": amount, "basis": basis}


def output(
    *products: dict[str, Any], regions: list[dict[str, Any]] | None = None
) -> dict[str, Any]:
    return {"regions": regions or [region(0), region(30)], "products": list(products)}


def prod(name: str, *variants: dict[str, Any], brand: str = "Acme") -> dict[str, Any]:
    return {"brand": brand, "name": name, "variants": list(variants) or [variant()]}


def rows(ds: Dataset, table: str) -> int:
    return int(ds.conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])


def state_counts(ds: Dataset) -> dict[str, int]:
    found = ds.conn.execute("SELECT state, COUNT(*) FROM jobs WHERE stage='discover' GROUP BY 1")
    return {r[0]: r[1] for r in found}


def test_packet_is_one_asset_with_safe_paths_and_parks_its_job(dataset: Dataset) -> None:
    (packet,) = build(dataset, dataset.sha("c.jpeg")[:12])
    request = json.loads((packet / "request.json").read_text("utf-8"))
    assert request["assets"][0]["path"].startswith("assets/")
    assert (packet / request["assets"][0]["path"]).is_file()
    assert state_counts(dataset) == {"awaiting_external": 1, "pending": 3}
    assert rows(dataset, "packets") == 1
    assert build(dataset, dataset.sha("c.jpeg")[:12]) == []  # already parked


def test_several_products_on_one_image_keep_every_region(dataset: Dataset) -> None:
    (packet,) = build(dataset, dataset.sha("c.jpeg")[:12])
    body = output(
        prod("Shampoo Red", variant()),
        prod("Shampoo Gold", variant("400ml", region_index=1)),
        prod("Shampoo White", variant("200ml", region_index=1)),
    )
    report = submit(dataset.engine, dataset.dataset_id, respond(packet, body))
    assert report.committed == 1
    assert (rows(dataset, "products"), rows(dataset, "variants")) == (3, 3)
    assert rows(dataset, "regions") == 2 and rows(dataset, "observations") == 3
    attempt = dataset.conn.execute("SELECT producer_agent, producer_model FROM attempts").fetchone()
    assert tuple(attempt) == ("test-agent", "mock-1")


def test_one_variant_seen_in_two_images_is_one_variant_with_two_observations(
    dataset: Dataset,
) -> None:
    first, second = build(dataset, dataset.sha("a.jpg")[:12], dataset.sha("c.jpeg")[:12])
    for packet in (first, second):
        submit(
            dataset.engine,
            dataset.dataset_id,
            respond(packet, output(prod("Face Cream", variant("50ml")))),
        )
    assert (rows(dataset, "products"), rows(dataset, "variants")) == (1, 1)
    assert rows(dataset, "observations") == 2
    assert dataset.conn.execute("SELECT COUNT(DISTINCT asset_id) FROM regions").fetchone()[0] == 2


def test_same_product_different_size_is_a_different_variant(dataset: Dataset) -> None:
    (packet,) = build(dataset, dataset.sha("a.jpg")[:12])
    body = output(prod("Face Cream", variant("50ml"), variant("100ml", region_index=1)))
    submit(dataset.engine, dataset.dataset_id, respond(packet, body))
    assert (rows(dataset, "products"), rows(dataset, "variants")) == (1, 2)


def test_conflicting_prices_are_all_kept_and_flagged(dataset: Dataset) -> None:
    first, second = build(dataset, dataset.sha("a.jpg")[:12], dataset.sha("c.jpeg")[:12])
    submit(
        dataset.engine,
        dataset.dataset_id,
        respond(first, output(prod("Soap", variant("100g", prices=[price(15000, raw="150/-")])))),
    )
    submit(
        dataset.engine,
        dataset.dataset_id,
        respond(second, output(prod("Soap", variant("100g", prices=[price(18000, raw="180/-")])))),
    )
    statuses = [r[0] for r in dataset.conn.execute("SELECT status FROM price_observations")]
    assert statuses == ["conflict", "conflict"]
    kinds = [r[0] for r in dataset.conn.execute("SELECT kind FROM review_items WHERE blocking = 1")]
    assert "price_conflict" in kinds


def test_price_without_currency_is_stored_with_its_basis_and_flagged(dataset: Dataset) -> None:
    (packet,) = build(dataset, dataset.sha("a.jpg")[:12])
    body = output(prod("Soap", variant("100g", prices=[price(basis="profile_assumed")])))
    submit(dataset.engine, dataset.dataset_id, respond(packet, body))
    row = dataset.conn.execute(
        "SELECT raw_text, amount_minor, currency, basis, status FROM price_observations"
    ).fetchone()
    assert tuple(row) == ("2430/-", 243000, "BDT", "profile_assumed", "review")
    flag = dataset.conn.execute(
        "SELECT blocking FROM review_items WHERE kind = 'price_currency_assumed'"
    ).fetchone()
    assert flag[0] == 0


def test_unreadable_region_is_never_silently_skipped(dataset: Dataset) -> None:
    (packet,) = build(dataset, dataset.sha("a.jpg")[:12])
    body = output(prod("Soap"), regions=[region(0), region(30, "unreadable")])
    submit(dataset.engine, dataset.dataset_id, respond(packet, body))
    item = dataset.conn.execute(
        "SELECT blocking FROM review_items WHERE kind = 'unreadable_region'"
    ).fetchone()
    assert item[0] == 1


def test_an_unresolved_result_goes_to_review(dataset: Dataset) -> None:
    (packet,) = build(dataset, dataset.sha("a.jpg")[:12])
    submit(
        dataset.engine,
        dataset.dataset_id,
        respond(packet, None, status="unreadable", reason="too blurry"),
    )
    item = dataset.conn.execute(
        "SELECT blocking, reason FROM review_items WHERE kind = 'unresolved_discovery'"
    ).fetchone()
    assert tuple(item) == (1, "too blurry")


@pytest.mark.parametrize(
    "mutate",
    [
        lambda body: body["results"][0]["evidence"][0].update(asset_sha256="f" * 64),
        lambda body: body["results"][0].update(job_id=999),
        lambda body: body["results"][0].update(output={"products": [{"name": "X"}]}),
        lambda body: body["results"][0].update(output={"regions": [], "products": []}),
        lambda body: body.update(packet_id="other"),
    ],
)
def test_invalid_response_changes_nothing(dataset: Dataset, mutate: Any) -> None:
    (packet,) = build(dataset, dataset.sha("a.jpg")[:12])
    path = respond(packet, output(prod("Soap")))
    body = json.loads(path.read_text("utf-8"))
    mutate(body)
    path.write_text(json.dumps(body), encoding="utf-8")
    with pytest.raises(ValueError):
        submit(dataset.engine, dataset.dataset_id, path)
    assert state_counts(dataset) == {"awaiting_external": 1, "pending": 3}
    assert rows(dataset, "products") == 0 and rows(dataset, "regions") == 0


def test_a_response_cannot_be_submitted_twice(dataset: Dataset) -> None:
    (packet,) = build(dataset, dataset.sha("a.jpg")[:12])
    path = respond(packet, output(prod("Soap")))
    submit(dataset.engine, dataset.dataset_id, path)
    with pytest.raises(ValueError):
        submit(dataset.engine, dataset.dataset_id, path)
    assert rows(dataset, "observations") == 1


def test_failed_commit_leaves_the_job_waiting(
    dataset: Dataset, monkeypatch: pytest.MonkeyPatch
) -> None:
    (packet,) = build(dataset, dataset.sha("a.jpg")[:12])
    path = respond(packet, output(prod("Soap")))

    def boom(*args: Any, **kwargs: Any) -> None:
        dataset.conn.execute(
            "INSERT INTO products(dataset_id, name, identity_key, created_at) "
            "VALUES (1, 'x', 'x', 0)"
        )
        raise RuntimeError("disk full")

    monkeypatch.setattr(packets, "commit_discovery", boom)
    with pytest.raises(RuntimeError):
        submit(dataset.engine, dataset.dataset_id, path)
    assert rows(dataset, "products") == 0
    assert state_counts(dataset)["awaiting_external"] == 1


def test_expired_packet_is_rejected_then_rebuilt_after_recovery(dataset: Dataset) -> None:
    (packet,) = build(dataset, dataset.sha("a.jpg")[:12], lease=60)
    path = respond(packet, output(prod("Soap")))
    with pytest.raises(ValueError, match="lease expired"):
        submit(dataset.engine, dataset.dataset_id, path, clock=dataset.engine.clock() + 120)
    # a later claim recovers the expired lease (crash or abandoned packet) and work resumes
    dataset.engine.clock = lambda: __import__("time").time() + 120
    again = build(dataset, dataset.sha("a.jpg")[:12])
    assert len(again) == 1
    assert (
        dataset.engine.job(
            json.loads((again[0] / "request.json").read_text("utf-8"))["jobs"][0]["job_id"]
        ).state
        is JobState.AWAITING_EXTERNAL
    )


def test_unbuilt_discover_stage_is_never_run_by_the_run_loop(dataset: Dataset) -> None:
    from pipeline.core.runner import run
    from pipeline.stages import runnable

    assert "discover" not in runnable()
    run(dataset.engine, dataset.dataset_id, runnable(1))
    assert state_counts(dataset) == {"pending": 4}
