#!/usr/bin/env python3
"""Canonical shared Novality pattern PDF builder (one spec = one design).

Usage:
    python build_pattern_pdf.py <spec.py> [--bw] [--strict]
                                [--check-only] [--out PATH]

The implementation lives in ``build_store_pdf.py`` (kept importable for
existing tooling); this entrypoint is the documented command line.
See that module's docstring for spec normalization, verification gates
(independent audit + static-analysis stages for the badge, canonical
engine additionally required under ``--strict``), font/language/metadata
finalization and postflight rules.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from build_store_pdf import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
