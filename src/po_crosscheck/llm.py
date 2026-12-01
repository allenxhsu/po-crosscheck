"""Minimal client for any OpenAI-compatible local server (Ollama, llama.cpp, LM Studio, vLLM).

Standard library only, so it runs anywhere Python runs. Output is constrained to a JSON
schema when the server supports it, then validated with pydantic.
"""
from __future__ import annotations

import copy
import json
import re
import urllib.error
import urllib.request
from typing import Any, Optional, Type, TypeVar

from pydantic import BaseModel, ValidationError

T = TypeVar("T", bound=BaseModel)


class LLMError(RuntimeError):
    def __init__(self, message: str, status: Optional[int] = None):
        super().__init__(message)
        self.status = status


def flatten_schema(schema: dict) -> dict:
    """Inline $ref/$defs and drop keywords some grammar converters reject."""
    schema = copy.deepcopy(schema)
    defs = schema.pop("$defs", {})

    def walk(node):
        if isinstance(node, dict):
            if "$ref" in node:
                name = node["$ref"].split("/")[-1]
                return walk(copy.deepcopy(defs[name]))
            return {k: walk(v) for k, v in node.items() if k not in ("title", "default")}
        if isinstance(node, list):
            return [walk(v) for v in node]
        return node

    return walk(schema)


_ID_FIELDS = {"number", "revision", "part_number", "line", "quote_ref", "customer_po_ref", "export_class",
              "export_classification", "unit", "currency"}


def nuextract_template(schema: dict, name: str = "") -> Any:
    """Convert a (flattened) JSON schema to a NuExtract-style template."""
    if "anyOf" in schema:
        non_null = [s for s in schema["anyOf"] if s.get("type") != "null"]
        return nuextract_template(non_null[0], name) if non_null else "string"
    if "enum" in schema:
        return list(schema["enum"])
    t = schema.get("type")
    if t == "object":
        return {k: nuextract_template(v, k) for k, v in schema.get("properties", {}).items()}
    if t == "array":
        return [nuextract_template(schema.get("items", {"type": "string"}), name)]
    if t in ("number", "integer"):
        return t
    if t == "boolean":
        return ["true", "false"]
    desc = schema.get("description", "")
    if "YYYY-MM-DD" in desc or name.endswith("date") or name == "valid_until":
        return "date-time"
    return "verbatim-string" if name in _ID_FIELDS else "string"


def extract_json(text: str) -> Any:
    """Pull the JSON object out of a model reply (tolerates <think> blocks and code fences)."""
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S).strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.M)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start >= 0 and end > start:
            return json.loads(text[start : end + 1])
        raise


class LLMClient:
    def __init__(self, base_url: str, model: str, api_key: str = "", timeout: float = 900,
                 profile: str = "auto", kind: str = "auto", num_ctx: int = 16384):
        self.base_url = base_url.rstrip("/")
        if kind == "auto":
            kind = "ollama" if ":11434" in self.base_url else "openai"
        self.kind = kind          # "ollama" uses the native API so the context size can be set
        self.num_ctx = num_ctx
        self.model = model
        self.api_key = api_key
        self.timeout = timeout
        if profile == "auto":
            profile = "nuextract" if "nuextract" in model.lower() else "generic"
        self.profile = profile
        self._format_mode: Optional[str] = None  # learned: json_schema | json_object | none
        self._send_extras = True

    # ---- HTTP -------------------------------------------------------------------------
    def _request(self, method: str, path: str, payload: Optional[dict] = None, timeout=None,
                 root: bool = False) -> dict:
        base = re.sub(r"/v1$", "", self.base_url) if root else self.base_url
        url = f"{base}{path}"
        body = json.dumps(payload).encode() if payload is not None else None
        req = urllib.request.Request(url, data=body, method=method)
        req.add_header("Content-Type", "application/json")
        if self.api_key:
            req.add_header("Authorization", f"Bearer {self.api_key}")
        try:
            with urllib.request.urlopen(req, timeout=timeout or self.timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:500]
            raise LLMError(f"HTTP {exc.code} from {url}: {detail}", exc.code) from exc
        except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
            raise LLMError(f"Cannot reach model server at {self.base_url} ({exc}). "
                           "Is Ollama or llama-server running?") from exc

    def models(self) -> list[str]:
        data = self._request("GET", "/models", timeout=5)
        return [m.get("id", "") for m in data.get("data", [])]

    def health(self) -> dict:
        try:
            available = self.models()
            return {"ok": True, "models": available, "model_listed": self.model in available}
        except LLMError as exc:
            return {"ok": False, "error": str(exc)}

    # ---- chat ---------------------------------------------------------------------------
    def _ollama_chat(self, messages: list[dict], schema: Optional[dict], temperature: float,
                     max_tokens: int) -> str:
        # Ollama's OpenAI endpoint silently truncates prompts to its default context (often 4096 tokens);
        # the native endpoint lets us ask for enough room for a multi-page document.
        payload = {"model": self.model, "messages": messages, "stream": False, "think": False,
                   "options": {"temperature": temperature, "num_ctx": self.num_ctx, "num_predict": max_tokens}}
        if schema is not None:
            payload["format"] = schema
        try:
            data = self._request("POST", "/api/chat", payload, root=True)
        except LLMError as exc:
            if exc.status == 400 and "think" in str(exc).lower():
                payload.pop("think")
                data = self._request("POST", "/api/chat", payload, root=True)
            else:
                raise
        return (data.get("message") or {}).get("content", "")

    def chat(self, messages: list[dict], schema: Optional[dict] = None, name: str = "output",
             temperature: float = 0.1, max_tokens: int = 6000, template_kwargs: Optional[dict] = None) -> str:
        if self.kind == "ollama" and not template_kwargs:
            return self._ollama_chat(messages, schema, temperature, max_tokens)
        base = {"model": self.model, "messages": messages, "temperature": temperature,
                "max_tokens": max_tokens, "stream": False}
        extras = {"chat_template_kwargs": {"enable_thinking": False, **(template_kwargs or {})}}
        modes = [self._format_mode] if self._format_mode else ["json_schema", "json_object", "none"]
        if schema is None:
            modes = ["none"]
        last: Optional[Exception] = None
        for mode in modes:
            payload = dict(base)
            if mode == "json_schema":
                payload["response_format"] = {"type": "json_schema",
                                              "json_schema": {"name": name, "schema": schema}}
            elif mode == "json_object":
                payload["response_format"] = {"type": "json_object"}
            for with_extras in ([True, False] if self._send_extras else [False]):
                if with_extras:
                    payload.update(extras)
                else:
                    payload.pop("chat_template_kwargs", None)
                try:
                    data = self._request("POST", "/chat/completions", payload)
                except LLMError as exc:
                    last = exc
                    if exc.status in (400, 404, 415, 422, 500):
                        continue  # try without extras, then a simpler output mode
                    raise
                if schema is not None:
                    self._format_mode = mode
                self._send_extras = with_extras
                msg = data["choices"][0]["message"]
                return msg.get("content") or msg.get("reasoning_content") or ""
        raise last or LLMError("No response from model")

    def chat_model(self, system: str, user: str, model_cls: Type[T], name: str,
                   temperature: float = 0.1) -> T:
        """Ask for an object of `model_cls`, validate it, retry once with the error if invalid."""
        schema = flatten_schema(model_cls.model_json_schema())
        if self.profile == "nuextract":
            template = json.dumps(nuextract_template(schema), indent=4)
            messages = [{"role": "user", "content": user}]
            text = self.chat(messages, schema=None, name=name, temperature=0.2,
                             template_kwargs={"template": template, "instructions": system})
            return model_cls.model_validate(extract_json(text))

        prompt = (f"{user}\n\nReturn ONLY a JSON object that matches this JSON schema "
                  f"(use null when a value is not printed):\n{json.dumps(schema)}")
        messages = [{"role": "system", "content": system}, {"role": "user", "content": prompt}]
        text = self.chat(messages, schema=schema, name=name, temperature=temperature)
        try:
            return model_cls.model_validate(extract_json(text))
        except (ValidationError, json.JSONDecodeError, ValueError) as exc:
            messages += [{"role": "assistant", "content": text},
                         {"role": "user", "content": f"That output was invalid: {str(exc)[:800]}\n"
                                                     "Return the corrected JSON only."}]
            text = self.chat(messages, schema=schema, name=name, temperature=0.0)
            return model_cls.model_validate(extract_json(text))
