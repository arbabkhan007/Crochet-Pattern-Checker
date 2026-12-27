"""Deterministic ambiguity / underspecification classification (spec §9, §18).

This is genuinely new logic (not a re-export). It classifies pattern text into
the spec's semantic categories so that:

- an ambiguous instruction is NOT automatically an error,
- an unsupported technique is NOT automatically a confirmed error (and is
  NOT the same thing as an underspecified detail),
- an omitted construction detail is UNDERSPECIFIED — never impossible,
- a contradiction is only reported when the two statements describe the
  **same quantity identity** (same unit, same component scope).

The classifier is conservative and deterministic: it only fires on explicit
textual evidence. When evidence is absent it returns NOT_ASSESSED rather
than guessing. Every issue keeps its source evidence and line number.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum
from typing import List, Optional, Set


class Classification(str, Enum):
    """Spec §9 / §18 semantic classifications."""

    CONFIRMED_ERROR = "CONFIRMED_ERROR"
    CONTRADICTION = "CONTRADICTION"
    UNSUPPORTED = "UNSUPPORTED"
    UNDERSPECIFIED = "UNDERSPECIFIED"
    AMBIGUOUS = "AMBIGUOUS"
    NOT_ASSESSED = "NOT_ASSESSED"
    SUPPORTED = "SUPPORTED"


@dataclass
class ClassifiedIssue:
    """One classified semantic issue with its evidence."""

    classification: Classification
    code: str
    message: str
    line_number: int = 0
    evidence: str = ""

    def to_dict(self) -> dict:
        return {
            "classification": self.classification.value,
            "code": self.code,
            "message": self.message,
            "line_number": self.line_number,
            "evidence": self.evidence,
        }


# Explicit markers of uncertainty in the source text. These indicate the
# pattern author themselves flagged ambiguity — we must not promote them to
# confirmed errors. NOTE: bare "around" is spatial crochet wording ("sc in
# each st around") far more often than an approximation, so it only counts
# as an ambiguity marker when it approximates a quantity ("around 10 rounds").
_AMBIGUITY_MARKERS = re.compile(
    r"\b(or|either|alternatively|depending|as (?:desired|preferred|you (?:like|wish))|"
    r"approximately|about|approx\.?|roughly|around\s+\d+)\b",
    re.IGNORECASE,
)

# Markers of omitted construction detail. Per spec §9, omitted mechanical
# routing is UNDERSPECIFIED, not mathematically impossible.
_OMISSION_MARKERS = re.compile(
    r"\b(attach|join|sew|fasten|position|place|secure)\b[^.\n]{0,60}"
    r"\b(as (?:desired|preferred)|where (?:desired|appropriate)|to (?:suit|fit)|"
    r"symmetrically|evenly)\b",
    re.IGNORECASE,
)

# Markers of an unsupported / out-of-scope technique. Spec §18 distinguishes
# UNSUPPORTED (technique not modeled) from UNDERSPECIFIED (detail omitted)
# and from CONFIRMED_ERROR (mathematically proven defect).
_UNSUPPORTED_MARKERS = re.compile(
    r"\b(tunisian|bruges|hairpin|broomstick|mosaic|intarsia|fair isle|"
    r"crochet (?:lace|thread)|filet)\b",
    re.IGNORECASE,
)

# A stated total: "total of 24 stitches", "altogether 20", "in total 30".
# The trailing capture is the unit/quantity word(s) immediately after number.
_TOTAL_RE = re.compile(
    r"\b(?:total of|altogether|in total)\s+(\d+)\s*([a-zA-Z]{0,12})",
    re.IGNORECASE,
)

# Component scope words: when two totals describe DIFFERENT components they
# are NOT a contradiction (spec §13: compare the identity of the quantity).
_COMPONENT_RE = re.compile(
    r"\b(head|body|arms?|legs?|wings?|ears?|tails?|yoke|sleeves?|hood|snout|"
    r"paws?|feet|foot|muzzle|cheek|neck|torso|backs?|bellies|belly|fins?|"
    r"masks?|crowns?|bases|borders?|brims?|eyes?|gusset|thumb|fingers?)\b",
    re.IGNORECASE,
)

# Approximation markers near a stated total: approximate claims must stay
# AMBIGUOUS and never be promoted to a mathematical contradiction.
_APPROX_RE = re.compile(
    r"\b(?:approximately|about|roughly|approx\.?|~|around\s+\d+)\b",
    re.IGNORECASE,
)


_CLAUSE_RE = re.compile(r"[.!?\n;]+")


def _line_of(text: str, pos: int) -> int:
    return text.count("\n", 0, pos) + 1


def _clause_spans(text: str) -> List[tuple]:
    spans = []
    start = 0
    for m in _CLAUSE_RE.finditer(text):
        spans.append((start, m.end()))
        start = m.end()
    if start < len(text):
        spans.append((start, len(text)))
    return spans


def _clause_for(text: str, spans: List[tuple], pos: int) -> str:
    for a, b in spans:
        if a <= pos < b:
            return text[a:b]
    return ""


def _normalize_unit(raw: str) -> str:
    w = raw.strip().lower()
    if not w:
        return ""
    if w.endswith("s") and len(w) > 2:
        w = w[:-1]
    return w


def _components_in(window: str) -> Set[str]:
    return {m.group(1).lower() for m in _COMPONENT_RE.finditer(window)}


def _check_contradictions(text: str, issues: List[ClassifiedIssue]) -> None:
    """Flag conflicting totals ONLY when both statements share identity.

    Identity requires: same unit (or both unitless) AND not scoped to
    different components. Each total is attributed to the components named
    in ITS OWN clause (sentence), so "body total 24 ... head total 12" is
    never a contradiction. Approximate statements stay AMBIGUOUS.
    """
    spans = _clause_spans(text)
    matches = list(_TOTAL_RE.finditer(text))
    for i, m1 in enumerate(matches):
        for m2 in matches[i + 1:]:
            if m2.start() - m1.end() > 120:
                break  # keep the window tight
            if m1.group(1) == m2.group(1):
                continue  # identical numbers: no conflict
            unit1 = _normalize_unit(m1.group(2))
            unit2 = _normalize_unit(m2.group(2))
            # Different units => different quantities => NOT a contradiction.
            if unit1 and unit2 and unit1 != unit2:
                continue
            # Component scope from each total's own clause.
            clause1 = _clause_for(text, spans, m1.start())
            clause2 = _clause_for(text, spans, m2.start())
            comp1 = _components_in(clause1)
            comp2 = _components_in(clause2)
            if comp1 and comp2 and not (comp1 & comp2):
                continue  # different components: not the same quantity
            evidence = text[m1.start(): m2.end()].strip()
            line = _line_of(text, m1.start())
            # Approximate statements remain AMBIGUOUS (never errors).
            if _APPROX_RE.search(clause1) or _APPROX_RE.search(clause2):
                issues.append(ClassifiedIssue(
                    classification=Classification.AMBIGUOUS,
                    code="SEM-APPROX-TOTALS",
                    message=(
                        f"Approximate totals '{m1.group(1)}' vs "
                        f"'{m2.group(1)}' cannot be treated as a "
                        "mathematical contradiction; recorded ambiguous."
                    ),
                    line_number=line,
                    evidence=evidence,
                ))
                continue
            issues.append(ClassifiedIssue(
                classification=Classification.CONTRADICTION,
                code="SEM-CONTRADICTION",
                message=(
                    f"Conflicting totals stated for the same quantity: "
                    f"{m1.group(1)} vs {m2.group(1)}"
                    f"{(' ' + unit1) if unit1 else ''}."
                ),
                line_number=line,
                evidence=evidence,
            ))


def classify_text(text: str) -> List[ClassifiedIssue]:
    """Classify semantic issues in ``text`` deterministically.

    Returns a list of :class:`ClassifiedIssue`. An empty list means no
    classifiable issue was found — which is NOT a claim of correctness; the
    caller should treat "no issues" as NOT_ASSESSED for unexamined areas.
    """
    issues: List[ClassifiedIssue] = []

    _check_contradictions(text, issues)

    for m in _UNSUPPORTED_MARKERS.finditer(text):
        issues.append(
            ClassifiedIssue(
                classification=Classification.UNSUPPORTED,
                code="SEM-UNSUPPORTED",
                message=(
                    f"Technique '{m.group(0).strip()}' is not modeled by the "
                    "deterministic engine; classified UNSUPPORTED — never "
                    "passed as verified and never a confirmed error."
                ),
                line_number=_line_of(text, m.start()),
                evidence=m.group(0).strip(),
            )
        )

    for m in _OMISSION_MARKERS.finditer(text):
        issues.append(
            ClassifiedIssue(
                classification=Classification.UNDERSPECIFIED,
                code="SEM-OMITTED-DETAIL",
                message=(
                    "Construction detail is described qualitatively without "
                    "exact placement; underspecified, not impossible."
                ),
                line_number=_line_of(text, m.start()),
                evidence=m.group(0).strip(),
            )
        )

    for m in _AMBIGUITY_MARKERS.finditer(text):
        issues.append(
            ClassifiedIssue(
                classification=Classification.AMBIGUOUS,
                code="SEM-AMBIGUOUS",
                message=(
                    f"Ambiguous wording '{m.group(0).strip()}' — recorded as "
                    "ambiguous, not converted into an error."
                ),
                line_number=_line_of(text, m.start()),
                evidence=m.group(0).strip(),
            )
        )

    return issues


def classify_or_not_assessed(text: str) -> Classification:
    """Return the strongest classification present, or NOT_ASSESSED.

    Precedence: CONFIRMED_ERROR > CONTRADICTION > UNSUPPORTED >
    UNDERSPECIFIED > AMBIGUOUS > NOT_ASSESSED. SUPPORTED is never returned
    here because absence of evidence is not evidence of support.
    """
    issues = classify_text(text)
    if not issues:
        return Classification.NOT_ASSESSED
    order = [
        Classification.CONFIRMED_ERROR,
        Classification.CONTRADICTION,
        Classification.UNSUPPORTED,
        Classification.UNDERSPECIFIED,
        Classification.AMBIGUOUS,
    ]
    present = {i.classification for i in issues}
    for cls in order:
        if cls in present:
            return cls
    return Classification.NOT_ASSESSED


__all__ = [
    "Classification",
    "ClassifiedIssue",
    "classify_text",
    "classify_or_not_assessed",
]
