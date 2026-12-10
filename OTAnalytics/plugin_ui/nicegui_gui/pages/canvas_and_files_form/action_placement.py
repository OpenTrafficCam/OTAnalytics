"""Placement of the pill with the finish and cancel buttons of the section editor.

The pill is sized in screen pixels, while it is placed in image pixels. The
scale is the number of image pixels per screen pixel.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from OTAnalytics.plugin_ui.nicegui_gui.nicegui.svg.action_pill import HEIGHT, WIDTH
from OTAnalytics.plugin_ui.nicegui_gui.nicegui.svg.measurements import (
    KNOB_HALO_DIAMETER,
)
from OTAnalytics.plugin_ui.nicegui_gui.pages.canvas_and_files_form.section_geometry import (  # noqa
    Point,
)

# Space between the pill and the halo of its knob, in screen pixels
ACTION_PILL_GAP: Final = 2
# Distances of the pill's center from its knob, in screen pixels, so that the pill
# keeps clear of the knob's halo. Nothing else of the knob is drawn while the pill
# shows.
ACTION_PILL_OFFSET_Y: Final = KNOB_HALO_DIAMETER / 2 + ACTION_PILL_GAP + HEIGHT / 2
ACTION_PILL_OFFSET_X: Final = KNOB_HALO_DIAMETER / 2 + ACTION_PILL_GAP + WIDTH / 2

# Center and radius in image pixels of a target the pill must not cover
Obstacle = tuple[Point, float]


@dataclass(frozen=True)
class ActionPillPlacement:
    image_size: tuple[int, int]
    scale: float = 1.0

    def _px(self, screen_pixels: float) -> float:
        return screen_pixels * self.scale

    def center(
        self, anchor: Point | None, obstacles: Sequence[Obstacle]
    ) -> Point | None:
        """Center of the pill, inside the image and clear of the obstacles.

        The pill prefers to be right below the anchor, then above, right and left
        of it. Without an anchor, it is at the top of the image. None if each of
        these places covers an obstacle, or if the pill does not fit into the
        image.
        """
        if not self.fits():
            return None
        for center in self.candidates(anchor):
            if not any(
                self.covers(center, obstacle, radius) for obstacle, radius in obstacles
            ):
                return center
        return None

    def fits(self) -> bool:
        width, height = self.image_size
        return width >= self._px(WIDTH) and height >= self._px(HEIGHT)

    def candidates(self, anchor: Point | None) -> list[Point]:
        """Places of the pill's center to try, in image pixels, in order."""
        if anchor is None:
            width, _ = self.image_size
            return [self.fit((width / 2, self._px(HEIGHT)))]
        offset_x = self._px(ACTION_PILL_OFFSET_X)
        offset_y = self._px(ACTION_PILL_OFFSET_Y)
        x, y = anchor
        return [
            self.fit(center)
            for center in [
                (x, y + offset_y),
                (x, y - offset_y),
                (x + offset_x, y),
                (x - offset_x, y),
            ]
        ]

    def fit(self, center: tuple[float, float]) -> Point:
        """Move the pill's center so that the whole pill is inside the image."""
        width, height = self.image_size
        half_width, half_height = self._px(WIDTH / 2), self._px(HEIGHT / 2)
        x, y = center
        if width:
            x = min(max(x, half_width), width - half_width)
        if height:
            y = min(max(y, half_height), height - half_height)
        return round(x), round(y)

    def covers(self, center: Point, obstacle: Point, radius: float) -> bool:
        """Whether the pill at center covers a circle at obstacle."""
        half_width, half_height = self._px(WIDTH / 2), self._px(HEIGHT / 2)
        dx = max(abs(obstacle[0] - center[0]) - half_width, 0)
        dy = max(abs(obstacle[1] - center[1]) - half_height, 0)
        return dx**2 + dy**2 < radius**2
