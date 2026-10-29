from pathlib import Path
import pdfplumber
from .schema import Line, Span


def extract_pages(pdf_path: Path) -> tuple[list[list[Span]], list[list[dict]]]:
    pages: list[list[Span]] = []
    objects: list[list[dict]] = []
    with pdfplumber.open(str(pdf_path)) as pdf:
        for page_number, page in enumerate(pdf.pages, 1):
            chars = sorted(page.chars, key=lambda c: (c.get("top", 0), c.get("x0", 0)))
            spans = []
            for seq, char in enumerate(chars, 1):
                spans.append(Span(f"span-{page_number:04d}-{seq:04d}", page_number, char.get("text", ""), [round(float(char["x0"]), 2), round(float(char["top"]), 2), round(float(char["x1"]), 2), round(float(char["bottom"]), 2)], round(float(char.get("size", 0)), 2), char.get("fontname"), bool(char.get("upright", True))))
            pages.append(spans)
            page_objects = []
            for key in ("images", "lines", "rects", "curves"):
                for obj in getattr(page, key, []):
                    if all(k in obj for k in ("x0", "top", "x1", "bottom")):
                        page_objects.append({"kind": key[:-1], "bbox": [float(obj["x0"]), float(obj["top"]), float(obj["x1"]), float(obj["bottom"])], "page": page_number})
            objects.append(page_objects)
    return pages, objects


def group_lines(spans: list[Span], overlap_min: float, word_space_em: float) -> list[Line]:
    lines: list[list[Span]] = []
    for span in spans:
        target = None
        for candidate in lines:
            representative = candidate[0]
            overlap = max(0.0, min(span.bbox[3], representative.bbox[3]) - max(span.bbox[1], representative.bbox[1]))
            minimum = min(span.bbox[3] - span.bbox[1], representative.bbox[3] - representative.bbox[1]) or 1
            if overlap / minimum >= overlap_min:
                target = candidate
                break
        if target is None:
            lines.append([span])
        else:
            target.append(span)
    result = []
    for group in sorted(lines, key=lambda g: (g[0].bbox[1], g[0].bbox[0])):
        group.sort(key=lambda s: s.bbox[0])
        segments = [[]]
        for span in group:
            if segments[-1] and span.bbox[0] - segments[-1][-1].bbox[2] > max(10.0, word_space_em * span.size):
                segments.append([])
            segments[-1].append(span)
        for group in segments:
            result.append(_make_line(group, word_space_em))
    return result


def _make_line(group: list[Span], word_space_em: float) -> Line:
        text = ""
        for index, span in enumerate(group):
            if index and span.bbox[0] - group[index - 1].bbox[2] > word_space_em * span.size:
                text += " "
            text += span.text
        bbox = [min(s.bbox[0] for s in group), min(s.bbox[1] for s in group), max(s.bbox[2] for s in group), max(s.bbox[3] for s in group)]
        fonts = [s.font or "" for s in group]
        return Line(group[0].page, text, [round(v, 2) for v in bbox], round(sum(s.size for s in group) / len(group), 2), group, any("bold" in f.lower() for f in fonts), any("italic" in f.lower() for f in fonts))
