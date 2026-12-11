"""Tests for the convert_ottrk_to_feathers module."""

import shutil
from dataclasses import dataclass
from pathlib import Path
from unittest.mock import Mock

import polars as pl
from polars.testing import assert_frame_equal

import OTAnalytics.plugin_parser.ottrk_dataformat as ottrk_format
from OTAnalytics.application.parser.track_parser import (
    DetectionMetadata,
    TrackParseResult,
)
from OTAnalytics.domain import track
from OTAnalytics.domain.georeference import GeoreferenceMetadata
from OTAnalytics.domain.video import VideoMetadata
from OTAnalytics.plugin_datastore.polars_track_store import PolarsTrackDataset
from OTAnalytics.plugin_parser.convert_ottrk_to_feathers import (
    KEY_DETECTION_CLASSES,
    KEY_DETECTION_METADATA,
    convert_ottrk_to_feather,
    create_metadata_dict,
)
from OTAnalytics.plugin_parser.feathers_parser import FeathersParser
from OTAnalytics.plugin_parser.json_parser import parse_json

TRACK_FILE_STEM = "Testvideo_Cars-Cyclist_FR20_2020-01-01_00-00-00"
FEATHER_WRITTEN_BY_PANDAS = "feather_written_by_pandas"

GIVEN_METADATA = GeoreferenceMetadata(
    geo_min_x=449199.0,
    geo_min_y=5699274.0,
    geo_max_x=449294.0,
    geo_max_y=5699370.0,
    birds_eye_view_width=983,
    birds_eye_view_height=983,
    padding=20,
    crs="EPSG:25833",
)


def _make_parse_result(
    georeference_metadata: GeoreferenceMetadata | None,
) -> TrackParseResult:
    tracks = Mock()
    tracks.georeference_metadata = georeference_metadata
    return TrackParseResult(
        tracks=tracks,
        detection_metadata=DetectionMetadata(frozenset(["car"])),
        video_metadata=Mock(spec=VideoMetadata),
    )


class TestCreateMetadataDict:
    def test_includes_georeference_metadata_when_present(self) -> None:
        parse_result = _make_parse_result(GIVEN_METADATA)

        result = create_metadata_dict(parse_result)

        assert ottrk_format.GEOREFERENCE in result
        geo = result[ottrk_format.GEOREFERENCE]
        bounds = geo[ottrk_format.GEO_BOUNDS]
        bev_size = geo[ottrk_format.BIRDS_EYE_VIEW_SIZE]
        assert bounds[ottrk_format.GEO_BOUNDS_MIN_X] == GIVEN_METADATA.geo_min_x
        assert bounds[ottrk_format.GEO_BOUNDS_MIN_Y] == GIVEN_METADATA.geo_min_y
        assert bounds[ottrk_format.GEO_BOUNDS_MAX_X] == GIVEN_METADATA.geo_max_x
        assert bounds[ottrk_format.GEO_BOUNDS_MAX_Y] == GIVEN_METADATA.geo_max_y
        assert (
            bev_size[ottrk_format.BIRDS_EYE_VIEW_WIDTH]
            == GIVEN_METADATA.birds_eye_view_width
        )
        assert (
            bev_size[ottrk_format.BIRDS_EYE_VIEW_HEIGHT]
            == GIVEN_METADATA.birds_eye_view_height
        )
        assert geo[ottrk_format.BEV_PADDING] == GIVEN_METADATA.padding
        assert geo[ottrk_format.CRS] == GIVEN_METADATA.crs

    def test_omits_georeference_metadata_when_none(self) -> None:
        parse_result = _make_parse_result(None)

        result = create_metadata_dict(parse_result)

        assert ottrk_format.GEOREFERENCE not in result


GEO_COORDINATES_CRS = "EPSG:25833"


@dataclass
class Given:
    geo_coordinates_crs: str | None


def create_given() -> Given:
    return Given(geo_coordinates_crs=None)


def setup_with_geo_coordinates_crs(given: Given) -> Given:
    given.geo_coordinates_crs = GEO_COORDINATES_CRS
    return given


def create_parse_result(given: Given) -> TrackParseResult:
    tracks = Mock()
    tracks.georeference_metadata = None
    return TrackParseResult(
        tracks=tracks,
        detection_metadata=DetectionMetadata(frozenset({"car"})),
        video_metadata=Mock(spec=VideoMetadata),
        geo_coordinates_crs=given.geo_coordinates_crs,
    )


class TestCreateMetadataDictGeoCoordinates:
    def test_writes_crs_of_geo_coordinates(self) -> None:
        given = setup_with_geo_coordinates_crs(create_given())

        actual = create_metadata_dict(create_parse_result(given))

        assert actual[ottrk_format.GEO_COORDINATES] == {
            ottrk_format.CRS: GEO_COORDINATES_CRS
        }

    def test_omits_geo_coordinates_without_a_crs(self) -> None:
        given = create_given()

        actual = create_metadata_dict(create_parse_result(given))

        assert ottrk_format.GEO_COORDINATES not in actual


def convert_copy_of_track_file(test_data_dir: Path, tmp_path: Path) -> Path:
    ottrk_file = tmp_path / f"{TRACK_FILE_STEM}.ottrk"
    shutil.copy(test_data_dir / ottrk_file.name, ottrk_file)
    convert_ottrk_to_feather(ottrk_file)
    return ottrk_file


def feather_written_by_pandas(test_data_dir: Path) -> Path:
    return test_data_dir / FEATHER_WRITTEN_BY_PANDAS / f"{TRACK_FILE_STEM}.feather"


def without_input_file(data: pl.DataFrame) -> pl.DataFrame:
    """The input file is the path of the converted ottrk file. It differs between
    the reference written by pandas and the file converted in a test."""
    return data.drop(track.INPUT_FILE)


def with_detection_classes_as_set(metadata: dict) -> dict:
    """Detection classes are written in the iteration order of a frozenset."""
    detection_metadata = metadata[KEY_DETECTION_METADATA]
    classes = frozenset(detection_metadata[KEY_DETECTION_CLASSES])
    return {
        **metadata,
        KEY_DETECTION_METADATA: {
            **detection_metadata,
            KEY_DETECTION_CLASSES: classes,
        },
    }


class TestConvertOttrkToFeather:
    """The feather cache written by the polars implementation must equal the one
    written by the former pandas implementation."""

    def test_writes_data_like_former_pandas_implementation(
        self, test_data_dir: Path, tmp_path: Path
    ) -> None:
        ottrk_file = convert_copy_of_track_file(test_data_dir, tmp_path)

        actual = pl.read_ipc(ottrk_file.with_suffix(".feather"))

        expected = pl.read_ipc(feather_written_by_pandas(test_data_dir))
        assert_frame_equal(
            without_input_file(actual), without_input_file(expected), check_exact=True
        )
        assert actual.get_column(track.INPUT_FILE).unique().to_list() == [
            str(ottrk_file)
        ]

    def test_writes_metadata_like_former_pandas_implementation(
        self, test_data_dir: Path, tmp_path: Path
    ) -> None:
        ottrk_file = convert_copy_of_track_file(test_data_dir, tmp_path)

        actual = parse_json(tmp_path / f"{TRACK_FILE_STEM}_metadata.json")

        reference_dir = test_data_dir / FEATHER_WRITTEN_BY_PANDAS
        expected = parse_json(reference_dir / f"{TRACK_FILE_STEM}_metadata.json")
        assert with_detection_classes_as_set(actual) == with_detection_classes_as_set(
            expected
        )
        assert ottrk_file.exists()

    def test_feather_written_by_pandas_loads_like_converted_one(
        self, test_data_dir: Path, tmp_path: Path
    ) -> None:
        ottrk_file = convert_copy_of_track_file(test_data_dir, tmp_path)

        actual = FeathersParser().parse(feather_written_by_pandas(test_data_dir))

        expected = FeathersParser().parse(ottrk_file)
        assert isinstance(actual.tracks, PolarsTrackDataset)
        assert isinstance(expected.tracks, PolarsTrackDataset)
        assert len(actual.tracks) == len(expected.tracks) > 0
        assert_frame_equal(
            without_input_file(actual.tracks.get_data()),
            without_input_file(expected.tracks.get_data()),
            check_exact=True,
        )
        assert actual.detection_metadata == expected.detection_metadata
        assert actual.video_metadata == expected.video_metadata
