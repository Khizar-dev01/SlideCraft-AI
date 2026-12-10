"""Typography engine for SlideCraft AI.

Handles everything font-related that keeps slides readable:

* text-fitting estimates (so long bullets shrink gracefully but never below
  a readable minimum size),
* font application helpers (including East-Asian typefaces for Chinese and
  Japanese content),
* simple length caps used before content reaches the slide.
"""

import math

from pptx.util import Length, Pt

# ---------------------------------------------------------------------------
# Readability limits (the project rules forbid microscopic text)
# ---------------------------------------------------------------------------

MIN_BODY_SIZE = 14
MIN_HEADING_SIZE = 20
MIN_TITLE_SIZE = 26
MAX_BULLET_LENGTH = 140
MAX_TITLE_LENGTH = 90

# Rough average glyph width relative to font size (works well enough for
# fitting estimates without measuring every character).
CHAR_WIDTH_RATIO = 0.52
LINE_HEIGHT_FACTOR = 1.32


def wrap_line_count(text: str, font_size_pt: float, width_inches: float,
                    char_ratio: float = CHAR_WIDTH_RATIO) -> int:
    """Estimate how many rendered lines a text needs at a given size."""
    if not text:
        return 1
    chars_per_line = max(
        8, int(width_inches * 72 / (font_size_pt * char_ratio))
    )
    return max(1, math.ceil(len(text) / chars_per_line))


def fit_font_size(items: list[str], width_inches: float,
                  height_inches: float, base_size: int,
                  min_size: int = MIN_BODY_SIZE,
                  extra_height_in: float = 0.0,
                  gap_factor: float = 0.45) -> int:
    """Find the largest size in [min_size, base_size] where *items* fit.

    Every item is estimated as its wrapped line count; total height is the
    sum of line heights plus a spacing gap per item. If nothing fits even at
    ``min_size`` the minimum size is returned (readability always wins over
    cramming).
    """
    size = base_size
    while size > min_size:
        total_height = extra_height_in
        for text in items:
            lines = wrap_line_count(text, size, width_inches)
            total_height += lines * size * LINE_HEIGHT_FACTOR / 72
            total_height += size * gap_factor / 72
        if total_height <= height_inches:
            return size
        size -= 1
    return min_size


def bullet_font_size(bullets: list[str], width_inches: float,
                     height_inches: float, base_size: int = 18) -> int:
    """Font size for a bullet list (thin wrapper around fit_font_size)."""
    return fit_font_size(bullets, width_inches, height_inches, base_size)


def title_font_size(title: str, width_inches: float,
                    height_inches: float, base_size: int = 30) -> int:
    """Font size for a slide heading, capped by a readable minimum."""
    lines = max(1, len(title) / 60)  # headings wrap at ~2 lines max
    size = base_size
    while size > MIN_HEADING_SIZE:
        needed = wrap_line_count(title, size, width_inches) * \
            size * LINE_HEIGHT_FACTOR / 72
        if needed <= height_inches * lines:
            return size
        size -= 1
    return MIN_HEADING_SIZE


def title_slide_font_size(title: str, width_inches: float,
                          height_inches: float, base_size: int = 42) -> int:
    """Font size for the big title on a title slide."""
    size = base_size
    while size > MIN_TITLE_SIZE:
        needed = wrap_line_count(title, size, width_inches) * \
            size * LINE_HEIGHT_FACTOR / 72
        if needed <= height_inches:
            return size
        size -= 1
    return MIN_TITLE_SIZE


# ---------------------------------------------------------------------------
# Language-aware font selection
# ---------------------------------------------------------------------------

#: East-Asian typeface used when the deck language uses CJK glyphs.
CJK_FONT = "Microsoft YaHei"
LANGUAGE_EA_FONT = {
    "chinese": CJK_FONT,
    "japanese": "Yu Gothic",
    "korean": "Malgun Gothic",
}


def language_font(language: str) -> str | None:
    """Return the East-Asian typeface name for a deck language (or None)."""
    return LANGUAGE_EA_FONT.get((language or "").strip().lower())


def truncate_text(text: str, max_length: int = MAX_BULLET_LENGTH) -> str:
    """Hard cap a string, marking the cut with an ellipsis."""
    text = (text or "").strip()
    if len(text) <= max_length:
        return text
    return text[: max_length - 3].rstrip() + "..."


# ---------------------------------------------------------------------------
# python-pptx helpers
# ---------------------------------------------------------------------------

def set_font(font, name: str | None = None, size=None,
             bold: bool | None = None, italic: bool | None = None,
             color=None, ea: str | None = None) -> None:
    """Apply font properties to a python-pptx Font object.

    ``size`` accepts plain points (int/float) or a python-pptx Length such
    as ``Pt(18)``. ``ea`` sets the East-Asian typeface (needed so
    Chinese/Japanese glyphs render with a proper font in PowerPoint instead
    of a fallback).
    """
    if name is not None:
        font.name = name
    if size is not None:
        font.size = size if isinstance(size, Length) else Pt(int(size))
    if bold is not None:
        font.bold = bold
    if italic is not None:
        font.italic = italic
    if color is not None:
        font.color.rgb = color
    if ea:
        _set_east_asian_font(font, ea)


def _set_east_asian_font(font, name: str) -> None:
    """Set the a:ea (East Asian) typeface on a font's underlying XML."""
    from pptx.oxml.ns import qn

    rPr = font._rPr  # the CT_TextCharacterProperties element
    ea = rPr.find(qn("a:ea"))
    if ea is None:
        ea = rPr.makeelement(qn("a:ea"), {})
        latin = rPr.find(qn("a:latin"))
        if latin is not None:
            latin.addnext(ea)  # schema order: latin, ea, cs
        else:
            rPr.append(ea)
    ea.set("typeface", name)
