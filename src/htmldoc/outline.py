def make_outline(paper_id: str, units: list[dict], root_confidence: float = 1.0) -> dict:
    sections = []
    stack = []
    for unit in units:
        if unit["kind"] != "heading":
            continue
        text = unit["text_normalized"] or ""
        level = 1
        if unit["anchor"]["dom_path"].split("/")[-1].startswith("h"):
            try: level = int(unit["anchor"]["dom_path"].split("/")[-1][1:].split("[")[0])
            except ValueError: pass
        section_id = "sec-" + "-".join(str(level) for _ in [len(sections) + 1])
        section = {"section_id": section_id, "title": text, "level": level, "unit_id": unit["unit_id"], "children": []}
        while stack and stack[-1]["level"] >= level: stack.pop()
        (stack[-1]["children"] if stack else sections).append(section)
        stack.append(section)
        unit["section_id"] = section_id
        unit["section_path"] = [s["title"] for s in stack]
    return {"schema_version": "outline.v1", "paper_id": paper_id, "source": {"sections": sections}, "derived": {"section_count": len(sections)}, "warnings": ["content_root_uncertain"] if root_confidence < 0.75 else []}
