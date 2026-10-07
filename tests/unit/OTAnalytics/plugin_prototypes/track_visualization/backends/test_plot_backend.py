import pytest

from OTAnalytics.application.state import TrackViewState
from OTAnalytics.plugin_prototypes.track_visualization.backends.array_track_plotter import (  # noqa
    ArrayTrackPlotterFactory,
)
from OTAnalytics.plugin_prototypes.track_visualization.backends.plot_backend import (
    ENV_PLOT_BACKEND,
    PlotBackend,
    create_track_plotter_factory,
    plot_backend_from_env,
)
from OTAnalytics.plugin_prototypes.track_visualization.track_viz import (
    MatplotlibTrackPlotterFactory,
    PilImageFactory,
)


class TestPlotBackendFromEnv:
    def test_default_without_variable(self) -> None:
        assert plot_backend_from_env(PlotBackend.OPENCV, {}) == PlotBackend.OPENCV

    def test_backend_from_variable(self) -> None:
        environment = {ENV_PLOT_BACKEND: " OpenCV "}

        assert (
            plot_backend_from_env(PlotBackend.MATPLOTLIB, environment)
            == PlotBackend.OPENCV
        )

    def test_unknown_backend(self) -> None:
        with pytest.raises(ValueError, match="matplotlib, opencv"):
            plot_backend_from_env(PlotBackend.MATPLOTLIB, {ENV_PLOT_BACKEND: "vtk"})


class TestCreateTrackPlotterFactory:
    def test_matplotlib(self) -> None:
        factory = create_track_plotter_factory(
            PlotBackend.MATPLOTLIB, PilImageFactory(), TrackViewState()
        )

        assert isinstance(factory, MatplotlibTrackPlotterFactory)

    def test_opencv(self) -> None:
        factory = create_track_plotter_factory(
            PlotBackend.OPENCV, PilImageFactory(), TrackViewState()
        )

        assert isinstance(factory, ArrayTrackPlotterFactory)
