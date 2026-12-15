from OTAnalytics.plugin_ui.nicegui_gui.nicegui.svg.primitives import dot
from OTAnalytics.plugin_ui.nicegui_gui.nicegui.svg.section import SectionShape
from OTAnalytics.plugin_ui.nicegui_gui.nicegui.svg.section_resources import (
    SectionResource,
)
from OTAnalytics.plugin_ui.nicegui_gui.nicegui.svg.text import Text, Viewport


class TestText:
    def test_chip(self) -> None:
        svg = Text(x=5, y=30, text="North").to_svg()

        assert svg == (
            '<g transform="translate(5 30)"><g class="ota-scaled ota-chip">'
            '<g transform="translate(8 -30)">'
            '<rect width="51" height="22" rx="6"></rect>'
            '<text x="8" y="15">North</text></g></g></g>'
        )

    def test_chip_escapes_name(self) -> None:
        svg = Text(x=0, y=0, text="<b>&").to_svg()

        assert "&lt;b&gt;&amp;" in svg
        assert "<b>" not in svg
        assert 'width="44"' in svg

    def test_chip_stays_above_and_right_inside_the_viewport(self) -> None:
        text = Text(x=100, y=100, text="North")

        assert text.offset(Viewport(640, 480, 1)) == (8, -30)

    def test_chip_moves_below_a_point_near_the_top(self) -> None:
        """Above, the text would be outside of the svg."""
        text = Text(x=100, y=12, text="North")

        assert text.offset(Viewport(640, 480, 1)) == (8, 8)

    def test_chip_moves_left_of_a_point_near_the_right_edge(self) -> None:
        text = Text(x=620, y=100, text="North")

        assert text.offset(Viewport(640, 480, 1)) == (-59, -30)

    def test_chip_offset_is_in_screen_pixels(self) -> None:
        """At 2 image pixels per screen pixel, 30 screen pixels above is 60."""
        text = Text(x=100, y=50, text="North")

        assert text.offset(Viewport(640, 480, 2)) == (8, 8)

    def test_long_name_is_shortened_to_the_viewport(self) -> None:
        text = Text(x=100, y=100, text="W" * 28)
        viewport = Viewport(160, 480, 1)

        shown = text.shown_text(viewport)
        assert shown == "W" * 19 + "…"
        assert text.width(viewport) <= 160
        assert 0 <= 100 + text.offset(viewport)[0] <= 160 - text.width(viewport)

    def test_shortened_name_is_shown_in_full_as_tooltip(self) -> None:
        svg = Text(x=10, y=100, text="W" * 28).to_svg(Viewport(160, 480, 1))

        assert f"<title>{'W' * 28}</title></rect>" in svg

    def test_name_that_fits_has_no_tooltip(self) -> None:
        svg = Text(x=10, y=100, text="North").to_svg(Viewport(640, 480, 1))

        assert "<title>" not in svg

    def test_chip_stays_inside_a_small_viewport(self) -> None:
        text = Text(x=10, y=10, text="North")

        offset_x, offset_y = text.offset(Viewport(60, 30, 1))

        assert 10 + offset_x >= 0
        assert 10 + offset_x + text.width(Viewport(60, 30, 1)) <= 60
        assert 10 + offset_y >= 0
        assert 10 + offset_y + 22 <= 30


class TestSectionShape:
    def test_line_section(self) -> None:
        svg = SectionShape(id="s", points=[(0, 0), (10, 0)]).to_svg()

        assert svg.startswith('<g id="s" class="ota-section">')
        assert svg.endswith("</g>")
        for part in ["glow", "casing", "line"]:
            assert f'<polyline class="{part}" points="0,0 10,0"/>' in svg
        assert dot(0, 0, "pt-ring") in svg
        assert dot(0, 0, "pt", "s-0") in svg
        assert dot(10, 0, "pt", "s-1") in svg
        assert "<text" not in svg

    def test_area_section(self) -> None:
        svg = SectionShape(
            id="a", points=[(0, 0), (10, 0), (10, 10)], is_area=True, selected=True
        ).to_svg()

        assert svg.startswith('<g id="a" class="ota-section area selected">')
        assert '<polygon class="line" points="0,0 10,0 10,10"/>' in svg

    def test_editing_section_without_points(self) -> None:
        svg = SectionShape(
            id="s-edit", points=[(0, 0), (10, 0)], editing=True, show_points=False
        ).to_svg()

        assert svg.startswith('<g id="s-edit" class="ota-section editing">')
        assert "pt" not in svg

    def test_chip_at_first_point_of_line(self) -> None:
        svg = SectionShape(id="s", points=[(5, 30), (10, 0)], name="North").to_svg()

        assert Text(x=5, y=30, text="North").to_svg() in svg

    def test_chip_at_centroid_of_area(self) -> None:
        svg = SectionShape(
            id="a", points=[(0, 0), (30, 0), (0, 30)], is_area=True, name="Area"
        ).to_svg()

        assert 'transform="translate(10 10)"' in svg

    def test_id_is_escaped(self) -> None:
        svg = SectionShape(id='a"b', points=[(0, 0)]).to_svg()

        assert 'id="a&quot;b"' in svg


class TestSectionResource:
    def test_add_and_clear(self) -> None:
        resource = SectionResource({})
        first = SectionShape(id="1", points=[(0, 0), (1, 1)])
        second = SectionShape(id="2", points=[(2, 2), (3, 3)])

        resource.add(first)
        resource.add(second)

        assert resource.to_svg() == first.to_svg() + second.to_svg()
        resource.clear()
        assert resource.to_svg() == ""


class TestKnobNumber:
    def test_knob_shows_its_position_inside(self) -> None:
        from OTAnalytics.plugin_ui.nicegui_gui.nicegui.svg.knob import Knob

        svg = Knob(index=2, x=10, y=20).to_svg()

        assert '<text class="num">3</text>' in svg
        assert '<g transform="translate(10 20)">' in svg
        assert svg.index("num") < svg.index("edit-knob-2")
