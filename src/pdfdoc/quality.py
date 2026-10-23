def assess(manifest: dict, units, page_char_counts: list[int], params, warnings: list[dict] | None = None, figure_records: list[dict] | None = None, garble_ratio: float = 0.0, page_count_conflict: bool = False) -> dict:
    total_chars = sum(unit.chars for unit in units)
    suspicious = [u.unit_id for u in units if u.kind == "paragraph" and u.chars > params.suspicious_chars_max]
    low = [u.unit_id for u in units if u.confidence < params.confidence_low]
    native_ratio = sum(value >= params.min_chars_per_page for value in page_char_counts) / max(1, len(page_char_counts))
    hard = []
    if native_ratio < 1:
        hard.append({"code": "page_parse_incomplete", "value": native_ratio})
    if total_chars < params.min_total_chars:
        hard.append({"code": "no_usable_text", "value": total_chars})
    if manifest["source"]["encrypted"]:
        hard.append({"code": "encrypted_source"})
    soft = []
    if garble_ratio > params.garble_ratio_soft:
        soft.append({"code": "garble_ratio_high", "value": garble_ratio, "threshold": params.garble_ratio_soft})
    if suspicious:
        soft.append({"code": "suspicious_units", "value": len(suspicious), "threshold": 0})
    if low:
        soft.append({"code": "reading_order_low_confidence", "value": len(low), "threshold": 0})
    ready = "quarantine" if hard else ("degraded" if soft else "ok")
    notice = "; ".join(item["code"] for item in hard + soft)[:160] or None
    figure_records = figure_records or []
    linked = sum(record.get("caption_unit_id") is not None for record in figure_records)
    caption_rate = linked / len(figure_records) if figure_records else 1.0
    if caption_rate < params.caption_link_rate_soft:
        soft.append({"code": "caption_link_low", "value": caption_rate, "threshold": params.caption_link_rate_soft})
    if page_count_conflict:
        soft.append({"code": "page_count_conflict", "value": True})
    ready = "quarantine" if hard else ("degraded" if soft else "ok")
    notice = "; ".join(item["code"] for item in hard + soft)[:160] or None
    return {"schema_version": "quality.v1", "paper_id": manifest["paper_id"], "metrics": {"page_parse_success_rate": native_ratio, "pages_with_native_text_ratio": native_ratio, "total_chars": total_chars, "garble_ratio": round(garble_ratio, 6), "hyphen_join_count": sum("hyphen_joined" in u.flags for u in units), "paragraph_count": sum(u.kind == "paragraph" for u in units), "avg_paragraph_chars": round(sum(u.chars for u in units if u.kind == "paragraph") / max(1, sum(u.kind == "paragraph" for u in units)), 2), "suspicious_unit_ids": suspicious, "low_confidence_unit_ids": low, "caption_link_rate": round(caption_rate, 2), "equation_unit_count": sum("has_math" in u.flags for u in units), "equation_crop_failure_count": 0, "header_footer_removed_lines": 0, "cross_page_paragraph_count": sum("cross_page" in u.flags for u in units), "heading_candidate_count": 0, "overrides_applied": False, "page_count_conflict": page_count_conflict}, "gates": {"hard": {"status": "failed" if hard else "passed", "failed": hard}, "soft": {"status": "triggered" if soft else "passed", "triggered": soft}}, "agent_ready": ready, "degradation_notice": notice, "page_warnings": warnings or []}
