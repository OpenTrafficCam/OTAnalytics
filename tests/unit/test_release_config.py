import subprocess
from pathlib import Path

import yaml

REPOSITORY_ROOT = Path(__file__).parents[2]
RELEASE_CONFIG = REPOSITORY_ROOT / "config.yml"
PACKAGE_PATH = "OTAnalytics"


def tracked_package_files_other_than_python() -> set[str]:
    """Files of the package the release build does not collect on its own.

    The release build (platomo-build) collects every `.py` file of the package and
    adds only the files listed in `config.yml`.
    """
    tracked = subprocess.run(
        ["git", "ls-files", PACKAGE_PATH],
        cwd=REPOSITORY_ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.splitlines()
    return {file for file in tracked if not file.endswith(".py")}


def test_release_contains_every_package_file_other_than_python() -> None:
    config = yaml.safe_load(RELEASE_CONFIG.read_text(encoding="utf-8"))

    missing = tracked_package_files_other_than_python() - set(config["base_files"])

    assert not missing, (
        "The release build would drop these files. Add them to `base_files` in "
        f"config.yml: {sorted(missing)}"
    )
