# 🤝 Contributing

Thank you for contributing! Please read our guidelines.

## 🐛 Report Bugs
[Open an issue](https://github.com/arbabkhan007/Crochet-Pattern-Checker/issues/new?template=bug_report.md)

## 💡 Request Features
[Open a feature request](https://github.com/arbabkhan007/Crochet-Pattern-Checker/issues/new?template=feature_request.md)

## 🔧 Code Contributions
1. Fork the repo
2. Create a branch (`git checkout -b feature/amazing`)
3. Make changes and add tests
4. Run `pytest` (the suite must pass)
5. Commit and push
6. Open a Pull Request

## 🧹 Repository Hygiene

- Do not commit virtual environments, caches, bytecode, `node_modules`, or generated build output. `.gitignore` and CI checks enforce this.
- Keep source patterns, tests, and documented product deliverables; do not remove assets by extension alone.
- Put large release-only bundles in GitHub Releases or object storage, with a checksummed manifest and stable download links.
- Do not rewrite shared Git history or force-push cleanup without explicit maintainer coordination.

### Repository map

- `src/crochet_checker/` — the checker itself: `parser/` (written-pattern parsing), `verification/` (canonical engine, verdict, release gate), `validation/` (legacy validator, count assessment, execution checks), `ast/` + `engine/` (unrolling and stitch consumption), `lexer/` + `model/` (text and data model), plus `api/`, `web/`, `pdf/`, `ai/`, and `visualization/` presentation layers.
- `tests/` — pytest suite, including `tests/golden_fixtures/` (locked expected findings), `tests/verification/` and `tests/validation/` (engine and validator contracts), and entry-point parity tests.
- `examples/` — small regression patterns referenced by the README table; keep that table in sync (a test checks it).
- `tools/` — maintainer utilities (test runners, fixture fetchers); `tools/legacy/` holds archived one-off scripts kept for reference.
- `docs/reports/` — generated report artifacts retained for reference; new generated reports belong in temp folders, not tracked paths.
- `web/` — the web studio front end; `scripts/`, `benchmarks/`, `evals/`, `schemas/` — supporting tooling and datasets.
- Storefront material (SEO/strategy documents and finished product patterns such as the `*_FINAL.md` files and `NovalityStore_*` documents) currently lives at the repository root and in collection folders such as `novality_kits/` and `final_patterns/`; moving it is tracked as future cleanup, to be done last.

## 📝 Pattern Format

Thank you! 🧶
