"""Small shared helpers used across the SlideCraft AI codebase."""

from datetime import datetime


def clamp(value: int, low: int, high: int) -> int:
    """Restrict *value* to the inclusive range [low, high]."""
    return max(low, min(high, value))


def today_string() -> str:
    """Human-readable date used on title slides."""
    return datetime.now().strftime("%B %d, %Y")


def dedupe(items: list[str]) -> list[str]:
    """Remove duplicates while preserving order (case-insensitive)."""
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        key = item.strip().lower()
        if key and key not in seen:
            seen.add(key)
            result.append(item.strip())
    return result


def truncate(text: str, limit: int, marker: str = "...") -> str:
    """Trim a string to *limit* characters, appending a marker if cut."""
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    return text[: limit - len(marker)].rstrip() + marker


def word_count(text: str) -> int:
    """Count words in a text (used for content quality hints)."""
    return len((text or "").split())
