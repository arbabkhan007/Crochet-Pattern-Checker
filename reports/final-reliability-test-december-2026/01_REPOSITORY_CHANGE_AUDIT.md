# 01 — Repository change audit

Audit conducted under the current `arena/2354bf89-crochet-pattern-checker` worktree. A pre-audit tar snapshot was created at `/tmp/crochet-checker-pre-audit-snapshot.tar.gz` (3.9 MiB, excludes `.git`, `.venv`, caches). No application code or user pattern files were modified by this audit. Reports and two captured CLI JSON outputs were added under this report directory. Test environment setup created `.venv` only.

## Repository facts
- Python: 3.11.2; project declares Python >=3.10.
- Branch: `arena/2354bf89-crochet-pattern-checker`.
- HEAD: `6ac04dbf882b8ecf27f0516f76212797c60cb7aa` (`Merge pull request #7...`), shown as grafted/shallow. `git log -5` exposed only this commit. This does not match prior conversational claims that later ZIP commits were current HEAD; the audit follows actual checkout state.
- Worktree modifications before audit: patterns 01–04; `src/crochet_checker/validation/stitch_counts.py`; `tests/validation/test_stitch_counts.py`; `tools/pattern_release_audit.py`; numerous untracked user/review/report files. Deleted files: none. Exact pre-audit state was captured in snapshot and git status.
- Current source diff in `stitch_counts.py` adds `actual_count`, `declared_count`, and `root_cause_location`; test diff adds count-separation and linear-root cases. `tools/pattern_release_audit.py` includes added examples/required-text edits. Pattern edits were preserved and not altered.
- Dependencies: core `pyproject.toml` includes PyPDF2/FastAPI/Uvicorn/multipart/httpx/Pydantic/Click/Rich; `build` extra includes reportlab/Pillow/PyMuPDF/ffmpeg; `dev` includes pytest/pytest-cov. Tests also import `pypdf` and `jsonschema`, not in those declared extras, requiring local extra installation for collection.
- Environment: Linux x86_64; pytest 9.2.0; project 1.0.0; pypdf 7.3.1; PyPDF2 3.0.1; reportlab 5.1.3; PyMuPDF 2.2; jsonschema 4.26.0; FastAPI 0.168.0; Pydantic 2.14.4; Click 8.5.1; Rich 15.0.0. No provider credential variables were configured (presence only checked; no values printed). Live AI was not run.
- Test configuration: `pyproject.toml` sets pytest `testpaths=["tests"]`; pytest-cov is in dev extras; coverage `fail_under=70` applies when coverage is invoked, but this run did not invoke coverage.

## Exact files inspected
`pyproject.toml`, `.gitignore`, `README.md`; `src/crochet_checker/validation/stitch_counts.py`, `validation/validator.py`, `validation/__init__.py`, `model/instruction.py`, `model/row.py`, `model/stitch.py`, `parser/parser.py`, `parser/grammar.py`, `ai_providers/settings.py`, `cli.py`; `tools/ns01_pdf_model.py`, `tools/ns01_pdf_asset_qa.py`; `tests/validation/test_stitch_counts.py`, `test_complete_collection_archive.py`, `test_ns16_ns17_archive.py`; `tests/parser/*`, `tests/simulation/*`, `tests/geometry/*`, `tests/pdf/*`, `tests/ai_providers/*`, `tests/ai/*`, `tests/test_verdict.py`, `tests/web/test_consensus_api_upgrade.py`; modified patterns 01–04; `tools/pattern_release_audit.py`; Abyssal original/corrected/review/verifier/second-stage review; prior reliability reports; git status/diff/log and named release paths.

## Previous finding status vs present evidence
| Previous issue | Current implementation/evidence | Status |
|---|---|---|
| Actual vs declared counts | Exposed separately in stitch-count row summaries; tested 18 vs declared20; full test suite includes new tests | PARTIALLY_FIXED |
| Assumed count provenance | Ambiguous-round branch may use stated total as next expected count; no `assumed_count` field | STILL_PRESENT |
| Root-cause tracking | New global `upstream_root`; reproduced stale cross-component link and missing state reset | PARTIALLY_FIXED (bug remains) |
| Component boundaries | parser detects pieces, but tested stitch validator consumes flat `pattern.rounds`; no component reset in loop | STILL_PRESENT |
| Parser reliability | 26 parser tests pass, but nested repeat and certain syntax are silently misrepresented in manual probes | STILL_PRESENT |
| Construction validation | assembly features/tests exist; no full generalized test corpus; Abyssal checker output misses major math | NOT_TESTED / PARTIAL |
| False-positive control | live Abyssal CLI reports ghost-material error despite materials referenced in body; no approved corpus | STILL_PRESENT |
| PDF reliability | 7 PDF tests fail (source wording contract and missing image); 25 PDF tests pass | STILL_PRESENT |
| AI consensus | 71 provider/mock tests pass; no credentials/live independent outputs | NOT_TESTED |
| Verdict scoring | verdict tests pass in suite; no calibrated graded corpus/end-to-end benchmark | NOT_TESTED |

No issue is labeled fixed solely because code exists. Previous official score/verdict: 44/100, NOT READY. Current evidence-based reassessment is 37/100, NOT READY (see final report).
