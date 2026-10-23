from pathlib import Path
import json
import math


def load_artifact(root: Path) -> tuple[dict, list[dict]]:
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    units = [json.loads(line) for line in (root / "units.jsonl").read_text(encoding="utf-8").splitlines() if line]
    return manifest, units


def read_units(root: Path, unit_ids: list[str], budget: int | None = None) -> tuple[str, dict]:
    manifest, index = load_artifact(root)
    output = []
    used = 0
    truncated = []
    wanted = set(unit_ids) if unit_ids else None
    for item in index:
        if wanted is not None and item["unit_id"] not in wanted:
            continue
        cost = math.ceil(item.get("chars", 0) * 0.25)
        if budget is not None and used + cost > budget:
            truncated.append(item["unit_id"])
            continue
        unit = json.loads((root / "units" / f'{item["unit_id"]}.json').read_text(encoding="utf-8"))
        output.append(f'<!-- unit: {unit["unit_id"]} page: {unit["page_range"][0]} section: {unit["section_id"] or "none"} kind: {unit["kind"]} -->')
        if unit["text_normalized"]:
            output.append(unit["text_normalized"])
        output.append("")
        used += cost
    if truncated:
        output.append(json.dumps({"truncated": truncated, "budget_used": used}, ensure_ascii=False))
    return "\n".join(output), manifest
