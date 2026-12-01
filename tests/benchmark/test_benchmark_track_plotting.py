"""Benchmarks of the track plot backends on 100,000 detections of real data.

Uses the same data and benchmark setup as test_benchmark_otanalytics.py. For each
backend and plotter, two steps are measured separately:

- render: plotting the track layer into a TrackImage of the full video frame size
- encode: composing the layer with the video frame and encoding it as JPEG data URL,
  like LayeredPlotter and the CanvasForm of the web UI do. Only this encoding is
  timed. The size of the encoded image sent to the browser is stored in extra_info
  together with an estimate of its transfer time on a simulated connection
  (CONNECTION_BITS_PER_SECOND), which is computed, not measured.

The legend is disabled for every plotter, so that all backends render the same
output.

Additionally, rendering the highlighting track layers is measured with all sections
and flows of the otflow file selected, including the filtering of their data:

- Intersecting sections: one layer per section
- Not intersecting sections: one layer per section
- Assigned to flows: one layer per flow
- Not assigned to flows: one layer for all flows

Intersections and road user assignments are computed once beforehand, like the
application caches them after the first plot.

Finally, applying the date filter is measured on the layers the application builds
for the web UI on all tracks of the 15 minute video. Each round moves the date filter
to the next window of the default duration, like applying it in the web UI does, and
plots one of the track or start and end point layers. Thereby, the time includes
invalidating the layer caches, filtering the data and rendering the layer.
"""

from collections.abc import Callable, Iterator
from functools import cached_property
from itertools import cycle
from pathlib import Path

import cv2
import pytest
from PIL import Image
from polars import DataFrame
from pytest_benchmark.fixture import BenchmarkFixture

from OTAnalytics.adapter_visualization.color_provider import (
    DEFAULT_COLOR_PALETTE,
    ColorPaletteProvider,
)
from OTAnalytics.application.plotting import PlottingLayer
from OTAnalytics.application.run_configuration import RunConfiguration
from OTAnalytics.application.state import FlowState, TrackViewState
from OTAnalytics.application.use_cases.filter_visualization import DEFAULT_DURATION
from OTAnalytics.application.use_cases.highlight_intersections import (
    TracksAssignedToGivenFlows,
    TracksIntersectingGivenSections,
    TracksNotIntersectingSelection,
)
from OTAnalytics.application.use_cases.section_repository import GetSectionsById
from OTAnalytics.domain import track
from OTAnalytics.domain.date import DateRange
from OTAnalytics.domain.flow import FlowId
from OTAnalytics.domain.progress import NoProgressbarBuilder
from OTAnalytics.domain.section import SectionId
from OTAnalytics.domain.track import TrackImage
from OTAnalytics.plugin_cli.cli_application import OtAnalyticsCliApplicationStarter
from OTAnalytics.plugin_datastore.polars_track_store import PolarsDataFrameProvider
from OTAnalytics.plugin_parser.otvision_parser import OtFlowParser
from OTAnalytics.plugin_prototypes.track_visualization.backends.plot_backend import (
    PlotBackend,
    create_track_plotter_factory,
)
from OTAnalytics.plugin_prototypes.track_visualization.track_viz import (
    FilterById,
    PilImageFactory,
    PolarsTrackProvider,
    TrackPlotter,
    TrackPlotterFactory,
)
from OTAnalytics.plugin_ui.nicegui_gui.nicegui.image_encoding import to_data_url
from OTAnalytics.plugin_ui.visualization.visualization import (
    ALL,
    ALPHA_ALL_TRACKS_PLOTTER,
    ALPHA_BOUNDING_BOX,
    ALPHA_HIGHLIGHT_START_END_POINTS,
    ALPHA_HIGHLIGHT_TRACKS,
    ASSIGNED_TO_FLOWS,
    INTERSECTING_SECTIONS,
    LINEWIDTH_BOUNDING_BOX,
    MARKERSIZE_TRACK_POINT,
    NOT_ASSIGNED_TO_FLOWS,
    NOT_INTERSECTING_SECTIONS,
    TracksNotAssignedToSelection,
)
from tests.benchmark import otcamera19
from tests.utils.builders.run_configuration import create_run_config

NUMBER_OF_DETECTIONS = 100_000
BITS_PER_BYTE = 8
BITS_PER_MEGABIT = 1_000_000
CONNECTION_BITS_PER_SECOND = 100 * BITS_PER_MEGABIT
TRANSFER_SECONDS_KEY = (
    f"estimated_transfer_seconds_at_{CONNECTION_BITS_PER_SECOND // BITS_PER_MEGABIT}"
    "_mbit"
)
MARKER_TRACK_POINT = "o"
SHOW_TRACKS = "Show tracks"
SHOW_START_END_POINTS = "Show start and end points"
DATE_FILTERED_LAYERS = [
    (group, layer)
    for group in [SHOW_TRACKS, SHOW_START_END_POINTS]
    for layer in [
        ALL,
        INTERSECTING_SECTIONS,
        NOT_INTERSECTING_SECTIONS,
        ASSIGNED_TO_FLOWS,
        NOT_ASSIGNED_TO_FLOWS,
    ]
]

PlotterBuilder = Callable[
    [TrackPlotterFactory, PolarsDataFrameProvider, ColorPaletteProvider], TrackPlotter
]

PLOTTERS: dict[str, PlotterBuilder] = {
    "lines": lambda factory, data, palette: factory.create_track_geometry_plotter(
        data, palette, alpha=ALPHA_ALL_TRACKS_PLOTTER, enable_legend=False
    ),
    "start_end_points": lambda factory, data, palette: (
        factory.create_track_start_end_point_plotter(
            data, palette, alpha=ALPHA_HIGHLIGHT_START_END_POINTS, enable_legend=False
        )
    ),
    "points": lambda factory, data, palette: factory.create_track_point_plotter(
        data,
        palette,
        alpha=ALPHA_BOUNDING_BOX,
        markersize=MARKERSIZE_TRACK_POINT,
        marker=MARKER_TRACK_POINT,
    ),
    "bounding_boxes": lambda factory, data, palette: (
        factory.create_track_bounding_box_plotter(
            data, palette, alpha=ALPHA_BOUNDING_BOX, linewidth=LINEWIDTH_BOUNDING_BOX
        )
    ),
}

LayerBuilder = Callable[
    [OtAnalyticsCliApplicationStarter, PolarsDataFrameProvider],
    list[PolarsDataFrameProvider],
]


def _selected_sections(application: OtAnalyticsCliApplicationStarter) -> set[SectionId]:
    return {section.id for section in application.section_repository.get_all()}


def _selected_flows(application: OtAnalyticsCliApplicationStarter) -> list[FlowId]:
    return [flow.id for flow in application.flow_repository.get_all()]


def _tracks_intersecting(
    application: OtAnalyticsCliApplicationStarter, sections: set[SectionId]
) -> TracksIntersectingGivenSections:
    return TracksIntersectingGivenSections(
        sections,
        application.tracks_intersecting_sections,
        GetSectionsById(application.section_repository),
        application.intersection_repository,
    )


def _tracks_assigned_to(
    application: OtAnalyticsCliApplicationStarter, flows: list[FlowId]
) -> TracksAssignedToGivenFlows:
    return TracksAssignedToGivenFlows(
        application.get_all_assignments,
        flows,
        track_id_set_factory=application.track_id_set_factory,
    )


def _intersecting_sections(
    application: OtAnalyticsCliApplicationStarter, data: PolarsDataFrameProvider
) -> list[PolarsDataFrameProvider]:
    return [
        FilterById(data, _tracks_intersecting(application, {section}))
        for section in _selected_sections(application)
    ]


def _not_intersecting_sections(
    application: OtAnalyticsCliApplicationStarter, data: PolarsDataFrameProvider
) -> list[PolarsDataFrameProvider]:
    return [
        FilterById(
            data,
            TracksNotIntersectingSelection(
                _tracks_intersecting(application, {section}),
                application.track_repository,
            ),
        )
        for section in _selected_sections(application)
    ]


def _assigned_to_flows(
    application: OtAnalyticsCliApplicationStarter, data: PolarsDataFrameProvider
) -> list[PolarsDataFrameProvider]:
    return [
        FilterById(data, _tracks_assigned_to(application, [flow]))
        for flow in _selected_flows(application)
    ]


def _not_assigned_to_flows(
    application: OtAnalyticsCliApplicationStarter, data: PolarsDataFrameProvider
) -> list[PolarsDataFrameProvider]:
    flow_state = FlowState()
    flow_state.selected_flows.set(_selected_flows(application))
    return [
        TracksNotAssignedToSelection(
            data,
            application.get_all_assignments,
            flow_state,
            application.track_repository,
            application.track_id_set_factory,
        )
    ]


LAYERS: dict[str, LayerBuilder] = {
    INTERSECTING_SECTIONS: _intersecting_sections,
    NOT_INTERSECTING_SECTIONS: _not_intersecting_sections,
    ASSIGNED_TO_FLOWS: _assigned_to_flows,
    NOT_ASSIGNED_TO_FLOWS: _not_assigned_to_flows,
}


class BackendApplicationStarter(OtAnalyticsCliApplicationStarter):
    def __init__(self, run_config: RunConfiguration, backend: PlotBackend) -> None:
        super().__init__(run_config)
        self._backend = backend

    @cached_property
    def plot_backend(self) -> PlotBackend:
        return self._backend


def _date_filter_windows() -> Iterator[DateRange]:
    window_count = int(otcamera19.VIDEO_DURATION / DEFAULT_DURATION)
    return cycle(
        DateRange(
            start_date=otcamera19.VIDEO_START + index * DEFAULT_DURATION,
            end_date=otcamera19.VIDEO_START + (index + 1) * DEFAULT_DURATION,
        )
        for index in range(window_count)
    )


def _create_run_config(
    track_file: Path, otflow_file: Path, save_dir: Path
) -> RunConfiguration:
    return create_run_config(
        track_files=[str(track_file)],
        otflow_file=str(otflow_file),
        save_dir=str(save_dir),
    )


def _load_data(
    application: OtAnalyticsCliApplicationStarter, track_file: Path, otflow_file: Path
) -> None:
    # Loads the videos too, which the date filter needs to find the frames to show.
    application.load_track_files.load([track_file])
    sections, flows = OtFlowParser().parse(otflow_file)
    application.section_repository.add_all(sections)
    application.flow_repository.add_all(flows)
    _tracks_intersecting(application, _selected_sections(application)).get_ids()
    application.get_all_assignments.get_as_list()


class StaticDataProvider(PolarsDataFrameProvider):
    def __init__(self, data: DataFrame) -> None:
        self._data = data

    def get_data(self) -> DataFrame:
        return self._data


@pytest.fixture(scope="module")
def track_file_15min(test_data_dir: Path) -> Path:
    (track_file,) = otcamera19.track_files(
        test_data_dir, otcamera19.file_count(otcamera19.VIDEO_DURATION)
    )
    return track_file


@pytest.fixture(scope="module")
def video_file_15min(test_data_dir: Path) -> Path:
    return otcamera19.video_file(test_data_dir)


@pytest.fixture(scope="module")
def otflow_file(test_data_dir: Path) -> Path:
    return otcamera19.otflow_file(test_data_dir)


@pytest.fixture(scope="module")
def application(
    track_file_15min: Path, otflow_file: Path, test_data_tmp_dir: Path
) -> OtAnalyticsCliApplicationStarter:
    application = OtAnalyticsCliApplicationStarter(
        _create_run_config(track_file_15min, otflow_file, test_data_tmp_dir)
    )
    _load_data(application, track_file_15min, otflow_file)
    return application


@pytest.fixture(scope="module")
def detections_100k(application: OtAnalyticsCliApplicationStarter) -> DataFrame:
    provider = PolarsTrackProvider(
        application.track_repository,
        None,  # type: ignore[arg-type]
        NoProgressbarBuilder(),
    )
    return provider.get_data().head(NUMBER_OF_DETECTIONS)


@pytest.fixture(scope="module")
def background(video_file_15min: Path) -> Image.Image:
    capture = cv2.VideoCapture(str(video_file_15min))
    _, frame = capture.read()
    capture.release()
    return Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)).convert("RGBA")


@pytest.fixture(scope="module")
def color_palette_provider(detections_100k: DataFrame) -> ColorPaletteProvider:
    provider = ColorPaletteProvider(DEFAULT_COLOR_PALETTE)
    classifications = detections_100k.get_column(track.TRACK_CLASSIFICATION).unique()
    provider.update(frozenset(classifications.to_list()))
    return provider


@pytest.fixture(scope="module", params=list(PlotBackend), ids=lambda b: b.value)
def track_plotter_factory(
    request: pytest.FixtureRequest,
) -> Iterator[TrackPlotterFactory]:
    yield create_track_plotter_factory(
        request.param, PilImageFactory(), TrackViewState()
    )


@pytest.fixture(params=list(PLOTTERS), ids=str)
def track_plotter(
    request: pytest.FixtureRequest,
    track_plotter_factory: TrackPlotterFactory,
    detections_100k: DataFrame,
    color_palette_provider: ColorPaletteProvider,
) -> TrackPlotter:
    return PLOTTERS[request.param](
        track_plotter_factory,
        StaticDataProvider(detections_100k),
        color_palette_provider,
    )


@pytest.fixture(params=list(LAYERS), ids=str)
def layer_plotters(
    request: pytest.FixtureRequest,
    track_plotter_factory: TrackPlotterFactory,
    application: OtAnalyticsCliApplicationStarter,
    detections_100k: DataFrame,
    color_palette_provider: ColorPaletteProvider,
) -> list[TrackPlotter]:
    return [
        track_plotter_factory.create_track_geometry_plotter(
            data,
            color_palette_provider,
            alpha=ALPHA_HIGHLIGHT_TRACKS,
            enable_legend=False,
        )
        for data in LAYERS[request.param](
            application, StaticDataProvider(detections_100k)
        )
    ]


@pytest.fixture(scope="module", params=list(PlotBackend), ids=lambda b: b.value)
def date_filter_application(
    request: pytest.FixtureRequest,
    track_file_15min: Path,
    otflow_file: Path,
    test_data_tmp_dir: Path,
    background: Image.Image,
) -> BackendApplicationStarter:
    application = BackendApplicationStarter(
        _create_run_config(track_file_15min, otflow_file, test_data_tmp_dir),
        request.param,
    )
    application.layers
    application.track_view_state.view_width.set(background.width)
    application.track_view_state.view_height.set(background.height)
    # Load the data after building the layers, like the web UI does, to notify the
    # section and flow layers about the sections and flows.
    _load_data(application, track_file_15min, otflow_file)
    application.section_state.selected_sections.set(
        list(_selected_sections(application))
    )
    application.flow_state.selected_flows.set(_selected_flows(application))
    return application


@pytest.fixture(params=DATE_FILTERED_LAYERS, ids=lambda layer: "-".join(layer))
def date_filtered_layer(
    request: pytest.FixtureRequest, date_filter_application: BackendApplicationStarter
) -> Iterator[PlottingLayer]:
    group_name, layer_name = request.param
    layer_groups, _ = date_filter_application.layers
    group = next(group for group in layer_groups if group.name == group_name)
    layer = next(layer for layer in group.layers if layer.get_name() == layer_name)
    assert isinstance(layer, PlottingLayer)
    layer.set_enabled(True)
    yield layer
    layer.set_enabled(False)


def plot_layers(
    plotters: list[TrackPlotter], width: int, height: int
) -> list[TrackImage]:
    return [plotter.plot(width, height) for plotter in plotters]


def encode(background: Image.Image, layer: TrackImage) -> str:
    composed = Image.alpha_composite(background, layer.as_image().convert("RGBA"))
    return to_data_url(composed)


class TestBenchmarkTrackPlotting:
    ROUNDS = 5
    ITERATIONS = 1
    WARMUP_ROUNDS = 1

    def test_render(
        self,
        benchmark: BenchmarkFixture,
        track_plotter: TrackPlotter,
        background: Image.Image,
    ) -> None:
        benchmark.pedantic(
            track_plotter.plot,
            args=(background.width, background.height),
            rounds=self.ROUNDS,
            iterations=self.ITERATIONS,
            warmup_rounds=self.WARMUP_ROUNDS,
        )

    def test_render_highlight_layer(
        self,
        benchmark: BenchmarkFixture,
        layer_plotters: list[TrackPlotter],
        background: Image.Image,
    ) -> None:
        benchmark.extra_info["layers"] = len(layer_plotters)
        benchmark.pedantic(
            plot_layers,
            args=(layer_plotters, background.width, background.height),
            rounds=self.ROUNDS,
            iterations=self.ITERATIONS,
            warmup_rounds=self.WARMUP_ROUNDS,
        )

    def test_apply_date_filter(
        self,
        benchmark: BenchmarkFixture,
        date_filter_application: BackendApplicationStarter,
        date_filtered_layer: PlottingLayer,
    ) -> None:
        filter_element = date_filter_application.track_view_state.filter_element
        date_ranges = _date_filter_windows()

        def apply_date_filter_and_plot() -> TrackImage | None:
            # Same as OTAnalyticsApplication.update_date_range_tracks_filter
            filter_element.set(filter_element.get().derive_date(next(date_ranges)))
            return date_filtered_layer.plot()

        benchmark.extra_info["date_filter_seconds"] = DEFAULT_DURATION.total_seconds()
        image = benchmark.pedantic(
            apply_date_filter_and_plot,
            rounds=self.ROUNDS,
            iterations=self.ITERATIONS,
            warmup_rounds=self.WARMUP_ROUNDS,
        )

        assert image is not None
        assert image.as_image().convert("RGBA").getchannel("A").getbbox() is not None

    def test_encode_jpeg_data_url(
        self,
        benchmark: BenchmarkFixture,
        track_plotter: TrackPlotter,
        background: Image.Image,
    ) -> None:
        layer = track_plotter.plot(background.width, background.height)

        payload = benchmark.pedantic(
            encode,
            args=(background, layer),
            rounds=self.ROUNDS,
            iterations=self.ITERATIONS,
            warmup_rounds=self.WARMUP_ROUNDS,
        )

        payload_bytes = len(payload.encode())
        benchmark.extra_info["payload_bytes"] = payload_bytes
        benchmark.extra_info[TRANSFER_SECONDS_KEY] = (
            payload_bytes * BITS_PER_BYTE / CONNECTION_BITS_PER_SECOND
        )
