"""Check whether the NiceGUI UI can be opened in a native window."""

import os
import sys
from importlib.util import find_spec

NATIVE_WINDOW_ERROR = (
    "Native window could not be opened. Start OTAnalytics with --webui or "
    "install the GTK/Qt packages required by pywebview."
)


def native_window_unavailable_reason() -> str | None:
    """Return why the native window cannot be opened, or None if it can.

    pywebview opens the window in a spawned child process. When that process
    fails, NiceGUI exits without a message. Therefore, the known requirements
    are checked up front in the main process.
    """
    try:
        import webview  # noqa: F401
    except ImportError:
        return f"{NATIVE_WINDOW_ERROR} (pywebview is not installed)"
    if sys.platform.startswith("linux"):
        if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
            return f"{NATIVE_WINDOW_ERROR} (no display available)"
        if find_spec("gi") is None and find_spec("qtpy") is None:
            return f"{NATIVE_WINDOW_ERROR} (neither GTK nor Qt is installed)"
    return None
