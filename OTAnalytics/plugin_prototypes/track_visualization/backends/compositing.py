import numpy
from numpy import ndarray

MAX_VALUE = 255.0
RGB = slice(0, 3)
ALPHA = 3


def paint(image: ndarray, coverage: ndarray, color: ndarray) -> None:
    """Paint a color over an RGBA image wherever the coverage mask is set.

    Uses the "over" operator with straight alpha, like PIL.Image.alpha_composite,
    and touches only covered pixels.

    Args:
        image (ndarray): uint8 RGBA image of shape (h, w, 4), modified in place.
        coverage (ndarray): uint8 mask of shape (h, w); 255 means fully covered,
            values in between come from anti-aliasing.
        color (ndarray): uint8 RGBA color; its alpha scales the coverage.
    """
    rows, columns = numpy.nonzero(coverage)
    if len(rows) == 0:
        return
    source_alpha = (
        coverage[rows, columns].astype(numpy.float32)
        * (float(color[ALPHA]) / MAX_VALUE)
        / MAX_VALUE
    )[:, None]
    target = image[rows, columns].astype(numpy.float32)
    target_alpha = target[:, ALPHA : ALPHA + 1] / MAX_VALUE
    result_alpha = source_alpha + target_alpha * (1 - source_alpha)
    safe_alpha = numpy.where(result_alpha == 0, 1, result_alpha)
    result_rgb = (
        color[RGB].astype(numpy.float32) * source_alpha
        + target[:, RGB] * target_alpha * (1 - source_alpha)
    ) / safe_alpha
    result = numpy.concatenate([result_rgb, result_alpha * MAX_VALUE], axis=1)
    image[rows, columns] = numpy.clip(numpy.round(result), 0, MAX_VALUE).astype(
        numpy.uint8
    )
