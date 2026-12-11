import check_private
import check_registry
from typer.testing import CliRunner

from pipeline.cli.app import app


def task(task_id: str, *deps: str, status: str = "todo") -> dict:
    return {
        "id": task_id,
        "title": task_id,
        "status": status,
        "depends_on": list(deps),
        "acceptance": [],
        "docs": [],
    }


def test_repository_registry_is_valid() -> None:
    assert check_registry.check(check_registry.load(check_registry.ROOT / "tasks")) == []


def test_registry_rejects_cycles_unknown_and_out_of_order() -> None:
    assert any("cycle" in e for e in check_registry.check([task("a", "b"), task("b", "a")]))
    assert check_registry.check([task("a", "zz")]) == ["a: unknown dependency zz"]
    assert check_registry.check([task("a"), task("b", "a", status="done")]) == ["b: done before a"]


def test_private_files_are_caught() -> None:
    paths = ["a/b.JPEG", ".env", ".env.example", "workspace/x", "tests/fixtures/s.csv", "src/a.py"]
    assert check_private.offending(paths) == ["a/b.JPEG", ".env", "workspace/x"]


def test_unbuilt_commands_exit_2_and_name_their_phase() -> None:
    for args in (["ingest", "--dataset", "x"], ["template", "inspect", "t.csv"], ["export"]):
        result = CliRunner().invoke(app, args)
        assert result.exit_code == 2 and "Phase" in result.output
