"""SlideCraft AI - Flask application and REST API.

Endpoints
---------
GET  /                      Serve the single-page frontend
GET  /api/health            App health + honest AI provider status
GET  /api/themes            Available presentation themes
POST /api/generate-outline  Topic + settings -> structured outline (AI)
POST /api/regenerate-slide  Regenerate one slide, keep the rest
POST /api/validate-outline  Validate an (edited) outline
POST /api/export-pptx       Edited outline -> downloadable .pptx file

Run locally:
    python app.py            (development server on PORT, default 5000)
"""

import logging

from flask import Flask, g, jsonify, render_template, request, send_file

from config import Config
from src.ai.content_generator import ContentGenerator
from src.ai.prompt_builder import PromptBuilder
from src.ai.provider import (
    MockProvider,
    ProviderError,
    create_provider,
)
from src.pptx_generator.presentation_builder import PresentationBuilder
from src.pptx_generator.theme_manager import ThemeManager
from src.utils import file_manager
from src.validation.outline_validator import (
    normalize_edited_outline,
    validate_generation_settings,
    validate_presentation_dict,
)

log = logging.getLogger("slidecraft")

PPTX_MIMETYPE = (
    "application/vnd.openxmlformats-officedocument.presentationml.presentation"
)


# ---------------------------------------------------------------------------
# App factory
# ---------------------------------------------------------------------------

def create_app(config_object=Config) -> Flask:
    app = Flask(__name__)
    app.config.from_object(config_object)

    file_manager.ensure_directories(config_object.OUTPUT_DIR,
                                    config_object.TEMP_DIR)

    # The provider is created once; None means "no AI provider configured".
    app.extensions["ai_provider"] = create_provider(config_object)
    app.extensions["theme_manager"] = ThemeManager()

    # ------------------------------------------------------------------
    # Frontend
    # ------------------------------------------------------------------
    @app.get("/")
    def index():
        return render_template(
            "index.html",
            app_name=config_object.APP_NAME,
            tagline=config_object.TAGLINE,
        )

    # ------------------------------------------------------------------
    # Health + honest provider status
    # ------------------------------------------------------------------
    @app.get("/api/health")
    def health():
        provider = app.extensions["ai_provider"]
        if provider is None:
            provider_info = {
                "configured": False,
                "name": None,
                "real_model": None,
                "model": None,
                "message": (
                    "No AI provider is configured. Set GEMINI_API_KEY or "
                    "OPENAI_API_KEY (and optionally AI_PROVIDER) in your "
                    ".env file. See .env.example for details."
                ),
            }
        else:
            info = provider.describe()
            info["message"] = (
                "Running with the offline mock provider - responses are "
                "template-based and intended for development only. "
                "Configure GEMINI_API_KEY or OPENAI_API_KEY for real AI "
                "generation."
                if isinstance(provider, MockProvider)
                else f"AI generation ready via the '{provider.name}' provider."
            )
            provider_info = info
        return jsonify({
            "status": "ok",
            "app": config_object.APP_NAME,
            "version": config_object.VERSION,
            "tagline": config_object.TAGLINE,
            "provider": provider_info,
        })

    # ------------------------------------------------------------------
    # Themes
    # ------------------------------------------------------------------
    @app.get("/api/themes")
    def themes():
        return jsonify({
            "ok": True,
            "themes": app.extensions["theme_manager"].list_themes(),
        })

    # ------------------------------------------------------------------
    # Outline generation (AI)
    # ------------------------------------------------------------------
    @app.post("/api/generate-outline")
    def generate_outline():
        payload = request.get_json(silent=True) or {}
        settings, errors = validate_generation_settings(payload,
                                                        config_object)
        if errors:
            return jsonify({"ok": False, "errors": errors}), 400

        provider = app.extensions["ai_provider"]
        if provider is None:
            return jsonify({
                "ok": False,
                "errors": [
                    "No AI provider is configured, so real content cannot "
                    "be generated. Add GEMINI_API_KEY or OPENAI_API_KEY to "
                    "your .env file (see .env.example), then restart the app."
                ],
            }), 503

        generator = ContentGenerator(
            provider, PromptBuilder(config_object.MIN_SLIDES,
                                    config_object.MAX_SLIDES)
        )
        try:
            outline, warnings, meta = generator.generate_outline(settings)
        except ProviderError as exc:
            return jsonify({"ok": False, "errors": [str(exc)]}), 502

        outline["theme"] = settings["theme"]
        outline["warnings"] = warnings
        return jsonify({
            "ok": True,
            "presentation": outline,
            "warnings": warnings,
            "provider": meta,
        })

    # ------------------------------------------------------------------
    # Single-slide regeneration (AI)
    # ------------------------------------------------------------------
    @app.post("/api/regenerate-slide")
    def regenerate_slide():
        payload = request.get_json(silent=True) or {}
        presentation_raw = payload.get("presentation")
        try:
            index = int(payload.get("index", -1))
        except (TypeError, ValueError):
            return jsonify({"ok": False,
                            "errors": ["index must be a whole number"]}), 400

        if not isinstance(presentation_raw, dict):
            return jsonify({"ok": False,
                            "errors": ["presentation is required"]}), 400

        slides = presentation_raw.get("slides")
        if not isinstance(slides, list) or not slides:
            return jsonify({"ok": False,
                            "errors": ["presentation has no slides"]}), 400
        if not 0 <= index < len(slides):
            return jsonify({
                "ok": False,
                "errors": [f"slide index {index} is out of range "
                           f"(the deck has {len(slides)} slides)"],
            }), 400

        provider = app.extensions["ai_provider"]
        if provider is None:
            return jsonify({
                "ok": False,
                "errors": ["No AI provider is configured; regenerating a "
                           "slide needs a working AI connection."],
            }), 503

        presentation, errors, warnings = validate_presentation_dict(
            presentation_raw, for_export=False
        )
        if errors:
            return jsonify({"ok": False, "errors": errors}), 400

        settings = {
            "language": presentation.language or "English",
            "audience": presentation.audience or "General Audience",
            "tone": presentation.tone or "Professional",
            "topic": presentation.topic or presentation.title,
        }
        generator = ContentGenerator(
            provider, PromptBuilder(config_object.MIN_SLIDES,
                                    config_object.MAX_SLIDES)
        )
        try:
            new_slide = generator.regenerate_slide(settings,
                                                   presentation.to_dict(),
                                                   index)
        except (ProviderError, ValueError) as exc:
            return jsonify({"ok": False, "errors": [str(exc)]}), 502

        slides = presentation.to_dict()["slides"]
        slides[index] = new_slide
        presentation_raw = dict(presentation_raw)
        presentation_raw["slides"] = slides
        presentation_raw["warnings"] = warnings
        return jsonify({"ok": True, "presentation": presentation_raw,
                        "slide": new_slide})

    # ------------------------------------------------------------------
    # Outline validation
    # ------------------------------------------------------------------
    @app.post("/api/validate-outline")
    def validate_outline():
        payload = request.get_json(silent=True) or {}
        presentation, errors, warnings = validate_presentation_dict(payload)
        return jsonify({
            "ok": not errors,
            "errors": errors,
            "warnings": warnings,
            "slide_count": presentation.slide_count if presentation else 0,
            "presentation": presentation.to_dict() if presentation else None,
        })

    # ------------------------------------------------------------------
    # PPTX export (uses the latest edited outline, never the original AI
    # response, because the browser always sends the current state)
    # ------------------------------------------------------------------
    @app.post("/api/export-pptx")
    def export_pptx():
        payload = request.get_json(silent=True) or {}
        raw_presentation = payload.get("presentation")
        if not isinstance(raw_presentation, dict):
            return jsonify({"ok": False,
                            "errors": ["presentation is required"]}), 400

        clean, errors = normalize_edited_outline(raw_presentation,
                                                 config_object)
        if errors:
            return jsonify({"ok": False, "errors": errors}), 400

        presentation, errors, warnings = validate_presentation_dict(clean,
                                                                    for_export=True)
        if errors:
            return jsonify({"ok": False, "errors": errors}), 400

        requested_theme = str(payload.get("theme") or presentation.theme)
        builder = PresentationBuilder(
            theme_key=requested_theme,
            language=presentation.language,
            author=presentation.author,
        )

        temp_dir = file_manager.create_temp_dir(config_object.TEMP_DIR)
        try:
            filename = file_manager.unique_filename(presentation.title)
            out_path = temp_dir / filename
            builder.build(presentation, str(out_path))
        except Exception as exc:  # noqa: BLE001 - reported to the user
            file_manager.cleanup_dir(temp_dir)
            log.exception("PPTX export failed")
            return jsonify({
                "ok": False,
                "errors": [f"The PowerPoint file could not be generated: "
                           f"{exc}"],
            }), 500

        # Register for cleanup AFTER the response has been streamed.
        cleanup_paths = getattr(g, "_slidecraft_cleanup", [])
        cleanup_paths.append(temp_dir)
        g._slidecraft_cleanup = cleanup_paths

        response = send_file(
            out_path,
            mimetype=PPTX_MIMETYPE,
            as_attachment=True,
            download_name=filename,
        )
        response.headers["X-Slidecraft-Slides"] = str(presentation.slide_count)
        response.headers["X-Slidecraft-Warnings"] = ";".join(warnings)[:400]
        return response

    # ------------------------------------------------------------------
    # Temporary-file cleanup after every response
    # ------------------------------------------------------------------
    @app.teardown_request
    def _cleanup_temp_files(exception=None):
        for path in getattr(g, "_slidecraft_cleanup", []):
            file_manager.cleanup_dir(path)

    # ------------------------------------------------------------------
    # Error handlers (JSON for API routes, friendly defaults otherwise)
    # ------------------------------------------------------------------
    @app.errorhandler(404)
    def not_found(_error):
        if request.path.startswith("/api/"):
            return jsonify({"ok": False,
                            "errors": ["Unknown API endpoint."]}), 404
        return render_template("index.html",
                               app_name=config_object.APP_NAME,
                               tagline=config_object.TAGLINE), 404

    @app.errorhandler(413)
    def too_large(_error):
        return jsonify({
            "ok": False,
            "errors": ["The request body is too large "
                       "(2 MB limit for this demo)."],
        }), 413

    @app.errorhandler(500)
    def server_error(error):  # pragma: no cover
        log.exception("Unhandled server error")
        if request.path.startswith("/api/"):
            return jsonify({"ok": False,
                            "errors": ["Internal server error."]}), 500
        return "Internal server error", 500

    return app


# ---------------------------------------------------------------------------
# Development entry point
# ---------------------------------------------------------------------------

app = create_app()

if __name__ == "__main__":
    import os

    port = int(os.environ.get("PORT", "5000"))
    # debug=True only for local development; never enable in production.
    app.run(host="0.0.0.0", port=port, debug=False)
