import argparse
import json
import logging
import sys
from hashlib import sha256
from pathlib import Path
from .ingest import ingest
from .protocol import load_artifact, read_units
from .verify import verify
from .emit import rebuild


def main() -> int:
    parser = argparse.ArgumentParser(prog="pdfdoc")
    sub = parser.add_subparsers(dest="command", required=True)
    ingest_parser = sub.add_parser("ingest")
    ingest_parser.add_argument("pdf", type=Path)
    ingest_parser.add_argument("--out", type=Path, default=Path("artifacts"))
    ingest_parser.add_argument("--force", action="store_true")
    ingest_parser.add_argument("--debug", action="store_true")
    for name in ("outline", "units", "read", "figure", "doctor", "rebuild"):
        command = sub.add_parser(name)
        command.add_argument("paper_id")
        if name == "read":
            command.add_argument("--budget", type=int)
        if name == "units":
            command.add_argument("--kind")
        if name == "figure":
            command.add_argument("figure_id")
    verify_parser = sub.add_parser("verify")
    verify_parser.add_argument("notes_dir", type=Path)
    args = parser.parse_args()
    logging.basicConfig(level=logging.DEBUG if getattr(args, "debug", False) else logging.INFO)
    try:
        if args.command == "ingest":
            print(ingest(args.pdf, args.out, args.force, args.debug))
            return 0
        if args.command == "verify":
            result, code = verify(args.notes_dir)
            print(json.dumps(result, ensure_ascii=False))
            return code
        if args.command == "rebuild":
            root = Path("artifacts") / args.paper_id
            rebuild(root)
            return 0
        root = Path("artifacts") / args.paper_id
        manifest, units = load_artifact(root)
        source = root / "source.pdf"
        if sha256(source.read_bytes()).hexdigest() != manifest["source"]["sha256"]:
            print("source.pdf hash does not match manifest", file=sys.stderr)
            return 3
        if manifest["agent_ready"] == "quarantine":
            print(json.dumps({"agent_ready": "quarantine", "quality": "quality.json"}))
            return 3
        if args.command == "doctor":
            print((root / "quality.json").read_text(encoding="utf-8"), end="")
        elif args.command == "outline":
            print((root / "outline.json").read_text(encoding="utf-8"), end="")
        elif args.command == "units":
            for unit in units:
                if not args.kind or unit["kind"] == args.kind:
                    print(json.dumps(unit, ensure_ascii=False))
        elif args.command == "read":
            text, _ = read_units(root, [], args.budget)
            print(text)
        elif args.command == "figure":
            figure_path = root / "figures" / f"{args.figure_id}.json"
            if not figure_path.exists():
                return 1
            print(figure_path.read_text(encoding="utf-8"), end="")
        return 0
    except FileNotFoundError as exc:
        print(str(exc).encode("ascii", errors="backslashreplace").decode("ascii"), file=sys.stderr)
        return 3
    except Exception as exc:
        logging.exception("pdfdoc failed")
        print(str(exc).encode("ascii", errors="backslashreplace").decode("ascii"), file=sys.stderr)
        return 4


if __name__ == "__main__":
    raise SystemExit(main())
