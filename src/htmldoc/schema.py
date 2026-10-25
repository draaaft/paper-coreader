from dataclasses import asdict, dataclass, field
from typing import Any
import json


def dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


@dataclass
class Unit:
    schema_version: str
    unit_id: str
    kind: str
    section_id: str | None
    section_path: list[str]
    page_range: None
    bbox_list: None
    text_normalized: str | None
    text_original: str | None
    chars: int
    flags: list[str]
    confidence: float
    provenance: dict[str, Any]
    anchor: dict[str, Any]
    prev: str | None = None
    next: str | None = None
    resource_ids: list[str] = field(default_factory=list)
    label: str | None = None
    asset: str | None = None
    asset_dpi: None = None
    caption_unit_id: str | None = None
    mentioned_by: list[str] = field(default_factory=list)
    table: dict[str, Any] | None = None
    latex_source: str | None = None


def unit_dict(unit: Unit | dict[str, Any]) -> dict[str, Any]:
    value = asdict(unit) if isinstance(unit, Unit) else dict(unit)
    return value
