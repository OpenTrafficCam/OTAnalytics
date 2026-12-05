"""State of the editor that changes the knobs of an existing section.

The editor is independent of the UI. It keeps the coordinates in image pixels
and converts the sizes of the browser's hit areas, given in screen pixels, with
the function `px`. Each operation returns whether the shown geometry changed and
needs to be drawn again.
"""

import time
from collections.abc import Callable
from typing import Final

from OTAnalytics.plugin_ui.nicegui_gui.nicegui.svg.measurements import (
    KNOB_HIT_DIAMETER,
    MIDPOINT_HOVER_DIAMETER,
)
from OTAnalytics.plugin_ui.nicegui_gui.nicegui.svg.shift_ring import HALF_GAP
from OTAnalytics.plugin_ui.nicegui_gui.pages.canvas_and_files_form.section_geometry import (  # noqa
    Point,
    closest_knob_index,
    delete_knob,
    insert_knob,
    insert_knob_at_segment,
    is_in_ring,
    open_area,
    segment_midpoints,
    shift_knob,
    shift_target_index,
)

# In screen pixels, the hit areas the browser uses, see measurements.py
KNOB_CATCH_RADIUS: Final = KNOB_HIT_DIAMETER / 2
MIDPOINT_CATCH_RADIUS: Final = MIDPOINT_HOVER_DIAMETER / 2
# Sizes of the shift ring in screen pixels, see otanalytics.css
SHIFT_RING_INNER_RADIUS: Final = 18
SHIFT_RING_OUTER_RADIUS: Final = 42
SHIFT_RING_IDLE_SECONDS: Final = 0.3


def unscaled(screen_pixels: float) -> float:
    return screen_pixels


class GeometryEditor:
    """Knobs of a section being edited.

    The committed coordinates are the ones saved when the editor finishes. The
    temporary coordinates are the ones shown, e.g. with a knob following the
    mouse. A selected knob follows the mouse, either while it is dragged or after
    it was picked up by a click. A picked up knob shows the shift ring once the
    mouse is still.
    """

    def __init__(
        self,
        px: Callable[[float], float] = unscaled,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._px = px
        self._clock = clock
        self.is_area = False
        self.coordinates: list[Point] = []
        self.temporary: list[Point] = []
        self.hovered: int | None = None
        self.selected: int | None = None
        self.dragging = False
        self.drop_on_release = False
        self.knob_moved = False
        self.mouse_position: Point | None = None
        self.last_placed: Point | None = None
        self.shift_anchor: Point | None = None
        self.shift_hovered_forward: bool | None = None
        self.last_knob_motion = 0.0

    def start(self, coordinates: list[Point], is_area: bool) -> None:
        self.reset()
        self.is_area = is_area
        self.coordinates = open_area(coordinates, is_area)
        self.temporary = list(self.coordinates)

    def reset(self) -> None:
        self.coordinates = []
        self.temporary = []
        self.hovered = None
        self.mouse_position = None
        self.last_placed = None
        self.deselect(revert=False)

    def commit(self) -> None:
        self.coordinates = list(self.temporary)

    def deselect(self, revert: bool) -> None:
        if revert:
            self.temporary = list(self.coordinates)
        self.selected = None
        self.dragging = False
        self.drop_on_release = False
        self.knob_moved = False

    def anchor(self) -> Point | None:
        """The last knob placed or else the last knob. A placed knob that was
        deleted since is no anchor anymore."""
        if self.last_placed in self.coordinates:
            return self.last_placed
        if self.temporary:
            return self.temporary[-1]
        return None

    def add_knob(self) -> bool:
        """Insert a knob at the mouse position between the closest knobs.

        The new knob is selected and follows the mouse until it is placed by a click.
        """
        if self.selected is not None or self.mouse_position is None:
            return False
        self.temporary, self.selected = insert_knob(
            self.temporary, self.mouse_position, self.is_area
        )
        self.last_knob_motion = self._clock()
        self.hovered = None
        self.dragging = False
        return True

    def delete_selected(self) -> bool:
        if self.selected is None:
            return False
        self.temporary = delete_knob(self.temporary, self.selected, self.is_area)
        self.commit()
        self.deselect(revert=False)
        return True

    def shift_selected(self, forward: bool) -> bool:
        if self.selected is None:
            return False
        self.temporary, self.selected = shift_knob(
            self.temporary, self.selected, forward, self.is_area
        )
        return True

    def shown_midpoints(self) -> list[Point]:
        """Insert points, shown while no knob moves."""
        if self.selected is not None:
            return []
        return segment_midpoints(self.temporary, self.is_area)

    def insert_at_midpoint(self, segment: int, press: Point) -> bool:
        """Insert a knob at the segment midpoint and pick it up to be dragged.

        The browser may report a segment of an older geometry, before it received
        the latest one. A segment that does not exist anymore or whose midpoint is
        not where the press was is ignored.
        """
        coordinates, index = insert_knob_at_segment(
            self.temporary, segment, self.is_area
        )
        if index is None or (
            closest_knob_index(
                [coordinates[index]], press, self._px(MIDPOINT_CATCH_RADIUS)
            )
            is None
        ):
            return False
        self.temporary, self.selected = coordinates, index
        self.hovered = None
        self.drop_on_release = False
        self.dragging = True
        self.knob_moved = False
        return True

    def press(
        self,
        point: Point,
        knob: int | None = None,
        shift_half: bool | None = None,
        segment: int | None = None,
    ) -> bool:
        """Handle a press on the knob, the half of the shift ring or the insert
        point the browser reports, if any.

        A press shifts the picked up knob, inserts a knob, selects a knob or picks
        up the selected knob to drop it where it is released.
        """
        self.mouse_position = point
        self.last_knob_motion = self._clock()
        forward = self.available_shift_half(shift_half)
        if forward is not None:
            return self.shift_selected(forward)
        if segment is not None and self.selected is None:
            return self.insert_at_midpoint(segment, point)
        if self.selected is None:
            index = knob
            if index is None:
                index = closest_knob_index(
                    self.temporary, point, self._px(KNOB_CATCH_RADIUS)
                )
            if index is None:
                return False
            self.selected = index
            self.drop_on_release = False
        elif self.is_in_shift_ring(point):
            # The knob is shown at the ring's center. A press in the hole or on
            # an unavailable half must not drop it somewhere else.
            return False
        else:
            self.drop_on_release = True
        self.dragging = True
        self.knob_moved = False
        return True

    def move(self, point: Point, shift_half: bool | None = None) -> bool:
        """Handle a mouse movement over the half of the shift ring the browser
        reports, if any.

        The reported half chooses the preview. Anywhere else inside the ring, e.g.
        in its center, between its halves or on an unavailable half, the knob
        stays where it is without a preview.
        """
        self.mouse_position = point
        if self.selected is None:
            return self._hover(point)
        self.last_knob_motion = self._clock()
        hovered = self.available_shift_half(shift_half)
        if hovered is not None or self.is_in_shift_ring(point):
            changed = hovered != self.shift_hovered_forward
            self.shift_hovered_forward = hovered
            return changed
        self.shift_anchor = None
        self.shift_hovered_forward = None
        self.temporary[self.selected] = point
        if self.dragging:
            self.knob_moved = True
        return True

    def _hover(self, point: Point) -> bool:
        hovered = closest_knob_index(self.temporary, point, self._px(KNOB_CATCH_RADIUS))
        changed = hovered != self.hovered
        self.hovered = hovered
        return changed

    def release(self, point: Point) -> bool:
        """Place the selected knob if it was dragged or picked up before."""
        if not self.dragging:
            return False
        self.dragging = False
        if self.selected is None:
            return False
        if self.knob_moved or self.drop_on_release:
            self.place_selected(point)
        return True

    def release_elsewhere(self, cancelled: bool) -> bool:
        """End a drag whose release the canvas did not report.

        A released knob stays where it was shown last. A cancelled drag reverts
        the knob.
        """
        if not self.dragging:
            return False
        index = self.selected
        if cancelled or index is None:
            self.deselect(revert=True)
        else:
            self.dragging = False
            self.place_selected(self.temporary[index])
        return True

    def click(self, point: Point) -> bool:
        """Place a picked up knob, unless the click is on its shift ring."""
        if self.is_in_shift_ring(point):
            return False
        if self.selected is None or self.dragging:
            return False
        self.place_selected(point)
        return True

    def place_selected(self, point: Point) -> None:
        index = self.selected
        if index is None:
            return
        self.temporary[index] = point
        self.last_placed = point
        self.commit()
        self.deselect(revert=False)
        self.hovered = index

    def sync_shift_ring(self) -> None:
        """Hide the shift ring if no knob is picked up or if it is dragged."""
        if self.selected is None or self.dragging:
            self.shift_anchor = None
            self.shift_hovered_forward = None

    def is_waiting_for_shift_ring(self) -> bool:
        """Whether a picked up knob waits for the mouse to be still."""
        return (
            self.selected is not None
            and not self.dragging
            and self.shift_anchor is None
        )

    def show_shift_ring_when_still(self) -> bool:
        """Show the shift ring around the picked up knob once the mouse is still.

        While the mouse stays inside the ring, the knob stays where it is so that
        the buttons of the ring can be reached.
        """
        index = self.selected
        if index is None or self.dragging or self.shift_anchor is not None:
            return False
        if self._clock() - self.last_knob_motion < SHIFT_RING_IDLE_SECONDS:
            return False
        self.shift_anchor = self.temporary[index]
        return True

    def shift_targets(self) -> dict[bool, int]:
        """Index of the knob swapped by a shift, for each available direction."""
        index = self.selected
        if self.shift_anchor is None or index is None:
            return {}
        targets = {
            forward: shift_target_index(
                len(self.temporary), index, forward, self.is_area
            )
            for forward in (False, True)
        }
        return {
            forward: target for forward, target in targets.items() if target is not None
        }

    def available_shift_half(self, half: bool | None) -> bool | None:
        """The half of the shift ring if it is shown and can shift the knob."""
        return half if half in self.shift_targets() else None

    def is_in_shift_ring(self, point: Point) -> bool:
        """Whether the point is on the ring, in its hole or between its halves.

        The geometry is the one drawn by the shift ring, so the knob stays where
        it is wherever the browser shows the ring.
        """
        if self.shift_anchor is None:
            return False
        return is_in_ring(
            self.shift_anchor,
            point,
            self._px(SHIFT_RING_OUTER_RADIUS),
            self._px(HALF_GAP),
        )

    def shift_partner_index(self) -> int | None:
        """Knob that swaps with the selected one if the hovered half is clicked."""
        if self.shift_hovered_forward is None:
            return None
        return self.shift_targets().get(self.shift_hovered_forward)

    def shift_preview(self) -> list[Point] | None:
        """Knobs as they would be after shifting in the hovered direction."""
        if self.shift_hovered_forward is None or self.selected is None:
            return None
        coordinates, _ = shift_knob(
            self.temporary, self.selected, self.shift_hovered_forward, self.is_area
        )
        return coordinates
