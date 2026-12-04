from collections.abc import Awaitable, Callable
from typing import Final, Optional

from nicegui import ui

from OTAnalytics.application.resources.resource_manager import (
    CanvasKeys,
    ResourceManager,
)
from OTAnalytics.plugin_ui.nicegui_gui.test_constants import TEST_ID

MARKER_EDITOR_TOOLBAR = "marker-editor-toolbar"
MARKER_EDITOR_FINISH = "marker-editor-finish"
MARKER_EDITOR_CANCEL = "marker-editor-cancel"
# Styled by otanalytics.css. The workspace always reserves the toolbar's row below
# the image, see fit_into_workspace.
TOOLBAR_CLASS = "ota-editor-toolbar"
TOOLBAR_HEIGHT_PROPERTY: Final = "--ota-editor-toolbar-height"
DISABLED_CLASS = "disabled"
FINISH_ICON = "check"
CANCEL_ICON = "close"


class EditorToolbar:
    """Finish and cancel below the image, for when the pill finds no place.

    The row is always there, so that showing the buttons does not resize the
    image. The buttons run the same actions as the pill.
    """

    def __init__(
        self,
        resource_manager: ResourceManager,
        on_finish: Callable[[], Awaitable[None]],
        on_cancel: Callable[[], None],
    ) -> None:
        self._resource_manager = resource_manager
        self._on_finish = on_finish
        self._on_cancel = on_cancel
        self._finish_button: Optional[ui.button] = None
        self._cancel_button: Optional[ui.button] = None
        self._shown = False

    @property
    def is_shown(self) -> bool:
        return self._shown

    def build(self) -> None:
        with ui.row().classes(TOOLBAR_CLASS).mark(MARKER_EDITOR_TOOLBAR):
            self._finish_button = self._button(
                CanvasKeys.BUTTON_FINISH_SECTION,
                CanvasKeys.TOOLTIP_FINISH_SECTION,
                FINISH_ICON,
                MARKER_EDITOR_FINISH,
                self._on_finish,
            )
            self._cancel_button = self._button(
                CanvasKeys.BUTTON_CANCEL_SECTION,
                CanvasKeys.TOOLTIP_CANCEL_SECTION,
                CANCEL_ICON,
                MARKER_EDITOR_CANCEL,
                self._on_cancel,
            )
            self._cancel_button.props("outline")
        self._update_visibility()

    def _button(
        self,
        label: CanvasKeys,
        tooltip: CanvasKeys,
        icon: str,
        marker: str,
        on_click: Callable[[], Awaitable[None] | None],
    ) -> ui.button:
        button = ui.button(
            self._resource_manager.get(label), icon=icon, on_click=on_click
        )
        button.mark(marker)
        button.props(f"{TEST_ID}={marker} no-caps")
        button.tooltip(self._resource_manager.get(tooltip))
        return button

    def show(self, shown: bool, finish_enabled: bool = True) -> None:
        """Show the buttons, e.g. while the pill finds no place.

        A disabled finish button stays clickable, so that it can explain what is
        missing.
        """
        if self._finish_button is not None and shown:
            if finish_enabled:
                self._finish_button.classes(remove=DISABLED_CLASS)
            else:
                self._finish_button.classes(add=DISABLED_CLASS)
        if shown == self._shown:
            return
        self._shown = shown
        self._update_visibility()

    def _update_visibility(self) -> None:
        for button in (self._finish_button, self._cancel_button):
            if button is not None:
                button.set_visibility(self._shown)
