from unittest.mock import Mock

from nicegui import ui
from nicegui.element import Element
from nicegui.testing import User

from OTAnalytics.application.resources.resource_manager import (
    ResourceManager,
    TrackStatisticKeys,
)
from OTAnalytics.application.use_cases.track_statistics import TrackStatistics
from OTAnalytics.plugin_ui.nicegui_gui.pages.track_statistics_form.container import (
    MARKER_ALL_TRACKS,
    MARKER_ASSIGNED,
    MARKER_ASSIGNED_BAR,
    MARKER_INSIDE,
    MARKER_INTERSECTING_NOT_ASSIGNED,
    MARKER_NOT_INTERSECTING,
    MARKER_SIMULTANEOUS_EVENTS,
    MARKER_TO_VALIDATE,
    MARKER_TRACK_STATISTICS,
    NO_KPIS,
    NO_VALUE,
    SHARE_PROPERTY,
    THIN_SPACE,
    WARN,
    TrackStatisticForm,
    TrackStatisticsKpis,
    format_count,
    map_to_kpis,
)

ENDPOINT = "/test-track-statistics"


def create_track_statistics(
    to_validate: int = 23, simultaneous_events: int = 29
) -> TrackStatistics:
    return TrackStatistics(
        track_count=4382,
        track_count_outside=2,
        track_count_inside=4380,
        track_count_inside_not_intersecting=13,
        track_count_inside_intersecting_but_unassigned=17,
        track_count_inside_assigned=69,
        percentage_inside_assigned=0.6969,
        percentage_inside_not_intersection=0.1313,
        percentage_inside_intersecting_but_unassigned=0.1718,
        number_of_tracks_to_be_validated=to_validate,
        number_of_tracks_with_simultaneous_section_events=simultaneous_events,
    )


class TestFormatCount:
    def test_separates_thousands_with_a_thin_space(self) -> None:
        assert format_count(1234567) == f"1{THIN_SPACE}234{THIN_SPACE}567"

    def test_keeps_small_numbers(self) -> None:
        assert format_count(214) == "214"


class TestMapToKpis:
    def test_maps_statistics_to_tile_texts(self) -> None:
        actual = map_to_kpis(create_track_statistics())

        assert actual == TrackStatisticsKpis(
            assigned="69.7 %",
            all_tracks=f"4{THIN_SPACE}382",
            inside=f"4{THIN_SPACE}380",
            intersecting_not_assigned="17",
            not_intersecting="13",
            to_validate="23",
            simultaneous_events="29",
            shares=(69.69, 17.18, 13.13),
            warn_to_validate=True,
            warn_simultaneous_events=True,
        )

    def test_does_not_warn_without_tracks_to_check(self) -> None:
        actual = map_to_kpis(create_track_statistics(0, 0))

        assert not actual.warn_to_validate
        assert not actual.warn_simultaneous_events

    def test_shows_no_shares_without_tracks_inside_cutting_sections(self) -> None:
        statistics = TrackStatistics(track_count=3968, track_count_outside=3968)

        actual = map_to_kpis(statistics)

        assert actual.assigned == NO_VALUE
        assert actual.shares == (0, 0, 0)
        assert actual.all_tracks == f"3{THIN_SPACE}968"
        assert actual.inside == "0"

    def test_shows_no_values_without_tracks(self) -> None:
        assert map_to_kpis(TrackStatistics()) == NO_KPIS
        assert NO_KPIS.shares == (0, 0, 0)


def element(user: User, marker: str) -> Element:
    return user.find(marker=marker).elements.pop()


def text_of(user: User, marker: str) -> str:
    value = element(user, marker)
    assert isinstance(value, ui.label)
    return value.text


def tile_of(user: User, marker: str) -> Element:
    value = element(user, marker)
    while "ota-kpi" not in value.classes:
        assert value.parent_slot is not None
        value = value.parent_slot.parent
    return value


def shares_of(user: User) -> list[str]:
    bar = element(user, MARKER_ASSIGNED_BAR)
    return [segment.style[SHARE_PROPERTY] for segment in bar.default_slot.children]


async def open_form(user: User, target: TrackStatisticForm) -> None:
    @ui.page(ENDPOINT)
    def page() -> None:
        target.build()

    await user.open(ENDPOINT)


class TestTrackStatisticForm:
    async def test_shows_six_tiles_in_one_row(self, user: User) -> None:
        resource_manager = ResourceManager()
        target = TrackStatisticForm(resource_manager, Mock())

        await open_form(user, target)

        row = element(user, MARKER_TRACK_STATISTICS)
        assert "ota-kpis" in row.classes
        tiles = row.default_slot.children
        assert all("ota-kpi" in tile.classes for tile in tiles)
        labels = [tile.default_slot.children[0] for tile in tiles]
        assert [label.text for label in labels if isinstance(label, ui.label)] == [
            resource_manager.get(key)
            for key in (
                TrackStatisticKeys.LABEL_TRACKS_ASSIGNED_TO_FLOWS,
                TrackStatisticKeys.LABEL_ALL_TRACKS,
                TrackStatisticKeys.LABEL_TRACKS_INTERSECTING_NOT_ASSIGNED,
                TrackStatisticKeys.LABEL_TRACKS_NOT_INTERSECTING_SECTIONS,
                TrackStatisticKeys.LABEL_NUMBER_OF_TRACKS_TO_BE_VALIDATED,
                TrackStatisticKeys.LABEL_NUMBER_OF_TRACKS_WITH_SIMULTANEOUS_SECTION_EVENTS,  # noqa
            )
        ]
        assert "ota-kpi--share" in tiles[0].classes

    async def test_shows_dashes_and_an_empty_bar_without_tracks(
        self, user: User
    ) -> None:
        target = TrackStatisticForm(ResourceManager(), Mock())

        await open_form(user, target)

        for marker in (
            MARKER_ASSIGNED,
            MARKER_ALL_TRACKS,
            MARKER_INTERSECTING_NOT_ASSIGNED,
            MARKER_NOT_INTERSECTING,
            MARKER_TO_VALIDATE,
            MARKER_SIMULTANEOUS_EVENTS,
        ):
            assert text_of(user, marker) == NO_VALUE
        assert text_of(user, MARKER_INSIDE) == f"inside {NO_VALUE}"
        assert shares_of(user) == ["0.00%", "0.00%", "0.00%"]
        assert WARN not in tile_of(user, MARKER_TO_VALIDATE).classes

    async def test_update_changes_values_bar_and_warnings(self, user: User) -> None:
        target = TrackStatisticForm(ResourceManager(), Mock())
        await open_form(user, target)
        row = element(user, MARKER_TRACK_STATISTICS)

        target.update_track_statistics(create_track_statistics())

        assert element(user, MARKER_TRACK_STATISTICS) is row
        assert text_of(user, MARKER_ASSIGNED) == "69.7 %"
        assert text_of(user, MARKER_ALL_TRACKS) == f"4{THIN_SPACE}382"
        assert text_of(user, MARKER_INSIDE) == f"inside 4{THIN_SPACE}380"
        assert text_of(user, MARKER_INTERSECTING_NOT_ASSIGNED) == "17"
        assert text_of(user, MARKER_NOT_INTERSECTING) == "13"
        assert text_of(user, MARKER_TO_VALIDATE) == "23"
        assert text_of(user, MARKER_SIMULTANEOUS_EVENTS) == "29"
        assert shares_of(user) == ["69.69%", "17.18%", "13.13%"]
        assert WARN in tile_of(user, MARKER_TO_VALIDATE).classes
        assert WARN in tile_of(user, MARKER_SIMULTANEOUS_EVENTS).classes
        assert WARN not in tile_of(user, MARKER_ALL_TRACKS).classes

    async def test_update_removes_warnings_again(self, user: User) -> None:
        target = TrackStatisticForm(ResourceManager(), Mock())
        await open_form(user, target)
        target.update_track_statistics(create_track_statistics())

        target.update_track_statistics(create_track_statistics(0, 0))

        assert WARN not in tile_of(user, MARKER_TO_VALIDATE).classes
        assert WARN not in tile_of(user, MARKER_SIMULTANEOUS_EVENTS).classes

    async def test_statistics_updated_before_build_are_shown(self, user: User) -> None:
        target = TrackStatisticForm(ResourceManager(), Mock())
        target.update_track_statistics(create_track_statistics())

        await open_form(user, target)

        assert text_of(user, MARKER_ALL_TRACKS) == f"4{THIN_SPACE}382"
        assert WARN in tile_of(user, MARKER_TO_VALIDATE).classes

    def test_introduces_itself_to_the_view_model(self) -> None:
        view_model = Mock()

        target = TrackStatisticForm(ResourceManager(), view_model)

        view_model.set_frame_track_statistics.assert_called_once_with(target)
