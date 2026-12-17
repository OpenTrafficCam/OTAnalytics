#!/usr/bin/env python3
"""Start the web UI with the OTCamera19 benchmark data.

Launch target of the run configuration 'Start-WebUI (mit Benchmarkdaten)'. The
benchmark data lies next to the checkout, like for the other run configurations
using it.

Usage, from the project directory:
    python scripts/start_webui_with_benchmark_data.py
"""

import sys

from OTAnalytics.__main__ import main as start_otanalytics

BENCHMARK_CONFIG = (
    "../../../data/OTCamera-Testdaten/OTCamera19_FR20_2023-05-24.otconfig"
)
WEBUI_ARGUMENTS = ["--webui", "--show-svz", "--config", BENCHMARK_CONFIG]


def main() -> None:
    sys.argv = [sys.argv[0], *WEBUI_ARGUMENTS]
    start_otanalytics()


if __name__ == "__main__":
    main()
