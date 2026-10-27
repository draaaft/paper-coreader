from hashlib import sha256
from .clean import is_excluded, node_id, normalize
from .parse import Node, descendants, dom_path


BLOCK_KINDS = {"p": "paragraph", "h1": "heading", "h2": "heading", "h3": "heading", "h4": "heading", "h5": "heading", "h6": "heading", "blockquote": "blockquote", "pre": "code", "li": "list_item", "figure": "figure", "table": "table", "math": "equation", "ref": "reference_entry"}


def _outer(node: Node) -> str:
    attrs = "".join(f' {k}="{v}"' for k, v in sorted(node.attrs.items()))
    return f"<{node.tag}{attrs}>{node.text}</{node.tag}>"


def build_units(root: Node) -> tuple[list[dict], list[str]]:
    nodes = []
    seen = set()
    for node in descendants(root):
        if is_excluded(node) or node.tag not in BLOCK_KINDS:
            continue
        if any(isinstance(parent, Node) and parent.tag in BLOCK_KINDS for parent in _parents(node)):
            continue
        text = normalize(node.text)
        if not text and node.tag not in {"figure", "table", "math"}:
            continue
        nodes.append(node)
    units = []
    for index, node in enumerate(nodes, 1):
        kind = BLOCK_KINDS[node.tag]
        original = node.text.strip()
        normalized = normalize(original)
        anchor_path = dom_path(node, root)
        anchor = {"source_file": "source.html", "dom_path": anchor_path, "node_id": node_id(node, root), "text_sha256": sha256(original.encode()).hexdigest(), "outer_html_sha256": sha256(_outer(node).encode()).hexdigest()}
        flags = ["has_dom_anchor"]
        if node.tag == "math": flags.append("has_mathml")
        if node.tag == "table" and any(n.tag in {"img", "svg"} for n in descendants(node)): flags.append("table_image_or_mixed")
        unit = {"schema_version": "html-unit.v1", "unit_id": f"p-{index:04d}", "kind": kind, "section_id": None, "section_path": [], "page_range": None, "bbox_list": None, "text_normalized": normalized or None, "text_original": original or None, "chars": len(normalized), "flags": flags, "confidence": 1.0, "provenance": {"kind": "html_text", "source_nodes": [anchor["node_id"]], "source_file": "source.html", "text_content_mode": "dom_text"}, "anchor": anchor, "prev": f"p-{index-1:04d}" if index > 1 else None, "next": None, "resource_ids": []}
        if kind == "figure":
            unit["asset"] = None
            unit["label"] = None
        units.append(unit)
    for i, unit in enumerate(units[:-1]): unit["next"] = units[i + 1]["unit_id"]
    return units, []


def _parents(node):
    current = node.parent
    while current:
        yield current
        current = current.parent
