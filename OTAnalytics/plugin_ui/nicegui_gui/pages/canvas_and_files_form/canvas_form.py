from collections.abc import Iterable, Mapping
from html import escape
from typing import Any, Final, Optional, Self

from nicegui import events, ui
from nicegui.elements.interactive_image import InteractiveImage, InteractiveImageLayer
from nicegui.events import KeyEventArguments
from PIL import Image

from OTAnalytics.adapter_ui.abstract_canvas import TAG_SELECTED_SECTION, AbstractCanvas
from OTAnalytics.adapter_ui.abstract_frame_canvas import AbstractFrameCanvas
from OTAnalytics.adapter_ui.abstract_treeview_interface import AbstractTreeviewInterface
from OTAnalytics.adapter_ui.flow_adapter import SectionRefPointCalculator
from OTAnalytics.adapter_ui.view_model import ViewModel
from OTAnalytics.application.resources.resource_manager import (
    CanvasKeys,
    HotKeys,
    ResourceManager,
)
from OTAnalytics.domain.flow import FlowId
from OTAnalytics.domain.section import Section
from OTAnalytics.domain.track import TrackImage
from OTAnalytics.plugin_ui.nicegui_gui.nicegui.image_encoding import to_data_url
from OTAnalytics.plugin_ui.nicegui_gui.nicegui.svg.action_pill import (
    CANCEL_SUFFIX,
    FINISH_SUFFIX,
)
from OTAnalytics.plugin_ui.nicegui_gui.nicegui.svg.arrow import Arrow
from OTAnalytics.plugin_ui.nicegui_gui.nicegui.svg.circle import Circle
from OTAnalytics.plugin_ui.nicegui_gui.nicegui.svg.knob import EDIT_KNOB_ID_PREFIX
from OTAnalytics.plugin_ui.nicegui_gui.nicegui.svg.line_resources import LineResources
from OTAnalytics.plugin_ui.nicegui_gui.nicegui.svg.measurements import css_properties
from OTAnalytics.plugin_ui.nicegui_gui.nicegui.svg.section import SectionShape
from OTAnalytics.plugin_ui.nicegui_gui.nicegui.svg.section_resources import (
    SectionResource,
)
from OTAnalytics.plugin_ui.nicegui_gui.nicegui.svg.text import Viewport
from OTAnalytics.plugin_ui.nicegui_gui.pages.canvas_and_files_form.action_placement import (  # noqa
    ActionPillPlacement,
    Obstacle,
)
from OTAnalytics.plugin_ui.nicegui_gui.pages.canvas_and_files_form.browser_scripts import (  # noqa
    EDITOR_EVENTS_ONLY_JS,
    RELEASE_ELSEWHERE_EVENT,
    SCALE_EVENT,
    install_browser_scripts,
)
from OTAnalytics.plugin_ui.nicegui_gui.pages.canvas_and_files_form.editor_svg import (  # noqa
    EDIT_ACTION_ID,
    Tooltips,
    action_pill_svg,
    geometry_editor_svg,
    knob_index_from_element_id,
    midpoint_index_from_element_id,
    new_section_svg,
    shift_half_from_element_id,
)
from OTAnalytics.plugin_ui.nicegui_gui.pages.canvas_and_files_form.editor_toolbar import (  # noqa
    TOOLBAR_HEIGHT_PROPERTY,
    EditorToolbar,
)
from OTAnalytics.plugin_ui.nicegui_gui.pages.canvas_and_files_form.geometry_editor import (  # noqa
    KNOB_CATCH_RADIUS,
    MIDPOINT_CATCH_RADIUS,
    GeometryEditor,
)
from OTAnalytics.plugin_ui.nicegui_gui.pages.canvas_and_files_form.new_section_builder import (  # noqa
    NewSectionBuilder,
)
from OTAnalytics.plugin_ui.nicegui_gui.pages.canvas_and_files_form.section_geometry import (  # noqa
    Point,
    close_area,
    minimum_knob_count,
    open_area,
)
from OTAnalytics.plugin_ui.nicegui_gui.test_constants import TEST_ID

# Used by the acceptance tests to find the knobs
__all__ = ["CanvasForm", "EDIT_KNOB_ID_PREFIX"]

MARKER_INTERACTIVE_IMAGE = "marker-interactive-image"

CLICK = "click"
MOUSE_MOVE = "mousemove"
MOUSE_UP = "mouseup"
MOUSE_DOWN = "mousedown"
CONTEXT_MENU = "contextmenu.prevent"
PASSIVE_MOUSE_EVENTS = [CLICK]
EDITOR_MOUSE_EVENTS = [CLICK, MOUSE_DOWN, MOUSE_MOVE, MOUSE_UP]
EVENTS_PROP = "events"
SIZE_PROP = "size"
UPDATE_VIEWBOX = "updateViewbox"
RELEASE_FOCUS = "document.activeElement?.blur()"
NOTIFICATION_TYPE_WARNING: Final = "warning"
IMAGE_X = "image_x"
IMAGE_Y = "image_y"
ELEMENT_ID = "element_id"
SHIFT_RING_POLL_SECONDS: Final = 0.1

# Styled by otanalytics.css
CANVAS_CLASS = "ota-canvas"
OVERLAY_CLASS = "ota-overlay"
FOCUS_CLASS = "ota-focus"
HINT_CLASS = "ota-hint"
HINT_TEXT = "Drag points · + add · Del remove · Enter finish · Esc cancel"
NEW_LINE_SECTION_NAME = "New line section"
NEW_AREA_NAME = "New area"


def circle_to_coordinates(circles: Iterable[Circle]) -> list[tuple[int, int]]:
    return [circle.to_tuple() for circle in circles]


def fit_into_workspace(width: int, height: int) -> str:
    """Style the image as large as the workspace allows, keeping its aspect ratio.

    The mouse positions are scaled by the size of the image element. Stretching
    or letterboxing the image inside its element would shift them, so the
    element itself takes the aspect ratio of the image. The workspace provides
    its size as a CSS container. The image leaves the row of the editor's
    toolbar free below it.
    """
    return (
        f"aspect-ratio: {width} / {height}; "
        f"width: min(100cqw, calc((100cqh - var({TOOLBAR_HEIGHT_PROPERTY})) "
        f"* {width} / {height}))"
    )


def to_point(x: float, y: float) -> Point:
    return round(x), round(y)


def svg_event_to_point(e: dict) -> Point:
    return to_point(e[IMAGE_X], e[IMAGE_Y])


def hint_content(name: str) -> str:
    return f"<i></i><b>Editing {escape(name)}</b>{HINT_TEXT}"


class CanvasForm(AbstractCanvas, AbstractFrameCanvas, AbstractTreeviewInterface):
    """Background image with the sections and flows drawn on an svg overlay.

    The canvas hosts two editors: the builder of a new section and the editor of
    an existing section's geometry. It dispatches the mouse and key input to the
    active editor and draws its state.
    """

    def __init__(
        self,
        viewmodel: ViewModel,
        resource_manager: ResourceManager,
    ) -> None:
        self._viewmodel = viewmodel
        self._resource_manager = resource_manager
        self._background_image: Optional[InteractiveImage] = None
        self._overlay: Optional[InteractiveImageLayer] = None
        self._hint: Optional[ui.html] = None
        self._toolbar = EditorToolbar(
            resource_manager,
            self._on_finish_action,
            self._on_cancel_action,
            self._on_toolbar_cancel_key,
        )
        self._current_image: Optional[str] = None
        self._current_image_size: Optional[tuple[int, int]] = None
        self._current_sections = self._viewmodel.get_all_sections()
        self._new_sections = self._current_sections
        self._introduce_to_viewmodel()
        self._current_section: Section | None = None
        self._screen_scale = 1.0
        self._geometry = GeometryEditor(px=self._px)
        self._builder = NewSectionBuilder()
        self._enabled = True
        self.add_preview_image()
        self._sections: SectionResource = SectionResource({})
        self._flows: LineResources = LineResources({})
        self._flows_outdated = False
        # Track counts shown by the flow table, by flow
        self._flow_counts: dict[FlowId, int] = {}
        # Whether the current press started on an editor element of the svg. The
        # image reports a click for such a press, too, which must be ignored.
        self._press_on_svg = False
        self._shift_ring_timer: ui.timer | None = None

    def _introduce_to_viewmodel(self) -> None:
        self._viewmodel.set_frame_canvas(self)
        self._viewmodel.set_canvas(self)
        self._viewmodel.set_treeview_files(self)

    def add_preview_image(self) -> None:
        self._set_image(self._resource_manager.get_image(CanvasKeys.IMAGE_DEFAULT))
        self._change_image()

    def build(self) -> Self:
        self._background_image = ui.interactive_image(
            "", on_mouse=self.on_mouse, events=list(PASSIVE_MOUSE_EVENTS)
        )
        self._background_image.props(f"{TEST_ID}={MARKER_INTERACTIVE_IMAGE}")
        self._background_image.classes(CANVAS_CLASS)
        # Sections are drawn on a layer, because every change of the image's own
        # content resends its whole background. Created before the background is
        # set, as the layer copies the image's source.
        self._overlay = self._background_image.add_layer()
        self._overlay.classes(OVERLAY_CLASS)
        self._overlay.style(css_properties())
        self._overlay.on(
            "svg:pointerdown",
            lambda e: self.handle_svg_pointer_down(e.args),
            js_handler=EDITOR_EVENTS_ONLY_JS,
        )
        self._overlay.on(
            "svg:pointermove",
            lambda e: self.on_svg_pointer_move(e.args),
            js_handler=EDITOR_EVENTS_ONLY_JS,
        )
        self._overlay.on(
            "svg:pointerup",
            lambda e: self.on_svg_pointer_up(e.args),
            js_handler=EDITOR_EVENTS_ONLY_JS,
        )
        self._overlay.on(SCALE_EVENT, self._on_scale, args=["detail"])
        self._overlay.on(
            RELEASE_ELSEWHERE_EVENT, self._on_release_elsewhere, args=["detail"]
        )
        self._background_image.on(CONTEXT_MENU, self.on_right_click)
        with self._background_image:
            self._hint = ui.html()
            self._hint.classes(HINT_CLASS)
            self._hint.set_visibility(False)
        self._toolbar.build()
        self._install_browser_scripts()

        self._shift_ring_timer = ui.timer(
            SHIFT_RING_POLL_SECONDS, self._show_shift_ring_when_still, active=False
        )
        self._change_image()
        ui.keyboard(on_key=self.handle_key)
        self.load_sections()
        return self

    def _on_scale(self, e: events.GenericEventArguments) -> None:
        """Image pixels per screen pixel of the overlay, sent by the browser."""
        detail = e.args.get("detail") if isinstance(e.args, dict) else e.args
        if not isinstance(detail, (int, float)) or detail <= 0:
            return
        if float(detail) == self._screen_scale:
            return
        self._screen_scale = float(detail)
        # The name chips, the pill and the shift ring are placed and hit-tested in
        # image pixels.
        self.draw_all()

    def _install_browser_scripts(self) -> None:
        if self._overlay is None or self._background_image is None:
            return
        install_browser_scripts(self._overlay, self._background_image)

    def _px(self, screen_pixels: float) -> float:
        """Length in image pixels of a length in screen pixels."""
        return screen_pixels * self._screen_scale

    def _is_editor_active(self) -> bool:
        return self._builder.active or self._current_section is not None

    def _accepts_input(self) -> bool:
        return self._enabled and self._is_editor_active()

    def _tooltips(self) -> Tooltips:
        get = self._resource_manager.get
        return Tooltips(
            finish=get(CanvasKeys.TOOLTIP_FINISH_SECTION),
            cancel=get(CanvasKeys.TOOLTIP_CANCEL_SECTION),
            shift_backward=get(CanvasKeys.TOOLTIP_SHIFT_KNOB_BACKWARD),
            shift_forward=get(CanvasKeys.TOOLTIP_SHIFT_KNOB_FORWARD),
        )

    # Keys

    def _is_hotkey(self, e: KeyEventArguments, hotkey: HotKeys) -> bool:
        return e.key == self._resource_manager.get_hotkey(hotkey)

    async def handle_key(self, e: KeyEventArguments) -> None:
        """Handle key presses. Keys are only evaluated while an editor is active.

        This prevents key presses in other parts of the page from being handled by
        the canvas.
        """
        if not self._accepts_input() or not e.action.keydown:
            return
        if self._is_hotkey(e, HotKeys.SAVE_SECTION_HOTKEY):
            await self._finish_editor()
        elif self._is_hotkey(e, HotKeys.CANCEL_SECTION_GEOMETRY_HOTKEY):
            self._on_cancel_key()
        elif self._current_section is not None:
            self._handle_geometry_editor_key(e)

    def _on_cancel_key(self) -> None:
        if self._current_section is not None and self._geometry.selected is not None:
            self._geometry.deselect(revert=True)
            self.draw_all()
        else:
            self._cancel_action()

    def _on_toolbar_cancel_key(self) -> None:
        """The cancel key while a button of the toolbar has the keyboard focus,
        which the page's keyboard handler ignores."""
        if self._accepts_input():
            self._on_cancel_key()
            self.draw_all()

    def _handle_geometry_editor_key(self, e: KeyEventArguments) -> None:
        if self._is_hotkey(e, HotKeys.ADD_KNOB_HOTKEY):
            changed = self._geometry.add_knob()
        elif self._is_hotkey(e, HotKeys.DELETE_KNOB_HOTKEY) or self._is_hotkey(
            e, HotKeys.DELETE_KNOB_ALTERNATIVE_HOTKEY
        ):
            changed = self._geometry.delete_selected()
        elif self._is_hotkey(e, HotKeys.SHIFT_KNOB_BACKWARD_HOTKEY):
            changed = self._geometry.shift_selected(forward=False)
        elif self._is_hotkey(e, HotKeys.SHIFT_KNOB_FORWARD_HOTKEY):
            changed = self._geometry.shift_selected(forward=True)
        else:
            changed = False
        if changed:
            self.draw_all()

    def _delete_selected_knob(self) -> None:
        if self._geometry.delete_selected():
            self.draw_all()

    # Finishing and cancelling

    async def on_right_click(self, _: Any = None) -> None:
        """Finish the active editor like the save hotkey does."""
        if self._accepts_input():
            await self._finish_editor()

    async def _finish_editor(self) -> None:
        if self._builder.active:
            await self._save_new_section()
        elif self._current_section:
            self._save_edit_section()

    async def _save_new_section(self) -> None:
        """Save a new section with the current points.

        The section is only saved if enough points have been added. Otherwise, the
        user is notified and can continue adding points.
        """
        coordinates = self._builder.coordinates()
        is_area_section = self._builder.is_area
        if not self._builder.has_enough_points():
            self._notify_not_enough_points(is_area_section)
            return
        self.__reset_editor()
        await self._viewmodel.add_new_section(
            coordinates=close_area(coordinates, is_area_section),
            is_area_section=is_area_section,
            get_metadata=self.__get_metadata,
        )

    def _notify_not_enough_points(self, is_area_section: bool) -> None:
        message = self._resource_manager.get(CanvasKeys.MESSAGE_NOT_ENOUGH_POINTS)
        ui.notify(
            message.format(count=minimum_knob_count(is_area_section)),
            type=NOTIFICATION_TYPE_WARNING,
        )

    def _save_edit_section(self) -> None:
        """Save changes to an existing section."""
        if self._current_section is None:
            return
        metadata = self._current_section.to_dict()
        coordinates = close_area(self._geometry.temporary, self._geometry.is_area)
        self.__reset_editor()
        self._viewmodel.update_section_coordinates(metadata, coordinates)

    def _cancel_action(self) -> None:
        """Cancel the current action and refresh the canvas."""
        self.__reset_editor()
        self._viewmodel.cancel_action()
        self._viewmodel.refresh_items_on_canvas()

    async def _on_finish_action(self) -> None:
        """Finish button of the pill or of the toolbar."""
        if self._accepts_input() and self._are_actions_shown():
            await self._finish_editor()
            self.draw_all()

    def _on_cancel_action(self) -> None:
        """Cancel button of the pill or of the toolbar."""
        if self._accepts_input() and self._are_actions_shown():
            self._cancel_action()
            self.draw_all()

    def __reset_editor(self) -> None:
        self._builder.reset()
        self._current_section = None
        self._geometry.reset()
        self._update_editor_state()

    def _update_editor_state(self) -> None:
        self._update_mouse_events()
        self._update_focus()

    def _update_focus(self) -> None:
        """Dim everything but the edited section and explain the editor's keys."""
        if self._overlay is not None:
            if self._is_editor_active():
                self._overlay.classes(add=FOCUS_CLASS)
            else:
                self._overlay.classes(remove=FOCUS_CLASS)
        if self._hint is not None:
            if self._is_editor_active():
                self._hint.set_content(hint_content(self._editor_name()))
            self._hint.set_visibility(self._is_editor_active())

    def _editor_name(self) -> str:
        if self._current_section is not None:
            return self._current_section.name
        return NEW_AREA_NAME if self._builder.is_area else NEW_LINE_SECTION_NAME

    def _update_mouse_events(self) -> None:
        """Subscribe to mouse movements only while an editor is active.

        This avoids sending every mouse movement to the server if nobody needs it.
        """
        if self._background_image is None:
            return
        events = (
            EDITOR_MOUSE_EVENTS if self._is_editor_active() else PASSIVE_MOUSE_EVENTS
        )
        self._background_image._props[EVENTS_PROP] = list(events)
        self._background_image.update()

    def _release_focus(self) -> None:
        """Release the focus of the button that started the editor.

        Key presses are ignored while a button has the focus. Releasing it enables
        the hotkeys of the editor right away.
        """
        if self._background_image is not None:
            self._background_image.client.run_javascript(RELEASE_FOCUS)

    async def __get_metadata(self) -> dict:
        title = self._resource_manager.get(
            CanvasKeys.LABEL_EDIT_SECTION
            if self._current_section
            else CanvasKeys.LABEL_ADD_SECTION
        )
        return await self._viewmodel.get_section_metadata(
            title=title, initial_position=(0, 0)
        )

    # Drawing

    def draw_all(self) -> None:
        self._geometry.sync_shift_ring()
        self._update_shift_ring_timer()
        if self._overlay:
            # Shared by the markers and the placement of the pill
            midpoints = self._shown_midpoints()
            pill_center = self._action_pill_center(midpoints)
            self._overlay.content = (
                self._dim_svg()
                + self._sections.to_svg(self._viewport())
                + self._flows.to_svg(stale=self._flows_outdated)
                + self._edit_geometry(midpoints)
                + new_section_svg(self._builder)
                + action_pill_svg(
                    pill_center, self._is_finish_enabled(), self._tooltips()
                )
            )
            self._toolbar.show(
                self._are_actions_shown() and pill_center is None,
                self._is_finish_enabled(),
            )

    def _dim_svg(self) -> str:
        if self._current_image_size is None:
            return ""
        width, height = self._current_image_size
        return f'<rect class="ota-dim" width="{width}" height="{height}"/>'

    def _edit_geometry(self, midpoints: list[Point] | None = None) -> str:
        """The midpoints are the insert points shown, computed if not given."""
        if self._current_section is None:
            return ""
        if midpoints is None:
            midpoints = self._shown_midpoints()
        return geometry_editor_svg(
            self._geometry, self._current_section.id.id, midpoints, self._tooltips()
        )

    def _shown_midpoints(self) -> list[Point]:
        """Insert points, shown while a section is edited and no knob moves."""
        if self._current_section is None:
            return []
        return self._geometry.shown_midpoints()

    def _viewport(self) -> Viewport | None:
        width, height = self._image_size()
        if not width or not height:
            return None
        return Viewport(width, height, self._screen_scale)

    def _image_size(self) -> tuple[int, int]:
        if self._current_image_size is None:
            return 0, 0
        return self._current_image_size

    # Finish and cancel controls

    def _are_actions_shown(self) -> bool:
        """Finish and cancel are always there while editing, except while a knob
        moves.

        A knob moves while it is dragged or picked up. Finishing then would save
        the knob wherever the mouse left it, e.g. under the pill.
        """
        return self._is_editor_active() and self._geometry.selected is None

    def _is_finish_enabled(self) -> bool:
        """Whether the section can be finished. Finish stays clickable anyway and
        explains how many points are missing."""
        return not self._builder.active or self._builder.has_enough_points()

    def _action_anchor(self) -> Point | None:
        """Where the user acted last: the last knob placed or else the last knob."""
        if self._builder.active and self._builder.points:
            return self._builder.anchor()
        if self._current_section is not None:
            return self._geometry.anchor()
        return None

    def _action_pill_center(self, midpoints: list[Point] | None = None) -> Point | None:
        """Center of the pill near the anchor, None if the toolbar is needed.

        The midpoints are the insert points shown, computed if not given.
        """
        if not self._are_actions_shown():
            return None
        if midpoints is None:
            midpoints = self._shown_midpoints()
        placement = ActionPillPlacement(self._image_size(), self._screen_scale)
        return placement.center(
            self._action_anchor(), self._action_pill_obstacles(midpoints)
        )

    def _action_pill_obstacles(self, midpoints: list[Point]) -> list[Obstacle]:
        """Centers and radii in image pixels of what the pill must not cover."""
        knob_radius = self._px(KNOB_CATCH_RADIUS)
        if self._builder.active:
            return [(point, knob_radius) for point in self._builder.coordinates()]
        midpoint_radius = self._px(MIDPOINT_CATCH_RADIUS)
        return [(point, knob_radius) for point in self._geometry.temporary] + [
            (point, midpoint_radius) for point in midpoints
        ]

    # Shift ring

    def _update_shift_ring_timer(self) -> None:
        """Poll for a still mouse only while a picked up knob waits for its ring."""
        if self._shift_ring_timer is None:
            return
        waiting = self._geometry.is_waiting_for_shift_ring()
        if self._shift_ring_timer.active != waiting:
            self._shift_ring_timer.active = waiting

    def _show_shift_ring_when_still(self) -> None:
        if self._geometry.show_shift_ring_when_still():
            self.draw_all()

    # Flows

    def set_flows_outdated(self, outdated: bool) -> None:
        """Dim the flows while their track assignment is out of date."""
        self._flows_outdated = outdated
        self.draw_all()

    def set_flow_counts(self, counts: Mapping[FlowId, int]) -> None:
        """Show the track counts of the flow table on the drawn arrows."""
        self._flow_counts = dict(counts)
        self._flows.show_counts(self._flow_counts)
        self.draw_all()

    # Mouse input

    def on_mouse(self, e: events.MouseEventArguments) -> None:
        """Dispatch mouse events of the interactive image."""
        if not self._accepts_input():
            return
        point = to_point(e.image_x, e.image_y)
        if e.type == MOUSE_DOWN:
            self._press_on_svg = False
        elif e.type == MOUSE_MOVE:
            self._on_move(point)
        elif e.type == MOUSE_UP:
            self._on_release(point)
        elif e.type == CLICK:
            if self._press_on_svg:
                self._press_on_svg = False
                return
            if self._current_section is not None:
                self._on_canvas_click(point)
            else:
                self._on_pointer_down(e)

    def _on_move(self, point: Point, element_id: str | None = None) -> None:
        """Handle a mouse movement over the element the browser reports, if any."""
        if self._builder.active:
            self._builder.preview_point = point
            self.draw_all()
        elif self._current_section is not None:
            if self._geometry.move(point, shift_half_from_element_id(element_id)):
                self.draw_all()

    def _on_release(self, point: Point) -> None:
        if self._current_section is not None and self._geometry.release(point):
            self.draw_all()

    def _on_canvas_click(self, point: Point) -> None:
        if self._geometry.click(point):
            self.draw_all()

    def _on_pointer_down(self, e: events.MouseEventArguments) -> None:
        if self._builder.active:
            self._builder.add_point(e.image_x, e.image_y)
            self.draw_all()

    async def handle_svg_pointer_down(self, e: dict) -> None:
        """Run the action of the pill that was pressed, else select a knob."""
        if not self._accepts_input():
            return
        self._press_on_svg = True
        element_id = e.get(ELEMENT_ID) or ""
        if element_id.startswith(f"{EDIT_ACTION_ID}-") and (self._are_actions_shown()):
            if element_id.endswith(f"-{FINISH_SUFFIX}"):
                await self._on_finish_action()
            elif element_id.endswith(f"-{CANCEL_SUFFIX}"):
                self._on_cancel_action()
            return
        self.on_svg_pointer_down(e)

    def on_svg_pointer_down(self, e: dict) -> None:
        """Select a knob of the edited section or pick up the selected knob."""
        if self._current_section is None or not self._enabled:
            return
        element_id = e.get(ELEMENT_ID)
        if self._geometry.press(
            svg_event_to_point(e),
            knob=knob_index_from_element_id(element_id),
            shift_half=shift_half_from_element_id(element_id),
            segment=midpoint_index_from_element_id(element_id),
        ):
            self.draw_all()

    def on_svg_pointer_move(self, e: dict) -> None:
        if self._accepts_input():
            self._on_move(svg_event_to_point(e), e.get(ELEMENT_ID))

    def on_svg_pointer_up(self, e: dict) -> None:
        if self._accepts_input():
            self._on_release(svg_event_to_point(e))

    def _on_release_elsewhere(self, e: events.GenericEventArguments) -> None:
        """End a drag whose release neither the image nor the svg reported.

        The browser reports a release outside of the canvas and a cancelled
        pointer. A released knob stays where it was shown last, as the mouse left
        the image there. A cancelled drag reverts the knob.
        """
        if not self._accepts_input():
            return
        detail = e.args.get("detail") if isinstance(e.args, dict) else e.args
        if self._geometry.release_elsewhere(cancelled=detail is True):
            self.draw_all()

    # Background image

    def update_background(self, image: TrackImage) -> None:
        self._set_image(image.as_image())
        self._change_image()

    def _set_image(self, image: Optional[Image.Image]) -> None:
        """Keep the image encoded for the browser and its size for the overlay."""
        self._current_image = to_data_url(image) if image else None
        self._current_image_size = image.size if image else None

    def _change_image(self) -> None:
        if self._current_image and self._current_image_size and self._background_image:
            self._background_image.set_source(self._current_image)
            self._background_image.style(fit_into_workspace(*self._current_image_size))
            self._fit_overlay_to(*self._current_image_size)
        else:
            self.clear_image()

    def _fit_overlay_to(self, width: int, height: int) -> None:
        """Size the overlay like the background, so the sections line up with it.

        The layer would take its size from the image's "loaded" event, which is
        lost if the image loads before the page is connected. Without a size the
        layer stays invisible.

        The layer has no source of its own. It scales the coordinates of its
        pointer events by its size, so without a size they are not in pixels of
        the image.
        """
        if self._overlay is None:
            return
        self._overlay._props[SIZE_PROP] = (width, height)
        self._overlay.update()
        self._overlay.run_method(UPDATE_VIEWBOX, width, height)

    def clear_image(self) -> None:
        if self._background_image:
            self._background_image.set_source("")

    # AbstractCanvas

    def load_sections(self) -> None:
        self._viewmodel.refresh_items_on_canvas()

    def draw_section(
        self,
        id: str,
        coordinates: list[tuple[int, int]],
        is_selected_section: bool,
        is_area_section: bool = False,
        highlighted_knob_index: int | None = None,
        highlighted_knob_style: dict | None = None,
        text: str | None = None,
        tags: list[str] | None = None,
    ) -> None:
        self._sections.add(
            SectionShape(
                id=id,
                points=open_area(coordinates, is_area_section),
                is_area=is_area_section,
                selected=is_selected_section,
                name=text,
            )
        )
        self.draw_all()

    def start_section_geometry_editor(
        self,
        section: Section,
        hovered_knob_style: dict | None = None,
        is_area_section: bool = False,
    ) -> None:
        self._builder.reset()
        self._enabled = True
        self._current_section = section
        self._geometry.start(
            [
                to_point(coordinate.x, coordinate.y)
                for coordinate in section.get_coordinates()
            ],
            is_area_section,
        )
        self._update_editor_state()
        self._release_focus()
        self.draw_all()

    def draw_arrow(
        self,
        start_section: Section,
        end_section: Section,
        start_refpt_calculator: SectionRefPointCalculator,
        end_refpt_calculator: SectionRefPointCalculator,
        arrow_style: dict | None = None,
        tags: list[str] | None = None,
        flow_id: FlowId | None = None,
    ) -> None:
        start_x, start_y = start_refpt_calculator.get_reference_point(start_section)
        end_x, end_y = end_refpt_calculator.get_reference_point(end_section)
        arrow = Arrow(
            id=f"arrow-{start_section.id}-{end_section.id}",
            x1=int(start_x),
            x2=int(end_x),
            y1=int(start_y),
            y2=int(end_y),
            count=None if flow_id is None else self._flow_counts.get(flow_id),
            flow_id=flow_id,
        )
        self._flows.add(arrow)
        self.draw_all()

    def delete_element(self, tag_or_id: str) -> None:
        if tag_or_id == TAG_SELECTED_SECTION:
            return
        self._flows.clear()
        self._sections.clear()
        # Redraw, otherwise the overlay keeps showing what was removed until the
        # next item is drawn, e.g. after removing the last section.
        self.draw_all()

    def start_section_builder(
        self,
        is_area_section: bool = False,
        section: Optional[Section] = None,
    ) -> None:
        self._enabled = True
        self._current_section = None
        self._geometry.reset()
        self._builder.start(is_area_section)
        self._update_editor_state()
        self._release_focus()
        self.draw_all()

    def get_position(self, offset: tuple[float, float] = (0.5, 0.5)) -> tuple[int, int]:
        return 0, 0

    def _notify_viewmodel_about_selected_item_ids(self, ids: list[str]) -> None:
        pass

    def disable(self) -> None:
        """Ignore canvas input while an action is running.

        An editor started by the running action enables the canvas again, because
        the editor is part of this action.
        """
        self._enabled = False

    def enable(self) -> None:
        self._enabled = True

    def update_items(self) -> None:
        pass

    def update_selected_items(self, item_ids: list[str]) -> None:
        pass

    def introduce_to_viewmodel(self) -> None:
        pass
