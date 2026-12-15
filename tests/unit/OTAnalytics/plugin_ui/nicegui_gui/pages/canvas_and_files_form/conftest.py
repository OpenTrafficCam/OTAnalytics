from collections.abc import Iterator
from unittest.mock import MagicMock, patch

import pytest

EDITOR_TOOLBAR_UI = (
    "OTAnalytics.plugin_ui.nicegui_gui.pages.canvas_and_files_form.editor_toolbar.ui"
)


@pytest.fixture(autouse=True)
def toolbar_ui() -> Iterator[MagicMock]:
    """The toolbar builds its own elements, which need no page in these tests."""
    with patch(EDITOR_TOOLBAR_UI) as mock_ui:
        yield mock_ui
