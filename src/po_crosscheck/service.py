"""Glue used by both the web UI and the command line."""
from __future__ import annotations

from typing import Optional

from . import runtime
from .config import Settings
from .extract import compare_clause, extract_document
from .llm import LLMClient
from .pdftext import read_document
from .rules import review
from .schemas import ReviewResult, SourceDocument


def ensure_server(settings: Settings, quiet: bool = False) -> None:
    """If nothing is running but a llama-server binary and a .gguf are available, start them."""
    if settings.llm_url not in ("", "auto") or runtime.detect_server() is not None:
        return
    if runtime.find_llama_server() and runtime.gguf_files():
        if not quiet:
            print("Starting local llama-server…", flush=True)
        r = runtime.start_llama_server(context=settings.context)
        if not quiet:
            print(r["message"], flush=True)


def connect(settings: Settings) -> tuple[Optional[LLMClient], dict]:
    """Find a model server and return a client, or (None, info) if none is running."""
    srv = runtime.detect_server(settings.llm_url)
    if not srv:
        where = "Ollama, llama-server or LM Studio" if settings.llm_url in ("", "auto") else settings.llm_url
        return None, {"ok": False, "message": f"No model server found ({where})."}
    model = runtime.pick_model(settings.model, srv["models"])
    display = model.replace("\\", "/").rsplit("/", 1)[-1]  # llama-server lists the .gguf path
    client = LLMClient(srv["url"], model, settings.api_key, profile=settings.profile,
                       kind="ollama" if srv["name"] == "Ollama" else "auto",
                       num_ctx=min(settings.context, 32768))
    return client, {"ok": True, "server": srv["name"], "url": srv["url"], "model": display,
                    "models": srv["models"], "profile": client.profile}


def load_document(doc_type: str, data: bytes, filename: str, settings: Settings,
                  use_model: bool = True) -> SourceDocument:
    pages, sha = read_document(data, filename)
    if use_model:
        client, info = connect(settings)
        if client is None:
            doc = SourceDocument(doc_type=doc_type, filename=filename, sha256=sha, pages=pages)
            doc.extraction_notes.append(info["message"] + " Fill in the fields by hand, or start a model.")
            return doc
        return extract_document(client, doc_type, pages, filename, sha, max_chars=settings.max_chars)
    return SourceDocument(doc_type=doc_type, filename=filename, sha256=sha, pages=pages)


def run_review(docs: dict[str, SourceDocument], settings: Settings, use_model: bool = True) -> ReviewResult:
    comparer, model_name = None, None
    if use_model and settings.use_model_for_terms:
        client, info = connect(settings)
        if client is not None:
            model_name = info["model"]

            def comparer(topic, a_label, a_text, b_label, b_text):
                return compare_clause(client, topic, a_label, a_text, b_label, b_text)

    return review(docs.get("po"), docs.get("so"), docs.get("quote"), comparer, model_name)
