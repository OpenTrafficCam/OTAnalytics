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
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import Optional

from tests.benchmark import otcamera19
from tests.benchmark.detailed.analysis import (
    BACKENDS,
    RUN_FILE,
    Measurement,
    load_run,
    measure,
)
from tests.benchmark.detailed.report import render_report
from tests.benchmark.detailed.scenario import PROJECT_TEMPLATE, Scenario, run_scenario

DATA_DIRECTORY = otcamera19.DATA_DIRECTORY
VIDEO_FILE = otcamera19.video_file(DATA_DIRECTORY)
DEFAULT_ROUNDS = 2
RESULTS_DIRECTORY = Path(__file__).parent / "results"
REPORT_FILE = "report.md"


def main(arguments: Optional[Sequence[str]] = None) -> None:
    options = parse(arguments)
    if options.report_only:
        write_report(options.report_only, saved_runs(options.report_only))
        return
    _check_test_data(options.files)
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
    directories: list[Path] = []
    for number, (round_, files, backend) in enumerate(runs, start=1):
        directory = output / f"{backend}_{files}-files_round-{round_}"
        directories.append(directory)
        label = "file" if files == 1 else "files"
        print(f"[{number}/{len(runs)}] {backend}, {files} {label}, round {round_}")
        run_scenario(
            Scenario(
                backend,
                otcamera19.track_files(DATA_DIRECTORY, files),
                VIDEO_FILE,
                round_,
            ),
            directory,
        )
        measurement = measure(load_run(directory))
        print(
            f"    load {measurement.overall['load']:,.0f} ms, "
            f"first plot {measurement.overall['first plot']:,.0f} ms"
        )
    # Only the runs of this invocation, the directory may hold older ones.
    write_report(output, directories)


def parse(arguments: Optional[Sequence[str]]) -> argparse.Namespace:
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
        choices=range(1, otcamera19.TRACK_FILE_COUNT + 1),
        default=list(otcamera19.FILE_COUNTS),
        metavar="COUNT",
        help="numbers of track files to load (default: "
        + " ".join(str(count) for count in otcamera19.FILE_COUNTS)
        + ")",
    )
    parser.add_argument(
        "--rounds",
        type=_positive_int,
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


def _positive_int(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError(f"must be at least 1, got {number}")
    return number


def required_test_data(file_counts: Sequence[int]) -> list[Path]:
    """Project template, video and the track files the selected runs load."""
    return [PROJECT_TEMPLATE, VIDEO_FILE, *_track_files(file_counts)]


def _track_files(file_counts: Sequence[int]) -> list[Path]:
    return otcamera19.track_files(DATA_DIRECTORY, max(file_counts))


def _check_test_data(file_counts: Sequence[int]) -> None:
    """Fail early if test data is missing, and convert track files to feather.

    Converting a track file the first time it is loaded would add the conversion
    to the measured loading time. Only the track files of the selected runs are
    checked and converted.
    """
    from OTAnalytics.plugin_parser.feathers_parser import use_feather_file

    required = required_test_data(file_counts)
    missing = [file for file in required if not file.exists()]
    if missing:
        names = "\n".join(f"  {file}" for file in missing)
        sys.exit(f"Missing test data:\n{names}")
    for file in _track_files(file_counts):
        use_feather_file(file)


def saved_runs(output: Path) -> list[Path]:
    """Directories of all runs saved in the output directory."""
    return sorted(run_file.parent for run_file in output.glob(f"*/{RUN_FILE}"))


def write_report(output: Path, runs: Sequence[Path]) -> None:
    """Write the report of the given run directories into the output directory."""
    measurements = [
        measure(load_run(directory))
        for directory in runs
        if (directory / RUN_FILE).exists()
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
