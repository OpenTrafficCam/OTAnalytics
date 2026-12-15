"""Tests dragging the track reference point within the bounding box."""

from unittest.mock import Mock

from nicegui import events, ui
from nicegui.testing import User

from OTAnalytics.application.resources.resource_manager import ResourceManager
from OTAnalytics.domain.geometry import RelativeOffsetCoordinate
from OTAnalytics.plugin_ui.nicegui_gui.forms.offset_form import (
    MARKER_OFFSET_BOX,
    MARKER_OFFSET_POINT,
    MARKER_OFFSET_X_VALUE,
    MARKER_OFFSET_Y_VALUE,
    OffsetForm,
)

ENDPOINT = "/test-offset"


async def open_form(user: User, target: OffsetForm) -> None:
    @ui.page(ENDPOINT)
    def page() -> None:
        target.build()

    await user.open(ENDPOINT)


def pointer(user: User, event: str, x: float, y: float) -> None:
    """Send a pointer event at a position relative to the box."""
    assert user.client is not None
    box = user.find(marker=MARKER_OFFSET_BOX).elements.pop()
    with user.client:
        for listener in box._event_listeners.values():
            if listener.type == event:
                arguments = events.GenericEventArguments(
                    sender=box, client=user.client, args={"x": x, "y": y}
                )
                events.handle_event(listener.handler, arguments)


def point_position(user: User) -> tuple[str, str]:
    point = user.find(marker=MARKER_OFFSET_POINT).elements.pop()
    return point._style["left"], point._style["top"]


def value_text(user: User, marker: str) -> str:
    label = user.find(marker=marker).elements.pop()
    assert isinstance(label, ui.label)
    return label.text


class TestOffsetForm:
    async def test_shows_the_initial_offset(
        self, user: User, resource_manager: ResourceManager
    ) -> None:
        target = OffsetForm(
            resource_manager, initial_offset=RelativeOffsetCoordinate(0.5, 1.0)
        )

        await open_form(user, target)

        assert point_position(user) == ("50%", "100%")
        assert value_text(user, MARKER_OFFSET_X_VALUE) == "0.5"
        assert value_text(user, MARKER_OFFSET_Y_VALUE) == "1.0"

    async def test_labels_both_axes_with_ticks(
        self, user: User, resource_manager: ResourceManager
    ) -> None:
        await open_form(user, OffsetForm(resource_manager))

        ticks = user.find(kind=ui.label).elements
        tick_labels = [tick.text for tick in ticks if "ota-offset-tick" in tick.classes]
        assert len(tick_labels) == 2 * 11
        labelled = sorted(label for label in tick_labels if label)
        assert labelled == ["0", "0", "0.5", "0.5", "1", "1"]
        await user.should_see("x")
        await user.should_see("y")

    async def test_has_no_sliders(
        self, user: User, resource_manager: ResourceManager
    ) -> None:
        await open_form(user, OffsetForm(resource_manager))

        await user.should_not_see(kind=ui.slider)

    async def test_point_follows_the_drag(
        self, user: User, resource_manager: ResourceManager
    ) -> None:
        on_change = Mock()
        target = OffsetForm(resource_manager, on_offset_change=on_change)
        await open_form(user, target)

        pointer(user, "pointerdown", 0.2, 0.5)
        pointer(user, "pointermove", 0.3, 0.8)

        assert point_position(user) == ("30%", "80%")
        assert value_text(user, MARKER_OFFSET_X_VALUE) == "0.3"
        assert value_text(user, MARKER_OFFSET_Y_VALUE) == "0.8"
        on_change.assert_not_called()

    async def test_applies_the_offset_when_dropped(
        self, user: User, resource_manager: ResourceManager
    ) -> None:
        on_change = Mock()
        target = OffsetForm(resource_manager, on_offset_change=on_change)
        await open_form(user, target)

        pointer(user, "pointerdown", 0.2, 0.5)
        pointer(user, "pointerup", 0.4, 0.9)

        assert target.offset == RelativeOffsetCoordinate(0.4, 0.9)
        on_change.assert_called_once()

    async def test_ignores_moves_after_the_drop(
        self, user: User, resource_manager: ResourceManager
    ) -> None:
        """A throttled move may arrive after the pointer was released."""
        target = OffsetForm(resource_manager)
        await open_form(user, target)

        pointer(user, "pointerdown", 0.2, 0.5)
        pointer(user, "pointerup", 0.4, 0.9)
        pointer(user, "pointermove", 0.1, 0.1)

        assert target.offset == RelativeOffsetCoordinate(0.4, 0.9)
        assert point_position(user) == ("40%", "90%")

    async def test_keeps_the_point_inside_the_box(
        self, user: User, resource_manager: ResourceManager
    ) -> None:
        target = OffsetForm(resource_manager)
        await open_form(user, target)

        pointer(user, "pointerdown", -0.3, 1.4)
        pointer(user, "pointerup", -0.3, 1.4)

        assert target.offset == RelativeOffsetCoordinate(0.0, 1.0)

    async def test_snaps_to_steps_of_a_tenth(
        self, user: User, resource_manager: ResourceManager
    ) -> None:
        target = OffsetForm(resource_manager)
        await open_form(user, target)

        pointer(user, "pointerdown", 0.12345, 0.6789)
        pointer(user, "pointermove", 0.26, 0.64)

        assert point_position(user) == ("30%", "60%")

        pointer(user, "pointerup", 0.12345, 0.6789)

        assert target.offset == RelativeOffsetCoordinate(0.1, 0.7)
        assert point_position(user) == ("10%", "70%")

    async def test_follows_an_offset_set_from_outside(
        self, user: User, resource_manager: ResourceManager
    ) -> None:
        """E.g. the offset of the selected section."""
        on_change = Mock()
        target = OffsetForm(resource_manager, on_offset_change=on_change)
        await open_form(user, target)

        target.set_offset(RelativeOffsetCoordinate(0.1, 0.9))

        assert point_position(user) == ("10%", "90%")
        assert value_text(user, MARKER_OFFSET_Y_VALUE) == "0.9"
        on_change.assert_not_called()
