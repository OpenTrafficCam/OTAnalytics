from abc import ABC, abstractmethod
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from typing import Iterable, Iterator, Optional, Sequence

from OTAnalytics.domain.common import DataclassValidation
from OTAnalytics.domain.geometry import DirectionVector2D, ImageCoordinate
from OTAnalytics.domain.observer import OBSERVER, Subject
from OTAnalytics.domain.section import Section, SectionId
from OTAnalytics.domain.track import TrackId
from OTAnalytics.domain.types import EventType

EVENT_LIST = "event_list"
ROAD_USER_ID = "road_user_id"
ROAD_USER_TYPE = "road_user_type"
HOSTNAME = "hostname"
OCCURRENCE = "occurrence"
FRAME_NUMBER = "frame_number"
SECTION_ID = "section_id"
EVENT_COORDINATE = "event_coordinate"
EVENT_TYPE = "event_type"
DIRECTION_VECTOR = "direction_vector"
VIDEO_NAME = "video_name"
INTERPOLATED_OCCURRENCE = "interpolated_occurrence"
INTERPOLATED_EVENT_COORDINATE = "interpolated_event_coordinate"
GEO_X: str = "geo_x"
GEO_Y: str = "geo_y"

DATE_FORMAT: str = "%Y-%m-%d %H:%M:%S.%f"
FILE_NAME_PATTERN = r"(?P<hostname>[A-Za-z0-9]+)_.*\..*"


class ImproperFormattedFilename(Exception):
    """This exception indicates an improper formatted file name."""

    pass


@dataclass(frozen=True, kw_only=True)
class Event(DataclassValidation):
    """A traffic event triggered by some traffic event holding all necessary
    information for further processing.

    One party involved in this event is a road user. It is not required for necessarily
    required for more than 1 party to be involved in this event.

    An event can be raised upon certain traffic actions.
    To give an example such actions could be:
    - a vehicle has entered a section
    - a vehicle has left a section
    - section entered by a vehicle

    Raises:
        ValueError: vehicle_id < 1
        ValueError: frame_number < 1

    Attributes:
        road_user_id (str): the road user id involved with this event. It must be
            greater equal one.
        road_user_type (str): the road user type involved with this event.
        hostname (str): the OTCamera hostname that the video is associated with.
        occurrence (datetime): the time when this event occurred.
        frame_number (int): the video frame number that this event is associated with
        section_id (Optional[SectionId]): only set when event type is of section
            Defaults to `None`.
        event_coordinate (ImageCoordinate): location where the event occurred in
            the video.
        event_type (EventType): this event's type.
        direction_vector (DirectionVector2D): a 2-dimensional direction vector denoting
            the direction of the road user associated with this event.
        video_name (str): the video name associated with this event.
        interpolated_occurrence (datetime): the interpolated time when this
            event occurred.
        interpolated_event_coordinate (ImageCoordinate): interpolated event
            coordinate between two detections.
        geo_x (float | None): optional geo x coordinate. Defaults to None.
        geo_y (float | None): optional geo y coordinate. Defaults to None.
    """

    road_user_id: str
    road_user_type: str
    hostname: str
    occurrence: datetime
    frame_number: int
    section_id: Optional[SectionId]
    event_coordinate: ImageCoordinate
    event_type: EventType
    direction_vector: DirectionVector2D
    video_name: str
    interpolated_occurrence: datetime
    interpolated_event_coordinate: ImageCoordinate
    geo_x: float | None = None
    geo_y: float | None = None

    def _validate(self) -> None:
        self._validate_frame_number_greater_equal_one()

    def _validate_frame_number_greater_equal_one(self) -> None:
        if self.frame_number < 1:
            raise (
                ValueError(
                    (
                        "frame number must be greater equal one, "
                        f"but is {self.frame_number}"
                    )
                )
            )

    def to_dict(self) -> dict:
        """Convert event into dict to interact with other parts of the system,
        e.g. serialization.

        Returns:
            dict: serialized event
        """
        return {
            ROAD_USER_ID: self.road_user_id,
            ROAD_USER_TYPE: self.road_user_type,
            HOSTNAME: self.hostname,
            OCCURRENCE: self.occurrence.strftime(DATE_FORMAT),
            FRAME_NUMBER: self.frame_number,
            SECTION_ID: self._serialized_section_id(),
            EVENT_COORDINATE: self.event_coordinate.to_list(),
            EVENT_TYPE: self.event_type.value,
            DIRECTION_VECTOR: self.direction_vector.to_list(),
            VIDEO_NAME: self.video_name,
            INTERPOLATED_OCCURRENCE: self.interpolated_occurrence.strftime(DATE_FORMAT),
            INTERPOLATED_EVENT_COORDINATE: self.interpolated_event_coordinate.to_list(),
            GEO_X: self.geo_x,
            GEO_Y: self.geo_y,
        }

    def to_typed_dict(self) -> dict:
        """Convert event into dict to interact with other parts of the system,
        e.g. serialization.

        Returns:
            dict: serialized event
        """
        return {
            ROAD_USER_ID: self.road_user_id,
            ROAD_USER_TYPE: self.road_user_type,
            HOSTNAME: self.hostname,
            OCCURRENCE: self.occurrence,
            FRAME_NUMBER: self.frame_number,
            SECTION_ID: self._serialized_section_id(),
            EVENT_COORDINATE: self.event_coordinate.to_list(),
            EVENT_TYPE: self.event_type.value,
            DIRECTION_VECTOR: self.direction_vector.to_list(),
            VIDEO_NAME: self.video_name,
            INTERPOLATED_OCCURRENCE: self.interpolated_occurrence,
            INTERPOLATED_EVENT_COORDINATE: self.interpolated_event_coordinate.to_list(),
            GEO_X: self.geo_x,
            GEO_Y: self.geo_y,
        }

    def _serialized_section_id(self) -> Optional[str]:
        return self.section_id.serialize() if self.section_id else None


class SectionIdSet(ABC):
    """A set of section ids."""

    @abstractmethod
    def __iter__(self) -> Iterator[SectionId]:
        raise NotImplementedError

    @abstractmethod
    def __len__(self) -> int:
        raise NotImplementedError

    @abstractmethod
    def __contains__(self, section_id: object) -> bool:
        raise NotImplementedError

    @abstractmethod
    def __eq__(self, other: object) -> bool:
        raise NotImplementedError

    @abstractmethod
    def union(self, other: "SectionIdSet") -> "SectionIdSet":
        raise NotImplementedError

    @abstractmethod
    def difference(self, other: "SectionIdSet") -> "SectionIdSet":
        raise NotImplementedError


class EventDataset(ABC):
    """An immutable collection of events, sorted by occurrence, road user id,
    section id and event type, without duplicates."""

    @abstractmethod
    def __iter__(self) -> Iterator[Event]:
        """Iterate over the events in the dataset."""
        raise NotImplementedError

    @abstractmethod
    def __len__(self) -> int:
        """Return the number of events in the dataset."""
        raise NotImplementedError

    @abstractmethod
    def __eq__(self, other: object) -> bool:
        raise NotImplementedError

    @abstractmethod
    def is_empty(self) -> bool:
        """Check if the dataset contains no events."""
        raise NotImplementedError

    @abstractmethod
    def add_all(self, other: "EventDataset") -> "EventDataset":
        """Return the union of both datasets without duplicates."""
        raise NotImplementedError

    @abstractmethod
    def filter(
        self,
        start_date: datetime | None = None,
        end_date: datetime | None = None,
        sections: Iterable[SectionId] | None = None,
        event_types: Iterable[EventType] | None = None,
        road_user_ids: Iterable[str] | None = None,
    ) -> "EventDataset":
        """Return the events matching all given criteria. The dates are inclusive.
        A criterion that is None or empty does not restrict."""
        raise NotImplementedError

    @abstractmethod
    def remove(
        self,
        sections: Iterable[SectionId] | None = None,
        road_user_ids: Iterable[str] | None = None,
    ) -> "EventDataset":
        """Return the events matching none of the given criteria. A criterion that
        is None or empty removes nothing."""
        raise NotImplementedError

    @abstractmethod
    def section_ids(self) -> SectionIdSet:
        """Return the ids of the sections the events belong to."""
        raise NotImplementedError

    @abstractmethod
    def first_after(self, date: datetime) -> Optional[Event]:
        """Return the first event occurring strictly after the given date."""
        raise NotImplementedError

    @abstractmethod
    def last_before(self, date: datetime) -> Optional[Event]:
        """Return the last event occurring strictly before the given date."""
        raise NotImplementedError


class EventDatasetFactory(ABC):
    """Creates event datasets."""

    @abstractmethod
    def empty(self) -> EventDataset:
        """Create a dataset without events.

        Returns:
            EventDataset: an empty dataset of the implementation's type, to which
                events can be added with `EventDataset.add_all`.
        """
        raise NotImplementedError

    @abstractmethod
    def from_events(self, events: Iterable[Event]) -> EventDataset:
        """Create a dataset holding the given events.

        Like every `EventDataset`, the result is sorted and holds no duplicates:
        events that are equal in all attributes are kept only once, regardless of
        the order in which they are given.

        Args:
            events (Iterable[Event]): the events to hold, in any order and possibly
                with duplicates.

        Returns:
            EventDataset: a dataset of the implementation's type with each distinct
                event once. Empty if no events are given.
        """
        raise NotImplementedError

    def merge(self, datasets: Iterable[EventDataset]) -> EventDataset:
        """Return the union of all datasets without duplicates."""
        merged = self.empty()
        for dataset in datasets:
            merged = merged.add_all(dataset)
        return merged


@dataclass
class EventRepositoryEvent:
    """Holds information on changes made in the event repository.

    Args:
        added (EventDataset): events added to repository.
        removed (EventDataset): events removed from the repository.
    """

    added: EventDataset
    removed: EventDataset


class EventRepository:
    """The repository to store events.

    A section counts as intersected once events were created for it, even if
    there are none.
    """

    def __init__(
        self,
        event_dataset_factory: EventDatasetFactory,
        subject: Subject[EventRepositoryEvent] = Subject[EventRepositoryEvent](),
    ) -> None:
        self._subject = subject
        self._event_dataset_factory = event_dataset_factory
        self._events = event_dataset_factory.empty()
        self._intersected_sections: set[SectionId] = set()
        self._notify_once_depth = 0
        self._pending_added: EventDataset | None = None

    def register_observer(self, observer: OBSERVER[EventRepositoryEvent]) -> None:
        """Register observer to listen to repository changes."""
        self._subject.register(observer)

    @contextmanager
    def notify_once(self) -> Iterator[None]:
        """Notify observers once about all events added within this context.

        Observers are notified when the outermost context ends, also on errors.
        Removing events notifies the events added so far first.
        """
        self._notify_once_depth += 1
        try:
            yield
        finally:
            self._notify_once_depth -= 1
            if self._notify_once_depth == 0:
                self._notify_pending_added()

    def _notify_added(self, added: EventDataset) -> None:
        if self._notify_once_depth == 0:
            self._subject.notify(
                EventRepositoryEvent(added, self._event_dataset_factory.empty())
            )
        elif self._pending_added is None:
            self._pending_added = added
        else:
            self._pending_added = self._pending_added.add_all(added)

    def _notify_pending_added(self) -> None:
        added = self._pending_added
        if added is None:
            return
        self._pending_added = None
        self._subject.notify(
            EventRepositoryEvent(added, self._event_dataset_factory.empty())
        )

    def _notify_removed(self, removed: EventDataset) -> None:
        self._subject.notify(
            EventRepositoryEvent(self._event_dataset_factory.empty(), removed)
        )

    def add(self, event: Event) -> None:
        """Add an event to the repository."""
        self.add_all(self._event_dataset_factory.from_events([event]))

    def add_all(
        self, events: EventDataset, sections: list[SectionId] | None = None
    ) -> None:
        """Add events to the repository and mark the sections used to create them
        as intersected.

        Args:
            events (EventDataset): the events
            sections (list[SectionId]): the sections which have been used to
                generate the events
        """
        self._events = self._events.add_all(events)
        self._intersected_sections.update(sections or [])
        self._intersected_sections.update(events.section_ids())
        self._notify_added(events)

    def get_all(self) -> EventDataset:
        """Get all events stored in the repository."""
        return self._events

    def clear(self) -> None:
        """Clear the repository and notify observers only if it was filled."""
        if self._events.is_empty() and not self._intersected_sections:
            return
        # Observers of pending additions must see the events before they are gone.
        self._notify_pending_added()
        removed = self._events
        self._events = self._event_dataset_factory.empty()
        self._intersected_sections = set()
        self._notify_removed(removed)

    def remove(self, sections: list[SectionId]) -> None:
        """Remove the events of the given sections."""
        if not self._intersected_sections:
            return
        self._notify_pending_added()
        if not sections:
            self._notify_removed(self._event_dataset_factory.empty())
            return
        removed = self._events.filter(sections=sections)
        self._events = self._events.remove(sections=sections)
        self._intersected_sections.difference_update(sections)
        self._notify_removed(removed)

    def is_empty(self) -> bool:
        """Whether no section is intersected."""
        return not self._intersected_sections

    def retain_missing(self, all: list[Section]) -> list[Section]:
        """Return the sections no events have been generated for."""
        return [
            section for section in all if section.id not in self._intersected_sections
        ]

    def get_next_after(
        self,
        date: datetime,
        sections: Sequence[SectionId] | None = None,
        event_types: Sequence[EventType] | None = None,
    ) -> Optional[Event]:
        return self.get(sections=sections, event_types=event_types).first_after(date)

    def get_previous_before(
        self,
        date: datetime,
        sections: Sequence[SectionId] | None = None,
        event_types: Sequence[EventType] | None = None,
    ) -> Optional[Event]:
        return self.get(sections=sections, event_types=event_types).last_before(date)

    def get(
        self,
        start_date: datetime | None = None,
        end_date: datetime | None = None,
        sections: Sequence[SectionId] | None = None,
        event_types: Sequence[EventType] | None = None,
    ) -> EventDataset:
        return self._events.filter(
            start_date=start_date,
            end_date=end_date,
            sections=sections,
            event_types=event_types,
        )

    def remove_events_by_road_user_ids(self, road_user_ids: Iterable[TrackId]) -> None:
        """Remove the events of the given road users and notify observers."""
        ids = [road_user_id.id for road_user_id in road_user_ids]
        self._notify_pending_added()
        if not ids:
            self._notify_removed(self._event_dataset_factory.empty())
            return
        removed = self._events.filter(road_user_ids=ids)
        self._events = self._events.remove(road_user_ids=ids)
        self._notify_removed(removed)
