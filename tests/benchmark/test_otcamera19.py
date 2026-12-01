from datetime import timedelta
from pathlib import Path

import pytest

from tests.benchmark import otcamera19

DATA_DIR = Path("data")


def test_track_files_are_consecutive_quarter_hours() -> None:
    assert otcamera19.track_files(DATA_DIR) == [
        DATA_DIR / f"OTCamera19_FR20_2023-05-24_{time}-00.ottrk"
        for time in [
            "08-00",
            "08-15",
            "08-30",
            "08-45",
            "09-00",
            "09-15",
            "09-30",
            "09-45",
        ]
    ]


def test_track_files_selects_first_files() -> None:
    assert otcamera19.track_files(DATA_DIR, 2) == [
        DATA_DIR / "OTCamera19_FR20_2023-05-24_08-00-00.ottrk",
        DATA_DIR / "OTCamera19_FR20_2023-05-24_08-15-00.ottrk",
    ]


@pytest.mark.parametrize("count", [0, otcamera19.TRACK_FILE_COUNT + 1])
def test_track_files_rejects_unavailable_counts(count: int) -> None:
    with pytest.raises(ValueError):
        otcamera19.track_files(DATA_DIR, count)


def test_video_otflow_and_otconfig_file() -> None:
    assert otcamera19.video_file(DATA_DIR) == (
        DATA_DIR / "OTCamera19_FR20_2023-05-24_08-00-00.mp4"
    )
    assert otcamera19.otflow_file(DATA_DIR) == (
        DATA_DIR / "OTCamera19_FR20_2023-05-24.otflow"
    )
    assert otcamera19.otconfig_file(DATA_DIR) == (
        DATA_DIR / "OTCamera19_FR20_2023-05-24.otconfig"
    )


def test_data_directory() -> None:
    assert otcamera19.DATA_DIRECTORY == Path(__file__).parents[1] / "data"


@pytest.mark.parametrize(
    "duration, expected",
    [(timedelta(minutes=15), 1), (timedelta(hours=2), otcamera19.TRACK_FILE_COUNT)],
)
def test_file_count(duration: timedelta, expected: int) -> None:
    assert otcamera19.file_count(duration) == expected


@pytest.mark.parametrize(
    "duration", [timedelta(minutes=20), timedelta(0), timedelta(hours=3)]
)
def test_file_count_rejects_uncovered_durations(duration: timedelta) -> None:
    with pytest.raises(ValueError):
        otcamera19.file_count(duration)
