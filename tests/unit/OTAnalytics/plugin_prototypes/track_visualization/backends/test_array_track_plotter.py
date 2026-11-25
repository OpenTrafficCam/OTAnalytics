from unittest.mock import Mock

import numpy
import pytest
from polars import DataFrame

from OTAnalytics.adapter_visualization.color_provider import ColorPaletteProvider
from OTAnalytics.plugin_datastore.polars_track_store import PolarsDataFrameProvider
from OTAnalytics.plugin_prototypes.track_visualization.backends.array_track_plotter import (  # noqa
    ArrayTrackPlotter,
    ArrayTrackPlotterFactory,
)
from OTAnalytics.plugin_prototypes.track_visualization.backends.opencv_renderer import (
    OpenCvRenderer,
)
from OTAnalytics.plugin_prototypes.track_visualization.backends.scene import (
    RasterRenderer,
    Scene,
    Viewport,
)
from OTAnalytics.plugin_prototypes.track_visualization.backends.scene_builder import (
    SceneBuilder,
)
from OTAnalytics.plugin_prototypes.track_visualization.track_viz import (
    NumpyImageFactory,
    PilImageFactory,
    TrackImageFactory,
)
from tests.unit.OTAnalytics.plugin_prototypes.track_visualization.backends.conftest import (  # noqa
    COLOR_PALETTE,
    detections,
)

WIDTH = 320
HEIGHT = 240


@pytest.fixture
def renderer() -> RasterRenderer:
    return OpenCvRenderer()


class TestArrayTrackPlotter:
    def test_plot_full_image(self) -> None:
        data = DataFrame()
        data_provider = Mock(spec=PolarsDataFrameProvider)
        data_provider.get_data.return_value = data
        scene = Scene()
        scene_builder = Mock(spec=SceneBuilder)
        scene_builder.build.return_value = scene
        palette = Mock(spec=ColorPaletteProvider)
        palette.get_numeric.return_value = COLOR_PALETTE
        rendered = numpy.zeros((2, 3, 4), numpy.uint8)
        renderer = Mock(spec=RasterRenderer)
        renderer.render.return_value = rendered
        image_factory = Mock(spec=TrackImageFactory)
        plotter = ArrayTrackPlotter(
            data_provider, scene_builder, palette, renderer, image_factory
        )

        result = plotter.plot(width=3, height=2)

        scene_builder.build.assert_called_once_with(data, COLOR_PALETTE)
        renderer.render.assert_called_once_with(
            scene, Viewport.full(3, 2), width=3, height=2
        )
        image_factory.create.assert_called_once_with(rendered)
        assert result is image_factory.create.return_value

    @pytest.mark.parametrize("image_factory", [PilImageFactory(), NumpyImageFactory()])
    def test_create_all_plotters(
        self, tracks: DataFrame, image_factory: TrackImageFactory
    ) -> None:
        data_provider = Mock(spec=PolarsDataFrameProvider)
        data_provider.get_data.return_value = tracks.head(5_000)
        palette = Mock(spec=ColorPaletteProvider)
        palette.get_numeric.return_value = COLOR_PALETTE
        factory = ArrayTrackPlotterFactory(OpenCvRenderer(), image_factory)

        plotters = [
            factory.create_track_geometry_plotter(data_provider, palette, 0.5, True),
            factory.create_track_start_end_point_plotter(
                data_provider, palette, 1, False
            ),
            factory.create_track_bounding_box_plotter(data_provider, palette, 0.7, 1.5),
            factory.create_track_point_plotter(data_provider, palette, 0.7, 12, "o"),
            factory.create_track_point_plotter(data_provider, palette, 0.7, 6, "x"),
        ]

        for plotter in plotters:
            image = plotter.plot(width=320, height=240)
            assert (image.width(), image.height()) == (320, 240)
            assert image.as_image().mode == "RGBA"

    def test_plot_tracks_without_legend(self, renderer: RasterRenderer) -> None:
        """The legend is shown outside of the image, never drawn into it."""
        data_provider = Mock(spec=PolarsDataFrameProvider)
        data_provider.get_data.return_value = detections(
            [
                ("1", "car", 10, HEIGHT - 10),
                ("1", "car", 40, HEIGHT - 10),
                ("2", "bicyclist", 10, HEIGHT - 20),
                ("2", "bicyclist", 40, HEIGHT - 20),
            ]
        )
        palette = Mock(spec=ColorPaletteProvider)
        palette.get_numeric.return_value = COLOR_PALETTE
        factory = ArrayTrackPlotterFactory(renderer, NumpyImageFactory())
        plotter = factory.create_track_geometry_plotter(
            data_provider, palette, alpha=1, enable_legend=True
        )

        image = numpy.asarray(plotter.plot(width=WIDTH, height=HEIGHT).as_image())

        rows, columns = numpy.nonzero(image[..., 3])
        assert len(rows) > 0
        assert rows.min() >= HEIGHT - 25
        assert columns.max() <= 45
