"""Command line. Running with no arguments opens the web app (what double-clicking the .exe does)."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__, config, runtime
from .config import Settings


def _settings(args) -> Settings:
    s = Settings.load()
    if getattr(args, "url", None):
        s.llm_url = args.url
    if getattr(args, "model", None):
        s.model = args.model
    if getattr(args, "profile", None):
        s.profile = args.profile
    return s


def cmd_ui(args):
    from .server import serve

    serve(port=args.port, open_browser=not args.no_browser, start_model=not args.no_model_autostart,
          host=args.host)


def cmd_review(args):
    from .report import to_json, to_markdown, to_xlsx
    from .service import load_document, run_review

    s = _settings(args)
    use_model = not args.no_model
    if use_model:
        from .service import ensure_server
        ensure_server(s)
    docs = {}
    for key in ("po", "so", "quote"):
        path = getattr(args, key)
        if path:
            p = Path(path)
            print(f"Reading {key.upper()}: {p.name}{' (with model)' if use_model else ''}", file=sys.stderr)
            if args.data and Path(args.data).joinpath(f"{key}.json").exists():
                from .schemas import SourceDocument
                docs[key] = SourceDocument.model_validate_json(Path(args.data, f"{key}.json").read_text())
            else:
                docs[key] = load_document(key, p.read_bytes(), p.name, s, use_model=use_model)
            for note in docs[key].extraction_notes:
                print(f"  note: {note}", file=sys.stderr)
    if len(docs) < 2:
        raise SystemExit("Give at least two of --po, --so, --quote")
    result = run_review(docs, s, use_model=use_model)
    out = Path(args.out) if args.out else None
    if out and out.suffix.lower() == ".xlsx":
        out.write_bytes(to_xlsx(result))
    elif out and out.suffix.lower() == ".json":
        out.write_text(to_json(result), encoding="utf-8")
    else:
        md = to_markdown(result)
        if out:
            out.write_text(md, encoding="utf-8")
        else:
            print(md)
    if out:
        print(f"Wrote {out}", file=sys.stderr)
    high = sum(1 for f in result.findings if f.severity == "high")
    return 1 if (args.fail_on_high and high) else 0


def cmd_extract(args):
    from .service import ensure_server, load_document

    p = Path(args.file)
    s = _settings(args)
    ensure_server(s, quiet=True)
    doc = load_document(args.type, p.read_bytes(), p.name, s, use_model=True)
    print(doc.data.model_dump_json(indent=2))


def cmd_demo(args):
    from .examples import example_documents
    from .report import to_markdown
    from .rules import review

    d = example_documents()
    print(to_markdown(review(d["po"], d["so"], d["quote"])))


def cmd_doctor(args):
    from .service import connect, ensure_server

    s = _settings(args)
    print(f"po-crosscheck {__version__} · Python {sys.version.split()[0]} · {sys.platform}")
    print(f"Data folder: {config.home()}")
    rt = runtime.status()
    print(f"llama-server binary: {rt['llama_server'] or 'not found'}")
    print(f"Model files: {', '.join(rt['gguf_files']) or 'none'}")
    ensure_server(s)
    client, info = connect(s)
    if not client:
        print(f"Model server: NOT FOUND — {info['message']}")
        print("Rules-only mode still works. To add a model: install Ollama and run "
              "`ollama pull hf.co/bartowski/Qwen_Qwen3.5-4B-GGUF:Q4_K_M`, or use `download-model`.")
        return 1
    print(f"Model server: {info['server']} at {info['url']} · model {info['model']} · prompt style {info['profile']}")
    from .extract import extract_document

    sample = ("PURCHASE ORDER 4500012345  Date: 03/02/2026\nQuote ref: Q-778-02\n"
              "Line 1  Part AB-100  Widget assembly  Qty 2 EA  Unit 1,250.00  Ext 2,500.00  Due 04/15/2026\n"
              "Subtotal 2,500.00  Tax 0.00  Total 2,500.00\nPayment terms: Net 30")
    print("Running a test extraction…")
    try:
        doc = extract_document(client, "po", [sample])
    except Exception as exc:
        print(f"FAILED: {exc}")
        if client.profile == "nuextract":
            print("Hint: the nuextract prompt style needs llama-server. Try --profile generic.")
        return 1
    d = doc.data
    ok = d.number == "4500012345" and len(d.lines) == 1 and d.lines[0].extended_price == 2500
    print(json.dumps(d.model_dump(exclude_defaults=True), indent=2))
    print("PASS" if ok else "Model answered but got fields wrong — try a larger quant or another model.")
    return 0 if ok else 2


def cmd_selftest(args):
    """Start the web app on a free port, load every page and run the example review."""
    import threading
    import urllib.request
    from http.server import ThreadingHTTPServer

    from .server import Handler

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"

    def get(path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(base + path, data=data, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.read()

    for path in ("/", "/app.js", "/style.css", "/favicon.svg"):
        assert len(get(path)) > 100, path
    docs = json.loads(get("/api/example"))
    res = json.loads(get("/api/review", {"documents": docs, "use_model": False}))
    assert len(res["findings"]) >= 10, res
    assert get("/api/export/xlsx", {"result": res})[:2] == b"PK"
    from .pdftext import read_document  # PDF stack loads in a frozen build
    import pdfplumber  # noqa: F401
    httpd.shutdown()
    print(f"selftest OK: {len(res['findings'])} findings, web app and exports working")
    return 0


def cmd_download(args):
    s = Settings.load()
    repo, quant = args.repo or s.model_repo, args.quant or s.model_quant

    def progress(name, done, total):
        pct = f"{done / total * 100:5.1f}%" if total else ""
        print(f"\r{name}: {done / 1e9:.2f} GB {pct}", end="", file=sys.stderr)

    path = runtime.download_model(repo, quant, progress=progress)
    print(f"\nSaved {path}")


def cmd_export_training(args):
    from .feedback import export_chat_dataset

    print(export_chat_dataset(Path(args.out)))


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="po-crosscheck", description="Offline PO vs SO vs quote review.")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd")

    def model_opts(sp):
        sp.add_argument("--url", help="OpenAI-compatible server URL ending in /v1 (default: auto-detect)")
        sp.add_argument("--model", help="Model name on that server (default: auto)")
        sp.add_argument("--profile", choices=["auto", "generic", "nuextract"])

    ui = sub.add_parser("ui", help="Open the web app (default)")
    ui.add_argument("--port", type=int, default=8765)
    ui.add_argument("--no-browser", action="store_true")
    ui.add_argument("--no-model-autostart", action="store_true")
    ui.add_argument("--host", default="127.0.0.1", help="Bind address (use 0.0.0.0 only inside Docker)")
    ui.set_defaults(func=cmd_ui)

    rv = sub.add_parser("review", help="Review files and write a report")
    rv.add_argument("--po"); rv.add_argument("--so"); rv.add_argument("--quote")
    rv.add_argument("--out", help="report.xlsx | report.md | report.json (default: print Markdown)")
    rv.add_argument("--no-model", action="store_true", help="Rules only; fields must come from --data")
    rv.add_argument("--data", help="Folder with po.json/so.json/quote.json (SourceDocument) to skip extraction")
    rv.add_argument("--fail-on-high", action="store_true", help="Exit code 1 if any high-severity finding")
    model_opts(rv)
    rv.set_defaults(func=cmd_review)

    ex = sub.add_parser("extract", help="Extract one document to JSON")
    ex.add_argument("file"); ex.add_argument("--type", required=True, choices=["po", "so", "quote"])
    model_opts(ex)
    ex.set_defaults(func=cmd_extract)

    sub.add_parser("demo", help="Run the checks on the built-in fictional example").set_defaults(func=cmd_demo)
    sub.add_parser("selftest", help="Verify this installation works (no model needed)").set_defaults(func=cmd_selftest)
    dr = sub.add_parser("doctor", help="Check the model setup with a test extraction")
    model_opts(dr)
    dr.set_defaults(func=cmd_doctor)
    dl = sub.add_parser("download-model", help="Download the default GGUF model into the data folder")
    dl.add_argument("--repo"); dl.add_argument("--quant")
    dl.set_defaults(func=cmd_download)
    et = sub.add_parser("export-training", help="Write saved corrections as train/valid JSONL for LoRA")
    et.add_argument("--out", default="training-export")
    et.set_defaults(func=cmd_export_training)
    return p


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):  # Windows consoles default to a legacy code page
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    args = build_parser().parse_args(argv)
    if not args.cmd:  # double-click / no arguments -> web app
        args = build_parser().parse_args(["ui"])
    rc = args.func(args)
    return rc or 0
