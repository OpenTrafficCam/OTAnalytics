"""Tests which offset the section dialog starts with."""

from unittest.mock import Mock

from nicegui import ui
from nicegui.testing import User

from OTAnalytics.application.resources.resource_manager import ResourceManager
from OTAnalytics.domain.geometry import RelativeOffsetCoordinate
from OTAnalytics.domain.section import NAME, RELATIVE_OFFSET_COORDINATES
from OTAnalytics.domain.types import EventType
from OTAnalytics.plugin_ui.nicegui_gui.dialogs.edit_section_dialog import (
    EditSectionDialog,
)

ENDPOINT = "/test-edit-section-dialog"
SECTION_NAME = "North"
TRACK_OFFSET = RelativeOffsetCoordinate(0.2, 0.8)
ENTER = EventType.SECTION_ENTER.serialize()


async def offset_of_section(
    user: User, resource_manager: ResourceManager, input_values: dict | None
) -> dict:
    viewmodel = Mock()
    viewmodel.is_section_name_valid.return_value = True
    target = EditSectionDialog(
        resource_manager,
        viewmodel,
        title="Section",
        section_offset=TRACK_OFFSET,
        input_values=input_values,
    )

    @ui.page(ENDPOINT)
    def page() -> None:
        target.build_content()

    await user.open(ENDPOINT)
    if input_values is None:
        user.find(marker="marker-name").type(SECTION_NAME)
    return target.get_section()[RELATIVE_OFFSET_COORDINATES][ENTER]


class TestEditSectionDialog:
    async def test_new_section_starts_with_the_given_offset(
        self, user: User, resource_manager: ResourceManager
    ) -> None:
        offset = await offset_of_section(user, resource_manager, input_values=None)

        assert offset == TRACK_OFFSET.to_dict()

    async def test_edited_section_keeps_its_own_offset(
        self, user: User, resource_manager: ResourceManager
    ) -> None:
        own_offset = {"x": 0.3, "y": 0.1}
        input_values = {
            NAME: SECTION_NAME,
            RELATIVE_OFFSET_COORDINATES: {ENTER: own_offset},
        }

        offset = await offset_of_section(user, resource_manager, input_values)

        assert offset == own_offset
