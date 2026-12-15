import polars as pl
import pytest
from polars import DataFrame
from polars.testing import assert_frame_equal

from OTAnalytics.domain.otc_classes import OtcClasses
from OTAnalytics.domain.track import TRACK_CLASSIFICATION, TRACK_ID, Track
from OTAnalytics.plugin_datastore.polars_track_store import PolarsTrackDataset
from OTAnalytics.plugin_datastore.track_geometry_store.polars_geometry_store import (
    PolarsTrackGeometryDataset,
)
from OTAnalytics.plugin_number_of_tracks_to_be_validated.calculation_strategy import (
    DETECTION_RATE,
    DetectionRateByLength,
    DetectionRateByMaxConfidence,
    DetectionRateByPercentile,
)
from tests.unit.OTAnalytics.plugin_number_of_tracks_to_be_validated.conftest import (
    TRACK_ONE_FALSE_DETECTION_CLASS,
    TRACK_PERFECT,
)


@pytest.fixture
def track_data(
    track_perfect: Track,
    track_two_false_detection_classes: Track,
) -> DataFrame:
    dataset = PolarsTrackDataset.from_list(
        [track_perfect, track_two_false_detection_classes],
        PolarsTrackGeometryDataset.from_track_dataset,
    )
    return dataset.get_data()


class TestDetectionRateByPercentile:
    def test_calculate(self, track_data: DataFrame) -> None:
        """
        #Requirement https://openproject.platomo.de/projects/001-opentrafficcam-live/work_packages/6491/activity
        """  # noqa
        target = DetectionRateByPercentile()
        actual = target.calculate(track_data)
        # round due to inaccuracies in floating point arithmetic
        actual = actual.with_columns(pl.col(DETECTION_RATE).round(4))
        expected = DataFrame(
            [
                {
                    TRACK_ID: TRACK_PERFECT,
                    TRACK_CLASSIFICATION: OtcClasses.CAR,
                    DETECTION_RATE: 0.9,
                },
                {
                    TRACK_ID: TRACK_ONE_FALSE_DETECTION_CLASS,
                    TRACK_CLASSIFICATION: OtcClasses.CAR,
                    DETECTION_RATE: 0.6568,
                },
            ]
        )

        assert_frame_equal(actual, expected, check_row_order=False)


class TestDetectionRateByMaxConfidence:
    def test_calculate(self, track_data: DataFrame) -> None:
        """
        #Requirement https://openproject.platomo.de/projects/001-opentrafficcam-live/work_packages/6491/activity
        """  # noqa
        target = DetectionRateByMaxConfidence()
        actual = target.calculate(track_data)
        expected = DataFrame(
            [
                {
                    TRACK_ID: TRACK_PERFECT,
                    TRACK_CLASSIFICATION: OtcClasses.CAR,
                    DETECTION_RATE: 0.9,
                },
                {
                    TRACK_ID: TRACK_ONE_FALSE_DETECTION_CLASS,
                    TRACK_CLASSIFICATION: OtcClasses.CAR,
                    DETECTION_RATE: 0.9,
                },
            ]
        )

        assert_frame_equal(actual, expected, check_row_order=False)


class TestDetectionRateByLength:
    def test_calculate(self, track_data: DataFrame) -> None:
        """
        #Requirement https://openproject.platomo.de/projects/001-opentrafficcam-live/work_packages/6491/activity #noqa
        """  # noqa
        target = DetectionRateByLength()
        actual = target.calculate(track_data)
        expected = DataFrame(
            [
                {
                    TRACK_ID: TRACK_PERFECT,
                    TRACK_CLASSIFICATION: OtcClasses.CAR,
                    DETECTION_RATE: 1.0,
                },
                {
                    TRACK_ID: TRACK_ONE_FALSE_DETECTION_CLASS,
                    TRACK_CLASSIFICATION: OtcClasses.CAR,
                    DETECTION_RATE: 0.6,
                },
            ]
        )

        assert_frame_equal(actual, expected, check_row_order=False)
