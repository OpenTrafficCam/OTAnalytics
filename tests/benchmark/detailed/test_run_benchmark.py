"""Tests of the command line tool of the detailed benchmark. They need no browser."""

import json
from pathlib import Path

import pytest

from tests.benchmark import otcamera19
from tests.benchmark.detailed.analysis import (
    MARK_PLOT_CLICK,
    MARK_PLOT_SHOWN,
    MARKS_FILE,
    RUN_FILE,
)
from tests.benchmark.detailed.run_benchmark import (
    REPORT_FILE,
    parse,
    required_test_data,
    saved_runs,
    write_report,
)
from tests.benchmark.detailed.scenario import PROJECT_TEMPLATE


def save_run(directory: Path, backend: str, files: int) -> Path:
    directory.mkdir(parents=True)
    (directory / RUN_FILE).write_text(
        json.dumps({"backend": backend, "files": files, "round": 1})
    )
    marks = [
        {"name": MARK_PLOT_CLICK, "time": 1.0},
        {"name": MARK_PLOT_SHOWN, "time": 2.0},
    ]
    (directory / MARKS_FILE).write_text("\n".join(json.dumps(m) for m in marks))
    return directory


class TestParse:
    @pytest.mark.parametrize("rounds", ["0", "-1"])
    def test_rejects_rounds_below_one(self, rounds: str) -> None:
        with pytest.raises(SystemExit):
            parse(["--rounds", rounds])

    def test_default_numbers_of_files(self) -> None:
        assert parse([]).files == list(otcamera19.FILE_COUNTS)


class TestRequiredTestData:
    def test_template_video_and_selected_track_files(self) -> None:
        required = required_test_data([1, 2])

        assert required == [
            PROJECT_TEMPLATE,
            otcamera19.video_file(otcamera19.DATA_DIRECTORY),
            *otcamera19.track_files(otcamera19.DATA_DIRECTORY, 2),
        ]


class TestWriteReport:
    def test_report_only_contains_the_given_runs(self, tmp_path: Path) -> None:
        save_run(tmp_path / "stale", "matplotlib", 1)
        current = save_run(tmp_path / "current", "opencv", 1)

        write_report(tmp_path, [current])

        report = (tmp_path / REPORT_FILE).read_text()
        assert "## Processing steps: opencv" in report
        assert "matplotlib" not in report

    def test_saved_runs_finds_every_run_of_the_directory(self, tmp_path: Path) -> None:
        stale = save_run(tmp_path / "stale", "matplotlib", 1)
        current = save_run(tmp_path / "current", "opencv", 1)

        assert saved_runs(tmp_path) == [current, stale]
