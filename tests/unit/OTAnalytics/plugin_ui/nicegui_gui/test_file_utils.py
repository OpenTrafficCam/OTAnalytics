from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

import webview
from nicegui import app

from OTAnalytics.plugin_ui.nicegui_gui.file_utils import select_output_directory

PICKER = "OTAnalytics.plugin_ui.nicegui_gui.file_utils.LocalFilePicker"


def create_window(result: object) -> Mock:
    window = Mock()
    window.create_file_dialog = AsyncMock(return_value=result)
    return window


class TestSelectOutputDirectory:
    async def test_native_mode_uses_folder_dialog(self) -> None:
        window = create_window(("/out",))
        callback = Mock()

        with patch.object(app.native, "main_window", window), patch(PICKER) as picker:
            await select_output_directory(Path("/start"), callback)

        callback.assert_called_once_with("/out")
        picker.assert_not_called()
        _, kwargs = window.create_file_dialog.call_args
        assert kwargs["dialog_type"] == webview.FileDialog.FOLDER
        assert kwargs["directory"] == str(Path("/start"))

    async def test_native_mode_cancel_keeps_directory(self) -> None:
        callback = Mock()

        with (
            patch.object(app.native, "main_window", create_window(None)),
            patch(PICKER) as picker,
        ):
            await select_output_directory(Path("/start"), callback)

        callback.assert_not_called()
        picker.assert_not_called()

    async def test_browser_mode_uses_local_file_picker(self, tmp_path: Path) -> None:
        callback = Mock()

        with (
            patch.object(app.native, "main_window", None),
            patch(PICKER, return_value=AsyncMock(return_value=[tmp_path])()) as picker,
        ):
            await select_output_directory(tmp_path, callback)

        picker.assert_called_once()
        callback.assert_called_once_with(str(tmp_path))
