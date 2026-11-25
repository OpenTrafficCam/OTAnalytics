import math

from OTAnalytics.adapter_visualization.color_provider import ColorPaletteProvider
from OTAnalytics.domain.track import TrackImage
from OTAnalytics.plugin_datastore.polars_track_store import PolarsDataFrameProvider
from OTAnalytics.plugin_prototypes.track_visualization.backends.scene import (
    RasterRenderer,
    Symbol,
    Viewport,
    points_to_pixels,
)
from OTAnalytics.plugin_prototypes.track_visualization.backends.scene_builder import (
    BoundingBoxSceneBuilder,
    PointSceneBuilder,
    SceneBuilder,
    TrackGeometrySceneBuilder,
    TrackStartEndPointSceneBuilder,
)
from OTAnalytics.plugin_prototypes.track_visualization.track_viz import (
    DPI,
    LINEWIDTH_TRACK,
    TRACK_END_SYMBOL,
    TRACK_START_SYMBOL,
    TrackImageFactory,
    TrackPlotter,
    TrackPlotterFactory,
)

"""Marker area of the start and end points in points², as passed to matplotlib's
scatter by `TrackStartEndPointPlotter`."""
START_END_MARKER_AREA = 15


class ArrayTrackPlotter(TrackPlotter):
    """Plots a track layer with an array based render backend.

    Args:
        data_provider (PolarsDataFrameProvider): detections to plot.
        scene_builder (SceneBuilder): converts the detections into a scene.
        color_palette_provider (ColorPaletteProvider): RGB color per classification.
        renderer (RasterRenderer): render backend.
        track_image_factory (TrackImageFactory): wraps the rendered array.
    """

    def __init__(
        self,
        data_provider: PolarsDataFrameProvider,
        scene_builder: SceneBuilder,
        color_palette_provider: ColorPaletteProvider,
        renderer: RasterRenderer,
        track_image_factory: TrackImageFactory,
    ) -> None:
        self._data_provider = data_provider
        self._scene_builder = scene_builder
        self._color_palette_provider = color_palette_provider
        self._renderer = renderer
        self._track_image_factory = track_image_factory

    def plot(self, width: int, height: int) -> TrackImage:
        scene = self._scene_builder.build(
            self._data_provider.get_data(), self._color_palette_provider.get_numeric()
        )
        image = self._renderer.render(
            scene, Viewport.full(width, height), width=width, height=height
        )
        return self._track_image_factory.create(image)


class ArrayTrackPlotterFactory(TrackPlotterFactory):
    """Creates track plotters rendering with the given array based backend.

    Sizes given in points, as used by matplotlib, are converted into pixels with the
    resolution of the matplotlib plotters, so that all backends look alike.

    The plotters never draw a legend: the ui shows it outside of the image.
    `enable_legend` is therefore ignored.
    """

    def __init__(
        self, renderer: RasterRenderer, track_image_factory: TrackImageFactory
    ) -> None:
        self._renderer = renderer
        self._track_image_factory = track_image_factory

    def create_track_geometry_plotter(
        self,
        data_provider: PolarsDataFrameProvider,
        color_palette_provider: ColorPaletteProvider,
        alpha: float,
        enable_legend: bool,
    ) -> TrackPlotter:
        return self._create(
            data_provider,
            TrackGeometrySceneBuilder(
                alpha=alpha,
                thickness=points_to_pixels(LINEWIDTH_TRACK, DPI),
            ),
            color_palette_provider,
        )

    def create_track_start_end_point_plotter(
        self,
        data_provider: PolarsDataFrameProvider,
        color_palette_provider: ColorPaletteProvider,
        alpha: float,
        enable_legend: bool,
    ) -> TrackPlotter:
        return self._create(
            data_provider,
            TrackStartEndPointSceneBuilder(
                alpha=alpha,
                size=points_to_pixels(math.sqrt(START_END_MARKER_AREA), DPI),
                start_symbol=Symbol(TRACK_START_SYMBOL),
                end_symbol=Symbol(TRACK_END_SYMBOL),
            ),
            color_palette_provider,
        )

    def create_track_bounding_box_plotter(
        self,
        data_provider: PolarsDataFrameProvider,
        color_palette_provider: ColorPaletteProvider,
        alpha: float,
        linewidth: float,
    ) -> TrackPlotter:
        return self._create(
            data_provider,
            BoundingBoxSceneBuilder(
                alpha=alpha, thickness=points_to_pixels(linewidth, DPI)
            ),
            color_palette_provider,
        )

    def create_track_point_plotter(
        self,
        data_provider: PolarsDataFrameProvider,
        color_palette_provider: ColorPaletteProvider,
        alpha: float,
        markersize: float,
        marker: str,
    ) -> TrackPlotter:
        return self._create(
            data_provider,
            PointSceneBuilder(
                alpha=alpha,
                size=points_to_pixels(markersize, DPI),
                symbol=Symbol(marker),
            ),
            color_palette_provider,
        )

    def _create(
        self,
        data_provider: PolarsDataFrameProvider,
        scene_builder: SceneBuilder,
        color_palette_provider: ColorPaletteProvider,
    ) -> TrackPlotter:
        return ArrayTrackPlotter(
            data_provider,
            scene_builder,
            color_palette_provider,
            self._renderer,
            self._track_image_factory,
        )
