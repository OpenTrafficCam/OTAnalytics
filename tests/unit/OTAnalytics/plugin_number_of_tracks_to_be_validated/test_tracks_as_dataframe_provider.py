from unittest.mock import Mock, PropertyMock

import pytest
from pandas import DataFrame

from OTAnalytics.domain import track
from OTAnalytics.domain.track import Track
from OTAnalytics.domain.track_dataset.track_dataset import (
    TRACK_GEOMETRY_FACTORY,
    TrackDataset,
)
from OTAnalytics.plugin_datastore.polars_track_store import PolarsTrackDataset
from OTAnalytics.plugin_datastore.track_geometry_store.polars_geometry_store import (
    PolarsTrackGeometryDataset,
)
from OTAnalytics.plugin_datastore.track_store import PandasTrackDataset
from OTAnalytics.plugin_number_of_tracks_to_be_validated.tracks_as_dataframe_provider import (  # noqa
    TracksAsDataFrameProvider,
)


def given_get_all_tracks(dataset: TrackDataset, tracks: list[Track]) -> Mock:
    given = Mock()
    given.as_dataset.return_value = dataset
    given.as_list.return_value = tracks
    return given


@pytest.fixture
def tracks(
    track_perfect: Track, track_two_false_detection_classes: Track
) -> list[Track]:
    return [track_perfect, track_two_false_detection_classes]


@pytest.fixture
def given_empty_track_dataset() -> Mock:
    given = Mock(spec=TrackDataset)
    type(given).empty = PropertyMock(return_value=True)
    return given


@pytest.fixture
def given_pandas_track_dataset(
    tracks: list[Track], track_geometry_factory: TRACK_GEOMETRY_FACTORY
) -> PandasTrackDataset:
    return PandasTrackDataset.from_list(tracks, track_geometry_factory)


@pytest.fixture
def given_polars_track_dataset(tracks: list[Track]) -> PolarsTrackDataset:
    return PolarsTrackDataset.from_list(
        tracks, PolarsTrackGeometryDataset.from_track_dataset
    )


@pytest.fixture
def given_other_track_dataset() -> Mock:
    given = Mock(spec=TrackDataset)
    type(given).empty = PropertyMock(return_value=False)
    return given


def create_target(
    dataset: TrackDataset,
    tracks: list[Track],
    track_geometry_factory: TRACK_GEOMETRY_FACTORY,
) -> TracksAsDataFrameProvider:
    return TracksAsDataFrameProvider(
        get_all_tracks=given_get_all_tracks(dataset, tracks),
        track_geometry_factory=track_geometry_factory,
    )


def assert_detections_of(actual: DataFrame | None, expected: Track) -> None:
    assert actual is not None
    detections = actual.reset_index()
    assert detections[track.TRACK_ID].unique().tolist() == [expected.id.id]
    assert detections[track.OCCURRENCE].tolist() == [
        detection.occurrence for detection in expected.detections
    ]
    assert detections[track.CONFIDENCE].tolist() == [
        detection.confidence for detection in expected.detections
    ]


class TestTracksAsDataFrameProvider:
    def test_provide_given_empty_dataset(
        self,
        given_empty_track_dataset: Mock,
        track_perfect: Track,
        track_geometry_factory: TRACK_GEOMETRY_FACTORY,
    ) -> None:
        """
        #Requirement https://openproject.platomo.de/projects/001-opentrafficcam-live/work_packages/6491/activity #noqa
        """  # noqa
        target = create_target(given_empty_track_dataset, [], track_geometry_factory)

        actual = target.provide([track_perfect.id])

        assert actual is None

    def test_provide_given_pandas_track_dataset(
        self,
        given_pandas_track_dataset: PandasTrackDataset,
        tracks: list[Track],
        track_perfect: Track,
        track_geometry_factory: TRACK_GEOMETRY_FACTORY,
    ) -> None:
        """
        #Requirement https://openproject.platomo.de/projects/001-opentrafficcam-live/work_packages/6491/activity #noqa
        """  # noqa
        target = create_target(
            given_pandas_track_dataset, tracks, track_geometry_factory
        )

        actual = target.provide([track_perfect.id])

        assert_detections_of(actual, track_perfect)

    def test_provide_given_polars_track_dataset(
        self,
        given_polars_track_dataset: PolarsTrackDataset,
        tracks: list[Track],
        track_perfect: Track,
        track_geometry_factory: TRACK_GEOMETRY_FACTORY,
    ) -> None:
        target = create_target(
            given_polars_track_dataset, tracks, track_geometry_factory
        )

        actual = target.provide([track_perfect.id])

        assert_detections_of(actual, track_perfect)

    def test_provide_given_other_track_dataset(
        self,
        given_other_track_dataset: Mock,
        tracks: list[Track],
        track_perfect: Track,
        track_geometry_factory: TRACK_GEOMETRY_FACTORY,
    ) -> None:
        """
        #Requirement https://openproject.platomo.de/projects/001-opentrafficcam-live/work_packages/6491/activity #noqa
        """  # noqa
        target = create_target(
            given_other_track_dataset, tracks, track_geometry_factory
        )

        actual = target.provide([track_perfect.id])

        assert_detections_of(actual, track_perfect)
