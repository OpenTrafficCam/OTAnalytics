from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import polars as pl
import pytest
from polars.testing import assert_frame_equal

from OTAnalytics.domain import event, track
from OTAnalytics.domain.event import (
    Event,
    EventDataset,
    EventRepository,
    EventRepositoryEvent,
)
from OTAnalytics.domain.geometry import DirectionVector2D, ImageCoordinate
from OTAnalytics.domain.progress import NoProgressbarBuilder
from OTAnalytics.domain.section import SectionId
from OTAnalytics.domain.types import EventType
from OTAnalytics.plugin_datastore.polars_event_store import (
    PolarsEventDataset,
    PolarsEventDatasetFactory,
)
from OTAnalytics.plugin_prototypes.event_visualization import PolarsEventProvider
from tests.utils.event_dataset import FakeEventDataset

ROAD_USER_TYPE = "car"
HOSTNAME = "hostname"
SECTION_ID = "section"
VIDEO_NAME = "video"
START_TIME = datetime(2020, 1, 1, tzinfo=timezone.utc)
DIRECTION_VECTOR = [1.0, 0.0]
INTERPOLATED_EVENT_COORDINATE = [0.0, 0.0]
Y_SCALE = 2

FIRST_ROAD_USER = "1"
SECOND_ROAD_USER = "2"
FIRST_ENTER_FRAME = 1
FIRST_LEAVE_FRAME = 2
SECOND_ENTER_FRAME = 3


def event_coordinate(frame: int) -> tuple[float, float]:
    return float(frame), float(frame * Y_SCALE)


def create_event(road_user_id: str, event_type: EventType, frame: int) -> Mock:
    current = Mock(spec=Event)
    current.to_typed_dict.return_value = {
        event.ROAD_USER_ID: road_user_id,
        event.ROAD_USER_TYPE: ROAD_USER_TYPE,
        event.HOSTNAME: HOSTNAME,
        event.OCCURRENCE: START_TIME + timedelta(seconds=frame),
        event.FRAME_NUMBER: frame,
        event.SECTION_ID: SECTION_ID,
        event.EVENT_COORDINATE: list(event_coordinate(frame)),
        event.EVENT_TYPE: event_type.value,
        event.DIRECTION_VECTOR: DIRECTION_VECTOR,
        event.VIDEO_NAME: VIDEO_NAME,
        event.INTERPOLATED_OCCURRENCE: None,
        event.INTERPOLATED_EVENT_COORDINATE: INTERPOLATED_EVENT_COORDINATE,
        event.GEO_X: None,
        event.GEO_Y: None,
    }
    return current


class TestPolarsEventProvider:
    def test_get_data_contains_sorted_section_enter_events(self) -> None:
        event_repository = Mock(spec=EventRepository)
        event_repository.get_all.return_value = [
            create_event(SECOND_ROAD_USER, EventType.SECTION_ENTER, SECOND_ENTER_FRAME),
            create_event(FIRST_ROAD_USER, EventType.SECTION_LEAVE, FIRST_LEAVE_FRAME),
            create_event(FIRST_ROAD_USER, EventType.SECTION_ENTER, FIRST_ENTER_FRAME),
        ]
        provider = PolarsEventProvider(event_repository, Mock(), NoProgressbarBuilder())

        result = provider.get_data()

        enter_frames = [FIRST_ENTER_FRAME, SECOND_ENTER_FRAME]
        expected_x, expected_y = zip(*map(event_coordinate, enter_frames))
        assert result.get_column(track.TRACK_ID).to_list() == [
            FIRST_ROAD_USER,
            SECOND_ROAD_USER,
        ]
        assert result.get_column(track.TRACK_CLASSIFICATION).to_list() == [
            ROAD_USER_TYPE,
            ROAD_USER_TYPE,
        ]
        assert result.get_column(track.FRAME).to_list() == enter_frames
        assert result.get_column(track.X).to_list() == list(expected_x)
        assert result.get_column(track.Y).to_list() == list(expected_y)

    def test_get_data_without_events(self) -> None:
        event_repository = Mock(spec=EventRepository)
        event_repository.get_all.return_value = []
        provider = PolarsEventProvider(event_repository, Mock(), NoProgressbarBuilder())

        assert provider.get_data().is_empty()


def create_real_event(
    road_user_id: str,
    event_type: EventType,
    second: int,
    section_id: str | None = SECTION_ID,
    road_user_type: str = ROAD_USER_TYPE,
    video_name: str = VIDEO_NAME,
    geo: tuple[float, float] | None = None,
) -> Event:
    occurrence = START_TIME + timedelta(seconds=second)
    coordinate = ImageCoordinate(*event_coordinate(second))
    return Event(
        road_user_id=road_user_id,
        road_user_type=road_user_type,
        hostname=HOSTNAME,
        occurrence=occurrence,
        frame_number=second,
        section_id=SectionId(section_id) if section_id else None,
        event_coordinate=coordinate,
        event_type=event_type,
        direction_vector=DirectionVector2D(*DIRECTION_VECTOR),
        video_name=video_name,
        interpolated_occurrence=occurrence,
        interpolated_event_coordinate=coordinate,
        geo_x=geo[0] if geo else None,
        geo_y=geo[1] if geo else None,
    )


def create_representative_events(with_geo: bool) -> list[Event]:
    geo = (10.5, 20.5) if with_geo else None
    return [
        create_real_event(SECOND_ROAD_USER, EventType.ENTER_SCENE, 1, None, geo=geo),
        create_real_event(FIRST_ROAD_USER, EventType.ENTER_SCENE, 2, None, geo=geo),
        create_real_event(SECOND_ROAD_USER, EventType.SECTION_ENTER, 3, geo=geo),
        create_real_event(
            FIRST_ROAD_USER,
            EventType.SECTION_ENTER,
            4,
            "other",
            road_user_type="bicyclist",
            video_name="other_video",
            geo=geo,
        ),
        create_real_event(FIRST_ROAD_USER, EventType.SECTION_ENTER, 4, geo=geo),
        create_real_event(FIRST_ROAD_USER, EventType.SECTION_LEAVE, 5, geo=geo),
        create_real_event(SECOND_ROAD_USER, EventType.SECTION_LEAVE, 6, geo=geo),
        create_real_event(FIRST_ROAD_USER, EventType.LEAVE_SCENE, 7, None, geo=geo),
        create_real_event(SECOND_ROAD_USER, EventType.LEAVE_SCENE, 8, None, geo=geo),
    ]


def expected_section_enter_events() -> pl.DataFrame:
    x_4, y_4 = event_coordinate(4)
    x_3, y_3 = event_coordinate(3)
    return pl.DataFrame(
        {
            track.TRACK_ID: [FIRST_ROAD_USER, FIRST_ROAD_USER, SECOND_ROAD_USER],
            track.TRACK_CLASSIFICATION: ["bicyclist", ROAD_USER_TYPE, ROAD_USER_TYPE],
            track.OCCURRENCE: [
                START_TIME + timedelta(seconds=4),
                START_TIME + timedelta(seconds=4),
                START_TIME + timedelta(seconds=3),
            ],
            track.FRAME: [4, 4, 3],
            track.VIDEO_NAME: ["other_video", VIDEO_NAME, VIDEO_NAME],
            event.EVENT_TYPE: [EventType.SECTION_ENTER.value] * 3,
            track.X: [x_4, x_4, x_3],
            track.Y: [y_4, y_4, y_3],
        },
        schema={
            track.TRACK_ID: pl.String,
            track.TRACK_CLASSIFICATION: pl.String,
            track.OCCURRENCE: pl.Datetime("us", "UTC"),
            track.FRAME: pl.Int64,
            track.VIDEO_NAME: pl.String,
            event.EVENT_TYPE: pl.String,
            track.X: pl.Float64,
            track.Y: pl.Float64,
        },
    )


class NotIterablePolarsEventDataset(PolarsEventDataset):
    def __iter__(self) -> Iterator[Event]:
        raise AssertionError("events must not be converted into Event objects")


class CountingPolarsEventDataset(PolarsEventDataset):
    def __init__(self, events: pl.DataFrame) -> None:
        super().__init__(events)
        self.get_data_calls = 0

    def get_data(self) -> pl.DataFrame:
        self.get_data_calls += 1
        return super().get_data()


def create_provider(dataset: EventDataset) -> PolarsEventProvider:
    event_repository = Mock(spec=EventRepository)
    event_repository.get_all.return_value = dataset
    return PolarsEventProvider(event_repository, Mock(), NoProgressbarBuilder())


class TestPolarsEventProviderWithPolarsEventDataset:
    @pytest.mark.parametrize("with_geo", [False, True])
    def test_get_data_of_representative_events(self, with_geo: bool) -> None:
        dataset = PolarsEventDataset.from_events(create_representative_events(with_geo))
        provider = create_provider(dataset)

        result = provider.get_data()

        assert_frame_equal(result, expected_section_enter_events())

    def test_get_data_without_section_enter_events(self) -> None:
        dataset = PolarsEventDataset.from_events(
            [
                current
                for current in create_representative_events(with_geo=False)
                if current.event_type != EventType.SECTION_ENTER
            ]
        )
        provider = create_provider(dataset)

        result = provider.get_data()

        assert_frame_equal(result, expected_section_enter_events().clear())

    def test_get_data_of_empty_dataset(self) -> None:
        provider = create_provider(PolarsEventDataset())

        assert_frame_equal(provider.get_data(), pl.DataFrame())

    def test_get_data_does_not_create_event_objects(self) -> None:
        events = create_representative_events(with_geo=False)
        dataset = NotIterablePolarsEventDataset(
            PolarsEventDataset.from_events(events).get_data()
        )
        provider = create_provider(dataset)

        result = provider.get_data()

        assert_frame_equal(result, expected_section_enter_events())

    @pytest.mark.parametrize("with_geo", [False, True])
    def test_get_data_of_other_event_dataset(self, with_geo: bool) -> None:
        dataset = FakeEventDataset(create_representative_events(with_geo))
        provider = create_provider(dataset)

        result = provider.get_data()

        assert_frame_equal(result, expected_section_enter_events())


class TestPolarsEventProviderCache:
    def test_get_data_is_cached(self) -> None:
        dataset = CountingPolarsEventDataset(
            PolarsEventDataset.from_events(create_events()).get_data()
        )
        provider = create_provider(dataset)

        first = provider.get_data()
        second = provider.get_data()

        assert second is first
        assert dataset.get_data_calls == 1

    def test_get_data_is_recomputed_after_repository_change(self) -> None:
        event_repository = Mock(spec=EventRepository)
        event_repository.get_all.return_value = PolarsEventDataset.from_events(
            create_events()
        )
        provider = PolarsEventProvider(event_repository, Mock(), NoProgressbarBuilder())
        event_repository.register_observer.assert_called_once_with(
            provider.notify_events
        )
        first = provider.get_data()

        provider.notify_events(
            EventRepositoryEvent(PolarsEventDataset(), PolarsEventDataset())
        )
        second = provider.get_data()

        assert second is not first
        assert_frame_equal(second, first)

    def test_get_data_is_recomputed_if_repository_holds_other_dataset(self) -> None:
        events = create_events()
        event_repository = Mock(spec=EventRepository)
        event_repository.get_all.return_value = PolarsEventDataset.from_events(events)
        provider = PolarsEventProvider(event_repository, Mock(), NoProgressbarBuilder())
        provider.get_data()

        event_repository.get_all.return_value = PolarsEventDataset.from_events(
            events[2:3]
        )
        result = provider.get_data()

        assert_frame_equal(result, expected_section_enter_events().tail(1))

    def test_cache_invalidated_through_event_repository(self) -> None:
        event_repository = EventRepository(PolarsEventDatasetFactory())
        provider = PolarsEventProvider(event_repository, Mock(), NoProgressbarBuilder())
        assert provider.get_data().is_empty()

        with event_repository.notify_once():
            event_repository.add_all(PolarsEventDataset.from_events(create_events()))
            assert_frame_equal(provider.get_data(), expected_section_enter_events())

        assert_frame_equal(provider.get_data(), expected_section_enter_events())

        event_repository.clear()

        assert provider.get_data().is_empty()


def create_events() -> list[Event]:
    return create_representative_events(with_geo=False)
