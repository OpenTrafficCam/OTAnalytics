from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path
from typing import Generator, TypeVar

import pytest
import requests

from OTAnalytics.plugin_ui.nicegui_application import DEFAULT_HOSTNAME, DEFAULT_PORT
from tests.utils.app_environment import local_filesystem_environment
from tests.utils.builders.otanalytics_builders import file_picker_directory

# Centralized timeouts and settings used by Playwright-based acceptance tests
ACCEPTANCE_TEST_WAIT_TIMEOUT = 5
# Pytest per-test timeout (seconds) for slow UI E2E tests
ACCEPTANCE_TEST_PYTEST_TIMEOUT = 300
# Playwright explicit wait default for visibility checks (milliseconds)
PLAYWRIGHT_VISIBLE_TIMEOUT_MS = 5000
# Quick visible wait (milliseconds) for fast retries in tight loops
PLAYWRIGHT_QUICK_VISIBLE_TIMEOUT_MS = 1000
# Short one-off UI settle wait (milliseconds)
PLAYWRIGHT_SHORT_WAIT_MS = 150
# Parsing track files runs off the event loop and may take a while on a cold
# feather cache, so waiting it out needs far more headroom than the other ui waits
TRACK_LOADING_TIMEOUT_MS = 120_000
# Exports take seconds rather than milliseconds, and more of them on a busy
# machine, so give them room instead of guessing a sleep
EXPORT_TIMEOUT_MS = 120_000
# Polling intervals (milliseconds)
PLAYWRIGHT_POLL_INTERVAL_MS = 50
PLAYWRIGHT_POLL_INTERVAL_SLOW_MS = 100
# Polling interval (seconds) derived from ms value for use with time.sleep
PLAYWRIGHT_POLL_INTERVAL_SECONDS = PLAYWRIGHT_POLL_INTERVAL_MS / 1000
# Unified final timeout for Playwright waiters (milliseconds)
ACCEPTANCE_TEST_FINAL_TIMEOUT_MS = int(ACCEPTANCE_TEST_WAIT_TIMEOUT * 1000)
# Max polls used in some import/verify loops
IMPORT_VERIFY_MAX_POLLS = 120

# Large buffer for webserver process pipes
BUFFER_SIZE_100MB = 10**8

# Test data file constants - using 30 minutes of OTCamera19 data (2 x 15min files)
ACCEPTANCE_TEST_VIDEO_FILE = "OTCamera19_FR20_2023-05-24_08-00-00.mp4"
ACCEPTANCE_TEST_TRACK_FILES = [
    "OTCamera19_FR20_2023-05-24_08-00-00.ottrk",
    "OTCamera19_FR20_2023-05-24_08-15-00.ottrk",
]
# Second video file for tests that need multiple videos
ACCEPTANCE_TEST_VIDEO_FILE_2 = "OTCamera19_FR20_2023-05-24_08-15-00.mp4"
# Sections of the test project in pixels of the image, copied from
# OTCamera19_FR20_2023-05-24.otconfig, whose sections match the tracks
SECTIONS = {"South": [(30, 261), (296, 725)], "East": [(293, 724), (787, 316)]}

T = TypeVar("T")
YieldFixture = Generator[T, None, None]


class NiceGUITestServer:
    """Helper class to manage NiceGUI test server for acceptance tests."""

    def __init__(
        self, port: int = DEFAULT_PORT, environment: dict[str, str] | None = None
    ):
        self.port = port
        self.environment = environment
        self.process: subprocess.Popen | None = None
        self.base_url = f"http://{DEFAULT_HOSTNAME}:{port}"

    def start(self) -> None:
        """Start NiceGUI server in subprocess.

        The environment is stated rather than inherited, so a shell configured
        for s3 work cannot start these local mode tests in s3 mode.
        """
        self.process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "OTAnalytics",
                "--webui",
                "--file-picker-directory",
                file_picker_directory(),
            ],
            env=self.environment or local_filesystem_environment(),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            bufsize=BUFFER_SIZE_100MB,
        )
        self._wait_for_server()

    def stop(self) -> None:
        """Stop NiceGUI server."""
        if self.process:
            try:
                self.process.terminate()
                self.process.wait(timeout=10)
            except Exception:
                self.process.kill()

    def _wait_for_server(self, timeout: int = 10) -> None:
        """Naive wait; rely on later page.goto() for final availability."""
        start_time = time.time()
        while time.time() - start_time < timeout:
            try:
                response = requests.get(self.base_url, timeout=1)
                if response.status_code == 200:
                    return
            except requests.ConnectionError:
                pass
            time.sleep(0.5)

        # Collect diagnostic information on timeout
        error_msg = f"Server was not reachable at {self.base_url} within {timeout}s"
        if self.process:
            if self.process.poll() is not None:
                error_msg += (
                    f"\nProcess has already terminated with exit code: "
                    f"{self.process.returncode}"
                )
            if self.process.stderr:
                stderr_output = self.process.stderr.read().decode(
                    "utf-8", errors="replace"
                )
                if stderr_output:
                    error_msg += f"\nStderr:\n{stderr_output}"
            if self.process.stdout:
                stdout_output = self.process.stdout.read().decode(
                    "utf-8", errors="replace"
                )
                if stdout_output:
                    error_msg += f"\nStdout:\n{stdout_output}"
        raise TimeoutError(error_msg)


@pytest.fixture
def external_app() -> YieldFixture[NiceGUITestServer]:
    server = NiceGUITestServer()
    server.start()
    try:
        yield server
    finally:
        server.stop()


@pytest.fixture
def acceptance_test_data_folder(test_data_dir: Path) -> Path:
    return test_data_dir / "acceptance"


@pytest.fixture
def actual_screenshot_path(test_data_tmp_dir: Path) -> Path:
    return test_data_tmp_dir / "acceptance_test_actual_screenshot.png"
