from dataclasses import dataclass
from hashlib import sha256
from html.parser import HTMLParser
from pathlib import Path
import re


@dataclass
class Node:
    tag: str
    attrs: dict[str, str]
    parent: "Node | None" = None
    children: list["Node | str"] = None
    start: int = 0
    end: int = 0

    def __post_init__(self):
        if self.children is None:
            self.children = []

    @property
    def text(self) -> str:
        parts = []
        stack = list(reversed(self.children))
        while stack:
            child = stack.pop()
            if isinstance(child, str):
                parts.append(child)
            else:
                stack.extend(reversed(child.children))
        return "".join(parts)


class TreeParser(HTMLParser):
    void = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("#document", {})
        self.stack = [self.root]
        self.node_order: list[Node] = []

    def handle_starttag(self, tag, attrs):
        node = Node(tag.lower(), {str(k).lower(): (v or "") for k, v in attrs}, self.stack[-1])
        self.stack[-1].children.append(node)
        self.node_order.append(node)
        if node.tag not in self.void:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if self.stack[-1].tag == tag.lower():
            self.stack.pop()

    def handle_endtag(self, tag):
        tag = tag.lower()
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                return

    def handle_data(self, data):
        if data:
            self.stack[-1].children.append(data)


def decode_html(path: Path) -> tuple[str, str, int, bytes]:
    raw = path.read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        encoding = "utf-8-sig"
    else:
        head = raw[:4096].decode("ascii", errors="ignore")
        match = re.search(r"<meta[^>]+charset=[\"']?\s*([\w.-]+)", head, re.I)
        encoding = match.group(1) if match else "utf-8"
    try:
        text = raw.decode(encoding)
        replacements = 0
    except (LookupError, UnicodeDecodeError):
        text = raw.decode(encoding if encoding != "utf-8" else "cp1252", errors="replace")
        replacements = text.count("\ufffd")
    return text, encoding, replacements, raw


def parse(path: Path) -> tuple[Node, dict]:
    text, encoding, replacements, raw = decode_html(path)
    parser = TreeParser()
    parser.feed(text)
    parser.close()
    return parser.root, {"sha256": sha256(raw).hexdigest(), "byte_size": len(raw), "encoding": encoding, "replacements": replacements, "html": text}


def descendants(node: Node):
    stack = [child for child in reversed(node.children) if isinstance(child, Node)]
    while stack:
        current = stack.pop()
        yield current
        stack.extend(child for child in reversed(current.children) if isinstance(child, Node))


def dom_path(node: Node, root: Node) -> str:
    parts = []
    current = node
    while current is not None and current is not root:
        siblings = [c for c in current.parent.children if isinstance(c, Node) and c.tag == current.tag]
        index = siblings.index(current) + 1
        parts.append(f"{current.tag}[{index}]" if len(siblings) > 1 else current.tag)
        current = current.parent
    return "/" + "/".join(reversed(parts))
