from unittest.mock import MagicMock, Mock

import pytest

from OTAnalytics.application.resources.resource_manager import (
    CANCEL_SECTION_GEOMETRY_HOTKEY_VALUE,
    HotKeys,
    ResourceManager,
)
from OTAnalytics.plugin_ui.nicegui_gui.pages.canvas_and_files_form.editor_toolbar import (  # noqa
    DISABLED_CLASS,
    EditorToolbar,
)


@pytest.fixture
def buttons(toolbar_ui: MagicMock) -> tuple[MagicMock, MagicMock]:
    finish, cancel = MagicMock(), MagicMock()
    toolbar_ui.button.side_effect = [finish, cancel]
    return finish, cancel


def create_resource_manager() -> Mock:
    resource_manager = Mock(spec=ResourceManager)
    resource_manager.get_hotkey.side_effect = lambda key: (
        CANCEL_SECTION_GEOMETRY_HOTKEY_VALUE
        if key == HotKeys.CANCEL_SECTION_GEOMETRY_HOTKEY
        else None
    )
    return resource_manager


def create_toolbar(
    on_cancel_key: Mock | None = None,
) -> tuple[EditorToolbar, Mock, Mock]:
    on_finish, on_cancel = Mock(), Mock()
    toolbar = EditorToolbar(
        create_resource_manager(), on_finish, on_cancel, on_cancel_key or Mock()
    )
    toolbar.build()
    return toolbar, on_finish, on_cancel


class TestEditorToolbar:
    def test_buttons_run_the_given_actions(
        self, toolbar_ui: MagicMock, buttons: tuple[MagicMock, MagicMock]
    ) -> None:
        _, on_finish, on_cancel = create_toolbar()

        finish_call, cancel_call = toolbar_ui.button.call_args_list
        assert finish_call.kwargs["on_click"] is on_finish
        assert cancel_call.kwargs["on_click"] is on_cancel

    def test_buttons_are_hidden_after_build(
        self, buttons: tuple[MagicMock, MagicMock]
    ) -> None:
        create_toolbar()

        for button in buttons:
            button.set_visibility.assert_called_once_with(False)

    def test_show_and_hide(self, buttons: tuple[MagicMock, MagicMock]) -> None:
        toolbar, _, _ = create_toolbar()

        toolbar.show(True)
        assert toolbar.is_shown
        for button in buttons:
            button.set_visibility.assert_called_with(True)

        toolbar.show(False)
        assert not toolbar.is_shown
        for button in buttons:
            button.set_visibility.assert_called_with(False)

    def test_unchanged_visibility_is_not_sent_again(
        self, buttons: tuple[MagicMock, MagicMock]
    ) -> None:
        toolbar, _, _ = create_toolbar()

        toolbar.show(False)

        buttons[0].set_visibility.assert_called_once()

    def test_finish_looks_disabled_without_enough_points(
        self, buttons: tuple[MagicMock, MagicMock]
    ) -> None:
        toolbar, _, _ = create_toolbar()
        finish, _ = buttons

        toolbar.show(True, finish_enabled=False)
        finish.classes.assert_called_with(add=DISABLED_CLASS)

        toolbar.show(True, finish_enabled=True)
        finish.classes.assert_called_with(remove=DISABLED_CLASS)

    def test_cancel_key_on_a_focused_button_runs_the_cancel_key_action(
        self, toolbar_ui: MagicMock, buttons: tuple[MagicMock, MagicMock]
    ) -> None:
        """The page's keyboard handler ignores keys on focused buttons."""
        on_cancel_key = Mock()
        create_toolbar(on_cancel_key)
        row = toolbar_ui.row.return_value.classes.return_value.mark.return_value

        row.on.assert_called_once()
        event, handler = row.on.call_args.args
        js_handler = row.on.call_args.kwargs["js_handler"]
        assert event == "keydown"
        assert f'e.key === "{CANCEL_SECTION_GEOMETRY_HOTKEY_VALUE}"' in js_handler
        assert "Enter" not in js_handler

        handler(Mock())
        on_cancel_key.assert_called_once_with()
