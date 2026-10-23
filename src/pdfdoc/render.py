from pathlib import Path
import pypdfium2 as pdfium
from PIL import Image


def render_pages(pdf_path: Path, output: Path, dpi: int) -> list[dict[str, float | int | str]]:
    output.mkdir(parents=True, exist_ok=True)
    doc = pdfium.PdfDocument(str(pdf_path))
    geometries = []
    for index in range(len(doc)):
        page = doc[index]
        width, height = page.get_size()
        bitmap = page.render(scale=dpi / 72)
        image = bitmap.to_pil().convert("RGB")
        image.save(output / f"page-{index + 1:04d}.png", format="PNG")
        geometries.append({"page_id": f"page-{index + 1:04d}", "width_pt": round(width, 2), "height_pt": round(height, 2), "rotate": 0})
    return geometries


def crop_page(pdf_path: Path, page_number: int, bbox: list[float], output: Path, dpi: int) -> None:
    doc = pdfium.PdfDocument(str(pdf_path))
    page = doc[page_number - 1]
    width, height = page.get_size()
    scale = dpi / 72
    bitmap = page.render(scale=scale)
    image = bitmap.to_pil().convert("RGB")
    left, top, right, bottom = [max(0, v) for v in bbox]
    image.crop((int(left * scale), int(top * scale), min(image.width, int(right * scale)), min(image.height, int(bottom * scale)))).save(output, format="PNG")
