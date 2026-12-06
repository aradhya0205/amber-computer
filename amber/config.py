"""Environment-based configuration.

Values come from environment variables, optionally loaded from a `.env`
file in the project root. No secrets are hard-coded.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_dotenv(path: Path) -> None:
    """Minimal .env loader (KEY=VALUE lines). Existing env vars win."""
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


_load_dotenv(ROOT / ".env")


def _bool(name: str, default: bool) -> bool:
    v = os.environ.get(name)
    if v is None:
        return default
    return v.strip().lower() in {"1", "true", "yes", "on"}


@dataclass
class Settings:
    data_dir: Path = field(default_factory=lambda: Path(os.environ.get("AMBER_DATA_DIR", ROOT / "data")))
    max_upload_mb: float = float(os.environ.get("AMBER_MAX_UPLOAD_MB", "20"))
    llm_provider: str = os.environ.get("AMBER_LLM_PROVIDER", "none").lower()  # none | anthropic
    llm_model: str = os.environ.get("AMBER_LLM_MODEL", "claude-opus-5-5")
    anthropic_api_key_present: bool = bool(os.environ.get("ANTHROPIC_API_KEY"))
    ocr_enabled: bool = _bool("AMBER_OCR_ENABLED", True)
    min_text_chars_per_page: int = int(os.environ.get("AMBER_MIN_TEXT_CHARS", "25"))
    host: str = os.environ.get("AMBER_HOST", "0.0.0.0")
    port: int = int(os.environ.get("AMBER_PORT", "8000"))

    @property
    def db_path(self) -> Path:
        return self.data_dir / "amber.db"

    @property
    def upload_dir(self) -> Path:
        return self.data_dir / "uploads"

    @property
    def report_dir(self) -> Path:
        return self.data_dir / "reports"

    def ensure_dirs(self) -> None:
        for p in (self.data_dir, self.upload_dir, self.report_dir):
            p.mkdir(parents=True, exist_ok=True)

    @property
    def llm_enabled(self) -> bool:
        return self.llm_provider == "anthropic" and self.anthropic_api_key_present


settings = Settings()
