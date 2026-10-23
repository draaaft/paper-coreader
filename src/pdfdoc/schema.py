from dataclasses import asdict, dataclass, field
from typing import Any
import json


def dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=False)


@dataclass
class Span:
    span_id: str
    page: int
    text: str
    bbox: list[float]
    size: float
    font: str | None = None
    upright: bool = True
    source: str = "native"


@dataclass
class Line:
    page: int
    text: str
    bbox: list[float]
    size: float
    chars: list[Span] = field(default_factory=list)
    bold: bool | None = None
    italic: bool | None = None
    column: int = 0
    region: str = "body"
    role: str = "body"
    heading_score: float = 0.0
    order_confidence: float = 1.0


@dataclass
class Unit:
    schema_version: str
    unit_id: str
    kind: str
    section_id: str | None
    section_path: list[str]
    page_range: list[int]
    bbox_list: list[dict[str, Any]]
    text_normalized: str | None
    text_original: str | None
    chars: int
    flags: list[str]
    confidence: float
    provenance: dict[str, Any]
    prev: str | None = None
    next: str | None = None
    label: str | None = None
    asset: str | None = None
    asset_dpi: int | None = None
    caption_unit_id: str | None = None
    mentioned_by: list[str] = field(default_factory=list)


def unit_dict(unit: Unit) -> dict[str, Any]:
    value = asdict(unit)
    if unit.kind not in {"figure", "table", "equation"}:
        for key in ("label", "asset", "asset_dpi", "caption_unit_id", "mentioned_by"):
            value.pop(key, None)
    return value
