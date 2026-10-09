"""Benchmarks of loading 1, 2, 4 and 8 track files of the benchmark data.

Loading track files consists of two steps, measured separately:

- parse: reading the track files and building one dataset of all their tracks,
  like loading the track files selected in the web UI or given to the CLI
- add: adding the parsed tracks to an empty track repository, which notifies the
  tracks metadata like in the application

Track files without a feather file are converted beforehand, so that the
conversion is not measured.
"""

from pathlib import Path
from typing import cast

import pytest
from pytest_benchmark.fixture import BenchmarkFixture

from OTAnalytics.application.parser.track_parser import TracksParseResult
from OTAnalytics.application.state import TracksMetadata
from OTAnalytics.domain.track_repository import TrackRepository
from OTAnalytics.plugin_datastore.polars_track_store import PolarsTrackDataset
from OTAnalytics.plugin_datastore.track_geometry_store.polars_geometry_store import (
    PolarsTrackGeometryDataset,
)
from OTAnalytics.plugin_parser.feathers_parser import FeathersParser, use_feather_file

TRACK_FILE_TIMES = [
    "08-00",
    "08-15",
    "08-30",
    "08-45",
    "09-00",
    "09-15",
    "09-30",
    "09-45",
]
FILE_COUNTS = [1, 2, 4, 8]
GEOMETRY_FACTORY = PolarsTrackGeometryDataset.from_track_dataset


@pytest.fixture(scope="module")
def track_files(test_data_dir: Path) -> list[Path]:
    files = [
        test_data_dir / f"OTCamera19_FR20_2023-05-24_{time}-00.ottrk"
        for time in TRACK_FILE_TIMES
    ]
    for file in files:
        use_feather_file(file)
    return files


def files_id(count: int) -> str:
    return f"{count}_files"


@pytest.fixture(scope="module", params=FILE_COUNTS, ids=files_id)
def files_to_load(
    request: pytest.FixtureRequest, track_files: list[Path]
) -> list[Path]:
    return track_files[: request.param]


@pytest.fixture(scope="module")
def parsed_tracks(files_to_load: list[Path]) -> PolarsTrackDataset:
    tracks = FeathersParser(GEOMETRY_FACTORY).parse_files(files_to_load).tracks
    return cast(PolarsTrackDataset, tracks)


def create_repository() -> tuple[tuple[TrackRepository], dict]:
    """Empty repository notifying the tracks metadata, like in the application."""
    repository = TrackRepository(PolarsTrackDataset.from_list([], GEOMETRY_FACTORY))
    repository.register_tracks_observer(TracksMetadata(repository))
    return (repository,), {}


class TestBenchmarkLoading:
    ROUNDS = 5
    ITERATIONS = 1
    WARMUP_ROUNDS = 1

    def test_parse_track_files(
        self, benchmark: BenchmarkFixture, files_to_load: list[Path]
    ) -> None:
        parser = FeathersParser(GEOMETRY_FACTORY)

        result: TracksParseResult = benchmark.pedantic(
            parser.parse_files,
            args=(files_to_load,),
            rounds=self.ROUNDS,
            iterations=self.ITERATIONS,
            warmup_rounds=self.WARMUP_ROUNDS,
        )

        tracks = cast(PolarsTrackDataset, result.tracks)
        benchmark.extra_info["detections"] = len(tracks.get_data())

    def test_add_tracks_to_empty_repository(
        self, benchmark: BenchmarkFixture, parsed_tracks: PolarsTrackDataset
    ) -> None:
        def add(repository: TrackRepository) -> None:
            repository.add_all(parsed_tracks)

        benchmark.extra_info["detections"] = len(parsed_tracks.get_data())
        benchmark.pedantic(
            add,
            setup=create_repository,
            rounds=self.ROUNDS,
            iterations=self.ITERATIONS,
            warmup_rounds=self.WARMUP_ROUNDS,
        )
