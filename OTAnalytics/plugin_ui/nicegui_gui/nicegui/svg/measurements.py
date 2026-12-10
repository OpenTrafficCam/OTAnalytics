"""Sizes of the section editor in screen pixels, shared by its markup, the hit
testing of the canvas and otanalytics.css.

The stylesheet reads them as custom properties, which the canvas sets on the
overlay, see `css_properties`.
"""

from typing import Final

# Stroke of the invisible path of a knob that receives the pointer events
KNOB_HIT_DIAMETER: Final = 28
# Stroke of that path while the knob follows the mouse. It keeps the pointer on
# the knob, so the svg keeps reporting the movements, even if the mouse moves
# faster than the knob is redrawn.
MOVING_KNOB_HIT_DIAMETER: Final = 400
# Light circle around an active knob. Wide enough to show around the shift ring.
KNOB_HALO_DIAMETER: Final = 40
# Edge of a hovered insert point, which receives the pointer events
MIDPOINT_HOVER_DIAMETER: Final = 24

KNOB_HIT_PROPERTY: Final = "--ota-knob-hit"
MOVING_KNOB_HIT_PROPERTY: Final = "--ota-knob-moving-hit"
KNOB_HALO_PROPERTY: Final = "--ota-knob-halo"
MIDPOINT_HOVER_PROPERTY: Final = "--ota-mid-hover"


def css_properties() -> str:
    """Style declaring the measurements as custom properties for the stylesheet."""
    measurements = {
        KNOB_HIT_PROPERTY: KNOB_HIT_DIAMETER,
        MOVING_KNOB_HIT_PROPERTY: MOVING_KNOB_HIT_DIAMETER,
        KNOB_HALO_PROPERTY: KNOB_HALO_DIAMETER,
        MIDPOINT_HOVER_PROPERTY: MIDPOINT_HOVER_DIAMETER,
    }
    return "; ".join(f"{name}: {value}" for name, value in measurements.items())
