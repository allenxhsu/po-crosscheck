"""Save corrected extractions as training data, and export them for LoRA fine-tuning."""
from __future__ import annotations

import json
import random
from datetime import datetime
from pathlib import Path

from . import config
from .extract import DOC_INSTRUCTIONS, SYSTEM, format_pages
from .pdftext import select_pages
from .schemas import SourceDocument


def save_example(doc: SourceDocument, max_chars: int = 24000) -> dict:
    """Append one (document text -> corrected JSON) pair. Returns the running count."""
    if not doc.pages:
        raise ValueError("No source text to pair with the corrections.")
    idx = select_pages(doc.pages, doc.doc_type, max_chars=max_chars)
    record = {
        "doc_type": doc.doc_type,
        "filename": doc.filename,
        "sha256": doc.sha256,
        "saved": datetime.now().isoformat(timespec="seconds"),
        "input": f"{DOC_INSTRUCTIONS[doc.doc_type]}\n\nDocument text:\n{format_pages(doc.pages, idx)}",
        "output": doc.data.model_dump(mode="json"),
    }
    out = config.training_dir()
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"{doc.doc_type}.jsonl"
    # Replace an earlier save of the same file instead of duplicating it.
    rows = []
    if path.exists():
        rows = [r for r in (json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip())
                if r.get("sha256") != doc.sha256]
    rows.append(record)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    return {"path": str(path), "count": len(rows)}


def export_chat_dataset(out_dir: Path, valid_fraction: float = 0.15, seed: int = 7) -> dict:
    """Write train.jsonl / valid.jsonl in the chat format used by mlx-lm, Unsloth and others."""
    rows = []
    for p in sorted(config.training_dir().glob("*.jsonl")):
        rows += [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]
    if not rows:
        raise SystemExit(f"No saved examples in {config.training_dir()}")
    random.Random(seed).shuffle(rows)
    n_valid = max(1, int(len(rows) * valid_fraction)) if len(rows) > 4 else 0
    out_dir.mkdir(parents=True, exist_ok=True)

    def chat(r):
        return {"messages": [{"role": "system", "content": SYSTEM},
                             {"role": "user", "content": r["input"]},
                             {"role": "assistant", "content": json.dumps(r["output"])}]}

    (out_dir / "train.jsonl").write_text("".join(json.dumps(chat(r)) + "\n" for r in rows[n_valid:]), encoding="utf-8")
    (out_dir / "valid.jsonl").write_text("".join(json.dumps(chat(r)) + "\n" for r in rows[:n_valid]), encoding="utf-8")
    return {"train": len(rows) - n_valid, "valid": n_valid, "dir": str(out_dir)}
