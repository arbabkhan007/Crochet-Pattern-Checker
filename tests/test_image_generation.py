"""Image-generation tools: Nano Banana (Gemini) + GPT Image (Round 27).

All provider HTTP is faked with ``httpx.MockTransport`` - no network and no
real API keys are needed. Credentials are exercised only as fake strings to
prove they land in headers and never in payloads, previews, or errors.
"""

from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
from pathlib import Path

import httpx
import pytest

from crochet_checker import imaging
from crochet_checker.imaging import (
    PRESETS,
    GeneratedImage,
    ImageGenerationError,
    ImageProviderError,
    MissingAPIKeyError,
    ReferenceImage,
    build_request_preview,
    edit_images,
    generate_images,
    load_reference_images,
    resolve_model,
    save_images,
)

ROOT = Path(__file__).resolve().parent.parent
PNG_BYTES = b"\x89PNG\r\n\x1a\nFAKE-IMAGE"
PNG_B64 = base64.b64encode(PNG_BYTES).decode("ascii")
JPEG_BYTES = b"\xff\xd8\xff\xe0" + b"jpegdata"
WEBP_BYTES = b"RIFF\x04\x00\x00\x00WEBPVP8 "
PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII="
)
KEY_ENV = (
    "GOOGLE_API_KEY",
    "GEMINI_API_KEY",
    "OPENAI_API_KEY",
    "GEMINI_IMAGE_MODEL",
    "OPENAI_IMAGE_MODEL",
)


@pytest.fixture
def no_api_keys(monkeypatch: pytest.MonkeyPass) -> None:
    for name in KEY_ENV:
        monkeypatch.delenv(name, raising=False)


def _transport(handler):
    return httpx.MockTransport(handler)


def _google_ok(captured: list) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "finishReason": "STOP",
                        "content": {
                            "parts": [
                                {
                                    "inlineData": {
                                        "mimeType": "image/png",
                                        "data": PNG_B64,
                                    }
                                }
                            ]
                        },
                    }
                ]
            },
        )

    return _transport(handler)


def _openai_ok(captured: list, *, count: int = 1) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(
            200,
            json={
                "created": 123,
                "data": [{"b64_json": PNG_B64} for _ in range(count)],
                "usage": {"total_tokens": 42},
            },
        )

    return _transport(handler)


# --------------------------------------------------------------------- presets


def test_cover_preset_is_best_quality_everywhere():
    cover = PRESETS["cover"]
    assert cover["google"] == {"aspect_ratio": "1:1", "image_size": "4K"}
    assert cover["openai"]["size"] == "2048x2048"
    assert cover["openai"]["quality"] == "max"
    assert PRESETS["listing"]["openai"]["size"] == "2048x1536"


def test_model_aliases_and_env_override(monkeypatch: pytest.MonkeyPass):
    assert resolve_model("google", "Nano Banana Pro") == "gemini-3-pro-image"
    assert resolve_model("google", "nano-banana") == "gemini-3.1-flash-image"
    assert resolve_model("openai", "gpt-image-fast") == "gpt-image-2.6-flare"
    assert resolve_model("google", "gemini-some-future-model") == "gemini-some-future-model"
    monkeypatch.setenv("GEMINI_IMAGE_MODEL", "gemini-3.1-flash-image")
    assert resolve_model("google", None) == "gemini-3.1-flash-image"


# ---------------------------------------------------------------------- google


def test_google_generate_payload_and_parse():
    captured: list = []
    result = generate_images(
        "A pink crochet axolotl",
        provider="google",
        api_key="fake-google-key",
        transport=_google_ok(captured),
    )
    request = captured[0]
    assert request.url.path == "/v1beta/models/gemini-3-pro-image:generateContent"
    assert request.headers["x-goog-api-key"] == "fake-google-key"
    payload = json.loads(request.content)
    config = payload["generationConfig"]
    assert config["responseModalities"] == ["IMAGE"]
    assert config["imageConfig"] == {"aspectRatio": "1:1", "imageSize": "4K"}
    assert payload["contents"][0]["parts"][0]["text"] == "A pink crochet axolotl"
    assert result.provider == "google"
    assert result.model == "gemini-3-pro-image"
    assert result.images[0].data == PNG_BYTES
    assert result.images[0].mime_type == "image/png"


def test_google_edit_includes_reference_inline_data():
    captured: list = []
    ref = ReferenceImage.from_bytes(PNG_BYTES, filename="ref.png")
    result = edit_images(
        "Same axolotl in mint",
        (ref,),
        provider="google",
        api_key="fake-google-key",
        transport=_google_ok(captured),
    )
    payload = json.loads(captured[0].content)
    parts = payload["contents"][0]["parts"]
    assert parts[1]["inlineData"]["mimeType"] == "image/png"
    assert parts[1]["inlineData"]["data"] == PNG_B64
    assert result.images[0].data == PNG_BYTES


def test_google_image_size_normalised_and_aspect_validated():
    captured: list = []
    generate_images(
        "x",
        provider="google",
        preset=None,
        aspect_ratio="16:9",
        image_size="2k",
        api_key="fake-google-key",
        transport=_google_ok(captured),
    )
    config = json.loads(captured[0].content)["generationConfig"]
    assert config["imageConfig"] == {"aspectRatio": "16:9", "imageSize": "2K"}
    with pytest.raises(ImageGenerationError, match="aspect"):
        generate_images(
            "x", provider="google", preset=None, aspect_ratio="7:5",
            api_key="fake-google-key", transport=_google_ok([]),
        )


def test_google_safety_block_without_image_raises():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"candidates": [{"finishReason": "SAFETY", "content": {"parts": []}}]},
        )

    with pytest.raises(ImageProviderError, match="SAFETY"):
        generate_images(
            "x", provider="google", api_key="fake-google-key",
            transport=_transport(handler),
        )


# ---------------------------------------------------------------------- openai


def test_openai_generate_payload_and_parse():
    captured: list = []
    result = generate_images(
        "A pink crochet axolotl",
        provider="openai",
        api_key="fake-openai-key",
        transport=_openai_ok(captured, count=2),
        n=2,
    )
    request = captured[0]
    assert request.url.path == "/v1/images/generations"
    assert request.headers["authorization"] == "Bearer fake-openai-key"
    payload = json.loads(request.content)
    assert payload["model"] == "gpt-image-2.6-sunburst"
    assert payload["size"] == "2048x2048"
    assert payload["quality"] == "max"
    assert payload["n"] == 2
    assert payload["output_format"] == "png"
    assert [img.data for img in result.images] == [PNG_BYTES, PNG_BYTES]
    assert result.usage == {"total_tokens": 42}


def test_openai_edit_sends_multipart_references():
    captured: list = []
    ref = ReferenceImage.from_bytes(PNG_BYTES, filename="ref.png")
    result = edit_images(
        "Restyle the background",
        (ref,),
        provider="openai",
        api_key="fake-openai-key",
        transport=_openai_ok(captured),
    )
    request = captured[0]
    assert request.url.path == "/v1/images/edits"
    body = request.content
    assert b'name="prompt"' in body and b"Restyle the background" in body
    assert b'filename="ref.png"' in body
    assert PNG_BYTES in body
    assert result.images[0].data == PNG_BYTES


def test_openai_url_response_is_downloaded():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/images/generations":
            return httpx.Response(
                200, json={"data": [{"url": "https://cdn.invalid/out.png"}]}
            )
        assert str(request.url) == "https://cdn.invalid/out.png"
        return httpx.Response(200, content=PNG_BYTES, headers={"content-type": "image/png"})

    result = generate_images(
        "x", provider="openai", api_key="fake-openai-key", transport=_transport(handler)
    )
    assert result.images[0].data == PNG_BYTES
    assert result.images[0].mime_type == "image/png"


def test_openai_invalid_size_rejected_before_network():
    called: list = []

    def handler(request: httpx.Request) -> httpx.Response:
        called.append(request)
        return httpx.Response(200, json={"data": []})

    with pytest.raises(ImageGenerationError, match="multiple of 16"):
        generate_images(
            "x", provider="openai", preset=None, size="1000x1000",
            api_key="fake-openai-key", transport=_transport(handler),
        )
    assert called == []


# ------------------------------------------------------------------- behaviour


def test_missing_keys_raise_clear_errors(no_api_keys: pytest.MonkeyPass):
    def handler(request: httpx.Request) -> httpx.Response:  # pragma: no cover
        raise AssertionError("network must not be called without a key")

    with pytest.raises(MissingAPIKeyError, match="GOOGLE_API_KEY"):
        generate_images("x", provider="google", transport=_transport(handler))
    with pytest.raises(MissingAPIKeyError, match="OPENAI_API_KEY"):
        generate_images("x", provider="openai", transport=_transport(handler))


def test_reference_image_sniffing(tmp_path: Path):
    assert ReferenceImage.from_bytes(PNG_BYTES).mime_type == "image/png"
    assert ReferenceImage.from_bytes(JPEG_BYTES).mime_type == "image/jpeg"
    assert ReferenceImage.from_bytes(WEBP_BYTES).mime_type == "image/webp"
    with pytest.raises(ImageGenerationError, match="unsupported"):
        ReferenceImage.from_bytes(b"not an image at all........")
    path = tmp_path / "ref.webp"
    path.write_bytes(WEBP_BYTES)
    refs = load_reference_images((path,))
    assert refs[0].mime_type == "image/webp"
    assert refs[0].filename == "ref.webp"


def test_save_images_single_multiple_and_overwrite(tmp_path: Path):
    one = imaging.ImageGenerationResult(
        images=(GeneratedImage(PNG_BYTES, "image/png", "google", "m"),),
        provider="google",
        model="m",
        payload={},
    )
    target = tmp_path / "cover.png"
    assert save_images(one, target) == (target,)
    assert target.read_bytes() == PNG_BYTES
    with pytest.raises(ImageGenerationError, match="overwrite"):
        save_images(one, target)

    two = imaging.ImageGenerationResult(
        images=(
            GeneratedImage(PNG_BYTES, "image/png", "google", "m"),
            GeneratedImage(JPEG_BYTES, "image/jpeg", "google", "m"),
        ),
        provider="google",
        model="m",
        payload={},
    )
    paths = save_images(two, tmp_path / "pair.png")
    assert [p.name for p in paths] == ["pair-1.png", "pair-2.jpg"]
    assert all(p.is_file() for p in paths)


def test_dry_run_preview_needs_no_key_and_hides_image_data(no_api_keys: pytest.MonkeyPass):
    ref = ReferenceImage.from_bytes(PNG_BYTES, filename="ref.png")
    preview = build_request_preview(
        "A pink axolotl", provider="google", reference_images=(ref,)
    )
    dumped = json.dumps(preview)
    assert PNG_B64 not in dumped
    assert "fake" not in dumped
    config = preview["payload"]["generationConfig"]
    assert config["imageConfig"] == {"aspectRatio": "1:1", "imageSize": "4K"}
    assert "<env:" in preview["headers"]["x-goog-api-key"]


# ------------------------------------------------------------------------- CLI


def _run_cli(args: list[str]) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if k not in KEY_ENV}
    env["PYTHONPATH"] = str(ROOT / "src")
    return subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "generate_image.py"), *args],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )


def test_cli_dry_run_both_providers():
    google = _run_cli(["A pink axolotl", "--provider", "google", "--dry-run"])
    assert google.returncode == 0, google.stderr
    preview = json.loads(google.stdout)
    assert preview["model"] == "gemini-3-pro-image"
    assert preview["payload"]["generationConfig"]["imageConfig"]["imageSize"] == "4K"

    openai = _run_cli(
        ["A pink axolotl", "--provider", "openai", "--preset", "listing", "--dry-run"]
    )
    assert openai.returncode == 0, openai.stderr
    preview = json.loads(openai.stdout)
    assert preview["payload"]["model"] == "gpt-image-2.6-sunburst"
    assert preview["payload"]["size"] == "2048x1536"
    assert preview["payload"]["quality"] == "high"


def test_cli_missing_key_errors_cleanly(tmp_path: Path):
    out = tmp_path / "should_not_exist.png"
    proc = _run_cli(["A pink axolotl", "--provider", "google", "--output", str(out)])
    assert proc.returncode != 0
    assert "GOOGLE_API_KEY" in proc.stderr
    assert not out.exists()


def test_cli_main_generates_and_saves(tmp_path: Path, monkeypatch: pytest.MonkeyPass, no_api_keys):
    import scripts.generate_image as gen_cli

    ref_path = tmp_path / "ref.png"
    ref_path.write_bytes(PNG_1X1)
    out = tmp_path / "cover.png"
    seen: dict = {}

    def fake_generate_and_save(prompt, output, **kwargs):
        seen.update(prompt=prompt, output=Path(output), **kwargs)
        Path(output).write_bytes(PNG_1X1)
        image = GeneratedImage(PNG_1X1, "image/png", "google", "gemini-3-pro-image")
        return imaging.ImageGenerationResult(
            images=(image,),
            provider="google",
            model="gemini-3-pro-image",
            payload={},
            saved_paths=(Path(output),),
        )

    monkeypatch.setattr(gen_cli, "generate_and_save", fake_generate_and_save)
    rc = gen_cli.main(
        [
            "A pink axolotl",
            "--provider", "google",
            "--preset", "cover",
            "--image", str(ref_path),
            "--output", str(out),
        ]
    )
    assert rc == 0
    assert out.is_file()
    assert seen["prompt"] == "A pink axolotl"
    assert seen["provider"] == "google"
    assert seen["preset"] == "cover"
    assert len(seen["reference_images"]) == 1


# --------------------------------------------------------------- builder hook


def test_md_to_pdf_cover_prompt_generates_cover(tmp_path: Path, monkeypatch: pytest.MonkeyPass):
    from scripts import md_to_pdf as builder

    md_path = tmp_path / "pattern.md"
    pdf_path = tmp_path / "pattern.pdf"
    cover_png = tmp_path / "cover.png"
    md_path.write_text(
        "# Test Axolotl\n\n> **US terms** - Design Code NS-99\n\n"
        "A synthetic summary for the image hook test.\n\n## Safety\n\nLock the washers.\n",
        encoding="utf-8",
    )

    def fake_generate(prompt, *, provider, model, preset, output):
        assert prompt
        Path(output).parent.mkdir(parents=True, exist_ok=True)
        Path(output).write_bytes(PNG_1X1)
        return Path(output)

    monkeypatch.setattr(builder, "_generate_cover_image", fake_generate)
    builder.render(md_path, pdf_path, cover_prompt="pink axolotl", cover_image_output=cover_png)
    assert cover_png.is_file()
    assert pdf_path.is_file() and pdf_path.stat().st_size > 0


def test_md_to_pdf_cover_prompt_and_image_are_mutually_exclusive(
    tmp_path: Path, monkeypatch: pytest.MonkeyPass
):
    from scripts import md_to_pdf as builder

    md_path = tmp_path / "pattern.md"
    md_path.write_text("# T\n\nSummary.\n", encoding="utf-8")
    existing = tmp_path / "cover.png"
    existing.write_bytes(PNG_1X1)
    with pytest.raises(ValueError, match="only one"):
        builder.render(
            md_path, tmp_path / "out.pdf", cover_image=existing, cover_prompt="x"
        )
