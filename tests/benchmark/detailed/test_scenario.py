"""Tests of the helpers of the benchmark scenario. They need no browser."""

import json
from pathlib import Path

import pytest
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from tests.benchmark.detailed.analysis import LAYER_ACTIONS
from tests.benchmark.detailed.scenario import (
    LAYER_OF_ACTION,
    ScenarioError,
    retry_on_grid,
    span_started_since,
)

CLICK = 20.0


def span_line(start: float) -> str:
    return json.dumps({"name": "PlotterPrototype.plot", "start": start, "duration": 1})


class TestSpanStartedSince:
    def test_span_started_after_the_click(self, tmp_path: Path) -> None:
        spans = tmp_path / "spans.jsonl"
        spans.write_text(span_line(CLICK + 0.1) + "\n")

        assert span_started_since(spans, 0, CLICK)

    def test_span_started_before_the_click_does_not_count(self, tmp_path: Path) -> None:
        spans = tmp_path / "spans.jsonl"
        # Still running when clicking, it ends afterwards.
        spans.write_text(span_line(CLICK - 1) + "\n")

        assert not span_started_since(spans, 0, CLICK)

    def test_only_spans_after_the_offset_count(self, tmp_path: Path) -> None:
        spans = tmp_path / "spans.jsonl"
        earlier = span_line(CLICK + 0.1) + "\n"
        spans.write_text(earlier + span_line(CLICK - 1) + "\n")

        assert not span_started_since(spans, len(earlier.encode()), CLICK)

    def test_line_being_written_does_not_count(self, tmp_path: Path) -> None:
        spans = tmp_path / "spans.jsonl"
        spans.write_text(span_line(CLICK + 0.1)[:-5])

        assert not span_started_since(spans, 0, CLICK)

    def test_missing_spans_file(self, tmp_path: Path) -> None:
        assert not span_started_since(tmp_path / "spans.jsonl", 0, CLICK)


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
