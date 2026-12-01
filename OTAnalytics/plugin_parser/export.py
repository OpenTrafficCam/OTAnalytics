from collections import defaultdict
from datetime import timedelta
from pathlib import Path
from typing import Any, Iterable

import polars as pl

from OTAnalytics.application.analysis.traffic_counting import (
    LEVEL_CLASSIFICATION,
    LEVEL_END_TIME,
    LEVEL_FLOW,
    LEVEL_FROM_SECTION,
    LEVEL_START_TIME,
    LEVEL_TO_SECTION,
    AddSectionInformation,
    Count,
    Exporter,
    ExporterFactory,
    FillEmptyCount,
    Tag,
    create_flow_tag,
    create_mode_tag,
    create_timeslot_tag,
)
from OTAnalytics.application.analysis.traffic_counting_specification import (
    CountingSpecificationDto,
    ExportFormat,
    ExportSpecificationDto,
)
from OTAnalytics.application.config import (
    CONTEXT_FILE_TYPE_COUNTS,
    DEFAULT_COUNT_INTERVAL_TIME_UNIT,
)
from OTAnalytics.application.export_formats.export_mode import ExportMode
from OTAnalytics.application.logger import logger

START_DATE = "start occurrence date"
START_TIME = "start occurrence time"
END_DATE = "end occurrence date"
END_TIME = "end occurrence time"

DATE_FORMAT = "%Y-%m-%d"
TIME_FORMAT = "%H:%M:%S"
DATE_TIME_FORMAT = f"{DATE_FORMAT} {TIME_FORMAT}"
"""Format of the count time slots, shared with the counts plotter."""

DESIRED_COLUMNS_ORDER = [
    LEVEL_START_TIME,
    START_DATE,
    START_TIME,
    LEVEL_END_TIME,
    END_DATE,
    END_TIME,
    LEVEL_CLASSIFICATION,
    LEVEL_FLOW,
    LEVEL_FROM_SECTION,
    LEVEL_TO_SECTION,
]


def count_to_dataframe(count: Count) -> pl.DataFrame:
    return count_dict_to_dataframe(count.to_dict())


def count_dict_to_dataframe(count_dict: dict[Tag, int]) -> pl.DataFrame:
    return tag_values_to_dataframe(
        {tag: {"count": value} for tag, value in count_dict.items()}
    )


def tag_values_to_dataframe(values: dict[Tag, dict[str, Any]]) -> pl.DataFrame:
    """Convert values per tag into the columns of the counts CSV format.

    The levels of the tags become the leading columns, the given values the
    trailing ones.
    """
    # setup dataframe
    indexed: list[dict] = []
    for tag, columns in values.items():
        result_dict: dict = tag.as_dict()
        result_dict.update(columns)
        indexed.append(result_dict)
    dataframe = pl.DataFrame(indexed, infer_schema_length=None)

    if dataframe.is_empty():
        return dataframe

    # add detailed date time columns
    start_occurrence = pl.col(LEVEL_START_TIME).str.to_datetime(DATE_TIME_FORMAT)
    end_occurrence = pl.col(LEVEL_END_TIME).str.to_datetime(DATE_TIME_FORMAT)
    dataframe = dataframe.with_columns(
        start_occurrence.dt.to_string(DATE_FORMAT).alias(START_DATE),
        start_occurrence.dt.to_string(TIME_FORMAT).alias(START_TIME),
        end_occurrence.dt.to_string(DATE_FORMAT).alias(END_DATE),
        end_occurrence.dt.to_string(TIME_FORMAT).alias(END_TIME),
    )

    # set column order
    dataframe = dataframe.select(
        [col for col in DESIRED_COLUMNS_ORDER if col in dataframe.columns]
        + [col for col in dataframe.columns if col not in DESIRED_COLUMNS_ORDER]
    )
    return dataframe.sort(
        [LEVEL_START_TIME, LEVEL_END_TIME, LEVEL_CLASSIFICATION], maintain_order=True
    )


class CsvExport(Exporter):
    CONTEXT_FILE_TYPE = CONTEXT_FILE_TYPE_COUNTS

    """
    A counts Exporter exporting to .csv format.
    Allows to either overwrite result file or incrementally collect count data.

    Incrementally exporting count data turns this CsvExporter
    into a stateful exporter. Counts are aggregated until ExportMode.FLUSH
    is provided.
    """

    @property
    def _output_file(self) -> Path:
        return (
            self._export_directory
            / f"{self._export_filename_stem}.{self.CONTEXT_FILE_TYPE}"
            f"_{self._interval_in_minutes}{DEFAULT_COUNT_INTERVAL_TIME_UNIT}"
            f"{self.get_extension()}"
        )

    def __init__(
        self,
        export_directory: Path,
        export_filename_stem: str,
        interval_in_minutes: int,
    ) -> None:
        self._export_directory = export_directory
        self._export_filename_stem = export_filename_stem
        self._interval_in_minutes = interval_in_minutes
        self._counts: dict[Tag, int] = defaultdict(int)

    def export(self, counts: Count, export_mode: ExportMode) -> Path:
        logger().info(f"Exporting counts to {self._output_file}")

        for tag, value in counts.to_dict().items():
            self._counts[tag] += value

        if export_mode.is_final_write():
            dataframe = count_dict_to_dataframe(self._counts)
            if dataframe.is_empty():
                logger().info("Nothing to count.")
                return self._output_file

            dataframe.write_csv(self.__create_path())
            logger().info(f"Counts saved at {self._output_file}")

            self._counts.clear()
        return self._output_file

    def __create_path(self) -> Path:
        output_file = str(self._output_file)
        fixed_file_ending = (
            output_file
            if output_file.lower().endswith(self.get_extension())
            else output_file + self.get_extension()
        )
        path = Path(fixed_file_ending)
        path.parent.mkdir(parents=True, exist_ok=True)
        return path

    def update_end(self, counting_specification: CountingSpecificationDto) -> None:
        pass

    def get_extension(self) -> str:
        return ".csv"


class SimpleExporterFactory(ExporterFactory):
    def __init__(self) -> None:
        self._formats = {
            ExportFormat("CSV", ".csv"): lambda specification: CsvExport(
                export_directory=specification.export_directory,
                export_filename_stem=specification.export_filename_stem,
                interval_in_minutes=(
                    specification.counting_specification.interval_in_minutes
                ),
            )
        }
        self._factories = {
            format.name: factory for format, factory in self._formats.items()
        }

    def get_supported_formats(self) -> Iterable[ExportFormat]:
        return self._formats.keys()

    def create_exporter(self, specification: ExportSpecificationDto) -> Exporter:
        return self._factories[specification.format](specification)


class TagExploder:
    """
    This class creates all combinations of tags for a given ExportSpecificationDto.
    The resulting tags are a cross product of the flows, the modes and the time
    intervals. The list of tags can then be used as the maximum set of tags in the
    export.
    """

    def __init__(self, specification: ExportSpecificationDto):
        self._specification = specification
        self._end = self._specification.counting_specification.end

    def explode(self) -> list[Tag]:
        tags = []
        start_without_seconds = (
            self._specification.counting_specification.start.replace(
                second=0, microsecond=0
            )
        )
        interval = self._specification.counting_specification.interval_in_minutes * 60

        # Round down start time to the nearest interval boundary
        start_timestamp = start_without_seconds.timestamp()
        interval_boundary = (start_timestamp // interval) * interval
        start_at_boundary = start_without_seconds.fromtimestamp(
            interval_boundary, tz=start_without_seconds.tzinfo
        )

        maximum = self._end - start_at_boundary
        duration = int(maximum.total_seconds())
        if self._end.timestamp() % interval == 0:
            duration += 1
        for flow in self._specification.flow_name_info:
            for mode in self._specification.counting_specification.modes:
                for delta in range(0, duration, interval):
                    offset = timedelta(seconds=delta)
                    start = start_at_boundary + offset
                    interval_time = timedelta(seconds=interval)
                    tag = (
                        create_flow_tag(flow.name)
                        .combine(create_mode_tag(mode))
                        .combine(create_timeslot_tag(start, interval_time))
                    )
                    tags.append(tag)
        return tags

    def update_end(self, counting_specification: CountingSpecificationDto) -> None:
        self._end = counting_specification.end


class FillZerosExporter(Exporter):
    def __init__(self, other: Exporter, tag_exploder: TagExploder) -> None:
        self._other = other
        self._tag_exploder = tag_exploder

    def export(self, counts: Count, export_mode: ExportMode) -> Path:
        tags = self._tag_exploder.explode()
        return self._other.export(FillEmptyCount(counts, tags), export_mode)

    def update_end(self, counting_specification: CountingSpecificationDto) -> None:
        self._other.update_end(counting_specification)
        self._tag_exploder.update_end(counting_specification)


class FillZerosExporterFactory(ExporterFactory):
    def __init__(self, other: ExporterFactory) -> None:
        self.other = other

    def get_supported_formats(self) -> Iterable[ExportFormat]:
        return self.other.get_supported_formats()

    def create_exporter(self, specification: ExportSpecificationDto) -> Exporter:
        return FillZerosExporter(
            self.other.create_exporter(specification),
            TagExploder(specification),
        )


class AddSectionInformationExporter(Exporter):
    def __init__(self, other: Exporter, specification: ExportSpecificationDto) -> None:
        self._other = other
        self._specification = specification

    def export(self, counts: Count, export_mode: ExportMode) -> Path:
        flow_info_dict = {
            flow_dto.name: flow_dto for flow_dto in self._specification.flow_name_info
        }
        return self._other.export(
            AddSectionInformation(counts, flow_info_dict), export_mode
        )

    def update_end(self, counting_specification: CountingSpecificationDto) -> None:
        self._other.update_end(counting_specification)


class AddSectionInformationExporterFactory(ExporterFactory):
    def __init__(self, other: ExporterFactory) -> None:
        self.other = other

    def get_supported_formats(self) -> Iterable[ExportFormat]:
        return self.other.get_supported_formats()

    def create_exporter(self, specification: ExportSpecificationDto) -> Exporter:
        return AddSectionInformationExporter(
            self.other.create_exporter(specification), specification
        )


class CacheException(Exception):
    def __init__(
        self,
        message: str,
        output_format: str,
        output_file: str,
        export_mode: ExportMode,
    ) -> None:
        super().__init__(
            message
            + f"Error occurred when exporting {output_format} to {output_file} using"
            + " export mode {export_mode}"
        )


class CachedExporterFactory(ExporterFactory):
    def __init__(self, other: ExporterFactory) -> None:
        self.other = other
        self._cache: dict[tuple[str, str], Exporter] = dict()

    def get_supported_formats(self) -> Iterable[ExportFormat]:
        return self.other.get_supported_formats()

    def create_exporter(self, specification: ExportSpecificationDto) -> Exporter:
        count_specification = specification.counting_specification
        export_mode = count_specification.export_mode
        output_base_path = str(
            count_specification.export_directory
            / count_specification.export_filename_stem
        )

        key = (count_specification.output_format, output_base_path)
        key_exists = key in self._cache.keys()

        exporter: Exporter
        if export_mode.is_first_write():
            if key_exists:
                raise CacheException(
                    "Exporter already exists for format+file upon first write!"
                    + " Maybe previous export was not finished or cache was not"
                    + "cleared properly.",
                    count_specification.output_format,
                    output_base_path,
                    export_mode,
                )

            exporter = self.other.create_exporter(specification)
            self._cache[key] = exporter

        else:
            if not key_exists:
                raise CacheException(
                    "Exporter missing in cache for format+file upon subsequent write!"
                    + "Maybe the cache was cleared too early.",
                    count_specification.output_format,
                    output_base_path,
                    export_mode,
                )
            exporter = self._cache[key]
            exporter.update_end(specification.counting_specification)

        if export_mode.is_final_write():
            del self._cache[key]

        return exporter
