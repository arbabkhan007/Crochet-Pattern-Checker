# Engine Unification Report

Verdict: **MACHINE_VERIFICATION_INCOMPLETE**

## Authoritative canonical engine
Single deterministic stitch-count engine: `src/crochet_checker/verification/engine.py` with the authoritative operation registry in `operations.py`. One execution model, one count-propagation model, one root-cause model.

## Production entry points verified as unified

- CLI (`crochet-check check --json`): **VERIFIED_PASS** — complete normalized output parity (VERIFIED_PASS)
- Python API (`api.check_pattern_sync`): **VERIFIED_PASS** — complete normalized output parity (VERIFIED_PASS)
- PDF extraction pipeline (`pdf.extraction.verify_pdf`): **VERIFIED_PASS** — complete normalized output parity (VERIFIED_PASS)
- Web/HTTP batch endpoint (`POST /api/verify/batch`): **VERIFIED_PASS** — complete normalized output parity (VERIFIED_PASS)
- Interactive visualizer export (`visualization.export`): **VERIFIED_PASS** — complete normalized output parity (VERIFIED_PASS)
- Process-isolated execution (`run_isolated_engine`): **VERIFIED_PASS** — complete normalized output parity (VERIFIED_PASS)

## Production entry points NOT verified as unified (reported, not claimed)


Every unified entry point above was executed in this run and its COMPLETE normalized engine output (status, steps, findings, axioms, counts) was compared for exact equality with the in-process API. Unverified paths are listed explicitly so the release gate never claims premature unification.
