from collections.abc import Callable, Iterable, Sequence

from OTAnalytics.domain.event import EventDataset, EventDatasetFactory
from OTAnalytics.domain.intersect import IntersectParallelizationStrategy
from OTAnalytics.domain.section import Section
from OTAnalytics.domain.track_dataset.track_dataset import TrackDataset


class SequentialIntersect(IntersectParallelizationStrategy):
    """Executes the intersection of tracks and sections in sequential order."""

    def __init__(self, event_dataset_factory: EventDatasetFactory) -> None:
        self._event_dataset_factory = event_dataset_factory

    @property
    def num_processes(self) -> int:
        return 1

    def execute(
        self,
        intersect: Callable[[TrackDataset, Iterable[Section]], EventDataset],
        tasks: Sequence[tuple[TrackDataset, Iterable[Section]]],
    ) -> EventDataset:
        return self._event_dataset_factory.merge(
            intersect(track_dataset, sections) for track_dataset, sections in tasks
        )

    def set_num_processes(self, value: int) -> None:
        pass
