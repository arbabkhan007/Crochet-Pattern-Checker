"""Conservative text adapter for the deterministic stitch execution engine.

Only numbered rows/rounds and explicit bullet/line continuations are opened;
freeform prose is not guessed into stitch operations.
"""

from __future__ import annotations

import re
from collections import OrderedDict
from functools import lru_cache

from ..model.pattern import Pattern, PatternMetadata, PatternPiece
from ..model.row import Round, Row
from ..parser.normalizer import sanitize_pattern_text, split_inline_header_lines
from ..parser.parser import MAX_RANGE_ROUNDS, CrochetParser, _repeat_limit_error
from .stitch_counts import StitchCountReport, StitchCountValidator


_HEADER = re.compile(
    r"^\s*(?:\d{1,3}[.)]\s*)?(?:[-*+•]\s*)?(?:#{1,6}\s*)?"
    r"(?P<label>rounds?|rnds?|rows?|r)\.?\s*"
    r"(?P<start>\d+)(?:\s*[a-z])?"
    r"(?:\s*[-–—]\s*(?:r)?(?P<end>\d+)(?:\s*[a-z])?)?"
    r"(?P<rest>.*)$",
    re.IGNORECASE,
)
_STATED = re.compile(
    r"(?:\(\s*(\d+)\s*(?:sts?|stitches?)?\s*\)|"
    r"\[\s*(\d+)\s*(?:sts?|stitches?)?\s*\]|"
    r"=\s*(\d+)(?:\s*(?:sts?|stitches?))?|"
    r"--\s*(\d+)(?:\s*(?:sts?|stitches?))?)",
    re.IGNORECASE,
)


def _heading_name(line: str) -> tuple[int, str] | None:
    match = re.match(r"^\s*(#{1,6})\s+(.+?)\s*#*\s*$", line)
    if not match:
        return None
    title = re.sub(r"(?<!\s)\s*\(.*?\)\s*$", "", match.group(2)).strip(" :#\t")
    title = re.sub(r"^\d+[.)]?\s*", "", title).strip()
    return len(match.group(1)), title


def _stated_count(body: str) -> tuple[str, int | None]:
    """Remove a parenthesized or bracketed total, even before trailing prose."""
    matches = list(_STATED.finditer(body))
    if not matches:
        return body.strip(), None
    match = matches[-1]
    count = int(next(group for group in match.groups() if group is not None))
    parse_body = (body[: match.start()] + " " + body[match.end() :]).strip()
    return parse_body.rstrip(" ,."), count


_COUNT_CACHE: dict[str, tuple[str, int | None]] = {}
_FLUSH_PREP_CACHE: dict[str, str] = {}


def _stated_count_memoized(body: str) -> tuple[str, int | None]:
    """_stated_count with a bounded per-process memo (pure function)."""
    hit = _COUNT_CACHE.get(body)
    if hit is None:
        hit = _stated_count(body)
        if len(_COUNT_CACHE) < 8192:
            _COUNT_CACHE[body] = hit
    return hit


def _has_open_group(text: str) -> bool:
    return text.count("[") > text.count("]") or text.count("(") > text.count(")")


@lru_cache(maxsize=4096)
def _instruction_text(body: str) -> str:
    value = body.strip()
    value = re.sub(r"^\([^)]*\)\s*:\s*", "", value)
    value = re.sub(r"^[-*+]\s+", "", value)
    return value.strip()


def _parse_numbered_text(text: str) -> tuple[Pattern, list[tuple[str, list[Round | Row]]]]:
    """Build a small Pattern model while preserving written mixed chronology."""
    parser = CrochetParser()
    line_parse_cache: dict[tuple[str, str], list] = {}
    groups: OrderedDict[str, dict[str, list]] = OrderedDict()
    current_component = "Pattern"
    current_level = 0
    pending: dict | None = None

    def flush_pending() -> None:
        nonlocal pending
        if pending is None:
            return
        body = _instruction_text("\n".join(pending["body_lines"]))
        parse_body, stated = _stated_count_memoized(body)
        prep_hit = _FLUSH_PREP_CACHE.get(parse_body)
        if prep_hit is None:
            cleaned = re.sub(
                r"\((?:working|leaving|held|remaining|outer|inner|partial|fork|rejoining)\b[^)]*\)",
                " ",
                parse_body,
                flags=re.IGNORECASE,
            )
            cleaned = re.sub(
                r"^\s*(?:switch|change)\s+(?:to\s+)?(?:color|colour)\b[^,.;:]*[,.;:]\s*",
                "",
                cleaned,
                flags=re.IGNORECASE,
            )
            # A first color/setup sentence is discarded above. This trims only
            # trailing narrative after the first complete stitch-work sentence.
            cleaned = re.split(r"\.\s+(?=[A-Z])", cleaned, maxsplit=1)[0]
            if len(_FLUSH_PREP_CACHE) < 8192:
                _FLUSH_PREP_CACHE[parse_body] = cleaned
            prep_hit = cleaned
        parse_body = prep_hit
        logical_lines: list[str] = []
        for physical_line in parse_body.splitlines():
            if logical_lines and _has_open_group(logical_lines[-1]):
                logical_lines[-1] += " " + physical_line.strip()
            else:
                logical_lines.append(physical_line)
        instructions = []
        for instruction_line in logical_lines:
            cleaned_line = _instruction_text(instruction_line)
            if cleaned_line:
                cache_key = (cleaned_line, pending["source"])
                cached = line_parse_cache.get(cache_key)
                if cached is None:
                    parsed_line = parser._parse_instruction_text(
                        cleaned_line, pending["source"]
                    )
                    if len(line_parse_cache) < 8192:
                        line_parse_cache[cache_key] = parsed_line
                    instructions.extend(parsed_line)
                else:
                    instructions.extend(inst.model_copy() for inst in cached)
        if stated is not None and instructions:
            instructions[-1] = instructions[-1].model_copy(update={"stated_stitch_count": stated})

        source_text = pending["source"]
        if pending["body_lines"]:
            source_text += "\n" + "\n".join(pending["body_lines"])
        if pending.get("count_context"):
            source_text += "\n" + "\n".join(pending["count_context"])
        common = {
            "instructions": instructions,
            "source_text": source_text,
            "expected_ending_stitch_count": stated,
        }
        target = groups.setdefault(
            current_component, {"rounds": [], "rows": [], "ordered": []}
        )
        end = pending["end"] if pending["end"] is not None else pending["start"]
        if end - pending["start"] + 1 > MAX_RANGE_ROUNDS:
            raise _repeat_limit_error(
                f"{pending['kind']} range {pending['start']}-{end} exceeds maximum "
                f"{MAX_RANGE_ROUNDS} rounds",
                source_text=pending["source"],
            )
        numbers = range(pending["start"], end + 1)
        if pending["kind"] == "round":
            for number in numbers:
                item = Round(round_number=number, **common)
                target["rounds"].append(item)
                target["ordered"].append(item)
        else:
            for number in numbers:
                item = Row(row_number=number, **common)
                target["rows"].append(item)
                target["ordered"].append(item)
        pending = None

    for raw in split_inline_header_lines(text.splitlines()):
        if raw.strip().startswith(("```", "~~~")):
            continue
        if raw.strip().startswith(">"):
            note = raw.strip().lstrip("> ").strip()
            if pending is not None:
                quote_lines = pending.setdefault("quote_buffer", [])
                quote_lines.append(note)
                combined_note = " ".join(quote_lines)
                bridge_note = bool(
                    re.search(r"\bbridge\b", combined_note, re.IGNORECASE)
                    and re.search(r"\bshared\b", combined_note, re.IGNORECASE)
                    and re.search(r"\btop\b", combined_note, re.IGNORECASE)
                    and re.search(r"\bunderside\b", combined_note, re.IGNORECASE)
                )
                if bridge_note:
                    pending.setdefault("count_context", []).extend(quote_lines)
                    pending["quote_buffer"] = []
            else:
                bridge_note = bool(
                    re.search(r"\bbridge\b", note, re.IGNORECASE)
                    and re.search(r"\bshared\b", note, re.IGNORECASE)
                    and re.search(r"\btop\b", note, re.IGNORECASE)
                    and re.search(r"\bunderside\b", note, re.IGNORECASE)
                )
                if bridge_note:
                    completed = groups.get(current_component, {}).get("ordered", [])
                    if completed:
                        completed[-1].source_text += "\n" + note
            continue
        heading = _heading_name(raw)
        if heading:
            flush_pending()
            level, name = heading
            if level == 2:
                current_component = name or "Pattern"
                current_level = level
            elif level < current_level:
                current_component = "Pattern"
                current_level = level
            continue

        clean = sanitize_pattern_text(raw).strip()
        if not clean:
            continue
        header = _HEADER.match(clean)
        if header:
            flush_pending()
            rest = header.group("rest").strip()
            if rest.startswith("("):
                annotation = re.match(r"^\([^)]*\)\s*:?\s*(.*)$", rest)
                if annotation:
                    rest = annotation.group(1)
            rest = re.sub(r"^:\s*", "", rest).strip()
            label = header.group("label").lower()
            pending = {
                "kind": "row" if label.startswith("row") else "round",
                "start": int(header.group("start")),
                "end": int(header.group("end")) if header.group("end") else None,
                "source": raw.strip(),
                "body_lines": [rest] if rest else [],
                "collect_bullets": not rest or rest.endswith((":", "—", ",")),
                "continuation_required": bool(
                    re.search(r"\b(?:and|to|of|into|across|form|with|the|a|an|in)\s*$", rest, re.IGNORECASE)
                ),
                "count_context": [],
            }
            continue

        if pending is None:
            continue
        bullet = re.match(r"^\s*[-*+]\s+(.+)$", clean)
        if bullet and (pending["collect_bullets"] or pending["body_lines"]):
            pending["body_lines"].append(bullet.group(1).strip())
            pending["collect_bullets"] = True
            pending["continuation_required"] = False
            continue
        if pending.get("continuation_required"):
            pending["body_lines"].append(clean)
            pending["continuation_required"] = False
            continue
        if pending["body_lines"] and _has_open_group("\n".join(pending["body_lines"])):
            pending["body_lines"].append(clean)
            continue
        if pending["collect_bullets"] and re.search(
            r"\b(?:sc|hdc|dc|tr|ch|inc|dec|skip|sl\s*st|fpdc|bpdc)\b",
            clean,
            re.IGNORECASE,
        ):
            pending["body_lines"].append(clean)
            continue
        flush_pending()

    flush_pending()
    pieces: list[PatternPiece] = []
    sequences: list[tuple[str, list[Round | Row]]] = []
    for name, items in groups.items():
        if items["rounds"] or items["rows"]:
            pieces.append(PatternPiece(name=name, rounds=items["rounds"], rows=items["rows"]))
            sequences.append((name, items["ordered"]))
    pattern = Pattern(
        metadata=PatternMetadata(title="Parsed pattern text"),
        source_text=text,
        pieces=pieces,
    )
    return pattern, sequences


def parse_numbered_text(text: str) -> Pattern:
    """Build a Pattern from explicit numbered row/round text."""
    return _parse_numbered_text(text)[0]


def validate_stitch_counts_text(text: str) -> StitchCountReport:
    """Validate stitch counts directly from written pattern text."""
    pattern, sequences = _parse_numbered_text(text)
    report = StitchCountValidator().validate_sequences(
        sequences,
        pattern_title=pattern.metadata.title or "Parsed pattern text",
    )
    try:
        from ..verification.limits import parser_coverage_notes

        report.parser_coverage_caveats = parser_coverage_notes(text)
    except Exception:
        report.parser_coverage_caveats = [
            "Parser-coverage audit could not complete; manually review every row/round body."
        ]
    return report
