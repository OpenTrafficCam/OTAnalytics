import base64
import io

from PIL import Image

from OTAnalytics.plugin_ui.nicegui_gui.nicegui.theme.color import OTC_GREEN

JPEG_FORMAT = "JPEG"
JPEG_DATA_URL_PREFIX = "data:image/jpeg;base64,"
"""Quality of the JPEG encoded canvas. Keeps thin anti-aliased track lines crisp,
while the encoded frame is about a fifth of the PNG."""
JPEG_QUALITY = 90
"""Chroma subsampling 4:4:4, i.e. none. Pillow subsamples the colors by two in both
directions by default, which turns one pixel wide colored track lines and bounding
boxes into a different color bleeding into their neighbors."""
JPEG_FULL_CHROMA = 0
RGB = "RGB"
RGBA = "RGBA"
ALPHA = "A"
OPAQUE = 255
"""Shown where an image is transparent, as JPEG has no alpha channel."""
BACKGROUND_COLOR = OTC_GREEN


def to_data_url(image: Image.Image) -> str:
    """Encode an image as JPEG data URL to be sent to the browser.

    JPEG encodes about 20 times faster than PNG and is about a fifth of its size.
    JPEG has no alpha channel, therefore transparent parts of the image are
    composed over the OTC green. The colors are kept in full resolution, so that
    thin colored lines keep their color.

    Args:
        image (Image.Image): image to encode.

    Returns:
        str: the encoded image as data URL.
    """
    buffer = io.BytesIO()
    _on_background(image).save(
        buffer, JPEG_FORMAT, quality=JPEG_QUALITY, subsampling=JPEG_FULL_CHROMA
    )
    return JPEG_DATA_URL_PREFIX + base64.b64encode(buffer.getvalue()).decode()


def _on_background(image: Image.Image) -> Image.Image:
    if ALPHA not in image.getbands():
        return image.convert(RGB)
    rgba = image.convert(RGBA)
    minimum, _ = rgba.getchannel(ALPHA).getextrema()
    if minimum == OPAQUE:
        return rgba.convert(RGB)
    background = Image.new(RGBA, rgba.size, BACKGROUND_COLOR)
    return Image.alpha_composite(background, rgba).convert(RGB)
