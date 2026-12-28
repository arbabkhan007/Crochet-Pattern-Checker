"""Round-16: the dependency audit tolerates CVE-2026-137940 only while
upstream has published no fix for it."""

from scripts.audit_dependencies import evaluate, tolerated_notes


def _report(*vulns):
    return {"dependencies": [{"name": "pillow", "version": "13.0.0",
                               "vulns": list(vulns)}]}


def test_tolerated_cve_without_fix_passes():
    report = _report({"id": "CVE-2026-137940", "fix_versions": []})
    ok, problems = evaluate(report)
    assert ok, problems
    assert tolerated_notes(report)


def test_tolerated_cve_with_fix_fails_loudly():
    report = _report({"id": "CVE-2026-137940", "fix_versions": ["13.1.0"]})
    ok, problems = evaluate(report)
    assert not ok
    assert any("remove the tolerance" in p for p in problems)


def test_other_cve_fails():
    report = _report({"id": "CVE-2099-0001", "fix_versions": ["2.0"]})
    ok, problems = evaluate(report)
    assert not ok
    assert any("CVE-2099-0001" in p for p in problems)


def test_clean_report_passes():
    ok, problems = evaluate({"dependencies": []})
    assert ok and problems == []
