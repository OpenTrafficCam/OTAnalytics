"""State of the editor that adds the points of a new section, independent of the
UI."""

from OTAnalytics.plugin_ui.nicegui_gui.nicegui.svg.circle import Circle
from OTAnalytics.plugin_ui.nicegui_gui.pages.canvas_and_files_form.section_geometry import (  # noqa
    Point,
    has_enough_knobs,
)

NEW_POINT_ID_PREFIX = "new_point-"


class NewSectionBuilder:
    """Points of a new section, added one click after the other.

    The preview point is the mouse position, which the next point would be
    added at.
    """

    def __init__(self) -> None:
        self.active = False
        self.is_area = False
        self.points: list[Circle] = []
        self.preview_point: Point | None = None

    def start(self, is_area: bool) -> None:
        self.active = True
        self.is_area = is_area
        self.points = []
        self.preview_point = None

    def reset(self) -> None:
        self.active = False
        self.points = []
        self.preview_point = None

    def add_point(self, x: float, y: float) -> None:
        self.points.append(
            Circle(
                id=f"{NEW_POINT_ID_PREFIX}{len(self.points)}", x=round(x), y=round(y)
            )
        )

    def coordinates(self) -> list[Point]:
        return [point.to_tuple() for point in self.points]

    def has_enough_points(self) -> bool:
        return has_enough_knobs(self.coordinates(), self.is_area)

    def anchor(self) -> Point | None:
        """The point added last."""
        return self.points[-1].to_tuple() if self.points else None
