from pathlib import Path
import json
from .schema import dumps


def write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dumps(value) + "\n", encoding="utf-8", newline="\n")


def render_markdown(units: list[dict]) -> str:
    lines = []
    for unit in units:
        anchor = unit.get("anchor", {})
        lines.append(f"<!-- unit: {unit['unit_id']} page: none dom_path: {anchor.get('dom_path', 'unknown')} section: {unit.get('section_id') or 'none'} kind: {unit['kind']} -->")
        text = unit.get("text_normalized") or ""
        if unit["kind"] == "heading":
            level = anchor.get("dom_path", "").split("/")[-1][:2].count("h") or 1
            lines.append("#" * min(level, 6) + " " + text)
        elif text:
            lines.append(text)
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def emit(root: Path, manifest: dict, units: list[dict], outline: dict, quality: dict, assets: list[dict]) -> None:
    write_json(root / "manifest.json", manifest)
    write_json(root / "outline.json", outline)
    write_json(root / "quality.json", quality)
    (root / "units").mkdir(exist_ok=True)
    with (root / "units.jsonl").open("w", encoding="utf-8", newline="\n") as handle:
        for unit in units:
            handle.write(dumps({k: v for k, v in unit.items() if k not in {"text_original", "provenance", "anchor"}} | {"anchor": {k: v for k, v in unit["anchor"].items() if k in {"source_file", "dom_path", "node_id"}}}) + "\n")
            write_json(root / "units" / f"{unit['unit_id']}.json", unit)
    (root / "paper.md").write_text(render_markdown(units), encoding="utf-8", newline="\n")
    with (root / "assets.jsonl").open("w", encoding="utf-8", newline="\n") as handle:
        for asset in assets: handle.write(dumps(asset) + "\n")


def rebuild(root: Path) -> None:
    units = []
    for path in sorted((root / "units").glob("*.json")):
        units.append(json.loads(path.read_text(encoding="utf-8")))
    (root / "paper.md").write_text(render_markdown(units), encoding="utf-8", newline="\n")
