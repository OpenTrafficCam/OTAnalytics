from collections.abc import Callable
from typing import Iterable, cast
from unittest.mock import Mock, patch

import pytest

from OTAnalytics.domain.section import Section
from OTAnalytics.domain.track_dataset.track_dataset import TrackDataset
from OTAnalytics.plugin_intersect_parallelization.multiprocessing import (
    MultiprocessingIntersectParallelization,
)
from tests.utils.builders.event_builder import EventBuilder
from tests.utils.event_dataset import FakeEventDataset, FakeEventDatasetFactory


class TestMultiprocessingIntersectParallelization:
    @patch("OTAnalytics.plugin_intersect_parallelization.multiprocessing.Pool")
    def test_execute(self, mock_pool_init: Mock) -> None:
        event_1 = EventBuilder().add_second(1).build_section_event()
        event_2 = EventBuilder().add_second(2).build_section_event()

        mock_pool_instance = mock_pool_init.return_value.__enter__.return_value
        mock_pool_instance.starmap.return_value = [
            FakeEventDataset([event_1]),
            FakeEventDataset([event_2]),
        ]

        intersect = Mock()
        tasks = Mock()

        parallelizer = MultiprocessingIntersectParallelization(
            FakeEventDatasetFactory(), num_processes=2
        )
        result = parallelizer.execute(cast(Callable, intersect), tasks)

        assert list(result) == [event_1, event_2]
        mock_pool_instance.starmap.assert_called_once_with(intersect, tasks)

    @patch("OTAnalytics.plugin_intersect_parallelization.multiprocessing.Pool")
    def test_execute_sequentially(self, mock_pool_init: Mock) -> None:
        event_1 = EventBuilder().add_second(1).build_section_event()
        event_2 = EventBuilder().add_second(2).build_section_event()

        mock_pool_instance = mock_pool_init.return_value.__enter__.return_value

        intersect = Mock()
        intersect.side_effect = [FakeEventDataset([event_1, event_2])]
        track_dataset: TrackDataset = Mock(spec=TrackDataset)
        section = Mock()
        task: tuple[TrackDataset, Iterable[Section]] = (track_dataset, [section])

        parallelizer = MultiprocessingIntersectParallelization(
            FakeEventDatasetFactory(), num_processes=1
        )
        result = parallelizer.execute(cast(Callable, intersect), [task])

        assert list(result) == [event_1, event_2]
        mock_pool_instance.starmap.assert_not_called()
        intersect.assert_called_once_with(track_dataset, [section])

    def test_flatten_events(self) -> None:
        intersect = MultiprocessingIntersectParallelization(FakeEventDatasetFactory())
        event_1 = EventBuilder().add_second(1).build_section_event()
        event_2 = EventBuilder().add_second(2).build_section_event()
        events_to_flatten = [
            FakeEventDataset([event_1]),
            FakeEventDataset([event_2]),
        ]

        result = intersect._combine_event_datasets(events_to_flatten)
        assert list(result) == [event_1, event_2]

    def test_set_num_processes(self) -> None:
        intersect = MultiprocessingIntersectParallelization(
            FakeEventDatasetFactory(), 4
        )
        assert intersect._num_processes == 4
        intersect.set_num_processes(2)
        assert intersect._num_processes == 2

    @pytest.mark.parametrize("num_processes", [-1, 0])
    def test_set_num_processes_invalid_args(self, num_processes: int) -> None:
        intersect = MultiprocessingIntersectParallelization(
            FakeEventDatasetFactory(), 1
        )
        with pytest.raises(ValueError):
            intersect.set_num_processes(num_processes)

    @pytest.mark.parametrize("num_processes", [-1, 0])
    def test_set_init_invalid_args(self, num_processes: int) -> None:
        with pytest.raises(ValueError):
            MultiprocessingIntersectParallelization(
                FakeEventDatasetFactory(), num_processes
            )
