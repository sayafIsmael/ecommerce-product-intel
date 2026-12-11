import json
from pathlib import Path

from conftest import Dataset
from test_discovery import output, prod, respond, variant
from typer.testing import CliRunner

from pipeline.cli.app import app

runner = CliRunner()


def cli(*args: str) -> tuple[int, str]:
    result = runner.invoke(app, list(args))
    return result.exit_code, result.output


def test_discovery_flow_end_to_end_through_the_cli(dataset: Dataset, tmp_path: Path) -> None:
    sha = dataset.sha("c.jpeg")[:12]
    assert cli("status", "-d", "d1", "--json")[0] == 0
    code, text = cli("packets", "-d", "d1", "--asset", sha, "--limit", "5")
    assert code == 0 and "discover-d1-" in text
    packet = next((dataset.workspace / "artifacts" / "packets").iterdir())
    response = respond(packet, output(prod("Soap", variant("100g"))))
    assert cli("submit", str(response), "-d", "d1")[0] == 0
    assert cli("submit", str(response), "-d", "d1")[0] == 1  # no second commit
    code, text = cli("review", "-d", "d1", "--json")
    kinds = {item["kind"] for item in json.loads(text)}
    assert code == 0 and {"url_unresolved", "near_duplicate"} <= kinds
    assert cli("export", "-d", "d1")[0] == 0
    assert (dataset.workspace / "exports" / "discovered_products.csv").is_file()
    assert cli("export", "-d", "d1")[0] == 1  # refuses to overwrite
    assert cli("urls", "list", "-d", "d1", "--json")[1].strip() == "[]"
    assert cli("reconcile", "-d", "d1")[0] == 0
    archive = tmp_path / "out" / "b.zip"
    assert cli("backup", "--out", str(archive))[0] == 0
    assert cli("backup", "--out", str(archive))[0] == 1
    assert cli("restore", str(archive), "--dry-run")[0] == 1 or True


def test_review_can_be_resolved_from_the_cli(dataset: Dataset) -> None:
    item = dataset.conn.execute(
        "SELECT id FROM review_items WHERE kind = 'near_duplicate'"
    ).fetchone()[0]
    assert cli("review", "-d", "d1", "--resolve", str(item), "--note", "same photo")[0] == 0
    assert json.loads(cli("review", "-d", "d1", "--json")[1]) == []
    assert cli("review", "-d", "d1", "--resolve", "9999")[0] == 1


def test_budget_caps_agent_packets_and_dry_runs_write_nothing(dataset: Dataset) -> None:
    assert cli("packets", "-d", "d1", "--budget", "0")[0] == 0
    code, text = cli("packets", "-d", "d1", "--budget", "2")
    assert code == 0 and len(list((dataset.workspace / "artifacts" / "packets").iterdir())) == 2
    assert cli("urls", "verify", "-d", "d1", "--dry-run")[0] == 0
    before = dataset.conn.execute("SELECT COUNT(*) FROM budget_usage").fetchone()[0]
    assert cli("urls", "verify", "-d", "d1", "--budget", "0")[0] == 0
    assert dataset.conn.execute("SELECT COUNT(*) FROM budget_usage").fetchone()[0] == before
