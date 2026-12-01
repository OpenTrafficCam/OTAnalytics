from datetime import datetime, timezone
from typing import Any, Iterable, Iterator, Optional

import polars as pl

from OTAnalytics.domain import event
from OTAnalytics.domain.event import (
    Event,
    EventDataset,
    EventDatasetFactory,
    SectionIdSet,
)
from OTAnalytics.domain.geometry import DirectionVector2D, ImageCoordinate
from OTAnalytics.domain.section import SectionId
from OTAnalytics.domain.types import EventType

DIRECTION_VECTOR_X = f"{event.DIRECTION_VECTOR}_X"
DIRECTION_VECTOR_Y = f"{event.DIRECTION_VECTOR}_Y"
EVENT_COORDINATE_X = f"{event.EVENT_COORDINATE}_X"
EVENT_COORDINATE_Y = f"{event.EVENT_COORDINATE}_Y"
INTERPOLATED_EVENT_COORDINATE_X = f"{event.INTERPOLATED_EVENT_COORDINATE}_X"
INTERPOLATED_EVENT_COORDINATE_Y = f"{event.INTERPOLATED_EVENT_COORDINATE}_Y"
SORT_COLUMNS = [
    event.OCCURRENCE,
    event.ROAD_USER_ID,
    event.SECTION_ID,
    event.EVENT_TYPE,
]
# Event times are stored in UTC, so that events and query dates of different time
# zones are comparable. Naive values are taken as UTC (see day_statistics.as_utc).
TIME_ZONE = "UTC"
DATETIME = pl.Datetime("us", TIME_ZONE)
DATETIME_COLUMNS = [event.OCCURRENCE, event.INTERPOLATED_OCCURRENCE]
SCHEMA: dict[str, Any] = {
    event.ROAD_USER_ID: pl.String,
    event.ROAD_USER_TYPE: pl.String,
    event.HOSTNAME: pl.String,
    event.OCCURRENCE: DATETIME,
    event.FRAME_NUMBER: pl.Int64,
    event.SECTION_ID: pl.String,
    EVENT_COORDINATE_X: pl.Float64,
    EVENT_COORDINATE_Y: pl.Float64,
    event.EVENT_TYPE: pl.String,
    DIRECTION_VECTOR_X: pl.Float64,
    DIRECTION_VECTOR_Y: pl.Float64,
    event.VIDEO_NAME: pl.String,
    event.INTERPOLATED_OCCURRENCE: DATETIME,
    INTERPOLATED_EVENT_COORDINATE_X: pl.Float64,
    INTERPOLATED_EVENT_COORDINATE_Y: pl.Float64,
}
GEO_SCHEMA: dict[str, Any] = {event.GEO_X: pl.Float64, event.GEO_Y: pl.Float64}
SCHEMA_WITH_GEO: dict[str, Any] = SCHEMA | GEO_SCHEMA
GEO_COLUMNS = list(GEO_SCHEMA)


class PolarsSectionIdSet(SectionIdSet):
    """Set of section ids backed by a sorted polars Series without duplicates."""

    def __init__(
        self, section_ids: Iterable[SectionId] | pl.Series | None = None
    ) -> None:
        if section_ids is None:
            self._series = pl.Series([], dtype=pl.String)
        elif isinstance(section_ids, pl.Series):
            self._series = section_ids.drop_nulls().unique().sort()
        else:
            self._series = (
                pl.Series([section.id for section in section_ids], dtype=pl.String)
                .unique()
                .sort()
            )

    def __iter__(self) -> Iterator[SectionId]:
        for section_id in self._series:
            yield SectionId(section_id)

    def __len__(self) -> int:
        return len(self._series)

    def __contains__(self, section_id: object) -> bool:
        if not isinstance(section_id, SectionId):
            return False
        return section_id.id in self._series

    def __eq__(self, other: object) -> bool:
        if isinstance(other, PolarsSectionIdSet):
            return self._series.equals(other._series)
        if isinstance(other, SectionIdSet):
            return self == PolarsSectionIdSet(other)
        return False

    def __repr__(self) -> str:
        return f"PolarsSectionIdSet({self._series.to_list()})"

    def union(self, other: SectionIdSet) -> SectionIdSet:
        return PolarsSectionIdSet(
            pl.concat([self._series, PolarsSectionIdSet(other)._series])
        )

    def difference(self, other: SectionIdSet) -> SectionIdSet:
        other_values = PolarsSectionIdSet(other)._series.to_list()
        return PolarsSectionIdSet(
            self._series.filter(~self._series.is_in(other_values))
        )


class PolarsEventDataset(EventDataset):
    """Events stored in a polars DataFrame, sorted and without duplicates."""

    def __init__(self, events: pl.DataFrame | None = None) -> None:
        if events is None or events.is_empty():
            self._events = pl.DataFrame(schema=SCHEMA)
        else:
            self._events = (
                _to_utc(events)
                .unique(maintain_order=True)
                .sort(SORT_COLUMNS, nulls_last=False, maintain_order=True)
            )

    @staticmethod
    def from_events(events: Iterable[Event]) -> "PolarsEventDataset":
        rows = [_to_row(_event) for _event in events]
        if not rows:
            return PolarsEventDataset()
        frame = pl.DataFrame(rows, schema=SCHEMA_WITH_GEO, orient="row")
        if all(
            frame.get_column(column).null_count() == len(frame)
            for column in GEO_COLUMNS
        ):
            frame = frame.drop(GEO_COLUMNS)
        return PolarsEventDataset(frame)

    def get_data(self) -> pl.DataFrame:
        return self._events

    def __iter__(self) -> Iterator[Event]:
        for row in self._events.iter_rows(named=True):
            yield _to_event(row)

    def __len__(self) -> int:
        return len(self._events)

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, PolarsEventDataset):
            return False
        return self._events.equals(other._events)

    def __repr__(self) -> str:
        return f"PolarsEventDataset({self._events})"

    def is_empty(self) -> bool:
        return self._events.is_empty()

    def add_all(self, other: EventDataset) -> EventDataset:
        return _merge([self, other])

    def filter(
        self,
        start_date: datetime | None = None,
        end_date: datetime | None = None,
        sections: Iterable[SectionId] | None = None,
        event_types: Iterable[EventType] | None = None,
        road_user_ids: Iterable[str] | None = None,
    ) -> EventDataset:
        conditions: list[pl.Expr] = []
        if start_date is not None:
            conditions.append(pl.col(event.OCCURRENCE) >= _as_utc(start_date))
        if end_date is not None:
            conditions.append(pl.col(event.OCCURRENCE) <= _as_utc(end_date))
        if section_values := _section_values(sections):
            conditions.append(pl.col(event.SECTION_ID).is_in(section_values))
        if type_values := [_type.value for _type in event_types or []]:
            conditions.append(pl.col(event.EVENT_TYPE).is_in(type_values))
        if road_user_values := list(road_user_ids or []):
            conditions.append(pl.col(event.ROAD_USER_ID).is_in(road_user_values))
        if not conditions:
            return self
        return PolarsEventDataset(
            self._events.filter(pl.all_horizontal(conditions).fill_null(False))
        )

    def remove(
        self,
        sections: Iterable[SectionId] | None = None,
        road_user_ids: Iterable[str] | None = None,
    ) -> EventDataset:
        conditions: list[pl.Expr] = []
        if section_values := _section_values(sections):
            conditions.append(pl.col(event.SECTION_ID).is_in(section_values))
        if road_user_values := list(road_user_ids or []):
            conditions.append(pl.col(event.ROAD_USER_ID).is_in(road_user_values))
        if not conditions:
            return self
        return PolarsEventDataset(
            self._events.filter(~pl.any_horizontal(conditions).fill_null(False))
        )

    def section_ids(self) -> SectionIdSet:
        return PolarsSectionIdSet(self._events.get_column(event.SECTION_ID))

    def first_after(self, date: datetime) -> Optional[Event]:
        return self.__first(
            self._events.filter(pl.col(event.OCCURRENCE) > _as_utc(date))
        )

    def last_before(self, date: datetime) -> Optional[Event]:
        return self.__first(
            self._events.filter(pl.col(event.OCCURRENCE) < _as_utc(date)).reverse()
        )

    @staticmethod
    def __first(events: pl.DataFrame) -> Optional[Event]:
        if events.is_empty():
            return None
        return _to_event(events.row(0, named=True))


class PolarsEventDatasetFactory(EventDatasetFactory):
    def empty(self) -> EventDataset:
        return PolarsEventDataset()

    def from_events(self, events: Iterable[Event]) -> EventDataset:
        return PolarsEventDataset.from_events(events)

    def merge(self, datasets: Iterable[EventDataset]) -> EventDataset:
        return _merge(datasets)


def _merge(datasets: Iterable[EventDataset]) -> PolarsEventDataset:
    """Concatenate all datasets at once, so that they are sorted only once."""
    frames = [
        frame
        for frame in (_as_polars(dataset)._events for dataset in datasets)
        if not frame.is_empty()
    ]
    if not frames:
        return PolarsEventDataset()
    return PolarsEventDataset(pl.concat(frames, how="diagonal_relaxed"))


def _as_polars(dataset: EventDataset) -> PolarsEventDataset:
    if isinstance(dataset, PolarsEventDataset):
        return dataset
    return PolarsEventDataset.from_events(dataset)


def _as_utc(date: datetime) -> datetime:
    """Return the same instant in UTC. Naive dates are taken as UTC."""
    if date.tzinfo is None:
        return date.replace(tzinfo=timezone.utc)
    return date.astimezone(timezone.utc)


def _to_utc(events: pl.DataFrame) -> pl.DataFrame:
    """Store all event times in UTC. Naive times are taken as UTC."""
    converted = []
    for column in DATETIME_COLUMNS:
        dtype = events.schema.get(column)
        if not isinstance(dtype, pl.Datetime) or dtype == DATETIME:
            continue
        values = pl.col(column)
        if dtype.time_zone is None:
            values = values.dt.replace_time_zone(TIME_ZONE)
        else:
            values = values.dt.convert_time_zone(TIME_ZONE)
        converted.append(values.cast(DATETIME))
    return events.with_columns(converted) if converted else events


def _section_values(sections: Iterable[SectionId] | None) -> list[str]:
    return [section.id for section in sections or []]


def _to_row(_event: Event) -> dict[str, Any]:
    return {
        event.ROAD_USER_ID: _event.road_user_id,
        event.ROAD_USER_TYPE: _event.road_user_type,
        event.HOSTNAME: _event.hostname,
        event.OCCURRENCE: _as_utc(_event.occurrence),
        event.FRAME_NUMBER: _event.frame_number,
        event.SECTION_ID: _event.section_id.id if _event.section_id else None,
        EVENT_COORDINATE_X: _event.event_coordinate.x,
        EVENT_COORDINATE_Y: _event.event_coordinate.y,
        event.EVENT_TYPE: _event.event_type.value,
        DIRECTION_VECTOR_X: _event.direction_vector.x1,
        DIRECTION_VECTOR_Y: _event.direction_vector.x2,
        event.VIDEO_NAME: _event.video_name,
        event.INTERPOLATED_OCCURRENCE: _as_utc(_event.interpolated_occurrence),
        INTERPOLATED_EVENT_COORDINATE_X: _event.interpolated_event_coordinate.x,
        INTERPOLATED_EVENT_COORDINATE_Y: _event.interpolated_event_coordinate.y,
        event.GEO_X: _event.geo_x,
        event.GEO_Y: _event.geo_y,
    }


def _to_event(row: dict[str, Any]) -> Event:
    section_id = row[event.SECTION_ID]
    return Event(
        road_user_id=row[event.ROAD_USER_ID],
        road_user_type=row[event.ROAD_USER_TYPE],
        hostname=row[event.HOSTNAME],
        occurrence=row[event.OCCURRENCE],
        frame_number=row[event.FRAME_NUMBER],
        section_id=SectionId(section_id) if section_id else None,
        event_coordinate=ImageCoordinate(
            row[EVENT_COORDINATE_X], row[EVENT_COORDINATE_Y]
        ),
        event_type=EventType.parse(row[event.EVENT_TYPE]),
        direction_vector=DirectionVector2D(
            row[DIRECTION_VECTOR_X], row[DIRECTION_VECTOR_Y]
        ),
        video_name=row[event.VIDEO_NAME],
        interpolated_occurrence=row[event.INTERPOLATED_OCCURRENCE],
        interpolated_event_coordinate=ImageCoordinate(
            row[INTERPOLATED_EVENT_COORDINATE_X],
            row[INTERPOLATED_EVENT_COORDINATE_Y],
        ),
        geo_x=row.get(event.GEO_X),
        geo_y=row.get(event.GEO_Y),
    )
