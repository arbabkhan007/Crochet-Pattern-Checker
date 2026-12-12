# Four-layer validation and release gate

The integrated pipeline brings the repository's existing arithmetic, axiom,
construction, AI-review, and publication components into one report. It is
available as a Python API and as `crochet-check validate-all`.

## Run it

```bash
# Written checks plus a supplied final PDF; save a machine-readable audit.
crochet-check validate-all patterns/my-pattern.md \
  --pdf output/my-pattern.pdf \
  --output output/my-pattern-release-audit.json

# A READY gate also needs explicit human review acknowledgements.
crochet-check validate-all patterns/my-pattern.md \
  --pdf output/my-pattern.pdf \
  --signoff-physical-sample \
  --signoff-visual-pdf \
  --signoff-safety \
  --output output/my-pattern-release-audit.json

# Optional provider review. If providers are configured, the full pattern text
# may be sent to those external services.
crochet-check validate-all patterns/my-pattern.md \
  --pdf output/my-pattern.pdf \
  --ai-review --require-ai-review
```

The command writes a full JSON report with `--json`, or saves the report with
`--output`. It exits non-zero unless the release gate is `READY`. A missing PDF,
parser coverage caveat, hard finding, warning requiring review, or missing human
sign-off prevents a READY decision. AI is opt-in and is not contacted by the
default command.

## Layers

1. **Mathematical** — executes numbered rows/rounds using actual preceding
   counts, checks declared totals and count propagation, reviews row/round
   transition warnings, and runs the formal virtual-hook axiom proof.
   Parser-coverage caveats remain visible; a stated
   total is never used to repair an unknown execution state.
2. **Crochet construction** — runs the advanced written-construction checks,
   parser/assembly coverage scans, written assembly map, and simulation
   readiness preflight. Geometry maps are schematic and based on written
   counts; no physical yarn/fabric solver or loop-accessibility proof is
   claimed.
3. **AI review** — optionally calls the repository's configured
   `ConsensusRunner`. It records consensus, findings, blockers, and a digest of
   the AI report. A successful AI review cannot override a deterministic error.
   With no `--ai-review`, the layer is `NOT_RUN` and no provider is contacted.
4. **Publication** — runs existing commercial text linters and checks for a
   clear title, materials, gauge when a size/fit claim is present, and
   safety-sensitive wording. With a PDF, it checks the PDF structure/text
   extraction and compares explicit numbered row/round labels and stated totals
   with nearby extracted PDF text. The anchor comparison is **not** a full
   semantic diff of every instruction, chart, image, or layout element.

## Status meanings

Each layer reports one of:

- `PASS`: all applicable automated checks passed.
- `PASS_WITH_WARNINGS`: checks completed, but a warning needs attention.
- `FAIL`: a deterministic error was found.
- `INCONCLUSIVE`: required evidence was missing, unreadable, ambiguous, or
  outside parser coverage.
- `NOT_RUN`: an optional layer, currently AI review, was not requested.

The overall report is `FAIL` if any layer fails, `INCONCLUSIVE` if any layer is
inconclusive or not run, `PASS_WITH_WARNINGS` if all completed layers pass with
warnings, and `PASS` only when all four layers pass. The separate release gate
requires `PASS` for mathematical, construction, and publication layers. AI is
advisory unless `--require-ai-review` is supplied. A READY gate additionally
requires the three human attestations shown below.

## Human sign-offs

- `--signoff-physical-sample`: a human reviewed a made sample and any applicable
  measured gauge/fit.
- `--signoff-visual-pdf`: a human reviewed the rendered PDF at its intended
  print/display size.
- `--signoff-safety`: a human reviewed materials, age/use warnings, and
  applicable safety guidance.

These flags record acknowledgement only. They are not machine proof, do not
make missing evidence true, and do not constitute a product-safety or legal
certificate. The report labels each sign-off as a human attestation.

## Python API

```python
import asyncio
from crochet_checker.validation import FourLayerValidationPipeline

report = asyncio.run(
    FourLayerValidationPipeline().run(
        open("patterns/my-pattern.md", encoding="utf-8").read(),
        pdf_path="output/my-pattern.pdf",
        manual_signoffs={
            "physical_sample_review": True,
            "visual_pdf_review": True,
            "safety_review": True,
        },
    )
)

print(report.to_dict()["release_gate"]["status"])
```

To use an injected AI review runner in an application or test, pass it to
`FourLayerValidationPipeline(ai_runner=...)` and set `include_ai_review=True`.
`require_ai_review=True` also turns the layer on and makes it mandatory for the
release gate. Use only with deliberate consent to the configured provider
requests.

The serialized report contains source/PDF SHA-256 hashes and a `report_sha256`
digest. This binds the audit record to the supplied bytes and detects accidental
report edits; it is not a digital signature and does not prove the PDF was
produced from the exact source revision.

## What remains human/physical

The pipeline does not read chart images or count stitches from photos, make a
physical sample, measure gauge, solve fabric mechanics, assess fit or comfort,
render pages for visual inspection, or certify safety. PDF text extraction can
also be incomplete for image-only/scanned files. Swatching and human visual,
construction, and safety review remain necessary for any real product release.
