"""Tests for the python-pptx generation engine and the produced files."""

import io
import zipfile

import pytest
from pptx import Presentation
from pptx.util import Inches

from src.pptx_generator.layout_manager import add_oval
from src.pptx_generator.presentation_builder import PresentationBuilder
from src.pptx_generator.theme_manager import ThemeManager
from src.pptx_generator.typography import (
    MIN_BODY_SIZE,
    bullet_font_size,
    fit_font_size,
    truncate_text,
)
from src.utils.file_manager import safe_filename, slugify, unique_filename
from src.validation.outline_validator import PresentationData

from conftest import slide_text


# ---------------------------------------------------------------------------
# 10. Theme selection
# ---------------------------------------------------------------------------

class TestThemes:
    def test_five_themes_are_available(self):
        themes = ThemeManager.list_themes()
        assert len(themes) == 5
        keys = {t["key"] for t in themes}
        assert keys == {
            "modern_corporate", "minimalist", "dark_professional",
            "creative_gradient", "academic",
        }

    def test_theme_lookup(self):
        manager = ThemeManager()
        assert manager.get_theme("academic").key == "academic"
        assert manager.get_theme("minimalist").dark is False
        assert manager.get_theme("dark_professional").dark is True

    def test_unknown_theme_falls_back_to_default(self):
        assert ThemeManager().get_theme("does-not-exist").key == \
            "modern_corporate"


# ---------------------------------------------------------------------------
# Typography fitting (readable text, no microscopic fonts)
# ---------------------------------------------------------------------------

class TestTypography:
    def test_short_bullets_keep_base_size(self):
        size = bullet_font_size(["Short point", "Another short point"],
                                11.0, 4.5, base_size=18)
        assert size == 18

    def test_many_long_bullets_shrink_but_stay_readable(self):
        bullets = ["This is a fairly long bullet point " * 3 for _ in range(6)]
        size = fit_font_size(bullets, 11.0, 3.0, base_size=18,
                             min_size=MIN_BODY_SIZE)
        assert size == MIN_BODY_SIZE

    def test_truncate_marks_long_text(self):
        long_text = "x" * 300
        result = truncate_text(long_text, 140)
        assert len(result) <= 140 and result.endswith("...")

    def test_truncate_keeps_short_text_untouched(self):
        assert truncate_text("hello", 140) == "hello"


# ---------------------------------------------------------------------------
# 11. Presentation creation / 12. title slide / 13. content slide /
#     14. section divider / 15. two-column layout / 16. PowerPoint file
#     creation / 17. PPTX validity / 18. slide count / 19. text extraction
# ---------------------------------------------------------------------------

@pytest.fixture()
def built_deck(sample_presentation, tmp_path):
    """Build the sample presentation into a real .pptx and reopen it."""
    presentation = PresentationData.from_dict(sample_presentation)
    out_path = tmp_path / "deck.pptx"
    builder = PresentationBuilder(theme_key="creative_gradient",
                                  language="English", author="Tester")
    builder.build(presentation, str(out_path))
    return Presentation(str(out_path)), out_path


class TestSlideGeneration:
    def test_presentation_is_created_and_valid_zip(self, built_deck):
        prs, out_path = built_deck
        assert zipfile.is_zipfile(str(out_path))
        with zipfile.ZipFile(str(out_path)) as archive:
            assert "[Content_Types].xml" in archive.namelist()
        assert len(prs.slides) == 8

    def test_16_9_widescreen_dimensions(self, built_deck):
        prs, _ = built_deck
        ratio = prs.slide_width / prs.slide_height
        assert abs(ratio - (16 / 9)) < 0.01

    def test_title_slide_contains_title_subtitle_author_date(self, built_deck):
        prs, _ = built_deck
        text = slide_text(prs.slides[0])
        assert "Artificial Intelligence in Healthcare" in text
        assert "modern medicine" in text
        assert "Tester" in text  # author line

    def test_content_slide_contains_bullets(self, built_deck):
        prs, _ = built_deck
        text = slide_text(prs.slides[1])
        assert "Introduction to AI in Medicine" in text
        assert "clinical data" in text

    def test_section_divider_has_number_and_title(self, built_deck):
        prs, _ = built_deck
        text = slide_text(prs.slides[2])
        assert "Core Applications" in text
        assert "03" in text

    def test_two_column_layout_has_both_groups(self, built_deck):
        prs, _ = built_deck
        text = slide_text(prs.slides[3])
        assert "Diagnosis" in text
        assert "Administration" in text
        assert "imaging models" in text

    def test_quote_slide_has_quote_and_attribution(self, built_deck):
        prs, _ = built_deck
        text = slide_text(prs.slides[4])
        assert "most dangerous phrase" in text
        assert "Grace Hopper" in text

    def test_image_slide_embeds_a_real_picture(self, built_deck):
        prs, _ = built_deck
        pictures = [shape for shape in prs.slides[5].shapes
                    if shape.shape_type == 13]  # PICTURE
        assert pictures, "image slide must contain an embedded picture"

    def test_summary_slide_numbers_takeaways(self, built_deck):
        prs, _ = built_deck
        text = slide_text(prs.slides[6])
        assert "01" in text and "Key Takeaways" in text

    def test_final_slide_says_thank_you(self, built_deck):
        prs, _ = built_deck
        assert "Thank You" in slide_text(prs.slides[7])

    def test_speaker_notes_are_attached(self, built_deck):
        prs, _ = built_deck
        notes = prs.slides[1].notes_slide.notes_text_frame.text
        assert "hospital example" in notes

    def test_core_properties_are_set(self, built_deck):
        prs, _ = built_deck
        assert prs.core_properties.title == \
            "Artificial Intelligence in Healthcare"
        assert "SlideCraft" in prs.core_properties.comments

    def test_build_to_bytes_roundtrip(self, sample_presentation):
        presentation = PresentationData.from_dict(sample_presentation)
        payload = PresentationBuilder().build_to_bytes(presentation)
        reopened = Presentation(io.BytesIO(payload))
        assert len(reopened.slides) == 8

    def test_edits_are_reflected_in_the_export(self, sample_presentation,
                                               tmp_path):
        """User edits made in the outline editor must reach the PPTX."""
        sample_presentation["slides"][1]["title"] = "EDITED TITLE"
        sample_presentation["slides"][1]["bullet_points"] = ["EDITED BULLET"]
        presentation = PresentationData.from_dict(sample_presentation)
        out_path = tmp_path / "edited.pptx"
        PresentationBuilder().build(presentation, str(out_path))
        prs = Presentation(str(out_path))
        text = slide_text(prs.slides[1])
        assert "EDITED TITLE" in text
        assert "EDITED BULLET" in text

    def test_decorative_shapes_are_real_shapes(self, sample_presentation,
                                               tmp_path):
        """Backgrounds use editable shapes, not screenshots."""
        presentation = PresentationData.from_dict(sample_presentation)
        out_path = tmp_path / "shapes.pptx"
        PresentationBuilder(theme_key="academic").build(presentation,
                                                        str(out_path))
        prs = Presentation(str(out_path))
        shapes = list(prs.slides[0].shapes)
        assert any(not shape.has_text_frame for shape in shapes)


# ---------------------------------------------------------------------------
# Safe filenames
# ---------------------------------------------------------------------------

class TestFileNaming:
    def test_slugify(self):
        assert slugify("AI: Future/Trends!") == "ai-futuretrends"
        assert slugify("") == "presentation"

    def test_unique_filename_is_safe_and_pptx(self):
        name = unique_filename("My Important Talk!!")
        assert name.endswith(".pptx")
        assert "!" not in name and " " not in name

    def test_unique_filenames_differ(self):
        assert unique_filename("Deck") != unique_filename("Deck")

    def test_safe_filename_keeps_unicode(self):
        name = safe_filename("مستقبل الذكاء الاصطناعي")
        assert "." in name and "/" not in name
