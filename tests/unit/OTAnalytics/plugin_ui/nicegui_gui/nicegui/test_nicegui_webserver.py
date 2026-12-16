import logging
from collections.abc import Iterator
from dataclasses import dataclass
from unittest.mock import Mock, patch

import pytest

from OTAnalytics.plugin_ui.nicegui_gui.nicegui import nicegui_webserver
from OTAnalytics.plugin_ui.nicegui_gui.nicegui.nicegui_webserver import (
    NiceguiWebserver,
)


@dataclass
class Patched:
    ui: Mock
    uvicorn: Mock
    app: Mock
    reason: Mock


@pytest.fixture
def patched() -> Iterator[Patched]:
    module = nicegui_webserver.__name__
    with (
        patch(f"{module}.ui") as ui,
        patch(f"{module}.uvicorn") as uvicorn,
        patch(f"{module}.nicegui_app") as app,
        patch(f"{module}.add_fonts"),
        patch(f"{module}.native_window_unavailable_reason") as reason,
    ):
        app.native.window_args = {}
        reason.return_value = None
        yield Patched(ui=ui, uvicorn=uvicorn, app=app, reason=reason)


def create_target(native: bool) -> NiceguiWebserver:
    return NiceguiWebserver(
        page_builders=[],
        layout_components=Mock(),
        hostname="localhost",
        port=5000,
        native=native,
    )


class TestNiceguiWebserver:
    def test_browser_mode_runs_uvicorn_on_configured_port(
        self, patched: Patched
    ) -> None:
        create_target(native=False).run()

        patched.ui.run_with.assert_called_once()
        _, kwargs = patched.uvicorn.run.call_args
        assert kwargs == {"host": "localhost", "port": 5000}
        patched.ui.run.assert_not_called()

    def test_native_mode_runs_native_window_without_port(
        self, patched: Patched
    ) -> None:
        create_target(native=True).run()

        patched.ui.run.assert_called_once_with(
            native=True, reload=False, title="OTAnalytics", favicon="📊"
        )
        assert patched.app.native.window_args == {"maximized": True}
        patched.uvicorn.run.assert_not_called()

    def test_native_mode_logs_error_when_window_unavailable(
        self, patched: Patched, caplog: pytest.LogCaptureFixture
    ) -> None:
        patched.reason.return_value = "msg"

        with caplog.at_level(logging.ERROR):
            create_target(native=True).run()

        patched.ui.run.assert_not_called()
        assert "msg" in [r.getMessage() for r in caplog.records]
