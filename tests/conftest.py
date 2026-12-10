"""Shared pytest fixtures for the SlideCraft AI test suite.

Tests always run with AI_PROVIDER=mock so the suite is fully offline and
hermetic - real API keys are never needed (or used) by tests.
"""

import os
import sys
from pathlib import Path

import pytest

# Make the project root importable regardless of where pytest is started.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

# Force the offline mock provider for every test run.
os.environ["AI_PROVIDER"] = "mock"


@pytest.fixture()
def app():
    """A fresh Flask app configured with the mock provider."""
    from app import create_app

    application = create_app()
    application.config["TESTING"] = True
    return application


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture()
def mock_provider():
    from src.ai.provider import MockProvider

    return MockProvider()


@pytest.fixture()
def sample_presentation() -> dict:
    """A valid 8-slide presentation covering several slide types."""
    return {
        "title": "Artificial Intelligence in Healthcare",
        "topic": "Artificial Intelligence in Healthcare",
        "subtitle": "How AI is reshaping modern medicine",
        "audience": "Students",
        "tone": "Educational",
        "language": "English",
        "theme": "modern_corporate",
        "author": "SlideCraft Tester",
        "slides": [
            {
                "slide_number": 1,
                "type": "title",
                "title": "Artificial Intelligence in Healthcare",
                "subtitle": "How AI is reshaping modern medicine",
                "bullet_points": [],
                "speaker_notes": "Welcome everyone and set the agenda.",
            },
            {
                "slide_number": 2,
                "type": "content",
                "title": "Introduction to AI in Medicine",
                "subtitle": "Why this matters now",
                "bullet_points": [
                    "AI systems learn patterns from clinical data",
                    "Hospitals use AI for imaging and triage support",
                    "Understanding AI prepares future clinicians",
                ],
                "speaker_notes": "Define AI and give one hospital example.",
            },
            {
                "slide_number": 3,
                "type": "section_divider",
                "title": "Core Applications",
                "subtitle": "Where AI creates value in healthcare",
                "bullet_points": [],
                "speaker_notes": "Transition into the applications part.",
            },
            {
                "slide_number": 4,
                "type": "two_column",
                "title": "Diagnosis vs Administration",
                "subtitle": "",
                "bullet_points": [
                    "Diagnosis: imaging models flag anomalies early",
                    "Diagnosis: decision support suggests differential diagnoses",
                    "Administration: scheduling assistants reduce waiting times",
                    "Administration: documentation tools cut clerical workload",
                ],
                "speaker_notes": "Contrast clinical and operational uses.",
            },
            {
                "slide_number": 5,
                "type": "quote",
                "title": "A Perspective on Technology",
                "subtitle": "Grace Hopper",
                "bullet_points": [
                    "The most dangerous phrase in the language is: we've always done it this way",
                ],
                "speaker_notes": "Invite reflection before moving on.",
            },
            {
                "slide_number": 6,
                "type": "image",
                "title": "How Medical Imaging AI Sees",
                "subtitle": "Illustrative artwork of pattern recognition",
                "bullet_points": [
                    "Models highlight suspicious regions for radiologists",
                    "Humans stay responsible for final decisions",
                ],
                "speaker_notes": "Describe the concept of pattern detection.",
            },
            {
                "slide_number": 7,
                "type": "summary",
                "title": "Key Takeaways",
                "subtitle": "",
                "bullet_points": [
                    "AI supports diagnosis and hospital operations",
                    "Clinicians remain accountable for decisions",
                    "Education is the bridge to safe adoption",
                ],
                "speaker_notes": "Recap the three pillars of the talk.",
            },
            {
                "slide_number": 8,
                "type": "final",
                "title": "Thank You",
                "subtitle": "Questions and discussion are welcome",
                "bullet_points": [],
                "speaker_notes": "Close and open the floor for questions.",
            },
        ],
        "warnings": [],
    }


def slide_text(slide) -> str:
    """Concatenate all text of a python-pptx slide object (test helper)."""
    chunks = []
    for shape in slide.shapes:
        if shape.has_text_frame:
            for paragraph in shape.text_frame.paragraphs:
                chunks.append("".join(run.text for run in paragraph.runs))
    return " ".join(chunks)
