import sys
from unittest.mock import Mock

import pytest

from OTAnalytics.plugin_ui.nicegui_gui.nicegui import native_support
from OTAnalytics.plugin_ui.nicegui_gui.nicegui.native_support import (
    NATIVE_WINDOW_ERROR,
    native_window_unavailable_reason,
)


def find_only(*available: str) -> Mock:
    return Mock(side_effect=lambda name: Mock() if name in available else None)


@pytest.fixture
def linux(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    return monkeypatch


class TestNativeWindowUnavailableReason:
    def test_linux_without_display_is_unavailable(
        self, linux: pytest.MonkeyPatch
    ) -> None:
        linux.setattr(native_support, "find_spec", find_only("gi", "qtpy"))

        reason = native_window_unavailable_reason()

        assert reason is not None
        assert reason.startswith(NATIVE_WINDOW_ERROR)

    def test_linux_without_gtk_and_qt_is_unavailable(
        self, linux: pytest.MonkeyPatch
    ) -> None:
        linux.setenv("DISPLAY", ":0")
        linux.setattr(native_support, "find_spec", find_only())

        reason = native_window_unavailable_reason()

        assert reason is not None
        assert reason.startswith(NATIVE_WINDOW_ERROR)

    def test_linux_with_display_and_gtk_is_available(
        self, linux: pytest.MonkeyPatch
    ) -> None:
        linux.setenv("DISPLAY", ":0")
        linux.setattr(native_support, "find_spec", find_only("gi"))

        assert native_window_unavailable_reason() is None

    def test_linux_with_wayland_and_qt_is_available(
        self, linux: pytest.MonkeyPatch
    ) -> None:
        linux.setenv("WAYLAND_DISPLAY", "wayland-0")
        linux.setattr(native_support, "find_spec", find_only("qtpy"))

        assert native_window_unavailable_reason() is None

    def test_macos_is_available(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(sys, "platform", "darwin")

        assert native_window_unavailable_reason() is None

    def test_missing_pywebview_is_unavailable(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(sys, "platform", "darwin")
        monkeypatch.setitem(sys.modules, "webview", None)

        reason = native_window_unavailable_reason()

        assert reason is not None
        assert reason.startswith(NATIVE_WINDOW_ERROR)
