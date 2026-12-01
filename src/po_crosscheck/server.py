"""Local web app (standard library only). Listens on 127.0.0.1, so nothing leaves the computer."""
from __future__ import annotations

import base64
import json
import threading
import traceback
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from urllib.parse import urlparse

from . import __version__, runtime
from .config import Settings
from .examples import example_documents
from .feedback import save_example
from .llm import LLMError
from .pdftext import ScannedPDFError
from .report import to_json, to_markdown, to_xlsx
from .schemas import ReviewResult, SourceDocument
from .service import connect, load_document, run_review

STATIC = {"/": ("index.html", "text/html; charset=utf-8"),
          "/app.js": ("app.js", "text/javascript; charset=utf-8"),
          "/style.css": ("style.css", "text/css; charset=utf-8"),
          "/favicon.svg": ("favicon.svg", "image/svg+xml"),
          "/favicon.ico": ("favicon.svg", "image/svg+xml")}
MAX_BODY = 80 * 1024 * 1024

_settings_lock = threading.Lock()
SETTINGS = Settings.load()


def _static(name: str) -> bytes:
    return (resources.files("po_crosscheck") / "web" / name).read_bytes()


class Handler(BaseHTTPRequestHandler):
    server_version = f"po-crosscheck/{__version__}"

    def log_message(self, fmt, *args):  # quieter console
        if "/api/status" not in (args[0] if args else ""):
            super().log_message(fmt, *args)

    # ---- helpers ----------------------------------------------------------------------
    def _send(self, body: bytes, ctype: str, status=HTTPStatus.OK, headers: dict | None = None):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, status=HTTPStatus.OK):
        data = obj if isinstance(obj, (bytes, str)) else json.dumps(obj)
        self._send(data.encode() if isinstance(data, str) else data, "application/json", status)

    def _body(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        if n > MAX_BODY:
            raise ValueError("Upload too large")
        return json.loads(self.rfile.read(n).decode("utf-8") or "{}")

    def _origin_ok(self) -> bool:
        # Block other websites from calling this local API from the browser.
        origin = self.headers.get("Origin")
        if not origin:
            return True
        host = urlparse(origin).hostname
        return host in ("127.0.0.1", "localhost")

    # ---- routes -----------------------------------------------------------------------
    def do_GET(self):
        path = urlparse(self.path).path
        if path in STATIC:
            name, ctype = STATIC[path]
            return self._send(_static(name), ctype)
        if path == "/api/status":
            _, info = connect(SETTINGS)
            return self._json({"version": __version__, "settings": SETTINGS.__dict__, "model": info,
                               "runtime": runtime.status()})
        if path == "/api/example":
            docs = example_documents()
            return self._json({k: v.model_dump(mode="json") for k, v in docs.items()})
        self._json({"error": "not found"}, HTTPStatus.NOT_FOUND)

    def do_POST(self):
        if not self._origin_ok():
            return self._json({"error": "forbidden origin"}, HTTPStatus.FORBIDDEN)
        path = urlparse(self.path).path
        try:
            body = self._body()
            if path == "/api/settings":
                with _settings_lock:
                    SETTINGS.update(body)
                    SETTINGS.save()
                return self._json({"ok": True, "settings": SETTINGS.__dict__})
            if path == "/api/model/download":
                return self._json(runtime.start_download(SETTINGS.model_repo, SETTINGS.model_quant))
            if path == "/api/model/start":
                return self._json(runtime.start_llama_server(context=SETTINGS.context))
            if path == "/api/extract":
                raw = base64.b64decode(body["data_b64"])
                doc = load_document(body["doc_type"], raw, body.get("filename", "document.pdf"), SETTINGS,
                                    use_model=bool(body.get("use_model", True)))
                return self._json(doc.model_dump_json())
            if path == "/api/review":
                docs = {k: SourceDocument.model_validate(v) for k, v in body["documents"].items() if v}
                result = run_review(docs, SETTINGS, use_model=bool(body.get("use_model", True)))
                return self._json(result.model_dump_json())
            if path.startswith("/api/export/"):
                fmt = path.rsplit("/", 1)[-1]
                result = ReviewResult.model_validate(body["result"])
                if fmt == "xlsx":
                    return self._send(to_xlsx(result), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                      headers={"Content-Disposition": 'attachment; filename="po-review.xlsx"'})
                if fmt == "md":
                    return self._send(to_markdown(result).encode(), "text/markdown; charset=utf-8",
                                      headers={"Content-Disposition": 'attachment; filename="po-review.md"'})
                return self._send(to_json(result).encode(), "application/json",
                                  headers={"Content-Disposition": 'attachment; filename="po-review.json"'})
            if path == "/api/feedback":
                doc = SourceDocument.model_validate(body["document"])
                return self._json(save_example(doc, SETTINGS.max_chars))
            self._json({"error": "not found"}, HTTPStatus.NOT_FOUND)
        except ScannedPDFError as exc:
            self._json({"error": str(exc)}, HTTPStatus.UNPROCESSABLE_ENTITY)
        except LLMError as exc:
            self._json({"error": f"Model error: {exc}"}, HTTPStatus.BAD_GATEWAY)
        except Exception as exc:
            traceback.print_exc()
            self._json({"error": f"{type(exc).__name__}: {exc}"}, HTTPStatus.INTERNAL_SERVER_ERROR)


def serve(port: int = 8765, open_browser: bool = True, start_model: bool = True, host: str = "127.0.0.1") -> None:
    httpd = None
    for p in range(port, port + 20):  # pick the next free port if 8765 is busy
        try:
            httpd = ThreadingHTTPServer((host, p), Handler)
            port = p
            break
        except OSError:
            continue
    if httpd is None:
        raise SystemExit(f"No free port between {port} and {port + 19}")
    url = f"http://127.0.0.1:{port}/"
    print(f"PO Crosscheck {__version__} running at {url}  (Ctrl+C to stop)")
    if start_model and SETTINGS.llm_url in ("", "auto") and runtime.detect_server() is None:
        if runtime.find_llama_server() and runtime.gguf_files():
            print("Starting local model server…")
            threading.Thread(target=lambda: print(runtime.start_llama_server(context=SETTINGS.context)["message"]),
                             daemon=True).start()
    if open_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        runtime.stop_llama_server()
        httpd.server_close()
