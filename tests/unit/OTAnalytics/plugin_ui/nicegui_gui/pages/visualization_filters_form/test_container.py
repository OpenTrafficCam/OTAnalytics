"""Tests the form before its page has been built.

#Requirement https://openproject.platomo.de/wp/10325
"""

from dataclasses import dataclass
from datetime import datetime, timezone
from unittest.mock import Mock

import pytest
from nicegui import ui
from nicegui.element import Element
from nicegui.testing import User

from OTAnalytics.adapter_ui.default_values import SUPPORTED_FORMATS
from OTAnalytics.adapter_ui.dto import DateRangeDto
from OTAnalytics.application.resources.resource_manager import (
    GeneralKeys,
    VisualizationFiltersKeys,
)
from OTAnalytics.domain.date import (
    DateRange,
    validate_date,
    validate_hour,
    validate_minute,
    validate_second,
)
from OTAnalytics.plugin_ui.nicegui_gui.nicegui.theme.global_theme import (
    VALID_FIELD_CLASS,
)
from OTAnalytics.plugin_ui.nicegui_gui.pages.visualization_filters_form.container import (  # noqa
    MARKER_CLASS_FILTER_BUTTON,
    MARKER_CLASS_SWATCH,
    MARKER_FILTER_BY_DATE_BUTTON,
    MARKER_FILTER_BY_DATE_CHECKBOX,
    MARKER_FILTER_END_DATE_INPUT,
    MARKER_FILTER_END_TIME_INPUT,
    MARKER_FILTER_RANGE_LABEL,
    MARKER_FILTER_START_DATE_INPUT,
    MARKER_FILTER_START_TIME_INPUT,
    MARKER_NEXT_DATE_BUTTON,
    MARKER_NEXT_EVENT_BUTTON,
    MARKER_NEXT_FRAMES_BUTTON,
    MARKER_NEXT_SECONDS_BUTTON,
    MARKER_PREV_DATE_BUTTON,
    MARKER_PREV_EVENT_BUTTON,
    MARKER_PREV_FRAMES_BUTTON,
    MARKER_PREV_SECONDS_BUTTON,
    MARKER_STEP_EVENT,
    MARKER_STEP_FRAMES,
    MARKER_STEP_SECONDS,
    MARKER_TIME_BAR,
    MARKER_TIMELINE_WINDOW,
    FilterClassificationForm,
    VisualizationFiltersForm,
    timeline_ticks,
    timeline_window,
)

APPLY = "Apply from resources"
RESET = "Reset from resources"
TITLE = "Filter tracks by date"
CHOOSE = "Choose date range"
FROM = "From"
TO = "To"
FIRST = "First detection occurrence"
LAST = "Last detection occurrence"
INVALID = "datetime is not valid."
INVALID_DATE = "Date must be of format: 'yyyy-mm-dd'"
INVALID_HOUR = "Hour must be a digit in range [0,23]"
INVALID_MINUTE = "Minute must be a digit in range [0,59]"
INVALID_SECOND = "Second must be a digit in range [0,59]"
START_NOT_BEFORE_END = "Start must be before end."
LABELS = {
    GeneralKeys.LABEL_APPLY: APPLY,
    GeneralKeys.LABEL_RESET: RESET,
    VisualizationFiltersKeys.LABEL_FILTER_BY_DATE_TITLE: TITLE,
    VisualizationFiltersKeys.LABEL_CHOOSE_DATE_RANGE: CHOOSE,
    VisualizationFiltersKeys.LABEL_DATE_RANGE_FROM: FROM,
    VisualizationFiltersKeys.LABEL_DATE_RANGE_TO: TO,
    VisualizationFiltersKeys.LABEL_FIRST_DETECTION_OCCURRENCE: FIRST,
    VisualizationFiltersKeys.LABEL_LAST_DETECTION_OCCURRENCE: LAST,
    VisualizationFiltersKeys.MESSAGE_INVALID_DATETIME: INVALID,
    VisualizationFiltersKeys.MESSAGE_INVALID_DATE_FORMAT: INVALID_DATE,
    VisualizationFiltersKeys.MESSAGE_INVALID_HOUR: INVALID_HOUR,
    VisualizationFiltersKeys.MESSAGE_INVALID_MINUTE: INVALID_MINUTE,
    VisualizationFiltersKeys.MESSAGE_INVALID_SECOND: INVALID_SECOND,
    VisualizationFiltersKeys.MESSAGE_START_NOT_BEFORE_END: START_NOT_BEFORE_END,
    VisualizationFiltersKeys.LABEL_STEP_SECONDS: "{seconds} s",
    VisualizationFiltersKeys.LABEL_STEP_FRAMES: "{frames} frames",
}

A_RANGE: DateRangeDto = {"start_date": "2023-05-24", "end_date": "2023-05-25"}
NO_RANGE: DateRangeDto = {"start_date": "", "end_date": ""}


@dataclass
class Given:
    resource_manager: Mock
    view_model: Mock


def create_given() -> Given:
    resource_manager = Mock()
    resource_manager.get.side_effect = lambda key: LABELS.get(key, "label")
    view_model = Mock()
    view_model.get_skip_seconds.return_value = 1
    view_model.get_skip_frames.return_value = 1
    view_model.get_first_detection_occurrence.return_value = None
    view_model.get_last_detection_occurrence.return_value = None
    view_model.get_filter_tracks_by_date_setting.return_value = DateRange(None, None)
    view_model.validate_date.side_effect = lambda value: any(
        validate_date(value, date_format) for date_format in SUPPORTED_FORMATS
    )
    view_model.validate_hour.side_effect = lambda value: (
        value.isdigit() and (validate_hour(int(value)))
    )
    view_model.validate_minute.side_effect = lambda value: (
        value.isdigit() and (validate_minute(int(value)))
    )
    view_model.validate_second.side_effect = lambda value: (
        value.isdigit() and (validate_second(int(value)))
    )
    return Given(resource_manager=resource_manager, view_model=view_model)


def create_target(given: Given) -> VisualizationFiltersForm:
    """The form as the application first has it: constructed, not yet built."""
    return VisualizationFiltersForm(given.resource_manager, given.view_model)


class TestBeforeThePageIsBuilt:
    def test_introduces_itself_to_the_view_model(self) -> None:
        """
        #Requirement https://openproject.platomo.de/wp/10325
        """
        given = create_given()

        target = create_target(given)

        given.view_model.set_filter_frame.assert_called_once_with(target)

    @pytest.mark.parametrize(
        "call",
        [
            lambda form: form.update_date_range(A_RANGE),
            lambda form: form.update_date_range(NO_RANGE),
            lambda form: form.enable_filter_by_date_button(),
            lambda form: form.disable_filter_by_date_button(),
            lambda form: form.enable_filter_by_class_button(),
            lambda form: form.disable_filter_by_class_button(),
            lambda form: form.set_active_color_on_filter_by_date_button(),
            lambda form: form.set_inactive_color_on_filter_by_date_button(),
            lambda form: form.set_active_color_on_filter_by_class_button(),
            lambda form: form.set_inactive_color_on_filter_by_class_button(),
        ],
    )
    def test_the_view_model_can_call_it_without_raising(self, call) -> None:  # type: ignore[no-untyped-def] # noqa: E501
        """Each of these reaches a widget that only `build()` creates. Before
        this fix, `update_date_range` raised `AttributeError` and took the whole
        startup with it.

        #Requirement https://openproject.platomo.de/wp/10325

        @bug by randy-seng
        """
        target = create_target(create_given())

        call(target)

    def test_offers_no_general_buttons_yet(self) -> None:
        """
        #Requirement https://openproject.platomo.de/wp/10325
        """
        target = create_target(create_given())

        assert target.get_general_buttons() == []


TIME_BAR_ORDER = [
    MARKER_FILTER_BY_DATE_CHECKBOX,
    MARKER_FILTER_BY_DATE_BUTTON,
    MARKER_PREV_DATE_BUTTON,
    MARKER_FILTER_RANGE_LABEL,
    MARKER_NEXT_DATE_BUTTON,
    MARKER_PREV_EVENT_BUTTON,
    MARKER_NEXT_EVENT_BUTTON,
    MARKER_PREV_SECONDS_BUTTON,
    MARKER_NEXT_SECONDS_BUTTON,
    MARKER_PREV_FRAMES_BUTTON,
    MARKER_NEXT_FRAMES_BUTTON,
]
FILTER_BY_CLASS = "Filter by classification"


def descendants(element: Element) -> list[Element]:
    result = []
    for child in element.default_slot.children:
        result.append(child)
        result.extend(descendants(child))
    return result


def first_marker(element: Element) -> str | None:
    return next((m for m in element._markers if m in TIME_BAR_ORDER), None)


class TestTimeBar:
    async def test_shows_controls_in_one_row_in_workflow_order(
        self, user: User
    ) -> None:
        target = create_target(create_given())

        @ui.page("/test")
        def page() -> None:
            target.build()

        await user.open("/test")

        time_bar = user.find(marker=MARKER_TIME_BAR).elements.pop()
        markers = [
            marker
            for element in descendants(time_bar)
            if (marker := first_marker(element)) is not None
        ]
        assert markers == TIME_BAR_ORDER

    async def test_has_no_class_filter(self, user: User) -> None:
        given = create_given()
        given.resource_manager.get.side_effect = lambda key: (
            FILTER_BY_CLASS
            if key == VisualizationFiltersKeys.BUTTON_FILTER_BY_CLASSIFICATION
            else LABELS.get(key, "label")
        )
        target = create_target(given)

        @ui.page("/test")
        def page() -> None:
            target.build()

        await user.open("/test")

        await user.should_not_see(FILTER_BY_CLASS)


class TestStepButtonsOnBuild:
    async def test_build_asks_the_view_model_for_the_button_states(
        self, user: User
    ) -> None:
        """Videos loaded before the page is built must not leave the buttons off.

        #Requirement https://openproject.platomo.de/wp/10710
        """
        given = create_given()
        target = create_target(given)
        given.view_model.set_video_control_frame.reset_mock()

        @ui.page("/test")
        def page() -> None:
            target.build()

        await user.open("/test")

        given.view_model.set_video_control_frame.assert_called_once_with(target)
        assert len(target.get_general_buttons()) == 6


def date_filter_checkbox(user: User) -> ui.checkbox:
    checkbox = user.find(marker=MARKER_FILTER_BY_DATE_CHECKBOX).elements.pop()
    assert isinstance(checkbox, ui.checkbox)
    return checkbox


def date_buttons_enabled(user: User) -> list[bool]:
    buttons = [
        user.find(marker=marker).elements.pop()
        for marker in (
            MARKER_FILTER_BY_DATE_BUTTON,
            MARKER_PREV_DATE_BUTTON,
            MARKER_NEXT_DATE_BUTTON,
        )
    ]
    assert all(isinstance(button, ui.button) for button in buttons)
    return [button.enabled for button in buttons if isinstance(button, ui.button)]


class TestDateFilterCheckbox:
    async def test_is_checked_when_the_view_model_enables_the_date_filter(
        self, user: User
    ) -> None:
        """Stepping to the next event sets the default date filter.

        #Requirement https://openproject.platomo.de/wp/10710
        """
        given = create_given()
        target = await open_time_bar(user, given)

        target.enable_filter_by_date_button()

        assert date_filter_checkbox(user).value is True
        given.view_model.enable_filter_track_by_date.assert_not_called()

    async def test_is_unchecked_when_the_view_model_disables_the_date_filter(
        self, user: User
    ) -> None:
        """
        #Requirement https://openproject.platomo.de/wp/10710
        """
        given = create_given()
        target = await open_time_bar(user, given)
        target.enable_filter_by_date_button()

        target.disable_filter_by_date_button()

        assert date_filter_checkbox(user).value is False
        given.view_model.disable_filter_track_by_date.assert_not_called()

    async def test_shows_a_date_filter_enabled_before_the_page_is_built(
        self, user: User
    ) -> None:
        """
        #Requirement https://openproject.platomo.de/wp/10710
        """
        given = create_given()
        target = create_target(given)
        target.enable_filter_by_date_button()

        @ui.page("/test")
        def page() -> None:
            target.build()

        await user.open("/test")

        assert date_filter_checkbox(user).value is True
        assert date_buttons_enabled(user) == [True, True, True]

    async def test_clicking_it_still_enables_the_date_filter(self, user: User) -> None:
        """
        #Requirement https://openproject.platomo.de/wp/10710
        """
        given = create_given()
        await open_time_bar(user, given)

        user.find(marker=MARKER_FILTER_BY_DATE_CHECKBOX).click()

        given.view_model.enable_filter_track_by_date.assert_called_once()


FIRST_DETECTION = datetime(2024, 5, 14, 7, 0, 0)
LAST_DETECTION = datetime(2024, 5, 14, 8, 0, 0)


async def open_time_bar(user: User, given: Given) -> VisualizationFiltersForm:
    target = create_target(given)

    @ui.page("/test")
    def page() -> None:
        target.build()

    await user.open("/test")
    return target


def given_with_detections(window: DateRange) -> Given:
    given = create_given()
    given.view_model.get_first_detection_occurrence.return_value = FIRST_DETECTION
    given.view_model.get_last_detection_occurrence.return_value = LAST_DETECTION
    given.view_model.get_filter_tracks_by_date_setting.return_value = window
    return given


class TestTimeline:
    def test_window_is_placed_between_first_and_last_detection(self) -> None:
        window = timeline_window(
            FIRST_DETECTION,
            LAST_DETECTION,
            datetime(2024, 5, 14, 7, 15),
            datetime(2024, 5, 14, 7, 20),
        )

        assert window == pytest.approx((25.0, 100 / 12))

    def test_open_bounds_reach_first_and_last_detection(self) -> None:
        assert timeline_window(FIRST_DETECTION, LAST_DETECTION, None, None) == (
            0.0,
            100.0,
        )

    def test_without_detections_there_is_no_window(self) -> None:
        assert timeline_window(None, None, None, None) is None

    def test_ticks_split_the_detections_evenly(self) -> None:
        assert timeline_ticks(FIRST_DETECTION, LAST_DETECTION) == [
            "07:00",
            "07:15",
            "07:30",
            "07:45",
            "08:00",
        ]

    def test_ticks_show_the_day_for_more_than_a_day(self) -> None:
        ticks = timeline_ticks(FIRST_DETECTION, datetime(2024, 5, 16, 7, 0))

        assert ticks[0] == "14.05. 07:00"
        assert ticks[-1] == "16.05. 07:00"

    async def test_shows_the_current_window(self, user: User) -> None:
        given = given_with_detections(
            DateRange(datetime(2024, 5, 14, 7, 15), datetime(2024, 5, 14, 7, 20))
        )
        target = await open_time_bar(user, given)

        target.update_date_range(A_RANGE)

        window = user.find(marker=MARKER_TIMELINE_WINDOW).elements.pop()
        assert window._style["left"] == "25.000%"
        assert window._style["width"] == "8.333%"
        assert window.visible
        await user.should_see("07:45")

    async def test_hides_the_window_without_detections(self, user: User) -> None:
        given = create_given()
        given.view_model.get_first_detection_occurrence.return_value = None
        given.view_model.get_last_detection_occurrence.return_value = None
        given.view_model.get_filter_tracks_by_date_setting.return_value = DateRange(
            None, None
        )

        await open_time_bar(user, given)

        await user.should_not_see(marker=MARKER_TIMELINE_WINDOW)


def step_text(user: User, marker: str) -> str:
    step = user.find(marker=marker).elements.pop()
    assert isinstance(step, ui.button)
    return step.text


class TestStepGroups:
    @pytest.mark.parametrize(
        "previous, step, next",
        [
            (MARKER_PREV_EVENT_BUTTON, MARKER_STEP_EVENT, MARKER_NEXT_EVENT_BUTTON),
            (
                MARKER_PREV_SECONDS_BUTTON,
                MARKER_STEP_SECONDS,
                MARKER_NEXT_SECONDS_BUTTON,
            ),
            (MARKER_PREV_FRAMES_BUTTON, MARKER_STEP_FRAMES, MARKER_NEXT_FRAMES_BUTTON),
        ],
    )
    async def test_group_the_step_between_its_buttons(
        self, user: User, previous: str, step: str, next: str
    ) -> None:
        await open_time_bar(user, given_with_detections(DateRange(None, None)))

        label = user.find(marker=step).elements.pop()
        assert label.parent_slot is not None
        group = label.parent_slot.parent
        assert "ota-stepgroup" in group.classes
        children = group.default_slot.children
        assert previous in children[0]._markers
        assert children[1] is label
        assert next in children[2]._markers

    async def test_show_the_step_sizes(self, user: User) -> None:
        given = given_with_detections(DateRange(None, None))
        given.view_model.get_skip_seconds.return_value = 2
        given.view_model.get_skip_frames.return_value = 5

        await open_time_bar(user, given)

        assert step_text(user, MARKER_STEP_SECONDS) == "2 s"
        assert step_text(user, MARKER_STEP_FRAMES) == "5 frames"

    async def test_changing_a_step_size_updates_its_label(self, user: User) -> None:
        given = given_with_detections(DateRange(None, None))
        target = await open_time_bar(user, given)

        target._input_seconds.set_value(10)

        given.view_model.update_skip_time.assert_called_with(10, 1)
        assert step_text(user, MARKER_STEP_SECONDS) == "10 s"


BICYCLE = "bicycle"
CAR = "car"
TRUCK = "truck"
ALL_CLASSES = [BICYCLE, CAR, TRUCK]
PALETTE = {BICYCLE: "lime", CAR: "blue", TRUCK: "#FF0000"}
CLASSES = "Classes"
ALL = "All"
NONE = "None"
CLASS_LABELS = {
    VisualizationFiltersKeys.BUTTON_CLASSES: CLASSES,
    VisualizationFiltersKeys.BUTTON_ALL_CLASSES: ALL,
    VisualizationFiltersKeys.BUTTON_NO_CLASSES: NONE,
}


async def open_class_legend(
    user: User, given: Given, selection: list[str] | None
) -> None:
    given.resource_manager.get.side_effect = lambda key: CLASS_LABELS.get(
        key, LABELS.get(key, "label")
    )
    given.view_model.get_classes.return_value = ALL_CLASSES
    given.view_model.get_class_filter_selection.return_value = selection
    palette = Mock()
    palette.get.return_value = PALETTE
    target = FilterClassificationForm(given.resource_manager, given.view_model, palette)

    @ui.page("/test")
    def page() -> None:
        target.build()

    await user.open("/test")
    user.find(marker=MARKER_CLASS_FILTER_BUTTON).click()
    await user.should_see(BICYCLE)


def checked_classes(user: User) -> list[str]:
    return sorted(
        checkbox.text
        for checkbox in user.find(kind=ui.checkbox).elements
        if checkbox.value
    )


class TestClassLegend:
    async def test_shows_the_current_selection(self, user: User) -> None:
        given = create_given()
        await open_class_legend(user, given, selection=[CAR, TRUCK])

        assert checked_classes(user) == [CAR, TRUCK]

    async def test_without_selection_all_classes_are_checked(self, user: User) -> None:
        given = create_given()
        await open_class_legend(user, given, selection=None)

        assert checked_classes(user) == ALL_CLASSES

    async def test_shows_a_swatch_in_the_class_color(self, user: User) -> None:
        given = create_given()
        await open_class_legend(user, given, selection=None)

        swatch_colors = sorted(
            str(element._style.get("background-color"))
            for element in user.find(marker=MARKER_CLASS_SWATCH).elements
        )
        assert swatch_colors == sorted(PALETTE.values())

    async def test_unchecking_a_class_applies_the_filter_at_once(
        self, user: User
    ) -> None:
        given = create_given()
        await open_class_legend(user, given, selection=None)

        user.find(kind=ui.checkbox, content=BICYCLE).click()

        given.view_model.apply_filter_tracks_by_class.assert_called_once_with(
            {CAR, TRUCK}
        )

    async def test_checking_an_unselected_class_adds_only_that_class(
        self, user: User
    ) -> None:
        given = create_given()
        await open_class_legend(user, given, selection=[CAR])

        user.find(kind=ui.checkbox, content=TRUCK).click()

        given.view_model.apply_filter_tracks_by_class.assert_called_once_with(
            {CAR, TRUCK}
        )

    async def test_checking_every_class_turns_the_filter_off(self, user: User) -> None:
        given = create_given()
        await open_class_legend(user, given, selection=[CAR, TRUCK])

        user.find(kind=ui.checkbox, content=BICYCLE).click()

        given.view_model.reset_filter_tracks_by_class.assert_called_once_with()
        given.view_model.apply_filter_tracks_by_class.assert_not_called()

    async def test_all_turns_the_filter_off(self, user: User) -> None:
        given = create_given()
        await open_class_legend(user, given, selection=[CAR])

        user.find(ALL).click()

        given.view_model.reset_filter_tracks_by_class.assert_called_once_with()
        assert checked_classes(user) == ALL_CLASSES

    async def test_none_hides_every_class(self, user: User) -> None:
        given = create_given()
        await open_class_legend(user, given, selection=None)

        user.find(NONE).click()

        given.view_model.apply_filter_tracks_by_class.assert_called_once_with(set())
        assert checked_classes(user) == []

    async def test_reopening_shows_classes_loaded_meanwhile(self, user: User) -> None:
        given = create_given()
        await open_class_legend(user, given, selection=None)
        given.view_model.get_classes.return_value = [*ALL_CLASSES, "pedestrian"]

        user.find(marker=MARKER_CLASS_FILTER_BUTTON).click()

        await user.should_see("pedestrian")


FIRST_OCCURRENCE = datetime(2023, 5, 24, 8, 0, 0, tzinfo=timezone.utc)
LAST_OCCURRENCE = datetime(2023, 5, 24, 9, 30, 15, tzinfo=timezone.utc)
FILTER_START = datetime(2023, 5, 24, 8, 15, 0, tzinfo=timezone.utc)
FILTER_END = datetime(2023, 5, 24, 8, 45, 30, tzinfo=timezone.utc)


async def open_date_dialog(
    user: User,
    given: Given,
    current: DateRange = DateRange(None, None),
    first: datetime | None = FIRST_OCCURRENCE,
    last: datetime | None = LAST_OCCURRENCE,
) -> None:
    given.view_model.get_first_detection_occurrence.return_value = first
    given.view_model.get_last_detection_occurrence.return_value = last
    given.view_model.get_filter_tracks_by_date_setting.return_value = current
    target = create_target(given)

    @ui.page("/test")
    def page() -> None:
        target.open_range_dialog()

    await user.open("/test")
    await user.should_see(APPLY)


def find_input(user: User, marker: str) -> ui.input:
    return user.find(kind=ui.input, marker=marker).elements.pop()


def input_value(user: User, marker: str) -> object:
    return find_input(user, marker).value


def set_input(user: User, marker: str, value: str) -> None:
    find_input(user, marker).value = value


def date_dialog_is_open(user: User) -> bool:
    return user.find(kind=ui.dialog).elements.pop().value


class TestDateRangeDialog:
    """The dialog matches FilterTracksByDatePopup of the customtkinter GUI."""

    async def test_shows_title_and_instruction(self, user: User) -> None:
        await open_date_dialog(user, create_given())

        await user.should_see(TITLE)
        await user.should_see(CHOOSE)
        await user.should_see(FROM)
        await user.should_see(TO)

    async def test_shows_first_and_last_detection_occurrence(self, user: User) -> None:
        await open_date_dialog(user, create_given())

        await user.should_see(f"{FIRST}: 2023-05-24 08:00:00")
        await user.should_see(f"{LAST}: 2023-05-24 09:30:15")

    async def test_shows_occurrence_labels_without_detections(self, user: User) -> None:
        await open_date_dialog(user, create_given(), first=None, last=None)

        await user.should_see(f"{FIRST}:")
        await user.should_see(f"{LAST}:")

    async def test_presets_the_current_filter(self, user: User) -> None:
        await open_date_dialog(
            user, create_given(), current=DateRange(FILTER_START, FILTER_END)
        )

        assert input_value(user, MARKER_FILTER_START_DATE_INPUT) == FILTER_START.date()
        assert input_value(user, MARKER_FILTER_START_TIME_INPUT) == FILTER_START.time()
        assert input_value(user, MARKER_FILTER_END_DATE_INPUT) == FILTER_END.date()
        assert input_value(user, MARKER_FILTER_END_TIME_INPUT) == FILTER_END.time()

    async def test_presets_detection_occurrences_without_filter(
        self, user: User
    ) -> None:
        await open_date_dialog(user, create_given())

        assert (
            input_value(user, MARKER_FILTER_START_TIME_INPUT) == FIRST_OCCURRENCE.time()
        )
        assert input_value(user, MARKER_FILTER_END_TIME_INPUT) == LAST_OCCURRENCE.time()

    async def test_apply_applies_the_entered_range_and_closes(self, user: User) -> None:
        given = create_given()
        await open_date_dialog(user, given, current=DateRange(FILTER_START, FILTER_END))

        user.find(APPLY).click()

        given.view_model.apply_filter_tracks_by_date.assert_called_once_with(
            DateRange(FILTER_START, FILTER_END)
        )
        assert not date_dialog_is_open(user)

    async def test_empty_fields_apply_an_open_range(self, user: User) -> None:
        given = create_given()
        await open_date_dialog(user, given, first=None, last=None)

        user.find(APPLY).click()

        given.view_model.apply_filter_tracks_by_date.assert_called_once_with(
            DateRange(None, None)
        )

    async def test_incomplete_start_is_rejected(self, user: User) -> None:
        given = create_given()
        await open_date_dialog(user, given)

        set_input(user, MARKER_FILTER_START_TIME_INPUT, "")
        user.find(APPLY).click()

        await user.should_see(f"{FROM} {INVALID}")
        given.view_model.apply_filter_tracks_by_date.assert_not_called()
        assert date_dialog_is_open(user)

    async def test_unparsable_end_is_rejected(self, user: User) -> None:
        given = create_given()
        await open_date_dialog(user, given)

        set_input(user, MARKER_FILTER_END_DATE_INPUT, "2023-13-45")
        user.find(APPLY).click()

        await user.should_see(f"{TO} {INVALID}")
        given.view_model.apply_filter_tracks_by_date.assert_not_called()

    @pytest.mark.parametrize(
        "end_date, end_time",
        [
            ("2023-05-24", "08:00:00"),
            ("2023-05-24", "07:59:59"),
            ("2023-05-23", "09:00:00"),
        ],
    )
    async def test_start_not_before_end_is_rejected(
        self, user: User, end_date: str, end_time: str
    ) -> None:
        given = create_given()
        await open_date_dialog(user, given)

        set_input(user, MARKER_FILTER_END_DATE_INPUT, end_date)
        set_input(user, MARKER_FILTER_END_TIME_INPUT, end_time)
        user.find(APPLY).click()

        await user.should_see(START_NOT_BEFORE_END)
        given.view_model.apply_filter_tracks_by_date.assert_not_called()
        assert date_dialog_is_open(user)

    async def test_reset_resets_the_date_filter_and_closes(self, user: User) -> None:
        given = create_given()
        await open_date_dialog(user, given)

        user.find(RESET).click()

        given.view_model.reset_filter_tracks_by_date.assert_called_once_with()
        given.view_model.apply_filter_tracks_by_date.assert_not_called()
        assert not date_dialog_is_open(user)


def is_marked_valid(user: User, marker: str) -> bool:
    return VALID_FIELD_CLASS in find_input(user, marker).classes


def error_of(user: User, marker: str) -> str | None:
    return find_input(user, marker).error


class TestDateRangeDialogValidatesWhileTyping:
    """Fields are marked green or red as in DateRow of the customtkinter GUI."""

    async def test_preset_fields_are_unmarked(self, user: User) -> None:
        await open_date_dialog(user, create_given())

        for marker in [
            MARKER_FILTER_START_DATE_INPUT,
            MARKER_FILTER_START_TIME_INPUT,
            MARKER_FILTER_END_DATE_INPUT,
            MARKER_FILTER_END_TIME_INPUT,
        ]:
            assert not is_marked_valid(user, marker)
            assert error_of(user, marker) is None

    @pytest.mark.parametrize(
        "marker, value",
        [
            (MARKER_FILTER_START_DATE_INPUT, "2023-05-25"),
            (MARKER_FILTER_END_TIME_INPUT, "23:59:59"),
            (MARKER_FILTER_END_TIME_INPUT, "23:59"),
        ],
    )
    async def test_marks_valid_input_green(
        self, user: User, marker: str, value: str
    ) -> None:
        await open_date_dialog(user, create_given())

        set_input(user, marker, value)

        assert is_marked_valid(user, marker)
        assert error_of(user, marker) is None

    @pytest.mark.parametrize(
        "marker, value, message",
        [
            (MARKER_FILTER_START_DATE_INPUT, "2023-13-45", INVALID_DATE),
            (MARKER_FILTER_START_DATE_INPUT, "2023-05", INVALID_DATE),
            (MARKER_FILTER_START_TIME_INPUT, "24:00:00", INVALID_HOUR),
            (MARKER_FILTER_START_TIME_INPUT, "10:60:00", INVALID_MINUTE),
            (MARKER_FILTER_START_TIME_INPUT, "10:00:60", INVALID_SECOND),
            (MARKER_FILTER_START_TIME_INPUT, "10", INVALID_MINUTE),
            (MARKER_FILTER_START_TIME_INPUT, "10:30:", INVALID_SECOND),
        ],
    )
    async def test_marks_invalid_input_red_with_message(
        self, user: User, marker: str, value: str, message: str
    ) -> None:
        await open_date_dialog(user, create_given())

        set_input(user, marker, value)

        assert not is_marked_valid(user, marker)
        assert error_of(user, marker) == message

    async def test_correcting_input_turns_the_field_green(self, user: User) -> None:
        await open_date_dialog(user, create_given())

        set_input(user, MARKER_FILTER_START_TIME_INPUT, "24:00:00")
        set_input(user, MARKER_FILTER_START_TIME_INPUT, "23:00:00")

        assert is_marked_valid(user, MARKER_FILTER_START_TIME_INPUT)
        assert error_of(user, MARKER_FILTER_START_TIME_INPUT) is None

    async def test_emptied_field_is_unmarked(self, user: User) -> None:
        await open_date_dialog(user, create_given())

        set_input(user, MARKER_FILTER_END_DATE_INPUT, "2023-05-25")
        set_input(user, MARKER_FILTER_END_DATE_INPUT, "")

        assert not is_marked_valid(user, MARKER_FILTER_END_DATE_INPUT)
        assert error_of(user, MARKER_FILTER_END_DATE_INPUT) is None
