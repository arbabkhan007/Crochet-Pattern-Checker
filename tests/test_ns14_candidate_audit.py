from pathlib import Path

from docs.ns14.audit_candidate import audit

ROOT = Path(__file__).resolve().parents[1]
CANDIDATE = ROOT / "NS14_corrected/NS14_Bobble_Snowflake_Tree_Skirt_ETSY_READY.md"


def test_ns14_candidate_passes_four_written_checks_and_flags_geometry_review():
    result = audit(CANDIDATE)
    assert result["machine_arithmetic_pass"]
    assert all(result["axioms"][key] is True for key in (
        "count_closure", "stated_count_parity", "repeat_and_border_divisibility", "us_uk_translation"
    ))
    assert result["axioms"]["geometric_consistency"].startswith("REVIEW_REQUIRED")
    assert result["overall_status"] == "REVIEW_REQUIRED"
    assert result["centre_ring_interface"]["status"] == "REVIEW_REQUIRED"
    assert result["centre_ring_interface"]["difference_cm_not_a_fit_prediction"] == {"4": 2.57, "5": 5.71}
    assert result["rounds"] == 32
    assert result["border_scallops"] == {"14": 28, "23": 46, "32": 64}


def test_ns14_audit_detects_changed_stated_count(tmp_path):
    text = CANDIDATE.read_text(encoding="utf-8")
    changed = text.replace("(144) |", "(145) |", 1)
    source = tmp_path / "changed.md"
    source.write_text(changed, encoding="utf-8")
    result = audit(source)
    assert not result["machine_arithmetic_pass"]
    assert any("R12" in issue for issue in result["issues"])
