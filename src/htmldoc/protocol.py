import json
from pathlib import Path


def load_artifact(root: Path):
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    units = [json.loads(line) for line in (root / "units.jsonl").read_text(encoding="utf-8").splitlines() if line]
    return manifest, units


def read_units(root: Path, requested: list[str] | None = None, budget: int | None = None) -> tuple[str, list[str]]:
    manifest, index = load_artifact(root)
    chosen = [u for u in index if not requested or u["unit_id"] in requested]
    output, truncated = [], []
    used = 0
    for item in chosen:
        full = json.loads((root / "units" / f"{item['unit_id']}.json").read_text(encoding="utf-8"))
        text = full.get("text_normalized") or ""
        if budget is not None and used + len(text) > budget:
            truncated.append(item["unit_id"]); continue
        anchor = full.get("anchor", {})
        output.append(f"[{item['unit_id']}] page: none dom_path: {anchor.get('dom_path', 'unknown')} kind: {item['kind']}\n{text}")
        used += len(text)
    if truncated: output.append("[truncated units: " + ", ".join(truncated) + "]")
    return "\n\n".join(output), truncated
