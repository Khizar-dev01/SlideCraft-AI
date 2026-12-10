"""Tests for outline validation: settings, structure rules and the API."""

import pytest

from config import Config
from src.validation.outline_validator import (
    PresentationData,
    Slide,
    normalize_edited_outline,
    validate_generation_settings,
    validate_presentation_dict,
)


# ---------------------------------------------------------------------------
# 6. Outline validation - generation settings (5. slide count validation,
#    7. empty topic handling)
# ---------------------------------------------------------------------------

class TestGenerationSettings:
    def make(self, **overrides):
        data = {
            "topic": "Artificial Intelligence in Healthcare",
            "slide_count": 10,
            "language": "English",
            "audience": "Students",
            "tone": "Educational",
            "theme": "modern_corporate",
        }
        data.update(overrides)
        return validate_generation_settings(data, Config())

    def test_valid_settings_pass(self):
        settings, errors = self.make()
        assert errors == []
        assert settings["slide_count"] == 10
        assert settings["topic"].startswith("Artificial Intelligence")

    def test_empty_topic_rejected(self):
        settings, errors = self.make(topic="   ")
        assert errors and "topic" in errors[0]

    def test_missing_topic_rejected(self):
        settings, errors = validate_generation_settings({}, Config())
        assert any("topic" in e for e in errors)

    def test_slide_count_below_minimum_rejected(self):
        _, errors = self.make(slide_count=4)
        assert any("slide_count" in e for e in errors)

    def test_slide_count_above_maximum_rejected(self):
        _, errors = self.make(slide_count=99)
        assert any("slide_count" in e for e in errors)

    def test_non_numeric_slide_count_rejected(self):
        _, errors = self.make(slide_count="many")
        assert any("slide_count" in e for e in errors)

    def test_description_is_capped(self):
        settings, errors = self.make(description="x" * 900)
        assert errors == []
        assert len(settings["description"]) == 500


# ---------------------------------------------------------------------------
# Data model coercion (8. slide title validation, 9. bullet-point validation)
# ---------------------------------------------------------------------------

class TestDataModel:
    def test_slide_from_dict_coerces_string_bullets(self):
        slide = Slide.from_dict({
            "type": "content", "title": "T",
            "bullet_points": "line one\nline two",
        }, number=3)
        assert slide.bullet_points == ["line one", "line two"]
        assert slide.slide_number == 3

    def test_slide_missing_title_gets_fallback(self):
        slide = Slide.from_dict({"type": "content"}, number=5)
        assert slide.title == "Slide 5"

    def test_slide_roundtrip(self):
        data = {
            "slide_number": 2, "type": "content", "title": "Title",
            "subtitle": "Sub", "bullet_points": ["a", "b"],
            "speaker_notes": "note",
        }
        assert Slide.from_dict(data, number=2).to_dict() == data

    def test_presentation_requires_title(self):
        with pytest.raises(ValueError):
            PresentationData.from_dict({"slides": [{"type": "content",
                                                    "title": "x"}]})

    def test_presentation_requires_slides(self):
        with pytest.raises(ValueError):
            PresentationData.from_dict({"title": "Deck", "slides": []})


# ---------------------------------------------------------------------------
# Structural validation
# ---------------------------------------------------------------------------

class TestPresentationValidation:
    def base_deck(self, **overrides):
        deck = {
            "title": "AI in Healthcare",
            "topic": "AI in Healthcare",
            "language": "English",
            "slides": [
                {"slide_number": 1, "type": "title", "title": "AI",
                 "subtitle": "", "bullet_points": [], "speaker_notes": ""},
                {"slide_number": 2, "type": "content", "title": "Intro",
                 "subtitle": "", "bullet_points": ["a", "b"],
                 "speaker_notes": ""},
                {"slide_number": 3, "type": "final", "title": "Thank You",
                 "subtitle": "", "bullet_points": [], "speaker_notes": ""},
            ],
        }
        deck.update(overrides)
        return deck

    def test_valid_deck_passes(self):
        presentation, errors, warnings = validate_presentation_dict(
            self.base_deck())
        assert errors == []
        assert presentation.slide_count == 3

    def test_expected_count_mismatch_is_a_warning(self):
        _, errors, warnings = validate_presentation_dict(
            self.base_deck(), expected_count=10)
        assert errors == []
        assert any("10" in w for w in warnings)

    def test_duplicate_titles_warn(self):
        deck = self.base_deck()
        deck["slides"][1]["title"] = "AI"
        _, errors, warnings = validate_presentation_dict(deck)
        assert errors == []
        assert any("duplicate" in w.lower() for w in warnings)

    def test_unexpected_slide_type_is_normalized_safely(self):
        """Unknown AI slide types never break the deck - they become content."""
        deck = self.base_deck()
        deck["slides"][1]["type"] = "hologram"
        presentation, errors, _ = validate_presentation_dict(deck)
        assert errors == []
        assert presentation.slides[1].type == "content"

    def test_missing_slide_title_is_filled_in(self):
        """An AI slide without a title gets a safe fallback, never a crash."""
        deck = self.base_deck()
        deck["slides"][1]["title"] = ""
        presentation, errors, _ = validate_presentation_dict(deck)
        assert errors == []
        assert presentation.slides[1].title == "Slide 2"

    def test_export_warns_when_last_slide_is_not_final(self):
        deck = self.base_deck()
        deck["slides"][-1]["type"] = "content"
        _, errors, warnings = validate_presentation_dict(deck,
                                                         for_export=True)
        assert errors == []
        assert any("closing slide" in w for w in warnings)

    def test_title_slide_bullets_moved_by_normalization(self):
        deck = self.base_deck()
        deck["slides"][0]["bullet_points"] = ["Welcome everyone"]
        deck["slides"][0]["subtitle"] = ""
        clean, errors = normalize_edited_outline(deck, Config())
        assert errors == []
        assert clean["slides"][0]["bullet_points"] == []
        assert clean["slides"][0]["subtitle"] == "Welcome everyone"

    def test_normalize_renumbers_after_user_deletes_a_slide(self):
        deck = self.base_deck()
        deck["slides"].pop(1)  # user deleted the middle slide
        clean, errors = normalize_edited_outline(deck, Config())
        assert errors == []
        assert [s["slide_number"] for s in clean["slides"]] == [1, 2]
