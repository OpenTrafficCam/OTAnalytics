"""Start OTAnalytics with the benchmark instrumentation.

Usage: python -m tests.benchmark.detailed.instrumented_app <OTAnalytics arguments>

The recorded spans are written to the file named by ENV_SPANS_FILE. The web UI
listens on the port given by ENV_PORT, so that the benchmark does not interfere
with an instance running on the default port. The plot backend is chosen as usual
with OTA_PLOT_BACKEND.
"""

import os
import runpy
import sys
from pathlib import Path

from tests.benchmark.detailed.instrumentation import install

ENV_SPANS_FILE = "OTA_BENCHMARK_SPANS_FILE"
ENV_PORT = "OTA_BENCHMARK_PORT"


def main() -> None:
    from OTAnalytics.plugin_ui import nicegui_application

    if port := os.environ.get(ENV_PORT):
        nicegui_application.DEFAULT_PORT = int(port)
    install(Path(os.environ[ENV_SPANS_FILE]))
    sys.argv = ["OTAnalytics", *sys.argv[1:]]
    runpy.run_module("OTAnalytics", run_name="__main__")


if __name__ == "__main__":
    main()
