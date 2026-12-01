"""Evaluate one run of the detailed benchmark.

A run consists of three files in its directory:

- RUN_FILE: plot backend, number of track files and round of the run
- SPANS_FILE: timed steps recorded inside the application by `instrumentation`,
  one JSON object per line
- MARKS_FILE: points in time recorded by the browser driver in `scenario`, one
  JSON object per line

Both use `time.perf_counter`, a system wide monotonic clock on macOS, Linux and
Windows, so that the times of the application and of the driver can be compared.
"""

import json
import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import NamedTuple, Optional

RUN_FILE = "run.json"
SPANS_FILE = "spans.jsonl"
MARKS_FILE = "marks.jsonl"

MAIN_THREAD = "MainThread"
WORKER_THREAD = "ThreadPoolExecutor-0_0"

MARK_VIDEO_CLICK = "add video"
MARK_VIDEO_SHOWN = "video shown"
MARK_TRACKS_CONFIRMED = "track files confirmed"
MARK_TRACKS_LOADED = "tracks loaded"
MARK_PLOT_CLICK = "show all tracks"
MARK_PLOT_SHOWN = "all tracks shown"
MARK_HIDE_CLICK = "hide all tracks"
MARK_HIDDEN = "all tracks hidden"
MARK_REPLOT_CLICK = "show all tracks again"
MARK_REPLOT_SHOWN = "all tracks shown again"

LOAD = "LoadTrackFiles.load_async"
LOAD_PARSE = "LoadTrackFiles._parse"
LOAD_PUBLISH = "LoadTrackFiles._publish"
READ_FILE = "FeathersParser._read"
BUILD_DATASET = "FeathersParser._create_tracks"
ADD_VIDEOS = "VideoRepository.add_all"
ADD_TRACKS = "TrackRepository.add_all"
TRACKS_METADATA = "observer:TracksMetadata.notify_tracks"
UPDATE_IMAGE = "observer:TrackImageUpdater.notify_layers"
FILTER_DATA = "FilterByClassification.get_data"
RENDER_LAYER = "PlotterPrototype.plot"
COMPOSE_LAYERS = "PilImage.add"
UPDATE_IMAGE_CALL = "TrackImageUpdater.update_image"
CREATE_EVENTS = "CreateEvents.__call__"
ENCODE_IMAGE = "encode.to_data_url"
"""Encoding of versions sending PIL images to NiceGUI, which encodes them as PNG."""
ENCODE_IMAGE_WITH_NICEGUI = "encode.pil_to_base64"

ACTION_TRACKS_INTERSECTING = "tracks: intersecting sections"
ACTION_TRACKS_NOT_INTERSECTING = "tracks: not intersecting sections"
ACTION_TRACKS_ASSIGNED = "tracks: assigned to flows"
ACTION_TRACKS_NOT_ASSIGNED = "tracks: not assigned to flows"
ACTION_POINTS_ALL = "start and end points: all"
ACTION_POINTS_INTERSECTING = "start and end points: intersecting sections"
ACTION_POINTS_NOT_INTERSECTING = "start and end points: not intersecting sections"
ACTION_POINTS_ASSIGNED = "start and end points: assigned to flows"
ACTION_POINTS_NOT_ASSIGNED = "start and end points: not assigned to flows"
"""Bounding boxes of the current frame. They are shown after applying the date
filter, without it the current frame shows no detections."""
ACTION_BOUNDING_BOXES = "bounding boxes"
ACTION_DATE_FILTER_APPLY = "date filter: apply"
ACTION_DATE_FILTER_NEXT = "date filter: next window"

"""Actions showing a further layer, in the order the scenario performs them."""
LAYER_ACTIONS = (
    ACTION_TRACKS_INTERSECTING,
    ACTION_TRACKS_NOT_INTERSECTING,
    ACTION_TRACKS_ASSIGNED,
    ACTION_TRACKS_NOT_ASSIGNED,
    ACTION_POINTS_ALL,
    ACTION_POINTS_INTERSECTING,
    ACTION_POINTS_NOT_INTERSECTING,
    ACTION_POINTS_ASSIGNED,
    ACTION_POINTS_NOT_ASSIGNED,
)
"""Further layers and the date filter, measured after the first plot of all tracks.
Each is measured from clicking it until the browser shows the changed image."""
ACTIONS = (
    *LAYER_ACTIONS,
    ACTION_BOUNDING_BOXES,
    ACTION_DATE_FILTER_APPLY,
    ACTION_DATE_FILTER_NEXT,
)


def action_click(action: str) -> str:
    """Mark of clicking an action."""
    return f"{action}: click"


def action_shown(action: str) -> str:
    """Mark of the browser showing the image changed by an action."""
    return f"{action}: shown"


MATPLOTLIB = "matplotlib"
OPENCV = "opencv"
BACKENDS = (MATPLOTLIB, OPENCV)

"""Steps preparing the data and rendering the track layer, per plot backend."""
PREPARE_DATA = {
    MATPLOTLIB: "plot_track_lines",
    OPENCV: "TrackGeometrySceneBuilder.build",
}
RENDER = {
    MATPLOTLIB: "FigureCanvasAgg.draw",
    OPENCV: "OpenCvRenderer.render",
}

MILLISECONDS = 1000

LOAD_STEPS = (
    "load: read files",
    "load: build dataset",
    "load: worker thread total",
    "load: add videos",
    "load: add tracks to repository",
    "load: tracks metadata observer",
    "load: event loop total (UI blocked)",
    "load: total",
)


@dataclass(frozen=True)
class Span:
    """A timed step inside the application, in seconds."""

    name: str
    start: float
    duration: float
    thread: str = MAIN_THREAD
    rows: Optional[int] = None

    @property
    def end(self) -> float:
        return self.start + self.duration


@dataclass(frozen=True)
class Run:
    """Everything recorded during one run of the benchmark scenario."""

    backend: str
    files: int
    round: int
    spans: tuple[Span, ...]
    marks: Mapping[str, float]


@dataclass(frozen=True)
class Measurement:
    """Times of one run in milliseconds, NaN where a step was not recorded."""

    backend: str
    files: int
    round: int
    detections: Optional[int]
    overall: dict[str, float] = field(default_factory=dict)
    steps: dict[str, float] = field(default_factory=dict)


def load_run(directory: Path) -> Run:
    """Load a run from the files written into its directory."""
    run = json.loads((directory / RUN_FILE).read_text())
    spans = tuple(
        Span(
            name=entry["name"],
            start=entry["start"],
            duration=entry["duration"],
            thread=entry.get("thread", MAIN_THREAD),
            rows=entry.get("rows"),
        )
        for entry in _read_lines(directory / SPANS_FILE)
    )
    marks = {
        entry["name"]: entry["time"] for entry in _read_lines(directory / MARKS_FILE)
    }
    return Run(run["backend"], run["files"], run["round"], spans, marks)


def _read_lines(file: Path) -> list[dict]:
    if not file.exists():
        return []
    return [json.loads(line) for line in file.read_text().splitlines() if line]


def measure(run: Run) -> Measurement:
    """Derive the overall times and the time of each processing step of a run."""
    load = _sum(_named(run.spans, LOAD))
    first_plot = _between(run.marks, MARK_PLOT_CLICK, MARK_PLOT_SHOWN)
    overall = {
        "load": load,
        "first plot": first_plot,
        "load and first plot": load + first_plot,
        "cached re-display": _between(run.marks, MARK_REPLOT_CLICK, MARK_REPLOT_SHOWN),
    }
    steps = {**_load_steps(run.spans), **_plot_steps(run)}
    steps.update(_cached_steps(run))
    steps["flow highlighting: create events"] = _outermost(
        _named(run.spans, CREATE_EVENTS)
    )
    for action in ACTIONS:
        steps.update(_action_steps(run, action))
    return Measurement(
        backend=run.backend,
        files=run.files,
        round=run.round,
        detections=_plotted_detections(run),
        overall=overall,
        steps=steps,
    )


def _load_steps(spans: Iterable[Span]) -> dict[str, float]:
    loads = _named(spans, LOAD)
    if not loads:
        return dict.fromkeys(LOAD_STEPS, math.nan)
    window = _window(
        spans, min(span.start for span in loads), max(s.end for s in loads)
    )
    return {
        "load: read files": _wall_clock(_named(window, READ_FILE)),
        "load: build dataset": _sum(_named(window, BUILD_DATASET)),
        "load: worker thread total": _sum(_named(window, LOAD_PARSE)),
        "load: add videos": _sum(_named(window, ADD_VIDEOS)),
        "load: add tracks to repository": _sum(_named(window, ADD_TRACKS)),
        "load: tracks metadata observer": _sum(_named(window, TRACKS_METADATA)),
        "load: event loop total (UI blocked)": _sum(_named(window, LOAD_PUBLISH)),
        "load: total": _sum(loads),
    }


class _ActionWindow(NamedTuple):
    """Spans starting between clicking an action and the browser showing its
    result, with the times of both marks (NaN if not recorded)."""

    click: float
    shown: float
    spans: list[Span]


def _action_window(run: Run, click_mark: str, shown_mark: str) -> _ActionWindow:
    click = run.marks.get(click_mark, math.nan)
    shown = run.marks.get(shown_mark, math.nan)
    return _ActionWindow(click, shown, _window(run.spans, click, shown))


def _plot_steps(run: Run) -> dict[str, float]:
    click, shown, window = _action_window(run, MARK_PLOT_CLICK, MARK_PLOT_SHOWN)
    updates = _named(window, UPDATE_IMAGE)
    update = updates[0] if updates else None

    def first(name: str) -> float:
        return _first(_named(window, name))

    return {
        "plot: click to server": (
            (update.start - click) * MILLISECONDS if update else math.nan
        ),
        "plot: filter data": first(FILTER_DATA),
        "plot: prepare data": first(PREPARE_DATA.get(run.backend, "")),
        "plot: render": first(RENDER.get(run.backend, "")),
        "plot: render layer total": first(RENDER_LAYER),
        "plot: compose layers": first(COMPOSE_LAYERS),
        "plot: encode image": _first(
            _named(window, ENCODE_IMAGE) or _named(window, ENCODE_IMAGE_WITH_NICEGUI)
        ),
        "plot: server total": update.duration * MILLISECONDS if update else math.nan,
        "plot: delivery to browser": (
            (shown - update.end) * MILLISECONDS if update else math.nan
        ),
        "plot: click to visible": _between(run.marks, MARK_PLOT_CLICK, MARK_PLOT_SHOWN),
    }


def _cached_steps(run: Run) -> dict[str, float]:
    window = _action_window(run, MARK_REPLOT_CLICK, MARK_REPLOT_SHOWN).spans
    updates = _named(window, UPDATE_IMAGE)
    return {
        "cached: server total": _first(updates),
        "cached: click to visible": _between(
            run.marks, MARK_REPLOT_CLICK, MARK_REPLOT_SHOWN
        ),
    }


def _action_steps(run: Run, action: str) -> dict[str, float]:
    """Times of an action, which may update the image more than once."""
    click, shown, window = _action_window(
        run, action_click(action), action_shown(action)
    )
    # An update requested synchronously during another update is nested in it.
    updates = _outer(_named(window, UPDATE_IMAGE_CALL))
    encodings = _named(window, ENCODE_IMAGE) or _named(
        window, ENCODE_IMAGE_WITH_NICEGUI
    )
    return {
        f"{action}: click to visible": _between(
            run.marks, action_click(action), action_shown(action)
        ),
        f"{action}: click to server": (
            (min(span.start for span in updates) - click) * MILLISECONDS
            if updates
            else math.nan
        ),
        f"{action}: server total": _sum(updates),
        f"{action}: render layers": _sum(_named(window, RENDER_LAYER)),
        f"{action}: encode image": _sum(encodings),
        f"{action}: delivery to browser": (
            (shown - max(span.end for span in updates)) * MILLISECONDS
            if updates
            else math.nan
        ),
    }


def _plotted_detections(run: Run) -> Optional[int]:
    window = _action_window(run, MARK_PLOT_CLICK, MARK_PLOT_SHOWN).spans
    filtered = _named(window, FILTER_DATA)
    return filtered[0].rows if filtered else None


def _named(spans: Iterable[Span], name: str) -> list[Span]:
    return [span for span in spans if span.name == name]


def _window(spans: Iterable[Span], start: float, end: float) -> list[Span]:
    """Spans starting within the given period, in order of their start."""
    return sorted(
        (span for span in spans if start <= span.start <= end),
        key=lambda span: span.start,
    )


def _outer(spans: Iterable[Span]) -> list[Span]:
    """Spans not nested in another span of the same thread, in order of their
    start. The time of a nested span is already part of the span around it."""
    outer: list[Span] = []
    for span in sorted(spans, key=lambda span: (span.start, -span.duration)):
        if not any(
            other.thread == span.thread and span.end <= other.end for other in outer
        ):
            outer.append(span)
    return outer


def _sum(spans: list[Span]) -> float:
    if not spans:
        return math.nan
    return sum(span.duration for span in spans) * MILLISECONDS


def _first(spans: list[Span]) -> float:
    return spans[0].duration * MILLISECONDS if spans else math.nan


def _outermost(spans: list[Span]) -> float:
    """Duration of the outermost of nested calls, which takes the longest."""
    return max(span.duration for span in spans) * MILLISECONDS if spans else math.nan


def _wall_clock(spans: list[Span]) -> float:
    """Time from the first start to the last end, for steps running in parallel."""
    if not spans:
        return math.nan
    start = min(span.start for span in spans)
    end = max(span.end for span in spans)
    return (end - start) * MILLISECONDS


def _between(marks: Mapping[str, float], start: str, end: str) -> float:
    if start not in marks or end not in marks:
        return math.nan
    return (marks[end] - marks[start]) * MILLISECONDS
