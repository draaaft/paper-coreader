from pathlib import Path
import json
import os
import shutil
from .schema import dumps, unit_dict


def write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dumps(value) + "\n", encoding="utf-8", newline="\n")


def emit(root: Path, manifest: dict, units, outline: dict, quality: dict) -> None:
    write_json(root / "manifest.json", manifest)
    (root / "units").mkdir(parents=True, exist_ok=True)
    with (root / "units.jsonl").open("w", encoding="utf-8", newline="\n") as index:
        for unit in units:
            value = unit_dict(unit)
            index.write(dumps({key: value[key] for key in ("unit_id", "kind", "section_id", "page_range", "chars", "flags", "confidence", "prev", "next")}) + "\n")
            write_json(root / "units" / f"{unit.unit_id}.json", value)
    write_json(root / "outline.json", outline)
    write_json(root / "quality.json", quality)
    render_markdown(root / "paper.md", units)


def render_markdown(path: Path, units) -> None:
    output = ["<!-- generated from units.jsonl by pdf-pipeline-v1, do not edit -->", ""]
    for unit in units:
        section_id = unit.section_id if hasattr(unit, "section_id") else unit.get("section_id")
        unit_id = unit.unit_id if hasattr(unit, "unit_id") else unit["unit_id"]
        page_range = unit.page_range if hasattr(unit, "page_range") else unit["page_range"]
        kind = unit.kind if hasattr(unit, "kind") else unit["kind"]
        text = unit.text_normalized if hasattr(unit, "text_normalized") else unit.get("text_normalized")
        section = section_id or "none"
        output.append(f"<!-- unit: {unit_id} page: {page_range[0]} section: {section} kind: {kind} -->")
        if kind == "heading":
            output.append(f"## {text}")
        elif text:
            output.append(text)
        output.append("")
    path.write_text("\n".join(output), encoding="utf-8", newline="\n")


def rebuild(root: Path) -> None:
    units = []
    for line in (root / "units.jsonl").read_text(encoding="utf-8").splitlines():
        if line:
            value = json.loads(line)
            units.append(json.loads((root / "units" / f'{value["unit_id"]}.json').read_text(encoding="utf-8")))
    render_markdown(root / "paper.md", units)
