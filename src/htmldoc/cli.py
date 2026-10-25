import argparse
import json
from pathlib import Path
from .ingest import ingest
from .protocol import load_artifact, read_units
from .emit import rebuild
from .verify import verify


def main() -> int:
    parser = argparse.ArgumentParser(prog="htmldoc")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("ingest"); p.add_argument("html", type=Path); p.add_argument("--out", type=Path, default=Path("artifacts")); p.add_argument("--force", action="store_true")
    for name in ("doctor", "outline", "units", "read", "rebuild"):
        p = sub.add_parser(name); p.add_argument("paper_id")
        if name == "units": p.add_argument("--kind")
        if name == "read": p.add_argument("--budget", type=int); p.add_argument("--units")
    p = sub.add_parser("verify"); p.add_argument("notes_dir", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "ingest": print(ingest(args.html, args.out, args.force)); return 0
        if args.command == "verify":
            result, code = verify(args.notes_dir); print(json.dumps(result, ensure_ascii=False)); return code
        root = Path("artifacts") / args.paper_id
        if args.command == "rebuild": rebuild(root); return 0
        manifest, units = load_artifact(root)
        if args.command == "doctor": print((root / "quality.json").read_text(encoding="utf-8"), end="")
        elif args.command == "outline": print((root / "outline.json").read_text(encoding="utf-8"), end="")
        elif args.command == "units":
            for unit in units:
                if not args.kind or unit["kind"] == args.kind: print(json.dumps(unit, ensure_ascii=False))
        elif args.command == "read": print(read_units(root, args.units.split(",") if args.units else [], args.budget)[0])
        return 0
    except Exception as exc:
        print(str(exc)); return 4


if __name__ == "__main__": raise SystemExit(main())
