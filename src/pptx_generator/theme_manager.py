"""Theme definitions for SlideCraft AI presentations.

A theme is a complete design system: background, text and accent colours,
font families, font sizes and shape styles. SlideCraft AI ships with five
themes; users pick one before generation and the whole deck stays visually
consistent.
"""

from dataclasses import dataclass

from pptx.dml.color import RGBColor


def _rgb(hex_string: str) -> RGBColor:
    """Convert a 'RRGGBB' hex string to a python-pptx RGBColor."""
    return RGBColor.from_string(hex_string.lstrip("#").upper())


@dataclass
class Theme:
    """All design tokens for one presentation theme."""

    key: str
    name: str
    description: str
    dark: bool  # used by the web preview to render readable thumbnails

    # Core palette
    background: str
    background_alt: str      # decorative panels / cards
    surface: str             # subtle card fills on light themes
    heading: str
    body: str
    muted: str
    accent: str              # primary accent (bars, bullets, highlights)
    accent2: str             # secondary accent (gradients, chips)
    on_accent: str           # text drawn on top of accent colours

    # Typography
    heading_font: str
    body_font: str

    # Font sizes (pt)
    size_title: int = 40
    size_heading: int = 30
    size_body: int = 18
    size_caption: int = 13

    # Shape style: "bar" | "line" | "strip" | "shapes" | "rules"
    decor_style: str = "bar"

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def rgb(self, token: str) -> RGBColor:
        """RGBColor for a named colour token of this theme."""
        return _rgb(getattr(self, token))

    def preview(self) -> dict:
        """Palette summary for GET /api/themes (used by the web preview)."""
        return {
            "background": f"#{self.background}",
            "backgroundAlt": f"#{self.background_alt}",
            "surface": f"#{self.surface}",
            "heading": f"#{self.heading}",
            "body": f"#{self.body}",
            "muted": f"#{self.muted}",
            "accent": f"#{self.accent}",
            "accent2": f"#{self.accent2}",
            "onAccent": f"#{self.on_accent}",
        }


THEMES: dict[str, Theme] = {
    "modern_corporate": Theme(
        key="modern_corporate",
        name="Modern Corporate",
        description="Navy backgrounds, white typography and blue accents - "
                    "a confident business look.",
        dark=True,
        background="0E2A54", background_alt="16365F", surface="0B2246",
        heading="FFFFFF", body="DCE7F7", muted="9FB4D9",
        accent="3B82F6", accent2="66A3FF", on_accent="FFFFFF",
        heading_font="Segoe UI", body_font="Segoe UI",
        size_title=42, size_heading=30, size_body=18,
        decor_style="bar",
    ),
    "minimalist": Theme(
        key="minimalist",
        name="Minimalist",
        description="White backgrounds, subtle typography and clean layouts.",
        dark=False,
        background="FFFFFF", background_alt="F5F6F8", surface="F5F6F8",
        heading="111827", body="374151", muted="9CA3AF",
        accent="111827", accent2="6B7280", on_accent="FFFFFF",
        heading_font="Calibri Light", body_font="Calibri",
        size_title=40, size_heading=28, size_body=17,
        decor_style="line",
    ),
    "dark_professional": Theme(
        key="dark_professional",
        name="Dark Professional",
        description="Deep dark background with bright cyan accents - made "
                    "for tech and product decks.",
        dark=True,
        background="0B1220", background_alt="121B2C", surface="10192B",
        heading="F8FAFC", body="CBD5E1", muted="64748B",
        accent="22D3EE", accent2="A78BFA", on_accent="0B1220",
        heading_font="Segoe UI", body_font="Segoe UI",
        size_title=42, size_heading=30, size_body=18,
        decor_style="strip",
    ),
    "creative_gradient": Theme(
        key="creative_gradient",
        name="Creative Gradient",
        description="Violet-to-pink gradients with colourful geometric "
                    "shapes for energetic stories.",
        dark=True,
        background="1E1B4B", background_alt="312E81", surface="272464",
        heading="FFFFFF", body="EDE9FE", muted="A5B4FC",
        accent="EC4899", accent2="8B5CF6", on_accent="FFFFFF",
        heading_font="Trebuchet MS", body_font="Trebuchet MS",
        size_title=42, size_heading=30, size_body=18,
        decor_style="shapes",
    ),
    "academic": Theme(
        key="academic",
        name="Academic",
        description="Ivory paper, serif headings and deep green accents - "
                    "structured and scholarly.",
        dark=False,
        background="FDFDFB", background_alt="F2F0EA", surface="F2F0EA",
        heading="1F2937", body="3F3F46", muted="8C8C94",
        accent="1B4D3E", accent2="C89B3C", on_accent="FFFFFF",
        heading_font="Georgia", body_font="Georgia",
        size_title=40, size_heading=28, size_body=17,
        decor_style="rules",
    ),
}

DEFAULT_THEME_KEY = "modern_corporate"


class ThemeManager:
    """Loads themes and exposes them to the API and the generator."""

    def __init__(self, default_key: str = DEFAULT_THEME_KEY):
        self.default_key = default_key

    def get_theme(self, key: str | None) -> Theme:
        """Return the theme for *key*, falling back to the default."""
        if not key:
            return THEMES[self.default_key]
        theme = THEMES.get(key.lower())
        if theme is None:
            return THEMES[self.default_key]
        return theme

    @staticmethod
    def list_themes() -> list[dict]:
        """Public representation for GET /api/themes."""
        themes = []
        for theme in THEMES.values():
            themes.append({
                "key": theme.key,
                "name": theme.name,
                "description": theme.description,
                "dark": theme.dark,
                "colors": theme.preview(),
                "fonts": {
                    "heading": theme.heading_font,
                    "body": theme.body_font,
                },
            })
        return themes
