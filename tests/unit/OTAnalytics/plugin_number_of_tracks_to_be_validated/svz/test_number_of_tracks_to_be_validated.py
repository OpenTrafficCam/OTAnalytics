from unittest.mock import Mock

import polars as pl
import pytest
from polars import DataFrame
from polars.testing import assert_frame_equal

from OTAnalytics.domain.otc_classes import OtcClasses
from OTAnalytics.domain.track import TRACK_CLASSIFICATION, TRACK_ID, Track
from OTAnalytics.domain.track_dataset.track_dataset import TRACK_GEOMETRY_FACTORY
from OTAnalytics.plugin_datastore.track_store import PandasTrackDataset
from OTAnalytics.plugin_number_of_tracks_to_be_validated.calculation_strategy import (
    DETECTION_RATE,
)
from OTAnalytics.plugin_number_of_tracks_to_be_validated.metric_rates_builder import (
    MetricRatesBuilder,
)
from OTAnalytics.plugin_number_of_tracks_to_be_validated.svz.metric_rates import (
    SVZ_CLASSIFICATION,
)
from OTAnalytics.plugin_number_of_tracks_to_be_validated.svz.number_of_tracks_to_be_validated import (  # noqa
    SvzNumberOfTracksToBeValidated,
)
from tests.utils.builders.track_builder import create_track

TRACK_PEDESTRIAN = "track-pedestrian"

COORD = [(0, 0), (1, 1), (2, 2), (3, 3), (4, 4)]

TRACK_WITH_NO_ASSIGNMENT = "track-with-no-assignment"


@pytest.fixture
def track_with_no_assignment() -> Track:
    return create_track(
        track_id=TRACK_WITH_NO_ASSIGNMENT,
        coord=COORD,
        start_second=0,
        track_class=OtcClasses.BICYCLIST,
        detection_classes=[
            OtcClasses.BICYCLIST,
            OtcClasses.BICYCLIST,
            OtcClasses.BICYCLIST,
            OtcClasses.BICYCLIST,
            OtcClasses.BICYCLIST,
        ],
        confidences=[0.8, 0.9, 0.8, 0.88, 0.7],
    )


@pytest.fixture
def track_pedestrian() -> Track:
    return create_track(
        track_id=TRACK_PEDESTRIAN,
        coord=COORD,
        start_second=0,
        track_class=OtcClasses.PEDESTRIAN,
        detection_classes=[
            OtcClasses.PEDESTRIAN,
            OtcClasses.BICYCLIST,
            OtcClasses.PEDESTRIAN,
            OtcClasses.PEDESTRIAN,
            OtcClasses.BICYCLIST,
        ],
        confidences=[0.8, 0.9, 0.8, 0.88, 0.7],
    )


@pytest.fixture
def given_track_dataset(
    track_perfect: Track,
    track_two_false_detection_classes: Track,
    track_with_no_assignment: Track,
    track_pedestrian: Track,
    track_geometry_factory: TRACK_GEOMETRY_FACTORY,
) -> PandasTrackDataset:
    return PandasTrackDataset.from_list(
        [
            track_perfect,
            track_two_false_detection_classes,
            track_with_no_assignment,
            track_pedestrian,
        ],
        track_geometry_factory,
    )


def to_polars(dataset: PandasTrackDataset, tracks: list[Track]) -> DataFrame:
    data = pl.from_pandas(dataset.get_data().reset_index())
    track_ids = [track.id.id for track in tracks]
    return data.filter(pl.col(TRACK_ID).is_in(track_ids))


@pytest.fixture
def given_tracks_provider(
    given_track_dataset: PandasTrackDataset,
    track_perfect: Track,
    track_two_false_detection_classes: Track,
    track_pedestrian: Track,
) -> Mock:
    given = Mock()
    given.provide.return_value = to_polars(
        given_track_dataset,
        [track_perfect, track_two_false_detection_classes, track_pedestrian],
    )
    return given


@pytest.fixture
def given_tracks_assigned_to_all_flows(
    track_perfect: Track,
    track_two_false_detection_classes: Track,
    track_pedestrian: Track,
) -> Mock:
    use_case = Mock()
    use_case.get_ids.return_value = [
        track_perfect.id,
        track_two_false_detection_classes.id,
        track_pedestrian.id,
    ]
    return use_case


@pytest.fixture
def given_detection_rate_strategy(
    track_perfect: Track,
    track_two_false_detection_classes: Track,
    track_pedestrian: Track,
) -> Mock:
    strategy = Mock()
    data = DataFrame(
        [
            {
                TRACK_ID: track_perfect.id.id,
                TRACK_CLASSIFICATION: track_perfect.classification,
                DETECTION_RATE: 0.95,
            },
            {
                TRACK_ID: track_two_false_detection_classes.id.id,
                TRACK_CLASSIFICATION: track_two_false_detection_classes.classification,
                DETECTION_RATE: 0.79,
            },
        ]
    )
    strategy.calculate.return_value = data
    return strategy


@pytest.fixture
def given_rates_builder() -> MetricRatesBuilder:
    return MetricRatesBuilder(SVZ_CLASSIFICATION)


@pytest.fixture
def expected_tracks_assigned_to_flows_dataframe(
    given_track_dataset: PandasTrackDataset,
    track_perfect: Track,
    track_two_false_detection_classes: Track,
) -> DataFrame:
    return to_polars(
        given_track_dataset, [track_perfect, track_two_false_detection_classes]
    )


class TestSvzNumberOfTracksToBeValidated:
    def test_calculate(
        self,
        given_tracks_provider: Mock,
        given_tracks_assigned_to_all_flows: Mock,
        given_detection_rate_strategy: Mock,
        given_rates_builder: MetricRatesBuilder,
        track_perfect: Track,
        track_two_false_detection_classes: Track,
        expected_tracks_assigned_to_flows_dataframe: DataFrame,
    ) -> None:
        """
        #Requirement https://openproject.platomo.de/projects/001-opentrafficcam-live/work_packages/6491/activity #noqa
        """  # noqa
        target = SvzNumberOfTracksToBeValidated(
            tracks_provider=given_tracks_provider,
            tracks_assigned_to_all_flows=given_tracks_assigned_to_all_flows,
            detection_rate_strategy=given_detection_rate_strategy,
            metric_rates_builder=given_rates_builder,
        )

        actual = target.calculate()
        assert actual == 1
        given_tracks_assigned_to_all_flows.get_ids.assert_called_once()
        given_detection_rate_strategy.calculate.assert_called_once()
        self.assert_strategy_called_with_tracks_assigned_to_flows(
            given_detection_rate_strategy, expected_tracks_assigned_to_flows_dataframe
        )
        given_tracks_provider.provide.assert_called_once_with(
            given_tracks_assigned_to_all_flows.get_ids.return_value
        )

    def test_calculate_without_tracks(
        self,
        given_tracks_assigned_to_all_flows: Mock,
        given_detection_rate_strategy: Mock,
        given_rates_builder: MetricRatesBuilder,
    ) -> None:
        tracks_provider = Mock()
        tracks_provider.provide.return_value = None
        target = SvzNumberOfTracksToBeValidated(
            tracks_provider=tracks_provider,
            tracks_assigned_to_all_flows=given_tracks_assigned_to_all_flows,
            detection_rate_strategy=given_detection_rate_strategy,
            metric_rates_builder=given_rates_builder,
        )

        assert target.calculate() == 0
        given_detection_rate_strategy.calculate.assert_not_called()

    @pytest.mark.parametrize(
        "detection_rate, expected",
        [
            (0.8949, 1),
            (0.8951, 0),
            (0.9000, 0),
        ],
    )
    def test_calculate_compares_rates_at_svz_precision(
        self,
        given_tracks_provider: Mock,
        given_tracks_assigned_to_all_flows: Mock,
        given_rates_builder: MetricRatesBuilder,
        detection_rate: float,
        expected: int,
    ) -> None:
        """A rate rounding up to the SVZ rate of cars needs no validation."""
        strategy = Mock()
        strategy.calculate.return_value = DataFrame(
            [
                {
                    TRACK_ID: "car",
                    TRACK_CLASSIFICATION: OtcClasses.CAR,
                    DETECTION_RATE: detection_rate,
                }
            ]
        )
        target = SvzNumberOfTracksToBeValidated(
            tracks_provider=given_tracks_provider,
            tracks_assigned_to_all_flows=given_tracks_assigned_to_all_flows,
            detection_rate_strategy=strategy,
            metric_rates_builder=given_rates_builder,
        )

        assert target.calculate() == expected

    def assert_strategy_called_with_tracks_assigned_to_flows(
        self, detection_rate_strategy: Mock, expected: DataFrame
    ) -> None:
        actual = detection_rate_strategy.calculate.call_args[0][0]
        assert_frame_equal(actual, expected)
