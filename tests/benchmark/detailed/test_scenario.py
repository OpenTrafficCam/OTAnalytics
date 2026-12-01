"""Tests of the helpers of the benchmark scenario. They need no browser."""

import json
from pathlib import Path

from tests.benchmark.detailed.analysis import LAYER_ACTIONS
from tests.benchmark.detailed.scenario import LAYER_OF_ACTION, span_started_since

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
