"""Slide construction engine for SlideCraft AI.

SlideBuilder turns validated outline slides into real, fully editable
PowerPoint objects (text boxes, shapes, pictures and notes) - one builder
method per slide type:

A. title slide          B. section divider      C. content slide
D. two-column slide     E. quote slide          F. image slide
G. summary slide        H. final slide
"""

from datetime import date

from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

from src.pptx_generator.layout_manager import (
    SLIDE_WIDTH_IN,
    LayoutManager,
    add_rectangle,
)
from src.pptx_generator.theme_manager import Theme, _rgb
from src.pptx_generator.typography import (
    bullet_font_size,
    language_font,
    set_font,
    title_font_size,
    title_slide_font_size,
    truncate_text,
)

_BULLET_PREFIX = "\u2022  "  # "•" - renders reliably in PowerPoint


class SlideBuilder:
    """Builds slides of a presentation in the selected theme."""

    def __init__(self, prs, theme: Theme, language: str = "English",
                 author: str = ""):
        self.prs = prs
        self.theme = theme
        self.language = language
        self.author = author
        self.layout = LayoutManager(theme, language)
        self.ea_font = language_font(language)

    # ------------------------------------------------------------------
    # Dispatch
    # ------------------------------------------------------------------
    def build_slide(self, slide_data: dict):
        """Add one slide to the presentation and return the slide object."""
        slide_type = slide_data.get("type", "content")
        builder = getattr(self, f"_build_{slide_type}", self._build_content)
        slide = self.prs.slides.add_slide(self.prs.slide_layouts[6])  # blank
        builder(slide, slide_data)
        notes = slide_data.get("speaker_notes", "")
        if notes:
            slide.notes_slide.notes_text_frame.text = notes
        return slide

    # ------------------------------------------------------------------
    # Shared helpers
    # ------------------------------------------------------------------
    def _heading(self, slide, slide_data: dict):
        """Standard title (+ optional subtitle) band for content slides."""
        boxes = self.layout.boxes("content")
        x, y, w, h = boxes["title"]
        title = truncate_text(slide_data.get("title", ""), 90)
        size = title_font_size(title, w, h, self.theme.size_heading)
        tf = self._add_text(slide, x, y, w, h)
        self._para(tf, title, size=size, bold=True, color=self.theme.heading,
                   font=self.theme.heading_font, ea=self.ea_font)
        subtitle = slide_data.get("subtitle", "")
        if subtitle:
            sx, sy, sw, sh = boxes["subtitle"]
            stf = self._add_text(slide, sx, sy, sw, sh)
            self._para(stf, truncate_text(subtitle, 160),
                       size=self.theme.size_caption + 1,
                       color=self.theme.muted, font=self.theme.body_font,
                       ea=self.ea_font)

    def _add_text(self, slide, x, y, w, h):
        box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w),
                                       Inches(h))
        tf = box.text_frame
        tf.word_wrap = True
        return tf

    def _para(self, tf, text, *, size=None, bold=None, italic=None,
              color=None, font=None, ea=None, align=PP_ALIGN.LEFT,
              space_after=None, first=True, bullet=False):
        """Append (or fill the first) paragraph in a text frame."""
        if first and not tf.paragraphs[0].runs:
            paragraph = tf.paragraphs[0]
        else:
            paragraph = tf.add_paragraph()
        paragraph.alignment = align
        if space_after is not None:
            paragraph.space_after = Pt(space_after)
        paragraph.line_spacing = 1.15

        if bullet:
            marker = paragraph.add_run()
            marker.text = _BULLET_PREFIX
            set_font(marker.font, name=font or self.theme.body_font,
                     size=size, bold=True, color=_rgb(self.theme.accent),
                     ea=ea)
        run = paragraph.add_run()
        run.text = text
        set_font(run.font, name=font or self.theme.body_font, size=size,
                 bold=bold, italic=italic, color=_rgb(color or
                                                      self.theme.body),
                 ea=ea)
        return paragraph

    def _meta_line(self, slide, x, y, w, h, extra: str = ""):
        """Small footer line: author + date (title/final slides)."""
        today = date.today().strftime("%B %d, %Y")
        parts = [part for part in (self.author, today, extra) if part]
        if not parts:
            return
        tf = self._add_text(slide, x, y, w, h)
        self._para(tf, "   |   ".join(parts), size=Pt(12),
                   color=self.theme.muted, font=self.theme.body_font,
                   ea=self.ea_font, align=PP_ALIGN.CENTER)

    # ------------------------------------------------------------------
    # A. Title slide
    # ------------------------------------------------------------------
    def _build_title(self, slide, slide_data: dict):
        self.layout.draw_background(slide, variant="title")
        boxes = self.layout.boxes("title")

        # Accent rule above the title.
        add_rectangle(slide, 1.1, 1.95, 1.5, 0.06, self.theme.accent)

        title = truncate_text(slide_data.get("title", ""), 90)
        x, y, w, h = boxes["title"]
        size = title_slide_font_size(title, w, h, self.theme.size_title)
        tf = self._add_text(slide, x, y, w, h)
        self._para(tf, title, size=Pt(size), bold=True,
                   color=self.theme.heading, font=self.theme.heading_font,
                   ea=self.ea_font)

        subtitle = slide_data.get("subtitle", "")
        if subtitle:
            sx, sy, sw, sh = boxes["subtitle"]
            self._para(self._add_text(slide, sx, sy, sw, sh),
                       truncate_text(subtitle, 160),
                       size=Pt(self.theme.size_body + 2),
                       color=self.theme.muted, font=self.theme.body_font,
                       ea=self.ea_font)

        mx, my, mw, mh = boxes["meta"]
        self._meta_line(slide, mx, my, mw, mh)

    # ------------------------------------------------------------------
    # B. Section divider
    # ------------------------------------------------------------------
    def _build_section_divider(self, slide, slide_data: dict):
        self.layout.draw_background(slide, variant="divider")
        boxes = self.layout.boxes("section_divider")

        # Big outline number (position of the section in the deck).
        number = str(slide_data.get("slide_number", 1)).zfill(2)
        nx, ny, nw, nh = boxes["number"]
        ntf = self._add_text(slide, nx, ny, nw, nh)
        self._para(ntf, number, size=Pt(54), bold=True,
                   color=self.theme.accent, font=self.theme.heading_font,
                   ea=self.ea_font)

        title = truncate_text(slide_data.get("title", ""), 60)
        tx, ty, tw, th = boxes["title"]
        tf = self._add_text(slide, tx, ty, tw, th)
        self._para(tf, title, size=Pt(self.theme.size_title), bold=True,
                   color=self.theme.heading, font=self.theme.heading_font,
                   ea=self.ea_font)

        subtitle = slide_data.get("subtitle", "")
        if subtitle:
            sx, sy, sw, sh = boxes["subtitle"]
            self._para(self._add_text(slide, sx, sy, sw, sh),
                       truncate_text(subtitle, 120),
                       size=Pt(self.theme.size_body),
                       color=self.theme.muted, font=self.theme.body_font,
                       ea=self.ea_font)

    # ------------------------------------------------------------------
    # C. Content slide
    # ------------------------------------------------------------------
    def _build_content(self, slide, slide_data: dict):
        self.layout.draw_background(slide, variant="content")
        self._heading(slide, slide_data)
        self._bullet_body(slide, slide_data, box_key="body")

    def _bullet_body(self, slide, slide_data: dict, box_key: str) -> None:
        bullets = [truncate_text(b) for b in
                   slide_data.get("bullet_points", [])]
        if not bullets:
            return
        x, y, w, h = self.layout.boxes("content")[box_key]
        # Title space is already accounted for; fit bullets to the body box.
        size = bullet_font_size(bullets, w - 0.3, h,
                                base_size=self.theme.size_body)
        tf = self._add_text(slide, x, y, w, h)
        tf.vertical_anchor = MSO_ANCHOR.TOP
        for index, bullet in enumerate(bullets):
            self._para(
                tf, bullet, size=Pt(size), font=self.theme.body_font,
                ea=self.ea_font, bullet=True, first=(index == 0),
                space_after=10,
            )

    # ------------------------------------------------------------------
    # D. Two-column slide
    # ------------------------------------------------------------------
    def _build_two_column(self, slide, slide_data: dict):
        self.layout.draw_background(slide, variant="content")
        self._heading(slide, slide_data)

        groups = self._split_columns(slide_data.get("bullet_points", []))
        boxes = self.layout.boxes("two_column")
        for column_index, group in enumerate(groups[:2]):
            key = "left" if column_index == 0 else "right"
            x, y, w, h = boxes[key]

            # Card surface behind each column.
            add_rectangle(slide, x - 0.12, y - 0.1, w + 0.24, h + 0.25,
                          self.theme.background_alt)

            tf = self._add_text(slide, x, y, w, h - 0.3)
            first = True
            if group["heading"]:
                self._para(tf, truncate_text(group["heading"], 40),
                           size=Pt(self.theme.size_heading - 4), bold=True,
                           color=self.theme.accent,
                           font=self.theme.heading_font, ea=self.ea_font,
                           first=first, space_after=8)
                first = False
            bullets = group["bullets"]
            size = bullet_font_size(bullets, w - 0.3, h - 0.8,
                                    base_size=self.theme.size_body - 1)
            for bullet in bullets:
                self._para(tf, bullet, size=Pt(size),
                           font=self.theme.body_font, ea=self.ea_font,
                           bullet=True, first=first, space_after=8)
                first = False

    @staticmethod
    def _split_columns(bullets: list[str]) -> list[dict]:
        """Split bullets into two labelled columns.

        Convention produced by the prompt: "Heading: point" bullets group
        under their heading. Without headings the list splits in half.
        """
        groups: list[dict] = []
        for bullet in bullets:
            if ":" in bullet[:40]:
                heading, text = bullet.split(":", 1)
                heading, text = heading.strip(), text.strip()
                if groups and groups[-1]["heading"] == heading:
                    groups[-1]["bullets"].append(text)
                    continue
                groups.append({"heading": heading, "bullets": [text]})
                continue
            if groups and not groups[-1]["heading"]:
                groups[-1]["bullets"].append(bullet)
            elif not groups:
                groups.append({"heading": "", "bullets": [bullet]})
            else:
                groups.append({"heading": "", "bullets": [bullet]})

        if len(groups) == 1:
            # No explicit headings: split the bullets into two halves.
            bullets_list = groups[0]["bullets"]
            half = (len(bullets_list) + 1) // 2
            groups = [
                {"heading": "", "bullets": bullets_list[:half]},
                {"heading": "", "bullets": bullets_list[half:]},
            ]
        if len(groups) >= 2:
            return [groups[0], groups[1]]
        filler = {"heading": "", "bullets": []}
        return (groups + [filler, filler])[:2]

    # ------------------------------------------------------------------
    # E. Quote slide
    # ------------------------------------------------------------------
    def _build_quote(self, slide, slide_data: dict):
        self.layout.draw_background(slide, variant="content")
        boxes = self.layout.boxes("quote")

        bullets = slide_data.get("bullet_points", [])
        quote = bullets[0] if bullets else slide_data.get("title", "")
        quote = truncate_text(quote, 220)

        attribution = slide_data.get("subtitle", "")
        for candidate in bullets[1:]:
            if candidate.startswith("—") or candidate.startswith("- "):
                attribution = candidate.lstrip("—- ")
                break

        # Decorative oversized quotation mark.
        mx, my, mw, mh = boxes["mark"]
        mtf = self._add_text(slide, mx, my, mw, mh)
        self._para(mtf, "\u201C", size=Pt(88), bold=True,
                   color=self.theme.accent, font=self.theme.heading_font)

        qtf = self._add_text(slide, boxes["quote"][0], boxes["quote"][1],
                             boxes["quote"][2], boxes["quote"][3])
        qsize = title_font_size(quote, boxes["quote"][2],
                                boxes["quote"][3], 26)
        self._para(qtf, quote, size=Pt(qsize), italic=True,
                   color=self.theme.heading, font=self.theme.body_font,
                   ea=self.ea_font)

        if attribution:
            atf = self._add_text(slide, boxes["attribution"][0],
                                 boxes["attribution"][1],
                                 boxes["attribution"][2],
                                 boxes["attribution"][3])
            self._para(atf, f"\u2014 {truncate_text(attribution, 60)}",
                       size=Pt(self.theme.size_body - 2),
                       color=self.theme.accent2, font=self.theme.body_font,
                       ea=self.ea_font, align=PP_ALIGN.CENTER)

    # ------------------------------------------------------------------
    # F. Image slide (decorative artwork + supporting text)
    # ------------------------------------------------------------------
    def _build_image(self, slide, slide_data: dict):
        self.layout.draw_background(slide, variant="content")
        self._heading(slide, slide_data)

        boxes = self.layout.boxes("image")
        ix, iy, iw, ih = boxes["image"]
        from src.pptx_generator.layout_manager import generate_gradient_artwork
        artwork = generate_gradient_artwork(self.theme, width=1380,
                                            height=950, style="panel")
        slide.shapes.add_picture(artwork, Inches(ix), Inches(iy),
                                 Inches(iw), Inches(ih))

        # Caption under the artwork.
        caption = slide_data.get("subtitle") or slide_data.get("title", "")
        if caption:
            ctf = self._add_text(slide, ix, iy + ih + 0.08, iw, 0.4)
            self._para(ctf, truncate_text(caption, 90),
                       size=Pt(self.theme.size_caption),
                       color=self.theme.muted, font=self.theme.body_font,
                       ea=self.ea_font, align=PP_ALIGN.CENTER)

        bullets = slide_data.get("bullet_points", [])
        if bullets:
            tx, ty, tw, th = boxes["text"]
            bullets = [truncate_text(b) for b in bullets]
            size = bullet_font_size(bullets, tw - 0.2, th,
                                    base_size=self.theme.size_body - 1)
            tf = self._add_text(slide, tx, ty, tw, th)
            for index, bullet in enumerate(bullets):
                self._para(tf, bullet, size=Pt(size),
                           font=self.theme.body_font, ea=self.ea_font,
                           bullet=True, first=(index == 0), space_after=9)

    # ------------------------------------------------------------------
    # G. Summary slide
    # ------------------------------------------------------------------
    def _build_summary(self, slide, slide_data: dict):
        self.layout.draw_background(slide, variant="content")
        self._heading(slide, slide_data)

        bullets = [truncate_text(b) for b in
                   slide_data.get("bullet_points", [])]
        if not bullets:
            return
        boxes = self.layout.boxes("summary")
        x, y, w, h = boxes["body"]
        size = bullet_font_size(bullets, w - 1.0, h,
                                base_size=self.theme.size_body)
        tf = self._add_text(slide, x, y, w, h)
        for index, bullet in enumerate(bullets):
            # Numbered takeaway chip: "01" accent run + text run.
            paragraph = tf.paragraphs[0] if index == 0 else tf.add_paragraph()
            paragraph.space_after = Pt(12)
            paragraph.line_spacing = 1.15
            number_run = paragraph.add_run()
            number_run.text = f"{index + 1:02d}   "
            set_font(number_run.font, name=self.theme.heading_font,
                     size=Pt(size), bold=True, color=_rgb(self.theme.accent),
                     ea=self.ea_font)
            text_run = paragraph.add_run()
            text_run.text = bullet
            set_font(text_run.font, name=self.theme.body_font,
                     size=Pt(size), color=_rgb(self.theme.body),
                     ea=self.ea_font)

    # ------------------------------------------------------------------
    # H. Final slide
    # ------------------------------------------------------------------
    def _build_final(self, slide, slide_data: dict):
        self.layout.draw_background(slide, variant="final")
        boxes = self.layout.boxes("final")

        title = truncate_text(slide_data.get("title", "Thank You"), 60) \
            or "Thank You"
        x, y, w, h = boxes["title"]
        size = title_slide_font_size(title, w, h, self.theme.size_title + 6)
        tf = self._add_text(slide, x, y, w, h)
        self._para(tf, title, size=Pt(size), bold=True,
                   color=self.theme.heading, font=self.theme.heading_font,
                   ea=self.ea_font, align=PP_ALIGN.CENTER)

        subtitle = slide_data.get("subtitle", "")
        if subtitle:
            sx, sy, sw, sh = boxes["subtitle"]
            self._para(self._add_text(slide, sx, sy, sw, sh),
                       truncate_text(subtitle, 140),
                       size=Pt(self.theme.size_body),
                       color=self.theme.muted, font=self.theme.body_font,
                       ea=self.ea_font, align=PP_ALIGN.CENTER)

        mx, my, mw, mh = boxes["meta"]
        self._meta_line(slide, mx, my, mw, mh)

        # Small accent underline centered under the thank-you message.
        add_rectangle(slide, SLIDE_WIDTH_IN / 2 - 0.75, y - 0.35, 1.5, 0.06,
                      self.theme.accent)
