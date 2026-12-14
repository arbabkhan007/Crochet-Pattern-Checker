# 02 — Complete regression report

## Environment
Python 3.11.2. Created `.venv`; installed `-e '.[dev,build]'` plus `pypdf` and `jsonschema` locally, with no manifest edit. HEAD `6ac04dbf882b8ecf27f0516f76212797c60cb7aa`. Full command `.venv/bin/pytest -q`; pytest reports 16.32 s (shell wall 16.87 s).

## Full suite
**474 collected/executed: 465 passed, 9 failed, 0 skipped, no collection errors.** Two warnings: Starlette TestClient/httpx deprecation; PyPDF2 deprecation. The previous result (465/9) is confirmed exactly.

## Failures and diagnosis
1–5, 7. `tests/pdf/test_ns01_pdf_pipeline.py::{test_compiled_model_matches_canonical_ns01_master,test_model_validation_rejects_inconsistent_join_or_direction,test_source_tables_drive_checkbox_count_and_print_scale,test_vector_placement_svg_uses_current_rounds,test_assembly_overview_callouts_follow_compiled_rounds_and_join,test_both_ns01_pdf_editions_pass_generated_output_regression}`. All fail in `tools/ns01_pdf_model.py:310`, `_match` unable to derive eye placement from its strict regex `Place the <mm> eyes between Rnds <n> and <n>, <n> stitches apart`. Current Hamish source says “the 12 mm eyes go in between Rnds 9 and 10, 7 stitches apart”. This is a source-to-build-model contract brittleness/regression, not evidence the pattern wording is incorrect. Do not rewrite pattern merely to satisfy regex. Fix should parse equivalent phrasing robustly or use structured source data.
6. `test_photo_qa_reports_resolution_and_human_review_hold`: `FileNotFoundError` for `assets/patterns/ns01/hamish_cover_concept.png`; required input asset absent. Fixture/release setup blocker; no asset fabricated.
8. `tests/validation/test_complete_collection_archive.py::test_complete_collection_archive_matches_release_files_byte_for_byte`: `StopIteration` because release directory has no matching `NS01_*_Crochet_Pattern.pdf`; missing release artifact.
9. `tests/validation/test_ns16_ns17_archive.py::test_ns16_ns17_archive_is_exact_crc_clean_and_byte_identical`: expected `release/Novality_Crochet_Studio_NS16-NS17_PDF_AND_MARKDOWN_COLLECTION.zip` absent; missing release artifact.

## Targeted commands
| Command | Result |
|---|---|
| `.venv/bin/pytest -q tests/validation/test_stitch_counts.py` | 14 passed (0.28s) |
| `.venv/bin/pytest -q tests/validation tests/test_verdict.py` | 75 passed, 2 failed (archive failures above), 3.01s |
| `.venv/bin/pytest -q tests/parser` | 26 passed, 0.61s |
| `.venv/bin/pytest -q tests/simulation tests/geometry` | 54 passed, 1.68s |
| `.venv/bin/pytest -q tests/pdf` | 25 passed, 7 failed, 1.45s |
| `.venv/bin/pytest -q tests/ai_providers tests/ai tests/web/test_consensus_api_upgrade.py` | 71 passed, 1 warning, 1.42s |
| `.venv/bin/pytest -q tests/validation/test_complete_collection_archive.py tests/validation/test_ns16_ns17_archive.py` | 2 failed; missing artifacts |

The focused group counts overlap and must not be summed. CLI smoke runs against Abyssal original and corrected are included in `14_PERMANENT_BENCHMARK_REPORT.md`; both exit 1. Live AI, visual rendering and full release build remain unrun.
