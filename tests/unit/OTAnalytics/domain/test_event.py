from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from unittest.mock import Mock, call

import pytest

from OTAnalytics.domain.event import (
    DATE_FORMAT,
    DIRECTION_VECTOR,
    EVENT_COORDINATE,
    EVENT_TYPE,
    FRAME_NUMBER,
    GEO_X,
    GEO_Y,
    HOSTNAME,
    INTERPOLATED_EVENT_COORDINATE,
    INTERPOLATED_OCCURRENCE,
    OCCURRENCE,
    ROAD_USER_ID,
    ROAD_USER_TYPE,
    SECTION_ID,
    VIDEO_NAME,
    Event,
    EventRepository,
    EventRepositoryEvent,
)
from OTAnalytics.domain.geometry import DirectionVector2D, ImageCoordinate
from OTAnalytics.domain.observer import Subject
from OTAnalytics.domain.section import Section, SectionId
from OTAnalytics.domain.track import Detection, TrackId
from OTAnalytics.domain.types import EventType, EventTypeParseError
from tests.utils.builders import event_builder
from tests.utils.event_dataset import FakeEventDataset, FakeEventDatasetFactory

SECTION_ID_1 = SectionId("section 1")
SECTION_ID_2 = SectionId("section 2")
ROAD_USER_ID_1 = TrackId("road_user_1")
ROAD_USER_ID_2 = TrackId("road_user_2")

EVENT_OCCURRENCE = datetime(2022, 1, 1, 0, 0, 0, 0)
INTERPOLATED_EVENT_OCCURRENCE = datetime(2022, 12, 31, 23, 59, 59, 0)


@pytest.fixture
def valid_detection() -> Detection:
    detection = Mock(spec=Detection)
    detection.classification = "car"
    detection.confidence = 0.5
    detection.x = 0.0
    detection.y = 0.0
    detection.w = 15.3
    detection.h = 30.5
    detection.frame = 1
    detection.occurrence = datetime(2022, 1, 1, 0, 0, 0, 0)
    detection.interpolated_detection = False
    detection.track_id = TrackId("1")
    detection.video_name = "myhostname_something.mp4"
    return detection


class TestEventType:
    def test_serialize(self) -> None:
        event_type = EventType.ENTER_SCENE
        assert event_type.serialize() == event_type.value

    def test_parse_valid_string(self) -> None:
        event_type = "section-enter"
        assert EventType.parse(event_type) == EventType.SECTION_ENTER

    def test_parse_not_existing_event_type(self) -> None:
        event_type = "foo-bar"
        with pytest.raises(EventTypeParseError):
            EventType.parse(event_type)


class TestEvent:
    @pytest.mark.parametrize("frame", [-1, 0])
    def test_instantiate_event_with_invalid_frame_number(self, frame: int) -> None:
        event_coordinate = ImageCoordinate(0, 0)
        with pytest.raises(ValueError):
            Event(
                road_user_id="1",
                road_user_type="car",
                hostname="my_hostname",
                occurrence=EVENT_OCCURRENCE,
                frame_number=frame,
                section_id=SectionId("N"),
                event_coordinate=event_coordinate,
                event_type=EventType.SECTION_ENTER,
                direction_vector=DirectionVector2D(1, 0),
                video_name="my_video_name.mp4",
                interpolated_occurrence=EVENT_OCCURRENCE,
                interpolated_event_coordinate=event_coordinate,
            )

    def test_instantiate_with_valid_args(self) -> None:
        event_coordinate = ImageCoordinate(0, 0)
        direction = DirectionVector2D(1, 0)
        event = Event(
            road_user_id="1",
            road_user_type="car",
            hostname="my_hostname",
            occurrence=EVENT_OCCURRENCE,
            frame_number=1,
            section_id=SectionId("N"),
            event_coordinate=event_coordinate,
            event_type=EventType.SECTION_ENTER,
            direction_vector=direction,
            video_name="my_video_name.mp4",
            interpolated_occurrence=EVENT_OCCURRENCE,
            interpolated_event_coordinate=event_coordinate,
        )
        assert event.road_user_id == "1"
        assert event.road_user_type == "car"
        assert event.hostname == "my_hostname"
        assert event.occurrence == EVENT_OCCURRENCE
        assert event.frame_number == 1
        assert event.section_id == SectionId("N")
        assert event.event_coordinate == event_coordinate
        assert event.event_type == EventType.SECTION_ENTER
        assert event.direction_vector == direction
        assert event.video_name == "my_video_name.mp4"

    def test_to_dict(self) -> None:
        road_user_id = "1"
        road_user_type = "car"
        hostname = "myhostname"
        occurrence = EVENT_OCCURRENCE
        frame_number = 1
        section_id = SectionId("N")
        event_coordinate = ImageCoordinate(1, 0)
        interpolated_event_coordinate = ImageCoordinate(0.5, 0)
        direction_vector = DirectionVector2D(1, 0)
        video_name = "my_video_name.mp4"
        event = Event(
            road_user_id=road_user_id,
            road_user_type=road_user_type,
            hostname=hostname,
            occurrence=occurrence,
            frame_number=frame_number,
            section_id=section_id,
            event_coordinate=event_coordinate,
            event_type=EventType.SECTION_ENTER,
            direction_vector=direction_vector,
            video_name=video_name,
            interpolated_occurrence=INTERPOLATED_EVENT_OCCURRENCE,
            interpolated_event_coordinate=interpolated_event_coordinate,
        )
        event_dict = event.to_dict()
        expected = {
            ROAD_USER_ID: road_user_id,
            ROAD_USER_TYPE: road_user_type,
            HOSTNAME: hostname,
            OCCURRENCE: occurrence.strftime(DATE_FORMAT),
            FRAME_NUMBER: frame_number,
            SECTION_ID: section_id.serialize(),
            EVENT_COORDINATE: [event_coordinate.x, event_coordinate.y],
            EVENT_TYPE: EventType.SECTION_ENTER.value,
            DIRECTION_VECTOR: [direction_vector.x1, direction_vector.x2],
            VIDEO_NAME: video_name,
            INTERPOLATED_OCCURRENCE: INTERPOLATED_EVENT_OCCURRENCE.strftime(
                DATE_FORMAT
            ),
            INTERPOLATED_EVENT_COORDINATE: [
                interpolated_event_coordinate.x,
                interpolated_event_coordinate.y,
            ],
            GEO_X: None,
            GEO_Y: None,
        }

        assert event_dict == expected


def enter_scene_event_1() -> Event:
    return (
        event_builder.EventBuilder()
        .clean_section_id()
        .add_event_type(EventType.ENTER_SCENE.value)
        .add_second(1)
        .add_road_user_id(ROAD_USER_ID_1.id)
        .build_section_event()
    )


def event_1_section_1() -> Event:
    return (
        event_builder.EventBuilder()
        .add_section_id(SECTION_ID_1.id)
        .add_event_type(EventType.SECTION_ENTER.value)
        .add_second(1)
        .add_road_user_id(ROAD_USER_ID_1.id)
        .build_section_event()
    )


def event_1_section_2() -> Event:
    return (
        event_builder.EventBuilder()
        .add_section_id(SECTION_ID_2.id)
        .add_event_type(EventType.SECTION_ENTER.value)
        .add_second(2)
        .add_road_user_id(ROAD_USER_ID_1.id)
        .build_section_event()
    )


def event_2_section_1() -> Event:
    return (
        event_builder.EventBuilder()
        .add_section_id(SECTION_ID_1.id)
        .add_event_type(EventType.SECTION_LEAVE.value)
        .add_second(3)
        .add_road_user_id(ROAD_USER_ID_1.id)
        .build_section_event()
    )


def event_2_section_2() -> Event:
    return (
        event_builder.EventBuilder()
        .add_section_id(SECTION_ID_2.id)
        .add_event_type(EventType.SECTION_LEAVE.value)
        .add_second(4)
        .add_road_user_id(ROAD_USER_ID_1.id)
        .build_section_event()
    )


def event_3_section_1_road_user_2() -> Event:
    return (
        event_builder.EventBuilder()
        .add_section_id(SECTION_ID_1.id)
        .add_event_type(EventType.SECTION_ENTER.value)
        .add_second(1)
        .add_road_user_id(ROAD_USER_ID_2.id)
        .build_section_event()
    )


def event_3_section_2_road_user_2() -> Event:
    return (
        event_builder.EventBuilder()
        .add_section_id(SECTION_ID_2.id)
        .add_event_type(EventType.SECTION_LEAVE.value)
        .add_second(2)
        .add_road_user_id(ROAD_USER_ID_2.id)
        .build_section_event()
    )


def events(*values: Event) -> FakeEventDataset:
    return FakeEventDataset(values)


def create_repository(subject: Mock | None = None) -> EventRepository:
    if subject is None:
        return EventRepository(FakeEventDatasetFactory())
    return EventRepository(FakeEventDatasetFactory(), subject)


class TestEventRepository:
    def test_add_all_stores_events_and_notifies(self) -> None:
        subject = Mock()
        repository = create_repository(subject)
        added = events(event_2_section_1(), event_1_section_1())

        repository.add_all(added)

        assert repository.get_all() == added
        subject.notify.assert_called_once_with(
            EventRepositoryEvent(added, FakeEventDataset())
        )

    def test_add_all_discards_duplicates(self) -> None:
        repository = create_repository()
        repository.add_all(events(event_1_section_1(), enter_scene_event_1()))

        repository.add_all(events(event_1_section_1(), event_2_section_1()))

        assert list(repository.get_all()) == [
            enter_scene_event_1(),
            event_1_section_1(),
            event_2_section_1(),
        ]

    def test_notify_once_about_all_events_added_within(self) -> None:
        subject = Mock()
        repository = create_repository(subject)

        with repository.notify_once():
            repository.add_all(events(event_1_section_1()), [SECTION_ID_1])
            repository.add_all(events(enter_scene_event_1()))
            subject.notify.assert_not_called()

        assert list(repository.get_all()) == [
            enter_scene_event_1(),
            event_1_section_1(),
        ]
        subject.notify.assert_called_once_with(
            EventRepositoryEvent(
                events(event_1_section_1(), enter_scene_event_1()),
                FakeEventDataset(),
            )
        )

    def test_notify_once_without_added_events_does_not_notify(self) -> None:
        subject = Mock()
        repository = create_repository(subject)

        with repository.notify_once():
            pass

        subject.notify.assert_not_called()

    def test_notify_once_nested_notifies_when_the_outermost_ends(self) -> None:
        subject = Mock()
        repository = create_repository(subject)

        with repository.notify_once():
            with repository.notify_once():
                repository.add_all(events(event_1_section_1()))
            repository.add_all(events(event_2_section_1()))
            subject.notify.assert_not_called()

        subject.notify.assert_called_once_with(
            EventRepositoryEvent(
                events(event_1_section_1(), event_2_section_1()),
                FakeEventDataset(),
            )
        )

    def test_notify_once_notifies_added_events_on_error(self) -> None:
        subject = Mock()
        repository = create_repository(subject)

        with pytest.raises(ValueError):
            with repository.notify_once():
                repository.add_all(events(event_1_section_1()))
                raise ValueError()

        subject.notify.assert_called_once_with(
            EventRepositoryEvent(events(event_1_section_1()), FakeEventDataset())
        )

    def test_notify_once_notifies_added_events_before_clearing(self) -> None:
        subject = Mock()
        repository = create_repository(subject)

        with repository.notify_once():
            repository.add_all(events(event_1_section_1()))
            repository.clear()

        assert subject.notify.call_args_list == [
            call(EventRepositoryEvent(events(event_1_section_1()), FakeEventDataset())),
            call(EventRepositoryEvent(FakeEventDataset(), events(event_1_section_1()))),
        ]

    @pytest.mark.parametrize(
        "remove",
        [
            lambda repository: repository.clear(),
            lambda repository: repository.remove([SECTION_ID_1]),
            lambda repository: repository.remove_events_by_road_user_ids(
                [ROAD_USER_ID_1]
            ),
        ],
    )
    def test_notify_once_notifies_added_events_before_removing_them(
        self, remove: Callable[[EventRepository], None]
    ) -> None:
        repository = EventRepository(FakeEventDatasetFactory(), Subject())
        stored_on_addition: list[list[Event]] = []

        def observe(change: EventRepositoryEvent) -> None:
            if not change.added.is_empty():
                stored_on_addition.append(list(repository.get_all()))

        repository.register_observer(observe)

        with repository.notify_once():
            repository.add_all(events(event_1_section_1()))
            remove(repository)

        assert stored_on_addition == [[event_1_section_1()]]

    def test_add(self) -> None:
        subject = Mock()
        repository = create_repository(subject)

        repository.add(event_1_section_1())

        assert list(repository.get_all()) == [event_1_section_1()]
        subject.notify.assert_called_once_with(
            EventRepositoryEvent(events(event_1_section_1()), FakeEventDataset())
        )

    def test_sections_of_added_events_are_intersected(self) -> None:
        repository = create_repository()
        section_1 = Mock(spec=Section, id=SECTION_ID_1)
        section_2 = Mock(spec=Section, id=SECTION_ID_2)

        repository.add_all(events(event_1_section_1()))

        assert not repository.is_empty()
        assert repository.retain_missing([section_1, section_2]) == [section_2]

    def test_sections_without_events_are_intersected(self) -> None:
        repository = create_repository()
        section_1 = Mock(spec=Section, id=SECTION_ID_1)
        section_2 = Mock(spec=Section, id=SECTION_ID_2)

        repository.add_all(FakeEventDataset(), [SECTION_ID_2])

        assert not repository.is_empty()
        assert repository.retain_missing([section_1, section_2]) == [section_1]

    def test_scene_events_alone_do_not_count(self) -> None:
        repository = create_repository()

        repository.add_all(events(enter_scene_event_1()))

        assert repository.is_empty()

    def test_clear_notifies_removed_events(self) -> None:
        subject = Mock()
        repository = create_repository(subject)
        stored = events(event_1_section_1(), enter_scene_event_1())
        repository.add_all(stored)

        repository.clear()

        assert repository.get_all().is_empty()
        assert repository.is_empty()
        subject.notify.assert_called_with(
            EventRepositoryEvent(FakeEventDataset(), stored)
        )

    def test_clear_empty_repository_does_not_notify(self) -> None:
        subject = Mock()
        repository = create_repository(subject)

        repository.clear()

        subject.notify.assert_not_called()

    def test_remove_sections(self) -> None:
        subject = Mock()
        repository = create_repository(subject)
        section_1 = Mock(spec=Section, id=SECTION_ID_1)
        repository.add_all(
            events(event_1_section_1(), event_1_section_2(), enter_scene_event_1())
        )

        repository.remove([SECTION_ID_1])

        assert list(repository.get_all()) == [
            enter_scene_event_1(),
            event_1_section_2(),
        ]
        assert repository.retain_missing([section_1]) == [section_1]
        subject.notify.assert_called_with(
            EventRepositoryEvent(FakeEventDataset(), events(event_1_section_1()))
        )

    def test_remove_without_intersected_sections_does_not_notify(self) -> None:
        subject = Mock()
        repository = create_repository(subject)

        repository.remove([SECTION_ID_1])

        subject.notify.assert_not_called()

    def test_remove_events_by_road_user_ids(self) -> None:
        subject = Mock()
        repository = create_repository(subject)
        repository.add_all(
            events(
                event_1_section_1(),
                enter_scene_event_1(),
                event_3_section_1_road_user_2(),
            )
        )

        repository.remove_events_by_road_user_ids([ROAD_USER_ID_1])

        assert list(repository.get_all()) == [event_3_section_1_road_user_2()]
        subject.notify.assert_called_with(
            EventRepositoryEvent(
                FakeEventDataset(),
                events(event_1_section_1(), enter_scene_event_1()),
            )
        )

    def test_remove_without_sections_removes_nothing(self) -> None:
        subject = Mock()
        repository = create_repository(subject)
        section_1 = Mock(spec=Section, id=SECTION_ID_1)
        stored = events(event_1_section_1(), event_1_section_2(), enter_scene_event_1())
        repository.add_all(stored)

        repository.remove([])

        assert repository.get_all() == stored
        assert repository.retain_missing([section_1]) == []
        subject.notify.assert_called_with(
            EventRepositoryEvent(FakeEventDataset(), FakeEventDataset())
        )

    def test_remove_events_by_road_user_ids_without_ids_removes_nothing(
        self,
    ) -> None:
        subject = Mock()
        repository = create_repository(subject)
        section_1 = Mock(spec=Section, id=SECTION_ID_1)
        stored = events(event_1_section_1(), enter_scene_event_1())
        repository.add_all(stored)

        repository.remove_events_by_road_user_ids([])

        assert repository.get_all() == stored
        assert repository.retain_missing([section_1]) == []
        subject.notify.assert_called_with(
            EventRepositoryEvent(FakeEventDataset(), FakeEventDataset())
        )

    def test_get_filters_events(self) -> None:
        repository = create_repository()
        repository.add_all(
            events(event_1_section_1(), event_2_section_1(), event_1_section_2())
        )

        actual = repository.get(
            sections=[SECTION_ID_1], event_types=[EventType.SECTION_LEAVE]
        )

        assert list(actual) == [event_2_section_1()]

    def test_get_next_after_and_previous_before(self) -> None:
        repository = create_repository()
        repository.add_all(
            events(event_1_section_1(), event_1_section_2(), event_2_section_1())
        )
        date = event_1_section_2().occurrence

        assert repository.get_next_after(date) == event_2_section_1()
        assert repository.get_previous_before(date) == event_1_section_1()
        assert repository.get_next_after(date, sections=[SECTION_ID_2]) is None


@dataclass
class GeoEventGiven:
    """Holds geo coordinate values for geo event tests."""

    geo_x: float | None
    geo_y: float | None


def create_geo_event_given() -> GeoEventGiven:
    """Creates a GeoEventGiven with default test coordinate values."""
    return GeoEventGiven(geo_x=449245.82, geo_y=5699325.96)


class TestEventGeoCoordinates:
    def test_event_geo_fields_default_to_none(self) -> None:
        event = event_builder.EventBuilder().build_section_event()
        assert event.geo_x is None
        assert event.geo_y is None

    def test_event_carries_geo_coordinates(self) -> None:
        given = create_geo_event_given()
        event = event_builder.EventBuilder(
            geo_x=given.geo_x, geo_y=given.geo_y
        ).build_section_event()
        assert event.geo_x == given.geo_x
        assert event.geo_y == given.geo_y

    def test_to_dict_includes_geo_coordinates(self) -> None:
        given = create_geo_event_given()
        event = event_builder.EventBuilder(
            geo_x=given.geo_x, geo_y=given.geo_y
        ).build_section_event()
        d = event.to_dict()
        assert d[GEO_X] == given.geo_x
        assert d[GEO_Y] == given.geo_y
