"""Tests of the helpers of the benchmark scenario. They need no browser."""

import json
from pathlib import Path
from typing import Any, cast
from unittest.mock import Mock, patch

import pytest

from tests.benchmark.detailed.analysis import LAYER_ACTIONS
from tests.benchmark.detailed.scenario import ARIA_CHECKED, LAYER_OF_ACTION, _Session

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
