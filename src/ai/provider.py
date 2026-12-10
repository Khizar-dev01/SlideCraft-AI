"""AI provider abstraction layer for SlideCraft AI.

This module defines the AIProvider interface plus three concrete providers:

* GeminiProvider        - Google Gemini (Generative Language REST API)
* OpenAICompatProvider  - any OpenAI-compatible /chat/completions endpoint
                          (OpenAI, Azure OpenAI, DeepSeek, GLM, LM Studio, ...)
* MockProvider          - deterministic offline provider used ONLY for
                          automated tests and UI development. It is clearly
                          labelled as "mock" and is never silently substituted
                          for a real provider.

Providers are selected with the AI_PROVIDER environment variable and never
contain hardcoded API keys.
"""

import json
import re
import time
from abc import ABC, abstractmethod

import requests


# ---------------------------------------------------------------------------
# Exceptions (each maps to a user-friendly message in the UI)
# ---------------------------------------------------------------------------

class ProviderError(Exception):
    """Base class for all AI provider problems."""


class ProviderNotConfiguredError(ProviderError):
    """Raised when a provider is requested but its API key is missing."""


class ProviderAuthError(ProviderError):
    """Raised for authentication/permission failures (HTTP 401/403)."""


class ProviderUnavailableError(ProviderError):
    """Raised for transient problems: timeouts, network errors, 429, 5xx."""


class InvalidProviderResponseError(ProviderError):
    """Raised when the provider returns an empty or malformed response."""


# ---------------------------------------------------------------------------
# Retry helper for transient failures
# ---------------------------------------------------------------------------

def request_with_retries(send_fn, max_retries: int = 2, base_delay: float = 1.5):
    """Call *send_fn* with exponential backoff on transient errors.

    Transient errors (rate limits, timeouts, server errors) are retried up to
    ``max_retries`` times. Authentication and configuration errors are NOT
    retried because retrying them cannot succeed.
    """
    last_error: ProviderError | None = None
    for attempt in range(max_retries + 1):
        try:
            return send_fn()
        except (ProviderUnavailableError, InvalidProviderResponseError) as exc:
            last_error = exc
            if attempt < max_retries:
                time.sleep(base_delay * (2 ** attempt))  # 1.5s, 3s, 6s ...
    raise last_error


# ---------------------------------------------------------------------------
# Abstract interface
# ---------------------------------------------------------------------------

class AIProvider(ABC):
    """Interface every AI provider must implement."""

    name = "base"
    #: True when the provider is a real LLM (False for the mock provider).
    is_real_model = True

    @abstractmethod
    def generate(self, system_prompt: str, user_prompt: str) -> str:
        """Return the raw model output text for the given prompts."""

    @abstractmethod
    def is_configured(self) -> bool:
        """Return True when the provider has everything it needs."""

    def describe(self) -> dict:
        """Provider metadata for GET /api/health (never includes keys)."""
        return {
            "name": self.name,
            "configured": self.is_configured(),
            "real_model": self.is_real_model,
            "model": getattr(self, "model", None),
        }


# ---------------------------------------------------------------------------
# Google Gemini provider
# ---------------------------------------------------------------------------

class GeminiProvider(AIProvider):
    """Google Gemini via the Generative Language REST API."""

    name = "gemini"

    def __init__(self, api_key: str, model: str = "gemini-2.0-flash",
                 timeout: int = 60, max_retries: int = 2):
        self.api_key = api_key
        self.model = model
        self.timeout = timeout
        self.max_retries = max_retries
        self.api_url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{model}:generateContent"
        )

    def is_configured(self) -> bool:
        return bool(self.api_key)

    def generate(self, system_prompt: str, user_prompt: str) -> str:
        payload = {
            "system_instruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {
                "temperature": 0.7,
                "maxOutputTokens": 8192,
                # Ask Gemini for a strict JSON document.
                "responseMimeType": "application/json",
            },
        }
        headers = {"Content-Type": "application/json"}

        def _send() -> str:
            response = requests.post(
                f"{self.api_url}?key={self.api_key}",
                json=payload,
                headers=headers,
                timeout=self.timeout,
            )
            return self._handle_response(response)

        return request_with_retries(_send, self.max_retries)

    def _handle_response(self, response: requests.Response) -> str:
        if response.status_code == 429:
            raise ProviderUnavailableError(
                "The AI provider rate limit was hit. Please wait a moment "
                "and try again."
            )
        if response.status_code in (401, 403):
            raise ProviderAuthError(
                "The Gemini API key was rejected. Check GEMINI_API_KEY."
            )
        if response.status_code >= 500:
            raise ProviderUnavailableError(
                "The Gemini service is temporarily unavailable. "
                "Please try again."
            )
        if response.status_code != 200:
            detail = response.text[:200]
            raise InvalidProviderResponseError(
                f"Gemini returned HTTP {response.status_code}: {detail}"
            )

        try:
            data = response.json()
            parts = data["candidates"][0]["content"]["parts"]
            text = "".join(part.get("text", "") for part in parts)
        except (ValueError, KeyError, IndexError, TypeError):
            raise InvalidProviderResponseError(
                "Gemini returned an unexpected response structure. "
                "Please try again."
            )
        if not text.strip():
            raise InvalidProviderResponseError(
                "Gemini returned an empty response. Please try again."
            )
        return text


# ---------------------------------------------------------------------------
# OpenAI-compatible provider
# ---------------------------------------------------------------------------

class OpenAICompatProvider(AIProvider):
    """Any provider exposing an OpenAI-compatible /chat/completions API."""

    name = "openai"

    def __init__(self, api_key: str, base_url: str = "https://api.openai.com/v1",
                 model: str = "gpt-4o-mini", timeout: int = 60,
                 max_retries: int = 2):
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout
        self.max_retries = max_retries

    def is_configured(self) -> bool:
        return bool(self.api_key)

    def generate(self, system_prompt: str, user_prompt: str) -> str:
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.api_key}",
        }

        def _send_with_json_mode() -> str:
            payload = self._build_payload(system_prompt, user_prompt,
                                          json_mode=True)
            return self._handle_response(
                requests.post(f"{self.base_url}/chat/completions",
                              json=payload, headers=headers,
                              timeout=self.timeout)
            )

        def _send_without_json_mode() -> str:
            payload = self._build_payload(system_prompt, user_prompt,
                                          json_mode=False)
            return self._handle_response(
                requests.post(f"{self.base_url}/chat/completions",
                              json=payload, headers=headers,
                              timeout=self.timeout)
            )

        def _attempt() -> str:
            try:
                return request_with_retries(_send_with_json_mode,
                                            self.max_retries)
            except InvalidProviderResponseError as exc:
                # Some OpenAI-compatible gateways reject response_format.
                if "response_format" in str(exc):
                    return request_with_retries(_send_without_json_mode,
                                                self.max_retries)
                raise

        return _attempt()

    def _build_payload(self, system_prompt: str, user_prompt: str,
                       json_mode: bool) -> dict:
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0.7,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        return payload

    def _handle_response(self, response: requests.Response) -> str:
        if response.status_code == 429:
            raise ProviderUnavailableError(
                "The AI provider rate limit was hit. Please wait a moment "
                "and try again."
            )
        if response.status_code in (401, 403):
            raise ProviderAuthError(
                "The API key was rejected by the OpenAI-compatible provider. "
                "Check OPENAI_API_KEY."
            )
        if response.status_code == 400:
            # Distinguish "response_format unsupported" from real bad requests.
            body = response.text[:300]
            raise InvalidProviderResponseError(
                f"Provider rejected the request (HTTP 400): {body}"
            )
        if response.status_code >= 500:
            raise ProviderUnavailableError(
                "The AI provider is temporarily unavailable. Please try again."
            )
        if response.status_code != 200:
            raise InvalidProviderResponseError(
                f"Provider returned HTTP {response.status_code}."
            )

        try:
            data = response.json()
            text = data["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError):
            raise InvalidProviderResponseError(
                "The provider returned an unexpected response structure."
            )
        if not isinstance(text, str) or not text.strip():
            raise InvalidProviderResponseError(
                "The provider returned an empty response."
            )
        return text


# ---------------------------------------------------------------------------
# Mock provider (tests + UI development ONLY - never a silent fallback)
# ---------------------------------------------------------------------------

_SETTING_RE = re.compile(r"^(\w+):\s*(.+)$", re.MULTILINE)


class MockProvider(AIProvider):
    """Deterministic offline provider.

    It reads the SETTINGS block from the generated prompt and returns a valid
    structured outline JSON. Content is built from simple topic-aware
    templates - it is intentionally simple and clearly marked as a mock so it
    can never be mistaken for real AI output.
    """

    name = "mock"
    is_real_model = False

    def __init__(self):
        self.last_settings: dict = {}

    def is_configured(self) -> bool:
        return True

    _REGEN_MARKER = "TASK: Rewrite ONE slide"
    _SLIDE_TYPE_RE = re.compile(r"SLIDE TYPE:\s*(\w+)")

    def generate(self, system_prompt: str, user_prompt: str) -> str:
        self.last_settings = self._parse_settings(user_prompt)
        if user_prompt.lstrip().startswith(self._REGEN_MARKER):
            return json.dumps(self._build_single_slide(user_prompt),
                              ensure_ascii=False, indent=2)
        outline = self._build_outline(self.last_settings)
        return json.dumps(outline, ensure_ascii=False, indent=2)

    def _build_single_slide(self, prompt: str) -> dict:
        """Deterministic single-slide response for /api/regenerate-slide."""
        # Imported lazily: response_parser imports exceptions from this
        # module, so a top-level import would create a circular dependency.
        from src.ai.response_parser import normalize_slide_type

        settings = self._parse_settings(prompt)
        topic = settings.get("topic", "the topic")
        type_match = self._SLIDE_TYPE_RE.search(prompt)
        slide_type = type_match.group(1) if type_match else "content"
        slide_type = normalize_slide_type(slide_type)

        base = {
            "type": slide_type,
            "subtitle": "",
            "speaker_notes": "Presenter guidance for the refreshed slide.",
        }
        if slide_type in ("title", "final"):
            base.update(title="Thank You" if slide_type == "final" else topic,
                        subtitle=f"A refreshed look at {topic}.",
                        bullet_points=[])
        elif slide_type == "quote":
            base.update(title="A Thought to Remember",
                        bullet_points=[f"Simplicity is the soul of {topic}."],
                        subtitle="Anonymous")
        elif slide_type == "section_divider":
            base.update(title="The Next Chapter",
                        subtitle=f"Continuing our exploration of {topic}.",
                        bullet_points=[])
        else:
            base.update(title=f"Fresh Insights on {topic}",
                        bullet_points=[
                            f"A new angle on {topic.lower()} worth discussing.",
                            "Practical guidance you can apply right away.",
                            "Connections to the surrounding slides.",
                        ])
        return {"slide": base}

    @staticmethod
    def _parse_settings(user_prompt: str) -> dict:
        settings: dict = {}
        in_block = False
        for line in user_prompt.splitlines():
            if line.strip() == "SETTINGS":
                in_block = True
                continue
            if in_block:
                match = _SETTING_RE.match(line.strip())
                if match:
                    settings[match.group(1)] = match.group(2).strip()
                elif line.strip() and not line.startswith(" "):
                    break  # end of the settings block
        return settings

    def _build_outline(self, settings: dict) -> dict:
        topic = settings.get("topic", "Untitled Topic")
        audience = settings.get("audience", "General Audience")
        tone = settings.get("tone", "Professional")
        try:
            count = int(settings.get("slide_count", "10"))
        except ValueError:
            count = 10
        count = max(5, min(20, count))

        slides = [
            {
                "slide_number": 1,
                "type": "title",
                "title": topic,
                "subtitle": f"A {tone.lower()} overview prepared for {audience.lower()}",
                "bullet_points": [],
                "speaker_notes": (
                    f"Welcome the audience and introduce the topic: {topic}."
                ),
            },
            {
                "slide_number": 2,
                "type": "content",
                "title": f"Introduction to {topic}",
                "subtitle": "",
                "bullet_points": [
                    f"{topic} matters for every {audience.lower()} today.",
                    "This presentation explains the core ideas step by step.",
                    "We close with practical applications and key takeaways.",
                ],
                "speaker_notes": "Set the context and goals of the talk.",
            },
        ]

        # Middle slides: alternate generic-but-relevant content slides so the
        # mock always returns exactly the requested number of slides.
        middle_titles = [
            ("Background and Context", "content"),
            ("Key Concepts", "content"),
            ("How It Works", "content"),
            ("Real-World Applications", "content"),
            ("Benefits and Opportunities", "content"),
            ("Challenges and Limitations", "content"),
            ("Current Trends", "content"),
            ("Best Practices", "content"),
            ("Case Examples", "content"),
            ("Looking Ahead", "content"),
        ]
        while len(slides) < count - 2:
            idx = len(slides) - 2
            title, stype = middle_titles[idx % len(middle_titles)]
            slides.append({
                "slide_number": len(slides) + 1,
                "type": stype,
                "title": f"{title} of {topic}" if idx % 3 == 0 else title,
                "subtitle": "",
                "bullet_points": [
                    f"Important aspect {n} of {topic.lower()} explained clearly."
                    for n in (1, 2, 3)
                ],
                "speaker_notes": f"Discuss {title.lower()} with examples.",
            })

        slides.append({
            "slide_number": count - 1,
            "type": "summary",
            "title": "Summary and Key Takeaways",
            "subtitle": "",
            "bullet_points": [
                f"{topic} is a topic worth understanding deeply.",
                "Core concepts build on each other logically.",
                "Applications create real value in practice.",
            ],
            "speaker_notes": "Recap the main points before closing.",
        })
        slides.append({
            "slide_number": count,
            "type": "final",
            "title": "Thank You",
            "subtitle": "Questions and discussion are welcome.",
            "bullet_points": [],
            "speaker_notes": "Close the presentation and invite questions.",
        })

        return {
            "presentation": {
                "title": topic,
                "subtitle": f"Insights and applications of {topic}",
                "topic": topic,
                "audience": audience,
                "tone": tone,
                "slides": slides,
            }
        }


# ---------------------------------------------------------------------------
# Provider factory
# ---------------------------------------------------------------------------

def create_provider(config) -> AIProvider | None:
    """Create the configured AI provider.

    Returns None when no provider is configured (auto mode without keys).
    Raises ProviderNotConfiguredError when an explicit provider choice is
    missing its API key - this prevents the app from pretending AI works.
    """
    choice = (getattr(config, "AI_PROVIDER", "auto") or "auto").lower()

    if choice == "mock":
        return MockProvider()

    if choice == "gemini":
        if not config.GEMINI_API_KEY:
            raise ProviderNotConfiguredError(
                "AI_PROVIDER is 'gemini' but GEMINI_API_KEY is not set. "
                "Add your key to the .env file."
            )
        return GeminiProvider(
            config.GEMINI_API_KEY, config.GEMINI_MODEL,
            config.AI_TIMEOUT, config.AI_MAX_RETRIES,
        )

    if choice == "openai":
        if not config.OPENAI_API_KEY:
            raise ProviderNotConfiguredError(
                "AI_PROVIDER is 'openai' but OPENAI_API_KEY is not set. "
                "Add your key to the .env file."
            )
        return OpenAICompatProvider(
            config.OPENAI_API_KEY, config.OPENAI_BASE_URL,
            config.OPENAI_MODEL, config.AI_TIMEOUT, config.AI_MAX_RETRIES,
        )

    # auto: pick the first provider that has an API key.
    if config.GEMINI_API_KEY:
        return GeminiProvider(
            config.GEMINI_API_KEY, config.GEMINI_MODEL,
            config.AI_TIMEOUT, config.AI_MAX_RETRIES,
        )
    if config.OPENAI_API_KEY:
        return OpenAICompatProvider(
            config.OPENAI_API_KEY, config.OPENAI_BASE_URL,
            config.OPENAI_MODEL, config.AI_TIMEOUT, config.AI_MAX_RETRIES,
        )
    return None


def get_provider(config) -> AIProvider | None:
    """Convenience factory used by app.py (same rules as create_provider)."""
    return create_provider(config)
