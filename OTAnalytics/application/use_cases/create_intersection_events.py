from typing import Iterable, Protocol

from OTAnalytics.application.analysis.intersect import (
    RunIntersect,
    group_sections_by_offset,
)
from OTAnalytics.domain.event import (
    EventBuilder,
    EventDataset,
    EventDatasetFactory,
    PythonEventDataset,
    SectionEventBuilder,
)
from OTAnalytics.domain.geometry import (
    RelativeOffsetCoordinate,
    calculate_direction_vector,
)
from OTAnalytics.domain.intersect import Intersector, IntersectParallelizationStrategy
from OTAnalytics.domain.section import Area, LineSection, Section
from OTAnalytics.domain.track_dataset.track_dataset import (
    IntersectionError,
    TrackDataset,
)
from OTAnalytics.domain.types import EventType


class IntersectByIntersectionPoints(Intersector):
    """Use intersection points of tracks and sections to create events.

    This strategy is intended to be used with LineSections.
    """

    def __init__(self, event_dataset_factory: EventDatasetFactory) -> None:
        self._event_dataset_factory = event_dataset_factory

    def intersect(
        self, track_dataset: TrackDataset, sections: Iterable[Section]
    ) -> EventDataset:
        events = self._event_dataset_factory.empty()
        for offset, section_group in group_sections_by_offset(
            sections, EventType.SECTION_ENTER
        ).items():
            events = events.add_all(
                track_dataset.intersection_points(section_group, offset).create_events(
                    offset
                )
            )
        return events


class IntersectAreaByTrackPoints(Intersector):
    def __init__(self, event_dataset_factory: EventDatasetFactory) -> None:
        self._event_dataset_factory = event_dataset_factory

    def intersect(
        self, track_dataset: TrackDataset, sections: Iterable[Section]
    ) -> EventDataset:
        event_builder = SectionEventBuilder()
        events = self._event_dataset_factory.empty()
        for offset, section_group in group_sections_by_offset(
            sections, EventType.SECTION_ENTER
        ).items():
            result = self.__do_intersect(
                track_dataset, section_group, offset, event_builder
            )
            events = events.add_all(result)
        return events

    def __do_intersect(
        self,
        track_dataset: TrackDataset,
        sections: list[Section],
        offset: RelativeOffsetCoordinate,
        event_builder: EventBuilder,
    ) -> EventDataset:
        contained_by_sections_result = track_dataset.contained_by_sections(
            sections, offset
        )

        events = []
        for (
            track_id,
            contained_by_sections_masks,
        ) in contained_by_sections_result.items():
            if not (track := track_dataset.get_for(track_id)):
                raise IntersectionError(
                    "Track not found. Unable to create intersection event "
                    f"for track {track_id}."
                )
            track_detections = track.detections
            for section_id, section_entered_mask in contained_by_sections_masks:
                event_builder.add_section_id(section_id)
                event_builder.add_road_user_type(track.classification)

                track_starts_inside_area = section_entered_mask[0]
                if track_starts_inside_area:
                    first_detection = track_detections[0]
                    first_coord = first_detection.get_coordinate(offset)
                    second_coord = track_detections[1].get_coordinate(offset)

                    event_builder.add_event_type(EventType.SECTION_ENTER)
                    event_builder.add_direction_vector(
                        calculate_direction_vector(
                            first_coord.x,
                            first_coord.y,
                            second_coord.x,
                            second_coord.y,
                        )
                    )
                    event_builder.add_event_coordinate(
                        first_detection.x, first_detection.y
                    )
                    event_builder.add_interpolated_event_coordinate(
                        first_detection.x, first_detection.y
                    )
                    event_builder.add_interpolated_occurrence(
                        first_detection.occurrence
                    )
                    event = event_builder.create_event(first_detection)
                    events.append(event)

                section_currently_entered = track_starts_inside_area
                for current_index, current_detection in enumerate(
                    track_detections[1:], start=1
                ):
                    entered = section_entered_mask[current_index]
                    if section_currently_entered == entered:
                        continue

                    prev_coord = track_detections[current_index - 1].get_coordinate(
                        offset
                    )
                    current_coord = current_detection.get_coordinate(offset)

                    event_builder.add_direction_vector(
                        calculate_direction_vector(
                            prev_coord.x,
                            prev_coord.y,
                            current_coord.x,
                            current_coord.y,
                        )
                    )
                    event_builder.add_event_coordinate(current_coord.x, current_coord.y)
                    event_builder.add_interpolated_event_coordinate(
                        current_coord.x, current_coord.y
                    )
                    event_builder.add_interpolated_occurrence(
                        current_detection.occurrence
                    )

                    if entered:
                        event_builder.add_event_type(EventType.SECTION_ENTER)
                    else:
                        event_builder.add_event_type(EventType.SECTION_LEAVE)

                    event = event_builder.create_event(current_detection)
                    events.append(event)
                    section_currently_entered = entered

        return PythonEventDataset(events)


class RunCreateIntersectionEvents:
    def __init__(
        self,
        intersect_line_section: Intersector,
        intersect_area_section: Intersector,
        track_dataset: TrackDataset,
        sections: Iterable[Section],
    ):
        self._intersect_line_section = intersect_line_section
        self._intersect_area_section = intersect_area_section
        self._track_dataset = track_dataset
        self._sections = sections

    def create(self) -> EventDataset:
        line_sections, area_sections = separate_sections(self._sections)
        line_events = self._intersect_line_section.intersect(
            self._track_dataset, line_sections
        )
        area_events = self._intersect_area_section.intersect(
            self._track_dataset, area_sections
        )
        return line_events.add_all(area_events)


class GetTracks(Protocol):
    def as_dataset(self) -> TrackDataset: ...


class BatchedTracksRunIntersect(RunIntersect):
    def __init__(
        self,
        intersect_parallelizer: IntersectParallelizationStrategy,
        get_tracks: GetTracks,
        event_dataset_factory: EventDatasetFactory,
    ) -> None:
        self._intersect_parallelizer = intersect_parallelizer
        self._get_tracks = get_tracks
        self._event_dataset_factory = event_dataset_factory

    def __call__(self, sections: Iterable[Section]) -> EventDataset:
        filtered_tracks = self._get_tracks.as_dataset()
        filtered_tracks.calculate_geometries_for(
            {_section.get_offset(EventType.SECTION_ENTER) for _section in sections}
        )

        batches = filtered_tracks.split(self._intersect_parallelizer.num_processes)

        tasks = [(batch, sections) for batch in batches]
        return self._intersect_parallelizer.execute(
            CreateEventsTask(self._event_dataset_factory), tasks
        )


class CreateEventsTask:
    """Creates the events of a batch of tracks. It can be pickled to run in a
    worker process."""

    def __init__(self, event_dataset_factory: EventDatasetFactory) -> None:
        self._event_dataset_factory = event_dataset_factory

    def __call__(
        self, tracks: TrackDataset, sections: Iterable[Section]
    ) -> EventDataset:
        return RunCreateIntersectionEvents(
            intersect_line_section=IntersectByIntersectionPoints(
                self._event_dataset_factory
            ),
            intersect_area_section=IntersectAreaByTrackPoints(
                self._event_dataset_factory
            ),
            track_dataset=tracks,
            sections=sections,
        ).create()


def separate_sections(
    sections: Iterable[Section],
) -> tuple[Iterable[LineSection], Iterable[Area]]:
    line_sections = []
    area_sections = []
    for section in sections:
        if isinstance(section, LineSection):
            line_sections.append(section)
        elif isinstance(section, Area):
            area_sections.append(section)
        else:
            raise TypeError(
                "Unable to separate section. "
                f"Unknown section type for section {section.name} "
                f"with type {type(section)}"
            )

    return line_sections, area_sections
