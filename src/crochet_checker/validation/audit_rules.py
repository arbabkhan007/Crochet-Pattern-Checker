"""Commercial audit rules that the stitch counter does not cover.

These checks read the pattern text. They do not change stitch math.
A passing circle stays a passing circle. A wrong stated count stays an error.
"""

from __future__ import annotations

import re

_STANDARD = {
    "ch", "sl", "st", "slst", "sc", "hdc", "dc", "tr", "dtr",
    "inc", "dec", "sc2tog", "hdc2tog", "dc2tog", "invdec",
    "mr", "blo", "flo", "fpdc", "bpdc", "fphdc", "bphdc", "fptr", "bptr",
    "fpsc", "bpsc", "yo", "sk", "sp", "sts", "tog", "rep", "cl",
    "picot", "bobble", "popcorn", "shell", "puff", "turn", "beg",
    "bo", "cluster",
}
_STOP = {
    "in", "each", "every", "around", "across", "next", "the", "and", "to", "of",
    "from", "hook", "magic", "ring", "into", "first", "second", "third",
    "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth",
    "eleventh", "twelfth", "last", "previous", "join", "with",
    "make", "row", "round", "rnd", "rows", "rounds", "turn", "then",
    "remaining", "rem", "stitch", "stitches", "space", "skip", "same", "or",
    "all", "end", "ends", "fasten", "off", "stuff", "sew", "attach",
    "chain", "chains", "foundation", "only", "along", "working", "worked",
    "work", "on", "one", "two", "three", "evenly", "spaced",
    "until", "base", "edge", "edges", "heel", "instep", "toe", "leg",
    "four", "five", "six", "seven", "eight", "nine", "ten", "eleven",
    "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen",
    "eighteen", "nineteen", "twenty",
    "made", "using", "change", "changing",
    "do", "not", "times", "turning", "height", "towards",
    "leave", "left", "both", "loop", "loops", "starting", "unworked",
    "after", "repeat",
    # Colour names are instruction vocabulary ("with red", "change to
    # cream"), never stitch abbreviations.
    "red", "blue", "green", "white", "black", "pink", "yellow", "purple",
    "orange", "brown", "gray", "grey", "cream", "beige", "tan", "teal",
    "navy", "maroon", "burgundy", "gold", "silver", "lavender", "mint",
    "peach", "coral", "turquoise", "magenta", "cyan", "olive", "khaki",
    "lilac", "ivory", "charcoal", "rust", "blush", "plum", "violet",
    "indigo", "aqua", "sage", "mustard", "chocolate", "caramel", "rose",
    "sky", "variegated", "multicolor", "multicolour", "solid",
}
_PLACEMENT = (
    "safety eye", "safety eyes", "eye", "eyes", "button", "buttons",
    "snap", "snaps", "bell", "squeaker", "nose", "wire", "pipe cleaner",
    "bead", "beads", "ribbon", "felt", "embroidery",
)
_UNIVERSAL = {"yarn", "hook", "scissors", "needle", "marker", "markers"}
_HEIGHT = {
    "sc": 1.0, "hdc": 1.5, "dc": 2.0, "tr": 3.0, "dtr": 4.0,
    "fpsc": 1.0, "bpsc": 1.0, "fphdc": 1.5, "bphdc": 1.5,
    "fpdc": 2.0, "bpdc": 2.0, "fptr": 3.0, "bptr": 3.0,
}
_POST = re.compile(r"\b((?:fp|bp)(?:sc|hdc|dc|tr|dtr))\b", re.IGNORECASE)
_HEADER = re.compile(
    r"^(Row|Rnd|Round|R)s?\.?\s*(\d+)(?:\s*[-–—]\s*\d+)?(?:\s*\([^)]*\))?\s*[:.]?\s*(.*)$",
    re.IGNORECASE,
)
_PIECE = re.compile(
    r"^(?:#{2,6}\s+.+|[A-Z][A-Za-z /,&-]{0,40}(?:\s*\(make\s+\d+\))?(?:\s*\([^()]*\))?\s*:?)\s*$"
)
_REPEAT = re.compile(
    r"^[\[(](.+)[\])]\s*(?:[x×]\s*(\d+)|(\d+)\s+times)\s*$",
    re.IGNORECASE,
)
_STATED = re.compile(r"\((\d+)\)\s*$")


def _messages(items: list[str]) -> list[str]:
    found: list[str] = []
    for item in items:
        if item not in found:
            found.append(item)
    return found


class GhostMaterialLinter:
    """Flag placement materials that the instructions never mention."""

    def audit_materials(self, materials_list, instruction_text):
        """Direct check: a listed item whose key word never appears in the instructions."""
        text_lower = instruction_text.lower()
        ghosts = []
        for item in materials_list:
            key_term = str(item).lower().split()[-1]
            if key_term and key_term not in text_lower:
                ghosts.append(
                    f"Ghost Material: '{item}' listed in Materials but never placed in instructions."
                )
        return ghosts

    def lint(self, text: str) -> list[str]:
        section, body = _materials_section(text)
        if not section:
            return []
        errors = []
        for item in _material_items(section):
            if _is_universal_tool(item):
                continue
            noun = _placement_noun(item)
            if not noun:
                continue
            if noun.lower() not in body.lower():
                errors.append(
                    f"Ghost material: '{item}' is listed under Materials "
                    f"but never mentioned in the instructions."
                )
        return _messages(errors)


class GlossaryLinter:
    """Flag glossary terms that are unused, and stitch tokens that are undefined."""

    def lint(self, text: str) -> list[str]:
        # Flattened PDF table rows become plain round lines first, so
        # their note columns ("start", "stuff head") cannot leak in as
        # undefined abbreviations. Other lines keep their raw form.
        # Trailing "// comment" text carries no abbreviation use.
        from ..parser.normalizer import _normalize_round_table_lines

        text = _normalize_round_table_lines(text)
        text = re.sub(r"(?<!\S)//.*$", "", text, flags=re.MULTILINE)
        defined = _glossary_terms(text)
        body = _without_glossary(text)
        errors = []
        for term in defined:
            if not re.search(rf"(?<![A-Za-z0-9-]){re.escape(term)}(?![A-Za-z0-9-])", body, re.IGNORECASE):
                errors.append(f"Glossary defines '{term}' but it is never used.")
        defined_keys = {term.lower() for term in defined}
        tokens = _instruction_tokens(body)
        for index, token in enumerate(tokens):
            # "with <colour>" names a yarn colour, not an abbreviation.
            if index and tokens[index - 1].lower() == "with":
                continue
            key = token.lower()
            if key in _STANDARD or key in defined_keys or key in _STOP:
                continue
            if not _looks_like_abbreviation(key):
                continue
            errors.append(
                f"Undefined abbreviation '{token}' is used but not defined in the glossary."
            )
        return _messages(errors)


class ModuloDriftChecker:
    """Warn when a decrease repeat does not tile the previous stitch count."""

    def check(self, text: str) -> list[str]:
        warnings = []
        for label, previous, body in _round_bodies(text):
            if previous is None:
                continue
            match = _REPEAT.match(body.strip())
            if not match:
                continue
            unit = match.group(1)
            if re.search(r"\binc\b", unit, re.IGNORECASE):
                continue
            consumed = _unit_consumption(unit)
            if not consumed:
                continue
            # The repeat multiplier matters: "(2 sc, dec) x 6" on 18 stitches
            # consumes 4 x 6 = 24, so it needs 6 MORE stitches — it does not
            # leave a modulo remainder unworked.
            repeat_count = int(match.group(2) or match.group(3))
            total_consumed = consumed * repeat_count
            if total_consumed > previous:
                excess = total_consumed - previous
                warnings.append(
                    f"Repeat over-consumption: {label} repeats a unit consuming "
                    f"{consumed} stitch{'' if consumed == 1 else 'es'} x {repeat_count} "
                    f"= {total_consumed}, but only {previous} incoming "
                    f"stitch{'' if previous == 1 else 'es'} "
                    f"{'is' if previous == 1 else 'are'} available. "
                    f"It needs {excess} more stitch{'' if excess == 1 else 'es'}."
                )
            elif total_consumed < previous:
                leftover = previous - total_consumed
                warnings.append(
                    f"Non-modulo consumption: {label} has {previous} incoming stitches, "
                    f"but the repeat consumes {total_consumed}. {leftover} stitch"
                    f"{'' if leftover == 1 else 'es'} would be left unworked."
                )
        return _messages(warnings)


class PostStitchFoundationValidator:
    """Post stitches need a previous row at least as tall as hdc."""

    TALL_STITCHES = {"hdc", "dc", "tr", "fpdc", "bpdc"}

    def check_foundation_height(self, current_stitch, target_row_stitch_type):
        """Direct check for one post stitch against the row it enters."""
        current = str(current_stitch).lower()
        target = str(target_row_stitch_type).lower()
        if current in {"fpdc", "bpdc"} and target not in self.TALL_STITCHES:
            return (
                f"Foundation Failure: Working {current} into short '{target}' "
                f"row causes severe fabric puckering."
            )
        return None

    def validate(self, text: str) -> list[str]:
        if not _POST.search(text):
            return []
        errors = []
        previous_height = None
        for line in text.splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            if _PIECE.match(stripped) or re.match(r"^#{2,6}\s+\S", stripped):
                previous_height = None
                continue
            header = _HEADER.match(stripped)
            if not header:
                continue
            body = header.group(3)
            posts = [item.lower() for item in _POST.findall(body)]
            if posts and (previous_height is None or previous_height < 1.5):
                target = "no previous row" if previous_height is None else "a short sc row"
                shown = ", ".join(sorted(set(posts)))
                errors.append(
                    f"Post stitch {shown} is worked into {target}. "
                    f"Post stitches need a foundation of hdc or taller."
                )
            height = _line_height(body)
            if height is not None:
                previous_height = height
        return _messages(errors)


class SpatialFitChecker:
    """A tab must not be wider than the skipped-chain socket it enters."""

    def check(self, text: str) -> list[str]:
        sockets = [int(n) for n in re.findall(
            r"skip(?:ped)?\s+(\d+)\s+ch(?:ains?)?", text, re.IGNORECASE
        )]
        tabs = _tab_widths(text)
        if not sockets or not tabs:
            return []
        errors = []
        if len(sockets) == 1:
            pairs = [(name, width, sockets[0]) for name, width in tabs]
        else:
            pairs = [
                (name, width, socket)
                for (name, width), socket in zip(tabs, sockets, strict=False)
            ]
        for name, width, socket in pairs:
            if width > socket:
                errors.append(
                    f"Spatial fit: {name} insertion is {width} stitches, "
                    f"wider than the {socket}-chain socket."
                )
        return _messages(errors)


class ShortRowPerimeterChecker:
    """Short-row turns create vertical sites the horizontal count does not see."""

    def check(self, text: str) -> list[str]:
        has_short = re.search(
            r"\b(?:row|round|rnd)s?\s+\d+[a-z]\b", text, re.IGNORECASE
        )
        has_turn = re.search(r"\bturn\b", text, re.IGNORECASE)
        has_count = re.search(
            r"row[-\s]?ends?\s*(?:\(|:)?\s*\d+", text, re.IGNORECASE
        )
        if has_short and has_turn and not has_count:
            return [
                "Short-row turns create vertical row-end sites, "
                "but no row-end stitch count is stated."
            ]
        return []




_SEAM_COUNT = re.compile(
    r"(?:sew|cinch|graft|attach)(?:ed|ing)?\s+"
    r"(?:a\s+|the\s+)?"
    r"(\d+)\s+"
    r"(?:[\w-]+\s+){0,6}"
    r"(?:sts?|stitches)\b"
    r".{0,90}?"
    r"\bto\s+(?:an?\s+|the\s+)?"
    r"(\d+)\s+"
    r"(?:[\w-]+\s+){0,6}"
    r"(?:sts?|stitches)\b",
    re.IGNORECASE,
)
_SEAM_HYPHEN = re.compile(
    r"(?:sew|cinch|graft|attach)(?:ed|ing)?\s+"
    r"(?:a\s+|the\s+)?"
    r"(\d+)-stitch\b"
    r".{0,90}?"
    r"\bto\s+(?:an?\s+|the\s+)?"
    r"(\d+)-stitch\b",
    re.IGNORECASE,
)


class SeamCountChecker:
    """Flag a seam that sews one stitch count to a different stitch count."""

    def check(self, text: str) -> list[str]:
        if not re.search(r"\b(?:sew|cinch|graft|attach)", text, re.IGNORECASE):
            return []
        errors = []
        for line in text.splitlines():
            for pattern in (_SEAM_COUNT, _SEAM_HYPHEN):
                match = pattern.search(line)
                if not match:
                    continue
                left = int(match.group(1))
                right = int(match.group(2))
                if left != right:
                    errors.append(
                        f"Seam mismatch: {left} stitches cannot close {right} stitches."
                    )
        return _messages(errors)



_INCH_SPAN = re.compile(
    r"\b(?:sew|attach|graft)(?:n|ed|ing)?\b"
    r".{0,70}?"
    r"(\d+(?:\.\d+)?)\s*-?\s*(?:inch(?:es)?|in)\b"
    r".{0,80}?"
    r"(\d+(?:\.\d+)?)\s*-?\s*(?:inch(?:es)?|in)\b",
    re.IGNORECASE,
)


class InchSpanChecker:
    """Warn when one inch edge is sewn to a much shorter inch edge."""

    def check(self, text: str) -> list[str]:
        warnings = []
        for line in text.splitlines():
            if re.search(r"\bdo not\b|\bdon't\b", line, re.IGNORECASE):
                continue
            match = _INCH_SPAN.search(line)
            if not match:
                continue
            left = float(match.group(1))
            right = float(match.group(2))
            small = min(left, right)
            if small <= 0:
                continue
            ratio = max(left, right) / small
            if ratio > 1.25:
                warnings.append(
                    f"Span mismatch: {left:g} inches sewn to {right:g} inches "
                    f"differ by {ratio:.1f}x."
                )
        return _messages(warnings)


class NeckJumpChecker:
    """Warn on one known large shaping step without prescribing a shape."""

    def check(self, text: str) -> list[str]:
        warnings = []
        for label, previous, produced, source in _round_counts(text):
            if previous != 12 or produced != 24:
                continue
            if not re.search(r"\binc(?:rease)?\b", source, re.IGNORECASE):
                continue
            warnings.append(
                f"{label}: 12 to 24 stitches doubles the count in one round. "
                "Review the intended shaping; this check cannot establish the target shape."
            )
        return _messages(warnings)


def audit_findings(text: str) -> tuple[list[str], list[str]]:
    """Return (errors, warnings) for the commercial audit rules."""
    errors: list[str] = []
    warnings: list[str] = []
    errors.extend(GhostMaterialLinter().lint(text))
    errors.extend(GlossaryLinter().lint(text))
    errors.extend(PostStitchFoundationValidator().validate(text))
    errors.extend(SpatialFitChecker().check(text))
    from .commercial_linters import AssemblyInterfaceValidator, FabricDensityCalculator
    errors.extend(AssemblyInterfaceValidator().lint(text))
    warnings.extend(FabricDensityCalculator.scan(text))
    warnings.extend(ModuloDriftChecker().check(text))
    warnings.extend(ShortRowPerimeterChecker().check(text))
    warnings.extend(NeckJumpChecker().check(text))
    errors.extend(SeamCountChecker().check(text))
    warnings.extend(InchSpanChecker().check(text))
    from ..verification.stages import stage_findings
    stage_errors, stage_warnings = stage_findings(text)
    errors.extend(stage_errors)
    warnings.extend(stage_warnings)
    return _messages(errors), _messages(warnings)


def _materials_section(text: str) -> tuple[str, str]:
    lines = text.splitlines()
    start = None
    for index, line in enumerate(lines):
        if re.match(r"^#{0,3}\s*materials\s*:?\s*$", line.strip(), re.IGNORECASE):
            start = index
            break
    if start is None:
        return "", text
    collected: list[str] = []
    end = start + 1
    for line in lines[start + 1:]:
        if _HEADER.match(line.strip()) or re.match(r"^#{1,6}\s+\S", line.strip()):
            break
        if line.strip() == "" and collected:
            break
        collected.append(line)
        end += 1
    body = "\n".join(lines[:start] + lines[end:])
    return "\n".join(collected), body


def _material_items(section: str) -> list[str]:
    items = []
    for raw in section.splitlines():
        line = raw.strip().lstrip("-*").strip()
        if not line:
            continue
        line = re.sub(r"^\d+\s*(?:x|mm|cm)?\s*", "", line, flags=re.IGNORECASE).strip()
        if line:
            items.append(line)
    return items


def _is_universal_tool(item: str) -> bool:
    words = {word.lower() for word in re.findall(r"[A-Za-z]+", item)}
    return bool(words) and words <= (_UNIVERSAL | {"weight", "mm", "size", "for", "and", "the", "a"})


def _placement_noun(item: str) -> str | None:
    low = item.lower()
    for noun in sorted(_PLACEMENT, key=len, reverse=True):
        if noun in low:
            return noun
    return None


def _glossary_terms(text: str) -> list[str]:
    lines = text.splitlines()
    start = None
    for index, line in enumerate(lines):
        if re.match(r"^#{0,3}\s*glossary\s*:?\s*$", line.strip(), re.IGNORECASE):
            start = index
            break
    if start is None:
        return []
    terms: list[str] = []
    for line in lines[start + 1:]:
        stripped = line.strip()
        if not stripped:
            if terms:
                break
            continue
        if _HEADER.match(stripped) or re.match(r"^#{1,6}\s+\S", stripped):
            break
        match = re.match(r"^([A-Za-z0-9]+(?:-[A-Za-z0-9]+)*)\s*:\s+\S", stripped)
        if match:
            terms.append(match.group(1))
    return terms


def _without_glossary(text: str) -> str:
    lines = text.splitlines()
    start = None
    for index, line in enumerate(lines):
        if re.match(r"^#{0,3}\s*glossary\s*:?\s*$", line.strip(), re.IGNORECASE):
            start = index
            break
    if start is None:
        return text
    end = start + 1
    for line in lines[start + 1:]:
        stripped = line.strip()
        if not stripped and end > start + 1:
            break
        if _HEADER.match(stripped) or re.match(r"^#{1,6}\s+\S", stripped):
            break
        end += 1
    return "\n".join(lines[:start] + lines[end:])


def _instruction_tokens(text: str) -> list[str]:
    tokens = []
    for line in text.splitlines():
        stripped = line.strip()
        header = _HEADER.match(stripped)
        if not stripped or header is None:
            continue
        body = header.group(3)
        # Bracketed notes such as "(both loops)" or "(ribbed cuff)" are
        # prose, not abbreviation use; repeat groups "(sc, inc) x 6" stay.
        body = re.sub(
            r"\([^()]*\)(?!\s*(?:x\s*(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty)|(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty)\s+times)\b)", " ", body)
        for match in re.finditer(r"\d+-[A-Za-z0-9-]+", body):
            tokens.append(match.group(0))
        for match in re.finditer(r"[A-Za-z][A-Za-z0-9]*(?:-[A-Za-z0-9]+)*", body):
            if match.start() > 0 and body[match.start() - 1] in "-0123456789":
                continue
            if match.group(0).lower() in {"nd", "rd", "st", "th", "first",
                                          "second", "third", "fourth", "fifth",
                                          "sixth", "seventh", "eighth", "ninth",
                                          "tenth", "eleventh", "twelfth"}:
                continue
            tokens.append(match.group(0))
    return tokens


def _looks_like_abbreviation(token: str) -> bool:
    if "-" in token:
        return True
    if token in _STOP or token in _STANDARD:
        return False
    return 2 <= len(token) <= 8 and token.isalpha() and token not in _STOP



def _round_counts(text: str):
    """Yield label, previous produced count, and this round's produced count."""
    try:
        from ..parser.parser import parse_pattern
        from .validator import _produced_with_context
        parsed = parse_pattern(text)
    except Exception:
        return
    if parsed.pieces and len(parsed.pieces) > 1:
        groups = [
            piece.rounds or piece.rows
            for piece in parsed.pieces
            if piece.rounds or piece.rows
        ]
    else:
        groups = [parsed.rounds or parsed.rows]
    last_count_key: tuple[str, int | None] | None = None
    last_count_total = 0
    for group in groups:
        previous = None
        last_number = None
        for item in group:
            number = getattr(item, "round_number", getattr(item, "row_number", None))
            if number is not None and last_number is not None and number <= last_number:
                previous = None
            if isinstance(number, int):
                last_number = number
            count_key = (getattr(item, "source_text", "") or "", previous)
            if count_key == last_count_key:
                total = last_count_total
            else:
                total = 0
                available = previous
                for instruction in getattr(item, "instructions", []) or []:
                    total += _produced_with_context(instruction, available)
                    if any(
                        getattr(op, "into_stitch", None)
                        in (
                            "each_stitch_around",
                            "each_stitch_across",
                            "each_chain",
                            "remaining",
                        )
                        for op in getattr(instruction, "operations", []) or []
                    ):
                        available = 0
                    elif available is not None:
                        available -= instruction.total_stitches_consumed
                if previous is None and total == 0:
                    # Standalone foundation chain ("Foundation: ch 36"):
                    # it seeds the count the next round works into.
                    _ops = [
                        op
                        for instruction in getattr(item, "instructions", []) or []
                        for op in (getattr(instruction, "operations", []) or [])
                    ]
                    if _ops and all(
                        getattr(getattr(op, "stitch_type", None), "value", "")
                        == "chain"
                        for op in _ops
                    ):
                        total = sum(
                            int(getattr(op, "count", 0) or 0) for op in _ops
                        )
                last_count_key, last_count_total = count_key, total
            kind = "Round" if hasattr(item, "round_number") else "Row"
            source = getattr(item, "source_text", "") or ""
            yield f"{kind} {number}", previous, total, source
            previous = total


def _round_bodies(text: str):
    """Yield label, previous produced count, and the instruction body."""
    try:
        from ..parser.parser import parse_pattern
        from .validator import _produced_with_context
    except Exception:
        return
    try:
        parsed = parse_pattern(text)
    except Exception:
        return
    if parsed.pieces and len(parsed.pieces) > 1:
        groups = [piece.rounds or piece.rows for piece in parsed.pieces if piece.rounds or piece.rows]
    else:
        groups = [parsed.rounds or parsed.rows]
    last_body_key: tuple[str, int | None] | None = None
    last_body_total = 0
    for group in groups:
        previous = None
        for item in group:
            raw = getattr(item, "source_text", "") or ""
            header = _HEADER.match(raw.strip())
            body = header.group(3) if header else raw.strip()
            body = _STATED.sub("", body).strip()
            number = getattr(item, "round_number", getattr(item, "row_number", "?"))
            kind = "Round" if hasattr(item, "round_number") else "Row"
            yield f"{kind} {number}", previous, body
            body_key = (raw, previous)
            if body_key == last_body_key:
                previous = last_body_total
                continue
            total = 0
            available = previous
            for instruction in item.instructions:
                total += _produced_with_context(instruction, available)
                if any(
                    getattr(op, "into_stitch", None) in ("each_stitch_around", "each_stitch_across", "each_chain", "remaining")
                    for op in instruction.operations
                ):
                    available = 0
                elif available is not None:
                    available -= instruction.total_stitches_consumed
            if previous is None and total == 0:
                # Standalone foundation chain ("Foundation: ch 36"): it
                # seeds the count the next round works into.
                _ops = [
                    op
                    for instruction in item.instructions
                    for op in (instruction.operations or [])
                ]
                if _ops and all(
                    getattr(getattr(op, "stitch_type", None), "value", "")
                    == "chain"
                    for op in _ops
                ):
                    total = sum(int(getattr(op, "count", 0) or 0) for op in _ops)
            last_body_key, last_body_total = body_key, total
            previous = total


def _unit_consumption(unit: str) -> int | None:
    flat = unit
    previous = None
    while previous != flat:
        previous = flat
        flat = re.sub(
            r"[\[(]([^\[\]()]+)[\])]\s*[x×]\s*(\d+)",
            lambda match: ", ".join([match.group(1)] * int(match.group(2))),
            flat,
            flags=re.IGNORECASE,
        )
    stitch = (
        r"sc2tog|hdc2tog|dc2tog|invdec|fpdc|bpdc|fphdc|bphdc|fptr|bptr|fpsc|bpsc|"
        r"hdc|dtr|inc|dec|sc|dc|tr|ch|sl\s*st"
    )
    total = 0
    found = False
    for part in flat.split(","):
        part = part.strip()
        if not part:
            continue
        count = 1
        name = None
        counted = re.search(rf"(\d+)\s+({stitch})\b", part, re.IGNORECASE)
        named = re.search(rf"\b({stitch})\s+(\d+)", part, re.IGNORECASE)
        bare = re.search(rf"\b({stitch})\b", part, re.IGNORECASE)
        if counted:
            count = int(counted.group(1))
            name = counted.group(2)
        elif named:
            name = named.group(1)
            count = int(named.group(2))
        elif bare:
            name = bare.group(1)
        if not name:
            continue
        found = True
        key = re.sub(r"\s+", "", name.lower())
        if key in {"dec", "invdec", "sc2tog", "hdc2tog", "dc2tog"}:
            total += 2 * count
        elif key == "ch":
            total += 0
        else:
            total += count
    if not found or total <= 0:
        return None
    return total


def _line_height(body: str) -> float | None:
    found = []
    for match in re.finditer(
        r"\b(fpdc|bpdc|fphdc|bphdc|fptr|bptr|fpsc|bpsc|hdc|dtr|sc|dc|tr)\b",
        body,
        re.IGNORECASE,
    ):
        found.append(_HEIGHT[match.group(1).lower()])
    if not found:
        return None
    return max(found)


def _tab_widths(text: str) -> list[tuple[str, int]]:
    lines = text.splitlines()
    tabs = []
    for index, line in enumerate(lines):
        lowered = line.lower()
        if "tab" not in lowered and "insertion" not in lowered:
            continue
        if not re.search(r"\b(tab|insertion)\b", line, re.IGNORECASE):
            continue
        if _HEADER.match(line.strip()):
            continue
        for nxt in lines[index + 1:index + 8]:
            if not nxt.strip():
                continue
            stated = _STATED.search(nxt.strip())
            counted = re.search(r"\b(\d+)\s+(?:sc|hdc|dc|tr)\b", nxt, re.IGNORECASE)
            if stated:
                tabs.append((_piece_name(line), int(stated.group(1))))
                break
            if counted:
                tabs.append((_piece_name(line), int(counted.group(1))))
                break
    return tabs


def _piece_name(line: str) -> str:
    name = re.sub(r"^#+\s*", "", line.strip())
    name = re.sub(r"(?<!\s)\s*\(make\s+\d+\)\s*:?\s*$", "", name, flags=re.IGNORECASE)
    return name.strip() or "Tab"
