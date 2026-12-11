from pathlib import Path
from typing import Any, Iterable

import polars as pl
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, Side
from openpyxl.worksheet.worksheet import Worksheet

from OTAnalytics.application.config import DEFAULT_EVENTLIST_FILE_TYPE
from OTAnalytics.application.datastore import EventListParser
from OTAnalytics.application.export_formats import event_list
from OTAnalytics.application.export_formats.event_list import (
    DIRECTION_VECTOR_X,
    DIRECTION_VECTOR_Y,
    EVENT_COORDINATE_X,
    EVENT_COORDINATE_Y,
    EVENT_TYPE,
    FRAME_NUMBER,
    HOSTNAME,
    INTERPOLATED_EVENT_COORDINATE_X,
    INTERPOLATED_EVENT_COORDINATE_Y,
    INTERPOLATED_OCCURRENCE,
    OCCURRENCE,
    OCCURRENCE_DATE,
    OCCURRENCE_TIME,
    ROAD_USER_ID,
    ROAD_USER_TYPE,
    SECTION_ID,
    SECTION_NAME,
    VIDEO_NAME,
)
from OTAnalytics.application.export_formats.export_mode import INITIAL_MERGE
from OTAnalytics.application.logger import logger
from OTAnalytics.application.use_cases.export_events import (
    EventExportSpecification,
    EventListExporter,
    ExporterNotFoundError,
)
from OTAnalytics.domain.event import Event
from OTAnalytics.domain.section import Section
from OTAnalytics.helpers.polars_csv import write_csv
from OTAnalytics.plugin_parser.otvision_parser import OtEventListParser

EXTENSION_CSV = "csv"
EXTENSION_EXCEL = "xlsx"
EXTENSION_OTEVENTS = DEFAULT_EVENTLIST_FILE_TYPE

OTC_EXCEL_FORMAT_NAME = "Excel (OpenTrafficCam)"
OTC_CSV_FORMAT_NAME = "CSV (OpenTrafficCam)"
OTC_OTEVENTS_FORMAT_NAME = "OTEvents (OpenTrafficCam)"

OCCURRENCE_SEC = f"{OCCURRENCE}_sec"

NUMBER_ROUNDED_COLUMNS = {
    event_list.EVENT_COORDINATE_X: 1,
    event_list.EVENT_COORDINATE_Y: 1,
    event_list.INTERPOLATED_EVENT_COORDINATE_X: 1,
    event_list.INTERPOLATED_EVENT_COORDINATE_Y: 1,
    event_list.DIRECTION_VECTOR_X: 4,
    event_list.DIRECTION_VECTOR_Y: 4,
    event_list.GEO_X: 3,
    event_list.GEO_Y: 3,
}

MICROSECONDS_PER_MILLISECOND = 1_000
NANOSECONDS_PER_SECOND = 1e9

DATETIME_ROUNDED_COLUMNS = {
    event_list.OCCURRENCE: MICROSECONDS_PER_MILLISECOND,
    event_list.INTERPOLATED_OCCURRENCE: MICROSECONDS_PER_MILLISECOND,
}
"""Columns to round to the given number of microseconds."""

# chrono, used by polars, parses and formats fractional seconds with %.f instead of
# .%f. These are the polars equivalents of the formats in event_list.
_DATE_FORMAT = event_list.DATE_FORMAT
_TIME_FORMAT = "%H:%M:%S%.6f"
_DATE_TIME_FORMAT = f"{_DATE_FORMAT} {_TIME_FORMAT}"
_PARSE_DATE_TIME_FORMAT = f"{_DATE_FORMAT} %H:%M:%S%.f"

EVENTS_SHEET = "Events"
SECTIONS_SHEET = "Sections"

_HEADER_FONT = Font(bold=True)
_HEADER_BORDER = Border(
    left=Side(style="thin"),
    right=Side(style="thin"),
    top=Side(style="thin"),
    bottom=Side(style="thin"),
)
_HEADER_ALIGNMENT = Alignment(horizontal="center", vertical="top")

EXPORT_COLUMNS = [
    ROAD_USER_ID,
    ROAD_USER_TYPE,
    HOSTNAME,
    OCCURRENCE,
    FRAME_NUMBER,
    SECTION_ID,
    EVENT_TYPE,
    VIDEO_NAME,
    OCCURRENCE_SEC,
    EVENT_COORDINATE_X,
    EVENT_COORDINATE_Y,
    DIRECTION_VECTOR_X,
    DIRECTION_VECTOR_Y,
    SECTION_NAME,
    OCCURRENCE_DATE,
    OCCURRENCE_TIME,
    INTERPOLATED_OCCURRENCE,
    INTERPOLATED_EVENT_COORDINATE_X,
    INTERPOLATED_EVENT_COORDINATE_Y,
]


class EventListDataFrameBuilder:
    def __init__(self, events: Iterable[Event], sections: Iterable[Section]):
        self._events = events
        self._sections = sections
        self._df = self._convert_to_dataframe(events)

    def _convert_to_dataframe(self, events: Iterable[Event]) -> pl.DataFrame:
        return pl.DataFrame(
            [event.to_dict() for event in events], infer_schema_length=None
        )

    def build(self) -> pl.DataFrame:
        if self._df.is_empty():
            return pl.DataFrame()
        self._convert_occurrence_to_seconds_since_epoch()
        self._split_columns_with_lists()
        self._add_section_names()
        self._add_detailed_date_time_columns()
        self._round()
        geo_cols = (
            [event_list.GEO_X, event_list.GEO_Y]
            if event_list.GEO_X in self._df.columns
            and event_list.GEO_Y in self._df.columns
            and self._df.schema[event_list.GEO_X].is_numeric()
            and self._df.schema[event_list.GEO_Y].is_numeric()
            else []
        )
        return self._df.select(EXPORT_COLUMNS + geo_cols).fill_nan(None)

    def _round(self) -> None:
        self._df = self._df.with_columns(
            pl.col(column).round(decimals)
            for column, decimals in NUMBER_ROUNDED_COLUMNS.items()
            if column in self._df.columns and self._df.schema[column].is_numeric()
        )
        self._df = self._df.with_columns(
            _round_half_to_even(_parse_date_time(column), microseconds)
            .dt.to_string(_DATE_TIME_FORMAT)
            .alias(column)
            for column, microseconds in DATETIME_ROUNDED_COLUMNS.items()
            if column in self._df.columns
        )

    def _add_detailed_date_time_columns(self) -> None:
        occurrence_column = _parse_date_time(event_list.OCCURRENCE)
        self._df = self._df.with_columns(
            occurrence_column.dt.to_string(_DATE_FORMAT).alias(
                event_list.OCCURRENCE_DATE
            ),
            occurrence_column.dt.to_string(_TIME_FORMAT).alias(
                event_list.OCCURRENCE_TIME
            ),
        )

    def _convert_occurrence_to_seconds_since_epoch(self) -> None:
        # polars divides by multiplying with the reciprocal, which is less exact,
        # e.g. 1684915200.1000001 instead of 1684915200.1. numpy divides exactly.
        self._df = self._df.with_columns(
            _parse_date_time(event_list.OCCURRENCE)
            .dt.epoch("ns")
            .map_batches(
                lambda nanoseconds: pl.Series(
                    nanoseconds.to_numpy() / NANOSECONDS_PER_SECOND
                ),
                return_dtype=pl.Float64,
            )
            .alias(OCCURRENCE_SEC)
        )

    def _split_columns_with_lists(self) -> None:
        self._df = self._df.with_columns(
            pl.col(event_list.EVENT_COORDINATE)
            .list.get(0)
            .alias(event_list.EVENT_COORDINATE_X),
            pl.col(event_list.EVENT_COORDINATE)
            .list.get(1)
            .alias(event_list.EVENT_COORDINATE_Y),
            pl.col(event_list.DIRECTION_VECTOR)
            .list.get(0)
            .alias(event_list.DIRECTION_VECTOR_X),
            pl.col(event_list.DIRECTION_VECTOR)
            .list.get(1)
            .alias(event_list.DIRECTION_VECTOR_Y),
            pl.col(event_list.INTERPOLATED_EVENT_COORDINATE)
            .list.get(0)
            .alias(event_list.INTERPOLATED_EVENT_COORDINATE_X),
            pl.col(event_list.INTERPOLATED_EVENT_COORDINATE)
            .list.get(1)
            .alias(event_list.INTERPOLATED_EVENT_COORDINATE_Y),
        ).drop(
            event_list.EVENT_COORDINATE,
            event_list.DIRECTION_VECTOR,
            event_list.INTERPOLATED_EVENT_COORDINATE,
        )

    def _add_section_names(self) -> None:
        sections_list_of_dicts = [section.to_dict() for section in self._sections]
        sections_dict = {
            section["id"]: section["name"] for section in sections_list_of_dicts
        }
        self._df = self._df.with_columns(
            pl.col(event_list.SECTION_ID)
            .cast(pl.String)
            .replace_strict(sections_dict, default=None, return_dtype=pl.String)
            .alias(SECTION_NAME)
        )


def _parse_date_time(column: str) -> pl.Expr:
    return pl.col(column).str.to_datetime(_PARSE_DATE_TIME_FORMAT, time_unit="us")


def _round_half_to_even(date_time: pl.Expr, microseconds: int) -> pl.Expr:
    """
    Round the date time to the given number of microseconds. Ties are rounded to
    the even multiple like pandas does. polars' dt.round rounds ties up.
    """
    epoch = date_time.dt.epoch("us")
    quotient = epoch // microseconds
    remainder = epoch % microseconds
    round_up = (2 * remainder > microseconds) | (
        (2 * remainder == microseconds) & (quotient % 2 == 1)
    )
    rounded = (quotient + round_up.cast(pl.Int64)) * microseconds
    return rounded.cast(pl.Datetime("us"))


class SectionsDataFrameBuilder:
    def __init__(self, sections: Iterable[Section]):
        self._sections = sections
        self._df = self._convert_to_dataframe(sections)

    def _convert_to_dataframe(self, sections: Iterable[Section]) -> pl.DataFrame:
        rows = [_flatten(section.to_dict()) for section in self._sections]
        inferred = pl.DataFrame(rows, infer_schema_length=None)
        mixed = _mixed_text_columns(inferred, rows)
        if not mixed:
            return inferred
        return pl.DataFrame(
            rows,
            infer_schema_length=None,
            schema_overrides={column: pl.Object for column in mixed},
        )

    def build(self) -> pl.DataFrame:
        return self._df


def _mixed_text_columns(inferred: pl.DataFrame, rows: list[dict]) -> list[str]:
    """Columns that polars turned into text although they hold other values, too.

    polars converts a column with e.g. numbers and text into a text column. Such
    columns are kept as Python objects instead, so that each value keeps its type
    in the export, e.g. a number stays a number cell in Excel.
    """
    return [
        column
        for column, dtype in inferred.schema.items()
        if dtype == pl.String
        and any(
            (value := row.get(column)) is not None and not isinstance(value, str)
            for row in rows
        )
    ]


def _flatten(data: dict, prefix: str = "", separator: str = "_") -> dict:
    """
    Flatten nested dicts by joining the keys with the separator. The flattened keys
    are placed after the other keys. Other values that are no scalars, e.g. lists of
    coordinates, are converted to their string representation.
    """
    result: dict[str, Any] = {}
    nested: dict[str, Any] = {}
    for key, value in data.items():
        name = f"{prefix}{separator}{key}" if prefix else key
        if isinstance(value, dict):
            nested |= _flatten(value, name, separator)
        elif isinstance(value, (list, tuple, set)):
            result[name] = str(value)
        else:
            result[name] = value
    return result | nested


class EventListExcelExporter(EventListExporter):
    """
    A EventListExporter exporting to .excel format.
    Allows to either overwrite or append data to the excel file.
    Export modes OVERWRITE and INITIAL_MERGE will write the column header.
    Other export modes will only append data.
    """

    def _export(
        self,
        save_file_path: Path,
        events: Iterable[Event],
        sections: Iterable[Section],
        export_specification: EventExportSpecification,
    ) -> None:
        df_events = EventListDataFrameBuilder(events=events, sections=sections).build()
        df_sections = SectionsDataFrameBuilder(sections=sections).build()
        self._write_to_excel(
            save_file_path, df_events, df_sections, export_specification
        )

    def _write_to_excel(
        self,
        save_file_path: Path,
        df_events: pl.DataFrame,
        df_sections: pl.DataFrame,
        export_specification: EventExportSpecification,
    ) -> None:
        append = export_specification.export_mode.is_subsequent_write()

        if append:
            workbook = load_workbook(save_file_path)
        else:
            workbook = Workbook()
            for sheet in workbook.worksheets:
                workbook.remove(sheet)

        _write_to_sheet(workbook, EVENTS_SHEET, df_events, append)
        _write_to_sheet(workbook, SECTIONS_SHEET, df_sections, append)
        workbook.save(save_file_path)
        workbook.close()

    def get_extension(self) -> str:
        return f".{EXTENSION_EXCEL}"

    def get_name(self) -> str:
        return OTC_EXCEL_FORMAT_NAME


def _write_to_sheet(
    workbook: Workbook, sheet_name: str, data: pl.DataFrame, append: bool
) -> None:
    """
    Write the data to the sheet. Writes the header if not appending. Otherwise, the
    data is appended below the last row of the existing sheet.
    """
    sheet: Worksheet
    if append and sheet_name in workbook.sheetnames:
        sheet = workbook[sheet_name]
        start_row = sheet.max_row + 1
    else:
        sheet = workbook.create_sheet(sheet_name)
        start_row = 1

    if not append:
        for column_index, column in enumerate(data.columns, start=1):
            cell = sheet.cell(row=start_row, column=column_index, value=column)
            cell.font = _HEADER_FONT
            cell.border = _HEADER_BORDER
            cell.alignment = _HEADER_ALIGNMENT
        start_row += 1

    for row_index, row in enumerate(data.iter_rows(), start=start_row):
        for column_index, value in enumerate(row, start=1):
            if value is not None:
                sheet.cell(row=row_index, column=column_index, value=value)


class EventListCSVExporter(EventListExporter):
    """
    A EventListExporter exporting to .csv format.
    Allows to either overwrite or append data to the csv file.
    Export modes OVERWRITE and INITIAL_MERGE will write the column header.
    Other export modes will only append data.
    """

    def _export(
        self,
        save_file_path: Path,
        events: Iterable[Event],
        sections: Iterable[Section],
        export_specification: EventExportSpecification,
    ) -> None:
        df_events = EventListDataFrameBuilder(events=events, sections=sections).build()
        self._write_to_csv(save_file_path, df_events, export_specification)

    def _write_to_csv(
        self,
        save_file_path: Path,
        df_events: pl.DataFrame,
        export_specification: EventExportSpecification,
    ) -> None:
        append = export_specification.export_mode.is_subsequent_write()
        write_csv(df_events, save_file_path, append)

    def get_extension(self) -> str:
        return f".{EXTENSION_CSV}"

    def get_name(self) -> str:
        return OTC_CSV_FORMAT_NAME


class EventListOteventsExporter(EventListExporter):
    """
    A EventListExporter exporting to .otevents format.
    Allows to either instantly write or incrementally collect data.

    Export mode OVERWRITE serializes given events.

    Export modes INITIAL_MERGE and MERGE transform this exporter into a
    stateful exporter collecting events until ExportMode FLUSH is provided.
    Only then all previously collected events are serialized.
    This may consume a lot of memory, use with care!
    """

    def __init__(self, event_list_parser: EventListParser) -> None:
        self._event_list_parser = event_list_parser
        self._events_collect: list[Event] = list()
        self._sections_collect: list[Section] = list()

    def _export(
        self,
        save_file_path: Path,
        events: Iterable[Event],
        sections: Iterable[Section],
        export_specification: EventExportSpecification,
    ) -> None:
        export_mode = export_specification.export_mode

        if export_mode == INITIAL_MERGE:
            logger().info(
                "WARNING: Using EventListOteventsExporter in incremental mode "
                + "might consume a lot of memory."
            )

        self._events_collect += events
        self._sections_collect += [
            section for section in sections if section not in self._sections_collect
        ]

        if export_mode.is_final_write():
            self._event_list_parser.serialize(
                self._events_collect, self._sections_collect, save_file_path
            )
            self._events_collect.clear()
            self._sections_collect.clear()

    def get_extension(self) -> str:
        return f".{EXTENSION_OTEVENTS}"

    def get_name(self) -> str:
        return OTC_OTEVENTS_FORMAT_NAME


class EventListDictPrinter(EventListExporter):
    """
    A EventListExporter exporting events in dict format to the log.
    Allows to incrementally log events. Incrementally logging events
    turns this EventListDictPrinter into a stateful EventListExporter
    collecting Sections to be logged on the end after all Events were logged.
    """

    def __init__(self) -> None:
        self._section_collect: set[Section] = set()

    def _export(
        self,
        save_file_path: Path,
        events: Iterable[Event],
        sections: Iterable[Section],
        export_specification: EventExportSpecification,
    ) -> None:
        export_mode = export_specification.export_mode
        self._section_collect = self._section_collect.union(sections)

        if export_mode.is_first_write():
            logger().info("Events:")

        logger().info([event.to_dict() for event in events])

        if export_mode.is_final_write():
            logger().info(
                "__________________________________________________________________"
            )
            logger().info("Sections:")
            logger().info([section.to_dict() for section in self._section_collect])

            self._section_collect.clear()

    def get_extension(self) -> str:
        return ""

    def get_name(self) -> str:
        return "print dicts to console"


class EventListDataFramePrinter(EventListExporter):
    """
    A EventListExporter exporting events in data frame format to the log.
    Allows to incrementally log events. Incrementally logging events
    turns this EventListDictPrinter into a stateful EventListExporter
    collecting Sections to be logged on the end after all Events were logged.
    """

    def __init__(self) -> None:
        self._section_collect: set[Section] = set()

    def _export(
        self,
        save_file_path: Path,
        events: Iterable[Event],
        sections: Iterable[Section],
        export_specification: EventExportSpecification,
    ) -> None:
        export_mode = export_specification.export_mode
        self._section_collect = self._section_collect.union(sections)

        df_events = EventListDataFrameBuilder(events=events, sections=sections).build()

        if export_mode.is_first_write():
            logger().info("Events:")

        logger().info(df_events)

        if export_mode.is_final_write():
            df_sections = SectionsDataFrameBuilder(
                sections=self._section_collect
            ).build()

            logger().info(
                "__________________________________________________________________"
            )
            logger().info("Sections:")
            logger().info(df_sections)

            self._section_collect.clear()

    def get_extension(self) -> str:
        return ""

    def get_name(self) -> str:
        return "print Dataframe to console"


AVAILABLE_EVENTLIST_EXPORTERS: dict[str, EventListExporter] = {
    OTC_CSV_FORMAT_NAME: EventListCSVExporter(),
    OTC_EXCEL_FORMAT_NAME: EventListExcelExporter(),
    OTC_OTEVENTS_FORMAT_NAME: EventListOteventsExporter(OtEventListParser()),
}


def provide_available_eventlist_exporter(event_format: str) -> EventListExporter:
    _format = event_format.lower()
    if _format == EXTENSION_CSV or _format == f".{EXTENSION_CSV}":
        return AVAILABLE_EVENTLIST_EXPORTERS[OTC_CSV_FORMAT_NAME]
    elif _format == EXTENSION_EXCEL or _format == f".{EXTENSION_EXCEL}":
        return AVAILABLE_EVENTLIST_EXPORTERS[OTC_EXCEL_FORMAT_NAME]
    elif _format == EXTENSION_OTEVENTS or _format == f".{EXTENSION_OTEVENTS}":
        return AVAILABLE_EVENTLIST_EXPORTERS[OTC_OTEVENTS_FORMAT_NAME]
    else:
        raise ExporterNotFoundError(
            f"{event_format} is a not supported eventlist format. "
            f"Supported formats are: [{EXTENSION_CSV}, "
            f"{EXTENSION_EXCEL}, {EXTENSION_OTEVENTS}]"
        )
