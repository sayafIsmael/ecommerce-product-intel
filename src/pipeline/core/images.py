"""Check that each photo link answers like an image before it reaches the export."""

import sqlite3
import time
import urllib.error
import urllib.request
from collections.abc import Callable

from pipeline.core.web import USER_AGENT, _check_url, _SafeRedirect
from pipeline.storage.db import transaction

Probe = Callable[[str], tuple[int | None, str, str]]
"""url -> (http status or None, content type, detail)"""


def make_probe(*, timeout: float = 20.0, delay: float = 0.5) -> Probe:
    opener = urllib.request.build_opener(_SafeRedirect(False))
    last: dict[str, float] = {}

    def probe(url: str) -> tuple[int | None, str, str]:
        parts = _check_url(url, False)
        wait = last.get(parts.netloc, 0.0) + delay - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        last[parts.netloc] = time.monotonic()
        request = urllib.request.Request(
            url, headers={"User-Agent": USER_AGENT, "Range": "bytes=0-0"}
        )
        try:
            with opener.open(request, timeout=timeout) as response:
                return int(response.status), response.headers.get("content-type", ""), ""
        except urllib.error.HTTPError as exc:
            return int(exc.code), "", ""
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            return None, "", str(exc)[:200]

    return probe


def unchecked(conn: sqlite3.Connection, limit: int) -> list[str]:
    rows = conn.execute(
        "SELECT DISTINCT value FROM page_facts WHERE field = 'image' "
        "AND value NOT IN (SELECT url FROM image_checks) ORDER BY value LIMIT ?",
        (limit,),
    ).fetchall()
    return [str(r[0]) for r in rows]


def check_images(conn: sqlite3.Connection, probe: Probe, *, limit: int = 50) -> dict[str, int]:
    counts = {"ok": 0, "bad": 0}
    for url in unchecked(conn, limit):
        status, content_type, detail = probe(url)
        with transaction(conn):
            conn.execute(
                "INSERT OR REPLACE INTO image_checks(url, http_status, content_type, detail, "
                "checked_at) VALUES (?,?,?,?,?)",
                (url, status, content_type, detail, time.time()),
            )
        counts["ok" if image_ok(status, content_type) else "bad"] += 1
    return counts


def image_ok(status: int | None, content_type: str) -> bool:
    return status in (200, 206) and content_type.lower().startswith("image/")
