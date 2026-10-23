"""Deterministic image and vector-region extraction helpers."""

from pathlib import Path
import re

from .render import crop_page


def extract_figures(pdf_path: Path, objects: list[list[dict]], lines: list, output: Path, crop_dpi: int, pad_pt: float) -> tuple[list[dict], dict[int, list[str]]]:
    output.mkdir(parents=True, exist_ok=True)
    records: list[dict] = []
    by_page: dict[int, list[str]] = {}
    sequence = 1
    for page_number, page_objects in enumerate(objects, 1):
        candidates = [obj["bbox"] for obj in page_objects if obj["kind"] == "image"]
        if not candidates:
            vectors = [obj["bbox"] for obj in page_objects if obj["kind"] in {"line", "rect", "curve"}]
            if len(vectors) >= 5:
                candidates = [_union(vectors)]
        for bbox in candidates:
            expanded = [bbox[0] - pad_pt, bbox[1] - pad_pt, bbox[2] + pad_pt, bbox[3] + pad_pt]
            figure_id = f"fig-{sequence:02d}"
            asset = output / f"{figure_id}.png"
            try:
                crop_page(pdf_path, page_number, expanded, asset, crop_dpi)
                mode = "image_object" if any(obj["kind"] == "image" and obj["bbox"] == bbox for obj in page_objects) else "vector_cluster"
                records.append({"figure_id": figure_id, "kind": "figure", "label": f"Figure {sequence}", "page_id": f"page-{page_number:04d}", "bbox": [round(v, 2) for v in expanded], "asset": f"figures/{figure_id}.png", "asset_dpi": crop_dpi, "caption_unit_id": None, "mentioned_by": [], "extraction_mode": mode, "confidence": 0.86 if mode == "image_object" else 0.65, "warnings": []})
                by_page.setdefault(page_number, []).append(figure_id)
                sequence += 1
            except Exception:
                continue
    (output / "figures.jsonl").write_text("".join(_json_line(item) for item in records), encoding="utf-8", newline="\n")
    return records, by_page


def _union(boxes: list[list[float]]) -> list[float]:
    return [min(box[0] for box in boxes), min(box[1] for box in boxes), max(box[2] for box in boxes), max(box[3] for box in boxes)]


def _json_line(value: dict) -> str:
    import json
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")) + "\n"
