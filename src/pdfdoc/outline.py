from dataclasses import asdict
import re


def make_outline(paper_id: str, units) -> dict:
    sections = []
    stack = []
    for unit in units:
        if unit.kind != "heading":
            continue
        match = re.match(r"^\s*(\d+(?:\.\d+)*)\s+", unit.text_normalized or "")
        level = len(match.group(1).split(".")) if match else 1
        section_id = "sec-" + (match.group(1).replace(".", "-") if match else "u-" + unit.unit_id[2:])
        while stack and stack[-1]["level"] >= level:
            stack.pop()
        parent = stack[-1]["section_id"] if stack else None
        entry = {"section_id": section_id, "level": level, "title": unit.text_normalized, "unit_id": unit.unit_id, "page_id": unit.bbox_list[0]["page_id"], "bbox": unit.bbox_list[0]["bbox"], "unit_count": 0, "children": [], "confidence": unit.confidence, "evidence": ["numbering"] if match else ["font_ratio"]}
        if parent:
            next(item for item in sections if item["section_id"] == parent)["children"].append(section_id)
        sections.append(entry)
        stack.append(entry)
        unit.section_id = section_id
    for unit in units:
        for section in reversed(sections):
            if section["unit_id"] == unit.unit_id:
                break
            if section["unit_id"] < unit.unit_id:
                unit.section_id = section["section_id"]
                section["unit_count"] += 1
                break
    return {"schema_version": "outline.v1", "paper_id": paper_id, "front_matter": {"title_unit_id": units[0].unit_id if units else None, "authors_unit_id": None, "abstract_unit_ids": [], "keywords_unit_id": None}, "sections": sections, "back_matter": {"acknowledgements_unit_id": None, "references_section_id": None, "reference_entry_unit_ids": []}, "warnings": []}
