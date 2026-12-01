"""Web API end to end, rules-only (no model)."""
import base64
import json
import threading
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from conftest import make_pdf
from po_crosscheck.server import Handler


@pytest.fixture(scope="module")
def base():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()


def call(base, path, body=None, raw=False, headers=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(base + path, data=data, method="POST" if data else "GET",
                                 headers={"Content-Type": "application/json", **(headers or {})})
    with urllib.request.urlopen(req, timeout=20) as r:
        payload = r.read()
        return payload if raw else json.loads(payload)


def test_pages_and_status(base):
    html = call(base, "/", raw=True)
    assert b"PO Crosscheck" in html
    assert b"function h(" in call(base, "/app.js", raw=True)
    st = call(base, "/api/status")
    assert st["model"]["ok"] is False and "runtime" in st


def test_example_review_and_exports(base):
    docs = call(base, "/api/example")
    res = call(base, "/api/review", {"documents": docs, "use_model": False})
    assert len(res["findings"]) >= 10
    xlsx = call(base, "/api/export/xlsx", {"result": res}, raw=True)
    assert xlsx[:2] == b"PK"
    md = call(base, "/api/export/md", {"result": res}, raw=True).decode()
    assert "Sales tax differs" in md


def test_extract_pdf_without_model(base):
    pdf = make_pdf([["PURCHASE ORDER 4500012345", "Line 1 Widget 2,500.00"], ["Page two terms"]])
    doc = call(base, "/api/extract", {"doc_type": "po", "filename": "po.pdf", "use_model": False,
                                      "data_b64": base64.b64encode(pdf).decode()})
    assert len(doc["pages"]) == 2 and "4500012345" in doc["pages"][0]


def test_feedback_saves_training_example(base):
    pdf = make_pdf([["PURCHASE ORDER 777"]])
    doc = call(base, "/api/extract", {"doc_type": "po", "filename": "po.pdf", "use_model": False,
                                      "data_b64": base64.b64encode(pdf).decode()})
    doc["data"]["number"] = "777"
    r = call(base, "/api/feedback", {"document": doc})
    assert r["count"] == 1
    r = call(base, "/api/feedback", {"document": doc})  # same file again replaces, not duplicates
    assert r["count"] == 1


def test_foreign_origin_blocked(base):
    with pytest.raises(urllib.error.HTTPError) as e:
        call(base, "/api/settings", {"model": "x"}, headers={"Origin": "https://evil.example"})
    assert e.value.code == 403
