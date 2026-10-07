from functools import lru_cache
from typing import Sequence, cast

import cv2
import numpy
from numpy import ndarray

from OTAnalytics.plugin_prototypes.track_visualization.backends.compositing import (
    PremultipliedCanvas,
)
from OTAnalytics.plugin_prototypes.track_visualization.backends.scene import (
    MarkerLayer,
    PolylineLayer,
    RasterRenderer,
    Scene,
    Symbol,
    Viewport,
)

COVERED = 255
"""Colors of single channel masks as expected by OpenCV's drawing functions."""
COVERED_COLOR = (COVERED,)
STAMP = (1,)
FILLED = -1
"""Number of fractional bits of the fixed point coordinates passed to OpenCV."""
SUBPIXEL_BITS = 4
SUBPIXEL_SCALE = 1 << SUBPIXEL_BITS
SYMBOL_STROKE_RATIO = 4
MIN_POLYLINE_POINTS = 2


@lru_cache
def symbol_kernel(symbol: Symbol, radius: int) -> ndarray:
    """Structuring element stamping the given symbol, centered on its anchor.

    `cv2.dilate` mirrors the kernel at its anchor, therefore asymmetric symbols are
    stored mirrored.

    Args:
        symbol (Symbol): symbol to stamp.
        radius (int): distance from the center to the border of the symbol.

    Returns:
        ndarray: uint8 kernel of shape (2 * radius + 1, 2 * radius + 1).
    """
    size = 2 * radius + 1
    kernel = numpy.zeros((size, size), dtype=numpy.uint8)
    stroke = max(1, radius // SYMBOL_STROKE_RATIO)
    last = size - 1
    match symbol:
        case Symbol.CIRCLE:
            cv2.circle(kernel, (radius, radius), radius, STAMP, FILLED)
        case Symbol.SQUARE:
            kernel[:] = 1
        case Symbol.PLUS:
            cv2.line(kernel, (0, radius), (last, radius), STAMP, stroke)
            cv2.line(kernel, (radius, 0), (radius, last), STAMP, stroke)
        case Symbol.CROSS:
            cv2.line(kernel, (0, 0), (last, last), STAMP, stroke)
            cv2.line(kernel, (0, last), (last, 0), STAMP, stroke)
        case Symbol.TRIANGLE_RIGHT:
            triangle = numpy.array([[0, 0], [last, radius], [0, last]], numpy.int32)
            cv2.fillPoly(kernel, [triangle], STAMP)
            kernel = numpy.ascontiguousarray(kernel[::-1, ::-1])
        case _:
            raise ValueError(f"Unsupported symbol {symbol}")
    return kernel


class OpenCvRenderer(RasterRenderer):
    """Renders scenes on the CPU with numpy and OpenCV.

    Markers are drawn without any per point python code: per category, the rounded
    coordinates are set in a mask, the mask is dilated with a kernel shaped like the
    symbol and the covered pixels are colored. Polylines of a category are drawn with
    a single anti-aliased `cv2.polylines` call into a coverage mask.

    The coverage masks are composed in category order on a premultiplied canvas,
    which rounds to uint8 only once.
    """

    def render(
        self, scene: Scene, viewport: Viewport, width: int, height: int
    ) -> ndarray:
        canvas = PremultipliedCanvas(width, height)
        for polylines in scene.polylines:
            self._draw_polylines(canvas, scene, polylines, viewport, width, height)
        for markers in scene.markers:
            self._draw_markers(canvas, scene, markers, viewport, width, height)
        return canvas.to_image()

    def _draw_markers(
        self,
        canvas: PremultipliedCanvas,
        scene: Scene,
        markers: MarkerLayer,
        viewport: Viewport,
        width: int,
        height: int,
    ) -> None:
        if len(markers) == 0:
            return
        radius = max(1, round(markers.size / 2))
        kernel = symbol_kernel(markers.symbol, radius)
        pixels = numpy.rint(viewport.to_output(markers.xy, width, height)).astype(
            numpy.int64
        )
        # Symbols centered up to one radius outside of the image are partly visible.
        visible = (
            (pixels[:, 0] >= -radius)
            & (pixels[:, 0] < width + radius)
            & (pixels[:, 1] >= -radius)
            & (pixels[:, 1] < height + radius)
        )
        for category in numpy.unique(markers.categories[visible]):
            selected = pixels[visible & (markers.categories == category)]
            # The mask only spans the stamped symbols of this category.
            left, top = selected.min(axis=0) - radius
            right, bottom = selected.max(axis=0) + radius + 1
            mask = numpy.zeros((bottom - top, right - left), dtype=numpy.uint8)
            mask[selected[:, 1] - top, selected[:, 0] - left] = COVERED
            stamped = cv2.dilate(mask, kernel)
            canvas.paint(stamped, left, top, scene.colors[category])

    def _draw_polylines(
        self,
        canvas: PremultipliedCanvas,
        scene: Scene,
        polylines: PolylineLayer,
        viewport: Viewport,
        width: int,
        height: int,
    ) -> None:
        if len(polylines) == 0:
            return
        fixed_point = numpy.rint(
            viewport.to_output(polylines.xy, width, height) * SUBPIXEL_SCALE
        ).astype(numpy.int64)
        lengths = polylines.lengths()
        drawable = lengths >= MIN_POLYLINE_POINTS
        thickness = max(1, round(polylines.thickness))
        for category in numpy.unique(polylines.categories[drawable]):
            selected = drawable & (polylines.categories == category)
            points = fixed_point[numpy.repeat(selected, lengths)]
            # The mask only spans the lines of this category within the image.
            margin = thickness + 1
            left, top = numpy.maximum((points.min(axis=0) >> SUBPIXEL_BITS) - margin, 0)
            right, bottom = numpy.minimum(
                (points.max(axis=0) >> SUBPIXEL_BITS) + margin + 1, (width, height)
            )
            if right <= left or bottom <= top:
                continue
            origin = numpy.array([left, top], dtype=numpy.int64) << SUBPIXEL_BITS
            local = (points - origin).astype(numpy.int32)
            mask = numpy.zeros((bottom - top, right - left), dtype=numpy.uint8)
            cv2.polylines(
                mask,
                self._split(local, lengths[selected]),
                isClosed=polylines.closed,
                color=COVERED_COLOR,
                thickness=thickness,
                lineType=cv2.LINE_AA,
                shift=SUBPIXEL_BITS,
            )
            canvas.paint(mask, int(left), int(top), scene.colors[category])

    @staticmethod
    def _split(points: ndarray, lengths: ndarray) -> Sequence[ndarray]:
        """Split the points into one array per polyline for `cv2.polylines`.

        Polylines of equal length, like bounding boxes, are passed as one three
        dimensional array, which avoids creating a python list of many arrays.
        """
        if (lengths == lengths[0]).all():
            # OpenCV accepts a 3d array as sequence of 2d arrays.
            return cast(Sequence[ndarray], points.reshape(len(lengths), lengths[0], 2))
        return numpy.split(points.reshape(-1, 1, 2), numpy.cumsum(lengths)[:-1])
