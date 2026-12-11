import polars as pl

from OTAnalytics.domain.track import TrackId
from OTAnalytics.plugin_datastore.polars_track_id_set import PolarsTrackIdSet


class TestPolarsTrackIdSet:
    def test_as_series_provides_the_unique_ids_as_strings(self) -> None:
        target = PolarsTrackIdSet([TrackId("2"), TrackId("1"), TrackId("2")])

        result = target.as_series()

        assert result.dtype == pl.String
        assert result.to_list() == ["1", "2"]

    def test_as_series_of_empty_set(self) -> None:
        result = PolarsTrackIdSet().as_series()

        assert result.dtype == pl.String
        assert result.is_empty()
