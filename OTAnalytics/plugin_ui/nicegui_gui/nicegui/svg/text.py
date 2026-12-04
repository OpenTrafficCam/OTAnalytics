from dataclasses import dataclass
from html import escape

from OTAnalytics.plugin_ui.nicegui_gui.nicegui.svg.primitives import fmt, screen_px

# Sizes in screen pixels
CHIP_OFFSET_X = 8
CHIP_OFFSET_Y = -30
# Offset below the point, used if the chip does not fit above it
CHIP_OFFSET_BELOW_Y = 8
CHIP_PADDING = 16
# At least the width of a character of the chip's monospace font, see
# otanalytics.css
CHIP_CHARACTER_WIDTH = 7
ELLIPSIS = "…"
CHIP_HEIGHT = 22
CHIP_TEXT_X = 8
CHIP_TEXT_Y = 15


@dataclass(frozen=True)
class Viewport:
    """Displayed image: its size in image pixels and its image pixels per screen
    pixel."""

    width: float
    height: float
    scale: float


@dataclass
class Text:
    """Chip with the name of a section, placed above and right of a point.

    Within a viewport, the chip moves below or left of the point where it would
    leave the image, and stays inside of it. A name wider than the viewport is
    shortened, and the chip's tooltip shows it in full.
    """

    x: float
    y: float
    text: str

    def shown_text(self, viewport: Viewport | None = None) -> str:
        """The name, shortened with an ellipsis to fit into the viewport."""
        if viewport is None or viewport.scale <= 0:
            return self.text
        available = viewport.width / viewport.scale - CHIP_PADDING
        characters = max(int(available // CHIP_CHARACTER_WIDTH), 1)
        if len(self.text) <= characters:
            return self.text
        return self.text[: characters - 1] + ELLIPSIS

    def width(self, viewport: Viewport | None = None) -> int:
        """Width of the chip in screen pixels."""
        return CHIP_PADDING + CHIP_CHARACTER_WIDTH * len(self.shown_text(viewport))

    def offset(self, viewport: Viewport | None = None) -> tuple[float, float]:
        """Top left corner of the chip relative to the point, in screen pixels."""
        offset_x, offset_y = float(CHIP_OFFSET_X), float(CHIP_OFFSET_Y)
        if viewport is None or viewport.scale <= 0:
            return offset_x, offset_y
        scale = viewport.scale
        width = self.width(viewport)
        if self.y + offset_y * scale < 0:
            offset_y = CHIP_OFFSET_BELOW_Y
        if self.x + (offset_x + width) * scale > viewport.width:
            offset_x = -CHIP_OFFSET_X - width
        return (
            self._fit(self.x, offset_x, width, viewport.width, scale),
            self._fit(self.y, offset_y, CHIP_HEIGHT, viewport.height, scale),
        )

    @staticmethod
    def _fit(
        anchor: float, offset: float, size: float, extent: float, scale: float
    ) -> float:
        """Offset that keeps the chip between 0 and extent, if it fits at all."""
        start = anchor + offset * scale
        start = max(min(start, extent - size * scale), 0)
        return (start - anchor) / scale

    def to_svg(self, viewport: Viewport | None = None) -> str:
        offset_x, offset_y = self.offset(viewport)
        shown = self.shown_text(viewport)
        # Inside the background, which is the part of the chip catching the mouse
        tooltip = f"<title>{escape(self.text)}</title>" if shown != self.text else ""
        # The offset is in screen pixels, so it is scaled with the chip.
        chip = (
            f'<g transform="translate({fmt(offset_x)} {fmt(offset_y)})">'
            f'<rect width="{self.width(viewport)}" height="{CHIP_HEIGHT}" rx="6">'
            f"{tooltip}</rect>"
            f'<text x="{CHIP_TEXT_X}" y="{CHIP_TEXT_Y}">{escape(shown)}</text>'
            "</g>"
        )
        return screen_px(self.x, self.y, chip, "ota-chip")
