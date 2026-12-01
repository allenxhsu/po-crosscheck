"""LLM client against a fake OpenAI-compatible server (no real model needed)."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from po_crosscheck.extract import extract_document
from po_crosscheck.llm import LLMClient, flatten_schema, nuextract_template
from po_crosscheck.schemas import ExtractedDocument

REPLY = {"number": "4500012345", "date": "03/02/2026", "quote_ref": "Q-778-02",
         "lines": [{"line": "1", "part_number": "AB-100", "description": "Widget", "quantity": 2,
                    "unit_price": 1250, "extended_price": 2500, "date": "04/15/2026"}],
         "subtotal": 2500, "total": 2500, "payment_terms": "Net 30", "unexpected_key": 1}


class Fake(BaseHTTPRequestHandler):
    reject_schema = True
    seen = []

    def log_message(self, *a):
        pass

    def _send(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self._send(200, {"data": [{"id": "qwen3.5-4b"}]})

    def do_POST(self):
        req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        Fake.seen.append(req)
        fmt = (req.get("response_format") or {}).get("type")
        if fmt == "json_schema" and Fake.reject_schema:
            return self._send(400, {"error": "json_schema not supported"})
        content = "<think>reading…</think>```json\n" + json.dumps(REPLY) + "\n```"
        self._send(200, {"choices": [{"message": {"role": "assistant", "content": content}}]})


@pytest.fixture()
def fake_server():
    Fake.seen = []
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}/v1"
    httpd.shutdown()


def test_falls_back_from_json_schema_and_validates(fake_server):
    Fake.reject_schema = True
    client = LLMClient(fake_server, "qwen3.5-4b")
    doc = extract_document(client, "po", ["PURCHASE ORDER 4500012345 ..."])
    assert doc.data.number == "4500012345"
    assert doc.data.date == "2026-03-02"            # normalized by postprocess
    assert doc.data.lines[0].date == "2026-04-15"
    assert client._format_mode == "json_object"
    assert Fake.seen[0]["response_format"]["type"] == "json_schema"


def test_uses_json_schema_when_supported(fake_server):
    Fake.reject_schema = False
    client = LLMClient(fake_server, "qwen3.5-4b")
    client.chat_model("sys", "user", ExtractedDocument, "x")
    sent = Fake.seen[-1]
    assert sent["response_format"]["type"] == "json_schema"
    assert "$defs" not in json.dumps(sent["response_format"])  # refs inlined for grammar converters
    assert sent["chat_template_kwargs"]["enable_thinking"] is False


def test_nuextract_profile_sends_template(fake_server):
    client = LLMClient(fake_server, "NuExtract3-Q4_K_M.gguf")
    assert client.profile == "nuextract"
    client.chat_model("instructions here", "doc text", ExtractedDocument, "x")
    kw = Fake.seen[-1]["chat_template_kwargs"]
    tpl = json.loads(kw["template"])
    assert tpl["number"] == "verbatim-string" and tpl["date"] == "date-time"
    assert tpl["lines"][0]["extended_price"] == "number"
    assert kw["instructions"] == "instructions here"


def test_flatten_schema_has_no_refs():
    s = flatten_schema(ExtractedDocument.model_json_schema())
    assert "$ref" not in json.dumps(s) and "title" not in s
    assert nuextract_template(s)["payment_milestones"][0]["percent"] == "number"


def test_doctor_cli_passes_with_working_model(fake_server, capsys):
    from po_crosscheck.cli import main

    Fake.reject_schema = False
    rc = main(["doctor", "--url", fake_server])
    out = capsys.readouterr().out
    assert rc == 0 and "PASS" in out


def test_selftest_cli(capsys):
    from po_crosscheck.cli import main

    assert main(["selftest"]) == 0
    assert "selftest OK" in capsys.readouterr().out


class FakeOllama(BaseHTTPRequestHandler):
    seen = []

    def log_message(self, *a):
        pass

    def do_POST(self):
        req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        FakeOllama.seen.append((self.path, req))
        body = json.dumps({"message": {"role": "assistant", "content": json.dumps(REPLY)}}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def test_ollama_native_api_sets_context():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), FakeOllama)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        client = LLMClient(f"http://127.0.0.1:{httpd.server_address[1]}/v1", "qwen", kind="ollama", num_ctx=16384)
        doc = extract_document(client, "po", ["PO text"])
        path, req = FakeOllama.seen[-1]
        assert path == "/api/chat"
        assert req["options"]["num_ctx"] == 16384 and req["think"] is False
        assert req["format"]["type"] == "object"
        assert doc.data.number == "4500012345"
    finally:
        httpd.shutdown()
