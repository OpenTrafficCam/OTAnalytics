from datetime import datetime
from typing import Iterable, Iterator, Optional

from OTAnalytics.domain.event import (
    Event,
    EventDataset,
    EventDatasetFactory,
    SectionIdSet,
)
from OTAnalytics.domain.section import SectionId
from OTAnalytics.domain.types import EventType


class FakeSectionIdSet(SectionIdSet):
    def __init__(self, ids: Iterable[SectionId] = ()) -> None:
        self._ids = sorted(set(ids), key=lambda section_id: section_id.id)

    def __iter__(self) -> Iterator[SectionId]:
        return iter(self._ids)

    def __len__(self) -> int:
        return len(self._ids)

    def __contains__(self, section_id: object) -> bool:
        return section_id in self._ids

    def __eq__(self, other: object) -> bool:
        return isinstance(other, SectionIdSet) and list(other) == self._ids

    def union(self, other: SectionIdSet) -> SectionIdSet:
        return FakeSectionIdSet([*self._ids, *other])

    def difference(self, other: SectionIdSet) -> SectionIdSet:
        return FakeSectionIdSet(_id for _id in self._ids if _id not in other)


def _sort_key(event: Event) -> tuple:
    section = event.section_id.id if event.section_id else ""
    return event.occurrence, event.road_user_id, section, event.event_type.value


class FakeEventDataset(EventDataset):
    """List based EventDataset with the semantics of the interface."""

    def __init__(self, events: Iterable[Event] | None = None) -> None:
        self._events = sorted(dict.fromkeys(events or []), key=_sort_key)

    def __iter__(self) -> Iterator[Event]:
        return iter(self._events)

    def __len__(self) -> int:
        return len(self._events)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, FakeEventDataset) and self._events == other._events

    def __repr__(self) -> str:
        return f"FakeEventDataset({self._events})"

    def is_empty(self) -> bool:
        return not self._events

    def add_all(self, other: EventDataset) -> EventDataset:
        return FakeEventDataset([*self._events, *other])

    def filter(
        self,
        start_date: datetime | None = None,
        end_date: datetime | None = None,
        sections: Iterable[SectionId] | None = None,
        event_types: Iterable[EventType] | None = None,
        road_user_ids: Iterable[str] | None = None,
    ) -> EventDataset:
        section_list = list(sections or [])
        type_list = list(event_types or [])
        user_list = list(road_user_ids or [])
        return FakeEventDataset(
            event
            for event in self._events
            if (start_date is None or event.occurrence >= start_date)
            and (end_date is None or event.occurrence <= end_date)
            and (not section_list or event.section_id in section_list)
            and (not type_list or event.event_type in type_list)
            and (not user_list or event.road_user_id in user_list)
        )

    def remove(
        self,
        sections: Iterable[SectionId] | None = None,
        road_user_ids: Iterable[str] | None = None,
    ) -> EventDataset:
        section_list = list(sections or [])
        user_list = list(road_user_ids or [])
        return FakeEventDataset(
            event
            for event in self._events
            if event.section_id not in section_list
            and event.road_user_id not in user_list
        )

    def section_ids(self) -> SectionIdSet:
        return FakeSectionIdSet(
            event.section_id for event in self._events if event.section_id
        )

    def first_after(self, date: datetime) -> Optional[Event]:
        return next((e for e in self._events if e.occurrence > date), None)

    def last_before(self, date: datetime) -> Optional[Event]:
        return next((e for e in reversed(self._events) if e.occurrence < date), None)


class FakeEventDatasetFactory(EventDatasetFactory):
    def empty(self) -> EventDataset:
        return FakeEventDataset()

    def from_events(self, events: Iterable[Event]) -> EventDataset:
        return FakeEventDataset(events)
