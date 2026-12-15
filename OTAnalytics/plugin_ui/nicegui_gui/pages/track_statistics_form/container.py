from dataclasses import dataclass

from nicegui import ui

from OTAnalytics.adapter_ui.abstract_frame_track_statistics import (
    AbstractFrameTrackStatistics,
)
from OTAnalytics.adapter_ui.view_model import ViewModel
from OTAnalytics.application.resources.resource_manager import (
    ResourceManager,
    TrackStatisticKeys,
)
from OTAnalytics.application.use_cases.track_statistics import TrackStatistics
from OTAnalytics.plugin_ui.nicegui_gui.test_constants import TEST_ID

MARKER_TRACK_STATISTICS = "marker-track-statistics"
MARKER_ASSIGNED = "marker-track-statistics-assigned"
MARKER_ASSIGNED_BAR = "marker-track-statistics-assigned-bar"
MARKER_ALL_TRACKS = "marker-track-statistics-all-tracks"
MARKER_INSIDE = "marker-track-statistics-inside"
MARKER_INTERSECTING_NOT_ASSIGNED = "marker-track-statistics-intersecting-not-assigned"
MARKER_NOT_INTERSECTING = "marker-track-statistics-not-intersecting"
MARKER_TO_VALIDATE = "marker-track-statistics-to-validate"
MARKER_SIMULTANEOUS_EVENTS = "marker-track-statistics-simultaneous-events"

NO_VALUE = "–"
THIN_SPACE = " "
WARN = "warn"
SHARE_PROPERTY = "--ota-kpi-share"

SEGMENT_CLASSES = (
    "ota-kpi-segment--assigned",
    "ota-kpi-segment--unassigned",
    "ota-kpi-segment--not-intersecting",
)
"""Bar segments in the order of `TrackStatisticsKpis.shares`."""


def format_count(count: int) -> str:
    """Count with a thin space as thousands separator, e.g. 4 382."""
    return f"{count:,}".replace(",", THIN_SPACE)


def format_percentage(share: float) -> str:
    return f"{share * 100:.1f} %"


@dataclass(frozen=True)
class TrackStatisticsKpis:
    """The texts and bar shares the tiles show."""

    assigned: str
    all_tracks: str
    inside: str
    intersecting_not_assigned: str
    not_intersecting: str
    to_validate: str
    simultaneous_events: str
    shares: tuple[float, float, float]
    """Shares of assigned, intersecting but unassigned and not intersecting
    tracks in percent of the tracks inside the cutting sections."""
    warn_to_validate: bool
    warn_simultaneous_events: bool


NO_KPIS = TrackStatisticsKpis(
    assigned=NO_VALUE,
    all_tracks=NO_VALUE,
    inside=NO_VALUE,
    intersecting_not_assigned=NO_VALUE,
    not_intersecting=NO_VALUE,
    to_validate=NO_VALUE,
    simultaneous_events=NO_VALUE,
    shares=(0, 0, 0),
    warn_to_validate=False,
    warn_simultaneous_events=False,
)


def map_to_kpis(statistics: TrackStatistics) -> TrackStatisticsKpis:
    if statistics.track_count == 0:
        return NO_KPIS
    # Without tracks inside the cutting sections, every share reads 100 %.
    has_shares = statistics.track_count_inside > 0
    return TrackStatisticsKpis(
        assigned=(
            format_percentage(statistics.percentage_inside_assigned)
            if has_shares
            else NO_VALUE
        ),
        all_tracks=format_count(statistics.track_count),
        inside=format_count(statistics.track_count_inside),
        intersecting_not_assigned=format_count(
            statistics.track_count_inside_intersecting_but_unassigned
        ),
        not_intersecting=format_count(statistics.track_count_inside_not_intersecting),
        to_validate=format_count(statistics.number_of_tracks_to_be_validated),
        simultaneous_events=format_count(
            statistics.number_of_tracks_with_simultaneous_section_events
        ),
        shares=(
            (
                statistics.percentage_inside_assigned * 100,
                statistics.percentage_inside_intersecting_but_unassigned * 100,
                statistics.percentage_inside_not_intersection * 100,
            )
            if has_shares
            else NO_KPIS.shares
        ),
        warn_to_validate=statistics.number_of_tracks_to_be_validated > 0,
        warn_simultaneous_events=(
            statistics.number_of_tracks_with_simultaneous_section_events > 0
        ),
    )


def _marked[E: ui.element](element: E, marker: str) -> E:
    element.mark(marker)
    element.props(f"{TEST_ID}={marker}")
    return element


class TrackStatisticForm(AbstractFrameTrackStatistics):
    """Track statistics as a row of KPI tiles between the canvas and the time
    bar."""

    def __init__(
        self,
        resource_manager: ResourceManager,
        view_model: ViewModel,
    ) -> None:
        self._resource_manager = resource_manager
        self._viewmodel = view_model
        self._kpis = NO_KPIS
        # Created by `build()`, which runs when a browser asks for the page.
        self._values: dict[str, ui.label] = {}
        self._segments: list[ui.element] = []
        self._to_validate: ui.element | None = None
        self._simultaneous_events: ui.element | None = None
        self.introduce_to_viewmodel()

    def introduce_to_viewmodel(self) -> None:
        self._viewmodel.set_frame_track_statistics(self)

    def build(self) -> None:
        self._values = {}
        self._segments = []
        with ui.element("div").classes("ota-kpis") as row:
            _marked(row, MARKER_TRACK_STATISTICS)
            with self._tile(TrackStatisticKeys.LABEL_TRACKS_ASSIGNED_TO_FLOWS) as tile:
                tile.classes("ota-kpi--share")
                with ui.element("div").classes("ota-kpi-share"):
                    self._value(MARKER_ASSIGNED)
                    with ui.element("div").classes("ota-kpi-bar") as bar:
                        _marked(bar, MARKER_ASSIGNED_BAR)
                        self._segments = [
                            ui.element("div").classes(f"ota-kpi-segment {segment}")
                            for segment in SEGMENT_CLASSES
                        ]
            with self._tile(TrackStatisticKeys.LABEL_ALL_TRACKS):
                self._value(MARKER_ALL_TRACKS)
                self._value(MARKER_INSIDE, "ota-kpi-detail")
            with self._tile(TrackStatisticKeys.LABEL_TRACKS_INTERSECTING_NOT_ASSIGNED):
                self._value(MARKER_INTERSECTING_NOT_ASSIGNED)
            with self._tile(TrackStatisticKeys.LABEL_TRACKS_NOT_INTERSECTING_SECTIONS):
                self._value(MARKER_NOT_INTERSECTING)
            with self._tile(
                TrackStatisticKeys.LABEL_NUMBER_OF_TRACKS_TO_BE_VALIDATED
            ) as self._to_validate:
                self._value(MARKER_TO_VALIDATE)
            with self._tile(
                TrackStatisticKeys.LABEL_NUMBER_OF_TRACKS_WITH_SIMULTANEOUS_SECTION_EVENTS  # noqa
            ) as self._simultaneous_events:
                self._value(MARKER_SIMULTANEOUS_EVENTS)
        self._show()

    def _tile(self, key: TrackStatisticKeys) -> ui.element:
        with ui.element("div").classes("ota-kpi") as tile:
            ui.label(self._resource_manager.get(key)).classes("ota-kpi-label")
        return tile

    def _value(self, marker: str, classes: str = "ota-kpi-value") -> None:
        self._values[marker] = _marked(ui.label().classes(classes), marker)

    def update_track_statistics(self, track_statistics: TrackStatistics) -> None:
        self._kpis = map_to_kpis(track_statistics)
        self._show()

    def _show(self) -> None:
        if not self._values:
            return
        kpis = self._kpis
        texts = {
            MARKER_ASSIGNED: kpis.assigned,
            MARKER_ALL_TRACKS: kpis.all_tracks,
            MARKER_INSIDE: self._resource_manager.get(
                TrackStatisticKeys.LABEL_INSIDE_CUTTING_SECTIONS
            ).format(count=kpis.inside),
            MARKER_INTERSECTING_NOT_ASSIGNED: kpis.intersecting_not_assigned,
            MARKER_NOT_INTERSECTING: kpis.not_intersecting,
            MARKER_TO_VALIDATE: kpis.to_validate,
            MARKER_SIMULTANEOUS_EVENTS: kpis.simultaneous_events,
        }
        for marker, text in texts.items():
            self._values[marker].set_text(text)
        for segment, share in zip(self._segments, kpis.shares):
            segment.style(replace=f"{SHARE_PROPERTY}: {share:.2f}%")
        self._set_warn(self._to_validate, kpis.warn_to_validate)
        self._set_warn(self._simultaneous_events, kpis.warn_simultaneous_events)

    @staticmethod
    def _set_warn(tile: ui.element | None, warn: bool) -> None:
        if tile is None:
            return
        if warn:
            tile.classes(add=WARN)
        else:
            tile.classes(remove=WARN)
