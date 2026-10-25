import json
from hashlib import sha256
from pathlib import Path
from .parse import parse, descendants, dom_path
from .clean import normalize


def verify(notes_dir: Path) -> tuple[dict, int]:
    artifact = notes_dir
    while artifact != artifact.parent and not (artifact / "manifest.json").exists(): artifact = artifact.parent
    if not (artifact / "manifest.json").exists(): return {"ok": False, "errors": ["artifact not found"]}, 3
    manifest = json.loads((artifact / "manifest.json").read_text(encoding="utf-8"))
    errors = []
    source = artifact / manifest["source"]["path"]
    if sha256(source.read_bytes()).hexdigest() != manifest["source"]["sha256"]: errors.append("source hash mismatch")
    units = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in (artifact / "units").glob("*.json")}
    for path in notes_dir.rglob("*.jsonl") if notes_dir.is_dir() else []:
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                evidence = json.loads(line)
            except json.JSONDecodeError: continue
            unit = units.get(evidence.get("unit_id"))
            if not unit: errors.append(f"missing unit: {evidence.get('unit_id')}")
            elif evidence.get("quote") and evidence["quote"] not in (unit.get("text_original") or "") and normalize(evidence["quote"]) not in (unit.get("text_normalized") or ""): errors.append(f"quote not found: {unit['unit_id']}")
    return {"ok": not errors, "errors": errors}, 0 if not errors else 3
