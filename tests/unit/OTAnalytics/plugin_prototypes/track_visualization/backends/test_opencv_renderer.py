import numpy
import pytest
from numpy import ndarray
from PIL import Image
from polars import DataFrame

from OTAnalytics.plugin_prototypes.track_visualization.backends.opencv_renderer import (
    OpenCvRenderer,
    symbol_kernel,
)
from OTAnalytics.plugin_prototypes.track_visualization.backends.scene import (
    MarkerLayer,
    PolylineLayer,
    Scene,
    Symbol,
    Viewport,
)
from OTAnalytics.plugin_prototypes.track_visualization.backends.scene_builder import (
    BoundingBoxSceneBuilder,
    PointSceneBuilder,
    TrackGeometrySceneBuilder,
    TrackStartEndPointSceneBuilder,
)
from tests.unit.OTAnalytics.plugin_prototypes.track_visualization.backends.conftest import (  # noqa
    COLOR_PALETTE,
    IMAGE_HEIGHT,
    IMAGE_WIDTH,
)

RED = [255, 0, 0, 255]
GREEN = [0, 255, 0, 255]
HALF_BLUE = [0, 0, 255, 128]
TRANSPARENT = [0, 0, 0, 0]
COLORS = numpy.array([RED, GREEN, HALF_BLUE], dtype=numpy.uint8)
LABELS = ("red", "green", "blue")
WIDTH = 100
MOSTLY_COVERED = 200
HEIGHT = 80
MAX_ALPHA = 255
HALF_BLUE_CATEGORY = 2


def markers(
    xy: list[list[float]],
    categories: list[int],
    symbol: Symbol = Symbol.SQUARE,
    size: float = 5,
) -> Scene:
    return Scene(
        labels=LABELS,
        colors=COLORS,
        markers=(
            MarkerLayer(
                xy=numpy.array(xy, dtype=numpy.float32).reshape(-1, 2),
                categories=numpy.array(categories, dtype=numpy.int32),
                symbol=symbol,
                size=size,
            ),
        ),
    )


def polylines(
    xy: list[list[float]],
    starts: list[int],
    categories: list[int],
    closed: bool = False,
) -> Scene:
    return Scene(
        labels=LABELS,
        colors=COLORS,
        polylines=(
            PolylineLayer(
                xy=numpy.array(xy, dtype=numpy.float32),
                starts=numpy.array(starts, dtype=numpy.int64),
                categories=numpy.array(categories, dtype=numpy.int32),
                thickness=1,
                closed=closed,
            ),
        ),
    )


def render(scene: Scene, viewport: Viewport | None = None) -> ndarray:
    return OpenCvRenderer().render(
        scene, viewport or Viewport.full(WIDTH, HEIGHT), WIDTH, HEIGHT
    )


def covered(image: ndarray) -> ndarray:
    return image[..., 3] > 0


def over(alpha: int, times: int) -> int:
    """Alpha of the given number of marks of one alpha composed with source-over."""
    return round(MAX_ALPHA * (1 - (1 - alpha / MAX_ALPHA) ** times))


def assert_anti_aliased(pixel: ndarray, color: list[int]) -> None:
    """Anti-aliased lines cover pixels on the line almost, but not fully."""
    assert pixel[:3].tolist() == color[:3]
    assert pixel[3] > MOSTLY_COVERED


class TestOpenCvRenderer:
    def test_render_empty_scene_transparent(self) -> None:
        image = render(Scene())

        assert image.shape == (HEIGHT, WIDTH, 4)
        assert image.dtype == numpy.uint8
        assert not image.any()

    def test_render_random_walk_tracks(self, tracks: DataFrame) -> None:
        builders = [
            TrackGeometrySceneBuilder(alpha=0.5, thickness=1),
            TrackStartEndPointSceneBuilder(alpha=1, size=5),
            PointSceneBuilder(alpha=0.7, size=8, symbol=Symbol.CIRCLE),
            BoundingBoxSceneBuilder(alpha=0.7, thickness=2),
        ]
        for builder in builders:
            scene = builder.build(tracks, COLOR_PALETTE)

            image = OpenCvRenderer().render(
                scene,
                Viewport.full(IMAGE_WIDTH, IMAGE_HEIGHT),
                IMAGE_WIDTH,
                IMAGE_HEIGHT,
            )

            assert image.shape == (IMAGE_HEIGHT, IMAGE_WIDTH, 4)
            assert image.dtype == numpy.uint8
            assert covered(image).any()

    def test_render_marker_at_its_pixel(self) -> None:
        image = render(markers([[30, 20]], [0], Symbol.SQUARE, size=2))

        rows, columns = numpy.nonzero(covered(image))
        assert (rows.min(), rows.max(), columns.min(), columns.max()) == (
            19,
            21,
            29,
            31,
        )
        assert image[20, 30].tolist() == RED

    def test_render_with_viewport(self) -> None:
        """Zooming into the lower right quarter doubles the scale."""
        viewport = Viewport(x=50, y=40, width=50, height=40)

        image = render(markers([[60, 50]], [0], Symbol.SQUARE, size=2), viewport)

        assert numpy.argwhere(covered(image)).mean(axis=0).tolist() == [20, 20]

    def test_render_clips_markers_outside(self) -> None:
        image = render(
            markers(
                [[-1000, -1000], [WIDTH + 1000, 10], [10, HEIGHT + 1000]],
                [0, 0, 0],
            )
        )

        assert not image.any()

    def test_render_partly_visible_marker_at_border(self) -> None:
        image = render(markers([[-1, 10]], [0], Symbol.SQUARE, size=5))

        assert numpy.argwhere(covered(image)).tolist() == [
            [row, column] for row in range(8, 13) for column in range(2)
        ]

    def test_render_markers_of_used_categories_only(self) -> None:
        """Category 1 has no markers and must not show up."""
        image = render(markers([[10, 10], [50, 50]], [0, 2]))

        assert image[10, 10].tolist() == RED
        assert image[50, 50].tolist() == HALF_BLUE
        assert not (image[..., 1] == 255).any()

    @pytest.mark.parametrize("symbol", list(Symbol))
    def test_render_symbol_shape(self, symbol: Symbol) -> None:
        image = render(markers([[50, 40]], [0], symbol, size=10))

        radius = 5
        stamp = covered(image)[
            40 - radius : 40 + radius + 1, 50 - radius : 50 + radius + 1
        ]
        # cv2.dilate stamps the kernel mirrored at its center.
        expected = symbol_kernel(symbol, radius)[::-1, ::-1].astype(bool)
        assert stamp.tolist() == expected.tolist()
        assert covered(image).sum() == stamp.sum()

    def test_render_triangle_points_right(self) -> None:
        image = render(markers([[50, 40]], [0], Symbol.TRIANGLE_RIGHT, size=10))

        left_column = covered(image)[:, 45].sum()
        right_column = covered(image)[:, 55].sum()
        assert left_column > right_column

    def test_render_polyline(self) -> None:
        image = render(polylines([[10, 10], [90, 10]], [0], [1]))

        assert image[10, 10:91, 1].min() > 0
        assert covered(image)[30:].sum() == 0

    def test_render_polylines_skips_single_point_tracks(self) -> None:
        image = render(polylines([[50, 50], [10, 10], [90, 10]], [0, 1], [0, 1]))

        assert not covered(image)[45:56, 45:56].any()
        assert_anti_aliased(image[10, 50], GREEN)

    def test_render_polylines_in_category_order(self) -> None:
        """Tracks of a later category lie on top, whatever the order of the tracks."""
        image = render(
            polylines(
                [[10, 40], [90, 40], [50, 10], [50, 70], [10, 20], [90, 20]],
                [0, 2, 4],
                [1, 0, 1],
            )
        )

        crossing_green, crossing_red = image[40, 50, 1], image[40, 50, 0]
        assert crossing_green > MOSTLY_COVERED > crossing_red
        assert image[20, 50, 1] > MOSTLY_COVERED > image[20, 50, 0]
        assert_anti_aliased(image[60, 50], RED)

    def test_render_closed_polyline(self) -> None:
        image = render(
            polylines([[10, 10], [50, 10], [50, 50], [10, 50]], [0], [0], closed=True)
        )

        assert_anti_aliased(image[30, 10], RED)
        assert not covered(image)[30, 30]

    def test_render_clips_polylines_outside(self) -> None:
        image = render(polylines([[-500, -500], [-400, -500]], [0], [0]))

        assert not image.any()

    def test_render_semi_transparent_color(self) -> None:
        image = render(markers([[10, 10]], [2]))

        assert image[10, 10].tolist() == HALF_BLUE

    @pytest.mark.parametrize("symbol", list(Symbol))
    def test_render_coincident_markers_of_one_category_with_source_over(
        self, symbol: Symbol
    ) -> None:
        single = render(markers([[50, 40]], [HALF_BLUE_CATEGORY], symbol, size=10))
        double = render(
            markers([[50, 40], [50, 40]], [HALF_BLUE_CATEGORY] * 2, symbol, size=10)
        )

        assert single[40, 50].tolist() == HALF_BLUE
        assert double[40, 50].tolist() == [*HALF_BLUE[:3], over(HALF_BLUE[3], 2)]
        assert (covered(double) == covered(single)).all()

    def test_render_overlapping_markers_of_one_category_with_source_over(
        self,
    ) -> None:
        image = render(markers([[10, 10], [12, 10]], [HALF_BLUE_CATEGORY] * 2, size=5))

        assert image[10, 9, 3] == HALF_BLUE[3]
        assert image[10, 11, 3] == over(HALF_BLUE[3], 2)
        assert image[10, 13, 3] == HALF_BLUE[3]

    def test_render_overlapping_polylines_of_one_category_with_source_over(
        self,
    ) -> None:
        line: list[list[float]] = [[10, 10], [90, 10]]
        single = render(polylines(line, [0], [HALF_BLUE_CATEGORY]))
        double = render(polylines(line + line, [0, 2], [HALF_BLUE_CATEGORY] * 2))

        single_alpha = int(single[10, 50, 3])
        assert single_alpha > 0
        assert double[10, 50, :3].tolist() == HALF_BLUE[:3]
        assert abs(int(double[10, 50, 3]) - over(single_alpha, 2)) <= 1

    def test_render_crossing_polylines_of_one_category_with_source_over(
        self,
    ) -> None:
        image = render(
            polylines(
                [[10, 40], [90, 40], [50, 5], [50, 75]],
                [0, 2],
                [HALF_BLUE_CATEGORY] * 2,
            )
        )

        crossing_alpha = int(image[40, 50, 3])
        assert crossing_alpha > image[40, 20, 3]
        assert abs(crossing_alpha - over(int(image[40, 20, 3]), 2)) <= 1

    def test_render_polyline_overlapping_itself_not_like_two_tracks(self) -> None:
        """A track is one stroke, like a matplotlib path, not one stroke per pass."""
        line: list[list[float]] = [[10, 10], [90, 10]]
        back_and_forth = render(polylines([*line, [10, 10]], [0], [HALF_BLUE_CATEGORY]))
        two_tracks = render(polylines(line + line, [0, 2], [HALF_BLUE_CATEGORY] * 2))

        assert back_and_forth[10, 50, 3] < two_tracks[10, 50, 3]

    def test_background_unchanged_where_nothing_is_drawn(self) -> None:
        rng = numpy.random.default_rng(0)
        background = rng.integers(0, 256, (HEIGHT, WIDTH, 3), dtype=numpy.uint8)
        overlay = render(polylines([[10, 10], [90, 70]], [0], [0]))

        composed = numpy.asarray(
            Image.alpha_composite(
                Image.fromarray(background).convert("RGBA"),
                Image.fromarray(overlay, mode="RGBA"),
            )
        )

        untouched = ~covered(overlay)
        assert untouched.sum() > 0
        assert (composed[untouched][:, :3] == background[untouched]).all()
        assert (composed[~untouched][:, :3] != background[~untouched]).any()
