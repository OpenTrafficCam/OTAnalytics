from typing import Iterable, Protocol

from OTAnalytics.application.analysis.intersect import (
    RunIntersect,
    group_sections_by_offset,
)
from OTAnalytics.domain.event import EventDataset, EventDatasetFactory
from OTAnalytics.domain.intersect import Intersector, IntersectParallelizationStrategy
from OTAnalytics.domain.section import Area, LineSection, Section
from OTAnalytics.domain.track_dataset.track_dataset import TrackDataset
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
    """Use the track points inside area sections to create events."""

    def __init__(self, event_dataset_factory: EventDatasetFactory) -> None:
        self._event_dataset_factory = event_dataset_factory

    def intersect(
        self, track_dataset: TrackDataset, sections: Iterable[Section]
    ) -> EventDataset:
        events = self._event_dataset_factory.empty()
        for offset, section_group in group_sections_by_offset(
            sections, EventType.SECTION_ENTER
        ).items():
            events = events.add_all(track_dataset.area_events(section_group, offset))
        return events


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
