"""Find, download and start a local model server — no admin rights needed.

Supported, in the order they are looked for:
  * llama-server already running on :8080 (llama.cpp)
  * Ollama on :11434
  * LM Studio on :1234
  * a llama-server binary this app can start itself (bundled `runtime/` folder or PATH),
    using a .gguf file from the models folder (downloaded on first run).
"""
from __future__ import annotations

import atexit
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path
from typing import Optional

from . import config

KNOWN_SERVERS = [
    ("llama.cpp", "http://127.0.0.1:8080/v1"),
    ("Ollama", "http://127.0.0.1:11434/v1"),
    ("LM Studio", "http://127.0.0.1:1234/v1"),
]
LLAMA_PORT = 8080


def probe(url: str, timeout: float = 1.5) -> Optional[list[str]]:
    """Return the model ids a server lists, or None if nothing answers."""
    try:
        with urllib.request.urlopen(url.rstrip("/") + "/models", timeout=timeout) as r:
            data = json.loads(r.read().decode("utf-8"))
        return [m.get("id", "") for m in data.get("data", [])]
    except Exception:
        return None


def detect_server(preferred: str = "auto") -> Optional[dict]:
    candidates = KNOWN_SERVERS if preferred in ("", "auto") else [("custom", preferred)]
    for name, url in candidates:
        models = probe(url)
        if models is not None:
            return {"name": name, "url": url, "models": models}
    return None


def pick_model(requested: str, available: list[str]) -> str:
    if requested and requested != "auto":
        return requested
    for key in ("nuextract", "qwen"):
        for m in available:
            if key in m.lower() and "embed" not in m.lower():
                return m
    return available[0] if available else "local-model"


# ---- llama-server binary + gguf ------------------------------------------------------------
def _exe(name: str) -> str:
    return name + (".exe" if sys.platform == "win32" else "")


def find_llama_server() -> Optional[Path]:
    env = os.environ.get("LLAMA_SERVER")
    if env and Path(env).exists():
        return Path(env)
    for root in (config.app_dir() / "runtime", config.home() / "runtime"):
        if root.exists():
            hits = sorted(root.rglob(_exe("llama-server")))
            if hits:
                return hits[0]
    found = shutil.which("llama-server")
    return Path(found) if found else None


def gguf_files() -> list[Path]:
    dirs = [config.models_dir(), config.app_dir() / "models"]
    out: list[Path] = []
    for d in dirs:
        if d.exists():
            out += [p for p in d.glob("*.gguf") if "mmproj" not in p.name.lower()]
    return sorted(set(out))


_proc: Optional[subprocess.Popen] = None


def start_llama_server(gguf: Optional[Path] = None, context: int = 32768, port: int = LLAMA_PORT,
                       wait: float = 180) -> dict:
    """Start the bundled/installed llama-server on 127.0.0.1 and wait until it answers."""
    global _proc
    url = f"http://127.0.0.1:{port}/v1"
    if probe(url) is not None:
        return {"ok": True, "url": url, "message": "llama-server already running"}
    binary = find_llama_server()
    if not binary:
        return {"ok": False, "message": "llama-server not found. Install Ollama or llama.cpp, or use the "
                                         "release zip that includes the runtime folder."}
    files = [gguf] if gguf else gguf_files()
    if not files or not files[0]:
        return {"ok": False, "message": "No model file (.gguf) yet. Use 'Download model' first."}
    log = config.home() / "llama-server.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    cmd = [str(binary), "-m", str(files[0]), "--host", "127.0.0.1", "--port", str(port),
           "-c", str(context), "--jinja"]
    flags = 0x08000000 if sys.platform == "win32" else 0  # CREATE_NO_WINDOW
    if sys.platform != "win32":
        try:
            binary.chmod(binary.stat().st_mode | 0o111)
        except OSError:
            pass
    env = dict(os.environ)
    libdir = str(binary.parent)  # prebuilt llama.cpp keeps its shared libraries beside the binary
    for var in ("LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH", "PATH"):
        env[var] = libdir + os.pathsep + env.get(var, "") if env.get(var) else libdir
    _proc = subprocess.Popen(cmd, stdout=open(log, "ab"), stderr=subprocess.STDOUT,
                             cwd=libdir, env=env, creationflags=flags)
    atexit.register(stop_llama_server)
    deadline = time.time() + wait
    while time.time() < deadline:
        if _proc.poll() is not None:
            return {"ok": False, "message": f"llama-server exited (code {_proc.returncode}). See {log}"}
        if probe(url) is not None:
            return {"ok": True, "url": url, "message": f"Started {binary.name} with {files[0].name}"}
        time.sleep(1)
    return {"ok": False, "message": f"llama-server did not answer within {wait:.0f}s. See {log}"}


def stop_llama_server() -> None:
    global _proc
    if _proc and _proc.poll() is None:
        _proc.terminate()
        try:
            _proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            _proc.kill()
    _proc = None


# ---- model download ---------------------------------------------------------------------------
class Download:
    def __init__(self):
        self.state = "idle"  # idle | running | done | error
        self.file = ""
        self.done = 0
        self.total = 0
        self.message = ""
        self._lock = threading.Lock()

    def as_dict(self) -> dict:
        return {"state": self.state, "file": self.file, "done": self.done, "total": self.total,
                "message": self.message}


DOWNLOAD = Download()


def _hf_file(repo: str, quant: str) -> str:
    """Find the .gguf file name for a quant in a Hugging Face repo (no guessing names)."""
    with urllib.request.urlopen(f"https://huggingface.co/api/models/{repo}", timeout=30) as r:
        info = json.loads(r.read().decode("utf-8"))
    names = [s["rfilename"] for s in info.get("siblings", [])]
    ggufs = [n for n in names if n.lower().endswith(".gguf") and "mmproj" not in n.lower()]
    hits = [n for n in ggufs if quant.lower() in n.lower()]
    if not hits:
        raise RuntimeError(f"No {quant} .gguf in {repo}. Available: {', '.join(ggufs[:12])}")
    return sorted(hits, key=len)[0]


def download_model(repo: str, quant: str, dest: Optional[Path] = None, progress=None) -> Path:
    """Download a GGUF from Hugging Face. Resumes partial downloads. Honors HTTPS_PROXY."""
    dest = dest or config.models_dir()
    dest.mkdir(parents=True, exist_ok=True)
    name = _hf_file(repo, quant)
    target = dest / Path(name).name
    if target.exists():
        return target
    part = target.with_suffix(target.suffix + ".part")
    have = part.stat().st_size if part.exists() else 0
    req = urllib.request.Request(f"https://huggingface.co/{repo}/resolve/main/{name}")
    if have:
        req.add_header("Range", f"bytes={have}-")
    with urllib.request.urlopen(req, timeout=60) as r:
        if have and r.status != 206:
            have = 0  # server ignored Range; start over
        total = int(r.headers.get("Content-Length") or 0) + have
        with open(part, "ab" if have else "wb") as f:
            done = have
            while True:
                chunk = r.read(1 << 20)
                if not chunk:
                    break
                f.write(chunk)
                done += len(chunk)
                if progress:
                    progress(target.name, done, total)
    part.replace(target)
    return target


def start_download(repo: str, quant: str) -> dict:
    with DOWNLOAD._lock:
        if DOWNLOAD.state == "running":
            return DOWNLOAD.as_dict()
        DOWNLOAD.state, DOWNLOAD.message, DOWNLOAD.done, DOWNLOAD.total = "running", "", 0, 0

    def progress(name, done, total):
        DOWNLOAD.file, DOWNLOAD.done, DOWNLOAD.total = name, done, total

    def work():
        try:
            path = download_model(repo, quant, progress=progress)
            DOWNLOAD.state, DOWNLOAD.message, DOWNLOAD.file = "done", str(path), path.name
        except Exception as exc:
            DOWNLOAD.state, DOWNLOAD.message = "error", (
                f"{exc}. If your network blocks huggingface.co, download the .gguf on another "
                f"computer and copy it into {config.models_dir()}")

    threading.Thread(target=work, daemon=True).start()
    return DOWNLOAD.as_dict()


def status() -> dict:
    binary = find_llama_server()
    return {
        "llama_server": str(binary) if binary else None,
        "gguf_files": [str(p) for p in gguf_files()],
        "models_dir": str(config.models_dir()),
        "download": DOWNLOAD.as_dict(),
        "started_by_app": bool(_proc and _proc.poll() is None),
    }
