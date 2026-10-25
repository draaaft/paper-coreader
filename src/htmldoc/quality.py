def assess(manifest: dict, units: list[dict], root_confidence: float, filtered: dict, assets: list[dict], warnings: list[str]) -> dict:
    text_chars = sum(u["chars"] for u in units if u["text_normalized"])
    paragraphs = sum(u["kind"] == "paragraph" for u in units)
    sections = sum(u["kind"] == "heading" for u in units)
    hard_failed = []
    if not manifest.get("parse_success", False): hard_failed.append("html_parse_failed")
    if not units or text_chars == 0: hard_failed.append("empty_content")
    if any("has_dom_anchor" not in u["flags"] for u in units): hard_failed.append("unanchored_units")
    remote = sum(a["status"] == "remote_resource_unfetched" for a in assets)
    failed = sum(a["status"] == "asset_copy_failed" for a in assets)
    triggered = []
    for code, value in (("content_root_uncertain", root_confidence < .75), ("remote_resource_unfetched", remote), ("asset_copy_failed", failed)):
        if value: triggered.append({"code": code, "value": value})
    status = "quarantine" if hard_failed else "degraded" if triggered or root_confidence < .75 else "ok"
    notice = "" if status == "ok" else "; ".join(f"{item['code']}: {item['value']}" for item in triggered) or "; ".join(hard_failed)
    return {"schema_version": "quality.v1", "paper_id": manifest["paper_id"], "metrics": {"content_root_confidence": root_confidence, "text_chars": text_chars, "paragraph_count": paragraphs, "section_count": sections, "filtered_node_count": sum(filtered.values()), "filtered_by_reason": filtered, "local_asset_success_rate": (sum(a["status"] == "copied" for a in assets) / len(assets)) if assets else 1.0, "remote_resource_count": remote, "unanchored_unit_count": sum("has_dom_anchor" not in u["flags"] for u in units)}, "gates": {"hard": {"status": "failed" if hard_failed else "passed", "failed": hard_failed}, "soft": {"status": "triggered" if triggered else "passed", "triggered": triggered}}, "agent_ready": status, "degradation_notice": notice, "warnings": sorted(set(warnings))}
