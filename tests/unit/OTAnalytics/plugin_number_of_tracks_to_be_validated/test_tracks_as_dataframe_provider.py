from unittest.mock import Mock, PropertyMock

import pytest
from polars import DataFrame

from OTAnalytics.domain import track
from OTAnalytics.domain.track import Track, TrackId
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
def given_other_track_dataset(tracks: list[Track]) -> Mock:
    tracks_by_id = {given_track.id: given_track for given_track in tracks}
    given = Mock(spec=TrackDataset)
    type(given).empty = PropertyMock(return_value=False)
    given.get_for.side_effect = tracks_by_id.get
    given.as_list.side_effect = AssertionError("converted all tracks")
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
    assert actual.get_column(track.TRACK_ID).unique().to_list() == [expected.id.id]
    assert actual.get_column(track.OCCURRENCE).to_list() == [
        detection.occurrence for detection in expected.detections
    ]
    assert actual.get_column(track.CONFIDENCE).to_list() == [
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

    def test_provide_given_other_track_dataset_converts_only_given_tracks(
        self,
        given_other_track_dataset: Mock,
        track_perfect: Track,
        track_geometry_factory: TRACK_GEOMETRY_FACTORY,
    ) -> None:
        get_all_tracks = given_get_all_tracks(given_other_track_dataset, [])
        get_all_tracks.as_list.side_effect = AssertionError("converted all tracks")
        target = TracksAsDataFrameProvider(get_all_tracks, track_geometry_factory)

        actual = target.provide([track_perfect.id, TrackId("not-existing")])

        assert_detections_of(actual, track_perfect)

    def test_provide_given_other_track_dataset_without_given_tracks(
        self,
        given_other_track_dataset: Mock,
        tracks: list[Track],
        track_geometry_factory: TRACK_GEOMETRY_FACTORY,
    ) -> None:
        target = create_target(
            given_other_track_dataset, tracks, track_geometry_factory
        )

        actual = target.provide([TrackId("not-existing")])

        assert actual is None

    @pytest.mark.parametrize(
        "dataset_fixture",
        [
            "given_pandas_track_dataset",
            "given_polars_track_dataset",
            "given_other_track_dataset",
        ],
    )
    def test_provide_without_track_ids_builds_no_table(
        self,
        dataset_fixture: str,
        tracks: list[Track],
        track_geometry_factory: TRACK_GEOMETRY_FACTORY,
        request: pytest.FixtureRequest,
    ) -> None:
        dataset = request.getfixturevalue(dataset_fixture)
        get_all_tracks = given_get_all_tracks(dataset, tracks)
        target = TracksAsDataFrameProvider(get_all_tracks, track_geometry_factory)

        actual = target.provide([])

        assert actual is None
        get_all_tracks.as_dataset.assert_not_called()
