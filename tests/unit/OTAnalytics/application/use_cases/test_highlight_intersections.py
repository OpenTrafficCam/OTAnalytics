from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, call

import pytest

from OTAnalytics.application.analysis.intersect import TracksIntersectingSections
from OTAnalytics.application.analysis.road_user_assignment import (
    EventPair,
    RoadUserAssigner,
    RoadUserAssignment,
    RoadUserAssignmentRepository,
    RoadUserAssignments,
)
from OTAnalytics.application.state import (
    FlowState,
    ObservableProperty,
    SectionState,
    TrackViewState,
)
from OTAnalytics.application.use_cases.assignment_repository import (
    GetRoadUserAssignments,
)
from OTAnalytics.application.use_cases.create_events import CreateEvents
from OTAnalytics.application.use_cases.create_road_user_assignments import (
    CreateRoadUserAssignments,
)
from OTAnalytics.application.use_cases.event_repository import GetAllEnterSectionEvents
from OTAnalytics.application.use_cases.flow_repository import GetAllFlows
from OTAnalytics.application.use_cases.highlight_intersections import (
    IntersectionRepository,
    TracksAssignedToSelectedFlows,
    TracksIntersectingAllSections,
    TracksIntersectingGivenSections,
    TracksIntersectingSelectedSections,
    TracksNotIntersectingSelection,
    TracksOverlapOccurrenceWindow,
)
from OTAnalytics.application.use_cases.section_repository import (
    GetAllSections,
    GetSectionsById,
)
from OTAnalytics.domain.date import DateRange
from OTAnalytics.domain.event import Event, EventRepository
from OTAnalytics.domain.filter import FilterElement
from OTAnalytics.domain.flow import Flow, FlowId, FlowRepository
from OTAnalytics.domain.section import Section, SectionId
from OTAnalytics.domain.track import Track, TrackId
from OTAnalytics.domain.track_dataset.track_dataset import (
    EmptyTrackIdSet,
    TrackIdSet,
    TrackIdSetFactory,
)
from OTAnalytics.domain.track_id_provider import TrackIdProvider
from OTAnalytics.domain.track_repository import TrackRepository
from OTAnalytics.domain.types import EventType
from OTAnalytics.plugin_datastore.polars_track_id_set import PolarsTrackIdSet
from OTAnalytics.plugin_datastore.polars_track_store import PolarsTrackDataset
from OTAnalytics.plugin_datastore.python_track_store import PythonTrackIdSet
from OTAnalytics.plugin_datastore.track_geometry_store.polars_geometry_store import (
    PolarsTrackGeometryDataset,
)


@pytest.fixture
def track_id_1() -> TrackId:
    return TrackId("1")


@pytest.fixture
def track_id_2() -> TrackId:
    return TrackId("2")


@pytest.fixture
def track_1(track_id_1: TrackId) -> Mock:
    return create_track_with(track_id_1)


@pytest.fixture
def track_2(track_id_2: TrackId) -> Mock:
    return create_track_with(track_id_2)


def create_track_with(id: TrackId) -> Mock:
    track = Mock(spec=Track)
    track.id = id
    return track


@pytest.fixture
def section_id_1() -> SectionId:
    return SectionId("section-1")


@pytest.fixture
def section_1(section_id_1: SectionId) -> Mock:
    return create_section_with(section_id_1)


@pytest.fixture
def section_id_2() -> SectionId:
    return SectionId("section-2")


@pytest.fixture
def section_2(section_id_2: SectionId) -> Mock:
    return create_section_with(section_id_2)


def create_section_with(id: SectionId) -> Mock:
    section = Mock(spec=Section)
    section.id = id
    return section


@pytest.fixture
def tracks_intersecting_sections() -> Mock:
    return Mock(spec=TracksIntersectingSections)


@pytest.fixture
def get_section_by_id() -> Mock:
    return Mock(spec=GetSectionsById)


@pytest.fixture
def intersection_repository() -> Mock:
    return Mock(spec=IntersectionRepository)


@pytest.fixture
def get_all_sections() -> Mock:
    return Mock(spec=GetAllSections)


class TestTracksIntersectingSelectedSections:
    def test_get_ids(
        self,
        track_id_2: TrackId,
        section_2: Mock,
        tracks_intersecting_sections: Mock,
        get_section_by_id: Mock,
        intersection_repository: Mock,
    ) -> None:
        section_state = Mock(spec=SectionState)
        selected_sections = Mock(spec=ObservableProperty)
        selected_sections.get.return_value = [section_2.id]
        section_state.selected_sections = selected_sections

        get_section_by_id.return_value = [section_2]
        tracks_intersecting_sections.return_value = {(section_2.id): {track_id_2}}
        intersection_repository.get.return_value = {}

        tracks_intersecting_selected_sections = TracksIntersectingSelectedSections(
            section_state,
            tracks_intersecting_sections,
            get_section_by_id,
            intersection_repository,
        )
        track_ids = list(tracks_intersecting_selected_sections.get_ids())

        assert track_ids == [track_id_2]
        section_state.selected_sections.get.assert_called_once()
        get_section_by_id.assert_called_once_with({section_2.id})
        tracks_intersecting_sections.assert_called_once_with([section_2])


class TestTracksIntersectingAllSections:
    def test_get_ids(
        self,
        track_id_1: TrackId,
        track_id_2: TrackId,
        section_1: Mock,
        section_2: Mock,
        get_all_sections: Mock,
        tracks_intersecting_sections: Mock,
        get_section_by_id: Mock,
        intersection_repository: Mock,
    ) -> None:
        sections = [section_1, section_2]
        section_1_tracks = PythonTrackIdSet({track_id_1})
        section_2_tracks = PythonTrackIdSet({track_id_2})
        original_track_ids = {
            section_1.id: section_1_tracks,
            section_2.id: section_2_tracks,
        }
        get_all_sections.return_value = sections
        tracks_intersecting_sections.return_value = original_track_ids
        get_section_by_id.return_value = sections
        intersection_repository.get.return_value = {}
        provider = TracksIntersectingAllSections(
            get_all_sections,
            tracks_intersecting_sections,
            get_section_by_id,
            intersection_repository,
        )

        track_ids = provider.get_ids()

        assert track_ids == PythonTrackIdSet({track_id_1, track_id_2})


class TestTracksIntersectingGivenSections:
    def test_get_ids(
        self,
        section_1: Mock,
        track_id_1: TrackId,
        tracks_intersecting_sections: Mock,
        get_section_by_id: Mock,
        intersection_repository: Mock,
    ) -> None:
        section_ids = {section_1.id}
        sections = [section_1]
        section_1_tracks: TrackIdSet = PythonTrackIdSet({track_id_1})
        original_track_ids = {section_1.id: section_1_tracks}
        intersection_repository.get.return_value = {}
        get_section_by_id.return_value = sections
        tracks_intersecting_sections.return_value = original_track_ids
        provider = TracksIntersectingGivenSections(
            section_ids,
            tracks_intersecting_sections,
            get_section_by_id,
            intersection_repository,
        )

        track_ids = provider.get_ids()

        assert track_ids == section_1_tracks
        intersection_repository.get.assert_called_once_with(section_ids)
        get_section_by_id.assert_called_once_with(section_ids)
        tracks_intersecting_sections.assert_called_once_with(sections)
        intersection_repository.store.assert_called_once_with(original_track_ids)

    def test_get_existing_ids(
        self,
        section_1: Mock,
        track_id_1: TrackId,
        tracks_intersecting_sections: Mock,
        get_section_by_id: Mock,
        intersection_repository: Mock,
    ) -> None:
        section_ids = {section_1.id}
        sections = [section_1]
        section_1_tracks: TrackIdSet = PythonTrackIdSet({track_id_1})
        original_intersections = {section_1.id: section_1_tracks}
        intersection_repository.get.return_value = original_intersections
        get_section_by_id.return_value = sections
        tracks_intersecting_sections.return_value = original_intersections
        provider = TracksIntersectingGivenSections(
            section_ids,
            tracks_intersecting_sections,
            get_section_by_id,
            intersection_repository,
        )

        track_ids = provider.get_ids()

        assert track_ids == section_1_tracks
        intersection_repository.get.assert_called_once_with(section_ids)
        get_section_by_id.assert_not_called()
        tracks_intersecting_sections.assert_not_called()
        intersection_repository.store.assert_not_called()

    def test_get_merged_ids(
        self,
        section_1: Mock,
        section_2: Mock,
        track_id_1: TrackId,
        track_id_2: TrackId,
        tracks_intersecting_sections: Mock,
        get_section_by_id: Mock,
        intersection_repository: Mock,
    ) -> None:
        section_ids = {section_1.id, section_2.id}
        sections_to_process = [section_2]
        section_ids_to_process = {section_2.id}
        section_1_tracks: TrackIdSet = PythonTrackIdSet({track_id_1})
        section_2_tracks: TrackIdSet = PythonTrackIdSet({track_id_2})
        existing_intersections = {section_1.id: section_1_tracks}
        new_intersections = {section_2.id: section_2_tracks}
        intersection_repository.get.return_value = existing_intersections
        get_section_by_id.return_value = sections_to_process
        tracks_intersecting_sections.return_value = new_intersections
        provider = TracksIntersectingGivenSections(
            section_ids,
            tracks_intersecting_sections,
            get_section_by_id,
            intersection_repository,
        )

        track_ids = provider.get_ids()

        assert track_ids == PythonTrackIdSet({track_id_1, track_id_2})
        intersection_repository.get.assert_called_once_with(section_ids)
        get_section_by_id.assert_called_once_with(section_ids_to_process)
        tracks_intersecting_sections.assert_called_once_with(sections_to_process)
        intersection_repository.store.assert_called_once_with(new_intersections)


class TestTracksNotIntersectingSelection:
    def test_get_ids(self, track_1: Mock, track_2: Mock) -> None:
        track_repository = Mock(spec=TrackRepository)
        track_repository.get_all_ids.return_value = PythonTrackIdSet(
            [track_1.id, track_2.id]
        )

        tracks_intersecting_sections = Mock(spec=TrackIdProvider)
        tracks_intersecting_sections.get_ids.return_value = PythonTrackIdSet(
            [track_1.id]
        )

        tracks_not_intersecting_sections = TracksNotIntersectingSelection(
            tracks_intersecting_sections, track_repository
        )
        track_ids = tracks_not_intersecting_sections.get_ids()

        assert track_ids == PythonTrackIdSet([track_2.id])
        track_repository.get_all_ids.assert_called_once()
        tracks_intersecting_sections.get_ids.assert_called_once()

    def test_no_selection_returns_all_tracks(
        self, track_1: Mock, track_2: Mock
    ) -> None:
        track_1 = Mock(spec=Track)
        track_2 = Mock(spec=Track)
        track_repository = Mock(spec=TrackRepository)
        track_repository.get_all_ids.return_value = PythonTrackIdSet(
            [track_1.id, track_2.id]
        )

        tracks_intersecting_sections = Mock(spec=TrackIdProvider)
        tracks_intersecting_sections.get_ids.return_value = EmptyTrackIdSet()

        tracks_not_intersecting_sections = TracksNotIntersectingSelection(
            tracks_intersecting_sections, track_repository
        )
        track_ids = tracks_not_intersecting_sections.get_ids()

        assert track_ids == PythonTrackIdSet([track_1.id, track_2.id])
        track_repository.get_all_ids.assert_called_once()
        tracks_intersecting_sections.get_ids.assert_called_once()


class TestTracksAssignedToSelectedFlows:
    def test_get_ids(self) -> None:
        first_flow_id = FlowId("North-South")
        first_flow = Mock(spec=Flow)
        first_flow.id = first_flow_id

        second_flow_id = FlowId("North-West")
        second_flow = Mock(spec=Flow)
        second_flow.id = second_flow_id

        selected_flows = Mock(spec=ObservableProperty)
        selected_flows.get.return_value = [first_flow_id]
        flow_state = Mock(spec=FlowState)
        flow_state.selected_flows = selected_flows

        first_assignment = RoadUserAssignment(
            "1", "car", first_flow, Mock(spec=EventPair)
        )
        second_assignment = RoadUserAssignment(
            "2", "car", second_flow, Mock(spec=EventPair)
        )
        assignments = Mock(spec=RoadUserAssignments)
        assignments.as_list.return_value = [first_assignment, second_assignment]
        assigner = Mock(spec=RoadUserAssigner)
        assigner.assign.return_value = assignments

        event = Mock(spec=Event)
        event_repository = Mock(spec=EventRepository)
        event_repository.get.return_value = [event]

        create_events = Mock(spec=CreateEvents)

        flow_repository = Mock(spec=FlowRepository)
        flow_repository.get_all.return_value = [first_flow, second_flow]

        track_id_set = Mock(spec=TrackIdSet)
        mock_factory = Mock(spec=TrackIdSetFactory)
        mock_factory.create.return_value = track_id_set

        rua_repo = RoadUserAssignmentRepository(mock_factory)
        create_assignments = CreateRoadUserAssignments(
            GetAllFlows(flow_repository),
            GetAllEnterSectionEvents(event_repository),
            create_events,
            assigner,
            rua_repo,
            False,
        )
        get_assignments = GetRoadUserAssignments(rua_repo, create_assignments)

        tracks_assigned_to_flow = TracksAssignedToSelectedFlows(
            get_assignments, flow_state, mock_factory
        )
        track_ids = tracks_assigned_to_flow.get_ids()

        assert track_ids == track_id_set
        event_repository.get.assert_has_calls(
            [call(event_types=[EventType.SECTION_ENTER])]
        )
        event_repository.get_all.assert_not_called()

        flow_repository.get_all.assert_called_once()
        assert selected_flows.get.call_count == 2
        assigner.assign.assert_called_once_with([event], [first_flow, second_flow])
        assignments.as_list.assert_called_once()
        mock_factory.create.assert_called_once_with({"1"})


class TestTracksOverlapOccurrenceWindow:
    # car_track has detections at second 1 and 2, pedestrian_track at second 1 to 3.
    @pytest.fixture
    def track_repository(
        self, car_track: Track, pedestrian_track: Track
    ) -> TrackRepository:
        return TrackRepository(
            PolarsTrackDataset.from_list(
                [car_track, pedestrian_track],
                PolarsTrackGeometryDataset.from_track_dataset,
            )
        )

    @staticmethod
    def _filtering(start: datetime | None, end: datetime | None) -> TrackViewState:
        track_view_state = TrackViewState()
        track_view_state.filter_element.set(
            FilterElement(DateRange(start, end), classifications=None)
        )
        return track_view_state

    @staticmethod
    def _second(second: float) -> datetime:
        return datetime(2020, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=second)

    @staticmethod
    def _ids_of(track_ids: TrackIdSet) -> set[TrackId]:
        return set(track_ids)

    @pytest.mark.parametrize(
        "start,end,expected",
        [
            (2.5, 4, {"2"}),
            (3, 4, {"2"}),
            (0, 1, {"1", "2"}),
            (4, 5, set()),
            (None, 1, {"1", "2"}),
            (2.5, None, {"2"}),
            (None, None, {"1", "2"}),
        ],
    )
    def test_get_ids_of_tracks_overlapping_date_filter(
        self,
        track_repository: TrackRepository,
        start: float | None,
        end: float | None,
        expected: set[str],
    ) -> None:
        id_provider = TracksOverlapOccurrenceWindow(
            track_repository,
            self._filtering(
                None if start is None else self._second(start),
                None if end is None else self._second(end),
            ),
        )

        result = id_provider.get_ids()

        assert self._ids_of(result) == {TrackId(track_id) for track_id in expected}

    def test_get_ids_restricted_to_other(
        self, track_repository: TrackRepository, car_track: Track
    ) -> None:
        other = Mock(spec=TrackIdProvider)
        other.get_ids.return_value = PolarsTrackIdSet([car_track.id])
        id_provider = TracksOverlapOccurrenceWindow(
            track_repository, self._filtering(self._second(0), self._second(4)), other
        )

        result = id_provider.get_ids()

        assert self._ids_of(result) == {car_track.id}

    def test_get_ids_with_date_filter_ending_before_its_start(
        self, track_repository: TrackRepository
    ) -> None:
        id_provider = TracksOverlapOccurrenceWindow(
            track_repository, self._filtering(self._second(2), self._second(1))
        )

        with pytest.raises(ValueError, match="start date must not be after end date"):
            id_provider.get_ids()
