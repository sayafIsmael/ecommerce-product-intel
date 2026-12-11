from pathlib import Path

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
    for args in (["template", "inspect", "t.csv"], ["validate"]):
        result = CliRunner().invoke(app, args)
        assert result.exit_code == 2 and "Phase" in result.output


def test_phase_01_commands_are_built(tmp_path: Path) -> None:
    _, env = CliRunner(), {"PIPELINE_WORKSPACE": str(tmp_path)}
    for args in (
        ["ingest", "--dataset", "supplier-01"],
        ["packets", "--dataset", "supplier-01"],
        ["review", "--dataset", "supplier-01"],
        ["reconcile", "--dataset", "supplier-01"],
        ["export", "--dataset", "supplier-01"],
    ):
        result = CliRunner().invoke(app, args, env=env)
        # no database yet: fails as "No database", not as "not implemented" (exit 2)
        assert result.exit_code == 1, (args, result.output)


def test_dry_runs_write_nothing_and_unbuilt_options_exit_2(tmp_path: Path) -> None:
    cli, env = CliRunner(), {"PIPELINE_WORKSPACE": str(tmp_path)}
    assert cli.invoke(app, ["init"], env=env).exit_code == 0
    preview = cli.invoke(app, ["run", "--selftest", "3", "--dry-run"], env=env)
    assert preview.exit_code == 0 and "Nothing written" in preview.output
    assert cli.invoke(app, ["status", "--json"], env=env).output.strip() == "[]"
    for args in (
        ["run", "--phase", "4"],
        ["run", "--selftest", "2", "--phase", "4"],
    ):
        assert cli.invoke(app, args, env=env).exit_code == 2
    assert cli.invoke(app, ["run", "--budget", "1"], env=env).exit_code == 1
    assert cli.invoke(app, ["status", "--json"], env=env).output.strip() == "[]"
    done = cli.invoke(app, ["run", "--selftest", "2", "--phase", "0"], env=env)
    assert done.exit_code == 0 and "job 2 selftest: ok" in done.output
    assert cli.invoke(app, ["status", "--phase", "1", "--json"], env=env).output.strip() == "[]"
    assert cli.invoke(app, ["retry", "--dry-run"], env=env).exit_code == 0


def test_registry_requires_the_named_test_and_doc() -> None:
    done = task("a", status="done") | {"acceptance": ["tests/unit/test_gates.py::test_nope"]}
    assert check_registry.check([done]) == ["a: missing test tests/unit/test_gates.py::test_nope"]
    assert check_registry.check([task("a") | {"docs": ["docs/NOPE.md"]}])
    assert check_private.offending(["b.heic", "backups/x.zip", "s.db-wal"]) == [
        "b.heic",
        "backups/x.zip",
        "s.db-wal",
    ]
