import cv2
import numpy
from numpy import ndarray

from OTAnalytics.plugin_prototypes.track_visualization.backends.compositing import (
    ALPHA,
    paint,
)

FONT = cv2.FONT_HERSHEY_SIMPLEX
FONT_SCALE = 0.45
FONT_THICKNESS = 1
TEXT_COLOR = (0, 0, 0, 255)
BACKGROUND_COLOR = numpy.array([255, 255, 255, 204], dtype=numpy.uint8)
MARGIN = 8
PADDING = 6
ROW_SPACING = 4
SAMPLE_LENGTH = 20
SAMPLE_GAP = 6
SAMPLE_THICKNESS = 2
OPAQUE = 255


def draw_legend(image: ndarray, labels: tuple[str, ...], colors: ndarray) -> None:
    """Draw a legend into the upper right corner of an RGBA image.

    Mirrors the matplotlib legend (loc="upper right") of the track plotters: one
    line sample and label per category, on a translucent white box.

    Args:
        image (ndarray): uint8 RGBA image of shape (h, w, 4), modified in place.
        labels (tuple[str, ...]): label per category.
        colors (ndarray): uint8 RGBA color per category.
    """
    if not labels:
        return
    sizes = [
        cv2.getTextSize(label, FONT, FONT_SCALE, FONT_THICKNESS) for label in labels
    ]
    text_width = max(width for (width, _), _ in sizes)
    row_height = max(height + baseline for (_, height), baseline in sizes) + ROW_SPACING
    box_width = 2 * PADDING + SAMPLE_LENGTH + SAMPLE_GAP + text_width
    box_height = 2 * PADDING + row_height * len(labels)
    image_height, image_width = image.shape[:2]
    right = image_width - MARGIN
    left = max(0, right - box_width)
    top = MARGIN
    bottom = min(image_height, top + box_height)

    legend = image[top:bottom, left:right]
    paint(legend, numpy.full(legend.shape[:2], OPAQUE, numpy.uint8), BACKGROUND_COLOR)

    for index, label in enumerate(labels):
        center_y = PADDING + index * row_height + row_height // 2
        sample = numpy.zeros(legend.shape[:2], dtype=numpy.uint8)
        cv2.line(
            sample,
            (PADDING, center_y),
            (PADDING + SAMPLE_LENGTH, center_y),
            (OPAQUE,),
            SAMPLE_THICKNESS,
        )
        color = colors[index].copy()
        color[ALPHA] = OPAQUE
        paint(legend, sample, color)
        (_, text_height), _ = sizes[index]
        cv2.putText(
            legend,
            label,
            (PADDING + SAMPLE_LENGTH + SAMPLE_GAP, center_y + text_height // 2),
            FONT,
            FONT_SCALE,
            TEXT_COLOR,
            FONT_THICKNESS,
            cv2.LINE_AA,
        )
