from OTAnalytics.plugin_ui.nicegui_gui.pages.canvas_and_files_form.geometry_editor import (  # noqa
    SHIFT_RING_IDLE_SECONDS,
    GeometryEditor,
)

LINE = [(10, 20), (110, 20), (210, 20)]


class Clock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


def create_editor(clock: Clock | None = None) -> GeometryEditor:
    editor = GeometryEditor(clock=clock or Clock())
    editor.start(LINE, is_area=False)
    return editor


def pick_up_with_ring(editor: GeometryEditor, clock: Clock, index: int) -> None:
    point = editor.temporary[index]
    editor.press(point, knob=index)
    editor.release(point)
    clock.now += 2 * SHIFT_RING_IDLE_SECONDS
    assert editor.show_shift_ring_when_still()


class TestGeometryEditor:
    def test_start_opens_an_area(self) -> None:
        editor = GeometryEditor()

        editor.start([(0, 0), (10, 0), (10, 10), (0, 0)], is_area=True)

        assert editor.coordinates == [(0, 0), (10, 0), (10, 10)]

    def test_drag_moves_and_commits_a_knob(self) -> None:
        editor = create_editor()

        assert editor.press((110, 20), knob=1)
        assert editor.move((120, 50))
        assert editor.release((121, 51))

        assert editor.coordinates == [(10, 20), (121, 51), (210, 20)]
        assert editor.selected is None
        assert editor.anchor() == (121, 51)

    def test_hover_reports_changes_only(self) -> None:
        editor = create_editor()

        assert editor.move((112, 22))
        assert editor.hovered == 1
        assert not editor.move((111, 21))

    def test_reported_half_previews_the_shift(self) -> None:
        clock = Clock()
        editor = create_editor(clock)
        pick_up_with_ring(editor, clock, 1)

        assert editor.move((155, 20), shift_half=True)

        assert editor.temporary[1] == (110, 20)
        assert editor.shift_partner_index() == 2
        assert editor.shift_preview() == [(10, 20), (210, 20), (110, 20)]

    def test_position_on_the_ring_without_reported_half_previews_nothing(
        self,
    ) -> None:
        clock = Clock()
        editor = create_editor(clock)
        pick_up_with_ring(editor, clock, 1)
        editor.move((135, 20), shift_half=True)

        assert editor.move((135, 20))

        assert editor.temporary[1] == (110, 20)
        assert editor.shift_hovered_forward is None

    def test_unavailable_half_is_ignored(self) -> None:
        clock = Clock()
        editor = create_editor(clock)
        pick_up_with_ring(editor, clock, 2)

        assert editor.available_shift_half(True) is None
        assert editor.available_shift_half(False) is False

    def test_press_on_reported_half_shifts_the_knob(self) -> None:
        clock = Clock()
        editor = create_editor(clock)
        pick_up_with_ring(editor, clock, 1)

        assert editor.press((155, 20), shift_half=True)

        assert editor.temporary == [(10, 20), (210, 20), (110, 20)]
        assert editor.selected == 2

    def test_cancelled_release_elsewhere_reverts_the_knob(self) -> None:
        editor = create_editor()
        editor.press((110, 20), knob=1)
        editor.move((150, 80))

        assert editor.release_elsewhere(cancelled=True)

        assert editor.temporary == LINE
        assert editor.selected is None

    def test_insert_at_midpoint_picks_up_the_new_knob(self) -> None:
        editor = create_editor()

        assert editor.press((60, 20), segment=0)

        assert editor.temporary == [(10, 20), (60, 20), (110, 20), (210, 20)]
        assert editor.selected == 1
        assert editor.dragging
