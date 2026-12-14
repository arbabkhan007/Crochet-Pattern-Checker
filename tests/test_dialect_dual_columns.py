from crochet_checker.verification.stages import dialect_scope


def test_separately_labeled_dual_dialect_table_is_not_a_mixed_piece():
    text = """\
Design description
This pattern gives two separate term versions.
| Rnd | US terms | UK terms | Sts |
|---|---|---|---|
| R1 | 6 sc into ring | 6 dc into ring | (6) |
| R2 | 2 dc in each st | 2 tr in each st | (12) |
"""
    assert dialect_scope(text) == []


def test_dual_table_does_not_hide_mixed_dialect_prose():
    text = """\
Terms: US
| Rnd | US terms | UK terms | Sts |
|---|---|---|---|
| R1 | 6 sc into ring | 6 dc into ring | (6) |

Use htr in the finishing prose.
"""
    assert any("marked US" in item for item in dialect_scope(text))
