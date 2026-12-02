"""Tests of the helpers of the benchmark scenario. They need no browser."""

import json
from pathlib import Path
from typing import Any, cast
from unittest.mock import Mock, patch

import pytest
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from tests.benchmark.detailed.analysis import LAYER_ACTIONS
from tests.benchmark.detailed.scenario import (
    ARIA_CHECKED,
    LAYER_OF_ACTION,
    ScenarioError,
    _Session,
    retry_on_grid,
)

UNCHECKED = "false"
CHECKED = "true"
SHORT_ARRIVAL_TIMEOUT_S = 0.1


class FakeCheckbox:
    """A checkbox whose state changes after it was asked a number of times."""

    def __init__(self, states: list[str]) -> None:
        self._states = states

    def get_attribute(self, name: str) -> str:
        assert name == ARIA_CHECKED
        return self._states.pop(0) if len(self._states) > 1 else self._states[0]


def create_session(spans_file: Path) -> _Session:
    return _Session(
        page=Mock(), image=Mock(), mark=cast(Any, Mock()), spans_file=spans_file
    )


@pytest.fixture(autouse=True)
def short_arrival_timeout() -> Any:
    with patch(
        "tests.benchmark.detailed.scenario.CLICK_ARRIVAL_TIMEOUT_S",
        SHORT_ARRIVAL_TIMEOUT_S,
    ):
        yield


class TestClickArrived:
    def test_unrelated_span_after_the_click_does_not_count(
        self, tmp_path: Path
    ) -> None:
        spans = tmp_path / "spans.jsonl"
        session = create_session(spans)
        # Some other operation finishes after the click got lost.
        spans.write_text(
            json.dumps({"name": "EventRepository.add", "start": 1e12, "duration": 1})
            + "\n"
        )

        assert not session._arrived(cast(Any, FakeCheckbox([UNCHECKED])), UNCHECKED)

    def test_changed_checkbox_state_counts(self, tmp_path: Path) -> None:
        session = create_session(tmp_path / "spans.jsonl")
        checkbox = FakeCheckbox([UNCHECKED, UNCHECKED, CHECKED])

        assert session._arrived(cast(Any, checkbox), UNCHECKED)


def test_scenario_shows_a_layer_for_every_layer_action() -> None:
    assert set(LAYER_OF_ACTION) == set(LAYER_ACTIONS)


class Attempts:
    """Attempt failing with the given errors first, then succeeding."""

    def __init__(self, *errors: Exception) -> None:
        self._errors = list(errors)
        self.count = 0

    def __call__(self) -> None:
        self.count += 1
        if self._errors:
            raise self._errors.pop(0)


class TestRetryOnGrid:
    def test_retries_a_playwright_timeout(self) -> None:
        attempt = Attempts(PlaywrightTimeoutError("dblclick timed out"))

        retry_on_grid(attempt, attempts=3, failure="open")

        assert attempt.count == 2

    def test_retries_a_missing_row(self) -> None:
        attempt = Attempts(ScenarioError("row not found"))

        retry_on_grid(attempt, attempts=3, failure="open")

        assert attempt.count == 2

    def test_gives_up_after_the_attempts(self) -> None:
        attempt = Attempts(*(ScenarioError("row not found") for _ in range(3)))

        with pytest.raises(ScenarioError, match="open"):
            retry_on_grid(attempt, attempts=3, failure="open")

        assert attempt.count == 3

    def test_does_not_retry_after_a_late_success(self) -> None:
        attempt = Attempts(PlaywrightTimeoutError("dblclick timed out"))

        retry_on_grid(attempt, attempts=3, failure="open", succeeded=lambda: True)

        assert attempt.count == 1

    def test_other_errors_are_not_retried(self) -> None:
        attempt = Attempts(ValueError("bug"))

        with pytest.raises(ValueError):
            retry_on_grid(attempt, attempts=3, failure="open")
