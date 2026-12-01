"""Tests of evaluating the detailed benchmark runs. They need no browser."""

import json
import math
from dataclasses import replace
from pathlib import Path

import pytest

from tests.benchmark.detailed.analysis import (
    ACTIONS,
    CREATE_EVENTS,
    MARK_PLOT_CLICK,
    MARK_PLOT_SHOWN,
    MARK_REPLOT_CLICK,
    MARK_REPLOT_SHOWN,
    MARK_TRACKS_CONFIRMED,
    MARKS_FILE,
    RUN_FILE,
    SPANS_FILE,
    WORKER_THREAD,
    Run,
    Span,
    action_click,
    action_shown,
    load_run,
    measure,
)
from tests.benchmark.detailed.report import render_report, speedup_table, summarize

LOAD_START = 10.0
PLOT_CLICK = 20.0


def plot_spans(render_name: str, prepare_name: str) -> list[Span]:
    """Spans of plotting all tracks after a click at PLOT_CLICK."""
    server = PLOT_CLICK + 0.03
    return [
        Span("observer:TrackImageUpdater.notify_layers", server, 0.2),
        Span("FilterByClassification.get_data", server + 0.001, 0.004, rows=1000),
        Span("PlotterPrototype.plot", server + 0.005, 0.15),
        Span(prepare_name, server + 0.006, 0.04),
        Span(render_name, server + 0.05, 0.1),
        Span("PilImage.add", server + 0.16, 0.002),
        Span("encode.to_data_url", server + 0.17, 0.005),
    ]


def load_spans() -> list[Span]:
    """Spans of loading two track files, read in parallel."""
    return [
        # Adding the video before loading tracks is no part of loading them.
        Span("VideoRepository.add_all", LOAD_START - 5, 0.08),
        Span("LoadTrackFiles.load_async", LOAD_START, 0.5),
        Span("LoadTrackFiles._parse", LOAD_START, 0.3, thread=WORKER_THREAD),
        Span("FeathersParser._read", LOAD_START, 0.1, thread="read-tracks_0"),
        Span("FeathersParser._read", LOAD_START + 0.02, 0.12, thread="read-tracks_1"),
        Span("FeathersParser._create_tracks", LOAD_START + 0.15, 0.1, WORKER_THREAD),
        Span("LoadTrackFiles._publish", LOAD_START + 0.3, 0.2),
        Span("VideoRepository.add_all", LOAD_START + 0.3, 0.03),
        Span("TrackRepository.add_all", LOAD_START + 0.33, 0.15),
        Span("observer:TracksMetadata.notify_tracks", LOAD_START + 0.4, 0.03),
    ]


def create_run(
    backend: str = "opencv",
    render_name: str = "OpenCvRenderer.render",
    prepare_name: str = "TrackGeometrySceneBuilder.build",
) -> Run:
    return Run(
        backend=backend,
        files=2,
        round=1,
        spans=tuple(load_spans() + plot_spans(render_name, prepare_name)),
        marks={
            MARK_TRACKS_CONFIRMED: LOAD_START - 0.1,
            MARK_PLOT_CLICK: PLOT_CLICK,
            MARK_PLOT_SHOWN: PLOT_CLICK + 0.3,
            MARK_REPLOT_CLICK: 30.0,
            MARK_REPLOT_SHOWN: 30.08,
        },
    )


def assert_ms(actual: float, expected: float) -> None:
    assert actual == pytest.approx(expected, abs=1e-6)


class TestMeasure:
    def test_overall_times(self) -> None:
        measurement = measure(create_run())

        assert_ms(measurement.overall["load"], 500)
        assert_ms(measurement.overall["first plot"], 300)
        assert_ms(measurement.overall["load and first plot"], 800)
        assert_ms(measurement.overall["cached re-display"], 80)

    def test_reading_in_parallel_counts_the_wall_clock_time(self) -> None:
        measurement = measure(create_run())

        assert_ms(measurement.steps["load: read files"], 140)

    def test_load_steps_count_only_spans_of_loading(self) -> None:
        measurement = measure(create_run())

        assert_ms(measurement.steps["load: add videos"], 30)
        assert_ms(measurement.steps["load: build dataset"], 100)
        assert_ms(measurement.steps["load: add tracks to repository"], 150)
        assert_ms(measurement.steps["load: tracks metadata observer"], 30)
        assert_ms(measurement.steps["load: worker thread total"], 300)
        assert_ms(measurement.steps["load: event loop total (UI blocked)"], 200)

    def test_plot_steps(self) -> None:
        measurement = measure(create_run())

        assert_ms(measurement.steps["plot: click to server"], 30)
        assert_ms(measurement.steps["plot: filter data"], 4)
        assert_ms(measurement.steps["plot: prepare data"], 40)
        assert_ms(measurement.steps["plot: render"], 100)
        assert_ms(measurement.steps["plot: render layer total"], 150)
        assert_ms(measurement.steps["plot: compose layers"], 2)
        assert_ms(measurement.steps["plot: encode image"], 5)
        assert_ms(measurement.steps["plot: server total"], 200)
        assert_ms(measurement.steps["plot: delivery to browser"], 70)

    @pytest.mark.parametrize(
        "backend, render_name, prepare_name",
        [
            ("matplotlib", "FigureCanvasAgg.draw", "plot_track_lines"),
            ("opencv", "OpenCvRenderer.render", "TrackGeometrySceneBuilder.build"),
        ],
    )
    def test_render_step_of_each_backend(
        self, backend: str, render_name: str, prepare_name: str
    ) -> None:
        measurement = measure(create_run(backend, render_name, prepare_name))

        assert_ms(measurement.steps["plot: prepare data"], 40)
        assert_ms(measurement.steps["plot: render"], 100)

    def test_missing_step_is_not_a_number(self) -> None:
        run = create_run()
        spans = tuple(span for span in run.spans if span.name != "PilImage.add")
        measurement = measure(Run(run.backend, run.files, run.round, spans, run.marks))

        assert math.isnan(measurement.steps["plot: compose layers"])

    def test_plotted_detections(self) -> None:
        assert measure(create_run()).detections == 1000


LAYER_ACTION = "start and end points: intersecting sections"
ACTION_CLICK = 40.0


def run_with_action() -> Run:
    """Run showing one more layer, which needs two image updates."""
    run = create_run()
    spans = (
        # Creating events calls further instances of CreateEvents. Spans are
        # written when they end, so the inner calls come first.
        Span(CREATE_EVENTS, 35.1, 0.3),
        Span(CREATE_EVENTS, 35.5, 0.0),
        Span(CREATE_EVENTS, 35.0, 1.2),
        Span("TrackImageUpdater.update_image", ACTION_CLICK + 0.03, 0.1),
        Span("PlotterPrototype.plot", ACTION_CLICK + 0.04, 0.06),
        Span("encode.to_data_url", ACTION_CLICK + 0.11, 0.005),
        Span("TrackImageUpdater.update_image", ACTION_CLICK + 0.2, 0.05),
        Span("PlotterPrototype.plot", ACTION_CLICK + 0.21, 0.03),
        Span("encode.to_data_url", ACTION_CLICK + 0.245, 0.004),
    )
    marks = {
        **run.marks,
        action_click(LAYER_ACTION): ACTION_CLICK,
        action_shown(LAYER_ACTION): ACTION_CLICK + 0.3,
    }
    return Run(run.backend, run.files, run.round, run.spans + spans, marks)


class TestMeasureActions:
    def test_action_times(self) -> None:
        steps = measure(run_with_action()).steps

        assert_ms(steps[f"{LAYER_ACTION}: click to visible"], 300)
        assert_ms(steps[f"{LAYER_ACTION}: click to server"], 30)
        assert_ms(steps[f"{LAYER_ACTION}: server total"], 150)
        assert_ms(steps[f"{LAYER_ACTION}: render layers"], 90)
        assert_ms(steps[f"{LAYER_ACTION}: encode image"], 9)
        assert_ms(steps[f"{LAYER_ACTION}: delivery to browser"], 50)

    def test_action_without_marks_is_not_a_number(self) -> None:
        other = next(action for action in ACTIONS if action != LAYER_ACTION)

        steps = measure(run_with_action()).steps

        assert math.isnan(steps[f"{other}: click to visible"])

    def test_nested_image_update_is_counted_once(self) -> None:
        run = run_with_action()
        # An update requested synchronously during the first update.
        nested = Span("TrackImageUpdater.update_image", ACTION_CLICK + 0.05, 0.02)
        run = Run(run.backend, run.files, run.round, run.spans + (nested,), run.marks)

        steps = measure(run).steps

        assert_ms(steps[f"{LAYER_ACTION}: server total"], 150)

    def test_create_events_for_flow_highlighting_counts_the_outermost_call(
        self,
    ) -> None:
        steps = measure(run_with_action()).steps

        assert_ms(steps["flow highlighting: create events"], 1200)


class TestLoadRun:
    def test_load_run_from_its_directory(self, tmp_path: Path) -> None:
        (tmp_path / RUN_FILE).write_text(
            json.dumps({"backend": "opencv", "files": 2, "round": 1})
        )
        (tmp_path / SPANS_FILE).write_text(
            json.dumps(
                {
                    "name": "LoadTrackFiles.load_async",
                    "start": 1.0,
                    "duration": 0.5,
                    "depth": -1,
                    "thread": "MainThread",
                }
            )
            + "\n"
        )
        (tmp_path / MARKS_FILE).write_text(
            json.dumps({"name": MARK_PLOT_CLICK, "time": 2.0}) + "\n"
        )

        run = load_run(tmp_path)

        assert (run.backend, run.files, run.round) == ("opencv", 2, 1)
        assert run.spans == (Span("LoadTrackFiles.load_async", 1.0, 0.5),)
        assert run.marks == {MARK_PLOT_CLICK: 2.0}


class TestReport:
    def test_summarize_mean_minimum_and_maximum_of_the_rounds(self) -> None:
        fast = measure(create_run())
        slow_run = create_run()
        marks = dict(slow_run.marks)
        marks[MARK_PLOT_SHOWN] = PLOT_CLICK + 0.5
        slow = measure(Run(slow_run.backend, slow_run.files, 2, slow_run.spans, marks))

        stats = summarize([fast, slow])[("opencv", 2)]["first plot"]

        assert_ms(stats.mean, 400)
        assert_ms(stats.minimum, 300)
        assert_ms(stats.maximum, 500)
        assert stats.count == 2

    def test_speedup_compared_to_matplotlib(self) -> None:
        opencv = measure(create_run())
        matplotlib_run = create_run(
            "matplotlib", "FigureCanvasAgg.draw", "plot_track_lines"
        )
        marks = dict(matplotlib_run.marks)
        marks[MARK_PLOT_SHOWN] = PLOT_CLICK + 3.0
        matplotlib = measure(Run("matplotlib", 2, 1, matplotlib_run.spans, marks))

        table = speedup_table(summarize([opencv, matplotlib]), "matplotlib")

        assert "| opencv | first plot | 10.0× |" in table

    def test_report_shows_equal_detections_once(self) -> None:
        opencv = measure(create_run())
        matplotlib = measure(
            create_run("matplotlib", "FigureCanvasAgg.draw", "plot_track_lines")
        )

        report = render_report([opencv, matplotlib])

        assert "Plotted detections: 2 files = 1,000" in report
        assert "differ" not in report

    def test_report_flags_differing_workloads_and_omits_their_speedup(self) -> None:
        opencv = measure(create_run())
        matplotlib_run = create_run(
            "matplotlib", "FigureCanvasAgg.draw", "plot_track_lines"
        )
        spans = tuple(
            replace(span, rows=900) if span.rows else span
            for span in matplotlib_run.spans
        )
        matplotlib = measure(Run("matplotlib", 2, 1, spans, matplotlib_run.marks))

        report = render_report([opencv, matplotlib])

        assert "2 files = matplotlib 900, opencv 1,000" in report
        assert "different numbers of detections" in report
        assert "| opencv | first plot | ≠ |" in report

    def test_report_flags_differing_rounds_of_one_backend(self) -> None:
        first = measure(create_run())
        run = create_run()
        spans = tuple(replace(s, rows=900) if s.rows else s for s in run.spans)
        second = measure(Run(run.backend, run.files, 2, spans, run.marks))

        report = render_report([first, second])

        assert "2 files = opencv 900/1,000" in report
        assert "different numbers of detections" in report

    def test_report_has_overall_and_step_tables(self) -> None:
        report = render_report([measure(create_run())])

        assert "## Overall" in report
        assert "## Processing steps: opencv" in report
        assert "plot: render" in report

    def test_report_lists_layers_and_date_filter(self) -> None:
        report = render_report([measure(run_with_action())])

        assert "## Layers and date filter" in report
        assert f"| {LAYER_ACTION} | opencv | 300 |" in report
