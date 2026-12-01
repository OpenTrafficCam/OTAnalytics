from typing import Sequence, cast

import cv2
import numpy
from numpy import ndarray

COVERED = 255
"""Colors of single channel masks as expected by OpenCV's drawing functions."""
COVERED_COLOR = (COVERED,)
"""Number of fractional bits of the fixed point coordinates passed to OpenCV."""
SUBPIXEL_BITS = 4
"""Pixels of the atlas filled per `cv2.polylines` call. Bounds the memory of the
atlas to a few megabytes while drawing thousands of small polylines per call."""
ATLAS_PIXELS = 1 << 22


def split_polylines(points: ndarray, lengths: ndarray) -> Sequence[ndarray]:
    """Split the points into one array per polyline for `cv2.polylines`.

    Polylines of equal length, like bounding boxes, are passed as one three
    dimensional array, which avoids creating a python list of many arrays.
    """
    if (lengths == lengths[0]).all():
        # OpenCV accepts a 3d array as sequence of 2d arrays.
        return cast(Sequence[ndarray], points.reshape(len(lengths), lengths[0], 2))
    return numpy.split(points.reshape(-1, 1, 2), numpy.cumsum(lengths)[:-1])


def accumulate_polylines(
    points: ndarray,
    lengths: ndarray,
    shape: tuple[int, int],
    closed: bool,
    thickness: int,
    log_transmission: ndarray,
) -> ndarray:
    """Sum up the log transmission of each anti-aliased polyline over a region.

    Each polyline is drawn on its own, so that overlapping polylines accumulate
    like separately composed marks, while a polyline overlapping itself does not.
    To avoid one `cv2.polylines` call per polyline, the polylines lying completely
    within the region are drawn into separate tiles of an atlas, stacked on top of
    each other, with one call. The covered atlas pixels are then added to the
    region at the position of their tile. The remaining polylines are drawn one by
    one into the part of the region around them.

    Args:
        points (ndarray): int64 fixed point coordinates of all polylines relative
            to the region, of shape (n, 2).
        lengths (ndarray): number of points of each polyline.
        shape (tuple[int, int]): height and width of the region.
        closed (bool): whether the polylines are closed.
        thickness (int): line width in pixels.
        log_transmission (ndarray): float32 log transmission per uint8 coverage.

    Returns:
        ndarray: float32 summed log transmission of shape `shape`.
    """
    height, width = shape
    accumulated = numpy.zeros(height * width, dtype=numpy.float32)
    if len(lengths) == 0:
        return accumulated.reshape(shape)
    starts = numpy.cumsum(lengths) - lengths
    margin = thickness + 1
    lower = (numpy.minimum.reduceat(points, starts, axis=0) >> SUBPIXEL_BITS) - margin
    upper = (
        (numpy.maximum.reduceat(points, starts, axis=0) >> SUBPIXEL_BITS) + margin + 1
    )
    inside = (lower >= 0).all(axis=1) & (upper <= (width, height)).all(axis=1)
    visible = (upper > 0).all(axis=1) & (lower < (width, height)).all(axis=1)
    _accumulate_in_atlas(
        accumulated,
        width,
        points,
        lengths,
        starts,
        lower,
        upper,
        numpy.flatnonzero(inside),
        closed,
        thickness,
        log_transmission,
    )
    flat = accumulated.reshape(shape)
    for index in numpy.flatnonzero(visible & ~inside).tolist():
        _accumulate_one(
            flat,
            points[starts[index] : starts[index] + lengths[index]],
            lower[index],
            upper[index],
            closed,
            thickness,
            log_transmission,
        )
    return flat


def _accumulate_in_atlas(
    accumulated: ndarray,
    width: int,
    points: ndarray,
    lengths: ndarray,
    starts: ndarray,
    lower: ndarray,
    upper: ndarray,
    selected: ndarray,
    closed: bool,
    thickness: int,
    log_transmission: ndarray,
) -> None:
    if len(selected) == 0:
        return
    sizes = upper[selected] - lower[selected]
    # Tiles of similar width share an atlas, so that little of it stays unused.
    by_width = selected[numpy.argsort(sizes[:, 0], kind="stable")]
    sizes = upper[by_width] - lower[by_width]
    heights_before = numpy.append(0, numpy.cumsum(sizes[:, 1]))
    first = 0
    while first < len(by_width):
        # The atlas is as wide as its widest, i.e. last, tile. Take the most tiles
        # fitting into ATLAS_PIXELS, but at least one.
        atlas_heights = heights_before[first + 1 :] - heights_before[first]
        fits = sizes[first:, 0] * atlas_heights <= ATLAS_PIXELS
        last = first + max(1, int(numpy.argmin(fits)) if not fits.all() else len(fits))
        _draw_atlas(
            accumulated,
            width,
            points,
            lengths,
            starts,
            lower,
            by_width[first:last],
            int(sizes[last - 1, 0]),
            sizes[first:last, 1],
            closed,
            thickness,
            log_transmission,
        )
        first = last


def _draw_atlas(
    accumulated: ndarray,
    width: int,
    points: ndarray,
    lengths: ndarray,
    starts: ndarray,
    lower: ndarray,
    tiles: ndarray,
    atlas_width: int,
    tile_heights: ndarray,
    closed: bool,
    thickness: int,
    log_transmission: ndarray,
) -> None:
    tile_ends = numpy.cumsum(tile_heights)
    tile_tops = tile_ends - tile_heights
    atlas = numpy.zeros((int(tile_ends[-1]), atlas_width), dtype=numpy.uint8)
    # Move each polyline from its place in the region into its tile.
    shift = (
        numpy.stack([lower[tiles, 0], lower[tiles, 1] - tile_tops], axis=1)
        << SUBPIXEL_BITS
    )
    tile_lengths = lengths[tiles]
    # Index of each point of the tiles' polylines within points.
    tile_points = numpy.repeat(
        starts[tiles] - (numpy.cumsum(tile_lengths) - tile_lengths), tile_lengths
    )
    tile_points += numpy.arange(len(tile_points))
    moved = (points[tile_points] - numpy.repeat(shift, tile_lengths, axis=0)).astype(
        numpy.int32
    )
    cv2.polylines(
        atlas,
        split_polylines(moved, tile_lengths),
        isClosed=closed,
        color=COVERED_COLOR,
        thickness=thickness,
        lineType=cv2.LINE_AA,
        shift=SUBPIXEL_BITS,
    )
    rows, columns = numpy.nonzero(atlas)
    tile = numpy.repeat(numpy.arange(len(tiles)), tile_heights)[rows]
    x = lower[tiles[tile], 0] + columns
    y = lower[tiles[tile], 1] + rows - tile_tops[tile]
    accumulated += numpy.bincount(
        y * width + x,
        weights=log_transmission[atlas[rows, columns]],
        minlength=len(accumulated),
    ).astype(numpy.float32)


def _accumulate_one(
    accumulated: ndarray,
    points: ndarray,
    lower: ndarray,
    upper: ndarray,
    closed: bool,
    thickness: int,
    log_transmission: ndarray,
) -> None:
    height, width = accumulated.shape
    left, top = numpy.maximum(lower, 0).tolist()
    right, bottom = numpy.minimum(upper, (width, height)).tolist()
    origin = numpy.array([left, top], dtype=numpy.int64) << SUBPIXEL_BITS
    mask = numpy.zeros((bottom - top, right - left), dtype=numpy.uint8)
    cv2.polylines(
        mask,
        [(points - origin).astype(numpy.int32)],
        isClosed=closed,
        color=COVERED_COLOR,
        thickness=thickness,
        lineType=cv2.LINE_AA,
        shift=SUBPIXEL_BITS,
    )
    target = accumulated[top:bottom, left:right]
    cv2.add(target, cv2.LUT(mask, log_transmission), dst=target)
