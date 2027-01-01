"""Best-quality image generation: Google Nano Banana + OpenAI GPT Image.

Two provider families behind one small facade:

* **Google (Nano Banana)** - Gemini image models via the native
  ``generateContent`` REST API. Defaults to Nano Banana Pro
  (``gemini-3-pro-image``) at 4K for cover work.
* **OpenAI (GPT Image)** - ``gpt-image-2.6-sunburst`` (fine detail) via the
  Images API, with ``gpt-image-2.6-flare`` available for quick iterations.

Credentials come from the environment only (``GOOGLE_API_KEY`` /
``GEMINI_API_KEY``, ``OPENAI_API_KEY``) and are never written to payloads,
previews, result objects, or error messages. ``transport`` may be injected
(an ``httpx.BaseTransport``, e.g. ``httpx.MockTransport`` in tests) so the
whole request/response cycle is testable offline.

Generation and reference-image editing share one entry point:
``generate_images`` / ``edit_images`` / ``generate_and_save``, parameterised
by *presets* (cover, listing, square, wide, tall, print) that map to each
provider's size/quality vocabulary. ``build_request_preview`` renders the
exact request that would be sent - with image payloads redacted - without
needing a key or any network access (the CLI's ``--dry-run``).
"""

from __future__ import annotations

import base64
import binascii
import os
import re
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import httpx

__all__ = [
    "GOOGLE_ASPECT_RATIOS",
    "GOOGLE_BASE_URL",
    "OPENAI_BASE_URL",
    "PRESETS",
    "DEFAULT_GOOGLE_MODEL",
    "DEFAULT_OPENAI_MODEL",
    "GeneratedImage",
    "GoogleImageClient",
    "ImageGenerationError",
    "ImageGenerationResult",
    "ImageProviderError",
    "MissingAPIKeyError",
    "OpenAIImageClient",
    "ReferenceImage",
    "build_request_preview",
    "edit_images",
    "generate_and_save",
    "generate_images",
    "load_reference_images",
    "normalize_provider",
    "resolve_model",
    "save_images",
    "sniff_mime_type",
]

GOOGLE_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
OPENAI_BASE_URL = "https://api.openai.com/v1"

#: Nano Banana Pro - best quality Google image model (1K/2K/4K, up to 14 refs).
DEFAULT_GOOGLE_MODEL = "gemini-3-pro-image"
#: GPT Image 2.6 Sunburst - OpenAI's fine-detail model.
DEFAULT_OPENAI_MODEL = "gpt-image-2.6-sunburst"

_GOOGLE_ALIASES = {
    "nano-banana": "gemini-3.1-flash-image",
    "nano-banana-2": "gemini-3.1-flash-image",
    "nanobanana-2": "gemini-3.1-flash-image",
    "nano-banana-pro": "gemini-3-pro-image",
    "nanobanana-pro": "gemini-3-pro-image",
    "nano-banana-lite": "gemini-3.1-flash-lite-image",
    "nano-banana-2-lite": "gemini-3.1-flash-lite-image",
    "nano-banana-3": "gemini-nano-banana-3",
}
_OPENAI_ALIASES = {
    "gpt-image-best": "gpt-image-2.6-sunburst",
    "gpt-image-detail": "gpt-image-2.6-sunburst",
    "gpt-image-fast": "gpt-image-2.6-flare",
    "gpt-image-quick": "gpt-image-2.6-flare",
}

#: Aspect ratios accepted by Gemini imageConfig (superset across models;
#: a model may reject the rarer ones - the API error is passed through).
GOOGLE_ASPECT_RATIOS = frozenset(
    {"1:1", "2:3", "3:2", "3:4", "4:3", "4:5", "5:4", "9:16", "16:9", "21:9",
     "1:4", "4:1", "1:8", "8:1"}
)
GOOGLE_IMAGE_SIZES = frozenset({"512", "1K", "2K", "4K", "8K"})
OPENAI_QUALITIES = frozenset({"auto", "low", "medium", "high", "xhigh", "max"})
OPENAI_OUTPUT_FORMATS = frozenset({"png", "jpeg", "webp", "gif", "svg"})

#: Best-quality presets. ``cover`` is the default: a square, print-ready
#: master (Google 4K / OpenAI 2048x2048 at max quality).
PRESETS: dict[str, dict[str, Any]] = {
    "cover": {
        "description": "Square cover art at maximum resolution.",
        "google": {"aspect_ratio": "1:1", "image_size": "4K"},
        "openai": {"size": "2048x2048", "quality": "max"},
    },
    "listing": {
        "description": "Marketplace listing hero image (4:3, large).",
        "google": {"aspect_ratio": "4:3", "image_size": "2K"},
        "openai": {"size": "2048x1536", "quality": "high"},
    },
    "square": {
        "description": "Square social/post image.",
        "google": {"aspect_ratio": "1:1", "image_size": "2K"},
        "openai": {"size": "1024x1024", "quality": "high"},
    },
    "wide": {
        "description": "16:9 banner/wide image.",
        "google": {"aspect_ratio": "16:9", "image_size": "2K"},
        "openai": {"size": "1536x864", "quality": "high"},
    },
    "tall": {
        "description": "9:16 vertical/story image.",
        "google": {"aspect_ratio": "9:16", "image_size": "2K"},
        "openai": {"size": "864x1536", "quality": "high"},
    },
    "print": {
        "description": "3:2 print-oriented image at maximum resolution.",
        "google": {"aspect_ratio": "3:2", "image_size": "4K"},
        "openai": {"size": "2592x1728", "quality": "max"},
    },
}

_MIME_BY_SUFFIX = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".svg": "image/svg+xml",
}
_EXT_BY_MIME = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/webp": ".webp",
    "image/gif": ".gif",
    "image/svg+xml": ".svg",
}
SUPPORTED_REFERENCE_MIME_TYPES = frozenset(
    {"image/png", "image/jpeg", "image/webp", "image/gif"}
)
_IMAGE_SUFFIXES = frozenset(_MIME_BY_SUFFIX)


# ----------------------------------------------------------------------- errors


class ImageGenerationError(RuntimeError):
    """Base error for image generation (bad input, missing file, ...)."""


class MissingAPIKeyError(ImageGenerationError):
    """No API key was available from arguments or the environment."""


class ImageProviderError(ImageGenerationError):
    """The provider returned an error or no image (e.g. a safety block)."""


# ------------------------------------------------------------------------ types


def sniff_mime_type(data: bytes, filename: str | None = None) -> str:
    """Best-effort MIME type from magic bytes, falling back to the suffix."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    head = data[:512].lstrip()
    if head.startswith((b"<svg", b"<?xml")):
        return "image/svg+xml"
    if filename:
        return _MIME_BY_SUFFIX.get(Path(filename).suffix.lower(), "application/octet-stream")
    return "application/octet-stream"


@dataclass(frozen=True)
class ReferenceImage:
    """An input image for editing / image-to-image generation."""

    data: bytes
    mime_type: str
    filename: str | None = None

    def __post_init__(self) -> None:
        if not self.data:
            raise ImageGenerationError("reference image has no data")
        if self.mime_type not in SUPPORTED_REFERENCE_MIME_TYPES:
            raise ImageGenerationError(
                f"unsupported reference image type {self.mime_type!r}; "
                f"use one of {sorted(SUPPORTED_REFERENCE_MIME_TYPES)}"
            )

    @classmethod
    def from_bytes(
        cls, data: bytes, *, filename: str | None = None, mime_type: str | None = None
    ) -> ReferenceImage:
        return cls(
            data=bytes(data),
            mime_type=mime_type or sniff_mime_type(bytes(data), filename),
            filename=filename,
        )

    @classmethod
    def from_path(cls, path: str | Path) -> ReferenceImage:
        p = Path(path)
        try:
            data = p.read_bytes()
        except OSError as exc:
            raise ImageGenerationError(f"cannot read reference image {p}: {exc}") from exc
        return cls.from_bytes(data, filename=p.name)


@dataclass(frozen=True)
class GeneratedImage:
    data: bytes
    mime_type: str
    provider: str
    model: str
    revised_prompt: str | None = None


@dataclass(frozen=True)
class ImageGenerationResult:
    images: tuple[GeneratedImage, ...]
    provider: str
    model: str
    payload: dict[str, Any] = field(default_factory=dict)
    usage: dict[str, Any] | None = None
    saved_paths: tuple[Path, ...] = ()


def load_reference_images(
    paths: tuple[str | Path, ...] | list[str | Path],
) -> tuple[ReferenceImage, ...]:
    return tuple(ReferenceImage.from_path(p) for p in paths)


# ------------------------------------------------------------------ resolution


def _squash(value: str) -> str:
    return value.strip().lower().replace("_", "-").replace(" ", "-")


def normalize_provider(provider: str | None, model: str | None = None) -> str:
    """Map provider spellings to ``"google"`` or ``"openai"`` (inferring
    from the model id when the provider is ``None``/``"auto"``)."""
    if provider in (None, "", "auto"):
        squashed = _squash(model) if model else ""
        if squashed.startswith(("gpt-", "chatgpt")):
            return "openai"
        return "google"
    squashed = _squash(provider)
    if squashed in {"google", "gemini", "nano-banana", "nanobanana", "google-gemini"}:
        return "google"
    if squashed in {"openai", "gpt", "gpt-image", "openai-image", "chatgpt"}:
        return "openai"
    raise ImageGenerationError(
        f"unknown image provider {provider!r}; use 'google' or 'openai'"
    )


def resolve_model(provider: str | None, model: str | None = None) -> str:
    """Resolve a model alias/id (or the env override, then the default)."""
    resolved_provider = normalize_provider(provider, model)
    if model is None:
        env_name = "GEMINI_IMAGE_MODEL" if resolved_provider == "google" else "OPENAI_IMAGE_MODEL"
        model = os.environ.get(env_name) or None
    if model is None:
        return DEFAULT_GOOGLE_MODEL if resolved_provider == "google" else DEFAULT_OPENAI_MODEL
    squashed = _squash(model)
    aliases = _GOOGLE_ALIASES if resolved_provider == "google" else _OPENAI_ALIASES
    if squashed in aliases:
        return aliases[squashed]
    if squashed.startswith(("gemini-", "gpt-image", "chatgpt-image")):
        return squashed
    known = sorted(aliases)
    raise ImageGenerationError(
        f"unknown {resolved_provider} image model {model!r}; "
        f"pass a model id or one of the aliases {known}"
    )


def _env_key(*names: str) -> str | None:
    for name in names:
        value = os.environ.get(name)
        if value and value.strip():
            return value.strip()
    return None


def validate_openai_size(size: str) -> str:
    """Validate an OpenAI GPT Image ``WIDTHxHEIGHT`` size (or ``"auto"``)."""
    if size == "auto":
        return size
    match = re.fullmatch(r"(\d+)x(\d+)", size)
    if not match:
        raise ImageGenerationError(f"invalid OpenAI size {size!r}; use WIDTHxHEIGHT or 'auto'")
    width, height = int(match.group(1)), int(match.group(2))
    if width % 16 or height % 16:
        raise ImageGenerationError(
            f"invalid OpenAI size {size!r}: both edges must be a multiple of 16"
        )
    if width > 3840 or height > 3840:
        raise ImageGenerationError(f"invalid OpenAI size {size!r}: edges must be at most 3840px")
    ratio = width / height
    if not (1 / 3 <= ratio <= 3):
        raise ImageGenerationError(
            f"invalid OpenAI size {size!r}: aspect ratio must be between 1:3 and 3:1"
        )
    total = width * height
    if not (655_360 <= total <= 8_294_400):
        raise ImageGenerationError(
            f"invalid OpenAI size {size!r}: total pixels must be between 655360 and 8294400"
        )
    return size


@dataclass(frozen=True)
class _ResolvedOptions:
    provider: str
    model: str
    preset: str | None
    aspect_ratio: str | None
    image_size: str | None
    size: str | None
    quality: str | None
    n: int
    output_format: str
    background: str | None
    moderation: str | None
    complexity: str | None
    input_fidelity: str | None


def _resolve_options(
    provider: str | None,
    model: str | None,
    preset: str | None,
    *,
    aspect_ratio: str | None,
    image_size: str | None,
    size: str | None,
    quality: str | None,
    n: int,
    output_format: str,
    background: str | None,
    moderation: str | None,
    complexity: str | None,
    input_fidelity: str | None,
) -> _ResolvedOptions:
    resolved_provider = normalize_provider(provider, model)
    resolved_model = resolve_model(resolved_provider, model)
    preset_name = None if preset in (None, "", "none") else preset
    if preset_name is not None and preset_name not in PRESETS:
        raise ImageGenerationError(
            f"unknown preset {preset_name!r}; choose from {sorted(PRESETS)} or pass preset=None"
        )
    preset_data = PRESETS[preset_name] if preset_name else {}
    if not isinstance(n, int) or isinstance(n, bool) or not 1 <= n <= 10:
        raise ImageGenerationError("n must be an integer between 1 and 10")

    if resolved_provider == "google":
        aspect = aspect_ratio or preset_data.get("google", {}).get("aspect_ratio")
        if aspect is not None and aspect not in GOOGLE_ASPECT_RATIOS:
            raise ImageGenerationError(
                f"unsupported Google aspect ratio {aspect!r}; "
                f"choose from {sorted(GOOGLE_ASPECT_RATIOS)}"
            )
        raw_size = image_size or preset_data.get("google", {}).get("image_size") or "2K"
        normalized_size = str(raw_size).strip().upper()
        if normalized_size not in GOOGLE_IMAGE_SIZES:
            raise ImageGenerationError(
                f"unsupported Google image_size {image_size!r}; "
                f"choose from {sorted(GOOGLE_IMAGE_SIZES)} (uppercase K, e.g. '2K')"
            )
        return _ResolvedOptions(
            provider=resolved_provider, model=resolved_model, preset=preset_name,
            aspect_ratio=aspect, image_size=normalized_size, size=None, quality=None,
            n=n, output_format=output_format, background=background,
            moderation=moderation, complexity=complexity, input_fidelity=input_fidelity,
        )

    resolved_size = validate_openai_size(
        size or preset_data.get("openai", {}).get("size") or "1024x1024"
    )
    resolved_quality = quality or preset_data.get("openai", {}).get("quality") or "high"
    if resolved_quality not in OPENAI_QUALITIES:
        raise ImageGenerationError(
            f"unsupported OpenAI quality {resolved_quality!r}; choose from {sorted(OPENAI_QUALITIES)}"
        )
    fmt = (output_format or "png").lower()
    if fmt not in OPENAI_OUTPUT_FORMATS:
        raise ImageGenerationError(
            f"unsupported OpenAI output_format {output_format!r}; choose from {sorted(OPENAI_OUTPUT_FORMATS)}"
        )
    if background is not None and background not in {"transparent", "opaque", "auto"}:
        raise ImageGenerationError("background must be 'transparent', 'opaque', or 'auto'")
    if background == "transparent" and fmt not in {"png", "webp"}:
        raise ImageGenerationError("transparent background requires output_format 'png' or 'webp'")
    if moderation is not None and moderation not in {"auto", "low"}:
        raise ImageGenerationError("moderation must be 'auto' or 'low'")
    if complexity is not None and complexity not in {"low", "medium", "high"}:
        raise ImageGenerationError("complexity must be 'low', 'medium', or 'high'")
    if input_fidelity is not None and input_fidelity not in {"low", "high"}:
        raise ImageGenerationError("input_fidelity must be 'low' or 'high'")
    return _ResolvedOptions(
        provider=resolved_provider, model=resolved_model, preset=preset_name,
        aspect_ratio=None, image_size=None, size=resolved_size, quality=resolved_quality,
        n=n, output_format=fmt, background=background, moderation=moderation,
        complexity=complexity, input_fidelity=input_fidelity,
    )


def _clean_prompt(prompt: str) -> str:
    cleaned = (prompt or "").strip()
    if not cleaned:
        raise ImageGenerationError("prompt must not be empty")
    return cleaned


def _sanitize_payload(value: Any) -> Any:
    """Deep-copy a request payload with inline image data redacted."""
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for key, item in value.items():
            if key in {"inlineData", "inline_data"} and isinstance(item, dict):
                redacted = dict(item)
                data = redacted.get("data")
                if isinstance(data, str):
                    redacted["data"] = f"<base64 omitted: {len(data)} chars>"
                out[key] = redacted
            else:
                out[key] = _sanitize_payload(item)
        return out
    if isinstance(value, (list, tuple)):
        return [_sanitize_payload(item) for item in value]
    return value


def _raise_for_status(response: httpx.Response, label: str, *, secret: str | None = None) -> None:
    if response.status_code < 400:
        return
    message = ""
    try:
        body = response.json()
    except ValueError:
        body = None
    if isinstance(body, dict):
        error = body.get("error")
        if isinstance(error, dict):
            message = str(error.get("message") or "")
        if not message:
            message = str(body.get("message") or "")
    if not message:
        message = (response.text or "")[:300]
    if secret:
        message = message.replace(secret, "***")
    raise ImageProviderError(f"{label} image API HTTP {response.status_code}: {message or 'request failed'}")


def _b64decode(text: str, label: str) -> bytes:
    try:
        return base64.b64decode(text.encode("ascii") if isinstance(text, str) else text)
    except (binascii.Error, ValueError) as exc:
        raise ImageProviderError(f"{label} returned invalid base64 image data: {exc}") from exc


# --------------------------------------------------------------------- google


class GoogleImageClient:
    """Nano Banana family via the Gemini native ``generateContent`` API."""

    def __init__(
        self,
        api_key: str | None = None,
        *,
        model: str | None = None,
        base_url: str = GOOGLE_BASE_URL,
        transport: httpx.BaseTransport | None = None,
        timeout: float = 600.0,
    ) -> None:
        self._api_key = api_key
        self.model = resolve_model("google", model)
        self.base_url = base_url.rstrip("/")
        self.transport = transport
        self.timeout = timeout
        self.last_usage: dict[str, Any] | None = None

    @property
    def api_key(self) -> str | None:
        return self._api_key or _env_key("GOOGLE_API_KEY", "GEMINI_API_KEY")

    def _require_key(self) -> str:
        key = self.api_key
        if not key:
            raise MissingAPIKeyError(
                "Google image generation requires GOOGLE_API_KEY or GEMINI_API_KEY "
                "in the environment (or pass api_key=...). Set it as a Codespace "
                "secret or in your local shell - never commit it."
            )
        return key

    def endpoint_url(self) -> str:
        return f"{self.base_url}/models/{self.model}:generateContent"

    def build_payload(
        self,
        prompt: str,
        reference_images: tuple[ReferenceImage, ...] = (),
        *,
        aspect_ratio: str | None = None,
        image_size: str | None = None,
    ) -> dict[str, Any]:
        parts: list[dict[str, Any]] = [{"text": _clean_prompt(prompt)}]
        for ref in reference_images:
            parts.append(
                {
                    "inlineData": {
                        "mimeType": ref.mime_type,
                        "data": base64.b64encode(ref.data).decode("ascii"),
                    }
                }
            )
        generation_config: dict[str, Any] = {"responseModalities": ["IMAGE"]}
        image_config: dict[str, Any] = {}
        if aspect_ratio is not None:
            image_config["aspectRatio"] = aspect_ratio
        if image_size is not None:
            image_config["imageSize"] = image_size
        if image_config:
            generation_config["imageConfig"] = image_config
        return {
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": generation_config,
        }

    def parse_response(self, payload: dict[str, Any]) -> list[GeneratedImage]:
        feedback = payload.get("promptFeedback") or {}
        if isinstance(feedback, dict) and feedback.get("blockReason"):
            raise ImageProviderError(
                f"Google blocked the prompt: {feedback['blockReason']}"
            )
        self.last_usage = payload.get("usageMetadata") if isinstance(payload.get("usageMetadata"), dict) else None
        images: list[GeneratedImage] = []
        finish_reason: Any = None
        text_snippets: list[str] = []
        for candidate in payload.get("candidates") or []:
            if not isinstance(candidate, dict):
                continue
            finish_reason = candidate.get("finishReason") or finish_reason
            content = candidate.get("content") or {}
            for part in content.get("parts") or []:
                if not isinstance(part, dict):
                    continue
                inline = part.get("inlineData") or part.get("inline_data")
                if isinstance(inline, dict) and inline.get("data"):
                    mime = str(inline.get("mimeType") or inline.get("mime_type") or "image/png")
                    images.append(
                        GeneratedImage(
                            data=_b64decode(str(inline["data"]), "Google"),
                            mime_type=mime,
                            provider="google",
                            model=self.model,
                        )
                    )
                elif isinstance(part.get("text"), str):
                    text_snippets.append(part["text"])
        if not images:
            detail = " ".join(text_snippets).strip()[:200]
            suffix = f": {detail}" if detail else ""
            raise ImageProviderError(
                f"Google returned no image (finishReason={finish_reason}){suffix}"
            )
        return images

    def _http_client(self) -> httpx.Client:
        return httpx.Client(
            timeout=httpx.Timeout(self.timeout),
            transport=self.transport,
            follow_redirects=True,
        )

    def _generate_once(
        self,
        prompt: str,
        reference_images: tuple[ReferenceImage, ...],
        *,
        aspect_ratio: str | None,
        image_size: str | None,
    ) -> GeneratedImage:
        key = self._require_key()
        payload = self.build_payload(
            prompt, reference_images, aspect_ratio=aspect_ratio, image_size=image_size
        )
        headers = {"x-goog-api-key": key, "Content-Type": "application/json"}
        try:
            with self._http_client() as client:
                response = client.post(self.endpoint_url(), json=payload, headers=headers)
        except httpx.RequestError as exc:
            raise ImageProviderError(f"Google image request failed: {exc}") from exc
        _raise_for_status(response, "Google", secret=key)
        try:
            body = response.json()
        except ValueError as exc:
            raise ImageProviderError("Google image API returned invalid JSON") from exc
        return self.parse_response(body)[0]

    def generate(
        self,
        prompt: str,
        reference_images: tuple[ReferenceImage, ...] = (),
        *,
        aspect_ratio: str | None = None,
        image_size: str | None = None,
        n: int = 1,
    ) -> list[GeneratedImage]:
        return [
            self._generate_once(
                prompt, reference_images, aspect_ratio=aspect_ratio, image_size=image_size
            )
            for _ in range(n)
        ]


# --------------------------------------------------------------------- openai


class OpenAIImageClient:
    """GPT Image family via the OpenAI Images API (generations + edits)."""

    def __init__(
        self,
        api_key: str | None = None,
        *,
        model: str | None = None,
        base_url: str = OPENAI_BASE_URL,
        transport: httpx.BaseTransport | None = None,
        timeout: float = 600.0,
    ) -> None:
        self._api_key = api_key
        self.model = resolve_model("openai", model)
        self.base_url = base_url.rstrip("/")
        self.transport = transport
        self.timeout = timeout
        self.last_usage: dict[str, Any] | None = None

    @property
    def api_key(self) -> str | None:
        return self._api_key or _env_key("OPENAI_API_KEY")

    def _require_key(self) -> str:
        key = self.api_key
        if not key:
            raise MissingAPIKeyError(
                "OpenAI image generation requires OPENAI_API_KEY in the "
                "environment (or pass api_key=...). Set it as a Codespace "
                "secret or in your local shell - never commit it."
            )
        return key

    def _headers(self, key: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {key}"}

    def build_generation_payload(
        self,
        prompt: str,
        *,
        size: str | None = None,
        quality: str | None = None,
        n: int = 1,
        output_format: str = "png",
        background: str | None = None,
        moderation: str | None = None,
        complexity: str | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": self.model,
            "prompt": _clean_prompt(prompt),
            "n": n,
            "output_format": output_format,
        }
        if size is not None:
            payload["size"] = size
        if quality is not None:
            payload["quality"] = quality
        if background is not None:
            payload["background"] = background
        if moderation is not None:
            payload["moderation"] = moderation
        if complexity is not None:
            payload["complexity"] = complexity
        return payload

    def build_edit_fields(
        self,
        prompt: str,
        *,
        size: str | None = None,
        quality: str | None = None,
        n: int = 1,
        output_format: str = "png",
        background: str | None = None,
        moderation: str | None = None,
        input_fidelity: str | None = None,
    ) -> dict[str, str]:
        fields: dict[str, str] = {
            "model": self.model,
            "prompt": _clean_prompt(prompt),
            "n": str(n),
            "output_format": output_format,
        }
        if size is not None:
            fields["size"] = size
        if quality is not None:
            fields["quality"] = quality
        if background is not None:
            fields["background"] = background
        if moderation is not None:
            fields["moderation"] = moderation
        if input_fidelity is not None:
            fields["input_fidelity"] = input_fidelity
        return fields

    def parse_response(
        self,
        payload: dict[str, Any],
        *,
        client: httpx.Client | None = None,
        output_format: str = "png",
    ) -> list[GeneratedImage]:
        self.last_usage = payload.get("usage") if isinstance(payload.get("usage"), dict) else None
        mime_from_format = "image/jpeg" if output_format == "jpeg" else f"image/{output_format}"
        if output_format == "svg":
            mime_from_format = "image/svg+xml"
        images: list[GeneratedImage] = []
        for item in payload.get("data") or []:
            if not isinstance(item, dict):
                continue
            revised = item.get("revised_prompt")
            if item.get("b64_json"):
                images.append(
                    GeneratedImage(
                        data=_b64decode(str(item["b64_json"]), "OpenAI"),
                        mime_type=mime_from_format,
                        provider="openai",
                        model=self.model,
                        revised_prompt=str(revised) if revised else None,
                    )
                )
            elif item.get("url"):
                if client is None:
                    raise ImageProviderError(
                        "OpenAI returned an image URL but no HTTP client is available to download it"
                    )
                resp = client.get(str(item["url"]))
                _raise_for_status(resp, "OpenAI")
                content_type = (resp.headers.get("content-type") or "").split(";")[0].strip()
                images.append(
                    GeneratedImage(
                        data=resp.content,
                        mime_type=content_type or mime_from_format,
                        provider="openai",
                        model=self.model,
                        revised_prompt=str(revised) if revised else None,
                    )
                )
        if not images:
            raise ImageProviderError("OpenAI returned no image data")
        return images

    def _http_client(self) -> httpx.Client:
        return httpx.Client(
            timeout=httpx.Timeout(self.timeout),
            transport=self.transport,
            follow_redirects=True,
        )

    def generate(
        self,
        prompt: str,
        *,
        size: str | None = None,
        quality: str | None = None,
        n: int = 1,
        output_format: str = "png",
        background: str | None = None,
        moderation: str | None = None,
        complexity: str | None = None,
    ) -> list[GeneratedImage]:
        key = self._require_key()
        payload = self.build_generation_payload(
            prompt, size=size, quality=quality, n=n, output_format=output_format,
            background=background, moderation=moderation, complexity=complexity,
        )
        try:
            with self._http_client() as client:
                response = client.post(
                    f"{self.base_url}/images/generations",
                    json=payload,
                    headers=self._headers(key),
                )
                _raise_for_status(response, "OpenAI", secret=key)
                try:
                    body = response.json()
                except ValueError as exc:
                    raise ImageProviderError("OpenAI image API returned invalid JSON") from exc
                return self.parse_response(body, client=client, output_format=output_format)
        except httpx.RequestError as exc:
            raise ImageProviderError(f"OpenAI image request failed: {exc}") from exc

    def edit(
        self,
        prompt: str,
        reference_images: tuple[ReferenceImage, ...],
        *,
        size: str | None = None,
        quality: str | None = None,
        n: int = 1,
        output_format: str = "png",
        background: str | None = None,
        moderation: str | None = None,
        input_fidelity: str | None = None,
    ) -> list[GeneratedImage]:
        if not reference_images:
            raise ImageGenerationError("OpenAI image edits require at least one reference image")
        key = self._require_key()
        fields = self.build_edit_fields(
            prompt, size=size, quality=quality, n=n, output_format=output_format,
            background=background, moderation=moderation, input_fidelity=input_fidelity,
        )
        files = [
            (
                "image",
                (
                    ref.filename or f"image-{index + 1}.png",
                    ref.data,
                    ref.mime_type,
                ),
            )
            for index, ref in enumerate(reference_images)
        ]
        try:
            with self._http_client() as client:
                response = client.post(
                    f"{self.base_url}/images/edits",
                    data=fields,
                    files=files,
                    headers=self._headers(key),
                )
                _raise_for_status(response, "OpenAI", secret=key)
                try:
                    body = response.json()
                except ValueError as exc:
                    raise ImageProviderError("OpenAI image API returned invalid JSON") from exc
                return self.parse_response(body, client=client, output_format=output_format)
        except httpx.RequestError as exc:
            raise ImageProviderError(f"OpenAI image request failed: {exc}") from exc


# ---------------------------------------------------------------------- facade


def _preview_dict(
    prompt: str,
    opts: _ResolvedOptions,
    reference_images: tuple[ReferenceImage, ...],
) -> dict[str, Any]:
    cleaned = _clean_prompt(prompt)
    refs_info = [
        {
            "filename": ref.filename or f"image-{index + 1}",
            "mime_type": ref.mime_type,
            "bytes": len(ref.data),
        }
        for index, ref in enumerate(reference_images)
    ]
    if opts.provider == "google":
        client = GoogleImageClient(model=opts.model)
        payload = client.build_payload(
            cleaned, reference_images,
            aspect_ratio=opts.aspect_ratio, image_size=opts.image_size,
        )
        return {
            "dry_run": True,
            "provider": opts.provider,
            "model": opts.model,
            "preset": opts.preset,
            "mode": "edit" if reference_images else "generate",
            "method": "POST",
            "endpoint": client.endpoint_url(),
            "headers": {"x-goog-api-key": "<env:GOOGLE_API_KEY|GEMINI_API_KEY>"},
            "payload": _sanitize_payload(payload),
            "reference_images": refs_info,
        }
    client = OpenAIImageClient(model=opts.model)
    if reference_images:
        payload_any: dict[str, Any] = {
            **client.build_edit_fields(
                cleaned, size=opts.size, quality=opts.quality, n=opts.n,
                output_format=opts.output_format, background=opts.background,
                moderation=opts.moderation, input_fidelity=opts.input_fidelity,
            ),
            "image": [info["filename"] for info in refs_info],
        }
        endpoint = f"{OPENAI_BASE_URL}/images/edits"
        mode = "edit"
    else:
        payload_any = client.build_generation_payload(
            cleaned, size=opts.size, quality=opts.quality, n=opts.n,
            output_format=opts.output_format, background=opts.background,
            moderation=opts.moderation, complexity=opts.complexity,
        )
        endpoint = f"{OPENAI_BASE_URL}/images/generations"
        mode = "generate"
    return {
        "dry_run": True,
        "provider": opts.provider,
        "model": opts.model,
        "preset": opts.preset,
        "mode": mode,
        "method": "POST",
        "endpoint": endpoint,
        "headers": {"Authorization": "Bearer <env:OPENAI_API_KEY>"},
        "payload": _sanitize_payload(payload_any),
        "reference_images": refs_info,
    }


def build_request_preview(
    prompt: str,
    *,
    provider: str | None = "google",
    model: str | None = None,
    preset: str | None = "cover",
    reference_images: tuple[ReferenceImage, ...] = (),
    aspect_ratio: str | None = None,
    image_size: str | None = None,
    size: str | None = None,
    quality: str | None = None,
    n: int = 1,
    output_format: str = "png",
    background: str | None = None,
    moderation: str | None = None,
    complexity: str | None = None,
    input_fidelity: str | None = None,
) -> dict[str, Any]:
    """Return the exact request that would be sent - no key, no network."""
    opts = _resolve_options(
        provider, model, preset,
        aspect_ratio=aspect_ratio, image_size=image_size, size=size,
        quality=quality, n=n, output_format=output_format,
        background=background, moderation=moderation, complexity=complexity,
        input_fidelity=input_fidelity,
    )
    return _preview_dict(prompt, opts, tuple(reference_images))


def generate_images(
    prompt: str,
    *,
    provider: str | None = "google",
    model: str | None = None,
    preset: str | None = "cover",
    reference_images: tuple[ReferenceImage, ...] = (),
    aspect_ratio: str | None = None,
    image_size: str | None = None,
    size: str | None = None,
    quality: str | None = None,
    n: int = 1,
    output_format: str = "png",
    background: str | None = None,
    moderation: str | None = None,
    complexity: str | None = None,
    input_fidelity: str | None = None,
    api_key: str | None = None,
    transport: httpx.BaseTransport | None = None,
    timeout: float = 600.0,
) -> ImageGenerationResult:
    """Generate (or, with reference images, edit) - returns image bytes."""
    cleaned = _clean_prompt(prompt)
    refs = tuple(reference_images)
    opts = _resolve_options(
        provider, model, preset,
        aspect_ratio=aspect_ratio, image_size=image_size, size=size,
        quality=quality, n=n, output_format=output_format,
        background=background, moderation=moderation, complexity=complexity,
        input_fidelity=input_fidelity,
    )
    preview = _preview_dict(cleaned, opts, refs)
    if opts.provider == "google":
        client: GoogleImageClient | OpenAIImageClient = GoogleImageClient(
            api_key, model=opts.model, transport=transport, timeout=timeout
        )
        images = client.generate(  # type: ignore[attr-defined]
            cleaned, refs,
            aspect_ratio=opts.aspect_ratio, image_size=opts.image_size, n=opts.n,
        )
    else:
        client = OpenAIImageClient(
            api_key, model=opts.model, transport=transport, timeout=timeout
        )
        if refs:
            images = client.edit(
                cleaned, refs, size=opts.size, quality=opts.quality, n=opts.n,
                output_format=opts.output_format, background=opts.background,
                moderation=opts.moderation, input_fidelity=opts.input_fidelity,
            )
        else:
            images = client.generate(
                cleaned, size=opts.size, quality=opts.quality, n=opts.n,
                output_format=opts.output_format, background=opts.background,
                moderation=opts.moderation, complexity=opts.complexity,
            )
    return ImageGenerationResult(
        images=tuple(images),
        provider=opts.provider,
        model=opts.model,
        payload=preview["payload"],
        usage=client.last_usage,
    )


def edit_images(
    prompt: str,
    reference_images: tuple[ReferenceImage, ...],
    **kwargs: Any,
) -> ImageGenerationResult:
    """Generate from reference images (character-consistent edits, restyles)."""
    refs = tuple(reference_images)
    if not refs:
        raise ImageGenerationError("edit_images requires at least one reference image")
    return generate_images(prompt, reference_images=refs, **kwargs)


# ----------------------------------------------------------------------- saving


def save_images(
    images: ImageGenerationResult | tuple[GeneratedImage, ...] | list[GeneratedImage],
    output: str | Path,
    *,
    overwrite: bool = False,
) -> tuple[Path, ...]:
    """Write generated images to a file or directory. Refuses to overwrite
    an existing file unless ``overwrite=True``."""
    generated = images.images if isinstance(images, ImageGenerationResult) else tuple(images)
    if not generated:
        raise ImageGenerationError("no images to save")
    target = Path(output)

    def ext_for(image: GeneratedImage) -> str:
        return _EXT_BY_MIME.get(image.mime_type, ".png")

    if target.is_dir():
        paths = tuple(
            target / f"image-{index + 1}{ext_for(image)}"
            for index, image in enumerate(generated)
        )
    elif target.suffix.lower() in _IMAGE_SUFFIXES:
        if len(generated) == 1:
            paths = (target,)
        else:
            paths = tuple(
                target.with_name(f"{target.stem}-{index + 1}{ext_for(image)}")
                for index, image in enumerate(generated)
            )
    else:
        paths = tuple(
            Path(f"{target}-{index + 1}{ext_for(image)}")
            for index, image in enumerate(generated)
        )

    for path in paths:
        if path.exists() and not overwrite:
            raise ImageGenerationError(
                f"refusing to overwrite existing image {path}; pass overwrite=True to replace it"
            )
    for image, path in zip(generated, paths, strict=True):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(image.data)
    return paths


def generate_and_save(
    prompt: str,
    output: str | Path,
    *,
    reference_images: tuple[ReferenceImage, ...] = (),
    overwrite: bool = False,
    **kwargs: Any,
) -> ImageGenerationResult:
    """Generate/edit images and save them; the result carries ``saved_paths``."""
    refs = tuple(reference_images)
    if refs:
        result = edit_images(prompt, refs, **kwargs)
    else:
        result = generate_images(prompt, **kwargs)
    paths = save_images(result, output, overwrite=overwrite)
    return replace(result, saved_paths=paths)
