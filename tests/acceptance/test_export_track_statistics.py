"""Test to export track statistics and compare with reference file.

This test:
1. Loads a pre-configured project with video, tracks, sections, and flows
2. Clicks "Export track statistics ..." button
3. Verifies export dialog appears
4. Uses default values and clicks OK
5. Verifies file is created with default name
6. Compares exported file with reference file from Desktop GUI
"""

from pathlib import Path

import pytest
from playwright.sync_api import Page, expect  # type: ignore

from OTAnalytics.application.resources.resource_manager import ResourceManager
from OTAnalytics.plugin_ui.nicegui_gui.pages.track_statistics_form.container import (
    MARKER_ALL_TRACKS,
    MARKER_ASSIGNED,
    MARKER_INSIDE,
    MARKER_SIMULTANEOUS_EVENTS,
    MARKER_TO_VALIDATE,
    NO_VALUE,
    THIN_SPACE,
)
from tests.acceptance.conftest import NiceGUITestServer
from tests.utils.playwright_helpers import (
    compare_csv_files,
    export_track_statistics,
    track_statistics_tile,
)

playwright = pytest.importorskip(
    "playwright.sync_api", reason="pytest-playwright is required for this test"
)


@pytest.mark.timeout(300)
@pytest.mark.playwright
@pytest.mark.usefixtures("external_app")
def test_export_track_statistics(
    page: Page,
    external_app: NiceGUITestServer,
    resource_manager: ResourceManager,
    test_data_tmp_dir: Path,
) -> None:
    """Test export track statistics functionality.

    Test Steps:
    1. Load pre-configured project with tracks, sections, and flows
    2. Click "Export track statistics ..." button
    3. Verify popup appears for selecting output format
    4. Use default values
    5. Click "Ok"
    6. Verify file is created in execution folder under the dialog-suggested
       name (``<config_stem>.track_statistics.csv``)
    7. Compare the exported file with reference file from Desktop GUI

    Expected Results:
    - Export dialog appears when button is clicked
    - File is created with correct default name
    - Exported file matches reference file content
    - The track statistics tiles show the exported numbers
    """
    data_dir = Path(__file__).parents[1] / "data"
    otconfig_path = data_dir / "sections_created_test_file.otconfig"

    # Export track statistics
    output_path = export_track_statistics(
        page, external_app, resource_manager, test_data_tmp_dir, otconfig_path
    )

    # Compare with reference file
    reference_path = data_dir / "track_statistics_reference.csv"
    compare_csv_files(output_path, reference_path)

    # The tiles show the numbers of the reference file: 3968 tracks, none of
    # them inside a cutting section, so there is no share to show. 3 of the
    # tracks assigned to flows have to be validated, as the cli reports, too.
    expect(track_statistics_tile(page, MARKER_ALL_TRACKS)).to_have_text(
        f"3{THIN_SPACE}968"
    )
    expect(track_statistics_tile(page, MARKER_INSIDE)).to_have_text("inside 0")
    expect(track_statistics_tile(page, MARKER_ASSIGNED)).to_have_text(NO_VALUE)
    expect(track_statistics_tile(page, MARKER_TO_VALIDATE)).to_have_text("3")
    expect(track_statistics_tile(page, MARKER_SIMULTANEOUS_EVENTS)).to_have_text("0")
