from datetime import datetime, timezone
from itertools import count
from unittest.mock import Mock

import polars as pl
import pytest
from pytest_benchmark.fixture import BenchmarkFixture

from OTAnalytics.domain import event
from OTAnalytics.domain.event import EventRepository, EventRepositoryEvent
from OTAnalytics.domain.progress import NoProgressbarBuilder
from OTAnalytics.domain.types import EventType
from OTAnalytics.plugin_datastore.polars_event_store import (
    DIRECTION_VECTOR_X,
    DIRECTION_VECTOR_Y,
    EVENT_COORDINATE_X,
    EVENT_COORDINATE_Y,
    INTERPOLATED_EVENT_COORDINATE_X,
    INTERPOLATED_EVENT_COORDINATE_Y,
    SCHEMA,
    PolarsEventDataset,
)
from OTAnalytics.plugin_prototypes.event_visualization import PolarsEventProvider
from OTAnalytics.plugin_prototypes.track_visualization.track_viz import (
    FilterByFrame,
    FilterByVideo,
)

INDEX = "index"
NUMBER_OF_EVENTS = 100_000
EVENTS_PER_ROAD_USER = 4
NUMBER_OF_SECTIONS = 7
FRAME_DURATION_MS = 50
VIDEO_NAME = "OTCamera19_FR20_2023-05-24_08-00-00.mp4"
START = datetime(2023, 5, 24, 8, tzinfo=timezone.utc)
EVENT_TYPES = [
    EventType.ENTER_SCENE.value,
    EventType.SECTION_ENTER.value,
    EventType.SECTION_LEAVE.value,
    EventType.LEAVE_SCENE.value,
]


def create_event_dataset(number_of_events: int) -> PolarsEventDataset:
    """Synthesise scene and section events of road users following each other."""
    index = pl.col(INDEX)
    event_type = pl.lit(pl.Series(EVENT_TYPES)).gather(index % EVENTS_PER_ROAD_USER)
    is_scene_event = event_type.is_in(
        [EventType.ENTER_SCENE.value, EventType.LEAVE_SCENE.value]
    )
    occurrence = pl.lit(START) + pl.duration(milliseconds=index * FRAME_DURATION_MS)
    x = (index % 800).cast(pl.Float64)
    y = (index % 600).cast(pl.Float64)
    data = (
        pl.DataFrame({INDEX: pl.int_range(number_of_events, eager=True)})
        .select(
            (index // EVENTS_PER_ROAD_USER).cast(pl.String).alias(event.ROAD_USER_ID),
            pl.lit("car").alias(event.ROAD_USER_TYPE),
            pl.lit("OTCamera19").alias(event.HOSTNAME),
            occurrence.alias(event.OCCURRENCE),
            (index + 1).alias(event.FRAME_NUMBER),
            pl.when(is_scene_event)
            .then(None)
            .otherwise(index % NUMBER_OF_SECTIONS)
            .cast(pl.String)
            .alias(event.SECTION_ID),
            x.alias(EVENT_COORDINATE_X),
            y.alias(EVENT_COORDINATE_Y),
            event_type.alias(event.EVENT_TYPE),
            pl.lit(1.0).alias(DIRECTION_VECTOR_X),
            pl.lit(0.0).alias(DIRECTION_VECTOR_Y),
            pl.lit(VIDEO_NAME).alias(event.VIDEO_NAME),
            occurrence.alias(event.INTERPOLATED_OCCURRENCE),
            x.alias(INTERPOLATED_EVENT_COORDINATE_X),
            y.alias(INTERPOLATED_EVENT_COORDINATE_Y),
        )
        .cast(pl.Schema(SCHEMA))
    )
    return PolarsEventDataset(data)


@pytest.fixture(scope="module")
def event_dataset() -> PolarsEventDataset:
    return create_event_dataset(NUMBER_OF_EVENTS)


@pytest.fixture
def event_provider(event_dataset: PolarsEventDataset) -> PolarsEventProvider:
    event_repository = Mock(spec=EventRepository)
    event_repository.get_all.return_value = event_dataset
    return PolarsEventProvider(event_repository, Mock(), NoProgressbarBuilder())


class TestBenchmarkEventVisualization:
    ROUNDS = 20
    ITERATIONS = 1
    WARMUP_ROUNDS = 1

    def test_build_event_data(
        self, benchmark: BenchmarkFixture, event_provider: PolarsEventProvider
    ) -> None:
        """Build the event data after the event repository changed."""
        changed = EventRepositoryEvent(PolarsEventDataset(), PolarsEventDataset())

        def invalidate() -> None:
            event_provider.notify_events(changed)

        benchmark.pedantic(
            event_provider.get_data,
            setup=invalidate,
            rounds=self.ROUNDS,
            iterations=self.ITERATIONS,
            warmup_rounds=self.WARMUP_ROUNDS,
        )

    def test_frame_change(
        self, benchmark: BenchmarkFixture, event_provider: PolarsEventProvider
    ) -> None:
        """Select the events of the next frame as the event layer of the current
        frame does on every frame change."""
        frames = count(1)
        current_frame = Mock()
        current_frame.get_frame_number.side_effect = lambda: next(frames)
        current_video = Mock()
        current_video.get_video.return_value = VIDEO_NAME
        events_of_frame = FilterByFrame(
            FilterByVideo(event_provider, current_video), current_frame
        )

        benchmark.pedantic(
            events_of_frame.get_data,
            rounds=self.ROUNDS,
            iterations=self.ITERATIONS,
            warmup_rounds=self.WARMUP_ROUNDS,
        )
