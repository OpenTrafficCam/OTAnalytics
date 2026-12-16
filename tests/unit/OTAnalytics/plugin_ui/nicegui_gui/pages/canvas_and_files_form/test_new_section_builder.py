from OTAnalytics.plugin_ui.nicegui_gui.pages.canvas_and_files_form.new_section_builder import (  # noqa
    NewSectionBuilder,
)


class TestNewSectionBuilder:
    def test_adds_rounded_points(self) -> None:
        builder = NewSectionBuilder()
        builder.start(is_area=False)

        builder.add_point(1.4, 2.6)
        builder.add_point(10, 20)

        assert builder.coordinates() == [(1, 3), (10, 20)]
        assert builder.anchor() == (10, 20)
        assert builder.points[1].id == "new_point-1"

    def test_area_needs_three_points(self) -> None:
        builder = NewSectionBuilder()
        builder.start(is_area=True)
        builder.add_point(0, 0)
        builder.add_point(10, 0)

        assert not builder.has_enough_points()
        builder.add_point(10, 10)
        assert builder.has_enough_points()

    def test_reset_ends_the_builder(self) -> None:
        builder = NewSectionBuilder()
        builder.start(is_area=False)
        builder.add_point(0, 0)
        builder.preview_point = (5, 5)

        builder.reset()

        assert not builder.active
        assert builder.points == []
        assert builder.preview_point is None
        assert builder.anchor() is None
