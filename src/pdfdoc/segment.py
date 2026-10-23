import re
import unicodedata
from .schema import Line, Unit


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    return re.sub(r"\s+", " ", text).strip()


def build_units(lines: list[Line], confidence_low: float) -> list[Unit]:
    groups: list[list[Line]] = []
    for line in lines:
        if line.role != "body":
            groups.append([line])
            continue
        if groups and groups[-1][-1].role == "body" and can_merge(groups[-1][-1], line):
            groups[-1].append(line)
        else:
            groups.append([line])
    units = []
    for index, group in enumerate(groups, 1):
        original = "\n".join(line.text for line in group)
        normalized_parts = []
        flags = []
        for line in group:
            if normalized_parts and normalized_parts[-1].endswith("-") and line.text[:1].islower():
                normalized_parts[-1] = normalized_parts[-1][:-1] + line.text
                if "hyphen_joined" not in flags:
                    flags.append("hyphen_joined")
            else:
                normalized_parts.append(line.text)
        normalized = normalize(" ".join(normalized_parts))
        if any(math_symbol in normalized for math_symbol in "∑∫√±≤≥≈→∂∞αβγδθλμσω"):
            flags.append("has_math")
        confidence = max(0.3, min(line.order_confidence for line in group))
        if confidence < confidence_low:
            flags.append("low_confidence")
        kind = {"heading": "heading", "caption": "caption", "equation": "equation"}.get(group[0].role, "paragraph")
        units.append(Unit("unit.v1", f"p-{index:04d}", kind, None, [], [group[0].page, group[-1].page], [{"page_id": f"page-{line.page:04d}", "bbox": line.bbox} for line in group], normalized if kind not in {"figure", "table", "equation"} else None, original if kind not in {"figure", "table", "equation"} else None, len(normalized), flags, round(confidence, 2), {"kind": "native_text", "span_ids": [span.span_id for line in group for span in line.chars], "line_count": len(group)}))
    for index, unit in enumerate(units):
        unit.prev = units[index - 1].unit_id if index else None
        unit.next = units[index + 1].unit_id if index + 1 < len(units) else None
    return units


def can_merge(previous: Line, current: Line) -> bool:
    if previous.page != current.page or previous.column != current.column or previous.region != current.region:
        return False
    # Embedded symbols and superscripts make a line's mean size noisy. The
    # body-role gate is the stronger signal here, so permit proportional size
    # drift while still rejecting title-like jumps.
    if abs(previous.size - current.size) > max(0.5, 0.75 * max(previous.size, current.size)):
        return False
    spacing = current.bbox[1] - previous.bbox[3]
    return spacing <= max(previous.size * 1.8, 14)
