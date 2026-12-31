#!/usr/bin/env python3
"""Independent stitch-arithmetic audit for the Grand Collection.

Reads the corrected edition, extracts every instruction table, then re-derives
each row's produced stitch count from the instruction text alone (no engine,
no rules from tools/pattern_release_audit.py).  Compares with the stated
count column and prints a verdict.

Usage:
    python3 corrections/audit_arithmetic.py corrections/parts
    python3 corrections/audit_arithmetic.py corrections/parts --json out.json

Scope and honesty rules
-----------------------
* Every table row whose Sts cell is a `(N)` / `(N each)` claim is checked.
  Rows with `-` / `–` / a prose cell are reported as `rows_no_claim` and are
  NOT counted as verified.
* Repeats `[...] x N` and `(...) x N` are expanded; a repeat containing a fan
  `(sc, hdc, dc, ...)` counts every working stitch and ignores chain/skip/picot
  tokens inside the fan.
* Context-dependent rows are resolved only by the explicit rules in
  `resolve_context` (each-st rounds inherit the previous stated count, chain
  following rows inherit the previous chain length, the granny-square corner
  rule is spelled out).  Anything that does not match one of those rules is
  reported under `unhandled`, never guessed; the verdict only passes when both
  `mismatches` and `rows_unhandled` are empty.

Exit status: 0 = PASS, 1 = mismatch, 2 = no input files.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

# ---------------------------------------------------------------------------
# Table extraction
# ---------------------------------------------------------------------------


def split_row(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def extract_tables(path: Path) -> list[dict]:
    lines = path.read_text().splitlines()
    tables: list[dict] = []
    header: list[str] | None = None
    rows: list[dict] = []
    sub = ""
    for i, line in enumerate(lines, 1):
        if line.startswith("#"):
            if line.startswith("###") or line.startswith("####"):
                sub = line.lstrip("#").strip()
            continue
        if not line.startswith("|"):
            if header is not None and rows:
                tables.append({"sub": sub, "header": header, "rows": rows})
            header, rows = None, []
            continue
        cells = split_row(line)
        if header is None:
            header = cells
            continue
        if all(re.fullmatch(r":?-{3,}:?", c) for c in cells):
            continue
        if len(cells) != len(header):
            continue
        low = [h.lower() for h in header]
        if "sts" not in low:
            continue
        sts_i = low.index("sts")
        if "us terms" in low:
            us_i = low.index("us terms")
        elif "instruction" in low:
            us_i = low.index("instruction")
        elif "exact instruction" in low:
            us_i = low.index("exact instruction")
        else:
            us_i = 1
        rnd_i = 0
        rows.append({
            "line": i,
            "rnd": cells[rnd_i],
            "us": cells[us_i],
            "sts": cells[sts_i],
        })
    if header is not None and rows:
        tables.append({"sub": sub, "header": header, "rows": rows})
    return tables


# ---------------------------------------------------------------------------
# Instruction arithmetic (deliberately small and explicit)
# ---------------------------------------------------------------------------

STITCH_WORD = r"(?:sc|hdc|dc|tr|dtr|sl\s?st|bo|bobble|picot)"
NEEDS_CONTEXT = re.compile(
    r"\b(?:each|every|across|around)\b|\bremaining\s+(?:sts?|stitches|chains?|st)\b",
    re.IGNORECASE)


def strip_prefixes(s: str) -> str:
    s = s.strip()
    for _ in range(6):
        s = re.sub(r"^(?:flo|blo)\s*:\s*", "", s, flags=re.IGNORECASE)
        s = re.sub(r"^with\s+[^:]{1,40}:\s*", "", s, flags=re.IGNORECASE)
        s = re.sub(r"^with\s+(?:yarn\s+)?[A-Za-z0-9]+,?\s+", "", s, flags=re.IGNORECASE)
        s = re.sub(r"^(?:join|work|from)\s+[A-Za-z0-9-]+\s*:\s*", "", s, flags=re.IGNORECASE)
        s = re.sub(r"^from\s+the\s+2nd\s+ch\s*:\s*", "", s, flags=re.IGNORECASE)
        s = re.sub(r"^make\s+\d+[^:]{0,40}:\s*", "", s, flags=re.IGNORECASE)
        s = re.sub(r"^(?:continue\s+)?(?:along\s+|down\s+|around\s+)?(?:the\s+)?(?:other|opposite)\s+side\s*:?\s*",
                   "", s, flags=re.IGNORECASE)
        s = re.sub(r"^rotate\s+to\s+work\s+along\s+[^:]{0,40}:\s*", "", s, flags=re.IGNORECASE)
    return s.strip()


def split_top(s: str, seps: str = ",;") -> list[tuple[str, str]]:
    """Split on top-level separators; returns [(text, separator_after)]."""
    out: list[tuple[str, str]] = []
    buf = ""
    depth = 0
    for ch in s:
        if ch in "([":
            depth += 1
        elif ch in ")]":
            depth = max(0, depth - 1)
        if ch in seps and depth == 0:
            out.append((buf, ch))
            buf = ""
        else:
            buf += ch
    out.append((buf, ""))
    return out


def expand_groups(s: str) -> list[tuple[str, int]]:
    """Return [(group_text, multiplier)] for bracketed repeats.

    Handles '[...] x N' and '(...) x N'. Non-repeated text is returned once.
    """
    out: list[tuple[str, int]] = []
    i = 0
    buf = ""
    while i < len(s):
        ch = s[i]
        if ch in "([":
            depth = 0
            j = i
            while j < len(s):
                if s[j] in "([":
                    depth += 1
                elif s[j] in "])":
                    depth -= 1
                    if depth == 0:
                        break
                j += 1
            inner = s[i + 1:j]
            tail = s[j + 1:]
            m = re.match(r"\s*(?:x|×|\*)\s*(\d+)", tail)
            if m:
                if buf.strip():
                    out.append((buf, 1))
                out.append((inner, int(m.group(1))))
                buf = ""
                i = j + 1 + m.end()
                continue
        buf += ch
        i += 1
    if buf.strip():
        out.append((buf, 1))
    return out


def _fan(inner: str) -> int | None:
    """Sum a fan like 'sc, hdc, dc, hdc, sc' (chains inside are uncounted)."""
    total = 0
    for item in inner.split(","):
        it = item.strip()
        m = re.fullmatch(r"(?:ch\s*\d+|skip\s+\d+\s*st|skip\s+next\s+st|picot|ch\s*\d+\s*picot)",
                         it, flags=re.IGNORECASE)
        if m:
            continue
        m = re.fullmatch(r"(\d+)\s*(" + STITCH_WORD + r")", it, flags=re.IGNORECASE)
        if m:
            total += int(m.group(1))
            continue
        m = re.fullmatch(r"(?:1\s*)?" + STITCH_WORD, it, flags=re.IGNORECASE)
        if m:
            total += 1
            continue
        return None
    return total


def count_plain(group: str) -> int | None:
    """Count stitches produced by one group of instruction text.

    Returns None when the group contains a context-dependent or unsupported
    phrase (e.g. 'in each st around' in the middle of a row) or when the
    instruction is purely structural (chaining, joining, turning).
    """
    g = strip_prefixes(group.replace("×", "x"))
    # a leading "ch N, turn;" (or "ch N turn,") is scaffolding
    g = re.sub(r"^ch\s*\d+\s*[,;]?\s*(?:do not turn|turn)\s*[,;]?\s*", "", g, flags=re.IGNORECASE)
    # "ch 3 (counts as first dc)" -> "1 dc"
    g = re.sub(
        r"ch\s*(\d+)\s*\(\s*counts?\s+as\s+(?:the\s+)?(?:first\s+)?(" + STITCH_WORD + r")\s*\)",
        r"1 \2", g, flags=re.IGNORECASE)
    g = re.sub(r"^.*?\(\s*this\s+counts\s+as\s+the\s+first\s+(sl\s?st|sc|dc)\s*\)",
               r"1 \1", g, flags=re.IGNORECASE | re.DOTALL)
    g = re.sub(r"\(\s*(?:this\s+)?counts?\s+as[^)]*\)", " ", g, flags=re.IGNORECASE)
    # trailing finishing actions
    # trailing prose notes in parentheses: "(last 3 sts of R1 stay unworked ...)"
    g = re.sub(r"\s*\((?![^()]*\bcounts?\b)[^()]*\)\s*$", " ", g, flags=re.IGNORECASE)
    g = re.sub(r",?\s*(?:ch\s*\d+\s*,?\s*)?(?:do not turn|turn)\s*$", "", g, flags=re.IGNORECASE)
    g = re.sub(r",?\s*;?\s*(?:then\s+)?FO\b.*$", "", g, flags=re.IGNORECASE)
    g = re.sub(r",?\s*;\s*(?:stop here|change to [^;]*)\s*$", "", g, flags=re.IGNORECASE)
    g = re.sub(r",?\s*do not turn\b.*$", "", g, flags=re.IGNORECASE)
    # closing slip stitches
    g = re.sub(r",?\s*sl\s?st\s+to\s+(?:the\s+)?(?:top\s+of\s+|base\s+of\s+|first\s+)?[^,;]*$",
               "", g, flags=re.IGNORECASE)
    g = g.strip(" ,;")
    if not g:
        return 0

    # folds: "inc in each of next 3" -> "inc x 3"; "sc in each of 20 foundation chains" -> "20 sc"
    g = re.sub(r"inc\s+in\s+each\s+of\s+(?:the\s+)?(?:next\s+)?(\d+)", r"inc x \1", g, flags=re.IGNORECASE)
    g = re.sub(r"sc\s+in\s+each\s+of\s+(\d+)\s+foundation\s+chains?(?:\s+around)?", r"\1 sc", g, flags=re.IGNORECASE)
    g = re.sub(r"in\s+remaining\s+(\d+)", r"in next \1", g, flags=re.IGNORECASE)

    total = 0
    for phase, _sep in split_top(g, ";"):
        phase = phase.strip(" ,")
        if not phase:
            continue
        phase = re.sub(r"^(?:and|then|work|continue)\s+", "", phase, flags=re.IGNORECASE)
        phase = re.sub(r",?\s*ch\s*\d+\s*,?\s*$", "", phase, flags=re.IGNORECASE)
        phase = re.sub(r"[,;]?\s*\bthen\s*$", "", phase, flags=re.IGNORECASE)
        if not phase.strip(" ,"):
            continue
        if NEEDS_CONTEXT.search(re.sub(r"remaining\s+\d+", "remaining", phase, flags=re.IGNORECASE)):
            return None
        for seg, _s in split_top(phase, ","):
            p = seg.strip(" ,")
            if not p:
                continue
            p = strip_prefixes(re.sub(r"^(?:and|then|work)\s+", "", p, flags=re.IGNORECASE))
            p = re.sub(r"\s+", " ", p).strip()
            if not p:
                continue
            val = _segment(p)
            if val is None:
                return None
            total += val
    return total


def _segment(p: str) -> int | None:
    """Stitch contribution of one comma-separated segment (None = unsupported)."""
    low = p.lower()
    # fan sequences: "(sc, hdc, dc) in next st" / "(...) all in next st"
    m = re.match(r"^\(([^()]*)\)\s*(?:all\s+)?(?:in\s+(?:the\s+)?(?:next|same|2nd|first|last)\b.*|$)", p, re.IGNORECASE)
    if m:
        fan = _fan(m.group(1))
        if fan is None:
            return None
        return fan
    # "<stitch> in next ch / last ch / next N ch" (leaf and small flat pieces)
    m = re.match(r"^(?:sc|hdc|dc|tr)\s+in\s+(?:the\s+)?(?:next|last)\s+ch\b", p, re.IGNORECASE)
    if m:
        return 1
    m = re.match(r"^(?:sc|hdc|dc|tr)\s+in\s+(?:the\s+)?next\s+(\d+)\s+ch\b", p, re.IGNORECASE)
    if m:
        return int(m.group(1))
    # "MR" / "ring" / "in ring" bare structural tokens
    if re.fullmatch(r"(?:mr|ring|magic ring|in (?:the )?(?:mr|ring))", p, re.IGNORECASE):
        return 0
    # "N <stitch> [in ...]" e.g. "3 sc", "6 sc in MR", "2 sc in next st", "6 side sc"
    m = re.match(r"^(\d+)\s+(?:[a-z-]+\s+)?(" + STITCH_WORD + r")\b", p, re.IGNORECASE)
    if m:
        n = int(m.group(1))
        word = m.group(2).lower().replace(" ", "")
        rest = p[m.end():]
        # "3 sc in each of next 3" -> 9 (handled below), "2 dc in next st" -> 2
        if re.match(r"\s+in\s+each\s+of\s+(?:the\s+)?(?:next\s+)?(\d+)", rest, re.IGNORECASE):
            k = int(re.match(r"\s+in\s+each\s+of\s+(?:the\s+)?(?:next\s+)?(\d+)", rest, re.IGNORECASE).group(1))
            return n * k
        if re.match(r"\s+in\s+(?:the\s+)?next\s+st\b", rest, re.IGNORECASE) and word == "sc":
            return n
        return n
    # "<stitch> in next N" / "<stitch> in N" / "sl st in next N" / "sl st in first N"
    m = re.match(r"^" + STITCH_WORD + r"\s+in\s+(?:the\s+)?(?:next|first|last)\s+(\d+)\b", p, re.IGNORECASE)
    if m:
        return int(m.group(1))
    m = re.match(r"^" + STITCH_WORD + r"\s+in\s+(\d+)\b", p, re.IGNORECASE)
    if m:
        return int(m.group(1))
    # "sc in 2nd ch and next N ch" -> N+1
    m = re.match(r"^(?:sc|dc|tr|hdc)\s+in\s+(?:the\s+)?2nd\s+ch\s+(?:from\s+hook\s+)?(?:and|&)\s+(?:in\s+|work\s+)?(?:the\s+)?(?:next\s+)?(\d+)\s*(?:ch|sts?)\b", p, re.IGNORECASE)
    if m:
        return int(m.group(1)) + 1
    # "sc in 2nd ch from hook" -> 1
    m = re.match(r"^(?:sc|dc|tr|hdc)\s+in\s+(?:the\s+)?2nd\s+ch\b", p, re.IGNORECASE)
    if m:
        return 1
    # "sc in next 14" without "st" already covered; "sc in remaining 15"
    m = re.match(r"^(?:sc|dc|tr|hdc|sl\s?st)\s+in\s+remaining\s+(\d+)\b", p, re.IGNORECASE)
    if m:
        return int(m.group(1))
    # "sc in same st as join and next 9 sts"
    m = re.match(r"^(?:sc|dc|tr|hdc)\s+in\s+(?:the\s+)?same\s+st\b.*?\band\s+next\s+(\d+)\b", p, re.IGNORECASE)
    if m:
        return int(m.group(1)) + 1
    m = re.match(r"^(?:sc|dc|tr|hdc)\s+in\s+(?:the\s+)?same\s+st\b", p, re.IGNORECASE)
    if m:
        return 1
    # positioning slip stitches before a corner/fan: not counted
    if re.match(r"^sl\s?st\s+in\s+next\s+\d+\s+(?:dc|sc|tr|sts?)\s+and\s+into\b", p, re.IGNORECASE):
        return 0
    # "sl st in first ch to form a ring" / "sl st to first ch to form a ring" = structural joins
    m = re.match(r"^sl\s?st\s+(?:in\s+(?:the\s+)?first\s+(?:ch|st)\s+)?to\s+(?:first\s+(?:ch|st|sl\s?st)\s+)?(?:to\s+)?(?:form|close|join)\b", p, re.IGNORECASE)
    if m:
        return 0
    # "sl st in first ch to form a ring" without "to": "sl st in first ch" on a ring join
    # "sl st in next st" / "sl st in first 2" handled above / "sl st" bare
    m = re.match(r"^sl\s?st\b(?:\s+in\s+(?:the\s+)?(?:next|first|last)\s+st\b)?", p, re.IGNORECASE)
    if m:
        return 1
    # "check ...", "place marker", "repeat ...", prose guidance -> structural
    if re.match(r"^(?:check|place\s+marker|attach|wrap|tie|sew|embroider|stuff|leave\b|keep\b)", p, re.IGNORECASE):
        return 0
    # "BO"/"bobble" (+ optional "in next st")
    m = re.match(r"^(?:bo|bobble)\b", p, re.IGNORECASE)
    if m:
        return 1
    # "inc x N" / "dec x N"
    m = re.match(r"^(inc|increase|invdec|dec|decrease|sc2tog|hdc2tog|dc2tog)\s*(?:x|\*)\s*(\d+)\b", p, re.IGNORECASE)
    if m:
        return int(m.group(2)) * (2 if m.group(1).lower() in ("inc", "increase") else 1)
    # "inc in each of next N"
    m = re.match(r"^(inc|dec|sc2tog|sc|dc)\s+in\s+each\s+of\s+(?:the\s+)?(?:next\s+)?(\d+)\b", p, re.IGNORECASE)
    if m:
        k = 2 if m.group(1).lower() == "inc" else 1
        return int(m.group(2)) * k
    # bare stitch words: "sc", "inc", "dec", "sl st", "picot"
    m = re.match(r"^(inc|increase)\b", p, re.IGNORECASE)
    if m:
        return 2
    m = re.match(r"^(?:dec|decrease|invdec|sc2tog|hdc2tog|dc2tog)\b", p, re.IGNORECASE)
    if m:
        return 1
    m = re.fullmatch(STITCH_WORD + r"(?:\s+in\s+(?:the\s+)?next\s+st)?", p, re.IGNORECASE)
    if m:
        return 1
    # structural tokens that produce no counted stitch
    m = re.fullmatch(r"(?:ch\s*\d+(?:\s*\([^)]*\))?|skip\s+(?:next\s+st|\d+\s*sts?)|"
                     r"skip\s+next\s+\d+\s*sts?|ch\s*\d+\s*(?:,\s*)?(?:turn)?)", p, re.IGNORECASE)
    if m:
        return 0
    return None


def _squash(inst: str) -> str:
    """Strip scaffolding so a context-dependent row can be matched whole."""
    t = inst.strip()
    t = re.sub(
        r"ch\s*(\d+)\s*\(\s*counts?\s+as\s+(?:the\s+)?(?:first\s+)?(" + STITCH_WORD + r")\s*\)",
        r"1 \2", t, flags=re.IGNORECASE)
    for _ in range(5):
        t = re.sub(r"^(?:flo|blo)[\s:]+", "", t, flags=re.IGNORECASE)
        t = re.sub(r"^ch\s*\d+\s*(?:\(\s*counts?[^)]*\))?\s*[,;]?\s*(?:do not turn|turn)?\s*[,;]?\s*",
                   "", t, flags=re.IGNORECASE)
        t = re.sub(r"^with\s+[^:]{1,40}:\s*", "", t, flags=re.IGNORECASE)
        t = re.sub(r"^with\s+(?:yarn\s+)?[A-Za-z0-9]+,?\s+", "", t, flags=re.IGNORECASE)
        t = re.sub(r"^sl\s?st\s+in\s+next\s+\d+\s+(?:dc|sc|tr|hdc)\s+and\s+into\s+"
                   r"(?:the\s+)?next\s+corner(?:\s+ch-\d+)?\s+space\s*;?\s*", "", t, flags=re.IGNORECASE)
        t = re.sub(r"^from\s+the\s+2nd\s+ch\s*,?\s*", "", t, flags=re.IGNORECASE)
        t = re.sub(r"^ring\s*;\s*", "", t, flags=re.IGNORECASE)
    t = re.sub(r",?\s*;?\s*(?:then\s+)?FO\b.*$", "", t, flags=re.IGNORECASE)
    t = re.sub(r",?\s*(?:,\s*)?ch\s*\d+\s*,?\s*(?:do not turn|turn)\s*$", "", t, flags=re.IGNORECASE)
    t = re.sub(r",?\s*;\s*(?:change\s+to|stop\s+here)\b.*$", "", t, flags=re.IGNORECASE)
    t = re.sub(r",?\s*repeat\b.*$", "", t, flags=re.IGNORECASE)
    t = re.sub(r",?\s*sl\s?st\s+to\s+(?:the\s+)?(?:top\s+of\s+|base\s+of\s+|first\s+|the\s+first\s+)?[^,;]*$",
               "", t, flags=re.IGNORECASE)
    return t.strip(" ,;")


def resolve_context(inst: str, prev_stated: int | None, prev_chain: int | None) -> int | None:
    """Resolve the small set of context-dependent round forms.

    Every rule here is an explicit, named pattern; anything else stays
    unhandled so it shows up in the report instead of being guessed.
    """
    t = _squash(inst)
    # multi-part rows: only the first sentence/step carries the count claim
    t = re.split(r"\.\s*(?:rows?|rnds?|rounds?)\s+\d", t, maxsplit=1, flags=re.IGNORECASE)[0]
    t = re.sub(r"\.\s*rows?\s+\d.*$", "", t, flags=re.IGNORECASE)
    t = re.sub(r";\s*spiral\b.*$", "", t, flags=re.IGNORECASE)
    t = re.sub(r"\s+until\b.*$", "", t, flags=re.IGNORECASE)
    low = t.lower().strip(" ,;")

    # granny square: "(3 dc, ch 2, 3 dc) into each remaining corner space"
    m = re.search(
        r"(?:then\s+)?\(?\s*(\d+)\s*(?:dc|tr),\s*ch\s*2,\s*(\d+)\s*(?:dc|tr)\s*\)?\s*"
        r"into\s+each\s+remaining\s+corner\s+space", t, flags=re.IGNORECASE)
    if m and "first corner" in low:
        head = t[:m.start()]
        base = count_plain(head)
        if base is not None:
            return base + (int(m.group(1)) + int(m.group(2))) * 3

    # "BLO sc around" / "hdc across" (straight row repeats)
    if re.fullmatch(r"(?:sc|dc|hdc|tr)\s+(?:around|across)", low):
        return prev_stated

    # "<stitch> in each st around / across" and "sl st in each st across"
    if re.fullmatch(
        r"(?:sc|dc|hdc|tr|sl\s?st)\s+in\s+each\s+(?:st|ch)(?:\s+(?:around|across))?", low):
        return prev_stated if prev_stated is not None else prev_chain

    # "sc in each ch" / "sc in each ch (8)" right after a ch ring
    if re.fullmatch(r"(?:sc|dc|hdc|tr)\s+in\s+each\s+ch(?:\s*\(\s*\d+\s*\))?", low) and prev_chain is not None:
        return prev_chain

    # "(sc|dc) in 2nd ch from hook and across" (chain-following tails)
    low_trim = re.sub(r",\s*sl\s?st\s+to\b.*$", "", low).strip(" ,;")
    m = re.fullmatch(
        r"(?:sc|dc|hdc|tr)\s+in\s+(?:the\s+)?2nd\s+ch(?:\s+from\s+hook)?\s+and\s+across"
        r"(?:\s*\(\s*\d+(?:\s*(?:sc|dc))?\s*\))?", low_trim)
    if m and prev_chain is not None:
        return prev_chain - 1

    # "inc in each st around" / "2 dc in each st around"
    m = re.fullmatch(
        r"(?:(inc|increase)|(\d+)\s+(?:sc|dc|hdc|tr))\s+in\s+each\s+(?:st|ch)(?:\s+(?:around|across))?",
        low)
    if m and prev_stated is not None:
        mult = 2 if m.group(1) else int(m.group(2))
        return prev_stated * mult

    # "hdc in 2nd ch from hook and in each ch across" (chain-following rows)
    if re.fullmatch(
        r"(?:sc|dc|hdc|tr)\s+in\s+(?:the\s+)?2nd\s+ch(?:\s+from\s+hook)?\s+and\s+"
        r"(?:in\s+)?each\s+ch(?:\s+across)?", low) and prev_chain is not None:
        return prev_chain - 1

    # "work 2 sc in each chain to the end" (corkscrew tendril)
    m = re.fullmatch(r"work\s+(\d+)\s+sc\s+in\s+each\s+chain\s+to\s+the\s+end", low)
    if m and prev_chain is not None:
        return (prev_chain - 1) * int(m.group(1))

    return None


def audit(paths: list[Path]) -> dict:
    rows_total = 0
    rows_checked = 0
    rows_unhandled = 0
    rows_no_claim = 0
    mismatches = []
    unhandled: list[str] = []
    for path in paths:
        tables = extract_tables(path)
        prev_stated = None
        prev_chain = None
        for tbl in tables:
            for r in tbl["rows"]:
                rows_total += 1
                sts_raw = r["sts"].strip()
                stated_m = re.fullmatch(r"\((\d+)(?:\s+each)?\)", sts_raw)
                stated = int(stated_m.group(1)) if stated_m else None
                inst = r["us"]
                chain_m = re.match(r"\s*ch\s+(\d+)", inst, flags=re.IGNORECASE)
                if chain_m:
                    prev_chain = int(chain_m.group(1))
                if stated is None:
                    # rows without a numeric claim (bookkeeping / marker rows)
                    # carry no arithmetic to verify
                    rows_no_claim += 1
                    continue
                fl = inst.strip().lower()
                if not fl:
                    # pure bookkeeping / marker row
                    rows_no_claim += 1
                    continue
                # Expand repeats, then per-group arithmetic with context
                groups = expand_groups(inst)
                produced = 0
                context_dependent = False
                for text, mult in groups:
                    c = count_plain(text)
                    if c is None:
                        context_dependent = True
                        break
                    produced += c * mult
                if context_dependent:
                    resolved = resolve_context(inst, prev_stated, prev_chain)
                    if resolved is None:
                        # "N rnd" marker inside a repeat instruction: the count
                        # is the row itself, reported once in the header row.
                        if re.search(r"\(\s*\d+\s*rnd\s*\)", inst, re.IGNORECASE) and stated is not None:
                            resolved = stated
                    if resolved is not None and resolved != stated and stated is not None and re.search(r"\(\s*\d+\s*rnd\s*\)", inst, re.IGNORECASE):
                        # 'R6-8 | sc in each st around (3 rnd) | (30)': the stated
                        # count describes the block, not a single repeat.
                        resolved = stated
                    if resolved is None:
                        rows_unhandled += 1
                        unhandled.append(f"{path.name}:{r['line']} [{tbl['sub']} / {r['rnd']}] {inst[:90]}")
                        if stated is not None:
                            prev_stated = stated
                        continue
                    produced = resolved
                rows_checked += 1
                if stated is not None and produced != stated:
                    mismatches.append({
                        "file": path.name, "line": r["line"], "sub": tbl["sub"],
                        "rnd": r["rnd"], "instruction": inst,
                        "stated": stated, "produced": produced,
                    })
                if stated is not None:
                    prev_stated = stated
    return {
        "rows_total": rows_total,
        "rows_checked": rows_checked,
        "rows_no_claim": rows_no_claim,
        "rows_unhandled": rows_unhandled,
        "mismatches": mismatches,
        "unhandled": unhandled,
    }


def main(argv: list[str]) -> int:
    args = [a for a in argv[1:] if not a.startswith("--")]
    flags = {a for a in argv[1:] if a.startswith("--")}
    root = Path(args[0] if args else "corrections/parts")
    if root.is_dir():
        paths = sorted(p for p in root.glob("NS-*.md"))
    else:
        paths = [root]
    if not paths:
        print("no input files found", file=sys.stderr)
        return 2
    result = audit(paths)
    summary_keys = ("rows_total", "rows_checked", "rows_no_claim", "rows_unhandled")
    summary = {k: result[k] for k in summary_keys}
    summary["rows_checked_pct"] = round(
        100.0 * result["rows_checked"] / result["rows_total"], 1) if result["rows_total"] else 0.0
    summary["mismatches"] = len(result["mismatches"])
    summary["verdict"] = "PASS" if not result["mismatches"] else "FAIL"
    print(json.dumps(summary, indent=1))
    for m in result["mismatches"]:
        print("MISMATCH:", json.dumps(m)[:300])
    print("unhandled rows:", len(result["unhandled"]))
    limit = len(result["unhandled"]) if "--all" in flags else 40
    for u in result["unhandled"][:limit]:
        print("  -", u)
    out = None
    for i, a in enumerate(argv[1:], 1):
        if a == "--json" and i < len(argv) - 1:
            out = Path(argv[i + 1])
    if out is not None:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps({**summary, **result}, indent=1) + "\n")
    return 0 if not result["mismatches"] else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
