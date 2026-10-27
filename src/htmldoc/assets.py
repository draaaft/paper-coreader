from hashlib import sha256
from pathlib import Path
from urllib.parse import unquote, urlparse
import mimetypes
import os
import shutil
from .parse import Node, descendants, dom_path


def _resource_urls(node: Node) -> list[str]:
    """Returns resource URLs without splitting spaces inside local filenames."""
    urls = []
    if node.tag in {"img", "source", "embed", "object"}:
        for key in ("src", "data"):
            value = node.attrs.get(key, "").strip()
            if value:
                urls.append(value)
        srcset = node.attrs.get("srcset", "").strip()
        if srcset:
            # Select the first candidate. Do not split on spaces: local HTML
            # exports commonly contain spaces in filenames.
            candidate = srcset.split(",", 1)[0].strip()
            if candidate:
                urls.append(candidate.rsplit(" ", 1)[0] if " " in candidate else candidate)
    return urls


def _safe_local_path(url: str, input_dir: Path) -> Path:
    """Resolves a local resource while rejecting traversal and non-file URLs."""
    parsed = urlparse(url)
    if parsed.scheme or parsed.netloc or url.startswith("//"):
        raise ValueError("resource URL is not local")
    relative = unquote(parsed.path)
    source = (input_dir / relative).resolve()
    source.relative_to(input_dir.resolve())
    if source.is_symlink() or not source.is_file():
        raise ValueError("resource is not a regular local file")
    return source


def collect_assets(root: Node, input_dir: Path, assets_dir: Path) -> tuple[list[dict], int, int, list[str]]:
    records, remote, warnings = [], 0, []
    assets_dir.mkdir(parents=True, exist_ok=True)
    index = 0
    for node in descendants(root):
        for url in _resource_urls(node):
            index += 1
            parsed = urlparse(url)
            record = {"resource_id": f"asset-{index:02d}", "original_url": url, "media_type": mimetypes.guess_type(urlparse(url).path)[0], "status": "not_copied", "path": None, "sha256": None, "source_node": None, "source_dom_path": dom_path(node, root)}
            if parsed.scheme or parsed.netloc or url.startswith("//"):
                remote += 1; record["status"] = "remote_resource_unfetched"; warnings.append("remote_resource_unfetched")
            else:
                try:
                    source = _safe_local_path(url, input_dir)
                    digest = sha256(source.read_bytes()).hexdigest()
                    suffix = source.suffix.lower() or ".bin"
                    destination = assets_dir / f"asset-{index:02d}{suffix}"
                    shutil.copyfile(source, destination)
                    record.update(status="copied", path=destination.relative_to(assets_dir.parent).as_posix(), sha256=digest, source_file=source.relative_to(input_dir.resolve()).as_posix())
                except (OSError, ValueError) as exc:
                    record["status"] = "asset_copy_failed"; record["error"] = str(exc); warnings.append("asset_copy_failed")
            records.append(record)
    for node in descendants(root):
        if node.tag == "svg":
            index += 1; data = ("<svg" + "".join(f' {k}="{v}"' for k,v in sorted(node.attrs.items())) + ">" + node.text + "</svg>").encode()
            target = assets_dir / f"asset-{index:02d}.svg"; target.write_bytes(data)
            records.append({"resource_id": f"asset-{index:02d}", "original_url": None, "media_type": "image/svg+xml", "status": "copied", "path": target.relative_to(assets_dir.parent).as_posix(), "sha256": sha256(data).hexdigest(), "source_node": None, "source_dom_path": dom_path(node, root)})
    return records, remote, warnings, []
