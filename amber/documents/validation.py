"""Upload validation: extension allow-list, magic bytes, size, safe names."""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from pathlib import Path

from ..config import settings

ALLOWED = {
    ".pdf": [b"%PDF"],
    ".docx": [b"PK\x03\x04"],
    ".xlsx": [b"PK\x03\x04"],
    ".xlsm": [b"PK\x03\x04"],
    ".csv": None,   # text – checked for binary content instead
    ".txt": None,
}


class UploadError(ValueError):
    pass


@dataclass
class ValidatedFile:
    original_name: str
    safe_name: str
    ext: str
    size: int


def safe_filename(name: str) -> str:
    base = Path(name.replace("\\", "/")).name  # strip any path components
    base = re.sub(r"[^A-Za-z0-9._\- ()]+", "_", base).strip(" .")
    return base[:120] or "file"


def validate_upload(filename: str, content: bytes, max_mb: float | None = None) -> ValidatedFile:
    max_mb = settings.max_upload_mb if max_mb is None else max_mb
    if not filename:
        raise UploadError("File name is missing.")
    safe = safe_filename(filename)
    ext = Path(safe).suffix.lower()
    if ext not in ALLOWED:
        raise UploadError(f"'{filename}': unsupported file type '{ext or 'none'}'. "
                          f"Allowed: {', '.join(sorted(ALLOWED))}.")
    size = len(content)
    if size == 0:
        raise UploadError(f"'{filename}' is empty.")
    if size > max_mb * 1024 * 1024:
        raise UploadError(f"'{filename}' is {size / 1048576:.1f} MB – limit is {max_mb:g} MB.")
    sigs = ALLOWED[ext]
    if sigs is not None:
        if not any(content.startswith(s) for s in sigs):
            raise UploadError(f"'{filename}' does not look like a valid {ext} file (content mismatch).")
    else:
        if b"\x00" in content[:4096]:
            raise UploadError(f"'{filename}' appears to be binary, not {ext} text.")
    return ValidatedFile(filename, safe, ext, size)


def storage_name(validated: ValidatedFile) -> str:
    """Unique on-disk name so user-supplied names never control the path."""
    return f"{uuid.uuid4().hex}{validated.ext}"
