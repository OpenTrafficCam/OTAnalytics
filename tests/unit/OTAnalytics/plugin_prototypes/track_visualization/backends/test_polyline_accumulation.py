import cv2
import numpy
import pytest
from numpy import ndarray

from OTAnalytics.plugin_prototypes.track_visualization.backends import (
    polyline_accumulation,
)
from OTAnalytics.plugin_prototypes.track_visualization.backends.compositing import (
    log_transmission_table,
)
from OTAnalytics.plugin_prototypes.track_visualization.backends.polyline_accumulation import (  # noqa
    SUBPIXEL_BITS,
    accumulate_polylines,
)

WIDTH = 120
HEIGHT = 90
HALF_RED = numpy.array([255, 0, 0, 128], dtype=numpy.uint8)
SMALL_ATLAS = 2_000


def random_polylines(
    count: int, seed: int, closed_boxes: bool
) -> tuple[ndarray, ndarray]:
    """Short random polylines, some of them partly outside of the region."""
    rng = numpy.random.default_rng(seed)
    lengths = (
        numpy.full(count, 4)
        if closed_boxes
        else rng.integers(2, 12, count).astype(numpy.int64)
    )
    starts = rng.uniform((-20, -20), (WIDTH + 20, HEIGHT + 20), (count, 1, 2))
    points = [
        start + numpy.cumsum(rng.normal(0, 6, (length, 2)), axis=0)
        for start, length in zip(starts, lengths)
    ]
    fixed = numpy.rint(numpy.concatenate(points) * (1 << SUBPIXEL_BITS))
    return fixed.astype(numpy.int64), lengths


def expected(
    points: ndarray, lengths: ndarray, closed: bool, thickness: int
) -> ndarray:
    """Reference: draw every polyline into a mask of its own."""
    table = log_transmission_table(HALF_RED)
    result = numpy.zeros((HEIGHT, WIDTH), dtype=numpy.float32)
    for line in numpy.split(points, numpy.cumsum(lengths)[:-1]):
        mask = numpy.zeros((HEIGHT, WIDTH), dtype=numpy.uint8)
        cv2.polylines(
            mask,
            [line.astype(numpy.int32)],
            isClosed=closed,
            color=(255,),
            thickness=thickness,
            lineType=cv2.LINE_AA,
            shift=SUBPIXEL_BITS,
        )
        result += table[mask]
    return result


@pytest.mark.parametrize("closed", [False, True])
@pytest.mark.parametrize("thickness", [1, 3])
@pytest.mark.parametrize("atlas_pixels", [SMALL_ATLAS, 1 << 22])
def test_accumulate_like_drawing_each_polyline_on_its_own(
    closed: bool, thickness: int, atlas_pixels: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(polyline_accumulation, "ATLAS_PIXELS", atlas_pixels)
    points, lengths = random_polylines(60, seed=thickness, closed_boxes=closed)

    actual = accumulate_polylines(
        points,
        lengths,
        (HEIGHT, WIDTH),
        closed,
        thickness,
        log_transmission_table(HALF_RED),
    )

    numpy.testing.assert_allclose(
        actual, expected(points, lengths, closed, thickness), atol=1e-4
    )


def test_accumulate_nothing() -> None:
    actual = accumulate_polylines(
        numpy.empty((0, 2), dtype=numpy.int64),
        numpy.empty(0, dtype=numpy.int64),
        (HEIGHT, WIDTH),
        False,
        1,
        log_transmission_table(HALF_RED),
    )

    assert actual.shape == (HEIGHT, WIDTH)
    assert not actual.any()
