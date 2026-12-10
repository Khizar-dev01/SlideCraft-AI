# SlideCraft AI

### From Ideas to Presentations in Seconds.

SlideCraft AI is a web application that turns a single topic into a complete, structured and **fully editable Microsoft PowerPoint (.pptx) presentation**. You choose the topic, slide count, language, audience, tone and theme — a real Large Language Model (LLM) writes the content, and the python-pptx library builds the actual PowerPoint file on the server.

> This project was built as a **medium-level internship assignment for Pynexia Technology**.

---

## Table of contents

1. [Project overview](#project-overview)
2. [Assignment objectives](#assignment-objectives)
3. [Features](#features)
4. [Technology stack](#technology-stack)
5. [System architecture](#system-architecture)
6. [How the AI content generation works](#how-the-ai-content-generation-works)
7. [NLP techniques used](#nlp-techniques-used)
8. [Presentation generation workflow](#presentation-generation-workflow)
9. [python-pptx implementation](#python-pptx-implementation)
10. [Installation](#installation)
11. [AI provider configuration](#ai-provider-configuration)
12. [Environment variables](#environment-variables)
13. [Running the app locally](#running-the-app-locally)
14. [How to generate a presentation](#how-to-generate-a-presentation)
15. [PowerPoint export](#powerpoint-export)
16. [Testing](#testing)
17. [Screenshots](#screenshots)
18. [Project structure](#project-structure)
19. [Known limitations](#known-limitations)

---

## Project overview

Most "text to PPT" tools simply paste your words into fixed templates. SlideCraft AI is different:

1. **The content is genuinely written by an AI model.** A provider-independent LLM layer (Google Gemini, or any OpenAI-compatible API such as OpenAI, DeepSeek or GLM) receives a carefully engineered prompt and returns a structured JSON outline: titles, sections, bullet points and speaker notes.
2. **The outline is validated, never trusted blindly.** Invalid JSON, missing fields, empty titles, repeated bullets, wrong slide counts and unknown slide types are all caught and repaired or rejected.
3. **You stay in control.** A visual outline editor lets you edit every title, subtitle, bullet and note, reorder/add/delete slides, and regenerate any single slide with AI before exporting.
4. **The export is a real PowerPoint file.** python-pptx builds genuine, editable text boxes, shapes, pictures and speaker notes on 16:9 slides — no PowerPoint installation needed on the server, no screenshots, no fake files.

---

## Assignment objectives

| Objective | Where it is implemented |
|---|---|
| Topic → structured presentation | `src/ai/` (prompt builder, provider, parser, generator) |
| Configurable LLM provider, no hardcoded keys | `src/ai/provider.py`, `config.py`, `.env.example` |
| Structured JSON output + validation | `src/ai/response_parser.py`, `src/validation/outline_validator.py` |
| Real editable PPTX generation | `src/pptx_generator/` (python-pptx) |
| Multiple professional themes | `src/pptx_generator/theme_manager.py` (5 themes) |
| Intelligent layouts + overflow protection | `src/pptx_generator/layout_manager.py`, `typography.py` |
| Outline editing before export | Outline editor in `static/js/app.js` |
| REST API | `app.py` (6 endpoints) |
| Automated tests | `tests/` (100 pytest tests) |
| Documentation | This README + `docs/` |

---

## Features

- **AI topic generation** — enter any topic, get presentation content written by a real LLM.
- **Slide count control** — choose anywhere between 5 and 20 slides; the count you pick is the count you get.
- **Language selection** — 12 languages (English, Urdu, Arabic, Chinese, Japanese, Spanish, French, German, Portuguese, Turkish, Russian, Hindi). CJK decks get proper East-Asian fonts.
- **Audience selection** — Students, Professionals, Executives, Educators, Technical Team, General Audience.
- **Tone selection** — Professional, Educational, Creative, Persuasive, Formal, Casual.
- **Optional description** — steer the angle of the deck.
- **Outline preview + editor** — edit titles, subtitles, bullet points (add/remove), speaker notes and slide types; add, delete and reorder slides; regenerate any single slide; copy slide content to the clipboard.
- **Live slide preview** — a 16:9 mini-slide rendered with the selected theme's real palette, plus thumbnail navigation.
- **5 presentation themes** — Modern Corporate, Minimalist, Dark Professional, Creative Gradient, Academic.
- **Speaker notes** — written by the AI for every slide and embedded in the PPTX notes pane.
- **Real PowerPoint export** — editable `.pptx` with document metadata, downloaded straight from the browser.
- **Honest status reporting** — the UI badge and `/api/health` tell you exactly which provider is active (real model vs offline mock vs not configured). The app never pretends AI is working when it is not.

---

## Technology stack

| Layer | Technology |
|---|---|
| Backend | Python 3.11+, Flask, REST API |
| AI / NLP | LLM provider integration (Gemini / OpenAI-compatible), prompt engineering, structured JSON generation, validation |
| PowerPoint | python-pptx 1.0+, Pillow (gradient artwork), Python standard library |
| Frontend | HTML5, CSS3, vanilla JavaScript (no frameworks) |
| Testing | pytest + Flask test client + python-pptx file validation |

Official python-pptx documentation: <https://python-pptx.readthedocs.io/>

---

## System architecture

```
┌──────────────────────────────┐
│  Browser (single-page app)   │
│  HTML + CSS + vanilla JS     │
└──────────────┬───────────────┘
               │ fetch (JSON)
┌──────────────▼───────────────┐
│  Flask REST API  (app.py)    │
│  /api/generate-outline       │
│  /api/regenerate-slide       │
│  /api/validate-outline       │
│  /api/export-pptx            │
│  /api/themes  /api/health    │
└──────┬───────────────┬───────┘
       │               │
┌──────▼─────────┐ ┌───▼──────────────────────┐
│  AI engine     │ │  PPTX engine             │
│  prompt_builder│ │  presentation_builder    │
│  provider      │ │  slide_builder (8 types) │
│  (Gemini /     │ │  theme_manager (5)       │
│   OpenAI-compat│ │  layout_manager (16:9)   │
│   / mock)      │ │  typography (fitting)    │
│  content_gen   │ │  Pillow artwork          │
│  response_parser│ │                         │
└──────┬─────────┘ └───┬──────────────────────┘
       │               │
       ▼               ▼
  LLM API        validated .pptx file
```

---

## How the AI content generation works

`src/ai/` contains four small modules with one job each:

1. **`prompt_builder.py` — prompt engineering.**
   The system prompt defines the model's role ("presentation designer"), the exact JSON schema and 10 content rules (exact slide count, 3–5 bullets per slide, max 14 words per bullet, no repetition, no invented statistics, audience/tone adaptation…). The user prompt adds the topic, description, language and an **adaptive structure blueprint** — a 5-slide deck gets a compact plan, a 20-slide deck is told to open thematic parts with section dividers. It is guidance, not a fixed template, so the AI adapts the structure to the actual topic.

2. **`provider.py` — provider-independent AI access.**
   One abstract `AIProvider` interface with three implementations:
   * `GeminiProvider` — Google Gemini REST API (`responseMimeType: application/json`).
   * `OpenAICompatProvider` — any `/chat/completions` compatible endpoint; tries JSON mode and falls back automatically if a gateway rejects `response_format`.
   * `MockProvider` — a deterministic offline provider **only** for automated tests and UI development. It is always labelled `mock` and never silently substituted for a real model.
   The layer includes timeouts, rate-limit handling (HTTP 429 → friendly retry message), exponential-backoff retries for transient failures, and clear exceptions for auth/config problems. **API keys are read from environment variables only.**

3. **`response_parser.py` — tolerant but strict parsing.**
   Strips markdown fences and stray prose, repairs trailing commas, then **normalises** the outline: renumbers slides, maps unknown slide types (`"conclusion"` → `summary`, `"two-column"` → `two_column`), caps bullet counts/lengths, removes duplicate bullets, fills empty titles and enforces the title/first + final/last frame. Structurally unusable responses raise precise errors.

4. **`content_generator.py` — orchestration + resilience.**
   Coordinates the above with: retries for transient provider errors, one **corrective retry** (the model is told exactly what was wrong and asked again), and **slide-count enforcement** — if the model returns too many slides, middle slides are trimmed while the title and closing slides are protected; too few slides are surfaced as a warning instead of padding the deck with fabricated filler.

**Source honesty:** the prompt forbids invented statistics, dates, names and citations. AI-written content is a summary/summary-style draft; factual claims in the final deck should be reviewed by the presenter before delivery (this is stated in the UI copy too).

---

## NLP techniques used

| Technique | Where |
|---|---|
| Prompt engineering (role, schema, constraints, few-shot example) | `prompt_builder.py` |
| Structured output generation (JSON mode / response MIME type) | `provider.py` |
| Output validation & schema normalisation | `response_parser.py`, `outline_validator.py` |
| Text cleaning: whitespace, deduplication, length capping | `response_parser.py`, `helpers.py` |
| Content summarisation & organisation (bullet distillation rules) | system prompt rules |
| Text fitting / line-wrap estimation (greedy font-size search) | `typography.py` |
| Duplicate detection (titles, bullets) | `response_parser.py`, `outline_validator.py` |
| Single-slide regeneration with neighbour context (coherence) | `content_generator.py` |

---

## Presentation generation workflow

```
User topic + settings
        │
        ▼
1. Settings validation (topic length, slide count 5–20, …)
2. Prompt build (system rules + adaptive blueprint)
3. LLM call (retries on 429/5xx/timeouts)
4. JSON parse + normalise (fences, trailing commas, types, counts)
5. Outline validation (titles, bullets, duplicates, structure)
6. Outline shown in the editor ── user edits / reorders / regenerates
7. Re-validation of the edited outline
8. python-pptx build (theme → layouts → text fitting → notes → metadata)
9. Downloadable .pptx (temp file cleaned up after the response)
```

---

## python-pptx implementation

`src/pptx_generator/` is a small design system on top of python-pptx:

* **`presentation_builder.py`** — creates the 16:9 `Presentation`, dispatches slides, sets core properties (title, author, subject, comments).
* **`slide_builder.py`** — one builder method per slide type, all real editable objects:

| Type | Design |
|---|---|
| **A. Title** | gradient artwork, accent rule, large fitted title, subtitle, author + date line |
| **B. Section divider** | big section number, distinct gradient panel |
| **C. Content** | heading band + accent-coloured bullet points |
| **D. Two-column** | `"Heading: point"` bullets split into two surface cards |
| **E. Quote** | oversized quotation mark, italic quote, centred attribution |
| **F. Image** | Pillow-generated artwork, caption, supporting bullets |
| **G. Summary** | numbered takeaway rows |
| **H. Final** | centred thank-you message + closing line |

* **`theme_manager.py`** — the 5 themes (palette, fonts, sizes, decor style) exposed to the UI via `/api/themes`.
* **`layout_manager.py`** — all geometry in inches for 13.333 × 7.5 in slides, background/decor drawing, Pillow gradient artwork generation.
* **`typography.py`** — readability guardrails: font sizes shrink **only** down to a floor (body ≥ 14 pt) using line-wrap estimation, never to microscopic sizes; East-Asian typefaces for Chinese/Japanese; helper for setting font runs.

Backgrounds are solid shapes/gradient images; **all text is always a real text box** — nothing is rendered as a static screenshot.

---

## Installation

```bash
# 1. Get the project
cd SlideCraft-AI

# 2. (recommended) create a virtual environment
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate

# 3. install dependencies
pip install -r requirements.txt
```

## AI provider configuration

```bash
# copy the example environment file
cp .env.example .env
# then open .env and add ONE of the following:
```

**Option A — Google Gemini** (free tier keys: <https://aistudio.google.com/apikey>)

```env
AI_PROVIDER=gemini
GEMINI_API_KEY=your-key-here
```

**Option B — OpenAI-compatible API** (OpenAI, Azure, DeepSeek, GLM, local gateways…)

```env
AI_PROVIDER=openai
OPENAI_API_KEY=your-key-here
OPENAI_BASE_URL=https://api.openai.com/v1   # default
OPENAI_MODEL=gpt-4o-mini
```

**Option C — no key right now?** Start the app without any key: it runs, the header badge shows **"No AI provider"**, generation explains exactly what to configure, and PPTX export/validation still work. For development you may also set `AI_PROVIDER=mock` to explore the UI with template-based content — the badge then honestly shows **"Mock AI mode"**.

## Environment variables

| Variable | Default | Purpose |
|---|---|---|
| `AI_PROVIDER` | `auto` | `auto` / `gemini` / `openai` / `mock` |
| `GEMINI_API_KEY` | — | Google Gemini API key |
| `GEMINI_MODEL` | `gemini-2.0-flash` | Gemini model name |
| `OPENAI_API_KEY` | — | OpenAI-compatible API key |
| `OPENAI_BASE_URL` | `https://api.openai.com/v1` | Compatible endpoint base |
| `OPENAI_MODEL` | `gpt-4o-mini` | Model name |
| `AI_TIMEOUT` | `60` | Provider request timeout (seconds) |
| `AI_MAX_RETRIES` | `2` | Retries for transient failures |
| `SECRET_KEY` | dev value | Flask secret (change in production) |
| `PORT` | `5000` | Development server port |

## Running the app locally

```bash
python app.py          # serves on http://127.0.0.1:5000
# or with a custom port:
PORT=3000 python app.py
```

## How to generate a presentation

1. Open the app in your browser.
2. Type a topic (for example *"Artificial Intelligence in Healthcare"*), optionally add a description.
3. Pick slide count (5–20), language, audience, tone, author and one of the 5 themes.
4. Click **Generate presentation** and watch the status messages (real request status — never fake percentages).
5. Review the outline: edit titles/subtitles/bullets/notes, reorder, add, delete, or press ⟳ on any slide to regenerate just that slide.
6. When you are happy, scroll to **Ready to export**.

## PowerPoint export

Click **Download PowerPoint** (or **Download .pptx** in the workspace toolbar). The server:

1. re-validates the **edited** outline (your edits always win — the original AI response is never reused),
2. builds the deck with the selected theme,
3. streams a real `.pptx` as an attachment with a safe unique filename,
4. deletes the temporary file after the download finishes.

The file opens in Microsoft PowerPoint, Google Slides, LibreOffice Impress and Keynote — every text box, shape and note stays editable. A sample generated deck is included at `docs/demo_presentation.pptx`, plus a PDF preview of the same deck at `docs/demo_presentation.pdf` for quick review without any Office software.

## Testing

```bash
# run the whole suite (offline — uses the mock provider)
python -m pytest tests/ -q
```

The suite contains **100 tests** covering: prompt generation, provider configuration, response parsing, invalid JSON handling, outline validation, slide-count validation, empty topics, title/bullet validation, theme selection, presentation creation, every slide type, PPTX validity (real ZIP/OOXML check), slide counts, text extraction, all API endpoints, the export download, error handling — plus an end-to-end integration test that generates an outline with the mock provider, exports it, reopens the file with python-pptx and verifies slide count, text content and speaker notes.

Note for reviewers: the 23 API tests exercise the Flask app itself, so they need the requirements installed (`pip install -r requirements.txt`). In a bare checkout they are **skipped with a clear reason** instead of failing with import errors — the other 77 tests still run and pass offline.

## Screenshots

| | |
|---|---|
| ![Home](docs/screenshots/01_home_hero.png) | ![Form](docs/screenshots/02_form_filled.png) |
| Home & hero | Generation form |
| ![Status](docs/screenshots/03_generation_status.png) | ![Workspace](docs/screenshots/04_editor_and_preview.png) |
| Generation status | Full workspace |
| ![Editor](docs/screenshots/05_outline_editor.png) | ![Preview](docs/screenshots/06_slide_preview.png) |
| Outline editor | Slide preview |
| ![Theme](docs/screenshots/07_theme_switch_minimalist.png) | ![Export](docs/screenshots/08_export_section.png) |
| Theme switching | Export section |

## Project structure

```
SlideCraft-AI/
├── app.py                     # Flask app + REST API
├── config.py                  # env-driven configuration
├── requirements.txt
├── .env.example               # AI provider setup template
├── .gitignore
├── README.md
├── src/
│   ├── ai/
│   │   ├── provider.py            # Gemini / OpenAI-compat / Mock + retries
│   │   ├── prompt_builder.py      # prompt engineering + structure blueprints
│   │   ├── content_generator.py   # orchestration, corrective retries, count guard
│   │   └── response_parser.py     # JSON extraction + outline normalisation
│   ├── pptx_generator/
│   │   ├── presentation_builder.py
│   │   ├── slide_builder.py       # 8 slide types
│   │   ├── theme_manager.py       # 5 themes
│   │   ├── layout_manager.py      # 16:9 geometry + Pillow artwork
│   │   └── typography.py          # text fitting, CJK fonts
│   ├── validation/
│   │   └── outline_validator.py   # dataclasses + all validation rules
│   └── utils/
│       ├── file_manager.py        # safe filenames, temp dirs, cleanup
│       └── helpers.py
├── templates/index.html
├── static/
│   ├── css/style.css
│   ├── js/app.js
│   └── images/
├── tests/                     # 100 pytest tests, fully offline
├── outputs/                   # generated files land here (git-ignored)
└── docs/
    ├── screenshots/           # UI screenshots
    ├── demo_presentation.pptx # demonstration deck (AI-generated)
    ├── demo_presentation.pdf  # PDF preview of the demo deck
    └── demo_outline.json      # the outline behind the demo deck
```

## Known limitations

- **AI content is a draft.** The prompt forbids fabricated facts, but summaries of well-known knowledge should still be reviewed before a real presentation. The UI states this.
- **Slide count fidelity** — real models occasionally return one slide off the requested count; the generator trims overages and warns on shortfalls rather than padding with filler.
- **No image search** — image slides use generated abstract artwork; the app does not fetch photos from the web (deliberate: no external dependencies or licensing issues).
- **Single-user demo** — no authentication, rate limiting or persistence; state lives in the browser for the session. Fine for the assignment scope.
- **Rendered preview is approximate** — the browser preview mirrors theme colours and structure, but final spacing is decided by the PPTX typography engine.
- **Language fonts** — CJK decks embed correct East-Asian typeface names; final rendering depends on the fonts installed on the viewer's machine.

---

Built with Python, Flask, LLM integration, NLP, python-pptx, Pillow, HTML, CSS and JavaScript.
