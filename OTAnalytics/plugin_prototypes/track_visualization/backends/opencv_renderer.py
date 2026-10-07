import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from functools import lru_cache
from typing import Optional, Sequence, cast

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
MAX_DRAWING_THREADS = 8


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


@dataclass(frozen=True)
class CategoryRuns:
    """Items reordered by category, so that each category is one contiguous run.

    The order within a category is kept. Categories are in ascending order.

    Args:
        order (ndarray): index of the original item at each position.
        categories (ndarray): category of each run.
        bounds (ndarray): position of the first item of each run and, at the end,
            the number of items.
    """

    order: ndarray
    categories: ndarray
    bounds: ndarray

    @staticmethod
    def of(categories: ndarray) -> "CategoryRuns":
        order = numpy.argsort(categories, kind="stable")
        sorted_categories = categories[order]
        run_categories, firsts = numpy.unique(sorted_categories, return_index=True)
        return CategoryRuns(
            order=order,
            categories=run_categories,
            bounds=numpy.append(firsts, len(order)),
        )

    def __len__(self) -> int:
        return len(self.categories)


@dataclass(frozen=True)
class CoverageMask:
    """Coverage of one category, whose upper left corner lies at (left, top)."""

    mask: ndarray
    left: int
    top: int
    category: int


class OpenCvRenderer(RasterRenderer):
    """Renders scenes on the CPU with numpy and OpenCV.

    Markers are drawn without any per point python code: per category, the rounded
    coordinates are set in a mask, the mask is dilated with a kernel shaped like the
    symbol and the covered pixels are colored. Polylines of a category are drawn with
    a single anti-aliased `cv2.polylines` call into a coverage mask. The polylines of
    the categories are drawn on worker threads, as OpenCV releases the GIL.

    The coverage masks are composed in category order on a premultiplied canvas,
    which rounds to uint8 only once.
    """

    def __init__(self) -> None:
        self._executor = ThreadPoolExecutor(
            max_workers=min(MAX_DRAWING_THREADS, os.cpu_count() or 1),
            thread_name_prefix="opencv",
        )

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
        lengths = polylines.lengths()
        drawable = numpy.flatnonzero(lengths >= MIN_POLYLINE_POINTS)
        runs = CategoryRuns.of(polylines.categories[drawable])
        tracks = drawable[runs.order]
        lengths = lengths[tracks]
        # Gather the points of all drawable polylines, ordered by category.
        ends = numpy.cumsum(lengths)
        point_starts = ends - lengths
        points = numpy.repeat(polylines.starts[tracks] - point_starts, lengths)
        points += numpy.arange(len(points))
        fixed_point = numpy.rint(
            viewport.to_output(polylines.xy[points], width, height) * SUBPIXEL_SCALE
        ).astype(numpy.int64)
        thickness = max(1, round(polylines.thickness))

        def draw(index: int) -> Optional[CoverageMask]:
            first, last = runs.bounds[index], runs.bounds[index + 1]
            return self._draw_polylines_of_category(
                fixed_point[point_starts[first] : ends[last - 1]],
                lengths[first:last],
                int(runs.categories[index]),
                polylines.closed,
                thickness,
                width,
                height,
            )

        for coverage in self._executor.map(draw, range(len(runs))):
            if coverage:
                canvas.paint(
                    coverage.mask,
                    coverage.left,
                    coverage.top,
                    scene.colors[coverage.category],
                )

    @classmethod
    def _draw_polylines_of_category(
        cls,
        points: ndarray,
        lengths: ndarray,
        category: int,
        closed: bool,
        thickness: int,
        width: int,
        height: int,
    ) -> Optional[CoverageMask]:
        # The mask only spans the lines of this category within the image.
        margin = thickness + 1
        left, top = numpy.maximum((points.min(axis=0) >> SUBPIXEL_BITS) - margin, 0)
        right, bottom = numpy.minimum(
            (points.max(axis=0) >> SUBPIXEL_BITS) + margin + 1, (width, height)
        )
        if right <= left or bottom <= top:
            return None
        origin = numpy.array([left, top], dtype=numpy.int64) << SUBPIXEL_BITS
        local = (points - origin).astype(numpy.int32)
        mask = numpy.zeros((bottom - top, right - left), dtype=numpy.uint8)
        cv2.polylines(
            mask,
            cls._split(local, lengths),
            isClosed=closed,
            color=COVERED_COLOR,
            thickness=thickness,
            lineType=cv2.LINE_AA,
            shift=SUBPIXEL_BITS,
        )
        return CoverageMask(mask, int(left), int(top), category)

    @staticmethod
    def _split(points: ndarray, lengths: ndarray) -> Sequence[ndarray]:
        """Split the points into one array per polyline for `cv2.polylines`.

        Polylines of equal length, like bounding boxes, are passed as one three
        dimensional array, which avoids creating a python list of many arrays.
        """
        if (lengths == lengths[0]).all():
            # OpenCV accepts a 3d array as sequence of 2d arrays.
            return cast(Sequence[ndarray], points.reshape(len(lengths), lengths[0], 2))
        ends = numpy.cumsum(lengths)
        rows = points.reshape(-1, 1, 2)
        return [
            rows[start:end]
            for start, end in zip((ends - lengths).tolist(), ends.tolist())
        ]
