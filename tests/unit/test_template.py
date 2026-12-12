from pathlib import Path

from pipeline.core.template import inspect_template

BLANK = '"schema_version","name","price","facet:Material","seo_title"\r\n'
DICT = (
    '"column","group","required_to_create","format","description"\r\n'
    '"schema_version","control","","1","x"\r\n"name","product","yes","text, up to 200","x"\r\n'
    '"price","variant","yes","1200 or 1200.50","x"\r\n'
    '"facet:<name>","relations","","Value | Another","x"\r\n'
    '"seo_title","search","","text, up to 120","x"\r\n'
)


def test_headers_order_dialect_required_and_limits_come_from_the_files(tmp_path: Path) -> None:
    blank, dictionary = tmp_path / "b.csv", tmp_path / "d.csv"
    blank.write_bytes(b"\xef\xbb\xbf" + BLANK.encode())
    dictionary.write_bytes(b"\xef\xbb\xbf" + DICT.encode())
    spec = inspect_template(blank, dictionary, template_id="t", version=3)
    assert [c.name for c in spec.columns] == [
        "schema_version",
        "name",
        "price",
        "facet:Material",
        "seo_title",
    ]
    assert (spec.bom, spec.newline, spec.quoting, spec.version) == (True, "\r\n", "all", 3)
    assert [c.name for c in spec.columns if c.required] == ["name", "price"]
    assert {c.name: c.max_length for c in spec.columns if c.max_length} == {
        "name": 200,
        "seo_title": 120,
    }
