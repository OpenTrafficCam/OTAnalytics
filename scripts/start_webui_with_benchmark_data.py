#!/usr/bin/env python3
"""Start the web UI with the OTCamera19 benchmark data and a given plot backend.

Shared launch target of the run configurations 'Start-WebUI (mit Benchmarkdaten)'
and 'Start-WebUI (OpenCV, mit Benchmarkdaten)', which differ in the plot backend
only. The benchmark data lies next to the checkout, like for the other run
configurations using it.

Usage, from the project directory:
    python scripts/start_webui_with_benchmark_data.py [matplotlib|opencv]
"""

import os
import sys

from OTAnalytics.__main__ import main as start_otanalytics
from OTAnalytics.plugin_prototypes.track_visualization.backends.plot_backend import (
    ENV_PLOT_BACKEND,
    PlotBackend,
)

BENCHMARK_CONFIG = (
    "../../../data/OTCamera-Testdaten/OTCamera19_FR20_2023-05-24.otconfig"
)
WEBUI_ARGUMENTS = ["--webui", "--show-svz", "--config", BENCHMARK_CONFIG]


def main(arguments: list[str]) -> None:
    backend = PlotBackend(arguments[0]) if arguments else PlotBackend.MATPLOTLIB
    os.environ[ENV_PLOT_BACKEND] = backend.value
    sys.argv = [sys.argv[0], *WEBUI_ARGUMENTS]
    start_otanalytics()


if __name__ == "__main__":
    main(sys.argv[1:])
