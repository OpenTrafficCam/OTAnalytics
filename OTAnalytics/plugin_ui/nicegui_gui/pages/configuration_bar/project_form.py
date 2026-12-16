from collections.abc import Callable
from datetime import datetime
from typing import Any, Optional, Self

from nicegui import ui
from nicegui.elements.button import Button
from nicegui.events import ClickEventArguments, ValueChangeEventArguments

from OTAnalytics.adapter_ui.abstract_button_quick_save_config import (
    AbstractButtonQuickSaveConfig,
)
from OTAnalytics.adapter_ui.abstract_frame_project import AbstractFrameProject
from OTAnalytics.adapter_ui.view_model import ViewModel
from OTAnalytics.application.resources.resource_manager import (
    ProjectKeys,
    ResourceManager,
)
from OTAnalytics.plugin_ui.customtkinter_gui.style import COLOR_ORANGE
from OTAnalytics.plugin_ui.nicegui_gui.nicegui.elements.button_form import ButtonForm
from OTAnalytics.plugin_ui.nicegui_gui.nicegui.elements.forms import (
    DateTimeForm,
    FormFieldText,
)
from OTAnalytics.plugin_ui.nicegui_gui.test_constants import TEST_ID

MARKER_PROJECT_NAME = "marker-project-name"
MARKER_PROJECT_NEW = "marker-project-new"
MARKER_PROJECT_OPEN = "marker-project-open"
MARKER_PROJECT_SAVE_AS = "marker-project-save-as"
MARKER_PROJECT_SAVE = "marker-project-save"
MARKER_START_DATE = "marker-start-date"
MARKER_START_TIME = "marker-start-time"
MARKER_TITLE = "marker-project-title"
MARKER_SAVE_STATE = "marker-save-state"

BUTTON_COLOR_PROP = "color"


class NiceGuiButtonQuickSaveConfig(AbstractButtonQuickSaveConfig):
    def __init__(
        self,
        text: str,
        on_click: Optional[Callable[[ClickEventArguments], Any]] = None,
        on_unsaved_changes: Callable[[bool], None] | None = None,
    ):
        self._text = text
        self._on_click = on_click
        self._on_unsaved_changes = on_unsaved_changes
        self._instance: ui.button | None = None
        self._default_color: str | None = None

    def build(self) -> None:
        self._instance = ui.button(self._text, on_click=self._on_click)
        self._instance.classes("ota-header-primary").props("unelevated")
        self._default_color = self._instance.props.get(BUTTON_COLOR_PROP)
        self._instance.mark(MARKER_PROJECT_SAVE)
        # Expose test-id attribute for Playwright locators (align with FlowForm pattern)
        self._instance.props(f"{TEST_ID}={MARKER_PROJECT_SAVE}")

    def set_state_changed_color(self) -> None:
        # Quasar colors the button through its props. Writing to the style dict
        # instead would never reach the browser, because only calling props or
        # style schedules the update.
        if self._on_unsaved_changes:
            self._on_unsaved_changes(True)
        if self._instance:
            self._instance.props(f"{BUTTON_COLOR_PROP}={COLOR_ORANGE}")

    def set_default_color(self) -> None:
        # Restore the color the button was built with. Merely removing the prop
        # would render the button white instead.
        if self._on_unsaved_changes:
            self._on_unsaved_changes(False)
        if self._instance:
            if self._default_color is None:
                self._instance.props(remove=BUTTON_COLOR_PROP)
            else:
                self._instance.props(f"{BUTTON_COLOR_PROP}={self._default_color}")

    def enable(self) -> None:
        if self._instance:
            self._instance.enable()

    def disable(self) -> None:
        if self._instance:
            self._instance.disable()


class ProjectTitle:
    """Project name and save state in the header."""

    def __init__(self, resource_manager: ResourceManager) -> None:
        self._resource_manager = resource_manager
        self._name = ""
        self._unsaved_changes = False
        # Created by `build()`, which runs when a browser asks for the page.
        self._name_label: ui.label | None = None
        self._save_state_label: ui.label | None = None

    def build(self) -> None:
        with ui.row(wrap=False).classes("ota-project-title"):
            self._name_label = ui.label().classes("ota-project-name")
            self._name_label.mark(MARKER_TITLE)
            self._save_state_label = ui.label().classes("ota-save-state")
            self._save_state_label.mark(MARKER_SAVE_STATE)
        self._show()

    def set_name(self, name: str) -> None:
        self._name = name
        self._show()

    def set_unsaved_changes(self, unsaved_changes: bool) -> None:
        self._unsaved_changes = unsaved_changes
        self._show()

    def _show(self) -> None:
        if self._name_label is not None:
            self._name_label.set_text(
                self._name
                or self._resource_manager.get(ProjectKeys.LABEL_UNTITLED_PROJECT)
            )
        if self._save_state_label is not None:
            self._save_state_label.set_text(
                self._resource_manager.get(
                    ProjectKeys.LABEL_UNSAVED_CHANGES
                    if self._unsaved_changes
                    else ProjectKeys.LABEL_ALL_CHANGES_SAVED
                )
            )


class ProjectActions(ButtonForm):
    """New, Open, Save and Save as in the header."""

    def __init__(
        self,
        view_model: ViewModel,
        resource_manager: ResourceManager,
        title: ProjectTitle,
    ) -> None:
        self._view_model = view_model
        self._resource_manager = resource_manager
        self.new_project_button: ui.button | None = None
        self.save_project_button: ui.button | None = None
        self.open_project_button: ui.button | None = None
        self.quick_save_button = NiceGuiButtonQuickSaveConfig(
            self._resource_manager.get(ProjectKeys.LABEL_QUICK_SAVE),
            on_click=self._quick_save,
            on_unsaved_changes=title.set_unsaved_changes,
        )
        self._view_model.set_button_quick_save_config(self.quick_save_button)

    def build(self) -> None:
        self.new_project_button = ui.button(
            self._resource_manager.get(ProjectKeys.LABEL_NEW_PROJECT),
            on_click=self._new_project,
        )
        self.new_project_button.props("outline")
        self.new_project_button.mark(MARKER_PROJECT_NEW)
        self.new_project_button.props(f"{TEST_ID}={MARKER_PROJECT_NEW}")
        self.open_project_button = ui.button(
            self._resource_manager.get(ProjectKeys.LABEL_OPEN_PROJECT),
            on_click=self._open_project,
        )
        self.open_project_button.props("outline")
        self.open_project_button.mark(MARKER_PROJECT_OPEN)
        self.open_project_button.props(f"{TEST_ID}={MARKER_PROJECT_OPEN}")
        self.quick_save_button.build()
        self.save_project_button = ui.button(
            self._resource_manager.get(ProjectKeys.LABEL_SAVE_AS_PROJECT),
            on_click=self._save_project,
        )
        self.save_project_button.props("outline")
        self.save_project_button.mark(MARKER_PROJECT_SAVE_AS)
        # Mirror marker addition pattern used in flow_form (mark + props)
        self.save_project_button.props(f"{TEST_ID}={MARKER_PROJECT_SAVE_AS}")
        # Buttons did not exist on first introduction, apply their state now
        self._view_model.set_button_quick_save_config(self.quick_save_button)

    async def _quick_save(self, _: ClickEventArguments) -> None:
        await self._view_model.quick_save_configuration()

    async def _save_project(self, _: ClickEventArguments) -> None:
        await self._view_model.save_configuration()

    async def _new_project(self, _: ClickEventArguments) -> None:
        await self._view_model.start_new_project()

    async def _open_project(self, _: ClickEventArguments) -> None:
        await self._view_model.load_configuration()

    def get_general_buttons(self) -> list[Button]:
        buttons = []
        if self.quick_save_button._instance:
            buttons.append(self.quick_save_button._instance)
        if self.new_project_button:
            buttons.append(self.new_project_button)
        if self.open_project_button:
            buttons.append(self.open_project_button)
        if self.save_project_button:
            buttons.append(self.save_project_button)
        return buttons


class ProjectForm(ButtonForm, AbstractFrameProject):
    """Project name and start date. Its actions and title live in the header."""

    def __init__(
        self,
        view_model: ViewModel,
        resource_manager: ResourceManager,
        actions: ProjectActions,
        title: ProjectTitle,
    ) -> None:
        self._view_model = view_model
        self._resource_manager = resource_manager
        self._actions = actions
        self._title = title
        self._project_name = FormFieldText(
            self._resource_manager.get(ProjectKeys.LABEL_PROJECT_NAME),
            "",
            marker=MARKER_PROJECT_NAME,
            on_value_change=self._update_to_model,
        )
        self._start_date = DateTimeForm(
            self._resource_manager.get(ProjectKeys.LABEL_START_DATE),
            self._resource_manager.get(ProjectKeys.LABEL_START_TIME),
            on_value_change=self._update_start_date_to_model,
            marker_date=MARKER_START_DATE,
            marker_time=MARKER_START_TIME,
        )
        self.introduce_to_viewmodel()

    def introduce_to_viewmodel(self) -> None:
        self._view_model.set_frame_project(self)

    def build(self) -> Self:
        self._project_name.build()
        self._start_date.build()
        self._view_model.show_current_project()

        return self

    def _update_to_model(self, events: ValueChangeEventArguments) -> None:
        self._view_model.update_project_name(events.value)

    def _update_start_date_to_model(self, value: datetime | None) -> None:
        self._view_model.update_project_start_date(value)

    def update(self, name: str, start_date: Optional[datetime]) -> None:
        self._title.set_name(name)
        if self._project_name._instance:
            self._project_name.set_value(name)
        if (
            start_date
            and hasattr(self._start_date, "_start_date")
            and self._start_date._start_date._instance
        ):
            self._start_date.set_value(start_date)

    def reset(self) -> None:
        """Show an empty project.

        Unlike `update`, this also clears the start date: `update` keeps it while
        the model has none, so an incomplete date being typed is not wiped.
        """
        self._title.set_name("")
        if self._project_name._instance:
            self._project_name.set_value("")
        if self._start_date._start_date._instance:
            self._start_date.set_value(None)

    def get_general_buttons(self) -> list[Button]:
        return self._actions.get_general_buttons()
