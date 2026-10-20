"""Benchmark loading track files and plotting all their tracks in the web UI.

Runs the scenario of `scenario` for each plot backend and number of track files,
evaluates the runs with `analysis` and writes a Markdown report with

1. the overall times: loading, first plot and both together, and
2. the time of each processing step,

for every backend and number of track files, plus the speedup compared to
matplotlib.

Usage:
    python -m tests.benchmark.detailed.run_benchmark [--backends ...] [--files ...]
        [--rounds N] [--output DIRECTORY]
    python -m tests.benchmark.detailed.run_benchmark --report-only DIRECTORY
"""

import argparse
import math
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional, Sequence

from tests.benchmark.detailed.analysis import (
    BACKENDS,
    RUN_FILE,
    Measurement,
    load_run,
    measure,
)
from tests.benchmark.detailed.report import render_report
from tests.benchmark.detailed.scenario import REPOSITORY, Scenario, run_scenario

DATA_DIRECTORY = REPOSITORY / "tests" / "data"
TRACK_FILES = [
    DATA_DIRECTORY / f"OTCamera19_FR20_2023-05-24_{time}-00.ottrk"
    for time in (
        "08-00",
        "08-15",
        "08-30",
        "08-45",
        "09-00",
        "09-15",
        "09-30",
        "09-45",
    )
]
VIDEO_FILE = DATA_DIRECTORY / "OTCamera19_FR20_2023-05-24_08-00-00.mp4"
FILE_COUNTS = (1, 2, 4, 8)
DEFAULT_ROUNDS = 2
RESULTS_DIRECTORY = Path(__file__).parent / "results"
REPORT_FILE = "report.md"


def main(arguments: Optional[Sequence[str]] = None) -> None:
    options = _parse(arguments)
    if options.report_only:
        _write_report(options.report_only)
        return
    _check_test_data()
    backends = options.backends
    output: Path = options.output or RESULTS_DIRECTORY / datetime.now().strftime(
        "%Y-%m-%d_%H-%M-%S"
    )
    runs = [
        (round_, files, backend)
        for round_ in range(1, options.rounds + 1)
        for files in options.files
        for backend in backends
    ]
    for number, (round_, files, backend) in enumerate(runs, start=1):
        directory = output / f"{backend}_{files}-files_round-{round_}"
        label = "file" if files == 1 else "files"
        print(f"[{number}/{len(runs)}] {backend}, {files} {label}, round {round_}")
        run_scenario(
            Scenario(backend, TRACK_FILES[:files], VIDEO_FILE, round_), directory
        )
        measurement = measure(load_run(directory))
        print(
            f"    load {measurement.overall['load']:,.0f} ms, "
            f"first plot {measurement.overall['first plot']:,.0f} ms"
        )
    _write_report(output)


def _parse(arguments: Optional[Sequence[str]]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--backends",
        nargs="+",
        choices=BACKENDS,
        default=list(BACKENDS),
        help="plot backends to benchmark (default: all)",
    )
    parser.add_argument(
        "--files",
        nargs="+",
        type=int,
        choices=range(1, len(TRACK_FILES) + 1),
        default=list(FILE_COUNTS),
        metavar="COUNT",
        help="numbers of track files to load (default: 1 2 4 8)",
    )
    parser.add_argument(
        "--rounds",
        type=int,
        default=DEFAULT_ROUNDS,
        help=f"runs per backend and number of files (default: {DEFAULT_ROUNDS})",
    )
    parser.add_argument(
        "--output",
        type=Path,
        help="directory for the results (default: results/<date and time>)",
    )
    parser.add_argument(
        "--report-only",
        type=Path,
        metavar="DIRECTORY",
        help="only write the report of the results in the directory",
    )
    return parser.parse_args(arguments)


def _check_test_data() -> None:
    """Fail early if test data is missing, and convert track files to feather.

    Converting a track file the first time it is loaded would add the conversion
    to the measured loading time.
    """
    from OTAnalytics.plugin_parser.feathers_parser import use_feather_file

    missing = [file for file in [*TRACK_FILES, VIDEO_FILE] if not file.exists()]
    if missing:
        names = "\n".join(f"  {file}" for file in missing)
        sys.exit(f"Missing test data:\n{names}")
    for file in TRACK_FILES:
        use_feather_file(file)


def _write_report(output: Path) -> None:
    measurements = [
        measure(load_run(run_file.parent))
        for run_file in sorted(output.glob(f"*/{RUN_FILE}"))
    ]
    if not measurements:
        sys.exit(f"No runs found in {output}")
    report = render_report(_complete(measurements))
    (output / REPORT_FILE).write_text(report)
    print(report)
    print(f"Report written to {output / REPORT_FILE}")


def _complete(measurements: list[Measurement]) -> list[Measurement]:
    """Leave out runs that did not finish, e.g. after an interruption."""
    return [m for m in measurements if not math.isnan(m.overall["first plot"])]


if __name__ == "__main__":
    main()
