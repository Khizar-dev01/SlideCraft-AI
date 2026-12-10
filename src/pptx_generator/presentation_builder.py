"""Top-level PowerPoint generation pipeline for SlideCraft AI.

PresentationBuilder is the single entry point the Flask app calls:

    builder = PresentationBuilder(theme_key="creative_gradient",
                                  language="English",
                                  author="Ayesha")
    path = builder.build(presentation_data, "outputs/my_deck.pptx")

It creates a 16:9 Presentation, dispatches every slide to SlideBuilder,
attaches core document properties and saves a real .pptx file.
"""

import io
from datetime import datetime

from pptx import Presentation
from pptx.util import Inches

from src.pptx_generator.slide_builder import SlideBuilder
from src.pptx_generator.theme_manager import ThemeManager
from src.validation.outline_validator import PresentationData


class PresentationBuilder:
    """Builds a complete PPTX file from a validated PresentationData."""

    def __init__(self, theme_key: str | None = None,
                 language: str = "English", author: str = ""):
        self.theme = ThemeManager().get_theme(theme_key)
        self.language = language
        self.author = author

    # ------------------------------------------------------------------
    def build(self, presentation: PresentationData, out_path: str) -> str:
        """Generate the deck and save it to *out_path*. Returns the path."""
        prs = self._new_presentation()
        slide_builder = SlideBuilder(
            prs, self.theme, language=self.language or presentation.language,
            author=self.author or presentation.author,
        )

        for slide_data in presentation.slides:
            slide_builder.build_slide(slide_data.to_dict())

        self._set_core_properties(prs, presentation)
        prs.save(out_path)
        return out_path

    def build_to_bytes(self, presentation: PresentationData) -> bytes:
        """Generate the deck in memory (used for the download endpoint)."""
        prs = self._new_presentation()
        slide_builder = SlideBuilder(
            prs, self.theme, language=self.language or presentation.language,
            author=self.author or presentation.author,
        )
        for slide_data in presentation.slides:
            slide_builder.build_slide(slide_data.to_dict())
        self._set_core_properties(prs, presentation)

        buffer = io.BytesIO()
        prs.save(buffer)
        buffer.seek(0)
        return buffer.getvalue()

    # ------------------------------------------------------------------
    def _new_presentation(self) -> Presentation:
        prs = Presentation()
        # Standard 16:9 widescreen layout.
        prs.slide_width = Inches(13.333)
        prs.slide_height = Inches(7.5)
        return prs

    def _set_core_properties(self, prs: Presentation,
                             presentation: PresentationData) -> None:
        """Attach document metadata (visible in File > Info in PowerPoint)."""
        props = prs.core_properties
        props.title = presentation.title
        props.subject = presentation.topic or presentation.title
        props.author = self.author or presentation.author or "SlideCraft AI"
        props.comments = (
            f"Generated with SlideCraft AI - {self.theme.name} theme - "
            f"{presentation.slide_count} slides"
        )
        props.keywords = "AI, presentation, python-pptx"
        props.created = datetime.now()
