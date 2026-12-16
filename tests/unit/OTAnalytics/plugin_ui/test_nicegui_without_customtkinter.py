import subprocess
import sys


def test_nicegui_application_imports_without_customtkinter() -> None:
    """customtkinter is an optional extra; NiceGUI must not depend on it."""
    code = (
        "import sys; sys.modules['customtkinter'] = None\n"
        "import OTAnalytics.plugin_ui.nicegui_application\n"
        "import OTAnalytics.plugin_ui.application_starter\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True
    )

    assert result.returncode == 0, result.stderr
