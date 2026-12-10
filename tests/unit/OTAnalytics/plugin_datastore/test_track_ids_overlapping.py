from collections.abc import Callable
from datetime import datetime, timezone
from unittest.mock import patch

import polars as pl
import pytest

from OTAnalytics.domain.otc_classes import OtcClasses
from OTAnalytics.domain.track import Track, TrackId
from OTAnalytics.domain.track_dataset.track_dataset import TrackDataset, TrackIdSet
from OTAnalytics.plugin_datastore.filter_polars_track_dataset import (
    FilterByClassPolarsTrackDataset,
)
from OTAnalytics.plugin_datastore.polars_track_id_set import PolarsTrackIdSet
from OTAnalytics.plugin_datastore.polars_track_store import PolarsTrackDataset
from OTAnalytics.plugin_datastore.python_track_store import (
    PythonTrackDataset,
    PythonTrackIdSet,
)
from OTAnalytics.plugin_datastore.track_geometry_store.polars_geometry_store import (
    PolarsTrackGeometryDataset,
)
from OTAnalytics.plugin_datastore.track_geometry_store.shapely_store import (
    ShapelyTrackGeometryDataset,
)
from OTAnalytics.plugin_datastore.track_store import PandasTrackDataset

DatasetFactory = Callable[[list[Track]], TrackDataset]
TrackIdSetFactory = Callable[[set[TrackId]], TrackIdSet]

# car_track has detections at second 1 and 2, pedestrian_track at second 1 to 3.
SECOND_0 = datetime(2020, 1, 1, 0, 0, 0, tzinfo=timezone.utc)
SECOND_1 = datetime(2020, 1, 1, 0, 0, 1, tzinfo=timezone.utc)
SECOND_2_5 = datetime(2020, 1, 1, 0, 0, 2, 500_000, tzinfo=timezone.utc)
SECOND_3 = datetime(2020, 1, 1, 0, 0, 3, tzinfo=timezone.utc)
SECOND_4 = datetime(2020, 1, 1, 0, 0, 4, tzinfo=timezone.utc)

DATASETS: dict[str, tuple[DatasetFactory, TrackIdSetFactory]] = {
    "polars": (
        lambda tracks: PolarsTrackDataset.from_list(
            tracks, PolarsTrackGeometryDataset.from_track_dataset
        ),
        lambda ids: PolarsTrackIdSet(ids),
    ),
    "filter_by_class_polars": (
        lambda tracks: FilterByClassPolarsTrackDataset(
            PolarsTrackDataset.from_list(
                tracks, PolarsTrackGeometryDataset.from_track_dataset
            ),
            include_classes=frozenset(),
            exclude_classes=frozenset(),
        ),
        lambda ids: PolarsTrackIdSet(ids),
    ),
    "python": (
        lambda tracks: PythonTrackDataset.from_list(
            tracks, ShapelyTrackGeometryDataset.from_track_dataset
        ),
        lambda ids: PythonTrackIdSet(ids),
    ),
    "pandas": (
        lambda tracks: PandasTrackDataset.from_list(
            tracks, ShapelyTrackGeometryDataset.from_track_dataset
        ),
        lambda ids: PythonTrackIdSet(ids),
    ),
}


@pytest.fixture(params=list(DATASETS), ids=str)
def implementation(
    request: pytest.FixtureRequest,
) -> tuple[DatasetFactory, TrackIdSetFactory]:
    return DATASETS[request.param]


@pytest.fixture
def create_dataset(
    implementation: tuple[DatasetFactory, TrackIdSetFactory],
) -> DatasetFactory:
    return implementation[0]


@pytest.fixture
def create_ids(
    implementation: tuple[DatasetFactory, TrackIdSetFactory],
) -> TrackIdSetFactory:
    return implementation[1]


def ids_of(track_ids: TrackIdSet) -> set[str]:
    return {track_id.id for track_id in track_ids}


class TestTrackIdsOverlapping:
    def test_includes_tracks_overlapping_window(
        self, create_dataset: DatasetFactory, car_track: Track, pedestrian_track: Track
    ) -> None:
        dataset = create_dataset([car_track, pedestrian_track])

        result = dataset.track_ids_overlapping(SECOND_2_5, SECOND_4)

        assert ids_of(result) == {pedestrian_track.id.id}

    def test_includes_tracks_ending_at_window_start(
        self, create_dataset: DatasetFactory, car_track: Track, pedestrian_track: Track
    ) -> None:
        dataset = create_dataset([car_track, pedestrian_track])

        result = dataset.track_ids_overlapping(SECOND_3, SECOND_4)

        assert ids_of(result) == {pedestrian_track.id.id}

    def test_includes_tracks_starting_at_window_end(
        self, create_dataset: DatasetFactory, car_track: Track, pedestrian_track: Track
    ) -> None:
        dataset = create_dataset([car_track, pedestrian_track])

        result = dataset.track_ids_overlapping(SECOND_0, SECOND_1)

        assert ids_of(result) == {car_track.id.id, pedestrian_track.id.id}

    def test_excludes_tracks_outside_window(
        self, create_dataset: DatasetFactory, car_track: Track, pedestrian_track: Track
    ) -> None:
        dataset = create_dataset([car_track, pedestrian_track])

        result = dataset.track_ids_overlapping(
            SECOND_4, datetime(2020, 1, 1, 0, 0, 5, tzinfo=timezone.utc)
        )

        assert len(result) == 0

    def test_open_start_includes_tracks_starting_before_end(
        self, create_dataset: DatasetFactory, car_track: Track, pedestrian_track: Track
    ) -> None:
        dataset = create_dataset([car_track, pedestrian_track])

        result = dataset.track_ids_overlapping(None, SECOND_1)

        assert ids_of(result) == {car_track.id.id, pedestrian_track.id.id}

    def test_open_end_includes_tracks_ending_after_start(
        self, create_dataset: DatasetFactory, car_track: Track, pedestrian_track: Track
    ) -> None:
        dataset = create_dataset([car_track, pedestrian_track])

        result = dataset.track_ids_overlapping(SECOND_2_5, None)

        assert ids_of(result) == {pedestrian_track.id.id}

    def test_open_window_includes_all_tracks(
        self, create_dataset: DatasetFactory, car_track: Track, pedestrian_track: Track
    ) -> None:
        dataset = create_dataset([car_track, pedestrian_track])

        result = dataset.track_ids_overlapping(None, None)

        assert ids_of(result) == {car_track.id.id, pedestrian_track.id.id}

    def test_open_window_restricts_to_given_track_ids(
        self,
        create_dataset: DatasetFactory,
        create_ids: TrackIdSetFactory,
        car_track: Track,
        pedestrian_track: Track,
    ) -> None:
        dataset = create_dataset([car_track, pedestrian_track])

        result = dataset.track_ids_overlapping(
            None, None, create_ids({car_track.id, TrackId("not-existing")})
        )

        assert ids_of(result) == {car_track.id.id}

    def test_restricts_to_given_track_ids(
        self,
        create_dataset: DatasetFactory,
        create_ids: TrackIdSetFactory,
        car_track: Track,
        pedestrian_track: Track,
    ) -> None:
        dataset = create_dataset([car_track, pedestrian_track])

        result = dataset.track_ids_overlapping(
            SECOND_0, SECOND_4, create_ids({car_track.id, TrackId("not-existing")})
        )

        assert ids_of(result) == {car_track.id.id}

    def test_empty_dataset(self, create_dataset: DatasetFactory) -> None:
        dataset = create_dataset([])

        result = dataset.track_ids_overlapping(SECOND_0, SECOND_4)

        assert len(result) == 0


def test_filter_by_class_dataset_applies_its_filter(
    car_track: Track, pedestrian_track: Track
) -> None:
    dataset = FilterByClassPolarsTrackDataset(
        PolarsTrackDataset.from_list(
            [car_track, pedestrian_track],
            PolarsTrackGeometryDataset.from_track_dataset,
        ),
        include_classes=frozenset(),
        exclude_classes=frozenset([OtcClasses.PEDESTRIAN]),
    )

    result = dataset.track_ids_overlapping(SECOND_0, SECOND_4)

    assert ids_of(result) == {car_track.id.id}


def test_polars_open_window_skips_aggregating_detections(
    car_track: Track, pedestrian_track: Track
) -> None:
    """Without bounds every track overlaps, so its detections need no group-by."""
    dataset = PolarsTrackDataset.from_list(
        [car_track, pedestrian_track], PolarsTrackGeometryDataset.from_track_dataset
    )

    with patch.object(
        pl.DataFrame, "group_by", side_effect=AssertionError("group_by called")
    ):
        result = dataset.track_ids_overlapping(None, None)

    assert ids_of(result) == {car_track.id.id, pedestrian_track.id.id}
