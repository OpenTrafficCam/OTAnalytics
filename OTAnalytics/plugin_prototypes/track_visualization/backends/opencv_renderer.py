from functools import lru_cache

import cv2
import numpy
from numpy import ndarray

from OTAnalytics.plugin_prototypes.track_visualization.backends.compositing import (
    accumulated_coverage,
    log_transmission_table,
    opaque,
    paint,
    repeated_coverage,
)
from OTAnalytics.plugin_prototypes.track_visualization.backends.legend import (
    draw_legend,
)
from OTAnalytics.plugin_prototypes.track_visualization.backends.polyline_accumulation import (  # noqa
    SUBPIXEL_BITS,
    accumulate_polylines,
)
from OTAnalytics.plugin_prototypes.track_visualization.backends.scene import (
    MarkerLayer,
    PolylineLayer,
    RasterRenderer,
    Scene,
    Symbol,
    Viewport,
    empty_image,
)

STAMP = (1,)
FILLED = -1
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

    Marks of one category accumulate like separately drawn marks composed with the
    "over" operator, so that overlaps show the density of the tracks.

    Markers are drawn without any per point python code: per category, the markers
    at each rounded coordinate are counted, the counts are convolved with a kernel
    shaped like the symbol and give the number of markers covering each pixel.
    Each polyline is drawn anti-aliased with `cv2.polylines`, see
    `accumulate_polylines`. The light let through by the polylines of a category
    is accumulated as sum of logarithms.
    """

    def render(
        self, scene: Scene, viewport: Viewport, width: int, height: int
    ) -> ndarray:
        image = empty_image(width, height)
        for polylines in scene.polylines:
            self._draw_polylines(image, scene, polylines, viewport)
        for markers in scene.markers:
            self._draw_markers(image, scene, markers, viewport)
        if scene.legend:
            draw_legend(image, scene.labels, scene.colors)
        return image

    def _draw_markers(
        self, image: ndarray, scene: Scene, markers: MarkerLayer, viewport: Viewport
    ) -> None:
        if len(markers) == 0:
            return
        height, width = image.shape[:2]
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
            shape = (bottom - top, right - left)
            flat = (selected[:, 1] - top) * shape[1] + (selected[:, 0] - left)
            counts = (
                numpy.bincount(flat, minlength=shape[0] * shape[1])
                .astype(numpy.float32)
                .reshape(shape)
            )
            # Correlating like cv2.dilate counts the markers covering each pixel.
            covering = cv2.filter2D(
                counts,
                -1,
                kernel.astype(numpy.float32),
                borderType=cv2.BORDER_CONSTANT,
            )
            color = scene.colors[category]
            self._paint_region(
                image,
                repeated_coverage(numpy.rint(covering), color),
                left,
                top,
                opaque(color),
            )

    def _draw_polylines(
        self,
        image: ndarray,
        scene: Scene,
        polylines: PolylineLayer,
        viewport: Viewport,
    ) -> None:
        if len(polylines) == 0:
            return
        height, width = image.shape[:2]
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
            color = scene.colors[category]
            log_transmission = accumulate_polylines(
                points - origin,
                lengths[selected],
                (int(bottom - top), int(right - left)),
                polylines.closed,
                thickness,
                log_transmission_table(color),
            )
            self._paint_region(
                image,
                accumulated_coverage(log_transmission),
                left,
                top,
                opaque(color),
            )

    @staticmethod
    def _paint_region(
        image: ndarray, coverage: ndarray, left: int, top: int, color: ndarray
    ) -> None:
        """Paint a coverage mask whose upper left corner lies at (left, top).

        Parts of the mask outside of the image are ignored.
        """
        height, width = image.shape[:2]
        mask_height, mask_width = coverage.shape
        x0, y0 = max(left, 0), max(top, 0)
        x1, y1 = min(left + mask_width, width), min(top + mask_height, height)
        if x1 <= x0 or y1 <= y0:
            return
        paint(
            image[y0:y1, x0:x1],
            coverage[y0 - top : y1 - top, x0 - left : x1 - left],
            color,
        )
