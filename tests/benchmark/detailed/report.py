"""Summarize the measurements of several runs as Markdown tables."""

import math
from collections.abc import Collection, Iterable
from dataclasses import dataclass

from tests.benchmark.detailed.analysis import ACTIONS, BACKENDS, MATPLOTLIB, Measurement

Summary = dict[tuple[str, int], dict[str, "Stats"]]
Workloads = dict[int, dict[str, set[int]]]
"""Plotted detections per number of track files and backend, over all rounds."""

"""Overall times compared to the baseline backend in the speedup table."""
SPEEDUP_METRICS = ("load", "first plot", "load and first plot", "cached re-display")
DIFFERENT_WORKLOADS = "≠"
"""Speedup cell of runs that processed different numbers of detections."""
ACTION_VISIBLE = "click to visible"
ACTION_DETAILS = (
    "click to server",
    "server total",
    "render layers",
    "encode image",
    "delivery to browser",
)


@dataclass(frozen=True)
class Stats:
    """Mean, minimum and maximum of a time over the rounds, in milliseconds."""

    mean: float
    minimum: float
    maximum: float
    count: int

    def format(self) -> str:
        if self.count == 0:
            return "–"
        if self.count == 1:
            return f"{self.mean:,.0f}"
        return f"{self.mean:,.0f} ({self.minimum:,.0f}–{self.maximum:,.0f})"


def summarize(measurements: Iterable[Measurement]) -> Summary:
    """Statistics of every time per plot backend and number of track files."""
    grouped: dict[tuple[str, int], list[Measurement]] = {}
    for measurement in measurements:
        grouped.setdefault((measurement.backend, measurement.files), []).append(
            measurement
        )
    summary: Summary = {}
    for key, group in grouped.items():
        names = list(group[0].overall) + list(group[0].steps)
        summary[key] = {
            name: _stats([{**m.overall, **m.steps}.get(name, math.nan) for m in group])
            for name in names
        }
    return summary


def _stats(values: list[float]) -> Stats:
    valid = [value for value in values if not math.isnan(value)]
    if not valid:
        return Stats(math.nan, math.nan, math.nan, 0)
    return Stats(sum(valid) / len(valid), min(valid), max(valid), len(valid))


def overall_table(summary: Summary) -> str:
    """Overall times: loading, first plot and both together."""
    files = _files(summary)
    lines = [_header(["time [ms]", "backend"], files)]
    for metric in SPEEDUP_METRICS:
        for backend in _backends(summary):
            cells = [_cell(summary, backend, count, metric) for count in files]
            lines.append(_row([metric, backend, *cells]))
    return "\n".join(lines)


def steps_table(summary: Summary, backend: str) -> str:
    """Time of each processing step of one backend."""
    files = _files(summary)
    keys = [key for key in summary if key[0] == backend]
    if not keys:
        return ""
    step_names = [
        name
        for name in summary[keys[0]]
        if ":" in name and not name.startswith(tuple(f"{a}:" for a in ACTIONS))
    ]
    lines = [_header(["step [ms]"], files)]
    for name in step_names:
        cells = [_cell(summary, backend, count, name) for count in files]
        lines.append(_row([name, *cells]))
    return "\n".join(lines)


def actions_table(summary: Summary) -> str:
    """Time from clicking each further layer or date filter until it is visible."""
    files = _files(summary)
    lines = [_header(["action [ms]", "backend"], files)]
    for action in _actions(summary):
        for backend in _backends(summary):
            name = f"{action}: {ACTION_VISIBLE}"
            cells = [_cell(summary, backend, count, name) for count in files]
            lines.append(_row([action, backend, *cells]))
    return "\n".join(lines)


def action_steps_table(summary: Summary, backend: str) -> str:
    """Server, rendering, encoding and delivery times of each action of a backend."""
    files = _files(summary)
    lines = [_header(["step [ms]"], files)]
    for action in _actions(summary):
        for detail in (ACTION_VISIBLE, *ACTION_DETAILS):
            name = f"{action}: {detail}"
            cells = [_cell(summary, backend, count, name) for count in files]
            lines.append(_row([name, *cells]))
    return "\n".join(lines)


def _actions(summary: Summary) -> list[str]:
    """Actions measured in at least one run."""
    return [
        action
        for action in ACTIONS
        if any(
            stats[f"{action}: {ACTION_VISIBLE}"].count
            for stats in summary.values()
            if f"{action}: {ACTION_VISIBLE}" in stats
        )
    ]


def speedup_table(
    summary: Summary,
    baseline: str = MATPLOTLIB,
    different_workloads: Collection[int] = (),
) -> str:
    """Speedup of every backend compared to the baseline backend, mean by mean.

    Numbers of track files in `different_workloads` get no speedup, because their
    runs processed different numbers of detections.
    """
    files = _files(summary)
    lines = [_header(["backend", "time"], files)]
    for backend in _backends(summary):
        if backend == baseline:
            continue
        metrics = [
            *SPEEDUP_METRICS,
            *(f"{action}: {ACTION_VISIBLE}" for action in _actions(summary)),
        ]
        for metric in metrics:
            cells = [
                (
                    DIFFERENT_WORKLOADS
                    if count in different_workloads
                    else _speedup(summary, baseline, backend, count, metric)
                )
                for count in files
            ]
            lines.append(_row([backend, metric, *cells]))
    return "\n".join(lines)


def render_report(measurements: Iterable[Measurement]) -> str:
    """Report with the overall times, the processing steps and the speedups."""
    measurements = list(measurements)
    summary = summarize(measurements)
    workloads = _workloads(measurements)
    different = different_workloads(workloads)
    parts = ["# Detailed benchmark: loading and plotting all tracks", ""]
    if workloads:
        parts += [
            "Plotted detections: "
            + ", ".join(
                f"{_files_label(count)} = {_detections_label(workloads[count])}"
                for count in sorted(workloads)
            ),
            "",
        ]
    if different:
        labels = ", ".join(_files_label(count) for count in sorted(different))
        parts += [
            f"**Warning:** the runs with {labels} processed different numbers of "
            f"detections. Their speedups are left out ({DIFFERENT_WORKLOADS}).",
            "",
        ]
    parts += [
        "Times in milliseconds: mean (minimum–maximum) of the rounds.",
        "",
        "## Overall",
        "",
        overall_table(summary),
        "",
    ]
    for backend in _backends(summary):
        parts += [
            f"## Processing steps: {backend}",
            "",
            steps_table(summary, backend),
            "",
        ]
    if _actions(summary):
        parts += ["## Layers and date filter", "", actions_table(summary), ""]
        for backend in _backends(summary):
            parts += [
                f"### Steps of the layers and date filter: {backend}",
                "",
                action_steps_table(summary, backend),
                "",
            ]
    if MATPLOTLIB in _backends(summary) and len(_backends(summary)) > 1:
        parts += [
            f"## Speedup compared to {MATPLOTLIB}",
            "",
            speedup_table(summary, MATPLOTLIB, different),
            "",
        ]
    return "\n".join(parts)


def _workloads(measurements: list[Measurement]) -> Workloads:
    workloads: Workloads = {}
    for measurement in measurements:
        if measurement.detections is not None:
            workloads.setdefault(measurement.files, {}).setdefault(
                measurement.backend, set()
            ).add(measurement.detections)
    return workloads


def different_workloads(workloads: Workloads) -> set[int]:
    """Numbers of track files whose runs plotted different numbers of detections."""
    return {
        files
        for files, by_backend in workloads.items()
        if len(set().union(*by_backend.values())) > 1
    }


def _detections_label(by_backend: dict[str, set[int]]) -> str:
    counts = set().union(*by_backend.values())
    if len(counts) == 1:
        return f"{next(iter(counts)):,}"
    return ", ".join(
        f"{backend} " + "/".join(f"{count:,}" for count in sorted(by_backend[backend]))
        for backend in _ordered_backends(by_backend)
    )


def _files(summary: Summary) -> list[int]:
    return sorted({files for _, files in summary})


def _backends(summary: Summary) -> list[str]:
    return _ordered_backends({backend for backend, _ in summary})


def _ordered_backends(backends: Iterable[str]) -> list[str]:
    present = set(backends)
    known = [backend for backend in BACKENDS if backend in present]
    return known + sorted(present - set(known))


def _cell(summary: Summary, backend: str, files: int, name: str) -> str:
    stats = summary.get((backend, files), {}).get(name)
    return stats.format() if stats else "–"


def _speedup(
    summary: Summary, baseline: str, backend: str, files: int, name: str
) -> str:
    base = summary.get((baseline, files), {}).get(name)
    other = summary.get((backend, files), {}).get(name)
    if not base or not other or not base.count or not other.count or not other.mean:
        return "–"
    return f"{base.mean / other.mean:.1f}×"


def _header(columns: list[str], files: list[int]) -> str:
    names = columns + [_files_label(count) for count in files]
    separator = ["---"] * len(columns) + ["---:"] * len(files)
    return _row(names) + "\n" + _row(separator)


def _files_label(count: int) -> str:
    return f"{count} file" if count == 1 else f"{count} files"


def _row(cells: list[str]) -> str:
    return "| " + " | ".join(cells) + " |"
