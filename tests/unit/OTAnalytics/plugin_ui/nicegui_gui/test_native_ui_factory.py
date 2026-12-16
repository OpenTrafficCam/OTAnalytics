from collections.abc import Iterator
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

import pytest
import webview
from nicegui import app

from OTAnalytics.plugin_ui.nicegui_gui.native_ui_factory import (
    NativeUiFactory,
    to_pywebview_file_types,
)


@pytest.fixture
def main_window() -> Iterator[Mock]:
    window = Mock()
    window.create_file_dialog = AsyncMock(return_value=None)
    with patch.object(app.native, "main_window", window):
        yield window


def create_target() -> NativeUiFactory:
    return NativeUiFactory(
        Mock(),
        get_count_intervals=Mock(),
        get_counting_event=Mock(),
        get_save_name=Mock(),
        get_save_suffix=Mock(),
    )


class TestToPywebviewFileTypes:
    def test_single_glob_pattern(self) -> None:
        assert to_pywebview_file_types([("Tracks", "*.ottrk")]) == ("Tracks (*.ottrk)",)

    def test_several_patterns(self) -> None:
        assert to_pywebview_file_types([("Tracks", ["*.ottrk", ".ottrk.bz2"])]) == (
            "Tracks (*.ottrk;*.ottrk.bz2)",
        )

    def test_dot_extension(self) -> None:
        assert to_pywebview_file_types([("Flow", ".otflow")]) == ("Flow (*.otflow)",)


class TestAskOpenFilename:
    async def test_returns_chosen_file(self, main_window: Mock) -> None:
        main_window.create_file_dialog.return_value = ("/a/b.otflow",)

        result = await create_target().askopenfilename(
            "title", [("Flow", "*.otflow")], ".otflow"
        )

        assert result == "/a/b.otflow"
        _, kwargs = main_window.create_file_dialog.call_args
        assert kwargs["dialog_type"] == webview.FileDialog.OPEN
        assert kwargs["allow_multiple"] is False
        assert kwargs["file_types"] == ("Flow (*.otflow)",)

    async def test_cancel_returns_empty_string(self, main_window: Mock) -> None:
        result = await create_target().askopenfilename(
            "title", [("Flow", "*.otflow")], ".otflow"
        )

        assert result == ""


class TestAskOpenFilenames:
    async def test_returns_chosen_files(self, main_window: Mock) -> None:
        main_window.create_file_dialog.return_value = ("/a/1.ottrk", "/a/2.ottrk")

        result = await create_target().askopenfilenames(
            "title", [("Tracks", "*.ottrk")]
        )

        assert result == [Path("/a/1.ottrk"), Path("/a/2.ottrk")]
        _, kwargs = main_window.create_file_dialog.call_args
        assert kwargs["dialog_type"] == webview.FileDialog.OPEN
        assert kwargs["allow_multiple"] is True

    async def test_cancel_returns_no_files(self, main_window: Mock) -> None:
        result = await create_target().askopenfilenames(
            "title", [("Tracks", "*.ottrk")]
        )

        assert result == []


class TestAskForSaveFilePath:
    async def ask(self) -> Path:
        return await create_target().ask_for_save_file_path(
            "title", [("Events", "*.csv")], ".csv", "out", Path("/d")
        )

    async def test_opens_save_dialog_with_initial_file(self, main_window: Mock) -> None:
        await self.ask()

        _, kwargs = main_window.create_file_dialog.call_args
        assert kwargs["dialog_type"] == webview.FileDialog.SAVE
        assert kwargs["directory"] == "/d"
        assert kwargs["save_filename"] == "out.csv"

    async def test_appends_default_extension(self, main_window: Mock) -> None:
        main_window.create_file_dialog.return_value = "/d/out"

        assert await self.ask() == Path("/d/out.csv")

    async def test_accepts_tuple_result(self, main_window: Mock) -> None:
        main_window.create_file_dialog.return_value = ("/d/x.csv",)

        assert await self.ask() == Path("/d/x.csv")

    async def test_cancel_returns_empty_path(self, main_window: Mock) -> None:
        assert await self.ask() == Path("")
