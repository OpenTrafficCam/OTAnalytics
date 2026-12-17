from collections.abc import Callable

from nicegui import ui
from nicegui.events import GenericEventArguments

from OTAnalytics.application.resources.resource_manager import (
    OffsetSliderKeys,
    ResourceManager,
)
from OTAnalytics.domain.geometry import RelativeOffsetCoordinate
from OTAnalytics.plugin_ui.nicegui_gui.nicegui.constants import TestIdAttributes

MARKER_OFFSET_BOX = "marker-offset-box"
MARKER_OFFSET_POINT = "marker-offset-point"
MARKER_OFFSET_X_VALUE = "marker-offset-x-value"
MARKER_OFFSET_Y_VALUE = "marker-offset-y-value"

STEP_DECIMALS = 1
"""The offset snaps to steps of 0.1."""
TICKS = tuple(step / 10 for step in range(11))
"""A tick at every step, so the user sees where the point snaps to."""
LABELLED_TICKS = (0.0, 0.5, 1.0)
"""Labels at every tick would overlap on the short y axis."""
DRAG_THROTTLE_SECONDS = 0.05

# Sends the pointer position relative to the box, from 0 to 1 on both axes.
_POSITION_JS = """
const box = e.currentTarget;
const rect = box.getBoundingClientRect();
emit({
    x: (e.clientX - rect.left) / rect.width,
    y: (e.clientY - rect.top) / rect.height,
});
"""
# Captures the pointer, so the drag goes on when it leaves the box.
POINTER_DOWN_JS = (
    "(e) => { e.currentTarget.setPointerCapture(e.pointerId);" + _POSITION_JS + "}"
)
# Moves without a pressed button are no drag.
POINTER_MOVE_JS = (
    "(e) => { if (!e.currentTarget.hasPointerCapture(e.pointerId)) return;"
    + _POSITION_JS
    + "}"
)
POINTER_UP_JS = "(e) => {" + _POSITION_JS + "}"


def to_percent(value: float) -> str:
    return f"{round(value * 100, 2):g}%"


def to_tick_label(value: float) -> str:
    return f"{value:g}" if value in LABELLED_TICKS else ""


def to_offset(x: float, y: float) -> RelativeOffsetCoordinate:
    """Keep a pointer position inside the box and snap it to the nearest step."""
    return RelativeOffsetCoordinate(
        x=round(min(max(x, 0.0), 1.0), STEP_DECIMALS),
        y=round(min(max(y, 0.0), 1.0), STEP_DECIMALS),
    )


class OffsetForm:
    """Shows the offset as a point in a bounding box, which the user drags.

    The box spans the bounding box of a detection: x goes from left (0) to
    right (1) and y from top (0) to bottom (1), as in the image.
    """

    @property
    def offset(self) -> RelativeOffsetCoordinate:
        return self._offset

    def __init__(
        self,
        resource_manager: ResourceManager,
        initial_offset: RelativeOffsetCoordinate = RelativeOffsetCoordinate(0.5, 0.5),
        on_offset_change: Callable[[], None] | None = None,
    ) -> None:
        self._resource_manager = resource_manager
        self.on_offset_change = on_offset_change
        self._offset = initial_offset
        self._dragging = False
        self._box: ui.element | None = None
        self._point: ui.element | None = None
        self._x_value: ui.label | None = None
        self._y_value: ui.label | None = None

    def build(self) -> None:
        with ui.element("div").classes("ota-offset-plot"):
            ui.element("div")  # The corner between the axes
            with ui.element("div").classes("ota-offset-axis ota-offset-axis-x"):
                for tick in TICKS:
                    ui.label(to_tick_label(tick)).classes("ota-offset-tick").style(
                        f"left: {to_percent(tick)}"
                    )
            ui.label("x").classes("ota-offset-axis-title ota-offset-axis-title-x")
            with ui.element("div").classes("ota-offset-axis ota-offset-axis-y"):
                for tick in TICKS:
                    ui.label(to_tick_label(tick)).classes("ota-offset-tick").style(
                        f"top: {to_percent(tick)}"
                    )
            self._build_box()
            ui.label("y").classes("ota-offset-axis-title ota-offset-axis-title-y")
        with ui.row(wrap=False).classes("ota-offset-row"):
            ui.label(self._resource_manager.get(OffsetSliderKeys.LABEL_COORDINATE_X))
            self._x_value = ui.label().classes("ota-offset-value ota-num")
            self._x_value.mark(MARKER_OFFSET_X_VALUE)
            ui.label(self._resource_manager.get(OffsetSliderKeys.LABEL_COORDINATE_Y))
            self._y_value = ui.label().classes("ota-offset-value ota-num")
            self._y_value.mark(MARKER_OFFSET_Y_VALUE)
        self._show_offset()

    def _build_box(self) -> None:
        """The bounding box of a detection with the point at which tracks are drawn."""
        self._box = ui.element("div").classes("ota-offset-box")
        self._box.mark(MARKER_OFFSET_BOX)
        self._box.props(f"{TestIdAttributes.DATA_TESTID}={MARKER_OFFSET_BOX}")
        self._box.on("pointerdown", self._on_drag_start, js_handler=POINTER_DOWN_JS)
        self._box.on(
            "pointermove",
            self._on_drag,
            throttle=DRAG_THROTTLE_SECONDS,
            js_handler=POINTER_MOVE_JS,
        )
        self._box.on("pointerup", self._on_drag_end, js_handler=POINTER_UP_JS)
        with self._box:
            self._point = ui.element("div").classes("ota-offset-point")
            self._point.mark(MARKER_OFFSET_POINT)

    def _on_drag_start(self, event: GenericEventArguments) -> None:
        self._dragging = True
        self._move_to(event)

    def _on_drag(self, event: GenericEventArguments) -> None:
        # A throttled move may arrive after the drag ended.
        if self._dragging:
            self._move_to(event)

    def _on_drag_end(self, event: GenericEventArguments) -> None:
        self._dragging = False
        self._move_to(event)
        # Redrawing the tracks is expensive, so only the final offset is applied.
        if self.on_offset_change is not None:
            self.on_offset_change()

    def _move_to(self, event: GenericEventArguments) -> None:
        self._offset = to_offset(event.args["x"], event.args["y"])
        self._show_offset()

    def _show_offset(self) -> None:
        """Move the point to the offset and show its coordinates."""
        offset = self.offset
        if self._point is not None:
            self._point.style(
                f"left: {to_percent(offset.x)}; top: {to_percent(offset.y)}"
            )
        if self._x_value is not None:
            self._x_value.set_text(f"{offset.x:.1f}")
        if self._y_value is not None:
            self._y_value.set_text(f"{offset.y:.1f}")

    def set_offset(self, offset: RelativeOffsetCoordinate) -> None:
        """Show an offset set from outside, e.g. the one of the selected section.

        Does not notify about the change, as it did not come from the user.
        """
        self._offset = offset
        self._show_offset()
