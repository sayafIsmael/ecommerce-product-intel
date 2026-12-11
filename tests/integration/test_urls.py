import json

from conftest import Dataset

from pipeline.contracts.discovery import DiscoveryOutput
from pipeline.contracts.ports import Page
from pipeline.core.urls import verify_pending
from pipeline.core.web import FetchBlocked, FetchError
from pipeline.storage.discovery import commit_discovery

GOOD = "https://shop.example/products/elvive-oil-400ml"
WRONG = "https://shop.example/products/elvive-oil-200ml"
CATEGORY = "https://shop.example/category/shampoo"
BLOCKED = "https://wall.example/p/1"
GHOST = "https://ghost.example/p/1"


def page(title: str) -> str:
    return f'<html><head><title>{title}</title><meta property="og:type" content="product"></head></html>'


class Fetcher:
    pages = {
        GOOD: (200, page("Elvive Extraordinary Oil Shampoo 400ml")),
        WRONG: (200, page("Elvive Extraordinary Oil Shampoo 200ml")),
        CATEGORY: (200, page("Elvive Extraordinary Oil Shampoo 400ml")),
    }

    def __init__(self) -> None:
        self.calls: list[str] = []

    def fetch(self, url: str) -> Page:
        self.calls.append(url)
        if url == BLOCKED:
            raise FetchBlocked("robots.txt does not allow automated access; not fetched")
        if url == GHOST:
            raise FetchError("fetch failed: name resolution")
        status, body = self.pages[url]
        return Page(url=url, final_url=url, status=status, body=body)


def seed(ds: Dataset, urls: list[str]) -> int:
    output = DiscoveryOutput.model_validate(
        {
            "regions": [{"x": 0, "y": 0, "width": 9, "height": 9}],
            "products": [
                {
                    "brand": "Elvive",
                    "name": "Extraordinary Oil Shampoo",
                    "variants": [
                        {"size": "400ml", "region_index": 0, "urls": [{"url": u} for u in urls]}
                    ],
                }
            ],
        }
    )
    row = ds.conn.execute("SELECT id FROM assets WHERE sha256 = ?", (ds.sha("a.jpg"),)).fetchone()
    from pipeline.storage.db import transaction

    with transaction(ds.conn):
        commit_discovery(
            ds.conn,
            dataset_id=ds.dataset_id,
            asset_id=row[0],
            asset_sha=ds.sha("a.jpg"),
            job_id=1,
            output=output,
        )
    return int(ds.conn.execute("SELECT id FROM variants").fetchone()[0])


def statuses(ds: Dataset) -> dict[str, str]:
    return {
        r["url"]: r["status"] for r in ds.conn.execute("SELECT url, status FROM url_candidates")
    }


def test_only_the_exact_page_is_accepted_everything_else_is_recorded(dataset: Dataset) -> None:
    seed(dataset, [GOOD, WRONG, CATEGORY, BLOCKED, GHOST])
    counts = verify_pending(dataset.conn, Fetcher(), dataset.dataset_id)
    assert counts == {"verified": 1, "rejected": 3, "review": 1}
    assert statuses(dataset) == {
        GOOD: "verified",
        WRONG: "rejected",
        CATEGORY: "rejected",
        BLOCKED: "review",
        GHOST: "rejected",
    }
    verified = dataset.conn.execute("SELECT url, evidence FROM verified_sources").fetchall()
    assert [v["url"] for v in verified] == [GOOD]
    assert json.loads(verified[0]["evidence"])["title"].endswith("400ml")
    verdicts = {
        r["url"]: r["verdict"]
        for r in dataset.conn.execute("SELECT url, verdict FROM url_candidates")
    }
    assert verdicts[GHOST] == "unreachable" and verdicts[BLOCKED] == "blocked"
    assert dataset.conn.execute("SELECT COUNT(*) FROM page_snapshots").fetchone()[0] == 3


def test_acceptance_resolves_the_open_url_review(dataset: Dataset) -> None:
    variant = seed(dataset, [])
    open_item = dataset.conn.execute(
        "SELECT status FROM review_items WHERE kind = 'url_unresolved'"
    ).fetchone()
    assert open_item[0] == "open"
    from pipeline.core.urls import add_candidate
    from pipeline.storage.db import transaction

    with transaction(dataset.conn):
        add_candidate(dataset.conn, variant_id=variant, url=GOOD)
    verify_pending(dataset.conn, Fetcher(), dataset.dataset_id)
    after = dataset.conn.execute(
        "SELECT status FROM review_items WHERE kind = 'url_unresolved'"
    ).fetchone()
    assert after[0] == "resolved"


def test_a_candidate_is_fetched_once_and_usage_is_counted(dataset: Dataset) -> None:
    seed(dataset, [GOOD, WRONG])
    fetcher = Fetcher()
    verify_pending(dataset.conn, fetcher, dataset.dataset_id)
    verify_pending(dataset.conn, fetcher, dataset.dataset_id)
    assert fetcher.calls == [GOOD, WRONG]
    used = dataset.conn.execute(
        "SELECT SUM(amount) FROM budget_usage WHERE kind = 'http_fetch'"
    ).fetchone()
    assert used[0] == 2


def test_dry_run_fetches_without_recording(dataset: Dataset) -> None:
    seed(dataset, [GOOD])
    counts = verify_pending(dataset.conn, Fetcher(), dataset.dataset_id, dry_run=True)
    assert counts["verified"] == 1 and statuses(dataset) == {GOOD: "candidate"}
    assert dataset.conn.execute("SELECT COUNT(*) FROM verified_sources").fetchone()[0] == 0


def test_limit_is_a_budget(dataset: Dataset) -> None:
    seed(dataset, [GOOD, WRONG, CATEGORY])
    fetcher = Fetcher()
    verify_pending(dataset.conn, fetcher, dataset.dataset_id, limit=2)
    assert len(fetcher.calls) == 2 and "candidate" in statuses(dataset).values()
