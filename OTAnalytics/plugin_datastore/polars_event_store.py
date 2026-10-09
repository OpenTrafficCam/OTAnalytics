from datetime import datetime
from typing import Any, Iterable, Iterator, Optional

import polars as pl

from OTAnalytics.domain import event, track
from OTAnalytics.domain.event import (
    Event,
    EventDataset,
    EventDatasetFactory,
    SectionIdSet,
)
from OTAnalytics.domain.geometry import (
    DirectionVector2D,
    ImageCoordinate,
    RelativeOffsetCoordinate,
)
from OTAnalytics.domain.section import SectionId
from OTAnalytics.domain.track_dataset.track_dataset import (
    END_FRAME,
    END_GEO_X,
    END_GEO_Y,
    END_OCCURRENCE,
    END_VIDEO_NAME,
    END_X,
    END_Y,
    START_FRAME,
    START_GEO_X,
    START_GEO_Y,
    START_OCCURRENCE,
    START_VIDEO_NAME,
    START_X,
    START_Y,
)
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
GEO_COLUMNS = [event.GEO_X, event.GEO_Y]

# Datetime columns are inferred, so that their time zone is kept.
NON_DATETIME_SCHEMA: dict[str, Any] = {
    event.ROAD_USER_ID: pl.String,
    event.ROAD_USER_TYPE: pl.String,
    event.HOSTNAME: pl.String,
    event.FRAME_NUMBER: pl.Int64,
    event.SECTION_ID: pl.String,
    EVENT_COORDINATE_X: pl.Float64,
    EVENT_COORDINATE_Y: pl.Float64,
    event.EVENT_TYPE: pl.String,
    DIRECTION_VECTOR_X: pl.Float64,
    DIRECTION_VECTOR_Y: pl.Float64,
    event.VIDEO_NAME: pl.String,
    INTERPOLATED_EVENT_COORDINATE_X: pl.Float64,
    INTERPOLATED_EVENT_COORDINATE_Y: pl.Float64,
    event.GEO_X: pl.Float64,
    event.GEO_Y: pl.Float64,
}
EMPTY_SCHEMA: dict[str, Any] = {
    event.ROAD_USER_ID: pl.String,
    event.ROAD_USER_TYPE: pl.String,
    event.HOSTNAME: pl.String,
    event.OCCURRENCE: pl.Datetime,
    event.FRAME_NUMBER: pl.Int64,
    event.SECTION_ID: pl.String,
    EVENT_COORDINATE_X: pl.Float64,
    EVENT_COORDINATE_Y: pl.Float64,
    event.EVENT_TYPE: pl.String,
    DIRECTION_VECTOR_X: pl.Float64,
    DIRECTION_VECTOR_Y: pl.Float64,
    event.VIDEO_NAME: pl.String,
    event.INTERPOLATED_OCCURRENCE: pl.Datetime,
    INTERPOLATED_EVENT_COORDINATE_X: pl.Float64,
    INTERPOLATED_EVENT_COORDINATE_Y: pl.Float64,
}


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
            self._events = pl.DataFrame(schema=EMPTY_SCHEMA)
        else:
            self._events = events.unique(maintain_order=True).sort(
                SORT_COLUMNS, nulls_last=False, maintain_order=True
            )

    @staticmethod
    def from_events(events: Iterable[Event]) -> "PolarsEventDataset":
        rows = [_to_row(_event) for _event in events]
        if not rows:
            return PolarsEventDataset()
        frame = pl.DataFrame(rows, schema_overrides=NON_DATETIME_SCHEMA)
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
        other_dataset = (
            other
            if isinstance(other, PolarsEventDataset)
            else PolarsEventDataset.from_events(other)
        )
        frames = [
            frame
            for frame in (self._events, other_dataset._events)
            if not frame.is_empty()
        ]
        if not frames:
            return PolarsEventDataset()
        return PolarsEventDataset(pl.concat(frames, how="diagonal_relaxed"))

    def filter(
        self,
        start_date: datetime | None = None,
        end_date: datetime | None = None,
        sections: Iterable[SectionId] | None = None,
        event_types: Iterable[EventType] | None = None,
        road_user_ids: Iterable[str] | None = None,
    ) -> EventDataset:
        if self.is_empty():
            # The empty schema has no time zone; comparing it with an aware date fails.
            return self
        conditions: list[pl.Expr] = []
        if start_date is not None:
            conditions.append(pl.col(event.OCCURRENCE) >= start_date)
        if end_date is not None:
            conditions.append(pl.col(event.OCCURRENCE) <= end_date)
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
        if self.is_empty():
            return None
        return self.__first(self._events.filter(pl.col(event.OCCURRENCE) > date))

    def last_before(self, date: datetime) -> Optional[Event]:
        if self.is_empty():
            return None
        return self.__first(
            self._events.filter(pl.col(event.OCCURRENCE) < date).reverse()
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


def _section_values(sections: Iterable[SectionId] | None) -> list[str]:
    return [section.id for section in sections or []]


def _to_row(_event: Event) -> dict[str, Any]:
    return {
        event.ROAD_USER_ID: _event.road_user_id,
        event.ROAD_USER_TYPE: _event.road_user_type,
        event.HOSTNAME: _event.hostname,
        event.OCCURRENCE: _event.occurrence,
        event.FRAME_NUMBER: _event.frame_number,
        event.SECTION_ID: _event.section_id.id if _event.section_id else None,
        EVENT_COORDINATE_X: _event.event_coordinate.x,
        EVENT_COORDINATE_Y: _event.event_coordinate.y,
        event.EVENT_TYPE: _event.event_type.value,
        DIRECTION_VECTOR_X: _event.direction_vector.x1,
        DIRECTION_VECTOR_Y: _event.direction_vector.x2,
        event.VIDEO_NAME: _event.video_name,
        event.INTERPOLATED_OCCURRENCE: _event.interpolated_occurrence,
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
        section_id=SectionId(section_id) if section_id is not None else None,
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


def normalized_direction(
    from_x: pl.Expr, from_y: pl.Expr, to_x: pl.Expr, to_y: pl.Expr
) -> list[pl.Expr]:
    """Normalised direction vector, (0, 0) if the points are equal or missing."""
    dx = to_x - from_x
    dy = to_y - from_y
    magnitude = (dx**2 + dy**2).sqrt()
    return [
        pl.when(magnitude == 0)
        .then(0.0)
        .otherwise(dx / magnitude)
        .fill_null(0.0)
        .alias(DIRECTION_VECTOR_X),
        pl.when(magnitude == 0)
        .then(0.0)
        .otherwise(dy / magnitude)
        .fill_null(0.0)
        .alias(DIRECTION_VECTOR_Y),
    ]


INSIDE = "inside"
_OFFSET_X = "_offset_x"
_OFFSET_Y = "_offset_y"
_PREVIOUS_INSIDE = "_previous_inside"
_PREVIOUS_OFFSET_X = "_previous_offset_x"
_PREVIOUS_OFFSET_Y = "_previous_offset_y"
_NEXT_OFFSET_X = "_next_offset_x"
_NEXT_OFFSET_Y = "_next_offset_y"


def create_area_events(
    detections: pl.DataFrame, section_id: SectionId, offset: RelativeOffsetCoordinate
) -> pl.DataFrame:
    """Create section enter and leave events of an area from detections holding the
    boolean column INSIDE.

    A track whose first detection is inside enters the area there; its event
    coordinate is the detection coordinate without offset and its direction points
    to the second detection. Every change of INSIDE between two detections creates
    an enter or leave event at the second detection.
    """
    by_track = track.TRACK_ID
    data = (
        detections.sort([by_track, track.OCCURRENCE], maintain_order=True)
        .with_columns(
            (pl.col(track.X) + offset.x * pl.col(track.W)).alias(_OFFSET_X),
            (pl.col(track.Y) + offset.y * pl.col(track.H)).alias(_OFFSET_Y),
        )
        .with_columns(
            pl.col(INSIDE).shift(1).over(by_track).alias(_PREVIOUS_INSIDE),
            pl.col(_OFFSET_X).shift(1).over(by_track).alias(_PREVIOUS_OFFSET_X),
            pl.col(_OFFSET_Y).shift(1).over(by_track).alias(_PREVIOUS_OFFSET_Y),
            pl.col(_OFFSET_X).shift(-1).over(by_track).alias(_NEXT_OFFSET_X),
            pl.col(_OFFSET_Y).shift(-1).over(by_track).alias(_NEXT_OFFSET_Y),
        )
    )
    starts_inside = data.filter(
        pl.col(_PREVIOUS_INSIDE).is_null() & pl.col(INSIDE)
    ).select(
        *_area_event_columns(
            section_id,
            event_type=pl.lit(EventType.SECTION_ENTER.value),
            x=pl.col(track.X),
            y=pl.col(track.Y),
            direction=normalized_direction(
                pl.col(_OFFSET_X),
                pl.col(_OFFSET_Y),
                pl.col(_NEXT_OFFSET_X),
                pl.col(_NEXT_OFFSET_Y),
            ),
        )
    )
    changes = data.filter(
        pl.col(_PREVIOUS_INSIDE).is_not_null()
        & (pl.col(INSIDE) != pl.col(_PREVIOUS_INSIDE))
    ).select(
        *_area_event_columns(
            section_id,
            event_type=pl.when(pl.col(INSIDE))
            .then(pl.lit(EventType.SECTION_ENTER.value))
            .otherwise(pl.lit(EventType.SECTION_LEAVE.value)),
            x=pl.col(_OFFSET_X),
            y=pl.col(_OFFSET_Y),
            direction=normalized_direction(
                pl.col(_PREVIOUS_OFFSET_X),
                pl.col(_PREVIOUS_OFFSET_Y),
                pl.col(_OFFSET_X),
                pl.col(_OFFSET_Y),
            ),
        )
    )
    return pl.concat([starts_inside, changes])


def _area_event_columns(
    section_id: SectionId,
    event_type: pl.Expr,
    x: pl.Expr,
    y: pl.Expr,
    direction: list[pl.Expr],
) -> list[pl.Expr]:
    return [
        pl.col(track.TRACK_ID).alias(event.ROAD_USER_ID),
        pl.col(track.TRACK_CLASSIFICATION).alias(event.ROAD_USER_TYPE),
        pl.col(track.VIDEO_NAME)
        .str.extract(event.FILE_NAME_PATTERN)
        .alias(event.HOSTNAME),
        pl.col(track.OCCURRENCE).alias(event.OCCURRENCE),
        pl.col(track.FRAME).cast(pl.Int64).alias(event.FRAME_NUMBER),
        pl.lit(section_id.id).alias(event.SECTION_ID),
        x.cast(pl.Float64).alias(EVENT_COORDINATE_X),
        y.cast(pl.Float64).alias(EVENT_COORDINATE_Y),
        event_type.alias(event.EVENT_TYPE),
        *direction,
        pl.col(track.VIDEO_NAME).alias(event.VIDEO_NAME),
        pl.col(track.OCCURRENCE).alias(event.INTERPOLATED_OCCURRENCE),
        x.cast(pl.Float64).alias(INTERPOLATED_EVENT_COORDINATE_X),
        y.cast(pl.Float64).alias(INTERPOLATED_EVENT_COORDINATE_Y),
    ]


def create_scene_events(segments: pl.DataFrame, event_type: EventType) -> pl.DataFrame:
    """Create scene events from track segments: enter scene at the start of the
    first segments, leave scene at the end of the last segments."""
    if event_type == EventType.ENTER_SCENE:
        x, y, occurrence, frame, video_name, geo_x, geo_y = (
            START_X,
            START_Y,
            START_OCCURRENCE,
            START_FRAME,
            START_VIDEO_NAME,
            START_GEO_X,
            START_GEO_Y,
        )
    else:
        x, y, occurrence, frame, video_name, geo_x, geo_y = (
            END_X,
            END_Y,
            END_OCCURRENCE,
            END_FRAME,
            END_VIDEO_NAME,
            END_GEO_X,
            END_GEO_Y,
        )
    columns = [
        pl.col(track.TRACK_ID).alias(event.ROAD_USER_ID),
        pl.col(track.TRACK_CLASSIFICATION).alias(event.ROAD_USER_TYPE),
        pl.col(video_name).str.extract(event.FILE_NAME_PATTERN).alias(event.HOSTNAME),
        pl.col(occurrence).alias(event.OCCURRENCE),
        pl.col(frame).cast(pl.Int64).alias(event.FRAME_NUMBER),
        pl.lit(None, dtype=pl.String).alias(event.SECTION_ID),
        pl.col(x).alias(EVENT_COORDINATE_X),
        pl.col(y).alias(EVENT_COORDINATE_Y),
        pl.lit(event_type.value).alias(event.EVENT_TYPE),
        *normalized_direction(
            pl.col(START_X), pl.col(START_Y), pl.col(END_X), pl.col(END_Y)
        ),
        pl.col(video_name).alias(event.VIDEO_NAME),
        pl.col(occurrence).alias(event.INTERPOLATED_OCCURRENCE),
        pl.col(x).alias(INTERPOLATED_EVENT_COORDINATE_X),
        pl.col(y).alias(INTERPOLATED_EVENT_COORDINATE_Y),
    ]
    if geo_x in segments.columns and geo_y in segments.columns:
        columns += [pl.col(geo_x).alias(event.GEO_X), pl.col(geo_y).alias(event.GEO_Y)]
    return segments.select(columns)
