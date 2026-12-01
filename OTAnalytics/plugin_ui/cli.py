import asyncio
from abc import ABC, abstractmethod
from datetime import datetime
from pathlib import Path
from typing import AsyncIterator, Iterable

from OTAnalytics.application.analysis.road_user_assignment import (
    RoadUserAssignmentRepository,
)
from OTAnalytics.application.analysis.traffic_counting import ExportCounts, ExportMode
from OTAnalytics.application.analysis.traffic_counting_specification import (
    CountingSpecificationDto,
)
from OTAnalytics.application.config import (
    DEFAULT_SECTIONS_FILE_TYPE,
    DEFAULT_TRACK_FILE_TYPE,
)
from OTAnalytics.application.logger import logger
from OTAnalytics.application.parser.cli_parser import CliParseError
from OTAnalytics.application.parser.track_parser import TrackParser
from OTAnalytics.application.run_configuration import RunConfiguration
from OTAnalytics.application.state import TracksMetadata, VideosMetadata
from OTAnalytics.application.track_input_source import OttrkFileInputSource
from OTAnalytics.application.use_cases.apply_cli_cuts import ApplyCliCuts
from OTAnalytics.application.use_cases.create_events import CreateEvents
from OTAnalytics.application.use_cases.export_events import (
    EventExportSpecification,
    EventListExporterProvider,
)
from OTAnalytics.application.use_cases.flow_repository import AddFlow
from OTAnalytics.application.use_cases.geo_track_export import (
    ExportGeoTracks,
    GeoTrackExportSpecification,
)
from OTAnalytics.application.use_cases.load_track_files import (
    PARSING_DESCRIPTION,
    PARSING_UNIT,
)
from OTAnalytics.application.use_cases.road_user_assignment_export import (
    ExportRoadUserAssignments,
    ExportSpecification,
)
from OTAnalytics.application.use_cases.section_repository import (
    AddSection,
    GetAllSections,
)
from OTAnalytics.application.use_cases.track_export import (
    ExportTracks,
    TrackExportSpecification,
    TrackFileFormat,
)
from OTAnalytics.application.use_cases.track_repository import (
    AddAllTracks,
    ClearAllTracks,
    GetAllTrackIds,
)
from OTAnalytics.application.use_cases.track_statistics_export import (
    ExportTrackStatistics,
    TrackStatisticsExportSpecification,
)
from OTAnalytics.application.use_cases.traffic_statistics_export import (
    ExportTrafficStatistics,
    TrafficStatisticsExportSpecification,
)
from OTAnalytics.domain.event import EventRepository
from OTAnalytics.domain.flow import Flow
from OTAnalytics.domain.orthophoto import OrthophotoError
from OTAnalytics.domain.progress import ProgressbarBuilder
from OTAnalytics.domain.section import Section
from OTAnalytics.domain.track_dataset.track_dataset import TrackDataset
from OTAnalytics.domain.track_repository import TrackRepositoryEvent
from OTAnalytics.plugin_parser.otvision_parser import OttrkFormatFixer
from OTAnalytics.plugin_parser.road_user_assignment_export import CSV_FORMAT
from OTAnalytics.plugin_parser.streaming_parser import StreamTrackParser
from OTAnalytics.plugin_track_input_source.single_batch import (
    SingleBatchOttrkFileInputSource,
)


class SectionsFileDoesNotExist(Exception):
    pass


class InvalidSectionFileType(Exception):
    pass


class OTAnalyticsCli(ABC):
    """The OTAnalytics command line interface."""

    def __init__(
        self,
        run_config: RunConfiguration,
        event_repository: EventRepository,
        assignement_repository: RoadUserAssignmentRepository,
        add_section: AddSection,
        get_all_sections: GetAllSections,
        add_flow: AddFlow,
        create_events: CreateEvents,
        export_counts: ExportCounts,
        provide_eventlist_exporter: EventListExporterProvider,
        apply_cli_cuts: ApplyCliCuts,
        add_all_tracks: AddAllTracks,
        get_all_track_ids: GetAllTrackIds,
        clear_all_tracks: ClearAllTracks,
        tracks_metadata: TracksMetadata,
        videos_metadata: VideosMetadata,
        export_tracks: ExportTracks,
        export_road_user_assignments: ExportRoadUserAssignments,
        export_track_statistics: ExportTrackStatistics,
        export_traffic_statistics: ExportTrafficStatistics | None = None,
        export_geo_tracks: ExportGeoTracks | None = None,
    ) -> None:
        self._validate_cli_args(run_config)
        self._run_config = run_config

        self._event_repository = event_repository
        self._assignment_repository = assignement_repository
        self._add_section = add_section
        self._get_all_sections = get_all_sections
        self._add_flow = add_flow
        self._create_events = create_events
        self._export_counts = export_counts
        self._provide_eventlist_exporter = provide_eventlist_exporter

        self._apply_cli_cuts = apply_cli_cuts
        self._add_all_tracks = add_all_tracks
        self._get_all_track_ids = get_all_track_ids
        self._clear_all_tracks = clear_all_tracks
        self._tracks_metadata = tracks_metadata
        self._videos_metadata = videos_metadata

        self._export_tracks = export_tracks
        self._export_road_user_assignments = export_road_user_assignments
        self._export_track_statistics = export_track_statistics
        self._export_traffic_statistics = export_traffic_statistics
        # Starts of the videos whose time range was already passed as covered to
        # the traffic statistics export. Only newly added videos are covered by
        # later exports, so gaps between videos stay uncovered.
        self._traffic_statistics_reported_videos: set[datetime] = set()
        self._export_geo_tracks = export_geo_tracks

    async def start(self) -> None:
        """Start analysis."""
        try:
            sections = self._run_config.sections
            flows = self._run_config.flows

            self._prepare_analysis(sections, flows)
            await self._run_analysis(self.ottrk_file_input_source)
            await self._export_analysis(sections, ExportMode.create(True, True))

        except OrthophotoError as cause:
            # Counting Geo-only Track Files in pixel space would silently give
            # wrong numbers (every detection sits at 0, 0), so stop instead.
            logger().error(str(cause))
            raise
        except Exception as cause:
            logger().exception(cause, exc_info=True)
        finally:
            await self._after()

    def _add_sections(self, sections: Iterable[Section]) -> None:
        """Add sections to section repository."""
        for section in sections:
            self._add_section(section)

    def _add_flows(self, flows: Iterable[Flow]) -> None:
        """Add flows to flow repository."""
        for flow in flows:
            self._add_flow(flow)

    def _prepare_analysis(
        self, sections: Iterable[Section], flows: Iterable[Flow]
    ) -> None:
        """Clear track and event repository, setup given sections and flows."""
        self._clear_all_tracks()
        self._event_repository.clear()
        self._add_sections(sections)
        self._add_flows(flows)

    @abstractmethod
    async def _run_analysis(self, input_source: OttrkFileInputSource) -> None:
        raise NotImplementedError

    @property
    @abstractmethod
    def ottrk_file_input_source(self) -> OttrkFileInputSource:
        raise NotImplementedError

    async def _export_analysis(
        self, sections: Iterable[Section], export_mode: ExportMode
    ) -> None:
        """Export events, counts and tracks."""
        export_directory = self._run_config.save_dir
        export_filename_stem = self._run_config.save_stem
        if self._run_config.do_events:
            await self._export_events(
                export_directory=export_directory,
                export_filename_stem=export_filename_stem,
                sections=sections,
                export_mode=export_mode,
            )

        if self._run_config.do_counting:
            await self._do_export_counts(
                export_directory=export_directory,
                export_filename_stem=export_filename_stem,
                export_mode=export_mode,
            )

        if (
            self._run_config.traffic_statistics is not None
            and self._export_traffic_statistics is not None
        ):
            await self._do_export_traffic_statistics(
                export_directory=export_directory,
                export_filename_stem=export_filename_stem,
                export_mode=export_mode,
            )

        if self._run_config.do_export_geo_tracks and (
            self._export_geo_tracks is not None
        ):
            await self._do_export_geo_tracks(
                export_directory=export_directory,
                export_filename_stem=export_filename_stem,
            )

        if self._run_config.do_export_tracks:
            await self._do_export_tracks(
                export_directory=export_directory,
                export_filename_stem=export_filename_stem,
                export_mode=export_mode,
            )

        if self._run_config.do_export_track_statistics:
            await self._do_export_track_statistics(
                export_directory=export_directory,
                export_filename_stem=export_filename_stem,
                export_mode=export_mode,
            )

    @staticmethod
    def _validate_cli_args(run_config: RunConfiguration) -> None:
        """Validates the command line arguments passed.

        Args:
            run_config (RunConfiguration): the run configuration to be validated.

        Raises:
            CliParseError: if no track file has been passed.
            CliParseError: if no otflow file has been passed.
        """

        if not run_config.track_files:
            raise CliParseError("No ottrk files passed. Abort analysis.")

        if not run_config.config_file and not run_config.otflow:
            raise CliParseError("No otflow or otconfig file passed. Abort analysis.")

    @staticmethod
    def _get_ottrk_files(files: Iterable[Path]) -> set[Path]:
        """Parse ottrk files.

        Files that do not exist will be skipped.

        Args:
            files (list[str]): ottrk files to be parsed

        Returns:
            list[Path]: the ottrk files.
        """
        ottrk_files: set[Path] = set()
        for file in files:
            ottrk_file = file.expanduser()
            if ottrk_file.is_dir():
                files_in_directory = ottrk_file.rglob(f"*.{DEFAULT_TRACK_FILE_TYPE}")
                ottrk_files.update(files_in_directory)
                continue

            if (
                not ottrk_file.exists()
                or ottrk_file.suffix != f".{DEFAULT_TRACK_FILE_TYPE}"
            ):
                logger().warning(
                    f"Ottrk file'{ottrk_file}' does not exist. Skipping file."
                )
                continue

            ottrk_files.add(ottrk_file)
        return ottrk_files

    @staticmethod
    def _get_sections_file(file: str) -> Path:
        """Parse sections file.

        Args:
            file (str): the sections file to be parsed

        Raises:
            SectionFileDoesNotExist: if sections file does not exist

        Returns:
            Path: the sections file.
        """
        sections_file = Path(file).expanduser()
        if not sections_file.exists():
            raise SectionsFileDoesNotExist(
                f"Sections file '{sections_file}' does not exist. "
                "Unable to run analysis."
            )
        if sections_file.suffix != f".{DEFAULT_SECTIONS_FILE_TYPE}":
            raise InvalidSectionFileType(
                f"Sections file {sections_file} has wrong file type. "
                "Unable to run analysis."
            )

        return sections_file

    async def _export_events(
        self,
        export_directory: Path,
        export_filename_stem: str,
        sections: Iterable[Section],
        export_mode: ExportMode,
    ) -> None:
        events = self._event_repository.get_all()

        for event_format in self._run_config.event_formats:
            event_list_exporter = self._provide_eventlist_exporter(event_format)
            event_export_specification = EventExportSpecification(
                export_directory=export_directory,
                export_filename_stem=export_filename_stem,
                export_mode=export_mode,
            )

            actual_save_path = await asyncio.to_thread(
                event_list_exporter.export, events, sections, event_export_specification
            )
            logger().info(f"Event list saved at '{actual_save_path}'")
            await self._after_event_file_export(actual_save_path)

        specification = ExportSpecification(
            export_directory=export_directory,
            export_filename_stem=export_filename_stem,
            format=CSV_FORMAT.name,
            export_mode=export_mode,
        )
        assignment_file = await asyncio.to_thread(
            self._export_road_user_assignments.export, specification
        )
        logger().info(f"Road user assignment saved at '{assignment_file}'")
        await self._after_road_user_assignment_export(assignment_file)

    async def _after_event_file_export(self, event_file: Path) -> None:
        """Hook to execute after event file export."""
        pass

    async def _after_road_user_assignment_export(
        self, road_user_assignment_file: Path
    ) -> None:
        """Hook to execute after road user assignment export."""
        pass

    async def _do_export_counts(
        self, export_directory: Path, export_filename_stem: str, export_mode: ExportMode
    ) -> None:
        logger().info("Create counts ...")
        self._tracks_metadata.notify_tracks(
            TrackRepositoryEvent.create_added(self._get_all_track_ids())
        )
        start = self._videos_metadata.first_video_start
        end = self._videos_metadata.last_video_end
        modes = self._tracks_metadata.filtered_detection_classifications

        if start is None:
            raise ValueError("start is None but has to be defined for exporting counts")
        if end is None:
            raise ValueError("end is None but has to be defined for exporting counts")
        if modes is None:
            raise ValueError("modes is None but has to be defined for exporting counts")
        for count_interval in self._run_config.count_intervals:
            counting_specification = CountingSpecificationDto(
                start=start,
                end=end,
                modes=list(modes),
                interval_in_minutes=count_interval,
                export_directory=export_directory,
                export_filename_stem=export_filename_stem,
                output_format="CSV",
                export_mode=export_mode,
                counting_event=self._run_config.counting_event,
            )
            output_file = await asyncio.to_thread(
                self._export_counts.export, counting_specification
            )
            await self._after_count_export(output_file)

    async def _after_count_export(self, counts_file: Path) -> None:
        """Hook to execute after counts export."""
        pass

    async def _do_export_traffic_statistics(
        self, export_directory: Path, export_filename_stem: str, export_mode: ExportMode
    ) -> None:
        config = self._run_config.traffic_statistics
        if config is None or self._export_traffic_statistics is None:
            return
        logger().info("Create traffic statistics ...")
        videos = self._videos_metadata.get_all()
        if not videos:
            raise ValueError(
                "No video metadata available but it has to be defined for "
                "exporting traffic statistics"
            )
        new_videos = [
            video
            for video in videos
            if video.start not in self._traffic_statistics_reported_videos
        ]
        specification = TrafficStatisticsExportSpecification(
            export_directory=export_directory,
            export_filename_stem=export_filename_stem,
            config=config,
            counting_event=self._run_config.counting_event,
            covered_ranges=[(video.start, video.end) for video in new_videos],
            export_mode=export_mode,
        )
        files = await asyncio.to_thread(
            self._export_traffic_statistics.export, specification
        )
        self._traffic_statistics_reported_videos.update(
            video.start for video in new_videos
        )
        await self._after_traffic_statistics_export(files)

    async def _after_traffic_statistics_export(self, files: list[Path]) -> None:
        """Hook to execute after traffic statistics export."""
        pass

    async def _do_export_geo_tracks(
        self, export_directory: Path, export_filename_stem: str
    ) -> None:
        if self._export_geo_tracks is None:
            return
        logger().info("Create geo tracks ...")
        specification = GeoTrackExportSpecification(
            export_directory=export_directory,
            export_filename_stem=export_filename_stem,
        )
        geo_track_file = await asyncio.to_thread(
            self._export_geo_tracks.export, specification
        )
        await self._after_geo_track_export(geo_track_file)

    async def _after_geo_track_export(self, geo_track_file: Path | None) -> None:
        """Hook to execute after geo track export."""
        pass

    async def _do_export_tracks(
        self,
        export_directory: Path,
        export_filename_stem: str,
        export_mode: ExportMode,
    ) -> None:
        logger().info("Start tracks export")
        specification = TrackExportSpecification(
            export_directory=export_directory,
            export_filename_stem=export_filename_stem,
            export_format=[TrackFileFormat.CSV, TrackFileFormat.OTTRK],
            export_mode=export_mode,
        )
        await asyncio.to_thread(self._export_tracks.export, specification)
        logger().info("Finished tracks export")
        await self._after_track_export(export_directory, export_filename_stem)

    async def _after_track_export(
        self, export_directory: Path, export_filename_stem: str
    ) -> None:
        """Hook to execute after tracks export."""
        pass

    async def _do_export_track_statistics(
        self,
        export_directory: Path,
        export_filename_stem: str,
        export_mode: ExportMode,
    ) -> None:
        logger().info("Create track statistics ...")
        specification = TrackStatisticsExportSpecification(
            export_directory=export_directory,
            export_filename_stem=export_filename_stem,
            format="CSV",
            export_mode=export_mode,
        )
        output_file = await asyncio.to_thread(
            self._export_track_statistics.export, specification
        )
        await self._after_track_statistics_export(output_file)

    async def _after_track_statistics_export(self, track_statistics_file: Path) -> None:
        pass

    async def _after(self) -> None:
        """Hook to execute after everything is done."""
        pass


class OTAnalyticsBulkCli(OTAnalyticsCli):
    @property
    def ottrk_file_input_source(self) -> OttrkFileInputSource:
        return SingleBatchOttrkFileInputSource(
            format_fixer=OttrkFormatFixer(), track_files=self._run_config.track_files
        )

    def __init__(
        self,
        run_config: RunConfiguration,
        event_repository: EventRepository,
        assignment_repository: RoadUserAssignmentRepository,
        add_section: AddSection,
        get_all_sections: GetAllSections,
        add_flow: AddFlow,
        create_events: CreateEvents,
        export_counts: ExportCounts,
        provide_eventlist_exporter: EventListExporterProvider,
        apply_cli_cuts: ApplyCliCuts,
        add_all_tracks: AddAllTracks,
        get_all_track_ids: GetAllTrackIds,
        clear_all_tracks: ClearAllTracks,
        tracks_metadata: TracksMetadata,
        videos_metadata: VideosMetadata,
        export_tracks: ExportTracks,
        export_road_user_assignments: ExportRoadUserAssignments,
        export_track_statistics: ExportTrackStatistics,
        track_parser: TrackParser,
        progressbar: ProgressbarBuilder,
        export_traffic_statistics: ExportTrafficStatistics | None = None,
        export_geo_tracks: ExportGeoTracks | None = None,
    ) -> None:
        super().__init__(
            run_config,
            event_repository,
            assignment_repository,
            add_section,
            get_all_sections,
            add_flow,
            create_events,
            export_counts,
            provide_eventlist_exporter,
            apply_cli_cuts,
            add_all_tracks,
            get_all_track_ids,
            clear_all_tracks,
            tracks_metadata,
            videos_metadata,
            export_tracks,
            export_road_user_assignments,
            export_track_statistics,
            export_traffic_statistics,
            export_geo_tracks,
        )
        self._track_parser = track_parser
        self._progressbar = progressbar

    async def _run_analysis(self, input_source: OttrkFileInputSource) -> None:
        """Run analysis."""
        await self._parse_tracks(input_source)
        self._apply_cli_cuts.apply(
            self._get_all_sections(), preserve_cutting_sections=True
        )
        logger().info("Create event list ...")
        self._create_events()
        logger().info("Event list created.")

    async def _parse_tracks(self, input_source: OttrkFileInputSource) -> None:
        """Parse all track files in one step and add their tracks at once.

        Adding the tracks of each file on its own would merge them with all tracks
        added before, which grows quadratically with the number of files.

        The parser reports nothing until all files are parsed, so the files are
        completed afterwards. The start and end of parsing are logged as well,
        because progressbars that only decorate a sequence show nothing here.
        """
        track_files = []
        async for track_file in input_source.produce():
            track_files.append(track_file)
        if not track_files:
            return

        logger().info(f"Parsing {len(track_files)} track files ...")
        progress = self._progressbar.start(
            PARSING_DESCRIPTION, PARSING_UNIT, len(track_files)
        )
        try:
            parse_result = self._track_parser.parse_files(track_files)
            for track_file in track_files:
                progress.complete(track_file.name)
        finally:
            progress.close()
        logger().info(f"Parsed {len(track_files)} track files.")
        self._add_all_tracks(parse_result.tracks)
        for detection_metadata in parse_result.detections_metadata:
            self._tracks_metadata.update_detection_classes(
                detection_metadata.detection_classes
            )
        for video_metadata in parse_result.videos_metadata:
            self._videos_metadata.update(video_metadata)


class OTAnalyticsStreamCli(OTAnalyticsCli):
    @property
    def ottrk_file_input_source(self) -> OttrkFileInputSource:
        return SingleBatchOttrkFileInputSource(
            format_fixer=OttrkFormatFixer(),
            track_files=self._run_config.track_files,
        )

    def __init__(
        self,
        run_config: RunConfiguration,
        event_repository: EventRepository,
        assignment_repository: RoadUserAssignmentRepository,
        add_section: AddSection,
        get_all_sections: GetAllSections,
        add_flow: AddFlow,
        create_events: CreateEvents,
        export_counts: ExportCounts,
        export_track_statistics: ExportTrackStatistics,
        provide_eventlist_exporter: EventListExporterProvider,
        apply_cli_cuts: ApplyCliCuts,
        add_all_tracks: AddAllTracks,
        get_all_track_ids: GetAllTrackIds,
        clear_all_tracks: ClearAllTracks,
        tracks_metadata: TracksMetadata,
        videos_metadata: VideosMetadata,
        export_tracks: ExportTracks,
        export_road_user_assignments: ExportRoadUserAssignments,
        track_parser: StreamTrackParser,
        export_traffic_statistics: ExportTrafficStatistics | None = None,
        export_geo_tracks: ExportGeoTracks | None = None,
    ) -> None:
        super().__init__(
            run_config,
            event_repository,
            assignment_repository,
            add_section,
            get_all_sections,
            add_flow,
            create_events,
            export_counts,
            provide_eventlist_exporter,
            apply_cli_cuts,
            add_all_tracks,
            get_all_track_ids,
            clear_all_tracks,
            tracks_metadata,
            videos_metadata,
            export_tracks,
            export_road_user_assignments,
            export_track_statistics,
            export_traffic_statistics,
            export_geo_tracks,
        )
        self._track_parser = track_parser

    async def _parse_track_stream(
        self, input_source: OttrkFileInputSource
    ) -> AsyncIterator[TrackDataset]:
        self._track_parser.register_tracks_metadata(self._tracks_metadata)
        self._track_parser.register_videos_metadata(self._videos_metadata)

        return self._track_parser.parse(input_source)

    async def _run_analysis(self, input_source: OttrkFileInputSource) -> None:
        """Run analysis."""
        sections = self._run_config.sections
        is_first = True

        track_stream = await self._parse_track_stream(input_source)

        async for track_ds, is_last in self._iter_with_is_last(track_stream):
            self._add_all_tracks(track_ds)

            self._apply_cli_cuts.apply(
                self._get_all_sections(), preserve_cutting_sections=True
            )

            logger().info("Create event list ...")
            self._create_events()
            logger().info("Event list created.")

            export_mode = ExportMode.create(is_first, flush=is_last)

            await super()._export_analysis(sections, export_mode)

            self._clear_all_tracks()
            self._event_repository.clear()
            self._assignment_repository.clear()

            is_first = False
            if is_last:
                logger().info("Stream CLI reached last chunk.")

    @staticmethod
    async def _iter_with_is_last(
        stream: AsyncIterator[TrackDataset],
    ) -> AsyncIterator[tuple[TrackDataset, bool]]:
        iterator = aiter(stream)
        try:
            current = await anext(iterator)
        except StopAsyncIteration:
            return
        async for item in iterator:
            yield current, False
            current = item
        yield current, True

    async def _export_analysis(
        self, sections: Iterable[Section], export_mode: ExportMode
    ) -> None:
        pass
