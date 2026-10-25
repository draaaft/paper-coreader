from dataclasses import asdict, dataclass, field
import hashlib
import json


@dataclass(frozen=True)
class Params:
    excluded_tags: tuple[str, ...] = ("script", "style", "noscript", "template", "nav", "header", "footer", "aside", "form", "menu")
    block_tags: tuple[str, ...] = ("h1", "h2", "h3", "h4", "h5", "h6", "p", "li", "blockquote", "pre", "figure", "table", "math", "section", "abstract", "ref-list", "ref", "figcaption", "caption")
    root_min_chars: int = 80
    low_confidence: float = 0.5
    max_text_preview: int = 160
    tool_version: str = "html-pipeline-v1"

    def hash(self) -> str:
        value = json.dumps(asdict(self), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(value.encode()).hexdigest()
