"""Content generation orchestration for SlideCraft AI.

The ContentGenerator ties together the prompt builder, the AI provider and
the response parser. It also implements the resilience rules the project
requires: retries for transient provider errors, one corrective retry when
the model returns broken JSON, and enforcement of the user-selected slide
count.
"""

from src.ai import prompt_builder as pb
from src.ai.provider import (
    AIProvider,
    InvalidProviderResponseError,
    request_with_retries,
)
from src.ai.response_parser import ResponseParser


class ContentGenerator:
    """Generates and regenerates presentation outlines through an AI provider."""

    def __init__(self, provider: AIProvider, prompt_builder: pb.PromptBuilder,
                 max_attempts: int = 2):
        self.provider = provider
        self.prompts = prompt_builder
        # max_attempts = how many times we try to get a *usable* answer
        # (provider-level transient retries are handled separately).
        self.max_attempts = max(1, max_attempts)

    # ------------------------------------------------------------------
    # Full outline
    # ------------------------------------------------------------------
    def generate_outline(self, settings: dict) -> tuple[dict, list[str], dict]:
        """Generate a complete outline.

        Returns (outline, warnings, meta) where meta describes the provider
        used (name / model), useful for honest UI reporting.
        """
        expected_count = int(settings["slide_count"])
        user_prompt = self.prompts.build_outline_prompt(settings)
        system_prompt = pb.SYSTEM_PROMPT

        last_error: Exception | None = None
        for attempt in range(1, self.max_attempts + 1):
            raw = request_with_retries(
                lambda: self.provider.generate(system_prompt, user_prompt),
                max_retries=getattr(self.provider, "max_retries", 0),
            )
            try:
                data = ResponseParser.parse_json(raw)
                outline, warnings = ResponseParser.normalize_outline(
                    data, expected_count=expected_count, settings=settings
                )
                outline = self._enforce_slide_count(
                    outline, expected_count, warnings
                )
                meta = {
                    "provider": self.provider.name,
                    "model": getattr(self.provider, "model", None),
                    "real_model": self.provider.is_real_model,
                    "attempts": attempt,
                }
                return outline, warnings, meta
            except InvalidProviderResponseError as exc:
                last_error = exc
                # Corrective retry: tell the model what went wrong.
                user_prompt = (
                    self.prompts.build_outline_prompt(settings)
                    + "\n\n"
                    + pb.build_generation_error_feedback(
                        str(exc), expected_count, self._count_hint(raw)
                    )
                )

        raise InvalidProviderResponseError(
            "The AI provider could not produce a valid outline after "
            f"{self.max_attempts} attempts. Last problem: {last_error}"
        )

    # ------------------------------------------------------------------
    # Single slide
    # ------------------------------------------------------------------
    def regenerate_slide(self, settings: dict, deck: dict,
                         index: int) -> dict:
        """Regenerate a single slide, preserving the rest of the deck."""
        slides = deck.get("slides", [])
        if not 0 <= index < len(slides):
            raise ValueError(f"Slide index {index} is out of range.")

        slide = slides[index]
        context_titles = [s.get("title", "") for s in slides]
        prompt = self.prompts.build_regenerate_prompt(
            settings,
            deck_title=deck.get("title", ""),
            position=index + 1,
            total=len(slides),
            slide=slide,
            context_titles=context_titles,
        )

        def _call() -> str:
            return self.provider.generate(pb.SYSTEM_PROMPT, prompt)

        raw = request_with_retries(
            _call, max_retries=getattr(self.provider, "max_retries", 0)
        )
        new_slide = ResponseParser.parse_single_slide(
            raw, fallback_number=index + 1
        )
        new_slide["slide_number"] = index + 1
        return new_slide

    # ------------------------------------------------------------------
    # Slide-count enforcement
    # ------------------------------------------------------------------
    @staticmethod
    def _count_hint(raw_text: str) -> int | None:
        """Best-effort count of slides in the raw answer, for feedback."""
        try:
            data = ResponseParser.parse_json(raw_text)
            payload = data.get("presentation", data)
            slides = payload.get("slides")
            if isinstance(slides, list):
                return len(slides)
        except Exception:
            pass
        return None

    @staticmethod
    def _enforce_slide_count(outline: dict, expected: int,
                             warnings: list[str]) -> dict:
        """Bring the outline to the requested slide count.

        Too many slides: keep the title slide, the final slide and trim the
        extra content slides in the middle (content is never lost from the
        first/last positions).
        Too few slides: keep the deck as-is and surface a warning. The app
        never pads the deck with fabricated filler content.
        """
        slides = outline.get("slides", [])
        count = len(slides)

        if count > expected:
            excess = count - expected
            protected = {0, count - 1}  # title + final slides
            # Remove middle slides from the end backwards, keeping dividers
            # for as long as possible so the deck keeps its structure.
            removable = [
                i for i in range(1, count - 1)
                if slides[i].get("type") != "section_divider"
            ] or list(range(1, count - 1))
            for i in reversed(removable[:excess]):
                if i not in protected:
                    slides.pop(i)
            for number, slide in enumerate(slides, start=1):
                slide["slide_number"] = number
            warnings.append(
                f"the deck was trimmed to the requested {expected} slides"
            )
        outline["slides"] = slides
        return outline
