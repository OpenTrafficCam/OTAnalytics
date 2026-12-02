"""
Tests for the FeathersParser module.
"""

import json
import tempfile
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, cast
from unittest.mock import Mock, patch

import pandas as pd
import polars
import pytest
from polars.testing import assert_frame_equal
from pytest import approx

import OTAnalytics.plugin_parser.ottrk_dataformat as ottrk_format
from OTAnalytics.application.eventlist import SceneActionDetector
from OTAnalytics.application.orthophoto import ProvideOrthophotoGeoreference
from OTAnalytics.application.parser.track_parser import (
    DetectionMetadata,
    TrackParseResult,
)
from OTAnalytics.domain import track
from OTAnalytics.domain.georeference import GeoreferenceMetadata
from OTAnalytics.domain.orthophoto import (
    MissingGeoCoordinatesCrs,
    MixedTrackFiles,
    OrthophotoRequired,
)
from OTAnalytics.domain.track_dataset.track_dataset import (
    IncompatibleGeoreferenceMetadataError,
)
from OTAnalytics.domain.video import VideoMetadata
from OTAnalytics.plugin_datastore.polars_track_store import PolarsTrackDataset
from OTAnalytics.plugin_datastore.track_geometry_store.polars_geometry_store import (
    PolarsTrackGeometryDataset,
)
from OTAnalytics.plugin_parser import ottrk_dataformat as ottrk
from OTAnalytics.plugin_parser.convert_ottrk_to_feathers import METADATA_SUFFIX
from OTAnalytics.plugin_parser.feathers_parser import FeatherContent, FeathersParser

GEOREF_METADATA = GeoreferenceMetadata(
    geo_min_x=449199.0,
    geo_min_y=5699274.0,
    geo_max_x=449294.0,
    geo_max_y=5699370.0,
    birds_eye_view_width=983,
    birds_eye_view_height=983,
    padding=20,
    crs="EPSG:25833",
)

SAMPLE_GEOREFERENCE_METADATA_DICT = {
    ottrk_format.GEO_BOUNDS: {
        ottrk_format.GEO_BOUNDS_MIN_X: GEOREF_METADATA.geo_min_x,
        ottrk_format.GEO_BOUNDS_MIN_Y: GEOREF_METADATA.geo_min_y,
        ottrk_format.GEO_BOUNDS_MAX_X: GEOREF_METADATA.geo_max_x,
        ottrk_format.GEO_BOUNDS_MAX_Y: GEOREF_METADATA.geo_max_y,
    },
    ottrk_format.BIRDS_EYE_VIEW_SIZE: {
        ottrk_format.BIRDS_EYE_VIEW_WIDTH: GEOREF_METADATA.birds_eye_view_width,
        ottrk_format.BIRDS_EYE_VIEW_HEIGHT: GEOREF_METADATA.birds_eye_view_height,
    },
    ottrk_format.BEV_PADDING: GEOREF_METADATA.padding,
    ottrk_format.CRS: GEOREF_METADATA.crs,
}

SINGLE_ROW = {
    track.CLASSIFICATION: "car",
    track.CONFIDENCE: 0.9,
    track.X: 100.0,
    track.Y: 100.0,
    track.W: 50.0,
    track.H: 80.0,
    track.FRAME: 1,
    track.INTERPOLATED_DETECTION: False,
    ottrk.FIRST: True,
    ottrk.FINISHED: False,
    track.VIDEO_NAME: "test.mp4",
    track.INPUT_FILE: "test.ottrk",
    track.ORIGINAL_TRACK_ID: "1",
    track.TRACK_CLASSIFICATION: "car",
    track.TRACK_ID: "1",
    track.OCCURRENCE: datetime(2023, 1, 1, 10, 0, 0),
}


@pytest.fixture
def parser() -> FeathersParser:
    """Create a FeathersParser instance for testing."""
    return FeathersParser()


@pytest.fixture
def sample_df() -> pd.DataFrame:
    """Create sample DataFrame for testing."""
    return pd.DataFrame(
        {
            "track_id": ["1", "1", "2", "2"],
            "frame": [1, 2, 1, 2],
            "x": [100.0, 105.0, 200.0, 205.0],
            "y": [100.0, 105.0, 200.0, 205.0],
            "w": [50.0, 50.0, 60.0, 60.0],
            "h": [80.0, 80.0, 90.0, 90.0],
            "classification": ["car", "car", "truck", "truck"],
            "confidence": [0.9, 0.85, 0.92, 0.88],
            "occurrence": [
                datetime(2023, 1, 1, 10, 0, 0),
                datetime(2023, 1, 1, 10, 0, 1),
                datetime(2023, 1, 1, 10, 0, 0),
                datetime(2023, 1, 1, 10, 0, 1),
            ],
            "video_name": [
                "test_video.mp4",
                "test_video.mp4",
                "test_video.mp4",
                "test_video.mp4",
            ],
            "input_file": ["test.ottrk", "test.ottrk", "test.ottrk", "test.ottrk"],
            "interpolated_detection": [False, False, False, False],
            "original_track_id": ["1", "1", "2", "2"],
        }
    )


GIVEN_RECORDED_START_DATE = 1672574400.0  # 2022-01-01T10:00:00 as timestamp
EXPECTED_RECORDED_START_DATE = datetime.fromtimestamp(
    GIVEN_RECORDED_START_DATE, tz=timezone.utc
)


@pytest.fixture
def sample_metadata() -> dict[str, Any]:
    """Create sample metadata for testing."""
    return {
        "detection_metadata": {"detection_classes": ["car", "truck", "bus"]},
        "video_metadata": {
            "path": "test_video.mp4",
            "recorded_start_date": GIVEN_RECORDED_START_DATE,
            "recorded_fps": 30.0,
            "number_of_frames": 900,
            "expected_duration": 30.0,
            "actual_fps": 29.97,
        },
    }


class TestFeathersParser:
    def test_init_default_geometry_factory(self) -> None:
        """Test initialization with default geometry factory."""
        parser = FeathersParser()
        assert (
            parser._track_geometry_factory
            == PolarsTrackGeometryDataset.from_track_dataset
        )

    def test_init_custom_geometry_factory(self) -> None:
        """Test initialization with custom geometry factory."""
        custom_factory = Mock()
        parser = FeathersParser(track_geometry_factory=custom_factory)
        assert parser._track_geometry_factory == custom_factory

    def test_parse_file_not_found(self, parser: FeathersParser) -> None:
        """Test parsing when feather file doesn't exist."""
        non_existent_file = Path("/non/existent/file.feather")

        with pytest.raises(FileNotFoundError) as exc_info:
            parser.parse(non_existent_file)

        assert "Feather file not found" in str(exc_info.value)

    def test_parse_wrong_extension(self, parser: FeathersParser) -> None:
        """Test parsing file with wrong extension."""
        with tempfile.NamedTemporaryFile(suffix=".txt") as temp_file:
            temp_path = Path(temp_file.name)

            with pytest.raises(ValueError) as exc_info:
                parser.parse(temp_path)

            assert "must have .feather or .ottrk extension" in str(exc_info.value)

    def test_parse_metadata_file_not_found(self, parser: FeathersParser) -> None:
        """Test parsing when metadata file doesn't exist."""
        with tempfile.NamedTemporaryFile(suffix=".feather", delete=False) as temp_file:
            temp_path = Path(temp_file.name)
            # Save empty DataFrame to create valid feather file
            pd.DataFrame().to_feather(temp_file.name)

        try:
            with pytest.raises(FileNotFoundError) as exc_info:
                parser.parse(temp_path)

            assert "Metadata file not found" in str(exc_info.value)
        finally:
            temp_path.unlink()  # Clean up

    @patch("OTAnalytics.plugin_parser.feathers_parser.parse_json")
    @patch("polars.read_ipc")
    @patch(
        "OTAnalytics.plugin_datastore.polars_track_store."
        "PolarsTrackDataset.from_dataframe"
    )
    def test_parse_success(
        self,
        mock_from_dataframe: Mock,
        mock_read_ipc: Mock,
        mock_parse_json: Mock,
        parser: FeathersParser,
        sample_df: pd.DataFrame,
        sample_metadata: dict[str, Any],
    ) -> None:
        """Test successful parsing of feather file and metadata."""
        # Set up mocks
        mock_read_ipc.return_value = sample_df
        mock_parse_json.return_value = sample_metadata
        mock_track_dataset = Mock(spec=PolarsTrackDataset)
        mock_from_dataframe.return_value = mock_track_dataset

        with tempfile.NamedTemporaryFile(
            suffix=".feather", delete=False
        ) as feather_file:
            feather_path = Path(feather_file.name)
            # Create the metadata file
            metadata_path = feather_path.parent / f"{feather_path.stem}_metadata.json"
            metadata_path.write_text('{"test": "data"}')

        try:
            result = parser.parse(feather_path)

            # Verify result type and structure
            assert isinstance(result, TrackParseResult)
            assert result.tracks == mock_track_dataset

            # Verify video metadata
            video_metadata = result.video_metadata
            assert isinstance(video_metadata, VideoMetadata)
            assert video_metadata.path == "test_video.mp4"
            assert video_metadata.start == EXPECTED_RECORDED_START_DATE
            assert video_metadata.recorded_fps == 30.0
            assert video_metadata.number_of_frames == 900
            assert video_metadata.actual_fps == 29.97
            assert video_metadata.expected_duration == timedelta(seconds=30.0)

            # Verify detection metadata
            detection_metadata = result.detection_metadata
            assert isinstance(detection_metadata, DetectionMetadata)
            expected_classes = frozenset(["car", "truck", "bus"])
            assert detection_metadata.detection_classes == expected_classes

            # Verify mock calls
            mock_read_ipc.assert_called_once_with(feather_path)
            mock_parse_json.assert_called_once_with(metadata_path)
            mock_from_dataframe.assert_called_once()

        finally:
            # Clean up
            feather_path.unlink()
            if metadata_path.exists():
                metadata_path.unlink()

    def test_parse_video_metadata_minimal(self, parser: FeathersParser) -> None:
        """Test parsing video metadata with minimal required fields."""
        minimal_metadata = {
            "path": "video.mp4",
            "recorded_start_date": GIVEN_RECORDED_START_DATE,
            "recorded_fps": 30.0,
            "number_of_frames": 900,
        }

        result = parser._parse_video_metadata(minimal_metadata)

        assert isinstance(result, VideoMetadata)
        assert result.path == "video.mp4"
        assert result.start == EXPECTED_RECORDED_START_DATE
        assert result.recorded_fps == 30.0
        assert result.number_of_frames == 900
        assert result.expected_duration is None
        assert result.actual_fps is None

    def test_parse_video_metadata_with_optional_fields(
        self, parser: FeathersParser
    ) -> None:
        """Test parsing video metadata with all optional fields."""
        full_metadata = {
            "path": "video.mp4",
            "recorded_start_date": GIVEN_RECORDED_START_DATE,
            "recorded_fps": 30.0,
            "number_of_frames": 900,
            "expected_duration": 30.0,
            "actual_fps": 29.97,
        }

        result = parser._parse_video_metadata(full_metadata)

        assert isinstance(result, VideoMetadata)
        assert result.path == "video.mp4"
        assert result.recorded_fps == 30.0
        assert result.number_of_frames == 900
        assert result.expected_duration == timedelta(seconds=30.0)
        assert result.actual_fps == 29.97
        assert result.start == EXPECTED_RECORDED_START_DATE

    def test_parse_detection_metadata(self, parser: FeathersParser) -> None:
        """Test parsing detection metadata."""
        detection_metadata = {
            "detection_classes": ["car", "truck", "bus", "motorcycle"]
        }

        result = parser._parse_detection_metadata(detection_metadata)

        assert isinstance(result, DetectionMetadata)
        expected_classes = frozenset(["car", "truck", "bus", "motorcycle"])
        assert result.detection_classes == expected_classes

    def test_parse_detection_metadata_empty_classes(
        self, parser: FeathersParser
    ) -> None:
        """Test parsing detection metadata with empty classes list."""
        detection_metadata: dict[str, list] = {"detection_classes": []}

        result = parser._parse_detection_metadata(detection_metadata)

        assert isinstance(result, DetectionMetadata)
        assert result.detection_classes == frozenset()

    @patch("OTAnalytics.plugin_parser.feathers_parser.parse_json")
    def test_parse_files_with_different_column_order(
        self,
        mock_parse_json: Mock,
        parser: FeathersParser,
        sample_metadata: dict[str, Any],
        test_data_tmp_dir: Path,
    ) -> None:
        """Regression test: parse_files must handle feather files with different
        column orders without raising polars ShapeError.

        See: https://openproject.platomo.de/work_packages/9514
        """

        row_two = {**SINGLE_ROW, track.TRACK_ID: "2", track.ORIGINAL_TRACK_ID: "2"}
        columns_order_a = [
            track.CLASSIFICATION,
            track.CONFIDENCE,
            track.X,
            track.Y,
            track.W,
            track.H,
            track.INTERPOLATED_DETECTION,
            ottrk.FIRST,
            ottrk.FINISHED,
            track.FRAME,  # swapped
            track.VIDEO_NAME,
            track.INPUT_FILE,
            track.ORIGINAL_TRACK_ID,
            track.TRACK_CLASSIFICATION,
            track.TRACK_ID,
            track.OCCURRENCE,
        ]
        columns_order_b = [
            track.CLASSIFICATION,
            track.CONFIDENCE,
            track.X,
            track.Y,
            track.W,
            track.H,
            track.FRAME,  # swapped
            track.INTERPOLATED_DETECTION,
            ottrk.FIRST,
            ottrk.FINISHED,
            track.VIDEO_NAME,
            track.INPUT_FILE,
            track.TRACK_CLASSIFICATION,
            track.ORIGINAL_TRACK_ID,
            track.TRACK_ID,
            track.OCCURRENCE,
        ]
        df_a = polars.DataFrame(SINGLE_ROW).select(columns_order_a)
        df_b = polars.DataFrame(row_two).select(columns_order_b)

        mock_parse_json.return_value = sample_metadata

        tmpdir_path = test_data_tmp_dir

        file_a = tmpdir_path / "file_a.feather"
        file_b = tmpdir_path / "file_b.feather"
        df_a.write_ipc(file_a)
        df_b.write_ipc(file_b)

        for stem in ["file_a", "file_b"]:
            metadata_path = tmpdir_path / f"{stem}_metadata.json"
            metadata_path.write_text('{"test": "data"}')

        # Must not raise polars ShapeError when files have different column orders.
        result = parser.parse_files([file_a, file_b])

        assert len(result.tracks) == 2

    def test_parse_embeds_georeference_metadata_in_tracks(
        self, test_data_tmp_dir: Path
    ) -> None:
        given = setup_default_feathers_parser_with_georeference(test_data_tmp_dir)
        target = create_target()

        parse_result = target.parse(given.feather_files[0])

        assert parse_result.tracks.georeference_metadata == given.expected_metadata

    def test_parse_files_with_matching_metadata_carries_through(
        self, test_data_tmp_dir: Path
    ) -> None:
        given = setup_default_feathers_parser_with_georeference(
            test_data_tmp_dir,
            stems=("file_a", "file_b"),
            metadata=GEOREF_METADATA,
        )
        target = create_target()

        parse_result = target.parse_files(list(given.feather_files))

        assert parse_result.tracks.georeference_metadata == given.expected_metadata

    def test_parse_files_with_no_metadata_yields_none(
        self, test_data_tmp_dir: Path
    ) -> None:
        given = setup_default_feathers_parser_with_georeference(
            test_data_tmp_dir,
            stems=("no_geo",),
            metadata=None,
        )
        target = create_target()

        parse_result = target.parse_files(list(given.feather_files))

        assert parse_result.tracks.georeference_metadata is None

    def test_parse_files_raises_on_mismatched_georeference_metadata(
        self, test_data_tmp_dir: Path
    ) -> None:
        given = setup_default_feathers_parser_mismatched_georeference(
            create_given_feathers_parser_mismatched_georeference(test_data_tmp_dir)
        )
        target = create_target()

        with pytest.raises(IncompatibleGeoreferenceMetadataError):
            target.parse_files(list(given.feather_files))


class TestFeathersParserParseFiles:
    def test_parse_files_builds_one_dataset_of_all_files(
        self, test_data_tmp_dir: Path
    ) -> None:
        """Merging the DataFrames first avoids a dataset per file and merging them."""
        given = setup_tracks_in_files(test_data_tmp_dir, tracks_per_file=[2, 3, 1])
        target = create_target()

        with patch.object(
            PolarsTrackDataset,
            "from_dataframe",
            wraps=PolarsTrackDataset.from_dataframe,
        ) as from_dataframe:
            parse_result = target.parse_files(list(given.feather_files))

        assert from_dataframe.call_count == 1
        assert len(parse_result.tracks) == 6

    def test_parse_files_equals_merging_the_files_parsed_one_by_one(
        self, test_data_tmp_dir: Path
    ) -> None:
        given = setup_tracks_in_files(test_data_tmp_dir, tracks_per_file=[2, 3, 1])
        target = create_target()
        one_by_one = PolarsTrackDataset.merge_all(
            [
                cast(PolarsTrackDataset, target.parse(file).tracks)
                for file in given.feather_files
            ]
        )

        parse_result = target.parse_files(list(given.feather_files))

        tracks = cast(PolarsTrackDataset, parse_result.tracks)
        assert_frame_equal(
            tracks.get_data(), one_by_one.get_data(), check_column_order=False
        )
        assert len(parse_result.detections_metadata) == 3
        assert len(parse_result.videos_metadata) == 3

    @pytest.mark.parametrize("tracks_per_file", [[2, 0], [0, 2], [0, 2, 0, 1]])
    def test_parse_files_accepts_empty_files_among_files_with_tracks(
        self, test_data_tmp_dir: Path, tracks_per_file: list[int]
    ) -> None:
        """An empty feather file is a quiet recording, not a broken batch."""
        given = setup_tracks_in_files(test_data_tmp_dir, tracks_per_file)
        target = create_target()

        parse_result = target.parse_files(list(given.feather_files))

        assert len(parse_result.tracks) == sum(tracks_per_file)
        assert len(parse_result.detections_metadata) == len(tracks_per_file)
        assert len(parse_result.videos_metadata) == len(tracks_per_file)
        assert len(parse_result.geo_only_per_file) == len(tracks_per_file)

    def test_parse_files_of_empty_files_only_yields_an_empty_dataset(
        self, test_data_tmp_dir: Path
    ) -> None:
        given = setup_tracks_in_files(test_data_tmp_dir, tracks_per_file=[0, 0])
        target = create_target()

        parse_result = target.parse_files(list(given.feather_files))

        assert isinstance(parse_result.tracks, PolarsTrackDataset)
        assert parse_result.tracks.empty
        assert len(parse_result.detections_metadata) == 2
        assert len(parse_result.videos_metadata) == 2

    def test_parse_files_reads_the_files_in_parallel(
        self, test_data_tmp_dir: Path
    ) -> None:
        """Each read waits for the other one, which only works if both run at once."""
        given = setup_tracks_in_files(test_data_tmp_dir, tracks_per_file=[1, 1])
        target = create_target()
        both_reading = threading.Barrier(2, timeout=BARRIER_TIMEOUT_SECONDS)
        read = FeathersParser._read

        def read_together(parser: FeathersParser, file: Path) -> FeatherContent:
            both_reading.wait()
            return read(parser, file)

        with patch.object(FeathersParser, "_read", autospec=True) as read_file:
            read_file.side_effect = read_together
            parse_result = target.parse_files(list(given.feather_files))

        assert len(parse_result.tracks) == 2

    def test_parse_files_keeps_the_metadata_in_file_order(
        self, test_data_tmp_dir: Path
    ) -> None:
        given = setup_tracks_in_files(test_data_tmp_dir, tracks_per_file=[1, 1, 1, 1])
        target = create_target()

        parse_result = target.parse_files(list(given.feather_files))

        assert [video.path for video in parse_result.videos_metadata] == [
            video_name(index) for index in range(4)
        ]

    def test_parse_files_converts_a_file_listed_twice_once(
        self, tmp_path: Path
    ) -> None:
        """Workers reading the same uncached ottrk must not write one cache twice.

        The conversion waits for a second one. It only comes if two workers
        convert the same file at once.
        """
        given = setup_uncached_ottrk(tmp_path)
        target = create_target()
        both_converting = threading.Barrier(2, timeout=CONCURRENCY_PROBE_SECONDS)
        conversions: list[Path] = []

        def convert(ottrk_file: Path) -> None:
            conversions.append(ottrk_file)
            try:
                both_converting.wait()
            except threading.BrokenBarrierError:
                pass
            given.publish_cache()

        with patch(
            "OTAnalytics.plugin_parser.feathers_parser.convert_ottrk_to_feather",
            side_effect=convert,
        ):
            parse_result = target.parse_files([given.ottrk_file, given.ottrk_file])

        assert conversions == [given.ottrk_file]
        assert len(parse_result.tracks) == 1
        assert [video.path for video in parse_result.videos_metadata] == [
            video_name(0),
            video_name(0),
        ]

    def test_parse_files_reads_feather_file_listed_before_its_ottrk_file(
        self, tmp_path: Path
    ) -> None:
        """A feather file not converted yet is read once its ottrk file was.

        The conversion pauses before writing anything. A worker reading the
        feather file on its own would find no files, or only the feather file.
        """
        given = setup_uncached_ottrk(tmp_path)
        feather_file, _ = given.cached_files
        target = create_target()
        conversions: list[Path] = []

        def convert(ottrk_file: Path) -> None:
            conversions.append(ottrk_file)
            time.sleep(CONCURRENCY_PROBE_SECONDS)
            given.publish_cache()

        with patch(
            "OTAnalytics.plugin_parser.feathers_parser.convert_ottrk_to_feather",
            side_effect=convert,
        ):
            parse_result = target.parse_files([feather_file, given.ottrk_file])

        assert conversions == [given.ottrk_file]
        assert [video.path for video in parse_result.videos_metadata] == [
            video_name(0),
            video_name(0),
        ]

    def test_parse_files_reads_each_cache_once(self, test_data_tmp_dir: Path) -> None:
        """Files sharing a cache are read once, through the ottrk file if listed."""
        given = setup_tracks_in_files(test_data_tmp_dir, tracks_per_file=[1, 1])
        first, second = given.feather_files
        first_ottrk = first.with_suffix(".ottrk")
        target = create_target()
        read = target._read
        read_files: list[Path] = []

        def record(file: Path) -> FeatherContent:
            read_files.append(file)
            return read(file)

        with patch.object(target, "_read", side_effect=record):
            parse_result = target.parse_files([first, second, first_ottrk, second])

        assert sorted(read_files) == sorted([first_ottrk, second])
        assert [video.path for video in parse_result.videos_metadata] == [
            video_name(0),
            video_name(1),
            video_name(0),
            video_name(1),
        ]

    def test_parse_files_keeps_metadata_of_feather_files_sharing_data(
        self, tmp_path: Path
    ) -> None:
        """A link to a feather file comes with its own metadata, which is kept."""
        given = setup_tracks_in_files(tmp_path, tracks_per_file=[1])
        feather_file = given.feather_files[0]
        link = tmp_path / "alternate.feather"
        link.symlink_to(feather_file)
        metadata = json.loads(
            (tmp_path / f"{feather_file.stem}{METADATA_SUFFIX}").read_text()
        )
        metadata["video_metadata"]["path"] = "alternate.mp4"
        (tmp_path / f"alternate{METADATA_SUFFIX}").write_text(json.dumps(metadata))
        target = create_target()

        parse_result = target.parse_files([feather_file, link])

        assert [video.path for video in parse_result.videos_metadata] == [
            video_name(0),
            "alternate.mp4",
        ]

    def test_parse_feather_file_waits_for_its_conversion(self, tmp_path: Path) -> None:
        """A feather file being converted from its ottrk must not be read early.

        The conversion pauses after writing the feather file, before its metadata.
        Reading the feather file directly then has to wait for the conversion.
        """
        given = setup_uncached_ottrk(tmp_path)
        feather_file, metadata_file = given.cached_files
        target = create_target()
        feather_written = threading.Event()
        reader_waiting = threading.Event()

        def convert(ottrk_file: Path) -> None:
            feather_file.write_bytes((given.stash / feather_file.name).read_bytes())
            feather_written.set()
            reader_waiting.wait(timeout=CONCURRENCY_PROBE_SECONDS)
            metadata_file.write_bytes((given.stash / metadata_file.name).read_bytes())

        with patch(
            "OTAnalytics.plugin_parser.feathers_parser.convert_ottrk_to_feather",
            side_effect=convert,
        ):
            converting = threading.Thread(
                target=target.parse_files, args=([given.ottrk_file],)
            )
            converting.start()
            assert feather_written.wait(timeout=BARRIER_TIMEOUT_SECONDS)
            try:
                parse_result = target.parse(feather_file)
            finally:
                reader_waiting.set()
                converting.join()

        assert parse_result.video_metadata.path == video_name(0)


BARRIER_TIMEOUT_SECONDS = 2
CONCURRENCY_PROBE_SECONDS = 0.5


@dataclass
class GivenUncachedOttrk:
    ottrk_file: Path
    cached_files: tuple[Path, Path]
    stash: Path

    def publish_cache(self) -> None:
        """Write the feather file and its metadata, as converting the ottrk does."""
        for cached_file in self.cached_files:
            cached_file.write_bytes((self.stash / cached_file.name).read_bytes())


def setup_uncached_ottrk(tmp_dir: Path) -> GivenUncachedOttrk:
    """An ottrk file whose feather cache is not written yet."""
    stash = tmp_dir / "stash"
    stash.mkdir()
    given = setup_tracks_in_files(stash, tracks_per_file=[1])
    feather_file = given.feather_files[0]
    cached_files = (
        tmp_dir / feather_file.name,
        tmp_dir / f"{feather_file.stem}{METADATA_SUFFIX}",
    )
    return GivenUncachedOttrk(
        ottrk_file=tmp_dir / f"{feather_file.stem}.ottrk",
        cached_files=cached_files,
        stash=stash,
    )


def video_name(index: int) -> str:
    return f"video_{index}.mp4"


@dataclass
class GivenTracksInFiles:
    feather_files: tuple[Path, ...]


def setup_tracks_in_files(
    test_data_tmp_dir: Path, tracks_per_file: list[int]
) -> GivenTracksInFiles:
    """Write feather files holding the given number of two detection tracks each.

    A file without tracks has no columns at all, like the file of a quiet recording.
    """
    feather_paths: list[Path] = []
    next_track_id = 0
    for index, number_of_tracks in enumerate(tracks_per_file):
        sidecar: dict[str, Any] = {
            "detection_metadata": {"detection_classes": ["car", "truck"]},
            "video_metadata": {
                "path": video_name(index),
                "recorded_start_date": GIVEN_RECORDED_START_DATE,
                "recorded_fps": 30.0,
                "number_of_frames": 900,
            },
        }
        rows = []
        for _ in range(number_of_tracks):
            next_track_id += 1
            for frame in (1, 2):
                rows.append(
                    {
                        **SINGLE_ROW,
                        track.TRACK_ID: str(next_track_id),
                        track.ORIGINAL_TRACK_ID: str(next_track_id),
                        track.CLASSIFICATION: "car" if next_track_id % 2 else "truck",
                        track.TRACK_CLASSIFICATION: "car",
                        track.FRAME: frame,
                        track.X: 10.0 * next_track_id + frame,
                        track.OCCURRENCE: datetime(2023, 1, 1, 10, 0, frame),
                        # Written by the ottrk conversion, but no track column.
                        ottrk.INPUT_FILE_PATH: f"tracks_{index}.ottrk",
                    }
                )
        feather_path = test_data_tmp_dir / f"tracks_{index}.feather"
        polars.DataFrame(rows).write_ipc(feather_path)
        (test_data_tmp_dir / f"tracks_{index}_metadata.json").write_text(
            json.dumps(sidecar)
        )
        feather_paths.append(feather_path)
    return GivenTracksInFiles(feather_files=tuple(feather_paths))


@dataclass
class GivenFeathersParserWithGeoreference:
    feather_files: tuple[Path, ...]
    expected_metadata: GeoreferenceMetadata | None


def setup_default_feathers_parser_with_georeference(
    test_data_tmp_dir: Path,
    stems: tuple[str, ...] = ("georeferenced",),
    metadata: GeoreferenceMetadata | None = GEOREF_METADATA,
) -> GivenFeathersParserWithGeoreference:
    sidecar: dict[str, Any] = {
        "detection_metadata": {"detection_classes": ["car"]},
        "video_metadata": {
            "path": "test_video.mp4",
            "recorded_start_date": GIVEN_RECORDED_START_DATE,
            "recorded_fps": 30.0,
            "number_of_frames": 900,
        },
    }
    if metadata is not None:
        sidecar[ottrk_format.GEOREFERENCE] = SAMPLE_GEOREFERENCE_METADATA_DICT

    feather_paths: list[Path] = []
    for stem in stems:
        feather_path = test_data_tmp_dir / f"{stem}.feather"
        polars.DataFrame(SINGLE_ROW).write_ipc(feather_path)
        metadata_path = test_data_tmp_dir / f"{stem}_metadata.json"
        metadata_path.write_text(json.dumps(sidecar))
        feather_paths.append(feather_path)

    return GivenFeathersParserWithGeoreference(
        feather_files=tuple(feather_paths),
        expected_metadata=metadata,
    )


def create_target() -> FeathersParser:
    return FeathersParser()


DIFFERENT_GEOREF_METADATA_DICT = {
    ottrk_format.GEO_BOUNDS: {
        ottrk_format.GEO_BOUNDS_MIN_X: 0.0,
        ottrk_format.GEO_BOUNDS_MIN_Y: 0.0,
        ottrk_format.GEO_BOUNDS_MAX_X: 1.0,
        ottrk_format.GEO_BOUNDS_MAX_Y: 1.0,
    },
    ottrk_format.BIRDS_EYE_VIEW_SIZE: {
        ottrk_format.BIRDS_EYE_VIEW_WIDTH: 100,
        ottrk_format.BIRDS_EYE_VIEW_HEIGHT: 100,
    },
    ottrk_format.BEV_PADDING: 0,
    ottrk_format.CRS: "EPSG:4326",
}


@dataclass
class GivenFeathersParserMismatchedGeoreference:
    feather_files: tuple[Path, ...]


def create_given_feathers_parser_mismatched_georeference(
    test_data_tmp_dir: Path,
) -> GivenFeathersParserMismatchedGeoreference:
    base_sidecar: dict[str, Any] = {
        "detection_metadata": {"detection_classes": ["car"]},
        "video_metadata": {
            "path": "test_video.mp4",
            "recorded_start_date": GIVEN_RECORDED_START_DATE,
            "recorded_fps": 30.0,
            "number_of_frames": 900,
        },
    }
    sidecar_a = {
        **base_sidecar,
        ottrk_format.GEOREFERENCE: SAMPLE_GEOREFERENCE_METADATA_DICT,
    }
    sidecar_b = {
        **base_sidecar,
        ottrk_format.GEOREFERENCE: DIFFERENT_GEOREF_METADATA_DICT,
    }

    file_a = test_data_tmp_dir / "mismatch_a.feather"
    file_b = test_data_tmp_dir / "mismatch_b.feather"
    polars.DataFrame(SINGLE_ROW).write_ipc(file_a)
    polars.DataFrame(SINGLE_ROW).write_ipc(file_b)
    (test_data_tmp_dir / "mismatch_a_metadata.json").write_text(json.dumps(sidecar_a))
    (test_data_tmp_dir / "mismatch_b_metadata.json").write_text(json.dumps(sidecar_b))

    return GivenFeathersParserMismatchedGeoreference(
        feather_files=(file_a, file_b),
    )


def setup_default_feathers_parser_mismatched_georeference(
    given: GivenFeathersParserMismatchedGeoreference,
) -> GivenFeathersParserMismatchedGeoreference:
    return given


ORTHOPHOTO_GEOREFERENCE = GeoreferenceMetadata(
    geo_min_x=449199.096512522,
    geo_min_y=5699274.275524861,
    geo_max_x=449294.8688478645,
    geo_max_y=5699370.047860203,
    birds_eye_view_width=983,
    birds_eye_view_height=983,
    padding=0,
    crs="EPSG:25833",
)
GEO_ONLY_CRS = "EPSG:25833"
KNOWN_GEO = (449226.28994160134, 5699327.2198470775)
# Independently computed: see test_georeference.py
KNOWN_ORTHOPHOTO_PIXEL = (279.11129753049903, 439.5834846490163)
WEST_OF_ORTHOPHOTO_GEO_X = 449189.0
# (449189.0 - geo_min_x) / ((geo_max_x - geo_min_x) / 983), computed by hand.
WEST_OF_ORTHOPHOTO_PIXEL_X = -103.62984022117577
CAMERA_PIXEL = (100.0, 100.0)


@dataclass
class GivenGeoOnlyFeather:
    tmp_dir: Path
    feather_file: Path
    orthophoto_georeference: Mock


def create_given_geo_only(tmp_dir: Path) -> GivenGeoOnlyFeather:
    return GivenGeoOnlyFeather(
        tmp_dir=tmp_dir,
        feather_file=tmp_dir / "fusion.feather",
        orthophoto_georeference=Mock(spec=ProvideOrthophotoGeoreference),
    )


def setup_default_geo_only(
    given: GivenGeoOnlyFeather,
    geo_x: float = KNOWN_GEO[0],
    declares_crs: bool = True,
) -> GivenGeoOnlyFeather:
    row = SINGLE_ROW | {
        track.X: 0.0,
        track.Y: 0.0,
        track.GEO_X: geo_x,
        track.GEO_Y: KNOWN_GEO[1],
    }
    polars.DataFrame(row).write_ipc(given.feather_file)
    sidecar: dict[str, Any] = {
        "detection_metadata": {"detection_classes": ["car"]},
        "video_metadata": {
            "path": "fusion.mp4",
            "recorded_start_date": GIVEN_RECORDED_START_DATE,
            "recorded_fps": 20.0,
            "number_of_frames": 1,
        },
    }
    if declares_crs:
        sidecar[ottrk_format.GEO_COORDINATES] = {ottrk_format.CRS: GEO_ONLY_CRS}
    (given.tmp_dir / "fusion_metadata.json").write_text(json.dumps(sidecar))
    given.orthophoto_georeference.for_crs.return_value = ORTHOPHOTO_GEOREFERENCE
    return given


def setup_empty_geo_only(given: GivenGeoOnlyFeather) -> GivenGeoOnlyFeather:
    """A quiet period: OTFusion wrote the file, but no road user passed."""
    setup_default_geo_only(given)
    polars.DataFrame().write_ipc(given.feather_file)
    return given


def setup_track_west_of_orthophoto(given: GivenGeoOnlyFeather) -> GivenGeoOnlyFeather:
    """A road user tracked past the Orthophoto's edge, long enough to count."""
    setup_default_geo_only(given)
    first = SINGLE_ROW | {
        track.X: 0.0,
        track.Y: 0.0,
        track.GEO_X: WEST_OF_ORTHOPHOTO_GEO_X,
        track.GEO_Y: KNOWN_GEO[1],
        track.VIDEO_NAME: "OTCamera19_FR20_2023-05-24_08-00-00.mp4",
    }
    second = first | {
        track.FRAME: 2,
        track.GEO_X: WEST_OF_ORTHOPHOTO_GEO_X + 1.0,
        track.OCCURRENCE: datetime(2023, 1, 1, 10, 0, 1),
        ottrk.FIRST: False,
    }
    polars.DataFrame([first, second]).write_ipc(given.feather_file)
    return given


def setup_track_file_with_geo_columns(
    given: GivenGeoOnlyFeather,
) -> GivenGeoOnlyFeather:
    row = SINGLE_ROW | {track.GEO_X: KNOWN_GEO[0], track.GEO_Y: KNOWN_GEO[1]}
    polars.DataFrame(row).write_ipc(given.feather_file)
    sidecar: dict[str, Any] = {
        "detection_metadata": {"detection_classes": ["car"]},
        "video_metadata": {
            "path": "camera.mp4",
            "recorded_start_date": GIVEN_RECORDED_START_DATE,
            "recorded_fps": 20.0,
            "number_of_frames": 1,
        },
        ottrk_format.GEOREFERENCE: SAMPLE_GEOREFERENCE_METADATA_DICT,
    }
    (given.tmp_dir / "fusion_metadata.json").write_text(json.dumps(sidecar))
    return given


def create_target_geo_only(given: GivenGeoOnlyFeather) -> FeathersParser:
    return FeathersParser(orthophoto_georeference=given.orthophoto_georeference)


def placed_pixel(result: TrackParseResult) -> tuple[float, float]:
    data = cast(PolarsTrackDataset, result.tracks).get_data()
    return data[track.X][0], data[track.Y][0]


class TestFeathersParserGeoOnly:
    def test_places_detections_on_the_orthophoto(self, test_data_tmp_dir: Path) -> None:
        """#Requirement https://openproject.platomo.de/wp/10404"""
        given = setup_default_geo_only(create_given_geo_only(test_data_tmp_dir))
        target = create_target_geo_only(given)

        result = target.parse(given.feather_file)

        assert placed_pixel(result) == approx(KNOWN_ORTHOPHOTO_PIXEL, rel=1e-9)

    def test_attaches_the_orthophoto_mapping(self, test_data_tmp_dir: Path) -> None:
        """#Requirement https://openproject.platomo.de/wp/10404"""
        given = setup_default_geo_only(create_given_geo_only(test_data_tmp_dir))
        target = create_target_geo_only(given)

        result = target.parse(given.feather_file)

        assert result.tracks.georeference_metadata == ORTHOPHOTO_GEOREFERENCE
        assert result.is_geo_only

    def test_asks_for_the_mapping_in_the_declared_crs(
        self, test_data_tmp_dir: Path
    ) -> None:
        """#Requirement https://openproject.platomo.de/wp/10404"""
        given = setup_default_geo_only(create_given_geo_only(test_data_tmp_dir))
        target = create_target_geo_only(given)

        target.parse(given.feather_file)

        given.orthophoto_georeference.for_crs.assert_called_once_with(GEO_ONLY_CRS)

    def test_refuses_when_no_crs_is_declared(self, test_data_tmp_dir: Path) -> None:
        """#Requirement https://openproject.platomo.de/wp/10404"""
        given = setup_default_geo_only(
            create_given_geo_only(test_data_tmp_dir), declares_crs=False
        )
        target = create_target_geo_only(given)

        with pytest.raises(MissingGeoCoordinatesCrs, match=given.feather_file.name):
            target.parse(given.feather_file)

        given.orthophoto_georeference.for_crs.assert_not_called()

    @pytest.mark.parametrize("blank_crs", ["", "   ", None])
    def test_refuses_when_the_declared_crs_is_blank(
        self, test_data_tmp_dir: Path, blank_crs: str | None
    ) -> None:
        """#Requirement https://openproject.platomo.de/wp/10404"""
        given = setup_default_geo_only(
            create_given_geo_only(test_data_tmp_dir), declares_crs=False
        )
        sidecar_file = given.tmp_dir / "fusion_metadata.json"
        sidecar = json.loads(sidecar_file.read_text())
        sidecar[ottrk_format.GEO_COORDINATES] = {ottrk_format.CRS: blank_crs}
        sidecar_file.write_text(json.dumps(sidecar))
        target = create_target_geo_only(given)

        with pytest.raises(MissingGeoCoordinatesCrs):
            target.parse(given.feather_file)

        given.orthophoto_georeference.for_crs.assert_not_called()

    def test_places_detections_outside_the_orthophoto_without_clipping(
        self, test_data_tmp_dir: Path
    ) -> None:
        """#Requirement https://openproject.platomo.de/wp/10404"""
        given = setup_default_geo_only(
            create_given_geo_only(test_data_tmp_dir),
            geo_x=WEST_OF_ORTHOPHOTO_GEO_X,
        )
        target = create_target_geo_only(given)

        result = target.parse(given.feather_file)

        assert placed_pixel(result)[0] == approx(WEST_OF_ORTHOPHOTO_PIXEL_X, rel=1e-9)

    def test_counts_detections_outside_the_orthophoto(
        self, test_data_tmp_dir: Path
    ) -> None:
        """#Bug: the web UI crashed creating scene events for off-image detections.

        #Requirement https://openproject.platomo.de/wp/10404
        """
        given = setup_track_west_of_orthophoto(create_given_geo_only(test_data_tmp_dir))
        target = create_target_geo_only(given)

        result = target.parse(given.feather_file)
        events = SceneActionDetector().detect(result.tracks)

        assert len(events) == 2

    def test_refuses_without_an_orthophoto(self, test_data_tmp_dir: Path) -> None:
        """#Requirement https://openproject.platomo.de/wp/10404"""
        given = setup_default_geo_only(create_given_geo_only(test_data_tmp_dir))
        target = FeathersParser()

        with pytest.raises(OrthophotoRequired):
            target.parse(given.feather_file)

    def test_file_without_detections_is_geo_only_by_its_metadata(
        self, test_data_tmp_dir: Path
    ) -> None:
        """#Requirement https://openproject.platomo.de/wp/10404"""
        given = setup_empty_geo_only(create_given_geo_only(test_data_tmp_dir))
        target = create_target_geo_only(given)

        result = target.parse(given.feather_file)

        assert result.is_geo_only
        assert result.tracks.empty

    def test_track_file_is_not_geo_only(self, test_data_tmp_dir: Path) -> None:
        """#Requirement https://openproject.platomo.de/wp/10404"""
        given = setup_default_feathers_parser_with_georeference(test_data_tmp_dir)
        target = create_target()

        result = target.parse(given.feather_files[0])

        assert not result.is_geo_only

    def test_track_file_with_geo_columns_is_not_geo_only(
        self, test_data_tmp_dir: Path
    ) -> None:
        """#Requirement https://openproject.platomo.de/wp/10404"""
        given = setup_track_file_with_geo_columns(
            create_given_geo_only(test_data_tmp_dir)
        )
        target = create_target_geo_only(given)

        result = target.parse(given.feather_file)

        assert not result.is_geo_only

    def test_track_file_with_geo_columns_keeps_its_pixels(
        self, test_data_tmp_dir: Path
    ) -> None:
        """#Requirement https://openproject.platomo.de/wp/10404"""
        given = setup_track_file_with_geo_columns(
            create_given_geo_only(test_data_tmp_dir)
        )
        target = create_target_geo_only(given)

        result = target.parse(given.feather_file)

        assert placed_pixel(result) == CAMERA_PIXEL

    def test_track_file_with_geo_columns_keeps_its_own_georeference(
        self, test_data_tmp_dir: Path
    ) -> None:
        """#Requirement https://openproject.platomo.de/wp/10404"""
        given = setup_track_file_with_geo_columns(
            create_given_geo_only(test_data_tmp_dir)
        )
        target = create_target_geo_only(given)

        result = target.parse(given.feather_file)

        assert result.tracks.georeference_metadata == GEOREF_METADATA

    def test_track_file_with_geo_columns_does_not_ask_for_the_orthophoto(
        self, test_data_tmp_dir: Path
    ) -> None:
        """#Requirement https://openproject.platomo.de/wp/10404"""
        given = setup_track_file_with_geo_columns(
            create_given_geo_only(test_data_tmp_dir)
        )
        target = create_target_geo_only(given)

        target.parse(given.feather_file)

        given.orthophoto_georeference.for_crs.assert_not_called()

    def test_parse_files_reports_geo_only_per_file(
        self, test_data_tmp_dir: Path
    ) -> None:
        """#Requirement https://openproject.platomo.de/wp/10404"""
        given = setup_default_geo_only(create_given_geo_only(test_data_tmp_dir))
        target = create_target_geo_only(given)

        result = target.parse_files([given.feather_file])

        assert result.geo_only_per_file == [True]

    def test_parse_files_refuses_a_batch_mixing_geo_only_and_track_files(
        self, test_data_tmp_dir: Path
    ) -> None:
        """A load window can select fused and per-camera track files at once.

        #Requirement https://openproject.platomo.de/wp/10404
        """
        fused = setup_default_geo_only(
            create_given_geo_only(subfolder(test_data_tmp_dir, "output"))
        )
        camera = setup_track_file_with_geo_columns(
            create_given_geo_only(subfolder(test_data_tmp_dir, "OTCamera04"))
        )
        target = create_target_geo_only(fused)

        with pytest.raises(MixedTrackFiles):
            target.parse_files([camera.feather_file, fused.feather_file])


def subfolder(tmp_dir: Path, name: str) -> Path:
    folder = tmp_dir / name
    folder.mkdir()
    return folder
