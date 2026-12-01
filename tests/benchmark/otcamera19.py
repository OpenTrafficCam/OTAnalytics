"""The OTCamera19 recording all benchmarks run on.

The recording consists of consecutive track files of 15 minutes each and the video
of the first track file. Keeping the file names, the order of the track files and
the durations in one place lets every benchmark load the same recording intervals.
"""

from datetime import datetime, timedelta, timezone
from pathlib import Path

"""Directory of the test data, the same as the `test_data_dir` fixture."""
DATA_DIRECTORY = Path(__file__).parents[1] / "data"
NAME_PREFIX = "OTCamera19_FR20_2023-05-24"
FILE_TIME_FORMAT = "%H-%M-%S"
RECORDING_START = datetime(2023, 5, 24, 8, 0, 0, tzinfo=timezone.utc)
TRACK_FILE_DURATION = timedelta(minutes=15)
TRACK_FILE_COUNT = 8
RECORDING_DURATION = TRACK_FILE_COUNT * TRACK_FILE_DURATION
FILE_COUNTS = (1, 2, 4, TRACK_FILE_COUNT)
"""Numbers of track files the loading benchmarks load, doubling up to all files."""

TRACK_FILE_NAMES = [
    f"{NAME_PREFIX}_"
    f"{(RECORDING_START + index * TRACK_FILE_DURATION).strftime(FILE_TIME_FORMAT)}"
    ".ottrk"
    for index in range(TRACK_FILE_COUNT)
]
VIDEO_START = RECORDING_START
VIDEO_DURATION = TRACK_FILE_DURATION
VIDEO_FILE_NAME = f"{NAME_PREFIX}_{VIDEO_START.strftime(FILE_TIME_FORMAT)}.mp4"
OTFLOW_FILE_NAME = f"{NAME_PREFIX}.otflow"
"""Project with the video and all sections and flows of the recording."""
OTCONFIG_FILE_NAME = f"{NAME_PREFIX}.otconfig"


def file_count(duration: timedelta) -> int:
    """Number of consecutive track files covering the given duration."""
    count, remainder = divmod(duration, TRACK_FILE_DURATION)
    if remainder or not 0 < count <= TRACK_FILE_COUNT:
        raise ValueError(f"No track files cover exactly {duration}")
    return count


def track_files(data_dir: Path, count: int = TRACK_FILE_COUNT) -> list[Path]:
    """The first `count` track files of the recording, in chronological order."""
    if not 0 < count <= TRACK_FILE_COUNT:
        raise ValueError(f"Expected 1 to {TRACK_FILE_COUNT} track files, got {count}")
    return [data_dir / name for name in TRACK_FILE_NAMES[:count]]


def video_file(data_dir: Path) -> Path:
    return data_dir / VIDEO_FILE_NAME


def otflow_file(data_dir: Path) -> Path:
    return data_dir / OTFLOW_FILE_NAME


def otconfig_file(data_dir: Path) -> Path:
    return data_dir / OTCONFIG_FILE_NAME
