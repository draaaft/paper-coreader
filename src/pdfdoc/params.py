from dataclasses import asdict, dataclass
import hashlib
import json


@dataclass(frozen=True)
class Params:
    render_dpi: int = 150
    crop_dpi: int = 200
    profile_sample_pages: int = 5
    profile_native_chars_per_page: int = 500
    profile_image_only_chars_per_page: int = 40
    line_y_overlap_min: float = 0.5
    word_space_em: float = 0.3
    column_hist_bins: int = 64
    column_gutter_min_bins: int = 1
    column_gutter_min_width_ratio: float = 0.015
    column_gutter_occupancy_max: float = 0.05
    cross_column_width_ratio: float = 0.8
    header_footer_band: float = 0.08
    header_footer_repeat_min: float = 0.6
    header_footer_size_delta_pt: float = 1.5
    merge_size_delta_pt: float = 0.5
    line_spacing_max_factor: float = 1.3
    indent_min_em: float = 0.5
    fill_line_tolerance_em: float = 1.5
    heading_threshold_accept: float = 0.8
    heading_threshold_candidate: float = 0.5
    heading_candidate_count_max: int = 2
    figure_pad_pt: float = 4.0
    figure_merge_gap_pt: float = 12.0
    vector_cluster_min_objects: int = 5
    vector_cluster_min_area_ratio: float = 0.04
    blank_region_min_height_pt: float = 60.0
    caption_vertical_max_ratio: float = 0.15
    caption_horizontal_overlap_min: float = 0.5
    min_chars_per_page: int = 40
    min_total_chars: int = 500
    confidence_low: float = 0.6
    suspicious_chars_min: int = 120
    suspicious_chars_max: int = 3000
    tokens_per_char: float = 0.25
    garble_ratio_soft: float = 0.005
    caption_link_rate_soft: float = 0.7
    page_order_confidence_soft: float = 0.75

    def hash(self) -> str:
        payload = json.dumps(asdict(self), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(payload.encode()).hexdigest()
