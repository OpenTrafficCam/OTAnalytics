# Detailed benchmark: loading and plotting all tracks

Measures in the web UI how long it takes to load track files and to plot all their
tracks, with the matplotlib and OpenCV plot backends and 1, 2, 4 and 8 track files of
the benchmark data. It is a command line tool, not a pytest benchmark: it drives
a browser and takes several minutes. Only the tests of its evaluation and helpers
(`test_analysis.py`, `test_scenario.py`, `test_run_benchmark.py`) run with pytest.

## Requirements

- The benchmark data in `tests/data`, as defined in `tests/benchmark/otcamera19.py`:
  the track files `OTCamera19_FR20_2023-05-24_08-00-00` to `…_09-45-00` as
  `.ottrk` (only as many as the selected runs load), the video
  `OTCamera19_FR20_2023-05-24_08-00-00.mp4` and the project
  `OTCamera19_FR20_2023-05-24.otconfig`. Missing feather files of the selected
  track files are converted before measuring.
- A Playwright browser: `uv run playwright install chromium`
- Port 5099 must be free. The benchmarked application uses it, so that an instance
  running on the default port does not interfere.

## Usage

```bash
# All backends, 1, 2, 4 and 8 track files, 2 rounds each
uv run python -m tests.benchmark.detailed.run_benchmark

# Only some backends or numbers of files, more rounds, own result directory
uv run python -m tests.benchmark.detailed.run_benchmark \
    --backends opencv --files 1 8 --rounds 3 --output /tmp/benchmark

# Write the report of existing results again
uv run python -m tests.benchmark.detailed.run_benchmark --report-only <directory>
```

The runs are interleaved (round by round, then number of files, then backend), so
that changes in the load of the machine affect all configurations alike. Results
go to `results/<date and time>` (ignored by git), with one directory per run and
the summary in `report.md`. The report covers only the runs of the invocation,
even if `--output` names a directory with older runs; `--report-only` reports all
runs of a directory.

## What a run does

`scenario.py` starts the application with the instrumentation of
`instrumentation.py` (`instrumented_app.py`) and drives the browser:

1. open a project with the video and all sections and flows of
   `OTCamera19_FR20_2023-05-24.otconfig`, but without track files
   (`benchmark.otconfig` in the directory of the run),
2. select all track files in one file picker dialog and load them,
3. show all tracks (first plot), hide them, and show them again (cached),
4. select all sections and flows and create the events with "Update flow
   highlighting",
5. show each highlight layer of the tracks and of the start and end points, and
   all start and end points, one after another,
6. apply the date filter with the proposed range, show the bounding boxes of the
   current frame, and move the date filter to the next window.

The application records each processing step as a span in `spans.jsonl`, the
browser driver records points in time as marks in `marks.jsonl`. `analysis.py`
derives the times from both, `report.py` summarizes the rounds.

## Report

1. **Overall** per backend and number of files:
   - *load*: loading the selected track files in the application
   - *first plot*: from clicking the "All" tracks layer until the browser shows
     the tracks
   - *load and first plot*: both together
   - *cached re-display*: showing the tracks again, without rendering them anew
2. **Processing steps** per backend and number of files:
   - *load*: reading the files, building the dataset, adding videos and tracks,
     the tracks metadata observer, the parts on the worker thread and on the
     event loop, where the UI is blocked
   - *plot*: click to server, filtering the data, preparing the data (matplotlib:
     line collection, OpenCV: scene), rendering, composing the
     layers, encoding the image, delivery to the browser
   - *cached*: server and click to visible
3. **Layers and date filter** per backend and number of files: from clicking a
   layer, the date filter or its next window button until the browser shows the
   changed image, and in detail per backend: click to server, server total,
   rendering of the layers, encoding and delivery to the browser. Creating the
   events for flow highlighting is listed with the processing steps.
4. **Speedup** of OpenCV compared to matplotlib.

An action that does not change the image, e.g. a layer without anything to show,
is reported as not measured (–).

Times are mean (minimum–maximum) of the rounds in milliseconds. An image counts as
visible once the browser loaded, decoded and presented it. The browser checks for a
new image every 20 ms, so times until something is visible have about that
resolution, plus up to two frames until the image is presented.

If runs with the same number of files plotted different numbers of detections, the
report lists the counts per backend, warns about it and leaves out their speedups.

## Files

| File | Purpose |
|---|---|
| `run_benchmark.py` | command line tool running the scenario and writing the report |
| `scenario.py` | starts the application and drives the browser through one run |
| `instrumented_app.py` | starts OTAnalytics with the instrumentation |
| `instrumentation.py` | records the processing steps as spans |
| `analysis.py` | derives the overall times and the processing steps of a run |
| `report.py` | summarizes the runs as Markdown tables |
| `test_analysis.py` | tests of the evaluation, run with pytest |
| `test_scenario.py` | tests of the scenario helpers, run with pytest |
| `test_run_benchmark.py` | tests of the command line tool, run with pytest |
