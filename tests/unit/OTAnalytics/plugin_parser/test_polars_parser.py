from dataclasses import dataclass
from datetime import datetime, timezone

import polars as pl
import pytest

from OTAnalytics.domain import track
from OTAnalytics.domain.track import TrackId
from OTAnalytics.plugin_datastore.polars_track_store import (
    POLARS_TRACK_GEOMETRY_FACTORY,
    PolarsByMaxConfidence,
    PolarsTrackDataset,
)
from OTAnalytics.plugin_datastore.track_geometry_store.polars_geometry_store import (
    PolarsTrackGeometryDataset,
)
from OTAnalytics.plugin_parser import ottrk_dataformat
from OTAnalytics.plugin_parser.otvision_parser import (
    DEFAULT_TRACK_LENGTH_LIMIT,
    TrackLengthLimit,
)
from OTAnalytics.plugin_parser.polars_parser import (
    PolarsDetectionParser,
    seconds_to_datetime,
)
from tests.utils.assertions import assert_equal_track_properties
from tests.utils.builders.track_builder import (
    TrackBuilder,
    track_builder_with_sample_data,
)


@pytest.fixture
def track_geometry_factory() -> POLARS_TRACK_GEOMETRY_FACTORY:
    return PolarsTrackGeometryDataset.from_track_dataset


def create_parser(
    track_length_limit: TrackLengthLimit = DEFAULT_TRACK_LENGTH_LIMIT,
) -> PolarsDetectionParser:
    return PolarsDetectionParser(
        PolarsByMaxConfidence(),
        PolarsTrackGeometryDataset.from_track_dataset,
        track_length_limit=track_length_limit,
    )


class TestPolarsDetectionParser:
    def test_parse_tracks(
        self, track_geometry_factory: POLARS_TRACK_GEOMETRY_FACTORY
    ) -> None:
        input_file = "tests/data/tracks.ottrk"
        track_builder = track_builder_with_sample_data(input_file)
        detections: list[dict] = track_builder.build_serialized_detections()
        metadata_video = track_builder.get_metadata()[ottrk_dataformat.VIDEO]
        parser = create_parser()

        result_sorted_input = parser.parse_tracks(
            detections, metadata_video, input_file
        ).as_list()
        unsorted_detections = [detections[-1], detections[0]] + detections[1:-1]
        result_unsorted_input = parser.parse_tracks(
            unsorted_detections, metadata_video, input_file
        ).as_list()

        expected = PolarsTrackDataset.from_list(
            [track_builder.build_track()], track_geometry_factory
        ).as_list()
        assert len(result_sorted_input) == len(expected) == 1
        assert len(result_unsorted_input) == 1
        for actual, expected_track in zip(result_sorted_input, expected):
            assert_equal_track_properties(actual, expected_track)
        for actual, expected_track in zip(result_unsorted_input, expected):
            assert_equal_track_properties(actual, expected_track)

    @pytest.mark.parametrize(
        "track_length_limit",
        [
            TrackLengthLimit(20, 12000),
            TrackLengthLimit(0, 4),
        ],
    )
    def test_parse_tracks_consider_track_length_limit(
        self, track_length_limit: TrackLengthLimit
    ) -> None:
        input_file = "tests/data/tracks.ottrk"
        track_builder = track_builder_with_sample_data(input_file)
        parser = create_parser(track_length_limit)
        detections: list[dict] = track_builder.build_serialized_detections()
        metadata_video = track_builder.get_metadata()[ottrk_dataformat.VIDEO]

        actual = parser.parse_tracks(detections, metadata_video, input_file)

        assert len(actual.as_list()) == 0

    def test_can_parse_tracks_with_empty_detections(self) -> None:
        track_builder = TrackBuilder()

        actual = create_parser().parse_tracks(
            detections=[],
            metadata_video=track_builder.get_metadata()[ottrk_dataformat.VIDEO],
            input_file=track_builder.input_file,
        )

        assert actual.empty
        assert isinstance(actual, PolarsTrackDataset)

    def test_parse_dataframe(self) -> None:
        detections = [
            _make_detection(frame=2, track_id=7, classification="truck"),
            _make_detection(frame=1, track_id=7, classification="car"),
            _make_detection(frame=1, track_id=10),
            _make_detection(frame=2, track_id=10),
            _make_detection(frame=3, track_id=7, classification="car"),
        ]

        actual = create_parser().parse_dataframe(
            detections,
            SAMPLE_METADATA_VIDEO,
            "cam.ottrk",
            id_generator=lambda raw_id: TrackId(f"run#{raw_id}"),
        )

        expected_track_ids = ["run#10", "run#10", "run#7", "run#7", "run#7"]
        assert actual.get_column(track.TRACK_ID).to_list() == expected_track_ids
        assert (
            actual.get_column(track.ORIGINAL_TRACK_ID).to_list() == expected_track_ids
        )
        assert actual.get_column(track.FRAME).to_list() == [1, 2, 1, 2, 3]
        assert actual.get_column(track.CLASSIFICATION).to_list() == [
            "car",
            "car",
            "car",
            "truck",
            "car",
        ]
        assert actual.get_column(track.VIDEO_NAME).unique().to_list() == ["cam.mp4"]
        assert actual.get_column(track.INPUT_FILE).unique().to_list() == ["cam.ottrk"]
        assert actual.schema[track.OCCURRENCE] == pl.Datetime("us", "UTC")
        assert actual.get_column(track.OCCURRENCE).to_list()[0] == datetime(
            2023, 11, 14, 22, 13, 21, tzinfo=timezone.utc
        )
        assert track.INTERPOLATED_DETECTION in actual.columns
        assert track.TRACK_CLASSIFICATION not in actual.columns


class TestSecondsToDatetime:
    @pytest.mark.parametrize(
        "seconds",
        [
            0.0,
            1577836800.0,
            1577836800.05,
            1684915200.1,
            1684915200.0000005,
            1684915200.0000015,
            1684915200.9999996,
            1684916099.95,
            1700000000.123456789,
        ],
    )
    def test_matches_python_datetime_from_timestamp(self, seconds: float) -> None:
        actual = pl.select(seconds_to_datetime(pl.lit(seconds, dtype=pl.Float64)))

        assert actual.item() == datetime.fromtimestamp(seconds, tz=timezone.utc)

    def test_accepts_integer_seconds(self) -> None:
        actual = pl.select(seconds_to_datetime(pl.lit(1577836800, dtype=pl.Int64)))

        assert actual.item() == datetime(2020, 1, 1, tzinfo=timezone.utc)


GEO_X_VALUE = 449245.82
GEO_Y_VALUE = 5699325.96

SAMPLE_METADATA_VIDEO = {
    ottrk_dataformat.FILENAME: "cam",
    ottrk_dataformat.FILETYPE: ".mp4",
}


@dataclass
class GeoParserGiven:
    detections_with_geo: list[dict]
    detections_without_geo: list[dict]


def _make_detection(
    frame: int,
    track_id: int,
    classification: str = "car",
    extra: dict[str, float] | None = None,
) -> dict:
    """Creates a detection dict with standard fields plus optional extras."""
    return {
        ottrk_dataformat.CLASS: classification,
        ottrk_dataformat.CONFIDENCE: 0.9,
        ottrk_dataformat.X: float(frame * 10),
        ottrk_dataformat.Y: float(frame * 10),
        ottrk_dataformat.W: 0.0,
        ottrk_dataformat.H: 0.0,
        ottrk_dataformat.FRAME: frame,
        ottrk_dataformat.OCCURRENCE: float(1_700_000_000 + frame),
        ottrk_dataformat.INTERPOLATED_DETECTION: False,
        ottrk_dataformat.TRACK_ID: track_id,
        **(extra or {}),
    }


def create_geo_parser_given() -> GeoParserGiven:
    """Creates a GeoParserGiven with detection dicts with and without geo."""
    detections_with_geo = [
        _make_detection(
            frame=i,
            track_id=1,
            extra={
                ottrk_dataformat.GEO_X: GEO_X_VALUE,
                ottrk_dataformat.GEO_Y: GEO_Y_VALUE,
            },
        )
        for i in range(1, 5)
    ]
    detections_without_geo = [_make_detection(frame=i, track_id=1) for i in range(1, 5)]
    return GeoParserGiven(
        detections_with_geo=detections_with_geo,
        detections_without_geo=detections_without_geo,
    )


class TestPolarsDetectionParserGeoCoordinates:
    def test_geo_coordinates_mapped_when_present(self) -> None:
        given = create_geo_parser_given()
        actual = create_parser().parse_tracks(
            given.detections_with_geo, SAMPLE_METADATA_VIDEO, "cam.ottrk"
        )
        tracks = actual.as_list()
        assert len(tracks) == 1
        first_detection = tracks[0].detections[0]
        assert first_detection.geo_x == GEO_X_VALUE
        assert first_detection.geo_y == GEO_Y_VALUE

    def test_geo_coordinates_absent_when_not_in_source(self) -> None:
        given = create_geo_parser_given()
        actual = create_parser().parse_tracks(
            given.detections_without_geo, SAMPLE_METADATA_VIDEO, "cam.ottrk"
        )
        tracks = actual.as_list()
        assert len(tracks) == 1
        first_detection = tracks[0].detections[0]
        assert first_detection.geo_x is None
        assert first_detection.geo_y is None
