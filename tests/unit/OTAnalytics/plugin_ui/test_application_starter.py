import logging
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

from OTAnalytics.plugin_ui.application_starter import ApplicationStarter

NICEGUI_STARTER = (
    "OTAnalytics.plugin_ui.application_starter.OtAnalyticsNiceGuiApplicationStarter"
)
CTK_STARTER = "OTAnalytics.plugin_ui.ctk_application.OtAnalyticsCtkApplicationStarter"


def create_target(
    start_ctk: bool = False, start_webui: bool = False
) -> ApplicationStarter:
    target = ApplicationStarter()
    target.__dict__["run_config"] = Mock(
        start_cli=False,
        start_ctk=start_ctk,
        start_webui=start_webui,
        log_file=Path("x.log"),
        logfile_overwrite=True,
        debug=False,
    )
    target._setup_logger = Mock()  # type: ignore[method-assign]
    target._startup_config_is_valid = Mock(  # type: ignore[method-assign]
        return_value=True
    )
    return target


class TestApplicationStarter:
    def test_no_flag_starts_nicegui(self) -> None:
        with patch(NICEGUI_STARTER) as nicegui, patch(CTK_STARTER) as ctk:
            create_target().start()

        nicegui.return_value.start.assert_called_once()
        ctk.assert_not_called()

    def test_webui_starts_nicegui(self) -> None:
        with patch(NICEGUI_STARTER) as nicegui:
            create_target(start_webui=True).start()

        nicegui.return_value.start.assert_called_once()

    def test_ctk_flag_starts_ctk(self) -> None:
        with patch(NICEGUI_STARTER) as nicegui, patch(CTK_STARTER) as ctk:
            create_target(start_ctk=True).start()

        ctk.return_value.start.assert_called_once()
        nicegui.assert_not_called()

    def test_missing_customtkinter_logs_install_hint(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        error = ModuleNotFoundError(
            "No module named 'customtkinter'", name="customtkinter"
        )
        with patch(CTK_STARTER, side_effect=error), caplog.at_level(logging.ERROR):
            create_target(start_ctk=True).start()

        messages = [r.getMessage() for r in caplog.records if r.levelname == "ERROR"]
        assert any("ctk" in m and "customtkinter" in m for m in messages)

    def test_other_missing_module_is_not_swallowed(self) -> None:
        error = ModuleNotFoundError("No module named 'foo'", name="foo")
        with patch(CTK_STARTER, side_effect=error):
            with pytest.raises(ModuleNotFoundError):
                create_target(start_ctk=True).start()
