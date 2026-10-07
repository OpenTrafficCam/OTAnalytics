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
        mask_height, mask_width = coverage.shape
        x0, y0 = max(left, 0), max(top, 0)
        x1 = min(left + mask_width, self._width)
        y1 = min(top + mask_height, self._height)
        if x1 <= x0 or y1 <= y0:
            return
        visible = coverage[y0 - top : y1 - top, x0 - left : x1 - left]
        rows, columns = numpy.nonzero(visible)
        if len(rows) == 0:
            return
        indices = (rows + y0) * self._width + (columns + x0)
        alpha = visible[rows, columns].astype(numpy.float32) * numpy.float32(
            float(color[ALPHA]) / (MAX_VALUE * MAX_VALUE)
        )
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
