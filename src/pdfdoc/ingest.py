from pathlib import Path
from hashlib import sha256
from datetime import datetime, timezone
import shutil
import uuid
import os
from time import strftime
import re
import pdfplumber
from pypdf import PdfReader
from .params import Params
from .extract import extract_pages, group_lines
from .layout import classify_lines
from .segment import build_units
from .outline import make_outline
from .render import render_pages
from .quality import assess
from .emit import emit, write_json
from .figures import extract_figures


def ingest(pdf_path: Path, out_root: Path, force: bool = False, debug: bool = False, params: Params | None = None) -> Path:
    params = params or Params()
    pdf_path = pdf_path.resolve()
    digest = sha256(pdf_path.read_bytes()).hexdigest()
    paper_id = f"p_{digest[:12]}"
    target = out_root / paper_id
    if target.exists():
        if not force:
            raise FileExistsError(f"artifact already exists: {target}")
        trash = out_root / ".trash" / strftime("%Y%m%dT%H%M%S") / paper_id
        trash.parent.mkdir(parents=True, exist_ok=True)
        target.replace(trash)
    staging = out_root / ".staging" / f"{paper_id}-{uuid.uuid4().hex[:8]}"
    staging.mkdir(parents=True, exist_ok=True)
    shutil.copy2(pdf_path, staging / "source.pdf")
    os.chmod(staging / "source.pdf", 0o644)
    try:
        reader = PdfReader(str(pdf_path))
        with pdfplumber.open(str(pdf_path)) as pdf:
            page_sizes = [(float(page.width), float(page.height)) for page in pdf.pages]
        encrypted = bool(reader.is_encrypted)
        trailer_count = len(reader.pages) if not encrypted else len(page_sizes)
        page_count_conflict = trailer_count != len(page_sizes)
        manifest = {"schema_version": "manifest.v1", "contract_version": "pdf-artifact.v1", "paper_id": paper_id, "source": {"file_name": pdf_path.name, "path": "source.pdf", "media_type": "application/pdf", "sha256": digest, "byte_size": pdf_path.stat().st_size, "pdf_version": _pdf_version(pdf_path), "encrypted": encrypted}, "pages": {"count": len(page_sizes), "geometry": []}, "render": {"dpi": params.render_dpi, "color": "rgb", "renderer": "pypdfium2"}, "coord_system": "pt_top_left", "profile": {"text_layer_status": "native", "layout_profile": "single_column", "ocr_required": False, "language": "en", "risk_flags": []}, "counts": {}, "agent_ready": "quarantine" if encrypted else "degraded", "capabilities": {"page_image_dpi": params.render_dpi, "figure_crop": True, "crop_dpi": params.crop_dpi, "ocr": False, "latex": False, "table_structure": False, "reading_order_alternatives": False}, "entrypoints": {"readable": "paper.md", "outline": "outline.json", "units": "units.jsonl", "figures": "figures/figures.jsonl", "quality": "quality.json"}, "tool_versions": {"pipeline": "pdf-pipeline-v1", "pdfplumber": "0.11", "pypdfium2": "5", "pypdf": "6", "python": "3.11+"}, "config_hash": params.hash(), "overrides_sha256": None, "ingested_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")}
        manifest["pages"]["geometry"] = render_pages(pdf_path, staging / "pages", params.render_dpi)
        pages, objects = extract_pages(pdf_path)
        lines_by_page = [group_lines(spans, params.line_y_overlap_min, params.word_space_em) for spans in pages]
        ordered = classify_lines(lines_by_page, page_sizes, params)
        units = build_units(ordered, params.confidence_low)
        outline = make_outline(paper_id, units)
        figure_records, _ = extract_figures(pdf_path, objects, ordered, staging / "figures", params.crop_dpi, params.figure_pad_pt)
        _link_captions(figure_records, units, params)
        import json
        (staging / "figures" / "figures.jsonl").write_text("".join(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n" for record in figure_records), encoding="utf-8", newline="\n")
        garble_chars = sum(sum(1 for span in page for char in span.text if char in "\ufffd\ufffe" or "\ue000" <= char <= "\uf8ff") for page in pages)
        total_extracted_chars = sum(len(span.text) for page in pages for span in page)
        quality = assess(manifest, units, [len(page) for page in pages], params, figure_records=figure_records, garble_ratio=garble_chars / max(1, total_extracted_chars), page_count_conflict=page_count_conflict)
        manifest["counts"] = {"units": len(units), "paragraphs": sum(u.kind == "paragraph" for u in units), "figures": len(figure_records), "tables": 0, "equations": sum(u.kind == "equation" for u in units), "sections": len(outline["sections"]), "references": 0}
        manifest["agent_ready"] = quality["agent_ready"]
        emit(staging, manifest, units, outline, quality)
        run_dir = staging / "runs" / "r_initial"
        write_json(run_dir / "run.json", {"schema_version": "run.v1", "run_id": "r_initial", "paper_id": paper_id, "pipeline_version": "pdf-pipeline-v1", "config_hash": params.hash(), "started_at": manifest["ingested_at"], "finished_at": manifest["ingested_at"], "status": "succeeded_with_warnings" if quality["agent_ready"] != "ok" else "succeeded", "stages": [], "error": None})
        out_root.mkdir(parents=True, exist_ok=True)
        staging.replace(target)
        return target
    except Exception:
        failed = out_root / ".failed" / staging.name
        failed.parent.mkdir(parents=True, exist_ok=True)
        if staging.exists():
            staging.replace(failed)
        raise


def _pdf_version(path: Path) -> str | None:
    with path.open("rb") as handle:
        header = handle.read(16)
    return header[5:8].decode("ascii", errors="ignore") if header.startswith(b"%PDF-") else None


def _link_captions(records: list[dict], units, params) -> None:
    """Link captions to the nearest compatible figure on the same page.

    Figure extraction order is an object order, not the paper's figure-number
    order. Pairing must therefore use page geometry rather than comparing the
    generated ``fig-NN`` sequence with the number printed in a caption.
    """
    caption_pattern = re.compile(
        r"^(Fig(?:ure)?|Scheme)\s*\.?\s*(\d+|[IVX]+)\b",
        re.IGNORECASE,
    )
    captions = []
    for unit in units:
        match = caption_pattern.match(unit.text_normalized or "")
        if match and unit.bbox_list:
            captions.append((unit, match.group(1), match.group(2)))

    pairs = []
    for record_index, record in enumerate(records):
        page = int(record["page_id"].split("-")[-1])
        figure_box = record["bbox"]
        for caption_index, (caption, label_kind, label_number) in enumerate(captions):
            if caption.page_range[0] != page:
                continue
            caption_box = caption.bbox_list[0]["bbox"]
            overlap = max(0.0, min(figure_box[2], caption_box[2]) - max(figure_box[0], caption_box[0]))
            figure_width = max(1.0, figure_box[2] - figure_box[0])
            caption_width = max(1.0, caption_box[2] - caption_box[0])
            horizontal_overlap = overlap / min(figure_width, caption_width)
            if horizontal_overlap < params.caption_horizontal_overlap_min:
                continue
            if caption_box[1] >= figure_box[3]:
                vertical_gap = caption_box[1] - figure_box[3]
            elif figure_box[1] >= caption_box[3]:
                vertical_gap = figure_box[1] - caption_box[3]
            else:
                vertical_gap = 0.0
            if vertical_gap > params.caption_vertical_max_ratio * 792:
                continue
            pairs.append((vertical_gap, -horizontal_overlap, record_index, caption_index, label_kind, label_number))

    used_records = set()
    used_captions = set()
    for _, _, record_index, caption_index, label_kind, label_number in sorted(pairs):
        if record_index in used_records or caption_index in used_captions:
            continue
        record = records[record_index]
        caption = captions[caption_index][0]
        record["caption_unit_id"] = caption.unit_id
        record["label"] = f"{label_kind.title()} {label_number}"
        used_records.add(record_index)
        used_captions.add(caption_index)
