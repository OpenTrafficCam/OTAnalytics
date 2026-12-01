"""Drive the web UI through loading track files and plotting all their tracks.

One run starts the instrumented application with a plot backend and, in a browser:

1. opens a project with the video and all sections and flows, but no track files,
2. selects all track files in one file picker dialog and loads them,
3. shows all tracks (first plot), hides them and shows them again (cached),
4. selects all sections and flows and creates the events for flow highlighting,
5. shows each further layer of ACTIONS, one after another, and
6. applies the date filter, shows the bounding boxes of the current frame and
   moves the date filter to the next window.

The browser driver records points in time as marks, the application records its
processing steps as spans. Both are written into the directory of the run.
"""

import json
import os
import socket
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

import requests
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Locator, Page, sync_playwright
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from OTAnalytics.application.resources.resource_manager import (
    AddTracksKeys,
    FlowAndSectionKeys,
    ResourceManager,
)
from OTAnalytics.plugin_ui.nicegui_application import DEFAULT_HOSTNAME
from OTAnalytics.plugin_ui.nicegui_gui.dialogs.file_chooser_dialog import (
    MARKER_DIRECTORY,
    MARKER_FILENAME,
)
from OTAnalytics.plugin_ui.nicegui_gui.dialogs.file_picker import OK_BUTTON_NAME
from OTAnalytics.plugin_ui.nicegui_gui.endpoints import ENDPOINT_MAIN_PAGE
from OTAnalytics.plugin_ui.nicegui_gui.nicegui.elements.dialog import (
    MARKER_APPLY as MARKER_DIALOG_APPLY,
)
from OTAnalytics.plugin_ui.nicegui_gui.pages.configuration_bar.project_form import (
    MARKER_PROJECT_OPEN,
)
from OTAnalytics.plugin_ui.nicegui_gui.pages.sections_and_flow_form.flow_form import (
    MARKER_FLOW_TABLE,
)
from OTAnalytics.plugin_ui.nicegui_gui.pages.sections_and_flow_form.sections_form import (  # noqa
    MARKER_SECTION_TABLE,
)
from OTAnalytics.plugin_ui.nicegui_gui.pages.visualization_filters_form.container import (  # noqa
    MARKER_FILTER_BY_DATE_APPLY_BUTTON,
    MARKER_FILTER_BY_DATE_BUTTON,
    MARKER_FILTER_BY_DATE_CHECKBOX,
    MARKER_NEXT_DATE_BUTTON,
)
from OTAnalytics.plugin_ui.nicegui_gui.pages.visualization_layers_form.layers_form import (  # noqa
    MARKER_UPDATE_FLOW_HIGHLIGHTING,
    layer_marker,
)
from OTAnalytics.plugin_ui.visualization.visualization import (
    ALL,
    ASSIGNED_TO_FLOWS,
    INTERSECTING_SECTIONS,
    NOT_ASSIGNED_TO_FLOWS,
    NOT_INTERSECTING_SECTIONS,
)
from tests.benchmark import otcamera19
from tests.benchmark.detailed.analysis import (
    ACTION_BOUNDING_BOXES,
    ACTION_DATE_FILTER_APPLY,
    ACTION_DATE_FILTER_NEXT,
    ACTION_POINTS_ALL,
    ACTION_POINTS_ASSIGNED,
    ACTION_POINTS_INTERSECTING,
    ACTION_POINTS_NOT_ASSIGNED,
    ACTION_POINTS_NOT_INTERSECTING,
    ACTION_TRACKS_ASSIGNED,
    ACTION_TRACKS_INTERSECTING,
    ACTION_TRACKS_NOT_ASSIGNED,
    ACTION_TRACKS_NOT_INTERSECTING,
    CREATE_EVENTS,
    LAYER_ACTIONS,
    LOAD,
    MARK_HIDDEN,
    MARK_HIDE_CLICK,
    MARK_PLOT_CLICK,
    MARK_PLOT_SHOWN,
    MARK_REPLOT_CLICK,
    MARK_REPLOT_SHOWN,
    MARK_TRACKS_CONFIRMED,
    MARK_TRACKS_LOADED,
    MARK_VIDEO_CLICK,
    MARK_VIDEO_SHOWN,
    MARKS_FILE,
    MILLISECONDS,
    RUN_FILE,
    SPANS_FILE,
    action_click,
    action_shown,
)
from tests.benchmark.detailed.instrumented_app import ENV_PORT, ENV_SPANS_FILE
from tests.utils.app_environment import local_filesystem_environment
from tests.utils.playwright_helpers import (
    MARKER_INTERACTIVE_IMAGE,
    MARKER_TRACK_TAB,
    MARKER_VISUALIZATION_LAYERS_ALL,
    search_for_marker_element,
)

try:
    from OTAnalytics.plugin_prototypes.track_visualization.backends.plot_backend import (  # noqa
        ENV_PLOT_BACKEND,
    )
except ImportError:
    # Versions with matplotlib as the only plot backend, e.g. to measure a baseline.
    ENV_PLOT_BACKEND = "OTA_PLOT_BACKEND"

REPOSITORY = Path(__file__).parents[3]
APP_LOG_FILE = "app.log"
"""Project of the benchmark data. Its video, sections and flows are used."""
PROJECT_TEMPLATE = otcamera19.otconfig_file(otcamera19.DATA_DIRECTORY)
PROJECT_FILE = "benchmark.otconfig"
SHOW_TRACKS = "Show tracks"
SHOW_START_END_POINTS = "Show start and end points"
SHOW_DETECTIONS = "Show detections of current frame"
BOUNDING_BOX = "Bounding Box"
"""Group and name of the layer shown by each action of LAYER_ACTIONS."""
LAYER_OF_ACTION = {
    ACTION_TRACKS_INTERSECTING: (SHOW_TRACKS, INTERSECTING_SECTIONS),
    ACTION_TRACKS_NOT_INTERSECTING: (SHOW_TRACKS, NOT_INTERSECTING_SECTIONS),
    ACTION_TRACKS_ASSIGNED: (SHOW_TRACKS, ASSIGNED_TO_FLOWS),
    ACTION_TRACKS_NOT_ASSIGNED: (SHOW_TRACKS, NOT_ASSIGNED_TO_FLOWS),
    ACTION_POINTS_ALL: (SHOW_START_END_POINTS, ALL),
    ACTION_POINTS_INTERSECTING: (SHOW_START_END_POINTS, INTERSECTING_SECTIONS),
    ACTION_POINTS_NOT_INTERSECTING: (SHOW_START_END_POINTS, NOT_INTERSECTING_SECTIONS),
    ACTION_POINTS_ASSIGNED: (SHOW_START_END_POINTS, ASSIGNED_TO_FLOWS),
    ACTION_POINTS_NOT_ASSIGNED: (SHOW_START_END_POINTS, NOT_ASSIGNED_TO_FLOWS),
}
"""Time to wait for an action to change the image, long enough for matplotlib to
render the layers of all sections for eight track files. A layer without anything
to show leaves the image as it is, the action is then reported as not measured."""
ACTION_TIMEOUT_S = 300
"""Port of the benchmarked application, other than the default port, so that an
instance running on the default port does not interfere."""
BENCHMARK_PORT = 5099
BASE_URL = f"http://{DEFAULT_HOSTNAME}:{BENCHMARK_PORT}"
GRID_ROWS = ".ag-center-cols-container .ag-row"
GRID_VIEWPORT = ".ag-body-viewport"
GRID_SCROLL_STEP_PX = 150
POLL_INTERVAL_S = 0.02
"""Time for the main page to show its project form after opening it."""
PAGE_READY_TIMEOUT_MS = 60_000
SERVER_POLL_INTERVAL_S = 0.5
SERVER_REQUEST_TIMEOUT_S = 1
APP_STOP_TIMEOUT_S = 10
"""Pauses for the UI to finish rendering after a step, where no element signals
that it is done. They are generous guesses, not measured, and only delay the
steps that are not timed."""
TAB_SWITCH_SETTLE_MS = 200
"""Time for the file picker dialog to list its start directory."""
PICKER_OPEN_SETTLE_MS = 500
"""Time for the sections or flows table to render after switching to its tab."""
TABLE_TAB_SETTLE_MS = 500
"""Time between clicks on rows, so that each click is processed separately."""
ROW_CLICK_SETTLE_MS = 100
"""Time for the file picker grid to show its first rows."""
GRID_READY_TIMEOUT_MS = 10_000
ROW_CLICK_TIMEOUT_MS = 2_000
"""Attempts at a row of the file picker grid, which re-renders its rows while
scrolling or after opening a directory, so that a row can vanish or a click can
get lost."""
ROW_SELECT_ATTEMPTS = 5
DIRECTORY_OPEN_ATTEMPTS = 3
SELECTED_ROW_CLASS = "ag-row-selected"
"""Scroll steps through the grid before giving up, enough for a few thousand
rows."""
GRID_SCROLL_STEPS = 200
"""Time for the virtualized grid to render the rows after scrolling."""
GRID_SCROLL_SETTLE_MS = 50
"""Time without recorded steps after which the application counts as idle."""
IDLE_S = 0.5
ARIA_CHECKED = "aria-checked"
"""Time for a click on a checkbox to show that it arrived, before clicking again."""
CLICK_ARRIVAL_TIMEOUT_S = 3
CLICK_ATTEMPTS = 3
SERVER_START_TIMEOUT_S = 60
LOAD_TIMEOUT_S = 300
PLOT_TIMEOUT_S = 300
"""Time for the UI to settle after a step, so that steps do not overlap."""
SETTLE_MS = 1500
VIEWPORT = {"width": 1920, "height": 1080}


class ScenarioError(RuntimeError):
    """Raised if the scenario cannot be run or a step does not finish in time."""


@dataclass(frozen=True)
class Scenario:
    """One run: a plot backend loading the given track files."""

    backend: str
    track_files: list[Path]
    video_file: Path
    round: int


def run_scenario(scenario: Scenario, directory: Path) -> None:
    """Run the scenario and write run, spans, marks and app log into the directory.

    Raises:
        ScenarioError: if the application cannot be started or a step times out.
    """
    directory.mkdir(parents=True, exist_ok=True)
    (directory / RUN_FILE).write_text(
        json.dumps(
            {
                "backend": scenario.backend,
                "files": len(scenario.track_files),
                "round": scenario.round,
                "track_files": [file.name for file in scenario.track_files],
            }
        )
    )
    spans_file = directory / SPANS_FILE
    project = _write_project(scenario.video_file, directory / PROJECT_FILE)
    app = _start_app(scenario.backend, spans_file, directory / APP_LOG_FILE)
    try:
        _wait_for_server(app, directory / APP_LOG_FILE)
        with (directory / MARKS_FILE).open("w", buffering=1) as marks:
            _drive(scenario, project, spans_file, marks)
    finally:
        _stop(app)


def _write_project(video_file: Path, file: Path) -> Path:
    """Project with the video and the sections and flows, but without track files.

    The track files are loaded with the file picker afterwards, like when loading
    the track files without a project.
    """
    project = json.loads(PROJECT_TEMPLATE.read_text())
    project["videos"] = [{"path": str(video_file)}]
    project["analysis"]["tracks"] = []
    file.write_text(json.dumps(project, indent=2))
    return file


def _start_app(backend: str, spans_file: Path, log_file: Path) -> subprocess.Popen:
    if _port_in_use():
        raise ScenarioError(
            f"Port {BENCHMARK_PORT} is in use, e.g. by a benchmark still running."
        )
    environment = local_filesystem_environment()
    environment[ENV_PLOT_BACKEND] = backend
    environment[ENV_SPANS_FILE] = str(spans_file)
    environment[ENV_PORT] = str(BENCHMARK_PORT)
    environment["PYTHONPATH"] = os.pathsep.join(
        [str(REPOSITORY), environment.get("PYTHONPATH", "")]
    ).rstrip(os.pathsep)
    return subprocess.Popen(
        [
            sys.executable,
            "-m",
            "tests.benchmark.detailed.instrumented_app",
            "--webui",
            "--file-picker-directory",
            str(REPOSITORY),
        ],
        cwd=REPOSITORY,
        env=environment,
        stdout=log_file.open("w"),
        stderr=subprocess.STDOUT,
    )


def _port_in_use() -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as connection:
        return connection.connect_ex((DEFAULT_HOSTNAME, BENCHMARK_PORT)) == 0


def _wait_for_server(app: subprocess.Popen, log_file: Path) -> None:
    deadline = time.monotonic() + SERVER_START_TIMEOUT_S
    while time.monotonic() < deadline:
        if app.poll() is not None:
            raise ScenarioError(f"The application stopped, see {log_file}")
        try:
            if requests.get(BASE_URL, timeout=SERVER_REQUEST_TIMEOUT_S).ok:
                return
        except requests.ConnectionError:
            pass
        time.sleep(SERVER_POLL_INTERVAL_S)
    raise ScenarioError(f"The application did not start, see {log_file}")


def _stop(app: subprocess.Popen) -> None:
    app.terminate()
    try:
        app.wait(timeout=APP_STOP_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        app.kill()
        app.wait()


class _Marks:
    def __init__(self, output: Any) -> None:
        self._output = output

    def __call__(self, name: str) -> None:
        mark = {"name": name, "time": time.perf_counter()}
        self._output.write(json.dumps(mark) + "\n")


def _drive(scenario: Scenario, project: Path, spans_file: Path, output: Any) -> None:
    resources = ResourceManager()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        try:
            page = browser.new_page(viewport=VIEWPORT)  # type: ignore[arg-type]
            page.goto(BASE_URL + ENDPOINT_MAIN_PAGE)
            page.get_by_text("Project").first.wait_for(
                state="visible", timeout=PAGE_READY_TIMEOUT_MS
            )
            canvas = search_for_marker_element(page, MARKER_INTERACTIVE_IMAGE).first
            session = _Session(
                page, canvas.locator("img").first, _Marks(output), spans_file
            )

            session.remember_image()
            session.mark(MARK_VIDEO_CLICK)
            _open_project(page, project)
            _wait_for_new_image(session.image, PLOT_TIMEOUT_S, "the video frame")
            session.mark(MARK_VIDEO_SHOWN)
            page.wait_for_timeout(SETTLE_MS)

            search_for_marker_element(page, MARKER_TRACK_TAB).first.click()
            page.wait_for_timeout(TAB_SWITCH_SETTLE_MS)
            page.get_by_text(
                resources.get(AddTracksKeys.BUTTON_ADD_TRACKS), exact=True
            ).click()
            _select_in_picker(page, scenario.track_files)
            session.mark(MARK_TRACKS_CONFIRMED)
            page.get_by_role("button", name=OK_BUTTON_NAME).click()
            _wait_for_span(spans_file, LOAD, LOAD_TIMEOUT_S)
            session.mark(MARK_TRACKS_LOADED)
            page.wait_for_timeout(SETTLE_MS)

            layer = page.get_by_test_id(MARKER_VISUALIZATION_LAYERS_ALL)
            layer.scroll_into_view_if_needed()
            shown = session.toggle(layer, MARK_PLOT_CLICK, MARK_PLOT_SHOWN)
            hidden = session.toggle(layer, MARK_HIDE_CLICK, MARK_HIDDEN)
            session.toggle(layer, MARK_REPLOT_CLICK, MARK_REPLOT_SHOWN)
            if shown == hidden:
                raise ScenarioError("Showing all tracks did not change the image")
            session.click_quietly(layer)

            _select_sections_and_flows(page, resources)
            _by_marker(page, MARKER_UPDATE_FLOW_HIGHLIGHTING).click()
            # Creating events calls nested instances, the outermost ends last.
            _wait_for_span(spans_file, CREATE_EVENTS, LOAD_TIMEOUT_S, depth=0)
            for action in LAYER_ACTIONS:
                group, name = LAYER_OF_ACTION[action]
                checkbox = _by_marker(page, layer_marker(group, name))
                checkbox.scroll_into_view_if_needed()
                session.measure(checkbox, action)
                session.click_quietly(checkbox)

            session.click_quietly(layer)
            _apply_date_filter(session)
        finally:
            browser.close()


@dataclass
class _Session:
    """Browser page of a run, with the image of the canvas and the recorded marks.

    Before each click, it waits for the application to be idle. A click while the
    application is still busy, e.g. creating events, can get lost.
    """

    page: Page
    image: Locator
    mark: "_Marks"
    spans_file: Path

    def remember_image(self) -> None:
        _remember_image(self.image)

    def measure(self, element: Locator, action: str) -> None:
        """Click an element and record when the browser shows the changed image."""
        self.wait_until_idle()
        self.remember_image()
        self._click_until_toggled(element, lambda: self.mark(action_click(action)))
        try:
            _wait_for_new_image(self.image, ACTION_TIMEOUT_S, action)
        except ScenarioError:
            print(f"    {action}: the image did not change, not measured")
            self._screenshot(f"not-measured_{_slug(action)}.png")
            return
        self.mark(action_shown(action))
        self.page.wait_for_timeout(SETTLE_MS)

    def _screenshot(self, name: str) -> None:
        """Save a screenshot, unless the browser is too busy to take one."""
        try:
            self.page.screenshot(
                path=str(self.spans_file.parent / name), full_page=True
            )
        except PlaywrightError as cause:
            print(f"    no screenshot {name}: {cause.message.splitlines()[0]}")

    def toggle(self, element: Locator, click: str, done: str) -> str:
        """Click an element, record when the image changed and return the image."""
        self.wait_until_idle()
        self.remember_image()
        self.mark(click)
        element.click()
        _wait_for_new_image(self.image, PLOT_TIMEOUT_S, done)
        self.mark(done)
        self.page.wait_for_timeout(SETTLE_MS)
        return _source(self.image)

    def click_quietly(self, element: Locator) -> None:
        """Click an element and wait for the image to settle, without measuring."""
        self.wait_until_idle()
        self.remember_image()
        self._click_until_toggled(element, lambda: None)
        try:
            _wait_for_new_image(self.image, ACTION_TIMEOUT_S, "the image")
        except ScenarioError:
            pass
        self.page.wait_for_timeout(SETTLE_MS)

    def _click_until_toggled(
        self, element: Locator, on_click: Callable[[], None]
    ) -> None:
        """Click an element, again if a click on a checkbox got lost.

        A click while the UI re-renders, e.g. after creating events, can get lost.
        A click arrived if the checkbox left its state, or if the application
        recorded a step that started after the click, as plotting starts at once.
        Steps that started before the click, e.g. still running ones, do not
        count. Only clicks on checkboxes are retried, as only for them both
        signals tell whether the click arrived. `on_click` runs right before each
        click, so that a mark is recorded for the click that arrived.
        """
        checked = element.get_attribute(ARIA_CHECKED)
        for attempt in range(1, CLICK_ATTEMPTS + 1):
            spans_offset = self._spans_size()
            on_click()
            clicked = time.perf_counter()
            element.click()
            if checked is None or self._arrived(
                element, checked, spans_offset, clicked
            ):
                return
            print(f"    click {attempt} on a checkbox got lost, clicking again")
        raise ScenarioError("Clicking the checkbox did not toggle it")

    def _arrived(
        self, element: Locator, checked: str, spans_offset: int, clicked: float
    ) -> bool:
        deadline = time.monotonic() + CLICK_ARRIVAL_TIMEOUT_S
        while time.monotonic() < deadline:
            if element.get_attribute(ARIA_CHECKED) != checked:
                return True
            if span_started_since(self.spans_file, spans_offset, clicked):
                return True
            time.sleep(POLL_INTERVAL_S)
        return False

    def _spans_size(self) -> int:
        return self.spans_file.stat().st_size if self.spans_file.exists() else 0

    def wait_until_idle(self) -> None:
        """Wait until the application recorded no step for a while."""
        deadline = time.monotonic() + ACTION_TIMEOUT_S
        size = -1
        quiet_since = time.monotonic()
        while time.monotonic() < deadline:
            current = self._spans_size()
            if current != size:
                size = current
                quiet_since = time.monotonic()
            elif time.monotonic() - quiet_since >= IDLE_S:
                return
            time.sleep(POLL_INTERVAL_S)
        raise ScenarioError("The application did not become idle")


def _slug(name: str) -> str:
    return "-".join(name.replace(":", "").split())


def _open_project(page: Page, project: Path) -> None:
    search_for_marker_element(page, MARKER_PROJECT_OPEN).first.click()
    search_for_marker_element(page, MARKER_DIALOG_APPLY).first.wait_for(state="visible")
    search_for_marker_element(page, MARKER_DIRECTORY).first.fill(str(project.parent))
    search_for_marker_element(page, MARKER_FILENAME).first.fill(project.name)
    search_for_marker_element(page, MARKER_DIALOG_APPLY).first.click()


def _select_sections_and_flows(page: Page, resources: ResourceManager) -> None:
    """Select all sections and flows, whose layers highlight the tracks."""
    for tab, table_marker in (
        (FlowAndSectionKeys.TAB_SECTION, MARKER_SECTION_TABLE),
        (FlowAndSectionKeys.TAB_FLOW, MARKER_FLOW_TABLE),
    ):
        # The tabs carry no marker in the page, they are found by their label.
        page.locator(".q-tab", has_text=resources.get(tab)).first.click()
        page.wait_for_timeout(TABLE_TAB_SETTLE_MS)
        table = _by_marker(page, table_marker)
        rows = table.locator("tbody .q-checkbox")
        if rows.count() == 0:
            raise ScenarioError(f"No rows to select in {table_marker}")
        for checkbox in rows.all():
            checkbox.click()
            page.wait_for_timeout(ROW_CLICK_SETTLE_MS)
        page.wait_for_timeout(SETTLE_MS)


def _apply_date_filter(session: _Session) -> None:
    """Filter all tracks by date, show the bounding boxes of the current frame and
    move the date filter to the next window."""
    page = session.page
    checkbox = _by_marker(page, MARKER_FILTER_BY_DATE_CHECKBOX)
    checkbox.scroll_into_view_if_needed()
    # Enabling the date filter only enables its buttons, the image stays as it is.
    session.wait_until_idle()
    checkbox.click()
    page.wait_for_timeout(SETTLE_MS)
    _by_marker(page, MARKER_FILTER_BY_DATE_BUTTON).click(force=True)
    apply = _by_marker(page, MARKER_FILTER_BY_DATE_APPLY_BUTTON)
    apply.wait_for(state="visible")
    session.measure(apply, ACTION_DATE_FILTER_APPLY)
    bounding_boxes = _by_marker(page, layer_marker(SHOW_DETECTIONS, BOUNDING_BOX))
    bounding_boxes.scroll_into_view_if_needed()
    session.measure(bounding_boxes, ACTION_BOUNDING_BOXES)
    session.click_quietly(bounding_boxes)
    session.measure(_by_marker(page, MARKER_NEXT_DATE_BUTTON), ACTION_DATE_FILTER_NEXT)


def _by_marker(page: Page, marker: str) -> Locator:
    """Element with the marker as data-testid or test-id attribute.

    Both are matched by one selector, so that waiting for an element that appears
    later, e.g. in a dialog, waits for whichever attribute it has.
    """
    return page.locator(f'[data-testid="{marker}"], [test-id="{marker}"]').first


def _source(image: Locator) -> str:
    return image.get_attribute("src") or ""


"""Remember the source of the image inside the browser, so that waiting for a new
image does not transfer the data URL to Python."""
REMEMBER_IMAGE_JS = "image => { window.__benchmarkImageBefore = image.src; }"
"""Wait inside the browser until the image shows a source other than the remembered
one, which loaded and decoded successfully, and the browser presented it. A failed
load does not count. The image is presented with the frame after the next one."""
WAIT_FOR_NEW_IMAGE_JS = """
async (image, { timeoutMs, pollMs }) => {
  const nextFrame = () => new Promise((resolve) => requestAnimationFrame(resolve));
  const deadline = performance.now() + timeoutMs;
  while (performance.now() < deadline) {
    const source = image.src;
    if (source !== window.__benchmarkImageBefore && image.complete) {
      try {
        await image.decode();
        await nextFrame();
        await nextFrame();
        if (image.src === source && image.naturalWidth > 0) {
          return true;
        }
      } catch (error) {
        // Not decodable or replaced meanwhile, wait for the next image.
      }
    }
    await new Promise((resolve) => setTimeout(resolve, pollMs));
  }
  return false;
}
"""


def _remember_image(image: Locator) -> None:
    image.evaluate(REMEMBER_IMAGE_JS)


def _wait_for_new_image(image: Locator, timeout_s: float, what: str) -> None:
    """Wait until the browser presents a new image after `_remember_image`."""
    deadline = time.monotonic() + timeout_s
    while (remaining_s := deadline - time.monotonic()) > 0:
        timing = {
            "timeoutMs": remaining_s * MILLISECONDS,
            "pollMs": POLL_INTERVAL_S * MILLISECONDS,
        }
        try:
            if image.evaluate(WAIT_FOR_NEW_IMAGE_JS, timing):
                return
        except PlaywrightError:
            # The browser can be too busy to answer, e.g. while drawing a large image.
            time.sleep(POLL_INTERVAL_S)
    raise ScenarioError(f"Timed out waiting for {what}")


def span_started_since(spans_file: Path, offset: int, since: float) -> bool:
    """Whether a span written after `offset` bytes of the spans file started at or
    after `since`, i.e. was caused by something done at that time."""
    if not spans_file.exists():
        return False
    with spans_file.open("rb") as spans:
        spans.seek(offset)
        lines = spans.read().decode(errors="replace").splitlines()
    for line in lines:
        try:
            start = json.loads(line)["start"]
        except (json.JSONDecodeError, KeyError, TypeError):
            # The line is still being written.
            continue
        if start >= since:
            return True
    return False


def _wait_for_span(
    spans_file: Path, name: str, timeout_s: float, depth: Optional[int] = None
) -> None:
    """Wait until the application recorded the given step as finished.

    With a depth, only a call at that nesting depth counts, e.g. 0 for the
    outermost of nested calls.
    """
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if spans_file.exists() and _recorded(spans_file, name, depth):
            return
        time.sleep(POLL_INTERVAL_S)
    raise ScenarioError(f"Timed out waiting for {name}")


def _recorded(spans_file: Path, name: str, depth: Optional[int]) -> bool:
    for line in spans_file.read_text().splitlines():
        if f'"name": "{name}"' not in line:
            continue
        try:
            span = json.loads(line)
        except json.JSONDecodeError:
            # The line is still being written.
            continue
        if depth is None or span.get("depth") == depth:
            return True
    return False


def _select_in_picker(page: Page, files: list[Path]) -> None:
    """Navigate the file picker to the files and select all of them."""
    page.wait_for_timeout(PICKER_OPEN_SETTLE_MS)
    parts = files[0].parent.relative_to(REPOSITORY).parts
    for part, content in zip(parts, [*parts[1:], files[0].name]):
        _open_directory(page, part, content)
    for file in files:
        _select_row(page, file.name)


"""Errors of a transient grid state: a row not (yet) shown or replaced while
clicking it. Other errors are not retried."""
GRID_RETRY_ERRORS = (ScenarioError, PlaywrightTimeoutError)


def retry_on_grid(
    attempt: Callable[[], None],
    attempts: int,
    failure: str,
    succeeded: Callable[[], bool] = lambda: False,
) -> None:
    """Run an attempt on the file picker grid, again after a transient error.

    Each attempt looks for its row again, as the grid re-renders its rows. Before
    retrying, `succeeded` checks whether an earlier attempt took effect late, so
    that it is not done twice.
    """
    for number in range(attempts):
        if number > 0 and succeeded():
            return
        try:
            attempt()
            return
        except GRID_RETRY_ERRORS:
            continue
    if not succeeded():
        raise ScenarioError(failure)


def _open_directory(page: Page, name: str, content: str) -> None:
    """Open a directory of the file picker and wait until it lists `content`."""

    def open_directory() -> None:
        _find_row(page, name).dblclick(timeout=ROW_CLICK_TIMEOUT_MS)
        # Scrolling through the grid waits for the new directory to be listed.
        _find_row(page, content)

    retry_on_grid(
        open_directory,
        DIRECTORY_OPEN_ATTEMPTS,
        f"Could not open {name} in the file picker",
        succeeded=lambda: _shows_row(page, content),
    )


def _select_row(page: Page, name: str) -> None:
    """Add a file to the selection of the file picker."""

    def select() -> None:
        row = _find_row(page, name)
        # A click with the modifier toggles the selection, so a row selected by
        # an earlier, late click is not clicked again.
        if not _is_selected(row):
            row.click(modifiers=["ControlOrMeta"], timeout=ROW_CLICK_TIMEOUT_MS)
        page.wait_for_timeout(ROW_CLICK_SETTLE_MS)

    retry_on_grid(
        select, ROW_SELECT_ATTEMPTS, f"Could not select {name} in the file picker"
    )


def _is_selected(row: Locator) -> bool:
    return SELECTED_ROW_CLASS in (row.get_attribute("class") or "").split()


def _shows_row(page: Page, name: str) -> bool:
    try:
        _find_row(page, name)
        return True
    except GRID_RETRY_ERRORS:
        return False


def _find_row(page: Page, name: str) -> Locator:
    """Row of the file picker showing the name, scrolling its virtualized grid."""
    page.locator(GRID_ROWS).first.wait_for(
        state="visible", timeout=GRID_READY_TIMEOUT_MS
    )
    page.evaluate(
        f"() => document.querySelectorAll('{GRID_VIEWPORT}')"
        ".forEach(v => v.scrollTop = 0)"
    )
    for _ in range(GRID_SCROLL_STEPS):
        rows = page.locator(GRID_ROWS).filter(has_text=name)
        if rows.count() > 0 and rows.first.is_visible():
            return rows.first
        page.evaluate(
            f"() => document.querySelectorAll('{GRID_VIEWPORT}')"
            f".forEach(v => v.scrollTop += {GRID_SCROLL_STEP_PX})"
        )
        page.wait_for_timeout(GRID_SCROLL_SETTLE_MS)
    raise ScenarioError(f"Could not find {name} in the file picker")
