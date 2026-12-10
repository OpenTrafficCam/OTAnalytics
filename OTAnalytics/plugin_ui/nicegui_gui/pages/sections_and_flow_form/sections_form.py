from collections.abc import Callable
from typing import Any, Iterable, Self

from nicegui import ui
from nicegui.elements.button import Button

from OTAnalytics.adapter_ui.abstract_treeview_interface import AbstractTreeviewInterface
from OTAnalytics.adapter_ui.view_model import ViewModel
from OTAnalytics.application.resources.resource_manager import (
    ResourceManager,
    SectionKeys,
)
from OTAnalytics.application.state import SectionState
from OTAnalytics.domain.section import NAME, Section, SectionType
from OTAnalytics.plugin_ui.nicegui_gui.nicegui.elements.button import CustomButton
from OTAnalytics.plugin_ui.nicegui_gui.nicegui.elements.button_form import ButtonForm
from OTAnalytics.plugin_ui.nicegui_gui.nicegui.elements.table import (
    COLUMN_ID,
    CustomTable,
)
from OTAnalytics.plugin_ui.utils.asyncio_helper import run_async

BUTTON_ROW = "ota-button-row"
MARKER_SECTION_TABLE = "marker-section-table"
MARKER_BUTTON_ADD_LINE = "marker-section-button-add-line"
MARKER_BUTTON_ADD_AREA = "marker-section-button-add-area"
MARKER_BUTTON_EDIT = "marker-section-button-edit"
MARKER_BUTTON_PROPERTIES = "marker-section-button-properties"
MARKER_BUTTON_REMOVE = "marker-section-button-remove"
COLUMN_TYPE = "type_label"
TYPE_TAG = '<q-td :props="props"><span class="ota-tag">{{ props.value }}</span></q-td>'
TYPE_LABELS = {
    SectionType.LINE: SectionKeys.TYPE_LINE,
    SectionType.AREA: SectionKeys.TYPE_AREA,
    SectionType.CUTTING: SectionKeys.TYPE_CUTTING,
}


def create_columns(resource_manager: ResourceManager) -> list[dict[str, str]]:

    return [
        {
            "name": NAME,
            "label": resource_manager.get(SectionKeys.TABLE_COLUMN_NAME),
            "field": "name",
        },
        {
            "name": COLUMN_TYPE,
            "label": resource_manager.get(SectionKeys.TABLE_COLUMN_TYPE),
            "field": COLUMN_TYPE,
            "align": "right",
        },
    ]


def map_to_ui(sections: Iterable[Section], resource_manager: ResourceManager) -> list:
    list_of_sections = []
    for section in sections:
        row = section.to_dict()
        row[COLUMN_TYPE] = resource_manager.get(TYPE_LABELS[section.get_type()])
        list_of_sections.append(row)
    return list_of_sections


class SectionsForm(ButtonForm, AbstractTreeviewInterface):
    def __init__(
        self,
        viewmodel: ViewModel,
        section_state: SectionState,
        resource_manager: ResourceManager,
    ) -> None:
        self._viewmodel = viewmodel
        self._section_state = section_state
        self._resource_manager = resource_manager
        self._section_table = CustomTable(
            columns=create_columns(resource_manager),
            rows=[],
            on_select_method=lambda e: self._select_section(e.selection),
            selection="multiple",
            marker=MARKER_SECTION_TABLE,
            # Let the table auto-select the row on click and forward selection
            auto_select_on_row_click=True,
            on_row_double_click_method=self._edit_section,
        )
        self._disabled = False
        self._toggle = False
        self._button_edit: ui.button | None = None
        self._button_properties: ui.button | None = None
        self._button_add_areas: ui.button | None = None
        self._button_add_line: ui.button | None = None
        self._button_remove: ui.button | None = None
        self._result: dict = {}
        self._introduce_to_viewmodel()

    def _introduce_to_viewmodel(self) -> None:
        self._viewmodel.set_sections_frame(self)
        self._viewmodel.set_treeview_sections(self)

    def _select_section(self, events: list[dict[str, Any]]) -> None:
        selected_sections = [event[COLUMN_ID] for event in events]
        self._viewmodel.set_selected_section_ids(selected_sections)

    async def _edit_section(self, row: dict[str, Any]) -> None:
        if self._disabled:
            return
        self._select_section([row])
        await self._viewmodel.edit_selected_section_metadata()

    def build(self) -> Self:
        with ui.row().classes(BUTTON_ROW):
            self._button_add_line = self._button(
                SectionKeys.BUTTON_ADD_LINE,
                self._viewmodel.add_line_section,
                MARKER_BUTTON_ADD_LINE,
                icon="add",
            )
            self._button_add_areas = self._button(
                SectionKeys.BUTTON_ADD_AREA,
                self._viewmodel.add_area_section,
                MARKER_BUTTON_ADD_AREA,
                secondary=True,
                icon="add",
            )
            self._button_edit = self._button(
                SectionKeys.BUTTON_EDIT,
                self._viewmodel.edit_section_geometry,
                MARKER_BUTTON_EDIT,
                secondary=True,
            )
            self._button_properties = self._button(
                SectionKeys.BUTTON_PROPERTIES,
                self._viewmodel.edit_selected_section_metadata,
                MARKER_BUTTON_PROPERTIES,
                secondary=True,
            )
            self._button_remove = self._button(
                SectionKeys.BUTTON_REMOVE,
                self.remove_sections,
                MARKER_BUTTON_REMOVE,
                secondary=True,
            )
        self._section_table.build()
        self._section_table.add_cell_slot(COLUMN_TYPE, TYPE_TAG)
        self._section_table.truncate_column(NAME)
        self.update_items()
        # Buttons did not exist on first introduction, apply their states now
        self._viewmodel.set_sections_frame(self)
        return self

    def _button(
        self,
        key: SectionKeys,
        on_click: Callable[..., Any],
        marker: str,
        secondary: bool = False,
        icon: str | None = None,
    ) -> ui.button:
        return CustomButton(
            self._resource_manager.get(key),
            on_click,
            marker=marker,
            secondary=secondary,
            icon=icon,
        ).build()

    def get_add_buttons(self) -> list[Button]:
        if self._button_add_line and self._button_add_areas:
            return [self._button_add_line, self._button_add_areas]
        return []

    def get_single_item_buttons(self) -> list[Button]:
        if self._button_edit and self._button_properties:
            return [self._button_edit, self._button_properties]
        return []

    def get_multiple_items_buttons(self) -> list[Button]:
        if self._button_remove:
            return [self._button_remove]
        return []

    def _notify_viewmodel_about_selected_item_ids(self, ids: list[str]) -> None:
        self._viewmodel.set_selected_section_ids(ids)

    def update_selected_items(self, item_ids: list[str]) -> None:
        self._section_table.select(item_ids)

    def remove_sections(self) -> None:
        run_async(self._viewmodel.remove_sections())

    def update_items(self) -> None:
        self._section_table.update(
            map_to_ui(self._viewmodel.get_all_sections(), self._resource_manager)
        )
        selected_sections = [
            section.id for section in self._section_state.selected_sections.get()
        ]
        self.update_selected_items(selected_sections)

    def disable(self) -> None:
        self._disabled = True
        if (
            self._button_add_line
            and self._button_edit
            and self._button_properties
            and self._button_add_areas
            and self._button_remove
        ):
            self._button_add_line.disable()
            self._button_edit.disable()
            self._button_properties.disable()
            self._button_add_areas.disable()
            self._button_remove.disable()

    def enable(self) -> None:
        self._disabled = False
        if (
            self._button_add_line
            and self._button_edit
            and self._button_properties
            and self._button_add_areas
            and self._button_remove
        ):
            self._button_add_line.enable()
            self._button_edit.enable()
            self._button_properties.enable()
            self._button_add_areas.enable()
            self._button_remove.enable()

    def get_position(self, offset: tuple[float, float] = (0.5, 0.5)) -> tuple[int, int]:
        return 0, 0
