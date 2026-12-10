"""Presentation outline validation for SlideCraft AI.

This module owns the presentation data model (plain dataclasses - easy to
read for beginners, no hidden magic) and every rule used to validate:

* generation settings coming from the UI,
* AI-generated outlines,
* user-edited outlines before PowerPoint export.

It is the "equivalent of Pydantic" the assignment asks for: explicit,
deterministic validation with clear error messages.
"""

from dataclasses import dataclass, field

from src.ai.response_parser import (
    ALLOWED_SLIDE_TYPES,
    MAX_BULLETS_PER_SLIDE,
    normalize_slide_type,
)

# ---------------------------------------------------------------------------
# Limits
# ---------------------------------------------------------------------------

TOPIC_MIN_LENGTH = 3
TOPIC_MAX_LENGTH = 300
DESCRIPTION_MAX_LENGTH = 500
TITLE_MIN_LENGTH = 1
BULLET_MAX_LENGTH = 200


@dataclass
class Slide:
    """One slide of a presentation."""

    slide_number: int
    type: str
    title: str
    subtitle: str = ""
    bullet_points: list[str] = field(default_factory=list)
    speaker_notes: str = ""

    def to_dict(self) -> dict:
        return {
            "slide_number": self.slide_number,
            "type": self.type,
            "title": self.title,
            "subtitle": self.subtitle,
            "bullet_points": list(self.bullet_points),
            "speaker_notes": self.speaker_notes,
        }

    @classmethod
    def from_dict(cls, data: dict, number: int | None = None) -> "Slide":
        """Build a Slide from a dict, coercing types defensively."""
        if not isinstance(data, dict):
            raise ValueError("a slide must be an object")
        raw_number = data.get("slide_number", number)
        try:
            slide_number = int(raw_number) if raw_number is not None else number
        except (TypeError, ValueError):
            slide_number = number
        slide_number = slide_number if slide_number else number or 1

        bullets = data.get("bullet_points", [])
        if isinstance(bullets, str):
            bullets = [line.strip() for line in bullets.splitlines()
                       if line.strip()]
        if not isinstance(bullets, list):
            bullets = []
        bullets = [str(b).strip()[:BULLET_MAX_LENGTH]
                   for b in bullets if str(b).strip()]

        slide_type = normalize_slide_type(str(data.get("type", "content")))
        title = str(data.get("title", "") or "").strip()
        if not title:
            title = f"Slide {slide_number}"

        return cls(
            slide_number=slide_number,
            type=slide_type,
            title=title[:90],
            subtitle=str(data.get("subtitle", "") or "").strip()[:160],
            bullet_points=bullets,
            speaker_notes=str(data.get("speaker_notes", "") or "").strip()[:500],
        )


@dataclass
class PresentationData:
    """A whole presentation (deck)."""

    title: str
    topic: str = ""
    subtitle: str = ""
    audience: str = ""
    tone: str = ""
    language: str = "English"
    theme: str = "modern_corporate"
    author: str = ""
    slides: list[Slide] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def slide_count(self) -> int:
        return len(self.slides)

    def to_dict(self) -> dict:
        return {
            "title": self.title,
            "topic": self.topic,
            "subtitle": self.subtitle,
            "audience": self.audience,
            "tone": self.tone,
            "language": self.language,
            "theme": self.theme,
            "author": self.author,
            "slides": [s.to_dict() for s in self.slides],
            "warnings": list(self.warnings),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "PresentationData":
        """Build a PresentationData from a dict (raises ValueError on fatal
        structural problems)."""
        if not isinstance(data, dict):
            raise ValueError("presentation must be a JSON object")
        title = str(data.get("title", "") or "").strip()
        if not title:
            raise ValueError("presentation title must not be empty")

        slides_raw = data.get("slides", [])
        if not isinstance(slides_raw, list) or not slides_raw:
            raise ValueError("presentation must contain at least one slide")

        slides = []
        for number, raw in enumerate(slides_raw, start=1):
            try:
                slides.append(Slide.from_dict(raw, number=number))
            except ValueError as exc:
                raise ValueError(f"slide {number}: {exc}")

        presentation = cls(
            title=title[:120],
            topic=str(data.get("topic", "") or "").strip()[:300],
            subtitle=str(data.get("subtitle", "") or "").strip()[:160],
            audience=str(data.get("audience", "") or "").strip()[:80],
            tone=str(data.get("tone", "") or "").strip()[:40],
            language=str(data.get("language", "") or "English").strip()[:40],
            theme=str(data.get("theme", "") or "modern_corporate").strip()[:40],
            author=str(data.get("author", "") or "").strip()[:100],
            slides=slides,
        )
        warnings = data.get("warnings", [])
        if isinstance(warnings, list):
            presentation.warnings = [str(w) for w in warnings if w]
        return presentation


# ---------------------------------------------------------------------------
# Generation settings validation
# ---------------------------------------------------------------------------

def validate_generation_settings(data: dict, config) -> tuple[dict, list[str]]:
    """Validate and clean the settings sent by the UI to /api/generate-outline.

    Returns (clean_settings, errors). When errors is non-empty the caller
    must reject the request.
    """
    errors: list[str] = []
    if not isinstance(data, dict):
        return {}, ["request body must be a JSON object"]

    topic = str(data.get("topic", "") or "").strip()
    if len(topic) < TOPIC_MIN_LENGTH:
        errors.append(
            "topic is required (at least "
            f"{TOPIC_MIN_LENGTH} characters)"
        )
    if len(topic) > TOPIC_MAX_LENGTH:
        errors.append("topic is too long (max 300 characters)")

    slide_count_raw = data.get("slide_count", 10)
    try:
        slide_count = int(slide_count_raw)
    except (TypeError, ValueError):
        errors.append("slide_count must be a whole number")
        slide_count = config.MIN_SLIDES
    if not config.MIN_SLIDES <= slide_count <= config.MAX_SLIDES:
        errors.append(
            f"slide_count must be between {config.MIN_SLIDES} and "
            f"{config.MAX_SLIDES}"
        )

    def _choice(value, allowed: list[str], field_name: str,
                default: str) -> str:
        text = str(value or "").strip()
        if not text:
            return default
        for candidate in allowed:
            if candidate.lower() == text.lower():
                return candidate
        # Unknown values are accepted as free text (AI adapts) but capped.
        return text[:60]

    settings = {
        "topic": topic,
        "description": str(data.get("description", "") or "").strip()[
            :DESCRIPTION_MAX_LENGTH
        ],
        "slide_count": slide_count,
        "language": _choice(data.get("language"), config.LANGUAGES,
                            "language", config.DEFAULT_LANGUAGE),
        "audience": _choice(data.get("audience"), config.AUDIENCES,
                            "audience", config.DEFAULT_AUDIENCE),
        "tone": _choice(data.get("tone"), config.TONES,
                        "tone", config.DEFAULT_TONE),
        "theme": str(data.get("theme", "") or "modern_corporate").strip()[:40],
        "author": str(data.get("author", "") or "").strip()[:100],
    }
    return settings, errors


# ---------------------------------------------------------------------------
# Presentation (outline) validation
# ---------------------------------------------------------------------------

def validate_presentation_dict(
    data: dict,
    *,
    expected_count: int | None = None,
    for_export: bool = False,
    max_slides: int = 30,
) -> tuple[PresentationData | None, list[str], list[str]]:
    """Validate a presentation dict.

    Returns (presentation | None, errors, warnings). ``errors`` block the
    export; ``warnings`` are surfaced to the user without blocking.
    """
    errors: list[str] = []
    warnings: list[str] = []

    try:
        presentation = PresentationData.from_dict(data)
    except ValueError as exc:
        return None, [str(exc)], warnings

    slides = presentation.slides
    if len(slides) > max_slides:
        errors.append(
            f"too many slides ({len(slides)}); the maximum is {max_slides}"
        )

    if expected_count is not None and len(slides) != expected_count:
        warnings.append(
            f"the outline has {len(slides)} slides "
            f"({expected_count} were requested)"
        )

    # Structural expectations for a well-formed deck.
    if slides[0].type != "title":
        warnings.append("the first slide is not a title slide")
    if for_export and len(slides) > 1 and slides[-1].type != "final":
        warnings.append("the last slide is not a closing slide")

    seen_titles: dict[str, int] = {}
    for slide in slides:
        if slide.type not in ALLOWED_SLIDE_TYPES:
            errors.append(
                f"slide {slide.slide_number}: unsupported slide type "
                f"'{slide.type}'"
            )
        if len(slide.title.strip()) < TITLE_MIN_LENGTH:
            errors.append(f"slide {slide.slide_number}: title must not be empty")

        key = slide.title.strip().lower()
        seen_titles[key] = seen_titles.get(key, 0) + 1

        if slide.type in ("title", "final") and slide.bullet_points:
            warnings.append(
                f"slide {slide.slide_number} ({slide.type}) has bullet "
                "points that will be shown as a subtitle instead"
            )
        if len(slide.bullet_points) > MAX_BULLETS_PER_SLIDE:
            warnings.append(
                f"slide {slide.slide_number}: more than "
                f"{MAX_BULLETS_PER_SLIDE} bullet points may crowd the slide"
            )

    duplicated = {t for t, n in seen_titles.items() if n > 1}
    if duplicated:
        warnings.append(
            "duplicate slide titles detected: "
            + ", ".join(f"'{t}'" for t in sorted(duplicated)[:3])
        )

    if errors:
        return None, errors, warnings
    return presentation, errors, warnings


def normalize_edited_outline(data: dict, config) -> tuple[dict | None, list[str]]:
    """Sanitise a user-edited outline before export.

    Handles every editing action the UI can produce: added/deleted/reordered
    slides, edited titles, bullets, subtitles, notes and type changes.
    Returns (clean_dict, errors).
    """
    errors: list[str] = []
    if not isinstance(data, dict):
        return None, ["presentation must be a JSON object"]

    try:
        presentation = PresentationData.from_dict(data)
    except ValueError as exc:
        return None, [str(exc)]

    if len(presentation.slides) > config.MAX_EXPORT_SLIDES:
        errors.append(
            f"too many slides ({len(presentation.slides)}); the maximum is "
            f"{config.MAX_EXPORT_SLIDES}"
        )
        return None, errors

    for number, slide in enumerate(presentation.slides, start=1):
        slide.slide_number = number
        if slide.type in ("title", "final") and slide.bullet_points:
            if not slide.subtitle:
                slide.subtitle = slide.bullet_points[0][:160]
            slide.bullet_points = []

    return presentation.to_dict(), errors
