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


"""Smallest transmission kept when accumulating marks. Fully opaque marks would
otherwise yield log(0). Anything below half a uint8 step renders fully opaque."""
MIN_TRANSMISSION = 1 / (2 * MAX_VALUE * MAX_VALUE)


def opaque(color: ndarray) -> ndarray:
    """The given uint8 RGBA color without transparency."""
    result = color.copy()
    result[ALPHA] = MAX_VALUE
    return result


def log_transmission_table(color: ndarray) -> ndarray:
    """Logarithm of the light a mark of the color lets through, per coverage value.

    Composing marks of one color with the "over" operator multiplies the light
    their coverage lets through. Summing these logarithms accumulates the marks.

    Args:
        color (ndarray): uint8 RGBA color; its alpha scales the coverage.

    Returns:
        ndarray: float32 table of 256 values, indexed by uint8 coverage.
    """
    alpha = numpy.arange(256, dtype=numpy.float64) * (
        float(color[ALPHA]) / (MAX_VALUE * MAX_VALUE)
    )
    return numpy.log(numpy.maximum(1 - alpha, MIN_TRANSMISSION)).astype(numpy.float32)


def accumulated_coverage(log_transmission: ndarray) -> ndarray:
    """uint8 coverage of marks whose log transmissions were summed up.

    Paint it with the opaque color of the marks.
    """
    return numpy.rint(MAX_VALUE * (1 - numpy.exp(log_transmission))).astype(numpy.uint8)


def repeated_coverage(counts: ndarray, color: ndarray) -> ndarray:
    """uint8 coverage of the given number of fully covering marks per pixel.

    Paint it with the opaque color of the marks.

    Args:
        counts (ndarray): number of marks covering each pixel.
        color (ndarray): uint8 RGBA color; its alpha is the alpha of one mark.
    """
    transmission = 1 - float(color[ALPHA]) / MAX_VALUE
    return numpy.rint(MAX_VALUE * (1 - transmission**counts)).astype(numpy.uint8)
