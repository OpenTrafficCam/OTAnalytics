from datetime import datetime, timezone

import pytest

from OTAnalytics.domain.georeference import GeoreferenceMetadata
from OTAnalytics.domain.track import Track
from OTAnalytics.domain.track_dataset.track_dataset import (
    IncompatibleGeoreferenceMetadataError,
    TrackDataset,
    common_georeference_metadata,
    is_open_window,
)
from OTAnalytics.plugin_datastore.python_track_store import PythonTrackIdSet
from tests.utils.assertions import assert_equal_track_properties
from tests.utils.builders.track_dataset_provider import (
    IMPLEMENTATIONS,
    POLARS,
    PYTHON,
    TrackDatasetProvider,
)

"""PolarsTrackDataset returns other track ids when reverting cuts or removing
tracks by their original ids than the TrackDataset contract describes."""
CUT_TRACK_IDS_IMPLEMENTATIONS = [
    PYTHON,
    pytest.param(
        POLARS,
        marks=pytest.mark.xfail(
            strict=True,
            reason="PolarsTrackDataset returns other track ids than specified",
        ),
    ),
]


class TestTrackDataset:
    @pytest.mark.parametrize("implementation", CUT_TRACK_IDS_IMPLEMENTATIONS)
    def test_revert_cuts_for(
        self,
        implementation: str,
        first_track_part_1: Track,
        first_track_part_2: Track,
        uncut_track: Track,
        bicycle_track: Track,
        expected_first_track: Track,
    ) -> None:
        targets = create_track_datasets(
            [bicycle_track, first_track_part_2, first_track_part_1, uncut_track],
            [implementation],
        )
        for target in targets:
            assert len(target) == 4
            actual_dataset, reverted_ids, removed_ids = target.revert_cuts_for(
                PythonTrackIdSet(
                    [first_track_part_1.original_id, uncut_track.original_id]
                )
            )
            assert reverted_ids == PythonTrackIdSet([first_track_part_1.original_id])
            assert removed_ids == PythonTrackIdSet(
                [first_track_part_1.id, first_track_part_2.id]
            )
            assert len(actual_dataset) == 3
            actual_first_track = actual_dataset.get_for(first_track_part_1.original_id)
            actual_uncut_track = actual_dataset.get_for(uncut_track.original_id)
            actual_bicycle_track = actual_dataset.get_for(bicycle_track.id)
            assert actual_first_track is not None
            assert actual_uncut_track is not None
            assert actual_bicycle_track is not None
            assert_equal_track_properties(actual_first_track, expected_first_track)
            assert_equal_track_properties(actual_uncut_track, uncut_track)
            assert_equal_track_properties(actual_bicycle_track, bicycle_track)

    @pytest.mark.parametrize("implementation", CUT_TRACK_IDS_IMPLEMENTATIONS)
    def test_remove_by_original_ids(
        self,
        implementation: str,
        first_track_part_1: Track,
        first_track_part_2: Track,
        uncut_track: Track,
    ) -> None:
        targets = create_track_datasets(
            [first_track_part_1, first_track_part_2, uncut_track], [implementation]
        )
        for target in targets:
            assert len(target) == 3
            actual_dataset, removed_ids = target.remove_by_original_ids(
                PythonTrackIdSet([first_track_part_1.original_id])
            )
            assert actual_dataset.track_ids == PythonTrackIdSet([uncut_track.id])
            assert removed_ids == PythonTrackIdSet(
                [first_track_part_1.id, first_track_part_2.id]
            )
            assert len(actual_dataset) == 1


def create_track_datasets(
    tracks: list[Track], implementations: list[str] = IMPLEMENTATIONS
) -> list[TrackDataset]:
    provider = TrackDatasetProvider()
    return [
        provider.provide(implementation, tracks) for implementation in implementations
    ]


GEOREFERENCE = GeoreferenceMetadata(
    geo_min_x=449199.0,
    geo_min_y=5699274.0,
    geo_max_x=449294.0,
    geo_max_y=5699370.0,
    birds_eye_view_width=983,
    birds_eye_view_height=983,
    padding=20,
    crs="EPSG:25833",
)
OTHER_GEOREFERENCE = GeoreferenceMetadata(
    geo_min_x=0.0,
    geo_min_y=0.0,
    geo_max_x=100.0,
    geo_max_y=100.0,
    birds_eye_view_width=100,
    birds_eye_view_height=100,
    padding=0,
    crs="EPSG:25833",
)


class TestCommonGeoreferenceMetadata:
    @pytest.mark.parametrize(
        "metadata, expected",
        [
            ([None], None),
            ([None, None], None),
            ([GEOREFERENCE], GEOREFERENCE),
            ([GEOREFERENCE, GEOREFERENCE], GEOREFERENCE),
        ],
    )
    def test_returns_the_shared_metadata(
        self,
        metadata: list[GeoreferenceMetadata | None],
        expected: GeoreferenceMetadata | None,
    ) -> None:
        assert common_georeference_metadata(metadata) == expected

    @pytest.mark.parametrize(
        "metadata",
        [
            [GEOREFERENCE, OTHER_GEOREFERENCE],
            [GEOREFERENCE, None],
            [None, GEOREFERENCE],
        ],
    )
    def test_refuses_different_metadata(
        self, metadata: list[GeoreferenceMetadata | None]
    ) -> None:
        with pytest.raises(IncompatibleGeoreferenceMetadataError):
            common_georeference_metadata(metadata)


WINDOW_BOUND = datetime(2020, 1, 1, tzinfo=timezone.utc)


@pytest.mark.parametrize(
    "start, end, expected",
    [
        (None, None, True),
        (WINDOW_BOUND, None, False),
        (None, WINDOW_BOUND, False),
        (WINDOW_BOUND, WINDOW_BOUND, False),
    ],
)
def test_is_open_window(
    start: datetime | None, end: datetime | None, expected: bool
) -> None:
    assert is_open_window(start, end) is expected
