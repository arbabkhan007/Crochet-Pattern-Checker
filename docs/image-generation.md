# Image generation tools (Nano Banana + GPT Image)

Best-quality AI image generation for pattern covers, listing photos and
illustrations, with two providers behind one command:

| Provider flag | Family | Default model (best quality) | Also available |
| --- | --- | --- | --- |
| `--provider google` | **Nano Banana** (Gemini) | `gemini-3-pro-image` (Nano Banana Pro, up to 4K, up to 14 reference images) | `nano-banana` → `gemini-3.1-flash-image` (Nano Banana 2, 512–4K), `nano-banana-lite`, `nano-banana-3` |
| `--provider openai` | **GPT Image** | `gpt-image-2.6-sunburst` (fine detail, quality up to `max`) | `gpt-image-fast` → `gpt-image-2.6-flare` (quick iterations) |

The older `gemini-2.5-flash-image`, `gpt-image-1` and `gpt-image-1.5` models
have been shut down by their providers (Oct–Dec 2026), so they are not
offered. Pass any current model id directly with `--model` to use a newer
one when it appears.

## Setup (keys never go in this repo)

Set keys as Codespace secrets or in your local shell environment:

```bash
export GEMINI_API_KEY=...        # or GOOGLE_API_KEY
export OPENAI_API_KEY=...
```

`.env` files are git-ignored; never commit a key. Optional defaults:
`GEMINI_IMAGE_MODEL` / `OPENAI_IMAGE_MODEL` (see `.env.example`).

## CLI: `scripts/generate_image.py`

```bash
# Best-quality square cover art (Nano Banana Pro, 4K)
python scripts/generate_image.py "A handmade pink crochet axolotl plush, soft window light, plain cream background" \
    --provider google --preset cover --output generated_images/axel-cover.png

# Same brief with OpenAI GPT Image (2048x2048, max quality)
python scripts/generate_image.py "A handmade pink crochet axolotl plush, soft window light, plain cream background" \
    --provider openai --preset cover --output generated_images/axel-cover.png

# Edit / consistent character from a reference image (new colourway)
python scripts/generate_image.py "The same plush in mint green yarn, identical pose and background" \
    --provider google --image generated_images/axel-cover.png --output generated_images/axel-mint.png

# Marketplace listing preset (4:3, large), 2 variations
python scripts/generate_image.py "Crochet axolotl product photo on a linen cloth" \
    --provider openai --preset listing --n 2 --output generated_images/listing.png

# Preview the exact request - no key needed, no network call
python scripts/generate_image.py "A pink axolotl" --provider google --preset tall --dry-run
```

Useful flags: `--model`, `--preset` (`cover`, `listing`, `square`, `wide`,
`tall`, `print`, `none`), `--prompt-file`, `--image` (repeatable),
`--output-format png|jpeg|webp`, `--background transparent`, `--overwrite`,
`--timeout`. Quality/size overrides: Google `--aspect-ratio` + `--image-size`
(`512`, `1K`, `2K`, `4K`, `8K` — uppercase K); OpenAI `--size` (edges must be
multiples of 16, aspect 1:3–3:1, max 3840px per edge) + `--quality`
(`low`…`max`) + `--complexity`.

Default output goes to `./generated_images/` (git-ignored). Existing files
are never overwritten unless `--overwrite` is passed.

## Builder hook: generate the cover inside `md_to_pdf`

```bash
python scripts/md_to_pdf.py pattern.md pattern.pdf \
    --cover-prompt "A handmade pink crochet axolotl plush, cover photo, plain background" \
    --cover-provider google --cover-preset cover \
    --cover-image-output generated_images/cover.png
```

`--cover-prompt` replaces `--cover-image` (passing both is an error, as is
combining it with `--print-saver`). The generated file is reused as the
cover artwork; keep it with the pattern sources if you want the same art in
later builds.

## Library: `crochet_checker.imaging`

```python
from crochet_checker.imaging import edit_images, generate_and_save, load_reference_images

# Text-to-image with the best-quality preset
result = generate_and_save(
    "A handmade pink crochet axolotl plush, soft window light",
    "generated_images/axel-cover.png",
    provider="google",          # or "openai"
    preset="cover",
)

# Consistent-character edit from references
refs = load_reference_images(["generated_images/axel-cover.png"])
result = edit_images(
    "Same plush, mint colourway, identical pose",
    refs,
    provider="google",
    preset="cover",
)

# Offline request inspection (no key, no network)
from crochet_checker.imaging import build_request_preview
preview = build_request_preview("A pink axolotl", provider="openai", preset="listing")
```

## Quality tips

- **Resolution is opt-in on Google**: omitting `imageSize` caps output at
  1K. The `cover`/`print` presets request 4K; use `--image-size 2K` when
  iterating cheaply, then re-run at 4K for the final.
- **Reference images keep characters consistent**: feed the approved cover
  as `--image` for colourways (Google accepts up to 14 references, OpenAI
  up to 16). Describe what must stay the same *and* what should change.
- **4K/8K can take minutes**: the default timeout is 600s per request.
- **Safety blocks surface as errors**: if a provider refuses a prompt or
  returns text instead of an image, the tool exits non-zero with the
  provider's reason instead of writing a bogus file.
- **Disclose AI artwork**: generated covers are AI illustrations, not
  photographs of a finished sample. Keep the render disclosure on the
  cover (the pattern PDFs already carry one) and in marketplace listings.
  Providers may also embed content credentials/watermarks in outputs.
- **Cost**: both providers bill per image (resolution/quality dependent) —
  check current provider pricing before batch runs, and use `--dry-run`
  plus the cheaper `--preset square` while composing prompts.

## Troubleshooting

- `MissingAPIKeyError` / “requires GOOGLE_API_KEY…” — set the env var (see
  Setup). Keys are read at call time; `--dry-run` never needs one.
- Google `400` on aspect/size — use a listed aspect ratio (`1:1`, `4:3`,
  `16:9`, …) and uppercase image sizes (`2K`, not `2k` — the CLI accepts
  either and normalises).
- OpenAI `400` on size — edges must be multiples of 16 with total pixels
  between 655360 and 8294400; the presets already comply.
- Timeout on 4K — raise `--timeout` (seconds) or drop to the `listing`
  preset while iterating.
