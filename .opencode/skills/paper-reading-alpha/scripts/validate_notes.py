"""Checks alpha notes against an explicit, read-only PDF artifact."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import unicodedata


def normalize(text: str) -> str:
    """Normalizes quotes without fuzzy matching."""
    text = unicodedata.normalize("NFKC", text)
    return re.sub(r"\s+", " ", re.sub(r"-\s*\n\s*", "", text)).strip()


def load(path: Path):
    """Reads a UTF-8 JSON document."""
    return json.loads(path.read_text(encoding="utf-8"))


def validate(artifact: Path, notes: Path) -> dict:
    """Checks gates, evidence, assets, and explicitly accounted coverage."""
    manifest = load(artifact / "manifest.json")
    quality = load(artifact / "quality.json")
    errors = []
    digest = sha256((artifact / "source.pdf").read_bytes()).hexdigest()
    if manifest["contract_version"] != "pdf-artifact.v1":
        errors.append("unsupported_contract")
    if manifest["source"]["sha256"] != digest or manifest["paper_id"] != f"p_{digest[:12]}":
        errors.append("source_identity_mismatch")
    if artifact.name != manifest["paper_id"] or quality["paper_id"] != manifest["paper_id"]:
        errors.append("paper_id_mismatch")
    ready = manifest["agent_ready"]
    if ready not in {"ok", "degraded"} or quality["agent_ready"] != ready:
        errors.append("gate_rejected")
    if errors:
        return {"passed": False, "errors": errors}

    markdown = (notes / "outline.md").read_text(encoding="utf-8")
    reading = (notes / "reading.md").read_text(encoding="utf-8")
    if not markdown.strip() or not reading.strip():
        errors.append("empty_markdown")
    notice = quality.get("degradation_notice")
    if ready == "degraded" and (not notice or not reading.startswith(notice) or notice not in reading[:200]):
        errors.append("missing_degradation_notice")
    index = [json.loads(line) for line in (artifact / "units.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    units = {item["unit_id"]: item for item in index}
    sections = {s["section_id"] for s in load(artifact / "outline.json")["sections"]}
    evidence = [json.loads(line) for line in (notes / "evidence.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    skipped = load(notes / "skipped.json")["skipped"]
    figures = load(notes / "figures_used.json")["figures"]
    accounted, covered_sections, note_ids, visual_ids = set(), set(), set(), set()
    for item in evidence:
        note_id = item["note_id"]
        ids = item["unit_ids"]
        if not isinstance(note_id, str) or not note_id or note_id in note_ids:
            errors.append("invalid_or_duplicate_note_id")
        if not isinstance(note_id, str) or note_id not in markdown + reading:
            errors.append("note_not_in_markdown")
        note_ids.add(note_id)
        if not item["claim"].strip() or type(item["visual_basis"]) is not bool:
            errors.append(f"invalid_claim:{note_id}")
        if item["visual_basis"]:
            visual_ids.add(note_id)
        if not isinstance(ids, list) or not ids or len(ids) != len(set(ids)):
            errors.append(f"invalid_unit_ids:{note_id}")
        quote = normalize(item["quote"])
        for unit_id in ids:
            if unit_id not in units:
                errors.append(f"unknown_unit:{unit_id}")
                continue
            unit = load(artifact / "units" / f"{unit_id}.json")
            start, end = unit["page_range"]
            if type(item["page"]) is not int or not start <= item["page"] <= end:
                errors.append(f"page_out_of_range:{note_id}")
            if len(quote.split()) < 8 or quote not in normalize(unit.get("text_original") or ""):
                errors.append(f"quote_not_found:{note_id}:{unit_id}")
            if "low_confidence" in unit["flags"] or unit["confidence"] < 0.6:
                errors.append(f"low_confidence_evidence:{unit_id}")
            accounted.add(unit_id)
            covered_sections.add(unit["section_id"])
    for item in skipped:
        if not item["reason"].strip() or not isinstance(item["unit_ids"], list):
            errors.append("invalid_skip")
        section = item["section_id"]
        if section is not None and section not in sections:
            errors.append(f"unknown_section:{section}")
        covered_sections.add(section)
        for unit_id in item["unit_ids"]:
            if unit_id not in units:
                errors.append(f"unknown_skipped_unit:{unit_id}")
            elif units[unit_id]["section_id"] != section:
                errors.append(f"skipped_section_mismatch:{unit_id}")
            accounted.add(unit_id)
    visual_links = set()
    records_path = artifact / "figures" / "figures.jsonl"
    records = {f["figure_id"]: f for f in (json.loads(line) for line in records_path.read_text(encoding="utf-8").splitlines() if line.strip())} if figures else {}
    for item in figures:
        record = records.get(item["figure_id"])
        asset = (artifact / item["asset"]).resolve()
        if not record or any(item[key] != record[key] for key in ("asset", "page_id")):
            errors.append("figure_metadata_mismatch")
        if not asset.is_relative_to(artifact.resolve()) or not asset.is_file():
            errors.append("invalid_figure_asset")
        if not item["reason"].strip() or type(item["visual_basis"]) is not bool:
            errors.append("invalid_figure_record")
        if not set(item["note_ids"]) <= note_ids:
            errors.append("unknown_figure_note")
        if item["visual_basis"]:
            visual_links.update(item["note_ids"])
    missing_units = sorted(set(units) - accounted)
    missing_sections = sorted(sections - covered_sections)
    if visual_ids - visual_links:
        errors.append("missing_visual_record")
    if missing_units or missing_sections:
        errors.append("unaccounted_coverage")
    return {"passed": not errors, "errors": errors, "evidence_count": len(evidence), "unaccounted_units": missing_units, "uncovered_sections": missing_sections, "semantic_validation": "not_performed"}


def main() -> int:
    """Prints a validation report without modifying inputs."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifact", type=Path, required=True)
    parser.add_argument("--notes", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = validate(args.artifact, args.notes)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        result = {"passed": False, "errors": [f"invalid_input: {exc}"]}
    print(json.dumps(result, ensure_ascii=True))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
