import os
from enum import StrEnum
from typing import Mapping

from OTAnalytics.application.state import TrackViewState
from OTAnalytics.plugin_prototypes.track_visualization.backends.array_track_plotter import (  # noqa
    ArrayTrackPlotterFactory,
)
from OTAnalytics.plugin_prototypes.track_visualization.backends.opencv_renderer import (
    OpenCvRenderer,
)
from OTAnalytics.plugin_prototypes.track_visualization.track_viz import (
    MatplotlibTrackPlotterFactory,
    TrackImageFactory,
    TrackPlotterFactory,
)

"""Environment variable overriding the plot backend set in the application starter.
Mainly intended for tests starting the application as a subprocess."""
ENV_PLOT_BACKEND = "OTA_PLOT_BACKEND"


class PlotBackend(StrEnum):
    """Backends to render the track layers with."""

    MATPLOTLIB = "matplotlib"
    OPENCV = "opencv"


def plot_backend_from_env(
    default: PlotBackend, environment: Mapping[str, str] = os.environ
) -> PlotBackend:
    """Plot backend named by ENV_PLOT_BACKEND, or the given default if not set.

    Raises:
        ValueError: if the environment variable names an unknown backend.
    """
    value = environment.get(ENV_PLOT_BACKEND, "").strip().lower()
    if not value:
        return default
    try:
        return PlotBackend(value)
    except ValueError as cause:
        known = ", ".join(backend.value for backend in PlotBackend)
        raise ValueError(
            f"{ENV_PLOT_BACKEND}={value} is not a plot backend. Use one of: {known}"
        ) from cause


def create_track_plotter_factory(
    backend: PlotBackend,
    track_image_factory: TrackImageFactory,
    track_view_state: TrackViewState,
) -> TrackPlotterFactory:
    """Create the track plotter factory of the given backend."""
    match backend:
        case PlotBackend.MATPLOTLIB:
            return MatplotlibTrackPlotterFactory(track_image_factory, track_view_state)
        case PlotBackend.OPENCV:
            return ArrayTrackPlotterFactory(OpenCvRenderer(), track_image_factory)
    raise ValueError(f"Unknown plot backend {backend}")
