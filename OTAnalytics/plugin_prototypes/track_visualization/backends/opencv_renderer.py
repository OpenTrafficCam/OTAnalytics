import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from functools import lru_cache
from typing import Optional

import cv2
import numpy
from numpy import ndarray

from OTAnalytics.plugin_prototypes.track_visualization.backends.compositing import (
    PremultipliedCanvas,
    accumulated_alpha,
    log_transmission_table,
    repeated_alpha,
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
)

STAMP = (1,)
FILLED = -1
SUBPIXEL_SCALE = 1 << SUBPIXEL_BITS
SYMBOL_STROKE_RATIO = 4
MIN_POLYLINE_POINTS = 2
"""Maximum number of threads drawing polylines. Each thread draws the polylines of
one classification, so more threads than classes in a layer stay idle. The value
was not tuned by a measurement; the rendering times in the commit introducing the
threads (697k detections of the benchmark data) were taken with this limit. It
bounds the threads to a typical number of cores and to the handful of classes
that usually dominate a recording, e.g. the nine of the TLS 8+1 classification."""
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
class AlphaMask:
    """Alpha of one category, whose upper left corner lies at (left, top)."""

    alpha: ndarray
    left: int
    top: int
    category: int


class OpenCvRenderer(RasterRenderer):
    """Renders scenes on the CPU with numpy and OpenCV.

    Marks of one category accumulate like separately drawn marks composed with the
    "over" operator, so that overlaps show the density of the tracks.

    Markers are drawn without any per point python code: per category, the markers
    at each rounded coordinate are counted, the counts are convolved with a kernel
    shaped like the symbol and give the number of markers covering each pixel.
    Each polyline is drawn anti-aliased with `cv2.polylines`, see
    `accumulate_polylines`. The light let through by the polylines of a category
    is accumulated as sum of logarithms. The polylines of the categories are drawn
    on worker threads, as OpenCV releases the GIL.

    The alpha masks are composed in category order on a premultiplied canvas,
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
            canvas.paint_alpha(
                repeated_alpha(numpy.rint(covering), color), left, top, color
            )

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

        def draw(index: int) -> Optional[AlphaMask]:
            first, last = runs.bounds[index], runs.bounds[index + 1]
            return self._draw_polylines_of_category(
                fixed_point[point_starts[first] : ends[last - 1]],
                lengths[first:last],
                scene.colors[runs.categories[index]],
                int(runs.categories[index]),
                polylines.closed,
                thickness,
                width,
                height,
            )

        for drawn in self._executor.map(draw, range(len(runs))):
            if drawn:
                canvas.paint_alpha(
                    drawn.alpha, drawn.left, drawn.top, scene.colors[drawn.category]
                )

    @staticmethod
    def _draw_polylines_of_category(
        points: ndarray,
        lengths: ndarray,
        color: ndarray,
        category: int,
        closed: bool,
        thickness: int,
        width: int,
        height: int,
    ) -> Optional[AlphaMask]:
        # The mask only spans the lines of this category within the image.
        margin = thickness + 1
        left, top = numpy.maximum((points.min(axis=0) >> SUBPIXEL_BITS) - margin, 0)
        right, bottom = numpy.minimum(
            (points.max(axis=0) >> SUBPIXEL_BITS) + margin + 1, (width, height)
        )
        if right <= left or bottom <= top:
            return None
        origin = numpy.array([left, top], dtype=numpy.int64) << SUBPIXEL_BITS
        log_transmission = accumulate_polylines(
            points - origin,
            lengths,
            (int(bottom - top), int(right - left)),
            closed,
            thickness,
            log_transmission_table(color),
        )
        return AlphaMask(
            accumulated_alpha(log_transmission), int(left), int(top), category
        )
