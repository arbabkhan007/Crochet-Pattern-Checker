# Crochet Pattern Checker

A deterministic checker for written crochet patterns. It parses US rounds and rows, counts stitches, and reports contradictions. The deterministic check does not use a language model to decide stitch counts.

Version 1.0.0 · [Repository](https://github.com/arbabkhan007/Crochet-Pattern-Checker)

## What a result means

`PASS` means the written checks that ran found no errors or warnings. It does not certify physical construction, fit, gauge, safety, or the interpretation of every sentence. `NEEDS_REVIEW` means some count or instruction could not be fully verified; consult the `not_checked` details. The report also exposes its `valid` value, count assessments, and stitch-count report.

| Status | Meaning | Score | `check` exit code |
|---|---|---|---|
| `PASS` | Every counted line was calculated from its operators; no errors or warnings. | 100/100 | 0 |
| `PASS_WITH_WARNINGS` | Verified, with warnings worth reading. | 90/100 | 0 |
| `NEEDS_REVIEW` | No error was forced, but some counts were assumed from stated totals or could not be parsed. The `not_checked` list names them, grouping consecutive lines (for example "Lines 8–9"). | Not scored — shown as "not scored (x of y lines verified)", never as a perfect score. | 1 |
| `ERROR` | Contradictions found. Each error shows the line, the expected and actual counts where known, and a suggested fix. | 100 − 25 per error, minimum 0 | 1 |

Exit code 2 means the command line itself was wrong (for example a missing file argument). The canonical verification engine separately reports `VERIFIED_PASS` or `VERIFIED_FAIL`; it is stricter about sections that start mid-piece (see the limitations below).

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

Sample output for a three-round start (excerpt):

```text
$ crochet-check check quick.txt
...
Canonical engine: VERIFIED_PASS (ending count 18)
...
Status: PASS  |  Score: 100/100
...
```

The web UI (`crochet-check serve`) at desktop and phone widths:

<p><img src="docs/images/web-ui-desktop.png" alt="Web UI on a desktop screen" width="720"></p>
<p><img src="docs/images/web-ui-mobile.png" alt="Web UI on a phone screen" width="260"></p>

Screenshots are static renders of the served page; run the app for the interactive checker.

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

## Supported phrasings and limitations

Written instructions the checker understands include:

- Stitches `ch`, `sc`, `hdc`, `dc`, `tr`, `sl st`, increases and decreases (including counted forms such as `sc2tog`), in both orders: `6 sc` and `sc 6`.
- "In each stitch" phrasings with or without `around`/`across`: `sc in each st around`, `Inc in each st`, `sc in the BLO of each of the 10 sts`.
- Repeats: `(sc 1, inc) x 6`, `*sc, inc* 6 times`, and stated ending totals in parentheses or brackets, `(18)` or `[18]`.
- Round/row headers (`Rnd 3:`, `Round 3:`, `Row 3:`), ranges (`Rnd 8-14:`), and labelled rounds (`Pickup round:`, `Evening round:`).
- Flat work: turning chains, `TURN`, `DO NOT TURN`, and short rows that explicitly leave stitches unworked.
- Piece headings, including headings with notes and quantities: `HEAD (cream)`, `HORNS make 2`, followed by assembly prose.
- Join sentences (`Join with sl st to first sc. (20)`), which close a round without adding stitches.

Known limitations:

- Sections that begin by working into stitches the text never establishes — heel-flap pickups, foot pickups along a flap edge — cannot be counted from the operators alone. They are reported (`NEEDS_REVIEW` / `VERIFIED_FAIL`) rather than silently passed; see `examples/ns16_mini_stocking.txt`.
- Text only: photographs and chart images are not read, and measurements or yarn quantities remain estimates.
- Colour changes, stuffing, and sewing assembly are recognised as prose where the rules above cover them; they are not stitch-counted.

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
| `examples/fire_goat_2027.txt` | `PASS` |
| `examples/ns16_mini_stocking.txt` | `NEEDS_REVIEW` (no errors; one short-row warning; 5 of 19 counted lines assumed from stated totals, so the score is not scored) |

The two multi-piece examples deserve a note. `fire_goat_2027` passes both engines (`PASS` here and `VERIFIED_PASS` in the canonical engine with no findings): every bracketed repeat such as `(sc 1, inc) x 6 [18]` is calculated from its operators rather than taken from the stated total. `ns16_mini_stocking` is `NEEDS_REVIEW` above and fails the canonical engine (`VERIFIED_FAIL`): its heel-flap pickup rows and foot pickups work into stitches the text never establishes as countable operations, so those sections are reported rather than silently passed. The errors in `baby_booties`, `mini_sphere` and `intentionally_broken_pattern` above are expected. A regression test checks this table against actual checker output, so the rows stay honest as the checker changes.

These are regression examples, not independent craft review or proof of general coverage. The golden fixture set is deliberately small and remains provisional; see `tests/golden_fixtures/README.md`.

## Tests

```bash
python -m pytest -q
```

`tests/test_span.py` includes 5,000 generated sentence cases. That is synthetic test coverage, not evidence of broad real-pattern performance or 5,000 independent rules. The `learning_pairs/` files are regression probes; they are not a substitute for independent human craft review.
