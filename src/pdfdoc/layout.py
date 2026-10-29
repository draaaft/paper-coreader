from collections import Counter
from statistics import median
from .schema import Line


def classify_lines(lines_by_page: list[list[Line]], page_sizes: list[tuple[float, float]], params) -> list[Line]:
    all_lines = [line for page in lines_by_page for line in page]
    body_sizes = [line.size for line in all_lines if line.text.strip()]
    typical = median(body_sizes) if body_sizes else 10.0
    for page_lines, (width, height) in zip(lines_by_page, page_sizes):
        bins = [0] * params.column_hist_bins
        column_lines = [line for line in page_lines if line.bbox[2] - line.bbox[0] < width * params.cross_column_width_ratio]
        for line in column_lines:
            start = max(0, min(params.column_hist_bins - 1, int(line.bbox[0] / width * params.column_hist_bins)))
            end = max(start, min(params.column_hist_bins - 1, int(line.bbox[2] / width * params.column_hist_bins)))
            for bucket in range(start, end + 1):
                bins[bucket] += 1
        gutter = None
        run = []
        for index, count in enumerate(bins):
            if count <= max(1, len(page_lines) * params.column_gutter_occupancy_max):
                run.append(index)
            else:
                if len(run) >= params.column_gutter_min_bins:
                    center = sum(run) / len(run) / params.column_hist_bins
                    if 0.3 <= center <= 0.7 and len(run) / params.column_hist_bins >= params.column_gutter_min_width_ratio:
                        gutter = (run[0] / params.column_hist_bins * width, (run[-1] + 1) / params.column_hist_bins * width)
                        break
                run = []
        if gutter is None:
            starts = sorted({round(line.bbox[0], 1) for line in column_lines})
            gaps = [(right - left, left, right) for left, right in zip(starts, starts[1:])]
            candidates = [item for item in gaps if item[0] >= width * 0.15 and width * 0.2 <= (item[1] + item[2]) / 2 <= width * 0.8]
            if candidates:
                _, left, right = max(candidates)
                midpoint = (left + right) / 2
                left_lines = [line for line in column_lines if line.bbox[0] < midpoint]
                right_lines = [line for line in column_lines if line.bbox[0] >= midpoint]
                left_edge = max(line.bbox[2] for line in left_lines)
                right_edge = min(line.bbox[0] for line in right_lines)
                left_count = len(left_lines)
                right_count = len(right_lines)
                if left_count >= 2 and right_count >= 2:
                    gutter = (left_edge, right_edge)
        for line in page_lines:
            if line.bbox[2] - line.bbox[0] >= width * params.cross_column_width_ratio:
                line.column = -1
            elif gutter is None:
                line.column = 0
            elif line.bbox[0] < gutter[0] and line.bbox[2] <= gutter[0]:
                line.column = 0
            elif line.bbox[0] >= gutter[1]:
                line.column = 1
            else:
                line.column = -1
                line.order_confidence -= 0.1
            if line.bbox[3] <= height * params.header_footer_band or line.bbox[1] >= height * (1 - params.header_footer_band):
                line.region = "header" if line.bbox[3] <= height * params.header_footer_band else "footer"
            line.heading_score = heading_score(line, typical)
            if line.text.strip().startswith(("Figure", "Fig.", "Table", "Scheme")):
                line.role = "caption"
            elif math_density(line.text) >= 3 or any(token in (line.chars[0].font or "") for token in ("CMMI", "CMSY", "Symbol", "Math")):
                line.role = "equation"
            elif line.heading_score >= params.heading_threshold_accept:
                line.role = "heading"
            else:
                line.role = "body"
    return [line for page in lines_by_page for line in sorted(page, key=lambda x: (x.page, 0 if x.column < 0 else x.column, x.bbox[1], x.bbox[0])) if line.region == "body"]


def heading_score(line: Line, typical: float) -> float:
    score = 0.0
    text = line.text.strip()
    if any(text.startswith(prefix) for prefix in ("Abstract", "Introduction", "Conclusion", "References")) or (text[:1].isdigit() and "." in text[:4]):
        score += 0.25
    score += min(0.2, max(0.0, line.size / max(typical, 1) - 1) * 0.2)
    if line.bold:
        score += 0.25
    if len(text.split()) < 15 and not text.endswith("."):
        score += 0.15
    if line.text[:1].isupper():
        score += 0.15
    return round(min(1.0, score), 2)


def math_density(text: str) -> int:
    return sum(text.count(symbol) for symbol in "∑∫√±≤≥≈→∂∞αβγδθλμσω")
