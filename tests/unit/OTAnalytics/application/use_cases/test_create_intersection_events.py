import pickle
from dataclasses import dataclass
from unittest.mock import Mock

import pytest

from OTAnalytics.application.use_cases.create_intersection_events import (
    CreateEventsTask,
    IntersectAreaByTrackPoints,
    IntersectByIntersectionPoints,
    RunCreateIntersectionEvents,
    separate_sections,
)
from OTAnalytics.domain.event import EventDataset
from OTAnalytics.domain.geometry import (
    Coordinate,
    RelativeOffsetCoordinate,
    apply_offset,
)
from OTAnalytics.domain.section import (
    Area,
    LineSection,
    Section,
    SectionId,
    SectionType,
)
from OTAnalytics.domain.track import Detection, Track
from OTAnalytics.domain.track_dataset.track_dataset import TrackDataset
from OTAnalytics.domain.types import EventType
from tests.utils.builders.event_builder import EventBuilder
from tests.utils.builders.track_builder import TrackBuilder
from tests.utils.event_dataset import FakeEventDataset, FakeEventDatasetFactory


@dataclass
class _ExpectedEventCoord:
    detection_index: int
    x: float
    y: float
    event_type: EventType = EventType.SECTION_ENTER

    @staticmethod
    def from_detection(
        detection: Detection,
        detection_index: int,
        event_type: EventType,
        offset: tuple[float, float],
    ) -> "_ExpectedEventCoord":
        x, y = apply_offset(
            detection.x,
            detection.y,
            detection.w,
            detection.h,
            RelativeOffsetCoordinate(offset[0], offset[1]),
        )
        return _ExpectedEventCoord(detection_index, x, y, event_type)


class _TestCase:
    def __init__(
        self,
        track: Track,
        track_dataset: Mock,
        section: Section,
        expected_event_coords: list[_ExpectedEventCoord],
        direction_vectors: list[tuple[float, float]],
    ):
        self.track = track
        self.track_dataset = track_dataset
        self.section = section
        self.expected_event_coords = expected_event_coords
        self.direction_vectors = direction_vectors

    def assert_valid(self, event_results: EventDataset) -> None:
        assert len(event_results) == len(self.expected_event_coords)


class LineSectionTestCase(_TestCase):
    def assert_valid(self, event_results: EventDataset) -> None:
        super().assert_valid(event_results)
        self.track_dataset.intersection_points.assert_called_once_with(
            [self.section], self.section.get_offset(EventType.SECTION_ENTER)
        )
        self.track_dataset.intersection_points.return_value.create_events.assert_called_once_with(  # noqa
            self.section.get_offset(EventType.SECTION_ENTER)
        )


class AreaSectionTestCase(_TestCase):
    def assert_valid(self, event_results: EventDataset) -> None:
        super().assert_valid(event_results)
        self.track_dataset.contained_by_sections.assert_called_once_with(
            [self.section], self.section.get_offset(EventType.SECTION_ENTER)
        )
        actual = list(event_results)
        assert [event.event_type for event in actual] == [
            expected.event_type for expected in self.expected_event_coords
        ]
        assert [
            (event.event_coordinate.x, event.event_coordinate.y) for event in actual
        ] == [(expected.x, expected.y) for expected in self.expected_event_coords]
        assert [
            (event.direction_vector.x1, event.direction_vector.x2) for event in actual
        ] == self.direction_vectors


def create_section(
    coordinates: list[tuple[float, float]],
    section_type: SectionType,
    offset: tuple[float, float] = (0, 0),
) -> Section:
    section_id = SectionId("N")
    name = section_id.id
    offset_x, offset_y = offset
    offset_coords = {
        EventType.SECTION_ENTER: RelativeOffsetCoordinate(offset_x, offset_y)
    }
    _coordinates = [Coordinate(x, y) for x, y in coordinates]
    match section_type:
        case SectionType.LINE:
            return LineSection(
                id=section_id,
                name=name,
                relative_offset_coordinates=offset_coords,
                plugin_data={},
                coordinates=_coordinates,
            )

        case SectionType.AREA:
            return Area(
                id=section_id,
                name=name,
                relative_offset_coordinates=offset_coords,
                plugin_data={},
                coordinates=_coordinates,
            )
        case _:
            raise TypeError(f"Section of type {section_type} does not exist!")


@pytest.fixture
def track(track_builder: TrackBuilder) -> Track:
    classification = "car"
    track_id = "1"

    track_builder.add_track_class(classification)
    track_builder.add_detection_class(classification)
    track_builder.add_track_id(track_id)
    track_builder.add_wh_bbox(1, 1)

    track_builder.add_frame(1)
    track_builder.add_second(0)
    track_builder.add_xy_bbox(0.0, 1.0)
    track_builder.append_detection()

    track_builder.add_frame(2)
    track_builder.add_second(1)
    track_builder.add_xy_bbox(1.0, 1.0)
    track_builder.append_detection()

    track_builder.add_frame(3)
    track_builder.add_second(2)
    track_builder.add_xy_bbox(2.0, 1.0)
    track_builder.append_detection()

    return track_builder.build_track()


def _line_track_dataset(track: Track, number_of_events: int) -> Mock:
    created_events = FakeEventDataset(
        [
            EventBuilder().add_second(second).build_section_event()
            for second in range(number_of_events)
        ]
    )
    track_dataset = Mock(spec=TrackDataset)
    track_dataset.intersection_points.return_value.create_events.return_value = (
        created_events
    )
    track_dataset.get_for.return_value = track
    return track_dataset


@pytest.fixture
def test_case_track_line_section(track: Track) -> _TestCase:
    section = create_section([(1.5, 0), (1.5, 1.5)], SectionType.LINE, (0, 0.5))
    expected = [_ExpectedEventCoord(2, 1.5, 1.5)]
    return LineSectionTestCase(
        track, _line_track_dataset(track, 1), section, expected, []
    )


@pytest.fixture
def test_case_closed_track_line_section(closed_track: Track) -> _TestCase:
    section = create_section([(0, 1.5), (3, 1.5)], SectionType.LINE)
    expected = [_ExpectedEventCoord(2, 2.0, 2.0), _ExpectedEventCoord(4, 1.0, 1.0)]
    return LineSectionTestCase(
        closed_track, _line_track_dataset(closed_track, 2), section, expected, []
    )


@pytest.fixture
def test_case_line_section_no_intersection(track: Track) -> _TestCase:
    section = create_section([(0, 0), (10, 0)], SectionType.LINE)
    return LineSectionTestCase(track, _line_track_dataset(track, 0), section, [], [])


class TestIntersectByIntersectionPoints:
    def _create_intersector(self) -> IntersectByIntersectionPoints:
        return IntersectByIntersectionPoints(FakeEventDatasetFactory())

    @pytest.mark.parametrize(
        "test_case_name",
        [
            "test_case_track_line_section",
            "test_case_closed_track_line_section",
            "test_case_line_section_no_intersection",
        ],
    )
    def test_intersect(
        self,
        test_case_name: str,
        request: pytest.FixtureRequest,
    ) -> None:
        test_case: _TestCase
        test_case = request.getfixturevalue(test_case_name)

        intersector = self._create_intersector()
        result_events = intersector.intersect(
            test_case.track_dataset, [test_case.section]
        )

        test_case.assert_valid(result_events)


class TestIntersectAreaByTrackPoints:
    def _create_intersector(self) -> IntersectAreaByTrackPoints:
        return IntersectAreaByTrackPoints(FakeEventDatasetFactory())

    @pytest.fixture
    def test_case_track_starts_outside_section(
        self, straight_track: Track
    ) -> _TestCase:
        offset = (0.0, 0.5)
        section = create_section(
            [(1.5, 0.5), (1.5, 1.5), (2.5, 1.5), (2.5, 0.5), (1.5, 0.5)],
            SectionType.AREA,
            offset,
        )
        track_dataset = Mock(spec=TrackDataset)
        track_dataset.contained_by_sections.return_value = {
            straight_track.id: [(section.id, [False, True, False])]
        }
        track_dataset.get_for.return_value = straight_track
        expected_event_coords = [
            _ExpectedEventCoord.from_detection(
                straight_track.detections[1], 1, EventType.SECTION_ENTER, offset
            ),
            _ExpectedEventCoord.from_detection(
                straight_track.detections[2], 2, EventType.SECTION_LEAVE, offset
            ),
        ]
        expected_direction_vectors = [(1.0, 0.0), (1.0, 0)]
        return AreaSectionTestCase(
            straight_track,
            track_dataset,
            section,
            expected_event_coords,
            expected_direction_vectors,
        )

    @pytest.fixture
    def test_case_track_starts_inside_section(self, straight_track: Track) -> _TestCase:
        section = create_section(
            [(0.5, 0.5), (0.5, 1.5), (1.5, 1.5), (1.5, 0.5), (0.5, 0.5)],
            SectionType.AREA,
        )
        track_dataset = Mock(spec=TrackDataset)
        track_dataset.contained_by_sections.return_value = {
            straight_track.id: [(section.id, [True, False, False])]
        }
        track_dataset.get_for.return_value = straight_track
        expected_event_coords = [
            _ExpectedEventCoord(0, 1.0, 1.0, EventType.SECTION_ENTER),
            _ExpectedEventCoord(1, 2.0, 1.0, EventType.SECTION_LEAVE),
        ]
        expected_direction_vectors = [(1.0, 0.0), (1.0, 0.0)]
        return AreaSectionTestCase(
            straight_track,
            track_dataset,
            section,
            expected_event_coords,
            expected_direction_vectors,
        )

    @pytest.fixture
    def test_case_track_is_inside_section(self, straight_track: Track) -> _TestCase:
        section = create_section(
            [(0.0, 0.0), (0.0, 2.0), (4.0, 2.0), (4.0, 0.0), (0.0, 0.0)],
            SectionType.AREA,
        )
        track_dataset = Mock(spec=TrackDataset)
        track_dataset.contained_by_sections.return_value = {
            straight_track.id: [(section.id, [True, True, True])]
        }
        track_dataset.get_for.return_value = straight_track
        expected_event_coords = [
            _ExpectedEventCoord(0, 1.0, 1.0, EventType.SECTION_ENTER)
        ]
        expected_direction_vectors = [(1.0, 0.0)]
        return AreaSectionTestCase(
            straight_track,
            track_dataset,
            section,
            expected_event_coords,
            expected_direction_vectors,
        )

    @pytest.fixture
    def test_case_starts_outside_stays_inside(self, straight_track: Track) -> _TestCase:
        section = create_section(
            [(1.5, 0.5), (1.5, 1.5), (4.0, 1.5), (4.0, 0.5), (1.5, 0.5)],
            SectionType.AREA,
        )
        track_dataset = Mock(spec=TrackDataset)
        track_dataset.contained_by_sections.return_value = {
            straight_track.id: [(section.id, [False, True, True])]
        }
        track_dataset.get_for.return_value = straight_track
        expected_event_coords = [
            _ExpectedEventCoord(1, 2.0, 1.0, EventType.SECTION_ENTER)
        ]
        expected_direction_vectors = [(1.0, 0.0)]
        return AreaSectionTestCase(
            straight_track,
            track_dataset,
            section,
            expected_event_coords,
            expected_direction_vectors,
        )

    @pytest.fixture
    def test_case_track_starts_outside_section_multiple_intersections(
        self, complex_track: Track
    ) -> _TestCase:
        pass
        section = create_section(
            [(1.5, 0.5), (1.5, 2.5), (2.5, 2.5), (2.5, 0.5), (1.5, 0.5)],
            SectionType.AREA,
        )
        track_dataset = Mock(spec=TrackDataset)
        track_dataset.contained_by_sections.return_value = {
            complex_track.id: [(section.id, [False, True, True, False, False, True])]
        }
        track_dataset.get_for.return_value = complex_track
        expected_event_coords = [
            _ExpectedEventCoord(1, 2.0, 1.0, EventType.SECTION_ENTER),
            _ExpectedEventCoord(3, 1.0, 1.5, EventType.SECTION_LEAVE),
            _ExpectedEventCoord(5, 2.0, 2.0, EventType.SECTION_ENTER),
        ]
        expected_direction_vectors = [(1.0, 0.0), (-1.0, 0), (1.0, 0.0)]
        return AreaSectionTestCase(
            complex_track,
            track_dataset,
            section,
            expected_event_coords,
            expected_direction_vectors,
        )

    @pytest.fixture
    def test_case_track_starts_inside_section_multiple_intersections(
        self, complex_track: Track
    ) -> _TestCase:
        pass
        section = create_section(
            [(0.5, 0.5), (0.5, 2.5), (1.5, 2.5), (1.5, 0.5), (0.5, 0.5)],
            SectionType.AREA,
        )
        track_dataset = Mock(spec=TrackDataset)
        track_dataset.contained_by_sections.return_value = {
            complex_track.id: [(section.id, [True, False, False, True, True, False])]
        }
        track_dataset.get_for.return_value = complex_track
        expected_event_coords = [
            _ExpectedEventCoord(0, 1.0, 1.0, EventType.SECTION_ENTER),
            _ExpectedEventCoord(1, 2.0, 1.0, EventType.SECTION_LEAVE),
            _ExpectedEventCoord(3, 1.0, 1.5, EventType.SECTION_ENTER),
            _ExpectedEventCoord(5, 2.0, 2.0, EventType.SECTION_LEAVE),
        ]
        expected_direction_vectors = [(1.0, 0.0), (1.0, 0.0), (-1.0, 0), (1, 0)]
        return AreaSectionTestCase(
            complex_track,
            track_dataset,
            section,
            expected_event_coords,
            expected_direction_vectors,
        )

    @pytest.fixture
    def test_case_intersect_closed_track(self, closed_track: Track) -> _TestCase:
        section = create_section(
            [(1.5, 0.5), (1.5, 2.0), (2.5, 2.0), (2.5, 0.5), (1.5, 0.5)],
            SectionType.AREA,
        )
        track_dataset = Mock(spec=TrackDataset)
        track_dataset.contained_by_sections.return_value = {
            closed_track.id: [(section.id, [False, True, False, False, False])]
        }
        track_dataset.get_for.return_value = closed_track
        expected_event_coords = [
            _ExpectedEventCoord(1, 2.0, 1.0, EventType.SECTION_ENTER),
            _ExpectedEventCoord(2, 2.0, 2.0, EventType.SECTION_LEAVE),
        ]
        expected_direction_vectors = [(1.0, 0.0), (0.0, 1.0)]
        return AreaSectionTestCase(
            closed_track,
            track_dataset,
            section,
            expected_event_coords,
            expected_direction_vectors,
        )

    @pytest.mark.parametrize(
        "test_case_name",
        [
            "test_case_track_starts_outside_section",
            "test_case_track_starts_inside_section",
            "test_case_track_is_inside_section",
            "test_case_starts_outside_stays_inside",
            "test_case_track_starts_outside_section_multiple_intersections",
            "test_case_track_starts_inside_section_multiple_intersections",
            "test_case_intersect_closed_track",
        ],
    )
    def test_intersect(
        self,
        test_case_name: str,
        request: pytest.FixtureRequest,
    ) -> None:
        test_case: _TestCase
        test_case = request.getfixturevalue(test_case_name)

        intersector = self._create_intersector()
        result_events = intersector.intersect(
            test_case.track_dataset, [test_case.section]
        )

        test_case.assert_valid(result_events)


def test_separate_sections_with_valid_args() -> None:
    first_line_section = Mock(spec=LineSection)
    second_line_section = Mock(spec=LineSection)

    first_area_section = Mock(spec=Area)
    second_area_section = Mock(spec=Area)
    line_sections, area_sections = separate_sections(
        [
            first_line_section,
            first_area_section,
            second_line_section,
            second_area_section,
        ]
    )
    assert line_sections == [first_line_section, second_line_section]
    assert area_sections == [first_area_section, second_area_section]


def test_separate_sections_with_invalid_args() -> None:
    section = Mock(spec=LineSection)
    invalid_section = Mock()

    with pytest.raises(TypeError):
        separate_sections([section, invalid_section])


class TestIntersectByIntersectionPointsCombinesOffsets:
    def test_intersect_combines_the_events_of_all_offsets(self) -> None:
        first = EventBuilder().add_second(1).build_section_event()
        second = EventBuilder().add_second(2).build_section_event()
        section_a = Mock(spec=LineSection)
        section_a.get_offset.return_value = RelativeOffsetCoordinate(0, 0)
        section_b = Mock(spec=LineSection)
        section_b.get_offset.return_value = RelativeOffsetCoordinate(1, 1)
        points_a = Mock()
        points_a.create_events.return_value = FakeEventDataset([first])
        points_b = Mock()
        points_b.create_events.return_value = FakeEventDataset([second])
        track_dataset = Mock()
        track_dataset.intersection_points.side_effect = [points_a, points_b]

        actual = IntersectByIntersectionPoints(FakeEventDatasetFactory()).intersect(
            track_dataset, [section_a, section_b]
        )

        assert list(actual) == [first, second]


class TestRunCreateIntersectionEvents:
    def test_create_combines_line_and_area_events(self) -> None:
        line_event = EventBuilder().add_second(1).build_section_event()
        area_event = EventBuilder().add_second(2).build_section_event()
        line = Mock()
        line.intersect.return_value = FakeEventDataset([line_event])
        area = Mock()
        area.intersect.return_value = FakeEventDataset([area_event])

        actual = RunCreateIntersectionEvents(line, area, Mock(), []).create()

        assert list(actual) == [line_event, area_event]


class TestCreateEventsTask:
    def test_create_events_task_can_be_pickled(self) -> None:
        task = CreateEventsTask(FakeEventDatasetFactory())

        assert isinstance(pickle.loads(pickle.dumps(task)), CreateEventsTask)
