import hashlib
import re
from .parse import Node, descendants


def normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def visible(node: Node) -> bool:
    attrs = node.attrs
    style = attrs.get("style", "").replace(" ", "").lower()
    return "hidden" not in attrs and attrs.get("aria-hidden", "").lower() != "true" and "display:none" not in style and "visibility:hidden" not in style


def choose_root(document: Node) -> tuple[Node, float, list[str]]:
    candidates = list(descendants(document))
    scored = []
    positions = {id(node): index for index, node in enumerate(candidates)}
    for node in candidates:
        if node.tag in {"script", "style", "nav", "header", "footer", "aside", "form", "menu"}:
            continue
        text = normalize(node.text)
        if not text:
            continue
        semantic = 3 if node.tag in {"article", "main"} else 0
        semantic += sum(1 for key in ("article", "main", "content", "paper", "fulltext") if key in (node.attrs.get("id", "") + " " + node.attrs.get("class", "")).lower())
        paragraphs = sum(1 for child in descendants(node) if child.tag == "p")
        headings = sum(1 for child in descendants(node) if child.tag in {f"h{i}" for i in range(1, 7)})
        scored.append((semantic * 100 + min(len(text), 100000) + paragraphs * 30 + headings * 50, node, semantic, text))
    body = next((n for n in candidates if n.tag == "body"), document)
    if not scored:
        return body, 0.2, ["content_root_uncertain"]
    _, node, semantic, _ = max(scored, key=lambda item: (item[0], -positions[id(item[1])]))
    confidence = 0.95 if semantic >= 3 else 0.75 if semantic else 0.55
    flags = [] if confidence >= 0.75 else ["content_root_uncertain"]
    return node, confidence, flags


def is_excluded(node: Node) -> bool:
    return node.tag in {"script", "style", "noscript", "template", "nav", "header", "footer", "aside", "form", "menu"} or any(x in (node.attrs.get("class", "") + " " + node.attrs.get("id", "")).lower() for x in ("advert", "cookie", "login", "recommend")) or not visible(node)


def node_id(node: Node, root: Node) -> str:
    from .parse import dom_path
    return "node-" + hashlib.sha256((dom_path(node, root) + "\x00" + normalize(node.text)).encode()).hexdigest()[:12]
