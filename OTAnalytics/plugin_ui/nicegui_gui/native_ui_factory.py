"""UI factory for the native window: uses the operating system's file dialogs."""

from collections.abc import Iterable
from pathlib import Path
from typing import Any

from nicegui import app as nicegui_app

from OTAnalytics.plugin_ui.nicegui_gui.ui_factory import NiceGuiUiFactory

FileTypes = Iterable[tuple[str, str | list[str] | tuple[str, ...]]]


def to_pywebview_file_types(filetypes: FileTypes) -> tuple[str, ...]:
    """Convert tkinter-like file types to pywebview's 'Description (*.a;*.b)'."""
    converted: list[str] = []
    for description, patterns in filetypes:
        pattern_list = [patterns] if isinstance(patterns, str) else list(patterns)
        globs = [f"*.{pattern.lstrip('*').lstrip('.')}" for pattern in pattern_list]
        converted.append(f"{description} ({';'.join(globs)})")
    return tuple(converted)


async def _create_file_dialog(**kwargs: Any) -> tuple[str, ...] | str | None:
    window = nicegui_app.native.main_window
    if window is None:
        raise RuntimeError("Native file dialogs require the native window.")
    return await window.create_file_dialog(**kwargs)


class NativeUiFactory(NiceGuiUiFactory):
    async def askopenfilename(
        self,
        title: str,
        filetypes: list[tuple[str, str]],
        defaultextension: str,
        extension_options: dict[str, list[str] | None] | None = None,
    ) -> str:
        import webview

        result = await _create_file_dialog(
            dialog_type=webview.FileDialog.OPEN,
            allow_multiple=False,
            file_types=to_pywebview_file_types(filetypes),
        )
        if not result:
            return ""
        return result if isinstance(result, str) else result[0]

    async def askopenfilenames(
        self,
        title: str,
        filetypes: FileTypes,
        extension_options: dict[str, list[str] | None] | None = None,
    ) -> list[Path]:
        import webview

        result = await _create_file_dialog(
            dialog_type=webview.FileDialog.OPEN,
            allow_multiple=True,
            file_types=to_pywebview_file_types(filetypes),
        )
        if not result:
            return []
        paths = [result] if isinstance(result, str) else result
        return [Path(path) for path in paths]

    async def ask_for_save_file_path(
        self,
        title: str,
        filetypes: list[tuple[str, str]],
        defaultextension: str,
        initialfile: str,
        initialdir: Path,
    ) -> Path:
        import webview

        save_filename = initialfile
        if not Path(initialfile).suffix:
            save_filename += defaultextension
        result = await _create_file_dialog(
            dialog_type=webview.FileDialog.SAVE,
            directory=str(initialdir),
            save_filename=save_filename,
            file_types=to_pywebview_file_types(filetypes),
        )
        if not result:
            return Path("")
        path = Path(result if isinstance(result, str) else result[0])
        if not path.suffix:
            path = path.with_suffix(defaultextension)
        return path
