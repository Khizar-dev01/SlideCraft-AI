"""Layout and geometry engine for SlideCraft AI.

The LayoutManager knows WHERE everything goes on a 16:9 slide and WHAT the
background decoration looks like for each theme:

* slide geometry constants (margins, title band, content areas),
* background drawing (solid fills, accent bars, decorative shapes and
  Pillow-generated gradient artwork),
* per-slide-type content boxes with overflow-aware sizes.

All text stays in real PowerPoint text boxes - only decorative backgrounds
may use generated imagery, never slide content.
"""

import os
import tempfile

from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN
from pptx.util import Emu, Inches, Pt

from src.pptx_generator.theme_manager import Theme

# ---------------------------------------------------------------------------
# Slide geometry (inches) - standard 16:9 widescreen
# ---------------------------------------------------------------------------

SLIDE_WIDTH_IN = 13.333
SLIDE_HEIGHT_IN = 7.5

MARGIN_IN = 0.7
CONTENT_TOP_IN = 1.85          # below title band
CONTENT_BOTTOM_IN = SLIDE_HEIGHT_IN - 0.7
CONTENT_WIDTH_IN = SLIDE_WIDTH_IN - 2 * MARGIN_IN
CONTENT_HEIGHT_IN = CONTENT_BOTTOM_IN - CONTENT_TOP_IN

TITLE_BOX = (MARGIN_IN, 0.55, CONTENT_WIDTH_IN, 1.0)
SUBTITLE_BOX = (MARGIN_IN, 1.55, CONTENT_WIDTH_IN, 0.45)

#: Two-column split with a gutter between the cards.
COLUMN_GUTTER_IN = 0.5
COLUMN_WIDTH_IN = (CONTENT_WIDTH_IN - COLUMN_GUTTER_IN) / 2
LEFT_COLUMN_BOX = (MARGIN_IN, CONTENT_TOP_IN, COLUMN_WIDTH_IN, CONTENT_HEIGHT_IN)
RIGHT_COLUMN_BOX = (MARGIN_IN + COLUMN_WIDTH_IN + COLUMN_GUTTER_IN,
                    CONTENT_TOP_IN, COLUMN_WIDTH_IN, CONTENT_HEIGHT_IN)

#: Image slide: artwork left, supporting text right.
IMAGE_BOX = (MARGIN_IN, CONTENT_TOP_IN, 6.9, CONTENT_HEIGHT_IN - 0.55)
IMAGE_TEXT_BOX = (MARGIN_IN + 7.35, CONTENT_TOP_IN, 4.0, CONTENT_HEIGHT_IN)


def add_rectangle(slide, x: float, y: float, w: float, h: float,
                  fill_hex: str, line: bool = False):
    """Add a solid rectangle shape at the given inch coordinates."""
    shape = slide.shapes.add_shape(
        MSO_SHAPE.RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h)
    )
    shape.fill.solid()
    from src.pptx_generator.theme_manager import _rgb
    shape.fill.fore_color.rgb = _rgb(fill_hex)
    if not line:
        shape.line.fill.background()
    shape.shadow.inherit = False
    return shape


def add_oval(slide, x: float, y: float, w: float, h: float, fill_hex: str):
    """Add a solid oval (used by the creative theme decoration)."""
    shape = slide.shapes.add_shape(
        MSO_SHAPE.OVAL, Inches(x), Inches(y), Inches(w), Inches(h)
    )
    shape.fill.solid()
    from src.pptx_generator.theme_manager import _rgb
    shape.fill.fore_color.rgb = _rgb(fill_hex)
    shape.line.fill.background()
    shape.shadow.inherit = False
    return shape


def add_textbox(slide, x: float, y: float, w: float, h: float):
    """Add an empty text box and return its text frame."""
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    box.text_frame.word_wrap = True
    return box


class LayoutManager:
    """Draws theme-consistent backgrounds and supplies layout boxes."""

    def __init__(self, theme: Theme, language: str = "English"):
        self.theme = theme
        self.language = language

    # ------------------------------------------------------------------
    # Backgrounds
    # ------------------------------------------------------------------
    def draw_background(self, slide, variant: str = "content") -> None:
        """Paint the slide background + theme decoration.

        variant: "content" | "title" | "divider" | "final"
        """
        theme = self.theme
        add_rectangle(slide, 0, 0, SLIDE_WIDTH_IN, SLIDE_HEIGHT_IN,
                      theme.background)

        if theme.decor_style == "shapes" or variant in ("title", "divider"):
            # Creative theme always gets artwork; title/divider variants of
            # any theme get a Pillow gradient panel for a premium feel.
            self._draw_artwork(slide, variant)

        if theme.decor_style == "bar":
            add_rectangle(slide, 0, 0, 0.16, SLIDE_HEIGHT_IN, theme.accent)
        elif theme.decor_style == "strip":
            add_rectangle(slide, 0, 0, SLIDE_WIDTH_IN, 0.12, theme.accent)
        elif theme.decor_style == "line":
            add_rectangle(slide, MARGIN_IN, 0.45, 1.6, 0.035, theme.accent2)
        elif theme.decor_style == "rules":
            add_rectangle(slide, MARGIN_IN, 0.42, CONTENT_WIDTH_IN, 0.02,
                          theme.accent2)
        elif theme.decor_style == "shapes":
            # A couple of geometric accents that never overlap text areas.
            add_oval(slide, SLIDE_WIDTH_IN - 2.3, -1.2, 3.4, 3.4,
                     theme.background_alt)
            add_oval(slide, -1.0, SLIDE_HEIGHT_IN - 1.6, 2.6, 2.6,
                     theme.accent2)

    def _draw_artwork(self, slide, variant: str) -> None:
        """Add generated gradient artwork for premium-looking slides."""
        png_path = generate_gradient_artwork(
            self.theme,
            width=1920,
            height=int(1920 * SLIDE_HEIGHT_IN / SLIDE_WIDTH_IN),
            style="full" if variant == "title" else "panel",
        )
        if variant == "title":
            slide.shapes.add_picture(png_path, 0, 0,
                                     Emu(Inches(SLIDE_WIDTH_IN)),
                                     Emu(Inches(SLIDE_HEIGHT_IN)))
        else:  # panel behind the right half of divider slides
            panel_w = 5.2
            slide.shapes.add_picture(
                png_path,
                Inches(SLIDE_WIDTH_IN - panel_w), 0,
                Emu(Inches(panel_w)), Emu(Inches(SLIDE_HEIGHT_IN)),
            )
        # The temp file can be deleted once python-pptx has copied it in.
        try:
            os.remove(png_path)
        except OSError:
            pass

    # ------------------------------------------------------------------
    # Content boxes per slide type
    # ------------------------------------------------------------------
    def boxes(self, slide_type: str) -> dict[str, tuple[float, float, float, float]]:
        """Named layout boxes (x, y, w, h in inches) for a slide type."""
        theme = self.theme
        if slide_type == "title":
            return {
                "title": (1.1, 2.3, SLIDE_WIDTH_IN - 2.2, 1.9),
                "subtitle": (1.1, 4.25, SLIDE_WIDTH_IN - 2.2, 0.7),
                "meta": (1.1, 6.35, SLIDE_WIDTH_IN - 2.2, 0.4),
            }
        if slide_type == "section_divider":
            return {
                "number": (1.0, 1.6, 2.0, 1.1),
                "title": (1.0, 2.8, 6.6, 1.4),
                "subtitle": (1.0, 4.3, 6.2, 0.9),
            }
        if slide_type == "two_column":
            return {
                "title": TITLE_BOX,
                "left": LEFT_COLUMN_BOX,
                "right": RIGHT_COLUMN_BOX,
            }
        if slide_type == "quote":
            return {
                "mark": (1.2, 1.05, 2.0, 1.6),
                "quote": (1.6, 2.3, SLIDE_WIDTH_IN - 3.2, 2.6),
                "attribution": (1.6, 5.1, SLIDE_WIDTH_IN - 3.2, 0.5),
            }
        if slide_type == "image":
            return {
                "title": TITLE_BOX,
                "image": IMAGE_BOX,
                "text": IMAGE_TEXT_BOX,
            }
        if slide_type == "final":
            return {
                "title": (1.1, 2.6, SLIDE_WIDTH_IN - 2.2, 1.3),
                "subtitle": (1.1, 4.0, SLIDE_WIDTH_IN - 2.2, 0.8),
                "meta": (1.1, 6.3, SLIDE_WIDTH_IN - 2.2, 0.4),
            }
        # content + summary share the standard layout
        return {
            "title": TITLE_BOX,
            "subtitle": SUBTITLE_BOX,
            "body": (MARGIN_IN + 0.15, CONTENT_TOP_IN + 0.25,
                     CONTENT_WIDTH_IN - 0.3, CONTENT_HEIGHT_IN - 0.35),
        }

    def accent_chips(self, slide, labels: list[str]) -> None:
        """Small rounded chips bottom-left (used on final/summary slides)."""
        x = MARGIN_IN
        y = SLIDE_HEIGHT_IN - 0.55
        for label in labels[:3]:
            chip = slide.shapes.add_shape(
                MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y),
                Inches(max(1.2, 0.22 * len(label) + 0.5)), Inches(0.34)
            )
            chip.fill.solid()
            from src.pptx_generator.theme_manager import _rgb
            chip.fill.fore_color.rgb = _rgb(self.theme.background_alt)
            chip.line.fill.background()
            chip.shadow.inherit = False
            tf = chip.text_frame
            tf.word_wrap = False
            p = tf.paragraphs[0]
            p.alignment = PP_ALIGN.CENTER
            run = p.add_run()
            run.text = label
            from src.pptx_generator.typography import set_font
            set_font(run.font, name=self.theme.body_font, size=Pt(11),
                     color=_rgb(self.theme.muted))
            x += chip.width / 914400 + 0.25


# ---------------------------------------------------------------------------
# Pillow artwork generation
# ---------------------------------------------------------------------------

def generate_gradient_artwork(theme: Theme, width: int = 1920,
                              height: int = 1080,
                              style: str = "full") -> str:
    """Render a smooth two-colour gradient with soft geometric accents.

    Uses Pillow (already in the project stack). Returns the path to a temp
    PNG; the caller embeds it with python-pptx and deletes the file.
    """
    from PIL import Image, ImageDraw

    top = _hex_to_rgb_tuple(theme.accent2 if style == "full"
                            else theme.background_alt)
    bottom = _hex_to_rgb_tuple(theme.accent if style == "full"
                               else theme.accent)

    image = Image.new("RGB", (width, height))
    draw = ImageDraw.Draw(image)
    for row in range(height):
        blend = row / max(1, height - 1)
        colour = tuple(
            int(top[c] + (bottom[c] - top[c]) * blend) for c in range(3)
        )
        draw.line([(0, row), (width, row)], fill=colour)

    # Soft geometric accents (circles slightly lighter than the gradient).
    accent = _hex_to_rgb_tuple(theme.background if style == "full"
                               else theme.accent2)
    for cx, cy, r, alpha in ((width * 0.85, height * 0.2, 260, 40),
                             (width * 0.15, height * 0.8, 200, 36),
                             (width * 0.7, height * 0.85, 120, 48)):
        overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        overlay_draw = ImageDraw.Draw(overlay)
        overlay_draw.ellipse(
            (cx - r, cy - r, cx + r, cy + r),
            fill=accent + (alpha,),
        )
        image = Image.alpha_composite(image.convert("RGBA"),
                                      overlay).convert("RGB")

    tmp_dir = tempfile.gettempdir()
    path = os.path.join(tmp_dir, f"slidecraft_art_{theme.key}_{style}.png")
    image.save(path, "PNG")
    return path


def _hex_to_rgb_tuple(hex_string: str) -> tuple[int, int, int]:
    value = hex_string.lstrip("#")
    return (int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16))
