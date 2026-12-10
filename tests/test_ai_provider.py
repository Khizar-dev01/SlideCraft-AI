"""Tests for the AI engine: prompts, providers, parsing and generation."""

import pytest

from config import Config
from src.ai.content_generator import ContentGenerator
from src.ai.prompt_builder import PromptBuilder, structure_hint
from src.ai.provider import (
    AIProvider,
    GeminiProvider,
    MockProvider,
    OpenAICompatProvider,
    ProviderAuthError,
    ProviderNotConfiguredError,
    ProviderUnavailableError,
    InvalidProviderResponseError,
    create_provider,
    request_with_retries,
)
from src.ai.response_parser import ResponseParser, normalize_slide_type


SETTINGS = {
    "topic": "Artificial Intelligence in Healthcare",
    "description": "focus on diagnosis",
    "slide_count": 10,
    "language": "English",
    "audience": "Students",
    "tone": "Educational",
    "theme": "modern_corporate",
    "author": "Tester",
}


# ---------------------------------------------------------------------------
# 1. AI prompt generation
# ---------------------------------------------------------------------------

class TestPromptGeneration:
    def test_prompt_contains_topic_and_settings(self):
        prompt = PromptBuilder().build_outline_prompt(SETTINGS)
        assert "Artificial Intelligence in Healthcare" in prompt
        assert "slide_count: 10" in prompt
        assert "audience: Students" in prompt
        assert "tone: Educational" in prompt
        assert "language: English" in prompt

    def test_prompt_requires_exact_json_shape(self):
        prompt = PromptBuilder().build_outline_prompt(SETTINGS)
        assert '"presentation"' in prompt
        assert '"bullet_points"' in prompt

    def test_structure_hint_adapts_to_slide_count(self):
        assert "section_divider" not in structure_hint(5)
        assert "applications" in structure_hint(10)
        assert "section_divider" in structure_hint(20)

    def test_regenerate_prompt_includes_context_titles(self):
        builder = PromptBuilder()
        prompt = builder.build_regenerate_prompt(
            SETTINGS,
            deck_title="AI in Healthcare",
            position=3,
            total=10,
            slide={"type": "content", "title": "Old title"},
            context_titles=["Intro", "Old title", "Conclusion"],
        )
        assert "Rewrite ONE slide" in prompt
        assert "Intro" in prompt
        assert "Conclusion" in prompt
        assert '"slide"' in prompt


# ---------------------------------------------------------------------------
# 2. Provider configuration
# ---------------------------------------------------------------------------

class TestProviderConfiguration:
    def test_explicit_mock_provider(self):
        config = Config()
        config.AI_PROVIDER = "mock"
        provider = create_provider(config)
        assert isinstance(provider, MockProvider)

    def test_auto_mode_without_keys_returns_none(self, monkeypatch):
        monkeypatch.delenv("GEMINI_API_KEY", raising=False)
        monkeypatch.delenv("OPENAI_API_KEY", raising=False)
        config = Config()
        config.AI_PROVIDER = "auto"
        config.GEMINI_API_KEY = ""
        config.OPENAI_API_KEY = ""
        assert create_provider(config) is None

    def test_auto_mode_prefers_gemini_when_key_present(self):
        config = Config()
        config.AI_PROVIDER = "auto"
        config.GEMINI_API_KEY = "test-key"
        provider = create_provider(config)
        assert isinstance(provider, GeminiProvider)

    def test_auto_mode_falls_back_to_openai(self):
        config = Config()
        config.AI_PROVIDER = "auto"
        config.GEMINI_API_KEY = ""
        config.OPENAI_API_KEY = "test-key"
        provider = create_provider(config)
        assert isinstance(provider, OpenAICompatProvider)

    def test_explicit_provider_without_key_raises(self):
        config = Config()
        config.AI_PROVIDER = "gemini"
        config.GEMINI_API_KEY = ""
        with pytest.raises(ProviderNotConfiguredError):
            create_provider(config)

    def test_provider_interface(self):
        provider = MockProvider()
        assert isinstance(provider, AIProvider)
        assert provider.is_configured() is True

    def test_gemini_error_mapping(self):
        """HTTP status codes map to the right, user-friendly errors."""
        provider = GeminiProvider(api_key="test", model="m")

        class FakeResponse:
            def __init__(self, code, text="body", payload=None):
                self.status_code = code
                self.text = text
                self._payload = payload or {}

            def json(self):
                return self._payload

        with pytest.raises(ProviderUnavailableError):
            provider._handle_response(FakeResponse(429))
        with pytest.raises(ProviderAuthError):
            provider._handle_response(FakeResponse(403))
        with pytest.raises(ProviderUnavailableError):
            provider._handle_response(FakeResponse(503))
        ok = FakeResponse(200, payload={
            "candidates": [{"content": {"parts": [{"text": "hello"}]}}],
        })
        assert provider._handle_response(ok) == "hello"


# ---------------------------------------------------------------------------
# Retry logic for transient failures
# ---------------------------------------------------------------------------

class TestRetries:
    def test_transient_failure_is_retried(self, monkeypatch):
        monkeypatch.setattr("src.ai.provider.time.sleep", lambda *_: None)
        calls = {"count": 0}

        def flaky():
            calls["count"] += 1
            if calls["count"] < 3:
                raise ProviderUnavailableError("rate limit")
            return "ok"

        assert request_with_retries(flaky, max_retries=3) == "ok"
        assert calls["count"] == 3

    def test_persistent_failure_raises(self, monkeypatch):
        monkeypatch.setattr("src.ai.provider.time.sleep", lambda *_: None)

        def always_fails():
            raise ProviderUnavailableError("down")

        with pytest.raises(ProviderUnavailableError):
            request_with_retries(always_fails, max_retries=1)


# ---------------------------------------------------------------------------
# 3. AI response parsing + 4. invalid JSON handling
# ---------------------------------------------------------------------------

class TestResponseParsing:
    OUTLINE = """{
      "presentation": {
        "title": "AI in Healthcare",
        "slides": [
          {"slide_number": 1, "type": "title", "title": "AI in Healthcare",
           "subtitle": "", "bullet_points": [], "speaker_notes": "n1"},
          {"slide_number": 2, "type": "content", "title": "Intro",
           "subtitle": "", "bullet_points": ["a", "b", "c"],
           "speaker_notes": ""}
        ]
      }
    }"""

    def test_parse_clean_json(self):
        data = ResponseParser.parse_json(self.OUTLINE)
        assert data["presentation"]["title"] == "AI in Healthcare"

    def test_parse_markdown_fenced_json(self):
        fenced = "```json\n" + self.OUTLINE + "\n```"
        assert ResponseParser.parse_json(fenced)["presentation"]["slides"]

    def test_parse_json_with_surrounding_prose(self):
        noisy = "Here is your outline:\n" + self.OUTLINE + "\nHope it helps!"
        assert ResponseParser.parse_json(noisy)["presentation"]["slides"]

    def test_parse_invalid_json_raises_with_hint(self):
        with pytest.raises(InvalidProviderResponseError):
            ResponseParser.parse_json("not json at all {{{")

    def test_parse_repairs_trailing_commas(self):
        sloppy = '{"presentation": {"title": "X", "slides": [] , }}'
        data = ResponseParser.parse_json(sloppy)
        assert data["presentation"]["title"] == "X"

    def test_empty_response_raises(self):
        with pytest.raises(InvalidProviderResponseError):
            ResponseParser.parse_json("   ")

    def test_normalize_unknown_type_becomes_content(self):
        assert normalize_slide_type("weird-thing") == "content"
        assert normalize_slide_type("Two Column") == "two_column"
        assert normalize_slide_type("Conclusion") == "summary"

    def test_normalize_caps_excessive_bullets_and_dedupes(self):
        unique_bullets = [f"point number {n}" for n in range(8)]
        outline, warnings = ResponseParser.normalize_outline({
            "presentation": {
                "title": "T",
                "slides": [
                    {"slide_number": 1, "type": "title", "title": "Deck",
                     "bullet_points": [], "speaker_notes": ""},
                    {"slide_number": 2, "type": "content", "title": "S",
                     "bullet_points": ["same", "same", *unique_bullets],
                     "speaker_notes": ""},
                    {"slide_number": 3, "type": "final", "title": "Thank You",
                     "bullet_points": [], "speaker_notes": ""},
                ],
            }
        })
        slide = outline["slides"][1]
        assert len(slide["bullet_points"]) == 6
        assert any("limited" in w for w in warnings)
        assert any("duplicate" in w for w in warnings)

    def test_normalize_missing_presentation_raises(self):
        with pytest.raises(InvalidProviderResponseError):
            ResponseParser.normalize_outline({"nothing": "here"})

    def test_normalize_empty_slides_raises(self):
        with pytest.raises(InvalidProviderResponseError):
            ResponseParser.normalize_outline({
                "presentation": {"title": "T", "slides": []}
            })

    def test_normalize_renumbers_and_enforces_frame(self):
        outline, _ = ResponseParser.normalize_outline({
            "presentation": {
                "title": "T",
                "slides": [
                    {"type": "content", "title": "First"},
                    {"type": "content", "title": "Middle"},
                    {"type": "content", "title": "Last"},
                ],
            }
        })
        assert [s["slide_number"] for s in outline["slides"]] == [1, 2, 3]
        assert outline["slides"][0]["type"] == "title"
        assert outline["slides"][-1]["type"] == "final"

    def test_parse_single_slide(self):
        raw = '{"slide": {"type": "content", "title": "New", "bullet_points": ["a", "b"]}}'
        slide = ResponseParser.parse_single_slide(raw)
        assert slide["title"] == "New"
        assert slide["slide_number"] == 1


# ---------------------------------------------------------------------------
# 8-9. Mock provider output + content generation orchestration
# ---------------------------------------------------------------------------

class TestContentGeneration:
    def test_mock_provider_honours_exact_slide_count(self, mock_provider):
        raw = mock_provider.generate("sys", PromptBuilder().build_outline_prompt(
            {**SETTINGS, "slide_count": 14}))
        data = ResponseParser.parse_json(raw)
        assert len(data["presentation"]["slides"]) == 14

    def test_mock_provider_flags_itself_as_not_a_real_model(self):
        provider = MockProvider()
        assert provider.is_real_model is False
        assert provider.describe()["real_model"] is False

    def test_generate_outline_via_content_generator(self, mock_provider):
        generator = ContentGenerator(mock_provider, PromptBuilder())
        outline, warnings, meta = generator.generate_outline(SETTINGS)
        assert len(outline["slides"]) == 10
        assert meta["provider"] == "mock"
        assert outline["slides"][0]["type"] == "title"

    def test_generator_enforces_requested_slide_count(self):
        """A model that returns too many slides gets trimmed to the count."""
        provider = MockProvider()

        class OvereagerProvider(MockProvider):
            def _build_outline(self, settings):
                # Ignore the requested count and always build 14 slides.
                outline = super()._build_outline(
                    {**settings, "slide_count": 14})
                return outline

        generator = ContentGenerator(OvereagerProvider(), PromptBuilder())
        outline, warnings, _ = generator.generate_outline(
            {**SETTINGS, "slide_count": 10})
        assert len(outline["slides"]) == 10
        assert any("trimmed" in w for w in warnings)

    def test_generator_corrective_retry_on_invalid_json(self, monkeypatch):
        monkeypatch.setattr("src.ai.provider.time.sleep", lambda *_: None)
        attempts = {"n": 0}

        class BrokenThenGoodProvider(MockProvider):
            def generate(self, system_prompt, user_prompt):
                attempts["n"] += 1
                if attempts["n"] == 1:
                    return "I am not JSON."
                return MockProvider.generate(self, system_prompt, user_prompt)

        generator = ContentGenerator(BrokenThenGoodProvider(), PromptBuilder())
        outline, _, meta = generator.generate_outline(SETTINGS)
        assert len(outline["slides"]) == 10
        assert meta["attempts"] == 2
        assert attempts["n"] == 2

    def test_regenerate_slide_keeps_index(self, mock_provider):
        generator = ContentGenerator(mock_provider, PromptBuilder())
        deck = {
            "title": "AI in Healthcare",
            "slides": [
                {"slide_number": 1, "type": "title", "title": "AI",
                 "subtitle": "", "bullet_points": [], "speaker_notes": ""},
                {"slide_number": 2, "type": "content", "title": "Old",
                 "subtitle": "", "bullet_points": ["x"], "speaker_notes": ""},
            ],
        }
        new_slide = generator.regenerate_slide(SETTINGS, deck, 1)
        assert new_slide["slide_number"] == 2
        assert new_slide["title"] != "Old"
