"""File management helpers: safe filenames, temp directories and cleanup."""

import re
import shutil
import tempfile
import uuid
from datetime import datetime
from pathlib import Path


def slugify(text: str, max_length: int = 50) -> str:
    """Turn any title into a safe filename fragment (keeps unicode letters)."""
    text = (text or "presentation").strip().lower()
    text = re.sub(r"[^\w\s-]", "", text, flags=re.UNICODE)
    text = re.sub(r"[\s_-]+", "-", text).strip("-")
    return (text or "presentation")[:max_length]


def unique_filename(title: str, extension: str = ".pptx") -> str:
    """Build a safe, unique, human-readable filename."""
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    unique = uuid.uuid4().hex[:8]
    return f"{slugify(title)}_{stamp}_{unique}{extension}"


def safe_filename(title: str, extension: str = ".pptx") -> str:
    """Slugified title + extension (no timestamp/uuid)."""
    return f"{slugify(title)}{extension}"


def ensure_directories(*paths: Path) -> None:
    """Create every directory (and parents) if missing."""
    for path in paths:
        path.mkdir(parents=True, exist_ok=True)


def create_temp_dir(base_dir: Path | None = None) -> Path:
    """Create a fresh temporary directory for one request/export."""
    if base_dir is not None:
        base_dir.mkdir(parents=True, exist_ok=True)
        path = Path(tempfile.mkdtemp(prefix="slidecraft_", dir=str(base_dir)))
    else:
        path = Path(tempfile.mkdtemp(prefix="slidecraft_"))
    return path


def cleanup_dir(path: Path | str | None) -> None:
    """Delete a temporary directory, ignoring errors."""
    if not path:
        return
    try:
        shutil.rmtree(path, ignore_errors=True)
    except Exception:
        # Cleanup must never crash a response.
        pass


def cleanup_file(path: Path | str | None) -> None:
    """Delete a single temporary file, ignoring errors."""
    if not path:
        return
    try:
        Path(path).unlink(missing_ok=True)
    except Exception:
        pass
