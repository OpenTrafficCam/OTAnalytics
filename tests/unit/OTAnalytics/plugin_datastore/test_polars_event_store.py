import pickle
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from OTAnalytics.domain.event import Event
from OTAnalytics.domain.geometry import DirectionVector2D, ImageCoordinate
from OTAnalytics.domain.section import SectionId
from OTAnalytics.domain.types import EventType
from OTAnalytics.plugin_datastore.polars_event_store import (
    PolarsEventDataset,
    PolarsEventDatasetFactory,
    PolarsSectionIdSet,
)

SECTION_1 = SectionId("1")
SECTION_2 = SectionId("2")
BERLIN = ZoneInfo("Europe/Berlin")


def create_event(
    second: int,
    road_user_id: str = "track-1",
    section_id: SectionId | None = SECTION_1,
    event_type: EventType = EventType.SECTION_ENTER,
    geo: tuple[float, float] | None = None,
) -> Event:
    occurrence = datetime(2023, 5, 24, 8, 0, second, tzinfo=timezone.utc)
    return Event(
        road_user_id=road_user_id,
        road_user_type="car",
        hostname="myhostname",
        occurrence=occurrence,
        frame_number=second + 1,
        section_id=section_id,
        event_coordinate=ImageCoordinate(1.0, 2.0),
        event_type=event_type,
        direction_vector=DirectionVector2D(1.0, 0.0),
        video_name="myhostname_something.mp4",
        interpolated_occurrence=occurrence,
        interpolated_event_coordinate=ImageCoordinate(1.5, 2.5),
        geo_x=geo[0] if geo else None,
        geo_y=geo[1] if geo else None,
    )


def dataset(*events: Event) -> PolarsEventDataset:
    return PolarsEventDataset.from_events(list(events))


class TestPolarsEventDataset:
    def test_round_trip_keeps_all_attributes(self) -> None:
        event = create_event(1, geo=(10.0, 20.0))

        assert list(dataset(event)) == [event]

    def test_round_trip_of_event_without_section(self) -> None:
        event = create_event(1, section_id=None, event_type=EventType.ENTER_SCENE)

        assert list(dataset(event)) == [event]

    def test_empty(self) -> None:
        target = PolarsEventDatasetFactory().empty()

        assert target.is_empty()
        assert len(target) == 0
        assert list(target) == []

    def test_from_events_sorts_and_discards_duplicates(self) -> None:
        first = create_event(1)
        second = create_event(2)

        actual = PolarsEventDatasetFactory().from_events([second, first, second])

        assert list(actual) == [first, second]

    def test_add_all_sorts_and_discards_duplicates(self) -> None:
        first = create_event(1)
        second = create_event(2)
        scene = create_event(1, section_id=None, event_type=EventType.ENTER_SCENE)

        actual = dataset(second, first).add_all(dataset(first, scene))

        assert list(actual) == [scene, first, second]

    def test_add_all_to_empty_keeps_time_zone(self) -> None:
        event = create_event(1)

        actual = PolarsEventDatasetFactory().empty().add_all(dataset(event))

        assert list(actual) == [event]
        assert actual.first_after(datetime(2023, 5, 24, tzinfo=timezone.utc)) == event

    def test_queries_on_empty_dataset_accept_time_zone_aware_dates(self) -> None:
        target = PolarsEventDatasetFactory().empty()
        date = datetime(2023, 5, 24, tzinfo=timezone.utc)

        assert target.filter(start_date=date, end_date=date).is_empty()
        assert target.first_after(date) is None
        assert target.last_before(date) is None

    def test_add_all_with_and_without_geo_columns(self) -> None:
        with_geo = create_event(1, geo=(10.0, 20.0))
        without_geo = create_event(2)

        actual = dataset(with_geo).add_all(dataset(without_geo))

        assert list(actual) == [with_geo, without_geo]

    def test_add_all_converts_other_implementations(self) -> None:
        event = create_event(1)

        actual = dataset().add_all(_ListDataset([event]))  # type: ignore[arg-type]

        assert list(actual) == [event]

    def test_factory_merges_many_datasets(self) -> None:
        first, second, third = (create_event(second) for second in (1, 2, 3))

        actual = PolarsEventDatasetFactory().merge(
            [
                dataset(third, first),
                PolarsEventDatasetFactory().empty(),
                _ListDataset([second, first]),  # type: ignore[list-item]
            ]
        )

        assert list(actual) == [first, second, third]

    def test_factory_merges_nothing_to_empty_dataset(self) -> None:
        assert PolarsEventDatasetFactory().merge([]).is_empty()

    def test_filter_by_time_is_inclusive(self) -> None:
        events = [create_event(second) for second in (1, 2, 3)]

        actual = dataset(*events).filter(
            start_date=events[1].occurrence, end_date=events[2].occurrence
        )

        assert list(actual) == events[1:]

    def test_filter_by_sections_types_and_road_users(self) -> None:
        match = create_event(1, road_user_id="a", section_id=SECTION_1)
        other_section = create_event(2, road_user_id="a", section_id=SECTION_2)
        other_type = create_event(
            3, road_user_id="a", event_type=EventType.SECTION_LEAVE
        )
        other_user = create_event(4, road_user_id="b")
        scene = create_event(5, section_id=None, event_type=EventType.ENTER_SCENE)

        actual = dataset(match, other_section, other_type, other_user, scene).filter(
            sections=[SECTION_1],
            event_types=[EventType.SECTION_ENTER],
            road_user_ids=["a"],
        )

        assert list(actual) == [match]

    def test_filter_without_criteria_keeps_all(self) -> None:
        events = [create_event(1), create_event(2, section_id=None)]

        assert dataset(*events).filter(sections=[], event_types=None) == dataset(
            *events
        )

    def test_remove_by_sections_keeps_events_without_section(self) -> None:
        section_1 = create_event(1, section_id=SECTION_1)
        section_2 = create_event(2, section_id=SECTION_2)
        scene = create_event(3, section_id=None, event_type=EventType.ENTER_SCENE)

        actual = dataset(section_1, section_2, scene).remove(sections=[SECTION_1])

        assert list(actual) == [section_2, scene]

    def test_remove_by_road_user_ids(self) -> None:
        keep = create_event(1, road_user_id="a")
        drop = create_event(2, road_user_id="b", section_id=None)

        assert list(dataset(keep, drop).remove(road_user_ids=["b"])) == [keep]

    def test_remove_without_criteria_removes_nothing(self) -> None:
        events = dataset(create_event(1))

        assert events.remove() == events

    def test_first_after_and_last_before_are_strict(self) -> None:
        first, second, third = (create_event(second) for second in (1, 2, 3))
        target = dataset(first, second, third)

        assert target.first_after(second.occurrence) == third
        assert target.last_before(second.occurrence) == first
        assert target.first_after(third.occurrence) is None
        assert target.last_before(first.occurrence) is None

    def test_first_after_resolves_ties_by_order(self) -> None:
        earlier = create_event(2, road_user_id="a")
        later = create_event(2, road_user_id="b")
        target = dataset(later, earlier)

        assert target.first_after(create_event(1).occurrence) == earlier
        assert target.last_before(create_event(3).occurrence) == later

    def test_filter_compares_instants_across_time_zones(self) -> None:
        event = create_event(1)
        berlin = event.occurrence.astimezone(BERLIN)

        target = dataset(event)

        assert list(target.filter(start_date=berlin, end_date=berlin)) == [event]
        assert target.first_after(berlin - timedelta(seconds=1)) == event
        assert target.last_before(berlin + timedelta(seconds=1)) == event

    def test_add_all_merges_datasets_of_different_time_zones(self) -> None:
        utc = create_event(1)
        berlin = _in_time_zone(create_event(2), BERLIN)

        actual = dataset(utc).add_all(dataset(berlin))

        assert list(actual) == [utc, berlin]

    def test_naive_dates_are_taken_as_utc(self) -> None:
        aware = create_event(1)
        utc = create_event(2)
        naive = _in_time_zone(utc, None)

        actual = dataset(aware).add_all(dataset(naive))

        assert list(actual) == [aware, utc]
        assert actual.first_after(naive.occurrence - timedelta(seconds=1)) == utc

    def test_section_ids(self) -> None:
        events = dataset(
            create_event(1, section_id=SECTION_2),
            create_event(2, section_id=SECTION_1),
            create_event(3, section_id=None),
        )

        assert events.section_ids() == PolarsSectionIdSet([SECTION_1, SECTION_2])

    def test_can_be_pickled(self) -> None:
        events = dataset(create_event(1), create_event(2, section_id=None))

        assert pickle.loads(pickle.dumps(events)) == events


def _in_time_zone(event: Event, zone: ZoneInfo | timezone | None) -> Event:
    def convert(value: datetime) -> datetime:
        if zone is None:
            return value.replace(tzinfo=None)
        return value.astimezone(zone)

    return replace(
        event,
        occurrence=convert(event.occurrence),
        interpolated_occurrence=convert(event.interpolated_occurrence),
    )


class TestPolarsSectionIdSet:
    def test_set_operations(self) -> None:
        first = PolarsSectionIdSet([SECTION_1, SECTION_2])
        second = PolarsSectionIdSet([SECTION_2])

        assert list(first.union(second)) == [SECTION_1, SECTION_2]
        assert list(first.difference(second)) == [SECTION_1]
        assert SECTION_1 in first
        assert SECTION_1 not in second
        assert len(first) == 2


class _ListDataset:
    """Any iterable of events stands in for another EventDataset."""

    def __init__(self, events: list[Event]) -> None:
        self._events = events

    def __iter__(self):  # type: ignore[no-untyped-def]
        return iter(self._events)
