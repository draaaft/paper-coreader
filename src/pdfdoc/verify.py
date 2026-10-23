from pathlib import Path
import json
import re
import unicodedata
from difflib import SequenceMatcher


def normalize_quote(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"-\s*\n\s*", "", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def verify(notes_dir: Path) -> tuple[dict, int]:
    paper_root = notes_dir.parents[1] / notes_dir.name.split("/")[0] if False else None
    evidence_path = notes_dir / "evidence.jsonl"
    manifest_path = notes_dir.parent.parent / "manifest.json"
    if not manifest_path.exists():
        manifest_path = notes_dir.parent / "manifest.json"
    root = manifest_path.parent
    evidence = [json.loads(line) for line in evidence_path.read_text(encoding="utf-8").splitlines() if line] if evidence_path.exists() else []
    rejected = []
    verified = 0
    for item in evidence:
        ok = False
        for unit_id in item.get("unit_ids", []):
            path = root / "units" / f"{unit_id}.json"
            if not path.exists():
                continue
            unit = json.loads(path.read_text(encoding="utf-8"))
            quote = normalize_quote(item.get("quote", ""))
            text = normalize_quote(unit.get("text_normalized") or "")
            if item.get("page") not in unit.get("page_range", []):
                continue
            if len(quote.split()) < 8:
                continue
            if quote in text:
                ok = True
                break
            quote_words = quote.split()
            text_words = text.split()
            best = 0.0
            for start in range(max(1, len(text_words) - len(quote_words) + 1)):
                candidate = " ".join(text_words[start:start + len(quote_words)])
                best = max(best, SequenceMatcher(None, quote, candidate).ratio())
            if best >= 0.85:
                ok = True
                break
        if ok:
            verified += 1
        else:
            rejected.append({"note_id": item.get("note_id"), "reason": "quote_not_found"})
    quality = json.loads((root / "quality.json").read_text(encoding="utf-8"))
    notice = quality.get("degradation_notice")
    reading = (notes_dir / "reading.md").read_text(encoding="utf-8") if (notes_dir / "reading.md").exists() else ""
    notice_present = not notice or notice in reading[:200]
    result = {"total": len(evidence), "verified": verified, "fuzzy": 0, "rejected": rejected, "uncovered_sections": [], "notice_present": notice_present}
    return result, 0 if not rejected and notice_present else 1
