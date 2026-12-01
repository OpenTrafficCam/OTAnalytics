import numpy
from numpy import ndarray

MAX_VALUE = 255.0
RGB = slice(0, 3)
ALPHA = 3


class PremultipliedCanvas:
    """Accumulates colored coverage masks with the "over" operator.

    Uses straight alpha at its interface, like PIL.Image.alpha_composite, but keeps
    premultiplied float32 colors, so painting a mask touches only its covered pixels
    and needs no division. Rounding to uint8 happens once in `to_image`.

    Args:
        width (int): width of the canvas in pixels.
        height (int): height of the canvas in pixels.
    """

    def __init__(self, width: int, height: int) -> None:
        self._width = width
        self._height = height
        # Flat pixels with premultiplied red, green and blue and alpha in [0, 1].
        # Alpha is kept separately, so that finding covered pixels is fast.
        self._rgb = numpy.zeros((height * width, 3), dtype=numpy.float32)
        self._alpha = numpy.zeros(height * width, dtype=numpy.float32)

    def paint(self, coverage: ndarray, left: int, top: int, color: ndarray) -> None:
        """Paint a color wherever the coverage mask is set.

        Parts of the mask outside of the canvas are ignored.

        Args:
            coverage (ndarray): uint8 mask of shape (h, w) whose upper left corner
                lies at (left, top); 255 means fully covered, values in between
                come from anti-aliasing.
            left (int): column of the canvas the mask starts at.
            top (int): row of the canvas the mask starts at.
            color (ndarray): uint8 RGBA color; its alpha scales the coverage.
        """
        visible, x0, y0 = self._visible(coverage, left, top)
        rows, columns = numpy.nonzero(visible)
        if len(rows) == 0:
            return
        alpha = visible[rows, columns].astype(numpy.float32) * numpy.float32(
            float(color[ALPHA]) / (MAX_VALUE * MAX_VALUE)
        )
        self._compose((rows + y0) * self._width + (columns + x0), alpha, color)

    def paint_alpha(self, alpha: ndarray, left: int, top: int, color: ndarray) -> None:
        """Paint a color with the given alpha per pixel.

        Parts of the alpha mask outside of the canvas are ignored.

        Args:
            alpha (ndarray): float32 alpha in [0, 1] of shape (h, w) whose upper
                left corner lies at (left, top). It replaces the alpha of the color.
            left (int): column of the canvas the mask starts at.
            top (int): row of the canvas the mask starts at.
            color (ndarray): uint8 RGBA color; its alpha is ignored.
        """
        visible, x0, y0 = self._visible(alpha, left, top)
        rows, columns = numpy.nonzero(visible)
        if len(rows) == 0:
            return
        self._compose(
            (rows + y0) * self._width + (columns + x0),
            visible[rows, columns].astype(numpy.float32),
            color,
        )

    def _visible(self, mask: ndarray, left: int, top: int) -> tuple[ndarray, int, int]:
        """Part of the mask within the canvas and its upper left canvas pixel."""
        mask_height, mask_width = mask.shape
        x0, y0 = max(left, 0), max(top, 0)
        x1 = max(min(left + mask_width, self._width), x0)
        y1 = max(min(top + mask_height, self._height), y0)
        return mask[y0 - top : y1 - top, x0 - left : x1 - left], x0, y0

    def _compose(self, indices: ndarray, alpha: ndarray, color: ndarray) -> None:
        transmission = 1 - alpha
        rgb = color[RGB].astype(numpy.float32) / numpy.float32(MAX_VALUE)
        self._rgb[indices] = (
            rgb * alpha[:, None] + self._rgb[indices] * transmission[:, None]
        )
        self._alpha[indices] = alpha + self._alpha[indices] * transmission

    def to_image(self) -> ndarray:
        """Convert the canvas into a uint8 RGBA image with straight alpha."""
        image = numpy.zeros((self._height * self._width, 4), dtype=numpy.uint8)
        indices = numpy.flatnonzero(self._alpha)
        alpha = self._alpha[indices]
        image[indices, RGB] = numpy.clip(
            numpy.rint(self._rgb[indices] / alpha[:, None] * MAX_VALUE), 0, MAX_VALUE
        )
        image[indices, ALPHA] = numpy.rint(alpha * MAX_VALUE)
        return image.reshape(self._height, self._width, 4)


"""Smallest transmission kept when accumulating marks. Fully opaque marks would
otherwise yield log(0). Anything below half a uint8 step renders fully opaque."""
MIN_TRANSMISSION = 1 / (2 * MAX_VALUE * MAX_VALUE)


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


def accumulated_alpha(log_transmission: ndarray) -> ndarray:
    """float32 alpha of marks whose log transmissions were summed up."""
    return (1 - numpy.exp(log_transmission)).astype(numpy.float32)


def repeated_alpha(counts: ndarray, color: ndarray) -> ndarray:
    """float32 alpha of the given number of fully covering marks per pixel.

    Args:
        counts (ndarray): number of marks covering each pixel.
        color (ndarray): uint8 RGBA color; its alpha is the alpha of one mark.
    """
    transmission = 1 - float(color[ALPHA]) / MAX_VALUE
    return (1 - numpy.float32(transmission) ** counts).astype(numpy.float32)
