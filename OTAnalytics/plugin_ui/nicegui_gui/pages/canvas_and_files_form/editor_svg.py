"""Markup of the section editors on the canvas and the ids of its elements, which
the browser reports to the server."""

from dataclasses import dataclass
from typing import Final

from OTAnalytics.plugin_ui.nicegui_gui.nicegui.svg.action_pill import ActionPill
from OTAnalytics.plugin_ui.nicegui_gui.nicegui.svg.knob import (
    EDIT_KNOB_ID_PREFIX,
    Knob,
)
from OTAnalytics.plugin_ui.nicegui_gui.nicegui.svg.line import Line
from OTAnalytics.plugin_ui.nicegui_gui.nicegui.svg.midpoint_circle import MidpointCircle
from OTAnalytics.plugin_ui.nicegui_gui.nicegui.svg.polyline import Polyline
from OTAnalytics.plugin_ui.nicegui_gui.nicegui.svg.primitives import dot
from OTAnalytics.plugin_ui.nicegui_gui.nicegui.svg.section import SectionShape
from OTAnalytics.plugin_ui.nicegui_gui.nicegui.svg.shift_ring import (
    BACKWARD_SUFFIX,
    FORWARD_SUFFIX,
    ShiftRing,
)
from OTAnalytics.plugin_ui.nicegui_gui.pages.canvas_and_files_form.geometry_editor import (  # noqa
    SHIFT_RING_INNER_RADIUS,
    SHIFT_RING_OUTER_RADIUS,
    GeometryEditor,
)
from OTAnalytics.plugin_ui.nicegui_gui.pages.canvas_and_files_form.new_section_builder import (  # noqa
    NewSectionBuilder,
)
from OTAnalytics.plugin_ui.nicegui_gui.pages.canvas_and_files_form.section_geometry import (  # noqa
    Point,
)

NEW_SECTION_ID = "new-section-id"
RUBBER_ID = "rubber"
EDIT_MIDPOINT_ID_PREFIX = "edit-mid-"
EDIT_SHIFT_ID: Final = "edit-shift"
EDIT_ACTION_ID: Final = "edit-action"
# Elements of the editor, which the browser reports to the server
EDITOR_ELEMENT_PREFIXES: Final = (
    EDIT_KNOB_ID_PREFIX,
    EDIT_MIDPOINT_ID_PREFIX,
    f"{EDIT_SHIFT_ID}-",
    f"{EDIT_ACTION_ID}-",
)
# Styled by otanalytics.css
GHOST_CLASS = "ota-ghost"


def _index_from_element_id(element_id: str | None, prefix: str) -> int | None:
    if not element_id or not element_id.startswith(prefix):
        return None
    try:
        return int(element_id.removeprefix(prefix))
    except ValueError:
        return None


def knob_index_from_element_id(element_id: str | None) -> int | None:
    return _index_from_element_id(element_id, EDIT_KNOB_ID_PREFIX)


def midpoint_index_from_element_id(element_id: str | None) -> int | None:
    return _index_from_element_id(element_id, EDIT_MIDPOINT_ID_PREFIX)


def shift_half_from_element_id(element_id: str | None) -> bool | None:
    """Half of the shift ring, True for forward, None for any other element."""
    if element_id == f"{EDIT_SHIFT_ID}-{FORWARD_SUFFIX}":
        return True
    if element_id == f"{EDIT_SHIFT_ID}-{BACKWARD_SUFFIX}":
        return False
    return None


def create_knob(
    index: int,
    point: Point,
    is_hovered: bool = False,
    is_selected: bool = False,
    is_partner: bool = False,
    number: int | None = None,
) -> Knob:
    """Create a knob of the section geometry editor.

    A hovered or selected knob is active. A selected knob follows the mouse. The
    partner is the knob that swaps with the selected one in the shift preview.
    """
    return Knob(
        index=index,
        x=point[0],
        y=point[1],
        active=is_hovered or is_selected,
        moving=is_selected,
        partner=is_partner,
        number=number,
    )


@dataclass(frozen=True)
class Tooltips:
    finish: str = ""
    cancel: str = ""
    shift_backward: str = ""
    shift_forward: str = ""


def geometry_editor_svg(
    editor: GeometryEditor,
    section_id: str,
    midpoints: list[Point],
    tooltips: Tooltips,
) -> str:
    """The edited section, its insert points, its knobs and the shift ring.

    The midpoints are the insert points shown.
    """
    return (
        SectionShape(
            id=f"{section_id}-edit",
            points=editor.temporary,
            is_area=editor.is_area,
            editing=True,
            show_points=False,
        ).to_svg()
        + midpoints_svg(midpoints)
        + shift_preview_svg(editor)
        + knobs_svg(editor)
        + shift_ring_svg(editor, tooltips)
    )


def midpoints_svg(midpoints: list[Point]) -> str:
    """Affordances to insert a knob. Drawn below the knobs, which win overlaps."""
    return "".join(
        MidpointCircle(
            id=f"{EDIT_MIDPOINT_ID_PREFIX}{index}", x=point[0], y=point[1]
        ).to_svg()
        for index, point in enumerate(midpoints)
    )


def knobs_svg(editor: GeometryEditor) -> str:
    partner = editor.shift_partner_index()
    selected = editor.selected
    # The preview numbers the knobs in their new order.
    numbers = (
        {}
        if partner is None or selected is None
        else {selected: partner + 1, partner: selected + 1}
    )
    return "".join(
        create_knob(
            index,
            point,
            is_hovered=index == editor.hovered,
            is_selected=index == selected,
            is_partner=index == partner,
            number=numbers.get(index),
        ).to_svg()
        for index, point in enumerate(editor.temporary)
    )


def shift_preview_svg(editor: GeometryEditor) -> str:
    """Section geometry as it would be after shifting in the hovered direction.

    The current geometry is drawn as a ghost below it.
    """
    coordinates = editor.shift_preview()
    if coordinates is None:
        return ""
    current = list(editor.temporary)
    if editor.is_area and current:
        current.append(current[0])
    return (
        Polyline(current).to_svg(GHOST_CLASS)
        + SectionShape(
            id=f"{EDIT_SHIFT_ID}-preview",
            points=coordinates,
            is_area=editor.is_area,
            editing=True,
            preview=True,
            show_points=False,
        ).to_svg()
    )


def shift_ring_svg(editor: GeometryEditor, tooltips: Tooltips) -> str:
    targets = editor.shift_targets()
    if editor.shift_anchor is None or not targets:
        return ""

    def label(forward: bool) -> str | None:
        if forward not in targets:
            return None
        return str(targets[forward] + 1)

    return ShiftRing(
        id=EDIT_SHIFT_ID,
        x=editor.shift_anchor[0],
        y=editor.shift_anchor[1],
        inner_radius=SHIFT_RING_INNER_RADIUS,
        outer_radius=SHIFT_RING_OUTER_RADIUS,
        backward_label=label(False),
        forward_label=label(True),
        backward_tooltip=tooltips.shift_backward,
        forward_tooltip=tooltips.shift_forward,
        hovered_forward=editor.shift_hovered_forward,
    ).to_svg()


def new_section_svg(builder: NewSectionBuilder) -> str:
    """The points added so far and a rubber line to the mouse."""
    coordinates = builder.coordinates()
    svg = ""
    if len(coordinates) >= 2:
        svg += SectionShape(
            id=NEW_SECTION_ID,
            points=coordinates,
            is_area=builder.is_area,
            editing=True,
            show_points=False,
        ).to_svg()
    if builder.points:
        points = "".join(
            dot(point.x, point.y, "pt-ring") + point.to_svg()
            for point in builder.points
        )
        svg += f'<g class="ota-section editing">{points}</g>'
    if coordinates and builder.preview_point:
        svg += Line(RUBBER_ID, *coordinates[-1], *builder.preview_point).to_svg()
    return svg


def action_pill_svg(
    center: Point | None, finish_enabled: bool, tooltips: Tooltips
) -> str:
    if center is None:
        return ""
    return ActionPill(
        id=EDIT_ACTION_ID,
        x=center[0],
        y=center[1],
        finish_enabled=finish_enabled,
        finish_tooltip=tooltips.finish,
        cancel_tooltip=tooltips.cancel,
    ).to_svg()
