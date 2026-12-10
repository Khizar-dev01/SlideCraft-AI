"""Response parsing and normalisation for SlideCraft AI.

LLMs are creative with formatting: they wrap JSON in markdown fences, add
prose, use trailing commas, return wrong slide counts, or invent slide types.
The ResponseParser turns raw provider output into a clean, validated outline
structure - and raises precise errors when the output cannot be trusted.
"""

import json
import re

from src.ai.provider import InvalidProviderResponseError

# ---------------------------------------------------------------------------
# Normalisation tables
# ---------------------------------------------------------------------------

_TYPE_SYNONYMS = {
    "intro": "content", "introduction": "content", "overview": "content",
    "body": "content", "text": "content", "standard": "content",
    "section": "section_divider", "divider": "section_divider",
    "section_break": "section_divider", "chapter": "section_divider",
    "two-column": "two_column", "twocolumn": "two_column",
    "columns": "two_column", "comparison": "two_column", "split": "two_column",
    "quotation": "quote", "citation": "quote",
    "picture": "image", "visual": "image", "chart": "image",
    "conclusion": "summary", "takeaways": "summary", "recap": "summary",
    "thanks": "final", "thank_you": "final", "closing": "final",
    "end": "final", "outro": "final", "cta": "final",
}

ALLOWED_SLIDE_TYPES = [
    "title", "content", "section_divider", "two_column",
    "quote", "summary", "final", "image",
]

MAX_BULLETS_PER_SLIDE = 6
MAX_BULLET_LENGTH = 140
MAX_TITLE_LENGTH = 90
MAX_SUBTITLE_LENGTH = 160


def normalize_slide_type(raw: str) -> str:
    """Map any model-provided slide type onto the allowed set."""
    if not isinstance(raw, str) or not raw.strip():
        return "content"
    value = raw.strip().lower().replace(" ", "_").replace("-", "_")
    value = _TYPE_SYNONYMS.get(value, value)
    return value if value in ALLOWED_SLIDE_TYPES else "content"


def _clean_text(value, max_length: int | None = None) -> str:
    """Coerce any value to a trimmed string, optionally capped in length."""
    if value is None:
        return ""
    text = str(value).strip()
    if max_length and len(text) > max_length:
        text = text[: max_length - 3].rstrip() + "..."
    return text


def _clean_bullets(raw) -> tuple[list[str], list[str]]:
    """Normalise a bullet list. Returns (bullets, notes) where notes carry
    human-readable fix descriptions for the UI."""
    notes: list[str] = []
    if raw is None:
        return [], notes
    if isinstance(raw, str):
        # A single string: treat every line as one bullet.
        raw = [line.strip() for line in raw.splitlines() if line.strip()]
    if not isinstance(raw, list):
        return [], ["bullet_points was not a list and was reset"]

    bullets: list[str] = []
    seen: set[str] = set()
    for item in raw:
        if not isinstance(item, str):
            item = str(item)
        text = item.strip().rstrip(".").strip()
        if not text:
            continue
        if len(text) > MAX_BULLET_LENGTH:
            text = text[: MAX_BULLET_LENGTH - 3].rstrip() + "..."
            notes.append("a bullet point was shortened to fit the slide")
        if text.lower() in seen:
            notes.append("a duplicated bullet point was removed")
            continue
        seen.add(text.lower())
        bullets.append(text)

    if len(bullets) > MAX_BULLETS_PER_SLIDE:
        bullets = bullets[:MAX_BULLETS_PER_SLIDE]
        notes.append(
            f"bullet points were limited to {MAX_BULLETS_PER_SLIDE} per slide"
        )
    return bullets, notes


class ResponseParser:
    """Extract, parse and normalise AI provider responses."""

    # ------------------------------------------------------------------
    # Raw text -> Python dict
    # ------------------------------------------------------------------
    @staticmethod
    def extract_json_text(raw: str) -> str:
        """Strip markdown fences / prose and return the JSON-looking text."""
        if not raw or not raw.strip():
            raise InvalidProviderResponseError("The AI response was empty.")
        text = raw.strip()

        # Remove ```json ... ``` fences if present.
        fence = re.search(r"```(?:json)?\s*(.*?)\s*```", text, re.DOTALL)
        if fence:
            text = fence.group(1).strip()

        # Fall back to the outermost {...} block.
        if not text.startswith("{"):
            start, end = text.find("{"), text.rfind("}")
            if start != -1 and end > start:
                text = text[start: end + 1]
        return text

    @staticmethod
    def parse_json(raw: str) -> dict:
        """Parse the raw provider text into a dict, with light repair."""
        text = ResponseParser.extract_json_text(raw)
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            repaired = text
            # Common LLM slip-ups: trailing commas before } or ]
            repaired = re.sub(r",\s*([}\]])", r"\1", repaired)
            try:
                data = json.loads(repaired)
            except json.JSONDecodeError:
                snippet = text[:160].replace("\n", " ")
                raise InvalidProviderResponseError(
                    "The AI response was not valid JSON. "
                    f"It started with: {snippet}..."
                )
        if not isinstance(data, dict):
            raise InvalidProviderResponseError(
                "The AI response was valid JSON but not an object."
            )
        return data

    # ------------------------------------------------------------------
    # dict -> normalised outline
    # ------------------------------------------------------------------
    @staticmethod
    def normalize_outline(data: dict, expected_count: int | None = None,
                          settings: dict | None = None) -> tuple[dict, list[str]]:
        """Normalise the parsed JSON into a clean outline structure.

        Returns (outline_dict, warnings). Raises InvalidProviderResponseError
        when the response is structurally unusable (never silently accepted).
        """
        warnings: list[str] = []
        settings = settings or {}

        payload = data.get("presentation")
        if not isinstance(payload, dict):
            # Some models put the fields at the top level.
            if "slides" in data:
                payload = data
            else:
                raise InvalidProviderResponseError(
                    "The AI response is missing the 'presentation' object."
                )

        slides_raw = payload.get("slides")
        if not isinstance(slides_raw, list) or not slides_raw:
            raise InvalidProviderResponseError(
                "The AI response contained no slides."
            )

        topic = _clean_text(settings.get("topic") or payload.get("topic"), 300)
        title = _clean_text(payload.get("title") or topic, 120) or "Untitled"
        subtitle = _clean_text(payload.get("subtitle"), MAX_SUBTITLE_LENGTH)

        slides: list[dict] = []
        for index, raw_slide in enumerate(slides_raw, start=1):
            if not isinstance(raw_slide, dict):
                warnings.append(f"slide {index} was skipped (wrong format)")
                continue
            slide, slide_notes = ResponseParser._normalize_slide(
                raw_slide, index, topic, title
            )
            warnings.extend(f"slide {index}: {note}" for note in slide_notes)
            slides.append(slide)

        if not slides:
            raise InvalidProviderResponseError(
                "The AI returned slides but none were usable."
            )

        # First slide must be the deck title slide.
        if slides[0]["type"] != "title":
            slides[0]["type"] = "title"
            slides[0]["bullet_points"] = []
            warnings.append("the first slide was converted to a title slide")

        # Last slide must close the deck.
        if len(slides) > 1 and slides[-1]["type"] != "final":
            slides[-1]["type"] = "final"
            slides[-1]["bullet_points"] = []
            slides[-1]["title"] = slides[-1]["title"] or "Thank You"
            warnings.append("the last slide was converted to a final slide")

        # Renumber sequentially.
        for number, slide in enumerate(slides, start=1):
            slide["slide_number"] = number

        outline = {
            "title": title,
            "subtitle": subtitle,
            "topic": topic or title,
            "audience": _clean_text(settings.get("audience")
                                    or payload.get("audience"), 80),
            "tone": _clean_text(settings.get("tone") or payload.get("tone"), 40),
            "language": _clean_text(settings.get("language")
                                    or payload.get("language"), 40),
            "theme": _clean_text(settings.get("theme") or payload.get("theme"), 40),
            "author": _clean_text(settings.get("author"), 100),
            "slides": slides,
        }

        if expected_count and len(slides) != expected_count:
            warnings.append(
                f"the AI returned {len(slides)} slides instead of "
                f"{expected_count}"
            )
        return outline, warnings

    @staticmethod
    def _normalize_slide(raw_slide: dict, number: int,
                         topic: str, deck_title: str) -> tuple[dict, list[str]]:
        """Normalise a single slide dict. Returns (slide, notes)."""
        notes: list[str] = []
        slide_type = normalize_slide_type(raw_slide.get("type", "content"))
        title = _clean_text(raw_slide.get("title"), MAX_TITLE_LENGTH)
        subtitle = _clean_text(raw_slide.get("subtitle"), MAX_SUBTITLE_LENGTH)
        bullets, bullet_notes = _clean_bullets(raw_slide.get("bullet_points"))
        notes.extend(bullet_notes)
        speaker_notes = _clean_text(raw_slide.get("speaker_notes"), 500)

        if not title:
            title = deck_title if slide_type == "title" else f"Slide {number}"
            notes.append("a missing slide title was filled in")

        if slide_type in ("title", "final", "section_divider"):
            # These types are intentionally light on bullets.
            if bullets and slide_type in ("title", "final"):
                if not subtitle:
                    subtitle = bullets[0][:MAX_SUBTITLE_LENGTH]
                bullets = []
                notes.append("bullet points were moved to the subtitle")
        elif slide_type != "quote" and not bullets:
            notes.append("a slide without bullet points was left empty")

        slide = {
            "slide_number": number,
            "type": slide_type,
            "title": title,
            "subtitle": subtitle,
            "bullet_points": bullets,
            "speaker_notes": speaker_notes,
        }
        return slide, notes

    # ------------------------------------------------------------------
    # Single-slide regeneration
    # ------------------------------------------------------------------
    @staticmethod
    def parse_single_slide(raw: str, fallback_number: int = 1) -> dict:
        """Parse and normalise the response for one regenerated slide."""
        data = ResponseParser.parse_json(raw)
        slide_raw = data.get("slide")
        if not isinstance(slide_raw, dict):
            # Tolerate a full outline response: use a representative slide
            # (prefer a content slide over the deck's title slide).
            if isinstance(data.get("presentation"), dict) and \
                    data["presentation"].get("slides"):
                candidates = data["presentation"]["slides"]
                slide_raw = next(
                    (s for s in candidates
                     if isinstance(s, dict)
                     and s.get("type", "content") != "title"),
                    candidates[0],
                )
            else:
                raise InvalidProviderResponseError(
                    "The AI response did not contain the regenerated slide."
                )
        slide, _ = ResponseParser._normalize_slide(
            slide_raw, fallback_number, "", ""
        )
        return slide
