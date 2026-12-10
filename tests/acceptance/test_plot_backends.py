from pathlib import Path

import pytest
from playwright.sync_api import Page  # type: ignore

from OTAnalytics.application.resources.resource_manager import ResourceManager
from OTAnalytics.plugin_prototypes.track_visualization.backends.plot_backend import (
    ENV_PLOT_BACKEND,
    PlotBackend,
)
from OTAnalytics.plugin_ui.nicegui_gui.nicegui.image_encoding import (
    JPEG_DATA_URL_PREFIX,
)
from tests.acceptance.conftest import (
    TRACK_LOADING_TIMEOUT_MS,
    NiceGUITestServer,
    YieldFixture,
)
from tests.utils.app_environment import local_filesystem_environment
from tests.utils.playwright_helpers import (
    enable_all_tracks_layer,
    get_test_files_from_data_dir,
    load_main_page,
    setup_tracks_display,
    wait_for_canvas_change,
    wait_for_track_loading_to_finish,
)

# Ensure pytest-playwright is available; otherwise skip this module
playwright = pytest.importorskip(
    "playwright.sync_api", reason="pytest-playwright is required for this test"
)

IMAGE_SELECTOR = "img"
TRACK_DISPLAY_TIMEOUT_SECONDS = TRACK_LOADING_TIMEOUT_MS / 1000


@pytest.fixture(params=[PlotBackend.OPENCV], ids=lambda b: b.value)
def external_app_with_backend(
    request: pytest.FixtureRequest,
) -> YieldFixture[NiceGUITestServer]:
    backend: PlotBackend = request.param
    environment = local_filesystem_environment()
    environment[ENV_PLOT_BACKEND] = backend.value
    server = NiceGUITestServer(environment=environment)
    server.start()
    try:
        yield server
    finally:
        server.stop()


@pytest.mark.timeout(300)
@pytest.mark.playwright
def test_display_all_tracks_with_array_backend(
    page: Page,
    external_app_with_backend: NiceGUITestServer,
    resource_manager: ResourceManager,
) -> None:
    """Acceptance (Playwright): the array based backends display tracks.

    Test Steps:
    1. Start the application with the OpenCV plot backend
    2. Add a video and track files
    3. Enable "Show all tracks" layer

    Expected Results:
    - The canvas shows the video frame as JPEG image like with matplotlib
    - The canvas image changes once the tracks layer is enabled
    """
    load_main_page(page, external_app_with_backend)
    data_dir = Path(__file__).parents[1] / "data"
    video_file, track_files = get_test_files_from_data_dir(data_dir)
    canvas = setup_tracks_display(
        page, resource_manager, video_file, track_files, enable_tracks_layer=False
    )
    wait_for_track_loading_to_finish(page)
    image = canvas.locator(IMAGE_SELECTOR).first
    source_before_tracks = image.get_attribute("src")
    screenshot_before_tracks = canvas.screenshot()

    enable_all_tracks_layer(page)

    wait_for_canvas_change(
        page, canvas, screenshot_before_tracks, timeout=TRACK_DISPLAY_TIMEOUT_SECONDS
    )
    source_with_tracks = image.get_attribute("src")
    assert source_before_tracks and source_before_tracks.startswith(
        JPEG_DATA_URL_PREFIX
    )
    assert source_with_tracks and source_with_tracks.startswith(JPEG_DATA_URL_PREFIX)
    assert source_with_tracks != source_before_tracks
