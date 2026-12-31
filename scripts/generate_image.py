#!/usr/bin/env python3
"""Generate or edit images with Nano Banana (Gemini) or GPT Image.

Examples (run from the repo root; keys come from the environment):

    export GEMINI_API_KEY=...        # or GOOGLE_API_KEY
    export OPENAI_API_KEY=...

    # Best-quality square cover art (Google Nano Banana Pro, 4K)
    python scripts/generate_image.py "A handmade pink crochet axolotl plush" \
        --provider google --preset cover --output generated_images/axel-cover.png

    # OpenAI fine-detail cover at max quality
    python scripts/generate_image.py "A handmade pink crochet axolotl plush" \
        --provider openai --preset cover --output generated_images/axel-cover.png

    # Edit with a reference image (consistent character / new colourway)
    python scripts/generate_image.py "Same plush in mint green, plain background" \
        --provider google --image axel.png --output generated_images/axel-mint.png

    # Preview the exact request - no key, no network
    python scripts/generate_image.py "A pink axolotl" --provider openai --preset listing --dry-run

Presets (cover, listing, square, wide, tall, print) map to each provider's
best-quality settings; every preset value can be overridden flag by flag.
Generated files land in ./generated_images by default (git-ignored).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from crochet_checker.imaging import (  # noqa: E402
    PRESETS,
    ImageGenerationError,
    MissingAPIKeyError,
    build_request_preview,
    generate_and_save,
    load_reference_images,
)


def _default_output(prompt: str, provider: str) -> Path:
    slug = re.sub(r"[^a-z0-9]+", "-", prompt.lower()).strip("-")[:48] or "image"
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    return Path("generated_images") / f"{provider}-{slug}-{stamp}.png"


def _print_saved_details(saved_paths) -> None:
    try:
        from PIL import Image as PILImage
    except Exception:  # noqa: BLE001 - dimensions are a nicety, not required
        PILImage = None  # type: ignore[assignment]
    for path in saved_paths:
        detail = f"{path} ({path.stat().st_size:,} bytes)"
        if PILImage is not None:
            try:
                with PILImage.open(path) as img:
                    detail += f", {img.width}x{img.height}"
            except Exception:  # noqa: BLE001
                pass
        print(detail)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Generate or edit an image with Nano Banana (Gemini) or GPT Image (OpenAI).",
        epilog=(
            "Credentials: GOOGLE_API_KEY or GEMINI_API_KEY for --provider google; "
            "OPENAI_API_KEY for --provider openai. Set them as Codespace secrets "
            "or shell environment variables - never commit them."
        ),
    )
    parser.add_argument("prompt", nargs="*", help="text prompt describing the image")
    parser.add_argument("--prompt-file", type=Path, help="read the prompt from a text file")
    parser.add_argument(
        "--provider",
        default="google",
        choices=["google", "openai", "gemini", "gpt", "auto"],
        help="image provider (default: google / Nano Banana)",
    )
    parser.add_argument(
        "--model",
        default=None,
        help="model id or alias, e.g. nano-banana-pro, nano-banana, gpt-image-fast "
        "(provider default - best quality - if omitted; GEMINI_IMAGE_MODEL / "
        "OPENAI_IMAGE_MODEL env vars also work)",
    )
    parser.add_argument(
        "--preset",
        default="cover",
        choices=[*sorted(PRESETS), "none"],
        help="best-quality preset (default: cover); 'none' applies provider defaults only",
    )
    parser.add_argument("--aspect-ratio", default=None, help="Google only, e.g. 16:9, 1:1, 4:3")
    parser.add_argument("--image-size", default=None, help="Google only: 512, 1K, 2K, 4K, 8K")
    parser.add_argument("--size", default=None, help="OpenAI only, e.g. 2048x2048 or auto")
    parser.add_argument(
        "--quality",
        default=None,
        choices=["auto", "low", "medium", "high", "xhigh", "max"],
        help="OpenAI only (presets set this per provider)",
    )
    parser.add_argument(
        "--complexity",
        default=None,
        choices=["low", "medium", "high"],
        help="OpenAI only: planning effort before rendering",
    )
    parser.add_argument(
        "--image",
        action="append",
        default=[],
        metavar="PATH",
        help="reference image for editing (repeatable; switches to edit mode)",
    )
    parser.add_argument("--n", type=int, default=1, help="number of images, 1-10 (default: 1)")
    parser.add_argument(
        "--output-format",
        default="png",
        choices=["png", "jpeg", "webp"],
        help="OpenAI output format (default: png)",
    )
    parser.add_argument("--background", default=None, choices=["transparent", "opaque", "auto"])
    parser.add_argument("--moderation", default=None, choices=["auto", "low"])
    parser.add_argument(
        "--input-fidelity",
        default=None,
        choices=["low", "high"],
        help="OpenAI edits only: how closely to match reference images",
    )
    parser.add_argument("-o", "--output", type=Path, default=None, help="output file or directory")
    parser.add_argument("--overwrite", action="store_true", help="replace an existing output file")
    parser.add_argument("--timeout", type=float, default=600.0, help="per-request timeout seconds")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="print the exact request JSON (image data redacted) and exit; no key or network needed",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.prompt_file is not None:
        try:
            prompt = args.prompt_file.read_text(encoding="utf-8").strip()
        except OSError as exc:
            print(f"error: cannot read --prompt-file {args.prompt_file}: {exc}", file=sys.stderr)
            return 2
    else:
        prompt = " ".join(args.prompt).strip()
    if not prompt:
        print("error: a prompt is required (positional argument or --prompt-file)", file=sys.stderr)
        return 2

    try:
        reference_images = load_reference_images(args.image)
    except (ImageGenerationError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    preset = None if args.preset == "none" else args.preset
    common: dict = {
        "provider": args.provider,
        "model": args.model,
        "preset": preset,
        "aspect_ratio": args.aspect_ratio,
        "image_size": args.image_size,
        "size": args.size,
        "quality": args.quality,
        "n": args.n,
        "output_format": args.output_format,
        "background": args.background,
        "moderation": args.moderation,
        "complexity": args.complexity,
        "input_fidelity": args.input_fidelity,
    }

    if args.dry_run:
        try:
            preview = build_request_preview(prompt, reference_images=reference_images, **common)
        except ImageGenerationError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(preview, indent=2))
        return 0

    provider_label = "google" if args.provider in {"google", "gemini"} else (
        "openai" if args.provider in {"openai", "gpt"} else args.provider
    )
    output = args.output or _default_output(prompt, provider_label)
    try:
        result = generate_and_save(
            prompt,
            output,
            reference_images=reference_images,
            overwrite=args.overwrite,
            timeout=args.timeout,
            **common,
        )
    except MissingAPIKeyError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except ImageGenerationError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    _print_saved_details(result.saved_paths)
    print(
        f"provider={result.provider} model={result.model} preset={args.preset} "
        f"images={len(result.images)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
