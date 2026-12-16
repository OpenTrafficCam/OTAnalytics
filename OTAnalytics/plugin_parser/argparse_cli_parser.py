from argparse import ArgumentParser

from OTAnalytics.application.analysis.traffic_counting_specification import (
    CountingEvent,
)
from OTAnalytics.application.parser.cli_parser import CliArguments, CliMode, CliParser


class ArgparseCliParser(CliParser):
    """OTAnalytics command line interface argument parser.

    Acts as a wrapper to `argparse.ArgumentParser`.

    Args:
        arg_parser (ArgumentParser | None, optional): the argument parser. A new
            one is created when omitted. It must not default to a shared
            instance: `_setup()` would then re-add every argument to the same
            parser on a second instantiation and raise `ArgumentError`.
    """

    def __init__(self, arg_parser: ArgumentParser | None = None) -> None:
        self._parser = (
            arg_parser if arg_parser is not None else ArgumentParser("OTAnalytics CLI")
        )
        self._setup()

    def _setup(self) -> None:
        """Sets up the argument parser by defining the command line arguments."""
        self._parser.add_argument(
            "--cli",
            action="store_true",
            help="Start OTAnalytics CLI. "
            "If omitted OTAnalytics GUI will be started in a native window.",
            required=False,
        )
        ui_group = self._parser.add_mutually_exclusive_group()
        ui_group.add_argument(
            "--webui",
            action="store_true",
            help="Start OTAnalytics in browser mode.",
            required=False,
        )
        ui_group.add_argument(
            "--ctk",
            action="store_true",
            help="Start the legacy customtkinter GUI (requires the 'ctk' extra).",
            required=False,
        )
        self._parser.add_argument(
            "--cli-mode",
            type=CliMode,
            choices=list(CliMode),
            help="Specify the execution mode of OTAnalytics CLI. "
            + f"Choose from: {list(CliMode)}",
            default=CliMode.BULK,
            required=False,
        )
        self._parser.add_argument(
            "--show-svz",
            action="store_true",
            help="Show SVZ-Tab in OTAnalytics GUI. If omitted the tab will be hidden.",
            required=False,
        )
        self._parser.add_argument(
            "--file-picker-directory",
            type=str,
            help="Path to base folder of file picker in webui.",
            required=False,
        )
        self._parser.add_argument(
            "--config",
            type=str,
            help="Path to otconfig file.",
            required=False,
        )
        self._parser.add_argument(
            "--ottrks",
            nargs="+",
            type=str,
            help="Paths of ottrk files containing tracks.",
            required=False,
        )
        self._parser.add_argument(
            "--otflow",
            type=str,
            help="Otflow file containing sections.",
            required=False,
        )
        self._parser.add_argument(
            "--save-dir",
            type=str,
            help="Save directory of output files.",
            required=False,
        )
        self._parser.add_argument(
            "--save-name",
            type=str,
            help="Name of the otevents file.",
            required=False,
        )
        self._parser.add_argument(
            "--save-suffix",
            type=str,
            help="Name of the suffix to be appended to save name.",
            required=False,
        )
        self._parser.add_argument(
            "--debug",
            action="store_true",
            help="Set log level to DEBUG.",
            required=False,
        )
        self._parser.add_argument(
            "--event-formats",
            nargs="+",
            type=str,
            help=(
                "Formats to export the event list "
                "('otevents' (default), 'csv', 'xlsx')."
            ),
            required=False,
        )
        self._parser.add_argument(
            "--count-intervals",
            nargs="+",
            type=int,
            help="Count intervals in minutes.",
            required=False,
        )
        self._parser.add_argument(
            "--counting-event",
            type=CountingEvent,
            choices=list(CountingEvent),
            help="Event used for aggregating counts. "
            + f"Choose from: {list(CountingEvent)}.",
            required=False,
        )
        self._parser.add_argument(
            "--track-export",
            action="store_true",
            help="Do not export tracks as csv",
            required=False,
        )
        self._parser.add_argument(
            "--track-statistics-export",
            action="store_true",
            help="Do not export track statistics as csv",
            required=False,
        )
        self._parser.add_argument(
            "--geo-track-export",
            action="store_true",
            help=(
                "Export reduced tracks (id, class, geo coordinate, time) "
                "as .geo_tracks.json.bz2 file."
            ),
            required=False,
        )
        self._parser.add_argument(
            "--traffic-statistics",
            action="store_true",
            help="Export traffic statistics. Uses the otconfig settings or defaults.",
            required=False,
        )
        self._parser.add_argument(
            "--traffic-statistics-restore",
            nargs="+",
            type=str,
            help=(
                "Road user assignment CSV files to restore the traffic statistics "
                "state from."
            ),
            required=False,
        )
        self._parser.add_argument(
            "--logfile",
            type=str,
            help="Specify log file directory.",
            required=False,
        )
        self._parser.add_argument(
            "--logfile_overwrite",
            action="store_true",
            help="Overwrite log file if it already exists.",
            required=False,
        )
        self._parser.add_argument(
            "--include-classes",
            nargs="+",
            type=str,
            help=(
                "Whitelist filter to include tracks with given classes. "
                "Classes specified in `--include-classes` are always kept "
                "even if they appear in `--exclude-classes`."
            ),
            required=False,
        )
        self._parser.add_argument(
            "--exclude-classes",
            nargs="+",
            type=str,
            help="Blacklist filter to exclude tracks with given classes.",
            required=False,
        )

    def parse(self) -> CliArguments:
        """Parse and checks for cli arg

        Returns:
            CliArguments: _description_
        """
        args = self._parser.parse_args()
        return CliArguments(
            start_cli=args.cli,
            start_webui=args.webui,
            start_ctk=args.ctk,
            cli_mode=args.cli_mode,
            debug=args.debug,
            logfile_overwrite=args.logfile_overwrite,
            show_svz=args.show_svz,
            file_picker_directory=args.file_picker_directory,
            config_file=args.config,
            track_files=args.ottrks,
            otflow_file=args.otflow,
            save_dir=args.save_dir,
            save_name=args.save_name,
            save_suffix=args.save_suffix,
            event_formats=args.event_formats,
            count_intervals=args.count_intervals,
            counting_event=args.counting_event,
            track_export=args.track_export,
            track_statistics_export=args.track_statistics_export,
            log_file=args.logfile,
            include_classes=args.include_classes,
            exclude_classes=args.exclude_classes,
            geo_track_export=args.geo_track_export,
            traffic_statistics=args.traffic_statistics,
            traffic_statistics_restore_files=args.traffic_statistics_restore,
        )
