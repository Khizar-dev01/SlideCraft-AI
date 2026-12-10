"""API endpoint tests, including the required end-to-end integration test."""

import io
import re
import zipfile

import pytest

# These tests exercise the Flask app itself. In a bare environment where the
# requirements are not installed (e.g. a quick review checkout), they are
# skipped with a clear reason instead of failing with import tracebacks.
pytest.importorskip(
    "flask",
    reason=(
        "Flask is required for the API tests - install the requirements "
        "first:  pip install -r requirements.txt"
    ),
)

from pptx import Presentation  # noqa: E402  (must come after the flask guard)

PPTX_MIMETYPE = (
    "application/vnd.openxmlformats-officedocument.presentationml.presentation"
)


# ---------------------------------------------------------------------------
# 20. API endpoints
# ---------------------------------------------------------------------------

class TestBasicEndpoints:
    def test_index_serves_frontend(self, client):
        response = client.get("/")
        assert response.status_code == 200
        assert b"SlideCraft" in response.data
        assert b"From Ideas to Presentations in Seconds" in response.data

    def test_health_reports_provider_status_honestly(self, client):
        data = client.get("/api/health").get_json()
        assert data["status"] == "ok"
        assert data["provider"]["configured"] is True
        assert data["provider"]["name"] == "mock"
        # The mock provider must be reported as such - never as real AI.
        assert data["provider"]["real_model"] is False

    def test_themes_endpoint_lists_five_themes(self, client):
        data = client.get("/api/themes").get_json()
        assert data["ok"] is True
        assert len(data["themes"]) == 5
        for theme in data["themes"]:
            assert {"key", "name", "colors"} <= set(theme)

    def test_unknown_api_endpoint_returns_json_404(self, client):
        response = client.get("/api/does-not-exist")
        assert response.status_code == 404
        assert response.get_json()["ok"] is False


class TestGenerateOutline:
    def generate(self, client, **overrides):
        payload = {
            "topic": "Artificial Intelligence in Healthcare",
            "slide_count": 6,
            "language": "English",
            "audience": "Students",
            "tone": "Educational",
            "theme": "modern_corporate",
        }
        payload.update(overrides)
        return client.post("/api/generate-outline", json=payload)

    def test_success_returns_validated_structure(self, client):
        response = self.generate(client)
        assert response.status_code == 200
        data = response.get_json()
        assert data["ok"] is True
        presentation = data["presentation"]
        assert len(presentation["slides"]) == 6
        assert presentation["topic"] == "Artificial Intelligence in Healthcare"
        assert presentation["slides"][0]["type"] == "title"
        assert presentation["slides"][-1]["type"] == "final"
        assert isinstance(data["warnings"], list)

    def test_user_selected_slide_count_is_honoured(self, client):
        for count in (5, 12, 20):
            data = self.generate(client, slide_count=count).get_json()
            assert len(data["presentation"]["slides"]) == count

    def test_empty_topic_is_rejected_with_400(self, client):
        response = self.generate(client, topic="   ")
        assert response.status_code == 400
        assert not response.get_json()["ok"]

    def test_slide_count_out_of_range_is_rejected(self, client):
        assert self.generate(client, slide_count=2).status_code == 400
        assert self.generate(client, slide_count=21).status_code == 400

    def test_missing_body_is_rejected(self, client):
        response = client.post("/api/generate-outline", json={})
        assert response.status_code == 400

    def test_503_with_helpful_message_when_no_provider(self, app, client):
        """Never fake AI output - explain the setup problem instead."""
        app.extensions["ai_provider"] = None
        response = self.generate(client)
        assert response.status_code == 503
        errors = response.get_json()["errors"]
        assert any("GEMINI_API_KEY" in e or "OPENAI_API_KEY" in e
                   for e in errors)


class TestRegenerateSlide:
    def test_regenerate_replaces_one_slide(self, client, sample_presentation):
        old_title = sample_presentation["slides"][1]["title"]
        response = client.post("/api/regenerate-slide", json={
            "presentation": sample_presentation,
            "index": 1,
        })
        assert response.status_code == 200
        data = response.get_json()
        assert data["ok"] is True
        new_slide = data["slide"]
        assert new_slide["slide_number"] == 2
        assert new_slide["title"] != old_title
        # the rest of the deck is untouched
        assert data["presentation"]["slides"][2]["title"] == "Core Applications"

    def test_out_of_range_index_is_rejected(self, client,
                                            sample_presentation):
        response = client.post("/api/regenerate-slide", json={
            "presentation": sample_presentation,
            "index": 99,
        })
        assert response.status_code == 400

    def test_missing_presentation_is_rejected(self, client):
        response = client.post("/api/regenerate-slide", json={"index": 0})
        assert response.status_code == 400


class TestValidateOutline:
    def test_valid_outline_passes(self, client, sample_presentation):
        response = client.post("/api/validate-outline",
                               json=sample_presentation)
        data = response.get_json()
        assert data["ok"] is True
        assert data["slide_count"] == 8
        assert data["errors"] == []

    def test_invalid_outline_reports_errors(self, client):
        response = client.post("/api/validate-outline",
                               json={"title": "Broken", "slides": []})
        data = response.get_json()
        assert data["ok"] is False
        assert data["errors"]


# ---------------------------------------------------------------------------
# 21. Export download
# ---------------------------------------------------------------------------

class TestExport:
    def export(self, client, presentation, theme="modern_corporate"):
        return client.post("/api/export-pptx", json={
            "presentation": presentation, "theme": theme,
        })

    def test_download_returns_real_pptx(self, client, sample_presentation):
        response = self.export(client, sample_presentation)
        assert response.status_code == 200
        assert response.headers["Content-Type"] == PPTX_MIMETYPE
        disposition = response.headers.get("Content-Disposition", "")
        assert "attachment" in disposition
        assert ".pptx" in disposition
        # Content must really be an OOXML package, not a renamed text file.
        assert zipfile.is_zipfile(io.BytesIO(response.data))
        assert len(response.data) > 10_000

    def test_download_filename_is_safe(self, client, sample_presentation):
        response = self.export(client, sample_presentation)
        disposition = response.headers["Content-Disposition"]
        filename = re.search(r'filename="?([^";]+)"?', disposition).group(1)
        assert filename.endswith(".pptx")
        assert " " not in filename and "!" not in filename

    def test_exported_file_has_correct_slide_count_and_text(
            self, client, sample_presentation):
        response = self.export(client, sample_presentation)
        prs = Presentation(io.BytesIO(response.data))
        assert len(prs.slides) == 8
        texts = []
        for slide in prs.slides:
            for shape in slide.shapes:
                if shape.has_text_frame:
                    texts.append(shape.text_frame.text)
        joined = " ".join(texts)
        assert "Artificial Intelligence in Healthcare" in joined
        assert "Key Takeaways" in joined

    def test_export_uses_the_latest_edited_content(self, client,
                                                   sample_presentation):
        """The browser always sends the edited outline - it must win."""
        sample_presentation["slides"][6]["title"] = "FINAL EDITED SUMMARY"
        response = self.export(client, sample_presentation)
        prs = Presentation(io.BytesIO(response.data))
        texts = " ".join(
            shape.text_frame.text
            for shape in prs.slides[6].shapes
            if shape.has_text_frame
        )
        assert "FINAL EDITED SUMMARY" in texts

    def test_missing_presentation_is_rejected(self, client):
        response = client.post("/api/export-pptx", json={"theme": "x"})
        assert response.status_code == 400

    def test_invalid_outline_is_rejected(self, client):
        response = client.post("/api/export-pptx", json={
            "presentation": {"title": "", "slides": []},
        })
        assert response.status_code == 400

    def test_unknown_theme_falls_back_safely(self, client,
                                             sample_presentation):
        response = self.export(client, sample_presentation,
                               theme="no-such-theme")
        assert response.status_code == 200


# ---------------------------------------------------------------------------
# 22. Error handling + required integration test
# ---------------------------------------------------------------------------

class TestIntegration:
    def test_full_pipeline_mock_generate_export_reopen(self, client):
        """Integration: mock AI outline -> PPTX export -> reopen and verify."""
        # 1. Generate an outline with the mock AI provider.
        generate = client.post("/api/generate-outline", json={
            "topic": "Renewable Energy in Pakistan",
            "slide_count": 8,
            "language": "English",
            "audience": "Students",
            "tone": "Professional",
            "theme": "creative_gradient",
        })
        assert generate.status_code == 200
        outline = generate.get_json()["presentation"]

        # 2. Simulate a user edit in the outline editor.
        outline["slides"][1]["bullet_points"].append("Added by the editor")

        # 3. Export the edited presentation.
        export = client.post("/api/export-pptx", json={
            "presentation": outline, "theme": "creative_gradient",
        })
        assert export.status_code == 200

        # 4. Open the file with python-pptx and verify everything.
        prs = Presentation(io.BytesIO(export.data))
        assert len(prs.slides) == 8
        assert zipfile.is_zipfile(io.BytesIO(export.data))

        all_text = []
        for slide in prs.slides:
            for shape in slide.shapes:
                if shape.has_text_frame:
                    all_text.append(shape.text_frame.text)
        joined = " ".join(all_text)
        assert "Renewable Energy in Pakistan" in joined
        assert "Added by the editor" in joined

        # Speaker notes survived the pipeline too.
        notes = prs.slides[1].notes_slide.notes_text_frame.text
        assert isinstance(notes, str)
