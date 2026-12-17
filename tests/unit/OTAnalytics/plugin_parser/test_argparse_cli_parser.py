import sys
from unittest.mock import patch

import pytest

from OTAnalytics.application.config import DEFAULT_TRACK_FILE_TYPE
from OTAnalytics.application.parser.cli_parser import CliArguments, CliMode
from OTAnalytics.plugin_parser.argparse_cli_parser import ArgparseCliParser


class TestArgparseCliParser:
    def test_parse_with_valid_cli_args(self) -> None:
        track_file_1 = f"track_file_1.{DEFAULT_TRACK_FILE_TYPE}"
        track_file_2 = f"track_file_2.{DEFAULT_TRACK_FILE_TYPE}"
        sections_file = "section_file.otflow"
        save_name = "stem"
        save_suffix = "suffix"
        log_file = "path/to/my_log.log"
        csv_format = "csv"
        otevents_format = "otevents"
        config_file = "path/to/config.otconfig"

        cli_args: list[str] = [
            "path",
            "--cli",
            "--cli-mode",
            "bulk",
            "--config",
            config_file,
            "--ottrks",
            track_file_1,
            track_file_2,
            "--otflow",
            sections_file,
            "--save-name",
            save_name,
            "--save-suffix",
            save_suffix,
            "--event-format",
            csv_format,
            otevents_format,
            "--count-intervals",
            "1",
            "15",
            "--track-export",
            "--logfile",
            log_file,
            "--logfile_overwrite",
            "--include-classes",
            "truck",
            "car",
            "--exclude-classes",
            "pedestrian",
        ]
        with patch.object(sys, "argv", cli_args):
            parser = ArgparseCliParser()
            args = parser.parse()
            assert args == CliArguments(
                start_cli=True,
                cli_mode=CliMode.BULK,
                debug=False,
                logfile_overwrite=True,
                track_export=True,
                track_statistics_export=False,
                config_file=config_file,
                track_files=[track_file_1, track_file_2],
                otflow_file=sections_file,
                save_dir=None,
                save_name=save_name,
                save_suffix=save_suffix,
                event_formats=[csv_format, otevents_format],
                count_intervals=[1, 15],
                log_file=log_file,
                include_classes=["truck", "car"],
                exclude_classes=["pedestrian"],
            )


class TestNewExportFlags:
    def test_flags_default_to_false(self) -> None:
        with patch.object(sys, "argv", ["path", "--cli"]):
            args = ArgparseCliParser().parse()

        assert args.geo_track_export is False
        assert args.traffic_statistics is False

    def test_flags_are_parsed(self) -> None:
        argv = ["path", "--cli", "--geo-track-export", "--traffic-statistics"]
        with patch.object(sys, "argv", argv):
            args = ArgparseCliParser().parse()

        assert args.geo_track_export is True
        assert args.traffic_statistics is True

    def test_restore_files_default_to_none(self) -> None:
        with patch.object(sys, "argv", ["path", "--cli"]):
            args = ArgparseCliParser().parse()

        assert args.traffic_statistics_restore_files is None

    def test_restore_files_are_parsed(self) -> None:
        argv = ["path", "--cli", "--traffic-statistics-restore", "a.csv", "b.csv"]
        with patch.object(sys, "argv", argv):
            args = ArgparseCliParser().parse()

        assert args.traffic_statistics_restore_files == ["a.csv", "b.csv"]


class TestUiFlags:
    def test_ctk_flag_sets_start_ctk(self) -> None:
        with patch.object(sys, "argv", ["path", "--ctk"]):
            args = ArgparseCliParser().parse()

        assert args.start_ctk is True
        assert args.start_webui is False

    def test_no_ui_flag_starts_neither_ctk_nor_webui(self) -> None:
        with patch.object(sys, "argv", ["path"]):
            args = ArgparseCliParser().parse()

        assert args.start_ctk is False
        assert args.start_webui is False
        assert args.start_cli is False

    def test_webui_and_ctk_are_mutually_exclusive(self) -> None:
        with patch.object(sys, "argv", ["path", "--webui", "--ctk"]):
            with pytest.raises(SystemExit):
                ArgparseCliParser().parse()
