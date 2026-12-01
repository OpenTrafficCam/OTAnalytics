"""Record how long the steps from loading track files to plotting them take.

`install` wraps the methods of the processing steps and every observer notified by
a `Subject`. Each call is written as one JSON line to the spans file, with name,
start, duration, nesting depth and thread. `analysis` derives the processing steps
from these spans. The wrapped methods keep their behavior.
"""

import functools
import inspect
import json
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import IO, Any, Optional

NameOf = Callable[[tuple], str]


class SpanRecorder:
    """Writes the timed calls to a file, one JSON object per line."""

    def __init__(self, file: Path) -> None:
        self._output: IO[str] = file.open("w", buffering=1)
        self._local = threading.local()
        self._lock = threading.Lock()

    def timed(self, name_of: NameOf) -> Callable[[Callable], Callable]:
        """Decorate a function to record each of its calls."""

        def decorate(function: Callable) -> Callable:
            if inspect.iscoroutinefunction(function):
                return self._timed_coroutine(function, name_of)
            return self._timed_function(function, name_of)

        return decorate

    def _timed_function(self, function: Callable, name_of: NameOf) -> Callable:
        @functools.wraps(function)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            name = name_of(args)
            depth = getattr(self._local, "depth", 0)
            self._local.depth = depth + 1
            start = time.perf_counter()
            result: Any = None
            try:
                result = function(*args, **kwargs)
                return result
            finally:
                self._local.depth = depth
                self._write(name, start, time.perf_counter() - start, depth, result)

        return wrapper

    def _timed_coroutine(self, function: Callable, name_of: NameOf) -> Callable:
        @functools.wraps(function)
        async def wrapper(*args: Any, **kwargs: Any) -> Any:
            start = time.perf_counter()
            try:
                return await function(*args, **kwargs)
            finally:
                # Coroutines interleave on the event loop, so they have no depth.
                self._write(name_of(args), start, time.perf_counter() - start, -1)

        return wrapper

    def _write(
        self,
        name: str,
        start: float,
        duration: float,
        depth: int,
        result: Any = None,
    ) -> None:
        span: dict[str, Any] = {
            "name": name,
            "start": start,
            "duration": duration,
            "depth": depth,
            "thread": threading.current_thread().name,
        }
        if (rows := _rows(result)) is not None:
            span["rows"] = rows
        line = json.dumps(span) + "\n"
        with self._lock:
            self._output.write(line)


def _rows(value: Any) -> Optional[int]:
    """Number of rows of a returned DataFrame, e.g. the detections to plot."""
    try:
        import polars

        if isinstance(value, polars.DataFrame):
            return value.height
    except ImportError:
        pass
    return None


def install(spans_file: Path) -> SpanRecorder:
    """Record the processing steps of loading and plotting tracks into the file."""
    recorder = SpanRecorder(spans_file)
    _time_observers(recorder)
    _time_loading(recorder)
    _time_plotting(recorder)
    _time_matplotlib(recorder)
    _time_array_backends(recorder)
    _time_image_delivery(recorder)
    return recorder


def _patch(
    recorder: SpanRecorder,
    owner: Any,
    method: str,
    label: Optional[str] = None,
    detail: Optional[Callable[[Any], str]] = None,
) -> None:
    """Replace a method or function of a class or module by its timed version."""
    if not hasattr(owner, method):
        return
    original = inspect.getattr_static(owner, method)
    name = label or f"{getattr(owner, '__name__', owner)}.{method}"

    def name_of(args: tuple) -> str:
        if detail and args:
            try:
                return f"{name}[{detail(args[0])}]"
            except Exception:
                return name
        return name

    if isinstance(original, (staticmethod, classmethod)):
        wrapper = type(original)(recorder.timed(name_of)(original.__func__))
        setattr(owner, method, wrapper)
    else:
        setattr(owner, method, recorder.timed(name_of)(getattr(owner, method)))


def _time_observers(recorder: SpanRecorder) -> None:
    from OTAnalytics.domain import observer

    def notify(self: Any, value: Any) -> None:
        for notify_observer in self._observers:
            name = f"observer:{_observer_name(notify_observer)}"
            recorder.timed(_fixed(name))(notify_observer)(value)

    observer.Subject.notify = notify  # type: ignore[method-assign]


def _fixed(name: str) -> NameOf:
    """Name every call alike."""

    def name_of(_: tuple) -> str:
        return name

    return name_of


def _observer_name(observer: Any) -> str:
    owner = getattr(observer, "__self__", None)
    function = getattr(observer, "__func__", observer)
    qualified_name = getattr(function, "__qualname__", repr(function))
    if owner is not None and type(owner).__name__ not in qualified_name:
        return f"{type(owner).__name__}.{getattr(function, '__name__', '')}"
    return qualified_name


def _time_loading(recorder: SpanRecorder) -> None:
    from OTAnalytics.application.parser.track_parser import TrackParser
    from OTAnalytics.application.use_cases.create_events import CreateEvents
    from OTAnalytics.application.use_cases.load_track_files import LoadTrackFiles
    from OTAnalytics.domain.track_repository import TrackRepository
    from OTAnalytics.domain.video import VideoRepository
    from OTAnalytics.plugin_datastore.polars_track_store import PolarsTrackDataset
    from OTAnalytics.plugin_parser import feathers_parser
    from OTAnalytics.plugin_parser.feathers_parser import FeathersParser
    from OTAnalytics.plugin_video_processing.video_reader import PyAvVideoReader

    for method in ("load_async", "_parse", "_publish"):
        _patch(recorder, LoadTrackFiles, method)
    _patch(recorder, TrackParser, "parse_files")
    for method in ("parse", "_parse_files", "_read", "_create_tracks"):
        _patch(recorder, FeathersParser, method)
    _patch(
        recorder, feathers_parser, "concat_track_dataframes", "concat_track_dataframes"
    )
    for method in ("from_dataframe", "merge_all", "add_all"):
        _patch(recorder, PolarsTrackDataset, method)
    _patch(recorder, TrackRepository, "add_all")
    _patch(recorder, VideoRepository, "add_all")
    _patch(recorder, PyAvVideoReader, "get_frame")
    _patch(recorder, CreateEvents, "__call__")


def _time_plotting(recorder: SpanRecorder) -> None:
    from OTAnalytics.application import plotting
    from OTAnalytics.application.state import TrackImageUpdater
    from OTAnalytics.plugin_prototypes.track_visualization import track_viz

    _patch(recorder, TrackImageUpdater, "update_image")
    _patch(recorder, plotting.LayeredPlotter, "plot")
    _patch(
        recorder, plotting.PlottingLayer, "plot", detail=lambda layer: layer.get_name()
    )
    _patch(
        recorder,
        plotting.CachedPlotter,
        "plot",
        detail=lambda plotter: "hit" if plotter._cache is not None else "miss",
    )
    _patch(recorder, plotting.TrackBackgroundPlotter, "plot")
    _patch(recorder, track_viz.PlotterPrototype, "plot")
    for provider in (
        "PolarsTrackProvider",
        "FilterByClassification",
        "FilterByOccurrence",
        "PolarsTracksOffsetProvider",
        "FilterById",
        "FilterByVideo",
        "FilterByFrame",
    ):
        if hasattr(track_viz, provider):
            _patch(recorder, getattr(track_viz, provider), "get_data")
    from OTAnalytics.plugin_prototypes.track_visualization import numpy_image, pil_image

    for image in (pil_image.PilImage, numpy_image.NumpyImage):
        _patch(recorder, image, "add")
        _patch(recorder, image, "as_image")


def _time_matplotlib(recorder: SpanRecorder) -> None:
    from matplotlib.backends.backend_agg import FigureCanvasAgg

    from OTAnalytics.plugin_prototypes.track_visualization import track_viz

    _patch(recorder, track_viz.MatplotlibTrackPlotter, "plot")
    _patch(recorder, track_viz.MatplotlibTrackPlotter, "convert_to_track_image")
    _patch(recorder, track_viz.TrackGeometryPlotter, "plot")
    _patch(recorder, track_viz, "plot_track_lines", "plot_track_lines")
    _patch(recorder, FigureCanvasAgg, "draw", "FigureCanvasAgg.draw")


def _time_array_backends(recorder: SpanRecorder) -> None:
    try:
        from OTAnalytics.plugin_prototypes.track_visualization.backends import (
            array_track_plotter,
            opencv_renderer,
            scene_builder,
        )
    except ImportError:
        return

    _patch(recorder, array_track_plotter.ArrayTrackPlotter, "plot")
    for builder in vars(scene_builder).values():
        if inspect.isclass(builder) and "build" in builder.__dict__:
            _patch(recorder, builder, "build")
    _patch(recorder, opencv_renderer.OpenCvRenderer, "render")


def _time_image_delivery(recorder: SpanRecorder) -> None:
    from OTAnalytics.plugin_ui.nicegui_gui.pages.canvas_and_files_form import (
        canvas_form,
    )

    _patch(recorder, canvas_form.CanvasForm, "update_background")
    _patch(recorder, canvas_form, "to_data_url", "encode.to_data_url")
    from nicegui.elements import image, interactive_image

    _patch(recorder, interactive_image.InteractiveImage, "set_source")
    # Versions of the application encoding PIL images with NiceGUI. NiceGUI 2
    # encodes them with pil_to_base64, NiceGUI 4 writes them with pil_to_tempfile.
    for function_name in ("pil_to_base64", "pil_to_tempfile"):
        original = getattr(image, function_name, None)
        if original is None:
            continue
        timed = recorder.timed(_fixed("encode.pil_to_base64"))(original)
        for module in list(sys.modules.values()):
            name = getattr(module, "__name__", "") or ""
            patched = getattr(module, function_name, None)
            if name.startswith("nicegui") and patched is original:
                setattr(module, function_name, timed)
