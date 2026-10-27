from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import os
import shutil
import uuid
from .params import Params
from .parse import parse, descendants
from .clean import choose_root, is_excluded
from .segment import build_units
from .outline import make_outline
from .assets import collect_assets
from .quality import assess
from .emit import emit, write_json


def ingest(html_path: Path, out_root: Path, force: bool = False, params: Params | None = None) -> Path:
    params = params or Params()
    html_path = html_path.resolve()
    if html_path.suffix.lower() not in {".html", ".htm"} or not html_path.is_file():
        raise ValueError("input must be a local .html or .htm file")
    root, info = parse(html_path)
    paper_id = f"p_{info['sha256'][:12]}"
    target = out_root / paper_id
    if target.exists():
        if not force: raise FileExistsError(f"artifact already exists: {target}")
        trash = out_root / ".trash" / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") / paper_id
        trash.parent.mkdir(parents=True, exist_ok=True); target.replace(trash)
    run_id = f"r_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}_{params.hash()[:6]}"
    staging = out_root / ".staging" / f"{paper_id}-{uuid.uuid4().hex[:8]}"
    staging.mkdir(parents=True, exist_ok=True)
    try:
        (staging / "source.html").write_text(info["html"], encoding="utf-8", newline="\n")
        content_root, confidence, root_flags = choose_root(root)
        filtered = {}
        for node in descendants(content_root):
            if is_excluded(node): filtered[node.tag] = filtered.get(node.tag, 0) + 1
        units, warnings = build_units(content_root)
        outline = make_outline(paper_id, units, confidence)
        for unit in units:
            unit["flags"].extend(root_flags)
        assets, remote, asset_warnings, _ = collect_assets(content_root, html_path.parent, staging / "assets")
        warnings.extend(asset_warnings)
        _link_assets(units, assets)
        manifest = {"schema_version": "manifest.v1", "contract_version": "html-artifact.v1", "paper_id": paper_id, "source": {"file_name": html_path.name, "path": "source.html", "media_type": "text/html", "sha256": info["sha256"], "byte_size": info["byte_size"], "detected_encoding": info["encoding"], "decode_replacements": info["replacements"]}, "coord_system": "dom_anchor", "profile": {"content_root": content_root.tag, "language": None, "has_mathml": any(u["kind"] == "equation" for u in units), "has_local_assets": any(a["status"] == "copied" for a in assets), "has_remote_assets": remote > 0, "risk_flags": sorted(set(warnings))}, "counts": {"units": len(units), "paragraphs": sum(u["kind"] == "paragraph" for u in units), "figures": sum(u["kind"] == "figure" for u in units), "tables": sum(u["kind"] == "table" for u in units), "equations": sum(u["kind"] == "equation" for u in units), "sections": sum(u["kind"] == "heading" for u in units), "references": sum(u["kind"] == "reference_entry" for u in units), "assets": len(assets)}, "agent_ready": "degraded", "capabilities": {"dom_anchor": True, "local_asset_copy": True, "mathml": True, "latex": False, "table_structure": True, "browser_render": False, "remote_fetch": False}, "entrypoints": {"readable": "paper.md", "outline": "outline.json", "units": "units.jsonl", "quality": "quality.json"}, "tool_versions": {"pipeline": params.tool_version, "parser": "html.parser", "python": f"{os.sys.version_info.major}.{os.sys.version_info.minor}"}, "config_hash": params.hash(), "ingested_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"), "parse_success": True}
        quality = assess(manifest, units, confidence, filtered, assets, warnings)
        manifest["agent_ready"] = quality["agent_ready"]
        emit(staging, manifest, units, outline, quality, assets)
        write_json(staging / "runs" / run_id / "run.json", {"schema_version": "run.v1", "run_id": run_id, "paper_id": paper_id, "pipeline_version": params.tool_version, "config_hash": params.hash(), "status": "succeeded"})
        out_root.mkdir(parents=True, exist_ok=True); staging.replace(target)
        return target
    except Exception:
        failed = out_root / ".failed" / staging.name
        failed.parent.mkdir(parents=True, exist_ok=True)
        if staging.exists(): staging.replace(failed)
        raise


def _link_assets(units: list[dict], assets: list[dict]) -> None:
    """Links resources below a figure or table to its semantic unit."""
    for unit in units:
        unit_path = unit.get("anchor", {}).get("dom_path")
        resource_ids = []
        for asset in assets:
            asset_path = asset.get("source_dom_path")
            if asset_path == unit_path or (asset_path and asset_path.startswith(unit_path + "/")):
                resource_ids.append(asset["resource_id"])
        if resource_ids:
            unit["resource_ids"] = resource_ids
            unit["asset"] = next((asset["path"] for asset in assets if asset["resource_id"] == resource_ids[0] and asset.get("path")), None)
