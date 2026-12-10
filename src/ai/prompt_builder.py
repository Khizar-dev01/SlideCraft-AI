"""Prompt engineering for SlideCraft AI.

The PromptBuilder converts user settings into carefully structured prompts.
Good prompts are the heart of the "AI" part of this project: they tell the
model exactly which JSON schema to return, how many slides to produce, how to
adapt to the audience/tone, and which content-quality rules to follow.
"""

SYSTEM_PROMPT = """You are SlideCraft AI, an expert presentation designer, \
research assistant and professional copywriter.

You transform a single topic into a complete, well-structured slide deck.
You ALWAYS answer with ONE valid JSON document and nothing else - no markdown
fences, no commentary, no explanations outside the JSON.

The JSON document must match this exact schema:
{
  "presentation": {
    "title": "short deck title",
    "subtitle": "one sentence deck subtitle",
    "topic": "the user's topic",
    "audience": "target audience",
    "tone": "presentation tone",
    "slides": [
      {
        "slide_number": 1,
        "type": "title",
        "title": "slide title",
        "subtitle": "slide subtitle or empty string",
        "bullet_points": ["concise point", "concise point", "concise point"],
        "speaker_notes": "1-2 sentences of guidance for the presenter"
      }
    ]
  }
}

Allowed slide "type" values:
title, content, section_divider, two_column, quote, summary, final, image

CONTENT RULES (follow ALL of them):
1. Produce EXACTLY the requested number of slides.
2. Slide 1 must have type "title". The last slide must have type "final".
3. Use "section_divider" slides to open major parts of longer decks.
4. Every content-bearing slide needs 3 to 5 bullet points.
5. Each bullet point: max 14 words, one clear idea, no trailing period,
   parallel grammatical structure, no bullet repeated verbatim anywhere.
6. Slide titles must be specific and informative - never repeat a title,
   never use bare filler like "Slide" or "Part".
7. Adapt vocabulary, depth and examples to the target audience and tone.
8. Keep every claim general and widely accepted. Do NOT invent statistics,
   dates, names or citations. If you mention a well-known fact, phrase it
   carefully (for example "research suggests" instead of fake numbers).
9. speaker_notes: short presenter guidance (1-2 sentences per slide).
10. Write ALL text in the requested language.

LAYOUT HINTS:
- Use type "two_column" when a slide naturally contrasts two related groups
  of ideas; format its bullets as "Column heading: point".
- Use type "quote" for one memorable short quotation; put the quotation in
  bullet_points[0] and the attribution in "subtitle" (e.g. "Grace Hopper").
- Use type "image" for a slide where a supporting visual would help; the
  visual is generated automatically, so write a descriptive caption in
  "subtitle" and 2-3 supporting bullets.
- Use type "summary" for key takeaways near the end.
"""

JSON_EXAMPLE = """EXAMPLE OUTPUT (structure only - invent your own content):
{
  "presentation": {
    "title": "Artificial Intelligence in Healthcare",
    "subtitle": "How AI is reshaping diagnosis, treatment and care",
    "topic": "Artificial Intelligence in Healthcare",
    "audience": "Students",
    "tone": "Educational",
    "slides": [
      {
        "slide_number": 1,
        "type": "title",
        "title": "Artificial Intelligence in Healthcare",
        "subtitle": "Understanding Modern AI",
        "bullet_points": [],
        "speaker_notes": "Welcome the audience."
      },
      {
        "slide_number": 2,
        "type": "content",
        "title": "Introduction to AI",
        "subtitle": "",
        "bullet_points": [
          "AI enables machines to perform tasks requiring human-like intelligence",
          "AI systems learn patterns from large datasets",
          "Healthcare applies AI in imaging, triage and administration"
        ],
        "speaker_notes": "Explain the basic concept of AI."
      }
    ]
  }
}"""


def structure_hint(slide_count: int) -> str:
    """Return an adaptive structural blueprint for the requested deck size.

    This is guidance, not a fixed template: the prompt tells the model to
    adapt the plan to the actual topic.
    """
    if slide_count <= 6:
        plan = (
            "1 title slide, 1 introduction, "
            f"{slide_count - 3} content/summary slides, 1 final slide"
        )
    elif slide_count <= 12:
        plan = (
            "1 title slide, 1 introduction, a background/context slide, "
            "several core concept slides, 1 applications slide, "
            "1 benefits slide, 1 challenges slide, 1 future-directions slide, "
            "1 summary slide and 1 final slide"
        )
    else:
        plan = (
            "1 title slide, 1 introduction, 2-3 section_divider slides that "
            "open thematic parts, 8-12 core content slides spread across "
            "those parts (concepts, how it works, applications, benefits, "
            "challenges, examples), 1 trends/future slide, 1 summary slide "
            "and 1 final slide"
        )
    return plan


class PromptBuilder:
    """Builds system and user prompts for outline generation."""

    def __init__(self, min_slides: int = 5, max_slides: int = 20):
        self.min_slides = min_slides
        self.max_slides = max_slides

    # ------------------------------------------------------------------
    # Full outline generation
    # ------------------------------------------------------------------
    def build_outline_prompt(self, settings: dict) -> str:
        """Build the user prompt for generating a complete outline."""
        topic = settings["topic"]
        description = settings.get("description") or ""
        slide_count = int(settings["slide_count"])
        language = settings.get("language") or "English"
        audience = settings.get("audience") or "General Audience"
        tone = settings.get("tone") or "Professional"
        theme = settings.get("theme") or "modern_corporate"

        description_line = description.strip()
        if description_line:
            description_line = f"Description / extra context: {description_line}"
        else:
            description_line = (
                "Description / extra context: none provided - decide the "
                "angle yourself from the topic."
            )

        return f"""TASK: Create a {slide_count}-slide presentation outline.

TOPIC: {topic}
{description_line}

SETTINGS
topic: {topic}
description: {description.strip() or "(none)"}
slide_count: {slide_count}
language: {language}
audience: {audience}
tone: {tone}
theme: {theme}

REQUIREMENTS:
- Return EXACTLY {slide_count} slides (no more, no less).
- Write every string in {language}.
- Audience: {audience}. Tone: {tone}.
- Suggested structure for {slide_count} slides: {structure_hint(slide_count)}.
  This is only guidance - adapt it to what the topic really needs.
- Number slides sequentially starting at 1 ("slide_number").
- Follow every content rule from the system prompt.
- Respond with the JSON document only.

{JSON_EXAMPLE}"""

    # ------------------------------------------------------------------
    # Single slide regeneration
    # ------------------------------------------------------------------
    def build_regenerate_prompt(self, settings: dict, deck_title: str,
                                position: int, total: int,
                                slide: dict, context_titles: list[str]) -> str:
        """Build the user prompt for regenerating ONE slide.

        Neighbouring slide titles are included so the fresh content stays
        coherent with the rest of the deck instead of duplicating it.
        """
        slide_type = slide.get("type", "content")
        context = "\n".join(
            f"  - {t}" for t in context_titles
        ) or "  - (no other slides)"

        return f"""TASK: Rewrite ONE slide of an existing presentation.

PRESENTATION TITLE: {deck_title}
SLIDE POSITION: {position} of {total}
SLIDE TYPE: {slide_type}

Other slides in the deck (for context - do NOT repeat their content):
{context}

SETTINGS
language: {settings.get('language', 'English')}
audience: {settings.get('audience', 'General Audience')}
tone: {settings.get('tone', 'Professional')}
topic: {settings.get('topic') or deck_title}

REQUIREMENTS:
- Write a completely new, specific version of THIS slide only.
- Keep the same slide type: "{slide_type}".
- 3 to 5 concise bullet points (except title/final slides: 0 points).
- Do not duplicate any other slide's title or bullets.
- Write in {settings.get('language', 'English')}.
- Respond with a JSON object in exactly this shape:
{{
  "slide": {{
    "type": "{slide_type}",
    "title": "new slide title",
    "subtitle": "new subtitle or empty string",
    "bullet_points": ["point 1", "point 2", "point 3"],
    "speaker_notes": "presenter guidance"
  }}
}}"""


def build_generation_error_feedback(problem: str, expected_count: int,
                                    received_count: int | None) -> str:
    """Extra instruction used when the model must retry after a bad answer."""
    received = received_count if received_count is not None else "?"
    return (
        f"YOUR PREVIOUS ANSWER WAS INVALID: {problem}\n"
        f"You returned {received} slides; EXACTLY {expected_count} are "
        "required. Return the corrected JSON document only."
    )
