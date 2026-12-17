from typing import Iterable

import polars as pl
from polars import DataFrame

from OTAnalytics.domain import event, track
from OTAnalytics.domain.event import (
    Event,
    EventDataset,
    EventRepository,
    EventRepositoryEvent,
)
from OTAnalytics.domain.progress import ProgressbarBuilder
from OTAnalytics.domain.types import EventType
from OTAnalytics.plugin_datastore.polars_event_store import (
    EVENT_COORDINATE_X,
    EVENT_COORDINATE_Y,
    PolarsEventDataset,
)
from OTAnalytics.plugin_filter.dataframe_filter import DataFrameFilterBuilder
from OTAnalytics.plugin_prototypes.track_visualization.track_viz import (
    PolarsDataFrameProvider,
)

EVENT_COLUMNS = {
    event.ROAD_USER_ID: track.TRACK_ID,
    event.ROAD_USER_TYPE: track.TRACK_CLASSIFICATION,
    event.OCCURRENCE: track.OCCURRENCE,
    event.FRAME_NUMBER: track.FRAME,
    event.VIDEO_NAME: track.VIDEO_NAME,
    event.EVENT_TYPE: event.EVENT_TYPE,
    track.X: track.X,
    track.Y: track.Y,
}
POLARS_EVENT_COLUMNS = {
    **{
        column: alias
        for column, alias in EVENT_COLUMNS.items()
        if column not in (track.X, track.Y)
    },
    EVENT_COORDINATE_X: track.X,
    EVENT_COORDINATE_Y: track.Y,
}
SORT_COLUMNS = [track.TRACK_ID, track.OCCURRENCE]
IS_SECTION_ENTER = pl.col(event.EVENT_TYPE) == EventType.SECTION_ENTER.value


class PolarsEventProvider(PolarsDataFrameProvider):
    """Provides the section enter events as polars DataFrame with track columns.

    The DataFrame is cached until the event repository notifies about a change.
    Since the repository may defer its notifications (see
    EventRepository.notify_once), the cache is also rebuilt if the repository holds
    another dataset than the one the cache was built from.
    """

    def __init__(
        self,
        event_repository: EventRepository,
        filter_builder: DataFrameFilterBuilder,
        progressbar: ProgressbarBuilder,
    ) -> None:
        self._event_repository = event_repository
        self._filter_builder = filter_builder
        self._progressbar = progressbar
        self._cached_events: EventDataset | None = None
        self._cache: DataFrame | None = None
        event_repository.register_observer(self.notify_events)

    def notify_events(self, _: EventRepositoryEvent) -> None:
        """Invalidate the cache on changes in the event repository."""
        self._cached_events = None
        self._cache = None

    def get_data(self) -> DataFrame:
        events = self._event_repository.get_all()
        if self._cache is None or self._cached_events is not events:
            self._cache = self._create_data(events)
            self._cached_events = events
        return self._cache

    def _create_data(self, events: EventDataset) -> DataFrame:
        if not events:
            return DataFrame()
        if isinstance(events, PolarsEventDataset):
            return self._select_section_enter_events(events.get_data())
        return self._convert_events(events)

    @staticmethod
    def _select_section_enter_events(events: DataFrame) -> DataFrame:
        """Select the section enter events and project them onto track columns.

        Args:
            events (DataFrame): events in the schema of PolarsEventDataset.

        Returns:
            DataFrame: section enter events sorted by track id and occurrence.
        """
        return (
            events.lazy()
            .filter(IS_SECTION_ENTER)
            .select(
                pl.col(column).alias(alias)
                for column, alias in POLARS_EVENT_COLUMNS.items()
            )
            .sort(SORT_COLUMNS, maintain_order=True)
            .collect()
        )

    def _convert_events(self, events: Iterable[Event]) -> DataFrame:
        """
        Convert events of EventDataset implementations not backed by polars into a
        dataframe.

        Args:
            events (Iterable[Event]): events to convert.

        Returns:
            DataFrame: events as dataframe.
        """
        prepared: list[dict] = [current.to_typed_dict() for current in events]

        if not prepared:
            return DataFrame()
        for current in prepared:
            current[track.X] = current[event.EVENT_COORDINATE][0]
            current[track.Y] = current[event.EVENT_COORDINATE][1]
        data = (
            DataFrame(
                [
                    {column: current[column] for column in EVENT_COLUMNS}
                    for current in prepared
                ],
                infer_schema_length=None,
            )
            .rename(EVENT_COLUMNS)
            .filter(IS_SECTION_ENTER)
        )
        if data.is_empty():
            return data
        return data.sort(SORT_COLUMNS, maintain_order=True)
