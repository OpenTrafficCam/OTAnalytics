import base64
import io

import numpy
import pytest
from PIL import Image

from OTAnalytics.plugin_ui.nicegui_gui.nicegui.image_encoding import (
    JPEG_DATA_URL_PREFIX,
    to_data_url,
)
from OTAnalytics.plugin_ui.nicegui_gui.nicegui.theme.color import OTC_GREEN

WIDTH = 64
HEIGHT = 48
"""JPEG is lossy. Smooth gradients survive it with small deviations only."""
JPEG_TOLERANCE = 8
LINE_ROW = HEIGHT // 2
RED = (255, 0, 0)
GRAY = (128, 128, 128)


def gradient(mode: str) -> Image.Image:
    x = numpy.linspace(0, 255, WIDTH, dtype=numpy.uint8)
    y = numpy.linspace(0, 255, HEIGHT, dtype=numpy.uint8)
    red = numpy.broadcast_to(x, (HEIGHT, WIDTH))
    green = numpy.broadcast_to(y[:, None], (HEIGHT, WIDTH))
    blue = numpy.full((HEIGHT, WIDTH), 128, numpy.uint8)
    alpha = numpy.full((HEIGHT, WIDTH), 255, numpy.uint8)
    rgba = numpy.stack([red, green, blue, alpha], axis=2)
    return Image.fromarray(numpy.ascontiguousarray(rgba), "RGBA").convert(mode)


def decode(data_url: str) -> Image.Image:
    _, encoded = data_url.split(",", 1)
    return Image.open(io.BytesIO(base64.b64decode(encoded)))


class TestToDataUrl:
    @pytest.mark.parametrize("mode", ["RGBA", "RGB"])
    def test_opaque_image_as_jpeg(self, mode: str) -> None:
        image = gradient(mode)

        data_url = to_data_url(image)

        assert data_url.startswith(JPEG_DATA_URL_PREFIX)
        decoded = decode(data_url)
        assert decoded.format == "JPEG"
        assert decoded.size == (WIDTH, HEIGHT)
        difference = numpy.abs(
            numpy.asarray(decoded.convert("RGB"), dtype=int)
            - numpy.asarray(image.convert("RGB"), dtype=int)
        )
        assert difference.max() <= JPEG_TOLERANCE

    def test_transparent_image_as_otc_green_jpeg(self) -> None:
        """JPEG has no alpha channel, transparent pixels show the OTC green."""
        image = Image.new("RGBA", (WIDTH, HEIGHT), (255, 0, 0, 0))

        data_url = to_data_url(image)

        assert data_url.startswith(JPEG_DATA_URL_PREFIX)
        decoded = numpy.asarray(decode(data_url).convert("RGB"), dtype=int)
        assert numpy.abs(decoded - otc_green()).max() <= JPEG_TOLERANCE

    def test_translucent_image_blended_over_otc_green(self) -> None:
        white = numpy.array([255, 255, 255])
        image = Image.new("RGBA", (WIDTH, HEIGHT), (255, 255, 255, 128))

        data_url = to_data_url(image)

        decoded = numpy.asarray(decode(data_url).convert("RGB"), dtype=int)
        expected = (white * 128 + otc_green() * 127) / 255
        assert numpy.abs(decoded - expected).max() <= JPEG_TOLERANCE

    def test_thin_colored_line_keeps_its_color(self) -> None:
        """Thin track lines must neither change their color nor bleed into the
        background, which chroma subsampling would cause."""
        pixels = numpy.full((HEIGHT, WIDTH, 3), GRAY, numpy.uint8)
        pixels[LINE_ROW, :] = RED

        decoded = numpy.asarray(
            decode(to_data_url(Image.fromarray(pixels))).convert("RGB"), dtype=int
        )

        columns = slice(JPEG_TOLERANCE, WIDTH - JPEG_TOLERANCE)
        line = decoded[LINE_ROW, columns]
        neighbors = decoded[[LINE_ROW - 1, LINE_ROW + 1], columns]
        assert numpy.abs(line - RED).max() <= JPEG_TOLERANCE
        assert numpy.abs(neighbors - GRAY).max() <= JPEG_TOLERANCE

    def test_full_chroma_resolution(self) -> None:
        decoded = decode(to_data_url(gradient("RGB")))

        # JpegImageFile.layer holds the sampling factors of each color component.
        sampling = [
            (horizontal, vertical)
            for _, horizontal, vertical, _ in getattr(decoded, "layer")
        ]
        assert sampling == [(1, 1)] * 3


def otc_green() -> numpy.ndarray:
    return numpy.array([int(OTC_GREEN[index : index + 2], 16) for index in (1, 3, 5)])
