from hashlib import sha256
from pathlib import Path
from urllib.parse import unquote, urlparse
import mimetypes
import os
import shutil
from .clean import is_excluded
from .parse import Node, descendants


def collect_assets(root: Node, input_dir: Path, assets_dir: Path) -> tuple[list[dict], int, int, list[str]]:
    records, remote, warnings = [], 0, []
    assets_dir.mkdir(parents=True, exist_ok=True)
    index = 0
    for node in descendants(root):
        urls = []
        if node.tag in {"img", "source", "embed", "object"}:
            for key in ("src", "data", "srcset"):
                if node.attrs.get(key): urls.append(node.attrs[key].split(",")[0].strip().split(" ")[0])
        elif node.tag == "svg":
            urls = []
        for url in urls:
            index += 1
            parsed = urlparse(url)
            record = {"resource_id": f"asset-{index:02d}", "original_url": url, "media_type": mimetypes.guess_type(url)[0], "status": "not_copied", "path": None, "sha256": None, "source_node": None}
            if parsed.scheme or url.startswith("//"):
                remote += 1; record["status"] = "remote_resource_unfetched"; warnings.append("remote_resource_unfetched")
            else:
                source = (input_dir / unquote(parsed.path)).resolve()
                try:
                    source.relative_to(input_dir.resolve())
                    if not source.is_file() or source.is_symlink(): raise ValueError("resource is not a regular local file")
                    digest = sha256(source.read_bytes()).hexdigest()
                    suffix = source.suffix.lower() or ".bin"
                    destination = assets_dir / f"asset-{index:02d}{suffix}"
                    shutil.copyfile(source, destination)
                    record.update(status="copied", path=destination.relative_to(assets_dir.parent).as_posix(), sha256=digest)
                except (OSError, ValueError) as exc:
                    record["status"] = "asset_copy_failed"; record["error"] = str(exc); warnings.append("asset_copy_failed")
            records.append(record)
    for node in descendants(root):
        if node.tag == "svg":
            index += 1; data = ("<svg" + "".join(f' {k}="{v}"' for k,v in sorted(node.attrs.items())) + ">" + node.text + "</svg>").encode()
            target = assets_dir / f"asset-{index:02d}.svg"; target.write_bytes(data)
            records.append({"resource_id": f"asset-{index:02d}", "original_url": None, "media_type": "image/svg+xml", "status": "copied", "path": target.relative_to(assets_dir.parent).as_posix(), "sha256": sha256(data).hexdigest(), "source_node": None})
    return records, remote, warnings, []
