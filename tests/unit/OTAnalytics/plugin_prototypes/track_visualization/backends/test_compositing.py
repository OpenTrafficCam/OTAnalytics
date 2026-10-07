import numpy
from numpy import ndarray

from OTAnalytics.plugin_prototypes.track_visualization.backends.compositing import (
    PremultipliedCanvas,
)

RED = numpy.array([255, 0, 0, 255], dtype=numpy.uint8)
HALF_GREEN = numpy.array([0, 255, 0, 128], dtype=numpy.uint8)
THIRD_BLUE = numpy.array([0, 0, 255, 85], dtype=numpy.uint8)
WIDTH = 40
HEIGHT = 30
ROUNDING_TOLERANCE = 1


def exact_over(coverages: list[ndarray], colors: list[ndarray]) -> ndarray:
    """Compose colored coverages with the "over" operator in float64."""
    premultiplied = numpy.zeros((HEIGHT, WIDTH, 4))
    for coverage, color in zip(coverages, colors):
        alpha = (coverage / 255 * color[3] / 255)[..., None]
        source = numpy.concatenate([color[:3] / 255 * alpha, alpha], axis=2)
        premultiplied = source + premultiplied * (1 - alpha)
    alpha = premultiplied[..., 3:]
    safe_alpha = numpy.where(alpha > 0, alpha, 1)
    straight = numpy.concatenate([premultiplied[..., :3] / safe_alpha, alpha], axis=2)
    return numpy.rint(straight * 255).astype(numpy.uint8)


def random_coverage(seed: int, shape: tuple[int, int] = (HEIGHT, WIDTH)) -> ndarray:
    """Anti-aliasing like coverage: mostly empty, some partly and fully covered."""
    rng = numpy.random.default_rng(seed)
    coverage = rng.integers(0, 256, shape, dtype=numpy.uint8)
    coverage[rng.random(shape) < 0.5] = 0
    return coverage


def assert_close(actual: ndarray, expected: ndarray) -> None:
    difference = numpy.abs(actual.astype(int) - expected.astype(int))
    assert difference.max() <= ROUNDING_TOLERANCE


class TestPremultipliedCanvas:
    def test_empty_canvas_is_transparent(self) -> None:
        image = PremultipliedCanvas(WIDTH, HEIGHT).to_image()

        assert image.shape == (HEIGHT, WIDTH, 4)
        assert image.dtype == numpy.uint8
        assert not image.any()

    def test_single_color_keeps_color_and_scales_alpha(self) -> None:
        canvas = PremultipliedCanvas(WIDTH, HEIGHT)
        coverage = numpy.zeros((HEIGHT, WIDTH), numpy.uint8)
        coverage[5, 7] = 255
        coverage[6, 7] = 128

        canvas.paint(coverage, 0, 0, HALF_GREEN)
        image = canvas.to_image()

        assert image[5, 7].tolist() == HALF_GREEN.tolist()
        assert image[6, 7].tolist() == [0, 255, 0, 64]
        assert image[..., 3].astype(bool).sum() == 2

    def test_overlapping_colors_equal_exact_over_operator(self) -> None:
        colors = [RED, HALF_GREEN, THIRD_BLUE]
        coverages = [random_coverage(seed) for seed in range(len(colors))]
        canvas = PremultipliedCanvas(WIDTH, HEIGHT)

        for coverage, color in zip(coverages, colors):
            canvas.paint(coverage, 0, 0, color)

        assert_close(canvas.to_image(), exact_over(coverages, colors))

    def test_paint_region_at_offset_clipped_to_canvas(self) -> None:
        coverage = numpy.full((10, 10), 255, numpy.uint8)
        canvas = PremultipliedCanvas(WIDTH, HEIGHT)

        canvas.paint(coverage, WIDTH - 4, -3, RED)
        image = canvas.to_image()

        covered_rows, covered_columns = numpy.nonzero(image[..., 3])
        assert covered_rows.min() == 0
        assert covered_rows.max() == 6
        assert covered_columns.min() == WIDTH - 4
        assert covered_columns.max() == WIDTH - 1

    def test_paint_region_fully_outside_is_ignored(self) -> None:
        canvas = PremultipliedCanvas(WIDTH, HEIGHT)

        canvas.paint(numpy.full((5, 5), 255, numpy.uint8), WIDTH + 1, 0, RED)

        assert not canvas.to_image().any()
