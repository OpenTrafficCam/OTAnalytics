from unittest.mock import Mock

from OTAnalytics.domain.section import Section
from OTAnalytics.domain.track_dataset.track_dataset import TrackDataset
from OTAnalytics.plugin_intersect_parallelization.sequential import SequentialIntersect
from tests.utils.builders.event_builder import EventBuilder
from tests.utils.event_dataset import FakeEventDataset, FakeEventDatasetFactory


class TestSequentialIntersect:
    def test_execute_combines_the_results(self) -> None:
        first_event = EventBuilder().add_second(1).build_section_event()
        second_event = EventBuilder().add_second(2).build_section_event()
        results = [FakeEventDataset([first_event]), FakeEventDataset([second_event])]
        intersect = Mock(side_effect=results)
        tasks: list[tuple[TrackDataset, list[Section]]] = [(Mock(), []), (Mock(), [])]

        actual = SequentialIntersect(FakeEventDatasetFactory()).execute(
            intersect, tasks
        )

        assert list(actual) == [first_event, second_event]
