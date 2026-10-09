from typing import Iterable

import pandas
import polars as pl
from polars import DataFrame

from OTAnalytics.application.use_cases.track_repository import GetAllTracks
from OTAnalytics.domain import track
from OTAnalytics.domain.track import TrackId
from OTAnalytics.domain.track_dataset.track_dataset import TRACK_GEOMETRY_FACTORY
from OTAnalytics.plugin_datastore.polars_track_store import PolarsDataFrameProvider
from OTAnalytics.plugin_datastore.track_store import (
    DEFAULT_CLASSIFICATOR,
    PandasDataFrameProvider,
    PandasTrackClassificationCalculator,
    PandasTrackDataset,
)


class TracksAsDataFrameProvider:
    def __init__(
        self,
        get_all_tracks: GetAllTracks,
        track_geometry_factory: TRACK_GEOMETRY_FACTORY,
        calculator: PandasTrackClassificationCalculator = DEFAULT_CLASSIFICATOR,
    ) -> None:
        self._get_all_tracks = get_all_tracks
        self._geometry_factory = track_geometry_factory
        self._calculator = calculator

    def provide(self, track_ids: Iterable[TrackId]) -> DataFrame | None:
        """Detections of the given tracks, one row per detection.

        Only the detections of the given tracks are converted, not all detections.

        Args:
            track_ids (Iterable[TrackId]): tracks to provide the detections of.

        Returns:
            DataFrame | None: the detections or None if there are no tracks at all.
        """
        track_dataset = self._get_all_tracks.as_dataset()
        if track_dataset.empty:
            return None

        ids = [track_id.id for track_id in track_ids]
        if isinstance(track_dataset, PolarsDataFrameProvider):
            return _filter_by_id(track_dataset.get_data(), ids)
        if isinstance(track_dataset, PandasDataFrameProvider):
            return _from_pandas(track_dataset.get_data(), ids)
        return _from_pandas(self._convert_tracks_to_data_frame(), ids)

    def _convert_tracks_to_data_frame(self) -> pandas.DataFrame:
        return PandasTrackDataset.from_list(
            tracks=self._get_all_tracks.as_list(),
            track_geometry_factory=self._geometry_factory,
            calculator=self._calculator,
        ).get_data()


def _filter_by_id(data: DataFrame, ids: list[str]) -> DataFrame:
    selected = pl.Series(ids, dtype=pl.String).implode()
    return data.filter(pl.col(track.TRACK_ID).is_in(selected))


def _from_pandas(data: pandas.DataFrame, ids: list[str]) -> DataFrame:
    selected = data.loc[data.index.get_level_values(track.TRACK_ID).isin(ids)]
    return pl.from_pandas(selected.reset_index())
