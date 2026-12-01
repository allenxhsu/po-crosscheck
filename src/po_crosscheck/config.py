"""Settings and file locations. Works the same on Windows, macOS and Linux."""
from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

APP = "po-crosscheck"


def app_dir() -> Path:
    """Folder of the running program (the .exe folder when frozen, else the repo root)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


def _writable(p: Path) -> bool:
    try:
        p.mkdir(parents=True, exist_ok=True)
        probe = p / ".write-test"
        probe.write_text("ok")
        probe.unlink()
        return True
    except OSError:
        return False


def home() -> Path:
    """Where models, settings and training data live.

    1. $PO_CROSSCHECK_HOME if set.
    2. "Portable mode": a `data` folder next to the program, if it exists or can be created
       there (so a downloaded zip keeps everything inside its own folder).
    3. The per-user data folder for this OS.
    """
    env = os.environ.get("PO_CROSSCHECK_HOME")
    if env:
        return Path(env).expanduser()
    portable = app_dir() / "data"
    if portable.exists() or (getattr(sys, "frozen", False) and _writable(portable)):
        return portable
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / APP


def models_dir() -> Path:
    return home() / "models"


def training_dir() -> Path:
    return home() / "training-data"


DEFAULT_MODEL_REPO = "bartowski/Qwen_Qwen3.5-4B-GGUF"
DEFAULT_QUANT = "Q4_K_M"


@dataclass
class Settings:
    llm_url: str = "auto"          # "auto" = find Ollama / llama-server / LM Studio on this computer
    model: str = "auto"            # "auto" = first model the server lists
    profile: str = "auto"          # generic | nuextract | auto
    api_key: str = ""
    max_chars: int = 24000         # how much document text the model reads per document
    context: int = 32768           # context size when this app starts llama-server itself
    model_repo: str = DEFAULT_MODEL_REPO
    model_quant: str = DEFAULT_QUANT
    use_model_for_terms: bool = True
    extra: dict = field(default_factory=dict)

    @classmethod
    def path(cls) -> Path:
        return home() / "settings.json"

    @classmethod
    def load(cls) -> "Settings":
        s = cls()
        try:
            data = json.loads(cls.path().read_text(encoding="utf-8"))
            for k, v in data.items():
                if hasattr(s, k):
                    setattr(s, k, v)
        except (OSError, ValueError):
            pass
        # Environment variables win (handy for Docker and IT-managed installs).
        s.llm_url = os.environ.get("PO_CROSSCHECK_LLM_URL", s.llm_url)
        s.model = os.environ.get("PO_CROSSCHECK_MODEL", s.model)
        s.api_key = os.environ.get("PO_CROSSCHECK_API_KEY", s.api_key)
        return s

    def save(self) -> None:
        p = self.path()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")

    def update(self, data: dict) -> None:
        for k, v in data.items():
            if not hasattr(self, k) or k == "extra":
                continue
            cur = getattr(self, k)
            if isinstance(cur, bool):
                v = v if isinstance(v, bool) else str(v).lower() in ("1", "true", "yes", "on")
            elif isinstance(cur, int):
                v = int(v)
            else:
                v = str(v).strip()
            setattr(self, k, v)
