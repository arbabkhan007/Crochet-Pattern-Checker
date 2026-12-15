#!/usr/bin/env python3
"""Strictly audit the 17 US-terms manuscript sources and build paired PDFs.

Builds a color PDF and a monochrome print-saver PDF for each pattern. Audit
findings are preserved and surfaced on the PDF cover/footer; no issue is waived
or converted into a PASS by this builder. Written checks do not substitute for
physical sample or marketplace review.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "NS17_US_ONLY"
PDF_COLOR = OUT / "pdf" / "color"
PDF_PRINT = OUT / "pdf" / "print-saver"
AUDIT_JSON = OUT / "strict_release_audit.json"
AUDIT_MD = OUT / "STRICT_RELEASE_AUDIT.md"
sys.path[:0] = [str(ROOT), str(ROOT / "src"), str(ROOT / "docs" / "kit")]
from crochet_checker.verification.stages import (  # noqa: E402
    domain_isolation, edge_lineage, gauge_band, open_boundary, run_stages,
)
import audit_lib  # noqa: E402
from audit_overrides import OVERRIDES  # noqa: E402
from scripts.md_to_pdf import render  # noqa: E402

COLLECTION = OUT / "audit.json"
UK_WORD = re.compile(r"\b(?:UK|British)\b", re.I)
LATEX = re.compile(r"\$[^\n]*\$|\\(?:times|text|frac|begin|end)\b")


def _cli_audit(path: Path) -> dict:
    proc = subprocess.run(
        [str(ROOT / ".venv" / "bin" / "crochet-check"), "check", "--json", str(path)],
        cwd=ROOT, text=True, capture_output=True, check=False,
    )
    try:
        output = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return {"return_code": proc.returncode, "parse_error": True,
                "stdout": proc.stdout[-2000:], "stderr": proc.stderr[-2000:]}
    findings = output.get("findings", [])
    return {
        "return_code": proc.returncode,
        "overall_status": output.get("overall_status"),
        "score": output.get("score"),
        "errors": [x for x in findings if x.get("severity") == "error"],
        "warnings": [x for x in findings if x.get("severity") == "warning"],
        "review_findings": [x for x in findings if x.get("severity") == "review"],
    }


def audit_pattern(code: str, source: Path) -> dict:
    text = source.read_text(encoding="utf-8")
    stages = run_stages(text)
    count_problems, unparsed = audit_lib.audit_tables(
        text, overrides=OVERRIDES.get(code, {})
    )
    axiom_findings = {
        "domain_isolation": domain_isolation(text),
        "edge_lineage": edge_lineage(text),
        "open_boundary": open_boundary(text),
        "gauge_band": gauge_band(text),
    }
    cli = _cli_audit(source)
    dialect_hits = [
        {"line": i, "text": line.strip()}
        for i, line in enumerate(text.splitlines(), 1) if UK_WORD.search(line)
    ]
    latex_hits = [
        {"line": i, "text": line.strip()}
        for i, line in enumerate(text.splitlines(), 1) if LATEX.search(line)
    ]
    bracket_hits = []
    for i, line in enumerate(text.splitlines(), 1):
        if line.startswith("|") and re.search(r"\|\s*(?:R\d+|Row\s+\d+)", line):
            cells = line.strip().strip("|").split("|")
            instruction = cells[1] if len(cells) > 1 else ""
            if instruction.count("[") != instruction.count("]") or instruction.count("(") != instruction.count(")"):
                bracket_hits.append({"line": i, "instruction": instruction.strip()})
    hard = bool(
        stages.errors or count_problems or unparsed or any(axiom_findings.values())
        or dialect_hits or latex_hits or bracket_hits
        or cli.get("errors") or cli.get("parse_error")
    )
    warnings = bool(stages.warnings or cli.get("warnings") or cli.get("review_findings"))
    status = "REVIEW_REQUIRED" if hard or warnings else "STATIC_CHECK_PASS"
    return {
        "code": code,
        "source": source.relative_to(ROOT).as_posix(),
        "status": status,
        "count_audit": {"problems": count_problems, "unparsed_rows": unparsed},
        "five_part_written_audit": {
            "count_problem_count": len(count_problems),
            "unparsed_row_count": len(unparsed),
            "axiom_findings": axiom_findings,
        },
        "crochet_checker_engine": {
            "errors": stages.errors, "warnings": stages.warnings,
            "engines_ran": stages.engines_ran, "engines_skipped": stages.engines_skipped,
        },
        "cli_audit": cli,
        "us_dialect_scan": dialect_hits,
        "latex_scan": latex_hits,
        "table_bracket_scan": bracket_hits,
        "limits": [
            "Written/static checks only; no physical sample was made or assessed.",
            "No sample-measured dimensions, yarn consumption, fit, or care results are established.",
            "No safety certification, legal clearance, or marketplace approval is established.",
        ],
    }


def _pattern_base(source: Path) -> tuple[str, str]:
    code_match = re.match(r"NS(\d{2})_", source.name)
    if not code_match:
        raise ValueError(f"Unexpected source filename: {source.name}")
    n = code_match.group(1)
    code = f"NS-{n}"
    title = next((line[2:].strip() for line in source.read_text(encoding="utf-8").splitlines()
                  if line.startswith("# ")), source.stem)
    return code, title


def _verification(status: str) -> tuple[str, str]:
    if status == "STATIC_CHECK_PASS":
        text = "STATIC WRITTEN CHECKS: PASS · NOT PHYSICALLY TESTED"
    else:
        text = "REVIEW REQUIRED · SEE AUDIT · WRITTEN TEXT ONLY"
    footer = ("STATIC WRITTEN CHECK: PASS · NO PHYSICAL TEST CLAIMED" if status == "STATIC_CHECK_PASS"
              else "REVIEW REQUIRED · SEE STRICT AUDIT · WRITTEN TEXT ONLY")
    return text, footer


def build_all() -> dict:
    metadata = json.loads(COLLECTION.read_text(encoding="utf-8"))
    rows = metadata.get("patterns", [])
    if len(rows) != 17:
        raise ValueError(f"Expected 17 collection entries; found {len(rows)}")
    PDF_COLOR.mkdir(parents=True, exist_ok=True)
    PDF_PRINT.mkdir(parents=True, exist_ok=True)
    results = []
    for item in rows:
        code = item["code"]
        source = OUT / item["source_path"]
        if not source.is_file():
            raise FileNotFoundError(source)
        code, title = _pattern_base(source)
        audit = audit_pattern(code, source)
        badge, footer = _verification(audit["status"])
        header = f"Novality Store | Design Code {code} | US Terms"
        color_path = PDF_COLOR / f"{source.stem}_COLOR.pdf"
        print_path = PDF_PRINT / f"{source.stem}_PRINT_SAVER.pdf"
        cover_candidate = OUT / f"{source.stem}_cover_art.png"
        if code == "NS-01":
            cover_candidate = OUT / "NS01_Hamish_previous_art.png"
        cover_art = cover_candidate if cover_candidate.is_file() else None
        render(source, color_path, header, footer, cover_image=cover_art,
               verification_text=badge, print_saver=False, cover_page=True, design_code=code)
        render(source, print_path, header, footer, cover_image=None,
               verification_text=badge, print_saver=True, cover_page=True, design_code=code)
        audit.update({
            "title": title,
            "color_pdf": color_path.relative_to(ROOT).as_posix(),
            "print_saver_pdf": print_path.relative_to(ROOT).as_posix(),
            "color_pdf_bytes": color_path.stat().st_size,
            "print_saver_pdf_bytes": print_path.stat().st_size,
        })
        results.append(audit)
        print(f"{code}: {audit['status']} | count issues {len(audit['count_audit']['problems'])}"
              f"/{len(audit['count_audit']['unparsed_rows'])} unparsed | "
              f"stage {len(audit['crochet_checker_engine']['errors'])}E/"
              f"{len(audit['crochet_checker_engine']['warnings'])}W | "
              f"CLI {audit['cli_audit'].get('overall_status', 'unavailable')}")
    report = {
        "scope": "17 standalone US-terms pattern manuscripts; one color and one print-saver PDF each",
        "result_summary": {
            "patterns": len(results),
            "color_pdfs": len(results),
            "print_saver_pdfs": len(results),
            "static_check_pass": sum(x["status"] == "STATIC_CHECK_PASS" for x in results),
            "review_required": sum(x["status"] == "REVIEW_REQUIRED" for x in results),
        },
        "patterns": results,
    }
    AUDIT_JSON.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    lines = [
        "# NS-01–NS-17 Strict Release Audit", "",
        "This report accompanies 17 US-terms Markdown masters, 17 color PDFs, and 17 monochrome print-saver PDFs.",
        "A `STATIC_CHECK_PASS` is limited to the written/static checks listed below. `REVIEW_REQUIRED` findings are not suppressed and do not imply the instructions are wrong; they require review before a clean release claim.",
        "", "## Summary", "",
        f"- Patterns: {len(results)}", f"- Color PDFs: {len(results)}", f"- Print-saver PDFs: {len(results)}",
        f"- Static check pass: {report['result_summary']['static_check_pass']}",
        f"- Review required: {report['result_summary']['review_required']}",
        "- Physical sample testing, fit, dimensions, yarn usage, care behavior, safety compliance, licensing, and Etsy approval were not established.",
        "- Cover illustrations are AI-generated visual concepts; they are not verified photographs or exact depictions of finished samples.",
        "", "## Pattern-by-pattern", "",
        "| Code | Result | Count issues / unparsed | Stage errors / warnings | General CLI | PDF pair |",
        "|---|---|---:|---:|---|---|",
    ]
    for x in results:
        cli_status = x["cli_audit"].get("overall_status", "unavailable")
        lines.append(
            f"| {x['code']} | {x['status']} | {len(x['count_audit']['problems'])} / "
            f"{len(x['count_audit']['unparsed_rows'])} | "
            f"{len(x['crochet_checker_engine']['errors'])} / {len(x['crochet_checker_engine']['warnings'])} | "
            f"{cli_status} | [color]({x['color_pdf']}) · [print]({x['print_saver_pdf']}) |"
        )
    lines += ["", "## Unresolved findings", ""]
    for x in results:
        cli = x["cli_audit"]
        findings = (x["crochet_checker_engine"]["errors"] + x["crochet_checker_engine"]["warnings"]
                    + cli.get("errors", []) + cli.get("warnings", []))
        if findings or x["us_dialect_scan"] or x["latex_scan"] or x["table_bracket_scan"]:
            lines.append(f"### {x['code']} — {x['status']}")
            for f in x["crochet_checker_engine"]["errors"]:
                lines.append(f"- Crochet-check error: {f}")
            for f in x["crochet_checker_engine"]["warnings"]:
                lines.append(f"- Crochet-check warning: {f}")
            for f in cli.get("errors", []):
                lines.append(f"- General CLI error finding (preserved): {f.get('message', f)}")
            for f in cli.get("warnings", []):
                lines.append(f"- General CLI warning: {f.get('message', f)}")
            for f in x["us_dialect_scan"]:
                lines.append(f"- UK/British term scan line {f['line']}: `{f['text']}`")
            for f in x["latex_scan"]:
                lines.append(f"- Math/LaTeX scan line {f['line']}: `{f['text']}`")
            for f in x["table_bracket_scan"]:
                lines.append(f"- Bracket scan line {f['line']}: `{f['instruction']}`")
            lines.append("")
    lines += [
        "## Regression and scope limits", "",
        "The paired-PDF regression tests check expected output inventory, per-pattern title text, US-only scan, swatch rendering where applicable, and printer-saver grayscale treatment. Static results do not establish physical construction, sample quality, product safety, dimensions, fit, yarn consumption, care outcome, legal rights, or marketplace acceptance.",
        "",
    ]
    AUDIT_MD.write_text("\n".join(lines), encoding="utf-8")
    return report


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--audit-only", action="store_true", help="audit sources without rendering PDF outputs")
    args = ap.parse_args()
    if args.audit_only:
        # Audit-only mode still writes the full audit report but avoids rebuilding PDFs.
        metadata = json.loads(COLLECTION.read_text(encoding="utf-8"))
        results = []
        for item in metadata["patterns"]:
            source = OUT / item["source_path"]
            code, _title = _pattern_base(source)
            a = audit_pattern(code, source)
            results.append(a)
            print(f"{code}: {a['status']} | count {len(a['count_audit']['problems'])}/"
                  f"{len(a['count_audit']['unparsed_rows'])} | CLI {a['cli_audit'].get('overall_status')}")
        AUDIT_JSON.write_text(json.dumps({"patterns": results}, indent=2, ensure_ascii=False), encoding="utf-8")
        return 0
    report = build_all()
    return 0 if report["result_summary"]["patterns"] == 17 else 1


if __name__ == "__main__":
    raise SystemExit(main())
