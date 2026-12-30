"""Products the store, an earlier supplier or the same batch already has are held, never lost."""

import sqlite3
from pathlib import Path

import pytest
from test_rows import item, load, page

from pipeline.core.conflicts import (
    hold_conflicts,
    known_from_rows,
    read_store_export,
    taken_skus,
)
from pipeline.core.rows import BuiltRow, Policy, build_rows, check_rows
from pipeline.storage.db import connect, migrate, migrations

HEAD = "product_id,handle,name,brand,sku,barcode\n"


def rows(*specs: tuple[int, dict[str, object]], offset: int = 1000) -> list[BuiltRow]:
    template, mapping = load()
    items = [item(n, n, pages=[page("650", "BDT")], **kw) for n, kw in specs]
    return build_rows(items, template, mapping, Policy(sku_offset=offset))


def store(tmp_path: Path, body: str) -> Path:
    path = tmp_path / "store.csv"
    path.write_text(HEAD + body, encoding="utf-8-sig")
    return path


def test_barcode_handle_and_name_matches_are_held_and_a_new_product_passes(tmp_path: Path) -> None:
    known = read_store_export(
        store(
            tmp_path,
            "a,old-soap,Old Soap,Lux,PI-0001,012345678905\n"
            "b,nivea-creme,Nivea Creme,Nivea,PI-0477,\n"
            "c,x,Dabur Vatika Black Seed Shampoo 400 ml,Vatika,PI-0003,\n",
        )
    )
    built = rows(
        (1, {"name": "Beauty Bar", "gtin": "12345678905"}),
        (2, {"brand": "Nivea", "name": "Creme"}),
        (3, {"brand": "Vatika", "name": "Dabur Black Seed Shampoo", "size": "400 ml"}),
        (4, {"brand": "Colgate", "name": "Total Toothpaste"}),
    )
    assert hold_conflicts(built, [("store", known)]) == {"store": 3}
    assert [r.reasons for r in built] == [
        ["already_in_store:same_barcode:PI-0001"],
        ["already_in_store:same_handle:PI-0477"],
        ["already_in_store:same_name:PI-0003"],
        [],
    ]
    assert [r.values["operation"] for r in built] == ["skip", "skip", "skip", "create"]


def test_a_person_can_release_a_name_match_but_not_a_barcode_match(tmp_path: Path) -> None:
    known = read_store_export(
        store(tmp_path, "a,dove-soap,Dove Soap,Dove,PI-0001,\nb,z,Zed,Lux,PI-0002,555\n")
    )
    built = rows((1, {}), (2, {"brand": "Lux", "name": "Bar", "gtin": "555"}))
    hold_conflicts(built, [("store", known)], frozenset({"dove-soap", "lux-bar"}))
    assert built[0].ready and built[0].values["handle"] == "dove-soap-pi-1001"
    assert not built[1].ready
    template, _ = load()
    assert check_rows(template, built) == []


def test_the_same_product_from_a_second_supplier_is_held() -> None:
    first = known_from_rows(rows((1, {})), "supplier-01")
    second = rows((2, {}), (3, {"brand": "Colgate", "name": "Total Toothpaste"}))
    assert hold_conflicts(second, [("supplier-01", first)]) == {"supplier-01": 1}
    assert second[0].reasons == ["already_in_supplier-01:same_handle:supplier-01/PI-1001"]
    assert second[1].ready


def test_inside_a_batch_repeats_are_held_but_another_pack_size_is_not() -> None:
    built = rows(
        (1, {"name": "Shampoo Intense Repair", "size": "200 ml"}),
        (2, {"name": "Intense Repair Shampoo", "size": "200 ml"}),
        (3, {"name": "Repair Intense Shampoo", "size": "400 ml"}),
    )
    hold_conflicts(built, [])
    assert [r.ready for r in built] == [True, False, True]


def test_codes_already_used_in_the_store_are_reported(tmp_path: Path) -> None:
    known = read_store_export(store(tmp_path, "a,h,Something Else,Lux,PI-0001,\n"))
    assert taken_skus(rows((1, {}), offset=0), known) == ["PI-0001"]
    assert taken_skus(rows((1, {})), known) == []


def test_a_file_that_is_not_a_store_export_is_refused(tmp_path: Path) -> None:
    bad = tmp_path / "bad.csv"
    bad.write_text("a,b\n1,2\n")
    with pytest.raises(ValueError, match="no column"):
        read_store_export(bad)
    with pytest.raises(ValueError, match="no products"):
        read_store_export(store(tmp_path, ""))


def offset(conn: sqlite3.Connection) -> str:
    return str(conn.execute("SELECT value FROM settings WHERE key = 'sku_offset'").fetchone()[0])


def test_a_new_database_starts_after_the_published_codes_and_an_old_one_keeps_them(
    tmp_path: Path,
) -> None:
    new = connect(tmp_path / "new.db")
    migrate(new)
    assert offset(new) == "1000"
    old = connect(tmp_path / "old.db")
    migrate(old)
    old.execute("DROP TABLE settings")
    old.execute("INSERT INTO datasets(id, name, created_at) VALUES (1, 'd', 0)")
    old.execute(
        "INSERT INTO products(id, dataset_id, name, identity_key, created_at) "
        "VALUES (1, 1, 'n', 'k', 0)"
    )
    columns = [r[1] for r in old.execute("PRAGMA table_info(variants)") if r[3] and not r[4]]
    given = {c: 1 if c in ("id", "product_id") else "0" for c in columns}
    given["product_id"] = 1
    old.execute(
        f"INSERT INTO variants({','.join(given)}) VALUES ({','.join('?' * len(given))})",
        tuple(given.values()),
    )
    sql = next(m for m in migrations() if m[0] == 7)
    old.executescript(next(x for x in sql[1:] if "CREATE TABLE settings" in str(x)))
    assert offset(old) == "0"
