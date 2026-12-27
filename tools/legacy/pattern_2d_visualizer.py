"""Plot only round/stitch counts explicitly stated in crochet pattern text.

The SVG chart is descriptive only, not a pattern validator. It does not infer
missing counts, gauge, finished dimensions, or physical shaping, and it does not
verify pattern safety or correctness.
"""

from __future__ import annotations

import argparse
import html
import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable


@dataclass(frozen=True)
class RoundCount:
    """One explicitly stated end-of-round stitch count."""

    round_number: int
    stitch_count: int
    source_line: int
    series: int


_ROUND_PREFIX_RE = re.compile(
    r"^\s*(?:(?:rounds?|rnds?)\s*|r\s*)"
    r"(?P<start>\d+)"
    r"(?:\s*[-–—]\s*(?:(?:rounds?|rnds?)\s*|r\s*)?(?P<end>\d+))?"
    r"(?!\w)",
    re.IGNORECASE,
)
_TRAILING_COUNT_RE = re.compile(r"\(\s*(\d+)\s*\)\s*[.,;:]?\s*$")
_NUMERIC_CELL_RE = re.compile(r"\s*(?:\(\s*(\d+)\s*\)|(\d+))\s*")
_HEADER_ROUND_WORDS = {"round", "rounds", "rnd", "rnds"}
_HEADER_COUNT_WORDS = {"st", "sts", "stitch", "stitches", "count", "counts", "total"}
_MAX_EXPANDED_ROUNDS = 5000
_MAX_PARSED_POINTS = 10000


def _clean_round_label(value: str) -> str:
    value = value.strip()
    value = re.sub(r"^\s*#{1,6}\s*", "", value)
    value = re.sub(r"^\s*>\s*", "", value)
    value = re.sub(r"^\s*(?:[-*+]\s+|\d+[.)]\s+)", "", value)
    value = re.sub(r"^\s*\[\s*[xX ]?\s*\]\s*", "", value)
    return value.strip()


def _parse_round_prefix(value: str) -> tuple[int, int] | None:
    match = _ROUND_PREFIX_RE.match(_clean_round_label(value))
    if not match:
        return None
    start = int(match.group("start"))
    end = int(match.group("end") or start)
    if start < 1 or end < start:
        return None
    return start, end


def _table_count_column(cells: list[str]) -> int | None:
    if not cells:
        return None
    first_words = set(re.findall(r"[a-z]+", cells[0].casefold()))
    if not first_words.intersection(_HEADER_ROUND_WORDS):
        return None
    for index, cell in enumerate(cells[1:], start=1):
        words = set(re.findall(r"[a-z]+", cell.casefold()))
        if words.intersection(_HEADER_COUNT_WORDS):
            return index
    return None


def _numeric_cell(value: str) -> int | None:
    match = _NUMERIC_CELL_RE.fullmatch(value)
    if not match:
        return None
    return int(match.group(1) or match.group(2))


def _stated_count(line: str, cells: list[str] | None, count_column: int | None) -> int | None:
    if cells is not None:
        if count_column is not None and count_column < len(cells):
            parsed = _numeric_cell(cells[count_column])
            if parsed is not None:
                return parsed
        # Parenthesized count cells are unambiguous even when a table omits a
        # recognizable "Sts" or "Count" heading.
        for cell in reversed(cells[1:]):
            match = re.fullmatch(r"\s*\(\s*(\d+)\s*\)\s*", cell)
            if match:
                return int(match.group(1))
        return None

    match = _TRAILING_COUNT_RE.search(line)
    return int(match.group(1)) if match else None


def parse_stated_round_counts(pattern_text: str) -> list[RoundCount]:
    """Extract explicit round labels and end counts from plain text or tables.

    Supported examples include ``Round 3: ... (18)``, ``R3: ... (18)``, and
    Markdown rows such as ``| R3 | ... | 18 |`` when the header names a count
    column. Flat ``Row`` instructions are intentionally outside this round
    model and are ignored. A stated range such as ``Rounds 4-6: sc around
    (24)`` is expanded to three plotted points, all carrying the stated count.
    Lines without an explicit count are ignored; missing values are never
    extrapolated.
    """

    if not isinstance(pattern_text, str):
        raise TypeError("pattern_text must be a string")

    parsed: list[tuple[int, int, int]] = []
    count_column: int | None = None

    for line_number, raw_line in enumerate(pattern_text.splitlines(), start=1):
        line = raw_line.strip()
        if not line:
            count_column = None
            continue

        if "|" in line:
            cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
            header_column = _table_count_column(cells)
            if header_column is not None:
                count_column = header_column
                continue
            if all(re.fullmatch(r"\s*:?-{2,}:?\s*", cell) for cell in cells):
                continue
            round_range = _parse_round_prefix(cells[0]) if cells else None
            if not round_range:
                continue
            stitch_count = _stated_count(line, cells, count_column)
        else:
            count_column = None
            round_range = _parse_round_prefix(line)
            if not round_range:
                continue
            stitch_count = _stated_count(line, None, None)

        if stitch_count is None:
            continue
        start, end = round_range
        span = end - start + 1
        if span > _MAX_EXPANDED_ROUNDS:
            raise ValueError(
                f"round range on line {line_number} expands to {span} rounds "
                f"(maximum {_MAX_EXPANDED_ROUNDS})"
            )
        if len(parsed) + span > _MAX_PARSED_POINTS:
            raise ValueError(
                f"pattern expands to more than {_MAX_PARSED_POINTS} stated round counts"
            )
        parsed.extend((round_number, stitch_count, line_number) for round_number in range(start, end + 1))

    results: list[RoundCount] = []
    series = 1
    previous_round: int | None = None
    for round_number, stitch_count, source_line in parsed:
        # Round numbering that restarts is treated as another piece/series.
        if previous_round is not None and round_number <= previous_round:
            series += 1
        results.append(RoundCount(round_number, stitch_count, source_line, series))
        previous_round = round_number
    return results


def _nice_tick_step(maximum: int, target_ticks: int = 5) -> int:
    if maximum <= 0:
        return 1
    raw = maximum / max(1, target_ticks)
    power = 10 ** math.floor(math.log10(raw))
    normalized = raw / power
    if normalized <= 1:
        factor = 1
    elif normalized <= 2:
        factor = 2
    elif normalized <= 5:
        factor = 5
    else:
        factor = 10
    return max(1, int(factor * power))


def _consecutive_segments(records: Iterable[RoundCount]):
    ordered = list(records)
    for left, right in zip(ordered, ordered[1:]):
        if right.round_number == left.round_number + 1:
            yield left, right


class Pattern2DVisualizer:
    """Create lightweight charts without third-party plotting dependencies."""

    def __init__(self):
        self.visualization_types = ["ascii", "grid", "chart"]

    @staticmethod
    def parse_round_counts(pattern_text: str) -> list[RoundCount]:
        return parse_stated_round_counts(pattern_text)

    def create_ascii_chart(self, pattern_text: str) -> str:
        """Return an ASCII scatter plot of explicit count annotations."""

        records = parse_stated_round_counts(pattern_text)
        if not records:
            return "STATED ROUND-COUNT CHART\nNo explicit round counts found; no data inferred.\n"

        first_round = min(record.round_number for record in records)
        last_round = max(record.round_number for record in records)
        max_count = max(record.stitch_count for record in records)
        plot_width = min(60, max(1, last_round - first_round + 1))
        plot_height = 10
        grid = [[" " for _ in range(plot_width)] for _ in range(plot_height)]

        def x_position(round_number: int) -> int:
            span = last_round - first_round
            if span == 0:
                return 0
            return round((round_number - first_round) * (plot_width - 1) / span)

        def y_position(stitch_count: int) -> int:
            if max_count == 0:
                return plot_height - 1
            return plot_height - 1 - round(stitch_count * (plot_height - 1) / max_count)

        for record in records:
            x = x_position(record.round_number)
            y = y_position(record.stitch_count)
            grid[y][x] = "●" if grid[y][x] == " " else "◎"

        y_step = _nice_tick_step(max_count, target_ticks=4)
        lines = ["STATED ROUND-COUNT CHART", "Count is in stitches; only explicit counts are plotted."]
        for row_index, row in enumerate(grid):
            value = max_count * (plot_height - 1 - row_index) / (plot_height - 1)
            label = int(round(value / y_step) * y_step)
            lines.append(f"{label:>5} |" + "".join(row))
        lines.append("      +" + "-" * plot_width)

        tick_chars = [" " for _ in range(plot_width)]
        tick_step = max(1, math.ceil((last_round - first_round) / 8))
        for round_number in range(first_round, last_round + 1, tick_step):
            label = str(round_number)
            position = x_position(round_number)
            start = max(0, min(plot_width - len(label), position - len(label) // 2))
            for offset, char in enumerate(label):
                tick_chars[start + offset] = char
        lines.append("       " + "".join(tick_chars))
        lines.append("       Round number")
        if max(record.series for record in records) > 1:
            lines.append("Each series is a run of round numbering; resets begin a new series.")
        return "\n".join(lines) + "\n"

    def create_svg_chart(
        self,
        pattern_text: str,
        *,
        title: str = "Stated crochet round counts",
        width: int = 960,
        height: int = 560,
    ) -> str:
        """Return an accessible, standalone SVG chart of stated stitch counts."""

        if width < 480 or height < 320:
            raise ValueError("SVG chart dimensions must be at least 480 by 320 pixels")
        records = parse_stated_round_counts(pattern_text)
        safe_title = html.escape(title, quote=True)
        margin_left, margin_right, margin_bottom = 82, 34, 86
        series_ids = sorted({record.series for record in records})
        legend_columns = max(1, min(3, (width - margin_left - margin_right) // 185))
        legend_rows = math.ceil(len(series_ids) / legend_columns) if len(series_ids) > 1 else 0
        margin_top = 86 + legend_rows * 18
        plot_width = width - margin_left - margin_right
        plot_height = height - margin_top - margin_bottom
        if plot_height < 100:
            raise ValueError("SVG chart is too short for the number of round-count series")
        colors = ("#176B68", "#B65032", "#5D63A8", "#8A5B93", "#587A37", "#A56B16")
        elements = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
            f'viewBox="0 0 {width} {height}" role="img" aria-labelledby="chart-title chart-desc">',
            f"<title id=\"chart-title\">{safe_title}</title>",
            '<desc id="chart-desc">Round number on the horizontal axis and explicitly stated stitch count on the vertical axis. Missing counts are not inferred; pattern safety and correctness are not checked.</desc>',
            '<rect width="100%" height="100%" fill="#FFFFFF"/>',
            f'<text x="{margin_left}" y="34" font-family="system-ui, sans-serif" font-size="22" font-weight="700" fill="#1F2933">{safe_title}</text>',
            f'<text x="{margin_left}" y="59" font-family="system-ui, sans-serif" font-size="13" fill="#4B5563">Only written counts are plotted; no safety or correctness checks are performed.</text>',
        ]

        if not records:
            elements.extend(
                [
                    f'<text x="{width / 2:.1f}" y="{height / 2:.1f}" text-anchor="middle" font-family="system-ui, sans-serif" font-size="18" fill="#4B5563">No explicit round counts found</text>',
                    "</svg>",
                ]
            )
            return "\n".join(elements)

        min_round = min(record.round_number for record in records)
        max_round = max(record.round_number for record in records)
        max_count = max(record.stitch_count for record in records)
        y_step = _nice_tick_step(max_count, target_ticks=5)
        y_max = max(y_step, math.ceil(max_count / y_step) * y_step)

        def x_coord(round_number: int) -> float:
            if max_round == min_round:
                return margin_left + plot_width / 2
            return margin_left + (round_number - min_round) * plot_width / (max_round - min_round)

        def y_coord(stitch_count: int) -> float:
            return margin_top + plot_height - stitch_count * plot_height / y_max

        for tick in range(0, y_max + 1, y_step):
            y = y_coord(tick)
            elements.append(
                f'<line x1="{margin_left}" y1="{y:.2f}" x2="{margin_left + plot_width}" y2="{y:.2f}" stroke="#D8DEE5" stroke-width="1"/>',
            )
            elements.append(
                f'<text x="{margin_left - 12}" y="{y + 4:.2f}" text-anchor="end" font-family="system-ui, sans-serif" font-size="12" fill="#374151">{tick}</text>',
            )

        round_span = max_round - min_round
        x_step = max(1, math.ceil(round_span / 9))
        x_ticks = list(range(min_round, max_round + 1, x_step))
        if max_round not in x_ticks:
            x_ticks.append(max_round)
        for tick in x_ticks:
            x = x_coord(tick)
            elements.extend(
                [
                    f'<line x1="{x:.2f}" y1="{margin_top + plot_height}" x2="{x:.2f}" y2="{margin_top + plot_height + 5}" stroke="#374151" stroke-width="1"/>',
                    f'<text x="{x:.2f}" y="{margin_top + plot_height + 23}" text-anchor="middle" font-family="system-ui, sans-serif" font-size="12" fill="#374151">{tick}</text>',
                ]
            )

        elements.extend(
            [
                f'<line x1="{margin_left}" y1="{margin_top}" x2="{margin_left}" y2="{margin_top + plot_height}" stroke="#374151" stroke-width="1.4"/>',
                f'<line x1="{margin_left}" y1="{margin_top + plot_height}" x2="{margin_left + plot_width}" y2="{margin_top + plot_height}" stroke="#374151" stroke-width="1.4"/>',
                f'<text x="{margin_left + plot_width / 2:.2f}" y="{height - 34}" text-anchor="middle" font-family="system-ui, sans-serif" font-size="14" font-weight="600" fill="#1F2933">Round number</text>',
                f'<text x="22" y="{margin_top + plot_height / 2:.2f}" text-anchor="middle" transform="rotate(-90 22 {margin_top + plot_height / 2:.2f})" font-family="system-ui, sans-serif" font-size="14" font-weight="600" fill="#1F2933">Stated stitch count</text>',
            ]
        )

        by_series = {series: [record for record in records if record.series == series] for series in series_ids}
        for series_index, series in enumerate(series_ids):
            color = colors[series_index % len(colors)]
            for left, right in _consecutive_segments(by_series[series]):
                elements.append(
                    f'<line x1="{x_coord(left.round_number):.2f}" y1="{y_coord(left.stitch_count):.2f}" x2="{x_coord(right.round_number):.2f}" y2="{y_coord(right.stitch_count):.2f}" stroke="{color}" stroke-width="2.5" stroke-linecap="round"/>',
                )
            for record in by_series[series]:
                elements.extend(
                    [
                        f'<circle cx="{x_coord(record.round_number):.2f}" cy="{y_coord(record.stitch_count):.2f}" r="5.5" fill="{color}" stroke="#FFFFFF" stroke-width="1.5" aria-label="Series {series}, round {record.round_number}, stated count {record.stitch_count}">',
                        f'<title>Series {series} · round {record.round_number} · {record.stitch_count} stitches · source line {record.source_line}</title>',
                        "</circle>",
                    ]
                )
            if len(series_ids) > 1:
                legend_x = margin_left + 18 + ((series_index % legend_columns) * 185)
                legend_y = 77 + ((series_index // legend_columns) * 18)
                elements.extend(
                    [
                        f'<line x1="{legend_x}" y1="{legend_y - 4}" x2="{legend_x + 20}" y2="{legend_y - 4}" stroke="{color}" stroke-width="3"/>',
                        f'<text x="{legend_x + 27}" y="{legend_y}" font-family="system-ui, sans-serif" font-size="12" fill="#374151">Series {series}</text>',
                    ]
                )

        elements.append("</svg>")
        return "\n".join(elements)

    def save_svg_chart(
        self,
        pattern_text: str,
        output_path: str | Path,
        *,
        title: str = "Stated crochet round counts",
        width: int = 960,
        height: int = 560,
    ) -> Path:
        path = Path(output_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            self.create_svg_chart(pattern_text, title=title, width=width, height=height),
            encoding="utf-8",
        )
        return path

    def create_grid_visualization(self, rows: int, cols: int) -> str:
        if rows < 0 or cols < 0:
            raise ValueError("rows and cols must be non-negative")
        grid = "  " + " ".join(str(i) for i in range(cols)) + "\n"
        for row in range(rows):
            grid += f"{row + 1:2d} " + " ".join(["□" for _ in range(cols)]) + "\n"
        return grid


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pattern", nargs="?", type=Path, help="pattern text/Markdown file")
    parser.add_argument("--output", "-o", type=Path, default=Path("round-count-chart.svg"))
    parser.add_argument("--format", choices=("svg", "ascii"), default="svg")
    args = parser.parse_args()

    if args.pattern:
        pattern_text = args.pattern.read_text(encoding="utf-8")
    else:
        pattern_text = (
            "Round 1: 6 sc into magic ring (6)\n"
            "Round 2: inc x 6 (12)\n"
            "Round 3: (sc, inc) x 6 (18)\n"
            "Round 4: (2 sc, inc) x 6 (24)\n"
        )

    visualizer = Pattern2DVisualizer()
    if args.format == "ascii":
        print(visualizer.create_ascii_chart(pattern_text), end="")
        return 0

    output_path = visualizer.save_svg_chart(pattern_text, args.output)
    print(f"Wrote stated-count chart: {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
