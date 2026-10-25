from pdfdoc.params import Params
from pdfdoc.segment import normalize
from pdfdoc.emit import render_markdown
from pdfdoc.ingest import _link_captions
from pdfdoc.schema import Unit


def test_params_hash_is_stable():
    assert Params().hash() == Params().hash()


def test_normalize_nfkc_and_whitespace():
    assert normalize("A\n  B") == "A B"


def test_render_markdown_accepts_json_units(tmp_path):
    target = tmp_path / "paper.md"
    render_markdown(target, [{"unit_id": "p-0001", "page_range": [1, 1], "section_id": None, "kind": "paragraph", "text_normalized": "Evidence text."}])
    assert "unit: p-0001" in target.read_text(encoding="utf-8")


def test_link_captions_uses_geometry_not_generated_figure_number():
    records = [{
        "figure_id": "fig-01",
        "label": "Figure 1",
        "page_id": "page-0003",
        "bbox": [70.0, 50.0, 522.0, 380.0],
        "caption_unit_id": None,
    }]
    captions = [Unit(
        "unit.v1", "p-0008", "caption", None, [], [3, 3],
        [{"page_id": "page-0003", "bbox": [38.0, 389.0, 558.0, 396.0]}],
        "Fig. 1. Example caption.", "Fig. 1. Example caption.", 24, [], 1.0, {},
    )]
    _link_captions(records, captions, Params())
    assert records[0]["caption_unit_id"] == "p-0008"
