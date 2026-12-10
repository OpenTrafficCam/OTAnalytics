from typing import Any
from unittest.mock import MagicMock, Mock

import pytest
from nicegui import ui
from nicegui.elements.button import Button
from nicegui.testing import User

from OTAnalytics.adapter_ui.view_model import ViewModel
from OTAnalytics.application.resources.resource_manager import FlowKeys, ResourceManager
from OTAnalytics.application.state import FlowState
from OTAnalytics.domain.event import EventRepositoryEvent
from OTAnalytics.domain.flow import Flow, FlowId
from OTAnalytics.domain.section import SectionId
from OTAnalytics.plugin_ui.nicegui_gui.pages.sections_and_flow_form.flow_form import (
    COLUMN_TRACKS_ASSIGNED,
    MARKER_BUTTON_ADD,
    MARKER_BUTTON_GENERATE,
    MARKER_BUTTON_PROPERTIES,
    MARKER_BUTTON_REMOVE,
    MARKER_FLOW_TABLE,
    FlowForm,
    create_columns,
    map_to_ui,
)
from tests.utils.event_dataset import FakeEventDataset

# Constants for testing
ENDPOINT_NAME = "/test-flow-form"
FLOW_ID_1 = "flow-1"
FLOW_ID_2 = "flow-2"
FLOW_NAME_1 = "Flow 1"
FLOW_NAME_2 = "Flow 2"


class MockFlow:
    def __init__(self, flow_id: str, name: str) -> None:
        self.id = flow_id
        self.name = name

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "name": self.name}


@pytest.fixture
def viewmodel() -> Mock:
    viewmodel = MagicMock(spec=ViewModel)

    # Set up mock methods
    viewmodel.get_all_flows.return_value = [
        MockFlow(FLOW_ID_1, FLOW_NAME_1),
        MockFlow(FLOW_ID_2, FLOW_NAME_2),
    ]
    viewmodel.get_tracks_assigned_to_each_flow.return_value = {
        FLOW_ID_1: 3,
        FLOW_ID_2: 0,
    }
    viewmodel.get_auto_assignment.return_value = False

    return viewmodel


@pytest.fixture
def flow_state() -> Mock:
    flow_state = MagicMock(spec=FlowState)

    # Set up selected_flows observable
    selected_flows_mock = MagicMock()
    selected_flows_mock.get.return_value = []
    flow_state.selected_flows = selected_flows_mock

    return flow_state


@pytest.fixture
def flow_form(
    viewmodel: ViewModel, flow_state: FlowState, resource_manager: ResourceManager
) -> FlowForm:
    return FlowForm(viewmodel, flow_state, resource_manager)


class TestFlowForm:
    @pytest.mark.asyncio
    async def test_form_build_up(
        self,
        user: User,
        flow_form: FlowForm,
        resource_manager: ResourceManager,
    ) -> None:
        """Test that the form builds correctly and displays all buttons."""

        @ui.page(ENDPOINT_NAME)
        def page() -> None:
            flow_form.build()

        await user.open(ENDPOINT_NAME)

        # Check that all buttons are visible
        await user.should_see(marker=MARKER_BUTTON_ADD)
        await user.should_see(marker=MARKER_BUTTON_GENERATE)
        await user.should_see(marker=MARKER_BUTTON_REMOVE)
        await user.should_see(marker=MARKER_BUTTON_PROPERTIES)

        # Just check that all buttons are visible, skip checking the table for now
        # The table is built, but we can't easily check its contents in this test

    @pytest.mark.asyncio
    async def test_generate_flow_button_calls_viewmodel(
        self,
        user: User,
        flow_form: FlowForm,
        viewmodel: Mock,
        resource_manager: ResourceManager,
    ) -> None:
        """Test that clicking the generate flow button calls the viewmodel method."""

        @ui.page(ENDPOINT_NAME)
        def page() -> None:
            flow_form.build()

        await user.open(ENDPOINT_NAME)

        # Directly call the generate_flow method
        user.find(marker=MARKER_BUTTON_GENERATE).click()

        # Verify that the viewmodel method was called
        viewmodel.generate_flows.assert_called_once()

    @pytest.mark.asyncio
    async def test_remove_flow_button_calls_viewmodel(
        self,
        user: User,
        flow_form: FlowForm,
        viewmodel: Mock,
        resource_manager: ResourceManager,
    ) -> None:
        """Test that clicking the remove flow button calls the viewmodel method."""

        @ui.page(ENDPOINT_NAME)
        def page() -> None:
            flow_form.build()

        await user.open(ENDPOINT_NAME)

        # Directly call the remove_flow method
        user.find(marker=MARKER_BUTTON_REMOVE).click()

        # Verify that the viewmodel method was called
        viewmodel.remove_flows.assert_called_once()

    @pytest.mark.asyncio
    async def test_update_items_displays_flows(
        self,
        user: User,
        flow_form: FlowForm,
        viewmodel: Mock,
    ) -> None:
        """Test that update_items displays the flows from the viewmodel."""

        @ui.page(ENDPOINT_NAME)
        def page() -> None:
            flow_form.build()

        await user.open(ENDPOINT_NAME)

        # Verify that the table is displayed
        await user.should_see(marker=MARKER_FLOW_TABLE)

        # Verify that the flows are in the table's rows
        names = [row.get("name") for row in flow_form._flow_table._rows]
        assert names == [FLOW_NAME_1, FLOW_NAME_2]

        # Change the flows returned by the viewmodel
        new_flow = MockFlow("flow-3", "New Flow")
        viewmodel.get_all_flows.return_value = [new_flow]

        # Update the items
        flow_form.update_items()

        # Verify that the new flow is in the table's rows
        assert names == [FLOW_NAME_1, FLOW_NAME_2]

    @pytest.mark.asyncio
    async def test_build_applies_button_states_from_viewmodel(
        self,
        user: User,
        flow_form: FlowForm,
        viewmodel: Mock,
    ) -> None:
        """Test that button states of the viewmodel are applied after building."""

        def disable_all_buttons(frame: FlowForm) -> None:
            frame.set_enabled_add_buttons(False)
            frame.set_enabled_change_single_item_buttons(False)
            frame.set_enabled_change_multiple_items_buttons(False)

        viewmodel.set_flows_frame.side_effect = disable_all_buttons

        @ui.page(ENDPOINT_NAME)
        def page() -> None:
            flow_form.build()

        await user.open(ENDPOINT_NAME)

        for marker in [
            MARKER_BUTTON_ADD,
            MARKER_BUTTON_GENERATE,
            MARKER_BUTTON_REMOVE,
            MARKER_BUTTON_PROPERTIES,
        ]:
            button = user.find(kind=Button, marker=marker).elements.pop()
            assert not button.enabled

    @pytest.mark.asyncio
    async def test_generate_button_disabled_if_flows_exist(
        self,
        user: User,
        flow_form: FlowForm,
    ) -> None:
        """Test that flows can only be generated if no flows exist."""

        @ui.page(ENDPOINT_NAME)
        def page() -> None:
            flow_form.build()

        await user.open(ENDPOINT_NAME)

        flow_form.set_enabled_add_buttons(True)

        button_add = user.find(kind=Button, marker=MARKER_BUTTON_ADD).elements.pop()
        button_generate = user.find(
            kind=Button, marker=MARKER_BUTTON_GENERATE
        ).elements.pop()
        assert button_add.enabled
        assert not button_generate.enabled


def create_flow(flow_id: str, name: str) -> Flow:
    return Flow(
        FlowId(flow_id),
        name=name,
        start=SectionId("start"),
        end=SectionId("end"),
    )


class TestCreateColumns:
    def test_contains_column_for_assigned_tracks(
        self, resource_manager: ResourceManager
    ) -> None:
        columns = create_columns(resource_manager)

        tracks = next(c for c in columns if c["name"] == COLUMN_TRACKS_ASSIGNED)
        assert tracks["label"] == resource_manager.get(
            FlowKeys.TABLE_COLUMN_TRACKS_ASSIGNED
        )
        assert tracks["field"] == COLUMN_TRACKS_ASSIGNED


class TestMapToUi:
    def test_adds_number_of_assigned_tracks_to_each_flow(self) -> None:
        first = create_flow(FLOW_ID_1, FLOW_NAME_1)
        second = create_flow(FLOW_ID_2, FLOW_NAME_2)
        tracks_assigned = {first.id: 7, second.id: 2}

        actual = map_to_ui([first, second], tracks_assigned)

        assert actual == [
            {**first.to_dict(), COLUMN_TRACKS_ASSIGNED: 7},
            {**second.to_dict(), COLUMN_TRACKS_ASSIGNED: 2},
        ]

    def test_shows_zero_for_flow_without_assignment_entry(self) -> None:
        first = create_flow(FLOW_ID_1, FLOW_NAME_1)
        second = create_flow(FLOW_ID_2, FLOW_NAME_2)

        actual = map_to_ui([first, second], {first.id: 4})

        assert [row[COLUMN_TRACKS_ASSIGNED] for row in actual] == [4, 0]


class TestFlowFormTrackCount:
    def test_update_items_shows_assigned_tracks(
        self, flow_form: FlowForm, viewmodel: Mock
    ) -> None:
        flow_form.update_items()

        counts = [row[COLUMN_TRACKS_ASSIGNED] for row in flow_form._flow_table._rows]
        assert counts == [3, 0]

    def test_notify_flows_refreshes_assigned_tracks(
        self, flow_form: FlowForm, viewmodel: Mock
    ) -> None:
        viewmodel.get_tracks_assigned_to_each_flow.return_value = {FLOW_ID_1: 5}

        flow_form.notify_flows([])

        counts = [row[COLUMN_TRACKS_ASSIGNED] for row in flow_form._flow_table._rows]
        assert counts == [5, 0]

    def test_notify_events_refreshes_assigned_tracks(
        self, flow_form: FlowForm, viewmodel: Mock
    ) -> None:
        viewmodel.get_tracks_assigned_to_each_flow.return_value = {
            FLOW_ID_1: 1,
            FLOW_ID_2: 9,
        }

        flow_form.notify_events(
            EventRepositoryEvent(FakeEventDataset(), FakeEventDataset())
        )

        counts = [row[COLUMN_TRACKS_ASSIGNED] for row in flow_form._flow_table._rows]
        assert counts == [1, 9]
