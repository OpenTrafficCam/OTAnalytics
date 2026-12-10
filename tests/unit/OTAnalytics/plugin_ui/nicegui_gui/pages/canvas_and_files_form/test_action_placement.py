from OTAnalytics.plugin_ui.nicegui_gui.pages.canvas_and_files_form.action_placement import (  # noqa
    ACTION_PILL_OFFSET_X,
    ACTION_PILL_OFFSET_Y,
    ActionPillPlacement,
)

IMAGE = (640, 480)
ANCHOR = (300, 200)


def placement(scale: float = 1.0) -> ActionPillPlacement:
    return ActionPillPlacement(IMAGE, scale)


class TestActionPillPlacement:
    def test_prefers_below_the_anchor(self) -> None:
        assert placement().center(ANCHOR, []) == (300, 200 + ACTION_PILL_OFFSET_Y)

    def test_tries_above_right_and_left_in_order(self) -> None:
        below, above, right, left = placement().candidates(ANCHOR)

        assert above == (300, 200 - ACTION_PILL_OFFSET_Y)
        assert right == (300 + ACTION_PILL_OFFSET_X, 200)
        assert left == (300 - ACTION_PILL_OFFSET_X, 200)
        assert placement().center(ANCHOR, [(below, 14)]) == above

    def test_none_if_every_candidate_covers_an_obstacle(self) -> None:
        obstacles = [(center, 14) for center in placement().candidates(ANCHOR)]

        assert placement().center(ANCHOR, obstacles) is None

    def test_none_if_the_pill_does_not_fit(self) -> None:
        assert ActionPillPlacement((60, 30)).center(ANCHOR, []) is None

    def test_offsets_grow_with_the_scale(self) -> None:
        assert placement(scale=2).center(ANCHOR, []) == (
            300,
            200 + 2 * ACTION_PILL_OFFSET_Y,
        )

    def test_stays_inside_the_image(self) -> None:
        center = placement().center((635, 475), [])

        assert center is not None
        x, y = center
        assert x < 635
        assert y < 475

    def test_without_anchor_it_is_at_the_top_center(self) -> None:
        assert placement().center(None, []) == (320, 32)
