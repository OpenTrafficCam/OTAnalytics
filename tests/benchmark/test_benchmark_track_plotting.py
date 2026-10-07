"""Benchmarks of the track plot backends on 100,000 detections of real data.

Uses the same data and benchmark setup as test_benchmark_otanalytics.py. For each
backend and plotter, three steps are measured separately:

- render: plotting the track layer into a TrackImage of the full video frame size
- encode: composing the layer with the video frame and encoding it as PNG data URL,
  like LayeredPlotter and NiceGUI's interactive_image do
- transfer: size of the encoded image sent to the browser, stored in extra_info
  together with the transfer time it takes on a 100 Mbit/s connection
"""

from pathlib import Path
from typing import Callable, Iterator

import cv2
import pytest
from nicegui.elements.image import pil_to_base64
from PIL import Image
from polars import DataFrame
from pytest_benchmark.fixture import BenchmarkFixture

from OTAnalytics.adapter_visualization.color_provider import (
    DEFAULT_COLOR_PALETTE,
    ColorPaletteProvider,
)
from OTAnalytics.application.state import TrackViewState
from OTAnalytics.domain import track
from OTAnalytics.domain.progress import NoProgressbarBuilder
from OTAnalytics.domain.track import TrackImage
from OTAnalytics.domain.track_repository import TrackRepository
from OTAnalytics.plugin_datastore.polars_track_store import (
    PolarsDataFrameProvider,
    PolarsTrackDataset,
)
from OTAnalytics.plugin_datastore.track_geometry_store.polars_geometry_store import (
    PolarsTrackGeometryDataset,
)
from OTAnalytics.plugin_parser.feathers_parser import FeathersParser
from OTAnalytics.plugin_prototypes.track_visualization.backends.plot_backend import (
    PlotBackend,
    create_track_plotter_factory,
)
from OTAnalytics.plugin_prototypes.track_visualization.track_viz import (
    PilImageFactory,
    PolarsTrackProvider,
    TrackPlotter,
    TrackPlotterFactory,
)
from OTAnalytics.plugin_ui.visualization.visualization import (
    ALPHA_ALL_TRACKS_PLOTTER,
    ALPHA_BOUNDING_BOX,
    ALPHA_HIGHLIGHT_START_END_POINTS,
    LINEWIDTH_BOUNDING_BOX,
    MARKERSIZE_TRACK_POINT,
)

NUMBER_OF_DETECTIONS = 100_000
NICEGUI_IMAGE_FORMAT = "PNG"
BITS_PER_BYTE = 8
CONNECTION_BITS_PER_SECOND = 100_000_000
MARKER_TRACK_POINT = "o"

PlotterBuilder = Callable[
    [TrackPlotterFactory, PolarsDataFrameProvider, ColorPaletteProvider], TrackPlotter
]

PLOTTERS: dict[str, PlotterBuilder] = {
    "lines": lambda factory, data, palette: factory.create_track_geometry_plotter(
        data, palette, alpha=ALPHA_ALL_TRACKS_PLOTTER, enable_legend=True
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


class StaticDataProvider(PolarsDataFrameProvider):
    def __init__(self, data: DataFrame) -> None:
        self._data = data

    def get_data(self) -> DataFrame:
        return self._data


@pytest.fixture(scope="module")
def track_file_15min(test_data_dir: Path) -> Path:
    return Path(test_data_dir / "OTCamera19_FR20_2023-05-24_08-00-00.ottrk")


@pytest.fixture(scope="module")
def video_file_15min(test_data_dir: Path) -> Path:
    return Path(test_data_dir / "OTCamera19_FR20_2023-05-24_08-00-00.mp4")


@pytest.fixture(scope="module")
def detections_100k(track_file_15min: Path) -> DataFrame:
    repository = TrackRepository(
        PolarsTrackDataset.from_list([], PolarsTrackGeometryDataset.from_track_dataset)
    )
    parser = FeathersParser(PolarsTrackGeometryDataset.from_track_dataset)
    repository.add_all(parser.parse(track_file_15min).tracks)
    provider = PolarsTrackProvider(repository, None, NoProgressbarBuilder())  # type: ignore # noqa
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


def encode(background: Image.Image, layer: TrackImage) -> str:
    composed = Image.alpha_composite(background, layer.as_image().convert("RGBA"))
    return pil_to_base64(composed, NICEGUI_IMAGE_FORMAT)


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

    def test_encode_and_transfer(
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
        benchmark.extra_info["transfer_seconds_at_100_mbit"] = (
            payload_bytes * BITS_PER_BYTE / CONNECTION_BITS_PER_SECOND
        )
