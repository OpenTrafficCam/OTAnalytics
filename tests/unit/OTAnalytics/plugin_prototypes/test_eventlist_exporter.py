from dataclasses import dataclass
from pathlib import Path

import pytest
from openpyxl import load_workbook

from OTAnalytics.application.export_formats import event_list
from OTAnalytics.application.export_formats.export_mode import (
    FLUSH,
    INITIAL_MERGE,
    OVERWRITE,
)
from OTAnalytics.application.use_cases.export_events import (
    EventExportSpecification,
    EventListExporter,
)
from OTAnalytics.domain.event import Event
from OTAnalytics.domain.geometry import Coordinate, RelativeOffsetCoordinate
from OTAnalytics.domain.section import LineSection, Section, SectionId
from OTAnalytics.domain.types import EventType
from OTAnalytics.plugin_prototypes.eventlist_exporter.eventlist_exporter import (
    EVENTS_SHEET,
    SECTIONS_SHEET,
    EventListCSVExporter,
    EventListDataFrameBuilder,
    EventListExcelExporter,
)
from tests.utils.builders.event_builder import EventBuilder

GEO_X = 449210.0
GEO_Y = 5699310.0


@dataclass
class EventListGiven:
    """Holds event lists for export geo coordinate tests."""

    events_with_geo: list
    events_without_geo: list
    events_empty: list


def create_event_list_given() -> EventListGiven:
    """Create test fixtures for event list export geo coordinate tests."""
    builder_with = EventBuilder(geo_x=GEO_X, geo_y=GEO_Y)
    builder_with.append_section_event()
    builder_without = EventBuilder()
    builder_without.append_section_event()
    return EventListGiven(
        events_with_geo=builder_with.build_events(),
        events_without_geo=builder_without.build_events(),
        events_empty=[],
    )


def create_target_with_geo(given: EventListGiven) -> EventListDataFrameBuilder:
    """Create builder from events that carry geo coordinates."""
    return EventListDataFrameBuilder(given.events_with_geo, [])


def create_target_without_geo(given: EventListGiven) -> EventListDataFrameBuilder:
    """Create builder from events without geo coordinates."""
    return EventListDataFrameBuilder(given.events_without_geo, [])


def create_target_empty(given: EventListGiven) -> EventListDataFrameBuilder:
    """Create builder from empty event list."""
    return EventListDataFrameBuilder(given.events_empty, [])


class TestEventListDataFrameBuilder:
    def test_build_no_events(self) -> None:
        """
        Supporting test case for bug OP#9023
        """
        builder = EventListDataFrameBuilder([], [])

        actual = builder.build()

        assert actual.is_empty()


class TestEventListDataFrameBuilderGeoCoordinates:
    """Tests for geo coordinate columns in EventListDataFrameBuilder.build()."""

    def test_geo_columns_present_when_events_have_geo(self) -> None:
        given = create_event_list_given()
        target = create_target_with_geo(given)
        df = target.build()
        assert event_list.GEO_X in df.columns
        assert event_list.GEO_Y in df.columns

    def test_geo_x_value_correct(self) -> None:
        given = create_event_list_given()
        target = create_target_with_geo(given)
        df = target.build()
        assert df[event_list.GEO_X][0] == GEO_X

    def test_geo_y_value_correct(self) -> None:
        given = create_event_list_given()
        target = create_target_with_geo(given)
        df = target.build()
        assert df[event_list.GEO_Y][0] == GEO_Y

    def test_geo_columns_absent_when_events_have_no_geo(self) -> None:
        given = create_event_list_given()
        target = create_target_without_geo(given)
        df = target.build()
        assert event_list.GEO_X not in df.columns
        assert event_list.GEO_Y not in df.columns


class TestEventListDataFrameBuilderOccurrence:
    @pytest.mark.parametrize(
        "microsecond, expected",
        [
            (499, "00.000000"),
            (500, "00.000000"),
            (1500, "00.002000"),
            (2500, "00.002000"),
            (2501, "00.003000"),
        ],
    )
    def test_round_occurrence_half_to_even(
        self, microsecond: int, expected: str
    ) -> None:
        builder = EventBuilder(occurrence_second=0)
        builder.add_microsecond(microsecond).append_section_event()

        df = EventListDataFrameBuilder(builder.build_events(), []).build()

        assert df[event_list.OCCURRENCE][0].endswith(expected)


def create_events(count: int) -> list[Event]:
    builder = EventBuilder()
    for frame_number in range(1, count + 1):
        builder.add_frame_number(frame_number).append_section_event()
    return builder.build_events()


def export_in_two_writes(exporter: EventListExporter, directory: Path) -> Path:
    first = create_events(2)
    second = create_events(1)
    exporter.export(first, [], EventExportSpecification(directory, "events", OVERWRITE))
    exporter.export(
        first, [], EventExportSpecification(directory, "events", INITIAL_MERGE)
    )
    return exporter.export(
        second, [], EventExportSpecification(directory, "events", FLUSH)
    )


class TestEventListCSVExporter:
    def test_append_writes_header_once(self, tmp_path: Path) -> None:
        actual = export_in_two_writes(EventListCSVExporter(), tmp_path)

        lines = actual.read_text().splitlines()
        assert lines[0].split(",")[:2] == [
            event_list.ROAD_USER_ID,
            event_list.ROAD_USER_TYPE,
        ]
        assert len(lines) == 4
        frame_number = lines[0].split(",").index(event_list.FRAME_NUMBER)
        assert [line.split(",")[frame_number] for line in lines[1:]] == [
            "1",
            "2",
            "1",
        ]


class TestEventListExcelExporter:
    def test_append_writes_header_once(self, tmp_path: Path) -> None:
        actual = export_in_two_writes(EventListExcelExporter(), tmp_path)

        workbook = load_workbook(actual)
        assert workbook.sheetnames == [EVENTS_SHEET, SECTIONS_SHEET]
        rows = list(workbook[EVENTS_SHEET].iter_rows(values_only=True))
        header = rows[0]
        assert header[0] == event_list.ROAD_USER_ID
        assert workbook[EVENTS_SHEET].cell(row=1, column=1).font.b
        assert len(rows) == 4
        frame_number = header.index(event_list.FRAME_NUMBER)
        assert [row[frame_number] for row in rows[1:]] == [1, 2, 1]

    def test_sections_sheet_keeps_the_type_of_each_value(self, tmp_path: Path) -> None:
        """A column with numbers and text keeps the numbers numeric, like pandas."""
        sections = [
            create_section("1", plugin_data={"signal": 7}),
            create_section("2", plugin_data={"signal": "manual"}),
        ]

        actual = EventListExcelExporter().export(
            create_events(1),
            sections,
            EventExportSpecification(tmp_path, "events", OVERWRITE),
        )

        sheet = load_workbook(actual)[SECTIONS_SHEET]
        rows = list(sheet.iter_rows(values_only=True))
        signal = rows[0].index("plugin_data_signal")
        assert [row[signal] for row in rows[1:]] == [7, "manual"]


def create_section(section_id: str, plugin_data: dict) -> Section:
    return LineSection(
        id=SectionId(section_id),
        name=section_id,
        relative_offset_coordinates={
            EventType.SECTION_ENTER: RelativeOffsetCoordinate(0, 0)
        },
        plugin_data=plugin_data,
        coordinates=[Coordinate(0, 0), Coordinate(1, 1)],
    )
