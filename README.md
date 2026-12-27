# Crochet Pattern Checker

A deterministic checker for written crochet patterns. It parses US rounds and rows, counts stitches, and reports contradictions. The deterministic check does not use a language model to decide stitch counts.

Version 1.0.0 · [Repository](https://github.com/arbabkhan007/Crochet-Pattern-Checker)

## What a result means

`PASS` means the written checks that ran found no errors or warnings. It does not certify physical construction, fit, gauge, safety, or the interpretation of every sentence. `NEEDS_REVIEW` means some count or instruction could not be fully verified; consult the `not_checked` details. The report also exposes its `valid` value, count assessments, and stitch-count report.

The `check` command prints errors, warnings, lines not checked, purchase limitations, and checks that were not run. It does not count stitches from photographs or interpret chart images. A reported measurement or yarn quantity is an estimate, not a measured result.

A line beginning with `>` is treated as a quotation, and a prohibition such as `do not` is not treated as an instruction. The checker recognizes written closure and assembly references such as `Cinch shut` and `sew head to body`; these do not prove that a physical piece was made.

## Quick start

```bash
git clone https://github.com/arbabkhan007/Crochet-Pattern-Checker.git
cd Crochet-Pattern-Checker
python -m pip install -e ".[dev]"

crochet-check check examples/amigurumi.txt
crochet-check verify examples/amigurumi.txt
crochet-check serve --port 8000
```

PDF output may require WeasyPrint and its system libraries. See the project configuration for the supported optional dependencies.

## Count-safety example

This is a valid start for a six-stitch sphere:

```text
Round 1: 6 sc into magic ring (6)
Round 2: inc x 6 (12)
Round 3: (sc, inc) x 6 (18)
Round 4: (2 sc, inc) x 6 (24)
```

`Round 2: (sc, inc) x 6 (18)` after a six-stitch round is an error: the repeat consumes 12 input stitches when only 6 are available. A count change greater than twofold is a review warning on its own, not proof of an error. A declared total does not repair an over-consumed or otherwise unverified sequence.

## Commands

| Command | Purpose and limits |
|---|---|
| `check <file>` | Deterministic written-pattern check; exits nonzero when the report is invalid. |
| `verify <file>` | Axiom-engine constructibility proof; it is not a physical test. |
| `validate-all <file>` | Four-layer report and release gate; release readiness also requires the requested artifact and human sign-offs. |
| `render`, `render-3d`, `simulate` | Written-count diagrams, maps, and geometry; not chart-image interpretation or measured dimensions. |
| `measure`, `gauge`, `yarn-calc` | Estimates from written counts or an entered swatch gauge; not measurements of a made piece. |
| `convert`, `standards`, `diff`, `export` | Terminology conversion, standards lookup, count comparison, and exports of existing written representations. |
| `pdf`, `report`, `explain`, `progress` | Printable/report output, rule-based explanation, and a local round checklist. |
| `image` | Creates a placeholder cover by default; an image provider may be configured separately. It does not analyze stitches in an image. |
| `config` | Shows or sets provider configuration. Keep any configured credentials private. |
| `serve` | Starts the web UI and REST API. |

The normal checker is deterministic. Optional provider-based or consensus review is separate and advisory; it cannot override deterministic stitch-count findings or certify a made object.

## Web app and API

The web app includes checking, visualization, gauge/yarn, conversion, and reporting tools. The API includes pattern checking, rendering/simulation, gauge, chart, verification, yarn/hooks, conversion, reports/PDF, health, and version routes. API documentation is available at `/docs` while the server is running.

## Example regression patterns

| File | Expected result |
|---|---|
| `examples/amigurumi.txt` | `PASS` |
| `examples/simple_hat.txt` | `PASS` |
| `examples/scarf.txt` | `PASS` |
| `examples/baby_booties.txt` | `ERROR` (four findings) |
| `examples/intentionally_broken_pattern.txt` | `ERROR` (four findings, including over-consumption) |
| `examples/mini_sphere.txt` | `ERROR` (four findings) and one warning |
| `examples/fire_goat_2027.txt` | `NEEDS_REVIEW` (no errors or warnings; 39 rounds take their counts from the stated totals, so the score is withheld) |
| `examples/ns16_mini_stocking.txt` | `NEEDS_REVIEW` (no errors; one short-row warning; 7 rounds take their counts from the stated totals, so the score is withheld) |

The two multi-piece examples deserve a note. `fire_goat_2027` passes the canonical verification engine (`VERIFIED_PASS` with no findings), but the legacy validator marks it `NEEDS_REVIEW` because in 39 rounds the stitch operators are not all countable from the text alone and the count is taken from the writer's stated total. `ns16_mini_stocking` fails the canonical engine (`VERIFIED_FAIL`): its heel-flap pickup rows and foot pickups work into stitches the text never establishes as countable operations, so those sections are reported rather than silently passed. The errors in `baby_booties`, `mini_sphere` and `intentionally_broken_pattern` above are expected.

These are regression examples, not independent craft review or proof of general coverage. The golden fixture set is deliberately small and remains provisional; see `tests/golden_fixtures/README.md`.

## Tests

```bash
python -m pytest -q
```

`tests/test_span.py` includes 5,000 generated sentence cases. That is synthetic test coverage, not evidence of broad real-pattern performance or 5,000 independent rules. The `learning_pairs/` files are regression probes; they are not a substitute for independent human craft review.
