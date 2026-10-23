from pdfdoc.params import Params
from pdfdoc.segment import normalize
from pdfdoc.emit import render_markdown


def test_params_hash_is_stable():
    assert Params().hash() == Params().hash()


def test_normalize_nfkc_and_whitespace():
    assert normalize("A\n  B") == "A B"


def test_render_markdown_accepts_json_units(tmp_path):
    target = tmp_path / "paper.md"
    render_markdown(target, [{"unit_id": "p-0001", "page_range": [1, 1], "section_id": None, "kind": "paragraph", "text_normalized": "Evidence text."}])
    assert "unit: p-0001" in target.read_text(encoding="utf-8")
